"""What we noticed — create, route, resolve (never auto-apply)."""
from __future__ import annotations

import json

from sqlalchemy.orm import Session

import models
from money_visibility import hides_money
from services.approval_workflow import viewer_is_actor
from services.insight_apply import InsightApplyError, apply_insight
from staff_audit import record_entry
from time_utils import utcnow


def actor_role_for(insight_type: str, *, touches_money: bool) -> str:
    if touches_money:
        return "owner"
    if insight_type in ("wastage_pattern", "recipe_variance", "slow_mover"):
        return "stockkeeper"
    if insight_type in ("missed_close", "late_close", "register_missed"):
        return "controller"
    return "manager"


def already_filed(db: Session, restaurant_id: int, insight_type: str, dedupe_key: str) -> bool:
    """True when a card with this key exists in any state, so a dismissed
    card is not filed again for the same item and period."""
    needle = f'"dedupe_key": {json.dumps(dedupe_key)}'
    return (
        db.query(models.StoreInsight.id)
        .filter(
            models.StoreInsight.restaurant_id == restaurant_id,
            models.StoreInsight.insight_type == insight_type,
            models.StoreInsight.action_json.contains(needle),
        )
        .first()
        is not None
    )


def create_insight(
    db: Session,
    restaurant_id: int,
    *,
    insight_type: str,
    noticed: str,
    why_it_matters: str,
    suggested_change: str,
    action: dict,
    touches_money: bool = False,
) -> models.StoreInsight:
    role = actor_role_for(insight_type, touches_money=touches_money)
    row = models.StoreInsight(
        restaurant_id=restaurant_id,
        insight_type=insight_type,
        touches_money=touches_money,
        actor_staff_role=role,
        status="needs_approval",
        noticed=noticed,
        why_it_matters=why_it_matters,
        suggested_change=suggested_change,
        action_json=json.dumps(action),
        created_at=utcnow(),
    )
    db.add(row)
    db.flush()
    restaurant = db.query(models.Restaurant).filter(models.Restaurant.id == restaurant_id).first()
    audit_user = None
    if restaurant:
        audit_user = (
            db.query(models.User)
            .filter(
                models.User.tenant_id == restaurant.tenant_id,
                models.User.role.in_((models.Role.ADMIN, models.Role.SUPERADMIN)),
                models.User.is_active.is_(True),
            )
            .order_by(models.User.id.asc())
            .first()
        )
    if audit_user:
        record_entry(
            db,
            restaurant_id,
            audit_user,
            "insight_suggested",
            "store_insight",
            f"Suggestion: {noticed}",
            entity_id=row.id,
            detail={"insight_type": insight_type, "touches_money": touches_money, "actor": role},
        )
    from services.approval_workflow import ensure_reminder_row

    ensure_reminder_row(db, restaurant_id, "insight", row.id, None, actor_role=role)
    return row


def insight_public(row: models.StoreInsight, viewer: models.User) -> dict:
    payload = {
        "id": row.id,
        "kind": "insight",
        "insight_type": row.insight_type,
        "status": row.status if row.status == "needs_approval" else row.status,
        "headline": row.noticed,
        "emphasis": row.insight_type.replace("_", " ").title(),
        "action": "Review suggestion",
        "actor_staff_role": row.actor_staff_role,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "approval_insight_why": row.why_it_matters,
        "approval_insight_suggested": row.suggested_change,
        "requester_user_id": None,
        "user_id": None,
    }
    if row.status != "needs_approval":
        payload["status"] = row.status
    else:
        payload["status"] = "needs_approval"
    if hides_money(viewer, "/store") and row.touches_money:
        return {}
    if row.touches_money and viewer.staff_role == models.StaffRole.STOCKKEEPER:
        return {}
    return payload


def can_resolve(viewer: models.User, row: models.StoreInsight) -> bool:
    if row.status != "needs_approval":
        return False
    if row.touches_money:
        return viewer.role in (models.Role.ADMIN, models.Role.SUPERADMIN)
    return viewer.role in (models.Role.ADMIN, models.Role.SUPERADMIN) or viewer_is_actor(viewer, row.actor_staff_role)


def resolve_insight(
    db: Session,
    row: models.StoreInsight,
    viewer: models.User,
    *,
    decision: str,
    note: str = "",
    suggested_change: str | None = None,
) -> models.StoreInsight:
    if not can_resolve(viewer, row):
        raise PermissionError("You cannot act on this suggestion.")
    now = utcnow()
    if decision == "approve":
        if suggested_change:
            row.suggested_change = suggested_change.strip()
        apply_insight(db, row, viewer)
        row.status = "approved"
    elif decision == "revise":
        if not suggested_change:
            raise ValueError("Say what to change it to.")
        row.suggested_change = suggested_change.strip()
        row.owner_note = note.strip()
        row.status = "needs_approval"
        return row
    elif decision in ("decline", "dismiss"):
        row.status = "dismissed" if decision == "dismiss" else "declined"
    else:
        raise ValueError("Approve, change it, dismiss, or decline.")
    row.decided_by_user_id = viewer.id
    row.decided_at = now
    row.owner_note = note.strip()
    record_entry(
        db,
        row.restaurant_id,
        viewer,
        f"insight_{row.status}",
        "store_insight",
        f"{viewer.email} {row.status} insight {row.insight_type}.",
        entity_id=row.id,
        detail={"decision": decision},
    )
    return row