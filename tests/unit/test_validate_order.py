"""validate-order: which orders are accepted, and when two files are the same order."""
import copy

import pytest

from handlers import validate_order
from handlers.validate_order import find_item_problems

ORDER = {
    "orderId": "ORD-1", "customerId": "C-1",
    "items": [{"productId": "P-1", "quantity": 2}, {"productId": "P-2", "quantity": 1}],
    "paymentMethod": "CREDIT_CARD", "deliveryType": "EXPRESS",
}


def check(**changes):
    return validate_order.handler({"order": {**copy.deepcopy(ORDER), **changes}, "executionId": "run-1"}, None)


def test_a_good_order_is_valid():
    result = check()
    assert result["valid"] is True
    assert result["reasons"] == []
    assert len(result["contentHash"]) == 64


@pytest.mark.parametrize("order_id", [
    "", " ", "ord-1", "ORD-1 ", " ORD-1", "ORD-1\n", "-ORD", "ORD_1", "ÖRD-1", "X" * 65, None, 7, ["ORD-1"]])
def test_there_is_only_one_way_to_write_an_order_id(order_id):
    result = check(orderId=order_id)
    assert result["valid"] is False
    assert result["contentHash"] is None


def test_the_longest_order_id_is_valid():
    assert check(orderId="X" * 64)["valid"] is True


@pytest.mark.parametrize("changes, field", [
    ({"customerId": ""}, "customerId"),
    ({"customerId": "C" * 65}, "customerId"),
    ({"customerId": 5}, "customerId"),
    ({"items": []}, "items"),
    ({"items": "P-1"}, "items"),
    ({"items": ["P-1"]}, "items[0]"),
    ({"items": [{"productId": "", "quantity": 1}]}, "items[0].productId"),
    ({"items": [{"productId": "P-1"}]}, "items[0].quantity"),
    ({"items": [{"productId": "P-1", "quantity": 0}]}, "items[0].quantity"),
    ({"items": [{"productId": "P-1", "quantity": 101}]}, "items[0].quantity"),
    ({"items": [{"productId": "P-1", "quantity": 2.0}]}, "items[0].quantity"),
    ({"items": [{"productId": "P-1", "quantity": True}]}, "items[0].quantity"),
    ({"items": [{"productId": "P-1", "quantity": 1}] * 2}, "items[1].productId"),
    ({"paymentMethod": "CASH"}, "paymentMethod"),
    ({"paymentMethod": ["PAYPAL"]}, "paymentMethod"),
    ({"deliveryType": "TELEPORT"}, "deliveryType"),
    ({"simulate": "yes"}, "simulate"),
])
def test_a_wrong_value_is_reported_with_its_field(changes, field):
    result = check(**changes)
    assert result["valid"] is False
    assert any(reason.startswith(field) for reason in result["reasons"])


def test_an_empty_order_lists_every_problem():
    result = validate_order.handler({"order": {}, "executionId": "run-1"}, None)
    assert len(result["reasons"]) == 5


def test_more_than_20_items_give_one_short_reason():
    assert len(check(items=[{}] * 5000)["reasons"]) == 1


def test_a_reason_never_repeats_the_value():
    assert "SECRET" not in str(check(paymentMethod="SECRET")["reasons"])


def test_the_same_order_written_differently_has_the_same_hash():
    assert check()["contentHash"] == check(items=ORDER["items"][::-1], note="hello")["contentHash"]


@pytest.mark.parametrize("changes", [
    {"customerId": "C-2"}, {"items": [{"productId": "P-1", "quantity": 3}]},
    {"paymentMethod": "PAYPAL"}, {"deliveryType": "STANDARD"}])
def test_another_order_has_another_hash(changes):
    assert check()["contentHash"] != check(**changes)["contentHash"]


@pytest.mark.parametrize("length, allowed", [(64, True), (65, False), (3000, False)])
def test_a_product_id_has_a_maximum_length(length, allowed):
    items = [{"productId": "P" * length, "quantity": 1}]
    assert (find_item_problems(items) == []) is allowed
