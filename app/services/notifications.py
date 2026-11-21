from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Hospital, Notification
from app.models.enums import EmailStatus, NotificationCategory


def queue_email(
    db: Session,
    *,
    recipient: str,
    subject: str,
    body: str,
    category: NotificationCategory,
    hospital_id: int | None = None,
    related_type: str | None = None,
    related_id: int | None = None,
) -> Notification:
    """Write an email to the outbox. Delivery is handled separately (see feature F6)."""
    notification = Notification(
        hospital_id=hospital_id,
        recipient_email=recipient,
        subject=subject,
        body=body,
        category=category,
        related_type=related_type,
        related_id=related_id,
        status=EmailStatus.QUEUED,
    )
    db.add(notification)
    return notification


def notify_hospital(
    db: Session,
    hospital: Hospital,
    message: tuple[str, str],
    category: NotificationCategory,
    related_type: str | None = None,
    related_id: int | None = None,
) -> Notification:
    subject, body = message
    return queue_email(
        db,
        recipient=hospital.email,
        subject=subject,
        body=body,
        category=category,
        hospital_id=hospital.id,
        related_type=related_type,
        related_id=related_id,
    )


def notify_company(
    db: Session,
    message: tuple[str, str],
    category: NotificationCategory,
    related_type: str | None = None,
    related_id: int | None = None,
) -> Notification:
    subject, body = message
    return queue_email(
        db,
        recipient=settings.COMPANY_EMAIL,
        subject=subject,
        body=body,
        category=category,
        related_type=related_type,
        related_id=related_id,
    )
