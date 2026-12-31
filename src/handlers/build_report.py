"""Summarise the orders that finished in the reporting period.

Input:  {input: {scheduledTime}, executionId}            from EventBridge Scheduler, or
        {input: {periodStart, periodEnd}, executionId}   for a manual run
        (neither: the period ends at the last full minute)
Output: the report (see models.py) and s3Key, where the workflow stores it. A run that was not
        given both ends also returns `recheck`, the period before: the workflow builds that one
        again, so an order that reached the index too late is still counted.

The period is [start, end): an order exactly on the edge is in one report, never in two.
"""
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

from lib import db
from lib.config import require_env
from lib.log import logger
from lib.models import Report
from lib.money import format_cents
from lib.timestamps import now_iso, to_iso

PAGE_SIZE = 500
# The same reasons end the order workflow in OrderFailed (state RouteOutcome).
TECHNICAL_REASONS = ("PROCESSING_ERROR", "PAYMENT_NOT_FOUND")


def handler(event: dict[str, Any], context: Any) -> Report:
    logger.info("build-report", extra={"event": event})
    start, end = reporting_period(event["input"])
    report = {"periodStart": to_iso(start), "periodEnd": to_iso(end), "generatedAt": now_iso(),
              **count_orders(finished_orders(start, end)), "s3Key": file_name(start, end)}
    if "periodStart" not in event["input"]:
        report["recheck"] = {"periodStart": to_iso(start - (end - start)), "periodEnd": to_iso(start)}
    return report


def reporting_period(given: dict[str, str]) -> tuple[datetime, datetime]:
    if "periodStart" in given and "periodEnd" in given:
        return parse(given["periodStart"]), parse(given["periodEnd"])
    if "scheduledTime" in given:  # the planned time, not the real one: a late start changes nothing
        end = parse(given["scheduledTime"])
    else:
        end = datetime.now(UTC).replace(second=0, microsecond=0)
    return end - timedelta(minutes=int(require_env("REPORT_PERIOD_MINUTES"))), end


def parse(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


def finished_orders(start: datetime, end: datetime) -> Iterable[dict[str, Any]]:
    """One query per day on the index. Never a scan: old orders cost nothing."""
    last = end - timedelta(milliseconds=1)  # BETWEEN includes both ends
    day = start.date()
    while day <= last.date():
        pages = db.client.get_paginator("query").paginate(
            TableName=require_env("ORDERS_TABLE"), IndexName="byProcessedDate",
            KeyConditionExpression="processedDate = :day AND processedAt BETWEEN :start AND :last",
            ExpressionAttributeValues={":day": day.isoformat(), ":start": to_iso(start), ":last": to_iso(last)},
            PaginationConfig={"PageSize": PAGE_SIZE})
        for page in pages:
            yield from page["Items"]
        day += timedelta(days=1)


def count_orders(orders: Iterable[dict[str, Any]]) -> dict[str, Any]:
    confirmed, revenue, reasons = 0, 0, Counter()
    for order in orders:
        if order["status"] == "CONFIRMED":
            confirmed += 1
            revenue += int(order["totalAmount"])  # the stored total: a new price changes nothing
        else:
            reasons[order["rejectionReason"]] += 1
    rejected = reasons.total()
    return {"totalOrders": confirmed + rejected, "successfulOrders": confirmed,
            "rejectedOrders": rejected,
            "technicalFailures": sum(reasons[reason] for reason in TECHNICAL_REASONS),
            "totalRevenue": revenue,
            "totalRevenueText": format_cents(revenue), "currency": "USD",
            "rejectedByReason": dict(reasons)}


def file_name(start: datetime, end: datetime) -> str:
    """Both times are in the name, so a manual report never replaces a scheduled one."""
    return f"reports/{end:%Y/%m/%d}/report-{start:%Y%m%dT%H%M%SZ}-{end:%Y%m%dT%H%M%SZ}.json"
