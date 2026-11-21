from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.models.enums import InvoiceStatus, InvoiceType, PaymentMethod
from app.schemas.common import Money, ORMModel
from app.schemas.hospital import HospitalOut
from app.schemas.user import HospitalRef


class InvoiceCreate(BaseModel):
    order_id: int
    type: InvoiceType
    payment_terms_days: int | None = Field(
        default=None, ge=0, le=180, description="Defaults to the hospital's payment terms"
    )
    issue_date: date | None = None
    notes: str | None = None


class InvoiceItemOut(ORMModel):
    id: int
    product_id: int | None
    description: str
    hsn_code: str | None
    quantity: int
    unit_price: Money
    gst_rate: Money
    taxable_value: Money
    tax_amount: Money
    total: Money


class PaymentOut(ORMModel):
    id: int
    invoice_id: int
    amount: Money
    payment_date: date
    method: PaymentMethod
    reference_number: str | None
    notes: str | None
    created_at: datetime


class InvoiceOrderRef(ORMModel):
    id: int
    order_number: str | None


class InvoiceListItem(ORMModel):
    id: int
    invoice_number: str | None
    type: InvoiceType
    status: InvoiceStatus
    order: InvoiceOrderRef
    hospital: HospitalRef
    issue_date: date
    payment_terms_days: int
    due_date: date
    grand_total: Money
    amount_paid: Money
    balance_due: Money
    is_overdue: bool


class InvoiceDetail(InvoiceListItem):
    hospital: HospitalOut
    subtotal: Money
    tax_total: Money
    notes: str | None
    last_reminder_at: datetime | None
    items: list[InvoiceItemOut]
    payments: list[PaymentOut]
    created_at: datetime


class PaymentCreate(BaseModel):
    invoice_id: int
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    payment_date: date | None = None
    method: PaymentMethod
    reference_number: str | None = Field(default=None, max_length=100)
    notes: str | None = None


class PaymentInvoiceRef(ORMModel):
    id: int
    invoice_number: str | None
    hospital: HospitalRef


class PaymentListItem(PaymentOut):
    invoice: PaymentInvoiceRef


class ReminderRunResult(BaseModel):
    """Response contract for POST /payments/reminders/run (feature F2)."""

    checked: int
    reminders_queued: int
    marked_overdue: int
