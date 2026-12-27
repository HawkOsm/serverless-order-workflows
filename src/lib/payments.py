"""Reading the payment of an order: used by process-payment and confirm-payment."""
from lib import db
from lib.models import Payment


def find_payment(order_id: str, execution_id: str) -> Payment | None:
    """The payment made by this workflow, or None.

    A refunded payment, or one that another workflow made, does not pay for this order.
    """
    row = db.read("PAYMENTS_TABLE", orderId=order_id)
    if not row or row["status"] != "CAPTURED" or row["executionId"] != execution_id:
        return None
    return {"paymentId": row["paymentId"], "status": "CAPTURED", "amount": int(row["amount"])}
