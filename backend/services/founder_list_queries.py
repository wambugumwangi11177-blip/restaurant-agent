"""Batched queries for founder console list + drill-in (avoid N+1 on many tenants)."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, time

from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from bill_schedule import business_today
from setup_gate import _STORE_ROLES
from services.founder_console import _today_bounds

def _has_stock_map(db: Session, restaurant_ids: list[int]) -> dict[int, bool]:
    if not restaurant_ids:
        return {}
    rows = (
        db.query(models.InventoryItem.restaurant_id, func.count(models.InventoryItem.id))
        .filter(models.InventoryItem.restaurant_id.in_(restaurant_ids))
        .group_by(models.InventoryItem.restaurant_id)
        .all()
    )
    counts = {rid: int(cnt) for rid, cnt in rows}
    return {rid: counts.get(rid, 0) > 0 for rid in restaurant_ids}


def _count_since(
    db: Session,
    restaurant_ids: list[int],
    model,
    ts_col,
    start: datetime,
    end: datetime,
) -> dict[int, int]:
    if not restaurant_ids:
        return {}
    rows = (
        db.query(model.restaurant_id, func.count(model.id))
        .filter(
            model.restaurant_id.in_(restaurant_ids),
            ts_col >= start,
            ts_col <= end,
        )
        .group_by(model.restaurant_id)
        .all()
    )
    return {rid: int(cnt) for rid, cnt in rows}


def list_restaurant_snapshots_batched(db: Session) -> list[dict]:
    restaurants = db.query(models.Restaurant).order_by(models.Restaurant.id).all()
    if not restaurants:
        return []
    rids = [r.id for r in restaurants]
    tenant_ids = list({r.tenant_id for r in restaurants})
    day = business_today()
    start, end = _today_bounds(day)

    tenants = {
        t.id: t
        for t in db.query(models.Tenant).filter(models.Tenant.id.in_(tenant_ids)).all()
    }
    def _count_all(model) -> dict[int, int]:
        rows = (
            db.query(model.restaurant_id, func.count(model.id))
            .filter(model.restaurant_id.in_(rids))
            .group_by(model.restaurant_id)
            .all()
        )
        return {rid: int(cnt) for rid, cnt in rows}

    on_file_deliveries = _count_all(models.DeliveryReceipt)
    on_file_handovers = _count_all(models.KitchenHandover)
    on_file_closes = _count_all(models.DayClose)
    delivery_counts = _count_since(
        db, rids, models.DeliveryReceipt, models.DeliveryReceipt.received_at, start, end
    )
    handover_counts = _count_since(
        db, rids, models.KitchenHandover, models.KitchenHandover.created_at, start, end
    )
    close_counts = _count_since(
        db, rids, models.DayClose, models.DayClose.created_at, start, end
    )
    problem_rows = (
        db.query(models.ClientError.restaurant_id, func.count(models.ClientError.id))
        .filter(
            models.ClientError.restaurant_id.in_(rids),
            models.ClientError.resolved_at.is_(None),
        )
        .group_by(models.ClientError.restaurant_id)
        .all()
    )
    problem_counts = {rid: int(cnt) for rid, cnt in problem_rows}

    staff_by_tenant: dict[int, list[models.User]] = defaultdict(list)
    for user in (
        db.query(models.User)
        .filter(
            models.User.tenant_id.in_(tenant_ids),
            models.User.role == models.Role.STAFF,
            models.User.staff_role.in_(_STORE_ROLES),
        )
        .all()
    ):
        staff_by_tenant[user.tenant_id].append(user)

    user_ids = [u.id for users in staff_by_tenant.values() for u in users]
    progress_map: dict[tuple[int, int], models.StaffSetupProgress] = {}
    if user_ids:
        for row in (
            db.query(models.StaffSetupProgress)
            .filter(
                models.StaffSetupProgress.restaurant_id.in_(rids),
                models.StaffSetupProgress.user_id.in_(user_ids),
            )
            .all()
        ):
            progress_map[(row.user_id, row.restaurant_id)] = row

    audit_last: dict[tuple[int, int], datetime] = {}
    if user_ids:
        for uid, rid, mx in (
            db.query(
                models.StaffEntryAudit.user_id,
                models.StaffEntryAudit.restaurant_id,
                func.max(models.StaffEntryAudit.created_at),
            )
            .filter(
                models.StaffEntryAudit.restaurant_id.in_(rids),
                models.StaffEntryAudit.user_id.in_(user_ids),
            )
            .group_by(models.StaffEntryAudit.user_id, models.StaffEntryAudit.restaurant_id)
            .all()
        ):
            if mx:
                audit_last[(uid, rid)] = mx

    has_stock = _has_stock_map(db, rids)

    snapshots: list[dict] = []
    for restaurant in restaurants:
        staff = staff_by_tenant.get(restaurant.tenant_id, [])
        restaurant_has_stock = has_stock.get(restaurant.id, False)
        staff_rows = []
        for user in staff:
            progress = progress_map.get((user.id, restaurant.id))
            account_done = bool(progress and progress.account_completed_at)
            questions_done = bool(progress and progress.questionnaire_completed_at)
            recipes_done = bool(progress and progress.recipes_completed_at)
            opening_done = restaurant_has_stock or bool(progress and progress.opening_stock_completed_at)
            last_active = user.last_login_at
            last_audit = audit_last.get((user.id, restaurant.id))
            if last_audit and (last_active is None or last_audit > last_active):
                last_active = last_audit
            staff_rows.append({
                "user_id": user.id,
                "email": user.email,
                "staff_role": user.staff_role.value if user.staff_role else None,
                "account_done": account_done,
                "questions_done": questions_done,
                "recipes_done": recipes_done,
                "opening_stock_done": opening_done,
                "all_done": account_done and questions_done and recipes_done and opening_done,
                "last_active_at": last_active.isoformat() if last_active else None,
            })
        staff_rows.sort(key=lambda row: (row["email"] or "").lower())
        tenant = tenants.get(restaurant.tenant_id)
        snapshots.append({
            "id": restaurant.id,
            "name": restaurant.name,
            "tenant_id": restaurant.tenant_id,
            "tenant_name": tenant.name if tenant else None,
            "today": {
                "business_date": day.isoformat(),
                "deliveries": delivery_counts.get(restaurant.id, 0),
                "handovers": handover_counts.get(restaurant.id, 0),
                "closes": close_counts.get(restaurant.id, 0),
                "open_problems": problem_counts.get(restaurant.id, 0),
            },
            "on_file": {
                "deliveries": on_file_deliveries.get(restaurant.id, 0),
                "handovers": on_file_handovers.get(restaurant.id, 0),
                "closes": on_file_closes.get(restaurant.id, 0),
            },
            "staff": staff_rows,
        })
    return snapshots