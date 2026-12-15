from sqlalchemy import text
from sqlmodel import Session


def is_postgres_session(session: Session) -> bool:
    bind = session.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def set_tenant_context(session: Session, org_id: str) -> None:
    """
    Bind the active organization ID to the current PostgreSQL transaction
    via transaction-local set_config('app.current_org_id', :org_id, true).
    """
    if not org_id or not org_id.strip():
        raise ValueError("Cannot set empty tenant context.")
    if is_postgres_session(session):
        session.exec(
            text("SELECT set_config('app.current_org_id', :org_id, true)"),
            params={"org_id": org_id},
        )


def clear_tenant_context(session: Session) -> None:
    """Clear transaction-local tenant context cleanly (fail-closed)."""
    if is_postgres_session(session):
        session.exec(text("SELECT set_config('app.current_org_id', '', true)"))
