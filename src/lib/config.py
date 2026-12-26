"""Settings that come from the Lambda environment (template.yaml, Globals)."""
import os

# Failure hooks in order files ("simulate") work only when this is true. False in production.
SIMULATION_ENABLED = os.environ.get("SIMULATION_ENABLED") == "true"


def require_env(name: str) -> str:
    """Read a variable when it is needed, so that unit tests can import modules without it.

    Table names: CUSTOMERS_TABLE, PRODUCTS_TABLE, ORDERS_TABLE, ORDER_ITEMS_TABLE, PAYMENTS_TABLE.
    """
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing environment variable {name}")
    return value
