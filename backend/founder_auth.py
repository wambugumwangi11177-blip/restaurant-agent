"""Founder console access — LEVIII platform, not a restaurant tenant role."""
from __future__ import annotations

from fastapi import Depends, HTTPException, status

import auth
import models
from database import get_db
from sqlalchemy.orm import Session


def is_founder(user: models.User) -> bool:
    return bool(getattr(user, "is_founder", False)) and user.is_active


async def require_founder(
    current_user: models.User = Depends(auth.get_current_user),
) -> models.User:
    if not is_founder(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Founder access only.")
    return current_user


def assert_not_founder_write(user: models.User) -> None:
    if is_founder(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Founder accounts are read-only.")


def founder_users(db: Session) -> list[models.User]:
    return (
        db.query(models.User)
        .filter(models.User.is_founder.is_(True), models.User.is_active.is_(True))
        .all()
    )