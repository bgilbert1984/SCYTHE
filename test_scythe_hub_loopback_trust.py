"""The hub must not treat "arrived from 127.0.0.1" as "is a local client".

nginx runs on the same host and proxies every public request to 127.0.0.1:5001, so the hub sees every public request as loopback. Several
GraphOps routes (`_graphops_directive_authorized`, explain-coverage-cell, rf-solver-lineage) and the bundle requester let loopback through
without a session, which made them public. Measured with valid bodies on an anonymous client (hub_valid_bodies.py): an antenna declaration
was accepted, an RF tune proposal was recorded, events and observations were ingested, and a bundle job was started.

A request is local only if it comes from loopback, carries no reverse-proxy header and names a loopback Host (`_is_direct_local_request`).
These tests send what nginx sends (X-Real-IP, X-Forwarded-For, the public Host) and check nothing reaches a handler or a child instance.
"""
import unittest
from unittest import mock

import scythe_orchestrator as orch

NGINX = {'X-Real-IP': '203.0.113.9', 'X-Forwarded-For': '203.0.113.9', 'X-Forwarded-Proto': 'https', 'Host': 'spectrcyde.com'}
LOOP = {'REMOTE_ADDR': '127.0.0.1'}

# every route that used the loopback exemption, with a body its handler accepts
ROUTES = [
    ('/api/graphops/directives/explain-coverage-cell', {'sample': {}}),
    ('/api/graphops/rf-solver-lineage', {'sample': {}}),
    ('/api/graphops/directives/preview', {}),
    ('/api/graphops/directives/execute', {}),
    ('/api/graphops/conversation', {'question': 'x'}),
    ('/api/graphops/conversation/cloud-full-fidelity', {'mode': 'cloud-full-fidelity'}),
    ('/api/graphops/workbench', {'panel': 'spectrum'}),
    ('/api/graphops/host-liveness', {'entityId': 'host:8.8.8.8', 'graphRevision': 'g'}),
    ('/api/graphops/flow-evidence', {'selection': {}}),
    ('/api/graphops/address-context', {'selection': {}}),
    ('/api/graphops/host-trace', {'entityId': 'host:8.8.8.8', 'graphRevision': 'g'}),
    ('/api/graphops/rf-observations', {'sensor_id': 'x'}),
    ('/api/graphops/rf-tune/propose', {'frequency_hz': 101_700_000, 'mode': 'WFM'}),
    ('/api/graphops/rf-antenna/declare', {'antenna_id': 'nesdr-smart-uhf'}),
    ('/api/graphops/eve/events', {'events': []}),
    ('/api/bundles/jobs', {}),
    ('/api/bundles/jobs/job-x/cancel', {}),
    ('/scythe/i/scythe-aaaaaaaa/api/bundles/jobs', {}),
    ('/scythe/i/scythe-aaaaaaaa/api/bundles/jobs/job-x/cancel', {}),
]


class LoopbackTrust(unittest.TestCase):
    def setUp(self):
        self.calls = []
        mock.patch.object(orch, '_get_primary_instance_port', return_value=40001).start()
        mock.patch.object(orch, '_proxy_post', side_effect=lambda *a, **k: self.calls.append(('post', a[1])) or None).start()
        mock.patch.object(orch, '_proxy_post_with_status', side_effect=lambda *a, **k: self.calls.append(('post', a[1])) or (None, 502)).start()
        self.sessions = {'good-token': {'valid': True, 'userId': 'op-1'}}
        mock.patch.object(orch, 'validate_jwt', side_effect=lambda t: self.sessions.get(t)).start()
        self.client = orch.app.test_client()

    def tearDown(self):
        mock.patch.stopall()

    def post(self, path, body, headers=None, env=LOOP):
        return self.client.post(path, json=body, headers=headers or {}, environ_overrides=env)

    def test_the_predicate(self):
        def verdict(headers, env):
            with orch.app.test_request_context('/x', headers=headers, environ_overrides=env):
                return orch._is_direct_local_request()
        self.assertTrue(verdict({}, {'REMOTE_ADDR': '127.0.0.1'}))
        self.assertTrue(verdict({'Host': '127.0.0.1:5001'}, {'REMOTE_ADDR': '127.0.0.1'}))
        self.assertTrue(verdict({'Host': 'localhost:5001'}, {'REMOTE_ADDR': '127.0.0.1'}))
        self.assertTrue(verdict({'Host': '[::1]:5001'}, {'REMOTE_ADDR': '::1'}))
        self.assertFalse(verdict({}, {'REMOTE_ADDR': '203.0.113.9'}))
        self.assertFalse(verdict({'Host': 'spectrcyde.com'}, {'REMOTE_ADDR': '127.0.0.1'}))
        self.assertFalse(verdict({'Host': ''}, {'REMOTE_ADDR': '127.0.0.1'}))
        for h in ('X-Forwarded-For', 'X-Real-IP', 'Forwarded', 'X-Forwarded-Host', 'X-Forwarded-Proto', 'X-Forwarded-Port', 'Via',
                  'CF-Connecting-IP', 'True-Client-IP'):
            self.assertFalse(verdict({h: '1.2.3.4'}, {'REMOTE_ADDR': '127.0.0.1'}), h)
        # a public client cannot make itself look local: Host is the only thing it controls and nginx adds the others
        self.assertFalse(verdict({'Host': '127.0.0.1', 'X-Real-IP': '203.0.113.9'}, {'REMOTE_ADDR': '127.0.0.1'}))

    def test_through_nginx_without_a_session_every_route_is_refused_and_nothing_runs(self):
        antenna = orch.get_antenna_store if hasattr(orch, 'get_antenna_store') else None
        from graphops_rf_antenna import get_antenna_store
        before = get_antenna_store().current().get('state')
        for path, body in ROUTES:
            r = self.post(path, body, headers=NGINX)
            self.assertEqual(r.status_code, 401, (path, r.status_code, r.get_data()[:120]))
        self.assertEqual(self.calls, [], 'a refused request must not reach a child instance')
        self.assertEqual(get_antenna_store().current().get('state'), before)

    def test_a_forged_loopback_host_through_nginx_is_still_refused(self):
        for path, body in ROUTES:
            h = dict(NGINX, Host='127.0.0.1')
            self.assertEqual(self.post(path, body, headers=h).status_code, 401, path)
        self.assertEqual(self.calls, [])

    def test_a_bad_or_unknown_bearer_through_nginx_is_refused(self):
        for tok in ('nope', '', 'Bearer'):
            r = self.post('/api/graphops/rf-antenna/declare', {'antenna_id': 'nesdr-smart-uhf'},
                          headers=dict(NGINX, Authorization='Bearer ' + tok))
            self.assertEqual(r.status_code, 401, tok)

    def test_a_valid_session_through_nginx_still_works(self):
        r = self.post('/api/graphops/directives/explain-coverage-cell', {'sample': {}}, headers=dict(NGINX, Authorization='Bearer good-token'))
        self.assertEqual(r.status_code, 400)             # past authentication: the empty sample is the handler's own refusal
        r = self.post('/api/graphops/conversation', {'question': 'x'}, headers=dict(NGINX, Authorization='Bearer good-token'))
        self.assertNotEqual(r.status_code, 401)
        self.assertTrue(self.calls, 'an authenticated request is forwarded to the child')

    def test_the_tak_ml_passthrough_needs_a_session_through_nginx(self):
        path, body = '/api/tak-ml/kserve/infer', {'features': [0.0] * 7}
        self.assertEqual(self.post(path, body, headers=NGINX).status_code, 401)
        self.assertEqual(self.post(path, body, headers=dict(NGINX, **{'X-Session-Token': 'nope'})).status_code, 401)
        self.assertEqual(self.calls, [])
        for hdr in ({'X-Session-Token': 'good-token'}, {'Authorization': 'Bearer good-token'}):
            self.assertEqual(self.post(path, body, headers=dict(NGINX, **hdr)).status_code, 200, hdr)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.post(path, body, headers={'Host': '127.0.0.1:5001'}).status_code, 200)

    def test_a_direct_local_client_still_works_without_a_session(self):
        for path, body in ROUTES:
            r = self.post(path, body, headers={'Host': '127.0.0.1:5001'})
            self.assertNotEqual(r.status_code, 401, path)

    def test_bundle_requester_is_not_loopback_for_public_traffic(self):
        for headers, expected in (({'Host': '127.0.0.1:5001'}, 'loopback'), (NGINX, 'bearer')):
            with orch.app.test_request_context('/x', headers=headers, environ_overrides=LOOP):
                self.assertEqual(orch._bundle_requester(), expected)

    def test_every_loopback_exemption_goes_through_the_one_predicate(self):
        import re
        src = open(orch.__file__, encoding='utf8').read()
        start = src.index('def _is_direct_local_request')
        src = src[:start] + src[src.index('\n\n\n', start):]          # the predicate itself is where the address check lives
        uses = [src.count('\n', 0, m.start()) + 1 for m in re.finditer(r"request\.remote_addr\s+(?:not\s+)?in\b", src)]
        self.assertEqual(uses, [], 'trust decisions must use _is_direct_local_request(), not remote_addr alone (lines above)')


if __name__ == '__main__':
    unittest.main(verbosity=2)
