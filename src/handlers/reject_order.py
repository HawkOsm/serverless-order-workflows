"""Undo step 3: set the order to REJECTED. Also stores files that never became an order.

Used by two states: RejectOrder, and RecordInvalidOrder (unreadable or invalid file, used order ID,
or claim-order itself failed).
Input:  {state: the whole workflow data, executionId}
Output: {status: "REJECTED" | "CONFIRMED", reason, detail, total, processedAt}   (at $.outcome)
Errors: OrderStateError: stock is still held. Every error is retried.

Whose order is it? The database decides, not the workflow data: the answer of claim-order can be
lost after it wrote the row.
"""
from typing import Any

from botocore.exceptions import ClientError

from lib import db
from lib.errors import OrderStateError, TransientConflictError
from lib.log import logger
from lib.metrics import put_metric
from lib.models import Outcome
from lib.timestamps import now_iso
from lib.undo import TRIES, rejection_reason


def handler(event: dict[str, Any], context: Any) -> Outcome:
    logger.info("reject-order", extra={"event": event})
    state, me = event["state"], event["executionId"]

    if state.get("validation", {}).get("valid") is True:
        order, validation = state["order"], state["validation"]
        new_row = {"orderId": order["orderId"], "customerId": order["customerId"],
                   "contentHash": validation["contentHash"], "stockReserved": False}
        saved = save_new_rejection(new_row, state, me)
        if saved:  # claim-order never wrote the order: nothing to undo
            return saved
        if db.read("ORDERS_TABLE", orderId=order["orderId"])["executionId"] == me:
            return close_order(order["orderId"], state, me)
    return save_file(state, me)


def close_order(order_id: str, state: dict[str, Any], me: str) -> Outcome:
    """PROCESSING or CANCELLING -> REJECTED. A finished order keeps its result."""
    for _ in range(TRIES):
        row = db.read("ORDERS_TABLE", orderId=order_id)
        if row["status"] in ("CONFIRMED", "REJECTED"):
            return stored_outcome(row)
        if row["stockReserved"]:
            raise OrderStateError(f"{order_id} still holds stock")

        reason, detail = rejection_reason(state)
        if "rejectionReason" in row:  # saved by the first undo step
            reason, detail = row["rejectionReason"], row["rejectionDetail"]
        now = now_iso()
        try:
            db.table("ORDERS_TABLE").update_item(
                Key={"orderId": order_id},
                UpdateExpression="SET #status = :rejected, rejectionReason = :reason, "
                                 "rejectionDetail = :detail, totalAmount = :zero, "
                                 "processedAt = :now, processedDate = :day "
                                 "REMOVE openState",
                ConditionExpression="#status = :seen AND executionId = :me AND stockReserved = :no",
                ExpressionAttributeNames={"#status": "status"},
                ExpressionAttributeValues={
                    ":rejected": "REJECTED", ":reason": reason, ":detail": detail, ":zero": 0,
                    ":now": now, ":day": now[:10], ":seen": row["status"], ":me": me, ":no": False})
        except ClientError as error:
            if db.is_condition_failure(error):
                continue  # it changed since we looked: look again
            raise
        put_metric("OrdersRejected", 1, reason=reason)
        return rejected(reason, detail, now)
    raise TransientConflictError(f"{order_id} keeps changing")


def save_file(state: dict[str, Any], me: str) -> Outcome:
    """Store the file under its own key, so that it does not use up or change a real order ID."""
    source, order = state["source"], state.get("order", {})
    # One upload has one sequencer: the same event twice gives one row.
    row = {"orderId": f"FILE#{source['key']}#{source['sequencer']}"}
    for field, value in (("orderIdInFile", order.get("orderId")), ("customerId", order.get("customerId"))):
        if isinstance(value, str) and 1 <= len(value) <= 64:
            row[field] = value
    return (save_new_rejection(row, state, me)
            or stored_outcome(db.read("ORDERS_TABLE", orderId=row["orderId"])))


def save_new_rejection(row: dict[str, Any], state: dict[str, Any], me: str) -> Outcome | None:
    """None when there is already a row with this key."""
    reason, detail = rejection_reason(state)
    now = now_iso()
    try:
        db.table("ORDERS_TABLE").put_item(
            Item={**row, "status": "REJECTED", "rejectionReason": reason, "rejectionDetail": detail,
                  "totalAmount": 0, "sourceKey": state["source"]["key"], "executionId": me,
                  "processedAt": now, "processedDate": now[:10]},
            ConditionExpression="attribute_not_exists(orderId)")
    except ClientError as error:
        if db.is_condition_failure(error):
            return None
        raise
    put_metric("OrdersRejected", 1, reason=reason)
    return rejected(reason, detail, now)


def rejected(reason: str, detail: Any, now: str) -> Outcome:
    return {"status": "REJECTED", "reason": reason, "detail": detail, "total": 0, "processedAt": now}


def stored_outcome(row: dict[str, Any]) -> Outcome:
    return {"status": row["status"], "reason": row.get("rejectionReason"),
            "detail": row.get("rejectionDetail"), "total": int(row["totalAmount"]),
            "processedAt": row["processedAt"]}
