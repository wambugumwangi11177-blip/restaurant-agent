"""Apply store insight actions only after explicit approval."""
from __future__ import annotations

import json
import logging

from sqlalchemy.orm import Session

import models
from staff_audit import record_entry
from time_utils import utcnow

logger = logging.getLogger("services.insight_apply")

MONEY_ACTIONS = frozenset({"set_item_cost", "set_menu_price", "set_supplier_price"})


class InsightApplyError(Exception):
    pass


def apply_insight(db: Session, row: models.StoreInsight, actor: models.User) -> None:
    if row.touches_money and actor.role not in (models.Role.ADMIN, models.Role.SUPERADMIN):
        raise InsightApplyError("Only the owner can approve money changes.")
    try:
        action = json.loads(row.action_json or "{}")
    except json.JSONDecodeError:
        action = {}
    name = action.get("action") or ""
    if name in MONEY_ACTIONS and actor.role not in (models.Role.ADMIN, models.Role.SUPERADMIN):
        raise InsightApplyError("Money actions need the owner.")
    if name == "set_par_level":
        item = db.query(models.InventoryItem).filter(
            models.InventoryItem.id == int(action["item_id"]),
            models.InventoryItem.restaurant_id == row.restaurant_id,
        ).first()
        if item is None:
            raise InsightApplyError("Item not found.")
        item.par_level = float(action["par_level"])
        item.low_stock_threshold = float(action.get("low_stock_threshold", item.low_stock_threshold or 0))
    elif name == "set_item_cost":
        item = db.query(models.InventoryItem).filter(
            models.InventoryItem.id == int(action["item_id"]),
            models.InventoryItem.restaurant_id == row.restaurant_id,
        ).first()
        if item is None:
            raise InsightApplyError("Item not found.")
        item.cost_per_unit = float(action["cost_per_unit"])
    elif name == "log_only":
        pass
    else:
        logger.info("insight apply noop action=%s id=%s", name, row.id)
    row.applied_at = utcnow()
    record_entry(
        db,
        row.restaurant_id,
        actor,
        "insight_applied",
        "store_insight",
        f"Applied insight {row.insight_type} after approval.",
        entity_id=row.id,
        detail={"action": name},
    )