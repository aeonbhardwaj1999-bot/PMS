import asyncio
from datetime import date, timedelta, timezone, tzinfo
from importlib.metadata import pass_none
from decimal  import Decimal
from fastapi import APIRouter, status
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload
from datetime import datetime, timedelta, timezone

from sqlalchemy.sql.coercions import expect
from sqlalchemy.testing import exclude

from app.Mail import send_overdue_reminder_email
from sqlalchemy.orm import selectinload
from app.Mail import send_overdue_reminder_email

from app.api.deps import (
    CurrentUser,
    DbSession,
    ManagerUser,
    PageParams,
    ensure_hospital_access,
    is_hospital_user,
)
from app.api.pagination import paginate
from app.api.routes.hospitals import update_hospital
from app.core.errors import NotImplementedFeature, not_found
from app.db.base import utcnow
from app.db.session import SessionLocal
from app.models import Hospital, Invoice, Order, Payment
from app.models.enums import InvoiceStatus, InvoiceType
from app.schemas.billing import (
    InvoiceCreate,
    InvoiceDetail,
    InvoiceListItem,
    PaymentCreate,
    PaymentListItem,
    PaymentOut,
    ReminderRunResult,
)
from app.schemas.common import Page
from app.services import invoicing

invoices_router = APIRouter(prefix="/invoices", tags=["invoices"])
payments_router = APIRouter(prefix="/payments", tags=["payments"])


def _load_invoice(db, invoice_id: int) -> Invoice:
    invoice = db.scalar(
        select(Invoice)
        .where(Invoice.id == invoice_id)
        .options(
            selectinload(Invoice.items),
            selectinload(Invoice.payments),
            selectinload(Invoice.hospital),
            selectinload(Invoice.order),
        )
        .execution_options(populate_existing=True)
    )
    if invoice is None:
        raise not_found("Invoice")
    return invoice


@invoices_router.get("", response_model=Page[InvoiceListItem])
def list_invoices(
    db: DbSession,
    user: CurrentUser,
    paging: PageParams,
    status: InvoiceStatus | None = None,
    type: InvoiceType | None = None,
    hospital_id: int | None = None,
    order_id: int | None = None,
    overdue: bool = False,
    search: str | None = None,
):
    stmt = (
        select(Invoice)
        .options(selectinload(Invoice.hospital), selectinload(Invoice.order))
        .order_by(Invoice.issue_date.desc(), Invoice.id.desc())
    )
    if is_hospital_user(user):
        stmt = stmt.where(Invoice.hospital_id == user.hospital_id)
    elif hospital_id:
        stmt = stmt.where(Invoice.hospital_id == hospital_id)
    if status:
        stmt = stmt.where(Invoice.status == status)
    if type:
        stmt = stmt.where(Invoice.type == type)
    if order_id:
        stmt = stmt.where(Invoice.order_id == order_id)
    if overdue:
        stmt = stmt.where(
            Invoice.due_date < date.today(),
            Invoice.status.not_in((InvoiceStatus.PAID, InvoiceStatus.CANCELLED)),
        )
    if search:
        term = f"%{search.strip()}%"
        stmt = (
            stmt.join(Invoice.hospital)
            .join(Invoice.order)
            .where(
                or_(
                    Invoice.invoice_number.ilike(term),
                    Hospital.name.ilike(term),
                    Order.order_number.ilike(term),
                )
            )
        )
    return paginate(db, stmt, paging.page, paging.page_size)


@invoices_router.post("", response_model=InvoiceDetail, status_code=status.HTTP_201_CREATED)
def create_invoice(payload: InvoiceCreate, db: DbSession, user: ManagerUser):
    order = db.get(Order, payload.order_id)
    if order is None:
        raise not_found("Order")
    invoice = invoicing.create_invoice(
        db, order, user, payload.type, payload.payment_terms_days, payload.issue_date, payload.notes
    )
    db.commit()
    return _load_invoice(db, invoice.id)


@invoices_router.get("/{invoice_id}", response_model=InvoiceDetail)
def get_invoice(invoice_id: int, db: DbSession, user: CurrentUser):
    invoice = _load_invoice(db, invoice_id)
    ensure_hospital_access(user, invoice.hospital_id, "Invoice")
    return invoice


@invoices_router.post("/{invoice_id}/cancel", response_model=InvoiceDetail)
def cancel_invoice(invoice_id: int, db: DbSession, _: ManagerUser):
    invoice = _load_invoice(db, invoice_id)
    invoicing.cancel_invoice(invoice)
    db.commit()
    return _load_invoice(db, invoice_id)


@payments_router.get("", response_model=Page[PaymentListItem])
def list_payments(
    db: DbSession,
    user: CurrentUser,
    paging: PageParams,
    invoice_id: int | None = None,
    hospital_id: int | None = None,
):
    stmt = (
        select(Payment)
        .join(Payment.invoice)
        .options(selectinload(Payment.invoice).selectinload(Invoice.hospital))
        .order_by(Payment.payment_date.desc(), Payment.id.desc())
    )
    if is_hospital_user(user):
        stmt = stmt.where(Invoice.hospital_id == user.hospital_id)
    elif hospital_id:
        stmt = stmt.where(Invoice.hospital_id == hospital_id)
    if invoice_id:
        stmt = stmt.where(Payment.invoice_id == invoice_id)
    return paginate(db, stmt, paging.page, paging.page_size)


@payments_router.post("", response_model=PaymentOut, status_code=status.HTTP_201_CREATED)
def record_payment(payload: PaymentCreate, db: DbSession, user: ManagerUser):
    invoice = _load_invoice(db, payload.invoice_id)
    payment = invoicing.record_payment(
        db,
        invoice,
        user,
        amount=payload.amount,
        method=payload.method,
        payment_date=payload.payment_date,
        reference_number=payload.reference_number,
        notes=payload.notes,
    )
    db.commit()
    db.refresh(payment)
    return payment


@payments_router.post("/reminders/run", response_model=ReminderRunResult)
async def run_payment_reminders(db: DbSession, _: ManagerUser):
    now_utc = datetime.now(timezone.utc)
    today = now_utc.date()
    due_cutoff = today + timedelta(days=3)
    cooldown_cutoff = now_utc - timedelta(hours=24)

    query = (
        select(Invoice)
        .options(selectinload(Invoice.hospital))
        .where(Invoice.status.in_(["UNPAID", "PARTIALLY_PAID", "OVERDUE"]))
    )
    fetched_invoice = db.execute(query).scalars().all()

    checked = len(fetched_invoice)
    marked_overdue = 0
    reminders_queued = 0

    for invoice in fetched_invoice:
        amount_due = (invoice.grand_total) - (invoice.amount_paid)
        if amount_due <= 0:
            continue

        # 1. Move overdue UNPAID / PARTIALLY_PAID invoices to OVERDUE
        if invoice.due_date < today and invoice.status in ("UNPAID", "PARTIALLY_PAID"):
            invoice.status = "OVERDUE"
            marked_overdue += 1

        # 2. Check 3-day window and 24-hour cooldown
        if invoice.due_date <= due_cutoff:
            last_rem = invoice.last_reminder_at
            if last_rem is not None and last_rem.tzinfo is None:
                last_rem = last_rem.replace(tzinfo=timezone.utc)

            if last_rem is None or last_rem <= cooldown_cutoff:
                if invoice.hospital and invoice.hospital.email:
                    await send_overdue_reminder_email(
                        recipient_email=invoice.hospital.email,
                        hospital_name=invoice.hospital.name,
                        invoice_number=invoice.invoice_number,
                        amount_due=amount_due,
                        due_date=invoice.due_date,
                    )
                invoice.last_reminder_at = now_utc
                reminders_queued += 1

    db.commit()
    return ReminderRunResult(
        checked=checked,
        reminders_queued=reminders_queued,
        marked_overdue=marked_overdue,
    )

def run_schedule_payment_reminder() -> None:
    """Entry point called by `schedule` every day at 06:00."""
    db = SessionLocal()
    try:
        result = asyncio.run(run_payment_reminders(db))
        print(f"[reminder job 06:00 AM] Completed: {result}")
    except Exception as exc:
        db.rollback()
        print(f"[reminder 06:00] failed: {exc}")
    finally:
        db.close()











