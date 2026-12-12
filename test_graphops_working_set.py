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


class PlanValidationTests(unittest.TestCase):
    def _agent(self, raw):
        agent = gc.GraphOpsAgent.__new__(gc.GraphOpsAgent)
        agent._llm_call = lambda system, user, **kw: raw
        return agent

    CONTEXT = {"question": "Which hosts does 10.0.0.3 talk to?", "entities": {}, "primary": None, "steps": [], "dsl_hints": [], "rag_context": ""}

    def test_the_verb_set_matches_the_dispatcher(self):
        import inspect, re
        source = inspect.getsource(gc.InvestigativeDSLExecutor._dispatch)
        self.assertEqual(set(re.findall(r'verb == "([A-Z_]+)"', source)), set(gc.DSL_VERBS))

    def test_a_template_echo_falls_back_to_the_rule_based_plan(self):
        import json
        raw = json.dumps({"plan": ["VERB arg..."] * 26})
        plan = self._agent(raw)._plan(dict(self.CONTEXT))
        self.assertEqual(plan, self._agent(None)._fallback_plan(dict(self.CONTEXT)))
        self.assertNotIn("VERB arg...", plan)

    def test_prose_and_unknown_verbs_are_dropped_but_real_lines_are_kept_and_capped(self):
        import json
        lines = ["Here is my plan:", "DROP TABLE x", 'FOCUS "host:10.0.0.3"', "expand neighbors depth=1", "ASSESS"] + ["ANALYZE fanout"] * 30
        plan = self._agent(json.dumps({"plan": lines}))._plan(dict(self.CONTEXT))
        self.assertEqual(plan[:3], ['FOCUS "host:10.0.0.3"', "expand neighbors depth=1", "ASSESS"])
        self.assertLessEqual(len(plan), gc.MAX_PLAN_LINES)
        self.assertTrue(all(line.split()[0].upper() in gc.DSL_VERBS for line in plan))

    def test_non_json_output_falls_back(self):
        plan = self._agent("I think you should look at the host.")._plan(dict(self.CONTEXT))
        self.assertTrue(plan and plan[-1] == "ASSESS")


class EntityAwareFallbackTests(unittest.TestCase):
    def test_a_named_entity_is_focused_instead_of_the_whole_graph(self):
        agent = gc.GraphOpsAgent.__new__(gc.GraphOpsAgent)
        plan = agent._fallback_plan({"question": "Tell me about it", "primary": "192.255.214.141", "dsl_hints": []})
        self.assertEqual(plan, ['FOCUS "192.255.214.141"', "EXPAND neighbors depth=1 limit=50", "ASSESS"])

    def test_example_entities_and_no_entity_keep_the_generic_plan(self):
        agent = gc.GraphOpsAgent.__new__(gc.GraphOpsAgent)
        for primary in (None, "10.0.0.1"):
            plan = agent._fallback_plan({"question": "Tell me about it", "primary": primary, "dsl_hints": []})
            self.assertEqual(plan[1], "FOCUS all_nodes")
