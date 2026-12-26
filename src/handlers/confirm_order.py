"""Write the order items and set the order CONFIRMED, checked against the payment.

Input:  {order, pricing, payment, executionId}
Output: {status: "CONFIRMED", reason: None, total, processedAt}   (stored at $.outcome)
Logic:  hook (only when SIMULATION_ENABLED): order.simulate.confirm == "FAILURE" ->
        raise ConfirmSimulatedError before the transaction (test X3: payment ok, later step
        fails).
        Take processedAt right before the write (the report counts by this time).
        One TransactWriteItems:
          - per item: Put OrderItems {orderId, productId, name, quantity, unitPrice, lineTotal}
          - Update Orders SET status=CONFIRMED, subtotal, discount, deliveryCharge,
            totalAmount, paymentId, processedAt, processedDate (YYYY-MM-DD, UTC),
            notificationStatus=PENDING
            CONDITION status = PROCESSING AND executionId = :me AND stockReserved = true
          - ConditionCheck Payments(orderId): status = CAPTURED AND amount = :total
        On TransactionCanceledException, GetItem Orders (ConsistentRead):
          - CONFIRMED and ours -> return the stored totalAmount (int() it) and processedAt
            (our own repeated call). Do not write the metrics again.
          - else a transient reason -> raise TransientConflictError (retried by the workflow; the
            codes are listed at that class in lib/errors.py)
          - else raise the error again
        After success: put_metric("OrdersConfirmed", 1) and
        put_metric("Revenue", total / 100, "None").
Metrics: put_metric() from lib.metrics (CloudWatch Embedded Metric Format,
         namespace METRICS_NAMESPACE, dimension Service=OrderProcessing).
"""
from typing import Any

from lib.log import logger
from lib.models import Outcome


def handler(event: dict[str, Any], context: Any) -> Outcome:
    logger.info("confirm-order", extra={"event": event})
    raise NotImplementedError("confirm-order: see the contract above")
