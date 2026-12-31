"""Save the order items and set the order to CONFIRMED. The held stock is now final.

Input:  {order, pricing, payment, executionId}
Output: {status: "CONFIRMED", reason: None, total, processedAt}   (stored at $.outcome)
Errors: OrderStateError: the order or the payment is not as expected. Final.
        ConfirmSimulatedError: test X3. Final.

One transaction: the order is confirmed only if the payment is still there with the right amount,
and never without its items.
"""
from typing import Any

from lib import db
from lib.config import require_env, simulate_options
from lib.errors import ConfirmSimulatedError, OrderStateError
from lib.log import logger
from lib.metrics import put_metric
from lib.models import Outcome
from lib.timestamps import now_iso


def handler(event: dict[str, Any], context: Any) -> Outcome:
    logger.info("confirm-order", extra={"event": event})
    order_id, pricing, me = event["order"]["orderId"], event["pricing"], event["executionId"]
    if simulate_options(event["order"]).get("confirm") == "FAILURE":
        raise ConfirmSimulatedError("simulated: confirmation failed after the payment")

    now = now_iso()  # right before the write: the report counts by this time
    refused = db.transact(
        [save_item(order_id, item) for item in pricing["items"]]
        + [set_confirmed(order_id, pricing, event["payment"], me, now),
           payment_is_there(order_id, pricing["total"], me)])
    if refused:
        return already_confirmed(order_id, me)

    put_metric("OrdersConfirmed", 1)
    put_metric("Revenue", pricing["total"] / 100, "None")  # in dollars, only for the chart
    return {"status": "CONFIRMED", "reason": None, "total": pricing["total"], "processedAt": now}


def save_item(order_id: str, item: dict[str, Any]) -> dict[str, Any]:
    """With the price at the time of purchase."""
    return {"Put": {"TableName": require_env("ORDER_ITEMS_TABLE"), "Item": {"orderId": order_id, **item}}}


def set_confirmed(order_id: str, pricing: dict[str, Any], payment: dict[str, Any], me: str,
                  now: str) -> dict[str, Any]:
    return {"Update": {
        "TableName": require_env("ORDERS_TABLE"), "Key": {"orderId": order_id},
        "UpdateExpression": "SET #status = :confirmed, subtotal = :subtotal, discount = :discount, "
                            "deliveryCharge = :delivery, totalAmount = :total, paymentId = :payment, "
                            "processedAt = :now, processedDate = :day, notificationStatus = :pending "
                            "REMOVE openState",
        "ConditionExpression": "#status = :processing AND executionId = :me AND stockReserved = :yes",
        "ExpressionAttributeNames": {"#status": "status"},
        "ExpressionAttributeValues": {
            ":confirmed": "CONFIRMED", ":subtotal": pricing["subtotal"], ":discount": pricing["discount"],
            ":delivery": pricing["deliveryCharge"], ":total": pricing["total"],
            ":payment": payment["paymentId"], ":now": now, ":day": now[:10], ":pending": "PENDING",
            ":processing": "PROCESSING", ":me": me, ":yes": True}}}


def payment_is_there(order_id: str, total: int, me: str) -> dict[str, Any]:
    return {"ConditionCheck": {
        "TableName": require_env("PAYMENTS_TABLE"), "Key": {"orderId": order_id},
        "ConditionExpression": "#status = :captured AND amount = :total AND executionId = :me",
        "ExpressionAttributeNames": {"#status": "status"},
        "ExpressionAttributeValues": {":captured": "CAPTURED", ":total": total, ":me": me}}}


def already_confirmed(order_id: str, me: str) -> Outcome:
    """The transaction was refused. That is fine if our own earlier call confirmed the order."""
    row = db.read("ORDERS_TABLE", orderId=order_id) or {}
    if row.get("status") == "CONFIRMED" and row["executionId"] == me:
        return {"status": "CONFIRMED", "reason": None, "total": int(row["totalAmount"]),
                "processedAt": row["processedAt"]}
    raise OrderStateError(f"cannot confirm {order_id}: status {row.get('status')}")
