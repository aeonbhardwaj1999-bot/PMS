from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.errors import bad_request, conflict
from app.db.base import utcnow
from app.models import Invoice, InvoiceItem, Order, OrderItem, Payment, User
from app.models.enums import (
    InvoiceStatus,
    InvoiceType,
    NotificationCategory,
    OrderStatus,
    PaymentMethod,
)
from app.services import messages
from app.services.common import make_number, money
from app.services.notifications import notify_hospital
from app.services.orders import try_complete_order

INVOICEABLE_STATUSES = (
    OrderStatus.ACCEPTED,
    OrderStatus.PROCESSING,
    OrderStatus.DISPATCHED,
    OrderStatus.DELIVERED,
)

NUMBER_PREFIX = {InvoiceType.PROFORMA: "PI", InvoiceType.TAX: "INV"}


def _build_invoice_item(order_item: OrderItem) -> InvoiceItem:
    taxable_value = money(order_item.unit_price * order_item.quantity)
    tax_amount = money(order_item.unit_price * order_item.gst_rate / Decimal(100))
    return InvoiceItem(
        product_id=order_item.product_id,
        description=order_item.product.name,
        hsn_code=order_item.product.hsn_code,
        quantity=order_item.quantity,
        unit_price=order_item.unit_price,
        gst_rate=order_item.gst_rate,
        taxable_value=taxable_value,
        tax_amount=tax_amount,
        total=taxable_value + tax_amount,
    )


def create_invoice(
    db: Session,
    order: Order,
    user: User,
    invoice_type: InvoiceType,
    payment_terms_days: int | None = None,
    issue_date: date | None = None,
    notes: str | None = None,
) -> Invoice:
    if order.status not in INVOICEABLE_STATUSES:
        raise conflict(f"Invoices can only be raised for accepted orders (order is {order.status})")
    if any(i.type == invoice_type and i.status != InvoiceStatus.CANCELLED for i in order.invoices):
        raise conflict(f"An active {invoice_type.lower()} invoice already exists for this order")

    hospital = order.hospital
    terms = payment_terms_days if payment_terms_days is not None else hospital.default_payment_terms_days
    issued_on = issue_date or utcnow().date()

    invoice = Invoice(
        order=order,
        hospital_id=hospital.id,
        type=invoice_type,
        status=InvoiceStatus.UNPAID,
        issue_date=issued_on,
        payment_terms_days=terms,
        due_date=issued_on + timedelta(days=terms),
        amount_paid=Decimal("0"),
        notes=notes,

        created_by_id=user.id,
    )
    for order_item in order.items:
        invoice.items.append(_build_invoice_item(order_item))
    invoice.subtotal = sum((i.taxable_value for i in invoice.items), Decimal("0"))
    invoice.tax_total = sum((i.tax_amount for i in invoice.items), Decimal("0"))
    invoice.grand_total = invoice.subtotal + invoice.tax_total

    db.add(invoice)
    db.flush()
    invoice.invoice_number = make_number(NUMBER_PREFIX[invoice_type], invoice.id, issued_on)
    notify_hospital(
        db, hospital, messages.invoice_issued(invoice), NotificationCategory.INVOICE_ISSUED,
        "invoice", invoice.id,
    )
    return invoice


def cancel_invoice(invoice: Invoice) -> Invoice:
    if invoice.status == InvoiceStatus.CANCELLED:
        raise conflict("Invoice is already cancelled")
    if invoice.amount_paid > 0:
        raise conflict("Invoices with recorded payments cannot be cancelled")
    invoice.status = InvoiceStatus.CANCELLED
    return invoice


def record_payment(
    db: Session,
    invoice: Invoice,
    user: User,
    amount: Decimal,
    method: PaymentMethod,
    payment_date: date | None = None,
    reference_number: str | None = None,
    notes: str | None = None,
) -> Payment:
    if invoice.status == InvoiceStatus.CANCELLED:
        raise conflict("Cannot record a payment against a cancelled invoice")
    if invoice.status == InvoiceStatus.PAID:
        raise conflict("Invoice is already fully paid")
    amount = money(amount)
    if amount > invoice.balance_due:
        raise bad_request(f"Amount exceeds the balance due ({invoice.balance_due})")

    payment = Payment(
        invoice=invoice,
        amount=amount,
        payment_date=payment_date or utcnow().date(),
        method=method,
        reference_number=reference_number,
        notes=notes,
        recorded_by_id=user.id,
    )
    db.add(payment)
    invoice.amount_paid = money(invoice.amount_paid + amount)
    if invoice.balance_due <=0:
        invoice.status = InvoiceStatus.PAID
    else:
        invoice.status = InvoiceStatus.PARTIALLY_PAID
    db.flush()

    notify_hospital(
        db, invoice.hospital, messages.payment_received(invoice, payment),
        NotificationCategory.PAYMENT_RECEIVED, "payment", payment.id,
    )
    if invoice.status == InvoiceStatus.PAID and invoice.type == InvoiceType.TAX:
        try_complete_order(db, invoice.order, user)
    return payment
