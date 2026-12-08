"""Time windows for owner Money charts — anchored to latest imported/live sales."""
from __future__ import annotations

from calendar import monthrange
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from sqlalchemy import func

import models
from time_utils import utcnow


def latest_paid_sale(db: Session, restaurant_id: int) -> datetime:
    latest = db.query(func.max(models.Order.created_at)).filter(
        models.Order.restaurant_id == restaurant_id, models.Order.is_paid.is_(True),
        models.Order.status != models.OrderStatus.CANCELLED).scalar()
    return latest or utcnow()


def owner_sales_window(db: Session, restaurant_id: int, days: int) -> tuple[datetime, datetime]:
    """Trailing `days` ending at the restaurant's analysis anchor (not wall-clock only)."""
    days = max(1, min(int(days), 366))
    end = latest_paid_sale(db, restaurant_id)
    start = end - timedelta(days=days)
    return start, end


def owner_month_buckets(db: Session, restaurant_id: int, count: int = 3) -> list[tuple[datetime, datetime, str]]:
    """`count` calendar months ending at the anchor month (oldest first)."""
    count = max(1, min(int(count), 24))
    anchor = latest_paid_sale(db, restaurant_id)
    y, m = anchor.year, anchor.month
    raw: list[tuple[datetime, datetime, str]] = []
    for _ in range(count):
        start = anchor.replace(year=y, month=m, day=1, hour=0, minute=0, second=0, microsecond=0)
        if m == 12:
            end = start.replace(year=y + 1, month=1)
        else:
            end = start.replace(month=m + 1)
        raw.append((start, end, f"{y:04d}-{m:02d}"))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    raw.reverse()
    return raw