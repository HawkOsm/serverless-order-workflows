"""Check the stored payment: is it there, and is the amount right? Changes nothing.

Input:  {orderId, amount (cents), executionId}
Output: {paymentId, status: "CAPTURED", amount}   (confirm-order uses it)
Errors: PaymentNotFoundError: not charged. The workflow gives the stock back.
        OrderStateError: a payment with the wrong amount. The workflow refunds it. This should not
        happen, because one order has one total.

The workflow also comes here when process-payment ended with an unknown error. If the payment is
there, only the answer was lost, and the order continues.
"""
from typing import Any

from lib.errors import OrderStateError, PaymentNotFoundError
from lib.log import logger
from lib.models import Payment
from lib.payments import find_payment


def handler(event: dict[str, Any], context: Any) -> Payment:
    logger.info("confirm-payment", extra={"event": event})
    payment = find_payment(event["orderId"], event["executionId"])
    if not payment:
        raise PaymentNotFoundError(f"no payment for {event['orderId']}")
    if payment["amount"] != event["amount"]:
        raise OrderStateError(f"{event['orderId']}: paid {payment['amount']}, expected {event['amount']}")
    return payment
