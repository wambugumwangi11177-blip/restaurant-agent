"""Founder console aggregates — all restaurants, setup progress, today counts."""
from __future__ import annotations

from datetime import datetime, time

from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from bill_schedule import business_today
from setup_gate import _STORE_ROLES
from routers.staff_setup import _has_stock_items


def _today_bounds(day):
    start = datetime.combine(day, time.min)
    end = datetime.combine(day, time.max)
    return start, end


def staff_progress_for_restaurant(db: Session, restaurant: models.Restaurant) -> list[dict]:
    staff = (
        db.query(models.User)
        .filter(
            models.User.tenant_id == restaurant.tenant_id,
            models.User.role == models.Role.STAFF,
            models.User.staff_role.in_(_STORE_ROLES),
        )
        .all()
    )
    has_stock = _has_stock_items(db, restaurant.id)
    out = []
    for user in staff:
        progress = (
            db.query(models.StaffSetupProgress)
            .filter(models.StaffSetupProgress.user_id == user.id, models.StaffSetupProgress.restaurant_id == restaurant.id)
            .first()
        )
        account_done = bool(progress and progress.account_completed_at)
        questions_done = bool(progress and progress.questionnaire_completed_at)
        recipes_done = bool(progress and progress.recipes_completed_at)
        opening_done = has_stock or bool(progress and progress.opening_stock_completed_at)
        last_audit = (
            db.query(func.max(models.StaffEntryAudit.created_at))
            .filter(models.StaffEntryAudit.user_id == user.id, models.StaffEntryAudit.restaurant_id == restaurant.id)
            .scalar()
        )
        last_active = user.last_login_at
        if last_audit and (last_active is None or last_audit > last_active):
            last_active = last_audit
        out.append({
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
    return sorted(out, key=lambda row: (row["email"] or "").lower())


def restaurant_snapshot(db: Session, restaurant: models.Restaurant) -> dict:
    day = business_today()
    start, end = _today_bounds(day)
    tenant = db.query(models.Tenant).filter(models.Tenant.id == restaurant.tenant_id).first()
    deliveries = (
        db.query(func.count(models.DeliveryReceipt.id))
        .filter(
            models.DeliveryReceipt.restaurant_id == restaurant.id,
            models.DeliveryReceipt.received_at >= start,
            models.DeliveryReceipt.received_at <= end,
        )
        .scalar()
        or 0
    )
    handovers = (
        db.query(func.count(models.KitchenHandover.id))
        .filter(
            models.KitchenHandover.restaurant_id == restaurant.id,
            models.KitchenHandover.created_at >= start,
            models.KitchenHandover.created_at <= end,
        )
        .scalar()
        or 0
    )
    closes = (
        db.query(func.count(models.DayClose.id))
        .filter(
            models.DayClose.restaurant_id == restaurant.id,
            models.DayClose.created_at >= start,
            models.DayClose.created_at <= end,
        )
        .scalar()
        or 0
    )
    open_problems = (
        db.query(func.count(models.ClientError.id))
        .filter(
            models.ClientError.restaurant_id == restaurant.id,
            models.ClientError.resolved_at.is_(None),
        )
        .scalar()
        or 0
    )
    return {
        "id": restaurant.id,
        "name": restaurant.name,
        "tenant_id": restaurant.tenant_id,
        "tenant_name": tenant.name if tenant else None,
        "today": {
            "business_date": day.isoformat(),
            "deliveries": deliveries,
            "handovers": handovers,
            "closes": closes,
            "open_problems": open_problems,
        },
        "staff": staff_progress_for_restaurant(db, restaurant),
    }


def list_restaurant_snapshots(db: Session) -> list[dict]:
    rows = db.query(models.Restaurant).order_by(models.Restaurant.id).all()
    return [restaurant_snapshot(db, row) for row in rows]