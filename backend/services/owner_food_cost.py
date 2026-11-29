"""Aggregated food cost for owner money endpoints (no per-order Python loops)."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from services.dish_cost import dish_cost_map
from time_utils import utcnow


def food_cost_cents_for_window(
    db: Session,
    restaurant_id: int,
    cost_map: dict[int, int] | None,
    *,
    since: datetime,
    until: datetime | None = None,
) -> int:
    if cost_map is None:
        cost_map = dish_cost_map(db, restaurant_id)
    q = (
        db.query(
            models.OrderItem.menu_item_id,
            func.coalesce(func.sum(models.OrderItem.quantity), 0).label("qty"),
        )
        .join(models.Order)
        .filter(
            models.Order.restaurant_id == restaurant_id,
            models.Order.is_paid.is_(True),
            models.Order.status != models.OrderStatus.CANCELLED,
            models.Order.created_at >= since,
        )
    )
    if until is not None:
        q = q.filter(models.Order.created_at < until)
    rows = q.group_by(models.OrderItem.menu_item_id).all()
    total = 0
    for menu_item_id, qty in rows:
        total += int(cost_map.get(int(menu_item_id), 0) * int(qty or 0))
    return total


def food_cost_cents_last_days(db: Session, restaurant_id: int, days: int, cost_map: dict[int, int] | None = None) -> int:
    since = utcnow() - timedelta(days=days)
    return food_cost_cents_for_window(db, restaurant_id, cost_map, since=since)