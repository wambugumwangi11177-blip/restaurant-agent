"""Shift a demo tenant's transactional dates so the latest sale is yesterday (Nairobi)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

import models

NAIROBI = ZoneInfo("Africa/Nairobi")


def demo_tenant_from_name(tenant_name: str | None) -> bool:
    return _legacy_demo_name(tenant_name)


def _legacy_demo_name(tenant_name: str | None) -> bool:
    name = (tenant_name or "").strip().lower()
    return name.endswith("(demo)") or name in ("demo restaurant",)


def tenant_allows_demo_shift(tenant: models.Tenant | None) -> bool:
    if tenant is None:
        return False
    if bool(getattr(tenant, "is_demo_tenant", False)):
        return True
    return _legacy_demo_name(tenant.name)


def shift_restaurant_dates_to_yesterday(db: Session, restaurant_id: int) -> dict:
    restaurant = db.query(models.Restaurant).filter(models.Restaurant.id == restaurant_id).first()
    if restaurant is None:
        raise ValueError("Restaurant not found.")
    tenant = db.query(models.Tenant).filter(models.Tenant.id == restaurant.tenant_id).first()
    if not tenant_allows_demo_shift(tenant):
        raise ValueError("Date shift is only for demo tenants.")
    latest = (
        db.query(models.Order.created_at)
        .filter(models.Order.restaurant_id == restaurant_id)
        .order_by(models.Order.created_at.desc())
        .first()
    )
    if not latest or not latest[0]:
        return {"shifted_days": 0, "reason": "no_orders"}
    local_latest = latest[0].replace(tzinfo=timezone.utc).astimezone(NAIROBI).date()
    yesterday = datetime.now(NAIROBI).date() - timedelta(days=1)
    delta = yesterday - local_latest
    if delta.days == 0:
        return {"shifted_days": 0, "reason": "already_yesterday"}
    shift = timedelta(days=delta.days)

    for order in db.query(models.Order).filter(models.Order.restaurant_id == restaurant_id).all():
        if order.created_at:
            order.created_at = order.created_at + shift
    for row in db.query(models.LaborShift).filter(models.LaborShift.restaurant_id == restaurant_id).all():
        if row.shift_date:
            row.shift_date = row.shift_date + shift
    for row in db.query(models.DeliveryReceipt).filter(models.DeliveryReceipt.restaurant_id == restaurant_id).all():
        if row.received_at:
            row.received_at = row.received_at + shift
        if row.invoice_paid_at:
            row.invoice_paid_at = row.invoice_paid_at + shift
        if row.invoice_due_on:
            row.invoice_due_on = row.invoice_due_on + shift
    for row in db.query(models.KitchenHandover).filter(models.KitchenHandover.restaurant_id == restaurant_id).all():
        if row.created_at:
            row.created_at = row.created_at + shift
    for row in db.query(models.SpoilageRecord).filter(models.SpoilageRecord.restaurant_id == restaurant_id).all():
        if row.created_at:
            row.created_at = row.created_at + shift
    for row in db.query(models.DayCashClose).filter(models.DayCashClose.restaurant_id == restaurant_id).all():
        if row.business_date:
            row.business_date = row.business_date + shift
        if row.created_at:
            row.created_at = row.created_at + shift
    for row in db.query(models.DayClose).filter(models.DayClose.restaurant_id == restaurant_id).all():
        if row.created_at:
            row.created_at = row.created_at + shift
    for row in db.query(models.RestaurantExpense).filter(models.RestaurantExpense.restaurant_id == restaurant_id).all():
        if row.business_date:
            row.business_date = row.business_date + shift
        if row.created_at:
            row.created_at = row.created_at + shift
    for row in db.query(models.KitchenProductionBatch).filter(
        models.KitchenProductionBatch.restaurant_id == restaurant_id
    ).all():
        if row.business_date:
            row.business_date = row.business_date + shift
        if row.created_at:
            row.created_at = row.created_at + shift
    db.commit()
    return {"shifted_days": delta.days, "through_yesterday": yesterday.isoformat()}