import copy
import tempfile
import unittest
from pathlib import Path

from repodiagram import agent
from repodiagram.tools import RepoTools
from tests.helpers import SHOP, sample_diagram


def use(use_id, name, args):
    return {"toolUse": {"toolUseId": use_id, "name": name, "input": args}}


def reply(*blocks, stop="tool_use"):
    return {"output": {"message": {"role": "assistant", "content": list(blocks)}},
            "stopReason": stop, "usage": {"inputTokens": 100, "outputTokens": 10}}


class FakeModel:
    """Plays back scripted replies and checks that every conversation it receives follows the Converse rules."""

    def __init__(self, test, replies):
        self.test, self.replies, self.sent = test, list(replies), []

    def converse(self, system, messages, tools):
        self.test.assertIn("submit_diagram", [t["toolSpec"]["name"] for t in tools])
        check_conversation(self.test, messages)
        self.sent.append(copy.deepcopy(messages))
        return self.replies.pop(0)


def check_conversation(test, messages):
    """Roles alternate starting with the user, and every toolUse is answered in the next message."""
    test.assertEqual(messages[0]["role"], "user")
    test.assertEqual(messages[-1]["role"], "user")
    for before, after in zip(messages, messages[1:]):
        test.assertNotEqual(before["role"], after["role"])
        asked = {b["toolUse"]["toolUseId"] for b in before["content"] if "toolUse" in b}
        answered = {b["toolResult"]["toolUseId"] for b in after["content"] if "toolResult" in b}
        test.assertEqual(asked, answered)


class AgentTest(unittest.TestCase):
    def setUp(self):
        self.tools = RepoTools(SHOP)

    def test_explores_then_fixes_a_rejected_submission(self):
        bad = sample_diagram()
        bad["stages"][0]["nodes"][1]["line"] = 2
        model = FakeModel(self, [
            reply({"text": "Looking at the layout."}, use("t1", "list_dir", {})),
            reply(use("t2", "read_file", {"path": "shop/cli.py"}), use("t3", "grep", {"pattern": "def place_order"})),
            reply(use("t4", "submit_diagram", bad)),
            reply(use("t5", "submit_diagram", sample_diagram())),
        ])
        result = agent.run(model, self.tools, "how an order is placed")
        self.assertEqual(result.errors, [])
        self.assertEqual(result.stats["verified_nodes"], 5)
        self.assertEqual((result.stats["turns"], result.stats["tool_calls"], result.stats["submits"]), (4, 5, 2))
        self.assertEqual(result.stats["input_tokens"], 400)
        listing = model.sent[1][-1]["content"][0]["toolResult"]
        self.assertIn("shop/", listing["content"][0]["text"])
        rejection = model.sent[3][-1]["content"][0]["toolResult"]
        self.assertEqual(rejection["status"], "error")
        self.assertIn("it appears on line(s) 7", rejection["content"][0]["text"])

    def test_keeps_the_verified_part_after_the_last_attempt(self):
        bad = sample_diagram()
        bad["stages"][1]["nodes"][2]["symbol"] = "def remove"
        model = FakeModel(self, [reply(use(f"t{n}", "submit_diagram", bad)) for n in range(3)])
        result = agent.run(model, self.tools, "orders", max_submits=3)
        self.assertEqual(result.stats["submits"], 3)
        self.assertEqual(result.stats["proposed_nodes"], 5)
        self.assertEqual(result.stats["verified_nodes"], 4)
        self.assertEqual(len(result.errors), 1)

    def test_gives_up_when_turns_run_out(self):
        model = FakeModel(self, [reply(use(f"t{n}", "list_dir", {})) for n in range(4)])
        result = agent.run(model, self.tools, "orders", max_turns=4)
        self.assertIsNone(result.diagram)
        self.assertIn("within 4 turns", result.errors[0])
        reminder = model.sent[1][-1]["content"][0]["toolResult"]["content"][-1]["text"]
        self.assertIn("Only 3 turns left", reminder)

    def test_nudges_when_the_model_answers_without_tools(self):
        model = FakeModel(self, [
            reply({"text": "Here is my answer."}, stop="end_turn"),
            reply(use("t1", "submit_diagram", sample_diagram())),
        ])
        result = agent.run(model, self.tools, "orders")
        self.assertEqual(result.errors, [])
        self.assertIn("tool calls only", model.sent[1][-1]["content"][0]["text"])

    def test_drops_a_half_written_tool_call_when_cut_off(self):
        model = FakeModel(self, [
            reply({"text": "Submitting."}, use("t1", "submit_diagram", {"title": "Shop"}), stop="max_tokens"),
            reply(use("t2", "submit_diagram", sample_diagram())),
        ])
        result = agent.run(model, self.tools, "orders")
        self.assertEqual(result.stats["submits"], 1)
        self.assertEqual(model.sent[1][1]["content"], [{"text": "Submitting."}])
        self.assertIn("cut off", model.sent[1][2]["content"][0]["text"])

    def test_tool_errors_go_back_to_the_model(self):
        model = FakeModel(self, [
            reply(use("t1", "read_file", {"path": "../secret"})),
            reply(use("t2", "submit_diagram", sample_diagram())),
        ])
        agent.run(model, self.tools, "orders")
        result = model.sent[1][-1]["content"][0]["toolResult"]
        self.assertEqual(result["status"], "error")
        self.assertIn("without '..'", result["content"][0]["text"])


class BestAttemptTest(unittest.TestCase):
    """When no attempt fully passes, the one with the most verified nodes is kept, not the last one."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        (root / "m.py").write_text("".join(f"def f{i}():\n    pass\n" for i in range(6)))
        self.tools = RepoTools(root)

    def tearDown(self):
        self._tmp.cleanup()

    @staticmethod
    def diagram(good, bad=1):
        nodes = [{"id": f"g{i}", "label": "Fn", "kind": "logic", "file": "m.py", "line": 2 * i + 1,
                  "symbol": f"def f{i}", "description": "A function."} for i in range(good)]
        nodes += [{"id": f"b{i}", "label": "Fn", "kind": "logic", "file": "m.py", "line": 1,
                   "symbol": "def missing", "description": "Not in the file."} for i in range(bad)]
        return {"title": "T", "summary": "S", "stages": [
            {"id": "s", "title": "Stage", "summary": "S", "nodes": nodes, "edges": []}]}

    def test_keeps_the_attempt_with_most_verified_nodes(self):
        model = FakeModel(self, [reply(use("t1", "submit_diagram", self.diagram(5))),
                                 reply(use("t2", "submit_diagram", self.diagram(1)))])
        result = agent.run(model, self.tools, "q", max_submits=2)
        self.assertEqual(result.stats["submits"], 2)
        self.assertEqual(result.stats["verified_nodes"], 5)
        self.assertEqual(len(result.errors), 1)

    def test_a_fully_passing_attempt_wins_even_if_smaller(self):
        model = FakeModel(self, [reply(use("t1", "submit_diagram", self.diagram(5))),
                                 reply(use("t2", "submit_diagram", self.diagram(3, bad=0)))])
        result = agent.run(model, self.tools, "q", max_submits=3)
        self.assertEqual(result.errors, [])
        self.assertEqual(result.stats["verified_nodes"], 3)


if __name__ == "__main__":
    unittest.main()
