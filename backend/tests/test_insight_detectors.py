import json
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import models
from services import insight_scan, store_insights
from tests.test_cash_close import _finish_setup
from tests.test_storekeeper_foundation import _add_staff, _auth, _tenant, _token
from time_utils import utcnow


def _stack(db, tag):
    tenant, owner, restaurant = _tenant(db, "Eleven", f"owner-{tag}@eleven.leviii")
    jack = _add_staff(db, tenant, restaurant, f"jack-{tag}@eleven.leviii", models.StaffRole.STOCKKEEPER)
    amina = _add_staff(db, tenant, restaurant, f"amina-{tag}@eleven.leviii", models.StaffRole.CONTROLLER)
    _finish_setup(db, amina, restaurant)
    return tenant, owner, jack, amina, restaurant


def _item(db, restaurant, name="Cabbage", qty=10, unit="kg", par=8, cost_cents=10000):
    item = models.InventoryItem(
        restaurant_id=restaurant.id, item_name=name, quantity=qty, unit=unit, par_level=par,
        low_stock_threshold=2, cost_per_unit_cents=cost_cents,
    )
    db.add(item)
    db.commit()
    return item


def _cards(db, restaurant, kind=None):
    query = db.query(models.StoreInsight).filter_by(restaurant_id=restaurant.id)
    if kind:
        query = query.filter_by(insight_type=kind)
    return query.all()


def _spoil(db, restaurant, user, item, days_ago, qty=1.5):
    db.add(models.SpoilageRecord(
        restaurant_id=restaurant.id, user_id=user.id, chef_id=1, inventory_item_id=item.id, item_name=item.item_name,
        quantity=qty, unit=item.unit, zone_name="Main store", reason_code="spoiled", photo_storage_key="k",
        photo_content_type="image/jpeg", created_at=utcnow() - timedelta(days=days_ago),
    ))


def _move(db, item, kind, qty, days_ago, reason=""):
    db.add(models.StockMovement(
        inventory_item_id=item.id, movement_type=kind, quantity=qty, reason=reason,
        created_at=utcnow() - timedelta(days=days_ago),
    ))


def test_wastage_pattern_is_filed_once_even_after_dismissal(client, db_session):
    _tenant_, owner, jack, _amina, restaurant = _stack(db_session, "waste")
    cabbage = _item(db_session, restaurant)
    for days in (1, 3, 6):
        _spoil(db_session, restaurant, jack, cabbage, days)
    twice = _item(db_session, restaurant, "Milk")
    for days in (1, 2):
        _spoil(db_session, restaurant, jack, twice, days)
    db_session.commit()

    assert insight_scan.scan_restaurant(db_session, restaurant.id) >= 1
    cards = _cards(db_session, restaurant, "wastage_pattern")
    assert len(cards) == 1
    card = cards[0]
    assert card.noticed == "Cabbage was thrown away 3 times in the last 14 days (4.5 kg in all)."
    assert card.actor_staff_role == "stockkeeper" and card.touches_money is False
    assert json.loads(card.action_json)["par_level"] == 6.4
    db_session.refresh(cabbage)
    assert cabbage.par_level == 8, "a card never changes stock settings by itself"

    insight_scan.scan_restaurant(db_session, restaurant.id)
    assert len(_cards(db_session, restaurant, "wastage_pattern")) == 1
    res = client.post(f"/api/v1/store/insights/{card.id}/resolve", headers=_auth(_token(jack)), json={"decision": "dismiss"})
    assert res.status_code == 200, res.text
    insight_scan.scan_restaurant(db_session, restaurant.id)
    assert len(_cards(db_session, restaurant, "wastage_pattern")) == 1


def test_slow_mover_only_for_old_unused_stock(client, db_session):
    _t, _owner, _jack, _amina, restaurant = _stack(db_session, "slow")
    stale = _item(db_session, restaurant, "Flour")
    _move(db_session, stale, models.StockMovementType.IN, 10, 30, "delivery")
    fresh = _item(db_session, restaurant, "Salt")
    _move(db_session, fresh, models.StockMovementType.IN, 10, 2, "delivery")
    busy = _item(db_session, restaurant, "Rice")
    _move(db_session, busy, models.StockMovementType.IN, 10, 30, "delivery")
    _move(db_session, busy, models.StockMovementType.OUT, 2, 3, "kitchen")
    shuffled = _item(db_session, restaurant, "Oil")
    _move(db_session, shuffled, models.StockMovementType.IN, 10, 30, "delivery")
    _move(db_session, shuffled, models.StockMovementType.OUT, 2, 3, "moved")
    empty = _item(db_session, restaurant, "Salt old", qty=0)
    _move(db_session, empty, models.StockMovementType.IN, 10, 30, "delivery")
    unknown = _item(db_session, restaurant, "Mystery")
    db_session.commit()

    insight_scan.scan_restaurant(db_session, restaurant.id)
    names = sorted(c.noticed for c in _cards(db_session, restaurant, "slow_mover"))
    assert names == ["Flour has not been used in 14 days.", "Oil has not been used in 14 days."]
    assert unknown.id not in [json.loads(c.action_json).get("item_id") for c in _cards(db_session, restaurant)]


def _sale(db, restaurant, dish, plates, days_ago=1):
    order = models.Order(restaurant_id=restaurant.id, status=models.OrderStatus.SERVED, total=0, created_at=utcnow() - timedelta(days=days_ago))
    db.add(order)
    db.flush()
    db.add(models.OrderItem(order_id=order.id, menu_item_id=dish.id, quantity=plates, unit_price=100))


def test_recipe_variance_skips_when_nothing_sold_then_flags_the_gap(client, db_session):
    _t, _owner, _jack, _amina, restaurant = _stack(db_session, "var")
    beef = _item(db_session, restaurant, "Beef")
    dish = models.MenuItem(restaurant_id=restaurant.id, name="Stew", price=100)
    db_session.add(dish)
    db_session.commit()
    db_session.add(models.MenuIngredient(menu_item_id=dish.id, inventory_item_id=beef.id, quantity_per_serving=0.2, yield_fraction=1.0))
    _move(db_session, beef, models.StockMovementType.OUT, 14, 2, "kitchen")
    db_session.commit()

    assert insight_scan.scan_restaurant(db_session, restaurant.id) == 0
    assert _cards(db_session, restaurant, "recipe_variance") == []

    _sale(db_session, restaurant, dish, 45)  # 45 plates x 0.2 = 9 kg expected, 14 kg left the store
    db_session.commit()
    insight_scan.scan_restaurant(db_session, restaurant.id)
    insight_scan.scan_restaurant(db_session, restaurant.id)
    cards = _cards(db_session, restaurant, "recipe_variance")
    assert [c.noticed for c in cards] == [
        "14 kg of Beef left the store in the last 7 days, but sales only explain about 9 kg."
    ]
    assert cards[0].actor_staff_role == "stockkeeper" and cards[0].touches_money is False


def test_recipe_variance_ignores_zone_moves_and_normal_usage(client, db_session):
    _t, _owner, _jack, _amina, restaurant = _stack(db_session, "varok")
    beef = _item(db_session, restaurant, "Beef")
    dish = models.MenuItem(restaurant_id=restaurant.id, name="Stew", price=100)
    db_session.add(dish)
    db_session.commit()
    db_session.add(models.MenuIngredient(menu_item_id=dish.id, inventory_item_id=beef.id, quantity_per_serving=0.2, yield_fraction=1.0))
    _move(db_session, beef, models.StockMovementType.OUT, 9.5, 2, "kitchen")
    _move(db_session, beef, models.StockMovementType.OUT, 30, 2, "moved")
    _sale(db_session, restaurant, dish, 45)
    db_session.commit()
    insight_scan.scan_restaurant(db_session, restaurant.id)
    assert _cards(db_session, restaurant, "recipe_variance") == []


def _delivery_line(db, restaurant, user, item):
    receipt = models.DeliveryReceipt(restaurant_id=restaurant.id, received_by_user_id=user.id, status="keyed")
    db.add(receipt)
    db.flush()
    line = models.DeliveryReceiptLine(receipt_id=receipt.id, inventory_item_id=item.id, item_name=item.item_name, quantity=5, unit=item.unit, keyed_by_user_id=user.id)
    db.add(line)
    db.commit()
    return receipt, line


def test_supplier_price_rise_is_a_money_card_for_the_owner_only(client, db_session):
    _t, owner, jack, amina, restaurant = _stack(db_session, "price")
    tomato = _item(db_session, restaurant, "Tomatoes", cost_cents=10000)
    dish = models.MenuItem(restaurant_id=restaurant.id, name="Tomato stew", price=100)
    db_session.add(dish)
    db_session.commit()
    db_session.add(models.MenuIngredient(menu_item_id=dish.id, inventory_item_id=tomato.id, quantity_per_serving=0.3))
    _receipt, line = _delivery_line(db_session, restaurant, jack, tomato)

    small = client.post(f"/api/v1/store/deliveries/{_receipt.id}/prices", headers=_auth(_token(amina)), json={"lines": [{"line_id": line.id, "cost_per_unit_kes": 105}]})
    assert small.status_code == 200, small.text
    assert _cards(db_session, restaurant, "supplier_price") == []

    big = client.post(f"/api/v1/store/deliveries/{_receipt.id}/prices", headers=_auth(_token(amina)), json={"lines": [{"line_id": line.id, "cost_per_unit_kes": 130}]})
    assert big.status_code == 200, big.text
    card = _cards(db_session, restaurant, "supplier_price")[0]
    assert card.touches_money is True and card.actor_staff_role == "owner"
    assert card.noticed == "The price of Tomatoes is now KES 130 per kg, up 24% from KES 105 (on the delivery from the supplier)."
    assert "Tomato stew" in card.why_it_matters

    def seen(user):
        res = client.get("/api/v1/store/approvals", headers=_auth(_token(user))).json().get("pending") or []
        return [c for c in res if c.get("kind") == "insight" and c["id"] == card.id]

    assert seen(owner) and not seen(jack) and not seen(amina)
    again = client.post(f"/api/v1/store/deliveries/{_receipt.id}/prices", headers=_auth(_token(amina)), json={"lines": [{"line_id": line.id, "cost_per_unit_kes": 150}]})
    assert again.status_code == 200
    assert len(_cards(db_session, restaurant, "supplier_price")) == 1


def test_purchase_order_price_rise_files_one_owner_card(client, db_session):
    _t, owner, _jack, _amina, restaurant = _stack(db_session, "po")
    flour = _item(db_session, restaurant, "Flour")
    supplier = models.Supplier(restaurant_id=restaurant.id, name="Mill")
    db_session.add(supplier)
    db_session.commit()
    for days, cents in ((12, 5000), (2, 6500)):
        db_session.add(models.PurchaseOrder(
            restaurant_id=restaurant.id, supplier_id=supplier.id, inventory_item_id=flour.id, quantity_ordered=10,
            cost_per_unit=cents, ordered_at=utcnow() - timedelta(days=days),
        ))
    db_session.commit()
    insight_scan.scan_restaurant(db_session, restaurant.id)
    insight_scan.scan_restaurant(db_session, restaurant.id)
    cards = _cards(db_session, restaurant, "supplier_price")
    assert len(cards) == 1 and cards[0].touches_money
    assert cards[0].noticed == "The price of Flour is now KES 65 per kg, up 30% from KES 50 (on the latest order from Mill)."


def _eat(day_offset, hour, minute=0):
    base = datetime.now(insight_scan.EAT).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return base + timedelta(days=day_offset)


def _close_row(db, restaurant, user, at_eat):
    db.add(models.DayClose(
        restaurant_id=restaurant.id, user_id=user.id, status="reported",
        created_at=at_eat.astimezone(timezone.utc).replace(tzinfo=None),
    ))
    db.commit()


def test_missed_and_late_close(client, db_session):
    _t, _owner, jack, _amina, restaurant = _stack(db_session, "close")
    rice = _item(db_session, restaurant, "Rice")
    _move(db_session, rice, models.StockMovementType.OUT, 1, 1, "kitchen")
    db_session.query(models.StockMovement).update({"created_at": _eat(-1, 14).astimezone(timezone.utc).replace(tzinfo=None)})
    db_session.commit()

    assert insight_scan._close_checks(db_session, restaurant, _eat(0, 9, 30)) == 0, "too early to call it missed"
    assert insight_scan._close_checks(db_session, restaurant, _eat(0, 10, 30)) == 1
    assert insight_scan._close_checks(db_session, restaurant, _eat(0, 11, 30)) == 0, "filed once"
    card = _cards(db_session, restaurant, "missed_close")[0]
    assert card.actor_staff_role == "controller" and card.touches_money is False
    assert card.noticed.startswith("Nobody closed the day on ")

    _close_row(db_session, restaurant, jack, _eat(0, 1, 40))
    db_session.query(models.StoreInsight).delete()
    db_session.commit()
    assert insight_scan._close_checks(db_session, restaurant, _eat(0, 10, 30)) == 1
    late = _cards(db_session, restaurant, "late_close")[0]
    assert "was filed at 01:40" in late.noticed


def test_a_day_nobody_worked_is_not_a_missed_close(client, db_session):
    _t, _owner, _jack, _amina, restaurant = _stack(db_session, "quiet")
    assert insight_scan._close_checks(db_session, restaurant, _eat(0, 12)) == 0


def test_an_on_time_close_files_nothing(client, db_session):
    _t, _owner, jack, _amina, restaurant = _stack(db_session, "ontime")
    _close_row(db_session, restaurant, jack, _eat(-1, 22, 30))
    assert insight_scan._close_checks(db_session, restaurant, _eat(0, 12)) == 0


def test_the_scan_is_on_the_schedule():
    import main

    jobs = {}

    class FakeScheduler:
        def __init__(self, *args, **kwargs):
            pass

        def add_job(self, func, trigger=None, **kwargs):
            jobs[kwargs.get("id")] = func

        def start(self):
            pass

    with patch("apscheduler.schedulers.background.BackgroundScheduler", FakeScheduler):
        main._start_scheduler()
    assert jobs["insight_scan"] is main._run_insight_scan_job


def test_the_scheduled_job_files_cards(client, db_session):
    import main

    _t, _owner, jack, _amina, restaurant = _stack(db_session, "job")
    cabbage = _item(db_session, restaurant)
    for days in (1, 2, 3):
        _spoil(db_session, restaurant, jack, cabbage, days)
    db_session.commit()
    with patch("database.SessionLocal", lambda: db_session), patch.object(db_session, "close", lambda: None):
        main._run_insight_scan_job()
    assert len(_cards(db_session, restaurant, "wastage_pattern")) == 1
