"""Check one product of the order (one Map iteration) and read its price once.

Input:  {productId, quantity, orderId, executionId}   (the last two only for the logs)
Output: {productId, name, quantity, unitPrice (cents), availableQuantity, available}

This price is used for the whole order. Nobody reads the product price again, so a later price
change does not touch this order (test T10).
This is an early check: reserve-inventory checks the stock again while it takes it.
"""
from typing import Any

from lib import db
from lib.log import logger
from lib.models import ProductCheck


def handler(event: dict[str, Any], context: Any) -> ProductCheck:
    logger.info("check-product", extra={"event": event})
    product_id, quantity = event["productId"], event["quantity"]

    product = db.read("PRODUCTS_TABLE", productId=product_id)
    if product is None:
        return {"productId": product_id, "name": None, "quantity": quantity, "unitPrice": None,
                "availableQuantity": 0, "available": False}

    in_stock = int(product["availableQuantity"])  # DynamoDB returns Decimal
    return {"productId": product_id, "name": product["name"], "quantity": quantity,
            "unitPrice": int(product["unitPrice"]), "availableQuantity": in_stock,
            "available": in_stock >= quantity}
