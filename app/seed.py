"""Load realistic demo data.

    python -m app.seed            # only if the database has no users yet
    python -m app.seed --reset    # wipe all FMPMS tables first, then seed

Data is created through the service layer, so it follows the same rules
(and has the same known bugs) as data created from the UI.
"""

import argparse
import sys
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select, text

from app.core.security import hash_password
from app.db.base import utcnow
from app.db.session import SessionLocal
from app.models import Base, Hospital, Manufacturer, Order, Product, User
from app.models.enums import (
    DeliveryMethod,
    HospitalType,
    InvoiceType,
    IssuePriority,
    OrderPriority,
    PaymentMethod,
    ProductCategory,
    PurchaseOrderStatus,
    ReportedVia,
    ShipmentStatus,
    UserRole,
)
from app.schemas.order import DispatchRequest, OrderLineIn
from app.schemas.procurement import PurchaseOrderCreate, PurchaseOrderLineIn
from app.services import after_sales, invoicing, procurement
from app.services import orders as order_service

STAFF_USERS = [
    ("admin@fmmedical.example.com", "Aarav Mehta", UserRole.ADMIN, "Admin@123"),
    ("staff@fmmedical.example.com", "Priya Sharma", UserRole.STAFF, "Staff@123"),
    ("engineer@fmmedical.example.com", "Rahul Verma", UserRole.ENGINEER, "Engineer@123"),
    ("engineer2@fmmedical.example.com", "Imran Khan", UserRole.ENGINEER, "Engineer@123"),
]

HOSPITALS = [
    # name, type, contact, city, state, terms
    ("Shanti Multispeciality Hospital", HospitalType.HOSPITAL, "Dr. Neha Kapoor", "New Delhi", "Delhi", 15),
    ("Sunrise Heart Institute", HospitalType.HOSPITAL, "Mr. Vikram Rao", "Bengaluru", "Karnataka", 30),
    ("City Care Hospital", HospitalType.HOSPITAL, "Ms. Anjali Desai", "Pune", "Maharashtra", 15),
    ("Lotus Women & Child Care", HospitalType.PRIVATE_INSTITUTION, "Dr. Farah Siddiqui", "Lucknow", "Uttar Pradesh", 7),
    ("Green Valley Medical College", HospitalType.HOSPITAL, "Prof. S. Iyer", "Coimbatore", "Tamil Nadu", 30),
    ("Navjeevan Ortho Centre", HospitalType.PRIVATE_INSTITUTION, "Dr. Harpreet Gill", "Ludhiana", "Punjab", 15),
    ("Metro Neuro Sciences", HospitalType.HOSPITAL, "Mr. Arjun Nair", "Kochi", "Kerala", 15),
    ("Grace Eye Institute", HospitalType.CLINIC, "Dr. Maria D'Souza", "Panaji", "Goa", 7),
    ("Arogya Diagnostics", HospitalType.DIAGNOSTIC_CENTER, "Mr. Rohit Jain", "Jaipur", "Rajasthan", 15),
    ("Riverside Cancer Centre", HospitalType.HOSPITAL, "Dr. Kavita Menon", "Kolkata", "West Bengal", 30),
    ("Unity Surgical Clinic", HospitalType.CLINIC, "Dr. Sameer Patil", "Nagpur", "Maharashtra", 15),
    ("Himalaya Trauma Hospital", HospitalType.HOSPITAL, "Mr. Deepak Negi", "Dehradun", "Uttarakhand", 15),
]

MANUFACTURERS = [
    ("Rheinmed Surgical GmbH", "Germany", "Klaus Weber"),
    ("Milano Medicale S.p.A.", "Italy", "Giulia Romano"),
    ("Shenzhen Huamed Equipment Co.", "China", "Li Wei"),
    ("Hanbit Medical Co. Ltd.", "Korea", "Park Ji-ho"),
    ("Surgitech India Pvt. Ltd.", "India", "Manoj Kulkarni"),
]

# sku, name, category, price, gst, stock, reorder, imported, lead, manufacturer idx, hsn
PRODUCTS = [
    ("SU-ROBO-X4", "RoboSurg X4 Robotic Surgical System", ProductCategory.SURGICAL_UNIT, "125000000", "12", 0, 0, True, 60, 0, "9018"),
    ("SU-HYB-OT", "Hybrid Operation Theatre Integration Suite", ProductCategory.SURGICAL_UNIT, "48000000", "12", 0, 0, True, 50, 1, "9018"),
    ("SU-MRI-15T", "1.5T MRI Scanner", ProductCategory.SURGICAL_UNIT, "65000000", "12", 0, 0, True, 60, 3, "9018"),
    ("SU-CT-128", "128-Slice CT Scanner", ProductCategory.SURGICAL_UNIT, "32000000", "12", 0, 0, True, 45, 2, "9022"),
    ("SU-CATH-FP", "Cath Lab Flat-Panel Angiography System", ProductCategory.SURGICAL_UNIT, "57500000", "12", 0, 0, True, 60, 0, "9022"),
    ("EQ-ANS-900", "Anaesthesia Workstation AW-900", ProductCategory.EQUIPMENT, "1850000", "12", 3, 1, False, 10, 1, "9018"),
    ("EQ-ESU-400", "Electrosurgical Generator ESU-400", ProductCategory.EQUIPMENT, "425000", "12", 6, 2, False, 7, 3, "9018"),
    ("EQ-OTL-TWIN", "LED Surgical Light (Twin Dome)", ProductCategory.EQUIPMENT, "680000", "12", 4, 2, False, 10, 2, "9405"),
    ("EQ-PM-12", "Multi-para Patient Monitor 12-inch", ProductCategory.EQUIPMENT, "145000", "12", 15, 5, False, 5, 2, "9018"),
    ("EQ-OTT-EL", "Electric Operating Table", ProductCategory.EQUIPMENT, "950000", "12", 2, 2, False, 14, 4, "9402"),
    ("EQ-DEF-AED", "Biphasic Defibrillator with AED", ProductCategory.EQUIPMENT, "275000", "12", 1, 3, False, 7, 3, "9018"),
    ("IN-LAP-24", "Laparoscopic Instrument Set (24 pcs)", ProductCategory.INSTRUMENT, "340000", "12", 8, 3, False, 5, 0, "9018"),
    ("IN-GEN-SET", "General Surgery Instrument Set", ProductCategory.INSTRUMENT, "85000", "12", 20, 5, False, 3, 4, "9018"),
    ("IN-ORTH-DS", "Orthopaedic Power Drill & Saw System", ProductCategory.INSTRUMENT, "720000", "12", 3, 1, False, 7, 0, "9018"),
    ("IN-OPH-MSK", "Ophthalmic Micro-Surgery Kit", ProductCategory.INSTRUMENT, "110000", "12", 10, 3, False, 5, 1, "9018"),
    ("CN-STP-R12", "Linear Stapler Reloads (box of 12)", ProductCategory.CONSUMABLE, "36000", "18", 50, 15, False, 3, 4, "9018"),
]


def _slug(name: str) -> str:
    return "".join(c for c in name.lower().split()[0] if c.isalnum())


def reset(db) -> None:
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    db.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    db.commit()


def backdate(order: Order, days: int) -> None:
    """Spread an order's milestones over the past `days` so the demo data looks lived-in."""
    now = utcnow()
    created = now - timedelta(days=days)
    span = now - created
    accepted = created + min(timedelta(days=1), span * 0.1)
    processing = accepted + min(timedelta(hours=6), span * 0.05)
    dispatched = created + min(timedelta(days=4), span * 0.4)
    delivered = dispatched + min(timedelta(days=3), span * 0.2)

    completed = delivered + min(timedelta(days=8), (now - delivered) * 0.8)

    order.created_at = created
    milestones = {
        "PENDING": created, "ACCEPTED": accepted, "REJECTED": accepted,
        "PROCESSING": processing, "DISPATCHED": dispatched, "DELIVERED": delivered,
        "COMPLETED": completed,
    }
    if order.completed_at:
        order.completed_at = completed
    for entry in order.history:
        entry.created_at = milestones.get(entry.to_status, now)
    if order.accepted_at:
        order.accepted_at = accepted
        order.expected_delivery_date = accepted.date() + timedelta(days=order.delivery_window_max_days)
    if order.dispatched_at:
        order.dispatched_at = dispatched
    if order.delivered_at:
        order.delivered_at = delivered
    for shipment in order.shipments:
        shipment.dispatched_at = dispatched
        events = shipment.events
        for idx, event in enumerate(events):
            event.created_at = dispatched + (delivered - dispatched) * (idx / max(len(events) - 1, 1))
        if shipment.delivered_at:
            shipment.delivered_at = delivered
    report = order.satisfaction_report
    if report is not None:
        report.sent_at = delivered
        if report.signed_at:
            report.signed_at = delivered + min(timedelta(days=2), (now - delivered) * 0.5)
    if order.cancelled_at:
        order.cancelled_at = accepted + min(timedelta(days=2), span * 0.3)
        order.history[-1].created_at = order.cancelled_at


def seed(db) -> None:
    users = {}
    for email, name, role, password in STAFF_USERS:
        users[email] = User(
            email=email, full_name=name, role=role, hashed_password=hash_password(password),
            phone="+91 98100 0" + str(len(users) + 1000),
        )
        db.add(users[email])
    admin = users["admin@fmmedical.example.com"]
    staff = users["staff@fmmedical.example.com"]
    engineer = users["engineer@fmmedical.example.com"]

    hospitals: list[Hospital] = []
    for idx, (name, htype, contact, city, state, terms) in enumerate(HOSPITALS, start=1):
        slug = _slug(name)
        hospital = Hospital(
            name=name, type=htype, contact_person=contact,
            email=f"procurement@{slug}.example.com", phone=f"+91 99{idx:02d} 55 {1000 + idx}",
            gstin=f"{idx:02d}AAACH{1000 + idx}K1Z{idx % 10}", address_line=f"{idx * 7} Hospital Road",
            city=city, state=state, pincode=f"{110000 + idx * 1111}", default_payment_terms_days=terms,
        )
        db.add(hospital)
        hospitals.append(hospital)
    db.flush()
    for hospital in hospitals:
        hospital.code = f"HSP-{hospital.id:04d}"

    portal_users = {}
    for hospital in hospitals[:5]:
        email = f"portal@{_slug(hospital.name)}.example.com"
        portal_users[hospital.id] = User(
            email=email, full_name=f"{hospital.name.split()[0]} Procurement Desk",
            role=UserRole.HOSPITAL, hospital_id=hospital.id,
            hashed_password=hash_password("Hospital@123"),
        )
        db.add(portal_users[hospital.id])

    manufacturers = []
    for name, country, contact in MANUFACTURERS:
        m = Manufacturer(
            name=name, country=country, contact_person=contact,
            email=f"export@{_slug(name)}.example.com",
        )
        db.add(m)
        manufacturers.append(m)
    db.flush()

    products = {}
    for sku, name, cat, price, gst, stock, reorder, imported, lead, m_idx, hsn in PRODUCTS:
        products[sku] = Product(
            sku=sku, name=name, category=cat, unit_price=Decimal(price), gst_rate=Decimal(gst),
            stock_quantity=stock, reorder_level=reorder, is_imported=imported,
            lead_time_days=lead, manufacturer=manufacturers[m_idx], hsn_code=hsn,
            brand=manufacturers[m_idx].name.split()[0],
        )
        db.add(products[sku])
    db.flush()

    shanti, sunrise, citycare, lotus, greenvalley, navjeevan, metro, grace, arogya, riverside = hospitals[:10]

    def place(hospital, lines, by=None, priority=OrderPriority.NORMAL, po_ref=None, notes=None):
        return order_service.create_order(
            db, hospital=hospital, user=by or portal_users.get(hospital.id, staff),
            items=[OrderLineIn(product_id=products[sku].id, quantity=q) for sku, q in lines],
            priority=priority, po_reference=po_ref, notes=notes,
        )

    def courier(order, name, tracking, events=()):
        shipment = order_service.dispatch_order(
            db, order, staff,
            DispatchRequest(method=DeliveryMethod.COURIER, courier_name=name, tracking_number=tracking),
        )
        for status, location in events:
            order_service.add_shipment_event(db, shipment, staff, status, location, None)
        return shipment

    def by_hand(order, person, phone, events=()):
        shipment = order_service.dispatch_order(
            db, order, staff,
            DispatchRequest(
                method=DeliveryMethod.OFFICE_DELIVERY, delivery_person=person,
                delivery_person_phone=phone,
            ),
        )
        for status, location in events:
            order_service.add_shipment_event(db, shipment, staff, status, location, None)
        return shipment

    today = utcnow().date()

    # 1. New order waiting for stock check.
    o1 = place(shanti, [("EQ-PM-12", 4), ("EQ-ESU-400", 1)], po_ref="SMH/PUR/2026/118")
    backdate(o1, 1)

    # 2. Large import (Cath lab from Germany) - accepted, PO shipped, proforma raised.
    o2 = place(sunrise, [("SU-CATH-FP", 1), ("EQ-PM-12", 2)], priority=OrderPriority.URGENT,
               po_ref="SHI/CAPEX/26-27/04", notes="Installation in Cath Lab 2, ground floor.")
    order_service.accept_order(db, o2, staff, 30, 60, "Cath lab to be imported from Germany")
    po = procurement.create_purchase_order(
        db, staff,
        PurchaseOrderCreate(
            manufacturer_id=products["SU-CATH-FP"].manufacturer_id, order_id=o2.id, currency="EUR",
            expected_arrival_date=today + timedelta(days=24),
            items=[PurchaseOrderLineIn(product_id=products["SU-CATH-FP"].id, quantity=1, unit_cost=Decimal("520000"))],
            notes="CIF Nhava Sheva",
        ),
    )
    order_service.start_processing(db, o2, staff, "Import PO placed with manufacturer")
    procurement.update_purchase_order_status(db, po, PurchaseOrderStatus.CONFIRMED)
    procurement.update_purchase_order_status(db, po, PurchaseOrderStatus.SHIPPED)
    invoicing.create_invoice(db, o2, staff, InvoiceType.PROFORMA, 30, today - timedelta(days=12))
    backdate(o2, 14)

    # 3. In processing, everything in stock.
    o3 = place(citycare, [("IN-LAP-24", 2), ("EQ-OTL-TWIN", 1)])
    order_service.accept_order(db, o3, staff, 7, 15, None)
    order_service.start_processing(db, o3, staff, None)
    backdate(o3, 4)

    # 4. Dispatched by courier, in transit, tax invoice raised.
    o4 = place(lotus, [("IN-GEN-SET", 3), ("CN-STP-R12", 5)], by=staff)
    order_service.accept_order(db, o4, staff, 7, 15, None)
    invoicing.create_invoice(db, o4, staff, InvoiceType.TAX, 7, today - timedelta(days=3))
    courier(o4, "Blue Dart", "BD88123456701", [(ShipmentStatus.IN_TRANSIT, "Kanpur hub")])
    backdate(o4, 6)

    # 5. Delivered by office boy, satisfaction pending, tax invoice due.
    o5 = place(greenvalley, [("EQ-ANS-900", 1), ("EQ-PM-12", 3)])
    order_service.accept_order(db, o5, staff, 7, 15, None)
    order_service.start_processing(db, o5, staff, None)
    invoicing.create_invoice(db, o5, staff, InvoiceType.TAX, 15, today - timedelta(days=9))
    by_hand(o5, "Sunil Kumar", "+91 98111 22334", [(ShipmentStatus.DELIVERED, "Green Valley stores")])
    backdate(o5, 12)

    # 6. Delivered, hospital reported a problem -> engineer visit needed.
    o6 = place(navjeevan, [("IN-ORTH-DS", 1), ("EQ-OTT-EL", 1)], by=staff)
    order_service.accept_order(db, o6, staff, 7, 15, None)
    invoicing.create_invoice(db, o6, staff, InvoiceType.TAX, 15, today - timedelta(days=8))
    courier(o6, "DTDC", "D7766554433", [
        (ShipmentStatus.IN_TRANSIT, "Ambala"), (ShipmentStatus.OUT_FOR_DELIVERY, "Ludhiana"),
        (ShipmentStatus.DELIVERED, "Ludhiana"),
    ])
    after_sales.create_issue(
        db, o6, staff, title="Operating table hydraulic tilt not holding position",
        description="Table drifts back to flat after Trendelenburg tilt. Reported by OT in-charge "
        "to our office boy during delivery.",
        product_id=products["EQ-OTT-EL"].id, reported_via=ReportedVia.OFFICE_VISIT,
        priority=IssuePriority.HIGH,
    )
    backdate(o6, 10)

    # 7. Fully completed: delivered, signed, paid. Invoice was due weeks ago.
    o7 = place(metro, [("EQ-ESU-400", 2), ("IN-GEN-SET", 2)], by=staff)
    order_service.accept_order(db, o7, staff, 7, 15, None)
    inv7 = invoicing.create_invoice(db, o7, staff, InvoiceType.TAX, 15, today - timedelta(days=45))
    courier(o7, "Blue Dart", "BD88123400099", [(ShipmentStatus.DELIVERED, "Kochi")])
    after_sales.sign_report(db, o7.satisfaction_report, staff, "Mr. Arjun Nair", "Biomedical Head", "All units working fine")
    invoicing.record_payment(db, inv7, staff, inv7.grand_total, PaymentMethod.NEFT,
                             today - timedelta(days=35), "UTR2026091234567")
    backdate(o7, 50)

    # 8. Cancelled after acceptance.
    o8 = place(grace, [("IN-OPH-MSK", 2)], by=staff)
    order_service.accept_order(db, o8, staff, 7, 15, None)
    order_service.cancel_order(db, o8, staff, "Hospital postponed purchase to next financial year")
    backdate(o8, 20)

    # 9. Rejected.
    o9 = place(arogya, [("SU-MRI-15T", 1)], by=staff)
    order_service.reject_order(db, o9, staff, "Site is not MRI-ready (no RF shielding); please re-order after site preparation")
    backdate(o9, 18)

    # 10. Delivered, part-payment received, satisfaction pending.
    o10 = place(riverside, [("EQ-DEF-AED", 1), ("IN-LAP-24", 1)], by=staff)
    order_service.accept_order(db, o10, staff, 7, 15, None)
    inv10 = invoicing.create_invoice(db, o10, staff, InvoiceType.TAX, 30, today - timedelta(days=16))
    courier(o10, "Delhivery", "DLV5512340987", [(ShipmentStatus.DELIVERED, "Kolkata")])
    invoicing.record_payment(db, inv10, staff, Decimal("200000.00"), PaymentMethod.RTGS,
                             today - timedelta(days=5), "RTGS-RIV-77812", "Advance part payment")
    backdate(o10, 20)

    # 11. Overdue: delivered weeks ago, invoice still unpaid.
    o11 = place(shanti, [("IN-GEN-SET", 4), ("CN-STP-R12", 10)])
    order_service.accept_order(db, o11, staff, 7, 15, None)
    invoicing.create_invoice(db, o11, staff, InvoiceType.TAX, 15, today - timedelta(days=40))
    by_hand(o11, "Sunil Kumar", "+91 98111 22334", [(ShipmentStatus.DELIVERED, "Shanti main stores")])
    after_sales.sign_report(db, o11.satisfaction_report, portal_users[shanti.id], "Dr. Neha Kapoor", "Medical Superintendent", None)
    backdate(o11, 42)

    # 12. Another pending order from the portal.
    o12 = place(citycare, [("SU-HYB-OT", 1)], priority=OrderPriority.URGENT,
                notes="New OT block commissioning in Q1. Need site survey.")
    backdate(o12, 0)

    db.commit()
    print(f"Seeded {len(hospitals)} hospitals, {len(products)} products, 12 orders.")
    print("\nLogins:")
    for email, name, role, password in STAFF_USERS:
        print(f"  {role:<9} {email:<38} {password}")
    for user in portal_users.values():
        print(f"  HOSPITAL  {user.email:<38} Hospital@123")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="truncate all FMPMS tables first")
    args = parser.parse_args()
    db = SessionLocal()
    try:
        if args.reset:
            reset(db)
        elif db.scalar(select(func.count()).select_from(User)):
            sys.exit("Database already has data. Re-run with --reset to wipe and reseed.")
        seed(db)
    finally:
        db.close()


if __name__ == "__main__":
    main()
