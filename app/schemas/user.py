from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.models.enums import UserRole
from app.schemas.common import ORMModel


class HospitalRef(ORMModel):
    id: int
    code: str | None
    name: str


class UserOut(ORMModel):
    id: int
    email: str
    full_name: str
    phone: str | None
    role: UserRole
    hospital_id: int | None
    hospital: HospitalRef | None = None
    is_active: bool
    created_at: datetime


class UserBrief(ORMModel):
    id: int
    full_name: str
    email: str
    role: UserRole


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=30)
    password: str = Field(min_length=8, max_length=72)
    role: UserRole
    hospital_id: int | None = None


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=30)
    is_active: bool | None = None


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=72)
