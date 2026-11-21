from fastapi import APIRouter, status
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, DbSession, InternalUser, ManagerUser, PageParams, ensure_hospital_access
from app.api.pagination import paginate
from app.core.errors import not_found
from app.models import Hospital, Order, PurchaseOrder, PurchaseOrderItem, Shipment
from app.models.enums import PurchaseOrderStatus, ShipmentStatus
from app.schemas.common import Page
from app.schemas.order import ShipmentOut
from app.schemas.procurement import (
    PurchaseOrderCreate,
    PurchaseOrderOut,
    PurchaseOrderStatusUpdate,
)
from app.schemas.shipment import ShipmentEventCreate, ShipmentListItem
from app.services import orders as order_service
from app.services import procurement as procurement_service

shipments_router = APIRouter(prefix="/shipments", tags=["shipments"])
purchase_orders_router = APIRouter(prefix="/purchase-orders", tags=["purchase orders"])


def _shipment_query():
    return select(Shipment).options(
        selectinload(Shipment.events),
        selectinload(Shipment.order).selectinload(Order.hospital),
    )


def _load_shipment(db, shipment_id: int) -> Shipment:
    shipment = db.scalar(
        _shipment_query()
        .where(Shipment.id == shipment_id)
        .execution_options(populate_existing=True)
    )
    if shipment is None:
        raise not_found("Shipment")
    return shipment


@shipments_router.get("", response_model=Page[ShipmentListItem])
def list_shipments(
    db: DbSession,
    user: CurrentUser,
    paging: PageParams,
    status: ShipmentStatus | None = None,
    search: str | None = None,
):
    stmt = _shipment_query().join(Shipment.order).order_by(Shipment.dispatched_at.desc())
    if user.role == "HOSPITAL":
        stmt = stmt.where(Order.hospital_id == user.hospital_id)
    if status:
        stmt = stmt.where(Shipment.status == status)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.join(Order.hospital).where(
            or_(
                Shipment.tracking_number.ilike(term),
                Order.order_number.ilike(term),
                Hospital.name.ilike(term),
            )
        )
    return paginate(db, stmt, paging.page, paging.page_size)


@shipments_router.get("/{shipment_id}", response_model=ShipmentListItem)
def get_shipment(shipment_id: int, db: DbSession, user: CurrentUser):
    shipment = _load_shipment(db, shipment_id)
    ensure_hospital_access(user, shipment.order.hospital_id, "Shipment")
    return shipment


@shipments_router.post(
    "/{shipment_id}/events", response_model=ShipmentOut, status_code=status.HTTP_201_CREATED
)
def add_tracking_event(
    shipment_id: int, payload: ShipmentEventCreate, db: DbSession, user: ManagerUser
):
    shipment = _load_shipment(db, shipment_id)
    order_service.add_shipment_event(
        db, shipment, user, payload.status, payload.location, payload.note
    )
    db.commit()
    return _load_shipment(db, shipment_id)


def _po_query():
    return select(PurchaseOrder).options(
        selectinload(PurchaseOrder.manufacturer),
        selectinload(PurchaseOrder.order),
        selectinload(PurchaseOrder.items).selectinload(PurchaseOrderItem.product),
    )


def _load_po(db, po_id: int) -> PurchaseOrder:
    po = db.scalar(
        _po_query().where(PurchaseOrder.id == po_id).execution_options(populate_existing=True)
    )
    if po is None:
        raise not_found("Purchase order")
    return po


@purchase_orders_router.get("", response_model=Page[PurchaseOrderOut])
def list_purchase_orders(
    db: DbSession,
    _: InternalUser,
    paging: PageParams,
    status: PurchaseOrderStatus | None = None,
    manufacturer_id: int | None = None,
    order_id: int | None = None,
):
    stmt = _po_query().order_by(PurchaseOrder.created_at.desc())
    if status:
        stmt = stmt.where(PurchaseOrder.status == status)
    if manufacturer_id:
        stmt = stmt.where(PurchaseOrder.manufacturer_id == manufacturer_id)
    if order_id:
        stmt = stmt.where(PurchaseOrder.order_id == order_id)
    return paginate(db, stmt, paging.page, paging.page_size)


@purchase_orders_router.post("", response_model=PurchaseOrderOut, status_code=status.HTTP_201_CREATED)
def create_purchase_order(payload: PurchaseOrderCreate, db: DbSession, user: ManagerUser):
    po = procurement_service.create_purchase_order(db, user, payload)
    db.commit()
    return _load_po(db, po.id)


@purchase_orders_router.get("/{po_id}", response_model=PurchaseOrderOut)
def get_purchase_order(po_id: int, db: DbSession, _: InternalUser):
    return _load_po(db, po_id)


@purchase_orders_router.post("/{po_id}/status", response_model=PurchaseOrderOut)
def update_purchase_order_status(
    po_id: int, payload: PurchaseOrderStatusUpdate, db: DbSession, _: ManagerUser
):
    po = _load_po(db, po_id)
    procurement_service.update_purchase_order_status(
        db, po, payload.status, payload.expected_arrival_date
    )
    db.commit()
    return _load_po(db, po_id)
