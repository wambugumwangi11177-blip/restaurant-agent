"""History pack import — idempotent, no stock moves, P&L month window."""
from __future__ import annotations

import io
import zipfile
from datetime import date, datetime, time, timezone

import models
from services.platform_history_import import apply_history_pack, extract_history_csvs
from services.platform_import_runner import run_platform_import_job
from tests.test_data_wall_eleven import _seed_pair, _token


def _csv(*lines: str) -> bytes:
    return "\n".join(lines).encode("utf-8")


def _history_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "opening_receipts.csv",
            _csv(
                "id,business_date,created_at,grn_id,supplier_name,item_name,quantity,unit",
                "1,2024-06-01,2024-06-01T10:00:00,GRN-H1,Acme,Flour,10,kg",
            ),
        )
        zf.writestr(
            "supplier_invoices.csv",
            _csv(
                "id,grn_reference,invoice_reference,due_date,paid_date",
                "1,GRN-H1,INV-99,2024-06-15,2024-06-14",
            ),
        )
        zf.writestr(
            "ingredient_handovers.csv",
            _csv(
                "id,business_date,created_at,item_name,quantity,unit",
                "1,2024-06-02,2024-06-02T08:00:00,Flour,2,kg",
            ),
        )
        zf.writestr(
            "expenses.csv",
            _csv(
                "id,business_date,created_at,label,amount_kes",
                "1,2024-06-02,2024-06-02T18:00:00,Repairs,500",
            ),
        )
        zf.writestr(
            "day_totals.csv",
            _csv(
                "id,business_date,created_at,cash_counted_kes,mpesa_counted_kes",
                "1,2024-06-02,2024-06-02T22:00:00,12000,8000",
            ),
        )
        zf.writestr(
            "production_batches.csv",
            _csv(
                "id,business_date,created_at,batch_name,dish_name,portions",
                "1,2024-06-02,2024-06-02T11:00:00,B1,Bread,40",
            ),
        )
        zf.writestr(
            "daily_store.csv",
            _csv(
                "id,business_date,created_at,item_name,quantity,unit,zone_name",
                "1,2024-06-02,2024-06-02T23:00:00,Flour,8,kg,Main store",
            ),
        )
    return buf.getvalue()


def _service_headers(monkeypatch, owner_email: str) -> dict:
    monkeypatch.setenv("COMPANY_OS_SERVICE_TOKEN", "test-platform-token")
    monkeypatch.setenv("COMPANY_OS_ACTOR_EMAIL", owner_email)
    return {"X-Company-OS-Token": "test-platform-token"}


def test_history_pack_idempotent_and_preserves_dates(client, db_session, monkeypatch):
    owner, _, _, _, _ = _seed_pair(db_session)
    headers = _service_headers(monkeypatch, owner.email)
    created = client.post(
        "/api/v1/admin/platform/restaurants",
        headers=headers,
        json={"tenant_name": "Aviary (demo)", "restaurant_name": "Aviary (demo)"},
    )
    restaurant_id = created.json()["restaurant_id"]
    blob = _history_zip()
    for _ in range(2):
        queued = client.post(
            f"/api/v1/admin/platform/restaurants/{restaurant_id}/import/confirm",
            headers=headers,
            files={"file": ("aviary-history.zip", blob, "application/zip")},
        )
        assert queued.status_code == 202
        run_platform_import_job(queued.json()["job_id"])
    handovers = (
        db_session.query(models.KitchenHandover)
        .filter(models.KitchenHandover.restaurant_id == restaurant_id)
        .count()
    )
    assert handovers == 1
    receipt = (
        db_session.query(models.DeliveryReceipt)
        .filter(models.DeliveryReceipt.restaurant_id == restaurant_id)
        .first()
    )
    assert receipt is not None
    assert receipt.invoice_reference == "INV-99"
    assert receipt.record_source == "import"
    created_at = receipt.received_at.replace(tzinfo=timezone.utc)
    assert created_at.date() == date(2024, 6, 1)
    expenses = (
        db_session.query(models.RestaurantExpense)
        .filter(models.RestaurantExpense.restaurant_id == restaurant_id)
        .all()
    )
    assert len(expenses) == 1
    assert expenses[0].amount_cents == 50000
    moves = (
        db_session.query(models.StockMovement)
        .join(models.InventoryItem)
        .filter(models.InventoryItem.restaurant_id == restaurant_id)
        .count()
    )
    assert moves == 0
    flour = (
        db_session.query(models.InventoryItem)
        .filter(
            models.InventoryItem.restaurant_id == restaurant_id,
            models.InventoryItem.item_name == "Flour",
        )
        .first()
    )
    assert flour is not None
    assert flour.quantity == 0.0


def test_operating_costs_respect_month(db_session):
    from routers.deps import get_or_create_restaurant
    from services.owner_operating_costs import operating_costs_cents_for_period

    _, _, owner, restaurant, _ = _seed_pair(db_session)
    restaurant = get_or_create_restaurant(db_session, owner)
    db_session.add(
        models.RunningCost(
            restaurant_id=restaurant.id,
            user_id=owner.id,
            kind="rent",
            label="Rent",
            amount_cents=100_000,
            status="approved",
            next_due_on=date(2024, 5, 1),
        )
    )
    db_session.add(
        models.RunningCost(
            restaurant_id=restaurant.id,
            user_id=owner.id,
            kind="rent",
            label="Rent",
            amount_cents=100_000,
            status="approved",
            next_due_on=date(2024, 6, 1),
        )
    )
    db_session.add(
        models.RestaurantExpense(
            restaurant_id=restaurant.id,
            business_date=date(2024, 6, 10),
            label="Repair",
            amount_cents=5_000,
            user_id=owner.id,
            created_at=datetime(2024, 6, 10, 12, 0),
        )
    )
    db_session.commit()
    june_start = datetime(2024, 6, 1)
    july_start = datetime(2024, 7, 1)
    june_bills = operating_costs_cents_for_period(db_session, restaurant.id, june_start, july_start)
    assert june_bills == 100_000 + 5_000
    may_start = datetime(2024, 5, 1)
    june_start2 = datetime(2024, 6, 1)
    may_bills = operating_costs_cents_for_period(db_session, restaurant.id, may_start, june_start2)
    assert may_bills == 100_000