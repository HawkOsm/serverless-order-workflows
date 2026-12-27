"""Rules that both workflow files must keep, whoever edits them. No AWS needed."""
import json
from pathlib import Path

import pytest

FOLDER = Path(__file__).parents[2] / "statemachines"
ORDER = json.loads((FOLDER / "order.asl.json").read_text())
REPORT = json.loads((FOLDER / "report.asl.json").read_text())


def lambda_steps(states: dict) -> dict[str, dict]:
    """Every step that calls a Lambda, also inside Parallel and Map states."""
    found = {}
    for name, state in states.items():
        if state.get("Resource", "").startswith("${"):
            found[name] = state
        for branch in state.get("Branches", []):
            found |= lambda_steps(branch["States"])
        if "ItemProcessor" in state:
            found |= lambda_steps(state["ItemProcessor"]["States"])
    return found


def errors_in(rules: list[dict]) -> set[str]:
    return {name for rule in rules for name in rule["ErrorEquals"]}


LAMBDA_STEPS = lambda_steps(ORDER["States"]) | lambda_steps(REPORT["States"])


@pytest.mark.parametrize("name", LAMBDA_STEPS)
def test_a_lambda_that_reached_its_time_limit_is_called_again(name):
    # AWS reports a Lambda's own time limit as Sandbox.Timedout; States.Timeout is the step's limit.
    retried = errors_in(LAMBDA_STEPS[name]["Retry"])
    assert "States.ALL" in retried or {"Sandbox.Timedout", "States.Timeout"} <= retried


# A database or S3 error arrives under its own name, for example InternalServerError.
@pytest.mark.parametrize("name", ["LoadOrder", "ClaimOrder", "CheckCustomer", "CheckProduct",
                                  "ReserveInventory", "ProcessPayment", "ConfirmPayment", "ConfirmOrder"])
def test_a_short_database_error_does_not_cost_the_customer_the_order(name):
    assert any("States.ALL" in rule["ErrorEquals"] and rule["MaxAttempts"] > 0
               for rule in LAMBDA_STEPS[name]["Retry"])


@pytest.mark.parametrize("name, error", [
    ("LoadOrder", "OrderLocationError"), ("LoadOrder", "OrderParseError"),
    ("LoadOrder", "FileReplacedError"), ("ClaimOrder", "OrderIdConflictError"),
    ("ReserveInventory", "OutOfStockError"), ("ReserveInventory", "OrderStateError"),
    ("ProcessPayment", "PaymentDeclinedError"), ("ProcessPayment", "OrderStateError"),
    ("ConfirmPayment", "PaymentNotFoundError"), ("ConfirmPayment", "OrderStateError"),
    ("ConfirmOrder", "ConfirmSimulatedError"), ("ConfirmOrder", "OrderStateError"),
    ("ReleaseInventory", "PaymentNotRefundedError")])
def test_a_final_error_is_not_retried(name, error):
    first = next((rule for rule in LAMBDA_STEPS[name]["Retry"]  # the first matching rule wins
                  if {error, "States.ALL"} & set(rule["ErrorEquals"])), {"MaxAttempts": 0})
    assert first["MaxAttempts"] == 0


UNDO_STEPS = ("RefundPayment", "ReleaseInventory", "RejectOrder", "RecordInvalidOrder")


@pytest.mark.parametrize("name", [n for n, s in ORDER["States"].items() if s["Type"] in ("Task", "Parallel")])
def test_no_error_leaves_an_order_half_done(name):
    state = ORDER["States"][name]
    if name in UNDO_STEPS:  # the last line of defence: try again for a long time, whatever it was
        last = state["Retry"][-1]
        assert (last["ErrorEquals"], last["MaxAttempts"]) == (["States.ALL"], 8)
    else:
        assert "States.ALL" in errors_in(state["Catch"])


def test_the_report_is_stored_as_a_json_object():
    # States.JsonToString here would store the report as one quoted text.
    assert REPORT["States"]["StoreReport"]["Parameters"]["Body.$"] == "$.report"


def test_load_order_knows_which_version_of_the_file_was_uploaded():
    # A file name can be used twice: the etag says which content, the sequencer which upload.
    source = ORDER["States"]["CaptureSource"]["Parameters"]["source"]
    assert source["etag.$"] == "$.detail.object.etag"
    assert source["sequencer.$"] == "$.detail.object.sequencer"


def test_claim_order_gets_the_content_hash():
    # Without it, another order with a used ID would look like a duplicate.
    claim = ORDER["States"]["ClaimOrder"]["Parameters"]
    assert claim["contentHash.$"] == "$.validation.contentHash"


def next_step(name: str, error: str) -> str:
    """Where the workflow goes when this error is not retried any more."""
    return next(rule["Next"] for rule in ORDER["States"][name]["Catch"]
                if {error, "States.ALL"} & set(rule["ErrorEquals"]))


# The routes of docs/step_pipeline.md, section 3.
@pytest.mark.parametrize("name, error, target", [
    ("RunChecks", "Anything", "RejectOrder"),
    ("CalculateTotal", "Anything", "RejectOrder"),
    ("ReserveInventory", "OutOfStockError", "ReleaseInventory"),
    ("ReserveInventory", "Anything", "ReleaseInventory"),
    ("ProcessPayment", "PaymentDeclinedError", "ReleaseInventory"),
    ("ProcessPayment", "PaymentUnavailableError", "ReleaseInventory"),
    ("ProcessPayment", "Anything", "ConfirmPayment"),  # was the customer charged? Look.
    ("ConfirmPayment", "PaymentNotFoundError", "ReleaseInventory"),
    ("ConfirmPayment", "Anything", "RefundPayment"),
    ("ConfirmOrder", "Anything", "RefundPayment"),
    ("ReleaseInventory", "PaymentNotRefundedError", "RefundPayment"),
])
def test_every_failure_enters_the_undo_at_the_right_step(name, error, target):
    assert next_step(name, error) == target


def test_the_undo_goes_down_the_stairs():
    steps = ORDER["States"]
    assert steps["RefundPayment"]["Next"] == "ReleaseInventory"
    assert steps["ReleaseInventory"]["Next"] == "RejectOrder"
    assert steps["RejectOrder"]["Next"] == "SendNotification"


def test_an_undo_error_does_not_hide_the_first_reason():
    assert ORDER["States"]["ReleaseInventory"]["Catch"][0]["ResultPath"] != "$.error"


def test_the_payment_service_is_asked_three_more_times():
    rule = next(r for r in ORDER["States"]["ProcessPayment"]["Retry"] if "PaymentUnavailableError" in r["ErrorEquals"])
    assert rule["MaxAttempts"] == 3


def test_a_sent_notification_is_never_marked_as_failed():
    write = ORDER["States"]["RecordNotificationFailure"]["Parameters"]
    assert "notificationStatus <> :sent" in write["ConditionExpression"]
    assert write["ExpressionAttributeValues"].get(":sent") == {"S": "SENT"}
