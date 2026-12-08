"""Selected-period reports from dated source rows in an owner-authorized restaurant."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
import zlib

from sqlalchemy import func
from models import HistoricalReportSource as Source, PlatformImportJob
from time_utils import utcnow

SOURCES = ("day_totals", "till_lines", "expenses", "daily_store", "receiving",
           "supplier_invoices", "production_batches", "daily_items", "ingredient_handovers")
# Each cost is stored as a positive source value. Deduct it once on presentation.
LINES = (
    ("gross_till_kes", "Paid till sales", 1, "till_lines"),
    ("demo_inclusive_charge_reserve_kes", "Modeled inclusive charge reserve", -1, "day_totals"),
    ("model_net_sales_kes", "Modeled net sales", 1, "day_totals"),
    ("paid_food_kes", "Food used on paid sales", -1, "production_batches"),
    ("promo_food_kes", "Food used on giveaways", -1, "production_batches"),
    ("staff_food_kes", "Staff meals", -1, "production_batches"),
    ("discard_food_kes", "Discarded prepared food", -1, "production_batches"),
    ("store_spoilage_kes", "Store spoilage", -1, "daily_store"),
    ("packaging_kes", "Packaging", -1, "till_lines"),
    ("payment_fees_kes", "Payment fees", -1, "till_lines"),
    ("shared_overhead_kes", "Shared overhead, including accrued payroll", -1, "expenses"),
    ("model_operating_result_kes", "Modeled operating result", 1, "day_totals"),
)


def capture(db, rid, tables, shift, date_for):
    """Freeze each CSV section by original service date, within the import transaction."""
    grouped = {}
    for source, rows in tables.items():
        by_date = defaultdict(list)
        for row in rows:
            day = date_for(row)
            if day is not None:
                by_date[day].append(row)
        grouped[source] = by_date
    days = set(grouped.get("day_totals", {}))
    if not days:
        return
    existing = {(r.service_date, r.source): (r.original_date, r.digest) for r in
                db.query(Source.service_date, Source.source, Source.original_date, Source.digest)
                .filter_by(restaurant_id=rid)}
    original_mappings = db.query(Source.original_date, Source.service_date).filter_by(
        restaurant_id=rid, source="day_totals").all()
    for original, effective in original_mappings:
        if original in days and original + (shift or timedelta()) != effective:
            raise ValueError(f"Original service date {original} already has a different alignment.")
    now = utcnow()
    for original in sorted(days):
        day = original + (shift or timedelta())
        for source, by_date in grouped.items():
            rows = by_date.get(original, [])
            data = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
            digest = hashlib.sha256(data).hexdigest()
            prior = existing.get((day, source))
            if prior:
                if prior != (original, digest):
                    raise ValueError(f"Conflicting historical evidence for {day} in {source}.csv")
                continue
            db.add(Source(restaurant_id=rid, service_date=day, original_date=original,
                          source=source, imported_at=now, digest=digest, row_count=len(rows),
                          records=zlib.compress(data)))


def records(source):
    return json.loads(zlib.decompress(source.records))


def cents(raw):
    try:
        amount = Decimal(raw)
        if amount.is_finite():
            return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, TypeError, ValueError):
        pass
    return None


def selected_dates(dates, period):
    if not period:
        return dates[-1:]
    return [d for d in dates if d.isoformat() == period or d.isoformat()[:7] == period]


def report(db, restaurant, period=None):
    from integration.inbox_models import PosSourceBinding
    base = db.query(Source).filter_by(restaurant_id=restaurant.id)
    available = base.filter_by(source="day_totals").with_entities(
        Source.service_date, Source.original_date).order_by(Source.service_date).all()
    dates = [r.service_date for r in available]
    days = selected_dates(dates, period)
    completed = db.query(func.max(PlatformImportJob.completed_at)).filter_by(
        restaurant_id=restaurant.id, import_kind="history_pack", status="done").scalar()
    result = dict(last_completed_import=completed, restaurant=restaurant.name, dates=dates, period=period or (dates[-1].isoformat() if dates else None),
                  first_original=min((r.original_date for r in available), default=None),
                  last_original=max((r.original_date for r in available), default=None),
                  days=len(days), last_import=base.with_entities(func.max(Source.imported_at)).scalar(),
                  pos_bound=db.query(PosSourceBinding.id).filter_by(restaurant_id=restaurant.id).first() is not None,
                  lines=[], sections=[], originals=[], operations=[], dishes=[], expense_groups=[])
    if not days:
        return result
    selected = base.filter(Source.service_date.in_(days))
    rows = []
    for batch in selected.filter_by(source="day_totals").order_by(Source.service_date):
        raw = records(batch)
        rows.append(raw[0] if len(raw) == 1 else {})
        result["originals"].append(batch.original_date)
    for key, label, sign, detail in LINES:
        values = [cents(row.get(key)) for row in rows]
        total = None if None in values else sign * sum(values)
        result["lines"].append(dict(field=key, label=label, cents=total, source=detail))
    summary_fields = [
        ("paid_units", "Paid units", "units", "till_lines"),
        ("free_units", "Complimentary units", "units", "production_batches"),
        ("staff_units", "Staff units", "units", "production_batches"),
        ("discard_units", "Discarded units", "units", "production_batches"),
        ("supplier_receipts_kes", "Supplier receipts", "KES", "receiving"),
        ("supplier_payments_kes", "Supplier payments in period", "KES", "day_totals"),
        ("closing_store_value_kes", "Closing stock on last selected day", "KES", "daily_store"),
    ]
    for field, label, unit, source in summary_fields:
        included = rows[-1:] if field == "closing_store_value_kes" else rows
        values = [cents(row.get(field)) for row in included]
        result["operations"].append(dict(field=field, label=label, unit=unit, source=source,
                                         hundredths=None if None in values else sum(values)))
    for source, group_key, amount_key, target in (
        ("till_lines", "offering", "gross_till_kes", "dishes"),
        ("expenses", "category", "expense_kes", "expense_groups"),
    ):
        groups = {}
        for batch in selected.filter_by(source=source):
            for entry in records(batch):
                name = entry.get(group_key) or "Unspecified"
                group = groups.setdefault(name, {"name": name, "cents": 0, "rows": 0})
                group["rows"] += 1
                amount = cents(entry.get(amount_key))
                if amount is None or group["cents"] is None:
                    group["cents"] = None
                else:
                    group["cents"] += amount
        result[target] = sorted(groups.values(), key=lambda g: (g["cents"] is None, -(g["cents"] or 0), g["name"]))
    for source, count, count_days in selected.with_entities(
        Source.source, func.sum(Source.row_count), func.count()).group_by(Source.source):
        result["sections"].append(dict(source=source, rows=int(count), days=count_days))
    return result


def details(db, rid, period, source, offset, limit, search=""):
    base = db.query(Source).filter_by(restaurant_id=rid, source=source)
    batches = base.with_entities(Source.service_date, Source.row_count).order_by(Source.service_date).all()
    days = set(selected_dates([b.service_date for b in batches], period))
    output = []
    total = 0
    needle = search.strip().casefold()
    if needle:
        for batch in base.filter(Source.service_date.in_(days)).order_by(Source.service_date):
            for row in records(batch):
                if any(needle in value.casefold() for value in row.values()):
                    if offset <= total < offset + limit:
                        output.append(row)
                    total += 1
        return {"rows": output, "total": total, "offset": offset}
    for day, size in batches:
        if day not in days:
            continue
        left = max(offset - total, 0)
        right = min(size, offset + limit - total)
        if left < right:
            batch = base.filter_by(service_date=day).one()
            output.extend(records(batch)[left:right])
        total += size
    return {"rows": output, "total": total, "offset": offset}
