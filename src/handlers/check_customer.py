"""Check in the Customers table if the customer may order.

Input:  {customerId, orderId, executionId}   (the last two only for the logs)
Output: {customerId, eligible, status: "ACTIVE" | "BLOCKED" | "NOT_FOUND"}
"""
from typing import Any

from lib import db
from lib.log import logger
from lib.models import CustomerCheck


def handler(event: dict[str, Any], context: Any) -> CustomerCheck:
    logger.info("check-customer", extra={"event": event})
    customer = db.read("CUSTOMERS_TABLE", customerId=event["customerId"])
    status = customer["eligibilityStatus"] if customer else "NOT_FOUND"
    return {"customerId": event["customerId"], "eligible": status == "ACTIVE", "status": status}
