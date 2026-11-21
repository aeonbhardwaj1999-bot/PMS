from typing import TYPE_CHECKING

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, enum_type
from app.models.enums import HospitalType

if TYPE_CHECKING:
    from app.models.order import Order
    from app.models.user import User


class Hospital(TimestampMixin, Base):
    """A customer account: a hospital or private institution that places orders."""

    __tablename__ = "hospitals"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str | None] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    type: Mapped[HospitalType] = mapped_column(
        enum_type(HospitalType), default=HospitalType.HOSPITAL
    )
    contact_person: Mapped[str] = mapped_column(String(150))
    email: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(30))
    gstin: Mapped[str | None] = mapped_column(String(15))
    address_line: Mapped[str | None] = mapped_column(String(300))
    city: Mapped[str] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(100))
    pincode: Mapped[str | None] = mapped_column(String(10))
    default_payment_terms_days: Mapped[int] = mapped_column(default=15)
    is_active: Mapped[bool] = mapped_column(default=True)

    users: Mapped[list["User"]] = relationship(back_populates="hospital")
    orders: Mapped[list["Order"]] = relationship(back_populates="hospital")
