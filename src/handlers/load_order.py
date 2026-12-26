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
from typing import Any

from lib.log import logger


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    logger.info("load-order", extra={"event": event})
    raise NotImplementedError("load-order: see the contract above")
