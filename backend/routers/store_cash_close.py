"""Cash + M-Pesa day close — controllers and managers only."""
from __future__ import annotations

from datetime import datetime, time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy.orm import Session

import auth
import models
from bill_schedule import business_today
from database import get_db
from routers.deps import get_or_create_restaurant
from schemas import StrictModel
from staff_audit import record_entry
from store_access import unlocked_modules
from time_utils import utcnow

router = APIRouter(prefix="/store", tags=["store"])


class CashCloseIn(StrictModel):
    cash_counted_kes: float = Field(ge=0)
    mpesa_counted_kes: float = Field(ge=0)
    register_drawer_kes: float = Field(ge=0)
    notes: str = ""


class RegisterOpenIn(StrictModel):
    opening_float_kes: float = Field(ge=0)
    notes: str = ""


def _cash_roles(user: models.User) -> bool:
    if user.role in (models.Role.ADMIN, models.Role.SUPERADMIN):
        return True
    return user.staff_role in (models.StaffRole.CONTROLLER, models.StaffRole.MANAGER)


def _require_cash_access(db: Session, user: models.User) -> None:
    if not _cash_roles(user):
        raise HTTPException(status_code=403, detail="Only the accountant or floor manager records cash.")
    modules = unlocked_modules(db, user)
    if "*" not in modules and "day-close" not in modules:
        raise HTTPException(status_code=403, detail="Answer the questions first. This part is still locked.")


def _expected_cash_cents(db: Session, restaurant_id: int, day) -> tuple[int | None, bool]:
    from ai.cash_reconciliation.intelligence import expected_cash_amount_cents

    start = datetime.combine(day, time.min)
    end = datetime.combine(day, time.max)
    has_orders = (
        db.query(models.Order.id)
        .filter(models.Order.restaurant_id == restaurant_id, models.Order.created_at >= start)
        .first()
        is not None
    )
    if not has_orders:
        return None, True
    return expected_cash_amount_cents(db, restaurant_id, start, end), False


@router.get("/cash-close/status")
async def cash_close_status(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    _require_cash_access(db, current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    day = business_today()
    row = (
        db.query(models.DayCashClose)
        .filter(models.DayCashClose.restaurant_id == restaurant.id, models.DayCashClose.business_date == day)
        .first()
    )
    expected_cash, pending = _expected_cash_cents(db, restaurant.id, day)
    stock_closed = (
        db.query(models.DayClose.id)
        .filter(models.DayClose.restaurant_id == restaurant.id, models.DayClose.created_at >= datetime.combine(day, time.min))
        .first()
        is not None
    )
    from services.register_checks import latest_open_float_kes, phase_done

    payload = {
        "business_date": day.isoformat(),
        "stock_closed": stock_closed,
        "cash_closed": row is not None,
        "register_open_done": phase_done(db, restaurant.id, "open", day),
        "register_close_done": phase_done(db, restaurant.id, "close", day),
        "opening_float_kes": latest_open_float_kes(db, restaurant.id, day),
        "expected_pending": pending if row is None else row.expected_pending,
        "reminder_time": restaurant.day_close_reminder_time or "22:00",
        "register_open_reminder_time": restaurant.register_open_reminder_time or "08:00",
    }
    if row is None:
        if expected_cash is not None:
            payload["expected_cash_kes"] = expected_cash / 100.0
        return payload
    payload["cash_counted_kes"] = row.cash_counted_cents / 100.0
    payload["mpesa_counted_kes"] = row.mpesa_counted_cents / 100.0
    if row.expected_cash_cents is not None:
        payload["expected_cash_kes"] = row.expected_cash_cents / 100.0
    return payload


@router.post("/cash-close", status_code=201)
async def save_cash_close(
    body: CashCloseIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    _require_cash_access(db, current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    day = business_today()
    existing = (
        db.query(models.DayCashClose)
        .filter(models.DayCashClose.restaurant_id == restaurant.id, models.DayCashClose.business_date == day)
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="Cash for today is already closed.")
    from services.register_checks import phase_done

    if not phase_done(db, restaurant.id, "open", day):
        raise HTTPException(status_code=400, detail="Confirm the opening float first.")
    user = db.query(models.User).filter(models.User.id == current_user.id).first()
    expected_cash, pending = _expected_cash_cents(db, restaurant.id, day)
    row = models.DayCashClose(
        restaurant_id=restaurant.id,
        business_date=day,
        user_id=user.id,
        cash_counted_cents=round(body.cash_counted_kes * 100),
        mpesa_counted_cents=round(body.mpesa_counted_kes * 100),
        expected_cash_cents=expected_cash,
        expected_mpesa_cents=None,
        expected_pending=pending,
        status="reported",
        notes=body.notes.strip(),
    )
    db.add(row)
    if not phase_done(db, restaurant.id, "close", day):
        db.add(
            models.RegisterCheck(
                restaurant_id=restaurant.id,
                business_date=day,
                phase="close",
                counted_cents=round(body.register_drawer_kes * 100),
                user_id=user.id,
                notes=body.notes.strip(),
            )
        )
    record_entry(
        db,
        restaurant.id,
        user,
        "cash_close_recorded",
        "day_cash_close",
        f"{user.email} recorded today's cash and M-Pesa counts.",
        entity_id=None,
        detail={"business_date": day.isoformat(), "expected_pending": pending},
    )
    db.commit()
    from ai.notify import notify_users

    owners = db.query(models.User).filter(
        models.User.tenant_id == user.tenant_id,
        models.User.role.in_((models.Role.ADMIN, models.Role.SUPERADMIN)),
        models.User.is_active.is_(True),
    ).all()
    if owners:
        notify_users(
            db,
            [o.id for o in owners],
            "Cash close recorded",
            "Today's cash and M-Pesa counts were keyed.",
            "day_cash_close",
            url="/eleven",
        )
    return {"status": "reported", "expected_pending": pending}


@router.post("/register/open", status_code=201)
async def register_open(
    body: RegisterOpenIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    _require_cash_access(db, current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    from services.register_checks import phase_done

    day = business_today()
    if phase_done(db, restaurant.id, "open", day):
        raise HTTPException(status_code=409, detail="Opening float already confirmed today.")
    user = db.query(models.User).filter(models.User.id == current_user.id).first()
    row = models.RegisterCheck(
        restaurant_id=restaurant.id,
        business_date=day,
        phase="open",
        counted_cents=round(body.opening_float_kes * 100),
        user_id=user.id,
        notes=body.notes.strip(),
    )
    db.add(row)
    record_entry(
        db,
        restaurant.id,
        user,
        "register_open_recorded",
        "register_check",
        f"{user.email} confirmed today's opening float.",
        entity_id=None,
        detail={"business_date": day.isoformat(), "float_kes": body.opening_float_kes},
    )
    db.commit()
    return {"status": "open", "opening_float_kes": body.opening_float_kes}