"""Build a minimal public fixture from the 60-day synthetic CSV export."""

import csv
import io
import sys
from pathlib import Path
from zipfile import ZipInfo, ZipFile, ZIP_LZMA

FIELDS = {
    "day_totals": "service_date gross_till_kes demo_inclusive_charge_reserve_kes model_operating_result_kes closing_store_value_kes",
    "till_lines": "service_date ticket_id time_eat sku batch_id paid_units free_units gross_till_kes tender channel packaging_kes tender_fee_kes",
    "expenses": "service_date category expense_kes",
    "menu": "sku offering section menu_price_kes source_doc source_page standard_food_kes",
    "recipes": "sku ingredient_id standard_prepared_qty standard_raw_qty unit",
    "ingredients": "item_id ingredient supplier_id recipe_unit buy_unit base_per_buy_unit order_increment",
    "suppliers": "supplier_id fictional_supplier delivery_cycle_days",
    "daily_store": "service_date ingredient_id raw_to_prep_qty spoiled_qty spoilage_kes closing_qty closing_value_kes",
    "production_batches": "service_date batch_id sku units_prepared paid_units free_units staff_units discarded_units ingredient_cost_kes food_on_paid_kes food_on_free_kes staff_food_kes discard_food_kes",
    "ingredient_handovers": "batch_id ingredient_id raw_issued_qty received_by_station_qty prep_trim_qty issued_food_kes invoice_or_water_bill",
    "supplier_invoices": "invoice_id invoice_date supplier due_date accepted_value_kes paid_kes open_payable_kes",
    "receiving": "received_date ingredient_id supplier_invoice_id accepted_qty rejected_qty supplier_price_kes",
}
if __name__ == "__main__":
    with ZipFile(sys.argv[1]) as src, ZipFile(
        Path(__file__).with_name("sample.zip"), "w", ZIP_LZMA, compresslevel=9
    ) as dest:
        for name, fields in FIELDS.items():
            rows = csv.DictReader(
                io.TextIOWrapper(src.open(name + ".csv"), encoding="utf-8-sig")
            )
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(fields.split())
            for row in rows:
                writer.writerow([row[k] for k in fields.split()])
            dest.writestr(
                ZipInfo(name + ".csv"), buf.getvalue(), compress_type=ZIP_LZMA
            )


def supplier_evidence(source):
    """Rebuild lead times from the original synthetic export, once per PO."""
    from datetime import date
    from statistics import median

    with ZipFile(source) as archive:
        def records(name):
            with archive.open(name + ".csv") as file:
                yield from csv.DictReader(io.TextIOWrapper(file, encoding="utf-8-sig"))

        suppliers = {r["item_id"]: r["supplier_id"] for r in records("ingredients")}
        orders = {}
        for row in records("receiving"):
            key = suppliers[row["ingredient_id"]]
            days = (date.fromisoformat(row["received_date"]) -
                    date.fromisoformat(row["po_date"])).days
            if days >= 0:
                orders.setdefault(key, {}).setdefault(row["po_id"], days)
        return {k: (len(v), median(v.values())) for k, v in sorted(orders.items())}
