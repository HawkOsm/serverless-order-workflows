"""The DynamoDB calls that several functions share.

The resource interface is used, not the plain client: it accepts and returns normal Python values.
Numbers come back as Decimal, so turn them into int right after reading (see money.py).
"""
from typing import Any

import boto3
from botocore.exceptions import ClientError

from lib.config import require_env
from lib.errors import TransientConflictError

dynamodb = boto3.resource("dynamodb")  # made once, used by every call of this Lambda
client = dynamodb.meta.client

CONDITION_FAILED = "ConditionalCheckFailed"
TRANSIENT_CODES = {"TransactionConflict", "ThrottlingError", "ProvisionedThroughputExceeded"}


def table(variable: str) -> Any:
    """The table whose name is in this environment variable, for example ORDERS_TABLE."""
    return dynamodb.Table(require_env(variable))


def read(variable: str, **key: str) -> dict[str, Any] | None:
    """One item, or None. Strongly consistent: it sees every write that was finished before."""
    return table(variable).get_item(Key=key, ConsistentRead=True).get("Item")


def is_condition_failure(error: ClientError) -> bool:
    """For a single write: it was refused by its own condition."""
    return error.response["Error"]["Code"] == "ConditionalCheckFailedException"


def transact(writes: list[dict[str, Any]]) -> list[str]:
    """Do all writes or none. Returns [] on success.

    When a condition fails, nothing is written, and the answer has one code per write, in the same
    order: CONDITION_FAILED for the ones that were refused, "None" for the others.
    A short conflict with another transaction raises TransientConflictError: the workflow retries.
    """
    try:
        client.transact_write_items(TransactItems=writes)
        return []
    except client.exceptions.TransactionCanceledException as error:
        codes = [reason.get("Code", "None") for reason in error.response["CancellationReasons"]]
        if CONDITION_FAILED in codes:
            return codes
        if TRANSIENT_CODES & set(codes):
            raise TransientConflictError(f"try again: {codes}") from error
        raise
