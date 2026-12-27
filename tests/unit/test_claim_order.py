"""claim-order: one order ID belongs to one order, for ever."""
import pytest

from handlers import claim_order
from lib.errors import OrderIdConflictError


def claim(run="run-1", content="hash-1"):
    return claim_order.handler({"orderId": "ORD-1", "customerId": "C-1", "contentHash": content,
                                "source": {"key": "incoming/a.json"}, "executionId": run}, None)


def test_the_first_order_gets_the_id(database):
    assert claim() == {"claimed": True, "existingStatus": None}
    row = database.get("ORDERS_TABLE", orderId="ORD-1")
    assert (row["status"], row["stockReserved"], row["executionId"]) == ("PROCESSING", False, "run-1")
    assert row["sourceKey"] == "incoming/a.json"


def test_a_repeated_call_of_the_same_workflow_still_owns_it(database):
    claim()
    assert claim()["claimed"] is True
    assert "duplicateAttempts" not in database.get("ORDERS_TABLE", orderId="ORD-1")


def test_the_same_order_again_is_a_duplicate(database, capsys):
    claim()
    assert claim(run="run-2") == {"claimed": False, "existingStatus": "PROCESSING"}
    assert claim(run="run-3")["claimed"] is False
    row = database.get("ORDERS_TABLE", orderId="ORD-1")
    assert (row["duplicateAttempts"], row["executionId"]) == (2, "run-1")
    assert capsys.readouterr().out.count('"DuplicateOrders": 1') == 2


def test_another_order_with_a_used_id_is_a_conflict(database):
    claim()
    before = database.get("ORDERS_TABLE", orderId="ORD-1")
    with pytest.raises(OrderIdConflictError):
        claim(run="run-2", content="hash-2")
    assert database.get("ORDERS_TABLE", orderId="ORD-1") == before


def test_a_failed_counter_does_not_change_the_answer(database, monkeypatch):
    claim()
    def broken(order_id):
        raise claim_order.ClientError({"Error": {"Code": "TransactionConflictException"}}, "UpdateItem")
    monkeypatch.setattr(claim_order, "count_duplicate", broken)
    assert claim(run="run-2")["claimed"] is False
