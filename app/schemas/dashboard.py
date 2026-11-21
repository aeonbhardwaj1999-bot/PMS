from pydantic import BaseModel

from app.schemas.common import Money
from app.schemas.order import OrderListItem


class DashboardOut(BaseModel):
    orders_by_status: dict[str, int]
    pending_orders: int
    active_orders: int
    in_transit_shipments: int
    overdue_invoices: int
    overdue_amount: Money
    outstanding_amount: Money
    collected_this_month: Money
    low_stock_products: int | None
    open_issues: int
    pending_signatures: int
    recent_orders: list[OrderListItem]
    upcoming_deliveries: list[OrderListItem]
