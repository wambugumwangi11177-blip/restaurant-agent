"""One owner, restaurant, and sales window for the Money board.

The board used to call thirteen handlers, and each one resolved the restaurant
and re-read the order window. On a remote Postgres that is most of the
statement count. Load those once and hand the same context to every chart.
"""
from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import extract, func
from sqlalchemy.orm import Session

import models
from ai.revenue_forecaster import _classify_period, _compute_trends, _forecast_next_7
from routers.deps import get_or_create_restaurant
from routers.eleven_owner import _require_owner
from services.dish_cost import dish_cost_map
from services.owner_prefs import read_prefs
from services.owner_sales_data import restaurant_has_paid_sales, sales_empty_hint
from services.running_cost_accrual import recurring_costs_cents_for_period
from services.owner_today import today_sales_snapshot
from services.owner_sales_data import paid_sales_revenue_cents
from time_utils import utcnow

_WINDOW_DAYS = 100


def _as_date(value):
    if value is None:
        return None
    if hasattr(value, "year") and not hasattr(value, "hour"):
        return value
    return datetime.fromisoformat(str(value)[:10]).date()


class MoneyContext:
    def __init__(self, db: Session, user: models.User):
        _require_owner(user)
        self.db = db
        self.user = user
        self.restaurant = get_or_create_restaurant(db, user)
        from services.owner_sales_window import latest_paid_sale
        self.anchor = latest_paid_sale(db, self.restaurant.id)
        self.prefs = read_prefs(self.restaurant)
        self.since = self.anchor - timedelta(days=_WINDOW_DAYS)
        self.rows = self._load_rows()
        self.has_sales = bool(self.rows) or restaurant_has_paid_sales(db, self.restaurant.id)
        self._cost_map = None
        self._pnl = None
        self._food_days = None
        self._expenses = None
        self._running = None

    def _load_rows(self):
        day_col = func.date(models.Order.created_at)
        hour_col = extract("hour", models.Order.created_at)
        return (
            self.db.query(
                day_col,
                hour_col,
                models.Order.payment_method,
                models.Order.order_type,
                func.coalesce(func.sum(models.Order.total), 0),
                func.count(models.Order.id),
            )
            .filter(
                models.Order.restaurant_id == self.restaurant.id,
                models.Order.is_paid.is_(True),
                models.Order.status != models.OrderStatus.CANCELLED,
                models.Order.created_at >= self.since,
                models.Order.created_at <= self.anchor,
            )
            .group_by(day_col, hour_col, models.Order.payment_method, models.Order.order_type)
            .all()
        )

    def cost_map(self):
        if self._cost_map is None:
            self._cost_map = dish_cost_map(self.db, self.restaurant.id)
        return self._cost_map

    def hint(self):
        return sales_empty_hint(self.has_sales)

    def _in_days(self, days: int):
        start = (self.anchor - timedelta(days=days-1)).date()
        end = self.anchor.date()
        for day, hour, method, order_type, cents, tickets in self.rows:
            current = _as_date(day)
            if current is None or current < start or current > end:
                continue
            yield current, hour, method, order_type, int(cents or 0), int(tickets or 0)

    def daily(self, days: int) -> dict:
        totals: dict = defaultdict(lambda: {"cents": 0, "tickets": 0})
        for day, _hour, _method, _order_type, cents, tickets in self._in_days(days):
            totals[day]["cents"] += cents
            totals[day]["tickets"] += tickets
        return totals

    def expense_rows(self):
        if self._expenses is None:
            self._expenses = (
                self.db.query(
                    models.RestaurantExpense.business_date,
                    func.coalesce(func.sum(models.RestaurantExpense.amount_cents), 0),
                )
                .filter(models.RestaurantExpense.restaurant_id == self.restaurant.id)
                .group_by(models.RestaurantExpense.business_date)
                .all()
            )
        return self._expenses

    def running_costs(self):
        if self._running is None:
            self._running = (
                self.db.query(models.RunningCost)
                .filter(models.RunningCost.restaurant_id == self.restaurant.id)
                .order_by(models.RunningCost.id.desc())
                .limit(40)
                .all()
            )
        return self._running

    def food_by_day(self):
        if self._food_days is None:
            start = self.anchor - timedelta(days=56)
            rows = (
                self.db.query(
                    models.OrderItem.menu_item_id,
                    func.date(models.Order.created_at),
                    func.coalesce(func.sum(models.OrderItem.quantity), 0),
                )
                .join(models.Order)
                .filter(
                    models.Order.restaurant_id == self.restaurant.id,
                    models.Order.is_paid.is_(True),
                    models.Order.status != models.OrderStatus.CANCELLED,
                    models.Order.created_at >= start,
                    models.Order.created_at <= self.anchor,
                )
                .group_by(models.OrderItem.menu_item_id, func.date(models.Order.created_at))
                .all()
            )
            by_day: dict = defaultdict(dict)
            for menu_id, day, qty in rows:
                if menu_id is None or day is None:
                    continue
                by_day[_as_date(day)][int(menu_id)] = int(qty or 0)
            self._food_days = by_day
        return self._food_days

    def food_cents_between(self, start: datetime, end: datetime) -> int:
        costs = self.cost_map()
        total = 0
        start_day = start.date()
        end_day = end.date()
        for day, qty_map in self.food_by_day().items():
            if day < start_day or day >= end_day:
                continue
            for menu_id, qty in qty_map.items():
                total += int(costs.get(menu_id, 0) * qty)
        return total

    def pnl(self):
        if self._pnl is not None:
            return self._pnl
        since = (self.anchor - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)
        revenue = sum(bucket["cents"] for bucket in self.daily(30).values())
        food = self.food_cents_between(since, self.anchor + timedelta(days=1))
        expense_cents = 0
        for business_date, cents in self.expense_rows():
            if business_date is None:
                continue
            if since.date() <= business_date <= self.anchor.date():
                expense_cents += int(cents or 0)
        approved = [row for row in self.running_costs() if row.status == "approved" and int(row.amount_cents or 0) > 0]
        recurring = recurring_costs_cents_for_period(approved, since.date(), self.anchor.date())
        labor = int(
            self.db.query(func.coalesce(func.sum(models.LaborShift.labor_cost), 0))
            .filter(
                models.LaborShift.restaurant_id == self.restaurant.id,
                models.LaborShift.shift_date >= since.date(),
                models.LaborShift.shift_date <= self.anchor.date(),
            )
            .scalar()
            or 0
        )
        bills = expense_cents + int(recurring)
        gross = revenue - food
        self._pnl = {
            "has_sales": revenue > 0 or self.has_sales,
            "revenue_cents": revenue,
            "food_cost_cents": food,
            "bills_cents": bills,
            "labor_cents": labor,
            "gross_margin_cents": gross,
            "net_cents": gross - bills - labor,
        }
        return self._pnl


def today_chart(ctx: MoneyContext) -> dict:
    payload = today_sales_snapshot(ctx.db, ctx.restaurant.id)
    since_7d = utcnow() - timedelta(days=7)
    week_cents = paid_sales_revenue_cents(ctx.db, ctx.restaurant.id, since=since_7d)
    payload["has_sales_history"] = ctx.has_sales
    payload["week_sales_kes"] = week_cents / 100.0
    target_cents = int(getattr(ctx.restaurant, "monthly_sales_target_cents", 0) or 0)
    daily_target = target_cents // 30 if target_cents else None
    revenue_cents = int(payload["sales_kes"] * 100)
    if daily_target and revenue_cents >= daily_target:
        break_even = "passed"
    elif daily_target and revenue_cents > 0:
        break_even = "before_close"
    else:
        break_even = None
    payload["daily_target_status"] = break_even
    payload["break_even"] = None
    payload["empty"] = sales_empty_hint(ctx.has_sales)
    return payload


def series_chart(ctx: MoneyContext, days: int = 30) -> dict:
    days = max(7, min(days, 90))
    by_day = ctx.daily(days)
    points = [
        {"day": day.isoformat(), "revenue_kes": bucket["cents"] / 100.0}
        for day, bucket in sorted(by_day.items())
    ]
    anchor_day = ctx.anchor.date().isoformat()
    week_start = (ctx.anchor - timedelta(days=6)).date().isoformat()
    last_week_start = (ctx.anchor - timedelta(days=13)).date().isoformat()
    this_week = sum(bucket["cents"] for day, bucket in by_day.items() if week_start <= day.isoformat() <= anchor_day)
    last_week = sum(
        bucket["cents"] for day, bucket in by_day.items() if last_week_start <= day.isoformat() < week_start
    )
    return {
        "days": days,
        "through": anchor_day,
        "week_start": week_start,
        "prior_week_start": last_week_start,
        "points": points,
        "has_sales": bool(points) or ctx.has_sales,
        "this_week_kes": this_week / 100.0,
        "last_week_kes": last_week / 100.0,
        "empty": ctx.hint(),
    }


def forecast_chart(ctx: MoneyContext) -> dict:
    by_day = ctx.daily(30)
    daily_revenue = [
        {"date": day.isoformat(), "revenue": bucket["cents"], "orders": bucket["tickets"]}
        for day, bucket in sorted(by_day.items())
    ]
    hourly = defaultdict(lambda: {"revenue": 0, "orders": 0})
    weekly = defaultdict(lambda: {"revenue": 0, "orders": 0, "days": set()})
    names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    for day, hour, _method, _kind, cents, tickets in ctx._in_days(30):
        if hour is None:
            continue
        hourly[int(hour)]["revenue"] += cents
        hourly[int(hour)]["orders"] += tickets
        label = names[day.weekday()]
        weekly[label]["revenue"] += cents
        weekly[label]["orders"] += tickets
        weekly[label]["days"].add(day)
    active_days = max(len(daily_revenue), 1)
    hourly_pattern = []
    for hour in range(24):
        data = hourly[hour]
        hourly_pattern.append({
            "hour": hour,
            "label": f"{hour:02d}:00",
            "avg_revenue": int(data["revenue"] / active_days),
            "avg_orders": round(data["orders"] / active_days, 1),
            "total_revenue": data["revenue"],
            "total_orders": data["orders"],
        })
    peak_threshold = sum(row["avg_revenue"] for row in hourly_pattern) / 24 * 1.5
    for row in hourly_pattern:
        row["is_peak"] = row["avg_revenue"] >= peak_threshold
        row["period"] = _classify_period(row["hour"])
    weekly_pattern = []
    for name in names:
        data = weekly[name]
        sampled = max(len(data["days"]), 1)
        weekly_pattern.append({
            "day": name,
            "avg_revenue": int(data["revenue"] / sampled) if data["days"] else 0,
            "avg_orders": round(data["orders"] / sampled, 1) if data["days"] else 0,
            "total_revenue": data["revenue"],
            "total_orders": data["orders"],
            "days_sampled": len(data["days"]),
        })
    sorted_daily = [(row["date"], {"revenue": row["revenue"], "orders": row["orders"]}) for row in daily_revenue]
    class _Tickets:
        def __init__(self, count: int):
            self._count = count

        def __len__(self) -> int:
            return self._count

    trends = _compute_trends(
        sorted_daily,
        _Tickets(sum(row["orders"] for row in daily_revenue)),
        hourly_pattern,
        weekly_pattern,
        {"avg_check": 0, "median_check": 0},
        daily_revenue,
    )
    days = _forecast_next_7(weekly_pattern, daily_revenue, trends) if daily_revenue else []
    points = [
        {
            "day": row.get("date"),
            "low_kes": (row.get("low") or row.get("confidence_low") or 0) / 100.0,
            "high_kes": (row.get("high") or row.get("confidence_high") or 0) / 100.0,
            "mid_kes": (row.get("predicted_revenue") or row.get("revenue") or 0) / 100.0,
        }
        for row in days
    ]
    return {
        "has_sales": bool(points) or ctx.has_sales,
        "points": points,
        "plates_by_dish": [],
        "empty": ctx.hint(),
    }


def waterfall_chart(ctx: MoneyContext) -> dict:
    pnl = ctx.pnl()
    if not pnl.get("has_sales"):
        return {"has_sales": False, "steps": [], "empty": ctx.hint()}
    pay_label = "Pay" if pnl["labor_cents"] > 0 else "Pay (add in Settings)"
    return {
        "has_sales": True,
        "steps": [
            {"label": "Sales", "kes": pnl["revenue_cents"] / 100.0},
            {"label": "Food cost", "kes": -(pnl["food_cost_cents"] / 100.0)},
            {"label": "Gross profit", "kes": pnl["gross_margin_cents"] / 100.0},
            {"label": "Bills", "kes": -(pnl["bills_cents"] / 100.0)},
            {"label": pay_label, "kes": -(pnl["labor_cents"] / 100.0)},
            {"label": "Net", "kes": pnl["net_cents"] / 100.0},
        ],
        "empty": None,
    }


def where_chart(ctx: MoneyContext) -> dict:
    pnl = ctx.pnl()
    if not pnl.get("has_sales"):
        return {"has_sales": False, "slices": [], "empty": ctx.hint()}
    return {
        "has_sales": True,
        "slices": [
            {"name": "Food", "kes": pnl["food_cost_cents"] / 100},
            {"name": "Bills", "kes": pnl["bills_cents"] / 100},
            {"name": "Pay", "kes": pnl["labor_cents"] / 100},
            {"name": "Left over", "kes": max(0, pnl["net_cents"]) / 100},
        ],
        "revenue_kes": pnl["revenue_cents"] / 100,
        "empty": None,
    }


def food_chart(ctx: MoneyContext) -> dict:
    target = float(ctx.prefs.get("food_cost_target_pct") or 32)
    points = []
    daily = ctx.daily(56)
    for week in range(8):
        until = ctx.anchor - timedelta(days=week * 7)
        since = until - timedelta(days=7)
        revenue = sum(bucket["cents"] for day, bucket in daily.items() if since.date() <= day < until.date())
        food = ctx.food_cents_between(since, until)
        pct = round(100 * food / revenue, 1) if revenue else None
        points.append({"week": f"-{week + 1}w", "pct": pct, "over_target": pct is not None and pct > target})
    has = any(point["pct"] is not None for point in points)
    return {
        "has_sales": has,
        "points": list(reversed(points)),
        "target_pct": target,
        "empty": "Starts when recipes and sales exist.",
    }


def payments_chart(ctx: MoneyContext) -> dict:
    cash = mpesa = card = 0
    for _day, _hour, method, _kind, cents, _tickets in ctx._in_days(30):
        value = getattr(method, "value", method)
        if value == models.PaymentMethod.CASH.value:
            cash += cents
        elif value == models.PaymentMethod.MPESA.value:
            mpesa += cents
        elif value == models.PaymentMethod.CARD.value:
            card += cents
    total = cash + mpesa + card
    return {
        "has_sales": total > 0,
        "slices": [
            {"name": "Cash", "kes": cash / 100},
            {"name": "M-Pesa", "kes": mpesa / 100},
            {"name": "Card", "kes": card / 100},
        ],
        "drawer_expected_kes": cash / 100,
        "empty": ctx.hint(),
    }


def goals_chart(ctx: MoneyContext) -> dict:
    month_start = ctx.anchor.replace(day=1, hour=0, minute=0, second=0, microsecond=0).date()
    sales = sum(bucket["cents"] for day, bucket in ctx.daily(40).items() if day >= month_start)
    target_kes = float(ctx.prefs.get("monthly_sales_target_kes") or 0)
    return {
        "has_sales": sales > 0,
        "sales_kes": sales / 100,
        "target_kes": target_kes,
        "progress_pct": round(100 * (sales / 100) / target_kes, 1) if target_kes and sales else None,
        "food_cost_target_pct": ctx.prefs.get("food_cost_target_pct"),
        "empty": "Set targets in Settings.",
    }


def heatmap_chart(ctx: MoneyContext) -> dict:
    grid: dict[tuple[int, int], int] = defaultdict(int)
    for day, hour, _method, _kind, cents, _tickets in ctx._in_days(30):
        if hour is None:
            continue
        grid[(day.weekday(), int(hour))] += cents
    cells = [{"dow": dow, "hour": hour, "kes": cents / 100} for (dow, hour), cents in grid.items()]
    return {"has_sales": bool(cells) or ctx.has_sales, "cells": cells, "empty": ctx.hint()}


def three_month_chart(ctx: MoneyContext) -> dict:
    # Buckets from the anchor already loaded — do not query it again.
    anchor = ctx.anchor
    y, m = anchor.year, anchor.month
    raw = []
    for _ in range(3):
        start = anchor.replace(year=y, month=m, day=1, hour=0, minute=0, second=0, microsecond=0)
        end = start.replace(year=y + 1, month=1) if m == 12 else start.replace(month=m + 1)
        raw.append((start, end, f"{y:04d}-{m:02d}"))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    raw.reverse()
    daily = ctx.daily(100)
    bars = []
    for start, end, label in raw:
        total = sum(bucket["cents"] for day, bucket in daily.items() if start.date() <= day < end.date())
        bars.append({"month": label, "kes": total / 100})
    if bars and bars[-1]["month"] == anchor.strftime("%Y-%m") and anchor.day < monthrange(anchor.year, anchor.month)[1]:
        bars[-1]["partial"] = True
        bars[-1]["month"] = f"{bars[-1]['month']} (partial)"
    average = sum(bar["kes"] for bar in bars) / len(bars) if bars else 0
    has = any(bar["kes"] for bar in bars) or ctx.has_sales
    return {"has_sales": has, "bars": bars, "average_kes": average, "empty": ctx.hint()}


def bills_chart(ctx: MoneyContext) -> dict:
    rows = ctx.running_costs()
    paid = due = unknown = 0
    for row in rows:
        if row.status == "unknown" or row.amount_cents == 0:
            unknown += 1
        elif row.payment_state == "paid":
            paid += 1
        else:
            due += 1
    sales_by_day = {day.isoformat(): bucket["cents"] for day, bucket in ctx.daily(30).items()}
    bill_by_day: dict[str, int] = defaultdict(int)
    bill_labels: dict[str, str] = {}
    largest_on_day: dict[str, int] = {}
    for row in rows:
        if row.status != "approved" or not int(row.amount_cents or 0):
            continue
        when = row.next_due_on or (row.approved_at.date() if row.approved_at else None)
        if when is None:
            continue
        key = when.isoformat()
        amount = int(row.amount_cents or 0)
        bill_by_day[key] += amount
        if amount >= largest_on_day.get(key, 0):
            largest_on_day[key] = amount
            bill_labels[key] = (row.label or row.kind or "Bill").replace("[DEMO] ", "")
    for business_date, cents in ctx.expense_rows():
        if not business_date:
            continue
        amount = int(cents or 0)
        key = business_date.isoformat()
        bill_by_day[key] += amount
        if amount >= largest_on_day.get(key, 0):
            largest_on_day[key] = amount
            bill_labels[key] = bill_labels.get(key) or "Imported bills"
    # expense_count on the old chart is a row count, not a day count.
    expense_count = int(
        ctx.db.query(func.count(models.RestaurantExpense.id))
        .filter(models.RestaurantExpense.restaurant_id == ctx.restaurant.id)
        .scalar()
        or 0
    )
    days = sorted(set(sales_by_day) | set(bill_by_day))[-30:]
    series = []
    running = 0
    lowest_kes = lowest_day = lowest_bill = None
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
            else:
                lowest_bill = None
    invoices = (ctx.db.query(models.DeliveryReceipt).filter(
        models.DeliveryReceipt.restaurant_id == ctx.restaurant.id,
        models.DeliveryReceipt.invoice_reference.isnot(None)).order_by(models.DeliveryReceipt.invoice_due_on).all())
    balances = [r.invoice_open_cents for r in invoices if r.invoice_open_cents is not None]
    has = bool(rows) or expense_count > 0 or bool(invoices)
    return {
        "has_sales": has,
        "expense_count": expense_count,
        "invoice_summary": {"count": len(invoices), "open_count": sum(v > 0 for v in balances),
                            "zero_balance_count": sum(v == 0 for v in balances),
                            "unknown_count": len(invoices)-len(balances), "known_open_kes": sum(balances)/100},
        "open_invoices": [{"reference": r.invoice_reference, "due": r.invoice_due_on,
                           "kes": r.invoice_open_cents/100} for r in invoices if (r.invoice_open_cents or 0) > 0],
        "paid": paid,
        "due": due,
        "unknown": unknown,
        "cash_after_bills": series,
        "lowest_after_bills_kes": lowest_kes,
        "lowest_day": lowest_day,
        "lowest_bill_label": lowest_bill,
        "empty": "Starts when bills are added in Settings." if not has else None,
    }


def suppliers_chart(db: Session, ctx: MoneyContext) -> dict:
    items = (
        db.query(models.InventoryItem)
        .filter(models.InventoryItem.restaurant_id == ctx.restaurant.id)
        .order_by(models.InventoryItem.id)
        .limit(12)
        .all()
    )
    supplier_ids = {item.default_supplier_id for item in items if item.default_supplier_id}
    names = {}
    if supplier_ids:
        for sid, name in db.query(models.Supplier.id, models.Supplier.name).filter(models.Supplier.id.in_(supplier_ids)):
            names[sid] = name
    item_ids = [item.id for item in items if item.cost_per_unit]
    by_item: dict[int, list] = defaultdict(list)
    if item_ids:
        for purchase in (
            db.query(models.PurchaseOrder)
            .filter(
                models.PurchaseOrder.restaurant_id == ctx.restaurant.id,
                models.PurchaseOrder.inventory_item_id.in_(item_ids),
                models.PurchaseOrder.cost_per_unit.isnot(None),
            )
            .order_by(models.PurchaseOrder.id.desc())
            .limit(72)
            .all()
        ):
            if len(by_item[purchase.inventory_item_id]) < 6:
                by_item[purchase.inventory_item_id].append(purchase)
    lines = []
    for item in items:
        if not item.cost_per_unit:
            continue
        purchases = by_item.get(item.id, [])
        trend = [
            {
                "at": (purchase.ordered_at or purchase.created_at).date().isoformat()
                if (purchase.ordered_at or getattr(purchase, "created_at", None))
                else "",
                "kes_per_unit": (purchase.cost_per_unit or 0) / 100,
            }
            for purchase in reversed(purchases)
        ]
        if not trend:
            trend = [{"at": "latest", "kes_per_unit": item.cost_per_unit or 0}]
        lines.append({
            "name": item.item_name,
            "supplier": names.get(item.default_supplier_id or 0, ""),
            "kes_per_unit": float(item.cost_per_unit or 0),
            "trend": trend,
        })
    return {"has_sales": bool(lines), "lines": lines, "empty": "Starts when invoice prices are confirmed."}


def dishes_chart(ctx: MoneyContext) -> dict:
    from ai.menu_engineer import get_menu_engineering

    eng = get_menu_engineering(ctx.db, ctx.restaurant.id, recipe_costs=ctx.cost_map(), now=ctx.anchor)
    matrix = eng.get("matrix") or []
    sold = [row for row in matrix if int(row.get("qty_sold") or 0) > 0 and "(demo)" not in (row.get("name") or "").lower()]
    if not sold:
        return {"has_sales": False, "empty": ctx.hint()}
    quad = [
        {
            "name": row.get("name"),
            "x": float(row.get("popularity_pct") or 0),
            "y": float(row.get("margin_pct") or 0),
            "class": row.get("classification"),
        }
        for row in sold[:24]
    ]
    plate_profit = sorted(sold, key=lambda row: int(row.get("margin") or 0), reverse=True)[:8]
    bestsellers = sorted(sold, key=lambda row: int(row.get("qty_sold") or 0), reverse=True)[:8]
    channels: dict[str, int] = defaultdict(int)
    for _day, _hour, _method, order_type, cents, _tickets in ctx._in_days(30):
        label = order_type.value if hasattr(order_type, "value") else str(order_type or "unknown")
        channels[label] += cents
    group_labels = {
        "Star": "Sells well and pays well",
        "Plowhorse": "Sells well, thin profit",
        "Puzzle": "Pays well, sells slowly",
        "Dog": "Slow and thin",
    }
    menu_groups = []
    for key, label in group_labels.items():
        names = [row["name"] for row in sold if row.get("classification") == key]
        if names:
            menu_groups.append({"id": key, "key": key, "label": label, "count": len(names), "dishes": names[:12]})
    suggestions = [
        {"title": f"{rec.get('action')}: {rec.get('item')}", "detail": rec.get("reason") or rec.get("impact") or ""}
        for rec in (eng.get("recommendations") or [])[:5]
    ]
    pareto = (eng.get("pareto") or {}).get("items") or []
    return {
        "has_sales": True,
        "dish_count": len(sold),
        "through": ctx.anchor.date().isoformat(),
        "stars_count": sum(1 for row in sold if row.get("classification") == "Star"),
        "workhorses_count": sum(1 for row in sold if row.get("classification") == "Plowhorse"),
        "menu_groups": menu_groups,
        "quadrant": quad,
        "plate_profit": [{"name": row["name"], "kes": int(row.get("margin") or 0) / 100, "period_kes": int(row.get("contribution") or 0) / 100} for row in plate_profit],
        "bestsellers": [{"name": row["name"], "plates": int(row.get("qty_sold") or 0)} for row in bestsellers],
        "pareto": pareto,
        "suggestions": suggestions,
        "delivery_vs_dine": [{"channel": name, "kes": cents / 100} for name, cents in channels.items()],
        "freshness": "Live · from your sales",
        "empty": None,
    }


def money_board_payload(db: Session, user: models.User) -> dict:
    ctx = MoneyContext(db, user)
    return {
        "today": today_chart(ctx),
        "series": series_chart(ctx, 30),
        "forecast": forecast_chart(ctx),
        "waterfall": waterfall_chart(ctx),
        "where": where_chart(ctx),
        "food": food_chart(ctx),
        "payments": payments_chart(ctx),
        "goals": goals_chart(ctx),
        "heatmap": heatmap_chart(ctx),
        "three_month": three_month_chart(ctx),
        "bills": bills_chart(ctx),
        "suppliers": suppliers_chart(db, ctx),
        "dishes": dishes_chart(ctx),
    }
