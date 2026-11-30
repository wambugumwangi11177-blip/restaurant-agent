"""Approval reminder escalation schedule."""
from datetime import timedelta

import models
from services.approval_workflow import _due_at_for_stage, ensure_reminder_row, process_due_reminders, resolve_reminder
from tests.test_storekeeper_foundation import _tenant
from time_utils import utcnow


def test_reminder_stages_fire_in_order(db_session):
    _, _, restaurant = _tenant(db_session, "Eleven", "rem@eleven.leviii")
    created = utcnow() - timedelta(hours=3)
    row = models.ApprovalReminder(
        restaurant_id=restaurant.id,
        kind="waste",
        entity_id=99,
        actor_staff_role="owner",
        stage=1,
        created_at=created,
    )
    db_session.add(row)
    db_session.commit()
    assert _due_at_for_stage(created, 2) <= utcnow()
    process_due_reminders(db_session, restaurant.id)
    db_session.refresh(row)
    assert row.stage >= 2
    resolve_reminder(db_session, restaurant.id, "waste", 99)
    db_session.refresh(row)
    assert row.resolved_at is not None


def test_ensure_creates_immediate_stage(db_session):
    _, _, restaurant = _tenant(db_session, "Eleven", "rem2@eleven.leviii")
    row = ensure_reminder_row(db_session, restaurant.id, "waste", 1, None)
    assert row.stage >= 1


def test_backfill_covers_every_pending_kind_without_a_write_hook(db_session):
    """Kinds that never called ensure_reminder_row at insert time still get a row."""
    from datetime import date, timedelta

    from services.approval_workflow import backfill_missing_reminders

    owner, _jack, restaurant = _tenant(db_session, "Eleven", "rem3@eleven.leviii")
    supplier = models.Supplier(restaurant_id=restaurant.id, name="Farm")
    zone = models.StockZone(restaurant_id=restaurant.id, name="Dry", kind="store")
    db_session.add_all([supplier, zone])
    db_session.flush()
    schedule = models.ScheduleChangeRequest(
        restaurant_id=restaurant.id,
        proposed_by_user_id=owner.id,
        payload_json="{}",
        status="needs_approval",
    )
    restock = models.PurchaseOrder(
        restaurant_id=restaurant.id,
        supplier_id=supplier.id,
        quantity_ordered=2,
        status="PENDING",
        requested_by_user_id=owner.id,
    )
    delivery = models.DeliveryReceipt(
        restaurant_id=restaurant.id,
        received_by_user_id=owner.id,
        record_source="live",
        owner_review_status="none",
    )
    handover = models.KitchenHandover(
        restaurant_id=restaurant.id,
        created_by_user_id=owner.id,
        record_source="live",
        owner_review_status="none",
        photo_storage_key="live/skip",
    )
    imported = models.DeliveryReceipt(
        restaurant_id=restaurant.id,
        received_by_user_id=owner.id,
        record_source="import",
        owner_review_status="none",
    )
    photo = models.StoreZoneDayPhoto(
        restaurant_id=restaurant.id,
        zone_id=zone.id,
        business_date=date.today(),
        phase="open",
        user_id=owner.id,
        photo_storage_key="zone/open",
        photo_content_type="image/jpeg",
    )
    bill = models.RunningCost(
        restaurant_id=restaurant.id,
        user_id=owner.id,
        kind="rent",
        label="Rent",
        amount_cents=1000,
        status="approved",
        payment_state="unpaid",
        next_due_on=date.today() - timedelta(days=3),
        created_at=utcnow(),
    )
    db_session.add_all([schedule, restock, delivery, handover, imported, photo, bill])
    db_session.flush()
    db_session.add_all([
        models.DeliveryVisionCheck(receipt_id=delivery.id, status="unavailable"),
        models.DeliveryVisionCheck(receipt_id=imported.id, status="unavailable"),
        models.HandoverVisionCheck(handover_id=handover.id, status="unavailable"),
        models.StoreZoneDayPhotoCheck(photo_id=photo.id, status="unavailable"),
    ])
    db_session.commit()

    created = backfill_missing_reminders(db_session)
    assert created >= 6
    kinds = {
        row.kind
        for row in db_session.query(models.ApprovalReminder).filter(
            models.ApprovalReminder.restaurant_id == restaurant.id
        )
    }
    assert {"schedule", "restock", "bill_due", "zone_photo", "delivery", "handover"} <= kinds
    imported_rows = db_session.query(models.ApprovalReminder).filter(
        models.ApprovalReminder.restaurant_id == restaurant.id,
        models.ApprovalReminder.kind == "delivery",
        models.ApprovalReminder.entity_id == imported.id,
    ).all()
    assert imported_rows == []