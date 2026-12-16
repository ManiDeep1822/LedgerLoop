# Financial Reporting Invariants (ERP-G)

1. **Posted-Only Reporting:** Only journals with `status IN ('posted', 'reversed')` enter Balance Sheet, P&L, Cash Flow, Ratios, and Executive Dashboard metrics. Draft journals are excluded.
2. **Reversal Preservation:** Both original reversed journals and their linked reversal journals are included so full audit history is preserved and net balances remain exact.
3. **Balance Sheet Equation:** Every Balance Sheet response asserts `total_assets_paise == total_liabilities_paise + total_equity_paise` (`equation_balanced == True`).
4. **No Retained Earnings Double Counting:** Net income is computed once from unclosed `income`/`expense` lines up to `as_of`.
5. **Internal Cash Transfer Exclusion & GL Reconciliation:** Cash-to-cash transfers are excluded from operating/investing/financing flows, and `opening_cash + net_movement == closing_cash == gl_cash_balance`.
6. **Zero-Denominator Safety:** Ratios never divide by zero or invent estimates; missing inputs return `value: null, status: "unavailable"`.
7. **Tenant & RBAC Enforcement:** All reporting endpoints and CSV exports enforce `get_tenant_session` (PostgreSQL RLS) and `require_roles(*ALL_ROLES)`.
