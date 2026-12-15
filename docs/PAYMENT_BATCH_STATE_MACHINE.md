# LedgerLoop ERP-E — Payment Batch State Machine

```
draft ──(submit)──▶ pending_authorization ──(authorize: checker != maker + MFA)──▶ authorized
  │                                                                                  │
  └──(cancel: releases PaymentReservations)──▶ cancelled                             ▼ (export CSV)
                                                                                 exported
                                                                                     │
         ┌────────────(all items failed: releases reservations)──────────────────────┼──(partial settle)──▶ partially_settled
         ▼                                                                           ▼                         │
       failed                                                              settlement_pending ──(all settled)──┴──▶ settled
```

- **Export ≠ Settlement:** `POST /api/v1/payments/{id}/export` generates a `generic_csv_demo` file with SHA-256 checksum and `export_version` (warning on repeat exports), moving the batch to `exported` and invoices to `settlement_pending`, without altering `Payable.settled_paise` or `outstanding_paise`.
- **Verified Settlement:** `POST /api/v1/payments/{id}/settlements` requires UTR reference and settlement date, posts `DR 2100 AP / CR 1100 Cash & Bank` via ERP-C `post_source_event`, releases `PaymentReservation`, and updates `Payable` & `PaymentBatch` status.
- **Multiple Partial Payments:** `payment_allocations` has NO permanent `UNIQUE(invoice_id)` or `UNIQUE(payable_id)` constraint, allowing multiple legitimate partial tranches up to `outstanding_paise - reserved_paise` under `SELECT ... FOR UPDATE`.
