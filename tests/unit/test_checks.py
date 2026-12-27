"""check-customer and check-product: they only read, and an unknown ID is a clear "no"."""
import json

import pytest

from handlers import check_customer, check_product


@pytest.mark.parametrize("status, eligible", [("ACTIVE", True), ("BLOCKED", False)])
def test_customer_status_decides(database, status, eligible):
    database.put("CUSTOMERS_TABLE", customerId="C-1", name="Ayşe", eligibilityStatus=status)
    result = check_customer.handler({"customerId": "C-1", "orderId": "ORD-1", "executionId": "run-1"}, None)
    assert result == {"customerId": "C-1", "eligible": eligible, "status": status}


def test_an_unknown_customer_is_not_eligible(database):
    result = check_customer.handler({"customerId": "C-9", "orderId": "ORD-1", "executionId": "run-1"}, None)
    assert result == {"customerId": "C-9", "eligible": False, "status": "NOT_FOUND"}


def product(quantity, product_id="P-1"):
    event = {"productId": product_id, "quantity": quantity, "orderId": "ORD-1", "executionId": "run-1"}
    return check_product.handler(event, None)


@pytest.mark.parametrize("quantity, available", [(9, True), (10, True), (11, False)])
def test_stock_must_cover_the_quantity(database, quantity, available):
    database.put("PRODUCTS_TABLE", productId="P-1", name="Mouse", unitPrice=2500, availableQuantity=10)
    result = product(quantity)
    assert result["available"] is available
    assert result["unitPrice"] == 2500
    json.dumps(result)  # fails if a DynamoDB Decimal is left in the answer


def test_an_unknown_product_is_not_available(database):
    assert product(1, "P-9") == {"productId": "P-9", "name": None, "quantity": 1, "unitPrice": None,
                                 "availableQuantity": 0, "available": False}
