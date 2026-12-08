"""Kitchen planning from paid menu units on observed comparable service dates."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from math import ceil
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from time_utils import utcnow

NAIROBI = ZoneInfo("Africa/Nairobi")


def local_day(stamp):
    return stamp.replace(tzinfo=timezone.utc).astimezone(NAIROBI).date()


def utc_start(day):
    return datetime.combine(day, time.min, NAIROBI).astimezone(timezone.utc).replace(tzinfo=None)


def prep_plan(db: Session, restaurant_id: int, service_date: date | None = None) -> dict:
    paid = (models.Order.restaurant_id == restaurant_id, models.Order.is_paid.is_(True),
            models.Order.status != models.OrderStatus.CANCELLED)
    latest = db.query(func.max(models.Order.created_at)).filter(*paid).scalar()
    today = local_day(utcnow())
    last_day = local_day(latest) if latest else None
    replay = service_date is None and last_day is not None and (today - last_day).days > 7
    plan_day = service_date or (last_day + timedelta(days=1) if replay else today)
    start = plan_day - timedelta(days=35)
    summary = {"date": plan_day.isoformat(), "replay": replay, "last_sale": last_day,
               "sample_dates": [], "items": [], "has_data": False,
               "empty": "Needs a comparable service date with paid sales and a priced serving with a recipe."}
    order_lines = (db.query(models.Order.created_at, models.OrderItem.menu_item_id,
                            models.OrderItem.quantity, models.OrderItem.unit_price)
                   .join(models.OrderItem, models.OrderItem.order_id == models.Order.id)
                   .filter(*paid, models.Order.created_at >= utc_start(start),
                           models.Order.created_at < utc_start(plan_day)).all())
    observed_days = set()
    paid_units = defaultdict(int)
    sold_in_window = set()
    for stamp, dish_id, qty, price in order_lines:
        if price <= 0:
            continue
        sold_in_window.add(dish_id)
        day = local_day(stamp)
        if day.weekday() == plan_day.weekday():
            observed_days.add(day)
            paid_units[dish_id] += qty
    summary["sample_dates"] = sorted(observed_days)
    if not observed_days:
        return summary
    recipe = (db.query(models.MenuItem, models.MenuIngredient, models.InventoryItem)
              .join(models.MenuIngredient, models.MenuIngredient.menu_item_id == models.MenuItem.id)
              .join(models.InventoryItem, models.InventoryItem.id == models.MenuIngredient.inventory_item_id)
              .filter(models.MenuItem.restaurant_id == restaurant_id, models.InventoryItem.restaurant_id == restaurant_id,
                      models.MenuItem.id.in_(sold_in_window))
              .order_by(models.MenuItem.name, models.MenuIngredient.id).all())
    by_dish = {}
    for menu, line, item in recipe:
        portions = ceil(paid_units[menu.id] / len(observed_days))
        block = by_dish.setdefault(menu.id, {"dish": menu.name, "plates": portions,
                                            "paid_units": paid_units[menu.id], "ingredients": []})
        quantity = line.quantity_per_serving
        yield_fraction = line.yield_fraction
        if quantity is None or quantity < 0 or yield_fraction is None or yield_fraction <= 0:
            continue
        needed = round(portions * quantity / yield_fraction, 3)
        block["ingredients"].append({"ingredient": item.item_name, "unit": line.recipe_unit or item.unit,
                                     "quantity": needed, "issue_qty": needed})
    summary["items"] = sorted(by_dish.values(), key=lambda row: (-row["plates"], row["dish"]))
    summary["has_data"] = bool(by_dish)
    return summary


def prep_for_today(db: Session, restaurant_id: int) -> list[dict]:
    return prep_plan(db, restaurant_id)["items"]


def prep_list_dated(db: Session, restaurant_id: int, service_date: date | None = None) -> dict:
    plan = prep_plan(db, restaurant_id, service_date)
    rows = [dict(dish=row["dish"], date=plan["date"], ingredients=row["ingredients"])
            for row in plan["items"] if row["plates"] and row["ingredients"]]
    return {**{key: plan[key] for key in ("date", "replay", "last_sale", "sample_dates")}, "rows": rows,
            "message": plan["empty"] if not plan["has_data"] else "No planned portions for this date."}

