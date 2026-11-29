import models
from services import store_insights
from tests.test_storekeeper_foundation import _add_staff, _auth, _tenant, _token


def test_par_does_not_change_until_owner_approves(client, db_session):
    tenant, owner, restaurant = _tenant(db_session, "Eleven", "owner-apply@eleven.leviii")
    item = models.InventoryItem(
        restaurant_id=restaurant.id,
        item_name="Sugar",
        quantity=10,
        unit="kg",
        par_level=8,
        low_stock_threshold=4,
        cost_per_unit_cents=5000,
    )
    db_session.add(item)
    db_session.commit()
    row = store_insights.create_insight(
        db_session,
        restaurant.id,
        insight_type="slow_mover",
        noticed="Sugar barely moves.",
        why_it_matters="Cash tied up.",
        suggested_change="Set par to 4 kg.",
        action={"action": "set_par_level", "item_id": item.id, "par_level": 4, "low_stock_threshold": 2},
        touches_money=False,
    )
    db_session.commit()
    db_session.refresh(item)
    assert float(item.par_level) == 8
    res = client.post(
        f"/api/v1/store/insights/{row.id}/resolve",
        headers=_auth(_token(owner)),
        json={"decision": "approve"},
    )
    assert res.status_code == 200, res.text
    db_session.refresh(item)
    assert float(item.par_level) == 4
    db_session.refresh(row)
    assert row.applied_at is not None


def test_controller_cannot_approve_money_insight(client, db_session):
    tenant, owner, restaurant = _tenant(db_session, "Eleven", "owner-moneygate@eleven.leviii")
    amina = _add_staff(db_session, tenant, restaurant, "amina-money@eleven.leviii", models.StaffRole.CONTROLLER)
    item = models.InventoryItem(
        restaurant_id=restaurant.id,
        item_name="Oil",
        quantity=5,
        unit="L",
        par_level=3,
        low_stock_threshold=1,
        cost_per_unit_cents=80000,
    )
    db_session.add(item)
    db_session.commit()
    row = store_insights.create_insight(
        db_session,
        restaurant.id,
        insight_type="supplier_price",
        noticed="Cooking oil cost rose.",
        why_it_matters="Food cost.",
        suggested_change="Update oil cost to 900 KES.",
        action={"action": "set_item_cost", "item_id": item.id, "cost_per_unit": 900},
        touches_money=True,
    )
    db_session.commit()
    denied = client.post(
        f"/api/v1/store/insights/{row.id}/resolve",
        headers=_auth(_token(amina)),
        json={"decision": "approve"},
    )
    assert denied.status_code == 403
    db_session.refresh(item)
    assert item.cost_per_unit_cents == 80000
    ok = client.post(
        f"/api/v1/store/insights/{row.id}/resolve",
        headers=_auth(_token(owner)),
        json={"decision": "approve"},
    )
    assert ok.status_code == 200
    db_session.refresh(item)
    assert item.cost_per_unit_cents == 90000