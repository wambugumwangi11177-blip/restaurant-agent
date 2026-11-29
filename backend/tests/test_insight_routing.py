import json

import models
from services import store_insights
from tests.test_storekeeper_foundation import _add_staff, _auth, _tenant, _token


def _pending_kinds(client, user):
    res = client.get("/api/v1/store/approvals", headers=_auth(_token(user)))
    assert res.status_code == 200, res.text
    pending = res.json().get("pending") or []
    return [p for p in pending if p.get("kind") == "insight"]


def test_money_insight_goes_to_owner_not_jack(client, db_session):
    tenant, owner, restaurant = _tenant(db_session, "Eleven", "owner-insight@eleven.leviii")
    jack = _add_staff(db_session, tenant, restaurant, "jack-insight@eleven.leviii", models.StaffRole.STOCKKEEPER)
    row = store_insights.create_insight(
        db_session,
        restaurant.id,
        insight_type="supplier_price",
        noticed="Tomato crate price jumped.",
        why_it_matters="Menu margin shrinks if you do nothing.",
        suggested_change="Raise tomato stew price by 20 KES.",
        action={"action": "set_item_cost", "item_id": 1, "cost_per_unit": 120},
        touches_money=True,
    )
    db_session.commit()
    owner_cards = _pending_kinds(client, owner)
    assert any(c["id"] == row.id for c in owner_cards)
    jack_cards = _pending_kinds(client, jack)
    assert not any(c["id"] == row.id for c in jack_cards)


def test_non_money_insight_needs_stockkeeper(client, db_session):
    tenant, owner, restaurant = _tenant(db_session, "Eleven", "owner-slow@eleven.leviii")
    jack = _add_staff(db_session, tenant, restaurant, "jack-slow@eleven.leviii", models.StaffRole.STOCKKEEPER)
    row = store_insights.create_insight(
        db_session,
        restaurant.id,
        insight_type="slow_mover",
        noticed="Flour has not moved in two weeks.",
        why_it_matters="Shelf space and freshness.",
        suggested_change="Lower par on flour.",
        action={"action": "set_par_level", "item_id": 1, "par_level": 2},
        touches_money=False,
    )
    db_session.commit()
    jack_cards = _pending_kinds(client, jack)
    hit = next((c for c in jack_cards if c["id"] == row.id), None)
    assert hit is not None
    assert hit.get("approval_needs_you") is True
    owner_cards = _pending_kinds(client, owner)
    owner_hit = next((c for c in owner_cards if c["id"] == row.id), None)
    assert owner_hit is not None
    assert owner_hit.get("approval_waiting_on")