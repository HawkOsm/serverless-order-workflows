"""Simulated payment. One order can be paid only once.

Input:  {order, amount (cents), retryCount, executionId}
Output: {paymentId, status: "CAPTURED", amount}
Errors: PaymentDeclinedError: card refused, not charged. Final.
        PaymentUnavailableError: the service is busy, not charged. Retried 3 times.
        OrderStateError: the order is not PROCESSING any more. Final.
        After any error that is not "declined" or "unavailable", the workflow does not know if the
        customer was charged. It asks confirm-payment.

The Payments table plays the part of the payment provider.
"""
from typing import Any

from lib import db
from lib.config import require_env, simulate_options
from lib.errors import OrderStateError, PaymentDeclinedError, PaymentUnavailableError
from lib.log import logger
from lib.models import Payment
from lib.payments import find_payment
from lib.timestamps import now_iso


def handler(event: dict[str, Any], context: Any) -> Payment:
    logger.info("process-payment", extra={"event": event})
    order, me = event["order"], event["executionId"]

    # Look first: after a lost answer the payment is already there, and must not be made again.
    payment = find_payment(order["orderId"], me)
    if payment:
        return payment

    simulate_failure(order, event["retryCount"])

    payment = {"paymentId": f"PAY-{order['orderId']}", "status": "CAPTURED", "amount": event["amount"]}
    if db.transact([store_payment(order, payment, me), order_is_processing(order["orderId"], me)]):
        # Refused. Maybe a call that ran at the same moment has stored our payment.
        stored = find_payment(order["orderId"], me)
        if not stored:
            raise OrderStateError(f"{order['orderId']} cannot be paid now")
        return stored
    return payment


def store_payment(order: dict[str, Any], payment: Payment, me: str) -> dict[str, Any]:
    return {"Put": {
        "TableName": require_env("PAYMENTS_TABLE"),
        "Item": {"orderId": order["orderId"], **payment, "method": order["paymentMethod"],
                 "executionId": me, "createdAt": now_iso()},
        "ConditionExpression": "attribute_not_exists(orderId)"}}


def order_is_processing(order_id: str, me: str) -> dict[str, Any]:
    """A late call cannot charge for an order that is being cancelled."""
    return {"ConditionCheck": {
        "TableName": require_env("ORDERS_TABLE"), "Key": {"orderId": order_id},
        "ConditionExpression": "#status = :processing AND executionId = :me",
        "ExpressionAttributeNames": {"#status": "status"},
        "ExpressionAttributeValues": {":processing": "PROCESSING", ":me": me}}}


def simulate_failure(order: dict[str, Any], retry_count: int) -> None:
    """Tests T6, T7 and X5: fail on purpose, with the same result every time."""
    wanted = simulate_options(order).get("payment")
    if wanted == "PERMANENT_FAILURE":
        raise PaymentDeclinedError("simulated: card declined")
    if wanted == "TEMPORARY_FAILURE_ALWAYS" or (wanted == "TEMPORARY_FAILURE" and retry_count < 2):
        raise PaymentUnavailableError(f"simulated: service busy (try {retry_count + 1})")
