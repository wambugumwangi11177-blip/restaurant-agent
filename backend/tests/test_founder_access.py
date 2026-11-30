"""Founder console access rules."""
import auth
import models
from tests.test_storekeeper_foundation import _add_staff, _auth, _tenant, _token


def _founder(db, tenant, email="founder@leviii.ai"):
    user = models.User(
        tenant_id=tenant.id,
        email=email,
        hashed_password=auth.get_password_hash("founder-pass"),
        role=models.Role.SUPERADMIN,
        is_active=True,
        is_founder=True,
        token_version=0,
    )
    db.add(user)
    db.commit()
    return user


def test_founder_team_activity_shows_imported_ops(client, db_session):
    tenant, owner, restaurant = _tenant(db_session, "Aviary", "owner-ops@aviary.leviii")
    founder = _founder(db_session, tenant, "founder-ops@leviii.ai")
    db_session.add(
        models.KitchenHandover(
            restaurant_id=restaurant.id,
            created_by_user_id=owner.id,
            chef_id=None,
            photo_storage_key="import/no-photo",
            created_at=__import__("datetime").datetime(2026, 11, 28, 12, 0),
            record_source="import",
            import_issued_by="Jack",
        )
    )
    db_session.add(
        models.RestaurantExpense(
            restaurant_id=restaurant.id,
            user_id=owner.id,
            business_date=__import__("datetime").date(2026, 11, 27),
            label="Rent",
            amount_cents=500_000,
            category="fixed",
            created_at=__import__("datetime").datetime(2026, 11, 27, 9, 0),
        )
    )
    db_session.commit()
    res = client.get(
        f"/api/v1/founder/restaurants/{restaurant.id}/team-activity",
        headers=_auth(_token(founder)),
    )
    assert res.status_code == 200, res.text
    labels = {e["label"] for e in res.json()["events"]}
    assert "Kitchen handover" in labels
    assert "Expense" in labels


def test_founder_lists_all_restaurants(client, db_session):
    t1, _, r1 = _tenant(db_session, "Eleven", "owner-a@eleven.leviii")
    t2 = models.Tenant(name="OtherCo")
    db_session.add(t2)
    db_session.commit()
    r2 = models.Restaurant(name="Other Site", tenant_id=t2.id)
    db_session.add(r2)
    db_session.commit()
    founder = _founder(db_session, t1)
    res = client.get("/api/v1/founder/restaurants", headers=_auth(_token(founder)))
    assert res.status_code == 200, res.text
    ids = {row["id"] for row in res.json()["restaurants"]}
    assert r1.id in ids and r2.id in ids


def test_owner_cannot_use_founder_routes(client, db_session):
    _, owner, _ = _tenant(db_session, "Eleven", "owner-f@eleven.leviii")
    assert client.get("/api/v1/founder/restaurants", headers=_auth(_token(owner))).status_code == 403


def test_staff_cannot_use_founder_routes(client, db_session):
    tenant, _, restaurant = _tenant(db_session, "Eleven", "owner-s@eleven.leviii")
    jack = _add_staff(db_session, tenant, restaurant, "jack-f@eleven.leviii", models.StaffRole.STOCKKEEPER)
    assert client.get("/api/v1/founder/restaurants", headers=_auth(_token(jack))).status_code == 403


def test_founder_can_queue_platform_import(client, db_session, monkeypatch):
    tenant, owner, restaurant = _tenant(db_session, "Eleven", "owner-fi@eleven.leviii")
    founder = _founder(db_session, tenant, "founder-import@leviii.ai")
    monkeypatch.setenv("COMPANY_OS_SERVICE_TOKEN", "")
    tiny_zip = b"PK\x05\x06" + b"\x00" * 18
    denied_other = client.post(
        "/api/v1/admin/platform/restaurants",
        headers=_auth(_token(founder)),
        json={"tenant_name": "X", "restaurant_name": "Y"},
    )
    assert denied_other.status_code in (401, 403)
    queued = client.post(
        f"/api/v1/admin/platform/restaurants/{restaurant.id}/import/confirm",
        headers=_auth(_token(founder)),
        files={"file": ("bad.zip", tiny_zip, "application/zip")},
    )
    assert queued.status_code != 403, queued.text
    audit = (
        db_session.query(models.StaffEntryAudit)
        .filter_by(restaurant_id=restaurant.id, action="founder_platform_import")
        .count()
    )
    if queued.status_code == 202:
        assert audit >= 1


def test_founder_cannot_mutate_store_data(client, db_session):
    tenant, _, restaurant = _tenant(db_session, "Eleven", "owner-m@eleven.leviii")
    founder = _founder(db_session, tenant)
    denied = client.post(
        "/api/v1/store/cash-close",
        headers=_auth(_token(founder)),
        json={"cash_counted_kes": 1, "mpesa_counted_kes": 0, "register_drawer_kes": 0, "notes": ""},
    )
    assert denied.status_code == 403


def test_founder_can_resolve_problem(client, db_session):
    tenant, _, restaurant = _tenant(db_session, "Eleven", "owner-p@eleven.leviii")
    jack = _add_staff(db_session, tenant, restaurant, "jack-p@eleven.leviii", models.StaffRole.STOCKKEEPER)
    row = models.ClientError(
        restaurant_id=restaurant.id,
        user_id=jack.id,
        kind="script",
        screen="/store/stock",
        message="Test blow-up",
        status_code=None,
    )
    db_session.add(row)
    db_session.commit()
    founder = _founder(db_session, tenant)
    ok = client.post(f"/api/v1/founder/problems/{row.id}/resolve", headers=_auth(_token(founder)))
    assert ok.status_code == 200
    db_session.refresh(row)
    assert row.resolved_at is not None


def test_founder_cannot_change_stock_or_prices(client, db_session):
    tenant, _, _restaurant = _tenant(db_session, "Eleven", "owner-w@eleven.leviii")
    founder = _founder(db_session, tenant, "founder-w@leviii.ai")
    headers = _auth(_token(founder))
    issue = client.post(
        "/api/v1/store/issue",
        headers=headers,
        json={"item_name": "Rice", "quantity": 1, "unit": "kg"},
    )
    cost = client.post(
        "/api/v1/store/costs",
        headers=headers,
        json={"item_name": "Rice", "cost_per_unit": 99, "unit": "kg"},
    )
    assert issue.status_code == 403, issue.text
    assert cost.status_code == 403, cost.text


def test_founder_is_notified_of_a_new_problem(client, db_session):
    tenant, _, restaurant = _tenant(db_session, "Eleven", "owner-n@eleven.leviii")
    jack = _add_staff(db_session, tenant, restaurant, "jack-n@eleven.leviii", models.StaffRole.STOCKKEEPER)
    founder = _founder(db_session, tenant, "founder-n@leviii.ai")
    reported = client.post(
        "/api/v1/client-errors",
        headers=_auth(_token(jack)),
        json={"kind": "script", "screen": "/store/stock", "message": "Scale readout froze."},
    )
    assert reported.status_code == 202, reported.text
    notes = (
        db_session.query(models.Notification)
        .filter_by(user_id=founder.id, event_type="founder_problem")
        .all()
    )
    assert len(notes) == 1
    assert "Scale readout froze." in notes[0].body
    assert f"/founder/{restaurant.id}" in (notes[0].url or "")
    # Same problem again is not re-notified.
    client.post(
        "/api/v1/client-errors",
        headers=_auth(_token(jack)),
        json={"kind": "script", "screen": "/store/stock", "message": "Scale readout froze."},
    )
    assert (
        db_session.query(models.Notification)
        .filter_by(user_id=founder.id, event_type="founder_problem")
        .count()
        == 1
    )


def test_test_stack_can_provision_a_founder(client, db_session, monkeypatch):
    monkeypatch.setenv("SEED_TEST_DATA", "1")
    _, owner, _ = _tenant(db_session, "Eleven", "owner-tf@eleven.leviii")
    res = client.post(
        "/api/v1/test/founder",
        headers=_auth(_token(owner)),
        json={"email": "founder@leviii.test", "password": "FounderPass9"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["email"] == "founder@leviii.test" and body["is_founder"] is True
    assert "password" not in body and "hashed" not in str(body)
    login = client.post("/api/v1/auth/login", json={"email": "founder@leviii.test", "password": "FounderPass9"})
    assert login.status_code == 200, login.text
    me = client.get("/api/v1/auth/me", headers=_auth(login.json()["access_token"]))
    assert me.status_code == 200 and me.json()["is_founder"] is True
    denied = client.post(
        "/api/v1/test/founder",
        headers=_auth(_token(owner)),
        json={"email": "owner@eleven.leviii", "password": "FounderPass9"},
    )
    assert denied.status_code == 400
