"""Operating costs for owner P&L — recurring accrual + dated expenses."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from services.running_cost_accrual import recurring_costs_cents_for_period


def operating_costs_cents_for_period(
    db: Session,
    restaurant_id: int,
    start: datetime,
    end: datetime,
) -> int:
    """Sum approved recurring bills accrued in the calendar month(s) touched by [start, end),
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

    bills = (
        db.query(models.RunningCost)
        .filter(
            models.RunningCost.restaurant_id == restaurant_id,
            models.RunningCost.status == "approved",
            models.RunningCost.amount_cents > 0,
        )
        .all()
    )
    recurring_cents = recurring_costs_cents_for_period(bills, period_start, period_end)

    return expense_cents + recurring_cents