"""Operating costs for owner P&L — one row per month for recurring bills."""
from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime, timedelta

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

import models


def _month_bounds(y: int, m: int) -> tuple[date, date]:
    start = date(y, m, 1)
    last = monthrange(y, m)[1]
    end = date(y, m, last)
    return start, end


def operating_costs_cents_for_period(
    db: Session,
    restaurant_id: int,
    start: datetime,
    end: datetime,
) -> int:
    """Sum approved recurring bills due in the calendar month(s) touched by [start, end),
    plus dated restaurant_expenses whose business_date falls in that window."""
    period_start = start.date()
    period_end = end.date() - timedelta(days=1) if end.time() == datetime.min.time() else end.date()
    if period_end < period_start:
        period_end = period_start

    expense_cents = int(
        db.query(func.coalesce(func.sum(models.RestaurantExpense.amount_cents), 0))
        .filter(
            models.RestaurantExpense.restaurant_id == restaurant_id,
            models.RestaurantExpense.business_date >= period_start,
            models.RestaurantExpense.business_date <= period_end,
        )
        .scalar()
        or 0
    )

    months: set[tuple[int, int]] = set()
    cursor = period_start.replace(day=1)
    while cursor <= period_end:
        months.add((cursor.year, cursor.month))
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)

    recurring_cents = 0
    for y, m in months:
        m_start, m_end = _month_bounds(y, m)
        month_start_dt = datetime.combine(m_start, datetime.min.time())
        month_end_dt = datetime.combine(m_end + timedelta(days=1), datetime.min.time())
        chunk = int(
            db.query(func.coalesce(func.sum(models.RunningCost.amount_cents), 0))
            .filter(
                models.RunningCost.restaurant_id == restaurant_id,
                models.RunningCost.status == "approved",
                models.RunningCost.amount_cents > 0,
                or_(
                    models.RunningCost.next_due_on.between(m_start, m_end),
                    and_(
                        models.RunningCost.next_due_on.is_(None),
                        models.RunningCost.approved_at.isnot(None),
                        models.RunningCost.approved_at >= month_start_dt,
                        models.RunningCost.approved_at < month_end_dt,
                    ),
                ),
            )
            .scalar()
            or 0
        )
        recurring_cents += chunk

    return expense_cents + recurring_cents