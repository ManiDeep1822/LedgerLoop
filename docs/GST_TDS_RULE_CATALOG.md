# LedgerLoop ERP-D — GST & TDS Rule Catalog

## 1. TDS Rules (1961 Act vs 2025 Act Section 393)

Regime selection uses `trigger_event_date = min(credit_date, payment_date)`.

| Category | 1961 Section (<= 2026-03-31, Form 26Q) | 2025 Section (>= 2026-04-01, Form 140) | TRACES Code | Ind/HUF Rate | Other Rate | Single / Annual Threshold |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Contractors | `194C` | `393(1)-T6(i)` | `1017` | `1.00%` | `2.00%` | ₹30,000 / ₹1,00,000 |
| Technical Services | `194J(a)` | `393(1)-FTS(Tech)` | `1021` | `2.00%` | `2.00%` | — / ₹30,000 |
| Professional Services | `194J(b)` | `393(1)-FTS(Prof)` | `1022` | `10.00%` | `10.00%` | — / ₹30,000 |
| Rent (Plant & Mach.) | `194I(a)` | `393(1)-T2(i)` | `1008` | `2.00%` | `2.00%` | — / ₹2,40,000 |
| Rent (Land & Bldg) | `194I(b)` | `393(1)-T2(ii)` | `1008` | `10.00%` | `10.00%` | — / ₹2,40,000 |
| Commission / Brokerage | `194H` | `393(1)-T1(ii)` | `1006` | `2.00%` | `2.00%` | — / ₹20,000 |
| Purchase of Goods | `194Q` | `393(1)-T8(ii)` | `1035` | `0.10%` | `0.10%` | — / ₹50,00,000 |

- **Missing / Invalid PAN:** `20.00%` (`2000 bps`).
- **Non-Residents (`195` / `393(2)`):** Marked `unsupported` pending DTAA specialist review.

## 2. Seeded HSN / SAC Classifications

| Type | Code | Description | GST Category | Rate | Cess | RCM | Blocked u/s 17(5) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| HSN | `8471` | IT hardware & data processing | `standard` | `18.00%` | `0%` | No | No |
| HSN | `4901` | Printed books | `exempt` | `0.00%` | `0%` | No | No |
| HSN | `2710` | Petroleum oils | `non_gst` | `0.00%` | `0%` | No | No |
| HSN | `8703` | Motor cars | `standard` | `28.00%` | `1%` | No | **Yes** |
| SAC | `998314` | IT design & software consulting | `standard` | `18.00%` | `0%` | No | No |
| SAC | `996511` | Goods Transport Agency (GTA) | `standard` | `5.00%` | `0%` | **Yes** | No |
| SAC | `998211` | Legal advisory services | `standard` | `18.00%` | `0%` | **Yes** | No |
| SAC | `996331` | Outdoor catering services | `standard` | `5.00%` | `0%` | No | **Yes** |
