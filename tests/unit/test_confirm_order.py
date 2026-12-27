"""confirm-order: CONFIRMED, the order items and the payment check are one transaction."""
import pytest

from handlers import confirm_order
from lib.errors import ConfirmSimulatedError, OrderStateError

PRICING = {"items": [{"productId": "P-1", "name": "Mouse", "quantity": 2, "unitPrice": 2500, "lineTotal": 5000}],
           "subtotal": 5000, "discount": 0, "deliveryCharge": 0, "total": 5000, "currency": "USD"}


def confirm(**simulate):
    return confirm_order.handler({
        "order": {"orderId": "ORD-1", "simulate": simulate}, "pricing": PRICING,
        "payment": {"paymentId": "PAY-ORD-1", "status": "CAPTURED", "amount": 5000}, "executionId": "run-1"}, None)


def test_confirms_the_order_and_saves_its_items(database, capsys):
    database.order(stockReserved=True)
    database.payment()
    result = confirm()
    assert (result["status"], result["reason"], result["total"]) == ("CONFIRMED", None, 5000)
    row = database.get("ORDERS_TABLE", orderId="ORD-1")
    assert (row["status"], row["totalAmount"], row["paymentId"]) == ("CONFIRMED", 5000, "PAY-ORD-1")
    assert row["processedAt"] == result["processedAt"]
    assert row["processedDate"] == result["processedAt"][:10]
    assert row["notificationStatus"] == "PENDING"
    assert database.get("ORDER_ITEMS_TABLE", orderId="ORD-1", productId="P-1")["unitPrice"] == 2500
    printed = capsys.readouterr().out
    assert '"OrdersConfirmed": 1' in printed
    assert '"Revenue": 50.0' in printed


def test_a_repeated_call_gives_the_same_answer_and_counts_once(database, capsys):
    database.order(stockReserved=True)
    database.payment()
    assert confirm() == confirm()
    assert capsys.readouterr().out.count('"OrdersConfirmed": 1') == 1


@pytest.mark.parametrize("order, payment", [
    ({"status": "CANCELLING"}, {}),
    ({"stockReserved": False}, {}),
    ({"executionId": "run-9"}, {}),
    ({}, {"status": "REFUNDED"}),
    ({}, {"amount": 4999}),
])
def test_nothing_is_written_when_the_order_or_payment_is_not_right(database, order, payment):
    database.order(**{"stockReserved": True, **order})
    database.payment(**payment)
    before = database.get("ORDERS_TABLE", orderId="ORD-1")
    with pytest.raises(OrderStateError):
        confirm()
    assert database.get("ORDERS_TABLE", orderId="ORD-1") == before
    assert database.all("ORDER_ITEMS_TABLE") == []


def test_no_payment_means_no_confirmed_order(database):
    database.order(stockReserved=True)
    with pytest.raises(OrderStateError):
        confirm()


def test_the_simulated_failure(database, monkeypatch):
    monkeypatch.setattr("lib.config.SIMULATION_ENABLED", True)
    database.order(stockReserved=True)
    database.payment()
    with pytest.raises(ConfirmSimulatedError):
        confirm(confirm="FAILURE")
