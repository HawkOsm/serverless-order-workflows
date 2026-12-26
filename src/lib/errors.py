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

    Retried by the workflow. Raise it when error.response["CancellationReasons"] contains one of
    these codes: TransactionConflict, ThrottlingError, ProvisionedThroughputExceeded.
    """


class OrderStateError(Exception):
    """The order row is not in the state this step expects (it belongs to another execution)."""


class PaymentTemporaryError(Exception):
    """process-payment: the payment provider is temporarily unavailable. Retried with backoff."""


class PaymentPermanentError(Exception):
    """process-payment: the payment was declined. Not retried."""


class PaymentMismatchError(Exception):
    """process-payment: a stored payment for this order has a different amount."""


class ConfirmSimulatedError(Exception):
    """confirm-order: simulated failure after a successful payment (test X3)."""


class NotificationError(Exception):
    """send-notification: the notification could not be sent."""
