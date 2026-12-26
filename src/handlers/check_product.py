"""Check one order item (one Map iteration) and read its price once.

Input:  {productId, quantity, orderId, executionId}   (the last two only for the logs)
Output: {productId, name, quantity, unitPrice (cents), availableQuantity, available}
Rules:  unknown product -> available=False, name=None, unitPrice=None (README A15).
        unitPrice is the price snapshot, in cents: it flows to calculate-total, the payment
        amount, OrderItems.unitPrice and Orders.totalAmount. Nobody reads Products.unitPrice
        again for this order (test T10).
        DynamoDB returns numbers as Decimal: int() both before returning them.
        This is an early check only; reserve-inventory re-checks stock atomically.
        Strongly consistent read.
"""
from typing import Any

from lib.log import logger
from lib.models import ProductCheck


def handler(event: dict[str, Any], context: Any) -> ProductCheck:
    logger.info("check-product", extra={"event": event})
    raise NotImplementedError("check-product: see the contract above")
