"""Money is always a whole number of cents (2500 = 25.00 USD): in DynamoDB, between workflow
states and in the code. Floats are never used for money (0.1 + 0.2 != 0.3), and whole numbers are
exact. Amounts are only turned into "25.00" text for people to read.

DynamoDB returns every number as Decimal. Convert with int() right after reading, so that the rest
of the code only sees whole numbers (json.dumps, for example, refuses a Decimal).
"""

type Cents = int


def format_cents(cents: Cents) -> str:
    """18500 -> "185.00" """
    # type() and not isinstance(): in Python, True and False also count as int.
    if type(cents) is not int or cents < 0:
        raise ValueError(f"Not an amount in cents: {cents!r}")
    return f"{cents // 100}.{cents % 100:02d}"


def percent_of(cents: Cents, percent: int) -> Cents:
    """Percent of an amount, rounded half up to a whole cent: percent_of(50001, 10) = 5000"""
    return (cents * percent + 50) // 100
