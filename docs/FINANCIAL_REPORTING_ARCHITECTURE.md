# Financial Reporting Architecture (ERP-G)

## 1. Deterministic Data Sources
All financial statements, ratios, and executive KPIs in `backend/app/services/reporting.py` are derived strictly from PostgreSQL `journals` (`status IN ('posted', 'reversed')`) and `journal_lines` (`functional_debit_paise`, `functional_credit_paise`) alongside operational subledgers (`payables`, `receivables`, `bank_statement_lines`, `approval_instances`, `tax_calculations`). Draft journals and LLM outputs are never included in financial balances.

## 2. Financial Statements
- **Balance Sheet (`compute_balance_sheet`):**
  - Current Assets (`1000–1499`), Non-Current Assets (`1500–1999`), Current Liabilities (`2000–2499`), Non-Current Liabilities (`2500–2999`), Equity (`3000–3999`).
  - Current-period Net Profit / (Loss) is dynamically computed from `income` and `expense` journals up to `as_of` and presented under Equity (`3999`), preventing double counting with Retained Earnings (`3100`).
  - Validates `total_assets_paise == total_liabilities_paise + total_equity_paise`.
- **Profit & Loss (`compute_profit_and_loss`):**
  - Revenue (`4xxx`), Direct Costs (`51xx`), Operating Expenses (`52xx–54xx`), Finance Costs (`55xx`), Tax Expense (`56xx`). Missing COGS or tax expense lines are never fabricated.
- **Direct-Method Cash Flow (`compute_cash_flow`):**
  - Tracks posted cash/bank movements (`11xx` and `BankAccount.gl_account_id`) across Operating, Investing, and Financing activities.
  - Internal cash-to-cash transfers (journals touching only cash accounts) are excluded from external cash flows (`excluded_internal_transfers_paise`).
  - Unclassified cash movements are surfaced explicitly in `unclassified_exceptions` and reconciled against GL cash balances.
- **Financial Ratios (`compute_financial_ratios`):**
  - Current Ratio, Quick Ratio, Working Capital, Gross/Net Profit Margins, DSO, and DPO computed via `Decimal` (`ROUND_HALF_UP`), returning `status: "unavailable"` when denominators are zero.
