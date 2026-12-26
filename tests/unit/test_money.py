import pytest

from lib.money import format_cents, percent_of


@pytest.mark.parametrize("cents, text", [
    (0, "0.00"),
    (5, "0.05"),
    (2500, "25.00"),
    (19999, "199.99"),
    (100350, "1003.50"),
])
def test_format_cents(cents, text):
    assert format_cents(cents) == text


@pytest.mark.parametrize("value", [1.5, 25.0, -1, float("nan"), True, "2500", None])
def test_format_cents_refuses_anything_else(value):
    with pytest.raises(ValueError):
        format_cents(value)


def test_ten_percent_of_715_is_71_50():  # test T5
    assert percent_of(71500, 10) == 7150


def test_percent_of_rounds_half_up_to_a_whole_cent():
    assert percent_of(50001, 10) == 5000  # 5000.1
    assert percent_of(50005, 10) == 5001  # 5000.5


def test_percent_of_stays_a_whole_number():
    assert isinstance(percent_of(50001, 10), int)
