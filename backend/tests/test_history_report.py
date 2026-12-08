"""The service-day P&L sums recorded daily cents and preserves absent inputs."""
from datetime import date, timedelta

import pytest
from fastapi import HTTPException

import models
from routers.eleven_home import historical_report
from services.history_report import report, details
from services.platform_history_import import apply_history_pack
from services.running_cost_accrual import recurring_costs_cents_for_period
from tests.factories import seed_owner


def test_scoped_zero_partial_month_and_replay(db_session):
    owner, shop, _ = seed_owner(db_session, email="first@history.test")
    _, other, _ = seed_owner(db_session, email="second@history.test")
    files = {"day_totals.csv": b"service_date,gross_till_kes,paid_food_kes\n2026-02-01,0,1.125\n2026-02-02,5.75,2.225\n",
             "till_lines.csv": b"service_date,ticket_id,gross_till_kes\n2026-02-02,a,5.75\n"}
    apply_history_pack(db_session, shop.id, owner, files)
    monthly = report(db_session, shop, "2026-02")
    assert monthly["days"] == 2
    assert [r["cents"] for r in monthly["lines"]][:4] == [575, None, None, -336]
    assert report(db_session, shop, "2026-02-01")["lines"][0]["cents"] == 0
    assert report(db_session, shop, "2026-02-03")["lines"] == []
    assert report(db_session, other)["dates"] == []
    assert details(db_session, shop.id, "2026-02-01", "till_lines", 0, 10)["total"] == 0
    assert details(db_session, other.id, "2026-02", "till_lines", 0, 10)["total"] == 0
    apply_history_pack(db_session, shop.id, owner, files)
    assert report(db_session, shop)["last_import"] == monthly["last_import"]
    assert db_session.query(models.HistoricalReportSource).filter_by(restaurant_id=shop.id).count() == 4
    owner.role, owner.staff_role = models.Role.STAFF, models.StaffRole.KITCHEN
    with pytest.raises(HTTPException) as denied:
        historical_report(None, db_session, owner)
    assert denied.value.status_code == 403


def test_daily_recurring_accrual_conserves_monthly_cents():
    bill = models.RunningCost(status="approved", amount_cents=100001, cadence="monthly", first_due_on=date(2026, 3, 1))
    start = date(2026, 3, 1)
    days = [start + timedelta(days=i) for i in range(31)]
    daily = [recurring_costs_cents_for_period([bill], d, d) for d in days]
    assert set(daily) == {3225, 3226}
    assert sum(daily) == recurring_costs_cents_for_period([bill], days[0], days[-1]) == 100001


def test_history_http_role_scope_search_and_alignment(client, db_session):
    from auth import create_access_token
    from tests.test_storekeeper_foundation import _auth

    owner, shop, _ = seed_owner(db_session, email="scope@history.test")
    other_owner, other, _ = seed_owner(db_session, email="other@history.test")
    pack = {"day_totals.csv": b"service_date,gross_till_kes\n2026-02-01,81\n",
            "till_lines.csv": b"service_date,ticket_id,gross_till_kes\n2026-02-01,receipt-A,81\n"}
    apply_history_pack(db_session, shop.id, owner, pack, day_shift=timedelta(days=3))
    db_session.commit()
    root = "/api/v1/eleven/home/history"
    def headers(actor):
        return _auth(create_access_token({"sub": actor.email, "ver": actor.token_version or 0}))

    assert client.get(root).status_code == 401
    assert client.get(root, headers=headers(owner)).json()["originals"] == ["2026-02-01"]
    query = {"period": "2026-02-04", "source": "till_lines", "search": "RECEIPT-a"}
    assert client.get(root+"/records", params=query, headers=headers(owner)).json()["total"] == 1
    query["search"] = "absent"
    assert client.get(root+"/records", params=query, headers=headers(owner)).json()["total"] == 0
    # An invalid active pointer must never expose the other restaurant's records.
    other_owner.active_restaurant_id = shop.id
    db_session.commit()
    assert client.get(root, headers=headers(other_owner)).json()["dates"] == []
    query["search"] = ""
    assert client.get(root+"/records", params=query, headers=headers(other_owner)).json()["total"] == 0
    other_owner.is_founder = True
    db_session.commit()
    assert client.get(root, headers=headers(other_owner)).status_code == 403
    other_owner.is_founder = False
    other_owner.role, other_owner.staff_role = models.Role.STAFF, models.StaffRole.KITCHEN
    db_session.commit()
    assert client.get(root, headers=headers(other_owner)).status_code == 403
    assert client.get(root+"/records", params=query, headers=headers(other_owner)).status_code == 403
    with pytest.raises(ValueError, match="different alignment"):
        apply_history_pack(db_session, shop.id, owner, pack)
    db_session.rollback()
