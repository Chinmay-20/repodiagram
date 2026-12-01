"""Check a diagram from the model against the repository.

check() keeps only the parts that pass and returns one error message per dropped part, so
the agent can send the errors back to the model for another attempt.
"""

from __future__ import annotations

import re

from .tools import RepoTools, ToolError

KINDS = ("entrypoint", "logic", "storage", "external", "config")
MAX_STAGES = 8
MAX_NODES_PER_STAGE = 12
MAX_LABEL_CHARS = 60
LINE_WINDOW = 3  # the symbol may sit up to this many lines from the cited line

# Words that appear on many lines in common languages. A symbol made only of these (such as
# "def" or "self.") would match almost any line, so it must also contain a real name.
KEYWORDS = frozenset("""
    def class fun func function fn return self this cls import from export default package module
    const let var val public private protected internal static final abstract async await new
    struct interface type enum trait impl void int str string bool boolean float double char long
    if else elif for while in is not and or try except catch finally raise throw with as
    true false none null nil end do begin then lambda yield pass break continue
    """.split())
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def names(symbol: str) -> list[str]:
    """Identifiers in `symbol` that are not common keywords, such as ["send"] for "def send(self)"."""
    return [word for word in _IDENTIFIER.findall(symbol) if word.lower() not in KEYWORDS]


class GroundingError(Exception):
    """The cited file, line or symbol does not match the repository."""


def check(raw: object, tools: RepoTools) -> tuple[dict | None, list[str]]:
    """Return (diagram with only verified stages, nodes and edges, or None; error messages)."""
    if not isinstance(raw, dict):
        return None, ["the diagram must be a JSON object"]
    errors: list[str] = []
    title, summary = _text(raw.get("title")), _text(raw.get("summary"))
    if not title:
        errors.append("missing 'title'")
    if not summary:
        errors.append("missing 'summary'")
    stages_in = raw.get("stages")
    if not isinstance(stages_in, list) or not stages_in:
        return None, errors + ["'stages' must be a non-empty list"]
    if len(stages_in) > MAX_STAGES:
        errors.append(f"use at most {MAX_STAGES} stages; the extra stages were dropped")
        stages_in = stages_in[:MAX_STAGES]
    stages: list[dict] = []
    stage_ids: set[str] = set()
    for number, stage in enumerate(stages_in, 1):
        clean = _check_stage(stage, number, stage_ids, tools, errors)
        if clean:
            stages.append(clean)
    if not stages:
        return None, errors
    return {"title": title or "Repository flow", "summary": summary, "stages": stages}, errors


def ground(file: str, line: int, symbol: str, tools: RepoTools) -> tuple[str, int]:
    """Return (repo-relative path, exact line) when `symbol` is within LINE_WINDOW lines of `line`."""
    try:
        path = tools.relative(tools.resolve(file))
        lines = tools.lines(file)
    except ToolError as err:
        raise GroundingError(str(err)) from None
    if not 1 <= line <= len(lines):
        raise GroundingError(f"{path} has {len(lines)} lines, so line {line} does not exist")
    low, high = max(1, line - LINE_WINDOW), min(len(lines), line + LINE_WINDOW)
    near = [n for n in range(low, high + 1) if symbol in _text(lines[n - 1])]
    if near:
        return path, min(near, key=lambda n: abs(n - line))
    elsewhere = [n for n, text in enumerate(lines, 1) if symbol in _text(text)]
    if elsewhere:
        shown = ", ".join(map(str, elsewhere[:5]))
        raise GroundingError(f"'{symbol}' is not on or near {path}:{line}; it appears on line(s) {shown}")
    raise GroundingError(f"'{symbol}' does not appear in {path}")


def _check_stage(stage: object, number: int, stage_ids: set[str], tools: RepoTools,
                 errors: list[str]) -> dict | None:
    if not isinstance(stage, dict):
        errors.append(f"stage {number}: must be an object")
        return None
    stage_id, title = _text(stage.get("id")), _text(stage.get("title"))
    where = f"stage {number} ('{stage_id or title}')"
    if not stage_id or stage_id in stage_ids:
        errors.append(f"{where}: needs a unique 'id'; stage dropped")
        return None
    stage_ids.add(stage_id)
    if not title:
        errors.append(f"{where}: missing 'title'; stage dropped")
        return None
    summary = _text(stage.get("summary"))
    if not summary:
        errors.append(f"{where}: missing 'summary'")
    nodes_in = stage.get("nodes")
    if not isinstance(nodes_in, list) or not nodes_in:
        errors.append(f"{where}: 'nodes' must be a non-empty list; stage dropped")
        return None
    if len(nodes_in) > MAX_NODES_PER_STAGE:
        errors.append(f"{where}: use at most {MAX_NODES_PER_STAGE} nodes; the rest were dropped")
        nodes_in = nodes_in[:MAX_NODES_PER_STAGE]
    proposed: set[str] = set()
    nodes = [n for n in (_check_node(node, where, proposed, tools, errors) for node in nodes_in) if n]
    if not nodes:
        errors.append(f"{where}: no node passed the checks; stage dropped")
        return None
    kept = {node["id"] for node in nodes}
    edges = _check_edges(stage.get("edges"), where, proposed, kept, errors)
    return {"id": stage_id, "title": title, "summary": summary, "nodes": nodes, "edges": edges}


def _check_node(node: object, where: str, proposed: set[str], tools: RepoTools,
                errors: list[str]) -> dict | None:
    if not isinstance(node, dict):
        errors.append(f"{where}: each node must be an object")
        return None
    node_id, label = _text(node.get("id")), _text(node.get("label"))
    here = f"{where} node '{node_id or label}'"
    if not node_id or node_id in proposed:
        errors.append(f"{here}: needs an 'id' that is unique within its stage")
        return None
    proposed.add(node_id)
    problems = []
    if not label:
        problems.append("missing 'label'")
    elif len(label) > MAX_LABEL_CHARS:
        problems.append(f"'label' is longer than {MAX_LABEL_CHARS} characters")
    kind = node.get("kind")
    if kind not in KINDS:
        problems.append(f"'kind' must be one of: {', '.join(KINDS)}")
    description = _text(node.get("description"))
    if not description:
        problems.append("missing 'description'")
    file, line, symbol = node.get("file"), node.get("line"), _text(node.get("symbol"))
    if not isinstance(file, str) or not file.strip():
        problems.append("missing 'file'")
    if isinstance(line, bool) or not isinstance(line, int):
        problems.append("'line' must be an integer")
    if len(symbol) < 3 or not any(ch.isalnum() for ch in symbol):
        problems.append("'symbol' must be at least 3 characters of code copied from the cited line")
    elif not names(symbol):
        problems.append(f"'symbol' must be the name of the thing, copied from the cited line, such as "
                        f"'def send' or 'class Session', not only keywords like '{symbol}'")
    if not problems:
        try:
            file, line = ground(file, line, symbol, tools)
        except GroundingError as err:
            problems.append(str(err))
    if problems:
        errors.append(f"{here}: " + "; ".join(problems))
        return None
    return {"id": node_id, "label": label, "kind": kind, "file": file, "line": line,
            "symbol": symbol, "description": description}


def _check_edges(edges_in: object, where: str, proposed: set[str], kept: set[str],
                 errors: list[str]) -> list[dict]:
    """Edges between kept nodes. Edges to a node that failed its own check are dropped quietly."""
    if edges_in is None:
        return []
    if not isinstance(edges_in, list):
        errors.append(f"{where}: 'edges' must be a list")
        return []
    edges = []
    for edge in edges_in:
        if not isinstance(edge, dict):
            errors.append(f"{where}: each edge must be an object")
            continue
        source, target, label = _text(edge.get("from")), _text(edge.get("to")), _text(edge.get("label"))
        unknown = [end for end in (source, target) if end not in proposed]
        if unknown:
            errors.append(f"{where}: edge {source or '?'} -> {target or '?'} uses unknown node id {unknown[0] or '(empty)'}")
            continue
        if source in kept and target in kept:
            edges.append({"from": source, "to": target, "label": label})
    return edges


def _text(value: object) -> str:
    """A string with its whitespace collapsed; anything else becomes ''."""
    return " ".join(value.split()) if isinstance(value, str) else ""
