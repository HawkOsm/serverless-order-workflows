"""Read the uploaded order file from S3 and parse it.

Input:  {source: {bucket, key, size, versionId, sequencer}, executionId}
Output: the parsed order object (stored at $.order). validate-order checks its contents next.
Errors: OrderLocationError (wrong place or too big), OrderParseError (not usable JSON).
        The workflow catches both and stores the order as UNREADABLE_FILE.

Why it works this way:
- Only .json files under ORDERS_PREFIX in our own bucket are read, so an execution started by
  hand can't read another location.
- It reads exactly the version that was uploaded. Otherwise two files with the same name could
  both read the second file, and the first order would be lost without a trace.
- The size limit uses S3's ContentLength, because source.size can be any number in an execution
  started by hand.
- The key is used as it arrives: EventBridge doesn't URL-encode it, so decoding would break names
  with + or %.
- A repeated field name is refused: json.loads would keep only the last value, so a second
  "items" list would silently replace the first.
- The order is written back to JSON once, because Python accepts values that Step Functions can't
  carry (NaN, 1e400, half of a surrogate pair).
- The size is checked again after that, since numbers can grow (1e15 becomes 1000000000000000.0).
  Above 256 KB, Step Functions stops with an error no Catch can handle, leaving a paid order
  half done.

This function has no write permission anywhere.
"""
import json
from typing import Any

import boto3

from lib.config import require_env
from lib.errors import OrderLocationError, OrderParseError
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
    """Read the version that was uploaded, also when a newer file has the same name."""
    response = s3.get_object(Bucket=source["bucket"], Key=source["key"], VersionId=source["versionId"])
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
