# Platform history pack (CSV zip)

Founder upload via **Admin Platform → import confirm** (optional `align_sales_to_yesterday`).

| File | Key columns |
|------|-------------|
| `expenses.csv` | `Service date`, `Expense id`, `Expense name`, `Expense KES`, `Quantity` (month fraction) |
| `ingredient_handovers.csv` | `Service date`, `Handover id`, `Issued by`, `Accepted by`, `Ingredient`, `Quantity`, `Unit` |
| `production_batches.csv` | `Service date`, `Batch id`, `Dish name`, `Portions` |
| `supplier_invoices.csv` | `Grn id`, `Supplier invoice id`, `Invoice date`, `Due date`, `Payment date` |
| `opening_receipts.csv` | `Received date`, `Grn id`, `Supplier`, `Ingredient`, `Accepted qty`, `Store unit` |
| `daily_store.csv` | `Service date`, `Ingredient`, `Closing qty`, `Unit` |
| `day_totals.csv` | `Service date`, `Cash counted KES`, `M-Pesa counted KES`, `Store spoilage KES`, `Spoiled qty` |

Headers are normalized to snake_case. Import is idempotent and does not move stock.