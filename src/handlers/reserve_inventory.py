"""Take stock for all items, all or nothing, BEFORE payment.

Input:  {order, executionId}
Output: {reserved: True}
Logic:  optional hook (only when SIMULATION_ENABLED): order.simulate.reserveDelaySeconds
        -> wait min(n, 10) seconds before the transaction (makes the last-unit race
        repeatable, X2).
        One TransactWriteItems:
          - per item: Update Products SET availableQuantity = availableQuantity - :q
            CONDITION attribute_exists(productId) AND availableQuantity >= :q
          - Update Orders SET stockReserved = true, reservedItems = [{productId, quantity}]
            CONDITION status = PROCESSING AND executionId = :me AND stockReserved = false
        On TransactionCanceledException, error.response["CancellationReasons"] has one entry per
        item of the transaction, in the same order. Decide in this order:
          1) any ConditionalCheckFailed -> GetItem Orders (ConsistentRead). stockReserved is true
             and executionId is ours -> return {reserved: True} (our own repeated call).
             This comes first: after we took the last unit ourselves, the Products condition
             fails too, and the order would be rejected for no reason.
          2) the Orders condition failed -> raise OrderStateError
          3) a Products condition failed -> raise OutOfStockError (not retried -> RejectOrder,
             reason INSUFFICIENT_STOCK, no payment ever made)
          4) a transient reason -> raise TransientConflictError (retried by the workflow; the
             codes are listed at that class in lib/errors.py)
          5) anything else -> raise the error again
"""
from typing import Any

from lib.log import logger


def handler(event: dict[str, Any], context: Any) -> dict[str, bool]:
    logger.info("reserve-inventory", extra={"event": event})
    raise NotImplementedError("reserve-inventory: see the contract above")
