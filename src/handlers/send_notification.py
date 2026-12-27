"""Tell the customer the result: confirmed or rejected. Simulated: the message is a log line.

Input:  {order, outcome: {status, reason, total}, executionId}
Output: {status: "SENT", channel: "EMAIL", sentAt}
Errors: NotificationError: test X1. The workflow then stores notificationStatus = FAILED.
        Payment and stock are never touched again.

If the function stops after sending and before saving SENT, a repeated call sends the message again
(README, limitation L11).
"""
from typing import Any

from botocore.exceptions import ClientError

from lib import db
from lib.config import simulate_options
from lib.errors import NotificationError
from lib.log import logger
from lib.money import format_cents
from lib.timestamps import now_iso


def handler(event: dict[str, Any], context: Any) -> dict[str, str]:
    logger.info("send-notification", extra={"event": event})
    order, outcome, me = event["order"], event["outcome"], event["executionId"]
    order_id = order["orderId"]

    row = db.read("ORDERS_TABLE", orderId=order_id) or {}
    if row.get("notificationStatus") == "SENT" and row["executionId"] == me:
        return sent(row["notifiedAt"])  # sent before, only the answer was lost
    if simulate_options(order).get("notification") == "FAILURE":
        raise NotificationError("simulated: message not sent")

    logger.info("notification sent", extra={
        "orderId": order_id, "customerId": order["customerId"], "text": message(order_id, outcome)})
    now = now_iso()
    save_as_sent(order_id, me, now)
    return sent(now)


def message(order_id: str, outcome: dict[str, Any]) -> str:
    if outcome["status"] == "CONFIRMED":
        return f"Your order {order_id} is confirmed. Total: {format_cents(outcome['total'])} USD."
    return f"Your order {order_id} was not accepted: {outcome['reason']}. You pay nothing."


def save_as_sent(order_id: str, me: str, now: str) -> None:
    try:
        db.table("ORDERS_TABLE").update_item(
            Key={"orderId": order_id},
            UpdateExpression="SET notificationStatus = :sent, notifiedAt = :now",
            ConditionExpression="executionId = :me",
            ExpressionAttributeValues={":sent": "SENT", ":now": now, ":me": me})
    except ClientError as error:
        if not db.is_condition_failure(error):
            raise
        logger.warning("the order row belongs to another workflow", extra={"orderId": order_id})


def sent(at: str) -> dict[str, str]:
    return {"status": "SENT", "channel": "EMAIL", "sentAt": at}
