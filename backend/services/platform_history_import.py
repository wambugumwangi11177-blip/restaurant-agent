"""Founder-only history pack (CSV zip) — provenance rows, no stock moves.

Column layout matches the Aviary demo pack README:
  id, business_date, created_at (ISO or YYYY-MM-DD), plus per-file fields.
"""
from __future__ import annotations

import csv
import io
import zipfile
from collections import defaultdict
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

import models
from eleven_import import _find_item, _find_supplier, _key_taken, _mark
from operations_workbook import _as_date, _kes_to_cents, _nairobi_to_utc, _number, _text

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
            if base in HISTORY_CSV_FILES:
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
        row = {(_text(k).lower()): _text(v) for k, v in raw.items() if k}
        if any(row.values()):
            rows.append(row)
    return rows


def _field(row: dict[str, str], *candidates: str) -> str:
    for key in candidates:
        k = key.lower()
        if k in row and row[k]:
            return row[k]
    return ""


def _parse_created_at(row: dict[str, str], business: date | None) -> datetime:
    raw = _field(row, "created_at", "timestamp", "recorded_at")
    if raw:
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                return _nairobi_to_utc(dt.date(), dt.time())
            return dt.astimezone(timezone.utc).replace(tzinfo=None)
        except ValueError:
            pass
        day = _as_date(raw)
        if day:
            return _nairobi_to_utc(day, time(12, 0))
    if business:
        return _nairobi_to_utc(business, time(12, 0))
    raise ValueError("business_date or created_at required")


def _business_date(row: dict[str, str]) -> date | None:
    return _as_date(_field(row, "business_date", "date", "day"))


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


def _ensure_item(db: Session, restaurant_id: int, name: str, unit: str = "") -> models.InventoryItem:
    item = _find_item(db, restaurant_id, name)
    if item:
        return item
    item = models.InventoryItem(
        restaurant_id=restaurant_id,
        item_name=name.strip(),
        quantity=0.0,
        unit=unit or "each",
        low_stock_threshold=0,
    )
    db.add(item)
    db.flush()
    return item


def _find_receipt_by_grn(db: Session, restaurant_id: int, grn_ref: str) -> models.DeliveryReceipt | None:
    if not grn_ref:
        return None
    needle = grn_ref.strip().lower()
    rows = (
        db.query(models.DeliveryReceipt)
        .filter(models.DeliveryReceipt.restaurant_id == restaurant_id)
        .all()
    )
    for row in rows:
        if (row.grn_reference or "").lower() == needle:
            return row
        if needle in (row.notes or "").lower():
            return row
    return None


def apply_history_pack(db: Session, restaurant_id: int, user: models.User, files: dict[str, bytes]) -> dict:
    summary = _blank_summary()

    for fname, blob in files.items():
        sheet = fname.replace(".csv", "")
        part = summary[sheet]
        try:
            rows = _parse_csv_table(blob)
        except Exception as exc:
            part["failed"].append({"row": 0, "error": str(exc)})
            continue
        if sheet == "expenses":
            _import_expenses(db, restaurant_id, user, rows, part)
        elif sheet == "ingredient_handovers":
            _import_handovers(db, restaurant_id, user, rows, part)
        elif sheet == "production_batches":
            _import_production(db, restaurant_id, user, rows, part)
        elif sheet == "supplier_invoices":
            _import_invoices(db, restaurant_id, rows, part)
        elif sheet == "opening_receipts":
            _import_opening_receipts(db, restaurant_id, user, rows, part)
        elif sheet == "daily_store":
            _import_daily_store(db, restaurant_id, user, rows, part)
        elif sheet == "day_totals":
            _import_day_totals(db, restaurant_id, user, rows, part)
    db.flush()
    return summary


def _import_expenses(
    db: Session, restaurant_id: int, user: models.User, rows: list[dict[str, str]], part: dict
) -> None:
    for offset, row in enumerate(rows, start=2):
        try:
            biz = _business_date(row)
            if not biz:
                raise ValueError("business_date required")
            key = _natural_key(row, [biz.isoformat(), _field(row, "label"), _field(row, "amount_kes")])
            if _key_taken(db, restaurant_id, "history_expenses", key):
                part["skipped"] += 1
                continue
            amount = _kes_to_cents(_number(_field(row, "amount_kes", "amount", "kes")))
            created = _parse_created_at(row, biz)
            db.add(
                models.RestaurantExpense(
                    restaurant_id=restaurant_id,
                    business_date=biz,
                    label=_field(row, "label", "description") or "Expense",
                    amount_cents=amount or 0,
                    category=_field(row, "category", "type"),
                    record_source="import",
                    user_id=user.id,
                    created_at=created,
                )
            )
            _mark(db, restaurant_id, "history_expenses", key)
            part["inserted"] += 1
        except Exception as exc:
            part["failed"].append({"row": offset, "error": str(exc)})


def _import_handovers(
    db: Session, restaurant_id: int, user: models.User, rows: list[dict[str, str]], part: dict
) -> None:
    grouped: dict[str, list[tuple[int, dict[str, str]]]] = defaultdict(list)
    for offset, row in enumerate(rows, start=2):
        hid = _field(row, "handover_id", "id") or f"row-{offset}"
        grouped[hid].append((offset, row))

    for hid, lines in grouped.items():
        key = hid.lower()
        if _key_taken(db, restaurant_id, "history_handovers", key):
            part["skipped"] += 1
            continue
        first = lines[0][1]
        biz = _business_date(first)
        created = _parse_created_at(first, biz)
        handover = models.KitchenHandover(
            restaurant_id=restaurant_id,
            created_by_user_id=user.id,
            chef_id=None,
            photo_storage_key=None,
            photo_content_type=None,
            created_at=created,
            record_source="import",
        )
        db.add(handover)
        db.flush()
        for _offset, row in lines:
            item_name = _field(row, "item_name", "ingredient", "ingredient_name")
            qty = _number(_field(row, "quantity", "qty"))
            if not item_name or qty is None:
                continue
            item = _ensure_item(db, restaurant_id, item_name, _field(row, "unit"))
            db.add(
                models.KitchenHandoverLine(
                    handover_id=handover.id,
                    inventory_item_id=item.id,
                    item_name=item_name,
                    quantity=qty,
                    unit=_field(row, "unit") or (item.unit if item else ""),
                    from_zone=_field(row, "from_zone", "zone") or "Main store",
                )
            )
        _mark(db, restaurant_id, "history_handovers", key)
        part["inserted"] += 1


def _import_production(
    db: Session, restaurant_id: int, user: models.User, rows: list[dict[str, str]], part: dict
) -> None:
    for offset, row in enumerate(rows, start=2):
        try:
            biz = _business_date(row)
            if not biz:
                raise ValueError("business_date required")
            key = _natural_key(
                row,
                [
                    biz.isoformat(),
                    _field(row, "batch_name", "batch"),
                    _field(row, "dish_name", "dish"),
                ],
            )
            if _key_taken(db, restaurant_id, "history_production", key):
                part["skipped"] += 1
                continue
            portions = _number(_field(row, "portions", "quantity", "qty")) or 0.0
            created = _parse_created_at(row, biz)
            db.add(
                models.KitchenProductionBatch(
                    restaurant_id=restaurant_id,
                    business_date=biz,
                    batch_name=_field(row, "batch_name", "batch"),
                    dish_name=_field(row, "dish_name", "dish"),
                    portions=portions,
                    notes=_field(row, "notes"),
                    record_source="import",
                    created_by_user_id=user.id,
                    created_at=created,
                )
            )
            _mark(db, restaurant_id, "history_production", key)
            part["inserted"] += 1
        except Exception as exc:
            part["failed"].append({"row": offset, "error": str(exc)})


def _import_invoices(db: Session, restaurant_id: int, rows: list[dict[str, str]], part: dict) -> None:
    for offset, row in enumerate(rows, start=2):
        try:
            grn = _field(row, "grn_reference", "grn_id", "grn")
            inv = _field(row, "invoice_reference", "invoice_id", "invoice")
            key = _natural_key(row, [grn, inv])
            if _key_taken(db, restaurant_id, "history_invoices", key):
                part["skipped"] += 1
                continue
            receipt = _find_receipt_by_grn(db, restaurant_id, grn)
            if receipt is None:
                raise ValueError(f"No GRN matching {grn!r}")
            if inv:
                receipt.invoice_reference = inv
            due = _as_date(_field(row, "due_date", "invoice_due", "due_on"))
            if due:
                receipt.invoice_due_on = due
            paid_raw = _field(row, "paid_date", "paid_at", "invoice_paid")
            if paid_raw:
                paid_day = _as_date(paid_raw)
                if paid_day:
                    receipt.invoice_paid_at = _nairobi_to_utc(paid_day, time(17, 0))
            _mark(db, restaurant_id, "history_invoices", key)
            part["inserted"] += 1
        except Exception as exc:
            part["failed"].append({"row": offset, "error": str(exc)})


def _import_opening_receipts(
    db: Session, restaurant_id: int, user: models.User, rows: list[dict[str, str]], part: dict
) -> None:
    grouped: dict[str, list[tuple[int, dict[str, str]]]] = defaultdict(list)
    for offset, row in enumerate(rows, start=2):
        grn = _field(row, "grn_id", "grn_reference", "grn") or f"row-{offset}"
        grouped[grn].append((offset, row))

    for grn_id, lines in grouped.items():
        key = grn_id.lower()
        if _key_taken(db, restaurant_id, "history_opening_receipts", key):
            part["skipped"] += 1
            continue
        first = lines[0][1]
        biz = _business_date(first)
        received_at = _parse_created_at(first, biz)
        supplier = _find_supplier(db, restaurant_id, _field(first, "supplier_name", "supplier"))
        receipt = models.DeliveryReceipt(
            restaurant_id=restaurant_id,
            supplier_id=supplier.id if supplier else None,
            received_by_user_id=user.id,
            received_at=received_at,
            notes=grn_id,
            grn_reference=grn_id,
            status="keyed",
            record_source="import",
        )
        db.add(receipt)
        db.flush()
        for _offset, row in lines:
            item_name = _field(row, "item_name", "ingredient_name", "ingredient")
            qty = _number(_field(row, "quantity", "qty"))
            if not item_name or qty is None:
                continue
            item = _find_item(db, restaurant_id, item_name)
            db.add(
                models.DeliveryReceiptLine(
                    receipt_id=receipt.id,
                    inventory_item_id=item.id if item else None,
                    item_name=item_name,
                    quantity=qty,
                    unit=_field(row, "unit") or "",
                    keyed_by_user_id=user.id,
                    keyed_at=received_at,
                )
            )
        _mark(db, restaurant_id, "history_opening_receipts", key)
        part["inserted"] += 1


def _import_daily_store(
    db: Session, restaurant_id: int, user: models.User, rows: list[dict[str, str]], part: dict
) -> None:
    grouped: dict[str, list[tuple[int, dict[str, str]]]] = defaultdict(list)
    for offset, row in enumerate(rows, start=2):
        biz = _business_date(row)
        if not biz:
            continue
        grouped[biz.isoformat()].append((offset, row))

    for day_key, lines in grouped.items():
        key = f"daily-store:{day_key}"
        if _key_taken(db, restaurant_id, "history_daily_store", key):
            part["skipped"] += 1
            continue
        first = lines[0][1]
        biz = _business_date(first)
        created = _parse_created_at(first, biz)
        close = models.DayClose(
            restaurant_id=restaurant_id,
            user_id=user.id,
            chef_id=None,
            status="reported",
            created_at=created,
            record_source="import",
        )
        db.add(close)
        db.flush()
        for _offset, row in lines:
            item_name = _field(row, "item_name", "ingredient")
            qty = _number(_field(row, "quantity", "counted_qty", "qty"))
            if not item_name or qty is None:
                continue
            item = _ensure_item(db, restaurant_id, item_name, _field(row, "unit"))
            db.add(
                models.DayCloseLine(
                    close_id=close.id,
                    inventory_item_id=item.id,
                    item_name=item_name,
                    unit=_field(row, "unit") or "",
                    expected_qty=qty,
                    counted_qty=qty,
                )
            )
        _mark(db, restaurant_id, "history_daily_store", key)
        part["inserted"] += 1


def _import_day_totals(
    db: Session, restaurant_id: int, user: models.User, rows: list[dict[str, str]], part: dict
) -> None:
    for offset, row in enumerate(rows, start=2):
        try:
            biz = _business_date(row)
            if not biz:
                raise ValueError("business_date required")
            key = _natural_key(row, [biz.isoformat(), "day_totals"])
            if _key_taken(db, restaurant_id, "history_day_totals", key):
                part["skipped"] += 1
                continue
            created = _parse_created_at(row, biz)
            cash = _kes_to_cents(_number(_field(row, "cash_counted_kes", "cash_kes", "till_cash"))) or 0
            mpesa = _kes_to_cents(_number(_field(row, "mpesa_counted_kes", "mpesa_kes"))) or 0
            existing = (
                db.query(models.DayCashClose)
                .filter(
                    models.DayCashClose.restaurant_id == restaurant_id,
                    models.DayCashClose.business_date == biz,
                    models.DayCashClose.record_source == "import",
                )
                .first()
            )
            if existing is None:
                db.add(
                    models.DayCashClose(
                        restaurant_id=restaurant_id,
                        business_date=biz,
                        user_id=user.id,
                        cash_counted_cents=cash,
                        mpesa_counted_cents=mpesa,
                        created_at=created,
                        record_source="import",
                    )
                )
            spoil_item = _field(row, "spoilage_item", "item_name")
            spoil_qty = _number(_field(row, "spoilage_qty", "quantity"))
            if spoil_item and spoil_qty is not None and spoil_qty > 0:
                item = _ensure_item(db, restaurant_id, spoil_item)
                spoil_key = f"{key}:spoil"
                if not _key_taken(db, restaurant_id, "history_spoilage", spoil_key):
                    db.add(
                        models.SpoilageRecord(
                            restaurant_id=restaurant_id,
                            user_id=user.id,
                            chef_id=None,
                            inventory_item_id=item.id,
                            item_name=spoil_item,
                            quantity=spoil_qty,
                            unit=_field(row, "spoilage_unit", "unit") or "",
                            zone_name=_field(row, "zone_name", "zone") or "Kitchen",
                            reason_code="import",
                            reason_text="Imported history",
                            photo_storage_key=IMPORT_PHOTO_KEY,
                            photo_content_type=IMPORT_PHOTO_TYPE,
                            record_source="import",
                            created_at=created,
                        )
                    )
                    _mark(db, restaurant_id, "history_spoilage", spoil_key)
            _mark(db, restaurant_id, "history_day_totals", key)
            part["inserted"] += 1
        except Exception as exc:
            part["failed"].append({"row": offset, "error": str(exc)})