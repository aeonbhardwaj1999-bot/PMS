from fastapi import APIRouter, File, Form, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import (
    CurrentUser,
    DbSession,
    InternalUser,
    ManagerUser,
    PageParams,
    ensure_hospital_access,
    is_hospital_user,
)
from app.api.pagination import paginate
from app.core.errors import NotImplementedFeature, conflict, not_found
from app.models import Order, SatisfactionReport, ServiceIssue
from app.models.enums import IssueStatus, SatisfactionStatus, UserRole
from app.schemas.after_sales import (
    AssignEngineerRequest,
    IssueCreate,
    IssueOut,
    IssueStatusUpdate,
    ReportIssueRequest,
    SatisfactionReportDetail,
    SatisfactionReportOut,
    SignReportRequest,
)
from app.schemas.common import Page
from app.services import after_sales

satisfaction_router = APIRouter(prefix="/satisfaction-reports", tags=["satisfaction reports"])
issues_router = APIRouter(prefix="/issues", tags=["service issues"])


def _load_report(db, report_id: int) -> SatisfactionReport:
    report = db.scalar(
        select(SatisfactionReport)
        .where(SatisfactionReport.id == report_id)
        .options(
            selectinload(SatisfactionReport.order).selectinload(Order.issues),
            selectinload(SatisfactionReport.hospital),
        )
        .execution_options(populate_existing=True)
    )
    if report is None:
        raise not_found("Satisfaction report")
    return report


@satisfaction_router.get("", response_model=Page[SatisfactionReportOut])
def list_reports(
    db: DbSession, user: CurrentUser, paging: PageParams, status: SatisfactionStatus | None = None
):
    stmt = (
        select(SatisfactionReport)
        .options(selectinload(SatisfactionReport.order), selectinload(SatisfactionReport.hospital))
        .order_by(SatisfactionReport.created_at.desc())
    )
    if is_hospital_user(user):
        stmt = stmt.where(SatisfactionReport.hospital_id == user.hospital_id)
    if status:
        stmt = stmt.where(SatisfactionReport.status == status)
    return paginate(db, stmt, paging.page, paging.page_size)


@satisfaction_router.get("/{report_id}", response_model=SatisfactionReportDetail)
def get_report(report_id: int, db: DbSession, user: CurrentUser):
    report = _load_report(db, report_id)
    ensure_hospital_access(user, report.hospital_id, "Satisfaction report")
    return report


@satisfaction_router.post("/{report_id}/sign", response_model=SatisfactionReportDetail)
def sign_report(report_id: int, payload: SignReportRequest, db: DbSession, user: CurrentUser):
    """Record a signed letter: staff after receiving the stamped copy, or the hospital itself."""
    report = _load_report(db, report_id)
    ensure_hospital_access(user, report.hospital_id, "Satisfaction report")
    if user.role == UserRole.ENGINEER:
        raise conflict("Engineers cannot sign satisfaction reports")
    after_sales.sign_report(
        db, report, user, payload.signed_by_name, payload.signed_by_designation, payload.remarks
    )
    db.commit()
    return _load_report(db, report_id)


@satisfaction_router.post("/{report_id}/report-issue", response_model=IssueOut, status_code=201)
def report_issue(report_id: int, payload: ReportIssueRequest, db: DbSession, user: CurrentUser):
    report = _load_report(db, report_id)
    ensure_hospital_access(user, report.hospital_id, "Satisfaction report")
    if report.status == SatisfactionStatus.SIGNED:
        raise conflict("This report is already signed; raise a new service issue instead")
    issue = after_sales.create_issue(db, report.order, user, **payload.model_dump())
    db.commit()
    return _load_issue(db, issue.id)


@satisfaction_router.post("/{report_id}/resend", response_model=SatisfactionReportDetail)
def resend_report(report_id: int, db: DbSession, _: ManagerUser):
    report = _load_report(db, report_id)
    after_sales.resend_report(db, report)
    db.commit()
    return _load_report(db, report_id)


@satisfaction_router.get("/{report_id}/letter")
def download_letter(report_id: int, db: DbSession, user: CurrentUser):
    # TODO(F3): generate the satisfaction letter as a PDF (company letterhead, hospital
    # name/address, order number, item list, signature & stamp boxes) and return it as
    # application/pdf with Content-Disposition: attachment; filename="<order_number>-satisfaction.pdf"
    raise NotImplementedFeature("F3", "Satisfaction letter PDF generation is not available yet.")


@satisfaction_router.post("/{report_id}/signed-copy", response_model=SatisfactionReportDetail)
def upload_signed_copy(
    report_id: int,
    db: DbSession,
    user: CurrentUser,
    file: UploadFile = File(...),
    signed_by_name: str = Form(...),
    signed_by_designation: str | None = Form(None),
):
    # TODO(F4): accept a PDF/JPEG/PNG (max 5 MB) of the signed & stamped letter, store it
    # under settings.upload_path, save the path on the report and mark it SIGNED
    # (reuse services.after_sales.sign_report so completion logic still runs).
    raise NotImplementedFeature("F4", "Uploading the signed letter is not available yet.")


@satisfaction_router.get("/{report_id}/signed-copy")
def download_signed_copy(report_id: int, db: DbSession, user: CurrentUser):
    # TODO(F4): stream the stored signed copy back with the correct content type.
    raise NotImplementedFeature("F4", "Downloading the signed letter is not available yet.")


def _load_issue(db, issue_id: int) -> ServiceIssue:
    issue = db.scalar(
        select(ServiceIssue)
        .where(ServiceIssue.id == issue_id)
        .options(
            selectinload(ServiceIssue.order),
            selectinload(ServiceIssue.hospital),
            selectinload(ServiceIssue.product),
            selectinload(ServiceIssue.assigned_engineer),
        )
        .execution_options(populate_existing=True)
    )
    if issue is None:
        raise not_found("Service issue")
    return issue


@issues_router.get("", response_model=Page[IssueOut])
def list_issues(
    db: DbSession,
    user: CurrentUser,
    paging: PageParams,
    status: IssueStatus | None = None,
    open_only: bool = False,
    assigned_to_me: bool = False,
    order_id: int | None = None,
):
    stmt = (
        select(ServiceIssue)
        .options(
            selectinload(ServiceIssue.order),
            selectinload(ServiceIssue.hospital),
            selectinload(ServiceIssue.product),
            selectinload(ServiceIssue.assigned_engineer),
        )
        .order_by(ServiceIssue.created_at.desc())
    )
    if is_hospital_user(user):
        stmt = stmt.where(ServiceIssue.hospital_id == user.hospital_id)
    if status:
        stmt = stmt.where(ServiceIssue.status == status)
    if open_only:
        stmt = stmt.where(ServiceIssue.status.not_in((IssueStatus.RESOLVED, IssueStatus.CLOSED)))
    if assigned_to_me:
        stmt = stmt.where(ServiceIssue.assigned_engineer_id == user.id)
    if order_id:
        stmt = stmt.where(ServiceIssue.order_id == order_id)
    return paginate(db, stmt, paging.page, paging.page_size)


@issues_router.post("", response_model=IssueOut, status_code=status.HTTP_201_CREATED)
def create_issue(payload: IssueCreate, db: DbSession, user: CurrentUser):
    order = db.get(Order, payload.order_id)
    if order is None:
        raise not_found("Order")
    ensure_hospital_access(user, order.hospital_id, "Order")
    issue = after_sales.create_issue(
        db, order, user, **payload.model_dump(exclude={"order_id"})
    )
    db.commit()
    return _load_issue(db, issue.id)


@issues_router.get("/{issue_id}", response_model=IssueOut)
def get_issue(issue_id: int, db: DbSession, user: CurrentUser):
    issue = _load_issue(db, issue_id)
    ensure_hospital_access(user, issue.hospital_id, "Service issue")
    return issue


@issues_router.post("/{issue_id}/assign", response_model=IssueOut)
def assign_engineer(issue_id: int, payload: AssignEngineerRequest, db: DbSession, _: ManagerUser):
    # TODO(F5): validate the user is an active ENGINEER, set assigned_engineer_id and
    # visit_date, move OPEN -> ENGINEER_ASSIGNED (re-assignment allowed while not resolved),
    # and email the hospital the engineer's name, phone and visit date.
    raise NotImplementedFeature("F5", "Assigning an engineer is not available yet.")


@issues_router.post("/{issue_id}/status", response_model=IssueOut)
def update_issue_status(
    issue_id: int, payload: IssueStatusUpdate, db: DbSession, user: InternalUser
):
    issue = _load_issue(db, issue_id)
    after_sales.update_issue_status(db, issue, user, payload.status, payload.resolution_notes)
    db.commit()
    return _load_issue(db, issue_id)
