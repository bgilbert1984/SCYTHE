import datetime
import importlib.util
import os
import tempfile
import types
import unittest

_spec = importlib.util.spec_from_file_location(
    "dedirock_graph_cycle", os.path.join(os.path.dirname(__file__), "scripts", "dedirock_graph_cycle.py"))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

IID = "scythe-8e8d990d"


class Helpers(unittest.TestCase):
    def test_instance_id_shape(self):
        self.assertEqual(mod.check_instance_id(IID), IID)
        for bad in ("", "scythe-XYZ", "scythe-8e8d990", "scythe-8E8D990D", "x"):
            with self.assertRaises(ValueError):
                mod.check_instance_id(bad)

    def test_archive_name_is_timestamped_and_never_the_live_name(self):
        n = mod.archive_name(datetime.datetime(2026, 12, 9, 13, 46, 5))
        self.assertEqual(n, "hypergraph_snapshot.archived_20261209T134605.json")
        self.assertNotEqual(n, "hypergraph_snapshot.json")

    def test_argv_for_instance_replaces_identity_only(self):
        argv = ["python", "srv.py", "--host", "127.0.0.1", "--port", "40203", "--instance-id", "scythe-40b3aed4", "--data-dir", "/d/scythe-40b3aed4",
                "--internal-token", "SECRET", "--takml-url", "http://localhost:8234"]
        out = mod.argv_for_instance(argv, IID, "/d/" + IID, 44337)
        self.assertEqual(out[out.index("--instance-id") + 1], IID)
        self.assertEqual(out[out.index("--data-dir") + 1], "/d/" + IID)
        self.assertEqual(out[out.index("--port") + 1], "44337")
        self.assertEqual(out[out.index("--internal-token") + 1], "SECRET")
        self.assertEqual(argv[argv.index("--port") + 1], "40203")                     # the input is not modified
        with self.assertRaises(ValueError):
            mod.argv_for_instance(["python", "srv.py"], IID, "/d", 1)

    def test_secrets_are_hidden_when_printed(self):
        self.assertEqual(mod.redact(["x", "--internal-token", "SECRET", "--port", "1"]), ["x", "--internal-token", "***", "--port", "1"])

    def test_stray_children_and_fallback(self):
        reg = {"instances": [{"id": "scythe-40b3aed4"}, {"id": IID}]}
        self.assertEqual([i["id"] for i in mod.stray_children(reg, IID)], ["scythe-40b3aed4"])
        self.assertTrue(mod.needs_fallback("scythe-40b3aed4", IID))
        self.assertFalse(mod.needs_fallback(IID, IID))
        self.assertEqual(mod.registry_ids(reg), ["scythe-40b3aed4", IID])

    def test_a_snapshot_left_in_place_blocks_the_start(self):
        with self.assertRaises(RuntimeError):
            mod.check_plan_guards(True)
        mod.check_plan_guards(False)

    def test_remote_scripts_render_to_valid_python(self):
        compile(mod.REMOTE_RESTART.format(want=IID, port=44337, name="dedirock-suricata", orch=mod.ORCH), "restart", "exec")


class ClearOrder(unittest.TestCase):
    """cmd_clear with every remote call replaced by a recorder."""

    def setUp(self):
        self.calls = []
        self.saved = {k: getattr(mod, k) for k in ("ssh", "remote_py", "remote_registry", "fetch_remote_file", "wait_ready")}
        reg = {"instances": [{"id": IID, "name": "dedirock-suricata", "port": 44337, "pid": 123, "status": "ready"}]}
        mod.remote_registry = lambda host: reg
        mod.ssh = lambda host, cmd, **kw: (self.calls.append(("ssh", cmd)) or types.SimpleNamespace(stdout=("no" if "test -e" in cmd else "{}"), stderr="", returncode=0))
        mod.remote_py = lambda host, script, timeout=600: (self.calls.append(("py", "restart" if "orchestrator created" in script else "archive")) or
                                                           ("a" * 64 + " 10" if "rename" in script and "restart" not in script else "restarted"))
        mod.fetch_remote_file = lambda host, remote, local: (self.calls.append(("fetch", remote)) or ("a" * 64, 10))
        mod.wait_ready = lambda host, iid, timeout=120: {"id": iid, "name": "dedirock-suricata", "port": 44337, "status": "ready", "info": {"node_count": 0}}

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(mod, k, v)

    def args(self, yes):
        return types.SimpleNamespace(instance=IID, host="h", name=None, out=tempfile.mkdtemp(), yes=yes)

    def test_without_yes_nothing_is_changed(self):
        self.assertIsNone(mod.cmd_clear(self.args(False)))
        self.assertEqual(self.calls, [])

    def test_with_yes_the_order_is_stop_archive_restart_check(self):
        mod.cmd_clear(self.args(True))
        kinds = [(k, v) for k, v in self.calls if k != "ssh" or "DELETE" in v]
        order = [("DELETE" if k == "ssh" else v) for k, v in kinds if k in ("ssh", "py", "fetch")]
        self.assertEqual(order[0], "DELETE")
        self.assertLess(order.index("DELETE"), order.index("archive"))
        self.assertLess(order.index("archive"), order.index("restart"))
        self.assertLess(order.index("restart"), [i for i, x in enumerate(order) if x.startswith("~/SCYTHE/instances/")][0])

    def test_unregistered_instance_is_refused(self):
        mod.remote_registry = lambda host: {"instances": []}
        with self.assertRaises(RuntimeError):
            mod.cmd_clear(self.args(True))
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
