from datetime import datetime

from pydantic import BaseModel

from app.models.enums import EmailStatus, NotificationCategory
from app.schemas.common import ORMModel


class NotificationOut(ORMModel):
    id: int
    hospital_id: int | None
    recipient_email: str
    subject: str
    body: str
    category: NotificationCategory
    related_type: str | None
    related_id: int | None
    status: EmailStatus
    error: str | None
    attempts: int
    sent_at: datetime | None
    created_at: datetime


class DispatchResult(BaseModel):
    """Response contract for POST /notifications/dispatch (feature F6)."""

    attempted: int
    sent: int
    failed: int
