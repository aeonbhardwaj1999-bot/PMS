from datetime import date, datetime

from pydantic import BaseModel, Field

from app.models.enums import IssuePriority, IssueStatus, ReportedVia, SatisfactionStatus
from app.schemas.catalog import ProductRef
from app.schemas.common import ORMModel
from app.schemas.order import IssueRef
from app.schemas.user import HospitalRef, UserBrief


class OrderNumberRef(ORMModel):
    id: int
    order_number: str | None


class SatisfactionReportOut(ORMModel):
    id: int
    order: OrderNumberRef
    hospital: HospitalRef
    status: SatisfactionStatus
    sent_at: datetime | None
    signed_at: datetime | None
    signed_by_name: str | None
    signed_by_designation: str | None
    signed_document_path: str | None
    remarks: str | None
    created_at: datetime


class SatisfactionReportDetail(SatisfactionReportOut):
    issues: list[IssueRef] = []


class SignReportRequest(BaseModel):
    signed_by_name: str = Field(min_length=2, max_length=150)
    signed_by_designation: str | None = Field(default=None, max_length=150)
    remarks: str | None = None


class IssueCreate(BaseModel):
    order_id: int
    product_id: int | None = None
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=3)
    reported_via: ReportedVia = ReportedVia.PORTAL
    priority: IssuePriority = IssuePriority.MEDIUM


class ReportIssueRequest(BaseModel):
    product_id: int | None = None
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=3)
    reported_via: ReportedVia = ReportedVia.PORTAL
    priority: IssuePriority = IssuePriority.MEDIUM


class AssignEngineerRequest(BaseModel):
    """Request contract for POST /issues/{id}/assign (feature F5)."""

    engineer_id: int
    visit_date: date
    note: str | None = None


class IssueStatusUpdate(BaseModel):
    status: IssueStatus
    resolution_notes: str | None = None


class IssueOut(ORMModel):
    id: int
    issue_number: str | None
    order: OrderNumberRef
    hospital: HospitalRef
    product: ProductRef | None
    title: str
    description: str
    reported_via: ReportedVia
    priority: IssuePriority
    status: IssueStatus
    assigned_engineer: UserBrief | None
    visit_date: date | None
    resolution_notes: str | None
    resolved_at: datetime | None
    created_at: datetime
