"""build-report: which orders belong to the period, and what is counted."""
import json
from pathlib import Path

import pytest

from handlers import build_report

WORKFLOW = json.loads((Path(__file__).parents[2] / "statemachines/order.asl.json").read_text())


@pytest.fixture(autouse=True)
def period(monkeypatch):
    monkeypatch.setenv("REPORT_PERIOD_MINUTES", "5")


def report(**given):
    return build_report.handler({"input": given, "executionId": "run-1"}, None)


def finished(database, order_id, at, status="CONFIRMED", total=1000, **more):
    database.put("ORDERS_TABLE", orderId=order_id, status=status, totalAmount=total,
                 processedAt=at, processedDate=at[:10], **more)


def test_counts_and_revenue(database):
    finished(database, "A", "2026-12-24T19:56:00.000Z", total=18500)
    finished(database, "B", "2026-12-24T19:57:00.000Z", total=64350)
    finished(database, "C", "2026-12-24T19:58:00.000Z", "REJECTED", 0, rejectionReason="PAYMENT_DECLINED")
    finished(database, "D", "2026-12-24T19:59:00.000Z", "REJECTED", 0, rejectionReason="PAYMENT_DECLINED")
    database.order("E")  # still PROCESSING: not in the report
    result = report(scheduledTime="2026-12-24T20:00:00Z")
    assert (result["totalOrders"], result["successfulOrders"], result["rejectedOrders"]) == (4, 2, 2)
    assert (result["totalRevenue"], result["totalRevenueText"]) == (82850, "828.50")
    assert result["rejectedByReason"] == {"PAYMENT_DECLINED": 2}
    assert result["generatedAt"].endswith("Z")
    assert (result["periodStart"], result["periodEnd"]) == ("2026-12-24T19:55:00.000Z", "2026-12-24T20:00:00.000Z")


def test_technical_failures_are_counted_separately(database):
    for order_id, reason in (("A", "PROCESSING_ERROR"), ("B", "PAYMENT_NOT_FOUND"), ("C", "PAYMENT_DECLINED")):
        finished(database, order_id, "2026-12-24T19:58:00.000Z", "REJECTED", 0, rejectionReason=reason)
    result = report(scheduledTime="2026-12-24T20:00:00Z")
    assert result["technicalFailures"] == 2
    assert result["rejectedOrders"] == 3  # they are still rejected orders


def test_an_empty_period_has_no_technical_failures(database):
    assert report(scheduledTime="2026-12-24T20:00:00Z")["technicalFailures"] == 0


def test_the_report_and_the_workflow_call_the_same_reasons_technical():
    to_failed = [c for c in WORKFLOW["States"]["RouteOutcome"]["Choices"] if c["Next"] == "OrderFailed"]
    assert {rule["StringEquals"] for rule in to_failed[0]["Or"]} == set(build_report.TECHNICAL_REASONS)


def test_an_order_on_the_edge_is_in_exactly_one_report(database):
    finished(database, "A", "2026-12-24T20:00:00.000Z")
    counts = [report(scheduledTime=t)["totalOrders"] for t in ("2026-12-24T20:00:00Z", "2026-12-24T20:05:00Z")]
    assert counts == [0, 1]


def test_a_period_over_midnight_reads_both_days(database):
    finished(database, "A", "2026-12-24T23:58:00.000Z")
    finished(database, "B", "2026-12-25T00:01:00.000Z")
    assert report(scheduledTime="2026-12-25T00:02:00Z")["totalOrders"] == 2


def test_more_than_one_page_of_results(database, monkeypatch):
    monkeypatch.setattr(build_report, "PAGE_SIZE", 2)
    for n in range(5):
        finished(database, f"O-{n}", f"2026-12-24T19:57:0{n}.000Z")
    assert report(scheduledTime="2026-12-24T20:00:00Z")["totalOrders"] == 5


def test_an_empty_period_is_a_report_with_zeros(database):
    result = report(scheduledTime="2026-12-24T20:00:00Z")
    assert (result["totalOrders"], result["totalRevenueText"], result["rejectedByReason"]) == (0, "0.00", {})


def test_the_file_name_contains_the_period(database):
    assert report(scheduledTime="2026-12-24T20:00:00Z")["s3Key"] == \
        "reports/2026/12/24/report-20261224T195500Z-20261224T200000Z.json"


def test_istanbul_time_is_the_same_moment(database):
    assert report(scheduledTime="2026-12-24T23:00:00+03:00")["s3Key"] == report(scheduledTime="2026-12-24T20:00:00Z")["s3Key"]


def test_a_period_given_by_hand(database):
    finished(database, "A", "2026-12-22T10:00:00.000Z")
    assert report(periodStart="2026-12-20T00:00:00Z", periodEnd="2026-12-25T00:00:00Z")["totalOrders"] == 1


def test_without_input_it_reports_up_to_the_last_full_minute(database):
    assert report()["periodEnd"].endswith(":00.000Z")


def test_a_scheduled_report_asks_for_the_period_before_again(database):
    result = report(scheduledTime="2026-12-24T20:00:00Z")
    assert result["recheck"] == {"periodStart": "2026-12-24T19:50:00.000Z", "periodEnd": "2026-12-24T19:55:00.000Z"}
    again = report(**result["recheck"])
    assert "recheck" not in again  # one step back, never a chain
    assert again["s3Key"] == report(scheduledTime="2026-12-24T19:55:00Z")["s3Key"]  # replaces that file
