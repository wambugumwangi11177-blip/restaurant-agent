"""Founder-only history pack (CSV zip) — provenance rows, no stock moves.

Column layout matches the Aviary demo pack README:
  id, business_date, created_at (ISO or YYYY-MM-DD), plus per-file fields.
"""
from __future__ import annotations

import csv
import io
import zipfile
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

import models
from operations_workbook import _as_date, _kes_to_cents, _nairobi_to_utc, _number, _text
from services import history_report
from services.history_import_context import HistoryImportContext

NAIROBI = ZoneInfo("Africa/Nairobi")

HISTORY_CSV_FILES = frozenset(
    {
        "expenses.csv",
        "ingredient_handovers.csv",
        "production_batches.csv",
        "supplier_invoices.csv",
        "opening_receipts.csv",
        "daily_store.csv",
        "day_totals.csv",
    }
)

IMPORT_PHOTO_KEY = "import/no-photo"
IMPORT_PHOTO_TYPE = "text/plain"


def is_history_pack(filename: str, data: bytes) -> bool:
    name = (filename or "").lower()
    if name.endswith(".zip"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = {n.split("/")[-1].lower() for n in zf.namelist() if not n.endswith("/")}
                return bool(names & HISTORY_CSV_FILES)
        except zipfile.BadZipFile:
            return False
    return False


def extract_history_csvs(data: bytes) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for info in zf.infolist():
            base = info.filename.split("/")[-1].lower()
            if base in HISTORY_CSV_FILES or base.removesuffix(".csv") in history_report.SOURCES and base.endswith(".csv"):
                out[base] = zf.read(info)
    if not out:
        raise ValueError("Zip has no history CSV files (expenses.csv, day_totals.csv, …).")
    return out


def _parse_csv_table(data: bytes) -> list[dict[str, str]]:
    text = data.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return []
    rows: list[dict[str, str]] = []
    for raw in reader:
        row = {(_text(k).lower().replace(" ", "_")): _text(v) for k, v in raw.items() if k}
        if any(row.values()):
            rows.append(row)
    return rows


def _field(row: dict[str, str], *candidates: str) -> str:
    for key in candidates:
        k = key.lower()
        if k in row and row[k]:
            return row[k]
    return ""


def _service_date(row: dict[str, str]) -> date | None:
    return _as_date(
        _field(
            row,
            "service_date",
            "business_date",
            "received_date",
            "invoice_date",
            "date",
            "day",
        )
    )


def _event_timestamp(row: dict[str, str], service: date | None) -> datetime:
    for key in ("created_at", "timestamp", "payment_date", "received_date", "invoice_date", "recorded_at"):
        raw = _field(row, key)
        if not raw:
            continue
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                return _nairobi_to_utc(dt.date(), dt.time())
            return dt.astimezone(timezone.utc).replace(tzinfo=None)
        except ValueError:
            day = _as_date(raw)
            if day:
                return _nairobi_to_utc(day, time(12, 0))
    if service:
        return _nairobi_to_utc(service, time(12, 0))
    raise ValueError("service_date or a row date required")


def _business_date(row: dict[str, str]) -> date | None:
    return _service_date(row)


IMPORT_FILE_ORDER = (
    "opening_receipts.csv",
    "supplier_invoices.csv",
    "expenses.csv",
    "ingredient_handovers.csv",
    "production_batches.csv",
    "daily_store.csv",
    "day_totals.csv",
)


def _natural_key(row: dict[str, str], fallback_parts: list[str]) -> str:
    rid = _field(row, "id", "row_id", "external_id", "key")
    if rid:
        return rid.lower()
    return "|".join(p.lower() for p in fallback_parts if p)


def _blank_summary() -> dict[str, dict]:
    return {name.replace(".csv", ""): {"inserted": 0, "skipped": 0, "failed": []} for name in HISTORY_CSV_FILES}


def preview_history_pack(data: bytes) -> dict:
    files = extract_history_csvs(data)
    counts = {name: len(_parse_csv_table(blob)) for name, blob in sorted(files.items())}
    return {"kind": "history_pack", "files": counts, "total_rows": sum(counts.values())}


def _biz(ctx: HistoryImportContext, row: dict[str, str]) -> date | None:
    raw = _service_date(row)
    return ctx.shifted(raw) if raw else None


def _created(ctx: HistoryImportContext, row: dict[str, str]) -> datetime:
    """One shift pass: build timestamp from raw CSV dates, then apply align delta."""
    raw_biz = _service_date(row)
    return ctx.shifted_dt(_event_timestamp(row, raw_biz))


def _shifted_calendar(
    ctx: HistoryImportContext, row: dict[str, str], *field_names: str
) -> date | None:
    raw = _as_date(_field(row, *field_names))
    return ctx.shifted(raw) if raw else None


def _shifted_instant(
    ctx: HistoryImportContext, row: dict[str, str], *field_names: str, default_time: time = time(12, 0)
) -> datetime | None:
    raw = _as_date(_field(row, *field_names))
    if raw is None:
        return None
    return ctx.shifted_dt(_nairobi_to_utc(raw, default_time))


def apply_history_pack(
    db: Session,
    restaurant_id: int,
    user: models.User,
    files: dict[str, bytes],
    *,
    day_shift: timedelta | None = None,
) -> dict:
    ctx = HistoryImportContext.build(db, restaurant_id, user, day_shift=day_shift)
    summary = _blank_summary()
    ordered = [name for name in IMPORT_FILE_ORDER if name in files]
    tables = {}

    for fname in ordered:
        blob = files[fname]
        sheet = fname.replace(".csv", "")
        part = summary[sheet]
        try:
            rows = _parse_csv_table(blob)
        except Exception as exc:
            part["failed"].append({"row": 0, "error": str(exc)})
            continue
        if sheet in history_report.SOURCES:
            tables[sheet] = rows
        if sheet == "expenses":
            _import_expenses(ctx, rows, part)
        elif sheet == "ingredient_handovers":
            _import_handovers(ctx, rows, part)
        elif sheet == "production_batches":
            _import_production(ctx, rows, part)
        elif sheet == "supplier_invoices":
            _import_invoices(ctx, rows, part)
        elif sheet == "opening_receipts":
            _import_opening_receipts(ctx, rows, part)
        elif sheet == "daily_store":
            _import_daily_store(ctx, rows, part)
        elif sheet == "day_totals":
            _import_day_totals(ctx, rows, part)
        ctx.flush_new_items()
        ctx.flush_pending_keys()
    for source in history_report.SOURCES:
        filename = source + ".csv"
        if filename in files and source not in tables:
            tables[source] = _parse_csv_table(files[filename])
    history_report.capture(db, restaurant_id, tables, day_shift, _service_date)
    db.flush()
    if day_shift and day_shift.days:
        summary["_meta"] = {"date_shift_days": day_shift.days}
    return summary


def _import_expenses(ctx: HistoryImportContext, rows: list[dict[str, str]], part: dict) -> None:
    pending: list[models.RestaurantExpense] = []
    for offset, row in enumerate(rows, start=2):
        try:
            biz = _biz(ctx, row)
            if not biz:
                raise ValueError("service_date required")
            key = _natural_key(
                row,
                [biz.isoformat(), _field(row, "expense_id", "expense_name"), _field(row, "expense_kes")],
            )
            if ctx.key_taken("history_expenses", key):
                part["skipped"] += 1
                continue
            # A supplied line total already includes its quantity / month fraction.
            kes = _number(_field(row, "expense_kes", "amount_kes", "expense_amount_kes"))
            if kes is None:
                rate = _number(_field(row, "rate_kes"))
                quantity = _number(_field(row, "quantity", "month_fraction", "qty"))
                if rate is None or quantity is None:
                    raise ValueError("expense total or rate and quantity required")
                kes = rate * quantity
            amount = _kes_to_cents(kes)
            created = _created(ctx, row)
            pending.append(
                models.RestaurantExpense(
                    restaurant_id=ctx.restaurant_id,
                    business_date=biz,
                    label=_field(row, "expense_id", "code", "expense_name", "label", "description")
                    or "Expense",
                    amount_cents=amount or 0,
                    category=_field(row, "category", "cost_group", "type"),
                    record_source="import",
                    user_id=ctx.user.id,
                    created_at=created,
                )
            )
            ctx.mark("history_expenses", key)
            part["inserted"] += 1
        except Exception as exc:
            part["failed"].append({"row": offset, "error": str(exc)})
    if pending:
        ctx.db.add_all(pending)


def _import_handovers(ctx: HistoryImportContext, rows: list[dict[str, str]], part: dict) -> None:
    if ctx.restaurant is None:
        raise ValueError("Restaurant not found")
    grouped: dict[str, list[tuple[int, dict[str, str]]]] = defaultdict(list)
    for offset, row in enumerate(rows, start=2):
        hid = _field(row, "batch_id", "handover_id", "issue_note", "id") or f"row-{offset}"
        grouped[hid].append((offset, row))

    line_buffer: list[models.KitchenHandoverLine] = []
    for hid, lines in grouped.items():
        key = hid.lower()
        if ctx.key_taken("history_handovers", key):
            part["skipped"] += 1
            continue
        first = lines[0][1]
        biz = _biz(ctx, first)
        created = _created(ctx, first)
        issued = _field(first, "issued_by", "received by", "issued_by_name")
        accepted = _field(first, "accepted_by", "accepted_by_name", "chef_name")
        issuer = ctx.staff_by_name(issued) if issued else None
        chef = ctx.chef_by_name(accepted) if accepted else None
        handover = models.KitchenHandover(
            restaurant_id=ctx.restaurant_id,
            created_by_user_id=issuer.id if issuer else ctx.user.id,
            chef_id=chef.id if chef else None,
            photo_storage_key=None,
            photo_content_type=None,
            created_at=created,
            record_source="import",
            import_issued_by=issued if issued and not issuer else None,
            import_accepted_by=accepted if accepted and not chef else None,
        )
        ctx.db.add(handover)
        ctx.db.flush()
        for _offset, row in lines:
            item_name = _field(row, "ingredient", "ingredient_id", "item_name", "ingredient_name")
            qty = _number(
                _field(row, "raw_issued_qty", "received_by_station_qty", "quantity", "qty")
            )
            if not item_name or qty is None:
                continue
            item = ctx.get_or_create_item(item_name, _field(row, "unit"))
            ctx.flush_new_items()
            line_buffer.append(
                models.KitchenHandoverLine(
                    handover_id=handover.id,
                    inventory_item_id=item.id,
                    item_name=item_name,
                    quantity=qty,
                    unit=_field(row, "unit") or (item.unit if item else ""),
                    from_zone=_field(row, "from_zone", "zone", "station") or "Main store",
                )
            )
        ctx.mark("history_handovers", key)
        part["inserted"] += 1
    if line_buffer:
        ctx.flush_new_items()
        ctx.db.add_all(line_buffer)


def _import_production(ctx: HistoryImportContext, rows: list[dict[str, str]], part: dict) -> None:
    pending: list[models.KitchenProductionBatch] = []
    for offset, row in enumerate(rows, start=2):
        try:
            biz = _biz(ctx, row)
            if not biz:
                raise ValueError("service_date required")
            key = _natural_key(
                row,
                [
                    biz.isoformat(),
                    _field(row, "batch_id", "batch_name", "batch"),
                    _field(row, "dish_name", "dish", "menu offering"),
                ],
            )
            if ctx.key_taken("history_production", key):
                part["skipped"] += 1
                continue
            portions = _number(_field(row, "units_prepared", "portions", "quantity", "qty")) or 0.0
            created = _created(ctx, row)
            pending.append(
                models.KitchenProductionBatch(
                    restaurant_id=ctx.restaurant_id,
                    business_date=biz,
                    batch_name=_field(row, "batch_id", "batch_name", "batch"),
                    dish_name=_field(row, "offering", "dish_name", "dish", "menu offering"),
                    portions=portions,
                    notes=_field(row, "issued_note", "notes", "first_till_line"),
                    record_source="import",
                    created_by_user_id=ctx.user.id,
                    created_at=created,
                )
            )
            ctx.mark("history_production", key)
            part["inserted"] += 1
        except Exception as exc:
            part["failed"].append({"row": offset, "error": str(exc)})
    if pending:
        ctx.db.add_all(pending)


def _import_invoices(ctx: HistoryImportContext, rows: list[dict[str, str]], part: dict) -> None:
    for offset, row in enumerate(rows, start=2):
        try:
            grn = _field(row, "grn_reference", "grn_id", "grn")
            inv = _field(row, "invoice_id", "supplier_invoice_id", "invoice_reference", "invoice")
            key = _natural_key(row, [grn, inv])
            if ctx.key_taken("history_invoices", key):
                part["skipped"] += 1
                continue
            receipt = ctx.find_receipt(grn)
            if receipt is None:
                raise ValueError(f"No GRN matching {grn!r}")
            if inv:
                receipt.invoice_reference = inv
            inv_instant = _shifted_instant(
                ctx, row, "invoice_date", "invoice_date", "issued_date", default_time=time(9, 0)
            )
            if inv_instant and not receipt.received_at:
                receipt.received_at = inv_instant
            due = _shifted_calendar(ctx, row, "due_date", "invoice_due", "due_on", "credit days")
            if due:
                receipt.invoice_due_on = due
            paid_instant = _shifted_instant(
                ctx, row, "payment_date", "paid_date", "paid_at", "invoice_paid", default_time=time(17, 0)
            )
            if paid_instant:
                receipt.invoice_paid_at = paid_instant
            for field, attribute in (("invoice_face_kes", "invoice_face_cents"), ("paid_kes", "invoice_paid_cents"),
                                     ("open_payable_kes", "invoice_open_cents")):
                value = _number(_field(row, field))
                if value is not None:
                    setattr(receipt, attribute, int(round(value * 100)))
            ctx.mark("history_invoices", key)
            part["inserted"] += 1
        except Exception as exc:
            part["failed"].append({"row": offset, "error": str(exc)})


def _import_opening_receipts(ctx: HistoryImportContext, rows: list[dict[str, str]], part: dict) -> None:
    grouped: dict[str, list[tuple[int, dict[str, str]]]] = defaultdict(list)
    for offset, row in enumerate(rows, start=2):
        grn = _field(row, "grn_id", "grn_reference", "grn") or f"row-{offset}"
        grouped[grn].append((offset, row))

    line_buffer: list[models.DeliveryReceiptLine] = []
    for grn_id, lines in grouped.items():
        key = grn_id.lower()
        if ctx.key_taken("history_opening_receipts", key):
            part["skipped"] += 1
            continue
        if ctx.find_receipt(grn_id):
            ctx.mark("history_opening_receipts", key)
            part["skipped"] += 1
            continue
        first = lines[0][1]
        raw_biz = _service_date(first) or _as_date(_field(first, "received_date"))
        biz = ctx.shifted(raw_biz)
        received_at = _created(ctx, first)
        supplier = ctx.supplier_by_name(_field(first, "supplier", "supplier_name"))
        receipt = models.DeliveryReceipt(
            restaurant_id=ctx.restaurant_id,
            supplier_id=supplier.id if supplier else None,
            received_by_user_id=ctx.user.id,
            received_at=received_at,
            notes=grn_id,
            grn_reference=grn_id,
            status="keyed",
            record_source="import",
        )
        ctx.db.add(receipt)
        ctx.db.flush()
        ctx.register_receipt(receipt)
        for _offset, row in lines:
            item_name = _field(row, "ingredient", "ingredient_id", "item_name", "ingredient_name")
            qty = _number(_field(row, "accepted_qty", "accepted store qty", "delivered qty", "quantity", "qty"))
            if not item_name or qty is None:
                continue
            item = ctx.get_or_create_item(item_name, _field(row, "store_unit", "unit", "buy unit"))
            ctx.flush_new_items()
            line_buffer.append(
                models.DeliveryReceiptLine(
                    receipt_id=receipt.id,
                    inventory_item_id=item.id,
                    item_name=item_name,
                    quantity=qty,
                    unit=_field(row, "store_unit", "unit", "buy unit") or "",
                    keyed_by_user_id=ctx.user.id,
                    keyed_at=received_at,
                )
            )
        ctx.mark("history_opening_receipts", key)
        part["inserted"] += 1
    if line_buffer:
        ctx.flush_new_items()
        ctx.db.add_all(line_buffer)


def _import_daily_store(ctx: HistoryImportContext, rows: list[dict[str, str]], part: dict) -> None:
    grouped: dict[str, list[tuple[int, dict[str, str]]]] = defaultdict(list)
    for offset, row in enumerate(rows, start=2):
        biz = _biz(ctx, row)
        if not biz:
            continue
        grouped[biz.isoformat()].append((offset, row))

    close_lines: list[models.DayCloseLine] = []
    spoil_rows: list[models.SpoilageRecord] = []
    for day_key, lines in grouped.items():
        key = f"daily-store:{day_key}"
        if ctx.key_taken("history_daily_store", key):
            part["skipped"] += 1
            continue
        first = lines[0][1]
        biz = _biz(ctx, first)
        created = _created(ctx, first)
        close = models.DayClose(
            restaurant_id=ctx.restaurant_id,
            user_id=ctx.user.id,
            chef_id=None,
            status="reported",
            created_at=created,
            record_source="import",
        )
        ctx.db.add(close)
        ctx.db.flush()
        for _offset, row in lines:
            item_name = _field(row, "ingredient", "ingredient_id", "item_name")
            qty = _number(_field(row, "closing_qty", "quantity", "counted_qty", "qty"))
            if not item_name or qty is None:
                continue
            item = ctx.get_or_create_item(item_name, _field(row, "unit"))
            ctx.flush_new_items()
            close_lines.append(
                models.DayCloseLine(
                    close_id=close.id,
                    inventory_item_id=item.id,
                    item_name=item_name,
                    unit=_field(row, "unit", "store_unit") or "",
                    stock_key=_field(row, "stock_key") or None,
                    service_date=biz,
                    issued_qty=_number(_field(row, "raw_to_prep_qty")),
                    expected_qty=qty,
                    counted_qty=qty,
                )
            )
            spoiled = _number(_field(row, "spoiled_qty", "spoilage_qty"))
            spoil_kes = _number(_field(row, "spoilage_kes", "store_spoilage_kes"))
            if spoiled is not None and spoiled > 0:
                spoil_key = f"{key}:{item_name.lower()}:{spoiled}"
                if not ctx.key_taken("history_spoilage", spoil_key):
                    note = "Imported history"
                    if spoil_kes is not None:
                        note = f"Imported history — KES {spoil_kes:g}"
                    spoil_rows.append(
                        models.SpoilageRecord(
                            restaurant_id=ctx.restaurant_id,
                            user_id=ctx.user.id,
                            chef_id=None,
                            inventory_item_id=item.id,
                            item_name=item_name,
                            quantity=spoiled,
                            unit=_field(row, "unit", "store_unit") or "",
                            zone_name="Store",
                            reason_code="import",
                            reason_text=note,
                            photo_storage_key=IMPORT_PHOTO_KEY,
                            photo_content_type=IMPORT_PHOTO_TYPE,
                            record_source="import",
                            created_at=created,
                        )
                    )
                    ctx.mark("history_spoilage", spoil_key)
        ctx.mark("history_daily_store", key)
        part["inserted"] += 1
    ctx.flush_new_items()
    if close_lines:
        ctx.db.add_all(close_lines)
    if spoil_rows:
        ctx.db.add_all(spoil_rows)


def _import_day_totals(ctx: HistoryImportContext, rows: list[dict[str, str]], part: dict) -> None:
    cash_rows: list[models.DayCashClose] = []
    spoil_rows: list[models.SpoilageRecord] = []
    existing_dates: set[date] = set()
    for offset, row in enumerate(rows, start=2):
        try:
            biz = _biz(ctx, row)
            if not biz:
                raise ValueError("service_date required")
            key = _natural_key(row, [biz.isoformat(), "day_totals"])
            if ctx.key_taken("history_day_totals", key):
                part["skipped"] += 1
                continue
            created = _created(ctx, row)
            cash = _number(_field(row, "cash_counted_kes", "cash_kes", "till_cash"))
            mpesa = _number(_field(row, "mpesa_counted_kes", "m-pesa_counted_kes", "mpesa_kes"))
            # Both tender fields on a cash-close record are non-nullable. A gross
            # sales total and payment fees are not physical closing counts.
            if cash is not None and mpesa is not None and biz not in existing_dates:
                existing_dates.add(biz)
                cash_rows.append(
                    models.DayCashClose(
                        restaurant_id=ctx.restaurant_id,
                        business_date=biz,
                        user_id=ctx.user.id,
                        cash_counted_cents=_kes_to_cents(cash),
                        mpesa_counted_cents=_kes_to_cents(mpesa),
                        created_at=created,
                        record_source="import",
                    )
                )
            spoil_item = _field(row, "spoiled_ingredient", "ingredient", "spoilage_item", "item_name")
            spoil_qty = _number(
                _field(row, "spoiled_qty", "spoilage_qty")
            )
            spoil_kes = _number(_field(row, "store_spoilage_kes", "store spoilage kes", "spoilage_kes"))
            if spoil_item and spoil_qty is not None and spoil_qty > 0:
                label = spoil_item or "Store spoilage"
                item = ctx.get_or_create_item(label, _field(row, "spoiled_unit", "unit"))
                ctx.flush_new_items()
                spoil_key = f"{key}:spoil"
                if not ctx.key_taken("history_spoilage", spoil_key):
                    note = "Imported history"
                    if spoil_kes is not None:
                        note = f"Imported history — KES {spoil_kes:g}"
                    spoil_rows.append(
                        models.SpoilageRecord(
                            restaurant_id=ctx.restaurant_id,
                            user_id=ctx.user.id,
                            chef_id=None,
                            inventory_item_id=item.id,
                            item_name=label,
                            quantity=spoil_qty,
                            unit=_field(row, "spoiled_unit", "spoilage_unit", "unit") or "",
                            zone_name=_field(row, "zone_name", "zone") or "Kitchen",
                            reason_code="import",
                            reason_text=note,
                            photo_storage_key=IMPORT_PHOTO_KEY,
                            photo_content_type=IMPORT_PHOTO_TYPE,
                            record_source="import",
                            created_at=created,
                        )
                    )
                    ctx.mark("history_spoilage", spoil_key)
            ctx.mark("history_day_totals", key)
            part["inserted"] += 1
        except Exception as exc:
            part["failed"].append({"row": offset, "error": str(exc)})
    ctx.flush_new_items()
    if cash_rows:
        ctx.db.add_all(cash_rows)
    if spoil_rows:
        ctx.db.add_all(spoil_rows)