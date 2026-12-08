"""Attach an original pack to an existing restaurant after matching every imported ticket.

Dry-run by default. This operating tool only writes historical report sources. It never
imports orders, expenses or stock. Use a DB role approved for the target environment.
"""
import argparse
from collections import defaultdict
from datetime import date, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from database import SessionLocal
import models
from services.history_report import SOURCES, capture, cents
from services.platform_history_import import _parse_csv_table, _service_date, extract_history_csvs


def match_tickets(db, rid, tables):
    totals = {}
    by_day = defaultdict(int)
    for row in tables.get("day_totals", []):
        day = date.fromisoformat(row["service_date"])
        gross = cents(row["gross_till_kes"])
        if day in totals or gross is None:
            raise ValueError("Ambiguous or missing daily till total")
        totals[day] = gross
    expected = {}
    for row in tables.get("till_lines", []):
        key = row["ticket_id"].strip()
        day = date.fromisoformat(row["service_date"])
        amount = cents(row["gross_till_kes"])
        if not key or amount is None or day not in totals:
            raise ValueError("Incomplete ticket evidence")
        previous_day, subtotal = expected.get(key, (day, 0))
        if previous_day != day:
            raise ValueError("Ticket spans different service dates")
        expected[key] = (day, subtotal + amount)
        by_day[day] += amount
    if not expected or any(by_day[d] != value for d, value in totals.items()):
        raise ValueError("Ticket lines do not reconcile to original daily totals")
    applied = {r.natural_key for r in db.query(models.ImportAppliedKey.natural_key)
               .filter_by(restaurant_id=rid, sheet="sales")}
    if not {key.lower() for key in expected}.issubset(applied):
        raise ValueError("Missing original workbook ticket keys for the selected restaurant")
    found = set()
    shifts = set()
    local = ZoneInfo("Africa/Nairobi")
    for row in db.query(models.Order.notes, models.Order.total, models.Order.created_at,
                        models.Order.is_paid, models.Order.status).filter_by(restaurant_id=rid):
        key = (row.notes or "").split(" · ", 1)[0]
        if key not in expected:
            continue
        day, gross = expected[key]
        if key in found or row.total != gross or not row.created_at or not row.is_paid or row.status == models.OrderStatus.CANCELLED:
            raise ValueError("Ambiguous or changed ticket in selected restaurant")
        service = row.created_at.replace(tzinfo=timezone.utc).astimezone(local).date()
        shifts.add((service-day).days)
        found.add(key)
    if len(shifts) != 1 or found != expected.keys():
        raise ValueError("Cannot prove one service-date mapping for every original ticket")
    return len(found), timedelta(days=shifts.pop())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--tenant-id", type=int, required=True)
    parser.add_argument("--restaurant-id", type=int, required=True)
    parser.add_argument("--expect-name", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    raw = args.pack.read_bytes()
    if sha256(raw).hexdigest() != args.sha256.lower():
        parser.error("Original pack checksum differs")
    files = extract_history_csvs(raw)
    tables = {s: _parse_csv_table(files[s+".csv"]) for s in SOURCES if s+".csv" in files}
    with SessionLocal() as db:
        shop = db.query(models.Restaurant).filter_by(id=args.restaurant_id, tenant_id=args.tenant_id,
                                                    name=args.expect_name).one()
        tickets, delta = match_tickets(db, shop.id, tables)
        print(f"{shop.name}: matched {tickets} ticket IDs, amounts and service dates; original-to-effective offset {delta.days} days")
        if args.apply:
            capture(db, shop.id, tables, delta, _service_date)
            db.commit()
            print("Historical report evidence attached.")
        else:
            print("Dry run completed.")


if __name__ == "__main__":
    main()
