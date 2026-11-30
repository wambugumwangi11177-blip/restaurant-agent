"""Aviary-scale owner/founder screens: SQL caps, sub-2s timing, imported bills and waste."""
from __future__ import annotations

import time
from datetime import datetime, timedelta

from sqlalchemy import event

import models
from tests.factories import bearer_for, seed_owner
from tests.test_founder_access import _founder


def _capture(db_session, fn):
    statements: list[str] = []

    def before_cursor_execute(conn, cursor, statement, params, context, executemany):
        statements.append(statement)

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", before_cursor_execute)
    started = time.perf_counter()
    try:
        result = fn()
        return result, statements, time.perf_counter() - started
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor_execute)


def _seed_aviary(db_session):
    owner, restaurant, headers = seed_owner(db_session, email="aviary-scale@leviii.test")
    chef = models.StoreChef(
        restaurant_id=restaurant.id,
        name="Chef",
        created_by_user_id=owner.id,
        hashed_pin="x",
    )
    supplier = models.Supplier(restaurant_id=restaurant.id, name="Fresh Farm")
    db_session.add_all([chef, supplier])
    db_session.flush()
    items = []
    for i in range(40):
        items.append(
            models.InventoryItem(
                restaurant_id=restaurant.id,
                item_name=f"Item {i}",
                quantity=10 + i,
                unit="kg",
                cost_per_unit_cents=12000,
            )
        )
    db_session.add_all(items)
    db_session.flush()
    dishes = []
    for i in range(105):
        dishes.append(
            models.MenuItem(
                restaurant_id=restaurant.id,
                name=f"Dish {i}",
                price=100000,
                cost_price=0,
                category="main",
            )
        )
    db_session.add_all(dishes)
    db_session.flush()
    db_session.add_all(
        [
            models.MenuIngredient(
                menu_item_id=dishes[i].id,
                inventory_item_id=items[i % len(items)].id,
                quantity_per_serving=0.05,
                yield_fraction=1.0,
            )
            for i in range(105)
        ]
    )
    anchor = datetime(2026, 11, 28, 18, 0, 0)
    orders = []
    for i in range(287):
        orders.append(
            models.Order(
                restaurant_id=restaurant.id,
                total=80_000,
                is_paid=True,
                status=models.OrderStatus.SERVED,
                created_at=anchor - timedelta(days=i % 55),
            )
        )
    db_session.add_all(orders)
    db_session.flush()
    db_session.add_all(
        [
            models.OrderItem(order_id=orders[i].id, menu_item_id=dishes[i % 105].id, quantity=1, unit_price=80_000)
            for i in range(287)
        ]
    )
    for i in range(111):
        db_session.add(
            models.DeliveryReceipt(
                restaurant_id=restaurant.id,
                supplier_id=supplier.id,
                received_by_user_id=owner.id,
                received_at=anchor - timedelta(days=i % 40),
                status="checked",
                record_source="import",
            )
        )
    handovers = []
    for i in range(288):
        handovers.append(
            models.KitchenHandover(
                restaurant_id=restaurant.id,
                created_by_user_id=owner.id,
                chef_id=chef.id,
                photo_storage_key="import/no-photo",
                created_at=anchor - timedelta(hours=i % 400),
                record_source="import",
                owner_review_status="matched",
            )
        )
    db_session.add_all(handovers)
    db_session.flush()
    db_session.add_all(
        [
            models.KitchenHandoverLine(
                handover_id=handovers[i % 288].id,
                inventory_item_id=items[i % len(items)].id,
                item_name=items[i % len(items)].item_name,
                quantity=1,
                unit="kg",
            )
            for i in range(1681)
        ]
    )
    for i in range(60):
        db_session.add(
            models.DayClose(
                restaurant_id=restaurant.id,
                user_id=owner.id,
                working_alone=True,
                status="approved",
                created_at=anchor - timedelta(days=i % 30),
                record_source="import",
            )
        )
    for i in range(71):
        db_session.add(
            models.SpoilageRecord(
                restaurant_id=restaurant.id,
                user_id=owner.id,
                inventory_item_id=items[i % len(items)].id,
                item_name="Rice",
                quantity=2,
                unit="kg",
                zone_name="Main store",
                reason_code="expiry" if i % 2 == 0 else "prep",
                photo_storage_key="import/no-photo",
                photo_content_type="image/jpeg",
                created_at=anchor,
                record_source="import",
            )
        )
    for i in range(900):
        db_session.add(
            models.RestaurantExpense(
                restaurant_id=restaurant.id,
                user_id=owner.id,
                business_date=(anchor - timedelta(days=i % 50)).date(),
                label="Power",
                amount_cents=10_000,
                category="utilities",
                created_at=anchor,
            )
        )
    db_session.commit()
    return restaurant, headers


def test_aviary_scale_calls_under_two_seconds(client, db_session):
    restaurant, headers = _seed_aviary(db_session)
    paths = [
        "/api/v1/eleven/money/board",
        "/api/v1/eleven/money/pnl/monthly/2026-10",
        "/api/v1/eleven/money/pnl/monthly/2026-11",
        "/api/v1/eleven/money/bills",
        "/api/v1/eleven/stock/waste",
        "/api/v1/eleven/stock/levels",
        "/api/v1/store/approvals",
        "/api/v1/store/deliveries?limit=50",
        "/api/v1/eleven/outcomes/handovers?limit=50",
        "/api/v1/eleven/home/bootstrap",
        "/api/v1/eleven/help",
    ]
    for path in paths:
        response, statements, elapsed = _capture(
            db_session,
            lambda path=path: client.get(path, headers=headers),
        )
        assert response.status_code == 200, path
        assert elapsed < 2.0, f"{path} took {elapsed:.2f}s"
        cap = 25 if path.endswith("/money/board") else 120
        assert len(statements) <= cap, f"{path} emitted {len(statements)} SQL"

    oct_pnl = client.get("/api/v1/eleven/money/pnl/monthly/2026-10", headers=headers).json()
    nov_pnl = client.get("/api/v1/eleven/money/pnl/monthly/2026-11", headers=headers).json()
    oct_sales = next(row["kes"] for row in oct_pnl["lines"] if row["line"] == "Sales")
    nov_sales = next(row["kes"] for row in nov_pnl["lines"] if row["line"] == "Sales")
    assert oct_sales > 0
    assert nov_sales > 0
    bills = next(row for row in nov_pnl["lines"] if row["line"] == "Bills")
    assert bills["kes"] > 0

    waste = client.get("/api/v1/eleven/stock/waste", headers=headers).json()
    assert waste["has_data"] is True
    assert len(waste["bars"]) == 2
    assert sum(bar["kes"] for bar in waste["bars"]) > 0

    bill_chart = client.get("/api/v1/eleven/money/bills", headers=headers).json()
    assert bill_chart["has_sales"] is True
    assert bill_chart["expense_count"] == 900
    assert any(point.get("bills_kes", 0) > 0 for point in bill_chart["cash_after_bills"])

    board = client.get("/api/v1/eleven/money/board", headers=headers).json()
    assert board["series"]["has_sales"] is True
    assert board["dishes"]["has_sales"] is True
    assert board["three_month"]["has_sales"] is True

    founder = _founder(db_session, db_session.query(models.Tenant).filter_by(id=restaurant.tenant_id).one(), "founder-aviary@leviii.test")
    founder_headers = bearer_for(founder)
    listed, statements, elapsed = _capture(
        db_session,
        lambda: client.get("/api/v1/founder/restaurants", headers=founder_headers),
    )
    assert listed.status_code == 200
    assert elapsed < 2.0
    assert len(statements) <= 40
    row = next(item for item in listed.json()["restaurants"] if item["id"] == restaurant.id)
    assert row["on_file"]["deliveries"] == 111
    assert row["on_file"]["handovers"] == 288
    assert row["on_file"]["closes"] == 60

    activity, statements, elapsed = _capture(
        db_session,
        lambda: client.get(
            f"/api/v1/founder/restaurants/{restaurant.id}/team-activity",
            headers=founder_headers,
            params={"limit": 40},
        ),
    )
    assert activity.status_code == 200
    assert elapsed < 2.0
    assert len(statements) <= 50
    assert len(activity.json().get("events") or []) > 0