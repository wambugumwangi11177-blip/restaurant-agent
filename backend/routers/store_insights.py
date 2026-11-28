"""What we noticed — inbox cards and human approval."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy.orm import Session

import auth
import models
from database import get_db
from routers.deps import get_or_create_restaurant
from schemas import StrictModel
from services import store_insights
from services.approval_workflow import resolve_reminder
from store_access import require_store_role

router = APIRouter(prefix="/store", tags=["store"])


class InsightResolveIn(StrictModel):
    decision: str = Field(pattern=r"^(approve|decline|dismiss|revise)$")
    note: str = ""
    suggested_change: str | None = None


@router.post("/insights/{insight_id}/resolve")
async def resolve_insight(
    insight_id: int,
    body: InsightResolveIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    require_store_role(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    row = (
        db.query(models.StoreInsight)
        .filter(models.StoreInsight.id == insight_id, models.StoreInsight.restaurant_id == restaurant.id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Not found.")
    try:
        store_insights.resolve_insight(
            db,
            row,
            current_user,
            decision=body.decision,
            note=body.note,
            suggested_change=body.suggested_change,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        from services.insight_apply import InsightApplyError

        if isinstance(exc, InsightApplyError):
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        raise
    if body.decision in ("approve", "decline", "dismiss"):
        resolve_reminder(db, restaurant.id, "insight", row.id)
    db.commit()
    return {"id": row.id, "status": row.status, "applied_at": row.applied_at.isoformat() if row.applied_at else None}