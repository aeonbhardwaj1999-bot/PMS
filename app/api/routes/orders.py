from fastapi import APIRouter, status
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from app.api.deps import (
    CurrentUser,
    DbSession,
    ManagerUser,
    PageParams,
    ensure_hospital_access,
    is_hospital_user,
)
from app.api.pagination import paginate
from app.core.errors import NotImplementedFeature, bad_request, conflict, not_found
from app.models import Hospital, Order, OrderItem
from app.models.enums import OrderStatus
from app.schemas.common import Page
from app.schemas.order import (
    AcceptOrderRequest,
    DispatchRequest,
    NoteRequest,
    OrderCreate,
    OrderDetail,
    OrderListItem,
    OrderTimelineEntry,
    ReasonRequest,
    StockCheckOut,
)
from app.services import orders as order_service

router = APIRouter(prefix="/orders", tags=["orders"])


def load_order(db, order_id: int) -> Order:
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .options(
            selectinload(Order.hospital),
            selectinload(Order.items).selectinload(OrderItem.product),
            selectinload(Order.shipments),
            selectinload(Order.invoices),
        )
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise not_found("Order")
    return order


@router.get("", response_model=Page[OrderListItem])
def list_orders(
    db: DbSession,
    user: CurrentUser,
    paging: PageParams,
    status: OrderStatus | None = None,
    hospital_id: int | None = None,
    search: str | None = None,
):
    stmt = (
        select(Order)
        .options(selectinload(Order.hospital), selectinload(Order.items))
        .order_by(Order.created_at.desc(), Order.id.desc())
    )
    if is_hospital_user(user):
        stmt = stmt.where(Order.hospital_id == user.hospital_id)
    elif hospital_id:
        stmt = stmt.where(Order.hospital_id == hospital_id)
    if status is not None:
        stmt = stmt.where(Order.status == status)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.join(Order.hospital).where(
            or_(Order.order_number.ilike(term), Hospital.name.ilike(term), Order.po_reference.ilike(term))
        )
    return paginate(db, stmt, paging.page, paging.page_size)


@router.post("", response_model=OrderDetail, status_code=status.HTTP_201_CREATED)
def create_order(payload: OrderCreate, db: DbSession, user: CurrentUser):
    if is_hospital_user(user):
        hospital_id = user.hospital_id
    elif user.role in ("ADMIN", "STAFF"):
        if payload.hospital_id is None:
            raise bad_request("hospital_id is required when staff place an order")
        hospital_id = payload.hospital_id
    else:
        raise conflict("Engineers cannot place orders")
    hospital = db.get(Hospital, hospital_id)
    if hospital is None:
        raise not_found("Hospital")
    order = order_service.create_order(
        db,
        hospital=hospital,
        user=user,
        items=payload.items,
        priority=payload.priority,
        po_reference=payload.po_reference,
        notes=payload.notes,
    )
    db.commit()
    return load_order(db, order.id)


@router.get("/{order_id}", response_model=OrderDetail)
def get_order(order_id: int, db: DbSession, user: CurrentUser):
    return load_order(db, order_id)


@router.get("/{order_id}/timeline", response_model=list[OrderTimelineEntry])
def get_order_timeline(order_id: int, db: DbSession, user: CurrentUser):
    # TODO(F1): return the order's status history (OrderStatusHistory rows, oldest first)
    # mapped to OrderTimelineEntry. Hospital users may only read their own orders.
    raise NotImplementedFeature("F1", "The order timeline is not available yet.")


@router.get("/{order_id}/stock-check", response_model=StockCheckOut)
def check_stock(order_id: int, db: DbSession, _: ManagerUser):
    return order_service.stock_check(load_order(db, order_id))


@router.post("/{order_id}/accept", response_model=OrderDetail)
def accept_order(order_id: int, payload: AcceptOrderRequest, db: DbSession, user: ManagerUser):
    order = load_order(db, order_id)
    order_service.accept_order(
        db, order, user, payload.delivery_window_min_days, payload.delivery_window_max_days,
        payload.note,
    )
    db.commit()
    return load_order(db, order_id)


@router.post("/{order_id}/reject", response_model=OrderDetail)
def reject_order(order_id: int, payload: ReasonRequest, db: DbSession, user: ManagerUser):
    order = load_order(db, order_id)
    order_service.reject_order(db, order, user, payload.reason)
    db.commit()
    return load_order(db, order_id)


@router.post("/{order_id}/start-processing", response_model=OrderDetail)
def start_processing(order_id: int, payload: NoteRequest, db: DbSession, user: ManagerUser):
    order = load_order(db, order_id)
    order_service.start_processing(db, order, user, payload.note)
    db.commit()
    return load_order(db, order_id)


@router.post("/{order_id}/cancel", response_model=OrderDetail)
def cancel_order(order_id: int, payload: ReasonRequest, db: DbSession, user: CurrentUser):
    order = load_order(db, order_id)
    ensure_hospital_access(user, order.hospital_id, "Order")
    if is_hospital_user(user) and order.status != OrderStatus.PENDING:
        raise conflict("Accepted orders can only be cancelled by contacting our office")
    if user.role == "ENGINEER":
        raise conflict("Engineers cannot cancel orders")
    order_service.cancel_order(db, order, user, payload.reason)
    db.commit()
    return load_order(db, order_id)


@router.post("/{order_id}/dispatch", response_model=OrderDetail)
def dispatch_order(order_id: int, payload: DispatchRequest, db: DbSession, user: ManagerUser):
    order = load_order(db, order_id)
    order_service.dispatch_order(db, order, user, payload)
    db.commit()
    return load_order(db, order_id)
