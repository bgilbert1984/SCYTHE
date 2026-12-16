import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests

import scythe_orchestrator as orch
from scythe_orchestrator import (_bootstrap_instance_when_ready, _get_primary_instance_port,
                                 _instances, _registry_lock, _valid_instance_id)


class _Response:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f'HTTP {self.status_code}')

    def json(self):
        return self.payload


class _Session:
    def __init__(self, counts, fail_first_get=False):
        self.counts = iter(counts)
        self.fail_first_get = fail_first_get
        self.get_calls = 0
        self.posts = []

    def get(self, url, timeout):
        self.get_calls += 1
        if self.fail_first_get and self.get_calls == 1:
            raise requests.ConnectionError('listener not ready')
        return _Response({'count': next(self.counts)})

    def post(self, url, json, timeout, headers=None):
        self.posts.append((url, json))
        self.post_headers = headers
        return _Response({'instance_id': 'scythe-bootstrap'}, status=201)


class BootstrapInstanceTests(unittest.TestCase):
    def tearDown(self):
        with _registry_lock:
            _instances.clear()

    def test_existing_registry_is_left_untouched(self):
        session = _Session([1])
        ok = _bootstrap_instance_when_ready('http://127.0.0.1:5001', 'Live GraphOps',
                                            session=session, timeout=1, sleep=lambda _: None)
        self.assertTrue(ok)
        self.assertEqual(session.posts, [])

    def test_waits_for_listener_then_creates_exactly_one_child(self):
        session = _Session([0], fail_first_get=True)
        ticks = iter([0.0, 0.1, 0.2, 0.3])
        ok = _bootstrap_instance_when_ready('http://127.0.0.1:5001/', 'Live GraphOps',
                                            session=session, timeout=1, sleep=lambda _: None,
                                            monotonic=lambda: next(ticks))
        self.assertTrue(ok)
        self.assertEqual(len(session.posts), 1)
        self.assertEqual(session.posts[0][1], {'name': 'Live GraphOps'})

    def test_a_pinned_id_is_sent_with_the_creation_request(self):
        session = _Session([0])
        ok = _bootstrap_instance_when_ready('http://127.0.0.1:5001', 'Live GraphOps', instance_id='scythe-4744f01e',
                                            session=session, timeout=1, sleep=lambda _: None)
        self.assertTrue(ok)
        self.assertEqual(session.posts[0][1], {'name': 'Live GraphOps', 'instance_id': 'scythe-4744f01e'})

    def test_instance_id_shape(self):
        for good in ('scythe-4744f01e', 'scythe-00000000', 'scythe-abcdef12'):
            self.assertTrue(_valid_instance_id(good), good)
        for bad in ('', None, 'scythe-4744F01E', 'scythe-4744f01', 'scythe-4744f01ef', '../scythe-4744f01e', 'scythe-4744f01e/..',
                    'scythe-4744f01e\n', 'other-4744f01e', 12345678):
            self.assertFalse(_valid_instance_id(bad), repr(bad))

    def test_transient_starting_instance_remains_routable(self):
        with _registry_lock:
            _instances['busy-child'] = {'status': 'starting', 'port': 37471,
                                        'info': {'node_count': 213}}
        self.assertEqual(_get_primary_instance_port(), 37471)


class SpawnWithPinnedIdTests(unittest.TestCase):
    """POST /api/scythe/instances/new with an instance_id (no real child process is started)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.client = orch.app.test_client()
        self.popen = mock.patch.object(orch.subprocess, 'Popen', return_value=mock.Mock(pid=4242)).start()
        mock.patch.object(orch, '_SCRIPT_DIR', self.root).start()
        with _registry_lock:
            _instances.clear()

    def tearDown(self):
        mock.patch.stopall()
        with _registry_lock:
            _instances.clear()
        self.tmp.cleanup()

    def _spawn(self, body):
        return self.client.post('/api/scythe/instances/new', json=body, headers={'X-Internal-Token': orch._INTERNAL_TOKEN})

    def test_a_pinned_id_reuses_its_data_directory_and_leaves_it_alone(self):
        d = self.root / 'instances' / 'scythe-4744f01e'
        d.mkdir(parents=True)
        (d / 'scythe_events.duckdb').write_bytes(b'existing events')
        r = self._spawn({'name': 'Live GraphOps', 'instance_id': 'scythe-4744f01e'})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()['instance_id'], 'scythe-4744f01e')
        self.assertEqual((d / 'scythe_events.duckdb').read_bytes(), b'existing events')
        cmd = self.popen.call_args[0][0]
        self.assertEqual(cmd[cmd.index('--instance-id') + 1], 'scythe-4744f01e')
        self.assertEqual(cmd[cmd.index('--data-dir') + 1], str(d))
        self.assertEqual(len(list((self.root / 'instances').iterdir())), 1)

    def test_an_id_already_registered_is_refused_and_starts_nothing(self):
        with _registry_lock:
            _instances['scythe-4744f01e'] = {'status': 'running', 'port': 1}
        r = self._spawn({'instance_id': 'scythe-4744f01e'})
        self.assertEqual(r.status_code, 409)
        self.popen.assert_not_called()

    def test_a_malformed_id_is_refused_and_makes_no_directory(self):
        for bad in ('../../etc', 'scythe-XYZ', 'scythe-4744f01e/../x', 'x'):
            r = self._spawn({'instance_id': bad})
            self.assertEqual(r.status_code, 400, bad)
        self.popen.assert_not_called()
        self.assertFalse((self.root / 'instances').exists())

    def test_without_an_id_a_fresh_random_one_is_made(self):
        a, b = self._spawn({'name': 'a'}).get_json()['instance_id'], self._spawn({'name': 'b'}).get_json()['instance_id']
        self.assertNotEqual(a, b)
        self.assertTrue(_valid_instance_id(a) and _valid_instance_id(b))


if __name__ == '__main__':
    unittest.main()
