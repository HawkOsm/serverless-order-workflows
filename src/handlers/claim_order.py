"""Take ownership of the order ID (duplicate guard).

Input:  {orderId, customerId, contentHash, source, executionId}
Output: {claimed, existingStatus}
        claimed=False: the same order again. The workflow stops without payment or stock change.
Errors: OrderIdConflictError: another order with a used ID. Not retried.

The database allows only one row per order ID, also when two files arrive at the same moment.
"""
from typing import Any

from botocore.exceptions import ClientError

from lib import db
from lib.errors import OrderIdConflictError
from lib.log import logger
from lib.metrics import put_metric
from lib.models import ClaimResult
from lib.timestamps import now_iso


def handler(event: dict[str, Any], context: Any) -> ClaimResult:
    logger.info("claim-order", extra={"event": event})
    order_id, me = event["orderId"], event["executionId"]

    if save_new_order(event):
        return {"claimed": True, "existingStatus": None}

    row = db.read("ORDERS_TABLE", orderId=order_id)
    if row["executionId"] == me:  # our own repeated call: the first answer was lost
        return {"claimed": True, "existingStatus": None}
    if row["contentHash"] != event["contentHash"]:
        raise OrderIdConflictError(f"{order_id} belongs to another order")

    put_metric("DuplicateOrders", 1)
    try:
        count_duplicate(order_id)
    except ClientError:  # only a counter: a duplicate stays a duplicate without it
        logger.warning("duplicate not counted", extra={"orderId": order_id, "executionId": me})
    return {"claimed": False, "existingStatus": row["status"]}


def save_new_order(event: dict[str, Any]) -> bool:
    """False when the order ID is already taken."""
    try:
        db.table("ORDERS_TABLE").put_item(
            Item={"orderId": event["orderId"], "customerId": event["customerId"],
                  "contentHash": event["contentHash"], "status": "PROCESSING",
                  "stockReserved": False, "executionId": event["executionId"],
                  "openState": "OPEN",  # in the index byOpenState until the order is finished
                  "sourceKey": event["source"]["key"], "createdAt": now_iso()},
            ConditionExpression="attribute_not_exists(orderId)")
        return True
    except ClientError as error:
        if db.is_condition_failure(error):
            return False
        raise


def count_duplicate(order_id: str) -> None:
    db.table("ORDERS_TABLE").update_item(
        Key={"orderId": order_id}, UpdateExpression="ADD duplicateAttempts :one",
        ExpressionAttributeValues={":one": 1})
