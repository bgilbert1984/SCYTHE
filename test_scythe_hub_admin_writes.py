"""Antenna declaration, RF observation ingest and Eve ingest on the hub need an administrator (or the internal token, or a direct local client).

Open registration (register.html) gives every new account the `operator` role, so "signed in" is not a statement about trust. These three writes
decide what the system says is attached (the declaration hash keys every RF product's signal chain), what sensors reported, and what the
graph contains. Requests below look like nginx forwarded them (proxy headers, public Host). No child instance is contacted: _proxy_post is
a recorder.
"""
import json
import unittest
from types import SimpleNamespace
from unittest import mock

import scythe_orchestrator as orch
from graphops_rf_antenna import get_antenna_store

NGINX = {'X-Real-IP': '203.0.113.9', 'X-Forwarded-For': '203.0.113.9', 'X-Forwarded-Proto': 'https', 'Host': 'spectrcyde.com'}
TOKENS = {'tok-observer': 'observer', 'tok-operator': 'operator', 'tok-supervisor': 'supervisor', 'tok-admin': 'admin'}
FRAME = {'sensor_id': 'NESDR-SMART-V5-14530058', 'sequence': 1, 'timestamp': 1000.0, 'center_frequency_hz': 100e6, 'peak_frequency_hz': 100e6,
         'sample_rate_hz': 2048000, 'peak_dbfs': -30.0, 'noise_floor_dbfs': -90.0, 'observation_origin': 'OPERATOR_SYNTHETIC'}
EVE = {'events': [{'event_id': 'eve-1', 'type': 'flow', 'timestamp': '2026-08-15T01:02:03Z',
                   'entities': [{'key': 'src_ip', 'value': '10.0.40.162'}, {'key': 'dest_ip', 'value': '239.255.255.250'}], 'edges': []}]}
WRITES = [('/api/graphops/rf-antenna/declare', {'antenna_id': 'nesdr-smart-uhf'}), ('/api/graphops/rf-observations', FRAME),
          ('/api/graphops/eve/events', EVE)]


class FakeOperators:
    def validate_session(self, token):
        return SimpleNamespace(operator_id='op-' + TOKENS[token]) if token in TOKENS else None

    def get_operator(self, operator_id):
        return SimpleNamespace(role=SimpleNamespace(value=operator_id[3:]))


class EvidenceWrites(unittest.TestCase):
    def setUp(self):
        self.proxied = []
        mock.patch.object(orch, 'operator_manager', FakeOperators()).start()
        mock.patch.object(orch, '_get_primary_instance_port', return_value=40001).start()
        mock.patch.object(orch, '_proxy_post', side_effect=lambda *a, **k: self.proxied.append(a[1]) or {'status': 'ok', 'committed': 0, 'rejected': []}).start()
        # a session that is valid but not an administrator would have passed the old check (any valid session)
        mock.patch.object(orch, 'validate_jwt', side_effect=lambda t: {'valid': True, 'userId': 'x'} if t in TOKENS else None).start()
        get_antenna_store().clear()
        self.client = orch.app.test_client()

    def tearDown(self):
        get_antenna_store().clear()
        mock.patch.stopall()

    def post(self, path, body, headers=None, env=None):
        return self.client.post(path, json=body, headers=dict(NGINX, **(headers or {})), environ_overrides=env or {'REMOTE_ADDR': '127.0.0.1'})

    def test_anonymous_gets_401_and_nothing_is_recorded(self):
        for path, body in WRITES:
            self.assertEqual(self.post(path, body).status_code, 401, path)
        self.assertEqual(get_antenna_store().current()['state'], 'UNDECLARED')
        self.assertEqual(self.proxied, [])

    def test_a_signed_in_non_admin_gets_403_whichever_header_carries_the_session(self):
        for tok in ('tok-observer', 'tok-operator', 'tok-supervisor'):
            for hdr in ({'Authorization': 'Bearer ' + tok}, {'X-Session-Token': tok}):
                for path, body in WRITES:
                    self.assertEqual(self.post(path, body, hdr).status_code, 403, (tok, hdr, path))
        self.assertEqual(get_antenna_store().current()['state'], 'UNDECLARED')
        self.assertEqual(self.proxied, [])

    def test_an_unknown_session_or_wrong_internal_token_is_refused(self):
        for hdr in ({'Authorization': 'Bearer nope'}, {'X-Internal-Token': 'nope'}, {'X-Session-Token': 'nope'}):
            for path, body in WRITES:
                self.assertEqual(self.post(path, body, hdr).status_code, 401, (hdr, path))
        self.assertEqual(self.proxied, [])

    def test_a_session_in_the_query_string_does_not_count(self):
        for path, body in WRITES:
            self.assertEqual(self.client.post(path + '?token=tok-admin', json=body, headers=NGINX, environ_overrides={'REMOTE_ADDR': '127.0.0.1'}).status_code, 401)

    def test_an_administrator_session_may_write(self):
        h = {'Authorization': 'Bearer tok-admin'}
        r = self.post('/api/graphops/rf-antenna/declare', {'antenna_id': 'nesdr-smart-uhf'}, h)
        self.assertEqual(r.status_code, 201, r.get_data())
        self.assertEqual(get_antenna_store().current()['antenna']['antenna_id'], 'nesdr-smart-uhf')
        self.assertIn(self.post('/api/graphops/rf-observations', FRAME, h).status_code, (201, 202))
        self.assertEqual(self.post('/api/graphops/eve/events', EVE, {'X-Session-Token': 'tok-admin'}).status_code, 200)
        self.assertTrue(self.proxied)

    def test_the_internal_token_and_a_direct_local_client_may_write(self):
        r = self.post('/api/graphops/eve/events', EVE, {'X-Internal-Token': orch._INTERNAL_TOKEN})
        self.assertEqual(r.status_code, 200)
        r = self.client.post('/api/graphops/eve/events', json=EVE, headers={'Host': '127.0.0.1:5001'}, environ_overrides={'REMOTE_ADDR': '127.0.0.1'})
        self.assertEqual(r.status_code, 200)       # the gRPC server's Eve forwarder: loopback, no proxy headers

    def test_reads_and_proposals_stay_open_to_a_signed_in_operator(self):
        # the tune route proposes, it never executes; it keeps the earlier rule (any valid session)
        r = self.post('/api/graphops/rf-tune/propose', {'frequency_hz': 101_700_000, 'mode': 'WFM'}, {'Authorization': 'Bearer tok-operator'})
        self.assertNotIn(r.status_code, (401, 403))
        r = self.post('/api/graphops/directives/preview', {}, {'Authorization': 'Bearer tok-operator'})
        self.assertNotIn(r.status_code, (401, 403))


if __name__ == '__main__':
    unittest.main(verbosity=2)
