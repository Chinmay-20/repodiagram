"""Score a diagram against a hand-written answer key of components that should appear."""

from __future__ import annotations

from pathlib import PurePosixPath

from .verify import names


def score(diagram: dict, expected: dict) -> dict:
    """Recall over expected["components"], plus the found and missed lists."""
    nodes = [(stage["title"], node) for stage in diagram["stages"] for node in stage["nodes"]]
    found, missed = [], []
    for component in expected["components"]:
        name = component.get("name", component["file"])
        hit = next((f"{title} / {node['label']}" for title, node in nodes if _matches(node, component)), None)
        if hit:
            found.append({"name": name, "matched": hit})
        else:
            missed.append({"name": name, "file": component["file"], "symbol": component.get("symbol", "")})
    total = len(expected["components"])
    return {"total": total, "found": found, "missed": missed,
            "recall": len(found) / total if total else 0.0, "diagram_nodes": len(nodes)}


def _matches(node: dict, component: dict) -> bool:
    """Same file, and the node's symbol and the answer key's symbol (if any) name the same thing.

    Either symbol may contain the other ("def main" and "def main(argv)"), but a node symbol made
    only of keywords, such as "def", matches nothing: it would otherwise match every function.
    """
    if node["file"] != PurePosixPath(component["file"]).as_posix():
        return False
    symbol = " ".join(component.get("symbol", "").split())
    if not symbol:
        return True
    node_symbol = " ".join(node["symbol"].split())
    if symbol in node_symbol:
        return True
    return node_symbol in symbol and bool(set(names(node_symbol)) & set(names(symbol)))
