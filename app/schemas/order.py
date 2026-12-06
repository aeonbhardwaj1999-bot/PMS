from datetime import date, datetime

from pydantic import BaseModel, Field, model_validator

from app.models.enums import (
    DeliveryMethod,
    InvoiceStatus,
    InvoiceType,
    IssueStatus,
    OrderPriority,
    OrderStatus,
    PurchaseOrderStatus,
    SatisfactionStatus,
    ShipmentStatus,
)
from app.schemas.catalog import ProductRef
from app.schemas.common import Money, ORMModel
from app.schemas.user import HospitalRef, UserBrief


class OrderLineIn(BaseModel):
    product_id: int
    quantity: int = Field(gt=0, le=10000)


class OrderCreate(BaseModel):
    hospital_id: int | None = Field(
        default=None, description="Required for staff; ignored for hospital users"
    )
    priority: OrderPriority = OrderPriority.NORMAL
    po_reference: str | None = Field(default=None, max_length=100)
    notes: str | None = None
    items: list[OrderLineIn] = Field(min_length=1)


class OrderItemOut(ORMModel):
    id: int
    product: ProductRef
    quantity: int
    unit_price: Money
    gst_rate: Money
    line_subtotal: Money
    line_tax: Money
    line_total: Money
    reserved_quantity: int


class ShipmentEventOut(ORMModel):
    id: int
    status: ShipmentStatus
    location: str | None
    note: str | None
    created_at: datetime


class ShipmentOut(ORMModel):
    id: int
    order_id: int
    method: DeliveryMethod
    courier_name: str | None
    tracking_number: str | None
    delivery_person: str | None
    delivery_person_phone: str | None
    status: ShipmentStatus
    dispatched_at: datetime
    delivered_at: datetime | None
    notes: str | None
    events: list[ShipmentEventOut]


class InvoiceRef(ORMModel):
    id: int
    invoice_number: str | None
    type: InvoiceType
    status: InvoiceStatus
    grand_total: Money
    amount_paid: Money
    due_date: date


class SatisfactionRef(ORMModel):
    id: int
    status: SatisfactionStatus
    sent_at: datetime | None
    signed_at: datetime | None


class IssueRef(ORMModel):
    id: int
    issue_number: str | None
    title: str
    status: IssueStatus


class PurchaseOrderRef(ORMModel):
    id: int
    po_number: str | None
    status: PurchaseOrderStatus
    expected_arrival_date: date | None


class OrderListItem(ORMModel):
    id: int
    order_number: str | None
    hospital: HospitalRef
    status: OrderStatus
    priority: OrderPriority
    grand_total: Money
    item_count: int = 0
    expected_delivery_date: date | None
    created_at: datetime


class OrderDetail(ORMModel):
    id: int
    order_number: str | None
    hospital: HospitalRef
    status: OrderStatus
    priority: OrderPriority
    po_reference: str | None
    notes: str | None
    delivery_window_min_days: int | None
    delivery_window_max_days: int | None
    expected_delivery_date: date | None
    accepted_at: datetime | None
    rejection_reason: str | None
    cancellation_reason: str | None
    dispatched_at: datetime | None
    delivered_at: datetime | None
    completed_at: datetime | None
    cancelled_at: datetime | None
    subtotal: Money
    tax_total: Money
    grand_total: Money
    created_at: datetime
    created_by: UserBrief | None
    items: list[OrderItemOut]
    shipments: list[ShipmentOut]
    invoices: list[InvoiceRef]
    purchase_orders: list[PurchaseOrderRef]
    satisfaction_report: SatisfactionRef | None
    issues: list[IssueRef]


class AcceptOrderRequest(BaseModel):
    delivery_window_min_days: int = Field(ge=1, le=365)
    delivery_window_max_days: int = Field(ge=1, le=365)
    note: str | None = None

    @model_validator(mode="after")
    def check_window(self):
        if self.delivery_window_min_days > self.delivery_window_max_days:
            raise ValueError("delivery_window_min_days cannot exceed delivery_window_max_days")
        return self


class ReasonRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


class NoteRequest(BaseModel):
    note: str | None = None


class DispatchRequest(BaseModel):
    method: DeliveryMethod
    courier_name: str | None = Field(default=None, max_length=100)
    tracking_number: str | None = Field(default=None, max_length=60)
    delivery_person: str | None = Field(default=None, max_length=150)
    delivery_person_phone: str | None = Field(default=None, max_length=30)
    dispatch_location: str | None = Field(default=None, max_length=150)
    notes: str | None = None

    @model_validator(mode="after")
    def check_method_fields(self):
        if self.method == DeliveryMethod.COURIER and not (
            self.courier_name and self.tracking_number
        ):
            raise ValueError("Courier dispatch needs courier_name and tracking_number")
        if self.method == DeliveryMethod.OFFICE_DELIVERY and not self.delivery_person:
            raise ValueError("Office delivery needs delivery_person")
        return self


class StockCheckLine(BaseModel):
    order_item_id: int
    product_id: int
    sku: str
    name: str
    required: int
    reserved: int
    available: int
    shortfall: int
    is_imported: bool
    lead_time_days: int


class StockCheckOut(BaseModel):
    order_id: int
    all_available: bool
    suggested_min_days: int
    suggested_max_days: int
    lines: list[StockCheckLine]


class OrderTimelineEntry(BaseModel):
    """Response contract for GET /orders/{id}/timeline (feature F1)."""
    id: int
    old_status: OrderStatus | None
    new_status: OrderStatus
    note: str | None
    changed_by_name: str | None
    created_at: datetime

    model_config ={"from_attributes":True}