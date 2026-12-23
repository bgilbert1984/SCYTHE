#!/usr/bin/env python3
"""
SCYTHE Multi-Instance Orchestrator
====================================
Manages the lifecycle of isolated RF_SCYTHE server instances.

Each SCYTHE instance is a sovereign analytic workspace:
  - Own hypergraph, inference ledger, behavioral model
  - No shared memory, no shared state, no cross-contamination
  - Independent port, PID, session history

Endpoints:
  GET  /                                  → serves rf_scythe_home.html
  ANY  /scythe/i/<instance_id>/…          → reverse-proxy to child instance (stable URL for Funnel)
  GET  /api/scythe/instances              → list all active instances (+ live health)
  GET  /api/scythe/ready                  → return first socket_io_ready instance (optional ?wait=1)
  POST /api/scythe/instances/new          → spawn a new instance
  POST /api/scythe/instances/register     → child self-registration (accepts socket_io_ready flag)
  DELETE /api/scythe/instances/<id>       → kill + cleanup
  GET  /api/scythe/health                 → orchestrator health

Usage:
  python3 scythe_orchestrator.py [--port 5000] [--host 0.0.0.0]
"""

import argparse
import hmac
import json
import logging
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid
import warnings
import jwt
import requests
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse, urlencode

# Add FusionAuth client to sys path
_FA_CLIENT_PATH = Path(__file__).resolve().parent / "assets" / "fusionauth-python-client-develop" / "src" / "main" / "python"
if _FA_CLIENT_PATH.exists():
    sys.path.append(str(_FA_CLIENT_PATH))

try:
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message="pkg_resources is deprecated as an API.*",
            category=UserWarning,
        )
        from fusionauth.fusionauth_client import FusionAuthClient
    HAS_FA_CLIENT = True
except ImportError:
    HAS_FA_CLIENT = False

# Constants for FusionAuth
FUSIONAUTH_URL = os.environ.get("FUSIONAUTH_URL") or os.environ.get("FUSIONAUTH_BASE_URL", "http://localhost:9011")
FUSIONAUTH_API_KEY = os.environ.get("FUSIONAUTH_API_KEY", "") # Should be set in env
FUSIONAUTH_ISSUER = "FusionAuth" # Default issuer
fa_client = FusionAuthClient(FUSIONAUTH_API_KEY, FUSIONAUTH_URL) if HAS_FA_CLIENT and FUSIONAUTH_API_KEY else None

def validate_jwt(token: str):
    """Validate a JWT against local internal session, falling back to FusionAuth if needed."""
    if not token:
        return None

    # 1. Try local SCYTHE internal validation (Sovereign Authority)
    if operator_manager:
        try:
            session = operator_manager.validate_session(token)
            if session:
                operator = operator_manager.get_operator(session.operator_id)
                return {
                    'valid': True,
                    'userId': session.operator_id,
                    'firstName': operator.callsign if operator else 'Operator',
                    'legacy': False
                }
        except Exception as e:
            log.debug(f"Local session validation failed: {e}")

    # 2. Try SCYTHE HS256 tokens issued by this orchestrator.
    try:
        internal_secret = globals().get('_INTERNAL_TOKEN')
        if internal_secret and isinstance(token, str) and token.count('.') == 2:
            claims = jwt.decode(
                token,
                internal_secret,
                algorithms=["HS256"],
                options={"verify_aud": False},
            )
            user_id = claims.get('sub') or claims.get('userId')
            if user_id:
                return {
                    'valid': True,
                    'userId': user_id,
                    'firstName': claims.get('preferred_username') or claims.get('username') or claims.get('firstName') or 'Operator',
                    'claims': claims,
                    'legacy': False,
                }
    except Exception as e:
        log.debug(f"Internal JWT validation failed: {e}")

    # 3. Try FusionAuth (Legacy Fallback)
    try:
        if fa_client:
            response = fa_client.validate_jwt(token)
            if response.was_successful():
                data = response.success_response or {}
                claims = data.get('jwt') if isinstance(data.get('jwt'), dict) else data
                user_id = claims.get('sub') or claims.get('userId') or claims.get('user_id')
                claims['valid'] = True
                if user_id:
                    claims['userId'] = user_id
                return claims
        else:
            headers = {}
            if FUSIONAUTH_API_KEY:
                headers['Authorization'] = FUSIONAUTH_API_KEY

            response = requests.get(
                f"{FUSIONAUTH_URL}/api/jwt/validate?token={token}",
                headers=headers,
                timeout=5
            )
            if response.status_code == 200:
                data = response.json()
                if data.get('valid') or data.get('jwt'):
                    claims = data.get('jwt') if isinstance(data.get('jwt'), dict) else data
                    claims['valid'] = True
                    user_id = claims.get('sub') or claims.get('userId') or claims.get('user_id')
                    if user_id:
                        claims['userId'] = user_id
                    return claims
            elif response.status_code == 401:
                log.debug("FusionAuth remote validation returned 401 (expected if session is internal)")
    except Exception as e:
        log.debug(f"FusionAuth JWT validation path failed: {e}")

    return None
def _operator_display_name(jwt_data):
    """A display name for the instance to label a new operator record, or None. Never used for roles."""
    for key in ('preferred_username', 'username', 'firstName'):
        value = jwt_data.get(key)
        if isinstance(value, str) and value.strip() and value.strip() != 'Operator':   # 'Operator' is the placeholder
            return value.strip()[:48]
    email = jwt_data.get('email')
    if isinstance(email, str) and '@' in email:
        return email.split('@')[0].strip()[:48] or None
    return None


def get_user_wallet_balance(user_id):
    """Fetch wallet balance from FusionAuth or legacy operator manager."""
    # 1. Try FusionAuth
    if fa_client:
        try:
            response = fa_client.retrieve_user(user_id)
            if response.was_successful():
                user = response.success_response.get('user', {})
                return user.get('data', {}).get('wallet_balance', 0.0)
        except Exception as e:
            log.debug(f"FusionAuth balance fetch failed: {e}")

    # 2. Try Legacy Operator Manager
    if operator_manager:
        try:
            return operator_manager.get_wallet_balance(user_id)
        except Exception:
            pass

    return 0.0

def update_user_wallet_balance(user_id, new_balance):
    """Update wallet balance in FusionAuth or legacy operator manager."""
    success = False

    # 1. Try FusionAuth
    if fa_client:
        try:
            user_request = {"user": {"data": {"wallet_balance": new_balance}}}
            response = fa_client.patch_user(user_id, user_request)
            if response.was_successful():
                success = True
        except Exception as e:
            log.debug(f"FusionAuth balance update failed: {e}")

    # 2. Try Legacy Operator Manager
    if operator_manager:
        try:
            # We need to calculate the delta since add_funds takes an amount
            current = operator_manager.get_wallet_balance(user_id)
            delta = new_balance - current
            if delta > 0:
                if operator_manager.add_funds(user_id, delta):
                    success = True
            elif delta < 0:
                if operator_manager.deduct_funds(user_id, abs(delta)):
                    success = True
            else:
                success = True # no change
        except Exception:
            pass

    return success

# Import OperatorSessionManager for centralized auth
try:
    from operator_session_manager import get_session_manager, OperatorRole
    HAS_OPERATOR_MANAGER = True
except ImportError:
    HAS_OPERATOR_MANAGER = False

# Which role a self-registering caller may get; needs nothing else, so the FusionAuth path has it even without the operator manager.
from registration_policy import RegistrationRoleError, public_registration_role

try:
    from flask import Flask, jsonify, request, send_from_directory, abort
    from flask_cors import CORS
except ImportError:
    print("[ORCHESTRATOR] Flask not found. Install with: pip install flask flask-cors")
    sys.exit(1)

try:
    from simple_websocket import Server as WSServer, ConnectionClosed as WSConnectionClosed
    HAS_SIMPLE_WS = True
except ImportError:
    HAS_SIMPLE_WS = False

try:
    import websocket as ws_client
    HAS_WS_CLIENT = True
except ImportError:
    HAS_WS_CLIENT = False

try:
    from zeroconf import Zeroconf, ServiceInfo
    HAS_ZEROCONF = True
except ImportError:
    HAS_ZEROCONF = False

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [ORCHESTRATOR] %(levelname)s %(message)s',
    datefmt='%H:%M:%S'
)
log = logging.getLogger('scythe_orchestrator')
import log_redaction
log_redaction.install()   # session tokens in URLs stay out of the access log (#550)

# ---------------------------------------------------------------------------
# Flask App
# ---------------------------------------------------------------------------
from scythe_static_policy import is_public_static

app = Flask(__name__, static_folder='.', static_url_path='/static')
CORS(app)

# ---------------------------------------------------------------------------
# Instance Registry
# ---------------------------------------------------------------------------
# { instance_id: { id, name, port, pid, created, status, last_health, info } }
_instances = {}
_registry_lock = threading.Lock()
_boot_time = datetime.now(timezone.utc)

# Path to the API server script
_SCRIPT_DIR = Path(__file__).resolve().parent
_API_SERVER = _SCRIPT_DIR / 'rf_scythe_api_server.py'
_GRPC_SERVER = _SCRIPT_DIR / 'scythe_grpc_server.py'

# Stream endpoint URLs — set by CLI args in main(), forwarded to every spawned instance
_STREAM_RELAY_URL: str = 'ws://localhost:8765/ws'
_MCP_WS_URL: str = 'ws://localhost:8766/ws'
_TAKML_URL: str = 'http://localhost:8234'
_EVE_STREAM_WS_URL: str = 'ws://localhost:8081/ws'
_EVE_STREAM_HTTP_URL: str = 'http://localhost:8081'
_parsed_args = None  # set in main(); used to propagate --ollama-url to subprocesses
_ORCHESTRATOR_PORT: int = 5001  # set in main() — stable loopback URL for child processes

# ---------------------------------------------------------------------------
# Shared Session Registry
# ---------------------------------------------------------------------------
# Populated when instances call POST /api/scythe/sessions/register.
# Used by scythe_grpc_server.py's TokenAuthInterceptor via
# GET /api/scythe/sessions/validate.
#
# { token: { instance_id, operator_id, expires_at (ISO str) } }
_shared_sessions: dict = {}
_sessions_lock = threading.Lock()

# Centralized Operator Manager for Unified Login
operator_manager = None

# Internal shared secret — generated once at startup, passed to every
# spawned instance and to the gRPC server subprocess.
# Requests carrying X-Internal-Token: <value> bypass user-session auth.
_INTERNAL_TOKEN: str = secrets.token_hex(32)

if HAS_OPERATOR_MANAGER:
    try:
        # Use a stable DB path for the orchestrator
        db_path = str(_SCRIPT_DIR / "operator_sessions.db")
        operator_manager = get_session_manager(db_path=db_path, internal_token=_INTERNAL_TOKEN)
        log.info(f"[Orchestrator] Centralized OperatorManager initialized at {db_path}")
        log.info(f"[Orchestrator] Operator count: {len(operator_manager.operators) if operator_manager else 0}")
    except Exception as e:
        log.error(f"[Orchestrator] Failed to initialize OperatorManager: {e}", exc_info=True)
else:
    log.warning("[Orchestrator] OperatorManager import not available - using FusionAuth only")

# Co-managed service processes (started by orchestrator at boot)
_SERVICE_PROCS: dict = {}   # name → subprocess.Popen
_SERVICE_LOCK = threading.Lock()

# Maps URL → (script_path, extra_args_builder)
# extra_args_builder receives the parsed URL and returns a list of CLI args
_SERVICE_MAP = {
    'stream_relay': {
        'script': 'ws_ingest.py',
        'args': lambda u: ['--host', '127.0.0.1', '--port', str(u.port or 8765)],
    },
    'mcp_ws': {
        'script': 'rf_voxel_processor.py',
        'args': lambda u: [],   # rf_voxel_processor uses uvicorn; port is hardcoded in the file
    },
    'voxel_stream': {
        'script': 'voxel_stream_engine.py',
        'args': lambda u: [
            '--port', str(u.port or 9001),
            '--orchestrator-url', f'http://127.0.0.1:{_parsed_args.port if _parsed_args else 5001}',
            '--internal-token', _INTERNAL_TOKEN,
        ],
    },
}


def _launch_services(auto: bool = True) -> None:
    """Optionally launch co-managed WS services alongside the orchestrator."""
    if not auto:
        return
    entries = [
        ('stream_relay', _STREAM_RELAY_URL),
        ('mcp_ws',       _MCP_WS_URL),
        ('voxel_stream', 'ws://127.0.0.1:9001'),
    ]
    for name, url in entries:
        info   = _SERVICE_MAP[name]
        script = _SCRIPT_DIR / info['script']
        if not script.exists():
            log.warning(f"[services] {info['script']} not found — skipping {name}")
            continue
        parsed = urlparse(url)
        host   = parsed.hostname or 'localhost'
        port   = parsed.port or (8765 if name == 'stream_relay' else 8766)
        # Skip launch if something is already listening on that port
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.3)
            if probe.connect_ex((host if host not in ('0.0.0.0', '::') else '127.0.0.1', port)) == 0:
                log.info(f"[services] {name} already up on :{port} — skipping launch")
                continue
        extra = info['args'](parsed)
        cmd = [sys.executable, str(script)] + extra
        log_path = _SCRIPT_DIR / f'{name}.log'
        log_fh   = open(log_path, 'a', buffering=1)
        try:
            proc = subprocess.Popen(cmd, stdout=log_fh, stderr=log_fh,
                                    cwd=str(_SCRIPT_DIR), start_new_session=True,
                                    env={**os.environ, 'OLLAMA_URL': _parsed_args.ollama_url})
            with _SERVICE_LOCK:
                _SERVICE_PROCS[name] = proc
            log.info(f"[services] Launched {name} (PID {proc.pid}) → {url}  log={log_path}")
        except Exception as exc:
            log.error(f"[services] Failed to launch {name}: {exc}")


def _stop_services() -> None:
    """Terminate all co-managed services."""
    with _SERVICE_LOCK:
        for name, proc in _SERVICE_PROCS.items():
            if proc.poll() is None:
                try:
                    proc.terminate()
                    log.info(f"[services] Terminated {name} (PID {proc.pid})")
                except Exception:
                    pass


def _allocate_port():
    """Reserve a free port and return (port, socket).

    The caller MUST close the socket immediately before subprocess.Popen() so
    the child can bind the same port.  Keeping the socket alive until that
    moment eliminates the TOCTOU window between allocation and spawn.
    SO_REUSEADDR is set before bind so the child can re-bind the port even if
    the orchestrator socket hasn't fully released yet (e.g. TIME_WAIT state).
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(('', 0))
    return s.getsockname()[1], s


def _generate_instance_id():
    """Generate a short unique instance identifier."""
    return f"scythe-{uuid.uuid4().hex[:8]}"


_INSTANCE_ID_RE = re.compile(r'scythe-[0-9a-f]{8}')


def _valid_instance_id(value) -> bool:
    """An instance id is `scythe-` plus 8 lowercase hex digits: the shape _generate_instance_id() makes, and the only shape
    that is safe to use as a directory name under instances/."""
    return isinstance(value, str) and _INSTANCE_ID_RE.fullmatch(value) is not None


def _bootstrap_instance_when_ready(base_url: str, name: str, *, instance_id: str = None, timeout: float = 60.0,
                                   retry_interval: float = 0.5, session=requests,
                                   monotonic=time.monotonic, sleep=time.sleep) -> bool:
    """Create one named child after the HTTP listener is ready, iff none exists.

    With `instance_id` the child is created under that id, so it reuses that id's data directory (and the event store,
    hypergraph snapshot and operator sessions in it) instead of starting from an empty one on every orchestrator start.

    This is deliberately idempotent: every retry checks the registry before it
    attempts creation. A timed-out POST therefore cannot create a second child
    on the following iteration. The public API remains the single instance
    creation path, preserving normal registry and process lifecycle behavior.
    """
    base_url = base_url.rstrip('/')
    deadline = monotonic() + max(float(timeout), 0.1)
    last_error = None
    while monotonic() < deadline:
        try:
            response = session.get(f'{base_url}/api/scythe/instances', timeout=2.0)
            response.raise_for_status()
            registry = response.json()
            if int(registry.get('count', 0)) > 0:
                log.info('[bootstrap] Instance registry already populated; no child created')
                return True
            body = {'name': name}
            if instance_id:
                body['instance_id'] = instance_id
            created = session.post(f'{base_url}/api/scythe/instances/new',
                                   json=body, headers={'X-Internal-Token': _INTERNAL_TOKEN}, timeout=15.0)
            created.raise_for_status()
            payload = created.json()
            log.info('[bootstrap] Created instance %s (%s)', payload.get('instance_id'), name)
            return True
        except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
            last_error = exc
            sleep(max(float(retry_interval), 0.01))
    log.error('[bootstrap] Could not ensure an active instance within %.1fs: %s', timeout, last_error)
    return False


def _health_check(instance):
    """Poll /api/instance/info on a live instance. Returns dict or None."""
    import urllib.request
    import urllib.error
    port = instance.get('port', 0)
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/instance/info", method='GET')
        with urllib.request.urlopen(req, timeout=3) as resp:
            info = json.loads(resp.read().decode())
    except Exception:
        return None

    authority = None
    try:
        req2 = urllib.request.Request(f"http://127.0.0.1:{port}/api/authority/state", method='GET')
        with urllib.request.urlopen(req2, timeout=3) as resp2:
            authority = json.loads(resp2.read().decode())
    except Exception:
        authority = None

    return {'info': info, 'authority': authority}


def _health_loop():
    """Background thread: periodically health-check all instances."""
    while True:
        time.sleep(5)  # was 15 — faster detection of newly-ready instances
        with _registry_lock:
            ids = list(_instances.keys())
        for iid in ids:
            with _registry_lock:
                inst = _instances.get(iid)
                if not inst:
                    continue
                proc = inst.get('process')
                if proc and proc.poll() is not None:
                    inst['status'] = 'dead'
                    inst['last_health'] = datetime.now(timezone.utc).isoformat()
                    continue
            info = _health_check(inst)
            with _registry_lock:
                inst = _instances.get(iid)
                if not inst:
                    continue
                if info:
                    inst['status'] = 'running'
                    inst['health_failures'] = 0
                    inst['last_health'] = datetime.now(timezone.utc).isoformat()
                    inst['info'] = info.get('info', {})
                    if info.get('authority') is not None:
                        inst['authority'] = info.get('authority')
                else:
                    # Check if process is still alive
                    pid = inst.get('pid')
                    if pid:
                        try:
                            os.kill(pid, 0)
                            failures = int(inst.get('health_failures', 0)) + 1
                            inst['health_failures'] = failures
                            # A busy graph can miss one short health deadline
                            # while remaining fully alive. Preserve its routable
                            # state until three consecutive checks fail.
                            if failures >= 3:
                                inst['status'] = 'starting'
                        except OSError:
                            inst['status'] = 'dead'
                    else:
                        inst['status'] = 'unknown'


# Start health monitor
_health_thread = threading.Thread(target=_health_loop, daemon=True)
_health_thread.start()


# ---------------------------------------------------------------------------
# Routes — Static / Home
# ---------------------------------------------------------------------------
@app.route('/')
def index():
    """Serve the SCYTHE home page."""
    return send_from_directory(str(_SCRIPT_DIR), 'rf_scythe_home.html')


def _public_client_base() -> str:
    """Scheme + host as seen by the browser (Tailscale / reverse-proxy safe)."""
    proto = request.headers.get('X-Forwarded-Proto') or (
        'https' if request.is_secure else 'http'
    )
    host = request.headers.get('X-Forwarded-Host') or request.host
    return f'{proto}://{host}'.rstrip('/')


_HOP_BY_HOP_RESPONSE = {
    'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization',
    'te', 'trailers', 'transfer-encoding', 'upgrade',
}


def _proxy_http_to_instance(instance_id: str, subpath: str):
    """
    Stream HTTP to 127.0.0.1:<instance port>. Adds forwarded headers so the
    child's /api/bootstrap.js can emit correct api_base + socket.io path.
    """
    import urllib.error as _uerr
    import urllib.request as _ureq

    with _registry_lock:
        inst = _instances.get(instance_id)
    if not inst:
        abort(404, description=f'Unknown SCYTHE instance: {instance_id}')
    port = int(inst['port'])

    path = '/' + subpath.lstrip('/') if subpath else '/'
    qs = request.query_string.decode('latin1') if request.query_string else ''
    backend_url = f'http://127.0.0.1:{port}{path}'
    if qs:
        backend_url += '?' + qs

    prefix = f'/scythe/i/{instance_id}'
    fwd_headers = []
    for key, val in request.headers:
        lk = key.lower()
        if lk in ('host', 'content-length'):
            continue
        if lk == 'connection' and val.lower() == 'upgrade':
            # Raw WS upgrade through WSGI proxy is unreliable; Socket.IO falls back to polling.
            continue
        fwd_headers.append((key, val))

    client_host = request.headers.get('Host', request.host)
    fwd_headers.append(('Host', client_host))
    fwd_headers.append(('X-Forwarded-For', request.remote_addr or ''))
    fwd_headers.append(('X-Forwarded-Host', client_host))
    fwd_headers.append(('X-Forwarded-Proto', _public_client_base().split('://', 1)[0]))
    fwd_headers.append(('X-Forwarded-Prefix', prefix))
    fwd_headers.append(('X-SCYTHE-PUBLIC-BASE', _public_client_base() + prefix))

    body = None
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        raw = request.get_data()
        if raw:
            body = raw

    hdr = dict(fwd_headers)
    if body is not None:
        hdr['Content-Length'] = str(len(body))

    req = _ureq.Request(backend_url, data=body, headers=hdr, method=request.method)

    try:
        upstream = _ureq.urlopen(req, timeout=3600)
    except _uerr.HTTPError as e:
        upstream = e
    except Exception as e:
        log.warning(f'[proxy] instance {instance_id} upstream error: {e}')
        abort(502, description=f'Upstream unreachable: {e}')

    resp_headers = []
    for k, vals in upstream.headers.items():
        lk = k.lower()
        if lk in _HOP_BY_HOP_RESPONSE:
            continue
        if lk == 'content-encoding' and request.method == 'HEAD':
            continue
        if isinstance(vals, str):
            resp_headers.append((k, vals))
        else:
            for v in vals:
                resp_headers.append((k, v))

    def stream_body():
        try:
            while True:
                chunk = upstream.read(65536)
                if not chunk:
                    break
                yield chunk
        finally:
            try:
                upstream.close()
            except Exception:
                pass

    from flask import Response
    return Response(
        stream_body(),
        status=upstream.status,
        headers=resp_headers,
        direct_passthrough=True,
    )


@app.route('/scythe/i/<instance_id>', defaults={'subpath': ''}, methods=[
    'GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS',
])
@app.route('/scythe/i/<instance_id>/', defaults={'subpath': ''}, methods=[
    'GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS',
])
@app.route('/scythe/i/<instance_id>/<path:subpath>', methods=[
    'GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS',
])
def scythe_instance_http_proxy(instance_id, subpath):
    """Stable URL path to an ephemeral instance (Funnel / reverse-proxy friendly)."""
    return _proxy_http_to_instance(instance_id, subpath)


from flask import Response as _FlaskResponse


class _WebSocketDone(_FlaskResponse):
    """Returned after a WebSocket has ended on the socket: the socket is no longer HTTP, so nothing may be written.

    An empty body is not enough (the development server then writes a status line and headers, or a 500 when
    start_response was never called); a ConnectionError makes it drop the connection quietly instead.
    """
    def __call__(self, environ, start_response):
        sock = environ.get('werkzeug.socket')   # the development server hands the raw socket to the WebSocket
        if sock is not None:
            try: sock.shutdown(socket.SHUT_RDWR)
            except OSError: pass
            try: sock.close()
            except OSError: pass
        raise ConnectionAbortedError("websocket finished")


def _ws_proxy_session_token():
    """The session a WebSocket caller presents: ?token= (browsers), or the usual headers."""
    bearer = request.headers.get('Authorization', '')
    if bearer.lower().startswith('bearer '):
        bearer = bearer[7:].strip()
    else:
        bearer = ''
    return request.args.get('token') or request.headers.get('X-Session-Token') or bearer or None


# Werkzeug routes a request carrying `Connection: Upgrade` + `Upgrade: websocket` only to rules declared with
# websocket=True; a plain rule answers it with 400 before the view runs. The plain rules stay for the HTTP fallback.
@app.route('/proxy/<int:port>/ws', defaults={'subpath': ''})
@app.route('/proxy/<int:port>/ws/<path:subpath>')
def generic_ws_proxy(port, subpath):
    """WebSocket tunnel to internal ports. Enables binary streams (9001, 8765)
    to be reached through the orchestrator's secure origin.
    """
    if not HAS_SIMPLE_WS or not HAS_WS_CLIENT:
        abort(501, description="WebSocket proxy dependencies (simple-websocket, websocket-client) missing.")

    # Safety: restrict to known internal service ports
    ALLOWED_PORTS = {8080, 8081, 8765, 8766, 8234, 9001, 50051}
    if port not in ALLOWED_PORTS and not (50000 <= port <= 60000):
        abort(403, description=f"WS Proxy to port {port} is not allowed.")

    if request.headers.get('Upgrade', '').lower() != 'websocket':
        # If not a WS upgrade, fall back to standard HTTP proxy (handles gRPC-Web POSTs)
        return generic_port_proxy(port, subpath)

    # The services behind these ports accept any client, so the tunnel is the only place a caller is checked.
    # The browser sends its session as ?token= (it cannot set headers on a WebSocket); that is checked here and
    # not passed on, so it does not end up in a backend's logs.
    session_token = _ws_proxy_session_token()
    auth = validate_jwt(session_token) if session_token else None
    if not auth or not auth.get('valid'):
        abort(401, description="A valid session is required for the WebSocket proxy.")

    # Connect to the local backend first: if it is down, the browser still gets a plain HTTP 502 (once the
    # handshake is done, an HTTP response can no longer be sent on this socket). The public route reserves `/ws`
    # as the proxy marker; when no extra subpath is supplied, preserve the common backend `/ws` endpoint
    # instead of forwarding to `/`.
    backend_path = '/' + subpath.lstrip('/') if subpath else '/ws'
    backend_url = f'ws://127.0.0.1:{port}{backend_path}'
    forwarded = [(k, v) for k, v in request.args.items(multi=True) if k != 'token']
    if forwarded:
        backend_url += '?' + urlencode(forwarded)

    try:
        remote_ws = ws_client.create_connection(backend_url, timeout=5)
        remote_ws.settimeout(None)   # the 5 s above is for connecting; an idle stream must stay open
    except Exception as e:
        log.warning(f'[ws-proxy] Failed to connect to {backend_url}: {e}')
        abort(502, description=f"Upstream WS at {port} unreachable")

    try:
        ws_server = WSServer(request.environ)
    except Exception:
        try: remote_ws.close()
        except Exception: pass
        raise

    def relay_to_client():
        try:
            while True:
                opcode, data = remote_ws.recv_data()
                if opcode == ws_client.ABNF.OPCODE_CLOSE:
                    break
                if opcode == ws_client.ABNF.OPCODE_TEXT:
                    ws_server.send(data.decode('utf-8', 'replace'))
                elif opcode == ws_client.ABNF.OPCODE_BINARY:
                    ws_server.send(data)
        except Exception:
            pass
        finally:
            try: ws_server.close()
            except Exception: pass

    def relay_to_backend():
        try:
            while True:
                data = ws_server.receive()
                if isinstance(data, (bytes, bytearray)):
                    remote_ws.send_binary(bytes(data))   # send() would turn it into a text frame
                else:
                    remote_ws.send(data)
        except Exception:
            pass
        finally:
            try: remote_ws.close()
            except Exception: pass

    t1 = threading.Thread(target=relay_to_client, daemon=True)
    t2 = threading.Thread(target=relay_to_backend, daemon=True)
    t1.start()
    t2.start()

    # Wait for threads to finish (request stays alive)
    while t1.is_alive() or t2.is_alive():
        time.sleep(0.5)

    # The WebSocket has already ended on the socket. Anything written now (a normal Response writes
    # "HTTP/1.1 101 ...") reaches the browser as a corrupt frame, so send nothing more.
    return _WebSocketDone()


app.add_url_rule('/proxy/<int:port>/ws', endpoint='generic_ws_proxy_upgrade', view_func=generic_ws_proxy,
                 defaults={'subpath': ''}, websocket=True)
app.add_url_rule('/proxy/<int:port>/ws/<path:subpath>', endpoint='generic_ws_proxy_upgrade_sub', view_func=generic_ws_proxy,
                 websocket=True)


@app.route('/proxy/<int:port>', defaults={'subpath': ''}, methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS'])
@app.route('/proxy/<int:port>/', defaults={'subpath': ''}, methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS'])
@app.route('/proxy/<int:port>/<path:subpath>', methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS'])
def generic_port_proxy(port, subpath):
    """Generic proxy to a local port. Enables browser access to internal streams (8765, 8766, etc)
    by routing them through the orchestrator's secure origin.
    """
    import urllib.error as _uerr
    import urllib.request as _ureq

    # Safety: restrict to known internal service ports
    ALLOWED_PORTS = {8080, 8081, 8765, 8766, 8234, 9001, 50051}
    if port not in ALLOWED_PORTS and not (50000 <= port <= 60000):
        abort(403, description=f"Proxy to port {port} is not allowed.")

    path = '/' + subpath.lstrip('/') if subpath else '/'
    qs = request.query_string.decode('latin1') if request.query_string else ''
    backend_url = f'http://127.0.0.1:{port}{path}'
    if qs:
        backend_url += '?' + qs

    fwd_headers = []
    for key, val in request.headers:
        lk = key.lower()
        if lk in ('host', 'content-length'):
            continue
        fwd_headers.append((key, val))

    client_host = request.headers.get('Host', request.host)
    fwd_headers.append(('Host', client_host))
    fwd_headers.append(('X-Forwarded-For', request.remote_addr or ''))
    fwd_headers.append(('X-Forwarded-Host', client_host))
    fwd_headers.append(('X-Forwarded-Proto', _public_client_base().split('://', 1)[0]))
    fwd_headers.append(('X-Forwarded-Prefix', f'/proxy/{port}'))

    body = None
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        raw = request.get_data()
        if raw:
            body = raw

    hdr = dict(fwd_headers)
    if body is not None:
        hdr['Content-Length'] = str(len(body))

    req = _ureq.Request(backend_url, data=body, headers=hdr, method=request.method)

    try:
        upstream = _ureq.urlopen(req, timeout=60)
    except _uerr.HTTPError as e:
        upstream = e
    except Exception as e:
        log.warning(f'[proxy] port {port} upstream error: {e}')
        abort(502, description=f'Service on port {port} unreachable: {e}')

    resp_headers = []
    for k, vals in upstream.headers.items():
        lk = k.lower()
        if lk in _HOP_BY_HOP_RESPONSE:
            continue
        if lk == 'content-encoding' and request.method == 'HEAD':
            continue
        if isinstance(vals, str):
            resp_headers.append((k, vals))
        else:
            for v in vals:
                resp_headers.append((k, v))

    def stream_body():
        try:
            while True:
                chunk = upstream.read(65536)
                if not chunk:
                    break
                yield chunk
        finally:
            try:
                upstream.close()
            except Exception:
                pass

    from flask import Response
    return Response(
        stream_body(),
        status=upstream.status,
        headers=resp_headers,
        direct_passthrough=True,
    )


@app.route('/wordpress', defaults={'subpath': ''}, methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS'])
@app.route('/wordpress/', defaults={'subpath': ''}, methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS'])
@app.route('/wordpress/<path:subpath>', methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS'])
def wordpress_proxy(subpath):
    """Proxy requests to the local WordPress container on port 8080."""
    import urllib.error as _uerr
    import urllib.request as _ureq

    from urllib.parse import quote
    path = '/' + subpath.lstrip('/') if subpath else '/'
    # Properly encode path to handle non-ASCII characters
    encoded_path = quote(path, safe='/')
    qs = request.query_string.decode('latin1') if request.query_string else ''
    backend_url = f'http://127.0.0.1:8080{encoded_path}'
    if qs:
        backend_url += '?' + qs

    fwd_headers = []
    for key, val in request.headers:
        lk = key.lower()
        if lk in ('host', 'content-length'):
            continue
        fwd_headers.append((key, val))

    client_host = request.headers.get('Host', request.host)
    fwd_headers.append(('Host', client_host))
    fwd_headers.append(('X-Forwarded-For', request.remote_addr or ''))
    fwd_headers.append(('X-Forwarded-Host', client_host))
    fwd_headers.append(('X-Forwarded-Proto', _public_client_base().split('://', 1)[0]))
    fwd_headers.append(('X-Forwarded-Prefix', '/wordpress'))

    body = None
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        raw = request.get_data()
        if raw:
            body = raw

    hdr = dict(fwd_headers)
    if body is not None:
        hdr['Content-Length'] = str(len(body))

    req = _ureq.Request(backend_url, data=body, headers=hdr, method=request.method)

    try:
        upstream = _ureq.urlopen(req, timeout=60)
    except _uerr.HTTPError as e:
        upstream = e
    except Exception as e:
        log.warning(f'[proxy] wordpress upstream error: {e}')
        abort(502, description=f'WordPress unreachable: {e}')

    resp_headers = []
    for k, vals in upstream.headers.items():
        lk = k.lower()
        if lk in _HOP_BY_HOP_RESPONSE:
            continue
        if lk == 'content-encoding' and request.method == 'HEAD':
            continue
        if isinstance(vals, str):
            resp_headers.append((k, vals))
        else:
            for v in vals:
                resp_headers.append((k, v))

    def stream_body():
        try:
            while True:
                chunk = upstream.read(65536)
                if not chunk:
                    break
                yield chunk
        finally:
            try:
                upstream.close()
            except Exception:
                pass

    from flask import Response
    return Response(
        stream_body(),
        status=upstream.status,
        headers=resp_headers,
        direct_passthrough=True,
    )


@app.route('/api/bootstrap.js')
@app.route('/scythe/i/<instance_id>/api/bootstrap.js')
def bootstrap_js(instance_id=None):
    """
    Synchronous bootstrap config injected before any other JS.
    Supports global orchestrator bootstrap and instance-scoped bootstrap.
    """
    from flask import Response, request as _req
    public_base = _public_client_base()
    host = _req.host
    scheme = public_base.split('://', 1)[0]
    path_prefix = f'/scythe/i/{instance_id}' if instance_id else ''
    api_base = public_base + path_prefix
    ws_base = public_base.replace('http://', 'ws://', 1).replace('https://', 'wss://', 1)

    def _proxy_ws(url):
        if not path_prefix:
            return url
        try:
            parsed = urlparse(url)
            if not parsed.port:
                return url
            ws_proto = 'wss' if scheme == 'https' else 'ws'
            path = (parsed.path or '').strip('/')
            suffix = '' if not path or path == 'ws' else f'/{path}'
            return f'{ws_proto}://{host}/proxy/{parsed.port}/ws{suffix}'
        except Exception:
            return url

    inst_info = {}
    if instance_id:
        with _registry_lock:
            inst_entry = _instances.get(instance_id, {})
            inst_info = inst_entry.get('info', inst_entry)

    js = (
        'window.__SCYTHE_BOOTSTRAP__ = '
        + json.dumps({
            'api_base':         api_base,
            'ws_base':          ws_base,
            'path_prefix':      path_prefix,
            'socketio_path':    f'{path_prefix}/socket.io' if path_prefix else '/socket.io',
            'instance_id':      instance_id or '',
            'runtime_role':     'instance' if instance_id else 'broker',
            'stream_relay':     _proxy_ws(inst_info.get('stream_relay_url') or _STREAM_RELAY_URL),
            'mcp_ws':           _proxy_ws(inst_info.get('mcp_ws_url') or _MCP_WS_URL),
            'takml':            inst_info.get('takml_url') or _TAKML_URL,
            'eve_stream_ws': inst_info.get('eve_stream_ws_url') or _EVE_STREAM_WS_URL,
            'eve_stream_http': inst_info.get('eve_stream_http_url') or _EVE_STREAM_HTTP_URL,
            'voxel_stream':     _proxy_ws('ws://localhost:9001/stream'),
        })
        + ';'
        + 'window.SCYTHE_API_BASE = window.__SCYTHE_BOOTSTRAP__.api_base;'
        + 'console.info("[BOOTSTRAP] orchestrator config injected:", window.__SCYTHE_BOOTSTRAP__);'
    )
    return Response(js, mimetype='application/javascript',
                    headers={'Cache-Control': 'no-store'})


@app.route('/<path:filename>')
def serve_static(filename):
    """Serve static assets from the NerfEngine directory."""
    if not is_public_static(filename):
        abort(404)
    return send_from_directory(str(_SCRIPT_DIR), filename)


@app.before_request
def _guard_builtin_static():
    """The built-in /static route serves the same directory; apply the same policy."""
    if request.endpoint == 'static' and not is_public_static(
            (request.view_args or {}).get('filename', '')):
        abort(404)


# ---------------------------------------------------------------------------
# Routes — Instance Management
# ---------------------------------------------------------------------------
@app.route('/api/scythe/instances', methods=['GET'])
def list_instances():
    """List all registered instances with latest health info."""
    with _registry_lock:
        instances = []
        for iid, inst in _instances.items():
            instances.append({
                'id': inst['id'],
                'name': inst.get('name', inst['id']),
                'port': inst['port'],
                'pid': inst.get('pid'),
                'created': inst.get('created', ''),
                'status': inst.get('status', 'unknown'),
                'socket_io_ready': bool(inst.get('socket_io_ready')),
                'last_health': inst.get('last_health'),
                'info': inst.get('info', {}),
                'authority': inst.get('authority', {}),
                'log_path': inst.get('log_path'),
            })
    return jsonify({
        'instances': instances,
        'count': len(instances),
        'orchestrator_uptime': (datetime.now(timezone.utc) - _boot_time).total_seconds(),
    })


def _instance_bind_host():
    """Interface a spawned instance listens on.

    The orchestrator and nginx reach instances over loopback (/scythe/i/<id>/), and an
    instance serves files from this directory, so it must not be reachable directly from
    the network by default. SCYTHE_INSTANCE_BIND overrides it for a deliberate LAN setup.
    """
    return os.environ.get('SCYTHE_INSTANCE_BIND', '').strip() or '127.0.0.1'


# ---------------------------------------------------------------------------
# Who may manage instances
#
# Creating, renaming, terminating and registering instances start processes, send signals and decide where /scythe/i/<id>/ forwards to
# (127.0.0.1:<registered port>). Each used to answer anyone who could reach the hub, and the instance list publishes ids, ports and pids.
# Now: the internal token (the orchestrator's own children and its gRPC server hold it) or an administrator session. Registration is the
# children's call and takes the internal token only; a self-registered operator is not an administrator (registration_policy.py).
# ---------------------------------------------------------------------------
def _internal_token_ok() -> bool:
    """True when X-Internal-Token carries the orchestrator's shared secret (constant-time, tolerant of non-ASCII input)."""
    incoming = request.headers.get('X-Internal-Token', '')
    return bool(incoming) and hmac.compare_digest(incoming.encode('utf-8', 'replace'), _INTERNAL_TOKEN.encode('utf-8'))


def _presented_session_token():
    """A session token from X-Session-Token or an Authorization bearer header. Never the query string: those end up in logs."""
    bearer = request.headers.get('Authorization', '')
    if bearer.lower().startswith('bearer '):
        bearer = bearer[7:].strip()
    else:
        bearer = ''
    return request.headers.get('X-Session-Token', '').strip() or bearer or None


def _caller_role():
    """Role name of the operator whose session the request presents, or None (no session, invalid session, no operator manager)."""
    token = _presented_session_token()
    if not token or operator_manager is None:
        return None
    try:
        session = operator_manager.validate_session(token)
        operator = operator_manager.get_operator(session.operator_id) if session else None
        role = getattr(operator, 'role', None)
        return getattr(role, 'value', role)
    except Exception as exc:
        log.warning(f'[auth] session check failed: {exc}')
        return None


def _instance_admin_denied():
    """None when the caller may manage instances; otherwise the refusal: 401 with no credentials at all, 403 with insufficient ones."""
    if _internal_token_ok() or _caller_role() == 'admin':
        return None
    has_credentials = bool(request.headers.get('X-Internal-Token') or _presented_session_token())
    return jsonify({'error': 'Forbidden' if has_credentials else 'Unauthorized',
                    'message': 'instance management needs an administrator session or the internal token'}), (403 if has_credentials else 401)


_FORWARDING_HEADERS = ('X-Forwarded-For', 'X-Real-IP', 'Forwarded', 'X-Forwarded-Host', 'X-Forwarded-Proto', 'X-Forwarded-Port', 'Via',
                       'CF-Connecting-IP', 'True-Client-IP')
_LOCAL_HOST_NAMES = frozenset({'127.0.0.1', 'localhost', '::1', '[::1]'})


def _is_direct_local_request() -> bool:
    """True only for a client on this machine talking to the hub directly (a script, the gRPC server, curl on localhost).

    `request.remote_addr` alone says nothing here: nginx runs on the same host and proxies every public request to 127.0.0.1:5001, so
    every public request arrives from loopback. A request counts as local when it comes from loopback AND carries none of the headers a
    reverse proxy adds (nginx here sets X-Real-IP and X-Forwarded-For on every location) AND names a loopback host (nginx passes the
    public Host through). Anything else must authenticate. A missing Host fails closed.
    """
    if request.remote_addr not in ('127.0.0.1', '::1'):
        return False
    if any(h in request.headers for h in _FORWARDING_HEADERS):
        return False
    host = (request.host or '').strip().lower()
    name = host[:host.find(']') + 1] if host.startswith('[') else host.split(':', 1)[0]
    return name in _LOCAL_HOST_NAMES


def _evidence_write_denied():
    """None when the caller may change what the system records about itself; otherwise the refusal (401 no credentials, 403 not enough).

    Allowed: a client on this machine talking to the hub directly (the gRPC server's Eve forwarder, scripts), the internal token, or an
    administrator session. A signed-in `operator` is not enough: open registration hands that role to anyone on the internet, and these
    writes decide what is attached (the signal-chain hash of every RF product), what sensors reported, and what the graph contains.
    """
    if _is_direct_local_request() or _internal_token_ok():
        return None
    role = _caller_role()
    if role == 'admin':
        return None
    # 403 only for a session we recognise and that is not enough; no session, an unknown one or a wrong token is 401
    return jsonify({'error': 'Forbidden' if role else 'Authentication required',
                    'message': 'this write needs an administrator session or the internal token'}), (403 if role else 401)


def _legacy_register_allowed() -> bool:
    """Transitional, off by default: SCYTHE_REGISTER_ALLOW_LOOPBACK_LEGACY=1 lets children started before the token existed keep
    heartbeating. Only a request that arrives on loopback and carries no proxy header qualifies, so nothing that came through nginx does."""
    if os.environ.get('SCYTHE_REGISTER_ALLOW_LOOPBACK_LEGACY', '').strip().lower() not in ('1', 'true', 'yes'):
        return False
    return _is_direct_local_request()


@app.route('/api/scythe/instances/new', methods=['POST'])
def spawn_instance():
    """Spawn a new isolated SCYTHE server instance."""
    denied = _instance_admin_denied()
    if denied:
        return denied
    body = request.get_json(silent=True) or {}
    name = body.get('name', '').strip()
    safari = bool(body.get('safari'))

    requested_id = body.get('instance_id')
    if requested_id not in (None, ''):
        # A pinned id (the bootstrap instance) reuses that id's data directory. It must be the generated shape, and it must not
        # already be a registered instance: two children on one data directory would corrupt it.
        if not _valid_instance_id(requested_id):
            return jsonify({'error': 'instance_id must look like scythe-xxxxxxxx (8 lowercase hex digits)'}), 400
        with _registry_lock:
            if requested_id in _instances:
                return jsonify({'error': f'instance {requested_id} is already registered'}), 409
        instance_id = requested_id
    else:
        instance_id = _generate_instance_id()
    port, _reserved_sock = _allocate_port()
    if name:
        display_name = name
    else:
        display_name = f"SCYTHE-{port}"

    # Create isolated data directory for this instance
    instance_data_dir = _SCRIPT_DIR / 'instances' / instance_id
    instance_data_dir.mkdir(parents=True, exist_ok=True)
    log.info(f"  Data directory: {instance_data_dir}")

    # Determine orchestrator URL for child registration (always loopback)
    orchestrator_url = f'http://127.0.0.1:{_ORCHESTRATOR_PORT}'

    # Build launch command
    cmd = [
        sys.executable,
        str(_API_SERVER),
        '--host', _instance_bind_host(),
        '--port', str(port),
        '--instance-id', instance_id,
        '--orchestrator-url', orchestrator_url,
        '--data-dir', str(instance_data_dir),
        '--stream-relay-url', _STREAM_RELAY_URL,
        '--mcp-ws-url', _MCP_WS_URL,
        '--takml-url', _TAKML_URL,
        '--eve-stream-ws-url', _EVE_STREAM_WS_URL,
        '--eve-stream-http-url', _EVE_STREAM_HTTP_URL,
        '--internal-token', _INTERNAL_TOKEN,
    ]
    if safari:
        cmd.append('--safari')
        log.info("  Safari mode: public read-only instance")

    log.info(f"Spawning instance '{display_name}' (id={instance_id}) on port {port}")
    log.info(f"  Command: {' '.join(cmd)}")

    # Stream child stdout/stderr into per-instance log to avoid pipe backpressure
    log_file_path = instance_data_dir / 'api_server.log'
    log_file = open(log_file_path, 'a', buffering=1)

    try:
        # Release reserved socket immediately before spawning so the child can bind
        # to the same port.  The gap between close() and Popen() is microseconds;
        # SO_REUSEADDR ensures the child can bind even in TIME_WAIT state.
        _reserved_sock.close()
        child_env = {
            **os.environ,
            'SCYTHE_PROCESS_ROLE': 'child',
            'SCYTHE_RF_CAPTURE_OWNER': os.environ.get('SCYTHE_RF_CAPTURE_OWNER', 'orchestrator'),
            'SDRPP_AUTO_START': 'false',
            'SCYTHE_ORCHESTRATOR_URL': orchestrator_url,
        }
        if _parsed_args is not None:
            child_env['OLLAMA_URL'] = _parsed_args.ollama_url
        proc = subprocess.Popen(
            cmd,
            stdout=log_file,
            stderr=log_file,
            cwd=str(_SCRIPT_DIR),
            start_new_session=True,  # Detach from orchestrator's process group
            env=child_env,
        )
    except Exception as e:
        log.error(f"Failed to spawn instance: {e}")
        return jsonify({'error': str(e)}), 500

    # Register in registry
    record = {
        'id': instance_id,
        'name': display_name,
        'port': port,
        'pid': proc.pid,
        'created': datetime.now(timezone.utc).isoformat(),
        'status': 'starting',
        'last_health': None,
        'info': {},
        'authority': {},
        'process': proc,  # Keep ref for cleanup
        'log_path': str(log_file_path),
    }
    with _registry_lock:
        _instances[instance_id] = record

    log.info(f"Instance '{display_name}' spawned — PID {proc.pid}, port {port}")

    pub = _public_client_base()
    proxied_base = f'{pub}/scythe/i/{instance_id}'
    viz_url = f'{proxied_base}/command-ops-visualization.html'

    return jsonify({
        'instance_id': instance_id,
        'name': display_name,
        'port': port,
        'pid': proc.pid,
        'status': 'starting',
        'url': proxied_base + '/',
        'visualization_url': viz_url,
        # LAN/direct-child debugging only — not reachable via Tailscale Funnel
        'direct_local_url': f'http://127.0.0.1:{port}/command-ops-visualization.html',
    }), 201


@app.route('/api/scythe/instances/register', methods=['POST'])
def register_instance():
    """Endpoint for child servers to self-register on startup."""
    if not (_internal_token_ok() or _legacy_register_allowed()):
        return jsonify({'error': 'Unauthorized', 'message': 'instance registration needs the internal token'}), 401
    body = request.get_json(silent=True) or {}
    instance_id = body.get('instance_id', '')
    port = body.get('port', 0)

    if not instance_id:
        return jsonify({'error': 'instance_id required'}), 400

    with _registry_lock:
        if instance_id in _instances:
            # Update existing record
            sio_ready = body.get('socket_io_ready', False)
            new_status = 'ready' if sio_ready else _instances[instance_id].get('status', 'running')
            _instances[instance_id]['status'] = new_status
            _instances[instance_id]['last_health'] = datetime.now(timezone.utc).isoformat()
            _instances[instance_id]['port'] = port or _instances[instance_id].get('port', 0)
            if sio_ready:
                _instances[instance_id]['socket_io_ready'] = True
            log.info(f"Instance '{instance_id}' registered (update) status={new_status} port={port}")
        else:
            # New external registration (instance started outside orchestrator)
            _instances[instance_id] = {
                'id': instance_id,
                'name': body.get('name', instance_id),
                'port': port,
                'pid': body.get('pid'),
                'created': datetime.now(timezone.utc).isoformat(),
                'status': 'running',
                'socket_io_ready': False,
                'last_health': datetime.now(timezone.utc).isoformat(),
                'info': {},
            }
            log.info(f"Instance '{instance_id}' registered (new) on port {port}")

    return jsonify({'status': 'registered', 'instance_id': instance_id})


@app.route('/api/scythe/ready', methods=['GET'])
def get_ready_instance():
    """Return the first instance that has confirmed Socket.IO is accepting connections.

    Query params:
      ?wait=1   — poll up to 10 s (300 ms steps) before returning 503
      ?any=1    — fall back to any running instance if no socket_io_ready one found

    Clients should call this instead of guessing from /api/scythe/instances.
    """
    wait  = request.args.get('wait',  '0') not in ('0', 'false', '')
    allow_any = request.args.get('any', '0') not in ('0', 'false', '')

    deadline = time.time() + (10 if wait else 0)

    while True:
        with _registry_lock:
            ready = [
                i for i in _instances.values()
                if i.get('socket_io_ready') and i.get('status') in ('ready', 'running')
            ]
            fallback = [
                i for i in _instances.values()
                if i.get('status') in ('ready', 'running')
            ] if allow_any else []

        if ready:
            inst = ready[0]
            return jsonify({
                'instance_id': inst['id'],
                'url': inst.get('url', f"http://127.0.0.1:{inst['port']}"),
                'port': inst['port'],
                'socket_io_ready': True,
            })
        if allow_any and fallback:
            inst = fallback[0]
            return jsonify({
                'instance_id': inst['id'],
                'url': inst.get('url', f"http://127.0.0.1:{inst['port']}"),
                'port': inst['port'],
                'socket_io_ready': False,
            })

        if time.time() >= deadline:
            return jsonify({'error': 'no_ready_instance', 'instances': len(_instances)}), 503

        time.sleep(0.3)


@app.route('/api/scythe/instances/<instance_id>', methods=['DELETE'])
def kill_instance(instance_id):
    """Terminate and remove an instance."""
    denied = _instance_admin_denied()
    if denied:
        return denied
    with _registry_lock:
        inst = _instances.get(instance_id)
        if not inst:
            return jsonify({'error': 'Instance not found'}), 404

    pid = inst.get('pid')
    proc = inst.get('process')
    name = inst.get('name', instance_id)

    # Try graceful shutdown, then force kill
    killed = False
    if proc and proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=5)
            killed = True
        except subprocess.TimeoutExpired:
            proc.kill()
            killed = True
        except Exception as e:
            log.warning(f"Error terminating process for {instance_id}: {e}")
    elif pid:
        try:
            os.kill(pid, signal.SIGTERM)
            killed = True
        except OSError:
            pass

    with _registry_lock:
        _instances.pop(instance_id, None)

    log.info(f"Instance '{name}' (id={instance_id}) terminated — killed={killed}")
    return jsonify({
        'status': 'terminated',
        'instance_id': instance_id,
        'name': name,
        'killed': killed,
    })


@app.route('/api/scythe/instances/<instance_id>/rename', methods=['POST'])
def rename_instance(instance_id):
    """Rename an instance."""
    denied = _instance_admin_denied()
    if denied:
        return denied
    body = request.get_json(silent=True) or {}
    new_name = body.get('name', '').strip()
    if not new_name:
        return jsonify({'error': 'name required'}), 400

    with _registry_lock:
        inst = _instances.get(instance_id)
        if not inst:
            return jsonify({'error': 'Instance not found'}), 404
        old_name = inst.get('name', instance_id)
        inst['name'] = new_name

    log.info(f"Instance '{instance_id}' renamed: '{old_name}' → '{new_name}'")
    return jsonify({'status': 'renamed', 'instance_id': instance_id, 'name': new_name})


@app.route('/api/scythe/health', methods=['GET'])
def orchestrator_health():
    """Orchestrator health check."""
    with _registry_lock:
        total = len(_instances)
        running = sum(1 for i in _instances.values() if i.get('status') == 'running')
        dead = sum(1 for i in _instances.values() if i.get('status') == 'dead')

    return jsonify({
        'status': 'operational',
        'uptime_seconds': (datetime.now(timezone.utc) - _boot_time).total_seconds(),
        'uptime_s': (datetime.now(timezone.utc) - _boot_time).total_seconds(),
        'total_instances': total,
        'running_instances': running,
        'dead_instances': dead,
        'python': sys.version,
        'api_server_path': str(_API_SERVER),
        'api_server_exists': _API_SERVER.exists(),
    })


@app.route('/api/graphops/directives/explain-coverage-cell', methods=['POST'])
def graphops_explain_coverage_cell():
    """Broker-safe Clarktech directive for the standalone regional globe.

    This endpoint has no graph or sensor authority.  It validates and records a
    typed SOLVER_OUTPUT sample, then returns the same deterministic explanation
    used by the GraphOps MCP tool.  Remote callers must use a valid session.
    """
    if not _is_direct_local_request():
        token = request.headers.get('Authorization', '').removeprefix('Bearer ').strip()
        if not validate_jwt(token):
            return jsonify({'error': 'Authentication required'}), 401
    try:
        from rf_solver_evidence import explain_coverage_cell, get_rf_solver_evidence_store
        payload = request.get_json(silent=True) or {}
        evidence = get_rf_solver_evidence_store().ingest(payload.get('sample') or payload)
        return jsonify(explain_coverage_cell(evidence))
    except (TypeError, ValueError, KeyError) as exc:
        return jsonify({'error': str(exc)}), 400


@app.route('/api/graphops/rf-solver-lineage', methods=['POST'])
def graphops_rf_solver_lineage():
    """Schema-v1 lineage (nodes + SolverRunHyperedge) for one solver sample.

    Read-only projection: the sample is validated/recorded exactly as the
    explain endpoint does, but nothing is written to the graph.

    Observation links (both optional, resolved against the RF observation store):
      * ``observation_ids``: explicit evidence ids.  Unknown ids are a 400;
        operator-synthetic observations are excluded, not linked.
      * ``discover``: ``{window_s, tolerance_hz, limit}`` links measured
        observations coincident in frequency/time.  Observations carry no sensor
        location, so every link is basis-labelled and ``verified: false``.
    """
    if not _is_direct_local_request():
        token = request.headers.get('Authorization', '').removeprefix('Bearer ').strip()
        if not validate_jwt(token):
            return jsonify({'error': 'Authentication required'}), 401
    try:
        from rf_solver_evidence import get_rf_solver_evidence_store
        from scythe_hypergraph_schema import (
            BASIS_EXPLICIT, BASIS_FREQUENCY, build_solver_run_lineage,
            discover_frequency_candidates, resolve_observations, summarize_lineage)
        payload = request.get_json(silent=True) or {}
        ids = payload.get('observation_ids') or []
        discover = payload.get('discover')
        if not isinstance(ids, list) or len(ids) > 64:
            return jsonify({'error': 'observation_ids must be a list of at most 64 ids'}), 400
        if discover is not None and not isinstance(discover, dict):
            return jsonify({'error': 'discover must be an object'}), 400
        evidence = get_rf_solver_evidence_store().ingest(payload.get('sample') or payload)

        found, notes = [], {}
        if ids or discover is not None:
            from rf_bridge import get_rf_observation_store
            store = get_rf_observation_store()
            if ids:
                resolved = resolve_observations(store, [str(i) for i in ids])
                if resolved['missing']:
                    return jsonify({'error': 'unknown observation ids',
                                    'missing': resolved['missing']}), 400
                found += [(o, BASIS_EXPLICIT) for o in resolved['found']]
                notes['excluded_synthetic'] = resolved['excluded']
            if discover is not None:
                cands = discover_frequency_candidates(
                    store, evidence,
                    window_s=float(discover.get('window_s', 3600.0)),
                    tolerance_hz=float(discover.get('tolerance_hz', 25_000.0)),
                    limit=int(discover.get('limit', 20)))
                have = {o['evidence_id'] for o, _ in found}
                found += [(o, BASIS_FREQUENCY) for o in cands if o['evidence_id'] not in have]

        lineage = build_solver_run_lineage(evidence, observation_links=found)
        lineage['observation_notes'] = notes
        return jsonify({'lineage': lineage, 'summary': summarize_lineage(lineage)})
    except (TypeError, ValueError, KeyError) as exc:
        return jsonify({'error': str(exc)}), 400


def _graphops_directive_authorized():
    if _is_direct_local_request():
        return True
    token = request.headers.get('Authorization', '').removeprefix('Bearer ').strip()
    return bool(validate_jwt(token))


@app.route('/api/graphops/directives/preview', methods=['POST'])
def graphops_directive_preview():
    """Compile a reference-based directive into a non-mutating EffectPlan."""
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    try:
        payload = request.get_json(silent=True) or {}
        if payload.get('directive') in {'correlate.rf-cell-graph', 'compare.graph-delta',
                                         'trace.provenance-impact', 'expose.contradictions',
                                         'compare.causal-worlds'}:
            port = _get_primary_instance_port()
            if not port:
                return jsonify({'error': 'No active SCYTHE graph instance'}), 503
            result = _proxy_post(port, '/api/graphops/directives/preview', payload, timeout=15)
            return (jsonify(result), 200) if result is not None else (jsonify({'error': 'Graph instance unavailable'}), 502)
        from graphops_director import GraphOpsDirector
        return jsonify(GraphOpsDirector().compile(
            payload, expected_mode='preview'))
    except (TypeError, ValueError, KeyError, OSError, json.JSONDecodeError) as exc:
        return jsonify({'error': str(exc)}), 400


@app.route('/api/graphops/directives/execute', methods=['POST'])
def graphops_directive_execute():
    """Compile browser-view execution effects; operational mutations remain proposals."""
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    try:
        payload = request.get_json(silent=True) or {}
        if payload.get('directive') in {'correlate.rf-cell-graph', 'compare.graph-delta',
                                         'trace.provenance-impact', 'expose.contradictions',
                                         'compare.causal-worlds'}:
            port = _get_primary_instance_port()
            if not port:
                return jsonify({'error': 'No active SCYTHE graph instance'}), 503
            if payload.get('directive') in {'correlate.rf-cell-graph', 'compare.causal-worlds'}:
                _sync_rf_observations_to_child(port)
            result = _proxy_post(port, '/api/graphops/directives/execute', payload, timeout=30)
            return (jsonify(result), 200) if result is not None else (jsonify({'error': 'Graph instance unavailable'}), 502)
        from graphops_director import GraphOpsDirector
        return jsonify(GraphOpsDirector().compile(
            payload, expected_mode='execute'))
    except (TypeError, ValueError, KeyError, OSError, json.JSONDecodeError) as exc:
        return jsonify({'error': str(exc)}), 400


@app.route('/api/graphops/conversation', methods=['POST'])
def graphops_conversation():
    """Proxy bounded, read-only selected-graph questions to the child Copilot."""
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'unavailable',
                        'error': 'No active SCYTHE graph instance'}), 503
    payload = request.get_json(silent=True) or {}
    result, upstream_status = _proxy_post_with_status(
        port, '/api/graphops/conversation', payload, timeout=240)
    if result is None:
        return jsonify({'status': 'unavailable',
                        'error': 'GraphOps Copilot or Ollama is unavailable'}), 503
    return jsonify(result), upstream_status


@app.route('/api/graphops/conversation/cloud-full-fidelity', methods=['POST'])
def graphops_cloud_full_fidelity():
    """Explicitly disclose one server-owned evidence capsule to Ollama Cloud."""
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({'status': 'refused', 'error': 'JSON object required'}), 400
    unknown = set(payload) - {'mode', 'question', 'selection', 'evidenceId', 'acknowledgeExactDisclosure',
                                 'provider'}
    if unknown:
        return jsonify({'status': 'refused',
                        'error': f'unknown cloud conversation fields: {", ".join(sorted(unknown))}'}), 400
    from graphops_full_fidelity import DEFAULT_PROVIDER, PROVIDERS
    provider = payload.get('provider', DEFAULT_PROVIDER)
    if provider not in PROVIDERS:
        return jsonify({'status': 'refused',
                        'error': f'provider must be one of: {", ".join(sorted(PROVIDERS))}'}), 400
    if payload.get('mode') != 'cloud-full-fidelity':
        return jsonify({'status': 'refused', 'error': 'cloud conversation mode must be cloud-full-fidelity'}), 400
    question = str(payload.get('question') or '').strip()
    if not question or len(question) > 2000:
        return jsonify({'status': 'refused',
                        'error': 'question must contain 1 through 2000 characters'}), 400
    selection = payload.get('selection')
    if not isinstance(selection, dict):
        return jsonify({'status': 'refused', 'error': 'selection is required'}), 400
    selection_unknown = set(selection) - {'kind', 'entityId', 'graphRevision'}
    if selection_unknown or selection.get('kind') not in {'graph-node', 'graph-edge'}:
        return jsonify({'status': 'refused',
                        'error': 'full-fidelity Cloud analysis requires a pinned graph node or edge'}), 400
    if payload.get('acknowledgeExactDisclosure') is not True:
        return jsonify({'status': 'refused',
                        'error': 'explicit acknowledgement of exact Cloud disclosure is required'}), 400
    evidence_id = str(payload.get('evidenceId') or '').strip()
    now = time.time()
    is_flow = selection.get('kind') == 'graph-edge'
    evidence_store = _FLOW_EVIDENCE if is_flow else _HOST_TRACE_EVIDENCE
    evidence_lock = _FLOW_EVIDENCE_LOCK if is_flow else _HOST_TRACE_EVIDENCE_LOCK
    evidence_ttl = _FLOW_EVIDENCE_TTL_SECONDS if is_flow else _HOST_TRACE_EVIDENCE_TTL_SECONDS
    with evidence_lock:
        retained = evidence_store.get(evidence_id)
        if retained and now - retained['capturedAt'] > evidence_ttl:
            evidence_store.pop(evidence_id, None)
            retained = None
    if not retained:
        return jsonify({'status': 'refused',
                        'error': ('flow evidence is unavailable or expired; select the flow again' if is_flow else
                                  'host trace evidence is unavailable or expired; trace the selected host again')}), 409
    evidence = retained['result']
    expected = evidence.get('selection') or {}
    if (str(selection.get('entityId')) != str(expected.get('entityId')) or
            str(selection.get('graphRevision')) != str(expected.get('graphRevision'))):
        return jsonify({'status': 'refused',
                        'error': 'host trace evidence does not belong to the selected graph revision'}), 409
    from graphops_full_fidelity import (OllamaCloudReportError, OllamaCloudTimeoutError,
                                        OllamaCloudTruncatedReportError, ask_mistral,
                                        ask_ollama_cloud, build_full_fidelity_capsule,
                                        disclosure_receipt)
    try:
        infrastructure = None
        port = _get_primary_instance_port()
        if port:
            from urllib.parse import urlencode
            infrastructure = _proxy_get(port, '/api/graphops/infrastructure/snapshot?' + urlencode({
                'node_limit': 500, 'edge_limit': 1000,
                'focus_id': str(selection.get('entityId') or '')[:256],
            }), timeout=10)
        capsule = build_full_fidelity_capsule(
            question, selection, retained['resolved'], evidence if not is_flow else {}, infrastructure,
            flow_evidence=evidence if is_flow else None, provider=provider)
        cloud_result = (ask_mistral if provider == 'mistral' else ask_ollama_cloud)(capsule)
        receipt = disclosure_receipt(capsule, cloud_result['model'], provider)
        route_fields = ({'ollamaRoute': 'OLLAMA_CLOUD_FULL_FIDELITY'} if provider == DEFAULT_PROVIDER
                        else {})
        return jsonify({
            'status': 'completed', 'mode': 'cloud-full-fidelity', 'question': question,
            'selection': selection, 'evidenceId': evidence_id,
            'result': cloud_result, 'disclosureReceipt': receipt,
            'bounded': True, 'modelAuthority': 'INTERPRETIVE_ONLY',
            'provider': provider, 'route': PROVIDERS[provider]['route'], **route_fields,
            'directiveExecution': False, 'boundary': capsule['boundary'],
        })
    except OllamaCloudTimeoutError as exc:
        log.warning('GraphOps full-fidelity Cloud response deadline exceeded')
        return jsonify({'status': 'unavailable', 'error': str(exc), 'retryable': True,
                        'failureStage': 'OLLAMA_CLOUD_RESPONSE_START',
                        'deadlineSeconds': exc.timeout_seconds,
                        'automaticModelRetry': False}), 504
    except OllamaCloudTruncatedReportError as exc:
        log.warning('GraphOps full-fidelity Cloud generation budget exhausted after %d tokens',
                    exc.budget_tokens)
        return jsonify({'status': 'unavailable', 'error': str(exc), 'retryable': True,
                        'failureStage': exc.failure_stage,
                        'providerResponseReceived': True,
                        'generationBudgetTokens': exc.budget_tokens,
                        'partialReportAccepted': False,
                        'automaticModelRetry': False}), 502
    except OllamaCloudReportError as exc:
        log.warning('GraphOps full-fidelity Cloud report validation failed: %s', exc.reason)
        return jsonify({'status': 'unavailable', 'error': str(exc), 'retryable': exc.retryable,
                        'failureStage': exc.failure_stage,
                        'providerResponseReceived': True,
                        'automaticModelRetry': False}), 502
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        log.warning('GraphOps full-fidelity Cloud analysis unavailable: %s', type(exc).__name__)
        return jsonify({'status': 'unavailable', 'error': str(exc)}), 503


# ---------------------------------------------------------------------------
# Shared Session Registry — used by gRPC TokenAuthInterceptor
# ---------------------------------------------------------------------------

def _require_internal_token():
    """Return True if the request carries the correct X-Internal-Token header.
    Uses constant-time comparison to prevent timing oracle attacks."""
    return _internal_token_ok()


@app.route('/api/scythe/sessions/register', methods=['POST'])
def sessions_register():
    """Called by instances when a new operator session is created.

    Body: { token, instance_id, operator_id, expires_at }
    Stores the token in _shared_sessions so the gRPC interceptor can validate it.
    Requires X-Internal-Token header.
    """
    if not _require_internal_token():
        return jsonify({'error': 'Forbidden'}), 403

    data = request.get_json(silent=True) or {}
    token = data.get('token', '').strip()
    instance_id = data.get('instance_id', '').strip()
    operator_id = data.get('operator_id', '').strip()
    expires_at = data.get('expires_at', '')

    if not token or not instance_id:
        return jsonify({'error': 'token and instance_id are required'}), 400

    with _sessions_lock:
        _shared_sessions[token] = {
            'instance_id': instance_id,
            'operator_id': operator_id,
            'expires_at': expires_at,
        }

    log.debug(f'[sessions] Registered token for instance {instance_id} operator {operator_id}')
    return jsonify({'status': 'ok'})


@app.route('/api/scythe/sessions/revoke', methods=['POST'])
def sessions_revoke():
    """Called by instances on logout.

    Body: { token }
    Requires X-Internal-Token header.
    """
    if not _require_internal_token():
        return jsonify({'error': 'Forbidden'}), 403

    data = request.get_json(silent=True) or {}
    token = data.get('token', '').strip()
    if not token:
        return jsonify({'error': 'token required'}), 400

    with _sessions_lock:
        _shared_sessions.pop(token, None)

    return jsonify({'status': 'ok'})


@app.route('/api/scythe/sessions/validate', methods=['GET'])
def sessions_validate():
    """Validate a session token.  Used by scythe_grpc_server.py's interceptor.

    Query param: ?token=<value>
    Requires X-Internal-Token header.
    Returns 200 + session dict on success, 401 on invalid/expired.
    """
    if not _require_internal_token():
        return jsonify({'error': 'Forbidden'}), 403

    token = request.headers.get('X-Validate-Token', '').strip()
    if not token:
        # Fallback: some callers may still use query param during migration
        token = request.args.get('token', '').strip()
    if not token:
        return jsonify({'error': 'token required'}), 400

    now_utc = datetime.now(timezone.utc)
    with _sessions_lock:
        session = _shared_sessions.get(token)

    if not session:
        return jsonify({'error': 'invalid token'}), 401

    # Check expiry — parse properly to avoid "Z" vs "+00:00" string comparison bugs
    expires_at_str = session.get('expires_at', '')
    if expires_at_str:
        try:
            exp = datetime.fromisoformat(expires_at_str.replace('Z', '+00:00'))
            if now_utc >= exp:
                with _sessions_lock:
                    _shared_sessions.pop(token, None)
                return jsonify({'error': 'token expired'}), 401
        except (ValueError, TypeError):
            pass  # unparseable expiry → treat as no expiry

    return jsonify(session)




@app.route('/api/scythe/authority/summary', methods=['GET'])
def authority_summary():
    """Aggregate authority state for all instances (best effort)."""
    with _registry_lock:
        snapshot = []
        for iid, inst in _instances.items():
            snapshot.append({
                'id': iid,
                'name': inst.get('name', iid),
                'port': inst.get('port'),
                'status': inst.get('status', 'unknown'),
                'authority': inst.get('authority'),
            })
    return jsonify({'instances': snapshot, 'count': len(snapshot)})


# ---------------------------------------------------------------------------
# Unified Authentication & Wallet Routes (Transitioned to User)
# ---------------------------------------------------------------------------

@app.route('/api/user/register', methods=['POST'])
@app.route('/api/operator/register', methods=['POST'])
def orchestrator_user_register():
    """Register a new user (FusionAuth aware)"""
    try:
        data = request.get_json() or {}
        callsign = data.get('callsign')
        email = data.get('email')
        password = data.get('password')

        if not all([callsign, email, password]):
            return jsonify({'status': 'error', 'message': 'Missing required fields'}), 400

        # The caller never chooses their own authority (registration_policy.py).
        try:
            role = public_registration_role(data.get('role'))
        except RegistrationRoleError as e:
            return jsonify({'status': 'error', 'message': str(e)}), 400

        # 1. Try FusionAuth Register if client is available
        if fa_client:
            user_request = {
                'sendSetPasswordEmail': False,
                'skipVerification': True,
                'user': {
                    'email': email,
                    'password': password,
                    'username': callsign,
                    'firstName': callsign,
                    'data': {
                        'wallet_balance': 0.0,
                        'role': role
                    }
                }
            }
            response = fa_client.create_user(user_request)
            if response.was_successful():
                return jsonify({
                    'status': 'ok',
                    'user': {
                        'user_id': response.success_response.get('user', {}).get('id'),
                        'callsign': callsign,
                        'email': email
                    }
                })
            else:
                return jsonify({'status': 'error', 'message': f'FusionAuth: {response.error_response}'}), 400

        # 2. Fallback to Legacy Operator Manager
        if operator_manager:
            operator = operator_manager.register_operator(
                callsign=callsign, email=email, password=password, role=OperatorRole(role)
            )
            if operator:
                return jsonify({'status': 'ok', 'user': operator.to_dict()})
            return jsonify({'status': 'error', 'message': 'Registration failed - user exists'}), 409

        return jsonify({'status': 'error', 'message': 'User management unavailable'}), 503
    except Exception as e:
        log.error(f"Registration error: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/api/user/login', methods=['POST'])
@app.route('/api/operator/login', methods=['POST'])
def orchestrator_user_login():
    """Authenticate user and create global session (FusionAuth aware)"""
    try:
        data = request.get_json() or {}
        callsign = data.get('callsign')
        password = data.get('password')

        if not all([callsign, password]):
            return jsonify({'status': 'error', 'message': 'Missing callsign or password'}), 400

        # 1. Try FusionAuth Login if client is available
        if fa_client:
            login_request = {
                'loginId': callsign,
                'password': password
                # 'applicationId': ... # Optional if only one app
            }
            response = fa_client.login(login_request)
            if response.was_successful():
                fa_user = response.success_response.get('user', {})
                token = response.success_response.get('token') # This is the JWT

                # FusionAuth answers 242 (another 2xx, so was_successful() is true) when the user has two-factor
                # enrolled: that response carries a twoFactorId and no token. It is not a login. The two-factor
                # routes are switched off (totp_gate.py), so refuse it plainly rather than hand back a session
                # with no token. Any success that carries no token is refused the same way.
                if getattr(response, 'status', None) == 242 or not token:
                    two_factor = getattr(response, 'status', None) == 242 or bool(response.success_response.get('twoFactorId'))
                    message = ('This account requires two-factor authentication, which is not available here yet'
                               if two_factor else 'Login did not return a session')
                    return jsonify({'status': 'error', 'message': message, 'two_factor_required': two_factor}), 401

                # Sync balance to local DB if needed (or just use FusionAuth data)
                user_id = fa_user.get('id')

                return jsonify({
                    'status': 'ok',
                    'session': {'session_token': token, 'expires_at': ''},
                    'user': {
                        'user_id': user_id,
                        'callsign': fa_user.get('firstName') or fa_user.get('username') or callsign,
                        'wallet_balance': fa_user.get('data', {}).get('wallet_balance', 0.0)
                    }
                })

        # 2. Fallback to Legacy Operator Manager
        if operator_manager:
            session = operator_manager.authenticate(callsign, password)
            if session:
                operator = operator_manager.get_operator(session.operator_id)
                with _sessions_lock:
                    _shared_sessions[session.session_token] = {
                        'instance_id': 'orchestrator',
                        'operator_id': session.operator_id,
                        'expires_at': session.expires_at,
                    }
                return jsonify({
                    'status': 'ok',
                    'session': session.to_dict(),
                    'user': operator.to_dict() if operator else None
                })
            else:
                log.debug(f"Operator login failed for {callsign} (operator_manager.authenticate returned None)")
        else:
            log.warning("Operator Manager not available for login fallback")

        return jsonify({'status': 'error', 'message': 'Invalid credentials'}), 401
    except Exception as e:
        log.error(f"Login error: {e}", exc_info=True)
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/api/user/session', methods=['GET'])
@app.route('/api/operator/session', methods=['GET'])
def orchestrator_user_session():
    """Get current session info (JWT Validated)"""
    try:
        token = request.headers.get('X-Session-Token') or request.args.get('token')
        if not token:
            return jsonify({'status': 'error', 'message': 'No token provided'}), 400

        jwt_data = validate_jwt(token)
        if jwt_data and jwt_data.get('valid'):
            # Token is valid, return info
            return jsonify({
                'status': 'ok',
                'session': {'token': token},
                'user': {
                    'user_id': jwt_data.get('userId'),
                    'callsign': jwt_data.get('firstName') or jwt_data.get('sub') or 'Operator'
                }
            })
        return jsonify({'status': 'error', 'message': 'Invalid or expired session'}), 401
    except Exception as e:
        log.error(f"Session info error: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/api/operator/issue-bootstrap', methods=['POST'])
def orchestrator_issue_bootstrap():
    """Generate a one-time bootstrap token for instance identity handoff."""
    try:
        token = request.headers.get('X-Session-Token') or request.args.get('token')
        data = request.get_json(silent=True) or {}
        instance_id = data.get('instance_id')

        if not token or not instance_id:
            return jsonify({'status': 'error', 'message': 'Missing session or instance_id'}), 400

        jwt_data = validate_jwt(token)
        if not jwt_data or not jwt_data.get('valid'):
            return jsonify({'status': 'error', 'message': 'Invalid session'}), 401

        user_id = jwt_data.get('userId')
        if not user_id:
            return jsonify({'status': 'error', 'message': 'Session missing operator ID'}), 401

        if not operator_manager:
            return jsonify({'status': 'error', 'message': 'Operator Manager not available'}), 503

        now = int(time.time())
        payload = {
            "sub": user_id,
            "instance_id": instance_id,
            "iss": "scythe-orchestrator",
            "aud": "scythe-instance",
            "iat": now,
            "exp": now + 300,
            "scope": "bootstrap",
            # A display name only: the instance never takes a role from this token.
            "preferred_username": _operator_display_name(jwt_data),
        }
        bootstrap_token = jwt.encode(payload, _INTERNAL_TOKEN, algorithm="HS256")

        return jsonify({
            'status': 'ok',
            'bootstrap_token': bootstrap_token,
            'expires_in': 300
        })
    except Exception as e:
        log.error(f"Error issuing bootstrap token: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/api/user/wallet', methods=['GET'])
@app.route('/api/operator/wallet', methods=['GET'])
def orchestrator_user_wallet_balance():
    """Get user wallet balance from FusionAuth"""
    token = request.headers.get('X-Session-Token')
    if not token:
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401

    jwt_data = validate_jwt(token)
    if not jwt_data or not jwt_data.get('valid'):
        return jsonify({'status': 'error', 'message': 'Invalid session'}), 401

    user_id = jwt_data.get('userId')
    balance = get_user_wallet_balance(user_id)
    return jsonify({'status': 'ok', 'balance': balance})


@app.route('/api/user/wallet/add-funds', methods=['POST'])
@app.route('/api/operator/wallet/add-funds', methods=['POST'])
def orchestrator_user_wallet_add_funds():
    """Add funds to user wallet in FusionAuth"""
    token = request.headers.get('X-Session-Token')
    if not token:
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401

    jwt_data = validate_jwt(token)
    if not jwt_data or not jwt_data.get('valid'):
        return jsonify({'status': 'error', 'message': 'Invalid session'}), 401

    user_id = jwt_data.get('userId')
    data = request.get_json() or {}
    amount = float(data.get('amount', 0))

    current_balance = get_user_wallet_balance(user_id)
    new_balance = current_balance + amount

    if update_user_wallet_balance(user_id, new_balance):
        log.info(f"Wallet: Added ${amount} to {user_id}. New balance: ${new_balance}")
        return jsonify({
            'status': 'ok',
            'message': f'Successfully added ${amount:.2f}',
            'new_balance': new_balance
        })
    return jsonify({'status': 'error', 'message': 'Failed to update wallet'}), 400


@app.route('/api/operator/update', methods=['PUT'])
def orchestrator_user_update():
    """Update user profile (callsign, email, etc.) - JWT Validated"""
    token = request.headers.get('X-Session-Token') or request.args.get('token')
    if not token:
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401

    jwt_data = validate_jwt(token)
    if not jwt_data or not jwt_data.get('valid'):
        return jsonify({'status': 'error', 'message': 'Invalid session'}), 401

    user_id = jwt_data.get('userId')
    data = request.get_json() or {}
    new_callsign = data.get('callsign')
    new_email = data.get('email')

    if not new_callsign or not new_email:
        return jsonify({'status': 'error', 'message': 'Callsign and email are required'}), 400

    try:
        if fa_client:
            # Update via FusionAuth
            user_request = {
                'user': {
                    'email': new_email,
                    'username': new_callsign,
                    'firstName': new_callsign
                }
            }
            response = fa_client.patch_user(user_id, user_request)
            if response.was_successful():
                return jsonify({
                    'status': 'ok',
                    'message': 'Profile updated successfully',
                    'user': {
                        'user_id': user_id,
                        'callsign': new_callsign,
                        'email': new_email
                    }
                })
            else:
                return jsonify({'status': 'error', 'message': f'FusionAuth: {response.error_response}'}), 400

        if operator_manager:
            # Update via Legacy Operator Manager
            operator = operator_manager.get_operator(user_id)
            if operator:
                operator.callsign = new_callsign
                operator.email = new_email
                operator_manager.save_operator(operator)
                return jsonify({
                    'status': 'ok',
                    'message': 'Profile updated successfully',
                    'user': operator.to_dict()
                })

        return jsonify({'status': 'error', 'message': 'User not found'}), 404
    except Exception as e:
        log.error(f"User update error: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500


# =========================================================================
# TOTP TWO-FACTOR AUTHENTICATION
# =========================================================================
from totp_gate import install_totp_gate
install_totp_gate(app)


@app.route('/api/operator/totp/setup', methods=['POST'])
def orchestrator_totp_setup():
    """Generate TOTP secret for user setup"""
    try:
        import pyotp
        import qrcode
        import io
        import base64
        import json as _json

        token = request.headers.get('X-Session-Token') or request.args.get('token')
        if not token:
            return jsonify({'status': 'error', 'message': 'No session token provided'}), 401

        jwt_data = validate_jwt(token)
        if not jwt_data or not jwt_data.get('valid'):
            return jsonify({'status': 'error', 'message': 'Invalid session'}), 401

        # Generate TOTP secret
        secret = pyotp.random_base32()

        # Create provisioning URI for QR code
        user_email = jwt_data.get('email') or 'operator'
        totp = pyotp.TOTP(secret)
        provisioning_uri = totp.provisioning_uri(
            name=user_email,
            issuer_name='RF SCYTHE'
        )

        # Generate QR code image
        qr = qrcode.QRCode(version=1, box_size=10, border=4)
        qr.add_data(provisioning_uri)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")

        # Convert to base64
        img_buffer = io.BytesIO()
        img.save(img_buffer, format='PNG')
        img_str = base64.b64encode(img_buffer.getvalue()).decode()

        return jsonify({
            'status': 'ok',
            'secret': secret,
            'qr_code_url': f'data:image/png;base64,{img_str}',
            'provisioning_uri': provisioning_uri
        })
    except Exception as e:
        log.error(f"TOTP setup error: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/api/operator/totp/enable', methods=['POST'])
def orchestrator_totp_enable():
    """Enable TOTP with verification code"""
    try:
        import pyotp

        token = request.headers.get('X-Session-Token') or request.args.get('token')
        if not token:
            return jsonify({'status': 'error', 'message': 'No session token provided'}), 401

        jwt_data = validate_jwt(token)
        if not jwt_data or not jwt_data.get('valid'):
            return jsonify({'status': 'error', 'message': 'Invalid session'}), 401

        data = request.get_json() or {}
        secret = data.get('secret')
        code = data.get('code')

        if not secret or not code:
            return jsonify({'status': 'error', 'message': 'Missing secret or code'}), 400

        # Verify TOTP code
        totp = pyotp.TOTP(secret)
        if not totp.verify(code):
            return jsonify({'status': 'error', 'message': 'Invalid TOTP code'}), 401

        # Store TOTP secret for user
        user_id = jwt_data.get('userId')
        if operator_manager:
            operator = operator_manager.get_operator(user_id)
            if operator:
                operator.data = operator.data or {}
                operator.data['totp_enabled'] = True
                operator.data['totp_secret'] = secret
                operator_manager.save_operator(operator)

        return jsonify({
            'status': 'ok',
            'message': 'TOTP enabled successfully'
        })
    except Exception as e:
        log.error(f"TOTP enable error: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/api/operator/totp/verify', methods=['POST'])
def orchestrator_totp_verify():
    """Verify TOTP code during login"""
    try:
        import pyotp

        data = request.get_json() or {}
        callsign = data.get('callsign')
        totp_code = data.get('totp_code')

        if not callsign or not totp_code:
            return jsonify({'status': 'error', 'message': 'Missing callsign or TOTP code'}), 400

        # Get operator and verify TOTP
        if operator_manager:
            operator = operator_manager.get_operator_by_callsign(callsign) if hasattr(operator_manager, 'get_operator_by_callsign') else None
            if not operator:
                # Try to get by username through legacy manager
                all_ops = operator_manager.list_operators() if hasattr(operator_manager, 'list_operators') else []
                operator = next((op for op in all_ops if op.callsign == callsign), None)

            if operator:
                totp_secret = operator.data.get('totp_secret') if operator.data else None
                if totp_secret:
                    totp = pyotp.TOTP(totp_secret)
                    if totp.verify(totp_code):
                        # Create session
                        session = operator_manager.authenticate(callsign, operator.password_hash)
                        if session:
                            with _sessions_lock:
                                _shared_sessions[session.session_token] = {
                                    'instance_id': 'orchestrator',
                                    'operator_id': session.operator_id,
                                    'expires_at': session.expires_at,
                                }
                            return jsonify({
                                'status': 'ok',
                                'session': session.to_dict(),
                                'operator': operator.to_dict()
                            })

        return jsonify({'status': 'error', 'message': 'Invalid TOTP code'}), 401
    except Exception as e:
        log.error(f"TOTP verify error: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/api/operator/totp/status', methods=['GET'])
def orchestrator_totp_status():
    """Get TOTP status for current user"""
    try:
        token = request.headers.get('X-Session-Token') or request.args.get('token')
        if not token:
            return jsonify({'status': 'error', 'message': 'No session token provided'}), 401

        jwt_data = validate_jwt(token)
        if not jwt_data or not jwt_data.get('valid'):
            return jsonify({'status': 'error', 'message': 'Invalid session'}), 401

        # Check TOTP status
        totp_enabled = False
        user_id = jwt_data.get('userId')

        if not user_id:
             return jsonify({'status': 'error', 'message': 'Session missing operator ID'}), 401

        if operator_manager:
            operator = operator_manager.get_operator(user_id)
            if operator and hasattr(operator, 'data') and operator.data:
                totp_enabled = operator.data.get('totp_enabled', False)

        return jsonify({
            'status': 'ok',
            'totp_enabled': totp_enabled
        })
    except Exception as e:
        log.error(f"TOTP status error: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/api/debug/operators', methods=['GET'])
def debug_operators():
    """Debug endpoint: list all operators in the database."""
    if not operator_manager:
        return jsonify({'status': 'error', 'message': 'Operator Manager not available'}), 503

    try:
        operators_list = []
        for op_id, op in operator_manager.operators.items():
            operators_list.append({
                'operator_id': op_id,
                'callsign': op.callsign,
                'email': op.email,
                'role': op.role.value if hasattr(op.role, 'value') else str(op.role),
                'created_at': op.created_at,
                'last_active': op.last_active
            })

        return jsonify({
            'status': 'ok',
            'operator_count': len(operators_list),
            'operators': operators_list
        })
    except Exception as e:
        log.error(f"Debug operators error: {e}", exc_info=True)
        return jsonify({'status': 'error', 'message': str(e)}), 500


# ---------------------------------------------------------------------------
# TAK / ATAK integration passthrough routes
# ---------------------------------------------------------------------------

def _get_primary_instance_port() -> int | None:
    """Return the port of the healthy/starting instance with the most nodes."""
    with _registry_lock:
        running = [v for v in _instances.values()
                   if v.get('status') in {'running', 'ready', 'starting'} and v.get('port')]
    if not running:
        return None
    best = max(running, key=lambda i: i.get('info', {}).get('node_count', 0))
    return best.get('port')


def _proxy_get(instance_port: int, path: str, timeout: int = 5):
    """Forward a GET request to a scythe instance and return the JSON response."""
    import urllib.request as _ureq
    url = f"http://127.0.0.1:{instance_port}{path}"
    started = time.monotonic()
    try:
        req = _ureq.Request(url, headers={'X-Internal-Token': _INTERNAL_TOKEN})
        with _ureq.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except Exception as exc:
        log.warning('[proxy] GET child :%s %s failed after %.2fs: %s',
                    instance_port, path.split('?', 1)[0], time.monotonic() - started,
                    type(exc).__name__)
        return None


@app.route('/api/recon/entities', methods=['GET'])
def orchestrator_recon_entities():
    """Passthrough: proxy /api/recon/entities from the primary active instance.
    Used by tak_cot_relay.py and the ATAK plugin to fetch entity data from a
    stable URL (orchestrator) without needing to know the dynamic instance port.
    """
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'error', 'message': 'No active SCYTHE instance', 'entities': [], 'entity_count': 0}), 503

    data = _proxy_get(port, '/api/recon/entities')
    if data is None:
        return jsonify({'status': 'error', 'message': f'Instance on port {port} unreachable', 'entities': [], 'entity_count': 0}), 502

    return jsonify(data)


@app.route('/api/graphops/selection/graph', methods=['GET'])
def orchestrator_graphops_selection_graph():
    """Proxy the bounded, revision-pinned Clarktech graph selection snapshot."""
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'empty', 'message': 'No active SCYTHE graph instance',
                        'graphRevision': 'graph-empty', 'nodes': [], 'edges': [],
                        'nodeCount': 0, 'edgeCount': 0,
                        'detectedNodeCount': 0, 'detectedEdgeCount': 0,
                        'displayedNodeCount': 0, 'displayedEdgeCount': 0,
                        'bounded': True}), 200
    try:
        node_limit = min(max(int(request.args.get('node_limit', 200)), 1), 500)
        edge_limit = min(max(int(request.args.get('edge_limit', 300)), 1), 1000)
    except (TypeError, ValueError):
        return jsonify({'status': 'error', 'message': 'node_limit and edge_limit must be integers',
                        'nodes': [], 'edges': [], 'bounded': True}), 400
    from urllib.parse import urlencode
    focus_id = str(request.args.get('focus_id', ''))[:256]
    mission_id = str(request.args.get('mission_id', ''))[:256]
    query = "?" + urlencode({'node_limit': node_limit, 'edge_limit': edge_limit,
                              **({'focus_id': focus_id} if focus_id else {}),
                              **({'mission_id': mission_id} if mission_id else {})})
    data = _proxy_get(port, '/api/graphops/selection/graph' + query, timeout=15)
    if data is None:
        return jsonify({'status': 'unavailable', 'message': 'Graph instance unreachable',
                        'nodes': [], 'edges': [], 'bounded': True}), 502
    return jsonify(data)


# ---------------------------------------------------------------------------
# Hypergraph Bundle V2 export jobs (bounded live viewport). Read-only on the graph; the artifact is the only side effect.
# ---------------------------------------------------------------------------
from flask import send_file as _send_file
_BUNDLE_SERVICE = None
_BUNDLE_SERVICE_LOCK = threading.Lock()


def _bundle_instance_port(instance_id):
    with _registry_lock:
        entry = _instances.get(instance_id)
        if entry and entry.get('status') in {'running', 'ready'} and entry.get('port'):
            return entry['port']
    return None


def _bundle_resolve_instance(explicit=None):
    """The instance a bundle request is about, always a concrete id. A named instance must be running; with none named the primary (the instance with the most
    nodes, the same rule every other orchestrator endpoint uses) is pinned by id so the job and its cache entry are tied to it."""
    from bundle_jobs import BundleError, INSTANCE_RE
    explicit = str(explicit or '').strip()
    if explicit:
        if not INSTANCE_RE.match(explicit):
            raise BundleError('instance must look like scythe-xxxxxxxx')
        if not _bundle_instance_port(explicit):
            raise BundleError('instance %s is not running' % explicit)
        return explicit
    with _registry_lock:
        running = [(k, v) for k, v in _instances.items() if v.get('status') in {'running', 'ready', 'starting'} and v.get('port')]
    if not running:
        raise BundleError('no SCYTHE instance is running')
    return max(running, key=lambda kv: (kv[1].get('info') or {}).get('node_count', 0))[0]


def _bundle_fetch_text(path, timeout, instance=None):
    """GET a path on a SCYTHE instance (the named one, else the primary) and return (exact response text, status). GET only."""
    import urllib.error as _uerr
    import urllib.request as _ureq
    port = _bundle_instance_port(instance) if instance else _get_primary_instance_port()
    if not port:
        raise RuntimeError('instance not available')
    req = _ureq.Request(f'http://127.0.0.1:{port}{path}', headers={'X-Internal-Token': _INTERNAL_TOKEN})
    try:
        with _ureq.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode('utf-8'), resp.status
    except _uerr.HTTPError as exc:
        return exc.read().decode('utf-8', 'replace'), exc.code


def _bundle_service():
    global _BUNDLE_SERVICE
    with _BUNDLE_SERVICE_LOCK:
        if _BUNDLE_SERVICE is None:
            from bundle_jobs import BundleJobService, InstanceCapture
            root = os.environ.get('SCYTHE_BUNDLE_DIR') or str(_SCRIPT_DIR / 'bundle_artifacts')
            vendor = os.environ.get('SCYTHE_BUNDLE_VENDOR_DIR') or os.path.expanduser('~/.cache/scythe_bundle_vendor')
            _BUNDLE_SERVICE = BundleJobService(root, repo_dir=str(_SCRIPT_DIR), capture=InstanceCapture(_bundle_fetch_text), vendor_dir=vendor)
        return _BUNDLE_SERVICE


def _bundle_params_from_query(instance_id=None):
    args = request.args
    params = {'profile': args.get('profile', 'viewport'), 'instance': _bundle_resolve_instance(instance_id or args.get('instance')), 'nodeLimit': args.get('node_limit', 500), 'edgeLimit': args.get('edge_limit', 1000),
              'focusId': args.get('focus_id', ''), 'includeInfrastructure': args.get('include_infrastructure') == '1'}
    if params['profile'] == 'investigation':      # the same criteria the job POST carries, so the cache lookup normalizes to the identical identity
        params.update({'query': args.get('query', ''), 'protocol': args.get('protocol', ''), 'depth': args.get('depth', 1),
                       'start': args.get('start'), 'end': args.get('end')})
    return params


def _bundle_in_scope(recorded_params, instance_id):
    """A path-scoped request (/scythe/i/<id>/api/bundles/...) may only touch jobs and artifacts built from that instance."""
    return not instance_id or (recorded_params or {}).get('instance') == instance_id


def _bundle_error(exc, status=400):
    return jsonify({'error': str(exc)}), status


def _bundle_requester():
    return 'loopback' if _is_direct_local_request() else 'bearer'


@app.route('/api/bundles/cache', methods=['GET'])
@app.route('/scythe/i/<instance_id>/api/bundles/cache', methods=['GET'])
def bundles_cache(instance_id=None):
    """Discover cached artifacts matching the request, with an honest statement of how current each is."""
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    from bundle_jobs import BundleError
    try:
        return jsonify(_bundle_service().lookup(_bundle_params_from_query(instance_id), request.args.get('revision') or None))
    except BundleError as exc:
        return _bundle_error(exc)


@app.route('/api/bundles/jobs', methods=['POST'])
@app.route('/scythe/i/<instance_id>/api/bundles/jobs', methods=['POST'])
def bundles_create_job(instance_id=None):
    """Create or join an export job, or answer from a current cached artifact (reuse=false forces a fresh build)."""
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    from bundle_jobs import BundleError
    body = request.get_json(silent=True) or {}
    try:
        body = {**body, 'instance': _bundle_resolve_instance(instance_id or body.get('instance'))}
        result = _bundle_service().submit(body, requester=_bundle_requester(), reuse=body.get('reuse', True) is not False,
                                          revision=str(body['revision']) if body.get('revision') else None)
    except BundleError as exc:
        return _bundle_error(exc)
    return jsonify(result), (200 if result['outcome'] == 'cached' else 202)


@app.route('/api/bundles/jobs/<job_id>', methods=['GET'])
@app.route('/scythe/i/<instance_id>/api/bundles/jobs/<job_id>', methods=['GET'])
def bundles_job(job_id, instance_id=None):
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    from bundle_jobs import BundleError
    try:
        view = _bundle_service().get(job_id)
        if not _bundle_in_scope(view.get('params'), instance_id):
            raise BundleError('unknown job')
        return jsonify(view)
    except BundleError as exc:
        return _bundle_error(exc, 404)


@app.route('/api/bundles/jobs/<job_id>/events', methods=['GET'])
@app.route('/scythe/i/<instance_id>/api/bundles/jobs/<job_id>/events', methods=['GET'])
def bundles_job_events(job_id, instance_id=None):
    """Server-sent progress. Sends the job view whenever it changes and ends when the job does (bounded to 15 minutes)."""
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    from bundle_jobs import BundleError, TERMINAL
    service = _bundle_service()
    try:
        if not _bundle_in_scope(service.get(job_id).get('params'), instance_id):
            raise BundleError('unknown job')
    except BundleError as exc:
        return _bundle_error(exc, 404)

    def stream():
        last, deadline = None, time.monotonic() + 900
        while time.monotonic() < deadline:
            view = service.get(job_id)
            frame = json.dumps(view, sort_keys=True)
            if frame != last:
                yield f'data: {frame}\n\n'
                last = frame
            if view['state'] in TERMINAL:
                return
            time.sleep(0.5)
    return _FlaskResponse(stream(), mimetype='text/event-stream', headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})


@app.route('/api/bundles/jobs/<job_id>/cancel', methods=['POST'])
@app.route('/scythe/i/<instance_id>/api/bundles/jobs/<job_id>/cancel', methods=['POST'])
def bundles_cancel(job_id, instance_id=None):
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    from bundle_jobs import BundleError
    try:
        if not _bundle_in_scope(_bundle_service().get(job_id).get('params'), instance_id):
            raise BundleError('unknown job')
        return jsonify(_bundle_service().cancel(job_id, requester=_bundle_requester()))
    except BundleError as exc:
        return _bundle_error(exc, 404)


@app.route('/api/bundles/artifacts/<artifact_id>', methods=['GET'])
@app.route('/scythe/i/<instance_id>/api/bundles/artifacts/<artifact_id>', methods=['GET'])
def bundles_artifact(artifact_id, instance_id=None):
    """Download a bundle after re-verifying its stored bytes against the recorded SHA-256."""
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    from bundle_jobs import BundleError
    try:
        path, meta = _bundle_service().open_artifact(artifact_id)
        if not _bundle_in_scope(meta.get('params'), instance_id):
            raise BundleError('unknown artifact')
    except BundleError as exc:
        return _bundle_error(exc, 404)
    resp = _send_file(path, mimetype='text/html', as_attachment=True, download_name=f"hypergraph-bundle-v2-{meta['graphRevision']}.html".replace('/', '-'))
    resp.headers['X-Bundle-SHA256'] = meta['sha256']
    resp.headers['X-Bundle-Graph-Revision'] = str(meta['graphRevision'])
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@app.route('/api/graphops/infrastructure/snapshot', methods=['GET'])
def orchestrator_graphops_infrastructure_snapshot():
    """Proxy the evidence-partitioned infrastructure projection."""
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'empty', 'schemaVersion': 'graphops.infrastructure.v1',
                        'graphRevision': 'graph-empty', 'domains': [], 'observedFlows': [],
                        'modeledPathCandidates': [], 'bounded': True}), 200
    try:
        node_limit = min(max(int(request.args.get('node_limit', 500)), 1), 500)
        edge_limit = min(max(int(request.args.get('edge_limit', 1000)), 1), 1000)
    except (TypeError, ValueError):
        return jsonify({'status': 'error', 'message': 'node_limit and edge_limit must be integers',
                        'domains': [], 'observedFlows': [], 'bounded': True}), 400
    from urllib.parse import urlencode
    focus_id = str(request.args.get('focus_id', ''))[:256]
    query = '?' + urlencode({'node_limit': node_limit, 'edge_limit': edge_limit,
                              **({'focus_id': focus_id} if focus_id else {}),
                              **({key: request.args[key] for key in ('since', 'until', 'contradiction_limit')
                                  if request.args.get(key)})})
    data = _proxy_get(port, '/api/graphops/infrastructure/snapshot' + query, timeout=90)
    if data is None:
        return jsonify({'status': 'unavailable', 'message': 'Graph instance unreachable',
                        'domains': [], 'observedFlows': [], 'bounded': True}), 502
    return jsonify(data)


@app.route('/api/graphops/infrastructure/peeringdb/v1/snapshot', methods=['GET'])
def orchestrator_graphops_peeringdb_snapshot():
    """Proxy the ASN-bounded, versioned PeeringDB evidence cache."""
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'empty', 'schemaVersion': 'graphops.peeringdb.v1',
                        'networks': [], 'ixMemberships': [], 'facilities': [], 'bounded': True}), 200
    refresh = '1' if request.args.get('refresh') == '1' else '0'
    data = _proxy_get(port, '/api/graphops/infrastructure/peeringdb/v1/snapshot?refresh=' + refresh,
                      timeout=90)
    if data is None:
        return jsonify({'status': 'unavailable', 'networks': [], 'bounded': True}), 502
    return jsonify(data)


@app.route('/api/graphops/infrastructure/control-plane/v1/snapshot', methods=['GET'])
def orchestrator_graphops_control_plane_snapshot():
    """Proxy bounded RIS Live observations without exposing a firehose."""
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'empty', 'schemaVersion': 'graphops.ris-live.v1',
                        'controlPlanePaths': [], 'bounded': True}), 200
    allowed = {'since', 'until', 'limit'}
    if set(request.args) - allowed:
        return jsonify({'status': 'error', 'message': 'unknown control-plane query parameter'}), 400
    from urllib.parse import urlencode
    query = '?' + urlencode({key: request.args[key] for key in allowed if request.args.get(key)})
    data = _proxy_get(port, '/api/graphops/infrastructure/control-plane/v1/snapshot' + query,
                      timeout=15)
    if data is None:
        return jsonify({'status': 'unavailable', 'controlPlanePaths': [], 'bounded': True}), 502
    return jsonify(data)


@app.route('/api/graphops/infrastructure/contradictions/v1', methods=['GET'])
def orchestrator_graphops_infrastructure_contradictions():
    """Proxy bounded, unresolved cross-layer infrastructure findings."""
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'empty', 'schemaVersion': 'graphops.infrastructure-contradictions.v1',
                        'findings': [], 'changes': [], 'bounded': True}), 200
    allowed = {'since', 'until', 'limit'}
    if set(request.args) - allowed:
        return jsonify({'status': 'error', 'message': 'unknown contradiction query parameter'}), 400
    from urllib.parse import urlencode
    query = '?' + urlencode({key: request.args[key] for key in allowed if request.args.get(key)})
    data = _proxy_get(port, '/api/graphops/infrastructure/contradictions/v1' + query, timeout=90)
    if data is None:
        return jsonify({'status': 'unavailable', 'findings': [], 'changes': [], 'bounded': True}), 502
    return jsonify(data)


@app.route('/api/graphops/explorer', methods=['GET'])
def orchestrator_graphops_explorer():
    """Proxy the bounded current-graph explorer without widening live polling."""
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    allowed = {'q', 'protocol', 'start', 'end', 'focus_id', 'depth', 'node_limit',
               'edge_limit', 'node_offset', 'edge_offset'}
    unknown = set(request.args) - allowed
    if unknown:
        return jsonify({'status': 'refused',
                        'error': f'unknown explorer fields: {", ".join(sorted(unknown))}'}), 400
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'unavailable', 'error': 'No active SCYTHE graph instance',
                        'nodes': [], 'edges': [], 'bounded': True}), 503
    from urllib.parse import urlencode
    query = urlencode([(key, value) for key in sorted(request.args) for value in request.args.getlist(key)])
    data = _proxy_get(port, '/api/graphops/explorer' + (f'?{query}' if query else ''), timeout=12)
    if data is None:
        return jsonify({'status': 'unavailable', 'error': 'Graph explorer unavailable',
                        'nodes': [], 'edges': [], 'bounded': True}), 502
    return jsonify(data)


_GRAPHOPS_WORKBENCH_PANELS = frozenset({'autopilot', 'semantic', 'spectrum', 'events'})


def _bounded_workbench_value(value, *, depth=0):
    """Keep observational MCP results suitable for an operator-facing panel."""
    if depth >= 6:
        return '[DEPTH BOUNDED]'
    if isinstance(value, dict):
        items = list(value.items())[:64]
        bounded = {str(key)[:128]: _bounded_workbench_value(item, depth=depth + 1)
                   for key, item in items}
        if len(value) > len(items):
            bounded['_fields_omitted'] = len(value) - len(items)
        return bounded
    if isinstance(value, (list, tuple)):
        bounded = [_bounded_workbench_value(item, depth=depth + 1) for item in value[:50]]
        if len(value) > len(bounded):
            bounded.append({'_items_omitted': len(value) - len(bounded)})
        return bounded
    if isinstance(value, str):
        return value[:4096]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:4096]


def _workbench_mcp_result(response):
    """Normalize direct-registry and ToolDef MCP result envelopes."""
    if not isinstance(response, dict):
        raise RuntimeError('MCP response is unavailable')
    if response.get('error'):
        error = response['error']
        raise RuntimeError(str(error.get('message') if isinstance(error, dict) else error))
    result = response.get('result')
    if isinstance(result, dict) and isinstance(result.get('content'), list):
        texts = [item.get('text', '') for item in result['content']
                 if isinstance(item, dict) and item.get('type') == 'text']
        if texts:
            try:
                result = json.loads('\n'.join(texts))
            except json.JSONDecodeError:
                result = {'text': '\n'.join(texts)}
    return _bounded_workbench_value(result)


def _workbench_mcp_call(port, name, arguments):
    response = _proxy_post(port, '/mcp', {
        'jsonrpc': '2.0', 'id': f'workbench-{name}', 'method': 'tools/call',
        'params': {'name': name, 'arguments': arguments},
    }, timeout=12)
    return _workbench_mcp_result(response)


@app.route('/api/graphops/workbench', methods=['POST'])
def orchestrator_graphops_workbench():
    """Return one bounded, read-only contextual projection of MCP capabilities.

    This is deliberately not a general MCP proxy. The browser chooses a panel;
    the server owns the exact allow-listed tools and arguments. Mutating tools
    are described as proposals but cannot be called through this endpoint.
    """
    if not _graphops_directive_authorized():
        return jsonify({'status': 'refused', 'error': 'Authentication required'}), 401
    payload = request.get_json(silent=True) or {}
    unknown = set(payload) - {'panel', 'selection'}
    if unknown:
        return jsonify({'status': 'refused',
                        'error': f'unknown workbench fields: {", ".join(sorted(unknown))}'}), 400
    panel = str(payload.get('panel', '')).lower()
    if panel not in _GRAPHOPS_WORKBENCH_PANELS:
        return jsonify({'status': 'refused', 'error': 'unsupported workbench panel'}), 400
    selection = payload.get('selection') or {}
    if not isinstance(selection, dict):
        return jsonify({'status': 'refused', 'error': 'selection must be an object'}), 400
    selection_unknown = set(selection) - {'kind', 'entityId', 'graphRevision', 'observedAt'}
    if selection_unknown:
        return jsonify({'status': 'refused', 'error': 'unknown selection fields'}), 400
    entity_id = str(selection.get('entityId', ''))[:256]
    revision = str(selection.get('graphRevision', ''))[:128]
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'unavailable', 'panel': panel,
                        'error': 'No active SCYTHE graph instance', 'records': [],
                        'bounded': True, 'readOnly': True}), 503

    now = time.time()
    calls = {
        'autopilot': [
            ('graphops_autopilot_status', {}),
            ('graphops_suggestion_queue', {}),
            ('graphops_observation_log', {}),
        ],
        'semantic': [
            ('get_semantic_clusters', {'n_clusters': 5}),
        ],
        'spectrum': [
            ('rf_bridge_status', {}),
            ('rf_spectrum_snapshot', {'include_bins': False}),
            ('rf_observations_query', {'since': now - 300, 'limit': 25}),
            ('rf_sparse_status', {}),
            ('rf_sparse_supports_query', {'limit': 12}),
        ],
        'events': [
            ('get_engine_metrics', {}),
            ('query_hot_entities', {'limit': 12}),
            ('query_recent_edges', {'since': now - 60, 'min_weight': 0}),
            *([('get_entity_neighbors', {'entity_id': entity_id, 'limit': 20})]
              if entity_id else []),
        ],
    }[panel]
    records = []
    for tool, arguments in calls:
        try:
            records.append({'tool': tool, 'status': 'ok', 'authority': 'OBSERVATIONAL_MCP',
                            'result': _workbench_mcp_call(port, tool, arguments)})
        except Exception as exc:
            records.append({'tool': tool, 'status': 'unavailable',
                            'authority': 'OBSERVATIONAL_MCP', 'error': str(exc)[:512]})
    if panel == 'semantic' and entity_id:
        clusters = next((record.get('result') for record in records
                         if record['tool'] == 'get_semantic_clusters' and record['status'] == 'ok'), {})
        if isinstance(clusters, dict) and int(clusters.get('total_vectors') or 0) > 0:
            try:
                records.append({'tool': 'search_similar_entities', 'status': 'ok',
                                'authority': 'OBSERVATIONAL_MCP',
                                'result': _workbench_mcp_call(port, 'search_similar_entities',
                                                              {'query': entity_id, 'k': 8})})
            except Exception as exc:
                records.append({'tool': 'search_similar_entities', 'status': 'unavailable',
                                'authority': 'OBSERVATIONAL_MCP', 'error': str(exc)[:512]})

    proposals = {
        'autopilot': [{'tool': 'graphops_submit_feedback', 'boundary': 'ANALYST REVIEW REQUIRED'}],
        'semantic': [{'tool': 'embed_entity', 'boundary': 'EXPLICIT CORPUS ADMISSION REQUIRED'}],
        'spectrum': [
            {'tool': 'rf_tune', 'boundary': 'ORCHESTRATOR APPROVAL REQUIRED'},
            {'tool': 'rf_capture_start', 'boundary': 'ORCHESTRATOR APPROVAL REQUIRED'},
            {'tool': 'rf_capture_stop', 'boundary': 'ORCHESTRATOR APPROVAL REQUIRED'},
        ],
        'events': [
            {'tool': 'ingest_live_event', 'boundary': 'ORCHESTRATOR APPROVAL REQUIRED'},
            {'tool': 'run_tak_ml', 'boundary': 'ORCHESTRATOR APPROVAL REQUIRED'},
        ],
    }[panel]
    return jsonify({
        'status': 'ok' if any(record['status'] == 'ok' for record in records) else 'unavailable',
        'schemaVersion': 'graphops.contextual-workbench.v1', 'panel': panel,
        'selection': {'kind': str(selection.get('kind', ''))[:32], 'entityId': entity_id,
                      'graphRevision': revision,
                      **({'observedAt': selection.get('observedAt')} if selection.get('observedAt') else {})},
        'generatedAt': now, 'records': records, 'proposals': proposals,
        'bounded': True, 'readOnly': True,
        'boundary': ('LIVE OBSERVATIONAL MCP RESULTS; THE SELECTION REVISION IS RETAINED, '
                     'BUT RESULTS ARE NOT HISTORICAL SNAPSHOT CLAIMS; MUTATIONS REQUIRE PROPOSAL REVIEW'),
    })


_HOST_TRACE_CACHE = {}
_HOST_TRACE_CACHE_LOCK = threading.RLock()
_HOST_TRACE_CACHE_TTL_SECONDS = 30

# Conversation evidence outlives the short measurement-reuse cache so an
# operator can inspect a trace before explicitly disclosing it to Cloud.
_HOST_TRACE_EVIDENCE = {}
_HOST_TRACE_EVIDENCE_LOCK = threading.RLock()
_HOST_TRACE_EVIDENCE_TTL_SECONDS = 30 * 60

# A click prepares one bounded flow summary locally. Nothing leaves the server
# until the operator explicitly confirms the full-fidelity Cloud disclosure.
_FLOW_EVIDENCE = {}
_FLOW_EVIDENCE_LOCK = threading.RLock()
_FLOW_EVIDENCE_TTL_SECONDS = 30 * 60

_HOST_LIVENESS_CACHE = {}
_HOST_LIVENESS_CACHE_LOCK = threading.RLock()
_HOST_LIVENESS_CACHE_TTL_SECONDS = 5


def _ping_rtt_ms(output):
    """Extract an RTT from iputils or Windows ping without promoting absence."""
    match = re.search(r'time\s*([=<])\s*([\d.]+)\s*ms', str(output or ''), re.IGNORECASE)
    if not match:
        return None
    value = float(match.group(2))
    return value / 2 if match.group(1) == '<' else value


def _measure_host_liveness(target):
    """Return one bounded ICMP observation, using the WSL host only as fallback."""
    import ipaddress
    address = ipaddress.ip_address(target)
    linux_ping = shutil.which('ping6' if address.version == 6 else 'ping')
    permission_failure = False
    if linux_ping:
        try:
            result = subprocess.run(
                [linux_ping, '-c', '1', '-W', '1', address.compressed],
                capture_output=True, text=True, timeout=3,
            )
            output = (result.stdout or '') + (result.stderr or '')
            if result.returncode == 0:
                return {'state': 'active', 'alive': True, 'rttMs': _ping_rtt_ms(output),
                        'tool': 'iputils-ping', 'evidenceClass': 'MEASURED'}
            normalized = output.lower()
            permission_failure = any(marker in normalized for marker in (
                'operation not permitted', 'permission denied', 'cap_net_raw', 'socket: permission'))
            if not permission_failure:
                return {'state': 'inactive', 'alive': False, 'rttMs': None,
                        'reason': 'NO_ICMP_REPLY', 'tool': 'iputils-ping',
                        'evidenceClass': 'MEASURED'}
        except (OSError, subprocess.TimeoutExpired):
            pass

    # WSL interop provides a real ICMP implementation without granting the
    # long-running Python service raw-socket capabilities.
    windows_ping = Path('/mnt/c/WINDOWS/System32/ping.exe')
    is_wsl = bool(os.environ.get('WSL_INTEROP'))
    if not is_wsl:
        try:
            is_wsl = 'microsoft' in Path('/proc/sys/kernel/osrelease').read_text().lower()
        except OSError:
            is_wsl = False
    if is_wsl and windows_ping.is_file():
        try:
            command = [str(windows_ping), '-n', '1', '-w', '1000']
            if address.version == 6:
                command.append('-6')
            result = subprocess.run(command + [address.compressed], capture_output=True,
                                    text=True, timeout=4)
            output = (result.stdout or '') + (result.stderr or '')
            return {'state': 'active' if result.returncode == 0 else 'inactive',
                    'alive': result.returncode == 0,
                    'rttMs': _ping_rtt_ms(output) if result.returncode == 0 else None,
                    **({'reason': 'NO_ICMP_REPLY'} if result.returncode != 0 else {}),
                    'tool': 'windows-ping-via-wsl', 'evidenceClass': 'MEASURED'}
        except (OSError, subprocess.TimeoutExpired):
            pass
    return {'state': 'unknown', 'alive': None, 'rttMs': None,
            'reason': 'ICMP_PROBE_UNAVAILABLE' if permission_failure else 'PING_UNAVAILABLE',
            'tool': None, 'evidenceClass': 'UNAVAILABLE'}


def _host_trace_target(snapshot, payload):
    """Resolve an IP only from a revision-pinned network_host selection."""
    import ipaddress
    if not isinstance(payload, dict):
        raise ValueError('JSON object required')
    unknown = set(payload) - {'entityId', 'graphRevision', 'maxHops'}
    if unknown:
        raise ValueError(f'unknown host trace fields: {", ".join(sorted(unknown))}')
    entity_id = str(payload.get('entityId') or '')
    revision = str(payload.get('graphRevision') or '')
    if not entity_id or not revision:
        raise ValueError('entityId and graphRevision are required')
    if revision != str(snapshot.get('graphRevision') or ''):
        raise ValueError('graph selection is stale; select the host again')
    node = next((item for item in snapshot.get('nodes', [])
                 if item.get('id') == entity_id), None)
    if not node or str(node.get('kind') or '').lower() != 'network_host':
        raise ValueError('selected entity is not a current network_host')
    value = (node.get('labels') or {}).get('ip')
    if not value and entity_id.startswith('host:'):
        value = entity_id[5:]
    try:
        address = ipaddress.ip_address(str(value or '').strip())
    except ValueError as exc:
        raise ValueError('selected host has no valid IP address') from exc
    if address.is_multicast or address.is_unspecified:
        raise ValueError('multicast and unspecified hosts cannot be traced')
    try:
        max_hops = min(max(int(payload.get('maxHops', 20)), 5), 30)
    except (TypeError, ValueError) as exc:
        raise ValueError('maxHops must be an integer from 5 through 30') from exc
    return address.compressed, max_hops


@app.route('/api/graphops/host-liveness', methods=['POST'])
def orchestrator_graphops_host_liveness():
    """Measure one revision-pinned host for bounded round-robin visualization."""
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({'status': 'refused', 'error': 'JSON object required'}), 400
    unknown = set(payload) - {'entityId', 'graphRevision'}
    if unknown or not payload.get('entityId') or not payload.get('graphRevision'):
        message = ('entityId and graphRevision are required' if not unknown else
                   f'unknown host liveness fields: {", ".join(sorted(unknown))}')
        return jsonify({'status': 'refused', 'error': message}), 400
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'unavailable', 'state': 'unknown',
                        'error': 'No active SCYTHE graph instance'}), 503
    resolved, resolve_status = _proxy_post_with_status(port, '/api/graphops/selection/resolve', {
        'kind': 'graph-node', 'entityId': payload['entityId'],
        'graphRevision': payload['graphRevision'],
    }, timeout=15)
    if resolved is None or resolve_status >= 500:
        return jsonify({'status': 'unavailable', 'state': 'unknown',
                        'error': 'Graph instance did not answer; liveness was not measured'}), 503
    if resolve_status != 200:
        return jsonify({'status': 'refused', 'state': 'unknown',
                        'error': resolved.get('error', 'graph selection is stale')}), 409
    try:
        target, _ = _host_trace_target(
            {'graphRevision': resolved.get('graphRevision'), 'nodes': [resolved.get('node') or {}]},
            {**payload, 'maxHops': 5},
        )
    except ValueError as exc:
        return jsonify({'status': 'refused', 'state': 'unknown', 'error': str(exc)}), 400

    now = time.time()
    with _HOST_LIVENESS_CACHE_LOCK:
        cached = _HOST_LIVENESS_CACHE.get(target)
        if cached and now - cached['observedAt'] <= _HOST_LIVENESS_CACHE_TTL_SECONDS:
            return jsonify({**cached, 'entityId': payload['entityId'], 'cached': True})
    observation = {
        'status': 'completed', 'entityId': payload['entityId'], 'target': target,
        **_measure_host_liveness(target), 'observedAt': now, 'cached': False,
        'bounded': True, 'rawPacketsExposed': False,
    }
    with _HOST_LIVENESS_CACHE_LOCK:
        _HOST_LIVENESS_CACHE[target] = observation
        if len(_HOST_LIVENESS_CACHE) > 512:
            oldest = min(_HOST_LIVENESS_CACHE,
                         key=lambda key: _HOST_LIVENESS_CACHE[key]['observedAt'])
            _HOST_LIVENESS_CACHE.pop(oldest, None)
    return jsonify(observation)


@app.route('/api/graphops/flow-evidence', methods=['POST'])
def orchestrator_graphops_flow_evidence():
    """Prepare a bounded decoded-evidence capsule for one pinned flow edge."""
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict) or set(payload) - {'selection'}:
        return jsonify({'status': 'refused', 'error': 'only a selection object is accepted'}), 400
    selection = payload.get('selection') or {}
    if (not isinstance(selection, dict) or
            set(selection) - {'kind', 'entityId', 'graphRevision'} or
            selection.get('kind') != 'graph-edge' or
            not selection.get('entityId') or not selection.get('graphRevision')):
        return jsonify({'status': 'refused',
                        'error': 'a pinned graph-edge selection is required'}), 400
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'unavailable', 'error': 'No active SCYTHE graph instance'}), 503
    resolved, resolve_status = _proxy_post_with_status(
        port, '/api/graphops/selection/resolve', selection, timeout=15)
    if resolved is None or resolve_status >= 500:
        return jsonify({'status': 'unavailable',
                        'error': 'Graph instance did not answer; no flow capsule was prepared'}), 503
    if resolve_status != 200:
        return jsonify({'status': 'refused',
                        'error': resolved.get('error', 'graph selection is stale')}), 409
    try:
        from graphops_flow_evidence import prepare_flow_evidence
        result = prepare_flow_evidence(selection, resolved)
    except (TypeError, ValueError) as exc:
        return jsonify({'status': 'refused', 'error': str(exc)}), 400
    with _FLOW_EVIDENCE_LOCK:
        _FLOW_EVIDENCE[result['evidenceId']] = {
            'capturedAt': result['capturedAt'], 'result': result, 'resolved': resolved,
        }
        expired = [key for key, value in _FLOW_EVIDENCE.items()
                   if time.time() - value['capturedAt'] > _FLOW_EVIDENCE_TTL_SECONDS]
        for key in expired:
            _FLOW_EVIDENCE.pop(key, None)
        while len(_FLOW_EVIDENCE) > 128:
            oldest = min(_FLOW_EVIDENCE, key=lambda key: _FLOW_EVIDENCE[key]['capturedAt'])
            _FLOW_EVIDENCE.pop(oldest, None)
    return jsonify({'status': 'prepared', **result}), 200


@app.route('/api/graphops/address-context', methods=['POST'])
def orchestrator_graphops_address_context():
    """Resolve multicast/unspecified addresses as passive graph context."""
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict) or set(payload) - {'selection'}:
        return jsonify({'status': 'refused', 'error': 'only a selection object is accepted'}), 400
    selection = payload.get('selection') or {}
    if (not isinstance(selection, dict) or
            set(selection) - {'kind', 'entityId', 'graphRevision'} or
            selection.get('kind') != 'graph-node' or
            not selection.get('entityId') or not selection.get('graphRevision')):
        return jsonify({'status': 'refused',
                        'error': 'a pinned graph-node selection is required'}), 400
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'unavailable', 'error': 'No active SCYTHE graph instance'}), 503
    resolved, resolve_status = _proxy_post_with_status(
        port, '/api/graphops/selection/resolve', selection, timeout=15)
    if resolved is None or resolve_status >= 500:
        return jsonify({'status': 'unavailable',
                        'error': 'Graph instance did not answer; no address context was prepared'}), 503
    if resolve_status != 200:
        return jsonify({'status': 'refused',
                        'error': resolved.get('error', 'graph selection is stale')}), 409
    try:
        from graphops_address_context import prepare_address_context
        return jsonify(prepare_address_context(selection, resolved)), 200
    except (TypeError, ValueError) as exc:
        return jsonify({'status': 'refused', 'error': str(exc)}), 400


@app.route('/api/graphops/host-trace', methods=['POST'])
def orchestrator_graphops_host_trace():
    """Run bounded RTT/traceroute measurements for a selected graph host."""
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'unavailable', 'error': 'No active SCYTHE graph instance'}), 503
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({'status': 'refused', 'error': 'JSON object required'}), 400
    unknown = set(payload) - {'entityId', 'graphRevision', 'maxHops'}
    if unknown or not payload.get('entityId') or not payload.get('graphRevision'):
        return jsonify({'status': 'refused',
                        'error': ('entityId and graphRevision are required' if not unknown else
                                  f'unknown host trace fields: {", ".join(sorted(unknown))}')}), 400
    resolve_body = {'kind': 'graph-node', 'entityId': payload['entityId'],
                    'graphRevision': payload['graphRevision']}
    resolved, resolve_status = _proxy_post_with_status(
        port, '/api/graphops/selection/resolve', resolve_body, timeout=15)
    if resolved is None:
        # Read-only and idempotent, so one patient retry is safe: a busy instance (for example one
        # writing a large snapshot) usually answers within seconds.
        time.sleep(3)
        resolved, resolve_status = _proxy_post_with_status(
            port, '/api/graphops/selection/resolve', resolve_body, timeout=30)
    if resolved is None or resolve_status >= 500:
        return jsonify({'status': 'unavailable', 'retryable': True,
                        'error': ('Graph instance did not answer within 45 s (it may be busy writing a '
                                  'snapshot); no trace was started. Retry in a few seconds')}), 503
    if resolve_status != 200:
        return jsonify({'status': 'refused',
                        'error': resolved.get('error', 'graph selection is stale; select the host again')}), 409
    snapshot = {'graphRevision': resolved.get('graphRevision'),
                'nodes': [resolved.get('node') or {}]}
    try:
        target, max_hops = _host_trace_target(snapshot, payload)
    except ValueError as exc:
        return jsonify({'status': 'refused', 'error': str(exc)}), 400

    cache_key = (target, max_hops)
    with _HOST_TRACE_CACHE_LOCK:
        cached = _HOST_TRACE_CACHE.get(cache_key)
        if cached and time.time() - cached['capturedAt'] <= _HOST_TRACE_CACHE_TTL_SECONDS:
            return jsonify({**cached['result'], 'cached': True})

    # Both commands are independent observations. Run them concurrently so a
    # slow hop timeout does not delay an otherwise successful RTT measurement.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix='graphops-host-trace') as pool:
        probe_future = pool.submit(_proxy_post, port, '/api/timing/probe',
                                   {'target': target, 'count': 5}, 70)
        trace_future = pool.submit(_proxy_post, port, '/api/timing/traceroute',
                                   {'target': target, 'max_hops': max_hops}, 70)
        probe = probe_future.result()
        traceroute = trace_future.result()

    hops = list((traceroute or {}).get('hops') or [])[:max_hops]
    route_is_synthetic = bool((traceroute or {}).get('simulated') or
                              (traceroute or {}).get('status') == 'simulated')
    route_is_measured = bool(hops and (traceroute or {}).get('status') == 'ok' and
                             not route_is_synthetic)
    probe_is_measured = bool(probe and probe.get('status') == 'ok' and
                             (probe.get('rtt_avg_ms') is not None or probe.get('rtt_ms') is not None))
    route_class = ('SYNTHETIC' if route_is_synthetic else
                   ('MEASURED' if route_is_measured else 'UNAVAILABLE'))
    geo_physics = None
    if route_is_measured:
        # Derived consistency check, never a measurement: a GeoIP claim that cannot coexist with another
        # hop's claim under the speed-of-light bound on the measured RTTs is flagged and kept off the map path.
        from geo_physics import check_hops, mark_contradicted_anchors, min_claim_accuracy_from_env
        from vantage_selftest import vantage_with_selftest
        # Optional: SCYTHE_PROBE_VANTAGE_LAT/LON (and _ACCURACY_KM) say where this host's probes leave from,
        # which lets the check refute a claim on its own. Unset, only the pairwise check runs. With
        # SCYTHE_PROBE_VANTAGE_ANCHORS the configured position is first tested against anchors of known
        # position, and a position their RTTs contradict is not used.
        vantage, vantage_selftest = vantage_with_selftest(os.environ)
        # Optional SCYTHE_GEO_MIN_ACCURACY_KM: a floor on each GeoIP claim's accuracy radius (default: none).
        hops, geo_physics = check_hops(hops, vantage=vantage,
                                       min_accuracy_km=min_claim_accuracy_from_env(os.environ))
        geo_physics['differentialAnchoredOnContradicted'] = mark_contradicted_anchors(hops)
        if vantage_selftest is not None:
            geo_physics['vantageSelfTest'] = vantage_selftest
    geo_path = [{key: hop.get(key) for key in
                 (('hop', 'ip', 'rtt_ms', 'anomaly', 'physics_anomaly', 'geo_physically_impossible')
                  if hop.get('geo_physically_impossible') else
                  ('hop', 'ip', 'rtt_ms', 'lat', 'lon', 'geo', 'anomaly', 'physics_anomaly'))
                 if hop.get(key) is not None} for hop in hops] if route_is_measured else []
    if route_is_synthetic:
        boundary = ('SYNTHETIC ROUTE DATA IS ILLUSTRATIVE ONLY AND IS NOT A NETWORK MEASUREMENT; '
                    'NO REACHABILITY, LATENCY, OR LOCATION CLAIM MAY BE DERIVED FROM IT')
    elif route_is_measured and probe_is_measured:
        boundary = ('RTT AND ROUTE HOPS ARE ACTIVE MEASUREMENTS; HOP GEOIP IS AN ESTIMATE; '
                    'ROUTING DISTANCE IS NOT PHYSICAL DEVICE LOCATION')
    elif route_is_measured:
        boundary = ('ROUTE HOPS ARE ACTIVE MEASUREMENTS; THE ICMP RTT PROBE IS UNAVAILABLE; '
                    'HOP GEOIP IS AN ESTIMATE; ROUTING DISTANCE IS NOT PHYSICAL DEVICE LOCATION')
    elif probe_is_measured:
        boundary = ('RTT IS AN ACTIVE MEASUREMENT; NO ROUTE WAS MEASURED; '
                    'REACHABILITY DOES NOT ESTABLISH PHYSICAL DEVICE LOCATION')
    else:
        boundary = ('NO ACTIVE NETWORK MEASUREMENT WAS PRODUCED; MISSING RTT OR ROUTE DATA IS NOT '
                    'EVIDENCE OF UNREACHABILITY OR LOCATION')
    overall_status = ('completed' if probe_is_measured and route_is_measured else
                      ('partial' if probe_is_measured or route_is_measured else 'unavailable'))
    result = {
        'status': overall_status,
        'evidenceId': f'trace-{uuid.uuid4().hex}',
        'target': target,
        'selection': {'entityId': payload['entityId'], 'graphRevision': payload['graphRevision']},
        'probe': probe,
        'traceroute': {**(traceroute or {}), 'hops': hops},
        'geoPath': geo_path,
        'geoPhysics': geo_physics,
        'evidenceClasses': {
            'target': 'OBSERVED',
            'rtt': 'MEASURED' if probe_is_measured else 'UNAVAILABLE',
            'route': route_class,
            'geography': 'INFERRED' if any(hop.get('geo') for hop in geo_path) else 'UNAVAILABLE',
        },
        'measurementSummary': {
            'rttMeasured': probe_is_measured,
            'routeMeasured': route_is_measured,
            'syntheticRoute': route_is_synthetic,
        },
        'boundary': boundary,
        'cached': False,
        'capturedAt': time.time(),
        'bounded': True,
        'maxHops': max_hops,
        'rawPacketsExposed': False,
    }
    with _HOST_TRACE_CACHE_LOCK:
        _HOST_TRACE_CACHE[cache_key] = {'capturedAt': result['capturedAt'], 'result': result}
        if len(_HOST_TRACE_CACHE) > 64:
            oldest = min(_HOST_TRACE_CACHE, key=lambda key: _HOST_TRACE_CACHE[key]['capturedAt'])
            _HOST_TRACE_CACHE.pop(oldest, None)
    with _HOST_TRACE_EVIDENCE_LOCK:
        _HOST_TRACE_EVIDENCE[result['evidenceId']] = {
            'capturedAt': result['capturedAt'], 'result': result, 'resolved': resolved,
        }
        expired = [key for key, value in _HOST_TRACE_EVIDENCE.items()
                   if time.time() - value['capturedAt'] > _HOST_TRACE_EVIDENCE_TTL_SECONDS]
        for key in expired:
            _HOST_TRACE_EVIDENCE.pop(key, None)
        while len(_HOST_TRACE_EVIDENCE) > 128:
            oldest = min(_HOST_TRACE_EVIDENCE,
                         key=lambda key: _HOST_TRACE_EVIDENCE[key]['capturedAt'])
            _HOST_TRACE_EVIDENCE.pop(oldest, None)
    # A bounded attempt that produces no measurement is still a valid GraphOps
    # result. Return it for explicit rendering instead of hiding its reason in a
    # generic upstream error.
    return jsonify(result), 200


def _rf_observation_frame(observation):
    return {key: observation[key] for key in (
        'sensor_id', 'sequence', 'observed_at', 'center_frequency_hz',
        'peak_frequency_hz', 'sample_rate_hz', 'peak_dbfs', 'noise_floor_dbfs'
    ) if key in observation} | {'timestamp': observation.get('observed_at')}


def _sync_rf_observations_to_child(port):
    """Best-effort bounded transfer from the stable broker store to a child."""
    try:
        from rf_bridge import get_rf_observation_store
        for observation in reversed(get_rf_observation_store().query(limit=200)):
            frame = _rf_observation_frame(observation)
            frame.pop('observed_at', None)
            _proxy_post(port, '/api/graphops/rf-observations', frame, timeout=3)
    except Exception:
        log.exception('GraphOps measured-RF synchronization failed')


@app.route('/api/graphops/rf-observations', methods=['POST'])
def orchestrator_graphops_rf_observation_ingest():
    """Accept a validated spectral summary; raw IQ is structurally rejected."""
    denied = _evidence_write_denied()
    if denied:
        return denied
    try:
        from graphops_rf_ingest import ingest_measured_rf, validate_measured_rf_frame
        from rf_bridge import get_rf_observation_store
        payload = request.get_json(silent=True)
        frame = validate_measured_rf_frame(payload)
        result = ingest_measured_rf(get_rf_observation_store(), frame)
        port = _get_primary_instance_port()
        result['forwardedToGraphInstance'] = bool(
            port and _proxy_post(port, '/api/graphops/rf-observations', frame, timeout=5) is not None)
        return jsonify(result), 201 if result['status'] == 'accepted' else 202
    except (TypeError, ValueError, KeyError) as exc:
        return jsonify({'status': 'rejected', 'error': str(exc), 'rawIqAccepted': False}), 400


@app.route('/api/graphops/rf-tune/propose', methods=['POST'])
def orchestrator_graphops_rf_tune_propose():
    """Turn an operator tuning request into a guarded rf_tune proposal.

    This endpoint proposes and returns a receipt. It never executes: the browser
    cannot reach orchestrate/execute, and no Rigctl socket is opened here.
    """
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    from graphops_rf_tune import TuneProposalRefused, tune_receipt, validate_tune_request
    from rf_bridge import get_rf_bridge
    try:
        # The tuner the dongle reported in its rtl_tcp header, never a browser claim.
        reported = (get_rf_bridge().supported_gains_db() or {}).get("tuner_type")
        request_frame = validate_tune_request(request.get_json(silent=True), tuner_type=reported)
    except TuneProposalRefused as exc:
        return jsonify({'status': 'refused', 'error': str(exc), 'proposed': False,
                        'executed': False, 'rigctlContacted': False}), 400
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'unavailable', 'proposed': False, 'executed': False,
                        'error': 'No active SCYTHE graph instance holds the MCP safety gate; '
                                 'the request was not recorded as a proposal'}), 503
    envelope = _proxy_post(port, '/mcp', {
        'jsonrpc': '2.0', 'id': f'rf-tune-{uuid.uuid4().hex[:12]}',
        'method': 'orchestrate/propose',
        'params': {'tool_name': request_frame['tool_name'], 'params': request_frame['params'],
                   'confidence': 0.75, 'agent_id': 'operator:spectrum-tab',
                   'justification': request_frame['justification']
                                    or 'Operator tuning request from the SPECTRUM instrument tab'},
    }, timeout=10)
    proposal = (envelope or {}).get('result') if isinstance(envelope, dict) else None
    if not isinstance(proposal, dict) or not proposal.get('proposal_id'):
        log.warning('RF tune proposal was not recorded by the MCP safety gate')
        return jsonify({'status': 'unavailable', 'proposed': False, 'executed': False,
                        'rigctlContacted': False,
                        'error': ((envelope or {}).get('error') or {}).get('message')
                                 if isinstance(envelope, dict) else
                                 'MCP safety gate did not answer; no proposal was recorded'}), 502
    receipt = tune_receipt(request_frame, proposal)
    return jsonify({'status': 'proposed', 'proposed': True, 'executed': False,
                    'rigctlContacted': False, 'tool': request_frame['tool_name'],
                    'params': request_frame['params'], 'regime': request_frame['regime'],
                    'receipt': receipt, 'boundary': request_frame['boundaries']}), 201


@app.route('/api/graphops/rf-antenna', methods=['GET'])
def orchestrator_graphops_rf_antenna():
    """The declarable antenna catalogue and the current operator declaration.

    There is no detection endpoint and there will not be one: the receiver has no
    way to read what is screwed onto its SMA port.
    """
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    from graphops_rf_antenna import catalogue, get_antenna_store
    store = get_antenna_store()
    store.bootstrap_from_env()
    return jsonify({'status': 'ok', 'catalogue': catalogue(), 'current': store.current()})


@app.route('/api/graphops/rf-antenna/declare', methods=['POST'])
def orchestrator_graphops_rf_antenna_declare():
    """Record what the operator says is attached. Nothing here is measured."""
    denied = _evidence_write_denied()
    if denied:
        return denied
    from graphops_rf_antenna import (AntennaDeclarationRefused, declaration_persistence,
                                     get_antenna_store)
    try:
        record, receipt = get_antenna_store().declare(request.get_json(silent=True))
    except AntennaDeclarationRefused as exc:
        return jsonify({'status': 'refused', 'error': str(exc), 'declared': False,
                        'autoDetected': False}), 400
    # An accepted declaration has to reach the capture owner, or the receipt
    # announces a new instrument while products keep carrying the chain hash this
    # process booted with. A bridge that is unavailable is reported as such rather
    # than letting the declaration look fully applied.
    try:
        from rf_bridge import get_rf_bridge
        applied = get_rf_bridge().apply_antenna_declaration(record)
    except Exception as exc:                                # pragma: no cover
        log.warning('antenna declaration not applied to the capture owner: %s', exc)
        applied = {'applied': False, 'changed': False, 'runtime_declaration': 'NOT_APPLIED',
                   'error': 'THE CAPTURE OWNER DID NOT ADOPT THIS DECLARATION; PRODUCTS '
                            'CONTINUE UNDER THE PREVIOUS SIGNAL CHAIN'}
    return jsonify({'status': 'declared', 'declared': True, 'autoDetected': False,
                    'antenna': record, 'receipt': receipt,
                    'applied': applied,
                    'persistence': declaration_persistence(record),
                    'boundary': receipt['boundaries']}), 201


@app.route('/api/graphops/rf-bridge/status', methods=['GET'])
def orchestrator_graphops_rf_bridge_status():
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    from rf_bridge import get_rf_bridge, get_rf_sparse_analyzer
    from rf_products import declare_rf_products
    bridge = get_rf_bridge()
    sparse = get_rf_sparse_analyzer()
    bridge_status = bridge.status(False)
    sparse_status = None if sparse is None else sparse.stats()
    bridge_status.update(declare_rf_products(bridge_status, sparse_status))
    return jsonify({
        'status': 'ok',
        'bridge': bridge_status,
        'observations': bridge.observations.stats(),
        'sparse': sparse_status,
        'capture_owner': bridge.config.capture_owner,
        'owns_capture': bridge.config.owns_capture(),
        'rawIqAccepted': False,
    })


@app.route('/api/graphops/rf-spectrum/latest', methods=['GET'])
def orchestrator_graphops_rf_spectrum_latest():
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    from rf_bridge import get_rf_bridge
    bridge = get_rf_bridge()
    source = bridge.capture_source_declaration()
    frame = bridge.latest_frame()
    if frame is None:
        return jsonify({'available': False, 'raw_iq_exposed': False,
                        'capture_owner': 'orchestrator', 'capture_source': source})
    bounded = dict(frame)
    include_bins = str(request.args.get('include_bins', '')).lower() in {'1', 'true', 'yes'}
    if not include_bins:
        bounded.pop('bins_dbfs', None)
    else:
        # The published product is already peak-downsampled to max_bins by the bridge.
        # Serve that whole bounded product; a further slice would silently narrow the
        # displayed span while the frequency axis still claimed the full sample rate.
        published = len(bounded.get('bins_dbfs') or [])
        ceiling = min(int(get_rf_bridge().config.max_bins or published), 2048)
        if published > ceiling:
            bounded['bins_dbfs'] = bounded['bins_dbfs'][:ceiling]
            bounded['bins_truncated'] = True
            bounded['bins_truncated_span'] = 'FREQUENCY_AXIS_NO_LONGER_SPANS_SAMPLE_RATE'
    # A held frame is still the last real measurement, and it is still true of
    # the moment it was taken. What it stops being, the instant the source stops
    # delivering, is current. Serving it unlabelled would let a frozen trace read
    # as a live one, so staleness travels with it rather than being left for a
    # reader to infer from a timestamp.
    streaming = source.get('availability') == 'SOURCE_STREAMING'
    payload = {'available': True, 'spectrum': bounded, 'raw_iq_exposed': False,
               'capture_source': source, 'stale': not streaming}
    if not streaming:
        payload['stale_reason'] = source.get('availability')
        payload['stale_note'] = ('THIS FRAME WAS MEASURED. IT IS NOT CURRENT: THE '
                                 'SOURCE HAS STOPPED DELIVERING SAMPLES SINCE IT '
                                 'WAS TAKEN')
    return jsonify(payload)


@app.route('/api/graphops/rf-observations/query', methods=['GET'])
def orchestrator_graphops_rf_observation_query():
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    from rf_bridge import get_rf_observation_store
    observations = get_rf_observation_store().query(
        since=request.args.get('since', type=float),
        until=request.args.get('until', type=float),
        frequency_hz=request.args.get('frequency_hz', type=float),
        tolerance_hz=request.args.get('tolerance_hz', type=float) or 0.0,
        min_snr_db=request.args.get('min_snr_db', type=float),
        sensor_id=request.args.get('sensor_id') or None,
        limit=request.args.get('limit', default=100, type=int),
    )
    return jsonify({'observations': observations, 'count': len(observations),
                    'evidence_class': 'OBSERVED', 'raw_iq_exposed': False})


@app.route('/api/graphops/rf-observations/status', methods=['GET'])
def orchestrator_graphops_rf_observation_status():
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    from rf_bridge import get_rf_observation_store
    return jsonify({'status': 'ok', **get_rf_observation_store().stats(),
                    'authority': 'MEASURED_SPECTRAL_SUMMARY', 'rawIqAccepted': False,
                    'graphInstanceActive': _get_primary_instance_port() is not None})


@app.route('/api/graphops/rf-sparse/status', methods=['GET'])
def orchestrator_graphops_rf_sparse_status():
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    from rf_bridge import get_rf_sparse_analyzer
    analyzer = get_rf_sparse_analyzer()
    if analyzer is None:
        return jsonify({'status': 'unavailable', 'evidenceClass': 'DERIVED_INFERENCE',
                        'rawIqAccepted': False}), 503
    return jsonify({'status': 'ok', **analyzer.stats(), 'rawIqAccepted': False,
                    'graphInstanceActive': _get_primary_instance_port() is not None})


@app.route('/api/graphops/rf-sparse/supports', methods=['GET'])
def orchestrator_graphops_rf_sparse_supports():
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    from rf_bridge import get_rf_sparse_analyzer
    analyzer = get_rf_sparse_analyzer()
    if analyzer is None:
        return jsonify({'status': 'unavailable', 'supports': [], 'rawIqAccepted': False}), 503
    try:
        supports = analyzer.query_supports(
            since=request.args.get('since', type=float),
            until=request.args.get('until', type=float),
            atom_family=request.args.get('atom_family') or None,
            sensor_id=request.args.get('sensor_id') or None,
            limit=request.args.get('limit', default=50, type=int),
        )
    except (TypeError, ValueError) as exc:
        return jsonify({'status': 'rejected', 'error': str(exc), 'supports': []}), 400
    return jsonify({'status': 'ok', 'supports': supports, 'count': len(supports),
                    'evidenceClass': 'DERIVED_INFERENCE', 'rawIqAccepted': False,
                    'claimsWithheld': ['range', 'aoa', 'blade_length']})


@app.route('/api/graphops/eve/events', methods=['POST'])
def orchestrator_graphops_eve_events():
    """Forward bounded normalized Eve summaries to the active graph instance."""
    denied = _evidence_write_denied()
    if denied:
        return denied
    if request.content_length is not None and request.content_length > 2_000_000:
        return jsonify({'status': 'rejected', 'error': 'Eve batch exceeds 2 MB',
                        'rawPacketsAccepted': False}), 413
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'unavailable', 'error': 'No active SCYTHE graph instance',
                        'rawPacketsAccepted': False}), 503
    payload = request.get_json(silent=True) or {}
    result = _proxy_post(port, '/api/graphops/eve/events', payload, timeout=15)
    if result is None:
        return jsonify({'status': 'unavailable', 'error': 'Graph instance rejected or did not answer'}), 502
    # Retain only decoded, payload-free temporal summaries after the graph
    # child accepted the batch. This sidecar avoids inflating every graph edge
    # and is attached only when that flow is explicitly selected.
    try:
        from eve_graph_ingest import (aggregation_mode, validate_eve_batch, temporal_dissection_for_event,
                                      temporal_ring_id)
        from graphops_flow_evidence import record_temporal_dissection
        mode = aggregation_mode()
        rejected = {str(item.get('eventId')) for item in (result.get('rejected') or [])}
        for event in validate_eve_batch(payload):
            if event['event_id'] in rejected:
                continue
            _, temporal_record = temporal_dissection_for_event(event)
            record_temporal_dissection(temporal_ring_id(event, mode), temporal_record)
    except Exception as exc:
        log.warning('[eve] Temporal dissection sidecar rejected a batch projection: %s',
                    type(exc).__name__)
    return jsonify(result)


@app.route('/api/graphops/eve/status', methods=['GET'])
def orchestrator_graphops_eve_status():
    if not _graphops_directive_authorized():
        return jsonify({'error': 'Authentication required'}), 401
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'empty', 'received': 0, 'committed': 0,
                        'graphInstanceActive': False, 'rawPacketsAccepted': False}), 200
    result = _proxy_get(port, '/api/graphops/eve/status', timeout=15)
    if result is None:
        return jsonify({'status': 'unavailable', 'graphInstanceActive': True}), 502
    result['graphInstanceActive'] = True
    return jsonify(result)


@app.route('/api/clusters/swarms', methods=['GET'])
def orchestrator_swarms():
    """Passthrough: proxy /api/clusters/swarms from the primary active instance."""
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'error', 'swarms': []}), 503
    data = _proxy_get(port, '/api/clusters/swarms')
    if data is None:
        return jsonify({'status': 'error', 'swarms': []}), 502
    return jsonify(data)


@app.route('/api/rf-hypergraph/status', methods=['GET'])
def orchestrator_hg_status():
    """Passthrough: proxy hypergraph status from the primary active instance."""
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'error'}), 503
    data = _proxy_get(port, '/api/rf-hypergraph/status')
    return jsonify(data or {'status': 'error'})


def _proxy_post(instance_port: int, path: str, body: dict, timeout: int = 5):
    """Forward a POST request with JSON body to a scythe instance."""
    import urllib.request as _ureq
    url = f"http://127.0.0.1:{instance_port}{path}"
    data = json.dumps(body).encode('utf-8')
    req = _ureq.Request(url, data=data, headers={
        'Content-Type': 'application/json', 'X-Internal-Token': _INTERNAL_TOKEN,
    }, method='POST')
    try:
        with _ureq.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except Exception:
        return None


def _proxy_post_with_status(instance_port: int, path: str, body: dict, timeout: int = 5):
    """Forward JSON while preserving a child's bounded refusal status and body."""
    import urllib.error as _uerr
    import urllib.request as _ureq
    url = f"http://127.0.0.1:{instance_port}{path}"
    req = _ureq.Request(url, data=json.dumps(body).encode('utf-8'), headers={
        'Content-Type': 'application/json', 'X-Internal-Token': _INTERNAL_TOKEN,
    }, method='POST')
    try:
        with _ureq.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode('utf-8')), int(resp.status)
    except _uerr.HTTPError as exc:
        try:
            return json.loads(exc.read().decode('utf-8')), int(exc.code)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {'status': 'unavailable', 'error': f'Graph child returned HTTP {exc.code}'}, int(exc.code)
    except Exception:
        return None, 502


@app.route('/api/tak-ml/kserve/infer', methods=['POST'])
def orchestrator_takml_infer():
    """Passthrough: proxy TAK-ML KServe inference to the primary active instance.

    Allows the browser to call a single stable URL regardless of which instance
    port the API server is running on.  Returns the instance response unchanged.
    """
    # The instance wants a session or the internal token for this route, and this passthrough adds the internal token: without a check
    # here a public caller would get the instance's inference with the hub's authority.
    if not (_graphops_directive_authorized() or validate_jwt(request.headers.get('X-Session-Token', '').strip())):
        return jsonify({'status': 'error', 'reachable': False, 'score': 0.0, 'message': 'Session token required'}), 401
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'status': 'error', 'reachable': False, 'score': 0.0,
                        'message': 'No active SCYTHE instance'}), 200

    body = request.get_json(silent=True) or {}
    data = _proxy_post(port, '/api/tak-ml/kserve/infer', body)
    if data is None:
        return jsonify({'status': 'error', 'reachable': False, 'score': 0.0,
                        'message': f'Instance on port {port} unreachable'}), 200
    return jsonify(data)


@app.route('/api/tak-ml/kserve/health', methods=['GET'])
def orchestrator_takml_health():
    """Passthrough: proxy TAK-ML KServe health to the primary active instance."""
    port = _get_primary_instance_port()
    if not port:
        return jsonify({'reachable': False, 'message': 'No active SCYTHE instance'}), 200
    data = _proxy_get(port, '/api/tak-ml/kserve/health')
    if data is None:
        return jsonify({'reachable': False, 'message': f'Instance on port {port} unreachable'}), 200
    return jsonify(data)


# ---------------------------------------------------------------------------
# Cleanup on exit
# ---------------------------------------------------------------------------
def _cleanup():
    """Terminate all child instances and co-managed services on orchestrator shutdown."""
    log.info("Orchestrator shutting down — terminating child instances...")
    with _registry_lock:
        for iid, inst in _instances.items():
            proc = inst.get('process')
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                    log.info(f"  Terminated {iid} (PID {proc.pid})")
                except Exception:
                    pass
    _stop_services()

import atexit
atexit.register(_cleanup)


# ---------------------------------------------------------------------------
# mDNS Registration
# ---------------------------------------------------------------------------
def register_mdns(port):
    """Register _scythe._tcp mDNS service so Android clients can auto-discover."""
    if not HAS_ZEROCONF:
        print("[mDNS] zeroconf not installed, skipping mDNS registration")
        print("[mDNS] Install with: pip install zeroconf")
        return None
    try:
        hostname = socket.gethostname()
        try:
            local_ip = socket.gethostbyname(hostname)
        except Exception:
            # Fallback: connect to a public address to discover local IP
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("8.8.8.8", 80))
                local_ip = s.getsockname()[0]
        zc = Zeroconf()
        info = ServiceInfo(
            "_scythe._tcp.local.",
            "ScytheOrchestrator._scythe._tcp.local.",
            addresses=[socket.inet_aton(local_ip)],
            port=port,
            properties={"version": "1.0", "path": "/command-ops-visualization.html"},
        )
        zc.register_service(info)
        print(f"[mDNS] Registered _scythe._tcp.local on {local_ip}:{port}")
        return zc
    except Exception as e:
        print(f"[mDNS] Registration failed: {e}")
        return None


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description='SCYTHE Multi-Instance Orchestrator',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 scythe_orchestrator.py                   # default port 5000
  python3 scythe_orchestrator.py --port 9000       # custom port
  python3 scythe_orchestrator.py --host 0.0.0.0    # listen on all interfaces
        """
    )
    parser.add_argument('--port', type=int, default=5000, help='Orchestrator port (default: 5000)')
    parser.add_argument('--host', type=str, default='127.0.0.1', help='Host to bind (default: 127.0.0.1)')
    parser.add_argument('--debug', action='store_true', help='Enable Flask debug mode')
    parser.add_argument('--stream-relay-url', default='ws://localhost:8765/ws',
                        help='WebSocket relay URL forwarded to all spawned instances (default: ws://localhost:8765/ws)')
    parser.add_argument('--mcp-ws-url', default='ws://localhost:8766/ws',
                        help='MCP WebSocket URL forwarded to all spawned instances (default: ws://localhost:8766/ws)')
    parser.add_argument('--eve-stream-ws-url', default='ws://localhost:8081/ws',
                        help='eve-streamer WebSocket URL forwarded to all spawned instances (default: ws://localhost:8081/ws)')
    parser.add_argument('--eve-stream-http-url', default='http://localhost:8081',
                        help='eve-streamer HTTP base URL forwarded to all spawned instances (default: http://localhost:8081)')
    parser.add_argument('--ollama-url', default=os.environ.get('OLLAMA_URL', 'http://localhost:11434'),
                        help='Ollama inference URL (default: $OLLAMA_URL or http://localhost:11434)')
    parser.add_argument('--takml-url', default='http://localhost:8234',
                        help='TAK-ML HTTP URL forwarded to all spawned instances (default: http://localhost:8234)')
    parser.add_argument('--no-services', action='store_true',
                        help='Do not auto-launch ws_ingest / rf_voxel_processor companion services')
    parser.add_argument('--grpc-port', type=int, default=50051,
                        help='gRPC server port (default: 50051)')
    parser.add_argument('--no-grpc', action='store_true',
                        help='Do not launch the gRPC server subprocess')
    parser.add_argument('--bootstrap-instance-name', default=os.environ.get('SCYTHE_BOOTSTRAP_INSTANCE_NAME', ''),
                        help='Create one named child after startup when the instance registry is empty')
    parser.add_argument('--bootstrap-instance-id', default=os.environ.get('SCYTHE_BOOTSTRAP_INSTANCE_ID', ''),
                        help='Create the bootstrap child under this id (scythe-xxxxxxxx) so every start reuses its data directory; '
                             'default: a fresh random id, hence a fresh empty data directory, on every start')
    args = parser.parse_args()
    if args.bootstrap_instance_id.strip() and not _valid_instance_id(args.bootstrap_instance_id.strip()):
        parser.error('--bootstrap-instance-id must look like scythe-xxxxxxxx (8 lowercase hex digits)')

    # Propagate stream URLs into module-level globals so spawn_instance() picks them up
    global _STREAM_RELAY_URL, _MCP_WS_URL, _TAKML_URL, _EVE_STREAM_WS_URL, _EVE_STREAM_HTTP_URL, _parsed_args, _ORCHESTRATOR_PORT
    _STREAM_RELAY_URL = args.stream_relay_url
    _MCP_WS_URL       = args.mcp_ws_url
    _TAKML_URL        = args.takml_url
    _EVE_STREAM_WS_URL = args.eve_stream_ws_url
    _EVE_STREAM_HTTP_URL = args.eve_stream_http_url
    _parsed_args       = args   # used by _start_services() for OLLAMA_URL propagation
    _ORCHESTRATOR_PORT = int(args.port)
    os.environ['SCYTHE_PROCESS_ROLE'] = 'orchestrator'
    os.environ.setdefault('SCYTHE_RF_CAPTURE_OWNER', 'orchestrator')

    # Launch companion WS services unless caller opted out
    _launch_services(auto=not args.no_services)

    # Launch gRPC server subprocess unless opted out
    if not args.no_grpc and _GRPC_SERVER.exists():
        orchestrator_url = f'http://127.0.0.1:{args.port}'
        grpc_cmd = [
            sys.executable, str(_GRPC_SERVER),
            '--grpc-port', str(args.grpc_port),
            '--orchestrator-url', orchestrator_url,
            '--internal-token', _INTERNAL_TOKEN,
            '--voxel-url', f'http://127.0.0.1:{args.voxel_port if hasattr(args, "voxel_port") else 8766}',
        ]
        grpc_log = _SCRIPT_DIR / 'logs' / 'grpc_server.log'
        grpc_log.parent.mkdir(exist_ok=True)
        grpc_fh = open(grpc_log, 'a', buffering=1)
        grpc_proc = subprocess.Popen(
            grpc_cmd,
            stdout=grpc_fh,
            stderr=grpc_fh,
            cwd=str(_SCRIPT_DIR),
            start_new_session=True,
        )
        log.info(f'[gRPC] Server started — PID {grpc_proc.pid}, port {args.grpc_port}')
    elif not args.no_grpc:
        log.warning('[gRPC] scythe_grpc_server.py not found — gRPC disabled')

    # Startup banner
    banner = f"""
╔══════════════════════════════════════════════════════════════╗
║           ⚔  SCYTHE MULTI-INSTANCE ORCHESTRATOR ⚔           ║
║                                                              ║
║   "Each instance: one sovereign hypergraph.                  ║
║    No shared memory. No shared state.                        ║
║    No accidental cross-contamination."                       ║
║                                                              ║
║   Orchestrator : http://{args.host}:{args.port:<5}                      ║
║   Home Page    : http://{args.host}:{args.port:<5}/                     ║
║   API Server   : {str(_API_SERVER)[-45:]:<45} ║
║   Server exists: {'YES' if _API_SERVER.exists() else 'NO ':<45} ║
║                                                              ║
║   Endpoints:                                                 ║
║     GET  /api/scythe/instances        — list instances       ║
║     POST /api/scythe/instances/new    — spawn new instance   ║
║     DEL  /api/scythe/instances/<id>   — kill instance        ║
║     GET  /api/scythe/health           — orchestrator health  ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
"""
    print(banner)

    if not _API_SERVER.exists():
        log.warning(f"API server not found at {_API_SERVER}")
        log.warning("Spawning new instances will fail until rf_scythe_api_server.py is available.")

    if args.bootstrap_instance_name.strip():
        bootstrap_url = f'http://127.0.0.1:{args.port}'
        threading.Thread(target=_bootstrap_instance_when_ready,
                         args=(bootstrap_url, args.bootstrap_instance_name.strip()),
                         kwargs={'instance_id': args.bootstrap_instance_id.strip() or None},
                         name='scythe-instance-bootstrap', daemon=True).start()

    # Publish measured RF detections as Recon Entities (receiver-located, never emitter-located).
    try:
        from rf_bridge import get_rf_bridge, get_rf_observation_store
        from rf_recon_publisher import start_publisher
        start_publisher(get_rf_observation_store(), _get_primary_instance_port, _proxy_post, log,
                        frame_source=get_rf_bridge().latest_frame)
    except Exception:
        log.exception('RF recon publisher not started')

    # Register mDNS service so Android app can auto-discover this orchestrator
    _zc = register_mdns(args.port)
    if _zc is not None:
        atexit.register(lambda: _zc.close())

    app.run(host=args.host, port=args.port, debug=args.debug, threaded=True)


if __name__ == '__main__':
    main()
