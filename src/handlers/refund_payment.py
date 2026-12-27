"""Undo step 1: refund the payment, if there is one.

Input:  {state: the whole workflow data, executionId}
Output: {refunded}   False: there was nothing to refund, or the order is already finished
Errors: TransientConflictError: the order kept changing. The workflow retries every error here.

The order becomes CANCELLING in the same transaction, so no payment can arrive after this step.
"""
from typing import Any

from lib import db
from lib.config import require_env
from lib.errors import TransientConflictError
from lib.log import logger
from lib.timestamps import now_iso
from lib.undo import TRIES, mark_as_cancelling, no_payment_left, read_open_order


def handler(event: dict[str, Any], context: Any) -> dict[str, bool]:
    logger.info("refund-payment", extra={"event": event})
    state, order_id = event["state"], event["state"]["order"]["orderId"]

    for _ in range(TRIES):
        row = read_open_order(order_id, event["executionId"])
        if row is None:  # for example CONFIRMED: only the answer of confirm-order was lost
            return {"refunded": False}
        payment = db.read("PAYMENTS_TABLE", orderId=order_id)
        captured = payment is not None and payment["status"] == "CAPTURED"
        money = give_money_back(order_id) if captured else no_payment_left(order_id)
        if not db.transact([mark_as_cancelling(row, state, stock_held=row["stockReserved"]), money]):
            return {"refunded": captured}
    raise TransientConflictError(f"{order_id} keeps changing")


def give_money_back(order_id: str) -> dict[str, Any]:
    return {"Update": {
        "TableName": require_env("PAYMENTS_TABLE"), "Key": {"orderId": order_id},
        "UpdateExpression": "SET #status = :refunded, refundedAt = :now",
        "ConditionExpression": "#status = :captured",
        "ExpressionAttributeNames": {"#status": "status"},
        "ExpressionAttributeValues": {":refunded": "REFUNDED", ":captured": "CAPTURED", ":now": now_iso()}}}
