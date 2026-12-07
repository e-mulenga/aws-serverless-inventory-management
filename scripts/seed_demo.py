#!/usr/bin/env python3
"""Load demo products into one shop's inventory (one Cognito user) in a deployed environment.

Usage: seed_demo.py --table inventory-dev-inventory --owner <cognito-sub> [--region af-south-1]

The owner is the user's Cognito `sub` (admin-get-user shows it). Writes go through the same
repository code as the API, so every product gets its opening movement. Credentials come from the
environment; the caller needs dynamodb access to the table, for example through the platform role.
"""
import argparse
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "backend"))

import boto3  # noqa: E402

from models import parse_new_product  # noqa: E402
from repository import InventoryRepository  # noqa: E402

DEMO = [
    {"name": "Maize flour 2kg", "category": "Groceries", "price": 189.5, "starting_stock": 40, "low_stock_threshold": 10},
    {"name": "Cooking oil 1L", "category": "Groceries", "price": 320, "starting_stock": 12, "low_stock_threshold": 8},
    {"name": "Sugar 1kg", "category": "Groceries", "price": 165, "starting_stock": 6, "low_stock_threshold": 10},
    {"name": "Bar soap", "category": "Household", "price": 85, "starting_stock": 60, "low_stock_threshold": 15},
    {"name": "Exercise book", "category": "Stationery", "price": 45, "starting_stock": 100, "low_stock_threshold": 25},
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--table", required=True)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--region", default=os.environ.get("AWS_REGION", "af-south-1"))
    args = parser.parse_args()

    repo = InventoryRepository(client=boto3.client("dynamodb", region_name=args.region), table_name=args.table)
    for item in DEMO:
        product = repo.create_product(args.owner, parse_new_product(item))
        print(f"added {product['name']} ({product['current_stock']} in stock)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
