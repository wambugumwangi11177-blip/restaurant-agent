"""Founder console — read all restaurants; resolve screen problems only."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

import auth
import models
from database import get_db
from founder_auth import require_founder
from restaurant_scope import get_restaurant_by_id
from services.founder_console import restaurant_snapshot
from services.founder_list_queries import list_restaurant_snapshots_batched
from services.team_activity_feed import build_team_activity
from staff_audit import record_entry
from time_utils import utcnow

router = APIRouter(prefix="/founder", tags=["founder"])


@router.get("/restaurants")
def founder_restaurants(
    db: Session = Depends(get_db),
    _: models.User = Depends(require_founder),
):
    return {"restaurants": list_restaurant_snapshots_batched(db)}


@router.get("/restaurants/{restaurant_id}")
def founder_restaurant_detail(
    restaurant_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(require_founder),
):
    restaurant = get_restaurant_by_id(db, restaurant_id)
    return restaurant_snapshot(db, restaurant)


@router.get("/restaurants/{restaurant_id}/team-activity")
def founder_team_activity(
    restaurant_id: int,
    person: int | None = Query(default=None),
    before: int | None = Query(default=None),
    limit: int = Query(default=60, ge=1, le=200),
    db: Session = Depends(get_db),
    _: models.User = Depends(require_founder),
):
    restaurant = get_restaurant_by_id(db, restaurant_id)
    return build_team_activity(
        db,
        restaurant,
        person=person,
        before=before,
        limit=limit,
        open_problems_only=False,
        include_operational_history=True,
        problems_all_users=True,
    )


@router.post("/problems/{problem_id}/resolve")
def resolve_problem(
    problem_id: int,
    db: Session = Depends(get_db),
    actor: models.User = Depends(require_founder),
):
    row = db.query(models.ClientError).filter(models.ClientError.id == problem_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Not found.")
    if row.resolved_at is not None:
        return {"id": row.id, "status": "already_resolved"}
    row.resolved_at = utcnow()
    row.resolved_by_user_id = actor.id
    record_entry(
        db,
        row.restaurant_id,
        actor,
        "founder_problem_resolved",
        "client_error",
        f"{actor.email} marked a screen problem resolved.",
        entity_id=row.id,
        detail={"screen": row.screen},
    )
    db.commit()
    return {"id": row.id, "status": "resolved"}