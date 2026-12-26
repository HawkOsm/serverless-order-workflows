"""Read the uploaded order file from S3 and parse it.

Input:  {source: {bucket, key, size, etag, sequencer}, executionId}
Output: the parsed order object (stored at $.order). Not checked yet: validate-order does that.
Rules:  BEFORE get_object, refuse (raise OrderLocationError) when
          - bucket != ORDERS_BUCKET, or
          - key does not start with ORDERS_PREFIX or does not end with ".json".
        This stops a manually started execution from reading another location ("gateway bypass").
        Read only the file that was uploaded: get_object(..., IfMatch=f'"{etag}"') (the event has
        the etag without quotes). When another file has taken its name in the meantime, S3 answers
        412 (ClientError, code "PreconditionFailed"): raise FileReplacedError. Without IfMatch both
        executions would read the new file, and the first order would be lost without a trace.
        AFTER get_object and before reading Body, refuse a file whose ContentLength is above
        MAX_ORDER_BYTES (100 KB). source.size is only information: a manual start can write any
        number there.
        Use the key exactly as it arrives. EventBridge delivers it plain (only direct S3
        notifications are URL-encoded); decoding would break file names with + or %.
Errors: OrderLocationError, FileReplacedError, OrderParseError (not valid JSON, not a JSON object,
        or a field name twice in one object).
        All are caught by the workflow and stored as UNREADABLE_FILE.
        json.loads keeps only the last value when a name comes twice: a second "items" list would
        silently replace the first one. So give it an object_pairs_hook that raises
        OrderParseError when a name is repeated.
        json.loads is more tolerant than JSON: it accepts NaN, 1e400 and broken characters (half
        of a surrogate pair), and Step Functions cannot carry those. So after parsing, try
            text = json.dumps(order, allow_nan=False, ensure_ascii=False).encode()
        and turn every ValueError of the two calls into OrderParseError.
        Then refuse the order (OrderLocationError, too big) if len(text) > MAX_ORDER_BYTES. Python
        writes 1e15 back as 1000000000000000.0, so a small file can grow. Above 256 KB Step
        Functions stops with States.DataLimitExceeded, which no Catch can handle: a paid order
        would stay half done.
Log:    one more line after parsing, with orderId and executionId, so that the log search
        (README section 7) finds this step too.
Read only: this function has no write permission anywhere.
"""
import json
from typing import Any

import boto3
from botocore.exceptions import ClientError

from lib.config import require_env
from lib.errors import FileReplacedError, OrderLocationError, OrderParseError
from lib.log import logger

s3 = boto3.client("s3")  # made once, used by every call of this Lambda


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    logger.info("load-order", extra={"event": event})
    source = event["source"]
    max_bytes = int(require_env("MAX_ORDER_BYTES"))

    check_location(source["bucket"], source["key"])
    content = read_file(source, max_bytes)
    order = parse_order(content, max_bytes)

    logger.info("order file read",
                extra={"orderId": order.get("orderId"), "executionId": event["executionId"]})
    return order


def check_location(bucket: str, key: str) -> None:
    """Only .json files under incoming/ in our own bucket."""
    if bucket != require_env("ORDERS_BUCKET"):
        raise OrderLocationError(f"wrong bucket: {bucket}")
    if not key.startswith(require_env("ORDERS_PREFIX")) or not key.endswith(".json"):
        raise OrderLocationError(f"not an order file: {key}")


def read_file(source: dict[str, Any], max_bytes: int) -> bytes:
    """Read the file, but only if it is still the one that was uploaded (same etag)."""
    try:
        response = s3.get_object(Bucket=source["bucket"], Key=source["key"],
                                 IfMatch=f'"{source["etag"]}"')
    except ClientError as error:
        if error.response["Error"]["Code"] == "PreconditionFailed":
            raise FileReplacedError(f"replaced after the upload: {source['key']}") from error
        raise  # any other S3 error: the workflow tries again

    size = response["ContentLength"]
    if size > max_bytes:
        raise OrderLocationError(f"file too big: {size} bytes")
    return response["Body"].read()


def parse_order(content: bytes, max_bytes: int) -> dict[str, Any]:
    """Turn the text into an object that Step Functions can carry."""
    try:
        order = json.loads(content, object_pairs_hook=refuse_repeated_names)
        # Write it back once: this fails for values that Python accepts but JSON does not have.
        text = json.dumps(order, allow_nan=False, ensure_ascii=False).encode()
    except ValueError as error:
        raise OrderParseError(f"not valid JSON: {error}") from error

    if not isinstance(order, dict):
        raise OrderParseError("the file must contain one JSON object")
    if len(text) > max_bytes:
        raise OrderLocationError(f"order too big after parsing: {len(text)} bytes")
    return order


def refuse_repeated_names(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """json.loads calls this for every object in the file, with its names and values."""
    result = dict(pairs)
    if len(result) < len(pairs):  # a dict keeps each name once
        raise OrderParseError("a field name is repeated")
    return result
