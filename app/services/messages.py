"""Email subject/body templates. Each function returns a (subject, body) tuple."""

from app.core.config import settings
from app.models import (
    Invoice,
    Order,
    Payment,
    PurchaseOrder,
    SatisfactionReport,
    ServiceIssue,
    Shipment,
    ShipmentEvent,
)
from app.services.common import inr


def _signature() -> str:
    return (
        f"\n\nRegards,\n{settings.COMPANY_NAME}\n"
        f"{settings.COMPANY_EMAIL} | {settings.COMPANY_PHONE}"
    )


def _greeting(order: Order) -> str:
    return f"Dear {order.hospital.contact_person},\n\n"


def _humanize(value: str) -> str:
    return value.replace("_", " ").title()


def order_placed_hospital(order: Order) -> tuple[str, str]:
    return (
        f"Order {order.order_number} received",
        _greeting(order)
        + f"We have received your order {order.order_number} for {len(order.items)} item(s) "
        f"worth {inr(order.grand_total)} (incl. GST). Our team is verifying stock availability "
        "and will confirm the order along with the delivery timeline shortly." + _signature(),
    )


def order_placed_company(order: Order) -> tuple[str, str]:
    lines = "\n".join(f"  - {i.product.name} x {i.quantity}" for i in order.items)
    return (
        f"[New order] {order.order_number} from {order.hospital.name}",
        f"A new order has been placed by {order.hospital.name} ({order.hospital.city}).\n\n"
        f"Priority: {order.priority}\nItems:\n{lines}\n\nTotal: {inr(order.grand_total)}\n\n"
        "Please check stock and accept or reject the order.",
    )


def order_accepted(order: Order) -> tuple[str, str]:
    return (
        f"Order {order.order_number} accepted - expected delivery by "
        f"{order.expected_delivery_date:%d %b %Y}",
        _greeting(order)
        + f"Your order {order.order_number} has been accepted. Based on product availability the "
        f"delivery time is {order.delivery_window_min_days}-{order.delivery_window_max_days} days, "
        f"i.e. on or before {order.expected_delivery_date:%d %b %Y}. We will share tracking "
        "details as soon as the order is dispatched." + _signature(),
    )


def order_rejected(order: Order) -> tuple[str, str]:
    return (
        f"Order {order.order_number} could not be accepted",
        _greeting(order)
        + f"We regret that we are unable to accept order {order.order_number}.\n\n"
        f"Reason: {order.rejection_reason}" + _signature(),
    )


def order_processing(order: Order) -> tuple[str, str]:
    return (
        f"Order {order.order_number} is being processed",
        _greeting(order)
        + f"Your order {order.order_number} is now being processed by our team. Expected "
        f"delivery remains {order.expected_delivery_date:%d %b %Y}." + _signature(),
    )


def order_cancelled(order: Order) -> tuple[str, str]:
    return (
        f"Order {order.order_number} cancelled",
        _greeting(order)
        + f"Order {order.order_number} has been cancelled.\n\nReason: {order.cancellation_reason}"
        + _signature(),
    )


def order_dispatched(order: Order, shipment: Shipment) -> tuple[str, str]:
    if shipment.courier_name:
        how = f"via {shipment.courier_name}, tracking ID {shipment.tracking_number}"
    else:
        how = (
            f"by hand delivery through our representative {shipment.delivery_person}"
            + (f" ({shipment.delivery_person_phone})" if shipment.delivery_person_phone else "")
            + f", reference {shipment.tracking_number}"
        )
    return (
        f"Order {order.order_number} dispatched - tracking {shipment.tracking_number}",
        _greeting(order) + f"Your order {order.order_number} has been dispatched {how}. "
        "You will receive an email for every tracking update." + _signature(),
    )


def shipment_update(order: Order, shipment: Shipment, event: ShipmentEvent) -> tuple[str, str]:
    where = f" at {event.location}" if event.location else ""
    note = f"\n\nNote: {event.note}" if event.note else ""
    return (
        f"Tracking update for {order.order_number}: {_humanize(event.status)}",
        _greeting(order)
        + f"Shipment {shipment.tracking_number} for order {order.order_number} is now "
        f"'{_humanize(event.status)}'{where}.{note}" + _signature(),
    )


def satisfaction_request(order: Order, *, after_issue: bool = False) -> tuple[str, str]:
    intro = (
        "The issue reported on your order has been resolved by our engineer. "
        if after_issue
        else f"Your order {order.order_number} has been delivered. "
    )
    return (
        f"Satisfaction report for order {order.order_number}",
        _greeting(order) + intro + "Please confirm that the products are working satisfactorily "
        "by signing and stamping the attached satisfaction letter and emailing it back to us. "
        "If you face any problem with the products, simply reply to this email or report it "
        "on the portal and our engineer will visit you." + _signature(),
    )


def satisfaction_signed(report: SatisfactionReport) -> tuple[str, str]:
    return (
        f"[Satisfaction signed] {report.order.order_number} - {report.hospital.name}",
        f"{report.hospital.name} has signed the satisfaction report for order "
        f"{report.order.order_number}.\nSigned by: {report.signed_by_name}"
        + (f" ({report.signed_by_designation})" if report.signed_by_designation else "")
        + (f"\nRemarks: {report.remarks}" if report.remarks else ""),
    )


def order_completed(order: Order) -> tuple[str, str]:
    return (
        f"Order {order.order_number} closed - thank you",
        _greeting(order) + f"We have received the signed satisfaction report and full payment for "
        f"order {order.order_number}. The order is now closed. Thank you for your business."
        + _signature(),
    )


def invoice_issued(invoice: Invoice) -> tuple[str, str]:
    kind = "Proforma invoice" if invoice.type == "PROFORMA" else "Tax invoice"
    return (
        f"{kind} {invoice.invoice_number} for order {invoice.order.order_number}",
        _greeting(invoice.order)
        + f"Please find {kind.lower()} {invoice.invoice_number} for order "
        f"{invoice.order.order_number} amounting to {inr(invoice.grand_total)}.\n\n"
        f"Payment terms: within {invoice.payment_terms_days} days, i.e. on or before "
        f"{invoice.due_date:%d %b %Y}." + _signature(),
    )


def payment_due(invoice: Invoice) -> tuple[str, str]:
    return (
        f"Payment due for invoice {invoice.invoice_number}",
        _greeting(invoice.order)
        + f"Order {invoice.order.order_number} has been delivered. As per invoice "
        f"{invoice.invoice_number}, the payment of {inr(invoice.balance_due)} is due on or before "
        f"{invoice.due_date:%d %b %Y}." + _signature(),
    )


def payment_received(invoice: Invoice, payment: Payment) -> tuple[str, str]:
    balance = (
        "The invoice is now fully paid."
        if invoice.status == "PAID"
        else f"Balance outstanding: {inr(invoice.balance_due)}."
    )
    return (
        f"Payment received - {invoice.invoice_number}",
        _greeting(invoice.order)
        + f"We have received {inr(payment.amount)} via {payment.method}"
        + (f" (ref. {payment.reference_number})" if payment.reference_number else "")
        + f" against invoice {invoice.invoice_number}. {balance}" + _signature(),
    )


def import_update(po: PurchaseOrder, order: Order) -> tuple[str, str]:
    if po.status == "SHIPPED":
        text = (
            f"The equipment for your order {order.order_number} has been shipped by the "
            f"manufacturer from {po.manufacturer.country}"
            + (
                f" and is expected at our warehouse by {po.expected_arrival_date:%d %b %Y}"
                if po.expected_arrival_date
                else ""
            )
            + "."
        )
    else:
        text = (
            f"The equipment for your order {order.order_number} has arrived at our warehouse "
            "and will be dispatched to you shortly."
        )
    return (f"Import update for order {order.order_number}", _greeting(order) + text + _signature())


def issue_reported_company(issue: ServiceIssue) -> tuple[str, str]:
    return (
        f"[Service issue] {issue.issue_number} - {issue.hospital.name} ({issue.priority})",
        f"{issue.hospital.name} reported an issue on order {issue.order.order_number} via "
        f"{_humanize(issue.reported_via)}.\n\n{issue.title}\n{issue.description}\n\n"
        "Please assign an engineer.",
    )


def issue_acknowledged(issue: ServiceIssue) -> tuple[str, str]:
    return (
        f"We have registered your complaint {issue.issue_number}",
        _greeting(issue.order)
        + f"Your complaint '{issue.title}' on order {issue.order.order_number} is registered as "
        f"{issue.issue_number}. Our service team will contact you to schedule an engineer visit."
        + _signature(),
    )


def issue_status(issue: ServiceIssue) -> tuple[str, str]:
    extra = f"\n\nResolution: {issue.resolution_notes}" if issue.resolution_notes else ""
    return (
        f"Complaint {issue.issue_number}: {_humanize(issue.status)}",
        _greeting(issue.order)
        + f"The status of your complaint {issue.issue_number} ('{issue.title}') is now "
        f"'{_humanize(issue.status)}'.{extra}" + _signature(),
    )
