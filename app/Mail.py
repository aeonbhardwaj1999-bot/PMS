from datetime import date
from decimal import Decimal
from fastapi_mail import ConnectionConfig, FastMail, MessageSchema, MessageType
from app.core.config import settings


conf = ConnectionConfig(
    MAIL_USERNAME=settings.SMTP_USERNAME.strip(),
    MAIL_PASSWORD=settings.SMTP_PASSWORD.replace(" ", "").strip(),
    MAIL_FROM=(settings.SMTP_FROM or settings.SMTP_USERNAME).strip(),
    MAIL_PORT=465,
    MAIL_SERVER="smtp.gmail.com",
    MAIL_FROM_NAME="Madhu Bhardwaj Work",
    MAIL_STARTTLS=False,
    MAIL_SSL_TLS=True,
    USE_CREDENTIALS=True,
    VALIDATE_CERTS=True,
)

async def send_overdue_reminder_email(
    recipient_email: str,
    hospital_name: str,
    invoice_number: str,
    amount_due: Decimal,
    due_date:date,
) -> None:
    html = f"""<p>Hi, Your payment is overdue, please make the payment !</p> """

    message = MessageSchema(
        subject="Payment Reminder: Invoice {invoice_number} (Due {due_date.isoformat",
        recipients=[recipient_email],
        body=html,
        subtype=MessageType.html)

    fm = FastMail(conf)
    await fm.send_message(message)




