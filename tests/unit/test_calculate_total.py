"""calculate-total: discount and delivery rules, in whole cents."""
import pytest

from handlers import calculate_total


def total(subtotal: int, delivery: str = "STANDARD"):
    product = {"productId": "P-1", "name": "Mouse", "quantity": 1, "unitPrice": subtotal}
    event = {"order": {"orderId": "ORD-1", "deliveryType": delivery}, "products": [product], "executionId": "run-1"}
    return calculate_total.handler(event, None)


@pytest.mark.parametrize("subtotal, discount", [(49999, 0), (50000, 0), (50001, 5000), (60000, 6000)])
def test_discount_only_above_500_dollars(subtotal, discount):
    assert total(subtotal)["discount"] == discount


def test_express_costs_15_dollars_more():
    assert total(1000, "EXPRESS")["total"] == 2500
    assert total(1000, "STANDARD")["total"] == 1000


def test_delivery_does_not_count_for_the_discount():
    result = total(49000, "EXPRESS")
    assert (result["discount"], result["total"]) == (0, 50500)


def test_delivery_is_not_discounted():
    assert total(60000, "EXPRESS")["total"] == 60000 - 6000 + 1500


def test_every_item_keeps_its_price_and_line_total():
    products = [{"productId": "P-1", "name": "Mouse", "quantity": 2, "unitPrice": 2500, "available": True},
                {"productId": "P-2", "name": "Keyboard", "quantity": 1, "unitPrice": 12000, "available": True}]
    result = calculate_total.handler(
        {"order": {"orderId": "ORD-1", "deliveryType": "EXPRESS"}, "products": products, "executionId": "run-1"}, None)
    assert result["items"][0] == {"productId": "P-1", "name": "Mouse", "quantity": 2, "unitPrice": 2500, "lineTotal": 5000}
    assert (result["subtotal"], result["total"], result["currency"]) == (17000, 18500, "USD")
