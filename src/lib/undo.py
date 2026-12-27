"""What the undo steps share: refund-payment, release-inventory, reject-order.

Each step reads the order, decides, and writes everything in one transaction whose conditions say
"nothing has changed since I looked". If something did change, it looks again.
"""
from typing import Any

from lib import db
from lib.config import require_env
from lib.models import RejectionReason

TRIES = 3  # look, decide, write; after that the workflow retries the whole step

UNREADABLE = ("OrderParseError", "OrderLocationError", "FileReplacedError")
REASON_OF_ERROR: dict[str, RejectionReason] = {
    "OrderIdConflictError": "ORDER_ID_CONFLICT",
    "OutOfStockError": "INSUFFICIENT_STOCK",
    "PaymentDeclinedError": "PAYMENT_DECLINED",
    "PaymentUnavailableError": "PAYMENT_UNAVAILABLE",
    "PaymentNotFoundError": "PAYMENT_NOT_FOUND",
}


def rejection_reason(state: dict[str, Any]) -> tuple[RejectionReason, Any]:
    """(reason, detail) from the workflow data. The first match wins."""
    rejection = state.get("rejection")
    if rejection and rejection["reason"] == "INSUFFICIENT_STOCK":
        products = state["checks"]["products"]["items"]
        return "INSUFFICIENT_STOCK", [p["productId"] for p in products if not p["available"]]
    if rejection:
        return rejection["reason"], rejection["detail"]

    error = state.get("error", {}).get("Error")
    if error in UNREADABLE:
        return "UNREADABLE_FILE", error
    validation = state.get("validation", {})
    if validation.get("valid") is False:
        return "INVALID_ORDER", validation["reasons"]
    return REASON_OF_ERROR.get(error, "PROCESSING_ERROR"), error


def read_open_order(order_id: str, me: str) -> dict[str, Any] | None:
    """Our order, if there is still something to undo. None: it is finished, or it is not ours."""
    row = db.read("ORDERS_TABLE", orderId=order_id)
    if row and row["executionId"] == me and row["status"] in ("PROCESSING", "CANCELLING"):
        return row
    return None


def mark_as_cancelling(row: dict[str, Any], state: dict[str, Any], stock_held: bool) -> dict[str, Any]:
    """From here on, a late reserve-inventory, process-payment or confirm-order is refused.

    The first undo step saves the reason; a later one does not change it.
    """
    reason, detail = rejection_reason(state)
    return {"Update": {
        "TableName": require_env("ORDERS_TABLE"), "Key": {"orderId": row["orderId"]},
        "UpdateExpression": "SET #status = :cancelling, stockReserved = :held, "
                            "rejectionReason = if_not_exists(rejectionReason, :reason), "
                            "rejectionDetail = if_not_exists(rejectionDetail, :detail)",
        "ConditionExpression": "#status = :seen AND executionId = :me AND stockReserved = :wasHeld",
        "ExpressionAttributeNames": {"#status": "status"},
        "ExpressionAttributeValues": {
            ":cancelling": "CANCELLING", ":held": stock_held, ":reason": reason, ":detail": detail,
            ":seen": row["status"], ":me": row["executionId"], ":wasHeld": row["stockReserved"]}}}


def no_payment_left(order_id: str) -> dict[str, Any]:
    return {"ConditionCheck": {
        "TableName": require_env("PAYMENTS_TABLE"), "Key": {"orderId": order_id},
        "ConditionExpression": "attribute_not_exists(orderId) OR #status = :refunded",
        "ExpressionAttributeNames": {"#status": "status"},
        "ExpressionAttributeValues": {":refunded": "REFUNDED"}}}
