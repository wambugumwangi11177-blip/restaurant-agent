"""Bounded queries for the owner approval feed."""
from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

import models
from people import person_of

FEED_ROW_LIMIT = 40
FEED_DELIVERY_LIMIT = 20
FEED_PO_LIMIT = 25
FEED_INSIGHT_LIMIT = 30
FEED_EVENTS_CAP = 100


def count_dishes_missing_recipes(db: Session, restaurant_id: int) -> int:
    """One query — not one lookup per dish."""
    has_line = db.query(models.MenuIngredient.menu_item_id).filter(
        models.MenuIngredient.menu_item_id == models.MenuItem.id
    ).exists()
    return int(
        db.query(func.count(models.MenuItem.id))
        .filter(models.MenuItem.restaurant_id == restaurant_id)
        .filter(~has_line)
        .scalar()
        or 0
    )


def load_feed_rows(db: Session, restaurant_id: int) -> dict:
    return {
        "spoilage": (
            db.query(models.SpoilageRecord)
            .filter(models.SpoilageRecord.restaurant_id == restaurant_id)
            .order_by(models.SpoilageRecord.id.desc())
            .limit(FEED_ROW_LIMIT)
            .all()
        ),
        "closes": (
            db.query(models.DayClose)
            .options(joinedload(models.DayClose.lines))
            .filter(models.DayClose.restaurant_id == restaurant_id)
            .order_by(models.DayClose.id.desc())
            .limit(FEED_ROW_LIMIT)
            .all()
        ),
        "handovers": (
            db.query(models.KitchenHandover)
            .options(joinedload(models.KitchenHandover.lines))
            .filter(models.KitchenHandover.restaurant_id == restaurant_id)
            .order_by(models.KitchenHandover.id.desc())
            .limit(FEED_ROW_LIMIT)
            .all()
        ),
        "costs": (
            db.query(models.RunningCost)
            .filter(models.RunningCost.restaurant_id == restaurant_id)
            .order_by(models.RunningCost.id.desc())
            .limit(FEED_ROW_LIMIT)
            .all()
        ),
        "deliveries": (
            db.query(models.DeliveryReceipt)
            .filter(models.DeliveryReceipt.restaurant_id == restaurant_id)
            .order_by(models.DeliveryReceipt.id.desc())
            .limit(FEED_DELIVERY_LIMIT)
            .all()
        ),
        "zone_rows": (
            db.query(models.StoreZoneDayPhoto)
            .filter(models.StoreZoneDayPhoto.restaurant_id == restaurant_id)
            .order_by(models.StoreZoneDayPhoto.id.desc())
            .limit(FEED_ROW_LIMIT)
            .all()
        ),
        "purchase_orders": (
            db.query(models.PurchaseOrder)
            .filter(
                models.PurchaseOrder.restaurant_id == restaurant_id,
                models.PurchaseOrder.status.in_(("PENDING", "APPROVED")),
            )
            .order_by(models.PurchaseOrder.id.desc())
            .limit(FEED_PO_LIMIT)
            .all()
        ),
    }


class FeedLookups:
    def __init__(self, db: Session) -> None:
        self.db = db
        self._users: dict[int, models.User] = {}
        self._staff: dict[int, models.StaffMember] = {}
        self._chefs: dict[int, models.StoreChef] = {}
        self._zones: dict[int, models.StockZone] = {}
        self._suppliers: dict[int, models.Supplier] = {}
        self._person: dict[int, dict] = {}
        self._handover_checks: dict[int, models.HandoverVisionCheck] = {}
        self._delivery_lines: dict[int, list[models.DeliveryReceiptLine]] = defaultdict(list)
        self._delivery_photos: dict[int, models.DeliveryEvidencePhoto] = {}
        self._delivery_checks: dict[int, models.DeliveryVisionCheck] = {}
        self._zone_checks: dict[int, models.StoreZoneDayPhotoCheck] = {}
        self._items: dict[int, models.InventoryItem] = {}

    def person(self, user: models.User | None) -> dict:
        if user is None:
            return person_of(self.db, None)
        if user.id not in self._person:
            self._person[user.id] = person_of(self.db, user)
        return self._person[user.id]

    def person_by_id(self, user_id: int | None) -> dict:
        if not user_id:
            return person_of(self.db, None)
        if user_id not in self._users:
            row = self.db.query(models.User).filter(models.User.id == user_id).first()
            if row:
                self._users[user_id] = row
        return self.person(self._users.get(user_id))

    def chef(self, chef_id: int | None) -> models.StoreChef | None:
        if not chef_id:
            return None
        return self._chefs.get(chef_id)

    def zone(self, zone_id: int) -> models.StoreZone | None:
        return self._zones.get(zone_id)

    def supplier(self, supplier_id: int | None) -> models.Supplier | None:
        if not supplier_id:
            return None
        return self._suppliers.get(supplier_id)

    def handover_check(self, handover_id: int) -> models.HandoverVisionCheck | None:
        return self._handover_checks.get(handover_id)

    def delivery_lines(self, receipt_id: int) -> list[models.DeliveryReceiptLine]:
        return self._delivery_lines.get(receipt_id, [])

    def delivery_photo(self, receipt_id: int) -> models.DeliveryEvidencePhoto | None:
        return self._delivery_photos.get(receipt_id)

    def delivery_check(self, receipt_id: int) -> models.DeliveryVisionCheck | None:
        return self._delivery_checks.get(receipt_id)

    def zone_check(self, photo_id: int) -> models.StoreZoneDayPhotoCheck | None:
        return self._zone_checks.get(photo_id)

    def inventory_item(self, item_id: int | None) -> models.InventoryItem | None:
        if not item_id:
            return None
        return self._items.get(item_id)

    def warm(
        self,
        *,
        user_ids: Iterable[int],
        chef_ids: Iterable[int],
        handover_ids: Iterable[int],
        receipt_ids: Iterable[int],
        zone_ids: Iterable[int],
        photo_ids: Iterable[int],
        supplier_ids: Iterable[int],
        inventory_item_ids: Iterable[int],
    ) -> None:
        uids = {i for i in user_ids if i}
        if uids:
            for row in self.db.query(models.User).filter(models.User.id.in_(uids)).all():
                self._users[row.id] = row
            for row in self.db.query(models.StaffMember).filter(models.StaffMember.user_id.in_(uids)).all():
                if row.user_id not in self._staff:
                    self._staff[row.user_id] = row
            for uid in uids:
                user = self._users.get(uid)
                if user and uid not in self._person:
                    member = self._staff.get(uid)
                    name = (member.name or "").strip() if member else ""
                    if not name:
                        name = (user.email or "Someone").split("@")[0]
                    email = user.email or ""
                    self._person[uid] = {
                        "person_name": name,
                        "person_email": email,
                        "initial": (name[:1] or "?").upper(),
                    }

        cids = {i for i in chef_ids if i}
        if cids:
            for row in self.db.query(models.StoreChef).filter(models.StoreChef.id.in_(cids)).all():
                self._chefs[row.id] = row

        hids = list({i for i in handover_ids if i})
        if hids:
            for row in (
                self.db.query(models.HandoverVisionCheck)
                .filter(models.HandoverVisionCheck.handover_id.in_(hids))
                .order_by(models.HandoverVisionCheck.id.desc())
                .all()
            ):
                if row.handover_id not in self._handover_checks:
                    self._handover_checks[row.handover_id] = row

        rids = list({i for i in receipt_ids if i})
        if rids:
            for row in self.db.query(models.DeliveryReceiptLine).filter(
                models.DeliveryReceiptLine.receipt_id.in_(rids)
            ).all():
                self._delivery_lines[row.receipt_id].append(row)
            for row in self.db.query(models.DeliveryEvidencePhoto).filter(
                models.DeliveryEvidencePhoto.receipt_id.in_(rids)
            ).all():
                if row.receipt_id not in self._delivery_photos:
                    self._delivery_photos[row.receipt_id] = row
            for row in (
                self.db.query(models.DeliveryVisionCheck)
                .filter(models.DeliveryVisionCheck.receipt_id.in_(rids))
                .order_by(models.DeliveryVisionCheck.id.desc())
                .all()
            ):
                if row.receipt_id not in self._delivery_checks:
                    self._delivery_checks[row.receipt_id] = row

        zids = {i for i in zone_ids if i}
        if zids:
            for row in self.db.query(models.StockZone).filter(models.StockZone.id.in_(zids)).all():
                self._zones[row.id] = row

        pids = list({i for i in photo_ids if i})
        if pids:
            for row in (
                self.db.query(models.StoreZoneDayPhotoCheck)
                .filter(models.StoreZoneDayPhotoCheck.photo_id.in_(pids))
                .order_by(models.StoreZoneDayPhotoCheck.id.desc())
                .all()
            ):
                if row.photo_id not in self._zone_checks:
                    self._zone_checks[row.photo_id] = row

        sids = {i for i in supplier_ids if i}
        if sids:
            for row in self.db.query(models.Supplier).filter(models.Supplier.id.in_(sids)).all():
                self._suppliers[row.id] = row

        iids = {i for i in inventory_item_ids if i}
        if iids:
            for row in self.db.query(models.InventoryItem).filter(models.InventoryItem.id.in_(iids)).all():
                self._items[row.id] = row