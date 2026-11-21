from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.models.enums import PurchaseOrderStatus
from app.schemas.catalog import ManufacturerRef, ProductRef
from app.schemas.common import Money, ORMModel


class PurchaseOrderLineIn(BaseModel):
    product_id: int
    quantity: int = Field(gt=0)
    unit_cost: Decimal = Field(ge=0)


class PurchaseOrderCreate(BaseModel):
    manufacturer_id: int
    order_id: int | None = None
    currency: str = Field(default="INR", min_length=3, max_length=3)
    order_date: date | None = None
    expected_arrival_date: date | None = None
    notes: str | None = None
    items: list[PurchaseOrderLineIn] = Field(min_length=1)


class PurchaseOrderStatusUpdate(BaseModel):
    status: PurchaseOrderStatus
    expected_arrival_date: date | None = None
    note: str | None = None


class PurchaseOrderItemOut(ORMModel):
    id: int
    product: ProductRef
    quantity: int
    unit_cost: Money


class OrderNumberRef(ORMModel):
    id: int
    order_number: str | None


class PurchaseOrderOut(ORMModel):
    id: int
    po_number: str | None
    manufacturer: ManufacturerRef
    order: OrderNumberRef | None
    status: PurchaseOrderStatus
    currency: str
    order_date: date
    expected_arrival_date: date | None
    received_at: datetime | None
    total_amount: Money
    notes: str | None
    items: list[PurchaseOrderItemOut]
    created_at: datetime
