"""SQL statement caps for owner/store list endpoints (~50 seeded rows)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import event

import models
from tests.factories import seed_owner
from time_utils import utcnow


def _capture_sql(db_session, fn):
    statements: list[str] = []

    def before_cursor_execute(conn, cursor, statement, params, context, executemany):
        statements.append(statement)

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", before_cursor_execute)
    try:
        result = fn()
        return result, statements
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor_execute)


def _seed_store_history(db_session, *, handover_count: int = 50, lines_each: int = 3):
    owner, restaurant, headers = seed_owner(db_session, email="list-sql@leviii.test")
    chef = models.StoreChef(
        restaurant_id=restaurant.id,
        name="Chef List",
        created_by_user_id=owner.id,
        hashed_pin="x",
    )
    db_session.add(chef)
    db_session.flush()
    item = models.InventoryItem(
        restaurant_id=restaurant.id,
        item_name="Rice",
        unit="kg",
        quantity=500,
        cost_per_unit=100,
    )
    db_session.add(item)
    db_session.flush()
    now = utcnow()
    for i in range(handover_count):
        h = models.KitchenHandover(
            restaurant_id=restaurant.id,
            chef_id=chef.id,
            created_by_user_id=owner.id,
            photo_storage_key="import/no-photo",
            created_at=now,
            record_source="import",
        )
        db_session.add(h)
        db_session.flush()
        for j in range(lines_each):
            db_session.add(
                models.KitchenHandoverLine(
                    handover_id=h.id,
                    inventory_item_id=item.id,
                    item_name=item.item_name,
                    quantity=1.0 + j * 0.1,
                    unit="kg",
                    from_zone="Main store",
                )
            )
    for i in range(handover_count):
        db_session.add(
            models.SpoilageRecord(
                restaurant_id=restaurant.id,
                user_id=owner.id,
                chef_id=chef.id,
                inventory_item_id=item.id,
                item_name=item.item_name,
                quantity=2.0,
                unit="kg",
                zone_name="Main store",
                reason_code="expiry",
                photo_storage_key="import/no-photo",
                photo_content_type="image/jpeg",
                status="reported",
                created_at=now,
                record_source="import",
            )
        )
    for i in range(handover_count):
        close = models.DayClose(
            restaurant_id=restaurant.id,
            user_id=owner.id,
            working_alone=True,
            status="approved",
            created_at=now,
            record_source="import",
        )
        db_session.add(close)
        db_session.flush()
        db_session.add(
            models.DayCloseLine(
                close_id=close.id,
                inventory_item_id=item.id,
                item_name=item.item_name,
                unit="kg",
                expected_qty=10.0,
                counted_qty=10.0,
            )
        )
    db_session.commit()
    return owner, restaurant, headers


def test_store_handovers_sql_budget(client, db_session):
    _, _, headers = _seed_store_history(db_session)
    _, statements = _capture_sql(
        db_session,
        lambda: client.get("/api/v1/store/handovers", headers=headers, params={"limit": 50}),
    )
    r = client.get("/api/v1/store/handovers", headers=headers, params={"limit": 50})
    assert r.status_code == 200, r.text
    assert len(statements) <= 25, f"handovers list emitted {len(statements)} SQL statements"


def test_store_closes_sql_budget(client, db_session):
    _, _, headers = _seed_store_history(db_session)
    _, statements = _capture_sql(
        db_session,
        lambda: client.get("/api/v1/store/closes", headers=headers, params={"limit": 50}),
    )
    assert len(statements) <= 25, f"closes list emitted {len(statements)} SQL"


def test_store_spoilage_sql_budget(client, db_session):
    _, _, headers = _seed_store_history(db_session)
    _, statements = _capture_sql(
        db_session,
        lambda: client.get("/api/v1/store/spoilage", headers=headers, params={"limit": 50}),
    )
    assert len(statements) <= 25, f"spoilage list emitted {len(statements)} SQL"


def test_eleven_outcomes_handovers_sql_budget(client, db_session):
    _, _, headers = _seed_store_history(db_session)
    _, statements = _capture_sql(
        db_session,
        lambda: client.get("/api/v1/eleven/outcomes/handovers", headers=headers, params={"limit": 50}),
    )
    assert len(statements) <= 25, f"eleven outcomes handovers emitted {len(statements)} SQL"


def test_store_approvals_feed_sql_budget(client, db_session):
    _, _, headers = _seed_store_history(db_session)
    _, statements = _capture_sql(
        db_session,
        lambda: client.get("/api/v1/store/approvals", headers=headers),
    )
    assert len(statements) <= 80, f"approvals feed emitted {len(statements)} SQL"


def test_deliveries_list_sql_budget(client, db_session):
    owner, restaurant, headers = seed_owner(db_session, email="del-sql@leviii.test")
    supplier = models.Supplier(restaurant_id=restaurant.id, name="S")
    db_session.add(supplier)
    db_session.flush()
    for i in range(50):
        rec = models.DeliveryReceipt(
            restaurant_id=restaurant.id,
            supplier_id=supplier.id,
            received_by_user_id=owner.id,
            received_at=utcnow(),
            status="keyed",
        )
        db_session.add(rec)
        db_session.flush()
        db_session.add(
            models.DeliveryReceiptLine(
                receipt_id=rec.id,
                inventory_item_id=None,
                item_name="Rice",
                quantity=1,
                unit="kg",
                keyed_by_user_id=owner.id,
            )
        )
    db_session.commit()
    _, statements = _capture_sql(
        db_session,
        lambda: client.get("/api/v1/store/deliveries", headers=headers, params={"limit": 50}),
    )
    assert len(statements) <= 25, f"deliveries list emitted {len(statements)} SQL"


def test_home_done_today_sql_budget(client, db_session):
    _, _, headers = _seed_store_history(db_session, handover_count=5, lines_each=1)
    _, statements = _capture_sql(
        db_session,
        lambda: client.get("/api/v1/eleven/home/done-today", headers=headers),
    )
    assert len(statements) <= 15, f"done-today emitted {len(statements)} SQL"


def test_money_dishes_summary_sql_budget(client, db_session):
    owner, restaurant, headers = seed_owner(db_session, email="dish-sql@leviii.test")
    inv = models.InventoryItem(
        restaurant_id=restaurant.id,
        item_name="Flour",
        unit="kg",
        quantity=50,
        cost_per_unit=80,
    )
    db_session.add(inv)
    db_session.flush()
    for i in range(30):
        dish = models.MenuItem(
            restaurant_id=restaurant.id,
            name=f"Dish {i}",
            price=1000,
            cost_price=0,
            category="main",
        )
        db_session.add(dish)
        db_session.flush()
        db_session.add(
            models.MenuIngredient(
                menu_item_id=dish.id,
                inventory_item_id=inv.id,
                quantity_per_serving=0.1,
                yield_fraction=1.0,
            )
        )
        o = models.Order(
            restaurant_id=restaurant.id,
            total=2000,
            is_paid=True,
            status=models.OrderStatus.SERVED,
            created_at=utcnow(),
        )
        db_session.add(o)
        db_session.flush()
        db_session.add(models.OrderItem(order_id=o.id, menu_item_id=dish.id, quantity=1, unit_price=1000))
    db_session.commit()
    _, statements = _capture_sql(
        db_session,
        lambda: client.get("/api/v1/eleven/money/dishes/summary", headers=headers),
    )
    assert len(statements) < 80, f"dishes/summary emitted {len(statements)} SQL"


def test_founder_restaurants_list_sql_budget(client, db_session):
    from tests.test_founder_access import _founder
    from tests.test_storekeeper_foundation import _tenant

    t1, _, _ = _tenant(db_session, "A", "o1@leviii.test")
    t2 = models.Tenant(name="B")
    db_session.add(t2)
    db_session.flush()
    db_session.add(models.Restaurant(name="Site B", tenant_id=t2.id))
    _founder(db_session, t1, "founder-sql@leviii.test")
    founder = db_session.query(models.User).filter_by(email="founder-sql@leviii.test").one()
    headers = __import__("tests.factories", fromlist=["bearer_for"]).bearer_for(founder)
    _, statements = _capture_sql(
        db_session,
        lambda: client.get("/api/v1/founder/restaurants", headers=headers),
    )
    assert len(statements) <= 30, f"founder restaurants list emitted {len(statements)} SQL"


def test_founder_team_activity_sql_budget(client, db_session):
    from tests.test_founder_access import _founder

    owner, restaurant, _ = _seed_store_history(db_session, handover_count=30, lines_each=2)
    founder = _founder(db_session, db_session.query(models.Tenant).filter_by(id=restaurant.tenant_id).one(), "founder-ta@leviii.test")
    headers = __import__("tests.factories", fromlist=["bearer_for"]).bearer_for(founder)
    _, statements = _capture_sql(
        db_session,
        lambda: client.get(
            f"/api/v1/founder/restaurants/{restaurant.id}/team-activity",
            headers=headers,
            params={"limit": 40},
        ),
    )
    assert len(statements) <= 45, f"founder team-activity emitted {len(statements)} SQL"