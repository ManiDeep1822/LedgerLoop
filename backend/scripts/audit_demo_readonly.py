"""Sanitized demo ledger evidence; run with the restricted app role, never seeds."""

import json
from datetime import date

from sqlalchemy import text
from sqlmodel import Session

from app.core.database import engine
from app.core.tenant import set_tenant_context
from app.services.reporting import compute_balance_sheet, compute_cash_flow, compute_profit_and_loss


def main():
    output = {}
    with Session(engine) as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        for org in ("org-demo-acme-distribution-", "org-demo-acme-fy2627"):
            set_tenant_context(session, org)

            def rows(sql, tenant_id=org):
                return [
                    dict(row) for row in session.execute(text(sql), {"org": tenant_id}).mappings()
                ]

            evidence = {}
            evidence["balance_sheet"] = compute_balance_sheet(
                session, org_id=org, as_of=date(2026, 12, 16)
            )["primary"]
            evidence["profit_loss"] = compute_profit_and_loss(
                session, org_id=org, from_date=date(2026, 4, 1), to_date=date(2026, 12, 16)
            )["primary"]
            cash = compute_cash_flow(
                session, org_id=org, from_date=date(2026, 4, 1), to_date=date(2026, 12, 16)
            )
            evidence["cash_flow"] = {k: v for k, v in cash.items() if not isinstance(v, list)}
            evidence["journal_classes"] = rows("""
                SELECT j.journal_type,j.source_type,a.account_type,
                       count(distinct j.id) journals,
                       sum(l.functional_debit_paise-l.functional_credit_paise) net_debit_paise
                FROM journals j JOIN journal_lines l ON j.id=l.journal_id AND j.org_id=l.org_id
                JOIN accounts a ON a.id=l.account_id AND a.org_id=l.org_id
                WHERE j.org_id=:org AND j.status IN ('posted','reversed')
                GROUP BY 1,2,3 ORDER BY 1,2,3
            """)
            evidence["trial_balance"] = rows("""
                SELECT a.code,a.name,a.account_type,a.normal_balance,
                       sum(l.functional_debit_paise) debit_paise,
                       sum(l.functional_credit_paise) credit_paise
                FROM journals j JOIN journal_lines l ON j.id=l.journal_id AND j.org_id=l.org_id
                JOIN accounts a ON a.id=l.account_id AND a.org_id=l.org_id
                WHERE j.org_id=:org AND j.status IN ('posted','reversed')
                GROUP BY 1,2,3,4 ORDER BY 1
            """)
            evidence["memory_status"] = rows("""
                SELECT retention_status,supersession_status,count(*) count,
                       count(hindsight_operation_id) operation_ids
                FROM memory_events WHERE org_id=:org GROUP BY 1,2
            """)
            evidence["document_status"] = rows("""
                SELECT pipeline_status,scan_status,extraction_method,count(*) count
                FROM documents WHERE org_id=:org GROUP BY 1,2,3
            """)
            evidence["counts"] = {}
            tables = (
                session.execute(
                    text("""
                SELECT table_name FROM information_schema.columns
                WHERE table_schema='public' AND column_name='org_id' ORDER BY table_name
            """)
                )
                .scalars()
                .all()
            )
            for table in tables:
                if not table.replace("_", "").isalnum():
                    raise ValueError("Unexpected table identifier")
                evidence["counts"][table] = rows(
                    f'SELECT count(*) count FROM "{table}" WHERE org_id=:org'
                )[0]["count"]
            output[org] = evidence
    print(json.dumps(output, default=str, indent=2))


if __name__ == "__main__":
    main()
