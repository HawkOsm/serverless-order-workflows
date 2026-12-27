"""Hold the stock for all products, all or nothing, BEFORE the payment.

Input:  {order, executionId}
Output: {reserved: True}
Errors: OutOfStockError: a product has less stock than ordered. Nothing was taken.
        OrderStateError: the order is not PROCESSING any more, or belongs to another workflow.
        Both are final. TransientConflictError is retried.
"""
import time
from typing import Any

from lib import db
from lib.config import require_env, simulate_options
from lib.errors import OrderStateError, OutOfStockError
from lib.log import logger


def handler(event: dict[str, Any], context: Any) -> dict[str, bool]:
    logger.info("reserve-inventory", extra={"event": event})
    order, me = event["order"], event["executionId"]
    wait_for_race_test(order)

    codes = db.transact([take_product(item) for item in order["items"]] + [mark_as_held(order, me)])
    if codes:
        explain_refusal(codes, order["orderId"], me)
    return {"reserved": True}


def take_product(item: dict[str, Any]) -> dict[str, Any]:
    return {"Update": {
        "TableName": require_env("PRODUCTS_TABLE"), "Key": {"productId": item["productId"]},
        "UpdateExpression": "SET availableQuantity = availableQuantity - :q",
        "ConditionExpression": "availableQuantity >= :q",  # also false when there is no such product
        "ExpressionAttributeValues": {":q": item["quantity"]}}}


def mark_as_held(order: dict[str, Any], me: str) -> dict[str, Any]:
    """Remember on the order what was taken, so that release-inventory can give it back."""
    taken = [{"productId": item["productId"], "quantity": item["quantity"]} for item in order["items"]]
    return {"Update": {
        "TableName": require_env("ORDERS_TABLE"), "Key": {"orderId": order["orderId"]},
        "UpdateExpression": "SET stockReserved = :yes, reservedItems = :taken",
        "ConditionExpression": "#status = :processing AND executionId = :me AND stockReserved = :no",
        "ExpressionAttributeNames": {"#status": "status"},
        "ExpressionAttributeValues": {":yes": True, ":no": False, ":taken": taken,
                                      ":processing": "PROCESSING", ":me": me}}}


def explain_refusal(codes: list[str], order_id: str, me: str) -> None:
    """Nothing was written. Return if the stock is already ours, otherwise raise the right error."""
    # Look at the order first: after we took the last unit ourselves, the product is refused too.
    row = db.read("ORDERS_TABLE", orderId=order_id) or {}
    if row.get("executionId") == me and row.get("status") == "PROCESSING" and row["stockReserved"]:
        return  # our own repeated call: the first answer was lost
    if codes[-1] == db.CONDITION_FAILED:  # the order was the last write
        raise OrderStateError(f"cannot hold stock for {order_id}: status {row.get('status')}")
    raise OutOfStockError(f"not enough stock for {order_id}")


def wait_for_race_test(order: dict[str, Any]) -> None:
    """Test X2: two orders wait here, so that both want the last unit at the same moment."""
    seconds = simulate_options(order).get("reserveDelaySeconds", 0)
    if seconds:
        time.sleep(min(seconds, 10))
