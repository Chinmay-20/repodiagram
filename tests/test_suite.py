import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from repodiagram import suite
from repodiagram.__main__ import main
from tests.helpers import SHOP, sample_diagram

CASES = Path(__file__).resolve().parents[1] / "evals" / "cases"


def submit(diagram):
    return {"output": {"message": {"role": "assistant", "content": [
        {"toolUse": {"toolUseId": "t1", "name": "submit_diagram", "input": diagram}}]}},
        "stopReason": "tool_use", "usage": {"inputTokens": 100, "outputTokens": 10}}


class ScriptedModel:
    """Each run gets the next script: a list of diagrams to submit, one per turn."""

    def __init__(self, scripts):
        self.scripts, self.queue = list(scripts), []

    def converse(self, system, messages, tools):
        if len(messages) == 1:  # a new run starts with only the first prompt
            self.queue = list(self.scripts.pop(0))
        return submit(self.queue.pop(0))


class CrashingModel:
    def converse(self, system, messages, tools):
        raise RuntimeError("throttled")


def case(**changes):
    data = {"name": "shop", "question": "How is an order placed?", "repo": {"path": str(SHOP)},
            "components": [{"name": "CLI entry point", "file": "shop/cli.py", "symbol": "def main"},
                           {"name": "Order storage", "file": "shop/storage.py", "symbol": "def save"},
                           {"name": "Price lookup", "file": "shop/pricing.py", "symbol": "def price_for"}]}
    data.update(changes)
    return data


class SuiteTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        (self.tmp / "cases").mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def write_case(self, data, name="shop.json"):
        (self.tmp / "cases" / name).write_text(json.dumps(data))

    def run_suite(self, model, runs=2, prices=None):
        cases = suite.load_cases(self.tmp / "cases")
        return suite.run_suite(cases, model, runs=runs, out=self.tmp / "out", repos_dir=self.tmp / "repos",
                               model_name="fake", prices=prices)

    def test_scores_every_run_and_writes_the_report(self):
        self.write_case(case())
        summary = self.run_suite(ScriptedModel([[sample_diagram()], [sample_diagram()]]), prices=(3.0, 15.0))
        overall = summary["overall"]
        self.assertEqual(overall["runs"], 2)
        self.assertAlmostEqual(overall["recall"]["mean"], 2 / 3)
        self.assertEqual((overall["success"]["mean"], overall["first_try_pass"]["mean"],
                          overall["grounding"]["mean"]), (1.0, 1.0, 1.0))
        self.assertAlmostEqual(overall["cost"]["mean"], (100 * 3.0 + 10 * 15.0) / 1e6)
        self.assertEqual(summary["cases"]["shop"]["most_missed"], [{"name": "Price lookup", "runs": 2}])

        out = self.tmp / "out"
        for name in ("diagram.json", "trace.jsonl", "score.json", "stats.json"):
            self.assertTrue((out / "shop" / "run-1" / name).is_file(), name)
        saved = json.loads((out / "results.json").read_text())
        self.assertEqual(len(saved["runs"]), 2)
        report = (out / "report.md").read_text()
        self.assertIn("| Recall | 67% | 0% |", report)
        self.assertIn("- shop: Price lookup (missed in 2 of 2 runs)", report)
        self.assertIn("| Cost |", report)

    def test_first_try_failure_lowers_grounding(self):
        bad = sample_diagram()
        bad["stages"][1]["nodes"][2]["line"] = 1  # 'def save' is on line 9, so this box fails
        self.write_case(case())
        summary = self.run_suite(ScriptedModel([[bad, sample_diagram()]]), runs=1)
        overall = summary["overall"]
        self.assertEqual(overall["first_try_pass"]["mean"], 0.0)
        self.assertAlmostEqual(overall["grounding"]["mean"], 4 / 5)
        self.assertEqual(overall["submits"]["mean"], 2)
        self.assertAlmostEqual(overall["recall"]["mean"], 2 / 3)

    def test_a_crashing_run_is_recorded_and_the_suite_goes_on(self):
        self.write_case(case())
        summary = self.run_suite(CrashingModel(), runs=2)
        overall = summary["overall"]
        self.assertEqual((overall["success"]["mean"], overall["recall"]["mean"], overall["errors"]), (0.0, 0.0, 2))
        self.assertIsNone(overall["turns"]["mean"])
        report = (self.tmp / "out" / "report.md").read_text()
        self.assertIn("- shop run 1: RuntimeError: throttled", report)

    def test_wrong_answer_key_stops_the_suite_before_any_model_call(self):
        bad = case()
        bad["components"][0]["symbol"] = "def mian"
        self.write_case(bad)
        with self.assertRaisesRegex(ValueError, "'def mian' does not appear in shop/cli.py"):
            self.run_suite(CrashingModel(), runs=1)
        self.assertFalse((self.tmp / "out").exists())

    def test_bad_cases_are_rejected(self):
        self.write_case(case(repo={"url": "https://github.com/octo/demo"}))
        with self.assertRaisesRegex(ValueError, "40-character commit"):
            suite.load_cases(self.tmp / "cases")
        self.write_case(case())
        self.write_case(case(), name="copy.json")
        with self.assertRaisesRegex(ValueError, "already named 'shop'"):
            suite.load_cases(self.tmp / "cases")
        (self.tmp / "cases" / "copy.json").unlink()
        with self.assertRaisesRegex(ValueError, "no case named: other"):
            suite.load_cases(self.tmp / "cases", only=["other"])

    def test_relative_repo_path_is_resolved_from_the_case_file(self):
        shutil.copytree(SHOP, self.tmp / "shop-copy")
        self.write_case(case(repo={"path": "../shop-copy"}))
        loaded = suite.load_cases(self.tmp / "cases")
        self.assertEqual(suite.checkout(loaded[0], self.tmp / "repos"), (self.tmp / "shop-copy").resolve())

    @unittest.skipUnless(shutil.which("git"), "git is not installed")
    def test_pinned_repo_is_cloned_at_its_commit_and_checked(self):
        source = self.tmp / "source"
        shutil.copytree(SHOP, source)
        git = ["git", "-C", str(source), "-c", "user.name=test", "-c", "user.email=test@example.com",
               "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
        subprocess.run(["git", "init", "-q", str(source)], check=True)
        subprocess.run(git + ["add", "."], check=True)
        subprocess.run(git + ["commit", "-q", "-m", "one"], check=True)
        first = subprocess.run(git + ["rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        (source / "extra.txt").write_text("x\n")
        subprocess.run(git + ["add", "."], check=True)
        subprocess.run(git + ["commit", "-q", "-m", "two"], check=True)
        second = subprocess.run(git + ["rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()

        self.write_case(case(repo={"url": str(source), "commit": first}))
        pinned = suite.load_cases(self.tmp / "cases")[0]
        root = suite.checkout(pinned, self.tmp / "repos")
        self.assertEqual(root, (self.tmp / "repos" / "shop").resolve())
        self.assertFalse((root / "extra.txt").exists())

        (root / "shop" / "cli.py").write_text("changed\n")
        with self.assertRaisesRegex(ValueError, "local changes"):
            suite.checkout(pinned, self.tmp / "repos")
        subprocess.run(["git", "-C", str(root), "checkout", "-q", "."], check=True)
        subprocess.run(["git", "-C", str(root), "checkout", "-q", second], check=True)
        with self.assertRaisesRegex(ValueError, "pinned to"):
            suite.checkout(pinned, self.tmp / "repos")

    def test_cli_reports_when_every_run_fails(self):
        self.write_case(case())
        printed, errors = io.StringIO(), io.StringIO()
        with redirect_stdout(printed), redirect_stderr(errors), \
                mock.patch("repodiagram.__main__._model", return_value=CrashingModel()):
            code = main(["eval-suite", str(self.tmp / "cases"), "--runs", "2", "--out", str(self.tmp / "out")])
        self.assertEqual(code, 1)
        self.assertIn("shop run 1/2: RuntimeError: throttled", printed.getvalue())
        self.assertIn("first-try pass n/a", printed.getvalue())
        self.assertIn("every run failed", errors.getvalue())

    def test_cli_needs_a_model_id(self):
        self.write_case(case())
        with redirect_stderr(io.StringIO()), mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(main(["eval-suite", str(self.tmp / "cases")]), 2)


class ShippedCasesTest(unittest.TestCase):
    """The cases in evals/cases must load, and the local ones must match the code they point to."""

    def test_shipped_cases_load(self):
        cases = suite.load_cases(CASES)
        self.assertIn("shop", [c["name"] for c in cases])

    def test_shop_answer_key_matches_the_fixture(self):
        shop = suite.load_cases(CASES, only=["shop"])[0]
        self.assertEqual(suite.answer_key_problems(shop, suite.checkout(shop, Path(tempfile.gettempdir()))), [])


if __name__ == "__main__":
    unittest.main()
