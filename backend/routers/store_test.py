"""Test-stack helpers (gated by SEED_TEST_DATA)."""
from __future__ import annotations

import os

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import Field
from sqlalchemy.orm import Session

import auth
import models
from time_utils import utcnow
from database import get_db
from leviii_test_seed import SeedError, reset_jack_empty_journey
from routers.deps import get_or_create_restaurant
from schemas import StrictModel
from urllib.parse import urlparse

import storage
from services import engine_triggers
from services.day_close_reminders import process_day_close_reminders

router = APIRouter(prefix="/test", tags=["test-stack"])


def _require_test_stack() -> None:
    if os.getenv("SEED_TEST_DATA", "").strip().lower() not in ("1", "true", "yes"):
        raise HTTPException(status_code=403, detail="Not available.")


def _require_reset_key(x_test_stack_key: str | None = Header(default=None)) -> None:
    expected = os.getenv("TEST_STACK_RESET_KEY", "").strip()
    if expected and x_test_stack_key != expected:
        raise HTTPException(status_code=403, detail="Invalid test stack key.")


@router.post("/jack-empty/reset")
async def reset_jack_empty(
    db: Session = Depends(get_db),
    _: None = Depends(_require_test_stack),
    __: None = Depends(_require_reset_key),
):
    try:
        log = reset_jack_empty_journey(db)
    except SeedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"reset_failed: {exc.__class__.__name__}: {exc}") from exc
    return {"status": "ok", "log": log}


@router.get("/storage-probe")
async def storage_probe(_: None = Depends(_require_test_stack)):
    """Round-trip object storage without returning secrets."""
    import os as _os

    key = storage.save(b"leviii-probe", content_type="text/plain")
    ok = storage.exists(key)
    payload = storage.load(key) if ok else b""
    storage.delete(key)
    endpoint = _os.getenv("STORAGE_S3_ENDPOINT_URL", "").strip()
    bucket = _os.getenv("STORAGE_S3_BUCKET", "").strip()
    backend = _os.getenv("STORAGE_BACKEND", "local").lower()
    using_s3 = bool(bucket) and (backend == "s3" or _os.getenv("STORAGE_PREFER_S3", "").strip().lower() in ("1", "true", "yes"))
    return {
        "backend": "s3" if using_s3 else "local",
        "round_trip_ok": ok and payload == b"leviii-probe",
        "bucket_set": bool(bucket),
        "endpoint_host": urlparse(endpoint).hostname if endpoint else None,
    }


@router.post("/reorder-draft")
async def run_reorder_draft(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
    _: None = Depends(_require_test_stack),
):
    if current_user.staff_role not in (models.StaffRole.STOCKKEEPER, models.StaffRole.OWNER) and current_user.role not in (
        models.Role.ADMIN,
        models.Role.SUPERADMIN,
    ):
        raise HTTPException(status_code=403, detail="Store or owner only.")
    restaurant = get_or_create_restaurant(db, current_user)
    count = engine_triggers.maybe_draft_reorders(db, restaurant.id)
    db.commit()
    return {"drafted": count}


class DayCloseReminderIn(StrictModel):
    reminder_time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


@router.post("/day-close-reminders")
async def run_day_close_reminders(
    body: DayCloseReminderIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
    _: None = Depends(_require_test_stack),
):
    """Move the close reminder time (HH:MM EAT) and fire the reminders due now."""
    if current_user.role not in (models.Role.ADMIN, models.Role.SUPERADMIN):
        raise HTTPException(status_code=403, detail="Owner only.")
    restaurant = get_or_create_restaurant(db, current_user)
    restaurant.day_close_reminder_time = body.reminder_time
    db.commit()
    return {"sent": process_day_close_reminders(db, restaurant.id)}


class RegisterReminderIn(StrictModel):
    open_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    close_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


@router.post("/register-reminders")
async def run_register_reminders(
    body: RegisterReminderIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
    _: None = Depends(_require_test_stack),
):
    """Move the register open and close reminder times (HH:MM EAT) and fire what is due now."""
    if current_user.role not in (models.Role.ADMIN, models.Role.SUPERADMIN):
        raise HTTPException(status_code=403, detail="Owner only.")
    from services.register_reminders import process_register_reminders

    restaurant = get_or_create_restaurant(db, current_user)
    if body.open_time:
        restaurant.register_open_reminder_time = body.open_time
    if body.close_time:
        restaurant.day_close_reminder_time = body.close_time
    db.commit()
    return {"sent": process_register_reminders(db, restaurant.id)}


@router.post("/register-reset")
async def reset_register_today(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
    _: None = Depends(_require_test_stack),
):
    """Forget today's register open, register close and cash close so they can be done again."""
    if current_user.role not in (models.Role.ADMIN, models.Role.SUPERADMIN):
        raise HTTPException(status_code=403, detail="Owner only.")
    from bill_schedule import business_today

    restaurant = get_or_create_restaurant(db, current_user)
    day = business_today()
    checks = db.query(models.RegisterCheck).filter(
        models.RegisterCheck.restaurant_id == restaurant.id, models.RegisterCheck.business_date == day
    ).delete(synchronize_session=False)
    cash = db.query(models.DayCashClose).filter(
        models.DayCashClose.restaurant_id == restaurant.id, models.DayCashClose.business_date == day
    ).delete(synchronize_session=False)
    db.commit()
    return {"register_checks": checks, "cash_closes": cash}


@router.post("/insight-scan")
async def run_insight_scan(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
    _: None = Depends(_require_test_stack),
):
    """Run the insight detectors for the owner's restaurant now."""
    if current_user.role not in (models.Role.ADMIN, models.Role.SUPERADMIN):
        raise HTTPException(status_code=403, detail="Owner only.")
    from services.insight_scan import scan_restaurant

    restaurant = get_or_create_restaurant(db, current_user)
    created = scan_restaurant(db, restaurant.id)
    db.commit()
    return {"created": created}


class InsightSeedIn(StrictModel):
    insight_type: str = "slow_mover"
    touches_money: bool = False
    noticed: str = "Flour has not moved in two weeks."
    actor: str | None = None
    item_id: int | None = None
    cost_per_unit: float | None = Field(default=None, ge=0)
    par_level: float | None = Field(default=None, ge=0)


@router.post("/store-insight")
async def seed_store_insight(
    body: InsightSeedIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
    _: None = Depends(_require_test_stack),
):
    if current_user.role not in (models.Role.ADMIN, models.Role.SUPERADMIN):
        raise HTTPException(status_code=403, detail="Owner only.")
    from services import store_insights as insight_service

    restaurant = get_or_create_restaurant(db, current_user)
    action: dict = {"action": "log_only", "dedupe_key": f"e2e:{body.insight_type}:{body.touches_money}:{utcnow().timestamp()}"}
    if body.item_id is not None and body.cost_per_unit is not None:
        action.update(action="set_item_cost", item_id=body.item_id, cost_per_unit=body.cost_per_unit)
    elif body.item_id is not None and body.par_level is not None:
        action.update(action="set_par_level", item_id=body.item_id, par_level=body.par_level)
    row = insight_service.create_insight(
        db,
        restaurant.id,
        insight_type=body.insight_type,
        noticed=body.noticed,
        why_it_matters="Shelf space and margin if you ignore it.",
        suggested_change="Lower par or run a special.",
        action=action,
        touches_money=body.touches_money,
    )
    if body.actor and not body.touches_money:
        row.actor_staff_role = body.actor
    db.commit()
    return {"id": row.id, "kind": "insight", "touches_money": row.touches_money}



class FounderProvisionIn(StrictModel):
    email: str = Field(min_length=6, max_length=200)
    password: str = Field(min_length=8, max_length=200)


@router.post("/founder")
async def provision_test_founder(
    body: FounderProvisionIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
    _: None = Depends(_require_test_stack),
):
    """Create or update a @leviii.test founder login on the test stack only.

    The password is never returned or logged. Production leaves SEED_TEST_DATA unset.
    """
    if current_user.role not in (models.Role.ADMIN, models.Role.SUPERADMIN):
        raise HTTPException(status_code=403, detail="Owner only.")
    email = body.email.strip().lower()
    if not email.endswith("@leviii.test"):
        raise HTTPException(status_code=400, detail="Test founder emails must use @leviii.test.")
    auth.require_strong_password(body.password)
    tenant = db.query(models.Tenant).filter(models.Tenant.name == "LEVIII Platform").first()
    if tenant is None:
        tenant = models.Tenant(name="LEVIII Platform")
        db.add(tenant)
        db.flush()
    user = db.query(models.User).filter(models.User.email == email).first()
    created = user is None
    if user is None:
        user = models.User(
            tenant_id=tenant.id,
            email=email,
            role=models.Role.SUPERADMIN,
            is_active=True,
            is_email_verified=True,
            must_change_password=False,
            password_reset_required=False,
            token_version=0,
        )
        db.add(user)
    user.hashed_password = auth.get_password_hash(body.password)
    user.is_founder = True
    user.is_active = True
    user.must_change_password = False
    user.password_reset_required = False
    user.role = models.Role.SUPERADMIN
    user.staff_role = None
    user.tenant_id = tenant.id
    user.token_version = (user.token_version or 0) + 1
    db.commit()
    return {"id": user.id, "email": user.email, "is_founder": True, "created": created}
