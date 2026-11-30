"""Preloaded maps and insert-time date shift for history pack import."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from eleven_import import _find_supplier
from services.history_date_align import shift_date, shift_datetime
from time_utils import utcnow

_GRN_TOKEN = re.compile(r"GR-[A-Z0-9][A-Z0-9-]*", re.IGNORECASE)


def extract_grn_token(text: str | None) -> str | None:
    """Pull a GR-* id from Aviary delivery notes (e.g. ``GR-P-260901 · PO …``)."""
    if not text:
        return None
    head = text.split("·")[0].strip()
    for chunk in (head, text.strip()):
        match = _GRN_TOKEN.search(chunk)
        if match:
            return match.group(0).upper()
    return None


def grn_lookup_keys(ref: str) -> list[str]:
    raw = (ref or "").strip()
    variants: set[str] = set()
    token = extract_grn_token(raw)
    if token:
        variants.add(token)
        variants.add(token.lower())
    if raw:
        variants.add(raw)
        variants.add(raw.upper())
        variants.add(raw.lower())
        if not token and not raw.upper().startswith("GR-"):
            variants.add(f"GR-{raw}".upper())
    return list(variants)


@dataclass
class HistoryImportContext:
    db: Session
    restaurant_id: int
    user: models.User
    day_shift: timedelta = field(default_factory=timedelta)
    keys: set[tuple[str, str]] = field(default_factory=set)
    pending_key_rows: list[dict] = field(default_factory=list)
    items_by_lower: dict[str, models.InventoryItem] = field(default_factory=dict)
    new_items: list[models.InventoryItem] = field(default_factory=list)
    receipts_by_key: dict[str, models.DeliveryReceipt] = field(default_factory=dict)
    staff_by_lower: dict[str, models.User] = field(default_factory=dict)
    chefs_by_lower: dict[str, models.StoreChef] = field(default_factory=dict)
    suppliers_by_lower: dict[str, models.Supplier] = field(default_factory=dict)
    restaurant: models.Restaurant | None = None

    @classmethod
    def build(
        cls,
        db,
        restaurant_id: int,
        user: models.User,
        *,
        day_shift: timedelta | None = None,
    ) -> HistoryImportContext:
        ctx = cls(
            db=db,
            restaurant_id=restaurant_id,
            user=user,
            day_shift=day_shift or timedelta(0),
        )
        ctx._preload_keys()
        ctx._preload_items()
        ctx._preload_receipts()
        ctx._preload_suppliers()
        ctx._preload_staff_and_chefs()
        return ctx

    def _preload_keys(self) -> None:
        rows = (
            self.db.query(models.ImportAppliedKey.sheet, models.ImportAppliedKey.natural_key)
            .filter(models.ImportAppliedKey.restaurant_id == self.restaurant_id)
            .all()
        )
        self.keys = {(sheet, key.lower()) for sheet, key in rows}

    def _preload_items(self) -> None:
        for item in (
            self.db.query(models.InventoryItem)
            .filter(models.InventoryItem.restaurant_id == self.restaurant_id)
            .all()
        ):
            self.items_by_lower[item.item_name.strip().lower()] = item

    def _preload_receipts(self) -> None:
        for receipt in (
            self.db.query(models.DeliveryReceipt)
            .filter(models.DeliveryReceipt.restaurant_id == self.restaurant_id)
            .all()
        ):
            if receipt.grn_reference:
                for key in grn_lookup_keys(receipt.grn_reference):
                    self.receipts_by_key.setdefault(key.lower(), receipt)
            elif receipt.notes:
                token = extract_grn_token(receipt.notes)
                if token:
                    for key in grn_lookup_keys(token):
                        self.receipts_by_key.setdefault(key.lower(), receipt)

    def _preload_suppliers(self) -> None:
        for supplier in (
            self.db.query(models.Supplier)
            .filter(models.Supplier.restaurant_id == self.restaurant_id)
            .all()
        ):
            self.suppliers_by_lower[supplier.name.strip().lower()] = supplier

    def _preload_staff_and_chefs(self) -> None:
        self.restaurant = (
            self.db.query(models.Restaurant).filter(models.Restaurant.id == self.restaurant_id).first()
        )
        if self.restaurant is None:
            return
        members = (
            self.db.query(models.StaffMember, models.User)
            .join(models.User, models.User.id == models.StaffMember.user_id)
            .filter(
                models.StaffMember.restaurant_id == self.restaurant_id,
                models.User.tenant_id == self.restaurant.tenant_id,
                models.User.is_active.is_(True),
            )
            .all()
        )
        for member, user in members:
            if member.name:
                self.staff_by_lower[member.name.strip().lower()] = user
        for chef in (
            self.db.query(models.StoreChef).filter(models.StoreChef.restaurant_id == self.restaurant_id).all()
        ):
            self.chefs_by_lower[chef.name.strip().lower()] = chef

    def shifted(self, day: date | None) -> date | None:
        return shift_date(day, self.day_shift)

    def shifted_dt(self, dt: datetime) -> datetime:
        return shift_datetime(dt, self.day_shift) or dt

    def key_taken(self, sheet: str, natural_key: str) -> bool:
        return (sheet, natural_key.lower()) in self.keys

    def mark(self, sheet: str, natural_key: str) -> None:
        key = natural_key.lower()
        if (sheet, key) in self.keys:
            return
        self.keys.add((sheet, key))
        self.pending_key_rows.append(
            {
                "restaurant_id": self.restaurant_id,
                "sheet": sheet,
                "natural_key": key,
                "created_at": utcnow(),
            }
        )

    def flush_pending_keys(self) -> None:
        if not self.pending_key_rows:
            return
        chunk = self.pending_key_rows
        self.pending_key_rows = []
        self.db.bulk_insert_mappings(models.ImportAppliedKey, chunk)

    def find_receipt(self, grn_ref: str) -> models.DeliveryReceipt | None:
        for key in grn_lookup_keys(grn_ref):
            hit = self.receipts_by_key.get(key.lower())
            if hit is not None:
                return hit
        return None

    def register_receipt(self, receipt: models.DeliveryReceipt) -> None:
        if receipt.grn_reference:
            for key in grn_lookup_keys(receipt.grn_reference):
                self.receipts_by_key[key.lower()] = receipt
        token = extract_grn_token(receipt.notes or receipt.grn_reference or "")
        if token:
            for key in grn_lookup_keys(token):
                self.receipts_by_key[key.lower()] = receipt

    def get_or_create_item(self, name: str, unit: str = "") -> models.InventoryItem:
        clean = name.strip()
        key = clean.lower()
        item = self.items_by_lower.get(key)
        if item:
            return item
        item = models.InventoryItem(
            restaurant_id=self.restaurant_id,
            item_name=clean,
            quantity=0.0,
            unit=unit or "each",
            low_stock_threshold=0,
        )
        self.new_items.append(item)
        self.items_by_lower[key] = item
        return item

    def flush_new_items(self) -> None:
        if not self.new_items:
            return
        self.db.add_all(self.new_items)
        self.db.flush()
        self.new_items.clear()

    def staff_by_name(self, name: str) -> models.User | None:
        clean = name.strip()
        if not clean:
            return None
        hit = self.staff_by_lower.get(clean.lower())
        if hit:
            return hit
        if "@" in clean:
            return (
                self.db.query(models.User)
                .filter(
                    models.User.tenant_id == (self.restaurant.tenant_id if self.restaurant else None),
                    func.lower(models.User.email) == clean.lower(),
                    models.User.is_active.is_(True),
                )
                .first()
            )
        return None

    def chef_by_name(self, name: str) -> models.StoreChef | None:
        clean = name.strip().lower()
        return self.chefs_by_lower.get(clean) if clean else None

    def supplier_by_name(self, name: str) -> models.Supplier | None:
        clean = name.strip().lower()
        if not clean:
            return None
        hit = self.suppliers_by_lower.get(clean)
        if hit:
            return hit
        found = _find_supplier(self.db, self.restaurant_id, name)
        if found:
            self.suppliers_by_lower[clean] = found
        return found