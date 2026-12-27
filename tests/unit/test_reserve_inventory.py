"""reserve-inventory: all products or none, and never below zero."""
import pytest

from handlers import reserve_inventory
from lib.errors import OrderStateError, OutOfStockError

ITEMS = [{"productId": "P-1", "quantity": 2}, {"productId": "P-2", "quantity": 1}]


@pytest.fixture(autouse=True)
def products(database):
    database.put("PRODUCTS_TABLE", productId="P-1", availableQuantity=10)
    database.put("PRODUCTS_TABLE", productId="P-2", availableQuantity=1)


def reserve(run="run-1", order_id="ORD-1", **changes):
    order = {"orderId": order_id, "items": ITEMS, **changes}
    return reserve_inventory.handler({"order": order, "executionId": run}, None)


def test_holds_the_stock_and_remembers_what_was_taken(database):
    database.order()
    assert reserve() == {"reserved": True}
    assert (database.stock("P-1"), database.stock("P-2")) == (8, 0)
    row = database.get("ORDERS_TABLE", orderId="ORD-1")
    assert row["stockReserved"] is True
    assert row["reservedItems"] == ITEMS


def test_a_repeated_call_does_not_take_the_stock_twice(database):
    database.order()
    reserve()
    assert reserve() == {"reserved": True}  # P-2 is at 0 now, but these units are ours
    assert (database.stock("P-1"), database.stock("P-2")) == (8, 0)


def test_one_missing_product_takes_nothing(database):
    database.order()
    database.put("PRODUCTS_TABLE", productId="P-2", availableQuantity=0)
    with pytest.raises(OutOfStockError):
        reserve()
    assert database.stock("P-1") == 10
    assert database.get("ORDERS_TABLE", orderId="ORD-1")["stockReserved"] is False


def test_the_last_unit_goes_to_one_order_only(database):
    database.order("ORD-1")
    database.order("ORD-2", executionId="run-2")
    reserve()
    with pytest.raises(OutOfStockError):
        reserve(run="run-2", order_id="ORD-2")
    assert database.stock("P-2") == 0


@pytest.mark.parametrize("changes", [{"status": "CANCELLING"}, {"status": "REJECTED"}, {"executionId": "run-9"}])
def test_a_late_call_cannot_take_stock(database, changes):
    database.order(**changes)
    with pytest.raises(OrderStateError):
        reserve()
    assert database.stock("P-1") == 10


def test_the_delay_for_the_race_test_works_only_in_test_mode(database, monkeypatch):
    waited = []
    monkeypatch.setattr(reserve_inventory.time, "sleep", waited.append)
    database.order("ORD-1")
    reserve(simulate={"reserveDelaySeconds": 60})
    assert waited == []
    monkeypatch.setattr("lib.config.SIMULATION_ENABLED", True)
    reserve(simulate={"reserveDelaySeconds": 60})
    assert waited == [10]
