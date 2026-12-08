"""How approved running costs accrue into owner P&L windows."""
from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta

import models


def _month_sequence(period_start: date, period_end: date) -> list[tuple[int, int]]:
    if period_end < period_start:
        return []
    cursor = period_start.replace(day=1)
    end_anchor = period_end.replace(day=1)
    months: list[tuple[int, int]] = []
    while cursor <= end_anchor:
        months.append((cursor.year, cursor.month))
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)
    return months


def first_due_or_fallback(row: models.RunningCost) -> date | None:
    if row.first_due_on:
        return row.first_due_on
    if row.next_due_on:
        return row.next_due_on
    if row.approved_at:
        return row.approved_at.date()
    return None


def ensure_first_due_on(row: models.RunningCost, due: date) -> None:
    if row.first_due_on is None:
        row.first_due_on = due


def occurrences_in_calendar_month(
    *,
    cadence: str,
    first_due_on: date,
    year: int,
    month: int,
) -> int:
    if (year, month) < (first_due_on.year, first_due_on.month):
        return 0
    month_start = date(year, month, 1)
    month_end = date(year, month, monthrange(year, month)[1])
    kind = (cadence or "monthly").strip().lower()

    if kind == "monthly":
        return 1

    if kind == "weekly":
        cursor = first_due_on
        while cursor < month_start:
            cursor += timedelta(days=7)
        count = 0
        while cursor <= month_end:
            count += 1
            cursor += timedelta(days=7)
        return count

    if kind == "yearly":
        if month != first_due_on.month:
            return 0
        if year < first_due_on.year:
            return 0
        due_day = min(first_due_on.day, monthrange(year, month)[1])
        due = date(year, month, due_day)
        return 1 if due >= first_due_on else 0

    return 1


def recurring_costs_cents_for_period(
    bills: list[models.RunningCost],
    period_start: date,
    period_end: date,
) -> int:
    months = _month_sequence(period_start, period_end)
    if not months:
        return 0
    total = 0
    for row in bills:
        if row.status != "approved" or not int(row.amount_cents or 0):
            continue
        start = first_due_or_fallback(row)
        if start is None:
            continue
        amount = int(row.amount_cents)
        for y, m in months:
            occ = occurrences_in_calendar_month(
                cadence=row.cadence or "monthly",
                first_due_on=start,
                year=y,
                month=m,
            )
            # Allocate this month's scheduled amount across its service days.
            # Differences of cumulative cents conserve the full amount on roll-up.
            calendar_days = monthrange(y, m)[1]
            first = max(date(y, m, 1), start)
            last = date(y, m, calendar_days)
            left, right = max(period_start, first), min(period_end, last)
            if left <= right and occ:
                days = calendar_days
                before = left.day - 1
                through = right.day
                budget = amount * occ
                total += budget * through // days - budget * before // days
    return total