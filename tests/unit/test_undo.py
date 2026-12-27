"""The undo staircase: refund-payment, release-inventory, reject-order.

Two rules must always hold (docs/step_pipeline.md, section 4):
1. No payment after the undo has started.
2. No stock back while a payment is still there.
"""
import pytest

from handlers import process_payment, refund_payment, reject_order, release_inventory, reserve_inventory
from lib import db
from lib.errors import OrderStateError, PaymentNotRefundedError, TransientConflictError

ORDER = {"orderId": "ORD-1", "customerId": "C-1", "items": [{"productId": "P-1", "quantity": 2}], "paymentMethod": "PAYPAL"}
HELD = {"stockReserved": True, "reservedItems": [{"productId": "P-1", "quantity": 2}]}


@pytest.fixture(autouse=True)
def product(database):
    database.put("PRODUCTS_TABLE", productId="P-1", availableQuantity=8)


def event(error="PaymentDeclinedError"):
    return {"state": {"order": ORDER, "source": {"key": "incoming/a.json", "sequencer": "1"},
                      "validation": {"valid": True, "contentHash": "hash"}, "error": {"Error": error}},
            "executionId": "run-1"}


def refund(error="PaymentDeclinedError"):
    return refund_payment.handler(event(error), None)


def release(error="PaymentDeclinedError"):
    return release_inventory.handler(event(error), None)


def reject(error="PaymentDeclinedError"):
    return reject_order.handler(event(error), None)


def row(database):
    return database.get("ORDERS_TABLE", orderId="ORD-1")


def test_the_whole_way_down(database, capsys):
    database.order(**HELD)
    database.payment()
    assert refund("ConfirmSimulatedError") == {"refunded": True}
    assert release("ConfirmSimulatedError") == {"released": True}
    result = reject("ConfirmSimulatedError")
    assert (result["status"], result["reason"], result["total"]) == ("REJECTED", "PROCESSING_ERROR", 0)
    assert database.get("PAYMENTS_TABLE", orderId="ORD-1")["status"] == "REFUNDED"
    assert database.stock("P-1") == 10
    order = row(database)
    assert (order["status"], order["stockReserved"], order["totalAmount"]) == ("REJECTED", False, 0)
    assert order["processedDate"] == result["processedAt"][:10]
    assert capsys.readouterr().out.count('"OrdersRejected": 1') == 1


def test_every_step_can_run_twice(database, capsys):
    database.order(**HELD)
    database.payment()
    refund(), refund()
    release(), release()
    assert reject() == reject()
    assert database.stock("P-1") == 10
    assert capsys.readouterr().out.count('"OrdersRejected": 1') == 1


@pytest.mark.parametrize("step", [refund, release])
def test_the_first_step_blocks_every_late_call(database, step):
    database.order()
    step()  # nothing was held and nothing was paid, but the undo has started
    assert row(database)["status"] == "CANCELLING"
    with pytest.raises(OrderStateError):
        process_payment.handler({"order": ORDER, "amount": 5000, "retryCount": 0, "executionId": "run-1"}, None)
    with pytest.raises(OrderStateError):
        reserve_inventory.handler({"order": ORDER, "executionId": "run-1"}, None)
    assert database.stock("P-1") == 8


def test_no_stock_back_while_a_payment_is_there(database):
    database.order(**HELD)
    database.payment()
    with pytest.raises(PaymentNotRefundedError):
        release()
    assert database.stock("P-1") == 8
    assert row(database)["status"] == "PROCESSING"


@pytest.mark.parametrize("step, expected", [(refund, {"refunded": True}), (release, None)])
def test_a_payment_that_arrives_between_reading_and_writing(database, monkeypatch, step, expected):
    database.order(**HELD)
    real, calls = db.transact, []

    def slow_payment_first(writes):
        if not calls:
            database.payment()
        calls.append(1)
        return real(writes)
    monkeypatch.setattr(db, "transact", slow_payment_first)
    if expected:
        assert step() == expected
        assert database.get("PAYMENTS_TABLE", orderId="ORD-1")["status"] == "REFUNDED"
    else:
        with pytest.raises(PaymentNotRefundedError):
            step()
        assert database.stock("P-1") == 8


def test_a_confirmed_order_is_kept(database):
    database.order(**HELD, )
    database.payment()
    database.order(**{**HELD, "status": "CONFIRMED", "totalAmount": 5000, "processedAt": "2026-12-27T10:00:00.000Z"})
    assert refund() == {"refunded": False}
    assert release() == {"released": False}
    assert reject() == {"status": "CONFIRMED", "reason": None, "detail": None, "total": 5000,
                        "processedAt": "2026-12-27T10:00:00.000Z"}
    assert database.get("PAYMENTS_TABLE", orderId="ORD-1")["status"] == "CAPTURED"
    assert database.stock("P-1") == 8


def test_the_first_reason_is_kept(database):
    database.order(**HELD)
    release("PaymentDeclinedError")
    result = reject("SomethingElse")
    assert (result["reason"], result["detail"]) == ("PAYMENT_DECLINED", "PaymentDeclinedError")


def test_reject_refuses_while_stock_is_held(database):
    database.order(**HELD)
    with pytest.raises(OrderStateError):
        reject()
    assert row(database)["status"] == "PROCESSING"


@pytest.mark.parametrize("step", [refund, release])
def test_an_order_that_keeps_changing_is_tried_again_later(database, monkeypatch, step):
    database.order(**HELD)
    monkeypatch.setattr(db, "transact", lambda writes: [db.CONDITION_FAILED] * len(writes))
    with pytest.raises(TransientConflictError):
        step()


@pytest.mark.parametrize("step", [refund, release])
def test_the_order_of_another_workflow_is_not_touched(database, step):
    database.order(executionId="run-9", **HELD)
    step()
    assert row(database)["status"] == "PROCESSING"
    assert database.stock("P-1") == 8
