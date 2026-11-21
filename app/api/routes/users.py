from fastapi import APIRouter, status
from sqlalchemy import func, select

from app.api.deps import AdminUser, DbSession, InternalUser
from app.core.errors import bad_request, conflict, not_found
from app.core.security import hash_password
from app.models import Hospital, User
from app.models.enums import UserRole
from app.schemas.user import UserCreate, UserOut, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserOut])
def list_users(
    db: DbSession, _: InternalUser, role: UserRole | None = None, hospital_id: int | None = None
):
    stmt = select(User).order_by(User.role, User.full_name)
    if role:
        stmt = stmt.where(User.role == role)
    if hospital_id:
        stmt = stmt.where(User.hospital_id == hospital_id)
    return db.scalars(stmt).all()


def create_user_record(db, payload: UserCreate) -> User:
    if db.scalar(select(User).where(func.lower(User.email) == payload.email.lower())):
        raise conflict("A user with this email already exists")
    if payload.role == UserRole.HOSPITAL:
        if payload.hospital_id is None or db.get(Hospital, payload.hospital_id) is None:
            raise bad_request("Hospital users must be linked to an existing hospital")
    elif payload.hospital_id is not None:
        raise bad_request("Only hospital users can be linked to a hospital")
    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name,
        phone=payload.phone,
        hashed_password=hash_password(payload.password),
        role=payload.role,
        hospital_id=payload.hospital_id,
    )
    db.add(user)
    return user


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(payload: UserCreate, db: DbSession, _: AdminUser):
    user = create_user_record(db, payload)
    db.commit()
    db.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: int, payload: UserUpdate, db: DbSession, admin: AdminUser):
    user = db.get(User, user_id)
    if user is None:
        raise not_found("User")
    if user.id == admin.id and payload.is_active is False:
        raise bad_request("You cannot deactivate your own account")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user
