"""Summarise the orders that finished in the reporting window.

Input:  {input: {scheduledTime: ISO-8601}, executionId}  from EventBridge Scheduler, or
        {input: {periodStart, periodEnd}, executionId} for a manual test run
        (neither -> periodEnd = now, rounded down to the minute)
Output: {periodStart, periodEnd, generatedAt, totalOrders, successfulOrders, rejectedOrders,
         totalRevenue (cents), totalRevenueText: "1003.50", currency: "USD",
         rejectedByReason: {reason: count}, s3Key}
Logic:  window = [scheduledTime - REPORT_PERIOD_MINUTES, scheduledTime)  (start in, end out)
        For each UTC date in the window: Query index byProcessedDate with
        processedDate = :d AND processedAt BETWEEN :start AND :end; follow LastEvaluatedKey to
        the end (boto3: use the "query" paginator). Never Scan.
        BETWEEN includes both ends, so :end = to_iso(periodEnd - 1 ms). With periodEnd itself,
        an order exactly on the edge would be counted in two reports.
        successfulOrders = CONFIRMED, rejectedOrders = REJECTED, totalOrders = both.
        totalRevenue = sum of stored totalAmount of CONFIRMED orders (not recomputed from
        prices); int() it, DynamoDB returns Decimal.
        totalRevenueText = format_cents(totalRevenue), for people reading the S3 file.
        s3Key = reports/YYYY/MM/DD/report-<periodStart>-<periodEnd>.json, both times written as
        20261224T200000Z (UTC, no colons), in the folder of the day of periodEnd. With only one of
        the two, a manual report could get the name of a scheduled one and overwrite it.
Keep the counting part a pure function and unit-test it locally.
"""
from typing import Any

from lib.log import logger
from lib.models import Report


def handler(event: dict[str, Any], context: Any) -> Report:
    logger.info("build-report", extra={"event": event})
    raise NotImplementedError("build-report: see the contract above")
