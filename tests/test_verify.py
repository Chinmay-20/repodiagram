import tempfile
import unittest
from pathlib import Path

from repodiagram import verify
from repodiagram.tools import RepoTools
from tests.helpers import SHOP, node, sample_diagram


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.tools = RepoTools(SHOP)

    def test_sample_passes(self):
        diagram, errors = verify.check(sample_diagram(), self.tools)
        self.assertEqual(errors, [])
        self.assertEqual(sum(len(s["nodes"]) for s in diagram["stages"]), 5)

    def test_moves_line_to_the_symbol_within_the_window(self):
        raw = sample_diagram()
        node(raw, 0, "place")["line"] = 9
        diagram, errors = verify.check(raw, self.tools)
        self.assertEqual(errors, [])
        self.assertEqual(node(diagram, 0, "place")["line"], 7)

    def test_wrong_line_drops_the_node_and_its_edges(self):
        raw = sample_diagram()
        node(raw, 0, "place")["line"] = 2
        diagram, errors = verify.check(raw, self.tools)
        self.assertEqual(len(errors), 1)
        self.assertIn("it appears on line(s) 7", errors[0])
        stage = diagram["stages"][0]
        self.assertEqual([n["id"] for n in stage["nodes"]], ["main"])
        self.assertEqual(stage["edges"], [])

    def test_reports_missing_file_symbol_and_bad_kind(self):
        raw = sample_diagram()
        nodes = raw["stages"][1]["nodes"]
        nodes[0]["file"] = "shop/missing.py"
        nodes[1]["symbol"] = "TAXES"
        nodes[2]["kind"] = "database"
        diagram, errors = verify.check(raw, self.tools)
        joined = "\n".join(errors)
        self.assertIn("no such file: shop/missing.py", joined)
        self.assertIn("'TAXES' does not appear in shop/pricing.py", joined)
        self.assertIn("'kind' must be one of", joined)
        self.assertIn("no node passed the checks", joined)
        self.assertEqual(len(diagram["stages"]), 1)

    def test_refuses_path_outside_repo(self):
        raw = sample_diagram()
        node(raw, 0, "main")["file"] = "../README.md"
        _, errors = verify.check(raw, self.tools)
        self.assertIn("without '..'", errors[0])

    def test_reports_edge_to_unknown_node(self):
        raw = sample_diagram()
        raw["stages"][0]["edges"].append({"from": "main", "to": "ghost", "label": "calls"})
        _, errors = verify.check(raw, self.tools)
        self.assertEqual(len(errors), 1)
        self.assertIn("unknown node id ghost", errors[0])

    def test_rejects_weak_symbol_and_non_integer_line(self):
        raw = sample_diagram()
        node(raw, 0, "main")["symbol"] = "()"
        node(raw, 0, "place")["line"] = "7"
        _, errors = verify.check(raw, self.tools)
        self.assertIn("'symbol' must be", errors[0])
        self.assertIn("'line' must be an integer", errors[1])

    def test_ignores_whitespace_differences(self):
        raw = sample_diagram()
        node(raw, 0, "main")["symbol"] = "def   main"
        _, errors = verify.check(raw, self.tools)
        self.assertEqual(errors, [])

    def test_nothing_valid_returns_none(self):
        self.assertIsNone(verify.check({"title": "x", "summary": "y", "stages": []}, self.tools)[0])
        self.assertEqual(verify.check("not json", self.tools), (None, ["the diagram must be a JSON object"]))


class SymbolNameTest(unittest.TestCase):
    """A symbol made only of keywords would match almost any line, so it must contain a name."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        (root / "a.py").write_text("def one():\n    return 1\n\ndef two(self):\n    return 2\n")
        self.tools = RepoTools(root)

    def tearDown(self):
        self._tmp.cleanup()

    def submit(self, symbol, line=4):
        raw = {"title": "T", "summary": "S", "stages": [{"id": "s", "title": "Stage", "summary": "S", "edges": [],
               "nodes": [{"id": "n", "label": "Two", "kind": "logic", "file": "a.py", "line": line,
                          "symbol": symbol, "description": "A function."}]}]}
        return verify.check(raw, self.tools)

    def test_keyword_only_symbols_are_rejected(self):
        for symbol in ("def", "return", "self.", "def (self)"):
            diagram, errors = self.submit(symbol)
            self.assertIsNone(diagram, symbol)
            self.assertIn("must be the name of the thing", errors[0])

    def test_named_symbols_still_pass(self):
        diagram, errors = self.submit("def two")
        self.assertEqual(errors, [])
        self.assertEqual(diagram["stages"][0]["nodes"][0]["line"], 4)

    def test_names(self):
        self.assertEqual(verify.names("def send(self, data)"), ["send", "data"])
        self.assertEqual(verify.names("class Session:"), ["Session"])
        self.assertEqual(verify.names("def"), [])


if __name__ == "__main__":
    unittest.main()
