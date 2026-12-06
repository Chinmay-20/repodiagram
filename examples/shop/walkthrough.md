# Placing an Order: CLI to Saved File

Shop is a tiny command-line order service. This flow traces a single order from the user typing a command, through price calculation and order assembly, to the final record being written into a JSON file on disk.

Open `diagram.drawio` in draw.io (the desktop app or app.diagrams.net). Page 1 is the overview, and each stage below has its own page.

## Stages

1. **Command-Line Entry**: The user runs `python -m shop.cli apple 3`. The main function parses the item name and quantity from the command-line arguments and kicks off the order flow.
2. **Order Logic**: place_order coordinates the two sub-steps: look up the unit price, multiply by quantity to get a total, then hand the assembled order dict to storage.
3. **Price Lookup**: pricing.py holds a hard-coded price table. price_for looks up the item and returns its unit price so the order total can be calculated.
4. **Saving the Order**: The save function reads the existing orders.json file if it exists, appends the new order dict, and writes the updated list back to disk as indented JSON.

## 1. Command-Line Entry

The user runs `python -m shop.cli apple 3`. The main function parses the item name and quantity from the command-line arguments and kicks off the order flow.

| Box | What it does | Code |
| --- | --- | --- |
| CLI entry point | Reads the item and quantity from sys.argv, then calls place_order to start processing. | [shop/cli.py:6](https://github.com/Chinmay-20/repodiagram/blob/991386911adc07cb2d5e7f18d3b70c5e2993c60b/tests/fixtures/shop/shop/cli.py#L6) |
| Parse argv arguments | Extracts the first argument as the item name and converts the second to an integer quantity. | [shop/cli.py:8](https://github.com/Chinmay-20/repodiagram/blob/991386911adc07cb2d5e7f18d3b70c5e2993c60b/tests/fixtures/shop/shop/cli.py#L8) |

Flow:

- CLI entry point → Parse argv arguments: slices sys.argv

## 2. Order Logic

place_order coordinates the two sub-steps: look up the unit price, multiply by quantity to get a total, then hand the assembled order dict to storage.

| Box | What it does | Code |
| --- | --- | --- |
| Assemble the order | Calls price_for to get the unit price, multiplies by quantity, and builds the order dictionary. | [shop/orders.py:7](https://github.com/Chinmay-20/repodiagram/blob/991386911adc07cb2d5e7f18d3b70c5e2993c60b/tests/fixtures/shop/shop/orders.py#L7) |
| CLI calls place_order | Passes the parsed item and quantity into the order logic layer. | [shop/cli.py:9](https://github.com/Chinmay-20/repodiagram/blob/991386911adc07cb2d5e7f18d3b70c5e2993c60b/tests/fixtures/shop/shop/cli.py#L9) |

Flow:

- CLI calls place_order → Assemble the order: calls with item, quantity

## 3. Price Lookup

pricing.py holds a hard-coded price table. price_for looks up the item and returns its unit price so the order total can be calculated.

| Box | What it does | Code |
| --- | --- | --- |
| PRICES lookup table | A dictionary mapping item names to their unit prices; the single source of truth for pricing. | [shop/pricing.py:1](https://github.com/Chinmay-20/repodiagram/blob/991386911adc07cb2d5e7f18d3b70c5e2993c60b/tests/fixtures/shop/shop/pricing.py#L1) |
| Look up unit price | Receives an item name and returns its price from the PRICES dictionary. | [shop/pricing.py:4](https://github.com/Chinmay-20/repodiagram/blob/991386911adc07cb2d5e7f18d3b70c5e2993c60b/tests/fixtures/shop/shop/pricing.py#L4) |
| Calculate order total | Multiplies the unit price by quantity to produce the order total. | [shop/orders.py:8](https://github.com/Chinmay-20/repodiagram/blob/991386911adc07cb2d5e7f18d3b70c5e2993c60b/tests/fixtures/shop/shop/orders.py#L8) |

Flow:

- PRICES lookup table → Look up unit price: read by
- Look up unit price → Calculate order total: returns unit price

## 4. Saving the Order

The save function reads the existing orders.json file if it exists, appends the new order dict, and writes the updated list back to disk as indented JSON.

| Box | What it does | Code |
| --- | --- | --- |
| Call save with order | Passes the completed order dictionary to the storage layer and returns the new order number. | [shop/orders.py:9](https://github.com/Chinmay-20/repodiagram/blob/991386911adc07cb2d5e7f18d3b70c5e2993c60b/tests/fixtures/shop/shop/orders.py#L9) |
| save() persists order | Loads the existing orders list from disk, appends the new order, writes the file back, and returns the new order count as the order number. | [shop/storage.py:9](https://github.com/Chinmay-20/repodiagram/blob/991386911adc07cb2d5e7f18d3b70c5e2993c60b/tests/fixtures/shop/shop/storage.py#L9) |
| orders.json on disk | The JSON file on disk where all orders are stored as a list of objects. | [shop/storage.py:6](https://github.com/Chinmay-20/repodiagram/blob/991386911adc07cb2d5e7f18d3b70c5e2993c60b/tests/fixtures/shop/shop/storage.py#L6) |
| Read existing orders | Reads and parses the existing JSON file into a list, or starts with an empty list if the file does not yet exist. | [shop/storage.py:10](https://github.com/Chinmay-20/repodiagram/blob/991386911adc07cb2d5e7f18d3b70c5e2993c60b/tests/fixtures/shop/shop/storage.py#L10) |
| Write updated orders | Serialises the full updated orders list to indented JSON and overwrites the file on disk. | [shop/storage.py:12](https://github.com/Chinmay-20/repodiagram/blob/991386911adc07cb2d5e7f18d3b70c5e2993c60b/tests/fixtures/shop/shop/storage.py#L12) |

Flow:

- Call save with order → save() persists order: calls with order dict
- save() persists order → Read existing orders: reads current state
- Read existing orders → orders.json on disk: reads from
- save() persists order → Write updated orders: appends then writes
- Write updated orders → orders.json on disk: overwrites
