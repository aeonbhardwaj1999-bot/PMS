from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.models.enums import HospitalType
from app.schemas.common import Money, ORMModel


class HospitalBase(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    type: HospitalType = HospitalType.HOSPITAL
    contact_person: str = Field(min_length=2, max_length=150)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=30)
    gstin: str | None = Field(default=None, max_length=15)
    address_line: str | None = Field(default=None, max_length=300)
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    pincode: str | None = Field(default=None, max_length=10)
    default_payment_terms_days: int = Field(default=15, ge=0, le=180)


class PortalUserCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    phone: str | None = None


class HospitalCreate(HospitalBase):
    portal_user: PortalUserCreate | None = None


class HospitalUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    type: HospitalType | None = None
    contact_person: str | None = None
    email: EmailStr | None = None
    phone: str | None = None
    gstin: str | None = None
    address_line: str | None = None
    city: str | None = None
    state: str | None = None
    pincode: str | None = None
    default_payment_terms_days: int | None = Field(default=None, ge=0, le=180)
    is_active: bool | None = None


class HospitalOut(ORMModel):
    id: int
    code: str | None
    name: str
    type: HospitalType
    contact_person: str
    email: str
    phone: str | None
    gstin: str | None
    address_line: str | None
    city: str
    state: str
    pincode: str | None
    default_payment_terms_days: int
    is_active: bool
    created_at: datetime


class HospitalStats(BaseModel):
    total_orders: int
    open_orders: int
    total_billed: Money
    outstanding_amount: Money


class HospitalDetail(HospitalOut):
    stats: HospitalStats


class HospitalOption(ORMModel):
    id: int
    name: str
    city: str
    default_payment_terms_days: int
