"""Undo step 2: give the held stock back, exactly once.

Input:  {state: the whole workflow data, executionId}
Output: {released}   False: no stock was held, or the order is already finished
Errors: PaymentNotRefundedError: there is still a payment. Nothing was changed; the workflow goes
        to refund-payment first. Any other error is retried.

The order always becomes CANCELLING, also when no stock was held: a slow reserve-inventory could
otherwise still take stock after this step.
"""
from typing import Any

from lib import db
from lib.config import require_env
from lib.errors import PaymentNotRefundedError, TransientConflictError
from lib.log import logger
from lib.undo import TRIES, mark_as_cancelling, no_payment_left, read_open_order


def handler(event: dict[str, Any], context: Any) -> dict[str, bool]:
    logger.info("release-inventory", extra={"event": event})
    state, order_id = event["state"], event["state"]["order"]["orderId"]

    for _ in range(TRIES):
        row = read_open_order(order_id, event["executionId"])
        if row is None:
            return {"released": False}
        payment = db.read("PAYMENTS_TABLE", orderId=order_id)
        if payment and payment["status"] != "REFUNDED":
            raise PaymentNotRefundedError(f"{order_id} still has a payment")
        held = row["stockReserved"]
        stock = [give_stock_back(item) for item in row["reservedItems"]] if held else []
        if not db.transact([mark_as_cancelling(row, state, stock_held=False),
                            no_payment_left(order_id), *stock]):
            return {"released": held}
    raise TransientConflictError(f"{order_id} keeps changing")


def give_stock_back(item: dict[str, Any]) -> dict[str, Any]:
    return {"Update": {
        "TableName": require_env("PRODUCTS_TABLE"), "Key": {"productId": item["productId"]},
        "UpdateExpression": "ADD availableQuantity :q",
        "ExpressionAttributeValues": {":q": item["quantity"]}}}
