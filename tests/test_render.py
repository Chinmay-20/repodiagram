import unittest
import xml.etree.ElementTree as ET

from repodiagram import verify
from repodiagram.drawio import to_drawio
from repodiagram.links import LinkBuilder
from repodiagram.tools import RepoTools
from repodiagram.walkthrough import to_markdown
from tests.helpers import SHOP, node, sample_diagram

LINKS = LinkBuilder("https://code.example/{path}#L{line}")


def checked(raw):
    diagram, errors = verify.check(raw, RepoTools(SHOP))
    assert not errors, errors
    return diagram


def pages(raw):
    return ET.fromstring(to_drawio(checked(raw), LINKS)).findall("diagram")


def boxes(page):
    return {o.get("id"): o for o in page.iter("UserObject") if o.get("id").startswith("n")}


class DrawioTest(unittest.TestCase):
    def test_overview_plus_one_page_per_stage(self):
        found = pages(sample_diagram())
        self.assertEqual([p.get("name") for p in found], ["Overview", "1. Read the command", "2. Price and save"])
        self.assertEqual([o.get("link") for o in found[0].iter("UserObject")],
                         ["data:page/id,stage-1", "data:page/id,stage-2"])

    def test_boxes_link_to_code_and_edges_connect_boxes(self):
        page = pages(sample_diagram())[2]
        found = boxes(page)
        self.assertEqual(sorted(o.get("link") for o in found.values()), [
            "https://code.example/shop/orders.py#L7",
            "https://code.example/shop/pricing.py#L1",
            "https://code.example/shop/storage.py#L9",
        ])
        edges = [c for c in page.iter("mxCell") if c.get("edge") == "1"]
        self.assertEqual(len(edges), 2)
        for edge in edges:
            self.assertIn(edge.get("source"), found)
            self.assertIn(edge.get("target"), found)

    def test_model_text_is_escaped(self):
        raw = sample_diagram()
        node(raw, 0, "main")["label"] = "<img src=x onerror=alert(1)>"
        label = boxes(pages(raw)[1])["n0"].get("label")
        self.assertNotIn("<img", label)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", label)

    def test_layout_follows_edges_and_survives_a_cycle(self):
        raw = sample_diagram()
        raw["stages"][1]["edges"].append({"from": "store", "to": "place", "label": "returns"})
        found = boxes(pages(raw)[2])
        x = {cell_id: float(o.find("mxCell/mxGeometry").get("x")) for cell_id, o in found.items()}
        self.assertLess(x["n0"], x["n1"])      # place is left of prices
        self.assertEqual(x["n1"], x["n2"])     # prices and store share a column


class WalkthroughTest(unittest.TestCase):
    def test_tables_links_and_flow(self):
        text = to_markdown(checked(sample_diagram()), LINKS)
        self.assertIn("# Shop: placing an order", text)
        self.assertIn("| CLI main | Reads the item and quantity from the command line. "
                      "| [shop/cli.py:6](https://code.example/shop/cli.py#L6) |", text)
        self.assertIn("- CLI main → Place order: calls", text)

    def test_escapes_links_and_html_in_model_text(self):
        raw = sample_diagram()
        node(raw, 0, "main")["description"] = "See ![x](https://evil.example/p.png) <b>now</b> | done"
        text = to_markdown(checked(raw), LinkBuilder(None))
        self.assertIn(r"See !\[x\](https://evil.example/p.png) \<b\>now\</b\> \| done", text)
        self.assertIn("| shop/cli.py:6 |", text)


if __name__ == "__main__":
    unittest.main()
