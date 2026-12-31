"""Runs before all unit tests: fake AWS settings, so that no test can reach a real account."""
import os

os.environ["AWS_ACCESS_KEY_ID"] = "test"
os.environ["AWS_SECRET_ACCESS_KEY"] = "test"
os.environ["AWS_DEFAULT_REGION"] = "eu-central-1"

import pytest
from moto import mock_aws  # must come before our handlers make their AWS clients

TABLES = {  # environment variable -> key fields
    "CUSTOMERS_TABLE": ["customerId"],
    "PRODUCTS_TABLE": ["productId"],
    "ORDERS_TABLE": ["orderId"],
    "ORDER_ITEMS_TABLE": ["orderId", "productId"],
    "PAYMENTS_TABLE": ["orderId"],
}
REPORT_INDEX = {
    "IndexName": "byProcessedDate",
    "KeySchema": [{"AttributeName": "processedDate", "KeyType": "HASH"},
                  {"AttributeName": "processedAt", "KeyType": "RANGE"}],
    "Projection": {"ProjectionType": "INCLUDE",
                   "NonKeyAttributes": ["status", "totalAmount", "customerId", "rejectionReason"]},
}


OPEN_INDEX = {
    "IndexName": "byOpenState",
    "KeySchema": [{"AttributeName": "openState", "KeyType": "HASH"},
                  {"AttributeName": "createdAt", "KeyType": "RANGE"}],
    "Projection": {"ProjectionType": "INCLUDE", "NonKeyAttributes": ["executionId"]},
}


class Database:
    """The five tables in moto, a simulated DynamoDB. It checks conditions and transactions."""

    def put(self, name: str, /, **item) -> None:
        self.table(name).put_item(Item=item)

    def get(self, name: str, /, **key) -> dict | None:
        return self.table(name).get_item(Key=key).get("Item")

    def all(self, name: str) -> list[dict]:
        return self.table(name).scan()["Items"]

    def table(self, name: str):
        from lib import db
        return db.table(name)

    def stock(self, product_id: str) -> int:
        return int(self.get("PRODUCTS_TABLE", productId=product_id)["availableQuantity"])

    def order(self, order_id: str = "ORD-1", **changes) -> None:
        """An order as claim-order leaves it, owned by the workflow run-1."""
        self.put("ORDERS_TABLE", **{"orderId": order_id, "customerId": "C-1", "contentHash": "hash",
                                    "status": "PROCESSING", "stockReserved": False,
                                    "executionId": "run-1", **changes})

    def payment(self, order_id: str = "ORD-1", **changes) -> None:
        self.put("PAYMENTS_TABLE", **{"orderId": order_id, "paymentId": f"PAY-{order_id}",
                                      "amount": 5000, "method": "PAYPAL", "status": "CAPTURED",
                                      "executionId": "run-1", **changes})


@pytest.fixture
def database(monkeypatch):
    with mock_aws():
        from lib import db
        for variable, keys in TABLES.items():
            monkeypatch.setenv(variable, variable.lower())
            fields, index = list(keys), {}
            if variable == "ORDERS_TABLE":
                fields += ["processedDate", "processedAt", "openState", "createdAt"]
                index = {"GlobalSecondaryIndexes": [REPORT_INDEX, OPEN_INDEX]}
            db.client.create_table(
                TableName=variable.lower(), BillingMode="PAY_PER_REQUEST",
                AttributeDefinitions=[{"AttributeName": f, "AttributeType": "S"} for f in fields],
                KeySchema=[{"AttributeName": k, "KeyType": t} for k, t in zip(keys, ("HASH", "RANGE"))],
                **index)
        yield Database()
