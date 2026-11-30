"""Align history pack dates to existing order timeline — insert-time shift only."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

import csv
import io

import models
from operations_workbook import _as_date, _text

NAIROBI = ZoneInfo("Africa/Nairobi")


def _parse_rows(blob: bytes) -> list[dict[str, str]]:
    text = blob.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return []
    rows: list[dict[str, str]] = []
    for raw in reader:
        row = {(_text(k).lower().replace(" ", "_")): _text(v) for k, v in raw.items() if k}
        if any(row.values()):
            rows.append(row)
    return rows


def _row_service_date(row: dict[str, str]) -> date | None:
    for key in ("service_date", "business_date", "received_date", "invoice_date", "date", "day"):
        if key in row and row[key]:
            return _as_date(row[key])
    return None


def pack_max_service_date(files: dict[str, bytes]) -> date | None:
    max_day: date | None = None
    for blob in files.values():
        for row in _parse_rows(blob):
            day = _row_service_date(row)
            if day is not None and (max_day is None or day > max_day):
                max_day = day
    return max_day


def restaurant_latest_order_local_date(db: Session, restaurant_id: int) -> date | None:
    latest = (
        db.query(models.Order.created_at)
        .filter(models.Order.created_at.isnot(None), models.Order.restaurant_id == restaurant_id)
        .order_by(models.Order.created_at.desc())
        .limit(1)
        .first()
    )
    if not latest or not latest[0]:
        return None
    return latest[0].replace(tzinfo=timezone.utc).astimezone(NAIROBI).date()


def compute_history_day_shift(db: Session, restaurant_id: int, files: dict[str, bytes]) -> timedelta:
    """Shift history so the pack's last service day meets the sales timeline.

    When orders exist, align pack max ``service_date`` to the latest order day
    (orders are not shifted again). With no orders, align pack max to yesterday
  in Nairobi (demo import behaviour).
    """
    pack_max = pack_max_service_date(files)
    if pack_max is None:
        return timedelta(0)
    sales_anchor = restaurant_latest_order_local_date(db, restaurant_id)
    if sales_anchor is None:
        sales_anchor = datetime.now(NAIROBI).date() - timedelta(days=1)
    days = (sales_anchor - pack_max).days
    return timedelta(days=days)


def shift_date(day: date | None, delta: timedelta) -> date | None:
    if day is None or delta.days == 0:
        return day
    return day + delta


def shift_datetime(dt: datetime | None, delta: timedelta) -> datetime | None:
    if dt is None or delta.days == 0:
        return dt
    return dt + delta