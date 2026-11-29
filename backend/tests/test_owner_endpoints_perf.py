"""Owner money/home endpoints — correctness and bounded work on large menus."""
from __future__ import annotations

import time
from datetime import timedelta

import pytest
from sqlalchemy import event

import models
from services.dish_cost import dish_cost_map
from tests.factories import bearer_for, seed_owner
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


def test_home_done_today_ok(client, db_session):
    owner, _, headers = seed_owner(db_session, email="done-today@leviii.test")
    r = client.get("/api/v1/eleven/home/done-today", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert "handovers_matched" in body
    assert "deliveries_checked" in body
    assert body.get("empty")


@pytest.fixture
def large_menu_restaurant(db_session):
    owner, restaurant, headers = seed_owner(db_session, email="perf-owner@leviii.test")
    invs = []
    for k in range(3):
        inv = models.InventoryItem(
            restaurant_id=restaurant.id,
            item_name=f"Bulk #{k}",
            unit="kg",
            quantity=100,
            cost_per_unit=100.0 + k,
        )
        db_session.add(inv)
        db_session.flush()
        invs.append(inv)
    dish_count = 400
    recipe_lines = 0
    dish_ids = []
    for i in range(dish_count):
        dish = models.MenuItem(
            restaurant_id=restaurant.id,
            name=f"Dish {i:03d}",
            price=50000,
            cost_price=0,
            category="main",
        )
        db_session.add(dish)
        db_session.flush()
        dish_ids.append(dish.id)
        for j in range(3):
            db_session.add(
                models.MenuIngredient(
                    menu_item_id=dish.id,
                    inventory_item_id=invs[j].id,
                    quantity_per_serving=0.1 + j * 0.01,
                    yield_fraction=1.0,
                )
            )
            recipe_lines += 1
    now = utcnow()
    for day in range(30):
        o = models.Order(
            restaurant_id=restaurant.id,
            total=100000,
            is_paid=True,
            status=models.OrderStatus.SERVED,
            created_at=now - timedelta(days=day % 28),
        )
        db_session.add(o)
        db_session.flush()
        db_session.add(
            models.OrderItem(
                order_id=o.id,
                menu_item_id=dish_ids[day % dish_count],
                quantity=2,
                unit_price=50000,
            )
        )
    db_session.commit()
    return owner, restaurant, headers, dish_count, recipe_lines


def test_dish_cost_map_query_count_bounded(db_session, large_menu_restaurant):
    _, restaurant, _, dish_count, recipe_lines = large_menu_restaurant
    assert dish_count == 400
    assert recipe_lines == 1200

    _, statements = _captured_sql(db_session, lambda: dish_cost_map(db_session, restaurant.id))
    assert len(statements) <= 12, f"expected batch loads, got {len(statements)} queries"


def test_monthly_pnl_and_dishes_summary_fast(client, db_session, large_menu_restaurant):
    owner, restaurant, _, dish_count, _ = large_menu_restaurant
    headers = bearer_for(owner)
    period = utcnow().strftime("%Y-%m")

    t0 = time.perf_counter()
    r = client.get(f"/api/v1/eleven/money/pnl/monthly/{period}", headers=headers)
    pnl_elapsed = time.perf_counter() - t0
    assert r.status_code == 200, r.text
    assert pnl_elapsed < 2.0, f"monthly P&L took {pnl_elapsed:.2f}s"

    t1 = time.perf_counter()
    r2 = client.get("/api/v1/eleven/money/dishes/summary", headers=headers)
    dishes_elapsed = time.perf_counter() - t1
    assert r2.status_code == 200, r2.text
    assert dishes_elapsed < 2.0, f"dishes/summary took {dishes_elapsed:.2f}s"
    assert r2.json().get("has_sales") is True

    _, statements = _captured_sql(
        db_session,
        lambda: client.get(f"/api/v1/eleven/money/pnl/monthly/{period}", headers=headers),
    )
    # dish_cost_map (~3) + aggregates + bills/labor — not thousands from N+1
    assert len(statements) < 80, f"monthly P&L emitted {len(statements)} SQL statements"