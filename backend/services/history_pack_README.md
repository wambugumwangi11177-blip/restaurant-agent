# Platform history pack (CSV zip)

Upload a `.zip` containing the seven CSV files below via **Admin Platform → import confirm** (same `align_sales_to_yesterday` flag as template imports). Re-importing the same pack is idempotent.

| File | Required columns |
|------|------------------|
| `expenses.csv` | `id`, `business_date`, `created_at`, `label`, `amount_kes` |
| `ingredient_handovers.csv` | `id`, `business_date`, `created_at`, `item_name`, `quantity`, `unit` (optional `from_zone`) |
| `production_batches.csv` | `id`, `business_date`, `created_at`, `batch_name`, `dish_name`, `portions` |
| `supplier_invoices.csv` | `id`, `grn_reference`, `invoice_reference`, `due_date`, `paid_date` |
| `opening_receipts.csv` | `grn_id`, `business_date`, `created_at`, `item_name`, `quantity`, `unit` |
| `daily_store.csv` | `business_date`, `created_at`, `item_name`, `quantity`, `unit`, `zone_name` |
| `day_totals.csv` | `business_date`, `created_at`, `cash_counted_kes`, `mpesa_counted_kes` (optional spoilage columns) |

Imported operational rows use `record_source=import`. They do not move current stock.