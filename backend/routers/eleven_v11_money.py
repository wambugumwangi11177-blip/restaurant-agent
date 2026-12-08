"""Owner Money v11 — charts and monthly ledger."""
from __future__ import annotations

import io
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
    from services.money_board_context import MoneyContext, forecast_chart

    return forecast_chart(MoneyContext(db, current_user))


@router.get("/waterfall")
def money_waterfall(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    from services.money_board_context import MoneyContext, waterfall_chart

    return waterfall_chart(MoneyContext(db, current_user))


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
    try:
        y, m = int(period[:4]), int(period[5:])
        start = utcnow().replace(year=y, month=m, day=1, hour=0, minute=0, second=0, microsecond=0)
        if y >= 9999:
            raise ValueError
    except ValueError:
        raise HTTPException(status_code=422, detail="period YYYY-MM")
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
    if locked and ledger.get("lines"):
        saved = ledger["lines"]
        return {"period": period, "has_sales": any(l["line"] == "Sales" and l["kes"] > 0 for l in saved),
                "lines": saved, "locked": True, "summary": ledger.get("summary"),
                "coverage": ledger.get("coverage"), "vs_target_pct": ledger.get("vs_target_pct")}
    groups = (db.query(models.RestaurantExpense.category, func.sum(models.RestaurantExpense.amount_cents))
              .filter(models.RestaurantExpense.restaurant_id == restaurant.id,
                      models.RestaurantExpense.business_date >= start.date(), models.RestaurantExpense.business_date < end.date())
              .group_by(models.RestaurantExpense.category).order_by(func.sum(models.RestaurantExpense.amount_cents).desc()).all())
    dated = sum(int(cents) for _, cents in groups)
    coverage = {"expense_groups": [{"category": label or "Uncategorised", "kes": int(cents) / 100} for label, cents in groups],
                "recurring_kes": (bills - dated) / 100}
    return {"period": period, "has_sales": revenue > 0, "lines": lines, "locked": False,
            "vs_target_pct": round(100 * revenue / target, 1) if target and revenue else None,
            "summary": f"Result as entered {net/100:,.2f} KES on paid sales {revenue/100:,.2f} KES.",
            "coverage": coverage, "empty": "No paid sales recorded in this period."}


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
        "coverage": payload.get("coverage"),
        "vs_target_pct": payload.get("vs_target_pct"),
        "summary": payload.get("summary"),
    }
    write_month_ledger(db, restaurant, period, ledger)
    db.commit()
    return {"period": period, "locked": True}


def export_lines(data):
    labels = {"Sales": "Paid sales", "Food cost": "Estimated ingredients", "Gross profit": "After ingredients",
              "Bills": "Running costs", "Pay": "Recorded shift pay", "Net": "Result as entered"}
    for row in data.get("lines") or []:
        sign = -1 if row["line"] in ("Food cost", "Bills", "Pay") else 1
        share = row.get("pct_sales")
        yield labels.get(row["line"], row["line"]), sign * row["kes"], sign * share if share is not None else None


@router.get("/export/monthly/{period}.xlsx")
def export_xlsx(period: str, db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    _require_owner(current_user)
    data = monthly_pnl(period, db, current_user)
    wb = Workbook()
    ws = wb.active
    ws.title = period
    ws.append(["Line", "KES", "% of sales"])
    for label, amount, share in export_lines(data):
        ws.append([label, amount, share])
    ws.append([])
    ws.append(["Complete payroll, taxes and final net profit are unverified."])
    ws.column_dimensions["A"].width = 58
    ws.column_dimensions["B"].width = 18
    for cell in ws["B"][1:7]:
        cell.number_format = "#,##0.00;[Red]-#,##0.00;0.00"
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
    for label, amount, _ in export_lines(data):
        c.drawString(72, y, f"{label}: {amount:,.2f} KES")
        y -= 18
    c.drawString(72, y - 10, "Complete payroll, taxes and final net profit are unverified.")
    c.showPage()
    c.save()
    buf.seek(0)
    return Response(content=buf.getvalue(), media_type="application/pdf")


@router.get("/where")
def where_money(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    from services.money_board_context import MoneyContext, where_chart

    return where_chart(MoneyContext(db, current_user))


@router.get("/food-cost-series")
def food_cost_series(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    from services.money_board_context import MoneyContext, food_chart

    return food_chart(MoneyContext(db, current_user))


@router.get("/payments")
def payments_split(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    from services.money_board_context import MoneyContext, payments_chart

    return payments_chart(MoneyContext(db, current_user))


@router.get("/bills")
def money_bills(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    from services.money_board_context import MoneyContext, bills_chart

    return bills_chart(MoneyContext(db, current_user))


@router.get("/goals")
def money_goals(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    from services.money_board_context import MoneyContext, goals_chart

    return goals_chart(MoneyContext(db, current_user))


@router.get("/dishes/summary")
def dishes_summary(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    from services.money_board_context import MoneyContext, dishes_chart

    return dishes_chart(MoneyContext(db, current_user))


@router.get("/heatmap")
def sales_heatmap(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    from services.money_board_context import MoneyContext, heatmap_chart

    return heatmap_chart(MoneyContext(db, current_user))


@router.get("/three-month")
def three_month(db: Session = Depends(get_db), current_user=Depends(auth.get_current_user)):
    from services.money_board_context import MoneyContext, three_month_chart

    return three_month_chart(MoneyContext(db, current_user))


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
    from services.money_board_context import MoneyContext, suppliers_chart

    return suppliers_chart(db, MoneyContext(db, current_user))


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
    from services.money_board_context import money_board_payload

    return money_board_payload(db, current_user)