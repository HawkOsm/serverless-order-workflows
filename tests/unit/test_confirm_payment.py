"""confirm-payment: answers one question, "is this order paid correctly?", and changes nothing."""
import json

import pytest

from handlers import confirm_payment
from lib.errors import OrderStateError, PaymentNotFoundError


def confirm(amount=5000):
    return confirm_payment.handler({"orderId": "ORD-1", "amount": amount, "executionId": "run-1"}, None)


def test_returns_the_stored_payment(database):
    database.payment()
    result = confirm()
    assert result == {"paymentId": "PAY-ORD-1", "status": "CAPTURED", "amount": 5000}
    json.dumps(result)


def test_no_payment(database):
    with pytest.raises(PaymentNotFoundError):
        confirm()


@pytest.mark.parametrize("changes", [{"status": "REFUNDED"}, {"executionId": "run-9"}])
def test_a_refunded_or_foreign_payment_does_not_count(database, changes):
    database.payment(**changes)
    with pytest.raises(PaymentNotFoundError):
        confirm()


def test_a_wrong_amount_is_not_the_same_as_no_payment(database):
    database.payment(amount=1)
    with pytest.raises(OrderStateError):  # the workflow refunds it
        confirm()
