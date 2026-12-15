"""ERP-A multi-tenant auth, RBAC, and fail-closed PostgreSQL RLS foundation.

Revision ID: 0001_erp_a
Revises:
Create Date: 2026-12-16
"""

from sqlmodel import SQLModel

from alembic import op
from app.models import entities  # noqa: F401

revision = "0001_erp_a"
down_revision = None
branch_labels = None
depends_on = None

TENANT_TABLES = [
    "vendors",
    "purchase_orders",
    "po_items",
    "goods_receipt_notes",
    "grn_items",
    "invoices",
    "invoice_items",
    "policies",
    "reviewers",
    "exception_cases",
    "proposals",
    "decisions",
    "memory_operations",
    "audit_events",
    "evaluation_runs",
    "evaluation_results",
]


def upgrade() -> None:
    bind = op.get_bind()
    SQLModel.metadata.create_all(bind)

    if bind.dialect.name == "postgresql":
        for table in TENANT_TABLES:
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(
                f"""
                CREATE POLICY tenant_isolation_{table} ON {table}
                USING (
                    current_setting('app.current_org_id', true) IS NOT NULL
                    AND current_setting('app.current_org_id', true) <> ''
                    AND org_id = current_setting('app.current_org_id', true)
                )
                WITH CHECK (
                    current_setting('app.current_org_id', true) IS NOT NULL
                    AND current_setting('app.current_org_id', true) <> ''
                    AND org_id = current_setting('app.current_org_id', true)
                )
                """
            )
        op.execute(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ledgerloop_app"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in TENANT_TABLES:
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON {table}")
    SQLModel.metadata.drop_all(bind)
