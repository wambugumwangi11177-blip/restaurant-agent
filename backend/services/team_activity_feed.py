"""Shared team activity + problems feed for owners and the founder console."""
from __future__ import annotations

import re
from datetime import timezone
from zoneinfo import ZoneInfo

from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

import models
from people import person_of

_EAT = ZoneInfo("Africa/Nairobi")
_LABELS = {
    "signed_in": "Signed in",
    "initial_password_set": "Set a first password",
    "pin_set": "Set a PIN",
    "pin_changed": "Changed a PIN",
    "pin_lockout": "PIN locked after wrong tries",
    "account_ready": "Finished account setup",
    "questions_ready": "Answered all setup questions",
    "recipes_ready": "Finished recipes setup",
    "question_answered": "Answered a setup question",
    "question_delegated": "Passed a setup question on",
    "supplier_added": "Added a supplier",
    "supplier_prefilled": "Updated a supplier",
    "opening_count": "Counted a stock item",
    "opening_profile_saved": "Saved stock item details",
    "recipe_line_added": "Added a recipe line",
    "recipe_line_updated": "Changed a recipe line",
    "recipe_line_removed": "Removed a recipe line",
    "stock_issued": "Moved stock",
    "delivery_received": "Received a delivery",
    "delivery_price_confirmed": "Confirmed delivery prices",
    "kitchen_handover": "Handed stock to the kitchen",
    "spoilage_recorded": "Wrote off wastage",
    "day_closed": "Closed the day",
    "cash_close_recorded": "Reported the day's cash",
    "chef_added": "Added a chef",
    "chef_pin_failed": "Wrong chef PIN",
    "chef_pin_locked": "Chef PIN locked",
    "close_pin_failed": "Wrong close PIN",
    "close_pin_locked": "Close PIN locked",
    "running_cost_added": "Added a running cost",
    "running_cost_paid": "Marked a running cost paid",
    "approval_threshold": "Changed an approval limit",
    "insight_applied": "Applied a suggestion",
}
_OWNER_VISIBLE_ACTIONS = frozenset({"insight_applied"})

_PHOTO_CHECK = {
    "match": "matches the photos",
    "mismatch": "does not match the photos",
    "unavailable": "could not be checked",
}
_PHOTO_CHECK_RE = re.compile(r"^(?:zone_(?:open|close)|delivery|handover)_ai_(match|mismatch|unavailable)$")
_PROBLEM_ACTIONS = {"pin_lockout", "chef_pin_failed", "chef_pin_locked", "close_pin_failed", "close_pin_locked"}


def _person_names_batch(db: Session, user_ids: set[int] | list[int]) -> dict[int, str]:
    ids = {i for i in user_ids if i}
    if not ids:
        return {}
    users = db.query(models.User).filter(models.User.id.in_(ids)).all()
    members = (
        db.query(models.StaffMember)
        .filter(models.StaffMember.user_id.in_(ids))
        .order_by(models.StaffMember.id.asc())
        .all()
    )
    member_name: dict[int, str] = {}
    for member in members:
        if member.user_id not in member_name:
            member_name[member.user_id] = (member.name or "").strip()
    out: dict[int, str] = {}
    for user in users:
        name = member_name.get(user.id) or (user.email or "Someone").split("@")[0]
        out[user.id] = name
    return out


def _operational_activity_events(
    db: Session,
    restaurant_id: int,
    names_by_user: dict[int, str],
    *,
    per_kind: int = 25,
) -> list[dict]:
    """Surface imported / live ops when audit trail is empty (founder console)."""
    events: list[dict] = []

    def push(
        event_id: int,
        moment,
        person_name: str,
        person_id: int | None,
        label: str,
        summary: str,
        *,
        lines: list[dict] | None = None,
    ) -> None:
        if moment is None:
            return
        events.append({
            "id": event_id,
            **_stamp(moment),
            "person_id": person_id or 0,
            "person_name": person_name or "Imported",
            "label": label,
            "summary": summary,
            "needs_attention": False,
            "lines": lines or [],
            "photos": [],
            "source": "operational",
        })

    handovers = (
        db.query(models.KitchenHandover)
        .options(joinedload(models.KitchenHandover.lines))
        .filter(
            models.KitchenHandover.restaurant_id == restaurant_id,
            models.KitchenHandover.record_source == "import",
        )
        .order_by(models.KitchenHandover.id.desc())
        .limit(per_kind)
        .all()
    )
    for h in handovers:
        who = (
            getattr(h, "import_issued_by", None)
            or names_by_user.get(h.created_by_user_id, "Imported")
        )
        lines = h.lines or []
        line_bits = ", ".join(f"{ln.item_name} {ln.quantity:g}{ln.unit}" for ln in lines[:4])
        extra = f" (+{len(lines) - 4} more)" if len(lines) > 4 else ""
        push(
            -(1_000_000 + h.id),
            h.created_at,
            who,
            h.created_by_user_id,
            "Kitchen handover",
            f"Handover — {line_bits}{extra}." if line_bits else "Kitchen handover recorded.",
            lines=[{"item": ln.item_name, "quantity": ln.quantity, "unit": ln.unit} for ln in lines[:8]],
        )

    deliveries = (
        db.query(models.DeliveryReceipt)
        .options(joinedload(models.DeliveryReceipt.supplier))
        .filter(
            models.DeliveryReceipt.restaurant_id == restaurant_id,
            models.DeliveryReceipt.record_source == "import",
        )
        .order_by(models.DeliveryReceipt.id.desc())
        .limit(per_kind)
        .all()
    )
    receipt_ids = [d.id for d in deliveries]
    lines_by: dict[int, list] = {rid: [] for rid in receipt_ids}
    if receipt_ids:
        for line in (
            db.query(models.DeliveryReceiptLine)
            .filter(models.DeliveryReceiptLine.receipt_id.in_(receipt_ids))
            .order_by(models.DeliveryReceiptLine.id.asc())
        ):
            lines_by[line.receipt_id].append(line)
    for d in deliveries:
        who = names_by_user.get(d.received_by_user_id, "Store")
        supplier = d.supplier.name if d.supplier else "Supplier"
        line_list = lines_by.get(d.id, [])
        line_bits = ", ".join(f"{ln.item_name}" for ln in line_list[:4])
        push(
            -(2_000_000 + d.id),
            d.received_at,
            who,
            d.received_by_user_id,
            "Delivery",
            f"Delivery from {supplier}" + (f" — {line_bits}" if line_bits else "") + ".",
            lines=[{"item": ln.item_name, "quantity": ln.quantity, "unit": ln.unit} for ln in line_list[:8]],
        )

    for row in (
        db.query(models.DayClose)
        .filter(
            models.DayClose.restaurant_id == restaurant_id,
            models.DayClose.record_source == "import",
        )
        .order_by(models.DayClose.id.desc())
        .limit(per_kind)
        .all()
    ):
        who = names_by_user.get(row.user_id, "Store")
        push(
            -(3_000_000 + row.id),
            row.created_at,
            who,
            row.user_id,
            "Day close",
            f"Day close ({row.status}).",
        )

    for row in (
        db.query(models.SpoilageRecord)
        .filter(
            models.SpoilageRecord.restaurant_id == restaurant_id,
            models.SpoilageRecord.record_source == "import",
        )
        .order_by(models.SpoilageRecord.id.desc())
        .limit(per_kind)
        .all()
    ):
        who = names_by_user.get(row.user_id, "Store")
        push(
            -(4_000_000 + row.id),
            row.created_at,
            who,
            row.user_id,
            "Waste",
            f"Wrote off {row.quantity:g} {row.unit} {row.item_name}.",
        )

    for row in (
        db.query(models.RestaurantExpense)
        .filter(
            models.RestaurantExpense.restaurant_id == restaurant_id,
            models.RestaurantExpense.record_source == "import",
        )
        .order_by(models.RestaurantExpense.id.desc())
        .limit(per_kind)
        .all()
    ):
        who = names_by_user.get(row.user_id, "Imported")
        kes = row.amount_cents / 100
        push(
            -(5_000_000 + row.id),
            row.created_at,
            who,
            row.user_id,
            "Expense",
            f"{row.label or row.category or 'Expense'} — {kes:,.0f} KES.",
        )

    for row in (
        db.query(models.DayCashClose)
        .filter(
            models.DayCashClose.restaurant_id == restaurant_id,
            models.DayCashClose.record_source == "import",
        )
        .order_by(models.DayCashClose.id.desc())
        .limit(per_kind)
        .all()
    ):
        who = names_by_user.get(row.user_id, "Controller")
        push(
            -(6_000_000 + row.id),
            row.created_at,
            who,
            row.user_id,
            "Cash close",
            f"Cash close for {row.business_date}.",
        )

    events.sort(key=lambda item: item.get("at") or "", reverse=True)
    return events[: per_kind * 2]


def _stamp(moment) -> dict:
    local = moment.replace(tzinfo=timezone.utc).astimezone(_EAT)
    return {"at": local.isoformat(), "day": f"{local:%a} {local.day} {local:%b}", "time": f"{local:%H:%M}"}


def _describe(row: models.StaffEntryAudit, user: models.User) -> tuple[str, str]:
    check = _PHOTO_CHECK_RE.match(row.action)
    if check:
        subject = "Delivery" if row.action.startswith("delivery") else "Handover" if row.action.startswith("handover") else "Store photo"
        return "Photo check", f"{subject} {_PHOTO_CHECK[check.group(1)]}."
    label = _LABELS.get(row.action) or row.action.replace("_", " ").capitalize()
    summary = row.summary or ""
    if user.email and summary.startswith(user.email):
        summary = summary[len(user.email) :].strip()
        summary = summary[:1].upper() + summary[1:]
    if summary.lower().startswith(label.lower()):
        summary = summary[len(label) :].strip(" .")
        summary = summary[:1].upper() + summary[1:]
    return label, summary


def _attachments(db: Session, rows: list[models.StaffEntryAudit]) -> dict[int, dict]:
    out: dict[int, dict] = {row.id: {"lines": [], "photos": []} for row in rows}
    by_action: dict[str, dict[int, int]] = {}
    for row in rows:
        if row.entity_id is None:
            continue
        action = "zone_photo" if row.action in ("zone_open_photo", "zone_close_photo") else row.action
        by_action.setdefault(action, {})[row.entity_id] = row.id

    def targets(action: str) -> dict[int, int]:
        return by_action.get(action, {})

    if targets("delivery_received"):
        ids = list(targets("delivery_received"))
        for line in db.query(models.DeliveryReceiptLine).filter(models.DeliveryReceiptLine.receipt_id.in_(ids)).order_by(models.DeliveryReceiptLine.id):
            out[targets("delivery_received")[line.receipt_id]]["lines"].append(
                {"item": line.item_name, "quantity": line.quantity, "unit": line.unit}
            )
        for photo in db.query(models.DeliveryEvidencePhoto).filter(models.DeliveryEvidencePhoto.receipt_id.in_(ids)).order_by(models.DeliveryEvidencePhoto.id):
            out[targets("delivery_received")[photo.receipt_id]]["photos"].append(
                {"label": photo.kind, "path": f"/api/v1/store/deliveries/{photo.receipt_id}/photos/{photo.id}"}
            )
    if targets("kitchen_handover"):
        ids = list(targets("kitchen_handover"))
        for line in db.query(models.KitchenHandoverLine).filter(models.KitchenHandoverLine.handover_id.in_(ids)).order_by(models.KitchenHandoverLine.id):
            out[targets("kitchen_handover")[line.handover_id]]["lines"].append(
                {"item": line.item_name, "quantity": line.quantity, "unit": line.unit}
            )
        for handover in db.query(models.KitchenHandover).filter(models.KitchenHandover.id.in_(ids), models.KitchenHandover.photo_storage_key.isnot(None)):
            out[targets("kitchen_handover")[handover.id]]["photos"].append(
                {"label": "handover", "path": f"/api/v1/store/handovers/{handover.id}/photo"}
            )
    if targets("spoilage_recorded"):
        for record in db.query(models.SpoilageRecord).filter(models.SpoilageRecord.id.in_(list(targets("spoilage_recorded")))):
            out[targets("spoilage_recorded")[record.id]]["photos"].append(
                {"label": "wastage", "path": f"/api/v1/store/spoilage/{record.id}/photo"}
            )
    if targets("zone_photo"):
        for photo_id, audit_id in targets("zone_photo").items():
            out[audit_id]["photos"].append({"label": "store", "path": f"/api/v1/store/day-photos/{photo_id}/photo"})
    return out


def build_team_activity(
    db: Session,
    restaurant: models.Restaurant,
    *,
    person: int | None = None,
    before: int | None = None,
    limit: int = 60,
    open_problems_only: bool = True,
    include_operational_history: bool = False,
    problems_all_users: bool = False,
) -> dict:
    staff = (
        db.query(models.User)
        .filter(models.User.tenant_id == restaurant.tenant_id, models.User.role == models.Role.STAFF)
        .all()
    )
    staff_name_map = _person_names_batch(db, [u.id for u in staff])
    people = sorted(
        (
            {"id": user.id, "name": staff_name_map.get(user.id, (user.email or "").split("@")[0]), "email": user.email}
            for user in staff
        ),
        key=lambda item: item["name"].lower(),
    )
    staff_ids = {user.id for user in staff}
    scope = [person] if person in staff_ids else list(staff_ids) if person is None else []

    if person is None:
        audit_who = or_(
            models.StaffEntryAudit.user_id.in_(scope),
            models.StaffEntryAudit.action.in_(_OWNER_VISIBLE_ACTIONS),
        )
    else:
        audit_who = models.StaffEntryAudit.user_id.in_(scope)
    query = db.query(models.StaffEntryAudit).filter(
        models.StaffEntryAudit.restaurant_id == restaurant.id,
        audit_who,
        models.StaffEntryAudit.action.notlike("%\\_ai\\_unavailable", escape="\\"),
    )
    if before is not None:
        query = query.filter(models.StaffEntryAudit.id < before)
    rows = query.order_by(models.StaffEntryAudit.id.desc()).limit(limit + 1).all()
    more = len(rows) > limit
    rows = rows[:limit]
    users = {user.id: user for user in staff}
    names = {item["id"]: item["name"] for item in people}
    missing = {row.user_id for row in rows if row.user_id not in users}
    if missing:
        extras = db.query(models.User).filter(models.User.id.in_(missing)).all()
        users.update({user.id: user for user in extras})
        names.update(_person_names_batch(db, missing))
    attached = _attachments(db, rows)
    events = []
    for row in rows:
        if row.user_id not in users:
            continue
        label, summary = _describe(row, users[row.user_id])
        events.append({
            "id": row.id,
            **_stamp(row.created_at),
            "person_id": row.user_id,
            "person_name": names[row.user_id],
            "label": label,
            "summary": summary,
            "needs_attention": row.action in _PROBLEM_ACTIONS or row.action.endswith("_ai_mismatch"),
            **attached[row.id],
        })

    if before is None and include_operational_history:
        owner_users = (
            db.query(models.User)
            .filter(
                models.User.tenant_id == restaurant.tenant_id,
                models.User.role.in_((models.Role.ADMIN, models.Role.SUPERADMIN)),
            )
            .all()
        )
        owner_ids = [u.id for u in owner_users]
        all_names = {**staff_name_map, **_person_names_batch(db, owner_ids + [e.get("person_id") for e in events])}
        op_events = _operational_activity_events(db, restaurant.id, all_names)
        seen = {e["id"] for e in events}
        for item in op_events:
            if item["id"] in seen:
                continue
            if person is not None and item.get("person_id") != person:
                continue
            events.append(item)
        events.sort(key=lambda item: item.get("at") or "", reverse=True)
        events = events[:limit]
        more = more or len(op_events) > 0

    problems = []
    if before is None:
        errors_q = db.query(models.ClientError).filter(models.ClientError.restaurant_id == restaurant.id)
        if not problems_all_users and scope:
            errors_q = errors_q.filter(models.ClientError.user_id.in_(scope))
        if open_problems_only:
            errors_q = errors_q.filter(models.ClientError.resolved_at.is_(None))
        errors = errors_q.order_by(models.ClientError.id.desc()).limit(50).all()
        error_names = _person_names_batch(db, {e.user_id for e in errors})
        problems = [
            {
                "id": error.id,
                **_stamp(error.created_at),
                "person_id": error.user_id,
                "person_name": error_names.get(error.user_id, names.get(error.user_id, "Someone")),
                "kind": error.kind,
                "screen": error.screen,
                "message": error.message,
                "status_code": error.status_code,
                "resolved": error.resolved_at is not None,
            }
            for error in errors
        ]
    return {"timezone": "Africa/Nairobi", "people": people, "events": events, "problems": problems, "has_more": more}