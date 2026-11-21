from pydantic import BaseModel, Field

from app.models.enums import ShipmentStatus
from app.schemas.common import ORMModel
from app.schemas.order import ShipmentOut
from app.schemas.user import HospitalRef


class ShipmentEventCreate(BaseModel):
    status: ShipmentStatus
    location: str | None = Field(default=None, max_length=150)
    note: str | None = None


class ShipmentOrderRef(ORMModel):
    id: int
    order_number: str | None
    hospital: HospitalRef


class ShipmentListItem(ShipmentOut):
    order: ShipmentOrderRef
