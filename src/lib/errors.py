"""Errors that the workflow reacts to.

Step Functions picks a Retry or Catch rule by the error name that Lambda reports, and for Python
that is the name of the exception class. The class names must therefore match
statemachines/order.asl.json exactly; tests/unit/test_errors.py checks this.
"""


class OrderLocationError(Exception):
    """load-order: not in the orders bucket under incoming/, not .json, or too big."""


class OrderParseError(Exception):
    """load-order: not valid JSON, not a JSON object, or a field name twice in one object."""


class FileReplacedError(Exception):
    """load-order: another file was uploaded under the same name before this one was read."""


class OrderIdConflictError(Exception):
    """claim-order: the order ID belongs to an order with other content. Not retried."""


class OutOfStockError(Exception):
    """reserve-inventory: a product has less stock than ordered. Not retried."""


class TransientConflictError(Exception):
    """A DynamoDB transaction met another write on the same item, or was throttled.

    Raised by lib/db.py and retried by the workflow.
    """


class OrderStateError(Exception):
    """The order or its payment is not in the state this step expects. Not retried."""


class PaymentDeclinedError(Exception):
    """process-payment: the card was refused. Not charged, not retried."""


class PaymentUnavailableError(Exception):
    """process-payment: the payment service says it is busy. Not charged, retried 3 times."""


class PaymentNotFoundError(Exception):
    """confirm-payment: there is no payment for this order. Not charged, nothing to refund."""


class PaymentNotRefundedError(Exception):
    """release-inventory: a payment is still there. The workflow refunds it first."""


class ConfirmSimulatedError(Exception):
    """confirm-order: simulated failure after a successful payment (test X3)."""


class NotificationError(Exception):
    """send-notification: the notification could not be sent."""
