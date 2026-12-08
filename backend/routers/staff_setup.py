"""Step gate for the storekeeper: account, recipes, then the question file."""
import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import func
from sqlalchemy.orm import Session

import auth
import models
from ai.notify import notify_users
from database import get_db
from routers.auth import LOCKOUT_MINUTES, MAX_FAILED_ATTEMPTS
from routers.deps import get_or_create_restaurant
from schemas import StrictModel
from staff_audit import record_entry
from people import person_of
from store_access import latest_answers, stock_followup, unlocked_modules
from time_utils import utcnow

router = APIRouter(prefix="/staff-setup", tags=["staff-setup"])

def _questions_file() -> Path:
    base = Path(__file__).resolve().parent.parent
    candidates = (
        base / "config" / "storekeeper-questions.json",
        Path(__file__).resolve().parents[2] / "config" / "storekeeper-questions.json",
    )
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError("storekeeper-questions.json is missing from the backend image")


_QUESTIONS = _questions_file()


class AccountStep(StrictModel):
    current_password: str
    new_password: str
    pin: str = Field(min_length=4, max_length=4)


_ARRIVALS = {
    "phone": "Phone order",
    "scheduled": "Scheduled delivery",
    "pickup": "Pickup",
    "other": "Other",
}


class SupplierSeed(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    brings: str = Field(min_length=1, max_length=80)
    arrival: str


class QuestionStep(StrictModel):
    question_id: str
    value: str
    suppliers: list[SupplierSeed] = []


def load_questions() -> dict:
    raw = json.loads(_QUESTIONS.read_text(encoding="utf-8"))
    questions = []
    for item in raw.get("questions", []):
        questions.append({
            "id": item["id"],
            "prompt": item["prompt"],
            "kind": item.get("kind") or "choice",
            "brings": item.get("brings") or [],
            "arrivals": item.get("arrivals") or [],
            "answers": [
                {
                    "value": answer["value"],
                    "label": answer.get("label") or answer["value"],
                    "opens": answer.get("opens"),
                    "unlocks": answer.get("unlocks"),
                    "delegate": bool(answer.get("delegate")),
                    "delegate_to": answer.get("delegate_to"),
                }
                for answer in item.get("answers", [])
            ],
        })
    return {"version": raw.get("version", 1), "questions": questions}


def _progress(db: Session, user: models.User, restaurant_id: int) -> models.StaffSetupProgress:
    row = db.query(models.StaffSetupProgress).filter(
        models.StaffSetupProgress.user_id == user.id
    ).first()
    if row is None:
        row = models.StaffSetupProgress(
            user_id=user.id,
            restaurant_id=restaurant_id,
            updated_at=utcnow(),
        )
        db.add(row)
        db.flush()
    return row


def _has_stock_items(db: Session, restaurant_id: int) -> bool:
    return (
        db.query(models.InventoryItem.id)
        .filter(models.InventoryItem.restaurant_id == restaurant_id)
        .first()
        is not None
    )


def _step_state(progress: models.StaffSetupProgress | None, user: models.User, *, has_stock_items: bool = False) -> dict:
    account_done = bool(user.hashed_pin) and not user.must_change_password and (
        progress is None or progress.account_completed_at is not None or not user.must_change_password
    )
    # A storekeeper created through this flow has a progress row. Account is
    # done only when that timestamp is set. Legacy staff with no row and no
    # forced change are not stuck on step 1.
    if progress is not None:
        account_done = progress.account_completed_at is not None
    elif user.must_change_password or not user.hashed_pin:
        account_done = False
    recipes_done = bool(progress and progress.recipes_completed_at)
    questions = load_questions()
    questions_done = bool(progress and progress.questionnaire_completed_at)
    if questions_done:
        question_state = "done"
        question_reason = None
    elif account_done:
        question_state = "open"
        question_reason = None
    else:
        question_state = "locked"
        question_reason = "Create your password and a 4-digit PIN first."
    if recipes_done:
        recipe_state = "done"
        recipe_reason = None
    elif questions_done:
        recipe_state = "open"
        recipe_reason = None
    elif account_done:
        recipe_state = "locked"
        recipe_reason = "Answer the setup questions first — they decide who orders and who receives."
    else:
        recipe_state = "locked"
        recipe_reason = "Unlocks after your password, PIN, and the setup questions."
    stock_state = "done" if has_stock_items else ("open" if questions_done else "locked")
    return {
        "must_change_password": bool(user.must_change_password),
        "has_pin": bool(user.hashed_pin),
        "app_unlocked": bool(account_done and questions_done),
        "steps": [
            {
                "id": "account",
                "title": "Your login",
                "state": "done" if account_done else "open",
                "unlocks": "Setup questions, then the store",
                "locked_reason": None if account_done else "Sign in, choose your own password, and set a 4-digit PIN.",
                "completed_at": progress.account_completed_at.isoformat() if progress and progress.account_completed_at else None,
            },
            {
                "id": "questionnaire",
                "title": "How this store runs",
                "state": question_state,
                "unlocks": "Who orders, who receives, and which pages open",
                "locked_reason": question_reason,
                "completed_at": progress.questionnaire_completed_at.isoformat() if progress and progress.questionnaire_completed_at else None,
                "runnable": question_state in ("open", "done"),
                "questions": questions["questions"],
            },
            {
                "id": "recipes",
                "title": "Recipes",
                "state": recipe_state,
                "unlocks": "Dish → ingredients for the owner menu",
                "locked_reason": recipe_reason,
                "completed_at": progress.recipes_completed_at.isoformat() if progress and progress.recipes_completed_at else None,
            },
            {
                "id": "stock",
                "title": "What's in the store",
                "state": stock_state,
                "unlocks": "Stock levels and reorder for the owner",
                "locked_reason": None if stock_state != "locked" else "Starts after the setup questions.",
                "href": "/store/stock" if stock_state == "open" else None,
            },
        ],
    }


def _save_suppliers(db: Session, user: models.User, restaurant: models.Restaurant, seeds: list[SupplierSeed]) -> None:
    for seed in seeds:
        name = seed.name.strip()
        existing = (
            db.query(models.Supplier)
            .filter(
                models.Supplier.restaurant_id == restaurant.id,
                func.lower(models.Supplier.name) == name.lower(),
            )
            .first()
        )
        if existing is None:
            existing = models.Supplier(
                restaurant_id=restaurant.id,
                name=name,
                contact_phone="",
                brings=seed.brings.strip(),
                arrival=seed.arrival,
                notes="",
            )
            db.add(existing)
            db.flush()
            action = "supplier_added"
            summary = f"{user.email} named supplier {name} ({seed.brings.strip()}, {_ARRIVALS[seed.arrival]})."
        else:
            existing.brings = seed.brings.strip()
            existing.arrival = seed.arrival
            existing.is_active = True
            action = "supplier_prefilled"
            summary = f"{user.email} updated supplier {name} ({seed.brings.strip()}, {_ARRIVALS[seed.arrival]})."
        record_entry(
            db, restaurant.id, user, action, "supplier",
            summary,
            entity_id=existing.id,
            detail={"brings": seed.brings.strip(), "arrival": seed.arrival},
        )


def _recipe_gap(db: Session, restaurant_id: int) -> dict:
    dishes = db.query(models.MenuItem).filter(models.MenuItem.restaurant_id == restaurant_id).all()
    missing = []
    for dish in dishes:
        line = db.query(models.MenuIngredient).filter(models.MenuIngredient.menu_item_id == dish.id).first()
        if line is None:
            missing.append(dish.name)
    return {"dish_count": len(dishes), "missing_count": len(missing), "missing_names": missing[:8]}


def _notify_owners(db: Session, user: models.User, restaurant: models.Restaurant, title: str, body: str) -> None:
    owners = db.query(models.User).filter(
        models.User.tenant_id == user.tenant_id,
        models.User.role.in_((models.Role.ADMIN, models.Role.SUPERADMIN)),
        models.User.is_active.is_(True),
        models.User.id != user.id,
    ).all()
    if not owners:
        return
    notify_users(
        db,
        [owner.id for owner in owners],
        title,
        body,
        "staff.setup",
        url="/eleven/staff",
    )


@router.get("")
async def get_setup(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    restaurant = get_or_create_restaurant(db, current_user)
    progress = db.query(models.StaffSetupProgress).filter(
        models.StaffSetupProgress.user_id == current_user.id
    ).first()
    # Don't create a row just by looking. Creation happens when the owner
    # makes the login, or when this person finishes a step.
    payload = _step_state(progress, current_user, has_stock_items=_has_stock_items(db, restaurant.id))
    payload["restaurant_id"] = restaurant.id
    payload["owner_history_review"] = (
        current_user.role in (models.Role.ADMIN, models.Role.SUPERADMIN)
        and current_user.staff_role == models.StaffRole.OWNER
        and db.query(models.HistoricalReportSource.restaurant_id).filter_by(
            restaurant_id=restaurant.id, source="day_totals").first() is not None
    )
    answers = latest_answers(db, current_user.id)
    payload["unlocked_modules"] = sorted(unlocked_modules(db, current_user) - {"*"}) if current_user.role not in (models.Role.ADMIN, models.Role.SUPERADMIN) else sorted({
        answer.get("unlocks")
        for question in load_questions()["questions"]
        for answer in question["answers"]
        if answer.get("unlocks")
    })
    payload["stock_followup"] = stock_followup(answers)
    payload["recipe_gap"] = _recipe_gap(db, restaurant.id)
    payload["answers"] = [
        {
            "question_id": row.question_id,
            "value": row.value,
            "label": row.label,
            "opens": row.opens,
            "unlocks": row.unlocks,
            "delegated": bool(row.delegated),
            "delegate_to": row.delegate_to,
        }
        for row in answers.values()
    ]
    return payload


@router.post("/questionnaire/reset-self")
async def reset_own_questionnaire(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    """Test stacks only — clear questionnaire answers so capture can show step 1."""
    import os

    if os.getenv("SEED_TEST_DATA", "").strip().lower() not in ("1", "true", "yes"):
        raise HTTPException(status_code=403, detail="Not available.")
    user = db.query(models.User).filter(models.User.id == current_user.id).first()
    if user.staff_role not in (models.StaffRole.STOCKKEEPER, models.StaffRole.CONTROLLER):
        raise HTTPException(status_code=403, detail="This step is for the store team.")
    db.query(models.StaffSetupAnswer).filter(models.StaffSetupAnswer.user_id == user.id).delete()
    progress = db.query(models.StaffSetupProgress).filter(models.StaffSetupProgress.user_id == user.id).first()
    if progress:
        progress.questionnaire_completed_at = None
        progress.updated_at = utcnow()
    db.commit()
    return {"status": "reset"}


@router.post("/account")
async def complete_account(
    body: AccountStep,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    user = db.query(models.User).filter(models.User.id == current_user.id).first()
    if user.pin_locked_until and user.pin_locked_until > utcnow():
        remaining = int((user.pin_locked_until - utcnow()).total_seconds() / 60) + 1
        raise HTTPException(
            status_code=429,
            detail=f"Account temporarily locked due to repeated failed PIN attempts. Try again in {remaining} minute(s).",
        )
    if user.locked_until and user.locked_until > utcnow():
        remaining = int((user.locked_until - utcnow()).total_seconds() / 60) + 1
        raise HTTPException(
            status_code=429,
            detail=f"Account temporarily locked. Try again in {remaining} minute(s).",
        )
    if not auth.verify_password(body.current_password, user.hashed_password):
        user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
        if user.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
            from datetime import timedelta
            user.locked_until = utcnow() + timedelta(minutes=LOCKOUT_MINUTES)
        db.commit()
        raise HTTPException(status_code=401, detail="Incorrect password")
    if body.new_password == body.current_password:
        raise HTTPException(status_code=400, detail="Choose a password that is different from the temporary one.")
    auth.require_strong_password(body.new_password)
    if not body.pin.isdigit() or len(body.pin) != 4:
        raise HTTPException(status_code=400, detail="PIN must be 4 digits.")
    restaurant = get_or_create_restaurant(db, user)
    user.hashed_password = auth.get_password_hash(body.new_password)
    user.hashed_pin = auth.get_pin_hash(body.pin)
    user.must_change_password = False
    user.failed_login_attempts = 0
    user.locked_until = None
    user.pin_failed_attempts = 0
    user.pin_locked_until = None
    user.last_login_at = utcnow()
    user.password_authenticated_at = utcnow()
    progress = _progress(db, user, restaurant.id)
    progress.account_completed_at = utcnow()
    progress.updated_at = utcnow()
    record_entry(
        db, restaurant.id, user, "account_ready", "user",
        f"{user.email} set their own password and 4-digit PIN.",
        entity_id=user.id,
        detail={"pin_length": 4},
    )
    db.commit()
    _notify_owners(
        db, user, restaurant,
        "Store setup: login saved",
        f"{user.email} changed the temporary password and set a PIN.",
    )
    return _step_state(progress, user, has_stock_items=_has_stock_items(db, restaurant.id))


@router.post("/recipes")
async def complete_recipes(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    user = db.query(models.User).filter(models.User.id == current_user.id).first()
    if user.staff_role not in (
        models.StaffRole.STOCKKEEPER,
        models.StaffRole.KITCHEN,
        models.StaffRole.MANAGER,
    ) and user.role not in (models.Role.ADMIN, models.Role.SUPERADMIN):
        raise HTTPException(status_code=403, detail="Insufficient permissions for this action")
    restaurant = get_or_create_restaurant(db, user)
    progress = db.query(models.StaffSetupProgress).filter(
        models.StaffSetupProgress.user_id == user.id
    ).first()
    if user.role not in (models.Role.ADMIN, models.Role.SUPERADMIN):
        if progress is None or progress.account_completed_at is None:
            raise HTTPException(status_code=403, detail="password_change_required")
    line_count = (
        db.query(models.MenuIngredient)
        .join(models.MenuItem, models.MenuItem.id == models.MenuIngredient.menu_item_id)
        .filter(models.MenuItem.restaurant_id == restaurant.id)
        .count()
    )
    if line_count < 1:
        raise HTTPException(status_code=400, detail="Save at least one recipe line before finishing this step.")
    if progress is None:
        progress = _progress(db, user, restaurant.id)
    if progress.recipes_completed_at is None:
        progress.recipes_completed_at = utcnow()
        progress.updated_at = utcnow()
        record_entry(
            db, restaurant.id, user, "recipes_ready", "menu_ingredient",
            f"{user.email} marked {line_count} recipe line(s) as taken in from the chefs.",
            detail={"line_count": line_count},
        )
        db.commit()
        _notify_owners(
            db, user, restaurant,
            "Store setup: recipes saved",
            f"{user.email} finished taking in recipes ({line_count} line(s)).",
        )
    return _step_state(progress, user, has_stock_items=_has_stock_items(db, restaurant.id))


@router.post("/questionnaire")
async def answer_question(
    body: QuestionStep,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    user = db.query(models.User).filter(models.User.id == current_user.id).first()
    if user.staff_role not in (
        models.StaffRole.STOCKKEEPER,
        models.StaffRole.CONTROLLER,
        models.StaffRole.MANAGER,
    ) and user.role not in (
        models.Role.ADMIN, models.Role.SUPERADMIN,
    ):
        raise HTTPException(status_code=403, detail="This step is for the store team.")
    restaurant = get_or_create_restaurant(db, user)
    progress = db.query(models.StaffSetupProgress).filter(
        models.StaffSetupProgress.user_id == user.id
    ).first()
    if user.role not in (models.Role.ADMIN, models.Role.SUPERADMIN):
        if progress is None or progress.account_completed_at is None:
            raise HTTPException(status_code=403, detail="password_change_required")
    questions = load_questions()["questions"]
    question = next((item for item in questions if item["id"] == body.question_id), None)
    if question is None:
        raise HTTPException(status_code=404, detail="That question is not in the list.")
    answer = next((item for item in question["answers"] if item["value"] == body.value), None)
    if answer is None:
        raise HTTPException(status_code=400, detail="That is not one of the answers.")
    if question["id"] == "ordering_method" and not answer.get("delegate"):
        restaurant.restock_routing_mode = answer["value"]
    if question["id"] == "supplier_list" and answer["value"] == "listed":
        if not body.suppliers:
            raise HTTPException(status_code=400, detail="Name at least one supplier.")
        for seed in body.suppliers:
            if seed.arrival not in _ARRIVALS:
                raise HTTPException(
                    status_code=400,
                    detail="Say how the supplies arrive: phone order, scheduled delivery, pickup, or other.",
                )
    if progress is None:
        progress = _progress(db, user, restaurant.id)
    row = models.StaffSetupAnswer(
        user_id=user.id,
        restaurant_id=restaurant.id,
        question_id=question["id"],
        value=answer["value"],
        label=answer["label"],
        opens=answer.get("opens"),
        unlocks=answer.get("unlocks"),
        delegated=bool(answer.get("delegate")),
        delegate_to=answer.get("delegate_to"),
        created_at=utcnow(),
    )
    db.add(row)
    db.flush()
    if question["id"] == "supplier_list" and answer["value"] == "listed":
        _save_suppliers(db, user, restaurant, body.suppliers)
    if row.delegated:
        who = "the accountant" if row.delegate_to == "accountant" else "the owner"
        summary = f"{user.email} answered '{question['prompt']}' with {row.label}. Sent to {who}."
        action = "question_delegated"
    else:
        summary = f"{user.email} answered '{question['prompt']}' with {row.label}."
        action = "question_answered"
    record_entry(
        db, restaurant.id, user, action, "staff_setup_answer",
        summary,
        entity_id=row.id,
        detail={"question_id": question["id"], "value": row.value, "unlocks": row.unlocks},
    )
    answered = {item.question_id for item in latest_answers(db, user.id).values()}
    if progress.questionnaire_completed_at is None and answered >= {item["id"] for item in questions}:
        progress.questionnaire_completed_at = utcnow()
        progress.updated_at = utcnow()
        record_entry(
            db, restaurant.id, user, "questions_ready", "staff_setup",
            f"{user.email} finished the questions.",
        )
    db.commit()
    if row.delegated:
        _notify_owners(db, user, restaurant, "Question needs an answer", summary)
    payload = _step_state(progress, user, has_stock_items=_has_stock_items(db, restaurant.id))
    payload["opens"] = row.opens
    payload["unlocks"] = row.unlocks
    payload["delegated"] = bool(row.delegated)
    payload["unlocked_modules"] = sorted(unlocked_modules(db, user) - {"*"})
    return payload


@router.get("/activity")
async def setup_activity(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_role(models.Role.ADMIN)),
):
    restaurant = get_or_create_restaurant(db, current_user)
    rows = (
        db.query(models.StaffSetupProgress, models.User)
        .join(models.User, models.User.id == models.StaffSetupProgress.user_id)
        .filter(models.StaffSetupProgress.restaurant_id == restaurant.id)
        .order_by(models.StaffSetupProgress.id.asc())
        .all()
    )
    people = []
    for progress, person in rows:
        state = _step_state(progress, person, has_stock_items=_has_stock_items(db, restaurant.id))
        who = person_of(db, person)
        people.append({
            "user_id": person.id,
            "email": person.email,
            "name": who["person_name"],
            "staff_role": person.staff_role.value if person.staff_role else None,
            "account": state["steps"][0]["state"],
            "recipes": state["steps"][1]["state"],
            "questionnaire": state["steps"][2]["state"],
            "app_unlocked": state["app_unlocked"],
            "account_completed_at": state["steps"][0]["completed_at"],
            "recipes_completed_at": state["steps"][1]["completed_at"],
            "answers": [
                {
                    "question_id": answer.question_id,
                    "prompt": next(
                        (q["prompt"] for q in load_questions()["questions"] if q["id"] == answer.question_id),
                        answer.question_id.replace("_", " "),
                    ),
                    "value": answer.value,
                    "label": answer.label,
                    "delegated": bool(answer.delegated),
                    "delegate_to": answer.delegate_to,
                    "unlocks": answer.unlocks,
                }
                for answer in latest_answers(db, person.id).values()
            ],
            "stock_followup": stock_followup(latest_answers(db, person.id)),
        })
    audits = (
        db.query(models.StaffEntryAudit)
        .filter(models.StaffEntryAudit.restaurant_id == restaurant.id)
        .order_by(models.StaffEntryAudit.id.desc())
        .limit(40)
        .all()
    )
    names = {}
    if audits:
        users = db.query(models.User).filter(
            models.User.id.in_({row.user_id for row in audits})
        ).all()
        names = {item.id: item.email for item in users}
    named = {}
    for item in db.query(models.User).filter(models.User.id.in_({row.user_id for row in audits} or {0})).all():
        named[item.id] = person_of(db, item)
    return {
        "people": people,
        "routing_mode": restaurant.restock_routing_mode,
        "recipe_gap": _recipe_gap(db, restaurant.id),
        "entries": [
            {
                "id": row.id,
                "at": row.created_at.isoformat() if row.created_at else None,
                "email": names.get(row.user_id),
                "name": named.get(row.user_id, {}).get("person_name"),
                "action": row.action,
                "summary": row.summary,
            }
            for row in audits
        ],
    }


class OpeningLine(StrictModel):
    item_name: str = Field(min_length=1, max_length=120)
    supplier_id: int | None = None
    lead_days: float = Field(default=1.0, gt=0, le=30)
    order_qty: float | None = Field(default=None, gt=0)
    opening_qty: float | None = Field(default=None, ge=0)
    unit: str = "kg"


class OpeningProfileIn(StrictModel):
    lines: list[OpeningLine]


@router.post("/opening-profile")
async def save_opening_profile(
    body: OpeningProfileIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    if current_user.staff_role not in (
        models.StaffRole.STOCKKEEPER,
        models.StaffRole.CONTROLLER,
        models.StaffRole.MANAGER,
    ):
        raise HTTPException(status_code=403, detail="This step is for the store team.")
    restaurant = get_or_create_restaurant(db, current_user)
    progress = _progress(db, current_user, restaurant.id)
    from services.reorder_points import sync_item_reorder_fields

    for line in body.lines:
        name = line.item_name.strip()
        item = (
            db.query(models.InventoryItem)
            .filter(
                models.InventoryItem.restaurant_id == restaurant.id,
                models.InventoryItem.item_name.ilike(name),
            )
            .first()
        )
        if item is None:
            item = models.InventoryItem(
                restaurant_id=restaurant.id,
                item_name=name,
                quantity=line.opening_qty or 0,
                unit=line.unit,
                cost_per_unit=0,
            )
            db.add(item)
            db.flush()
        elif line.opening_qty is not None:
            item.quantity = line.opening_qty
        if line.supplier_id:
            item.default_supplier_id = line.supplier_id
            supplier = db.query(models.Supplier).filter(models.Supplier.id == line.supplier_id).first()
            if supplier and line.lead_days:
                supplier.avg_lead_days = line.lead_days
        sync_item_reorder_fields(db, item, lead_days=line.lead_days, order_qty=line.order_qty)
    progress.opening_stock_completed_at = utcnow()
    progress.updated_at = utcnow()
    record_entry(
        db, restaurant.id, current_user, "opening_profile_saved", "inventory_item",
        f"{current_user.email} saved opening counts for {len(body.lines)} item(s).",
        detail={"count": len(body.lines)},
    )
    db.commit()
    return {"status": "saved", "items": len(body.lines)}
