"""Command line: run the agent, render or score a saved diagram, or run the evaluation suite."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import agent, evaluate, suite, verify
from .drawio import to_drawio
from .links import LinkBuilder
from .tools import RepoTools
from .walkthrough import to_markdown

DEFAULT_QUESTION = "What is the main end-to-end flow of this project?"
MODEL_ENV = "REPODIAGRAM_MODEL"


def main(argv: list[str] | None = None) -> int:
    """Entry point for `python -m repodiagram` and the `repodiagram` command. Returns the exit code."""
    args = _parser().parse_args(argv)
    try:
        return args.handler(args)
    except (OSError, ValueError, RuntimeError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="repodiagram", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="explore a repository with the model and draw one flow")
    run.add_argument("repo", help="folder of the repository to explain")
    run.add_argument("--question", default=DEFAULT_QUESTION, help="the flow to draw, as a question")
    run.add_argument("--out", default="repodiagram-out", help="folder for the outputs (default: repodiagram-out)")
    _model_options(run)
    run.add_argument("--link-template", help="code link URL with {path} (relative to the repo folder), {line} and "
                                             "{commit}; default: GitHub when the origin remote is on GitHub")
    run.set_defaults(handler=_run)

    render = commands.add_parser("render", help="check a saved diagram.json against the code and draw it again")
    render.add_argument("diagram", help="diagram JSON file")
    render.add_argument("--repo", required=True, help="folder of the repository the diagram describes")
    render.add_argument("--out", default="repodiagram-out", help="folder for the outputs")
    render.add_argument("--link-template", help="code link URL with {path}, {line} and {commit}")
    render.set_defaults(handler=_render)

    score = commands.add_parser("eval", help="score one diagram against an answer key")
    score.add_argument("diagram", help="diagram JSON file")
    score.add_argument("--expected", required=True, help="answer key JSON file with a 'components' list")
    score.set_defaults(handler=_eval)

    cases = commands.add_parser("eval-suite", help="run the agent on every test case several times and report")
    cases.add_argument("cases", help="folder of test case JSON files, e.g. evals/cases")
    cases.add_argument("--runs", type=int, default=3, help="runs per case (default 3)")
    cases.add_argument("--out", help="folder for results (default: evals/results/<date and time>)")
    cases.add_argument("--repos-dir", default="evals/repos",
                       help="where repositories named by URL are cloned (default: evals/repos)")
    cases.add_argument("--only", action="append", help="run only the case with this name; may be repeated")
    cases.add_argument("--price-in", type=float, help="price per million input tokens, to report cost")
    cases.add_argument("--price-out", type=float, help="price per million output tokens, to report cost")
    _model_options(cases)
    cases.set_defaults(handler=_eval_suite)
    return parser


def _model_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--model", help=f"Bedrock model id (default: the {MODEL_ENV} environment variable)")
    parser.add_argument("--region", help="AWS region (default: from your AWS configuration)")
    parser.add_argument("--profile", help="AWS profile (default: from your AWS configuration)")
    parser.add_argument("--max-turns", type=int, default=30, help="most model turns per run (default 30)")
    parser.add_argument("--max-submits", type=int, default=3, help="most submit attempts per run (default 3)")


def _model(args: argparse.Namespace):
    """The Bedrock model, or None after printing how to name one."""
    model_id = args.model or os.environ.get(MODEL_ENV)
    if not model_id:
        print(f"error: name a Bedrock model with --model or the {MODEL_ENV} environment variable", file=sys.stderr)
        return None
    from .model import BedrockModel  # imported here so render and eval work without boto3
    return BedrockModel(model_id, region=args.region, profile=args.profile)


def _run(args: argparse.Namespace) -> int:
    model = _model(args)
    if model is None:
        return 2
    tools = RepoTools(args.repo)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "trace.jsonl", "w", encoding="utf-8") as trace:
        result = agent.run(model, tools, args.question, max_turns=args.max_turns, max_submits=args.max_submits,
                           trace=lambda event: trace.write(json.dumps(event) + "\n"))
    (out / "stats.json").write_text(json.dumps(result.stats, indent=2) + "\n", encoding="utf-8")
    for error in result.errors:
        print(f"dropped: {error}", file=sys.stderr)
    if result.diagram is None:
        print("no diagram passed the checks; see trace.jsonl", file=sys.stderr)
        return 1
    (out / "diagram.json").write_text(json.dumps(result.diagram, indent=2) + "\n", encoding="utf-8")
    _write_views(result.diagram, tools.root, out, args.link_template)
    stats = result.stats
    print(f"{stats['verified_nodes']} boxes in {len(result.diagram['stages'])} stages, {stats['turns']} turns, "
          f"{stats['input_tokens'] + stats['output_tokens']} tokens, {stats['seconds']}s. Outputs in {out}/")
    return 0


def _render(args: argparse.Namespace) -> int:
    tools = RepoTools(args.repo)
    raw = json.loads(Path(args.diagram).read_text(encoding="utf-8"))
    diagram, errors = verify.check(raw, tools)
    for error in errors:
        print(f"dropped: {error}", file=sys.stderr)
    if diagram is None:
        print("no part of the diagram passed the checks", file=sys.stderr)
        return 1
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    _write_views(diagram, tools.root, out, args.link_template)
    print(f"wrote {out / 'diagram.drawio'} and {out / 'walkthrough.md'}")
    return 0


def _eval(args: argparse.Namespace) -> int:
    diagram = json.loads(Path(args.diagram).read_text(encoding="utf-8"))
    expected = json.loads(Path(args.expected).read_text(encoding="utf-8"))
    result = evaluate.score(diagram, expected)
    print(f"recall: {len(result['found'])}/{result['total']} ({result['recall']:.0%})")
    for hit in result["found"]:
        print(f"found:  {hit['name']} -> {hit['matched']}")
    for miss in result["missed"]:
        print(f"missed: {miss['name']} ({miss['file']} {miss['symbol']})".rstrip())
    return 0


def _eval_suite(args: argparse.Namespace) -> int:
    cases = suite.load_cases(Path(args.cases), only=args.only)
    model = _model(args)
    if model is None:
        return 2
    prices = (args.price_in, args.price_out) if args.price_in is not None and args.price_out is not None else None
    out = Path(args.out) if args.out else suite.default_out_dir()
    summary = suite.run_suite(cases, model, runs=args.runs, out=out, repos_dir=Path(args.repos_dir),
                              model_name=args.model or os.environ.get(MODEL_ENV, ""), prices=prices,
                              max_turns=args.max_turns, max_submits=args.max_submits, progress=print)
    overall = summary["overall"]

    def percent(metric: str) -> str:  # a metric is None when no run produced it, e.g. every run crashed
        mean = overall[metric]["mean"]
        return "n/a" if mean is None else f"{mean:.0%}"

    print(f"\nrecall {percent('recall')}, first-try pass {percent('first_try_pass')}, "
          f"success {percent('success')} over {overall['runs']} runs. Report: {out / 'report.md'}")
    if overall["errors"] == overall["runs"]:
        print("every run failed; see the errors above or in the report", file=sys.stderr)
        return 1
    return 0


def _write_views(diagram: dict, root: Path, out: Path, template: str | None) -> None:
    links = LinkBuilder.for_repo(root, template)
    if template:
        links.prefix = ""  # in your own template, {path} is relative to the folder given with --repo
    (out / "diagram.drawio").write_text(to_drawio(diagram, links), encoding="utf-8")
    (out / "walkthrough.md").write_text(to_markdown(diagram, links), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
