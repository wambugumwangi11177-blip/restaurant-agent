"""Sales/stock presence flags for owner UI (imports count as sales)."""
import models
from services.owner_sales_data import restaurant_has_inventory, restaurant_has_paid_sales
from tests.factories import seed_owner
from time_utils import utcnow


def test_restaurant_has_paid_sales_after_imported_order(client, db_session):
    owner, restaurant, headers = seed_owner(db_session, email="sales-ui@leviii.test")
    db_session.add(
        models.Order(
            restaurant_id=restaurant.id,
            total=50000,
            is_paid=True,
            status=models.OrderStatus.SERVED,
            created_at=utcnow(),
        )
    )
    db_session.commit()
    assert restaurant_has_paid_sales(db_session, restaurant.id)
    r = client.get("/api/v1/eleven/money/waterfall", headers=headers)
    assert r.status_code == 200
    assert r.json().get("has_sales") is True


def test_stock_levels_has_data_with_inventory_only(client, db_session):
    owner, restaurant, headers = seed_owner(db_session, email="stock-ui@leviii.test")
    db_session.add(
        models.InventoryItem(
            restaurant_id=restaurant.id,
            item_name="Rice",
            quantity=12,
            unit="kg",
            cost_per_unit=100,
        )
    )
    db_session.commit()
    assert restaurant_has_inventory(db_session, restaurant.id)
    r = client.get("/api/v1/eleven/stock/levels", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body.get("has_data") is True
    assert len(body.get("rows") or []) >= 1