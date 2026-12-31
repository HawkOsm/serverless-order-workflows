"""Finish the undo of orders whose workflow stopped before it was done.

Runs on a schedule. Input: ignored. Output: {recovered: [orderId]}
Errors: RecoveryError: some orders could not be undone. All others were still tried.

An order stays PROCESSING or CANCELLING when every try of an undo step failed, or when somebody
stopped the run. Only orders whose run is no longer RUNNING are touched, and the undo steps are
the same ones the workflow uses, so their conditions still protect the money and the stock.
"""
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
from botocore.exceptions import ClientError

from handlers import refund_payment, reject_order, release_inventory
from lib import db
from lib.config import require_env
from lib.errors import RecoveryError
from lib.log import logger
from lib.timestamps import to_iso

# A run that just ended may still be finishing its last write.
MIN_AGE = timedelta(minutes=5)

stepfunctions = boto3.client("stepfunctions")


def handler(event: dict[str, Any], context: Any) -> dict[str, list[str]]:
    logger.info("recover-orders", extra={"event": event})
    recovered, stuck = [], []
    for row in open_orders(datetime.now(UTC) - MIN_AGE):
        order_id = row["orderId"]
        try:
            if still_running(row["executionId"]):
                continue
            undo(order_id, row["executionId"])
            recovered.append(order_id)
            logger.warning("order recovered", extra={"orderId": order_id})
        except Exception:  # one broken order must not hold back the others
            stuck.append(order_id)
            logger.exception("order not recovered", extra={"orderId": order_id})
    if stuck:
        raise RecoveryError(f"{len(stuck)} orders need a person: {', '.join(stuck[:10])}")
    return {"recovered": recovered}


def open_orders(created_before: datetime) -> Iterable[dict[str, Any]]:
    """Only unfinished orders are in this index, so the query stays small."""
    pages = db.client.get_paginator("query").paginate(
        TableName=require_env("ORDERS_TABLE"), IndexName="byOpenState",
        KeyConditionExpression="openState = :open AND createdAt < :before",
        ExpressionAttributeValues={":open": "OPEN", ":before": to_iso(created_before)})
    for page in pages:
        yield from page["Items"]


def still_running(execution_id: str) -> bool:
    try:
        return stepfunctions.describe_execution(executionArn=execution_id)["status"] == "RUNNING"
    except ClientError as error:
        if error.response["Error"]["Code"] == "ExecutionDoesNotExist":  # its history has expired
            return False
        raise


def undo(order_id: str, me: str) -> None:
    """Refund, release the stock, reject: the workflow's own three steps, in its order."""
    state = {"order": {"orderId": order_id}, "error": {"Error": "WorkflowStopped"}}
    event = {"state": state, "executionId": me}
    refund_payment.handler(event, None)
    release_inventory.handler(event, None)
    reject_order.close_order(order_id, state, me)
