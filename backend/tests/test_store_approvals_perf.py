"""GET /store/approvals — must stay fast with Aviary-scale menus and history rows."""
from __future__ import annotations

import time
from datetime import date

import pytest
from sqlalchemy import event

import models
from services.platform_history_import import apply_history_pack, extract_history_csvs
from tests.factories import seed_owner
from tests.test_platform_history_import import _real_history_zip
from time_utils import utcnow


def _captured_sql(db, fn):
    statements = []

    def before_cursor_execute(conn, cursor, statement, params, context, executemany):
        statements.append(statement)

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", before_cursor_execute)
    try:
        return fn(), statements
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor_execute)


@pytest.fixture
def aviary_scale_restaurant(db_session):
    """~423 dishes with no recipes (Aviary prod shape) + history import rows."""
    owner, restaurant, headers = seed_owner(db_session, email="aviary-feed@leviii.test")
    dish_count = 423
    for i in range(dish_count):
        db_session.add(
            models.MenuItem(
                restaurant_id=restaurant.id,
                name=f"Aviary dish {i:03d}",
                price=500,
                cost_price=0,
                category="main",
            )
        )
    db_session.flush()
    inv = models.InventoryItem(
        restaurant_id=restaurant.id,
        item_name="Flour",
        quantity=50.0,
        unit="kg",
        low_stock_threshold=1,
        cost_per_unit=100,
    )
    db_session.add(inv)
    db_session.flush()
    for _ in range(111):
        db_session.add(
            models.DeliveryReceipt(
                restaurant_id=restaurant.id,
                received_by_user_id=owner.id,
                received_at=utcnow(),
                notes=f"GRN-{_}",
                status="keyed",
                record_source="import",
            )
        )
    for _ in range(60):
        db_session.add(
            models.KitchenHandover(
                restaurant_id=restaurant.id,
                created_by_user_id=owner.id,
                chef_id=None,
                created_at=utcnow(),
                record_source="import",
            )
        )
    for _ in range(15):
        db_session.add(
            models.RunningCost(
                restaurant_id=restaurant.id,
                user_id=owner.id,
                kind="utility",
                label=f"Bill {_}",
                amount_cents=10_000,
                status="approved",
                next_due_on=date(2024, 6, 1),
            )
        )
    db_session.commit()
    files = extract_history_csvs(_real_history_zip())
    apply_history_pack(db_session, restaurant.id, owner, files)
    db_session.commit()
    return owner, restaurant, headers, dish_count


def test_store_approvals_fast_on_large_menu(client, db_session, aviary_scale_restaurant):
    owner, _, headers, dish_count = aviary_scale_restaurant
    assert dish_count == 423

    t0 = time.perf_counter()
    response = client.get("/api/v1/store/approvals", headers=headers)
    elapsed = time.perf_counter() - t0
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["recipes_missing"] == dish_count
    assert elapsed < 2.0, f"approvals feed took {elapsed:.2f}s (limit 2s)"
    assert len(body["events"]) <= 100
    assert any(e.get("record_source") == "import" for e in body["events"] if e.get("kind") == "delivery")


def test_store_approvals_query_count_bounded(client, db_session, aviary_scale_restaurant):
    owner, restaurant, headers, _ = aviary_scale_restaurant

    def hit():
        r = client.get("/api/v1/store/approvals", headers=headers)
        assert r.status_code == 200

    _, statements = _captured_sql(db_session, hit)
    # Was 400+ from per-dish recipe checks alone; batched feed should stay well under 150.
    assert len(statements) < 150, f"approvals emitted {len(statements)} SQL statements"