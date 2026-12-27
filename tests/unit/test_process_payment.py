"""process-payment: one order is paid at most once, and only while it is being processed."""
import pytest

from handlers import process_payment
from lib.errors import OrderStateError, PaymentDeclinedError, PaymentUnavailableError


def pay(retry=0, amount=5000, **simulate):
    order = {"orderId": "ORD-1", "paymentMethod": "PAYPAL", "simulate": simulate}
    return process_payment.handler(
        {"order": order, "amount": amount, "retryCount": retry, "executionId": "run-1"}, None)


@pytest.fixture
def test_mode(monkeypatch):
    monkeypatch.setattr("lib.config.SIMULATION_ENABLED", True)


def test_stores_the_payment(database):
    database.order()
    assert pay() == {"paymentId": "PAY-ORD-1", "status": "CAPTURED", "amount": 5000}
    row = database.get("PAYMENTS_TABLE", orderId="ORD-1")
    assert (row["amount"], row["method"], row["status"], row["executionId"]) == (5000, "PAYPAL", "CAPTURED", "run-1")


def test_a_repeated_call_never_charges_twice(database):
    database.order()
    first = pay()
    before = database.get("PAYMENTS_TABLE", orderId="ORD-1")
    assert pay(retry=1) == first
    assert database.get("PAYMENTS_TABLE", orderId="ORD-1") == before


@pytest.mark.parametrize("changes", [{"status": "CANCELLING"}, {"status": "REJECTED"}, {"executionId": "run-9"}])
def test_a_late_payment_is_refused(database, changes):
    database.order(**changes)
    with pytest.raises(OrderStateError):
        pay()
    assert database.all("PAYMENTS_TABLE") == []


@pytest.mark.parametrize("changes", [{"executionId": "run-9"}, {"status": "REFUNDED"}])
def test_an_old_payment_does_not_pay_for_this_order(database, changes):
    database.order()
    database.payment(**changes)
    with pytest.raises(OrderStateError):
        pay()


def test_a_busy_payment_service_works_at_the_third_try(database, test_mode):
    database.order()
    for retry in (0, 1):
        with pytest.raises(PaymentUnavailableError):
            pay(retry, payment="TEMPORARY_FAILURE")
    assert pay(2, payment="TEMPORARY_FAILURE")["status"] == "CAPTURED"


def test_a_service_that_stays_busy(database, test_mode):
    database.order()
    with pytest.raises(PaymentUnavailableError):
        pay(3, payment="TEMPORARY_FAILURE_ALWAYS")
    assert database.all("PAYMENTS_TABLE") == []


def test_a_declined_card(database, test_mode):
    database.order()
    with pytest.raises(PaymentDeclinedError):
        pay(payment="PERMANENT_FAILURE")
    assert database.all("PAYMENTS_TABLE") == []


def test_the_test_switch_does_nothing_in_production(database):
    database.order()
    assert pay(payment="PERMANENT_FAILURE")["status"] == "CAPTURED"
