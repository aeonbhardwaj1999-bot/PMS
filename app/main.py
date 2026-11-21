from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi import FastAPI


from app.api.routes import after_sales, auth, billing, catalog, hospitals, insights, logistics, orders, users
from app.core.config import settings

app = FastAPI(
    title=f"{settings.APP_NAME} API",
    description="Order, stock, dispatch, invoicing and after-sales tracking for hospital supplies.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

api = APIRouter(prefix="/api")
api.include_router(auth.router)
api.include_router(users.router)
api.include_router(hospitals.router)
api.include_router(catalog.manufacturers_router)
api.include_router(catalog.products_router)
api.include_router(orders.router)
api.include_router(logistics.shipments_router)
api.include_router(logistics.purchase_orders_router)
api.include_router(billing.invoices_router)
api.include_router(billing.payments_router)
api.include_router(after_sales.satisfaction_router)
api.include_router(after_sales.issues_router)
api.include_router(insights.dashboard_router)
api.include_router(insights.notifications_router)
api.include_router(insights.reports_router)
app.include_router(api)


@app.get("/api/health", tags=["health"])
def health():
    return {"status": "ok"}
