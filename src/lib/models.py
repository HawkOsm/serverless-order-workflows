"""Shapes that travel between workflow states. Money is always in cents (see money.py).

These are type hints: they describe the data and help the editor. Python does not check them while
the code runs; checking an order file is the job of validate-order.
"""
from typing import Any, Literal, NotRequired, TypedDict

from lib.money import Cents


class S3Source(TypedDict):
    bucket: str
    key: str
    size: int
    versionId: str  # which content: S3 keeps every version of a file
    sequencer: str  # which upload it was: the same when one event arrives twice


class OrderItemInput(TypedDict):
    productId: str
    quantity: int


class SimulateOptions(TypedDict, total=False):
    """Test hooks. Ignored unless SIMULATION_ENABLED is true (see config.py)."""
    payment: Literal["TEMPORARY_FAILURE", "TEMPORARY_FAILURE_ALWAYS", "PERMANENT_FAILURE"]
    confirm: Literal["FAILURE"]
    notification: Literal["FAILURE"]
    reserveDelaySeconds: int


class Order(TypedDict):
    """An order after validate-order has accepted it."""
    orderId: str
    customerId: str
    items: list[OrderItemInput]
    paymentMethod: Literal["CREDIT_CARD", "DEBIT_CARD", "PAYPAL"]
    deliveryType: Literal["STANDARD", "EXPRESS"]
    simulate: NotRequired[SimulateOptions]


class ValidationResult(TypedDict):
    valid: bool
    reasons: list[str]
    contentHash: str | None  # None for an invalid order


class ClaimResult(TypedDict):
    claimed: bool
    existingStatus: str | None


class CustomerCheck(TypedDict):
    customerId: str
    eligible: bool
    status: Literal["ACTIVE", "BLOCKED", "NOT_FOUND"]


class ProductCheck(TypedDict):
    productId: str
    name: str | None
    quantity: int
    unitPrice: Cents | None  # price snapshot, read once per order; None when there is no such product
    availableQuantity: int
    available: bool


class PricedItem(TypedDict):
    productId: str
    name: str
    quantity: int
    unitPrice: Cents
    lineTotal: Cents


class Pricing(TypedDict):
    items: list[PricedItem]
    subtotal: Cents
    discount: Cents
    deliveryCharge: Cents
    total: Cents
    currency: Literal["USD"]


class Payment(TypedDict):
    paymentId: str
    status: Literal["CAPTURED"]
    amount: Cents


type RejectionReason = Literal[
    "UNREADABLE_FILE",
    "INVALID_ORDER",
    "ORDER_ID_CONFLICT",
    "CUSTOMER_NOT_ELIGIBLE",
    "INSUFFICIENT_STOCK",
    "PAYMENT_DECLINED",
    "PAYMENT_UNAVAILABLE",
    "PAYMENT_NOT_FOUND",
    "PROCESSING_ERROR",
]


class Outcome(TypedDict):
    """Final result of an order, stored at $.outcome."""
    status: Literal["CONFIRMED", "REJECTED"]
    reason: RejectionReason | None
    detail: NotRequired[Any]
    total: Cents
    processedAt: str


class Report(TypedDict):
    periodStart: str
    periodEnd: str
    generatedAt: str
    totalOrders: int
    successfulOrders: int
    rejectedOrders: int
    technicalFailures: int  # part of rejectedOrders: our fault, not the customer's
    totalRevenue: Cents
    totalRevenueText: str
    currency: Literal["USD"]
    rejectedByReason: dict[str, int]
    s3Key: str
    recheck: NotRequired[dict[str, str]]  # the earlier period to build again
