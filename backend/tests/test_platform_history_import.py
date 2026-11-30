"""History pack import — real Aviary CSV headers, idempotent, no stock moves."""
from __future__ import annotations

import io
import zipfile
from datetime import date, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import models

NAIROBI = ZoneInfo("Africa/Nairobi")
from services.platform_history_import import apply_history_pack, extract_history_csvs
from services.platform_import_runner import run_platform_import_job
from tests.test_data_wall_eleven import _seed_pair, _token

FIXTURES = Path(__file__).parent / "fixtures" / "history_pack"


def _real_history_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path in sorted(FIXTURES.glob("*.csv")):
            zf.writestr(path.name, path.read_bytes())
    return buf.getvalue()


def _service_headers(monkeypatch, owner_email: str) -> dict:
    monkeypatch.setenv("COMPANY_OS_SERVICE_TOKEN", "test-platform-token")
    monkeypatch.setenv("COMPANY_OS_ACTOR_EMAIL", owner_email)
    return {"X-Company-OS-Token": "test-platform-token"}


def test_history_pack_real_headers_idempotent(client, db_session, monkeypatch):
    owner, _, _, _, _ = _seed_pair(db_session)
    headers = _service_headers(monkeypatch, owner.email)
    created = client.post(
        "/api/v1/admin/platform/restaurants",
        headers=headers,
        json={"tenant_name": "Aviary History (demo)", "restaurant_name": "Aviary History (demo)"},
    )
    restaurant_id = created.json()["restaurant_id"]
    blob = _real_history_zip()
    for _ in range(2):
        queued = client.post(
            f"/api/v1/admin/platform/restaurants/{restaurant_id}/import/confirm",
            headers=headers,
            files={"file": ("aviary-history.zip", blob, "application/zip")},
        )
        assert queued.status_code == 202
        run_platform_import_job(queued.json()["job_id"])
    db_session.expire_all()
    handovers = (
        db_session.query(models.KitchenHandover)
        .filter(models.KitchenHandover.restaurant_id == restaurant_id)
        .count()
    )
    assert handovers == 2
    handover = (
        db_session.query(models.KitchenHandover)
        .filter_by(restaurant_id=restaurant_id, import_accepted_by="Barasa T.")
        .first()
    )
    assert handover is not None
    assert handover.import_issued_by == "Mumo A."
    receipt = (
        db_session.query(models.DeliveryReceipt)
        .filter(
            models.DeliveryReceipt.restaurant_id == restaurant_id,
            models.DeliveryReceipt.grn_reference == "GR-P-260901",
        )
        .first()
    )
    assert receipt is not None
    assert receipt.invoice_reference == "INV-P-260901"
    assert receipt.invoice_due_on == date(2026, 9, 5)
    expenses = (
        db_session.query(models.RestaurantExpense)
        .filter(models.RestaurantExpense.restaurant_id == restaurant_id)
        .all()
    )
    assert len(expenses) == 3
    # Daily accrual: expense_kes * month fraction (CHEF row)
    assert expenses[0].amount_cents == 3_222
    cash = (
        db_session.query(models.DayCashClose)
        .filter(models.DayCashClose.restaurant_id == restaurant_id, models.DayCashClose.business_date == date(2026, 9, 1))
        .first()
    )
    assert cash.cash_counted_cents == 820_000
    spoil = (
        db_session.query(models.SpoilageRecord)
        .filter_by(restaurant_id=restaurant_id, quantity=50)
        .one()
    )
    moves = (
        db_session.query(models.StockMovement)
        .join(models.InventoryItem)
        .filter(models.InventoryItem.restaurant_id == restaurant_id)
        .count()
    )
    assert moves == 0


def test_opening_receipts_use_received_date_only(db_session):
    from tests.factories import seed_owner

    owner, restaurant, _ = seed_owner(db_session, email="opening-date@leviii.test")
    files = extract_history_csvs(_real_history_zip())
    small = {k: v for k, v in files.items() if k == "opening_receipts.csv"}
    summary = apply_history_pack(db_session, restaurant.id, owner, small)
    assert summary["opening_receipts"]["inserted"] == 3
    assert not summary["opening_receipts"]["failed"]
    row = (
        db_session.query(models.DeliveryReceipt)
        .filter(models.DeliveryReceipt.grn_reference == "GR-A-260902")
        .one()
    )
    local = row.received_at.replace(tzinfo=timezone.utc).astimezone(NAIROBI).date()
    assert local == date(2026, 9, 2)