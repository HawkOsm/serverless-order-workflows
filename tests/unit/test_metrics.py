"""CloudWatch only turns a log line into a metric when the format is exactly right."""
import json

from lib.metrics import put_metric


def printed(capsys) -> dict:
    return json.loads(capsys.readouterr().out)


def test_a_plain_metric(capsys, monkeypatch):
    monkeypatch.setenv("METRICS_NAMESPACE", "SE4458/test/Orders")
    put_metric("Revenue", 185.0, "None")
    line = printed(capsys)
    assert line["Revenue"] == 185.0
    assert line["Service"] == "OrderProcessing"
    assert "Reason" not in line
    [metrics] = line["_aws"]["CloudWatchMetrics"]
    assert metrics == {
        "Namespace": "SE4458/test/Orders",
        "Dimensions": [["Service"]],
        "Metrics": [{"Name": "Revenue", "Unit": "None"}],
    }
    assert isinstance(line["_aws"]["Timestamp"], int)


def test_a_reason_adds_a_second_dimension(capsys):
    put_metric("OrdersRejected", 1, reason="INVALID_ORDER")
    line = printed(capsys)
    assert line["Reason"] == "INVALID_ORDER"
    assert line["_aws"]["CloudWatchMetrics"][0]["Dimensions"] == [["Service"], ["Service", "Reason"]]
