"""Take ownership of the order ID (duplicate guard).

Input:  {orderId, customerId, contentHash, source, executionId}   (source: S3Source in models.py)
Output: {claimed, existingStatus, stuck}   (always all three: the workflow reads stuck first)
Logic:  PutItem Orders {orderId, customerId, contentHash, status=PROCESSING, stockReserved=False,
        executionId, sourceKey, createdAt} with condition attribute_not_exists(orderId).
        On ConditionalCheckFailedException, GetItem (ConsistentRead):
          - stored executionId == this executionId -> claimed=True (our own repeated call:
            the first answer was lost, Step Functions called again)
          - stored contentHash != this contentHash -> raise OrderIdConflictError: another order
            with a used ID. The workflow stores its file as rejected (ORDER_ID_CONFLICT).
          - otherwise the same order again -> claimed=False, existingStatus=<stored status>, and
            UpdateItem ADD duplicateAttempts 1; put_metric("DuplicateOrders", 1).
            stuck=True when the stored status is PROCESSING and createdAt is more than 2 hours ago
            (TimeoutSeconds in order.asl.json): the first execution stopped before the end.
            The counter is best effort: if this update fails (it can meet a transaction of the
            order that is still running), log it and return claimed=False all the same.
Metrics: put_metric() from lib.metrics (CloudWatch Embedded Metric Format,
         namespace METRICS_NAMESPACE, dimension Service=OrderProcessing).
"""
from typing import Any

from lib.log import logger
from lib.models import ClaimResult


def handler(event: dict[str, Any], context: Any) -> ClaimResult:
    logger.info("claim-order", extra={"event": event})
    raise NotImplementedError("claim-order: see the contract above")
