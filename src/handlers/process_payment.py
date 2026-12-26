"""Simulated payment, idempotent on orderId.

Input:  {order, amount (cents), retryCount, executionId}
Output: {paymentId, status: "CAPTURED", amount}
Errors: PaymentTemporaryError (retried with backoff), PaymentPermanentError (not retried),
        PaymentMismatchError. All from lib.errors: Step Functions matches the class name.
Logic:  1) GetItem Payments(orderId), ConsistentRead. If it exists with status CAPTURED and our
           executionId (a payment of another execution does not pay for this one):
             same amount -> return it (repeated call; never charge twice)
             different amount -> raise PaymentMismatchError
           This check runs BEFORE the simulation hooks.
        2) Hooks, only when SIMULATION_ENABLED, from order.simulate.payment:
             TEMPORARY_FAILURE         -> raise PaymentTemporaryError while retryCount < 2
             TEMPORARY_FAILURE_ALWAYS  -> always raise PaymentTemporaryError
             PERMANENT_FAILURE         -> raise PaymentPermanentError
        3) TransactWriteItems:
             - Put Payments {orderId, paymentId, amount, method, status=CAPTURED, executionId,
               createdAt} CONDITION attribute_not_exists(orderId)
             - ConditionCheck Orders: status = PROCESSING AND executionId = :me
           A late call for an order that is no longer ours cannot create a payment.
        4) On TransactionCanceledException, do step 1 again (a call that ran at the same time may
           have stored the payment). Still no payment of ours:
             a transient reason -> raise TransientConflictError (retried by the workflow; the
             codes are listed at that class in lib/errors.py)
             else -> raise OrderStateError
"""
from typing import Any

from lib.log import logger
from lib.models import Payment


def handler(event: dict[str, Any], context: Any) -> Payment:
    logger.info("process-payment", extra={"event": event})
    raise NotImplementedError("process-payment: see the contract above")
