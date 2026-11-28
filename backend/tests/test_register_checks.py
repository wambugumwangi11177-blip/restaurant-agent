from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import models
from services.register_reminders import process_register_reminders
from tests.test_cash_close import CASH, OPEN, _finish_setup
from tests.test_storekeeper_foundation import _add_staff, _auth, _tenant, _token, _unlock

EAT = ZoneInfo("Africa/Nairobi")


def _stack(client, db, tag):
    tenant, owner, restaurant = _tenant(db, "Eleven", f"owner-{tag}@eleven.leviii")
    jack = _add_staff(db, tenant, restaurant, f"jack-{tag}@eleven.leviii", models.StaffRole.STOCKKEEPER)
    amina = _add_staff(db, tenant, restaurant, f"amina-{tag}@eleven.leviii", models.StaffRole.CONTROLLER)
    _unlock(client, jack)
    _finish_setup(db, amina, restaurant)
    return owner, jack, amina, restaurant


def _titles(db, user):
    return [n.title for n in db.query(models.Notification).filter_by(user_id=user.id, event_type="register_reminder").order_by(models.Notification.id)]


def _run_at(db, restaurant, hour, minute=0):
    real = datetime
    now = real.now(EAT).replace(hour=hour, minute=minute, second=0, microsecond=0)
    with patch("services.register_reminders.datetime") as clock:
        clock.now.return_value = now
        clock.combine = real.combine
        return process_register_reminders(db, restaurant.id)


def test_opening_float_then_closing_count(client, db_session):
    owner, jack, amina, _restaurant = _stack(client, db_session, "flow")
    headers = _auth(_token(amina))
    assert client.post("/api/v1/store/register/open", headers=_auth(_token(jack)), json=OPEN).status_code == 403
    before = client.get("/api/v1/store/cash-close/status", headers=headers).json()
    assert before["register_open_done"] is False and before["opening_float_kes"] is None

    early = client.post("/api/v1/store/cash-close", headers=headers, json=CASH)
    assert early.status_code == 400 and "opening float" in early.json()["detail"]

    assert client.post("/api/v1/store/register/open", headers=headers, json={"opening_float_kes": 500}).status_code == 201
    assert client.post("/api/v1/store/register/open", headers=headers, json=OPEN).status_code == 409
    mid = client.get("/api/v1/store/cash-close/status", headers=headers).json()
    assert mid["register_open_done"] is True and mid["opening_float_kes"] == 500

    saved = client.post("/api/v1/store/cash-close", headers=headers, json=CASH)
    assert saved.status_code == 201, saved.text
    after = client.get("/api/v1/store/cash-close/status", headers=headers).json()
    assert after["register_close_done"] is True
    rows = {r.phase: r.counted_cents for r in db_session.query(models.RegisterCheck)}
    assert rows == {"open": 50000, "close": 140000}


def test_a_missed_open_reminds_the_accountant_then_escalates_to_the_owner(client, db_session):
    owner, jack, amina, restaurant = _stack(client, db_session, "miss")
    restaurant.register_open_reminder_time = "08:00"
    restaurant.day_close_reminder_time = "23:59"
    db_session.commit()

    assert _run_at(db_session, restaurant, 7, 30) == 0
    _run_at(db_session, restaurant, 8, 5)
    assert _titles(db_session, amina) == ["Confirm opening float"]
    assert _titles(db_session, owner) == [] and _titles(db_session, jack) == []

    _run_at(db_session, restaurant, 8, 5)
    assert _titles(db_session, amina) == ["Confirm opening float"], "no repeat inside the same stage"
    _run_at(db_session, restaurant, 8, 40)
    assert _titles(db_session, amina) == ["Confirm opening float"] * 2
    assert _titles(db_session, owner) == []

    _run_at(db_session, restaurant, 9, 45)
    _run_at(db_session, restaurant, 9, 50)
    assert _titles(db_session, owner) == ["Opening float still missing"]

    client.post("/api/v1/store/register/open", headers=_auth(_token(amina)), json=OPEN)
    sent = len(_titles(db_session, amina))
    assert _run_at(db_session, restaurant, 10, 0) == 0
    assert len(_titles(db_session, amina)) == sent


def test_a_missed_closing_count_escalates_too(client, db_session):
    owner, _jack, amina, restaurant = _stack(client, db_session, "closing")
    restaurant.register_open_reminder_time = "07:00"
    restaurant.day_close_reminder_time = "08:00"
    db_session.commit()
    client.post("/api/v1/store/register/open", headers=_auth(_token(amina)), json=OPEN)

    _run_at(db_session, restaurant, 8, 10)
    assert _titles(db_session, amina) == ["Count the drawer"]
    _run_at(db_session, restaurant, 9, 40)
    assert _titles(db_session, owner) == ["Closing drawer count still missing"]
    client.post("/api/v1/store/cash-close", headers=_auth(_token(amina)), json=CASH)
    assert _run_at(db_session, restaurant, 10, 0) == 0
