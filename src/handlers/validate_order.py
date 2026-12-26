"""Check the order's structure and values. No database access.

Input:  {order: anything, executionId}
Output: {valid, reasons, contentHash}   (reasons: every problem listed, not only the first)
        A reason names the field, never its value: a value can be as long as the file.
Rules (README A1):
  - orderId: a string with re.fullmatch(r"[A-Z0-9][A-Z0-9-]{0,63}", orderId): capital letters,
    digits and hyphens. Anything else is refused, not corrected: "ord-a1" or "ORD-A1 " would be a
    new ID, and the duplicate guard would let the same order through again. (Not re.match with $:
    that accepts a line break at the end.)
  - customerId: non-empty string, at most 64 characters
  - items: list of 1 to 20 entries. With more than 20, report only that and do not look at the
    entries: thousands of reasons do not fit into the workflow state (256 KB).
  - each item: an object with productId (non-empty string) and quantity (integer 1..100)
    (type(quantity) is int: in Python True counts as an int, and 2.0 is a float)
  - no repeated productId (a DynamoDB transaction cannot touch one item twice)
  - paymentMethod in {CREDIT_CARD, DEBIT_CARD, PAYPAL}
  - deliveryType in {STANDARD, EXPRESS}
  - optional "simulate": object (only used when SIMULATION_ENABLED is true)
contentHash (None for an invalid order) tells claim-order if a used order ID is the same order
again or another order. It is the SHA-256 hex digest of this list as json.dumps text:
    [customerId, sorted [productId, quantity] pairs, paymentMethod, deliveryType]
so the layout of the file, the order of the items and extra fields do not change it.
Pure function: unit-test it locally (tests/unit).
"""
from typing import Any

from lib.log import logger
from lib.models import ValidationResult


def handler(event: dict[str, Any], context: Any) -> ValidationResult:
    logger.info("validate-order", extra={"event": event})
    raise NotImplementedError("validate-order: see the contract above")
