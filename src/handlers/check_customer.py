"""Check customer eligibility against the Customers table.

Input:  {customerId, orderId, executionId}   (the last two only for the logs)
Output: {customerId, eligible, status: "ACTIVE" | "BLOCKED" | "NOT_FOUND"}
Rule:   unknown customer -> eligible=False, status=NOT_FOUND (README A15).
        Strongly consistent read.
"""
from typing import Any

from lib.log import logger
from lib.models import CustomerCheck


def handler(event: dict[str, Any], context: Any) -> CustomerCheck:
    logger.info("check-customer", extra={"event": event})
    raise NotImplementedError("check-customer: see the contract above")
