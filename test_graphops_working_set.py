"""The DSL executor must report the nodes and edges its FOCUS/EXPAND/FILTER steps worked on, not only BEHAVIOR_QUERY's matches."""
import unittest

import graphops_copilot as gc
from graphops_graph_resolver import PinnedGraphEngine


class _View:
    def __init__(self, nodes, edges):
        self.nodes, self.edges = tuple(nodes), tuple(edges)


def _engine():
    nodes = [{"id": f"host:10.0.0.{i}", "kind": "network_host", "labels": {"ip": f"10.0.0.{i}"}, "metadata": {}} for i in range(1, 6)]
    edges = [{"id": f"flow:{i}", "kind": "network_flow", "nodes": [f"host:10.0.0.{i}", f"host:10.0.0.{i + 1}"], "labels": {"proto": "tcp"}, "metadata": {}} for i in range(1, 5)]
    return PinnedGraphEngine(_View(nodes, edges))


def _run(plan):
    result = gc.InvestigativeDSLExecutor(_engine(), None, None, None).run(plan)
    return result, gc.GraphOpsAgent._summarize_result(result)


class WorkingSetTests(unittest.TestCase):
    def test_focus_all_nodes_reports_the_nodes_it_covered(self):
        result, summary = _run(["WINDOW 1s", "FOCUS all_nodes", "ANALYZE degree_delta", "ASSESS"])
        self.assertEqual((len(result["found_nodes"]), summary["node_count"]), (5, 5))

    def test_focus_and_expand_report_the_neighbourhood_once(self):
        result, summary = _run(['FOCUS "host:10.0.0.3"', "EXPAND neighbors depth=1 limit=50", "ASSESS"])
        ids = [n["id"] for n in result["found_nodes"]]
        self.assertEqual(len(ids), len(set(ids)))                                     # de-duplicated
        self.assertIn("host:10.0.0.3", ids); self.assertIn("host:10.0.0.2", ids); self.assertIn("host:10.0.0.4", ids)
        self.assertEqual(len(result["found_edges"]), summary["edge_count"])
        self.assertGreaterEqual(summary["edge_count"], 2)

    def test_an_entity_that_is_not_in_the_graph_still_reports_nothing(self):
        result, summary = _run(['FOCUS "host:203.0.113.99"', "EXPAND neighbors", "ASSESS"])
        self.assertEqual((result["found_nodes"], result["found_edges"], summary["node_count"]), ([], [], 0))

    def test_a_verb_that_returns_its_own_found_nodes_is_not_overwritten(self):
        executor = gc.InvestigativeDSLExecutor(_engine(), None, None, None)
        executor._dispatch = lambda line: {"found_nodes": [{"id": "own"}]} if line.startswith("BEHAVIOR_QUERY") else {"focused": "all_nodes"}
        executor._focus_nodes = [{"id": "other"}]
        self.assertEqual(executor.run(["FOCUS all_nodes", "BEHAVIOR_QUERY x>1"])["found_nodes"], [{"id": "own"}])


if __name__ == "__main__":
    unittest.main()
