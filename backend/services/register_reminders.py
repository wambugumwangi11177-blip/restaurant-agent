"""Opening-float and closing-drawer reminders — controllers/managers; escalate to owner."""
from __future__ import annotations

from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

import models
from ai.notify import notify_user, notify_users
from bill_schedule import business_today
from services.register_checks import phase_done

NAIROBI = ZoneInfo("Africa/Nairobi")
_REPEAT_MINUTES = (0, 30, 60, 90)


def _parse_hhmm(raw: str) -> time:
    text = (raw or "08:00").strip()
    try:
        hour, minute = text.split(":", 1)
        return time(int(hour), int(minute))
    except (ValueError, TypeError):
        return time(8, 0)


def _cash_staff(db: Session, tenant_id: int) -> list[models.User]:
    out: list[models.User] = []
    for role in (models.StaffRole.CONTROLLER, models.StaffRole.MANAGER):
        out.extend(
            db.query(models.User)
            .filter(
                models.User.tenant_id == tenant_id,
                models.User.staff_role == role,
                models.User.is_active.is_(True),
            )
            .all()
        )
    return out


def _owners(db: Session, tenant_id: int) -> list[models.User]:
    return (
        db.query(models.User)
        .filter(
            models.User.tenant_id == tenant_id,
            models.User.role.in_((models.Role.ADMIN, models.Role.SUPERADMIN)),
            models.User.is_active.is_(True),
        )
        .all()
    )


def _tag_sent(db: Session, user_id: int, tag: str) -> bool:
    rows = (
        db.query(models.Notification)
        .filter(
            models.Notification.user_id == user_id,
            models.Notification.event_type == "register_reminder",
        )
        .order_by(models.Notification.id.desc())
        .limit(30)
        .all()
    )
    return any(tag in (r.body or "") for r in rows)


_PHASES = {
    "open": {
        "title": "Confirm opening float",
        "body": "Count the cash in the drawer and confirm the opening float.",
        "escalation_title": "Opening float still missing",
        "escalation_body": "The drawer opening count has not been confirmed today.",
    },
    "close": {
        "title": "Count the drawer",
        "body": "Count the cash in the drawer and confirm the closing count.",
        "escalation_title": "Closing drawer count still missing",
        "escalation_body": "The drawer closing count has not been confirmed today.",
    },
}


def _remind_phase(db: Session, restaurant: models.Restaurant, phase: str, due_at: datetime, day, local_now: datetime) -> int:
    if local_now < due_at or phase_done(db, restaurant.id, phase, day):
        return 0
    words = _PHASES[phase]
    elapsed = int((local_now - due_at).total_seconds() // 60)
    stage = max(s for s in _REPEAT_MINUTES if elapsed >= s)
    tag = f"register_{phase}:{restaurant.id}:{day.isoformat()}:{stage}"
    sent = 0
    for user in _cash_staff(db, restaurant.tenant_id):
        if _tag_sent(db, user.id, tag):
            continue
        notify_user(
            db,
            user.id,
            title=words["title"],
            body=f"{words['body']} [{tag}]",
            url="/store/cash-close",
            event_type="register_reminder",
        )
        sent += 1
    if stage >= _REPEAT_MINUTES[-1]:
        owners = _owners(db, restaurant.tenant_id)
        otag = f"register_{phase}_escalation:{restaurant.id}:{day.isoformat()}"
        if owners and not _tag_sent(db, owners[0].id, otag):
            notify_users(
                db,
                [o.id for o in owners],
                words["escalation_title"],
                f"{words['escalation_body']} [{otag}]",
                "register_reminder",
                url="/eleven",
            )
            sent += 1
    return sent


def process_register_reminders(db: Session, restaurant_id: int) -> int:
    from services.day_close_reminders import _parse_hhmm as parse_close

    restaurant = db.query(models.Restaurant).filter(models.Restaurant.id == restaurant_id).first()
    if restaurant is None:
        return 0
    local_now = datetime.now(NAIROBI)
    day = business_today()
    open_at = datetime.combine(day, _parse_hhmm(restaurant.register_open_reminder_time), tzinfo=NAIROBI)
    close_at = datetime.combine(day, parse_close(restaurant.day_close_reminder_time), tzinfo=NAIROBI)
    return (
        _remind_phase(db, restaurant, "open", open_at, day, local_now)
        + _remind_phase(db, restaurant, "close", close_at, day, local_now)
    )


def process_all_register_reminders(db: Session) -> int:
    return sum(process_register_reminders(db, rid) for rid in [r.id for r in db.query(models.Restaurant.id).all()])


def register_duty_cards(db: Session, restaurant: models.Restaurant, viewer: models.User) -> list[dict]:
    from services.day_close_reminders import _parse_hhmm as parse_close
    from datetime import timezone as tz

    local_now = datetime.now(NAIROBI)
    day = business_today()
    open_at = datetime.combine(day, _parse_hhmm(restaurant.register_open_reminder_time), tzinfo=NAIROBI)
    cards: list[dict] = []
    open_done = phase_done(db, restaurant.id, "open", day)
    close_done = phase_done(db, restaurant.id, "close", day)
    cash_roles = (models.StaffRole.CONTROLLER, models.StaffRole.MANAGER)
    if local_now >= open_at and not open_done:
        ts = open_at.astimezone(tz.utc).replace(tzinfo=None).isoformat()
        if viewer.staff_role in cash_roles:
            cards.append({
                "id": int(day.strftime("%Y%m%d")) + 50,
                "kind": "register_open",
                "status": "needs_approval",
                "headline": "Confirm the opening float in the drawer.",
                "action": "Opening float",
                "actor_staff_role": "controller",
                "created_at": ts,
                "user_id": viewer.id,
                "requester_user_id": viewer.id,
            })
        elif viewer.staff_role == models.StaffRole.STOCKKEEPER:
            cards.append({
                "id": int(day.strftime("%Y%m%d")) + 50,
                "kind": "register_open",
                "status": "needs_approval",
                "headline": "Waiting on Accountant to confirm opening float.",
                "action": "Opening float",
                "actor_staff_role": "controller",
                "created_at": ts,
            })
    close_reminder = datetime.combine(day, parse_close(restaurant.day_close_reminder_time), tzinfo=NAIROBI)
    if local_now >= close_reminder and not close_done and viewer.staff_role in cash_roles:
        ts = close_reminder.astimezone(tz.utc).replace(tzinfo=None).isoformat()
        cards.append({
            "id": int(day.strftime("%Y%m%d")) + 51,
            "kind": "register_close",
            "status": "needs_approval",
            "headline": "Confirm the closing drawer count with cash close.",
            "action": "Drawer count",
            "actor_staff_role": "controller",
            "created_at": ts,
            "user_id": viewer.id,
            "requester_user_id": viewer.id,
        })
    return cards