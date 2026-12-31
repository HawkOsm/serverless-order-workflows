"""Rules of template.yaml that would only show up after a deployment. No AWS needed."""
import importlib
import json
import re
from pathlib import Path

import pytest

TEXT = (Path(__file__).parents[2] / "template.yaml").read_text()
FUNCTIONS = dict(re.findall(r"^  (\w+)Function:\n    Type: AWS::Serverless::Function\n(.*?)(?=^  \S)", TEXT, re.M | re.S))


def test_all_functions_are_found():
    assert len(FUNCTIONS) == 16


@pytest.mark.parametrize("name", FUNCTIONS)
def test_every_function_names_its_code_folder(name):
    # "aws cloudformation package" ignores a CodeUri under Globals and would upload the wrong folder.
    assert "      CodeUri: src/\n" in FUNCTIONS[name]


@pytest.mark.parametrize("name", FUNCTIONS)
def test_every_handler_exists(name):
    module, function = re.search(r"Handler: (\S+)\.(\w+)", FUNCTIONS[name]).groups()
    assert callable(getattr(importlib.import_module(module), function))


@pytest.mark.parametrize("name", [name for name in FUNCTIONS if name not in ("BuildReport", "RecoverOrders")])
def test_the_order_workflow_may_call_every_order_function(name):
    assert f"{name}Arn: !GetAtt {name}Function.Arn" in TEXT
    assert f"LambdaInvokePolicy: {{ FunctionName: !Ref {name}Function }}" in TEXT


def test_the_alarm_ignores_normal_rejections_only():
    # The ignored name must be the one the workflow really uses. Otherwise the alarm rings for every rejection.
    states = json.loads((Path(__file__).parents[2] / "statemachines/order.asl.json").read_text())["States"]
    assert re.findall(r'\$\.details\.error != "(\w+)"', TEXT) == [states["OrderRejected"]["Error"]]


@pytest.mark.parametrize("log_group", ["OrderWorkflowLogs", "ReportWorkflowLogs"])
def test_both_workflows_feed_the_failure_alarm(log_group):
    filters = re.findall(r"Type: AWS::Logs::MetricFilter\n(.*?)(?=^  \S)", TEXT, re.M | re.S)
    mine = [f for f in filters if f"LogGroupName: !Ref {log_group}\n" in f]
    assert len(mine) == 1
    assert "MetricName: FailedWorkflows\n" in mine[0]
    assert all(end in mine[0] for end in ("ExecutionFailed", "ExecutionTimedOut", "ExecutionAborted"))
    assert "      MetricName: FailedWorkflows\n" in TEXT.split("  FailedWorkflowAlarm:\n")[1]


def test_the_orders_bucket_keeps_every_version():
    # load-order reads the uploaded version. Without versioning the event has no version ID.
    bucket = re.search(r"^  OrdersBucket:\n(.*?)(?=^  \S)", TEXT, re.M | re.S).group(1)
    assert "      VersioningConfiguration:\n        Status: Enabled\n" in bucket


def test_the_test_switch_is_on_by_default():
    # The order files that simulate a failure must work after a normal deployment.
    switch = re.search(r"^  EnableSimulation:\n(.*?)(?=^  \S|^\S)", TEXT, re.M | re.S).group(1)
    assert '    Default: "true"\n' in switch
