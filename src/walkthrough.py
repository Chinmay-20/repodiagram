"""Plain-language Markdown walkthrough of a verified diagram."""

from __future__ import annotations

import re

from .links import LinkBuilder

_UNSAFE = re.compile(r"([\\\[\]<>|])")


def _md(text: str) -> str:
    """Model text as plain Markdown: no links, images, HTML or table breaks."""
    return _UNSAFE.sub(r"\\\1", text)


def to_markdown(diagram: dict, links: LinkBuilder) -> str:
    """Return the walkthrough text: overview, then one section per stage."""
    out = [f"# {_md(diagram['title'])}", "", _md(diagram["summary"]), "",
           "Open `diagram.drawio` in draw.io (the desktop app or app.diagrams.net). "
           "Page 1 is the overview, and each stage below has its own page.", "",
           "## Stages", ""]
    for number, stage in enumerate(diagram["stages"], 1):
        out.append(f"{number}. **{_md(stage['title'])}**: {_md(stage['summary'])}")

    for number, stage in enumerate(diagram["stages"], 1):
        out += ["", f"## {number}. {_md(stage['title'])}", "", _md(stage["summary"]), "",
                "| Box | What it does | Code |", "| --- | --- | --- |"]
        labels = {node["id"]: node["label"] for node in stage["nodes"]}
        for node in stage["nodes"]:
            where = f"{node['file']}:{node['line']}"
            url = links(node["file"], node["line"])
            code = f"[{_md(where)}]({url})" if url else _md(where)
            out.append(f"| {_md(node['label'])} | {_md(node['description'])} | {code} |")
        if stage["edges"]:
            out += ["", "Flow:", ""]
            for edge in stage["edges"]:
                step = f"- {_md(labels[edge['from']])} → {_md(labels[edge['to']])}"
                out.append(f"{step}: {_md(edge['label'])}" if edge["label"] else step)
    return "\n".join(out) + "\n"
