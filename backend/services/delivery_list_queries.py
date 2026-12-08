"""Batched payloads for GET /store/deliveries (Aviary-scale GRN lists)."""
from __future__ import annotations

import json
from collections import defaultdict

from sqlalchemy.orm import Session, joinedload

import models
from store_access import can_see_prices


def _latest_vision_by_receipt(
    db: Session, receipt_ids: list[int]
) -> dict[int, models.DeliveryVisionCheck]:
    if not receipt_ids:
        return {}
    rows = (
        db.query(models.DeliveryVisionCheck)
        .filter(models.DeliveryVisionCheck.receipt_id.in_(receipt_ids))
        .order_by(models.DeliveryVisionCheck.receipt_id.asc(), models.DeliveryVisionCheck.id.desc())
        .all()
    )
    out: dict[int, models.DeliveryVisionCheck] = {}
    for row in rows:
        if row.receipt_id not in out:
            out[row.receipt_id] = row
    return out


def delivery_public_payloads(
    db: Session,
    receipts: list[models.DeliveryReceipt],
    viewer: models.User,
) -> list[dict]:
    if not receipts:
        return []
    ids = [r.id for r in receipts]
    supplier_ids = {r.supplier_id for r in receipts if r.supplier_id}
    suppliers: dict[int, models.Supplier] = {}
    if supplier_ids:
        suppliers = {
            s.id: s
            for s in db.query(models.Supplier).filter(models.Supplier.id.in_(supplier_ids)).all()
        }
    lines_by: dict[int, list[models.DeliveryReceiptLine]] = defaultdict(list)
    for line in (
        db.query(models.DeliveryReceiptLine)
        .filter(models.DeliveryReceiptLine.receipt_id.in_(ids))
        .order_by(models.DeliveryReceiptLine.receipt_id.asc(), models.DeliveryReceiptLine.id.asc())
        .all()
    ):
        lines_by[line.receipt_id].append(line)
    photos_by: dict[int, list[models.DeliveryEvidencePhoto]] = defaultdict(list)
    for photo in (
        db.query(models.DeliveryEvidencePhoto)
        .filter(models.DeliveryEvidencePhoto.receipt_id.in_(ids))
        .order_by(models.DeliveryEvidencePhoto.receipt_id.asc(), models.DeliveryEvidencePhoto.id.asc())
        .all()
    ):
        photos_by[photo.receipt_id].append(photo)
    checks = _latest_vision_by_receipt(db, ids)

    payloads: list[dict] = []
    for receipt in receipts:
        supplier = suppliers.get(receipt.supplier_id) if receipt.supplier_id else None
        lines = lines_by.get(receipt.id, [])
        photos = photos_by.get(receipt.id, [])
        check = checks.get(receipt.id)
        payload = {
            "id": receipt.id,
            "supplier": supplier.name if supplier else None,
            "received_at": receipt.received_at.isoformat() if receipt.received_at else None,
            "status": receipt.status,
            "grn_reference": receipt.grn_reference,
            "invoice_reference": receipt.invoice_reference,
            "invoice_due_on": receipt.invoice_due_on.isoformat() if receipt.invoice_due_on else None,
            "invoice_paid_at": (
                receipt.invoice_paid_at.isoformat() if receipt.invoice_paid_at else None
            ),
            "lines": [
                {
                    "id": line.id,
                    "item_id": line.inventory_item_id,
                    "item_name": line.item_name,
                    "source_line": line.source_line,
                    "buy_quantity": line.buy_quantity,
                    "buy_unit": line.buy_unit,
                    "quantity": line.quantity,
                    "unit": line.unit,
                }
                for line in lines
            ],
            "photos": [{"id": photo.id, "kind": photo.kind} for photo in photos],
        }
        result = {}
        if check and check.result_json:
            try:
                result = json.loads(check.result_json)
            except json.JSONDecodeError:
                result = {}
        status = check.status if check else "pending"
        if can_see_prices(viewer):
            for entry, line in zip(payload["lines"], lines):
                entry["buy_price_kes"] = line.buy_price_cents / 100 if line.buy_price_cents is not None else None
                entry["invoice_value_kes"] = line.invoice_value_cents / 100 if line.invoice_value_cents is not None else None
            payload["ai"] = status
            payload["ai_label"] = "AI"
            if status == "unavailable":
                payload["ai_note"] = "AI check unavailable"
            elif result.get("note"):
                payload["ai_note"] = result["note"]
            if result.get("compare_fallback") and payload.get("ai_note"):
                payload["ai_note"] = f"{payload['ai_note']} Qwen wrote this after DeepSeek failed."
            if status == "mismatch":
                payload["mismatches"] = result.get("mismatches") or []
        else:
            payload["ai_label"] = (
                "AI check unavailable" if status == "unavailable" else "AI"
            )
            payload["ai"] = (
                "unavailable"
                if status == "unavailable"
                else ("pending" if status == "pending" else "checked")
            )
        payloads.append(payload)
    return payloads


def query_deliveries_page(
    db: Session,
    restaurant_id: int,
    *,
    limit: int = 50,
    offset: int = 0,
) -> list[models.DeliveryReceipt]:
    safe_limit = max(1, min(limit, 200))
    safe_offset = max(0, offset)
    return (
        db.query(models.DeliveryReceipt)
        .filter(models.DeliveryReceipt.restaurant_id == restaurant_id)
        .options(joinedload(models.DeliveryReceipt.supplier))
        .order_by(models.DeliveryReceipt.id.desc())
        .offset(safe_offset)
        .limit(safe_limit)
        .all()
    )