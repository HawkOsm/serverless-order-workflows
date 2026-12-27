"""reject-order: why an order is rejected, and under which key a bad file is stored."""
import pytest

from handlers import reject_order
from lib.undo import rejection_reason

SOURCE = {"key": "incoming/a.json", "sequencer": "007"}


@pytest.mark.parametrize("state, expected", [
    ({"rejection": {"reason": "CUSTOMER_NOT_ELIGIBLE", "detail": "BLOCKED"}}, ("CUSTOMER_NOT_ELIGIBLE", "BLOCKED")),
    ({"rejection": {"reason": "INSUFFICIENT_STOCK"}, "checks": {"products": {"items": [
        {"productId": "P-1", "available": True}, {"productId": "P-2", "available": False}]}}}, ("INSUFFICIENT_STOCK", ["P-2"])),
    ({"error": {"Error": "OrderParseError"}}, ("UNREADABLE_FILE", "OrderParseError")),
    ({"error": {"Error": "OrderLocationError"}}, ("UNREADABLE_FILE", "OrderLocationError")),
    ({"error": {"Error": "FileReplacedError"}}, ("UNREADABLE_FILE", "FileReplacedError")),
    ({"validation": {"valid": False, "reasons": ["items ..."]}}, ("INVALID_ORDER", ["items ..."])),
    ({"error": {"Error": "OrderIdConflictError"}}, ("ORDER_ID_CONFLICT", "OrderIdConflictError")),
    ({"error": {"Error": "OutOfStockError"}}, ("INSUFFICIENT_STOCK", "OutOfStockError")),
    ({"error": {"Error": "PaymentDeclinedError"}}, ("PAYMENT_DECLINED", "PaymentDeclinedError")),
    ({"error": {"Error": "PaymentUnavailableError"}}, ("PAYMENT_UNAVAILABLE", "PaymentUnavailableError")),
    ({"error": {"Error": "PaymentNotFoundError"}}, ("PAYMENT_NOT_FOUND", "PaymentNotFoundError")),
    ({"error": {"Error": "Sandbox.Timedout"}}, ("PROCESSING_ERROR", "Sandbox.Timedout")),
    ({}, ("PROCESSING_ERROR", None)),
])
def test_reason(state, expected):
    assert rejection_reason(state) == expected


def reject(**state):
    return reject_order.handler({"state": {"source": SOURCE, **state}, "executionId": "run-1"}, None)


def test_an_unreadable_file_is_stored_without_an_order_id(database):
    result = reject(error={"Error": "OrderParseError"})
    assert (result["status"], result["reason"], result["total"]) == ("REJECTED", "UNREADABLE_FILE", 0)
    row = database.all("ORDERS_TABLE")[0]
    assert row["orderId"] == "FILE#incoming/a.json#007"
    assert "orderIdInFile" not in row


INVALID = {"order": {"orderId": "ORD-1", "customerId": "C-1"}, "validation": {"valid": False, "reasons": ["items"]}}


def test_an_invalid_order_does_not_use_up_its_id(database):
    reject(**INVALID)
    assert database.get("ORDERS_TABLE", orderId="ORD-1") is None
    row = database.all("ORDERS_TABLE")[0]
    assert (row["orderIdInFile"], row["customerId"], row["rejectionReason"]) == ("ORD-1", "C-1", "INVALID_ORDER")


def test_ids_of_the_wrong_type_are_left_out(database):
    reject(order={"orderId": ["x"], "customerId": "C" * 65}, validation={"valid": False, "reasons": []})
    row = database.all("ORDERS_TABLE")[0]
    assert "orderIdInFile" not in row and "customerId" not in row


def test_one_upload_is_one_row_even_if_its_event_arrives_twice(database, capsys):
    assert reject(**INVALID) == reject(**INVALID)
    assert len(database.all("ORDERS_TABLE")) == 1
    assert capsys.readouterr().out.count('"OrdersRejected": 1') == 1


VALID = {"order": {"orderId": "ORD-1", "customerId": "C-1"}, "validation": {"valid": True, "contentHash": "hash-2"}}


def test_a_conflict_does_not_change_the_first_order(database):
    database.order(executionId="run-9")
    before = database.get("ORDERS_TABLE", orderId="ORD-1")
    assert reject(**VALID, error={"Error": "OrderIdConflictError"})["reason"] == "ORDER_ID_CONFLICT"
    assert database.get("ORDERS_TABLE", orderId="ORD-1") == before
    assert database.get("ORDERS_TABLE", orderId="FILE#incoming/a.json#007")["orderIdInFile"] == "ORD-1"


def test_a_valid_order_that_could_not_be_claimed_uses_up_its_id(database):
    assert reject(**VALID, error={"Error": "Sandbox.Timedout"})["reason"] == "PROCESSING_ERROR"
    row = database.get("ORDERS_TABLE", orderId="ORD-1")
    assert (row["status"], row["contentHash"]) == ("REJECTED", "hash-2")


def test_a_claim_with_a_lost_answer_is_closed(database):
    database.order()  # claim-order did write the row
    assert reject(**VALID, error={"Error": "Sandbox.Timedout"})["status"] == "REJECTED"
    assert database.get("ORDERS_TABLE", orderId="ORD-1")["status"] == "REJECTED"
    assert len(database.all("ORDERS_TABLE")) == 1
