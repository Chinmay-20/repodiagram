"""Shared test data: the fixture repository and a diagram that matches it."""

import copy
from pathlib import Path

SHOP = Path(__file__).parent / "fixtures" / "shop"

_DIAGRAM = {
    "title": "Shop: placing an order",
    "summary": "Shop is a tiny command-line order service. This flow follows one order from the command line "
               "to the JSON file it is saved in.",
    "stages": [
        {
            "id": "start",
            "title": "Read the command",
            "summary": "The entry point reads the item and quantity and hands them to the order code.",
            "nodes": [
                {"id": "main", "label": "CLI main", "kind": "entrypoint", "file": "shop/cli.py", "line": 6,
                 "symbol": "def main", "description": "Reads the item and quantity from the command line."},
                {"id": "place", "label": "Place order", "kind": "logic", "file": "shop/orders.py", "line": 7,
                 "symbol": "def place_order", "description": "Works out the total price and saves the order."},
            ],
            "edges": [{"from": "main", "to": "place", "label": "calls"}],
        },
        {
            "id": "save",
            "title": "Price and save",
            "summary": "The order code looks up the price, then appends the order to a JSON file.",
            "nodes": [
                {"id": "place", "label": "Place order", "kind": "logic", "file": "shop/orders.py", "line": 7,
                 "symbol": "def place_order", "description": "Multiplies the price by the quantity."},
                {"id": "prices", "label": "Price list", "kind": "config", "file": "shop/pricing.py", "line": 1,
                 "symbol": "PRICES", "description": "Fixed price for each item."},
                {"id": "store", "label": "Order store", "kind": "storage", "file": "shop/storage.py", "line": 9,
                 "symbol": "def save", "description": "Appends the order to orders.json and returns its number."},
            ],
            "edges": [{"from": "place", "to": "prices", "label": "looks up price"},
                      {"from": "place", "to": "store", "label": "saves order"}],
        },
    ],
}


def sample_diagram() -> dict:
    return copy.deepcopy(_DIAGRAM)


def node(diagram: dict, stage: int, node_id: str) -> dict:
    return next(n for n in diagram["stages"][stage]["nodes"] if n["id"] == node_id)
