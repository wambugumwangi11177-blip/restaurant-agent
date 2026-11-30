"""Owner UI hot paths: anchored money charts, home bootstrap, feed without reminder sweep."""
from __future__ import annotations

from datetime import timedelta
import models
from tests.factories import seed_owner
from time_utils import utcnow


def test_home_bootstrap_returns_today(client, db_session):
    owner, restaurant, headers = seed_owner(db_session, email="bootstrap-ui@leviii.test")
    r = client.get("/api/v1/eleven/home/bootstrap", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert "today" in body and "done_today" in body and "setup" in body
    assert "sales_kes" in body["today"]


def test_money_series_uses_imported_orders(client, db_session):
    owner, restaurant, headers = seed_owner(db_session, email="series-ui@leviii.test")
    anchor = utcnow() - timedelta(days=2)
    db_session.add(
        models.Order(
            restaurant_id=restaurant.id,
            total=50_000,
            is_paid=True,
            status=models.OrderStatus.SERVED,
            created_at=anchor,
        )
    )
    db_session.commit()
    r = client.get("/api/v1/eleven/money/series/sales?days=30", headers=headers)
    assert r.status_code == 200
    assert r.json().get("has_sales") is True
    assert len(r.json().get("points") or []) >= 1


def test_summary_7d_follows_imported_sales(client, db_session):
    owner, restaurant, headers = seed_owner(db_session, email="summary-anchor@leviii.test")
    when = utcnow() - timedelta(days=40)
    db_session.add(
        models.Order(
            restaurant_id=restaurant.id,
            total=80_000,
            is_paid=True,
            status=models.OrderStatus.SERVED,
            created_at=when,
        )
    )
    db_session.commit()
    body = client.get("/api/v1/eleven/summary?period=7d", headers=headers).json()
    assert body["has_sales_data"] is True
    assert body["sales"]["tickets"] == 1


def test_owner_team_activity_includes_imported_handover(client, db_session):
    owner, restaurant, headers = seed_owner(db_session, email="owner-activity@leviii.test")
    db_session.add(
        models.KitchenHandover(
            restaurant_id=restaurant.id,
            created_by_user_id=owner.id,
            photo_storage_key="import/no-photo",
            created_at=utcnow() - timedelta(days=3),
            record_source="import",
            import_issued_by="Jack",
        )
    )
    db_session.commit()
    body = client.get("/api/v1/eleven/team-activity", headers=headers).json()
    assert any("Handover" in (event.get("summary") or "") or event.get("label") == "Kitchen handover" for event in body["events"])


def test_store_approvals_returns_feed_shape(client, db_session):
    owner, restaurant, headers = seed_owner(db_session, email="approvals-ui@leviii.test")
    r = client.get("/api/v1/store/approvals", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert "events" in body and "pending" in body