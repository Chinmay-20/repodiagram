import io
import json
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from repodiagram import evaluate, verify
from repodiagram.__main__ import main
from repodiagram.tools import RepoTools
from tests.helpers import SHOP, sample_diagram


class CliTest(unittest.TestCase):
    def test_render_then_eval(self):
        with tempfile.TemporaryDirectory() as tmp:
            diagram_file = Path(tmp, "diagram.json")
            diagram_file.write_text(json.dumps(sample_diagram()))
            out = Path(tmp, "views")
            with redirect_stdout(io.StringIO()):
                code = main(["render", str(diagram_file), "--repo", str(SHOP), "--out", str(out),
                             "--link-template", "https://code.example/{path}#L{line}"])
            self.assertEqual(code, 0)
            ET.parse(out / "diagram.drawio")
            self.assertIn("[shop/cli.py:6](https://code.example/shop/cli.py#L6)",
                          (out / "walkthrough.md").read_text())

            key = Path(tmp, "expected.json")
            key.write_text(json.dumps({"components": [{"name": "Main", "file": "shop/cli.py", "symbol": "def main"}]}))
            printed = io.StringIO()
            with redirect_stdout(printed):
                self.assertEqual(main(["eval", str(diagram_file), "--expected", str(key)]), 0)
            self.assertIn("recall: 1/1", printed.getvalue())

    def test_run_writes_every_output(self):
        from tests.test_suite import ScriptedModel

        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()) as printed, \
                mock.patch("repodiagram.__main__._model", return_value=ScriptedModel([[sample_diagram()]])):
            self.assertEqual(main(["run", str(SHOP), "--out", tmp]), 0)
            names = sorted(path.name for path in Path(tmp).iterdir())
            stats = json.loads(Path(tmp, "stats.json").read_text())
        self.assertEqual(names, ["diagram.drawio", "diagram.json", "stats.json", "trace.jsonl", "walkthrough.md"])
        self.assertEqual(stats["attempts"], [{"proposed": 5, "verified": 5, "errors": 0}])
        self.assertIn("5 boxes in 2 stages", printed.getvalue())

    def test_run_needs_a_model_id(self):
        with mock.patch.dict(os.environ), redirect_stderr(io.StringIO()):
            os.environ.pop("REPODIAGRAM_MODEL", None)
            self.assertEqual(main(["run", str(SHOP)]), 2)


class EvaluateTest(unittest.TestCase):
    def test_recall(self):
        diagram, _ = verify.check(sample_diagram(), RepoTools(SHOP))
        expected = {"components": [
            {"name": "CLI entry point", "file": "shop/cli.py", "symbol": "def main"},
            {"name": "Order storage", "file": "./shop/storage.py"},
            {"name": "Payment", "file": "shop/payment.py", "symbol": "def charge"},
        ]}
        result = evaluate.score(diagram, expected)
        self.assertAlmostEqual(result["recall"], 2 / 3)
        self.assertEqual([m["name"] for m in result["missed"]], ["Payment"])
        self.assertEqual(result["found"][0]["matched"], "Read the command / CLI main")


class EvaluateMatchTest(unittest.TestCase):
    @staticmethod
    def score(node_symbol, key_symbol):
        diagram = {"stages": [{"title": "S", "nodes": [{"label": "N", "file": "a.py", "symbol": node_symbol}]}]}
        return evaluate.score(diagram, {"components": [{"file": "a.py", "symbol": key_symbol}]})["recall"]

    def test_keyword_only_node_symbol_matches_nothing(self):
        self.assertEqual(self.score("def", "def something_else"), 0.0)

    def test_either_symbol_may_contain_the_other(self):
        self.assertEqual(self.score("def main(argv)", "def main"), 1.0)
        self.assertEqual(self.score("def main", "def main(argv: list[str])"), 1.0)

    def test_different_names_do_not_match(self):
        self.assertEqual(self.score("def save", "def load"), 0.0)


if __name__ == "__main__":
    unittest.main()
