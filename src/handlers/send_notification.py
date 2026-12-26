"""Simulated customer notification for a confirmed or rejected order.

Input:  {order, outcome: {status, reason, total}, executionId}
Output: {status: "SENT", channel: "EMAIL", sentAt}
Logic:  GetItem Orders (ConsistentRead) first. notificationStatus is SENT and executionId is ours
        -> return the stored result (sentAt = notifiedAt) and send nothing: the message went out
        and only our answer was lost. A rejected order has no notificationStatus yet: use .get().
        hook (only when SIMULATION_ENABLED): order.simulate.notification == "FAILURE" ->
        raise NotificationError (test X1).
        "Send": one structured JSON log line with orderId, customerId, outcome, total.
        UpdateItem Orders SET notificationStatus = SENT, notifiedAt
        CONDITION executionId = :me. If the condition fails, the row belongs to another
        execution: log it and leave the row alone.
        If the function stops after "Send" and before this update, a repeated call sends the
        message again (limitation L11).
On failure the workflow records notificationStatus = FAILED with a direct DynamoDB call;
payment and stock are never touched again.
"""
from typing import Any

from lib.log import logger


def handler(event: dict[str, Any], context: Any) -> dict[str, str]:
    logger.info("send-notification", extra={"event": event})
    raise NotImplementedError("send-notification: see the contract above")
