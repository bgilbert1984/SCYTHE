"""Instance management on the hub (scythe_orchestrator.py) needs the internal token or an administrator session; registration needs the internal token.

Found while measuring what an unauthenticated client can change on the hub: POST /api/scythe/instances/new answered anyone, created instances/<id>/ and
started a child; DELETE /api/scythe/instances/<id> sends SIGTERM to the registered pid, and GET /api/scythe/instances lists ids, ports and pids;
POST /api/scythe/instances/register let anyone add an instance or change an existing one's port, which is where /scythe/i/<id>/ forwards to.

No process is started and no signal is sent: Popen and os.kill are replaced by recorders. The operator manager is a fake with sessions of every role.
"""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import scythe_orchestrator as orch

TOKENS = {'tok-observer': 'observer', 'tok-operator': 'operator', 'tok-supervisor': 'supervisor', 'tok-admin': 'admin'}


class FakeOperators:
    def validate_session(self, token):
        return SimpleNamespace(operator_id='op-' + TOKENS[token]) if token in TOKENS else None

    def get_operator(self, operator_id):
        return SimpleNamespace(role=SimpleNamespace(value=operator_id[3:]))


class InstanceAdminAuth(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.popen = mock.patch.object(orch.subprocess, 'Popen', return_value=mock.Mock(pid=4242)).start()
        self.kill = mock.patch.object(orch.os, 'kill').start()
        mock.patch.object(orch, '_SCRIPT_DIR', self.root).start()
        mock.patch.object(orch, 'operator_manager', FakeOperators()).start()
        mock.patch.dict(os.environ, {}, clear=False).start()
        os.environ.pop('SCYTHE_REGISTER_ALLOW_LOOPBACK_LEGACY', None)
        self.client = orch.app.test_client()
        with orch._registry_lock:
            orch._instances.clear()
            orch._instances['scythe-aaaaaaaa'] = {'id': 'scythe-aaaaaaaa', 'name': 'live', 'port': 40001, 'pid': 777, 'status': 'ready'}

    def tearDown(self):
        mock.patch.stopall()
        with orch._registry_lock:
            orch._instances.clear()
        self.tmp.cleanup()

    def registry(self):
        with orch._registry_lock:
            return {k: dict(v) for k, v in orch._instances.items()}

    def unchanged(self):
        self.assertEqual(self.registry(), {'scythe-aaaaaaaa': {'id': 'scythe-aaaaaaaa', 'name': 'live', 'port': 40001, 'pid': 777, 'status': 'ready'}})
        self.popen.assert_not_called()
        self.kill.assert_not_called()
        self.assertFalse((self.root / 'instances').exists())

    def calls(self):
        return [('POST', '/api/scythe/instances/new', {'name': 'x'}), ('POST', '/api/scythe/instances/scythe-aaaaaaaa/rename', {'name': 'x'}),
                ('DELETE', '/api/scythe/instances/scythe-aaaaaaaa', None)]

    def test_anonymous_is_refused_everywhere_and_nothing_happens(self):
        for method, url, body in self.calls():
            r = self.client.open(url, method=method, json=body)
            self.assertEqual(r.status_code, 401, (method, url))
        self.unchanged()

    def test_wrong_and_odd_credentials_are_refused_not_errors(self):
        for headers in ({'X-Internal-Token': 'nope'}, {'X-Internal-Token': 'caf\u00e9'}, {'X-Session-Token': 'unknown'}, {'Authorization': 'Bearer unknown'},
                        {'X-Internal-Token': ''}, {'Authorization': 'Basic abc'}):
            for method, url, body in self.calls():
                code = self.client.open(url, method=method, json=body, headers=headers).status_code
                self.assertIn(code, (401, 403), (headers, method, url, code))
        self.unchanged()

    def test_non_admin_sessions_are_refused(self):
        for tok in ('tok-observer', 'tok-operator', 'tok-supervisor'):
            for method, url, body in self.calls():
                self.assertEqual(self.client.open(url, method=method, json=body, headers={'X-Session-Token': tok}).status_code, 403, (tok, method, url))
                self.assertEqual(self.client.open(url, method=method, json=body, headers={'Authorization': 'Bearer ' + tok}).status_code, 403)
        self.unchanged()

    def test_a_session_token_in_the_query_string_is_not_accepted(self):
        for method, url, body in self.calls():
            self.assertEqual(self.client.open(url + '?token=tok-admin', method=method, json=body).status_code, 401)
        self.unchanged()

    def test_admin_session_may_spawn_rename_and_terminate(self):
        h = {'X-Session-Token': 'tok-admin'}
        self.assertEqual(self.client.post('/api/scythe/instances/new', json={'name': 'x'}, headers=h).status_code, 201)
        self.popen.assert_called()
        self.assertEqual(self.client.post('/api/scythe/instances/scythe-aaaaaaaa/rename', json={'name': 'y'}, headers=h).status_code, 200)
        self.assertEqual(self.registry()['scythe-aaaaaaaa']['name'], 'y')
        self.assertEqual(self.client.delete('/api/scythe/instances/scythe-aaaaaaaa', headers={'Authorization': 'Bearer tok-admin'}).status_code, 200)
        self.assertNotIn('scythe-aaaaaaaa', self.registry())
        self.kill.assert_called_once()

    def test_internal_token_may_spawn(self):
        r = self.client.post('/api/scythe/instances/new', json={}, headers={'X-Internal-Token': orch._INTERNAL_TOKEN})
        self.assertEqual(r.status_code, 201)

    def test_register_needs_the_internal_token(self):
        for body in ({'instance_id': 'scythe-bbbbbbbb', 'port': 22}, {'instance_id': 'scythe-aaaaaaaa', 'port': 22, 'socket_io_ready': True}):
            for headers in ({}, {'X-Internal-Token': 'nope'}, {'X-Session-Token': 'tok-admin'}):
                self.assertEqual(self.client.post('/api/scythe/instances/register', json=body, headers=headers).status_code, 401, (body, headers))
        self.unchanged()
        ok = self.client.post('/api/scythe/instances/register', json={'instance_id': 'scythe-aaaaaaaa', 'port': 40002},
                              headers={'X-Internal-Token': orch._INTERNAL_TOKEN})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(self.registry()['scythe-aaaaaaaa']['port'], 40002)

    def test_legacy_loopback_registration_is_off_by_default_and_never_through_a_proxy(self):
        body = {'instance_id': 'scythe-aaaaaaaa', 'port': 40001, 'socket_io_ready': True}
        loop = {'REMOTE_ADDR': '127.0.0.1'}
        self.assertEqual(self.client.post('/api/scythe/instances/register', json=body, environ_overrides=loop).status_code, 401)
        os.environ['SCYTHE_REGISTER_ALLOW_LOOPBACK_LEGACY'] = '1'
        self.assertEqual(self.client.post('/api/scythe/instances/register', json=body, environ_overrides=loop).status_code, 200)
        for headers in ({'X-Forwarded-For': '203.0.113.9'}, {'X-Real-IP': '203.0.113.9'}, {'Forwarded': 'for=203.0.113.9'}, {'X-Forwarded-Proto': 'https'}):
            self.assertEqual(self.client.post('/api/scythe/instances/register', json=body, headers=headers, environ_overrides=loop).status_code, 401, headers)
        self.assertEqual(self.client.post('/api/scythe/instances/register', json=body, environ_overrides={'REMOTE_ADDR': '203.0.113.9'}).status_code, 401)

    def test_ordinary_reads_stay_public(self):
        self.assertEqual(self.client.get('/api/scythe/instances').status_code, 200)
        self.assertEqual(self.client.get('/api/scythe/health').status_code, 200)


class Bootstrap(unittest.TestCase):
    def test_the_bootstrap_spawn_carries_the_internal_token(self):
        seen = {}

        class S:
            def get(self, url, timeout):
                return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {'count': 0})

            def post(self, url, json, timeout, headers=None):
                seen['headers'] = headers
                return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {'instance_id': 'scythe-bootstrap'})
        self.assertTrue(orch._bootstrap_instance_when_ready('http://127.0.0.1:5001', 'n', session=S(), timeout=1.0))
        self.assertEqual(seen['headers'], {'X-Internal-Token': orch._INTERNAL_TOKEN})


class Children(unittest.TestCase):
    def test_instances_send_the_internal_token_when_they_have_one(self):
        import ast
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rf_scythe_api_server.py'), encoding='utf8').read()
        tree = ast.parse(src)
        self.assertEqual(src.count("headers=_orchestrator_headers(args)"), 3)
        ns = {}
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_orchestrator_headers')
        exec(compile(ast.Module([fn], []), 'x', 'exec'), ns)
        self.assertEqual(ns['_orchestrator_headers'](SimpleNamespace(internal_token='t')), {'Content-Type': 'application/json', 'X-Internal-Token': 't'})
        self.assertEqual(ns['_orchestrator_headers'](SimpleNamespace(internal_token=None)), {'Content-Type': 'application/json'})


if __name__ == '__main__':
    unittest.main(verbosity=2)
