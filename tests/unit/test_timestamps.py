from datetime import UTC, datetime, timedelta, timezone

import pytest

from lib.timestamps import now_iso, to_iso


def test_a_whole_second_keeps_its_milliseconds():
    assert to_iso(datetime(2026, 12, 24, 20, 0, 0, tzinfo=UTC)) == "2026-12-24T20:00:00.000Z"


def test_other_time_zones_become_utc():
    istanbul = timezone(timedelta(hours=3))
    assert to_iso(datetime(2026, 12, 24, 23, 0, 0, tzinfo=istanbul)) == "2026-12-24T20:00:00.000Z"


def test_text_order_is_time_order():
    start = datetime(2026, 12, 24, 19, 59, 59, 999_000, tzinfo=UTC)
    moments = [start + timedelta(milliseconds=ms) for ms in (0, 1, 2, 500, 1001)]
    assert [to_iso(m) for m in moments] == sorted(to_iso(m) for m in moments)


def test_a_datetime_without_time_zone_is_refused():
    with pytest.raises(ValueError):
        to_iso(datetime(2026, 12, 24, 20, 0, 0))


def test_now_has_the_same_format():
    assert len(now_iso()) == len("2026-12-24T20:00:00.000Z")
