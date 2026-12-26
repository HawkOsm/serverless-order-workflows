"""Compensation (saga step): undo what was done and set the order REJECTED.

Used by two states: RejectOrder (claimed orders) and RecordInvalidOrder (unreadable or invalid
files, and orders whose claim-order step failed).
Input:  {state: <whole workflow document>, executionId}
Output: {status: "REJECTED" | "CONFIRMED", reason, detail, total, processedAt}
        (stored at $.outcome; total is 0 for a rejected order)

1. Why is it rejected? Reason code, first match wins:
  state.rejection.reason                                   -> that value
  state.error.Error in OrderParseError, OrderLocationError,
                       FileReplacedError                   -> UNREADABLE_FILE
  state.validation.valid is False                          -> INVALID_ORDER
  state.error.Error == "OrderIdConflictError"              -> ORDER_ID_CONFLICT
  state.error.Error == "OutOfStockError"                   -> INSUFFICIENT_STOCK
  state.error.Error == "PaymentPermanentError"             -> PAYMENT_DECLINED
  state.error.Error == "PaymentTemporaryError"             -> PAYMENT_UNAVAILABLE
  anything else                                            -> PROCESSING_ERROR
  detail: INVALID_ORDER -> state.validation.reasons; INSUFFICIENT_STOCK from the Map -> the
  productIds with available False; CUSTOMER_NOT_ELIGIBLE -> state.rejection.detail; else the
  error name, state.error.Error.
  Keep this mapping a pure function and unit-test it.

2. Whose order is it? The DATABASE decides, not state.claim: the answer of claim-order can be lost.
  a) state.validation.valid is True: PutItem Orders {orderId, customerId, contentHash,
     status=REJECTED, rejectionReason, rejectionDetail, sourceKey, executionId, totalAmount=0,
     processedAt, processedDate}
     CONDITION attribute_not_exists(orderId). Written -> done, there is nothing to undo.
  b) The ID is taken -> GetItem Orders (ConsistentRead). executionId is ours -> step 3.
  c) The file never passed validation, or the row belongs to another execution: the file must not
     use up or change a real order ID (README A18). The same PutItem without contentHash, with the
     key "FILE#<s3 key>#<source.sequencer>" and the order ID as a normal attribute, orderIdInFile
     (orderIdInFile and customerId only when they are strings of 1 to 64 characters).
     If that key exists, it is the same upload (our own repeated call, or one event that arrived
     twice): return the stored result.

3. Our order: undo. Read Orders and Payments (ConsistentRead), then:
  - Orders.status == REJECTED  -> return the stored result (repeated call)
  - Orders.status == CONFIRMED -> return {status: "CONFIRMED", reason: None, total, processedAt}
    with the stored values and change nothing (the confirmation succeeded and only its answer
    was lost; do not undo it)
  - PROCESSING -> one TransactWriteItems:
      - Update Orders SET status=REJECTED, rejectionReason, rejectionDetail, totalAmount=0,
        processedAt, processedDate
        CONDITION status = PROCESSING AND executionId = :me
                  AND stockReserved = <value just read>
      - if stockReserved: per reservedItems, Update Products ADD availableQuantity :q
      - if a payment was read with status CAPTURED: Update Payments SET status=REFUNDED,
        refundedAt CONDITION status = CAPTURED
        else: ConditionCheck Payments attribute_not_exists(orderId)
    On a failed condition, read again and repeat the decision, at most 3 times. After that, and
    for a transient reason, raise TransientConflictError: the workflow retries every error here.

Take processedAt right before each write (the report counts by this time).
Only the call that wrote REJECTED: put_metric("OrdersRejected", 1, reason=reason)
(recorded under Service and under Service+Reason).
Metrics: put_metric() from lib.metrics (CloudWatch Embedded Metric Format,
         namespace METRICS_NAMESPACE, dimension Service=OrderProcessing).
"""
from typing import Any

from lib.log import logger
from lib.models import Outcome


def handler(event: dict[str, Any], context: Any) -> Outcome:
    logger.info("reject-order", extra={"event": event})
    raise NotImplementedError("reject-order: see the contract above")
