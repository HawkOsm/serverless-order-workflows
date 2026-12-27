"""Settings that come from the Lambda environment (template.yaml, Globals)."""
import os
from typing import Any

# Failure hooks in order files ("simulate") work only when this is true. It is on by default (template.yaml).
SIMULATION_ENABLED = os.environ.get("SIMULATION_ENABLED") == "true"


def simulate_options(order: dict[str, Any]) -> dict[str, Any]:
    """The test switch of this order. Empty when the switch is off."""
    return order.get("simulate", {}) if SIMULATION_ENABLED else {}


def require_env(name: str) -> str:
    """Read a variable when it is needed, so that unit tests can import modules without it.

    Table names: CUSTOMERS_TABLE, PRODUCTS_TABLE, ORDERS_TABLE, ORDER_ITEMS_TABLE, PAYMENTS_TABLE.
    """
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing environment variable {name}")
    return value
