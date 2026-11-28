"""Notify founders when a new screen problem is reported (deduped)."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

import models
from ai.notify import notify_users
from founder_auth import founder_users
from time_utils import utcnow


def _dedupe_tag(restaurant_id: int, screen: str, message: str) -> str:
    key = f"{restaurant_id}:{screen}:{message[:80]}"
    return f"founder_problem:{hash(key) & 0xFFFFFFFF}"


def _already_notified(db: Session, user_id: int, tag: str) -> bool:
    rows = (
        db.query(models.Notification)
        .filter(
            models.Notification.user_id == user_id,
            models.Notification.event_type == "founder_problem",
        )
        .order_by(models.Notification.id.desc())
        .limit(40)
        .all()
    )
    return any(tag in (row.body or "") for row in rows)


def notify_founders_new_problem(
    db: Session,
    restaurant: models.Restaurant,
    error: models.ClientError,
) -> int:
    founders = founder_users(db)
    if not founders:
        return 0
    tag = _dedupe_tag(restaurant.id, error.screen, error.message)
    title = f"Problem · {restaurant.name or 'Restaurant'}"
    body = f"{error.screen}: {error.message[:200]} [{tag}]"
    since = utcnow() - timedelta(hours=24)
    duplicate = (
        db.query(models.ClientError.id)
        .filter(
            models.ClientError.restaurant_id == restaurant.id,
            models.ClientError.screen == error.screen,
            models.ClientError.message == error.message,
            models.ClientError.id != error.id,
            models.ClientError.created_at >= since,
            models.ClientError.resolved_at.is_(None),
        )
        .first()
    )
    if duplicate:
        return 0
    target_ids = [f.id for f in founders if not _already_notified(db, f.id, tag)]
    if not target_ids:
        return 0
    notify_users(
        db,
        target_ids,
        title,
        body,
        "founder_problem",
        url=f"/founder/{restaurant.id}",
    )
    return len(target_ids)