"""Register opening float and closing drawer count."""
from __future__ import annotations

from sqlalchemy.orm import Session

import models
from bill_schedule import business_today


def phase_done(db: Session, restaurant_id: int, phase: str, day=None) -> bool:
    day = day or business_today()
    return (
        db.query(models.RegisterCheck.id)
        .filter(
            models.RegisterCheck.restaurant_id == restaurant_id,
            models.RegisterCheck.business_date == day,
            models.RegisterCheck.phase == phase,
        )
        .first()
        is not None
    )


def latest_open_float_kes(db: Session, restaurant_id: int, day=None) -> float | None:
    day = day or business_today()
    row = (
        db.query(models.RegisterCheck)
        .filter(
            models.RegisterCheck.restaurant_id == restaurant_id,
            models.RegisterCheck.business_date == day,
            models.RegisterCheck.phase == "open",
        )
        .first()
    )
    return (row.counted_cents / 100.0) if row else None