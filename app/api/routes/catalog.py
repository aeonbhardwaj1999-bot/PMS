from fastapi import APIRouter, status
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, DbSession, ManagerUser, PageParams
from app.api.pagination import paginate
from app.core.errors import bad_request, conflict, not_found
from app.models import Manufacturer, Product
from app.models.enums import ProductCategory
from app.schemas.catalog import (
    ManufacturerCreate,
    ManufacturerOut,
    ManufacturerUpdate,
    ProductCreate,
    ProductOut,
    ProductUpdate,
    StockAdjustment,
)
from app.schemas.common import Page

manufacturers_router = APIRouter(prefix="/manufacturers", tags=["manufacturers"])
products_router = APIRouter(prefix="/products", tags=["products"])


@manufacturers_router.get("", response_model=list[ManufacturerOut])
def list_manufacturers(db: DbSession, _: ManagerUser):
    return db.scalars(select(Manufacturer).order_by(Manufacturer.name)).all()


@manufacturers_router.post("", response_model=ManufacturerOut, status_code=status.HTTP_201_CREATED)
def create_manufacturer(payload: ManufacturerCreate, db: DbSession, _: ManagerUser):
    if db.scalar(select(Manufacturer).where(Manufacturer.name == payload.name)):
        raise conflict("A manufacturer with this name already exists")
    manufacturer = Manufacturer(**payload.model_dump())
    db.add(manufacturer)
    db.commit()
    db.refresh(manufacturer)
    return manufacturer


@manufacturers_router.patch("/{manufacturer_id}", response_model=ManufacturerOut)
def update_manufacturer(
    manufacturer_id: int, payload: ManufacturerUpdate, db: DbSession, _: ManagerUser
):
    manufacturer = db.get(Manufacturer, manufacturer_id)
    if manufacturer is None:
        raise not_found("Manufacturer")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(manufacturer, field, value)
    db.commit()
    db.refresh(manufacturer)
    return manufacturer


@products_router.get("", response_model=Page[ProductOut])
def list_products(
    db: DbSession,
    user: CurrentUser,
    paging: PageParams,
    search: str | None = None,
    category: ProductCategory | None = None,
    low_stock: bool = False,
    include_inactive: bool = False,
):
    stmt = select(Product).options(selectinload(Product.manufacturer)).order_by(Product.name)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(or_(Product.name.ilike(term), Product.sku.ilike(term)))
    if category:
        stmt = stmt.where(Product.category == category)
    if low_stock:
        stmt = stmt.where(~Product.is_imported, Product.stock_quantity <= Product.reorder_level)
    if not include_inactive:
        stmt = stmt.where(Product.is_active)
    return paginate(db, stmt, paging.page, paging.page_size)


@products_router.get("/options", response_model=list[ProductOut])
def product_options(db: DbSession, _: CurrentUser):
    """All orderable products, for the order form."""
    return db.scalars(
        select(Product)
        .options(selectinload(Product.manufacturer))
        .where(Product.is_active)
        .order_by(Product.category, Product.name)
    ).all()


def _check_manufacturer(db, manufacturer_id: int | None) -> None:
    if manufacturer_id is not None and db.get(Manufacturer, manufacturer_id) is None:
        raise bad_request("Manufacturer does not exist")


@products_router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(payload: ProductCreate, db: DbSession, _: ManagerUser):
    if db.scalar(select(Product).where(Product.sku == payload.sku)):
        raise conflict("A product with this SKU already exists")
    _check_manufacturer(db, payload.manufacturer_id)
    product = Product(**payload.model_dump())
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


@products_router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: int, db: DbSession, _: CurrentUser):
    product = db.get(Product, product_id)
    if product is None:
        raise not_found("Product")
    return product


@products_router.patch("/{product_id}", response_model=ProductOut)
def update_product(product_id: int, payload: ProductUpdate, db: DbSession, _: ManagerUser):
    product = db.get(Product, product_id)
    if product is None:
        raise not_found("Product")
    data = payload.model_dump(exclude_unset=True)
    if "manufacturer_id" in data:
        _check_manufacturer(db, data["manufacturer_id"])
    for field, value in data.items():
        setattr(product, field, value)
    db.commit()
    db.refresh(product)
    return product


@products_router.post("/{product_id}/adjust-stock", response_model=ProductOut)
def adjust_stock(product_id: int, payload: StockAdjustment, db: DbSession, _: ManagerUser):
    product = db.scalar(select(Product).where(Product.id == product_id).with_for_update())
    if product is None:
        raise not_found("Product")
    if payload.delta == 0:
        raise bad_request("Adjustment cannot be zero")
    if product.stock_quantity + payload.delta < 0:
        raise bad_request(f"Only {product.stock_quantity} unit(s) in stock")
    product.stock_quantity += payload.delta
    db.commit()
    db.refresh(product)
    return product
