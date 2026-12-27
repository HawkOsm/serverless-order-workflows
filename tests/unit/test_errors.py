"""The workflow picks its Retry and Catch rules by error name, so the names must match exactly."""
import inspect
import json
from pathlib import Path

import pytest

from lib import errors

WORKFLOW = Path(__file__).parents[2] / "statemachines" / "order.asl.json"
ERROR_CLASSES = dict(inspect.getmembers(errors, inspect.isclass))


def error_names_in_workflow() -> list[str]:
    """Every error name used in a Retry or Catch rule, without the ones AWS defines."""
    names: set[str] = set()

    def collect(node: dict) -> dict:
        names.update(node.get("ErrorEquals", []))
        return node

    json.loads(WORKFLOW.read_text(), object_hook=collect)
    return sorted(name for name in names if not name.startswith(("States.", "Lambda.", "Sandbox.")))


def test_the_workflow_uses_our_errors():
    assert "PaymentUnavailableError" in error_names_in_workflow()


@pytest.mark.parametrize("name", error_names_in_workflow())
def test_every_workflow_error_has_a_class(name):
    assert name in ERROR_CLASSES


@pytest.mark.parametrize("name", sorted(ERROR_CLASSES))
def test_the_reported_name_is_the_class_name(name):
    error = ERROR_CLASSES[name]("test")
    assert isinstance(error, Exception)
    assert type(error).__name__ == name  # this is what Lambda sends to Step Functions
