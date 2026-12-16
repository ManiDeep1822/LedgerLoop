import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from sqlmodel import Session

from app.api.routes.accounting import router as accounting_router
from app.api.routes.approvals import router as approvals_router
from app.api.routes.auth import router as auth_router
from app.api.routes.banking import router as banking_router
from app.api.routes.customers import router as customers_router
from app.api.routes.documents import router as documents_router
from app.api.routes.evaluation import router as evaluation_router
from app.api.routes.exceptions import router as exceptions_router
from app.api.routes.health import router as health_router
from app.api.routes.intelligence import router as intelligence_router
from app.api.routes.invoices import router as invoices_router
from app.api.routes.memory import router as memory_router
from app.api.routes.operations import router as operations_router
from app.api.routes.orgs import router as orgs_router
from app.api.routes.payables import router as payables_router
from app.api.routes.payments import router as payments_router
from app.api.routes.procurement import router as procurement_router
from app.api.routes.receivables import router as receivables_router
from app.api.routes.reconciliation import router as reconciliation_router
from app.api.routes.reporting import router as reporting_router
from app.api.routes.tax import router as tax_router
from app.api.routes.vendors import router as vendors_router
from app.core.config import get_settings
from app.core.database import engine, init_db
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.services.seed import seed_demo_data


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    settings = get_settings()
    if settings.database_url.startswith("sqlite"):
        init_db()
        if settings.app_env == "development":
            with Session(engine) as session:
                seed_demo_data(session)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="LedgerLoop API",
        version="0.1.0",
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/v1/docs",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    if settings.trusted_host_list:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_host_list)

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):
        request.state.request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    register_exception_handlers(app)
    app.include_router(health_router, prefix="/api/v1")
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(orgs_router, prefix="/api/v1")
    app.include_router(exceptions_router, prefix="/api/v1")
    app.include_router(memory_router, prefix="/api/v1")
    app.include_router(evaluation_router, prefix="/api/v1")
    app.include_router(vendors_router, prefix="/api/v1")
    app.include_router(procurement_router, prefix="/api/v1")
    app.include_router(invoices_router, prefix="/api/v1")
    app.include_router(documents_router, prefix="/api/v1")
    app.include_router(accounting_router, prefix="/api/v1")
    app.include_router(tax_router, prefix="/api/v1")
    app.include_router(approvals_router, prefix="/api/v1")
    app.include_router(payables_router, prefix="/api/v1")
    app.include_router(payments_router, prefix="/api/v1")
    app.include_router(customers_router, prefix="/api/v1")
    app.include_router(receivables_router, prefix="/api/v1")
    app.include_router(banking_router, prefix="/api/v1")
    app.include_router(reconciliation_router, prefix="/api/v1")
    app.include_router(reporting_router, prefix="/api/v1")
    app.include_router(intelligence_router, prefix="/api/v1")
    app.include_router(operations_router, prefix="/api/v1")
    return app


app = create_app()
