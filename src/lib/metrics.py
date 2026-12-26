"""Business metrics in CloudWatch Embedded Metric Format (EMF).

CloudWatch turns a log line in this format into a metric, so no PutMetricData call and no extra
IAM permission is needed. The line is written with print() and not with the logger: the logger
wraps its text in its own JSON object, and CloudWatch would no longer see it as a metric.
"""
import json
import os
import time
from typing import Literal

SERVICE = "OrderProcessing"

type MetricName = Literal["OrdersConfirmed", "OrdersRejected", "Revenue", "DuplicateOrders"]


def put_metric(name: MetricName, value: float, unit: Literal["Count", "None"] = "Count",
               reason: str | None = None) -> None:
    """Write one metric with the dimension Service=OrderProcessing.

    With a reason, the same value is also recorded under Service+Reason (used for OrdersRejected).
    """
    line = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": os.environ.get("METRICS_NAMESPACE", "SE4458/local/Orders"),
                "Dimensions": [["Service"], ["Service", "Reason"]] if reason else [["Service"]],
                "Metrics": [{"Name": name, "Unit": unit}],
            }],
        },
        "Service": SERVICE,
        name: value,
    }
    if reason:
        line["Reason"] = reason
    print(json.dumps(line))
