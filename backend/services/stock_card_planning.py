"""Estimate stock cover from the restaurant's dated ingredient cards."""
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

import models


def measured_stock(db: Session, restaurant_id: int):
    close_line = models.DayCloseLine
    close = models.DayClose
    item = models.InventoryItem
    supplier = models.Supplier
    latest = (db.query(func.max(close_line.service_date)).join(close, close.id == close_line.close_id)
              .filter(close.restaurant_id == restaurant_id, close_line.issued_qty.isnot(None)).scalar())
    if latest is None:
        return None
    since = latest - timedelta(days=13)
    cards = (db.query(close_line.inventory_item_id, close_line.unit, close_line.service_date, close_line.issued_qty)
             .join(close, close.id == close_line.close_id)
             .filter(close.restaurant_id == restaurant_id, close_line.service_date.between(since, latest),
                     close_line.issued_qty.isnot(None)).all())
    usage = defaultdict(lambda: defaultdict(float))
    for iid, unit, service_day, qty in cards:
        usage[iid, unit][service_day] += qty
    pairs = (db.query(item, supplier).outerjoin(supplier, (supplier.id == item.default_supplier_id) &
                                               (supplier.restaurant_id == restaurant_id))
             .filter(item.restaurant_id == restaurant_id).order_by(item.item_name).all())
    rows = []
    for stock, vendor in pairs:
        series = usage.get((stock.id, stock.unit), {})
        days = len(series)
        rate = sum(series.values()) / days if days else None
        lead = vendor.avg_lead_days if vendor else None
        cover = stock.quantity / rate if rate and rate > 0 and stock.quantity is not None else None
        lead_need = rate * lead if lead is not None and rate is not None else None
        short = max(0, lead_need - stock.quantity) if lead_need is not None and stock.quantity is not None else None
        status = "red" if short and short > 0 else "amber" if stock.quantity is not None and stock.low_stock_threshold is not None and stock.quantity <= stock.low_stock_threshold else "neutral"
        rows.append({"name": stock.item_name, "unit": stock.unit, "on_hand": stock.quantity,
                     "par": stock.par_level, "sample_days": days, "daily_use": round(rate, 3) if rate is not None else None,
                     "lead_days": lead, "supplier": vendor.name if vendor else None,
                     "shortfall": round(short, 3) if short is not None else None,
                     "days_left": round(cover, 1) if cover is not None else None,
                     "days_label": f"{cover:.1f} days at recorded use" if cover is not None else "cover unmeasured",
                     "status": status})
    rows.sort(key=lambda r: (r["status"] != "red", r["status"] != "amber", r["days_left"] is None,
                             r["days_left"] if r["days_left"] is not None else 0, r["name"]))
    return {"has_data": bool(rows), "rows": rows, "from": since, "through": latest,
            "source": "dated stock cards", "empty": "Add dated ingredient issues and a physical count."}

