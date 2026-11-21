from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.db.base import utcnow

PAISA = Decimal("0.01")


def money(value: Decimal | int | float | str) -> Decimal:
    return Decimal(value).quantize(PAISA, rounding=ROUND_HALF_UP)


def line_amounts(
    unit_price: Decimal, quantity: int, gst_rate: Decimal
) -> tuple[Decimal, Decimal, Decimal]:
    """Return (taxable value, GST amount, total) for one order line."""
    subtotal = money(unit_price * quantity)
    tax = money(subtotal * gst_rate / Decimal(100))
    return subtotal, tax, subtotal + tax


def make_number(prefix: str, record_id: int, on: date | None = None) -> str:
    year = (on or utcnow().date()).year
    return f"{prefix}-{year}-{record_id:05d}"


def inr(amount: Decimal) -> str:
    return f"INR {amount:,.2f}"
