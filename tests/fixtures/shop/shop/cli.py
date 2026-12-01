import sys

from shop.orders import place_order


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    item, quantity = args[0], int(args[1])
    number = place_order(item, quantity)
    print(f"order {number} placed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
