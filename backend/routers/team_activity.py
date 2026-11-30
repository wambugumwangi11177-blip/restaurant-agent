"""Team activity: the owner reads what each staff member did and what went
wrong on their screens, without anyone's password. Read only; nothing here
signs in as, or acts for, a staff member."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import func
from sqlalchemy.orm import Session

import auth
import models
from database import get_db
from routers.deps import get_or_create_restaurant, get_restaurant_or_none
from routers.eleven_owner import _require_owner
from schemas import StrictModel
from services.founder_problem_notify import notify_founders_new_problem
from services.team_activity_feed import build_team_activity
from time_utils import utcnow

router = APIRouter(tags=["team-activity"])

_REPORTS_PER_MINUTE = 20


class ClientErrorIn(StrictModel):
    kind: str = Field(pattern="^(script|request)$")
    screen: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=1000)
    status_code: int | None = Field(default=None, ge=100, le=599)


@router.post("/client-errors", status_code=202)
def report_client_error(
    body: ClientErrorIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    restaurant = get_restaurant_or_none(db, current_user)
    if restaurant is None:
        return {"stored": False}
    recent = (
        db.query(func.count(models.ClientError.id))
        .filter(
            models.ClientError.user_id == current_user.id,
            models.ClientError.created_at > utcnow() - timedelta(minutes=1),
        )
        .scalar()
    )
    if recent >= _REPORTS_PER_MINUTE:
        return {"stored": False}
    row = models.ClientError(
        restaurant_id=restaurant.id,
        user_id=current_user.id,
        kind=body.kind,
        screen=body.screen,
        message=body.message,
        status_code=body.status_code,
    )
    db.add(row)
    db.flush()
    notify_founders_new_problem(db, restaurant, row)
    db.commit()
    return {"stored": True}


@router.get("/eleven/team-activity")
def team_activity(
    person: int | None = Query(default=None),
    before: int | None = Query(default=None),
    limit: int = Query(default=60, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    return build_team_activity(
        db,
        restaurant,
        person=person,
        before=before,
        limit=limit,
        open_problems_only=True,
        include_operational_history=True,
    )