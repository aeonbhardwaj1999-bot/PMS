from datetime import date
from decimal import Decimal

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, DbSession, ManagerUser, PageParams, is_hospital_user
from app.api.pagination import paginate
from app.core.config import settings
from app.core.errors import NotImplementedFeature
from app.models import (
    Invoice,
    Notification,
    Order,
    Payment,
    Product,
    SatisfactionReport,
    ServiceIssue,
    Shipment,
)
from app.models.enums import (
    EmailStatus,
    InvoiceStatus,
    IssueStatus,
    NotificationCategory,
    OrderStatus,
    SatisfactionStatus,
)
from app.schemas.common import Page
from app.schemas.dashboard import DashboardOut
from app.schemas.notification import DispatchResult, NotificationOut
from app.services.orders import ACTIVE_SHIPMENT_STATUSES

dashboard_router = APIRouter(prefix="/dashboard", tags=["dashboard"])
notifications_router = APIRouter(prefix="/notifications", tags=["notifications"])
reports_router = APIRouter(prefix="/reports", tags=["reports"])

ACTIVE_ORDER_STATUSES = (
    OrderStatus.ACCEPTED,
    OrderStatus.PROCESSING,
    OrderStatus.DISPATCHED,
)


@dashboard_router.get("", response_model=DashboardOut)
def get_dashboard(db: DbSession, user: CurrentUser):
    hospital_id = user.hospital_id if is_hospital_user(user) else None

    def scoped(stmt, column):
        return stmt.where(column == hospital_id) if hospital_id else stmt

    today = date.today()
    orders_by_status = {
        str(s): c
        for s, c in db.execute(
            scoped(select(Order.status, func.count()).group_by(Order.status), Order.hospital_id)
        ).all()
    }

    overdue_count, overdue_amount = db.execute(
        scoped(
            select(
                func.count(),
                func.coalesce(func.sum(Invoice.grand_total - Invoice.amount_paid), 0),
            ).where(Invoice.due_date < today),
            Invoice.hospital_id,
        )
    ).one()

    outstanding = db.scalar(
        scoped(
            select(func.coalesce(func.sum(Invoice.grand_total - Invoice.amount_paid), 0)).where(
                Invoice.status.in_(
                    (InvoiceStatus.UNPAID, InvoiceStatus.PARTIALLY_PAID, InvoiceStatus.OVERDUE)
                )
            ),
            Invoice.hospital_id,
        )
    )

    collected = db.scalar(
        scoped(
            select(func.coalesce(func.sum(Payment.amount), 0))
            .select_from(Payment)
            .join(Payment.invoice)
            .where(Payment.payment_date >= today.replace(day=1)),
            Invoice.hospital_id,
        )
    )

    in_transit = db.scalar(
        scoped(
            select(func.count())
            .select_from(Shipment)
            .join(Shipment.order)
            .where(Shipment.status.in_(ACTIVE_SHIPMENT_STATUSES)),
            Order.hospital_id,
        )
    )

    open_issues = db.scalar(
        scoped(
            select(func.count()).where(
                ServiceIssue.status.not_in((IssueStatus.RESOLVED, IssueStatus.CLOSED))
            ),
            ServiceIssue.hospital_id,
        )
    )

    pending_signatures = db.scalar(
        scoped(
            select(func.count()).where(SatisfactionReport.status != SatisfactionStatus.SIGNED),
            SatisfactionReport.hospital_id,
        )
    )

    low_stock = None
    if not hospital_id:
        low_stock = db.scalar(
            select(func.count()).where(
                Product.is_active,
                ~Product.is_imported,
                Product.stock_quantity <= Product.reorder_level,
            )
        )

    base_orders = scoped(
        select(Order).options(selectinload(Order.hospital), selectinload(Order.items)),
        Order.hospital_id,
    )
    recent_orders = db.scalars(
        base_orders.order_by(Order.created_at.desc(), Order.id.desc()).limit(6)
    ).all()
    upcoming = db.scalars(
        base_orders.where(Order.status.in_(ACTIVE_ORDER_STATUSES))
        .order_by(Order.expected_delivery_date.asc().nulls_last())
        .limit(6)
    ).all()

    return DashboardOut(
        orders_by_status=orders_by_status,
        pending_orders=orders_by_status.get(OrderStatus.PENDING.value, 0),
        active_orders=sum(orders_by_status.get(s.value, 0) for s in ACTIVE_ORDER_STATUSES),
        in_transit_shipments=in_transit or 0,
        overdue_invoices=overdue_count or 0,
        overdue_amount=Decimal(overdue_amount or 0),
        outstanding_amount=Decimal(outstanding or 0),
        collected_this_month=Decimal(collected or 0),
        low_stock_products=low_stock,
        open_issues=open_issues or 0,
        pending_signatures=pending_signatures or 0,
        recent_orders=recent_orders,
        upcoming_deliveries=upcoming,
    )


@notifications_router.get("", response_model=Page[NotificationOut])
def list_notifications(
    db: DbSession,
    user: CurrentUser,
    paging: PageParams,
    category: NotificationCategory | None = None,
    status: EmailStatus | None = None,
    related_type: str | None = None,
    related_id: int | None = None,
):
    stmt = select(Notification).order_by(Notification.created_at.desc(), Notification.id.desc())
    if is_hospital_user(user):
        stmt = stmt.where(Notification.hospital_id == user.hospital_id)
    if category:
        stmt = stmt.where(Notification.category == category)
    if status:
        stmt = stmt.where(Notification.status == status)
    if related_type:
        stmt = stmt.where(Notification.related_type == related_type)
    if related_id:
        stmt = stmt.where(Notification.related_id == related_id)
    return paginate(db, stmt, paging.page, paging.page_size)


@notifications_router.post("/dispatch", response_model=DispatchResult)
def dispatch_queued_emails(db: DbSession, _: ManagerUser):
    # TODO(F6): send QUEUED (and FAILED with attempts < 3) notifications through SMTP
    # using the SMTP_* settings; mark SENT with sent_at, or FAILED with the error text,
    # incrementing attempts either way.
    raise NotImplementedFeature("F6", "Email delivery is not configured yet; emails stay queued.")


@reports_router.get("/sales.csv")
def export_sales_csv(db: DbSession, _: ManagerUser, date_from: date, date_to: date):
    # TODO(F7): stream a CSV of tax invoices issued between date_from and date_to with
    # columns: invoice_number, issue_date, hospital, gstin, order_number, taxable_value,
    # gst, grand_total, amount_paid, balance_due, status.
    raise NotImplementedFeature("F7", "The sales report export is not available yet.")


@dashboard_router.get("/company", tags=["dashboard"])
def company_profile(_: CurrentUser):
    """Letterhead details used on printed invoices and letters."""
    return {
        "name": settings.COMPANY_NAME,
        "email": settings.COMPANY_EMAIL,
        "phone": settings.COMPANY_PHONE,
        "gstin": settings.COMPANY_GSTIN,
        "address": settings.COMPANY_ADDRESS,
    }
