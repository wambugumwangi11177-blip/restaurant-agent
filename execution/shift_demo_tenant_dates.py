"""
Shift demo tenant transactional dates so the latest sale is yesterday (Nairobi).

Usage (demo / staging only):
  DEMO_DATE_SHIFT_ALLOW=1 python execution/shift_demo_tenant_dates.py --restaurant-id 42

Refuses to run on production-looking DATABASE_URL unless DEMO_DATE_SHIFT_ALLOW=1.
"""
from __future__ import annotations

import argparse
import os
import sys

_backend = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend")
sys.path.insert(0, _backend)

from dotenv import load_dotenv

load_dotenv(os.path.join(_backend, ".env"))

from database import SessionLocal
from services.demo_date_shift import shift_restaurant_dates_to_yesterday


def main() -> int:
    parser = argparse.ArgumentParser(description="Shift demo tenant dates to end yesterday.")
    parser.add_argument("--restaurant-id", type=int, required=True)
    args = parser.parse_args()
    db = SessionLocal()
    try:
        out = shift_restaurant_dates_to_yesterday(db, args.restaurant_id)
        print(out)
        return 0
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())