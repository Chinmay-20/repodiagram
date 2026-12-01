"""Write a verified diagram as a draw.io file: an overview page, then one page per stage."""

from __future__ import annotations

import html
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import PurePosixPath

from .links import LinkBuilder
from .verify import KINDS

COLORS = {  # kind -> (fill, stroke), from the standard draw.io palette
    "entrypoint": ("#d5e8d4", "#82b366"),
    "logic": ("#dae8fc", "#6c8ebf"),
    "storage": ("#fff2cc", "#d6b656"),
    "external": ("#f8cecc", "#b85450"),
    "config": ("#e1d5e7", "#9673a6"),
}
KIND_NAMES = {"entrypoint": "Entry point", "logic": "Logic", "storage": "Storage",
              "external": "Outside system", "config": "Config"}
NODE_W, NODE_H, GAP_X, GAP_Y = 200, 70, 90, 40
STAGE_W, STAGE_H = 260, 150
MARGIN, TOP = 40, 140
TEXT = "text;html=1;align=left;verticalAlign=top;whiteSpace=wrap;"
EDGE = "edgeStyle=orthogonalEdgeStyle;rounded=1;orthogonalLoop=1;jettySize=auto;html=1;endArrow=block;endFill=1;fontSize=11;"


def to_drawio(diagram: dict, links: LinkBuilder) -> str:
    """Return the .drawio XML text."""
    mxfile = ET.Element("mxfile", {"host": "repodiagram", "type": "device"})
    _overview(mxfile, diagram)
    for number, stage in enumerate(diagram["stages"], 1):
        _stage_page(mxfile, number, stage, links)
    ET.indent(mxfile)
    return ET.tostring(mxfile, encoding="unicode") + "\n"


def _esc(text: str) -> str:
    """Model text for an html=1 label, escaped so draw.io shows it as plain text."""
    return html.escape(text, quote=False)


class _Page:
    """The cells of one draw.io page."""

    def __init__(self, mxfile: ET.Element, page_id: str, name: str):
        diagram = ET.SubElement(mxfile, "diagram", {"id": page_id, "name": name})
        self.model = ET.SubElement(diagram, "mxGraphModel", {
            "grid": "1", "gridSize": "10", "guides": "1", "tooltips": "1", "connect": "1", "arrows": "1",
            "fold": "1", "page": "1", "pageScale": "1", "math": "0", "shadow": "0"})
        self.root = ET.SubElement(self.model, "root")
        ET.SubElement(self.root, "mxCell", {"id": "0"})
        ET.SubElement(self.root, "mxCell", {"id": "1", "parent": "0"})
        self.right = self.bottom = 0

    def box(self, cell_id: str, label: str, style: str, x: int, y: int, w: int, h: int,
            link: str | None = None, tooltip: str | None = None) -> None:
        attrs = {"id": cell_id, "label": label}
        if link:
            attrs["link"] = link
        if tooltip:
            attrs["tooltip"] = tooltip
        obj = ET.SubElement(self.root, "UserObject", attrs)
        self._geometry(ET.SubElement(obj, "mxCell", {"style": style, "vertex": "1", "parent": "1"}), x, y, w, h)

    def text(self, cell_id: str, value: str, style: str, x: int, y: int, w: int, h: int) -> None:
        cell = ET.SubElement(self.root, "mxCell", {"id": cell_id, "value": value, "style": style,
                                                   "vertex": "1", "parent": "1"})
        self._geometry(cell, x, y, w, h)

    def edge(self, cell_id: str, source: str, target: str, label: str) -> None:
        cell = ET.SubElement(self.root, "mxCell", {"id": cell_id, "value": label, "style": EDGE, "edge": "1",
                                                   "parent": "1", "source": source, "target": target})
        ET.SubElement(cell, "mxGeometry", {"relative": "1", "as": "geometry"})

    def finish(self) -> None:
        self.model.set("pageWidth", str(max(850, self.right + MARGIN)))
        self.model.set("pageHeight", str(max(600, self.bottom + MARGIN)))

    def _geometry(self, cell: ET.Element, x: int, y: int, w: int, h: int) -> None:
        ET.SubElement(cell, "mxGeometry", {"x": str(x), "y": str(y), "width": str(w), "height": str(h),
                                           "as": "geometry"})
        self.right = max(self.right, x + w)
        self.bottom = max(self.bottom, y + h)


def _overview(mxfile: ET.Element, diagram: dict) -> None:
    page = _Page(mxfile, "overview", "Overview")
    page.text("title", _esc(diagram["title"]), TEXT + "fontSize=20;fontStyle=1;", MARGIN, 20, 900, 36)
    page.text("summary", _esc(diagram["summary"]), TEXT + "fontSize=13;", MARGIN, 62, 900, 64)
    previous = None
    for number, stage in enumerate(diagram["stages"], 1):
        cell_id = f"s{number}"
        label = f"<b>{number}. {_esc(stage['title'])}</b><br><br>{_esc(stage['summary'])}"
        page.box(cell_id, label,
                 "rounded=1;whiteSpace=wrap;html=1;fillColor=#f5f5f5;strokeColor=#666666;fontSize=12;"
                 "verticalAlign=top;spacingTop=8;",
                 MARGIN + (number - 1) * (STAGE_W + GAP_X), TOP, STAGE_W, STAGE_H,
                 link=f"data:page/id,stage-{number}")
        if previous:
            page.edge(f"a{number}", previous, cell_id, "")
        previous = cell_id
    page.text("hint", "Click a stage to open its page. On a stage page, each box links to the code it describes.",
              TEXT + "fontSize=11;fontColor=#666666;", MARGIN, TOP + STAGE_H + 30, 900, 24)
    page.finish()


def _stage_page(mxfile: ET.Element, number: int, stage: dict, links: LinkBuilder) -> None:
    page = _Page(mxfile, f"stage-{number}", f"{number}. {stage['title']}")
    page.text("title", _esc(f"{number}. {stage['title']}"), TEXT + "fontSize=18;fontStyle=1;", MARGIN, 20, 900, 32)
    page.text("summary", _esc(stage["summary"]), TEXT + "fontSize=13;", MARGIN, 58, 900, 44)
    page.box("back", "Back to overview", TEXT + "fontSize=11;fontColor=#6c8ebf;", MARGIN, 104, 160, 20,
             link="data:page/id,overview")

    column = _columns([node["id"] for node in stage["nodes"]], stage["edges"])
    used_rows: dict[int, int] = defaultdict(int)
    cell_of: dict[str, str] = {}
    for index, node in enumerate(stage["nodes"]):
        col = column[node["id"]]
        row = used_rows[col]
        used_rows[col] += 1
        fill, stroke = COLORS[node["kind"]]
        where = f"{PurePosixPath(node['file']).name}:{node['line']}"
        label = (f"<b>{_esc(node['label'])}</b><br>"
                 f"<span style=\"font-size:10px;color:#555555;\">{_esc(where)}</span>")
        cell_of[node["id"]] = f"n{index}"
        page.box(f"n{index}", label, f"rounded=1;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};fontSize=12;",
                 MARGIN + col * (NODE_W + GAP_X), TOP + row * (NODE_H + GAP_Y), NODE_W, NODE_H,
                 link=links(node["file"], node["line"]), tooltip=_esc(node["description"]))
    for index, edge in enumerate(stage["edges"]):
        page.edge(f"e{index}", cell_of[edge["from"]], cell_of[edge["to"]], _esc(edge["label"]))

    used = {node["kind"] for node in stage["nodes"]}
    legend = " &nbsp; ".join(f'<span style="color:{COLORS[k][1]};">&#9632;</span> {KIND_NAMES[k]}'
                             for k in KINDS if k in used)
    page.text("legend", legend, TEXT + "fontSize=11;", MARGIN, page.bottom + 30, 900, 24)
    page.finish()


def _columns(ids: list[str], edges: list[dict]) -> dict[str, int]:
    """Column per node: the longest chain of edges leading to it. Edges that close a cycle are ignored."""
    outgoing: dict[str, list[str]] = {node_id: [] for node_id in ids}
    for edge in edges:
        if edge["from"] != edge["to"]:
            outgoing[edge["from"]].append(edge["to"])

    state: dict[str, int] = {}  # 1 = being visited, 2 = done
    forward: dict[str, list[str]] = {node_id: [] for node_id in ids}

    def visit(node_id: str) -> None:
        state[node_id] = 1
        for nxt in outgoing[node_id]:
            if state.get(nxt) == 1:
                continue  # back edge: following it would loop
            forward[node_id].append(nxt)
            if nxt not in state:
                visit(nxt)
        state[node_id] = 2

    for node_id in ids:
        if node_id not in state:
            visit(node_id)

    column = {node_id: 0 for node_id in ids}
    waiting = {node_id: 0 for node_id in ids}
    for node_id in ids:
        for nxt in forward[node_id]:
            waiting[nxt] += 1
    ready = [node_id for node_id in ids if waiting[node_id] == 0]
    while ready:
        node_id = ready.pop(0)
        for nxt in forward[node_id]:
            column[nxt] = max(column[nxt], column[node_id] + 1)
            waiting[nxt] -= 1
            if waiting[nxt] == 0:
                ready.append(nxt)
    return column
