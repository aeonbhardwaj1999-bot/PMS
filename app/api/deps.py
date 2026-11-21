from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import forbidden, not_found
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User
from app.models.enums import UserRole

bearer_scheme = HTTPBearer(auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]

INTERNAL_ROLES = (UserRole.ADMIN, UserRole.STAFF, UserRole.ENGINEER)
MANAGER_ROLES = (UserRole.ADMIN, UserRole.STAFF)


def get_current_user(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


def require_roles(*roles: UserRole):
    def checker(user: Annotated[User, Depends(get_current_user)]) -> User:
        if user.role not in roles:
            raise forbidden()
        return user

    return checker


CurrentUser = Annotated[User, Depends(get_current_user)]
InternalUser = Annotated[User, Depends(require_roles(*INTERNAL_ROLES))]
ManagerUser = Annotated[User, Depends(require_roles(*MANAGER_ROLES))]
AdminUser = Annotated[User, Depends(require_roles(UserRole.ADMIN))]


def is_hospital_user(user: User) -> bool:
    return user.role == UserRole.HOSPITAL


def ensure_hospital_access(user: User, hospital_id: int, entity: str = "Record") -> None:
    """Hospital users may only see their own records. We answer 404 rather than 403
    so that record ids belonging to other hospitals are not disclosed."""
    if is_hospital_user(user) and user.hospital_id != hospital_id:
        raise not_found(entity)


class Pagination:
    def __init__(
        self,
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ):
        self.page = page
        self.page_size = page_size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


PageParams = Annotated[Pagination, Depends()]
