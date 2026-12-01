"""Order logic: price an order and save it."""

from shop.pricing import price_for
from shop.storage import save


def place_order(item, quantity):
    total = price_for(item) * quantity
    return save({"item": item, "quantity": quantity, "total": total})
