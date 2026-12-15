# LedgerLoop — Product Overview

**Target Persona:** Accounts Payable Lead at **Acme Distribution** (mid-market Indian distributor).  
**Category:** Decision-Support Platform for Accounts Payable Exception Resolution (not a bank, ERP, or payment processor).

## Core Capabilities
1. **Exception Queue (`/exceptions`):** Dense financial table with Indian INR `tabular-nums`, deterministic `Variance` column, URL-synced search/filters, sorting, status tabs, and synthetic case creation.
2. **Case Review (`/exceptions/:id`):** 65/35 desktop layout (responsive down to `390px` mobile) featuring 3-way Invoice/PO/GRN comparison, deterministic findings, policy checks, Memory `OFF`/`ON` comparison, expandable Hindsight evidence, `Accept`/`Correct`/`Escalate` actions, and live outbox sync status.
3. **Learning Lab (`/learning-lab`):** Isolated Memory ON vs. OFF evaluation runner with per-round accuracy chart and paired prediction table.
4. **Overview, Memory Explorer & Activity (`/overview`, `/memory`, `/activity`):** Derived KPIs, direct Hindsight recall search separated from local SQLite outbox records, and chronological audit timeline.
