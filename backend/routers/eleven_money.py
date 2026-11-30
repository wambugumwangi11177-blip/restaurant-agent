"""Owner money: P&L and margin snapshot (plain outcomes, no engine names)."""
from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

import auth
import models
from ai.menu_engineer import get_menu_engineering
from ai.profit.intelligence import get_profit_intelligence
from database import get_db
from routers.deps import get_or_create_restaurant
from routers.eleven_owner import _require_owner
from services.dish_cost import dish_cost_map
from time_utils import utcnow
from datetime import timedelta

router = APIRouter(prefix="/eleven/money", tags=["eleven-money"])

from services.owner_sales_data import paid_sales_revenue_cents, restaurant_has_paid_sales, sales_empty_hint
from services.owner_today import today_sales_snapshot


@router.get("/today")
def money_today_strip(
    db: Session = Depends(get_db),
    current_user=Depends(auth.get_current_user),
):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    payload = today_sales_snapshot(db, restaurant.id)
    has_history = restaurant_has_paid_sales(db, restaurant.id)
    since_7d = utcnow() - timedelta(days=7)
    week_cents = paid_sales_revenue_cents(db, restaurant.id, since=since_7d)
    payload["has_sales_history"] = has_history
    payload["week_sales_kes"] = week_cents / 100.0
    target_cents = int(getattr(restaurant, "monthly_sales_target_cents", 0) or 0)
    daily_target = target_cents // 30 if target_cents else None
    revenue_cents = int(payload["sales_kes"] * 100)
    break_even_hour = None
    if daily_target and revenue_cents >= daily_target:
        break_even_hour = "passed"
    elif daily_target and revenue_cents > 0:
        break_even_hour = "before_close"
    payload["break_even"] = break_even_hour
    payload["empty"] = sales_empty_hint(has_history)
    return payload


@router.get("/series/sales")
def money_sales_series(
    days: int = 30,
    db: Session = Depends(get_db),
    current_user=Depends(auth.get_current_user),
):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    days = max(7, min(days, 90))
    from services.owner_sales_window import owner_sales_window

    since, until = owner_sales_window(db, restaurant.id, days)
    rows = (
        db.query(func.date(models.Order.created_at), func.coalesce(func.sum(models.Order.total), 0))
        .filter(
            models.Order.restaurant_id == restaurant.id,
            models.Order.created_at >= since,
            models.Order.created_at <= until,
            models.Order.is_paid.is_(True),
            models.Order.status != models.OrderStatus.CANCELLED,
        )
        .group_by(func.date(models.Order.created_at))
        .all()
    )
    by_day: dict[str, int] = {str(d): int(c or 0) for d, c in rows if d}
    points = [{"day": d, "revenue_kes": c / 100.0} for d, c in sorted(by_day.items())]
    anchor_day = until.date().isoformat()
    week_start = (until - timedelta(days=7)).date().isoformat()
    this_week = sum(c for d, c in by_day.items() if d >= week_start and d <= anchor_day)
    last_week_start = (until - timedelta(days=14)).date().isoformat()
    last_week_end = week_start
    last_week = sum(c for d, c in by_day.items() if last_week_start <= d < last_week_end)
    has_history = restaurant_has_paid_sales(db, restaurant.id)
    return {
        "days": days,
        "points": points,
        "has_sales": bool(points) or has_history,
        "this_week_kes": this_week / 100.0,
        "last_week_kes": last_week / 100.0,
        "empty": sales_empty_hint(has_history),
    }


@router.get("/pnl")
async def owner_pnl(
    db: Session = Depends(get_db),
    current_user=Depends(auth.get_current_user),
):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    costs = dish_cost_map(db, restaurant.id)
    profit = get_profit_intelligence(db, restaurant.id, recipe_costs=costs)
    engineering = get_menu_engineering(db, restaurant.id, recipe_costs=costs)
    recipe_backed = sum(1 for cid in costs.values() if cid > 0)
    summary = profit.get("summary") or {}
    since = utcnow() - timedelta(days=30)
    revenue_cents = summary.get("revenue_cents") or summary.get("total_revenue_30d") or 0
    food_cost_cents = summary.get("food_cost_cents") or summary.get("total_food_cost_30d") or 0
    if not revenue_cents:
        revenue_cents = int(
            db.query(func.coalesce(func.sum(models.Order.total), 0))
            .filter(
                models.Order.restaurant_id == restaurant.id,
                models.Order.is_paid.is_(True),
                models.Order.status != models.OrderStatus.CANCELLED,
                models.Order.created_at >= since,
            )
            .scalar()
            or 0
        )
    from services.owner_operating_costs import operating_costs_cents_for_period

    bills_cents = operating_costs_cents_for_period(db, restaurant.id, since, utcnow())
    labor_cents = (
        db.query(func.coalesce(func.sum(models.LaborShift.labor_cost), 0))
        .filter(
            models.LaborShift.restaurant_id == restaurant.id,
            models.LaborShift.shift_date >= since.date(),
        )
        .scalar()
        or 0
    )
    gross_cents = revenue_cents - food_cost_cents
    net_cents = gross_cents - int(bills_cents) - int(labor_cents)
    margin_pct = round(100.0 * gross_cents / revenue_cents, 1) if revenue_cents else None
    return {
        "has_sales": bool(revenue_cents),
        "revenue_cents": revenue_cents,
        "food_cost_cents": food_cost_cents,
        "bills_cents": int(bills_cents),
        "labor_cents": int(labor_cents),
        "gross_margin_cents": gross_cents,
        "net_cents": net_cents,
        "margin_pct": margin_pct,
        "dishes_with_cost": recipe_backed,
        "menu_flags": (engineering.get("flags") or [])[:5],
        "message": profit.get("empty_message") or engineering.get("empty_message"),
    }