"""Calculate the order amount from the price snapshot. No database access.

Input:  {order, products: [check-product outputs], executionId}
Output: {items: [{productId, name, quantity, unitPrice, lineTotal}], subtotal, discount,
         deliveryCharge, total, currency: "USD"}   all money in whole cents
Rules:  subtotal = sum(quantity * unitPrice)
        discount = 10% of subtotal when subtotal > 50000 cents (strictly), else 0   (README A13)
                   percent_of(subtotal, 10) from lib.money (rounds half up)
        deliveryCharge = 1500 for EXPRESS, 0 for STANDARD; never discounted     (README A14)
        total = subtotal - discount + deliveryCharge
        Whole numbers only: never divide money with /, only in percent_of.
Pure function: unit-test it locally, including 50000 vs 50001 cents (test X7).
"""
from typing import Any

from lib.log import logger
from lib.models import Pricing


def handler(event: dict[str, Any], context: Any) -> Pricing:
    logger.info("calculate-total", extra={"event": event})
    raise NotImplementedError("calculate-total: see the contract above")
