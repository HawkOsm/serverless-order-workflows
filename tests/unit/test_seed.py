"""db/seed.py must not give sold stock back, nor let an old order run again. No AWS needed."""
import boto3
from boto3.dynamodb.conditions import Attr
from botocore.stub import ANY, Stubber

import seed


def test_a_reset_empties_orders_last():
    # Orders is the duplicate guard. Without it, an order could run again on its old payment.
    assert list(seed.RESET_TABLES)[-1] == "Orders"


def test_seeding_again_keeps_every_existing_row():
    dynamodb = boto3.resource("dynamodb", region_name="eu-central-1",
                              aws_access_key_id="test", aws_secret_access_key="test")
    data = seed.read_seed_file()
    with Stubber(dynamodb.meta.client) as client:  # sends nothing; any other call is an error
        for name, key in (("Customers", "customerId"), ("Products", "productId")):
            for _ in data[name.lower()]:
                client.add_client_error(
                    "put_item", "ConditionalCheckFailedException",  # the row exists already
                    expected_params={"TableName": f"se4458-demo-{name}", "Item": ANY,
                                     "ConditionExpression": Attr(key).not_exists()})
        seed.seed(dynamodb, "demo", reset=False)
        client.assert_no_pending_responses()
