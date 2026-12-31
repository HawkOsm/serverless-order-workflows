"""recover-orders against simulated DynamoDB. Step Functions is replaced by a fixed answer."""
import pytest
from botocore.exceptions import ClientError

from handlers import claim_order, recover_orders
from lib.errors import RecoveryError

LONG_AGO = "2026-01-01T00:00:00.000Z"


@pytest.fixture
def stopped(monkeypatch):
    """Every run has stopped, unless the test adds it to this set."""
    running: set[str] = set()
    monkeypatch.setattr(recover_orders, "still_running", lambda execution_id: execution_id in running)
    return running


def open_order(database, order_id="ORD-1", **changes):
    database.order(order_id, openState="OPEN", createdAt=LONG_AGO, **changes)


def recover():
    return recover_orders.handler({}, None)["recovered"]


def test_a_stuck_paid_order_is_refunded_restocked_and_rejected(database, stopped):
    database.put("PRODUCTS_TABLE", productId="P-1", availableQuantity=3)
    open_order(database, status="CANCELLING", stockReserved=True,
               reservedItems=[{"productId": "P-1", "quantity": 2}])
    database.payment()

    assert recover() == ["ORD-1"]

    order = database.get("ORDERS_TABLE", orderId="ORD-1")
    assert (order["status"], order["rejectionReason"]) == ("REJECTED", "PROCESSING_ERROR")
    assert "openState" not in order
    assert database.get("PAYMENTS_TABLE", orderId="ORD-1")["status"] == "REFUNDED"
    assert database.stock("P-1") == 5
    assert recover() == []  # a second run finds nothing and gives no stock back twice
    assert database.stock("P-1") == 5


def test_a_running_order_is_left_alone(database, stopped):
    stopped.add("run-1")
    open_order(database)
    assert recover() == []
    assert database.get("ORDERS_TABLE", orderId="ORD-1")["status"] == "PROCESSING"


def test_one_broken_order_does_not_hold_back_the_others(database, stopped):
    open_order(database, "ORD-1", stockReserved=True)  # no list of reserved items: cannot be undone
    open_order(database, "ORD-2")
    with pytest.raises(RecoveryError, match="ORD-1"):
        recover()
    assert database.get("ORDERS_TABLE", orderId="ORD-2")["status"] == "REJECTED"


def test_a_new_order_is_in_the_index_of_open_orders(database):
    claim_order.handler({"orderId": "ORD-9", "customerId": "C-1", "contentHash": "h",
                         "source": {"key": "incoming/a.json"}, "executionId": "run-9"}, None)
    assert database.get("ORDERS_TABLE", orderId="ORD-9")["openState"] == "OPEN"


def test_an_expired_run_is_not_running(monkeypatch):
    def fail(**_):
        raise ClientError({"Error": {"Code": "ExecutionDoesNotExist"}}, "DescribeExecution")
    monkeypatch.setattr(recover_orders.stepfunctions, "describe_execution", fail)
    assert recover_orders.still_running("arn") is False
