from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import bad_request, conflict, not_found
from app.db.base import utcnow
from app.models import Manufacturer, Order, Product, PurchaseOrder, PurchaseOrderItem, User
from app.models.enums import NotificationCategory, OrderStatus, PurchaseOrderStatus
from app.schemas.procurement import PurchaseOrderCreate
from app.services import messages
from app.services.common import make_number, money
from app.services.notifications import notify_hospital
from app.services.orders import reserve_stock

PO_TRANSITIONS: dict[PurchaseOrderStatus, set[PurchaseOrderStatus]] = {
    PurchaseOrderStatus.PLACED: {
        PurchaseOrderStatus.CONFIRMED, PurchaseOrderStatus.SHIPPED, PurchaseOrderStatus.CANCELLED,
    },
    PurchaseOrderStatus.CONFIRMED: {PurchaseOrderStatus.SHIPPED, PurchaseOrderStatus.CANCELLED},
    PurchaseOrderStatus.SHIPPED: {PurchaseOrderStatus.RECEIVED},
    PurchaseOrderStatus.RECEIVED: set(),
    PurchaseOrderStatus.CANCELLED: set(),
}


def create_purchase_order(db: Session, user: User, payload: PurchaseOrderCreate) -> PurchaseOrder:
    manufacturer = db.get(Manufacturer, payload.manufacturer_id)
    if manufacturer is None:
        raise not_found("Manufacturer")
    order = None
    if payload.order_id is not None:
        order = db.get(Order, payload.order_id)
        if order is None:
            raise not_found("Order")
        if order.status not in (OrderStatus.ACCEPTED, OrderStatus.PROCESSING):
            raise conflict("Purchase orders can only be linked to accepted or processing orders")

    product_ids = [line.product_id for line in payload.items]
    products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(product_ids)))}
    po = PurchaseOrder(
        manufacturer=manufacturer,
        order=order,
        status=PurchaseOrderStatus.PLACED,
        currency=payload.currency.upper(),
        order_date=payload.order_date or utcnow().date(),
        expected_arrival_date=payload.expected_arrival_date,
        notes=payload.notes,
        created_by=user,
    )
    for line in payload.items:
        if line.product_id not in products:
            raise bad_request(f"Product {line.product_id} does not exist")
        po.items.append(
            PurchaseOrderItem(
                product=products[line.product_id], quantity=line.quantity,
                unit_cost=money(line.unit_cost),
            )
        )
    po.total_amount = sum((money(i.unit_cost * i.quantity) for i in po.items), Decimal("0"))
    db.add(po)
    db.flush()
    po.po_number = make_number("PO", po.id)
    return po


def update_purchase_order_status(
    db: Session, po: PurchaseOrder, new_status: PurchaseOrderStatus, expected_arrival_date=None
) -> PurchaseOrder:
    if new_status not in PO_TRANSITIONS[po.status]:
        raise conflict(f"Purchase order cannot move from {po.status} to {new_status}")
    po.status = new_status
    if expected_arrival_date is not None:
        po.expected_arrival_date = expected_arrival_date

    if new_status == PurchaseOrderStatus.RECEIVED:
        po.received_at = utcnow()
        for item in po.items:
            item.product.stock_quantity += item.quantity
        # Allocate the arrived stock to the customer order it was bought for.
        if po.order and po.order.status in (OrderStatus.ACCEPTED, OrderStatus.PROCESSING):
            reserve_stock(db, po.order)

    if po.order and new_status in (PurchaseOrderStatus.SHIPPED, PurchaseOrderStatus.RECEIVED):
        notify_hospital(
            db, po.order.hospital, messages.import_update(po, po.order),
            NotificationCategory.IMPORT_UPDATE, "order", po.order.id,
        )
    return po
