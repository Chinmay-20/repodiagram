"""Saves orders to a JSON file."""

import json
from pathlib import Path

ORDERS_FILE = Path("orders.json")


def save(order):
    orders = json.loads(ORDERS_FILE.read_text()) if ORDERS_FILE.exists() else []
    orders.append(order)
    ORDERS_FILE.write_text(json.dumps(orders, indent=2))
    return len(orders)
