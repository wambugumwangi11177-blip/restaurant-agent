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