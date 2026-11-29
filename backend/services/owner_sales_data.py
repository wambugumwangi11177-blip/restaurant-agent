"""Whether a restaurant has sales or stock records (imports and POS — not till binding)."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from time_utils import utcnow


def restaurant_has_paid_sales(db: Session, restaurant_id: int) -> bool:
    row = (
        db.query(models.Order.id)
        .filter(
            models.Order.restaurant_id == restaurant_id,
            models.Order.is_paid.is_(True),
            models.Order.status != models.OrderStatus.CANCELLED,
        )
        .limit(1)
        .first()
    )
    return row is not None


def paid_sales_revenue_cents(
    db: Session,
    restaurant_id: int,
    *,
    since=None,
    until=None,
) -> int:
    q = db.query(func.coalesce(func.sum(models.Order.total), 0)).filter(
        models.Order.restaurant_id == restaurant_id,
        models.Order.is_paid.is_(True),
        models.Order.status != models.OrderStatus.CANCELLED,
    )
    if since is not None:
        q = q.filter(models.Order.created_at >= since)
    if until is not None:
        q = q.filter(models.Order.created_at < until)
    return int(q.scalar() or 0)


def restaurant_has_inventory(db: Session, restaurant_id: int) -> bool:
    row = (
        db.query(models.InventoryItem.id)
        .filter(models.InventoryItem.restaurant_id == restaurant_id)
        .limit(1)
        .first()
    )
    return row is not None


def sales_empty_hint(has_history: bool) -> str:
    if has_history:
        return "No sales in this period yet."
    return "No sales recorded yet — imports and till tickets both count."


SALES_READY_EMPTY = "No sales recorded yet — imports and till tickets both count."