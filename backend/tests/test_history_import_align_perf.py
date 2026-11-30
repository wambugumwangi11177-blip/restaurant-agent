"""History pack: insert-time date align (append-only safe) and SQL budget."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import event

import models
from services.history_date_align import compute_history_day_shift
from services.platform_history_import import apply_history_pack, extract_history_csvs
from services.platform_import_runner import run_platform_import_job
from tests.factories import seed_owner
from tests.test_platform_history_import import _real_history_zip
from time_utils import utcnow

NAIROBI = ZoneInfo("Africa/Nairobi")

# Fixture pack is ~22 rows across 7 files; pre-batch import should stay well under 200 SQL.
HISTORY_PACK_SQL_BUDGET = 200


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


def test_history_align_at_insert_respects_append_only_guards(db_session):
    """Shifted dates at insert — no post-import UPDATE on append-only rows."""
    owner, restaurant, _ = seed_owner(
        db_session, email="align-guard@leviii.test", tenant_name="Aviary Align (demo)"
    )
    anchor = date(2026, 11, 28)
    db_session.add(
        models.Order(
            restaurant_id=restaurant.id,
            status=models.OrderStatus.SERVED,
            total=10_000,
            created_at=datetime(anchor.year, anchor.month, anchor.day, 18, 0),
        )
    )
    db_session.commit()
    files = extract_history_csvs(_real_history_zip())
    shift = compute_history_day_shift(db_session, restaurant.id, files)
    assert shift.days > 0
    apply_history_pack(db_session, restaurant.id, owner, files, day_shift=shift)
    db_session.commit()
    spoil = db_session.query(models.SpoilageRecord).filter_by(restaurant_id=restaurant.id).first()
    assert spoil is not None
    local = spoil.created_at.replace(tzinfo=timezone.utc).astimezone(NAIROBI).date()
    assert local <= anchor
    order = db_session.query(models.Order).filter_by(restaurant_id=restaurant.id).one()
    assert order.created_at.date() == anchor


def test_history_import_job_skips_post_shift_on_history_pack(client, db_session, monkeypatch):
    owner, _, _, _, _ = __import__("tests.test_data_wall_eleven", fromlist=["_seed_pair"])._seed_pair(
        db_session
    )
    monkeypatch.setenv("COMPANY_OS_SERVICE_TOKEN", "test-platform-token")
    monkeypatch.setenv("COMPANY_OS_ACTOR_EMAIL", owner.email)
    headers = {"X-Company-OS-Token": "test-platform-token"}
    created = client.post(
        "/api/v1/admin/platform/restaurants",
        headers=headers,
        json={"tenant_name": "Job Align (demo)", "restaurant_name": "Job Align (demo)"},
    )
    rid = created.json()["restaurant_id"]
    db_session.add(
        models.Order(restaurant_id=rid, status=models.OrderStatus.SERVED, total=5000, created_at=utcnow())
    )
    db_session.commit()
    queued = client.post(
        f"/api/v1/admin/platform/restaurants/{rid}/import/confirm",
        headers=headers,
        data={"align_sales_to_yesterday": "true"},
        files={"file": ("aviary-history.zip", _real_history_zip(), "application/zip")},
    )
    assert queued.status_code == 202
    run_platform_import_job(queued.json()["job_id"])
    job = db_session.get(models.PlatformImportJob, queued.json()["job_id"])
    assert job.status == "done", job.error


def test_invoices_attach_grn_token_in_notes_only(db_session):
    owner, restaurant, _ = seed_owner(db_session, email="grn-notes@leviii.test")
    existing = models.DeliveryReceipt(
        restaurant_id=restaurant.id,
        received_by_user_id=owner.id,
        received_at=utcnow(),
        grn_reference=None,
        notes="GR-P-260901 · PO-P-260901 · Invoice INV-P-260901",
        status="keyed",
    )
    db_session.add(existing)
    db_session.commit()
    files = extract_history_csvs(_real_history_zip())
    apply_history_pack(db_session, restaurant.id, owner, files)
    db_session.commit()
    db_session.refresh(existing)
    assert existing.invoice_reference == "INV-P-260901"


def test_invoices_attach_to_existing_grn_refs(db_session):
    owner, restaurant, _ = seed_owner(db_session, email="grn-match@leviii.test")
    existing = models.DeliveryReceipt(
        restaurant_id=restaurant.id,
        received_by_user_id=owner.id,
        received_at=utcnow(),
        notes="Goods receipt",
        grn_reference="GR-P-260901",
        status="keyed",
    )
    db_session.add(existing)
    db_session.commit()
    files = extract_history_csvs(_real_history_zip())
    apply_history_pack(db_session, restaurant.id, owner, files)
    db_session.commit()
    db_session.refresh(existing)
    assert existing.invoice_reference == "INV-P-260901"
    assert existing.invoice_due_on is not None
    assert (
        db_session.query(models.DeliveryReceipt)
        .filter_by(restaurant_id=restaurant.id, grn_reference="GR-P-260901")
        .count()
        == 1
    )


def _nairobi_date(dt: datetime | None) -> date | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc).astimezone(NAIROBI).date()


def test_align_single_shift_caps_at_order_day(db_session):
    owner, restaurant, _ = seed_owner(db_session, email="align-cap@leviii.test")
    anchor = date(2026, 11, 28)
    db_session.add(
        models.Order(
            restaurant_id=restaurant.id,
            status=models.OrderStatus.SERVED,
            total=10_000,
            created_at=datetime(anchor.year, anchor.month, anchor.day, 18, 0),
        )
    )
    db_session.commit()
    files = extract_history_csvs(_real_history_zip())
    shift = compute_history_day_shift(db_session, restaurant.id, files)
    apply_history_pack(db_session, restaurant.id, owner, files, day_shift=shift)
    db_session.commit()
    rid = restaurant.id
    history_dates: list[date] = []
    for row in db_session.query(models.KitchenHandover).filter_by(restaurant_id=rid):
        d = _nairobi_date(row.created_at)
        if d:
            history_dates.append(d)
    for row in db_session.query(models.SpoilageRecord).filter_by(restaurant_id=rid):
        d = _nairobi_date(row.created_at)
        if d:
            history_dates.append(d)
    for row in db_session.query(models.DayClose).filter_by(restaurant_id=rid):
        d = _nairobi_date(row.created_at)
        if d:
            history_dates.append(d)
    for row in db_session.query(models.RestaurantExpense).filter_by(restaurant_id=rid):
        history_dates.append(row.business_date)
    for row in db_session.query(models.KitchenProductionBatch).filter_by(restaurant_id=rid):
        history_dates.append(row.business_date)
    for row in db_session.query(models.DayCashClose).filter_by(restaurant_id=rid):
        history_dates.append(row.business_date)
    assert history_dates
    assert max(history_dates) <= anchor
    assert max(history_dates) == anchor


def test_history_pack_sql_statement_budget(db_session):
    owner, restaurant, _ = seed_owner(db_session, email="sql-budget@leviii.test")
    files = extract_history_csvs(_real_history_zip())

    def run():
        apply_history_pack(db_session, restaurant.id, owner, files)
        db_session.commit()

    _, statements = _captured_sql(db_session, run)
    assert len(statements) <= HISTORY_PACK_SQL_BUDGET, (
        f"history import emitted {len(statements)} SQL statements (cap {HISTORY_PACK_SQL_BUDGET})"
    )