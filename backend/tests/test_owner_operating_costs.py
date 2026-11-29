"""Recurring bills accrue from first_due_on — next_due_on is payment scheduling only."""
from __future__ import annotations

import time
from datetime import date, datetime
from datetime import timedelta

from sqlalchemy import event

import models
from services.owner_operating_costs import operating_costs_cents_for_period
from tests.factories import seed_owner


def _period(y: int, m: int) -> tuple[datetime, datetime]:
    start = datetime(y, m, 1)
    if m == 12:
        end = datetime(y + 1, 1, 1)
    else:
        end = datetime(y, m + 1, 1)
    return start, end


def test_monthly_rent_counts_each_month_after_start_not_before(db_session):
    owner, restaurant, _ = seed_owner(db_session, email="accrual-a@leviii.test")
    db_session.add(
        models.RunningCost(
            restaurant_id=restaurant.id,
            user_id=owner.id,
            kind="rent",
            label="Rent",
            amount_cents=5_000_000,
            cadence="monthly",
            status="approved",
            first_due_on=date(2024, 10, 1),
            next_due_on=date(2024, 12, 1),
        )
    )
    db_session.commit()
    sep_start, sep_end = _period(2024, 9)
    oct_start, oct_end = _period(2024, 10)
    nov_start, nov_end = _period(2024, 11)
    dec_start, dec_end = _period(2024, 12)
    assert operating_costs_cents_for_period(db_session, restaurant.id, sep_start, sep_end) == 0
    assert operating_costs_cents_for_period(db_session, restaurant.id, oct_start, oct_end) == 5_000_000
    assert operating_costs_cents_for_period(db_session, restaurant.id, nov_start, nov_end) == 5_000_000
    assert operating_costs_cents_for_period(db_session, restaurant.id, dec_start, dec_end) == 5_000_000


def test_paid_bill_advanced_next_due_still_counts_past_months(db_session):
    owner, restaurant, _ = seed_owner(db_session, email="accrual-b@leviii.test")
    db_session.add(
        models.RunningCost(
            restaurant_id=restaurant.id,
            user_id=owner.id,
            kind="rent",
            label="Rent",
            amount_cents=100_000,
            cadence="monthly",
            status="approved",
            first_due_on=date(2024, 10, 1),
            next_due_on=date(2025, 3, 1),
            payment_state="paid",
        )
    )
    db_session.commit()
    oct_start, oct_end = _period(2024, 10)
    jan_start, jan_end = _period(2025, 1)
    assert operating_costs_cents_for_period(db_session, restaurant.id, oct_start, oct_end) == 100_000
    assert operating_costs_cents_for_period(db_session, restaurant.id, jan_start, jan_end) == 100_000


def test_dated_expenses_plus_bills_no_double_count_before_start(db_session):
    owner, restaurant, _ = seed_owner(db_session, email="accrual-c@leviii.test")
    db_session.add(
        models.RunningCost(
            restaurant_id=restaurant.id,
            user_id=owner.id,
            kind="utility",
            label="Power",
            amount_cents=20_000,
            cadence="monthly",
            status="approved",
            first_due_on=date(2024, 12, 1),
            next_due_on=date(2024, 12, 1),
        )
    )
    db_session.add(
        models.RestaurantExpense(
            restaurant_id=restaurant.id,
            user_id=owner.id,
            business_date=date(2024, 11, 15),
            label="Imported power",
            amount_cents=18_000,
            created_at=datetime(2024, 11, 15, 12, 0),
        )
    )
    db_session.commit()
    nov_start, nov_end = _period(2024, 11)
    dec_start, dec_end = _period(2024, 12)
    assert operating_costs_cents_for_period(db_session, restaurant.id, nov_start, nov_end) == 18_000
    assert operating_costs_cents_for_period(db_session, restaurant.id, dec_start, dec_end) == 20_000


def test_three_month_window_uses_two_queries(db_session):
    owner, restaurant, _ = seed_owner(db_session, email="accrual-d@leviii.test")
    for i in range(15):
        db_session.add(
            models.RunningCost(
                restaurant_id=restaurant.id,
                user_id=owner.id,
                kind="bill",
                label=f"Bill {i}",
                amount_cents=10_000,
                cadence="monthly",
                status="approved",
                first_due_on=date(2024, 10, 1),
                next_due_on=date(2024, 12, 1),
            )
        )
    db_session.commit()
    window_start = datetime(2024, 10, 1)
    window_end = datetime(2025, 1, 1)
    statements: list[str] = []

    def before_cursor_execute(conn, cursor, statement, params, context, executemany):
        statements.append(statement)

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", before_cursor_execute)
    try:
        t0 = time.perf_counter()
        total = operating_costs_cents_for_period(db_session, restaurant.id, window_start, window_end)
        elapsed = time.perf_counter() - t0
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor_execute)
    assert total == 15 * 10_000 * 3
    bill_queries = [s for s in statements if "running_costs" in s.lower()]
    expense_queries = [s for s in statements if "restaurant_expenses" in s.lower()]
    assert len(bill_queries) == 1
    assert len(expense_queries) == 1
    assert elapsed < 0.5