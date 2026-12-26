"""Load db/seed-data.json into the Customers and Products tables.

Usage (credentials come from your AWS CLI login, never from this repo):
    python db/seed.py --stage demo [--region eu-central-1] [--reset]

Without --reset only missing customers and products are added: stock and prices that have changed
since the first run stay. --reset puts them back to the seed values and empties Orders, OrderItems
and Payments. Order IDs are single-use, so the test run (tests/test-results.md) can only be
repeated after a reset. Reset only when no order is being processed.

Prices in seed-data.json are whole cents (2500 = 25.00 USD), like everywhere else.
"""
import argparse
import json
import sys
from pathlib import Path
from typing import Any

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import BotoCoreError, ClientError

SEED_FILE = Path(__file__).with_name("seed-data.json")

# Tables that --reset empties, with their key attributes. Orders comes last: its rows are the
# duplicate guard, so a reset that stops halfway cannot let an order run again on its old payment.
RESET_TABLES = {
    "OrderItems": ["orderId", "productId"],
    "Payments": ["orderId"],
    "Orders": ["orderId"],
}


def read_seed_file() -> dict[str, list[dict[str, Any]]]:
    data = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    for product in data["products"]:
        if type(product["unitPrice"]) is not int:
            raise ValueError(f"{product['productId']}: unitPrice must be whole cents")
    return data


def clear_table(table, key_names: list[str]) -> int:
    """Delete every item and return how many there were."""
    names = {f"#k{i}": name for i, name in enumerate(key_names)}
    pages = table.meta.client.get_paginator("scan").paginate(
        TableName=table.name,
        ProjectionExpression=", ".join(names),
        ExpressionAttributeNames=names,
    )
    deleted = 0
    with table.batch_writer() as batch:  # sends 25 at a time, repeats unprocessed items
        for page in pages:
            for key in page["Items"]:
                batch.delete_item(Key=key)
                deleted += 1
    return deleted


def fill_table(table, items: list[dict[str, Any]]) -> int:
    with table.batch_writer() as batch:
        for item in items:
            batch.put_item(Item=item)
    return len(items)


def add_missing(table, key_name: str, items: list[dict[str, Any]]) -> int:
    """Write only the items that do not exist yet and return how many there were."""
    added = 0
    for item in items:
        try:
            table.put_item(Item=item, ConditionExpression=Attr(key_name).not_exists())
            added += 1
        except table.meta.client.exceptions.ConditionalCheckFailedException:
            pass  # keep the existing row: its stock or price may have changed
    return added


def seed(dynamodb, stage: str, reset: bool) -> None:
    data = read_seed_file()  # stop on a bad file before anything is deleted

    def table(name: str):
        return dynamodb.Table(f"se4458-{stage}-{name}")

    if reset:
        for name, key_names in RESET_TABLES.items():
            print(f"{table(name).name}: deleted {clear_table(table(name), key_names)} items")
    for name, key, items in (("Customers", "customerId", data["customers"]),
                             ("Products", "productId", data["products"])):
        written = fill_table(table(name), items) if reset else add_missing(table(name), key, items)
        print(f"{table(name).name}: {written} items written")


def main() -> int:
    parser = argparse.ArgumentParser(description="Load the sample customers and products.")
    parser.add_argument("--stage", default="demo", help="stack stage (default: demo)")
    parser.add_argument("--region", help="AWS region (default: the one in your AWS profile)")
    parser.add_argument("--reset", action="store_true",
                        help="back to the seed values, and empty Orders, OrderItems and Payments")
    args = parser.parse_args()
    try:
        seed(boto3.resource("dynamodb", region_name=args.region), args.stage, args.reset)
        return 0
    except (BotoCoreError, ClientError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
