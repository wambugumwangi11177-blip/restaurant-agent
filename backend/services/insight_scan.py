"""Detectors that file 'What we noticed' cards from data the app already has.
Nothing here changes stock, prices or recipes: a card only suggests, and a
person approves it. Each card is filed once per item and period."""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from ai.stock_custody import _actual_usage_by_item, _theoretical_usage_by_item
from services import store_insights as insight_service
from services.day_close_reminders import _parse_hhmm
from time_utils import utcnow

logger = logging.getLogger("services.insight_scan")

EAT = ZoneInfo("Africa/Nairobi")
MAX_PER_KIND = 3  # a first scan must not flood the inbox

WASTE_DAYS = 14
WASTE_MIN_TIMES = 3
SLOW_DAYS = 14
VARIANCE_DAYS = 7
VARIANCE_RATIO = 1.25
PRICE_RISE = 0.10
LATE_CLOSE_HOURS = 3


def _week(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def _num(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".")


def _file(db: Session, restaurant_id: int, kind: str, key: str, **card) -> bool:
    if insight_service.already_filed(db, restaurant_id, kind, key):
        return False
    action = dict(card.pop("action"))
    action["dedupe_key"] = key
    insight_service.create_insight(db, restaurant_id, insight_type=kind, action=action, **card)
    return True


def _par_action(item: models.InventoryItem, factor: float) -> dict:
    if item.par_level and item.par_level > 0:
        return {"action": "set_par_level", "item_id": item.id, "par_level": round(float(item.par_level) * factor, 1)}
    return {"action": "log_only", "item_id": item.id}


def _wastage_pattern(db: Session, restaurant_id: int, today: date) -> int:
    since = utcnow() - timedelta(days=WASTE_DAYS)
    rows = (
        db.query(
            models.SpoilageRecord.inventory_item_id,
            func.count(models.SpoilageRecord.id),
            func.sum(models.SpoilageRecord.quantity),
        )
        .filter(
            models.SpoilageRecord.restaurant_id == restaurant_id,
            models.SpoilageRecord.created_at >= since,
            models.SpoilageRecord.status != "declined",
        )
        .group_by(models.SpoilageRecord.inventory_item_id)
        .having(func.count(models.SpoilageRecord.id) >= WASTE_MIN_TIMES)
        .all()
    )
    made = 0
    for item_id, times, total in rows:
        item = db.query(models.InventoryItem).filter(models.InventoryItem.id == item_id).first()
        if item is None or made >= MAX_PER_KIND:
            continue
        unit = f" {item.unit}" if item.unit else ""
        made += _file(
            db, restaurant_id, "wastage_pattern", f"waste:{item.id}:{_week(today)}",
            noticed=f"{item.item_name} was thrown away {times} times in the last {WASTE_DAYS} days ({_num(float(total or 0))}{unit} in all).",
            why_it_matters="Food that keeps being thrown away is money lost, and it usually points to over-ordering or poor storage.",
            suggested_change=f"Order less {item.item_name} and check how it is stored.",
            action=_par_action(item, 0.8),
            touches_money=False,
        )
    return made


def _slow_movers(db: Session, restaurant_id: int, today: date) -> int:
    cutoff = utcnow() - timedelta(days=SLOW_DAYS)
    made = 0
    items = db.query(models.InventoryItem).filter(
        models.InventoryItem.restaurant_id == restaurant_id,
        models.InventoryItem.quantity > 0,
    ).all()
    for item in items:
        if made >= MAX_PER_KIND:
            break
        first_seen = db.query(func.min(models.StockMovement.created_at)).filter(
            models.StockMovement.inventory_item_id == item.id
        ).scalar()
        # An item we have known for less than the window cannot be called slow.
        if first_seen is None or first_seen > cutoff:
            continue
        used = db.query(models.StockMovement.id).filter(
            models.StockMovement.inventory_item_id == item.id,
            models.StockMovement.movement_type == models.StockMovementType.OUT,
            func.coalesce(models.StockMovement.reason, "") != "moved",
            models.StockMovement.created_at >= cutoff,
        ).first()
        if used is not None:
            continue
        made += _file(
            db, restaurant_id, "slow_mover", f"slow:{item.id}:{today.toordinal() // SLOW_DAYS}",
            noticed=f"{item.item_name} has not been used in {SLOW_DAYS} days.",
            why_it_matters="Stock that sits unused ties up cash and shelf space, and it can spoil.",
            suggested_change=f"Order less {item.item_name} until it starts moving again.",
            action=_par_action(item, 0.5),
            touches_money=False,
        )
    return made


def _recipe_variance(db: Session, restaurant_id: int, today: date) -> int:
    since = utcnow() - timedelta(days=VARIANCE_DAYS)
    expected = _theoretical_usage_by_item(db, restaurant_id, since)
    if not expected:
        return 0  # no sales against a recipe in the window: nothing to compare with
    issued = _actual_usage_by_item(db, restaurant_id, since)
    made = 0
    for item_id, want in expected.items():
        got = issued.get(item_id, 0.0)
        if want <= 0 or got < want * VARIANCE_RATIO or got - want < 1 or made >= MAX_PER_KIND:
            continue
        item = db.query(models.InventoryItem).filter(
            models.InventoryItem.id == item_id, models.InventoryItem.restaurant_id == restaurant_id
        ).first()
        if item is None:
            continue
        unit = f" {item.unit}" if item.unit else ""
        made += _file(
            db, restaurant_id, "recipe_variance", f"variance:{item.id}:{_week(today)}",
            noticed=f"{_num(got)}{unit} of {item.item_name} left the store in the last {VARIANCE_DAYS} days, but sales only explain about {_num(want)}{unit}.",
            why_it_matters="The gap could be big portions, waste that was not written down, or stock going missing.",
            suggested_change=f"Check the portions for dishes that use {item.item_name} and make sure every throw-away is recorded.",
            action={"action": "log_only", "item_id": item.id},
            touches_money=False,
        )
    return made


def _dishes_using(db: Session, item_id: int) -> list[str]:
    rows = (
        db.query(models.MenuItem.name)
        .join(models.MenuIngredient, models.MenuIngredient.menu_item_id == models.MenuItem.id)
        .filter(models.MenuIngredient.inventory_item_id == item_id)
        .limit(3)
        .all()
    )
    return [name for (name,) in rows if name]


def price_change_noticed(
    db: Session, restaurant_id: int, item: models.InventoryItem, old_kes: float, new_kes: float, source: str
) -> bool:
    """A supplier price went up. Money, so the card goes to the owner only."""
    if old_kes <= 0 or new_kes < old_kes * (1 + PRICE_RISE):
        return False
    rise = round((new_kes / old_kes - 1) * 100)
    dishes = _dishes_using(db, item.id)
    unit = f" per {item.unit}" if item.unit else ""
    why = f"Dishes that use it now cost more to make: {', '.join(dishes)}." if dishes else "It is worth checking the invoice before the next order."
    return _file(
        db, restaurant_id, "supplier_price", f"price:{item.id}:{_week(utcnow().date())}",
        noticed=f"The price of {item.item_name} is now KES {_num(new_kes)}{unit}, up {rise}% from KES {_num(old_kes)} ({source}).",
        why_it_matters=why,
        suggested_change=f"Check the invoice with the supplier, then look at the selling price of the dishes that use {item.item_name}.",
        action={"action": "log_only", "item_id": item.id},
        touches_money=True,
    )


def _purchase_order_prices(db: Session, restaurant_id: int) -> int:
    since = utcnow() - timedelta(days=14)
    orders = db.query(models.PurchaseOrder).filter(
        models.PurchaseOrder.restaurant_id == restaurant_id,
        models.PurchaseOrder.ordered_at >= since,
        models.PurchaseOrder.cost_per_unit > 0,
        models.PurchaseOrder.inventory_item_id.isnot(None),
    ).all()
    made = 0
    for order in orders:
        before = db.query(models.PurchaseOrder).filter(
            models.PurchaseOrder.restaurant_id == restaurant_id,
            models.PurchaseOrder.supplier_id == order.supplier_id,
            models.PurchaseOrder.inventory_item_id == order.inventory_item_id,
            models.PurchaseOrder.ordered_at < order.ordered_at,
            models.PurchaseOrder.cost_per_unit > 0,
        ).order_by(models.PurchaseOrder.ordered_at.desc()).first()
        item = order.inventory_item
        if before is None or item is None or made >= MAX_PER_KIND:
            continue
        supplier = order.supplier.name if order.supplier else "the supplier"
        made += price_change_noticed(
            db, restaurant_id, item, before.cost_per_unit / 100.0, order.cost_per_unit / 100.0, f"on the latest order from {supplier}"
        )
    return made


def _window(day: date) -> tuple[datetime, datetime]:
    """A business day runs 05:00 to 05:00 EAT, so a close at 00:30 belongs to the evening before."""
    start = datetime.combine(day, time(5, 0), tzinfo=EAT)
    return (
        start.astimezone(timezone.utc).replace(tzinfo=None),
        (start + timedelta(days=1)).astimezone(timezone.utc).replace(tzinfo=None),
    )


def _close_checks(db: Session, restaurant: models.Restaurant, now: datetime) -> int:
    if now.hour < 10:
        return 0  # give the team the morning before calling yesterday missed
    day = now.date() - timedelta(days=1)
    start, end = _window(day)
    close = (
        db.query(models.DayClose)
        .filter(models.DayClose.restaurant_id == restaurant.id, models.DayClose.created_at >= start, models.DayClose.created_at < end)
        .order_by(models.DayClose.created_at.asc())
        .first()
    )
    if close is None:
        worked = db.query(models.StockMovement.id).join(models.InventoryItem).filter(
            models.InventoryItem.restaurant_id == restaurant.id,
            models.StockMovement.created_at >= start,
            models.StockMovement.created_at < end,
        ).first() or db.query(models.StaffEntryAudit.id).filter(
            models.StaffEntryAudit.restaurant_id == restaurant.id,
            models.StaffEntryAudit.created_at >= start,
            models.StaffEntryAudit.created_at < end,
        ).first()
        if worked is None:
            return 0  # the place was not working that day
        return _file(
            db, restaurant.id, "missed_close", f"close:missed:{day.isoformat()}",
            noticed=f"Nobody closed the day on {day:%a %d %b}.",
            why_it_matters="Without a close, the stock count and the cash for that day were never checked.",
            suggested_change="Ask the team to close today, and keep the 22:00 reminder on.",
            action={"action": "log_only"},
            touches_money=False,
        )
    due = datetime.combine(day, _parse_hhmm(restaurant.day_close_reminder_time), tzinfo=EAT) + timedelta(hours=LATE_CLOSE_HOURS)
    closed_at = close.created_at.replace(tzinfo=timezone.utc).astimezone(EAT)
    if closed_at <= due:
        return 0
    return _file(
        db, restaurant.id, "late_close", f"close:late:{day.isoformat()}",
        noticed=f"The close for {day:%a %d %b} was filed at {closed_at:%H:%M}, well after the {restaurant.day_close_reminder_time} reminder.",
        why_it_matters="A late close makes the day's numbers harder to trust.",
        suggested_change="Remind the team to close before they leave.",
        action={"action": "log_only"},
        touches_money=False,
    )


def scan_restaurant(db: Session, restaurant_id: int) -> int:
    restaurant = db.query(models.Restaurant).filter(models.Restaurant.id == restaurant_id).first()
    if restaurant is None:
        return 0
    now = datetime.now(EAT)
    today = now.date()
    created = 0
    for name, run in (
        ("wastage", lambda: _wastage_pattern(db, restaurant_id, today)),
        ("slow movers", lambda: _slow_movers(db, restaurant_id, today)),
        ("recipe variance", lambda: _recipe_variance(db, restaurant_id, today)),
        ("purchase order prices", lambda: _purchase_order_prices(db, restaurant_id)),
        ("day close", lambda: _close_checks(db, restaurant, now)),
    ):
        try:
            created += run()
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("insight scan: %s failed for restaurant %s", name, restaurant_id)
    return created


def scan_all_restaurants(db: Session) -> int:
    return sum(scan_restaurant(db, rid) for (rid,) in db.query(models.Restaurant.id).all())
