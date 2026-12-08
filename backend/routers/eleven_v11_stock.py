"""Owner Stock v11."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import func as sqlfunc
from sqlalchemy.orm import Session, joinedload

import auth
import models
import storage
from ai.inventory_predictor import get_inventory_predictions
from database import get_db
from routers.deps import get_or_create_restaurant
from routers.eleven_outcomes import owner_handover_timeline
from routers.eleven_owner import _require_owner
from services.owner_sales_data import restaurant_has_inventory
from services.prep_suggest import prep_plan
from time_utils import utcnow

router = APIRouter(prefix="/eleven/stock", tags=["eleven-stock-v11"])


@router.get("/levels")
def stock_levels(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    from services.stock_card_planning import measured_stock
    measured = measured_stock(db, restaurant.id)
    if measured is not None:
        return measured
    item_count = (
        db.query(sqlfunc.count(models.InventoryItem.id))
        .filter(models.InventoryItem.restaurant_id == restaurant.id)
        .scalar()
        or 0
    )
    preds: list = []
    if item_count and item_count <= 60:
        try:
            preds = get_inventory_predictions(db, restaurant.id).get("predictions") or []
        except (TypeError, ValueError):
            preds = []
    rows = []
    for p in preds[:30]:
        days = p.get("days_until_depletion")
        status = "green"
        if days is not None and days <= 3:
            status = "red"
        elif days is not None and days <= 7:
            status = "amber"
        days_label = f"{days} days left" if days is not None else "no use yet"
        rows.append(
            {
                "name": p.get("name"),
                "on_hand": p.get("current_stock"),
                "par": p.get("reorder_level"),
                "unit": p.get("unit"),
                "days_left": days,
                "days_label": days_label,
                "status": status,
            }
        )
    if not rows and restaurant_has_inventory(db, restaurant.id):
        items = (
            db.query(models.InventoryItem)
            .filter(models.InventoryItem.restaurant_id == restaurant.id)
            .order_by(models.InventoryItem.item_name)
            .limit(30)
            .all()
        )
        for item in items:
            rows.append(
                {
                    "name": item.item_name,
                    "on_hand": item.quantity,
                    "par": item.par_level or item.low_stock_threshold,
                    "unit": item.unit,
                    "days_left": None,
                    "days_label": "cover unmeasured",
                    "status": "neutral",
                }
            )
    has_inv = restaurant_has_inventory(db, restaurant.id)
    return {
        "has_data": bool(rows),
        "rows": rows,
        "empty": "No stock items on file yet." if not has_inv else "Stock is on file — usage trends appear after kitchen moves.",
    }


@router.get("/reorder")
def stock_reorder(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    pos = (
        db.query(models.PurchaseOrder)
        .filter(models.PurchaseOrder.restaurant_id == restaurant.id, models.PurchaseOrder.status == "PENDING")
        .order_by(models.PurchaseOrder.id.desc())
        .limit(20)
        .all()
    )
    inv_ids = {p.inventory_item_id for p in pos if p.inventory_item_id}
    inv_names = {}
    if inv_ids:
        for iid, iname in db.query(models.InventoryItem.id, models.InventoryItem.item_name).filter(
            models.InventoryItem.id.in_(inv_ids)
        ).all():
            inv_names[iid] = iname
    rows = []
    for p in pos:
        name = inv_names.get(p.inventory_item_id, "Stock") if p.inventory_item_id else "Stock"
        rows.append(
            {
                "id": p.id,
                "item": f"{name} — {p.quantity_ordered:g} {p.unit or ''}".strip(),
                "qty": p.quantity_ordered,
                "unit": p.unit,
                "kes": (p.total_cost or 0) / 100,
            }
        )
    return {"has_data": bool(rows), "rows": rows, "empty": "Starts when stock runs low."}


@router.get("/missing")
def stock_missing(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    since = utcnow() - timedelta(days=14)
    moves = (
        db.query(models.StockMovement)
        .join(models.InventoryItem)
        .filter(
            models.InventoryItem.restaurant_id == restaurant.id,
            models.StockMovement.created_at >= since,
        )
        .order_by(models.StockMovement.id.desc())
        .limit(80)
        .all()
    )
    # Compare only entries for the same identified ingredient. A physical
    # loss also requires independent opening and closing counts.
    from collections import defaultdict
    amounts = defaultdict(lambda: {"issued": 0., "used": 0.})
    for move in moves:
        if move.movement_type != models.StockMovementType.OUT:
            continue
        reason = (move.reason or "").lower()
        if "issue" in reason or "kitchen" in reason:
            amounts[move.inventory_item_id]["issued"] += float(move.quantity or 0)
        elif "sale" in reason:
            amounts[move.inventory_item_id]["used"] += float(move.quantity or 0)
    comparable = [(iid, vs) for iid, vs in amounts.items() if vs["issued"] and vs["used"]]
    if not comparable:
        return {"has_data": False, "empty": "Needs dated issues and sale deductions for the same ingredient."}
    iid, values = comparable[0]
    item = db.query(models.InventoryItem).filter_by(id=iid, restaurant_id=restaurant.id).one()
    return {"has_data": True, "item_name": item.item_name, "unit": item.unit,
            **values, "gap": round(values["used"] - values["issued"], 3), "photo_url": None}


@router.get("/missing/photo")
def stock_missing_photo(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    key = f"stock-variance/{restaurant.id}/rice-gap.jpg"
    if not storage.exists(key):
        raise HTTPException(status_code=404, detail="No photo")
    return Response(content=storage.load(key), media_type="image/jpeg")


@router.get("/spoilage")
def spoilage_list(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    rows = (
        db.query(models.SpoilageRecord)
        .filter(models.SpoilageRecord.restaurant_id == restaurant.id)
        .order_by(models.SpoilageRecord.id.desc())
        .limit(30)
        .all()
    )
    return {
        "has_data": bool(rows),
        "rows": [
            {"item": r.item_name, "qty": r.quantity, "unit": r.unit, "when": r.created_at.isoformat() if r.created_at else None}
            for r in rows
        ],
        "empty": "Starts when expiry or waste is logged.",
    }


@router.get("/handovers")
async def handovers(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    return await owner_handover_timeline(db=db, current_user=current_user)


@router.get("/counts")
def count_history(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    audits = (
        db.query(models.StaffEntryAudit)
        .filter(
            models.StaffEntryAudit.restaurant_id == restaurant.id,
            models.StaffEntryAudit.action.contains("stock"),
        )
        .order_by(models.StaffEntryAudit.id.desc())
        .limit(25)
        .all()
    )
    return {
        "has_data": bool(audits),
        "rows": [{"when": a.created_at.isoformat() if a.created_at else None, "who": a.user_id, "note": a.action} for a in audits],
        "empty": "Starts when stock counts are saved.",
    }


@router.get("/use-trend")
def use_trend(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    card = models.DayCloseLine
    close = models.DayClose
    focus = (db.query(card.inventory_item_id, card.item_name, card.unit).join(close)
             .filter(close.restaurant_id == restaurant.id, card.issued_qty > 0)
             .group_by(card.inventory_item_id, card.item_name, card.unit)
             .order_by(sqlfunc.count(card.id).desc(), card.item_name).first())
    if focus:
        history = (db.query(card.service_date, sqlfunc.sum(card.issued_qty)).join(close)
                   .filter(close.restaurant_id == restaurant.id, card.inventory_item_id == focus[0], card.unit == focus[2],
                           card.service_date.isnot(None), card.issued_qty.isnot(None))
                   .group_by(card.service_date).order_by(card.service_date.desc()).limit(30).all())
        return {"has_data": bool(history), "item": focus[1], "unit": focus[2],
                "points": [{"day": day, "qty": qty} for day, qty in reversed(history)]}
    from services.owner_sales_window import owner_sales_window

    since, until = owner_sales_window(db, restaurant.id, 30)
    moves = (
        db.query(models.StockMovement)
        .join(models.InventoryItem)
        .filter(
            models.InventoryItem.restaurant_id == restaurant.id,
            models.StockMovement.movement_type == models.StockMovementType.OUT,
            models.StockMovement.created_at >= since,
            models.StockMovement.created_at <= until,
        )
        .all()
    )
    focal = min((m.inventory_item_id for m in moves), default=None)
    item = db.query(models.InventoryItem).filter_by(restaurant_id=restaurant.id, id=focal).first() if focal else None
    by_day: dict[str, float] = {}
    for m in moves:
        if m.created_at and m.inventory_item_id == focal:
            d = m.created_at.date().isoformat()
            by_day[d] = by_day.get(d, 0) + float(m.quantity or 0)
    points = [{"day": d, "qty": q} for d, q in sorted(by_day.items())]
    return {"has_data": bool(points), "item": item.item_name if item else None, "unit": item.unit if item else None, "points": points, "empty": "Starts when kitchen uses stock."}


@router.get("/waste")
def waste_bars(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    rows = (
        db.query(
            models.SpoilageRecord.reason_code,
            sqlfunc.coalesce(sqlfunc.sum(models.SpoilageRecord.quantity * models.InventoryItem.cost_per_unit_cents), 0),
        )
        .join(models.InventoryItem, models.InventoryItem.id == models.SpoilageRecord.inventory_item_id)
        .filter(models.SpoilageRecord.restaurant_id == restaurant.id)
        .group_by(models.SpoilageRecord.reason_code)
        .all()
    )
    bars = [
        {"reason": reason or "waste", "kes": float(cents or 0) / 100.0}
        for reason, cents in rows
        if float(cents or 0) > 0
    ]
    return {
        "has_data": bool(bars),
        "bars": bars,
        "empty": "Starts when waste is logged." if not bars else None,
    }


@router.get("/suppliers")
def suppliers_summary(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    suppliers = db.query(models.Supplier).filter(models.Supplier.restaurant_id == restaurant.id).all()
    dated = db.query(models.PurchaseOrder.supplier_id, models.PurchaseOrder.expected_at,
                     models.PurchaseOrder.delivered_at).filter(
        models.PurchaseOrder.restaurant_id == restaurant.id, models.PurchaseOrder.expected_at.isnot(None),
        models.PurchaseOrder.delivered_at.isnot(None)).all()
    from collections import defaultdict
    samples = defaultdict(list)
    for supplier_id, expected, delivered in dated:
        samples[supplier_id].append(delivered <= expected)
    rows = []
    for supplier in suppliers:
        dates = samples[supplier.id]
        rows.append({"name": supplier.name, "lead_days": supplier.avg_lead_days,
                     "dated_deliveries": len(dates), "on_time_pct": round(100 * sum(dates) / len(dates)) if dates else None,
                     "price_jump": "[PRICE-JUMP]" in (supplier.notes or "")})
    return {"has_data": bool(rows), "rows": rows, "empty": "Add a supplier profile to see lead times."}


@router.get("/prep")
def owner_prep(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user), service_date: date | None = None):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    return prep_plan(db, restaurant.id, service_date)
