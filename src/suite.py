"""Evaluation suite: run the agent several times on each test case, score every run, and write a report.

A test case is a JSON file (see evals/README.md):

    {
      "name": "shop",
      "question": "How is an order placed?",
      "repo": {"path": "../../tests/fixtures/shop"},
      "components": [{"name": "CLI entry point", "file": "shop/cli.py", "symbol": "def main"}]
    }

"repo" is either a folder ("path", relative to the case file) or a git repository pinned to a commit
({"url": ..., "commit": ...}). A pinned repository is cloned into the repos folder the first time it is
needed, and every run checks that the checkout is still at that commit, so results stay comparable.
"""

from __future__ import annotations

import json
import re
import statistics
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import agent, evaluate
from .model import Model
from .tools import RepoTools, ToolError

# name, label, kind ("ratio", "count" or "money"), what it measures
METRICS = (
    ("success", "Success", "ratio", "Runs that produced a verified diagram"),
    ("recall", "Recall", "ratio", "Expected components that appear in the diagram"),
    ("first_try_pass", "First-try pass", "ratio", "Runs whose first submission passed every check"),
    ("grounding", "Grounding (first try)", "ratio",
     "Boxes in the first submission whose file, line and symbol matched the code, before any feedback"),
    ("boxes", "Boxes", "count", "Verified boxes in the final diagram"),
    ("submits", "Submit attempts", "count", "Submissions needed, including the one that was kept"),
    ("turns", "Turns", "count", "Model calls in the run"),
    ("tokens", "Tokens", "count", "Input plus output tokens"),
    ("seconds", "Seconds", "count", "Wall-clock time of the run"),
    ("cost", "Cost", "money", "From the token prices given with --price-in and --price-out"),
)

Progress = Callable[[str], None]


def load_cases(folder: Path, only: list[str] | None = None) -> list[dict]:
    """Read and check every *.json case in the folder, sorted by name."""
    files = sorted(folder.glob("*.json"))
    if not files:
        raise ValueError(f"no test case files (*.json) in {folder}")
    cases, names = [], set()
    for file in files:
        case = json.loads(file.read_text(encoding="utf-8"))
        problems = _case_problems(case)
        if problems:
            raise ValueError(f"{file}: " + "; ".join(problems))
        if case["name"] in names:
            raise ValueError(f"{file}: another case is already named '{case['name']}'")
        names.add(case["name"])
        case["_file"] = file
        cases.append(case)
    if only:
        unknown = sorted(set(only) - names)
        if unknown:
            raise ValueError(f"no case named: {', '.join(unknown)}")
        cases = [case for case in cases if case["name"] in only]
    return cases


def _case_problems(case: object) -> list[str]:
    if not isinstance(case, dict):
        return ["a case must be a JSON object"]
    problems = []
    if not isinstance(case.get("name"), str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", case["name"]):
        problems.append("'name' must be letters, digits, '_', '.' or '-'")
    if not isinstance(case.get("question"), str) or not case["question"].strip():
        problems.append("'question' must be a non-empty string")
    repo = case.get("repo")
    if not isinstance(repo, dict) or not (isinstance(repo.get("path"), str) or isinstance(repo.get("url"), str)):
        problems.append("'repo' must have a 'path', or a 'url' and a 'commit'")
    elif "url" in repo and not re.fullmatch(r"[0-9a-f]{40}", str(repo.get("commit", ""))):
        problems.append("a repo with a 'url' needs 'commit', the full 40-character commit id")
    components = case.get("components")
    if not isinstance(components, list) or not components:
        problems.append("'components' must be a non-empty list")
    elif not all(isinstance(c, dict) and isinstance(c.get("file"), str) for c in components):
        problems.append("every component needs a 'file'")
    return problems


def checkout(case: dict, repos_dir: Path) -> Path:
    """Folder of the case's repository, cloning a pinned repository the first time."""
    repo = case["repo"]
    if "path" in repo:
        root = (case["_file"].parent / repo["path"]).resolve()
        if not root.is_dir():
            raise ValueError(f"{case['name']}: repository folder not found: {root}")
        return root
    root = (repos_dir / case["name"]).resolve()
    if not root.exists():
        root.parent.mkdir(parents=True, exist_ok=True)
        _git("clone", "--quiet", repo["url"], str(root))
        _git("-C", str(root), "checkout", "--quiet", "--detach", repo["commit"])
    head = _git("-C", str(root), "rev-parse", "HEAD")
    if head != repo["commit"]:
        raise ValueError(f"{case['name']}: {root} is at commit {head[:12]}, but the case is pinned to "
                         f"{repo['commit'][:12]}. Run: git -C {root} checkout {repo['commit']}")
    if _git("-C", str(root), "status", "--porcelain", "--untracked-files=no"):
        raise ValueError(f"{case['name']}: {root} has local changes, so the answer key may not match it")
    return root


def answer_key_problems(case: dict, root: Path) -> list[str]:
    """Components whose file is missing or does not contain their symbol. A wrong key would lower recall unfairly."""
    tools, problems = RepoTools(root), []
    for component in case["components"]:
        where = f"{case['name']}: {component.get('name', component['file'])}"
        try:
            lines = tools.lines(component["file"])
        except ToolError as err:
            problems.append(f"{where}: {err}")
            continue
        symbol = " ".join(component.get("symbol", "").split())
        if symbol and not any(symbol in " ".join(line.split()) for line in lines):
            problems.append(f"{where}: '{symbol}' does not appear in {component['file']}")
    return problems


def run_suite(cases: list[dict], model: Model, runs: int, out: Path, repos_dir: Path, model_name: str = "",
              prices: tuple[float, float] | None = None, max_turns: int = 30, max_submits: int = 3,
              progress: Progress | None = None) -> dict:
    """Run every case `runs` times. Writes per-run files, results.json and report.md under `out`."""
    if runs < 1:
        raise ValueError("runs must be at least 1")
    say = progress or (lambda text: None)
    roots = {case["name"]: checkout(case, repos_dir) for case in cases}  # fail before spending on the model
    problems = [p for case in cases for p in answer_key_problems(case, roots[case["name"]])]
    if problems:
        raise ValueError("answer key does not match the code:\n  " + "\n  ".join(problems))
    rows = []
    for case in cases:
        for number in range(1, runs + 1):
            row = run_once(case, roots[case["name"]], model, out / case["name"] / f"run-{number}",
                           prices=prices, max_turns=max_turns, max_submits=max_submits)
            row["run"] = number
            rows.append(row)
            outcome = row["error"] or f"recall {row['recall']:.0%}, boxes {row['boxes']}, turns {row['turns']}"
            say(f"{case['name']} run {number}/{runs}: {outcome}")
    summary = summarize(rows)
    summary["settings"] = {"model": model_name, "runs_per_case": runs, "max_turns": max_turns,
                           "max_submits": max_submits, "prices_per_million_tokens": prices,
                           "date": datetime.now().strftime("%Y-%m-%d %H:%M")}
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps({"summary": summary, "runs": rows}, indent=2) + "\n",
                                      encoding="utf-8")
    (out / "report.md").write_text(report(summary, rows), encoding="utf-8")
    return summary


def run_once(case: dict, root: Path, model: Model, run_dir: Path, prices: tuple[float, float] | None = None,
             max_turns: int = 30, max_submits: int = 3) -> dict:
    """One agent run on one case. Saves the trace, diagram and scores in run_dir and returns the metrics."""
    run_dir.mkdir(parents=True, exist_ok=True)
    row: dict = {"case": case["name"], "error": None}
    with open(run_dir / "trace.jsonl", "w", encoding="utf-8") as trace:
        try:
            result = agent.run(model, RepoTools(root), case["question"], max_turns=max_turns,
                               max_submits=max_submits, trace=lambda event: trace.write(json.dumps(event) + "\n"))
        except Exception as err:  # noqa: BLE001 - one failed model call must not stop the whole suite
            result = None
            row["error"] = f"{type(err).__name__}: {err}"
    diagram = result.diagram if result else None
    score = evaluate.score(diagram or {"stages": []}, case)
    row["missed"] = [miss["name"] for miss in score["missed"]]
    row["recall"] = score["recall"]
    row["success"] = 1.0 if diagram else 0.0
    if result is None:
        row.update({name: None for name, *_ in METRICS if name not in row})
        row["recall"], row["success"] = 0.0, 0.0
    else:
        stats = result.stats
        first = stats["attempts"][0] if stats["attempts"] else None
        tokens = stats["input_tokens"] + stats["output_tokens"]
        row.update({
            "first_try_pass": 1.0 if first and first["errors"] == 0 else 0.0,
            "grounding": first["verified"] / first["proposed"] if first and first["proposed"] else None,
            "boxes": stats["verified_nodes"], "submits": stats["submits"], "turns": stats["turns"],
            "tokens": tokens, "seconds": stats["seconds"],
            "cost": (stats["input_tokens"] * prices[0] + stats["output_tokens"] * prices[1]) / 1e6 if prices else None,
        })
        if diagram is None:
            row["error"] = "; ".join(result.errors[:3]) or "no diagram passed the checks"
        (run_dir / "stats.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    if diagram:
        (run_dir / "diagram.json").write_text(json.dumps(diagram, indent=2) + "\n", encoding="utf-8")
    (run_dir / "score.json").write_text(json.dumps(score, indent=2) + "\n", encoding="utf-8")
    return row


def summarize(rows: list[dict]) -> dict:
    """Mean and standard deviation of every metric, overall and per case, plus the most-missed components."""
    cases: dict[str, list[dict]] = {}
    for row in rows:
        cases.setdefault(row["case"], []).append(row)
    summary = {"overall": _aggregate(rows), "cases": {}}
    for name, case_rows in cases.items():
        entry = _aggregate(case_rows)
        missed = Counter(component for row in case_rows for component in row["missed"])
        entry["most_missed"] = [{"name": n, "runs": c} for n, c in missed.most_common()]
        summary["cases"][name] = entry
    return summary


def _aggregate(rows: list[dict]) -> dict:
    result: dict = {"runs": len(rows), "errors": sum(1 for row in rows if row["error"])}
    for name, *_ in METRICS:
        values = [row[name] for row in rows if row.get(name) is not None]
        result[name] = {"mean": statistics.fmean(values) if values else None,
                        "sd": statistics.stdev(values) if len(values) > 1 else 0.0 if values else None,
                        "n": len(values)}
    return result


def report(summary: dict, rows: list[dict]) -> str:
    """The Markdown report: settings, overall table, per-case table, most-missed components, errors."""
    settings = summary["settings"]
    shown = [m for m in METRICS if m[0] != "cost" or settings["prices_per_million_tokens"]]
    lines = ["# repodiagram evaluation", "",
             f"- Model: `{settings['model'] or 'not recorded'}`",
             f"- Cases: {len(summary['cases'])}, runs per case: {settings['runs_per_case']}, "
             f"total runs: {summary['overall']['runs']}",
             f"- Limits: {settings['max_turns']} turns and {settings['max_submits']} submit attempts per run",
             f"- Date: {settings['date']}", "",
             "Each number is the mean over runs, with the standard deviation (SD) showing how much runs varied. "
             "Runs that crashed count as 0 for success and recall and are left out of the other metrics.", "",
             "## Overall", "", "| Metric | Mean | SD | What it measures |", "| --- | --- | --- | --- |"]
    for name, label, kind, meaning in shown:
        stat = summary["overall"][name]
        lines.append(f"| {label} | {_fmt(stat['mean'], kind)} | {_fmt(stat['sd'], kind)} | {meaning} |")

    by_case = [m for m in shown if m[0] in ("success", "recall", "first_try_pass", "grounding", "turns", "tokens", "cost")]
    lines += ["", "## By case", "", "| Case | " + " | ".join(m[1] for m in by_case) + " |",
              "| --- |" + " --- |" * len(by_case)]
    for name, entry in summary["cases"].items():
        cells = [f"{_fmt(entry[m[0]]['mean'], m[2])} ± {_fmt(entry[m[0]]['sd'], m[2])}" for m in by_case]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")

    lines += ["", "## Most often missed", ""]
    any_missed = False
    for name, entry in summary["cases"].items():
        for item in entry["most_missed"][:5]:
            any_missed = True
            lines.append(f"- {name}: {item['name']} (missed in {item['runs']} of {entry['runs']} runs)")
    if not any_missed:
        lines.append("Every expected component was found in every run.")

    failed = [row for row in rows if row["error"]]
    if failed:
        lines += ["", "## Runs without a diagram", ""]
        lines += [f"- {row['case']} run {row['run']}: {row['error']}" for row in failed]
    return "\n".join(lines) + "\n"


def default_out_dir() -> Path:
    return Path("evals/results") / datetime.now().strftime("%Y-%m-%d_%H%M%S")


def _fmt(value: float | None, kind: str) -> str:
    if value is None:
        return "n/a"
    if kind == "ratio":
        return f"{value:.0%}"
    if kind == "money":
        return f"${value:.3f}"
    return f"{value:,.1f}" if value < 100 else f"{value:,.0f}"


def _git(*args: str) -> str:
    try:
        done = subprocess.run(["git", *args], capture_output=True, text=True, timeout=900, check=False)
    except (OSError, subprocess.TimeoutExpired) as err:
        raise RuntimeError(f"git {args[0]} failed: {err}") from None
    if done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])} failed: {done.stderr.strip()}")
    return done.stdout.strip()
