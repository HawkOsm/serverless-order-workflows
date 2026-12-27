"""Calculate the order amount from the prices that check-product read. No database access.

Input:  {order, products: [check-product outputs], executionId}
Output: {items: [{productId, name, quantity, unitPrice, lineTotal}], subtotal, discount,
         deliveryCharge, total, currency: "USD"}   all money in whole cents
"""
from typing import Any

from lib.log import logger
from lib.models import Pricing
from lib.money import percent_of

DISCOUNT_ABOVE = 50000  # 500.00: exactly this amount gets no discount
DISCOUNT_PERCENT = 10
DELIVERY_CHARGE = {"STANDARD": 0, "EXPRESS": 1500}


def handler(event: dict[str, Any], context: Any) -> Pricing:
    logger.info("calculate-total", extra={"event": event})
    items = [{"productId": product["productId"], "name": product["name"],
              "quantity": product["quantity"], "unitPrice": product["unitPrice"],
              "lineTotal": product["quantity"] * product["unitPrice"]}
             for product in event["products"]]

    subtotal = sum(item["lineTotal"] for item in items)
    discount = percent_of(subtotal, DISCOUNT_PERCENT) if subtotal > DISCOUNT_ABOVE else 0
    delivery = DELIVERY_CHARGE[event["order"]["deliveryType"]]  # after the discount
    return {"items": items, "subtotal": subtotal, "discount": discount, "deliveryCharge": delivery,
            "total": subtotal - discount + delivery, "currency": "USD"}
