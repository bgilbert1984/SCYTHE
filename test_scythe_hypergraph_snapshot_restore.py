import json, os, tempfile, unittest, logging
import hypergraph_engine as he


def _node(i):
    return {'id': f'host:10.0.0.{i}', 'kind': 'network_host', 'labels': {}, 'metadata': {}}


def _populated(n=3):
    e = he.HypergraphEngine()
    for i in range(n):
        e.add_node(_node(i))
    return e


class SnapshotRestoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'hypergraph_snapshot.json')

    def test_roundtrip(self):
        _populated().save_snapshot(self.path)
        e = he.HypergraphEngine()
        self.assertTrue(e.load_snapshot(self.path))
        self.assertEqual(len(e.nodes), 3)
        self.assertEqual(e.last_snapshot_load['node_failures'], 0)

    def test_restore_failure_is_not_success_and_is_logged(self):
        _populated().save_snapshot(self.path)
        e = he.HypergraphEngine()

        def refuse(node):
            raise PermissionError('guarded')
        e.add_node = refuse
        with self.assertLogs('hypergraph_engine.snapshot', level='ERROR') as cm:
            self.assertFalse(e.load_snapshot(self.path))
        self.assertIn('dropped 3/3 nodes', cm.output[0])
        self.assertEqual(e.last_snapshot_load['node_failures'], 3)

    def test_empty_dump_does_not_replace_populated_snapshot(self):
        _populated().save_snapshot(self.path)
        before = open(self.path).read()
        with self.assertLogs('hypergraph_engine.snapshot', level='WARNING'):
            he.HypergraphEngine().save_snapshot(self.path)
        self.assertEqual(open(self.path).read(), before)

    def test_empty_dump_written_when_nothing_to_lose(self):
        he.HypergraphEngine().save_snapshot(self.path)
        self.assertEqual(json.load(open(self.path))['nodes'], [])
        he.HypergraphEngine().save_snapshot(self.path)  # empty over empty is fine

    def test_populated_dump_replaces_populated(self):
        _populated(2).save_snapshot(self.path)
        _populated(5).save_snapshot(self.path)
        self.assertEqual(len(json.load(open(self.path))['nodes']), 5)

    def test_restore_works_under_the_writebus_kernel_guard(self):
        from writebus import WriteBus, WriteBusKernelViolation
        _populated(4).save_snapshot(self.path)
        e = he.HypergraphEngine()
        WriteBus(None, e, strict_no_bypass=True,
                 writebus_db_path=os.path.join(self.dir, 'wb.sqlite3'))
        with self.assertRaises(WriteBusKernelViolation):
            e.add_node(_node(99))  # the guard is really on
        self.assertTrue(e.load_snapshot(self.path))
        self.assertEqual(len(e.nodes), 4)
        self.assertEqual(e.last_snapshot_load['node_failures'], 0)
        with self.assertRaises(WriteBusKernelViolation):
            e.add_node(_node(98))  # and the scope did not leak


if __name__ == '__main__':
    unittest.main()
