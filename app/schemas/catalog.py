from decimal import Decimal

from pydantic import BaseModel, EmailStr, Field

from app.models.enums import ProductCategory
from app.schemas.common import Money, ORMModel


class ManufacturerBase(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    country: str = Field(min_length=2, max_length=80)
    contact_person: str | None = None
    email: EmailStr | None = None
    phone: str | None = None
    website: str | None = None


class ManufacturerCreate(ManufacturerBase):
    pass


class ManufacturerUpdate(BaseModel):
    name: str | None = None
    country: str | None = None
    contact_person: str | None = None
    email: EmailStr | None = None
    phone: str | None = None
    website: str | None = None
    is_active: bool | None = None


class ManufacturerOut(ORMModel):
    id: int
    name: str
    country: str
    contact_person: str | None
    email: str | None
    phone: str | None
    website: str | None
    is_active: bool


class ManufacturerRef(ORMModel):
    id: int
    name: str
    country: str


class ProductBase(BaseModel):
    sku: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=200)
    category: ProductCategory
    description: str | None = None
    brand: str | None = None
    hsn_code: str | None = Field(default=None, max_length=10)
    unit_price: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    gst_rate: Decimal = Field(default=Decimal("12"), ge=0, le=28)
    reorder_level: int = Field(default=0, ge=0)
    is_imported: bool = False
    lead_time_days: int = Field(default=7, ge=0, le=365)
    manufacturer_id: int | None = None


class ProductCreate(ProductBase):
    stock_quantity: int = Field(default=0, ge=0)


class ProductUpdate(BaseModel):
    name: str | None = None
    category: ProductCategory | None = None
    description: str | None = None
    brand: str | None = None
    hsn_code: str | None = None
    unit_price: Decimal | None = Field(default=None, gt=0)
    gst_rate: Decimal | None = Field(default=None, ge=0, le=28)
    reorder_level: int | None = Field(default=None, ge=0)
    is_imported: bool | None = None
    lead_time_days: int | None = Field(default=None, ge=0, le=365)
    manufacturer_id: int | None = None
    is_active: bool | None = None


class StockAdjustment(BaseModel):
    delta: int = Field(description="Positive to add stock, negative to remove")
    reason: str = Field(min_length=3, max_length=300)


class ProductOut(ORMModel):
    id: int
    sku: str
    name: str
    category: ProductCategory
    description: str | None
    brand: str | None
    hsn_code: str | None
    unit_price: Money
    gst_rate: Money
    stock_quantity: int
    reorder_level: int
    is_imported: bool
    lead_time_days: int
    manufacturer_id: int | None
    manufacturer: ManufacturerRef | None
    is_active: bool
    is_low_stock: bool = False


class ProductRef(ORMModel):
    id: int
    sku: str
    name: str
    category: ProductCategory
    is_imported: bool
