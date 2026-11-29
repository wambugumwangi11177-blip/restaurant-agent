"""GET /store/deliveries — batched loads at Aviary GRN scale."""
from __future__ import annotations

import time
from datetime import date

import pytest
from sqlalchemy import event

import models
from tests.test_storekeeper_foundation import _add_staff, _tenant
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
def aviary_grn_restaurant(db_session):
    tenant, owner, restaurant = _tenant(db_session, "Aviary (demo)", "owner-grn@eleven.leviii")
    jack = _add_staff(
        db_session, tenant, restaurant, "jack-grn@eleven.leviii", models.StaffRole.STOCKKEEPER
    )
    supplier = models.Supplier(restaurant_id=restaurant.id, name="Mtoni Produce Co.", is_active=True)
    db_session.add(supplier)
    db_session.flush()
    item = models.InventoryItem(
        restaurant_id=restaurant.id,
        item_name="Papaya",
        quantity=0,
        unit="g",
        low_stock_threshold=1,
        cost_per_unit=0,
    )
    db_session.add(item)
    db_session.flush()
    line_target = 351
    receipts = 111
    per = line_target // receipts
    extra = line_target % receipts
    for i in range(receipts):
        receipt = models.DeliveryReceipt(
            restaurant_id=restaurant.id,
            supplier_id=supplier.id,
            received_by_user_id=jack.id,
            received_at=utcnow(),
            notes=f"GR-P-{i:03d}",
            status="keyed",
            record_source="import",
            invoice_reference=f"INV-P-{i:03d}",
            invoice_due_on=date(2026, 9, 5),
        )
        db_session.add(receipt)
        db_session.flush()
        n_lines = per + (1 if i < extra else 0)
        for j in range(n_lines):
            db_session.add(
                models.DeliveryReceiptLine(
                    receipt_id=receipt.id,
                    inventory_item_id=item.id,
                    item_name=item.item_name,
                    quantity=1.0,
                    unit="g",
                    keyed_by_user_id=jack.id,
                    keyed_at=utcnow(),
                )
            )
    db_session.commit()
    return owner, restaurant


def test_deliveries_list_fast_at_aviary_scale(client, db_session, aviary_grn_restaurant):
    owner, _restaurant = aviary_grn_restaurant
    from tests.test_storekeeper_foundation import _auth, _token

    auth_headers = _auth(_token(owner))

    def call():
        res = client.get("/api/v1/store/deliveries", headers=auth_headers)
        assert res.status_code == 200
        body = res.json()
        assert len(body) == 50
        assert body[0]["invoice_reference"]
        assert "invoice_due_on" in body[0]
        return body

    body, statements = _captured_sql(db_session, call)
    elapsed = 0.0
    t0 = time.perf_counter()
    client.get("/api/v1/store/deliveries", headers=auth_headers)
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0, f"GET /store/deliveries took {elapsed:.2f}s"
    assert len(statements) < 25, f"{len(statements)} SQL statements"