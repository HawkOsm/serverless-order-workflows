"""Check the order's structure and values. No database access.

Input:  {order: anything, executionId}
Output: {valid, reasons, contentHash}   (reasons: every problem, not only the first)
        A reason names the field, never its value: a value can be as long as the file.

contentHash (None for an invalid order) lets claim-order see if a used order ID is the same order
again or another order. The layout of the file, the order of the items and extra fields do not
change it.
"""
import hashlib
import json
import re
from typing import Any

from lib.log import logger
from lib.models import ValidationResult

# Only one way to write an ID: with "ord-1" or "ORD-1 " the same order would look new and be paid twice.
ORDER_ID = re.compile(r"[A-Z0-9][A-Z0-9-]{0,63}")
PAYMENT_METHODS = ("CREDIT_CARD", "DEBIT_CARD", "PAYPAL")
DELIVERY_TYPES = ("STANDARD", "EXPRESS")
MAX_ITEMS = 20
MAX_ID_LENGTH = 64  # customerId and productId; far below the 2,048 bytes of a DynamoDB key
MAX_QUANTITY = 100


def handler(event: dict[str, Any], context: Any) -> ValidationResult:
    logger.info("validate-order", extra={"event": event})
    order = event["order"]
    reasons = find_problems(order)
    return {"valid": not reasons, "reasons": reasons,
            "contentHash": None if reasons else content_hash(order)}


def find_problems(order: dict[str, Any]) -> list[str]:
    reasons = []
    order_id, customer_id = order.get("orderId"), order.get("customerId")
    if not isinstance(order_id, str) or not ORDER_ID.fullmatch(order_id):
        reasons.append("orderId must be 1 to 64 capital letters, digits and hyphens")
    if not isinstance(customer_id, str) or not 1 <= len(customer_id) <= MAX_ID_LENGTH:
        reasons.append("customerId must be a text of 1 to 64 characters")
    reasons += find_item_problems(order.get("items"))
    if order.get("paymentMethod") not in PAYMENT_METHODS:
        reasons.append(f"paymentMethod must be one of {', '.join(PAYMENT_METHODS)}")
    if order.get("deliveryType") not in DELIVERY_TYPES:
        reasons.append(f"deliveryType must be one of {', '.join(DELIVERY_TYPES)}")
    if not isinstance(order.get("simulate", {}), dict):
        reasons.append("simulate must be an object")
    return reasons


def find_item_problems(items: Any) -> list[str]:
    # With too many items, do not look at them: thousands of reasons are too big for the workflow.
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_ITEMS:
        return [f"items must be a list of 1 to {MAX_ITEMS} entries"]
    reasons, seen = [], set()
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            reasons.append(f"items[{i}] must be an object")
            continue
        product_id, quantity = item.get("productId"), item.get("quantity")
        if not isinstance(product_id, str) or not 1 <= len(product_id) <= MAX_ID_LENGTH:
            reasons.append(f"items[{i}].productId must be a text of 1 to {MAX_ID_LENGTH} characters")
        elif product_id in seen:  # a DynamoDB transaction cannot change one product twice
            reasons.append(f"items[{i}].productId is repeated")
        else:
            seen.add(product_id)
        # type() and not isinstance(): in Python, True also counts as an int.
        if type(quantity) is not int or not 1 <= quantity <= MAX_QUANTITY:
            reasons.append(f"items[{i}].quantity must be a whole number from 1 to {MAX_QUANTITY}")
    return reasons


def content_hash(order: dict[str, Any]) -> str:
    items = sorted([item["productId"], item["quantity"]] for item in order["items"])
    content = [order["customerId"], items, order["paymentMethod"], order["deliveryType"]]
    return hashlib.sha256(json.dumps(content).encode()).hexdigest()
