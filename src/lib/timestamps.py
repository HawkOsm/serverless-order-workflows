"""Timestamps are text in UTC, always with milliseconds: "2026-12-24T20:00:00.000Z".

They are compared as text (processedAt is the sort key of the report index), so all of them must
have the same length. Do not use isoformat() on its own: it leaves out the fraction when it is
zero, and it writes "+00:00" instead of "Z".
"""
from datetime import UTC, datetime


def to_iso(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise ValueError("The datetime has no time zone")
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def now_iso() -> str:
    return to_iso(datetime.now(UTC))
