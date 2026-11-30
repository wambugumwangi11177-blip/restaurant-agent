# Platform history pack (CSV zip)

Founder upload via **Admin Platform → import confirm** (optional `align_sales_to_yesterday` on demo tenants).

Fixtures that mirror the Aviary export live in `backend/tests/fixtures/history_pack/`.

| File | Key columns |
|------|-------------|
| `expenses.csv` | `service_date`, `expense_id`, `expense_kes`, `quantity` (month fraction), `category`, `cost_group` |
| `ingredient_handovers.csv` | `service_date`, `batch_id`, `ingredient`, `raw_issued_qty`, `unit`, `issued_by`, `accepted_by` |
| `production_batches.csv` | `service_date`, `batch_id`, `offering`, `units_prepared` |
| `supplier_invoices.csv` | `grn_id`, `invoice_id`, `invoice_date`, `due_date`, `payment_date` |
| `opening_receipts.csv` | `received_date`, `grn_id`, `supplier`, `ingredient`, `accepted_qty`, `store_unit` |
| `daily_store.csv` | `service_date`, `ingredient`, `closing_qty`, `spoiled_qty`, `spoilage_kes`, `unit` |
| `day_totals.csv` | `service_date`, `gross_till_kes`, `store_spoilage_kes`, `discard_units` |

Headers are normalized to snake_case. Import is idempotent and does not move stock.