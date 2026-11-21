from decimal import Decimal

from fastapi import APIRouter, status
from sqlalchemy import func, or_, select

from app.api.deps import CurrentUser, DbSession, InternalUser, ManagerUser, PageParams, ensure_hospital_access
from app.api.routes.users import create_user_record
from app.core.errors import not_found
from app.models import Hospital, Invoice, Order, User
from app.models.enums import InvoiceStatus, OrderStatus, UserRole
from app.schemas.common import Page
from app.schemas.hospital import (
    HospitalCreate,
    HospitalDetail,
    HospitalOption,
    HospitalOut,
    HospitalStats,
    HospitalUpdate,
    PortalUserCreate,
)
from app.schemas.user import UserCreate, UserOut

router = APIRouter(prefix="/hospitals", tags=["hospitals"])

CLOSED_ORDER_STATUSES = (OrderStatus.COMPLETED, OrderStatus.CANCELLED, OrderStatus.REJECTED)


@router.get("", response_model=Page[HospitalOut])
def list_hospitals(
    db: DbSession,
    _: InternalUser,
    paging: PageParams,
    search: str | None = None,
    is_active: bool | None = None,
):
    stmt = select(Hospital).order_by(Hospital.name)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(Hospital.name.ilike(term), Hospital.city.ilike(term), Hospital.code.ilike(term))
        )
    if is_active is not None:
        stmt = stmt.where(Hospital.is_active == is_active)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    items = db.scalars(stmt.offset((paging.page - 1 )* paging.page_size).limit(paging.page_size)).all()
    return {"items": items, "total": total, "page": paging.page, "page_size": paging.page_size}


@router.get("/options", response_model=list[HospitalOption])
def hospital_options(db: DbSession, _: InternalUser):
    """Lightweight list for dropdowns."""
    return db.scalars(select(Hospital).where(Hospital.is_active).order_by(Hospital.name)).all()


@router.post("", response_model=HospitalOut, status_code=status.HTTP_201_CREATED)
def create_hospital(payload: HospitalCreate, db: DbSession, _: ManagerUser):
    hospital = Hospital(**payload.model_dump(exclude={"portal_user"}))
    hospital.email = hospital.email.lower()
    db.add(hospital)
    db.flush()
    hospital.code = f"HSP-{hospital.id:04d}"
    if payload.portal_user:
        _add_portal_user(db, hospital, payload.portal_user)
    db.commit()
    db.refresh(hospital)
    return hospital


def _stats(db, hospital_id: int) -> HospitalStats:
    total_orders = db.scalar(select(func.count()).where(Order.hospital_id == hospital_id)) or 0
    open_orders = db.scalar(
        select(func.count()).where(
            Order.hospital_id == hospital_id, Order.status.not_in(CLOSED_ORDER_STATUSES)
        )
    ) or 0
    billed, outstanding = db.execute(
        select(
            func.coalesce(func.sum(Invoice.grand_total), 0),
            func.coalesce(func.sum(Invoice.grand_total - Invoice.amount_paid), 0),
        ).where(
            Invoice.hospital_id == hospital_id,
            Invoice.status != InvoiceStatus.CANCELLED,
        )
    ).one()
    return HospitalStats(
        total_orders=total_orders,
        open_orders=open_orders,
        total_billed=Decimal(billed),
        outstanding_amount=Decimal(outstanding),
    )


@router.get("/{hospital_id}", response_model=HospitalDetail)
def get_hospital(hospital_id: int, db: DbSession, user: CurrentUser):
    ensure_hospital_access(user, hospital_id, "Hospital")
    hospital = db.get(Hospital, hospital_id)
    if hospital is None:
        raise not_found("Hospital")
    return HospitalDetail.model_validate(
        {**HospitalOut.model_validate(hospital).model_dump(), "stats": _stats(db, hospital_id)}
    )


@router.patch("/{hospital_id}", response_model=HospitalOut)
def update_hospital(hospital_id: int, payload: HospitalUpdate, db: DbSession, _: ManagerUser):
    hospital = db.get(Hospital, hospital_id)
    if hospital is None:
        raise not_found("Hospital")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(hospital, field, value)
    db.commit()
    db.refresh(hospital)
    return hospital


@router.get("/{hospital_id}/users", response_model=list[UserOut])
def list_portal_users(hospital_id: int, db: DbSession, _: InternalUser):
    return db.scalars(
        select(User).where(User.hospital_id == hospital_id).order_by(User.full_name)
    ).all()


def _add_portal_user(db, hospital: Hospital, payload: PortalUserCreate) -> User:
    return create_user_record(
        db,
        UserCreate(
            email=payload.email,
            full_name=payload.full_name,
            phone=payload.phone,
            password=payload.password,
            role=UserRole.HOSPITAL,
            hospital_id=hospital.id,
        ),
    )


@router.post("/{hospital_id}/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def add_portal_user(hospital_id: int, payload: PortalUserCreate, db: DbSession, _: ManagerUser):
    hospital = db.get(Hospital, hospital_id)
    if hospital is None:
        raise not_found("Hospital")
    user = _add_portal_user(db, hospital, payload)
    db.commit()
    db.refresh(user)
    return user
