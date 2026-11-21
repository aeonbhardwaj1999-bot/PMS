from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, enum_type
from app.models.enums import IssuePriority, IssueStatus, ReportedVia, SatisfactionStatus

if TYPE_CHECKING:
    from app.models.catalog import Product
    from app.models.hospital import Hospital
    from app.models.order import Order
    from app.models.user import User


class SatisfactionReport(TimestampMixin, Base):
    """The satisfaction letter a hospital signs & stamps after delivery/installation."""

    __tablename__ = "satisfaction_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    status: Mapped[SatisfactionStatus] = mapped_column(
        enum_type(SatisfactionStatus), default=SatisfactionStatus.PENDING_SIGNATURE, index=True
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    signed_by_name: Mapped[str | None] = mapped_column(String(150))
    signed_by_designation: Mapped[str | None] = mapped_column(String(150))
    signed_document_path: Mapped[str | None] = mapped_column(String(500))
    remarks: Mapped[str | None] = mapped_column(Text)

    order: Mapped["Order"] = relationship(back_populates="satisfaction_report")
    hospital: Mapped["Hospital"] = relationship()

    @property
    def issues(self) -> list["ServiceIssue"]:
        return self.order.issues


class ServiceIssue(TimestampMixin, Base):
    """A complaint about delivered products, handled by sending a company engineer."""

    __tablename__ = "service_issues"

    id: Mapped[int] = mapped_column(primary_key=True)
    issue_number: Mapped[str | None] = mapped_column(String(30), unique=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    reported_via: Mapped[ReportedVia] = mapped_column(
        enum_type(ReportedVia), default=ReportedVia.PORTAL
    )
    priority: Mapped[IssuePriority] = mapped_column(
        enum_type(IssuePriority), default=IssuePriority.MEDIUM
    )
    status: Mapped[IssueStatus] = mapped_column(
        enum_type(IssueStatus), default=IssueStatus.OPEN, index=True
    )
    assigned_engineer_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    visit_date: Mapped[date | None] = mapped_column(Date)
    resolution_notes: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reported_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    order: Mapped["Order"] = relationship(back_populates="issues")
    hospital: Mapped["Hospital"] = relationship()
    product: Mapped["Product | None"] = relationship()
    assigned_engineer: Mapped["User | None"] = relationship(foreign_keys=[assigned_engineer_id])
    reported_by: Mapped["User | None"] = relationship(foreign_keys=[reported_by_id])

    @property
    def is_open(self) -> bool:
        return self.status not in (IssueStatus.RESOLVED, IssueStatus.CLOSED)
