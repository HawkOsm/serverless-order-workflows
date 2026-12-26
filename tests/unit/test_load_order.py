"""load-order: which files it reads, which it refuses, and with which error. No AWS needed.

The Stubber plays the part of S3: it checks the request and gives the answer we prepared. A request
that we did not prepare is an error, so "refused before reading" is tested too.
"""
import io
import json
import logging

import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber

from handlers import load_order
from lib.errors import FileReplacedError, OrderLocationError, OrderParseError

MAX_BYTES = 102400
ORDER = {"orderId": "ORD-1", "customerId": "C-1", "items": [{"productId": "P-1", "quantity": 2}]}


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setenv("ORDERS_BUCKET", "orders")
    monkeypatch.setenv("ORDERS_PREFIX", "incoming/")
    monkeypatch.setenv("MAX_ORDER_BYTES", str(MAX_BYTES))


@pytest.fixture
def s3():
    with Stubber(load_order.s3) as stub:
        yield stub
        stub.assert_no_pending_responses()


def event(bucket="orders", key="incoming/a.json"):
    source = {"bucket": bucket, "key": key, "size": 1, "etag": "abc", "sequencer": "1"}
    return {"source": source, "executionId": "run-1"}


def expect_read(s3, content: bytes, key="incoming/a.json"):
    s3.add_response("get_object", {"Body": io.BytesIO(content), "ContentLength": len(content)},
                    {"Bucket": "orders", "Key": key, "IfMatch": '"abc"'})


def test_returns_the_order_from_the_file(s3):
    expect_read(s3, json.dumps(ORDER).encode())
    assert load_order.handler(event(), None) == ORDER


def test_uses_the_file_name_exactly_as_it_arrives(s3):
    expect_read(s3, json.dumps(ORDER).encode(), key="incoming/a+b%20c.json")
    assert load_order.handler(event(key="incoming/a+b%20c.json"), None) == ORDER


@pytest.mark.parametrize("place", [
    {"bucket": "other-bucket"},
    {"key": "reports/a.json"},
    {"key": "incoming/a.txt"},
])
def test_refuses_another_place_without_reading_it(s3, place):
    with pytest.raises(OrderLocationError):
        load_order.handler(event(**place), None)


def test_a_replaced_file_is_not_read(s3):
    s3.add_client_error("get_object", "PreconditionFailed", http_status_code=412)
    with pytest.raises(FileReplacedError):
        load_order.handler(event(), None)


def test_other_s3_errors_stay_as_they_are_so_that_the_workflow_retries(s3):
    s3.add_client_error("get_object", "SlowDown", http_status_code=503)
    with pytest.raises(ClientError):
        load_order.handler(event(), None)


def test_a_too_big_file_is_refused_before_its_content_is_read(s3):
    body = io.BytesIO(b" " * (MAX_BYTES + 1))
    s3.add_response("get_object", {"Body": body, "ContentLength": MAX_BYTES + 1})
    with pytest.raises(OrderLocationError):
        load_order.handler(event(), None)
    assert body.tell() == 0


def test_a_file_of_exactly_the_limit_is_accepted(s3):
    text = json.dumps(ORDER).encode()
    expect_read(s3, text + b" " * (MAX_BYTES - len(text)))
    assert load_order.handler(event(), None) == ORDER


def test_a_small_file_that_grows_after_parsing_is_refused(s3):
    content = b'{"n": [' + b",".join([b"1e15"] * 10_000) + b"]}"  # 1e15 -> 1000000000000000.0
    assert len(content) < MAX_BYTES
    expect_read(s3, content)
    with pytest.raises(OrderLocationError):
        load_order.handler(event(), None)


@pytest.mark.parametrize("content", [
    b"not json",
    b"",
    b"\xff\xfe\xfa",                    # not text
    b"[1, 2]",                          # JSON, but not an object
    b'{"orderId": "A", "orderId": "B"}',
    b'{"items": [{"quantity": 1, "quantity": 9}]}',
    b'{"n": NaN}',
    b'{"n": 1e400}',                    # Python reads this as infinity
    b'{"name": "\\ud800"}',             # half of a character
])
def test_bad_content_is_a_parse_error(s3, content):
    expect_read(s3, content)
    with pytest.raises(OrderParseError):
        load_order.handler(event(), None)


def test_logs_both_ids_for_the_log_search(s3, caplog):
    caplog.set_level(logging.INFO)
    expect_read(s3, json.dumps(ORDER).encode())
    load_order.handler(event(), None)
    assert [r.executionId for r in caplog.records if getattr(r, "orderId", None) == "ORD-1"] == ["run-1"]
