"""Recipe-based dish cost (KES cents). Falls back to MenuItem.cost_price when no recipe."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy.orm import Session

import models


def _rollup_from_lines(
    lines: list[models.MenuIngredient],
    inv_cost: dict[int, float],
) -> float | None:
    if not lines:
        return None
    total = 0.0
    for line in lines:
        unit_cost = inv_cost.get(line.inventory_item_id, 0.0)
        qty = float(line.quantity_per_serving or 0)
        yield_f = float(line.yield_fraction or 1.0)
        if yield_f <= 0:
            yield_f = 1.0
        total += unit_cost * qty / yield_f
    if total <= 0:
        return None
    return total


def dish_cost_cents(db: Session, restaurant_id: int, menu_item_id: int) -> int | None:
    """Sum ingredient cost for one serving. None when the dish has no recipe lines."""
    lines = (
        db.query(models.MenuIngredient)
        .filter(models.MenuIngredient.menu_item_id == menu_item_id)
        .all()
    )
    if not lines:
        return None
    inv_ids = {line.inventory_item_id for line in lines}
    inv_cost: dict[int, float] = {}
    if inv_ids:
        for iid, cents in (
            db.query(models.InventoryItem.id, models.InventoryItem.cost_per_unit_cents)
            .filter(
                models.InventoryItem.restaurant_id == restaurant_id,
                models.InventoryItem.id.in_(inv_ids),
            )
            .all()
        ):
            inv_cost[iid] = float(cents or 0) / 100.0
    total = _rollup_from_lines(lines, inv_cost)
    if total is None:
        return None
    return int(round(total * 100))


def effective_dish_cost_cents(db: Session, restaurant_id: int, menu_item: models.MenuItem) -> int:
    computed = dish_cost_cents(db, restaurant_id, menu_item.id)
    if computed is not None:
        return computed
    return int(menu_item.cost_price or 0)


def dish_cost_map(db: Session, restaurant_id: int) -> dict[int, int]:
    """Batch recipe rollups: O(1) query count vs menu size (no per-line inventory lookups)."""
    items = db.query(models.MenuItem).filter(models.MenuItem.restaurant_id == restaurant_id).all()
    if not items:
        return {}
    item_ids = [i.id for i in items]
    ingredients = (
        db.query(models.MenuIngredient)
        .filter(models.MenuIngredient.menu_item_id.in_(item_ids))
        .all()
    )
    inv_ids = {ing.inventory_item_id for ing in ingredients}
    inv_cost: dict[int, float] = {}
    if inv_ids:
        for iid, cents in (
            db.query(models.InventoryItem.id, models.InventoryItem.cost_per_unit_cents)
            .filter(
                models.InventoryItem.restaurant_id == restaurant_id,
                models.InventoryItem.id.in_(inv_ids),
            )
            .all()
        ):
            inv_cost[iid] = float(cents or 0) / 100.0
    by_dish: dict[int, list[models.MenuIngredient]] = defaultdict(list)
    for ing in ingredients:
        by_dish[ing.menu_item_id].append(ing)
    out: dict[int, int] = {}
    for item in items:
        rolled = _rollup_from_lines(by_dish.get(item.id, []), inv_cost)
        if rolled is not None:
            out[item.id] = int(round(rolled * 100))
        else:
            out[item.id] = int(item.cost_price or 0)
    return out


def sync_menu_cost_prices(db: Session, restaurant_id: int) -> int:
    """Persist recipe rollup onto MenuItem.cost_price when a recipe exists."""
    cost_map = dish_cost_map(db, restaurant_id)
    updated = 0
    dishes = db.query(models.MenuItem).filter(models.MenuItem.restaurant_id == restaurant_id).all()
    for dish in dishes:
        cents = cost_map.get(dish.id)
        if cents is None or cents <= 0:
            continue
        if int(dish.cost_price or 0) != cents:
            dish.cost_price = cents
            updated += 1
    if updated:
        db.flush()
    return updated