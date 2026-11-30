"""Owner Money v11 — charts and monthly ledger."""
from __future__ import annotations

import io
from calendar import monthrange
from collections import defaultdict
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse
from openpyxl import Workbook
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy import extract, func
from sqlalchemy.orm import Session

import auth
import models
from ai.menu_engineer import get_menu_engineering
from ai.revenue_forecaster import get_revenue_forecast
from database import get_db
from routers.deps import get_or_create_restaurant
from routers.eleven_owner import _require_owner
from services.dish_cost import dish_cost_map
from services.owner_food_cost import food_cost_cents_for_window
from services.owner_sales_data import restaurant_has_paid_sales, sales_empty_hint
from services.owner_prefs import read_month_ledger, read_prefs, write_month_ledger
from time_utils import utcnow

router = APIRouter(prefix="/eleven/money", tags=["eleven-money-v11"])


def _orders(db, rid, days=90):
    from services.owner_sales_window import owner_sales_window

    since, until = owner_sales_window(db, rid, days)
    return (
        db.query(models.Order)
        .filter(
            models.Order.restaurant_id == rid,
            models.Order.created_at >= since,
            models.Order.created_at <= until,
            models.Order.is_paid.is_(True),
            models.Order.status != models.OrderStatus.CANCELLED,
        )
        .all()
    )


@router.get("/forecast")
def money_forecast(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    data = get_revenue_forecast(db, restaurant.id)
    days = data.get("forecast") or []
    points = [
        {
            "day": row.get("date"),
            "low_kes": (row.get("low") or row.get("confidence_low") or 0) / 100.0,
            "high_kes": (row.get("high") or row.get("confidence_high") or 0) / 100.0,
            "mid_kes": (row.get("predicted_revenue") or row.get("revenue") or 0) / 100.0,
        }
        for row in days
    ]
    plates = (data.get("category_breakdown") or [])[:8]
    has_history = restaurant_has_paid_sales(db, restaurant.id)
    return {
        "has_sales": bool(points) or has_history,
        "points": points,
        "plates_by_dish": [
            {"name": p.get("category") or p.get("name"), "plates": p.get("qty", 0)} for p in plates
        ],
        "empty": sales_empty_hint(has_history),
    }


@router.get("/waterfall")
def money_waterfall(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    pnl = owner_pnl_sync(db, current_user)
    if not pnl.get("has_sales"):
        return {"has_sales": False, "steps": [], "empty": sales_empty_hint(restaurant_has_paid_sales(db, restaurant.id))}
    pay_label = "Pay" if pnl["labor_cents"] > 0 else "Pay (add in Settings)"
    steps = [
        {"label": "Sales", "kes": pnl["revenue_cents"] / 100.0},
        {"label": "Food cost", "kes": -(pnl["food_cost_cents"] / 100.0)},
        {"label": "Gross profit", "kes": pnl["gross_margin_cents"] / 100.0},
        {"label": "Bills", "kes": -(pnl["bills_cents"] / 100.0)},
        {"label": pay_label, "kes": -(pnl["labor_cents"] / 100.0)},
        {"label": "Net", "kes": pnl["net_cents"] / 100.0},
    ]
    return {"has_sales": True, "steps": steps, "empty": None}


def owner_pnl_sync(db, current_user):
    restaurant = get_or_create_restaurant(db, current_user)
    from services.owner_sales_window import owner_sales_window

    since, until = owner_sales_window(db, restaurant.id, 30)
    revenue_cents = int(
        db.query(func.coalesce(func.sum(models.Order.total), 0))
        .filter(
            models.Order.restaurant_id == restaurant.id,
            models.Order.is_paid.is_(True),
            models.Order.status != models.OrderStatus.CANCELLED,
            models.Order.created_at >= since,
            models.Order.created_at <= until,
        )
        .scalar()
        or 0
    )
    cost_map = dish_cost_map(db, restaurant.id)
    food_cost_cents = food_cost_cents_for_window(db, restaurant.id, cost_map, since=since, until=until)
    from services.owner_operating_costs import operating_costs_cents_for_period

    bills_cents = operating_costs_cents_for_period(db, restaurant.id, since, until)
    labor_cents = int(
        db.query(func.coalesce(func.sum(models.LaborShift.labor_cost), 0))
        .filter(models.LaborShift.restaurant_id == restaurant.id, models.LaborShift.shift_date >= since.date())
        .scalar()
        or 0
    )
    gross = revenue_cents - food_cost_cents
    net = gross - bills_cents - labor_cents
    has_history = restaurant_has_paid_sales(db, restaurant.id)
    return {
        "has_sales": revenue_cents > 0 or has_history,
        "revenue_cents": revenue_cents,
        "food_cost_cents": food_cost_cents,
        "bills_cents": bills_cents,
        "labor_cents": labor_cents,
        "gross_margin_cents": gross,
        "net_cents": net,
    }


@router.get("/pnl/monthly/{period}")
def monthly_pnl(period: str, db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    if len(period) != 7 or period[4] != "-":
        raise HTTPException(status_code=422, detail="period YYYY-MM")
    y, m = int(period[:4]), int(period[5:])
    start = utcnow().replace(year=y, month=m, day=1, hour=0, minute=0, second=0, microsecond=0)
    if m == 12:
        end = start.replace(year=y + 1, month=1)
    else:
        end = start.replace(month=m + 1)
    revenue = int(
        db.query(func.coalesce(func.sum(models.Order.total), 0))
        .filter(
            models.Order.restaurant_id == restaurant.id,
            models.Order.created_at >= start,
            models.Order.created_at < end,
            models.Order.is_paid.is_(True),
            models.Order.status != models.OrderStatus.CANCELLED,
        )
        .scalar()
        or 0
    )
    cost_map = dish_cost_map(db, restaurant.id)
    food = food_cost_cents_for_window(db, restaurant.id, cost_map, since=start, until=end)
    from services.owner_operating_costs import operating_costs_cents_for_period

    bills = operating_costs_cents_for_period(db, restaurant.id, start, end)
    pay = (
        db.query(func.coalesce(func.sum(models.LaborShift.labor_cost), 0))
        .filter(
            models.LaborShift.restaurant_id == restaurant.id,
            models.LaborShift.shift_date >= start.date(),
            models.LaborShift.shift_date < end.date(),
        )
        .scalar()
        or 0
    )
    gross = revenue - food
    net = gross - int(bills) - int(pay)
    prefs = read_prefs(restaurant)
    target = float(prefs.get("monthly_sales_target_kes") or 0) * 100
    lines = [
        {"line": "Sales", "kes": revenue / 100, "pct_sales": 100.0 if revenue else None},
        {"line": "Food cost", "kes": food / 100, "pct_sales": round(100 * food / revenue, 1) if revenue else None},
        {"line": "Gross profit", "kes": gross / 100, "pct_sales": round(100 * gross / revenue, 1) if revenue else None},
        {"line": "Bills", "kes": bills / 100, "pct_sales": round(100 * bills / revenue, 1) if revenue else None},
        {"line": "Pay", "kes": pay / 100, "pct_sales": round(100 * pay / revenue, 1) if revenue else None},
        {"line": "Net", "kes": net / 100, "pct_sales": round(100 * net / revenue, 1) if revenue else None},
    ]
    ledger = read_month_ledger(restaurant, period)
    locked = bool(ledger and ledger.get("locked_at"))
    summary = (
        ledger.get("summary")
        if ledger
        else (f"Net {net/100:,.0f} KES on sales {revenue/100:,.0f} KES this month." if revenue else None)
    )
    return {
        "period": period,
        "has_sales": revenue > 0 or restaurant_has_paid_sales(db, restaurant.id),
        "lines": lines,
        "locked": locked,
        "vs_target_pct": round(100 * revenue / target, 1) if target and revenue else None,
        "summary": summary,
        "empty": sales_empty_hint(restaurant_has_paid_sales(db, restaurant.id)),
    }


@router.post("/pnl/monthly/{period}/lock")
def lock_month(period: str, db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    payload = monthly_pnl(period, db, current_user)
    if not payload.get("has_sales"):
        raise HTTPException(status_code=400, detail="No sales to lock")
    ledger = {
        "locked_at": utcnow().isoformat(),
        "lines": payload["lines"],
        "summary": payload.get("summary"),
    }
    write_month_ledger(db, restaurant, period, ledger)
    db.commit()
    return {"period": period, "locked": True}


@router.get("/export/monthly/{period}.xlsx")
def export_xlsx(period: str, db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    data = monthly_pnl(period, db, current_user)
    wb = Workbook()
    ws = wb.active
    ws.title = period
    ws.append(["Line", "KES", "% of sales"])
    for row in data.get("lines") or []:
        ws.append([row["line"], row["kes"], row.get("pct_sales")])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="pnl-{period}.xlsx"'},
    )


@router.get("/export/monthly/{period}.pdf")
def export_pdf(period: str, db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    data = monthly_pnl(period, db, current_user)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(72, 800, f"Monthly P&L — {period}")
    y = 770
    for row in data.get("lines") or []:
        c.drawString(72, y, f"{row['line']}: {row['kes']:,.0f} KES")
        y -= 18
    if data.get("summary"):
        c.drawString(72, y - 10, str(data["summary"])[:120])
    c.showPage()
    c.save()
    buf.seek(0)
    return Response(content=buf.getvalue(), media_type="application/pdf")


@router.get("/where")
def where_money(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    pnl = owner_pnl_sync(db, current_user)
    if not pnl.get("has_sales"):
        return {"has_sales": False, "slices": [], "empty": sales_empty_hint(restaurant_has_paid_sales(db, restaurant.id))}
    rev = pnl["revenue_cents"]
    slices = [
        {"name": "Food", "kes": pnl["food_cost_cents"] / 100},
        {"name": "Bills", "kes": pnl["bills_cents"] / 100},
        {"name": "Pay", "kes": pnl["labor_cents"] / 100},
        {"name": "Left over", "kes": max(0, pnl["net_cents"]) / 100},
    ]
    return {"has_sales": True, "slices": slices, "revenue_kes": rev / 100, "empty": None}


@router.get("/food-cost-series")
def food_cost_series(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    prefs = read_prefs(restaurant)
    target = float(prefs.get("food_cost_target_pct") or 32)
    cost_map = dish_cost_map(db, restaurant.id)
    from ai.analysis_clock import analysis_anchor

    anchor = analysis_anchor(db, restaurant.id)
    points = []
    for w in range(8):
        until = anchor - timedelta(days=w * 7)
        since = until - timedelta(days=7)
        rev = int(
            db.query(func.coalesce(func.sum(models.Order.total), 0))
            .filter(
                models.Order.restaurant_id == restaurant.id,
                models.Order.created_at >= since,
                models.Order.created_at < until,
                models.Order.is_paid.is_(True),
                models.Order.status != models.OrderStatus.CANCELLED,
            )
            .scalar()
            or 0
        )
        food = food_cost_cents_for_window(db, restaurant.id, cost_map, since=since, until=until)
        pct = round(100 * food / rev, 1) if rev else None
        points.append({"week": f"-{w + 1}w", "pct": pct, "over_target": pct is not None and pct > target})
    has = any(p["pct"] is not None for p in points)
    return {"has_sales": has, "points": list(reversed(points)), "target_pct": target, "empty": "Starts when recipes and sales exist."}


@router.get("/payments")
def payments_split(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    orders = _orders(db, restaurant.id, 30)
    cash = mpesa = card = 0
    for o in orders:
        amt = int(o.total or 0)
        if o.payment_method == models.PaymentMethod.CASH:
            cash += amt
        elif o.payment_method == models.PaymentMethod.MPESA:
            mpesa += amt
        elif o.payment_method == models.PaymentMethod.CARD:
            card += amt
    total = cash + mpesa + card
    return {
        "has_sales": total > 0,
        "slices": [
            {"name": "Cash", "kes": cash / 100},
            {"name": "M-Pesa", "kes": mpesa / 100},
            {"name": "Card", "kes": card / 100},
        ],
        "drawer_expected_kes": cash / 100,
        "empty": sales_empty_hint(restaurant_has_paid_sales(db, restaurant.id)),
    }


@router.get("/bills")
def money_bills(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    rows = (
        db.query(models.RunningCost)
        .filter(models.RunningCost.restaurant_id == restaurant.id)
        .order_by(models.RunningCost.id.desc())
        .limit(40)
        .all()
    )
    paid = due = unknown = 0
    for r in rows:
        if r.status == "unknown" or r.amount_cents == 0:
            unknown += 1
        elif r.payment_state == "paid":
            paid += 1
        else:
            due += 1
    from collections import defaultdict

    orders = _orders(db, restaurant.id, 30)
    expense_rows = (
        db.query(models.RestaurantExpense.business_date, func.coalesce(func.sum(models.RestaurantExpense.amount_cents), 0))
        .filter(models.RestaurantExpense.restaurant_id == restaurant.id)
        .group_by(models.RestaurantExpense.business_date)
        .all()
    )
    expense_count = (
        db.query(func.count(models.RestaurantExpense.id))
        .filter(models.RestaurantExpense.restaurant_id == restaurant.id)
        .scalar()
        or 0
    )
    sales_by_day: dict[str, int] = defaultdict(int)
    for o in orders:
        if not o.created_at:
            continue
        key = o.created_at.date().isoformat()
        sales_by_day[key] += int(o.total or 0)
    bill_by_day: dict[str, int] = defaultdict(int)
    bill_labels: dict[str, str] = {}
    largest_on_day: dict[str, int] = {}
    for r in rows:
        if r.status != "approved" or not int(r.amount_cents or 0):
            continue
        due = r.next_due_on
        if due is None and r.approved_at:
            due = r.approved_at.date()
        if due is None:
            continue
        key = due.isoformat()
        amt = int(r.amount_cents or 0)
        bill_by_day[key] += amt
        if amt >= largest_on_day.get(key, 0):
            largest_on_day[key] = amt
            bill_labels[key] = (r.label or r.kind or "Bill").replace("[DEMO] ", "")
    for business_date, cents in expense_rows:
        if not business_date:
            continue
        key = business_date.isoformat()
        amt = int(cents or 0)
        bill_by_day[key] += amt
        if amt >= largest_on_day.get(key, 0):
            largest_on_day[key] = amt
            bill_labels[key] = bill_labels.get(key) or "Imported bills"

    days = sorted(set(sales_by_day.keys()) | set(bill_by_day.keys()))[-30:]
    if not days:
        days = sorted(sales_by_day.keys())[-30:]
    series = []
    running = 0
    lowest_kes = None
    lowest_day = None
    lowest_bill = None
    for day in days:
        sales = sales_by_day.get(day, 0)
        bills = bill_by_day.get(day, 0)
        running += sales - bills
        after = running / 100.0
        series.append({"day": day, "after_bills_kes": after, "bills_kes": bills / 100.0})
        if lowest_kes is None or after < lowest_kes:
            lowest_kes = after
            lowest_day = day
            if bills > 0:
                lowest_bill = bill_labels.get(day)
    has = bool(rows) or expense_count > 0
    return {
        "has_sales": has,
        "expense_count": int(expense_count),
        "paid": paid,
        "due": due,
        "unknown": unknown,
        "cash_after_bills": series,
        "lowest_after_bills_kes": lowest_kes,
        "lowest_day": lowest_day,
        "lowest_bill_label": lowest_bill,
        "empty": "Starts when bills are added in Settings." if not has else None,
    }


@router.get("/goals")
def money_goals(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    prefs = read_prefs(restaurant)
    from ai.analysis_clock import analysis_anchor

    anchor = analysis_anchor(db, restaurant.id)
    since = anchor.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    sales = (
        db.query(func.coalesce(func.sum(models.Order.total), 0))
        .filter(
            models.Order.restaurant_id == restaurant.id,
            models.Order.created_at >= since,
            models.Order.created_at <= anchor,
            models.Order.is_paid.is_(True),
            models.Order.status != models.OrderStatus.CANCELLED,
        )
        .scalar()
        or 0
    )
    target_kes = float(prefs.get("monthly_sales_target_kes") or 0)
    return {
        "has_sales": sales > 0,
        "sales_kes": sales / 100,
        "target_kes": target_kes,
        "progress_pct": round(100 * (sales / 100) / target_kes, 1) if target_kes and sales else None,
        "food_cost_target_pct": prefs.get("food_cost_target_pct"),
        "empty": "Set targets in Settings.",
    }


@router.get("/dishes/summary")
def dishes_summary(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    eng = get_menu_engineering(db, restaurant.id)
    matrix = eng.get("matrix") or []
    sold = [
        m
        for m in matrix
        if int(m.get("qty_sold") or 0) > 0 and "(demo)" not in (m.get("name") or "").lower()
    ]
    if not sold:
        return {"has_sales": False, "empty": sales_empty_hint(restaurant_has_paid_sales(db, restaurant.id))}
    quad = [
        {
            "name": i.get("name"),
            "x": float(i.get("popularity_pct") or 0),
            "y": float(i.get("margin_pct") or 0),
            "class": i.get("classification"),
        }
        for i in sold[:24]
    ]
    plate_profit = sorted(sold, key=lambda m: int(m.get("contribution") or 0), reverse=True)[:8]
    bestsellers = sorted(sold, key=lambda m: int(m.get("qty_sold") or 0), reverse=True)[:8]
    pareto = eng.get("pareto") or {}
    since = utcnow() - timedelta(days=30)
    type_rows = (
        db.query(models.Order.order_type, func.coalesce(func.sum(models.Order.total), 0))
        .filter(
            models.Order.restaurant_id == restaurant.id,
            models.Order.is_paid.is_(True),
            models.Order.status != models.OrderStatus.CANCELLED,
            models.Order.created_at >= since,
        )
        .group_by(models.Order.order_type)
        .all()
    )
    delivery_vs_dine = [
        {"channel": (row[0].value if hasattr(row[0], "value") else str(row[0] or "unknown")), "kes": int(row[1]) / 100}
        for row in type_rows
    ]
    group_labels = {
        "Star": "Sells well and pays well",
        "Plowhorse": "Sells well, thin profit",
        "Puzzle": "Pays well, sells slowly",
        "Dog": "Slow and thin",
    }
    menu_groups: list[dict] = []
    for key, label in group_labels.items():
        names = [m["name"] for m in sold if m.get("classification") == key]
        if names:
            menu_groups.append({"id": key, "label": label, "dishes": names[:12]})
    stars = sum(1 for m in sold if m.get("classification") == "Star")
    workhorses = sum(1 for m in sold if m.get("classification") == "Plowhorse")
    suggestions = []
    for rec in (eng.get("recommendations") or [])[:5]:
        suggestions.append(
            {
                "title": f"{rec.get('action')}: {rec.get('item')}",
                "detail": rec.get("reason") or rec.get("impact") or "",
            }
        )
    return {
        "has_sales": True,
        "dish_count": len(sold),
        "stars_count": stars,
        "workhorses_count": workhorses,
        "menu_groups": menu_groups,
        "quadrant": quad,
        "plate_profit": [{"name": m["name"], "kes": int(m.get("contribution") or 0) / 100} for m in plate_profit],
        "bestsellers": [{"name": m["name"], "plates": int(m.get("qty_sold") or 0)} for m in bestsellers],
        "pareto": pareto.get("items") or [],
        "suggestions": suggestions,
        "delivery_vs_dine": delivery_vs_dine,
        "freshness": "Live · from your sales",
        "empty": None,
    }


@router.get("/heatmap")
def sales_heatmap(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    orders = _orders(db, restaurant.id, 30)
    grid: dict[tuple[int, int], int] = defaultdict(int)
    for o in orders:
        if not o.created_at:
            continue
        dow = o.created_at.weekday()
        hour = o.created_at.hour
        grid[(dow, hour)] += int(o.total or 0)
    cells = [{"dow": d, "hour": h, "kes": v / 100} for (d, h), v in grid.items()]
    return {
        "has_sales": bool(cells) or restaurant_has_paid_sales(db, restaurant.id),
        "cells": cells,
        "empty": sales_empty_hint(restaurant_has_paid_sales(db, restaurant.id)),
    }


@router.get("/three-month")
def three_month(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    from ai.analysis_clock import analysis_anchor
    from services.owner_sales_window import owner_month_buckets

    anchor = analysis_anchor(db, restaurant.id)
    bars = []
    for start, end, label in owner_month_buckets(db, restaurant.id, 3):
        total = (
            db.query(func.coalesce(func.sum(models.Order.total), 0))
            .filter(
                models.Order.restaurant_id == restaurant.id,
                models.Order.created_at >= start,
                models.Order.created_at < end,
                models.Order.is_paid.is_(True),
                models.Order.status != models.OrderStatus.CANCELLED,
            )
            .scalar()
            or 0
        )
        bars.append({"month": label, "kes": total / 100})
    avg = sum(b["kes"] for b in bars) / len(bars) if bars else 0
    out = bars
    if out and out[-1]["month"] == anchor.strftime("%Y-%m") and anchor.day < monthrange(anchor.year, anchor.month)[1]:
        out[-1]["partial"] = True
        out[-1]["month"] = f"{out[-1]['month']} (partial)"
    has = any(b["kes"] for b in bars) or restaurant_has_paid_sales(db, restaurant.id)
    return {"has_sales": has, "bars": out, "average_kes": avg, "empty": sales_empty_hint(restaurant_has_paid_sales(db, restaurant.id))}


@router.get("/waste")
def money_waste(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    rows = (
        db.query(models.SpoilageRecord)
        .filter(models.SpoilageRecord.restaurant_id == restaurant.id)
        .order_by(models.SpoilageRecord.id.desc())
        .limit(50)
        .all()
    )
    missing = (
        db.query(models.StockMovement)
        .join(models.InventoryItem)
        .filter(
            models.InventoryItem.restaurant_id == restaurant.id,
            models.StockMovement.reason.contains("variance"),
        )
        .count()
    )
    inv_ids = {r.inventory_item_id for r in rows[:12] if r.inventory_item_id}
    inv_cost = {}
    if inv_ids:
        for iid, cents in (
            db.query(models.InventoryItem.id, models.InventoryItem.cost_per_unit_cents)
            .filter(models.InventoryItem.id.in_(inv_ids))
            .all()
        ):
            inv_cost[iid] = float(cents or 0) / 100.0
    bars = []
    for r in rows[:12]:
        cost = int((inv_cost.get(r.inventory_item_id, 0)) * r.quantity)
        bars.append({"label": r.item_name, "kes": cost / 100, "reason": r.reason_code or "waste"})
    if missing:
        bars.append({"label": "Missing stock", "kes": missing * 500, "reason": "shrink"})
    return {"has_sales": bool(bars), "bars": bars, "empty": "Shows up when waste or shrink is recorded."}


@router.get("/weekday-profit")
def weekday_profit(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    orders = _orders(db, restaurant.id, 60)
    by_dow: dict[int, int] = defaultdict(int)
    for o in orders:
        if o.created_at:
            by_dow[o.created_at.weekday()] += int(o.total or 0)
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    bars = [{"day": names[d], "kes": by_dow[d] / 100} for d in range(7)]
    has = sum(by_dow.values()) > 0 or restaurant_has_paid_sales(db, restaurant.id)
    return {"has_sales": has, "bars": bars, "empty": sales_empty_hint(restaurant_has_paid_sales(db, restaurant.id))}


@router.get("/avg-spend")
def avg_spend(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    orders = _orders(db, restaurant.id, 90)
    by_week: dict[str, list[int]] = defaultdict(list)
    for o in orders:
        if o.created_at:
            key = o.created_at.date().isocalendar()[:2]
            by_week[str(key)].append(int(o.total or 0))
    points = [{"week": k, "kes": sum(v) / len(v) / 100} for k, v in sorted(by_week.items())[-12:]]
    has = bool(points) or restaurant_has_paid_sales(db, restaurant.id)
    return {"has_sales": has, "points": points, "empty": sales_empty_hint(restaurant_has_paid_sales(db, restaurant.id))}


@router.get("/voids")
def voids_by_staff(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    since = utcnow() - timedelta(days=30)
    voids = (
        db.query(models.Order)
        .filter(
            models.Order.restaurant_id == restaurant.id,
            models.Order.status == models.OrderStatus.CANCELLED,
            models.Order.created_at >= since,
        )
        .all()
    )
    bars = [{"label": "Voided tickets", "count": len(voids), "kes": sum(int(o.total or 0) for o in voids) / 100}]
    return {"has_sales": bool(voids), "bars": bars, "empty": "Shows when voids are recorded."}


@router.get("/supplier-prices")
def supplier_prices(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    items = (
        db.query(models.InventoryItem)
        .filter(models.InventoryItem.restaurant_id == restaurant.id)
        .order_by(models.InventoryItem.id)
        .limit(12)
        .all()
    )
    supplier_ids = {i.default_supplier_id for i in items if i.default_supplier_id}
    suppliers = {}
    if supplier_ids:
        for sid, name in db.query(models.Supplier.id, models.Supplier.name).filter(models.Supplier.id.in_(supplier_ids)).all():
            suppliers[sid] = name
    item_ids = [i.id for i in items if i.cost_per_unit]
    pos_by_item: dict[int, list] = defaultdict(list)
    if item_ids:
        pos_rows = (
            db.query(models.PurchaseOrder)
            .filter(
                models.PurchaseOrder.restaurant_id == restaurant.id,
                models.PurchaseOrder.inventory_item_id.in_(item_ids),
                models.PurchaseOrder.cost_per_unit.isnot(None),
            )
            .order_by(models.PurchaseOrder.id.desc())
            .limit(72)
            .all()
        )
        for p in pos_rows:
            if len(pos_by_item[p.inventory_item_id]) < 6:
                pos_by_item[p.inventory_item_id].append(p)
    lines = []
    for i in items:
        if not i.cost_per_unit:
            continue
        supplier_name = suppliers.get(i.default_supplier_id or 0, "")
        pos = pos_by_item.get(i.id, [])
        trend = [
            {
                "at": (p.ordered_at or p.created_at).date().isoformat() if (p.ordered_at or p.created_at) else "",
                "kes_per_unit": (p.cost_per_unit or 0) / 100,
            }
            for p in reversed(pos)
        ]
        if not trend:
            trend = [{"at": "latest", "kes_per_unit": (i.cost_per_unit or 0)}]
        kes = float(i.cost_per_unit or 0)
        lines.append(
            {
                "name": i.item_name,
                "supplier": supplier_name,
                "kes_per_unit": kes,
                "trend": trend,
            }
        )
    return {"has_sales": bool(lines), "lines": lines, "empty": "Starts when invoice prices are confirmed."}


@router.get("/pnl/periods")
def pnl_periods(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    """Calendar months that have paid sales, newest first — so Oct/Nov imports are selectable."""
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    year = extract("year", models.Order.created_at)
    month = extract("month", models.Order.created_at)
    rows = (
        db.query(year, month, func.coalesce(func.sum(models.Order.total), 0))
        .filter(
            models.Order.restaurant_id == restaurant.id,
            models.Order.is_paid.is_(True),
            models.Order.status != models.OrderStatus.CANCELLED,
        )
        .group_by(year, month)
        .all()
    )
    periods = []
    for y, m, total in rows:
        if not y or not m:
            continue
        periods.append({"period": f"{int(y):04d}-{int(m):02d}", "sales_kes": int(total or 0) / 100})
    periods.sort(key=lambda row: row["period"], reverse=True)
    return {"periods": periods}


@router.get("/board")
def money_board(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    """One payload for the Money screen so the page is a single round trip."""
    _require_owner(current_user)
    from routers.eleven_money import money_sales_series, money_today_strip

    return {
        "today": money_today_strip(db, current_user),
        "series": money_sales_series(30, db, current_user),
        "forecast": money_forecast(db, current_user),
        "waterfall": money_waterfall(db, current_user),
        "where": where_money(db, current_user),
        "food": food_cost_series(db, current_user),
        "payments": payments_split(db, current_user),
        "goals": money_goals(db, current_user),
        "heatmap": sales_heatmap(db, current_user),
        "three_month": three_month(db, current_user),
        "bills": money_bills(db, current_user),
        "suppliers": supplier_prices(db, current_user),
        "dishes": dishes_summary(db, current_user),
    }