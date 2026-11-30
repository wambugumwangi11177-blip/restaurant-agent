"""Approval cards, reminders, and requester notifications (plain language)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

import models
from ai.notify import notify_user
from money_visibility import money_keys_in
from time_utils import utcnow

NAIROBI = ZoneInfo("Africa/Nairobi")

_ACTOR_ROLE: dict[str, str] = {
    "waste": "owner",
    "spoilage": "owner",
    "close": "owner",
    "cost": "owner",
    "handover": "owner",
    "schedule": "owner",
    "delivery": "owner",
    "zone_photo": "owner",
    "restock": "owner",
    "restock_place": "stockkeeper",
    "cost_unknown": "owner",
    "day_close_stock": "stockkeeper",
    "day_close_cash": "controller",
    "insight": "owner",
    "bill_due": "owner",
    "register_open": "controller",
    "register_close": "controller",
}

_REMINDER_STAGE_COUNT = 4  # immediate, +30m, +2h, next day 09:00 Nairobi

_TYPE_LABEL: dict[str, str] = {
    "waste": "Write-off",
    "spoilage": "Write-off",
    "restock": "Restock",
    "restock_place": "Place order",
    "handover": "Handover",
    "delivery": "Delivery",
    "close": "Day close",
    "cost": "New cost",
    "schedule": "Schedule change",
    "zone_photo": "Zone photo",
    "cost_unknown": "Bill amount needed",
    "day_close_stock": "Stock close",
    "day_close_cash": "Cash close",
    "insight": "What we noticed",
    "bill_due": "Bill due",
    "register_open": "Opening float",
    "register_close": "Drawer count",
}


def _next_day_9am_nairobi_after(created_naive_utc: datetime) -> datetime:
    local = created_naive_utc.replace(tzinfo=timezone.utc).astimezone(NAIROBI)
    target_local = datetime.combine(local.date() + timedelta(days=1), datetime.min.time().replace(hour=9), tzinfo=NAIROBI)
    return target_local.astimezone(timezone.utc).replace(tzinfo=None)


def _due_at_for_stage(created: datetime, stage_index: int) -> datetime:
    created = created or utcnow()
    if stage_index == 0:
        return created
    if stage_index == 1:
        return created + timedelta(minutes=30)
    if stage_index == 2:
        return created + timedelta(hours=2)
    return _next_day_9am_nairobi_after(created)


def _actor_label(role: str) -> str:
    role = (role or "owner").lower()
    return {
        "owner": "Owner",
        "manager": "Manager",
        "controller": "Accountant",
        "stockkeeper": "Store",
    }.get(role, role.title())


def viewer_is_actor(user: models.User, actor_role: str) -> bool:
    if user.role in (models.Role.SUPERADMIN, models.Role.ADMIN):
        return actor_role == "owner"
    if user.staff_role and user.staff_role.value == actor_role:
        return True
    return False


def _viewer_sees_money(user: models.User) -> bool:
    if user.role in (models.Role.SUPERADMIN, models.Role.ADMIN):
        return True
    return user.staff_role == models.StaffRole.CONTROLLER


def format_relative_nairobi(iso: str | None) -> str | None:
    if not iso:
        return None
    try:
        raw = iso.replace("Z", "+00:00")
        if "T" not in raw:
            return iso
        dt = datetime.fromisoformat(raw)
        local = dt.replace(tzinfo=timezone.utc).astimezone(NAIROBI) if dt.tzinfo is None else dt.astimezone(NAIROBI)
        today = datetime.now(NAIROBI).date()
        if local.date() == today:
            return f"Today {local.strftime('%H:%M')}"
        if local.date() == today - timedelta(days=1):
            return f"Yesterday {local.strftime('%H:%M')}"
        return local.strftime("%d %b %H:%M")
    except ValueError:
        return iso[:16] if len(iso) > 16 else iso


def approval_type_label(kind: str) -> str:
    return _TYPE_LABEL.get(kind, kind.replace("_", " ").title() or "Request")


def approval_reason_line(item: dict) -> str | None:
    kind = item.get("kind") or ""
    if kind in ("waste", "spoilage"):
        reason = (item.get("reason_text") or "").strip() or (item.get("reason_code") or "").strip()
        return reason or None
    ai = item.get("ai") or {}
    note = (ai.get("note") or "").strip() if isinstance(ai, dict) else None
    if note:
        return note
    if kind == "restock":
        return (item.get("headline") or "").strip() or None
    return None


def approval_detail_bullets(item: dict, viewer: models.User) -> list[str]:
    kind = item.get("kind") or ""
    lines: list[str] = []
    if kind in ("waste", "spoilage"):
        qty = item.get("quantity")
        unit = item.get("unit") or ""
        name = item.get("item_name") or "stock"
        if qty is not None:
            lines.append(f"{name} — {qty:g} {unit}".strip())
        reason = (item.get("reason_text") or "").strip() or (item.get("reason_code") or "")
        if reason:
            lines.append(f"Reason: {reason}")
    elif kind == "close":
        lines.append(item.get("headline") or "Day close with a count difference")
    elif kind in ("cost", "cost_unknown"):
        lines.append(item.get("label") or item.get("headline") or "Bill")
        if kind == "cost_unknown":
            lines.append("Key the amount from the bill photo.")
        if _viewer_sees_money(viewer) and item.get("amount_cents") is not None:
            lines.append(f"Amount: {(item['amount_cents'] / 100):,.0f} KES")
    elif kind == "schedule":
        lines.append("Weekly hours break a team rule.")
    elif kind == "restock":
        lines.append(item.get("headline") or "Restock order")
    elif kind == "insight":
        if item.get("approval_insight_why"):
            lines.append(item["approval_insight_why"])
        if item.get("approval_insight_suggested"):
            lines.append(f"Suggested: {item['approval_insight_suggested']}")
    else:
        if item.get("headline"):
            lines.append(item["headline"])
    who = item.get("person_name") or item.get("created_by")
    if who:
        lines.append(f"Asked by {who}")
    when = format_relative_nairobi(item.get("created_at"))
    if when:
        lines.append(when)
    return lines


def _actor_role_for_item(item: dict) -> str:
    custom = item.get("actor_staff_role")
    if custom:
        return str(custom)
    if item.get("kind") == "insight" and item.get("actor_staff_role"):
        return str(item["actor_staff_role"])
    return _ACTOR_ROLE.get(item.get("kind") or "", "owner")


def enrich_approval_item(item: dict, viewer: models.User) -> dict:
    from services.owner_display import owner_facing_label, owner_facing_text

    kind = item.get("kind") or ""
    if item.get("label"):
        item = {**item, "label": owner_facing_label(item["label"])}
    if item.get("headline"):
        item = {**item, "headline": owner_facing_text(item["headline"])}
    if item.get("emphasis"):
        item = {**item, "emphasis": owner_facing_label(item["emphasis"])}
    actor_role = _actor_role_for_item(item)
    is_actor = viewer_is_actor(viewer, actor_role)
    waiting = _actor_label(actor_role)
    type_label = approval_type_label(kind if kind != "spoilage" else "waste")
    reason = approval_reason_line(item)
    bullets = approval_detail_bullets(item, viewer)
    if is_actor and item.get("status") == "needs_approval":
        card_title = type_label
        card_subtitle = bullets[0] if bullets else (item.get("action") or "")
    elif item.get("status") == "needs_approval":
        card_title = f"Waiting on {waiting}"
        card_subtitle = type_label
    else:
        card_title = ""
        card_subtitle = ""
    out = dict(item)
    if not _viewer_sees_money(viewer):
        for key in money_keys_in(out):
            if key in out:
                out.pop(key, None)
    out["approval_type_label"] = type_label
    out["approval_reason_line"] = reason
    out["approval_needs_you"] = bool(is_actor and item.get("status") == "needs_approval")
    out["approval_card_title"] = card_title
    out["approval_card_subtitle"] = card_subtitle
    out["approval_detail_bullets"] = bullets
    out["approval_viewer_is_actor"] = is_actor
    out["approval_waiting_on"] = waiting if item.get("status") == "needs_approval" else None
    out["approval_when_label"] = format_relative_nairobi(item.get("created_at"))
    return out


def _dispatch_reminder(db: Session, row: models.ApprovalReminder, stage_index: int) -> None:
    restaurant = db.query(models.Restaurant).filter(models.Restaurant.id == row.restaurant_id).first()
    if not restaurant:
        return
    targets = db.query(models.User).filter(
        models.User.tenant_id == restaurant.tenant_id,
        models.User.is_active.is_(True),
    ).all()
    actor_users = [u for u in targets if viewer_is_actor(u, row.actor_staff_role)]
    plain_kind = row.kind.replace("_", " ")
    if stage_index == 0:
        title = "Needs a decision"
        body = f"A {plain_kind} item is waiting for you."
    else:
        title = "Still needs a decision"
        body = f"A {plain_kind} item is still waiting."
    inbox_url = "/store/requests" if (row.actor_staff_role or "owner") != "owner" else "/eleven/approvals"
    for u in actor_users:
        notify_user(db, u.id, title, body, "approval_reminder", url=inbox_url)


def ensure_reminder_row(
    db: Session,
    restaurant_id: int,
    kind: str,
    entity_id: int,
    requester_user_id: int | None,
    actor_role: str = "owner",
) -> models.ApprovalReminder:
    row = db.query(models.ApprovalReminder).filter(
        models.ApprovalReminder.restaurant_id == restaurant_id,
        models.ApprovalReminder.kind == kind,
        models.ApprovalReminder.entity_id == entity_id,
    ).first()
    created = row is None
    if row is None:
        row = models.ApprovalReminder(
            restaurant_id=restaurant_id,
            kind=kind,
            entity_id=entity_id,
            requester_user_id=requester_user_id,
            actor_staff_role=actor_role,
            stage=0,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    if created or (row.stage == 0 and row.last_sent_at is None):
        _dispatch_reminder(db, row, 0)
        row.stage = 1
        row.last_sent_at = utcnow()
        db.commit()
    return row


def process_due_reminders(db: Session, restaurant_id: int) -> None:
    now = utcnow()
    pending = db.query(models.ApprovalReminder).filter(
        models.ApprovalReminder.restaurant_id == restaurant_id,
        models.ApprovalReminder.resolved_at.is_(None),
    ).all()
    for row in pending:
        while row.stage < _REMINDER_STAGE_COUNT:
            idx = row.stage
            due = _due_at_for_stage(row.created_at or now, idx)
            if now < due:
                break
            _dispatch_reminder(db, row, idx)
            row.last_sent_at = now
            row.stage = idx + 1
            db.commit()


_BACKFILL_LIMIT = 200


def backfill_missing_reminders(db: Session) -> int:
    """Insert reminder rows for pending items that never got one at write time.

    Does not notify. The scheduler's due-reminder pass sends the first stage.
    One insert for the whole batch, so a read of the approvals feed stays read-only.
    """
    from bill_schedule import business_today, reminder_bucket

    wanted: list[tuple] = []

    def add(restaurant_id, kind, entity_id, requester_id, role="owner"):
        if entity_id is None:
            return
        wanted.append((int(restaurant_id), kind, int(entity_id), requester_id, role))

    for row in (
        db.query(models.ScheduleChangeRequest)
        .filter(models.ScheduleChangeRequest.status == "needs_approval")
        .limit(_BACKFILL_LIMIT)
    ):
        add(row.restaurant_id, "schedule", row.id, row.proposed_by_user_id)
    for row in (
        db.query(models.PurchaseOrder)
        .filter(models.PurchaseOrder.status == "PENDING")
        .limit(_BACKFILL_LIMIT)
    ):
        add(row.restaurant_id, "restock", row.id, row.requested_by_user_id)
    for row in (
        db.query(models.DeliveryReceipt)
        .filter(
            models.DeliveryReceipt.record_source != "import",
            models.DeliveryReceipt.owner_review_status == "needs_approval",
        )
        .limit(_BACKFILL_LIMIT)
    ):
        add(row.restaurant_id, "delivery", row.id, row.received_by_user_id)
    for row in (
        db.query(models.DeliveryReceipt)
        .join(models.DeliveryVisionCheck, models.DeliveryVisionCheck.receipt_id == models.DeliveryReceipt.id)
        .filter(
            models.DeliveryReceipt.record_source != "import",
            models.DeliveryVisionCheck.status == "unavailable",
            models.DeliveryReceipt.owner_review_status.notin_(("approved", "declined")),
        )
        .limit(_BACKFILL_LIMIT)
    ):
        add(row.restaurant_id, "delivery", row.id, row.received_by_user_id)
    for row in (
        db.query(models.KitchenHandover)
        .filter(
            models.KitchenHandover.record_source != "import",
            models.KitchenHandover.owner_review_status == "needs_approval",
        )
        .limit(_BACKFILL_LIMIT)
    ):
        add(row.restaurant_id, "handover", row.id, row.created_by_user_id)
    for row in (
        db.query(models.KitchenHandover)
        .join(models.HandoverVisionCheck, models.HandoverVisionCheck.handover_id == models.KitchenHandover.id)
        .filter(
            models.KitchenHandover.record_source != "import",
            models.HandoverVisionCheck.status == "unavailable",
            models.KitchenHandover.owner_review_status.notin_(("approved", "declined")),
        )
        .limit(_BACKFILL_LIMIT)
    ):
        add(row.restaurant_id, "handover", row.id, row.created_by_user_id)
    for photo in (
        db.query(models.StoreZoneDayPhoto)
        .join(models.StoreZoneDayPhotoCheck, models.StoreZoneDayPhotoCheck.photo_id == models.StoreZoneDayPhoto.id)
        .filter(models.StoreZoneDayPhotoCheck.status.in_(("mismatch", "unavailable")))
        .limit(_BACKFILL_LIMIT)
    ):
        add(photo.restaurant_id, "zone_photo", photo.id, photo.user_id)
    today = business_today()
    for row in (
        db.query(models.RunningCost)
        .filter(
            models.RunningCost.status == "approved",
            models.RunningCost.payment_state == "unpaid",
            models.RunningCost.next_due_on.isnot(None),
        )
        .limit(_BACKFILL_LIMIT)
    ):
        if reminder_bucket(row.next_due_on, row.payment_state, row.status, today, row.remind_days or 3):
            add(row.restaurant_id, "bill_due", row.id, row.user_id)

    if not wanted:
        return 0
    restaurant_ids = {item[0] for item in wanted}
    kinds = {item[1] for item in wanted}
    existing = {
        (row.restaurant_id, row.kind, row.entity_id): row
        for row in db.query(models.ApprovalReminder).filter(
            models.ApprovalReminder.restaurant_id.in_(restaurant_ids),
            models.ApprovalReminder.kind.in_(kinds),
        )
    }
    inserted = 0
    seen = set()
    for restaurant_id, kind, entity_id, requester_id, role in wanted:
        key = (restaurant_id, kind, entity_id)
        if key in seen:
            continue
        seen.add(key)
        current = existing.get(key)
        if current is not None:
            if current.resolved_at is None:
                continue
            current.resolved_at = None
            current.stage = 0
            current.last_sent_at = None
            current.created_at = utcnow()
            inserted += 1
            if inserted >= _BACKFILL_LIMIT:
                break
            continue
        db.add(models.ApprovalReminder(
            restaurant_id=restaurant_id,
            kind=kind,
            entity_id=entity_id,
            requester_user_id=requester_id,
            actor_staff_role=role,
            stage=0,
        ))
        inserted += 1
        if inserted >= _BACKFILL_LIMIT:
            break
    if inserted:
        db.commit()
    return inserted


def process_all_due_reminders(db: Session) -> int:
    """Idempotent sweep for APScheduler — returns rows touched."""
    touched = 0
    for (restaurant_id,) in db.query(models.Restaurant.id).all():
        before = db.query(models.ApprovalReminder).filter(
            models.ApprovalReminder.restaurant_id == restaurant_id,
            models.ApprovalReminder.resolved_at.is_(None),
        ).count()
        process_due_reminders(db, restaurant_id)
        after = db.query(models.ApprovalReminder).filter(
            models.ApprovalReminder.restaurant_id == restaurant_id,
            models.ApprovalReminder.resolved_at.is_(None),
        ).count()
        if before or after:
            touched += 1
    return touched


def resolve_reminder(db: Session, restaurant_id: int, kind: str, entity_id: int) -> None:
    row = db.query(models.ApprovalReminder).filter(
        models.ApprovalReminder.restaurant_id == restaurant_id,
        models.ApprovalReminder.kind == kind,
        models.ApprovalReminder.entity_id == entity_id,
    ).first()
    if row:
        row.resolved_at = utcnow()
        db.commit()


def notify_requester_outcome(
    db: Session,
    requester_user_id: int | None,
    *,
    title: str,
    body: str,
    url: str = "/store/requests",
) -> None:
    if not requester_user_id:
        return
    notify_user(db, requester_user_id, title, body, "approval_decision", url=url)