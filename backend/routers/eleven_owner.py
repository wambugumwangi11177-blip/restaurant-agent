"""Owner-only Eleven summary — honest when POS/import data is absent."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

import auth
import models
from database import get_db
from routers.deps import get_or_create_restaurant
router = APIRouter(prefix="/eleven", tags=["eleven-owner"])

_PERIODS = {"today": None, "7d": timedelta(days=7), "30d": timedelta(days=30)}


def _require_owner(user: models.User) -> None:
    if user.role not in (models.Role.ADMIN, models.Role.SUPERADMIN):
        raise HTTPException(status_code=403, detail="Owner access only.")
    if user.staff_role != models.StaffRole.OWNER:
        raise HTTPException(status_code=403, detail="Owner access only.")


@router.get("/summary")
def owner_summary(
    period: str = Query(default="7d"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    _require_owner(current_user)
    if period not in _PERIODS:
        raise HTTPException(status_code=422, detail="period must be today, 7d, or 30d")
    restaurant = get_or_create_restaurant(db, current_user)
    from ai.analysis_clock import analysis_anchor
    from sqlalchemy import extract

    # Window ends at the latest sale, so imported history still fills "7d" / "today"
    # after the wall clock has moved on.
    anchor = analysis_anchor(db, restaurant.id)
    span = _PERIODS[period]
    if span is None:
        start = anchor.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        end_cmp = models.Order.created_at < end
    else:
        start = anchor - span
        end_cmp = models.Order.created_at <= anchor

    paid = (
        models.Order.restaurant_id == restaurant.id,
        models.Order.created_at >= start,
        end_cmp,
        models.Order.is_paid.is_(True),
        models.Order.status != models.OrderStatus.CANCELLED,
    )
    order_count = int(db.query(func.count(models.Order.id)).filter(*paid).scalar() or 0)
    revenue_cents = db.query(func.coalesce(func.sum(models.Order.total), 0)).filter(*paid).scalar()
    voids = db.query(func.count(models.Order.id)).filter(
        models.Order.restaurant_id == restaurant.id,
        models.Order.created_at >= start,
        end_cmp,
        models.Order.status == models.OrderStatus.CANCELLED,
    ).scalar()

    day_col = func.date(models.Order.created_at)
    hour_col = extract("hour", models.Order.created_at)
    by_day_map = {
        str(day): int(count)
        for day, count in db.query(day_col, func.count(models.Order.id)).filter(*paid).group_by(day_col).all()
        if day
    }
    by_hour_map = {
        int(hour): int(count)
        for hour, count in db.query(hour_col, func.count(models.Order.id)).filter(*paid).group_by(hour_col).all()
        if hour is not None
    }

    items = (
        db.query(models.InventoryItem)
        .filter(models.InventoryItem.restaurant_id == restaurant.id)
        .all()
    )
    needs_cost = [i.item_name for i in items if (i.cost_per_unit or 0) <= 0 and (i.quantity or 0) > 0]
    valued = [i for i in items if (i.cost_per_unit or 0) > 0]
    stock_value_cents = sum(int((i.cost_per_unit or 0) * (i.quantity or 0)) for i in valued)

    return {
        "period": period,
        "has_sales_data": order_count > 0,
        "sales": {
            "tickets": order_count,
            "revenue_kes": float(revenue_cents) / 100.0 if order_count else None,
            "voids": int(voids or 0),
            "by_day": [{"day": d, "tickets": c} for d, c in sorted(by_day_map.items())],
            "by_hour": [{"hour": h, "tickets": c} for h, c in sorted(by_hour_map.items())],
        },
        "stock": {
            "value_kes": float(stock_value_cents) / 100.0 if valued else None,
            "needs_cost": needs_cost,
            "state": "needs_cost" if needs_cost else ("ready" if valued else "empty"),
        },
        "imported_yet": order_count > 0 or len(items) > 1,
        "empty_message": (
            None
            if order_count > 0
            else "No sales in this period yet. Import sales or connect the till — we will not guess figures."
        ),
    }