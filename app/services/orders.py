"""Order lifecycle: placement -> acceptance -> processing -> dispatch -> delivery -> completion."""

from datetime import timedelta
from decimal import Decimal
from app.schemas.order import OrderTimelineEntry
from sqlalchemy import select
from sqlalchemy.orm import Session
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.core.errors import bad_request, conflict
from app.db.base import utcnow
from app.models import (
    Hospital,
    Order,
    OrderItem,
    OrderStatusHistory,
    Product,
    SatisfactionReport,
    Shipment,
    ShipmentEvent,
    User,
)
from app.models.enums import (
    DeliveryMethod,
    InvoiceStatus,
    InvoiceType,
    NotificationCategory,
    OrderPriority,
    OrderStatus,
    SatisfactionStatus,
    ShipmentStatus,
)
from app.schemas.order import DispatchRequest, OrderLineIn, StockCheckLine, StockCheckOut
from app.services import messages
from app.services.common import line_amounts, make_number
from app.services.notifications import notify_company, notify_hospital

ALLOWED_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PENDING: {OrderStatus.ACCEPTED, OrderStatus.REJECTED, OrderStatus.CANCELLED},
    OrderStatus.ACCEPTED: {OrderStatus.PROCESSING, OrderStatus.DISPATCHED, OrderStatus.CANCELLED},
    OrderStatus.PROCESSING: {OrderStatus.DISPATCHED, OrderStatus.CANCELLED},
    OrderStatus.DISPATCHED: {OrderStatus.DELIVERED},
    OrderStatus.DELIVERED: {OrderStatus.COMPLETED},
    OrderStatus.REJECTED: set(),
    OrderStatus.COMPLETED: set(),
    OrderStatus.CANCELLED: set(),
}

# Delivery windows offered to the hospital on acceptance.
IN_STOCK_WINDOW = (7, 15)
IMPORT_WINDOW = (30, 60)

ACTIVE_SHIPMENT_STATUSES = (
    ShipmentStatus.DISPATCHED,
    ShipmentStatus.IN_TRANSIT,
    ShipmentStatus.OUT_FOR_DELIVERY,
)


def transition(
    db: Session, order: Order, new_status: OrderStatus, user: User | None, note: str | None = None
) -> None:
    if new_status not in ALLOWED_TRANSITIONS[order.status]:
        raise conflict(f"Order cannot move from {order.status} to {new_status}")
    db.add(
        OrderStatusHistory(
            order=order,
            from_status=order.status,
            to_status=new_status,
            note=note,
            changed_by=user,
        )
    )
    order.status = new_status


def recalculate_totals(order: Order) -> None:
    order.subtotal = sum((i.line_subtotal for i in order.items), Decimal("0"))
    order.tax_total = sum((i.line_tax for i in order.items), Decimal("0"))
    order.grand_total = order.subtotal + order.tax_total


def create_order(
    db: Session,
    *,
    hospital: Hospital,
    user: User,
    items: list[OrderLineIn],
    priority: OrderPriority = OrderPriority.NORMAL,
    po_reference: str | None = None,
    notes: str | None = None,
) -> Order:
    if not hospital.is_active:
        raise bad_request("This hospital account is inactive")
    product_ids = [line.product_id for line in items]
    if len(set(product_ids)) != len(product_ids):
        raise bad_request("Each product can appear only once in an order; adjust the quantity instead")

    products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(product_ids)))}
    order = Order(
        hospital=hospital,
        created_by=user,
        status=OrderStatus.PENDING,
        priority=priority,
        po_reference=po_reference,
        notes=notes,
    )
    for line in items:
        product = products.get(line.product_id)
        if product is None or not product.is_active:
            raise bad_request(f"Product {line.product_id} is not available for ordering")
        subtotal, tax, total = line_amounts(product.unit_price, line.quantity, product.gst_rate)
        order.items.append(
            OrderItem(
                product=product,
                quantity=line.quantity,
                unit_price=product.unit_price,
                gst_rate=product.gst_rate,
                line_subtotal=subtotal,
                line_tax=tax,
                line_total=total,
            )
        )
    recalculate_totals(order)
    db.add(order)
    db.flush()
    order.order_number = make_number("ORD", order.id)
    db.add(
        OrderStatusHistory(
            order=order, from_status=None, to_status=OrderStatus.PENDING,
            note="Order placed", changed_by=user,
        )
    )
    notify_company(
        db, messages.order_placed_company(order), NotificationCategory.ORDER_PLACED, "order", order.id
    )
    notify_hospital(
        db, hospital, messages.order_placed_hospital(order), NotificationCategory.ORDER_PLACED,
        "order", order.id,
    )
    return order


def stock_check(order: Order) -> StockCheckOut:
    lines: list[StockCheckLine] = []
    for item in order.items:
        product = item.product
        still_needed = item.quantity - item.reserved_quantity
        lines.append(
            StockCheckLine(
                order_item_id=item.id,
                product_id=product.id,
                sku=product.sku,
                name=product.name,
                required=item.quantity,
                reserved=item.reserved_quantity,
                available=product.stock_quantity,
                shortfall=max(0, still_needed - product.stock_quantity),
                is_imported=product.is_imported,
                lead_time_days=product.lead_time_days,
            )
        )
    all_available = all(line.shortfall == 0 for line in lines)
    window = IN_STOCK_WINDOW if all_available else IMPORT_WINDOW
    return StockCheckOut(
        order_id=order.id,
        all_available=all_available,
        suggested_min_days=window[0],
        suggested_max_days=window[1],
        lines=lines,
    )


def _lock_products(db: Session, order: Order) -> None:
    ids = [i.product_id for i in order.items]
    db.scalars(select(Product).where(Product.id.in_(ids)).with_for_update()).all()


def reserve_stock(db: Session, order: Order) -> None:
    """Move as much available stock as possible onto the order's lines."""
    _lock_products(db, order)
    for item in order.items:
        needed = item.quantity - item.reserved_quantity
        take = min(needed, item.product.stock_quantity)
        if take > 0:
            item.product.stock_quantity -= take
            item.reserved_quantity += take


def release_stock(order: Order) -> None:
    for item in order.items:
        if item.reserved_quantity:
            item.product.stock_quantity += item.reserved_quantity
            item.reserved_quantity = 0


def accept_order(
    db: Session, order: Order, user: User, min_days: int, max_days: int, note: str | None
) -> Order:
    transition(
        db, order, OrderStatus.ACCEPTED, user,
        note or f"Accepted with delivery in {min_days}-{max_days} days",
    )
    now = utcnow()
    order.accepted_at = now
    order.accepted_by = user
    order.delivery_window_min_days = min_days
    order.delivery_window_max_days = max_days
    order.expected_delivery_date = now.date() + timedelta(days=max_days)
    reserve_stock(db, order)
    notify_hospital(
        db, order.hospital, messages.order_accepted(order), NotificationCategory.ORDER_ACCEPTED,
        "order", order.id,
    )
    return order


def reject_order(db: Session, order: Order, user: User, reason: str) -> Order:
    transition(db, order, OrderStatus.REJECTED, user, reason)
    order.rejection_reason = reason
    notify_hospital(
        db, order.hospital, messages.order_rejected(order), NotificationCategory.ORDER_REJECTED,
        "order", order.id,
    )
    return order


def start_processing(db: Session, order: Order, user: User, note: str | None) -> Order:
    transition(db, order, OrderStatus.PROCESSING, user, note or "Processing started")
    notify_hospital(
        db, order.hospital, messages.order_processing(order), NotificationCategory.ORDER_PROCESSING,
        "order", order.id,
    )
    return order


def cancel_order(db: Session, order: Order, user: User, reason: str) -> Order:
    transition(db, order, OrderStatus.CANCELLED, user, reason)
    order.cancelled_at = utcnow()
    order.cancellation_reason = reason

    # Put any stock reserved for this order back on the shelf.
    if order.status in (OrderStatus.ACCEPTED, OrderStatus.PROCESSING):
        release_stock(order)

    for invoice in order.invoices:
        if invoice.amount_paid == 0 and invoice.status != InvoiceStatus.CANCELLED:
            invoice.status = InvoiceStatus.CANCELLED

    notify_hospital(
        db, order.hospital, messages.order_cancelled(order), NotificationCategory.ORDER_CANCELLED,
        "order", order.id,
    )
    return order


def dispatch_order(db: Session, order: Order, user: User, payload: DispatchRequest) -> Shipment:
    if order.status not in (OrderStatus.ACCEPTED, OrderStatus.PROCESSING):
        raise conflict(f"Only accepted or processing orders can be dispatched (order is {order.status})")

    reserve_stock(db, order)
    short = [i for i in order.items if i.reserved_quantity < i.quantity]
    if short:
        detail = ", ".join(
            f"{i.product.sku} short by {i.quantity - i.reserved_quantity}" for i in short
        )
        raise conflict(f"Cannot dispatch, stock not yet available: {detail}")

    now = utcnow()
    shipment = Shipment(
        order=order,
        method=payload.method,
        courier_name=payload.courier_name if payload.method == DeliveryMethod.COURIER else None,
        tracking_number=payload.tracking_number,
        delivery_person=payload.delivery_person,
        delivery_person_phone=payload.delivery_person_phone,
        status=ShipmentStatus.DISPATCHED,
        dispatched_at=now,
        notes=payload.notes,
        created_by_id=user.id,
    )
    shipment.events.append(
        ShipmentEvent(
            status=ShipmentStatus.DISPATCHED,
            location=payload.dispatch_location or "FM Medical warehouse, New Delhi",
            note="Shipment dispatched",
            created_by_id=user.id,
        )
    )
    db.add(shipment)
    db.flush()
    if not shipment.tracking_number:
        # Hand deliveries get an internal reference the hospital can quote.
        shipment.tracking_number = f"FMD{shipment.id:07d}"

    transition(db, order, OrderStatus.DISPATCHED, user, f"Dispatched, tracking {shipment.tracking_number}")
    order.dispatched_at = now
    notify_hospital(
        db, order.hospital, messages.order_dispatched(order, shipment),
        NotificationCategory.SHIPMENT_UPDATE, "shipment", shipment.id,
    )
    return shipment


def add_shipment_event(
    db: Session,
    shipment: Shipment,
    user: User,
    status: ShipmentStatus,
    location: str | None,
    note: str | None,
) -> Shipment:
    if shipment.status not in ACTIVE_SHIPMENT_STATUSES:
        raise conflict(f"Shipment is already {shipment.status}; no further updates allowed")
    if status == ShipmentStatus.DISPATCHED:
        raise bad_request("Shipment is already dispatched")

    event = ShipmentEvent(status=status, location=location, note=note, created_by_id=user.id)
    shipment.events.append(event)
    shipment.status = status
    order = shipment.order

    notify_company(
        db, messages.shipment_update(order, shipment, event), NotificationCategory.SHIPMENT_UPDATE,
        "shipment", shipment.id,
    )

    if status == ShipmentStatus.DELIVERED:
        shipment.delivered_at = utcnow()
        mark_delivered(db, order, user)
    return shipment


def mark_delivered(db: Session, order: Order, user: User | None) -> None:
    transition(db, order, OrderStatus.DELIVERED, user, "Delivered to hospital")
    now = utcnow()
    order.delivered_at = now

    if order.satisfaction_report is None:
        order.satisfaction_report = SatisfactionReport(
            hospital_id=order.hospital_id,
            status=SatisfactionStatus.PENDING_SIGNATURE,
            sent_at=now,
        )
        db.flush()
        notify_hospital(
            db, order.hospital, messages.satisfaction_request(order),
            NotificationCategory.SATISFACTION_REQUEST, "satisfaction_report",
            order.satisfaction_report.id,
        )

    for invoice in order.invoices:
        if invoice.type == InvoiceType.TAX and invoice.status in (
            InvoiceStatus.UNPAID, InvoiceStatus.PARTIALLY_PAID, InvoiceStatus.OVERDUE,
        ):
            notify_hospital(
                db, order.hospital, messages.payment_due(invoice), NotificationCategory.PAYMENT_DUE,
                "invoice", invoice.id,
            )


def try_complete_order(db: Session, order: Order, user: User | None) -> bool:
    """Close the order once it is delivered, the satisfaction letter is signed and fully paid."""
    if order.status != OrderStatus.DELIVERED:
        return False
    report = order.satisfaction_report
    if report is None or report.status != SatisfactionStatus.SIGNED:
        return False
    tax_invoices = [
        i for i in order.invoices
        if i.type == InvoiceType.TAX and i.status != InvoiceStatus.CANCELLED
    ]
    if not tax_invoices or any(i.status != InvoiceStatus.PAID for i in tax_invoices):
        return False

    transition(db, order, OrderStatus.COMPLETED, user, "Satisfaction signed and payment received")
    order.completed_at = utcnow()
    notify_hospital(
        db, order.hospital, messages.order_completed(order), NotificationCategory.ORDER_COMPLETED,
        "order", order.id,
    )
    return True



def load_order_timeline(db: Session, order_id: int, user: User) -> list[OrderTimelineEntry]:
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if user.role == "HOSPITAL" and order.hospital_id != user.hospital_id:
        raise HTTPException(status_code=404, detail="Order not found")

    stmt = (
        select(OrderStatusHistory)
        .where(OrderStatusHistory.order_id == order_id)
        .options(selectinload(OrderStatusHistory.changed_by))
        .order_by(OrderStatusHistory.created_at.asc())
    )
    entries = db.scalars(stmt).all()

    return [
        OrderTimelineEntry(
            id=entry.id,
            old_status=entry.from_status,
            new_status=entry.to_status,
            note=entry.note,
            created_at=entry.created_at,
            changed_by_name=entry.changed_by.full_name if entry.changed_by else None,
        )
        for entry in entries
    ]
