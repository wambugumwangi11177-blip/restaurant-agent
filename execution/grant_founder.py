"""
Grant the LEVIII founder console flag to a user by email.

Usage:
  python execution/grant_founder.py user@example.com
  python execution/grant_founder.py --revoke user@example.com

Reads DATABASE_URL from backend/.env — no credentials are printed or hardcoded.
"""
from __future__ import annotations

import argparse
import os
import sys

_backend = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend")
sys.path.insert(0, _backend)

from dotenv import load_dotenv

load_dotenv(os.path.join(_backend, ".env"))

import models
from database import SessionLocal


def main() -> int:
    parser = argparse.ArgumentParser(description="Grant or revoke founder console access.")
    parser.add_argument("email", help="User email (login)")
    parser.add_argument("--revoke", action="store_true", help="Remove founder access")
    args = parser.parse_args()
    email = args.email.strip().lower()
    if not email or "@" not in email:
        print("[ERROR] Provide a valid email.", file=sys.stderr)
        return 1
    db = SessionLocal()
    try:
        user = db.query(models.User).filter(models.User.email == email).first()
        if user is None:
            print(f"[ERROR] No user with email {email}.", file=sys.stderr)
            return 1
        user.is_founder = not args.revoke
        if user.is_founder:
            user.token_version = (user.token_version or 0) + 1
        db.commit()
        state = "revoked" if args.revoke else "granted"
        print(f"[OK] Founder access {state} for user id={user.id} email={user.email}")
        if user.is_founder:
            print("     Sign in at /founder after next login.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())