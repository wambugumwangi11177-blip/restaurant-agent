"""Lightweight detectors that file 'What we noticed' cards (never auto-apply)."""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy.orm import Session

import models
from services import store_insights as insight_service
from time_utils import utcnow


def _already_open(db: Session, restaurant_id: int, insight_type: str, key: str) -> bool:
    needle = key[:120]
    rows = (
        db.query(models.StoreInsight)
        .filter(
            models.StoreInsight.restaurant_id == restaurant_id,
            models.StoreInsight.insight_type == insight_type,
            models.StoreInsight.status == "needs_approval",
        )
        .limit(20)
        .all()
    )
    for row in rows:
        try:
            detail = json.loads(row.action_json or "{}")
        except json.JSONDecodeError:
            detail = {}
        if detail.get("dedupe_key") == needle:
            return True
    return False


def scan_restaurant(db: Session, restaurant_id: int) -> int:
    created = 0
    cutoff = utcnow() - timedelta(days=14)
    items = (
        db.query(models.InventoryItem)
        .filter(models.InventoryItem.restaurant_id == restaurant_id)
        .limit(80)
        .all()
    )
    for item in items:
        key = f"slow:{item.id}"
        if _already_open(db, restaurant_id, "slow_mover", key):
            continue
        used = (
            db.query(models.StockMovement.id)
            .filter(
                models.StockMovement.inventory_item_id == item.id,
                models.StockMovement.created_at >= cutoff,
                models.StockMovement.quantity < 0,
            )
            .first()
        )
        if used is not None or float(item.quantity or 0) <= 0:
            continue
        insight_service.create_insight(
            db,
            restaurant_id,
            insight_type="slow_mover",
            noticed=f"{item.item_name} has not moved in two weeks.",
            why_it_matters="Dead stock ties up cash and shelf space.",
            suggested_change=f"Lower par for {item.item_name} or run a special.",
            action={"action": "set_par_level", "item_id": item.id, "par_level": max(0, float(item.par_level or 0) * 0.5), "dedupe_key": key},
            touches_money=False,
        )
        created += 1
    return created