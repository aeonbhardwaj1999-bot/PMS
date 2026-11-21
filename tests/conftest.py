import os

# Tests run against an in-memory SQLite database, never the real Postgres instance.
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["SECRET_KEY"] = "test-secret-key-with-enough-length-for-hs256"

from decimal import Decimal  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Hospital, Manufacturer, Product, User  # noqa: E402
from app.models.enums import ProductCategory, UserRole  # noqa: E402

PASSWORD = "Password@123"


@pytest.fixture()
def db():
    Base.metadata.create_all(engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)


@pytest.fixture()
def data(db):
    """A minimal company + two hospitals + a few products."""
    h1 = Hospital(
        name="Alpha Hospital", contact_person="Dr A", email="alpha@alpha.example.com",
        city="Delhi", state="Delhi", default_payment_terms_days=15,
    )
    h2 = Hospital(
        name="Beta Hospital", contact_person="Dr B", email="beta@beta.example.com",
        city="Pune", state="Maharashtra", default_payment_terms_days=30,
    )
    maker = Manufacturer(name="Rheinmed", country="Germany")
    db.add_all([h1, h2, maker])
    db.flush()

    users = {
        "admin": User(email="admin@fm.example.com", full_name="Admin", role=UserRole.ADMIN),
        "staff": User(email="staff@fm.example.com", full_name="Staff", role=UserRole.STAFF),
        "engineer": User(email="eng@fm.example.com", full_name="Eng", role=UserRole.ENGINEER),
        "alpha": User(email="desk@alpha.example.com", full_name="Alpha Desk", role=UserRole.HOSPITAL, hospital_id=h1.id),
        "beta": User(email="desk@beta.example.com", full_name="Beta Desk", role=UserRole.HOSPITAL, hospital_id=h2.id),
    }
    for user in users.values():
        user.hashed_password = hash_password(PASSWORD)
        db.add(user)

    products = {
        "monitor": Product(
            sku="EQ-PM", name="Patient Monitor", category=ProductCategory.EQUIPMENT,
            unit_price=Decimal("100000"), gst_rate=Decimal("12"), stock_quantity=10, reorder_level=2,
        ),
        "kit": Product(
            sku="IN-KIT", name="Instrument Kit", category=ProductCategory.INSTRUMENT,
            unit_price=Decimal("5000"), gst_rate=Decimal("12"), stock_quantity=50, reorder_level=5,
        ),
        "mri": Product(
            sku="SU-MRI", name="MRI Scanner", category=ProductCategory.SURGICAL_UNIT,
            unit_price=Decimal("60000000"), gst_rate=Decimal("12"), stock_quantity=0,
            is_imported=True, lead_time_days=60, manufacturer=maker,
        ),
    }
    db.add_all(products.values())
    db.commit()
    return {"hospitals": (h1, h2), "users": users, "products": products, "manufacturer": maker}


@pytest.fixture()
def client(db):
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def auth(client, data):
    """auth('staff') -> Authorization headers for that seeded user."""
    cache: dict[str, dict] = {}

    def _headers(who: str) -> dict:
        if who not in cache:
            email = data["users"][who].email
            r = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
            assert r.status_code == 200, r.text
            cache[who] = {"Authorization": f"Bearer {r.json()['access_token']}"}
        return cache[who]

    return _headers
