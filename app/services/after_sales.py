"""Satisfaction letters and service complaints after delivery."""

from sqlalchemy.orm import Session

from app.core.errors import bad_request, conflict
from app.db.base import utcnow
from app.models import Order, SatisfactionReport, ServiceIssue, User
from app.models.enums import (
    IssuePriority,
    IssueStatus,
    NotificationCategory,
    OrderStatus,
    ReportedVia,
    SatisfactionStatus,
)
from app.services import messages
from app.services.common import make_number
from app.services.notifications import notify_company, notify_hospital
from app.services.orders import try_complete_order

ISSUE_TRANSITIONS: dict[IssueStatus, set[IssueStatus]] = {
    IssueStatus.OPEN: {IssueStatus.ENGINEER_ASSIGNED, IssueStatus.IN_PROGRESS, IssueStatus.CLOSED},
    IssueStatus.ENGINEER_ASSIGNED: {IssueStatus.IN_PROGRESS, IssueStatus.RESOLVED},
    IssueStatus.IN_PROGRESS: {IssueStatus.RESOLVED},
    IssueStatus.RESOLVED: {IssueStatus.CLOSED, IssueStatus.IN_PROGRESS},
    IssueStatus.CLOSED: set(),
}

ISSUE_ALLOWED_ORDER_STATUSES = (
    OrderStatus.DISPATCHED,
    OrderStatus.DELIVERED,
    OrderStatus.COMPLETED,
)


def create_issue(
    db: Session,
    order: Order,
    user: User,
    *,
    title: str,
    description: str,
    product_id: int | None = None,
    reported_via: ReportedVia = ReportedVia.PORTAL,
    priority: IssuePriority = IssuePriority.MEDIUM,
) -> ServiceIssue:
    if order.status not in ISSUE_ALLOWED_ORDER_STATUSES:
        raise conflict("Issues can only be reported for dispatched or delivered orders")
    if product_id is not None and product_id not in {i.product_id for i in order.items}:
        raise bad_request("The selected product is not part of this order")

    issue = ServiceIssue(
        order=order,
        hospital_id=order.hospital_id,
        product_id=product_id,
        title=title,
        description=description,
        reported_via=reported_via,
        priority=priority,
        status=IssueStatus.OPEN,
        reported_by=user,
    )
    db.add(issue)
    db.flush()
    issue.issue_number = make_number("SR", issue.id)

    report = order.satisfaction_report
    if report is not None and report.status == SatisfactionStatus.PENDING_SIGNATURE:
        report.status = SatisfactionStatus.ISSUE_REPORTED

    notify_company(
        db, messages.issue_reported_company(issue), NotificationCategory.ISSUE_UPDATE,
        "issue", issue.id,
    )
    notify_hospital(
        db, order.hospital, messages.issue_acknowledged(issue), NotificationCategory.ISSUE_UPDATE,
        "issue", issue.id,
    )
    return issue


def update_issue_status(
    db: Session, issue: ServiceIssue, user: User, new_status: IssueStatus,
    resolution_notes: str | None,
) -> ServiceIssue:
    if new_status not in ISSUE_TRANSITIONS[issue.status]:
        raise conflict(f"Issue cannot move from {issue.status} to {new_status}")
    if new_status == IssueStatus.RESOLVED and not (resolution_notes or issue.resolution_notes):
        raise bad_request("Resolution notes are required to resolve an issue")

    issue.status = new_status
    if resolution_notes:
        issue.resolution_notes = resolution_notes
    if new_status == IssueStatus.RESOLVED:
        issue.resolved_at = utcnow()
    elif new_status == IssueStatus.IN_PROGRESS:
        issue.resolved_at = None

    notify_hospital(
        db, issue.order.hospital, messages.issue_status(issue), NotificationCategory.ISSUE_UPDATE,
        "issue", issue.id,
    )
    if new_status in (IssueStatus.RESOLVED, IssueStatus.CLOSED):
        _resend_letter_if_all_resolved(db, issue.order)
    return issue


def _resend_letter_if_all_resolved(db: Session, order: Order) -> None:
    report = order.satisfaction_report
    if report is None or report.status != SatisfactionStatus.ISSUE_REPORTED:
        return
    if any(i.is_open for i in order.issues):
        return
    report.status = SatisfactionStatus.PENDING_SIGNATURE
    report.sent_at = utcnow()
    notify_hospital(
        db, order.hospital, messages.satisfaction_request(order, after_issue=True),
        NotificationCategory.SATISFACTION_REQUEST, "satisfaction_report", report.id,
    )


def sign_report(
    db: Session,
    report: SatisfactionReport,
    user: User,
    signed_by_name: str,
    signed_by_designation: str | None,
    remarks: str | None,
) -> SatisfactionReport:
    if report.status == SatisfactionStatus.SIGNED:
        raise conflict("Satisfaction report is already signed")
    if any(i.is_open for i in report.order.issues):
        raise conflict("Resolve all open service issues before the report can be signed")

    report.status = SatisfactionStatus.SIGNED
    report.signed_at = utcnow()
    report.signed_by_name = signed_by_name
    report.signed_by_designation = signed_by_designation
    report.remarks = remarks
    notify_company(
        db, messages.satisfaction_signed(report), NotificationCategory.SATISFACTION_SIGNED,
        "satisfaction_report", report.id,
    )
    try_complete_order(db, report.order, user)
    return report


def resend_report(db: Session, report: SatisfactionReport) -> SatisfactionReport:
    if report.status == SatisfactionStatus.SIGNED:
        raise conflict("Satisfaction report is already signed")
    report.sent_at = utcnow()
    notify_hospital(
        db, report.order.hospital, messages.satisfaction_request(report.order),
        NotificationCategory.SATISFACTION_REQUEST, "satisfaction_report", report.id,
    )
    return report
