"""Batched list loads for owner/store history screens (handovers, waste, closes)."""
from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

import models
from services.approval_feed_queries import FeedLookups

LIST_DEFAULT_LIMIT = 50
LIST_MAX_LIMIT = 200


def _clamp_paging(limit: int, offset: int) -> tuple[int, int]:
    safe_limit = max(1, min(int(limit), LIST_MAX_LIMIT))
    safe_offset = max(0, int(offset))
    return safe_limit, safe_offset


def count_rows(db: Session, model, restaurant_id: int) -> int:
    return int(
        db.query(func.count(model.id)).filter(model.restaurant_id == restaurant_id).scalar() or 0
    )


def query_handovers_page(
    db: Session,
    restaurant_id: int,
    *,
    limit: int = LIST_DEFAULT_LIMIT,
    offset: int = 0,
) -> list[models.KitchenHandover]:
    safe_limit, safe_offset = _clamp_paging(limit, offset)
    return (
        db.query(models.KitchenHandover)
        .options(joinedload(models.KitchenHandover.lines))
        .filter(models.KitchenHandover.restaurant_id == restaurant_id)
        .order_by(models.KitchenHandover.id.desc())
        .offset(safe_offset)
        .limit(safe_limit)
        .all()
    )


def query_spoilage_page(
    db: Session,
    restaurant_id: int,
    *,
    limit: int = LIST_DEFAULT_LIMIT,
    offset: int = 0,
) -> list[models.SpoilageRecord]:
    safe_limit, safe_offset = _clamp_paging(limit, offset)
    return (
        db.query(models.SpoilageRecord)
        .filter(models.SpoilageRecord.restaurant_id == restaurant_id)
        .order_by(models.SpoilageRecord.id.desc())
        .offset(safe_offset)
        .limit(safe_limit)
        .all()
    )


def query_closes_page(
    db: Session,
    restaurant_id: int,
    *,
    limit: int = LIST_DEFAULT_LIMIT,
    offset: int = 0,
) -> list[models.DayClose]:
    safe_limit, safe_offset = _clamp_paging(limit, offset)
    return (
        db.query(models.DayClose)
        .options(joinedload(models.DayClose.lines))
        .filter(models.DayClose.restaurant_id == restaurant_id)
        .order_by(models.DayClose.id.desc())
        .offset(safe_offset)
        .limit(safe_limit)
        .all()
    )


def warm_store_list_lookups(
    db: Session,
    *,
    handovers: list[models.KitchenHandover] | None = None,
    spoilage: list[models.SpoilageRecord] | None = None,
    closes: list[models.DayClose] | None = None,
) -> FeedLookups:
    handovers = handovers or []
    spoilage = spoilage or []
    closes = closes or []
    lookups = FeedLookups(db)
    user_ids: list[int] = []
    chef_ids: list[int] = []
    for h in handovers:
        if h.created_by_user_id:
            user_ids.append(h.created_by_user_id)
        if h.chef_id:
            chef_ids.append(h.chef_id)
    for row in spoilage:
        if row.user_id:
            user_ids.append(row.user_id)
        if row.chef_id:
            chef_ids.append(row.chef_id)
    for row in closes:
        if row.user_id:
            user_ids.append(row.user_id)
        if row.confirmer_user_id:
            user_ids.append(row.confirmer_user_id)
        if row.chef_id:
            chef_ids.append(row.chef_id)
    lookups.warm(
        user_ids=user_ids,
        chef_ids=chef_ids,
        handover_ids=[h.id for h in handovers],
        receipt_ids=[],
        zone_ids=[],
        photo_ids=[],
        supplier_ids=[],
        inventory_item_ids=[],
    )
    return lookups