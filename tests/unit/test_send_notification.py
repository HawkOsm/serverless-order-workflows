"""send-notification: tell the customer once; a failure never touches the order result."""
import logging

import pytest

from handlers import send_notification
from lib.errors import NotificationError


def send(status="CONFIRMED", reason=None, **simulate):
    return send_notification.handler({
        "order": {"orderId": "ORD-1", "customerId": "C-1", "simulate": simulate},
        "outcome": {"status": status, "reason": reason, "total": 18500}, "executionId": "run-1"}, None)


def messages(caplog):
    return [r.text for r in caplog.records if r.getMessage() == "notification sent"]


@pytest.fixture(autouse=True)
def info(caplog):
    caplog.set_level(logging.INFO)


def test_a_confirmed_order(database, caplog):
    database.order(status="CONFIRMED", notificationStatus="PENDING")
    result = send()
    assert (result["status"], result["channel"]) == ("SENT", "EMAIL")
    assert messages(caplog) == ["Your order ORD-1 is confirmed. Total: 185.00 USD."]
    row = database.get("ORDERS_TABLE", orderId="ORD-1")
    assert (row["notificationStatus"], row["notifiedAt"], row["status"]) == ("SENT", result["sentAt"], "CONFIRMED")


def test_a_rejected_order_gets_the_reason(database, caplog):
    database.order(status="REJECTED")
    send("REJECTED", "PAYMENT_DECLINED")
    assert messages(caplog) == ["Your order ORD-1 was not accepted: PAYMENT_DECLINED. You pay nothing."]


def test_a_lost_answer_does_not_send_the_message_again(database, caplog):
    database.order(status="CONFIRMED")
    assert send() == send()
    assert len(messages(caplog)) == 1


def test_the_simulated_failure(database, monkeypatch, caplog):
    monkeypatch.setattr("lib.config.SIMULATION_ENABLED", True)
    database.order(status="CONFIRMED", notificationStatus="PENDING")
    with pytest.raises(NotificationError):
        send(notification="FAILURE")
    assert messages(caplog) == []
    assert database.get("ORDERS_TABLE", orderId="ORD-1")["status"] == "CONFIRMED"


def test_the_row_of_another_workflow_is_left_alone(database):
    database.order(executionId="run-9")
    send()
    assert "notificationStatus" not in database.get("ORDERS_TABLE", orderId="ORD-1")
