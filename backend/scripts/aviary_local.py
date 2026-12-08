"""Build or run one local Aviary account from owner-supplied files kept outside Git."""
import argparse
import json
import os
from pathlib import Path
import secrets
import sys

backend = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(backend))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("seed", "serve"))
    parser.add_argument("state", type=Path, help="Private directory outside the checkout")
    parser.add_argument("--workbook", type=Path)
    parser.add_argument("--history", type=Path)
    args = parser.parse_args()
    state = args.state.resolve()
    if state.is_relative_to(backend.parent) or (backend / ".env").exists():
        parser.error("Use state outside the checkout and a checkout without backend/.env.")
    os.umask(0o077)
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = state / "local-account.json"
    database = state / "aviary.sqlite"
    if args.action == "seed":
        if database.exists() or config.exists() or not args.workbook or not args.history:
            parser.error("Seed requires an unused state directory, --workbook and --history.")
        account = {"email": "owner@aviary.example.test", "password": "A7!" + secrets.token_urlsafe(32),
                   "key": secrets.token_hex(48)}
    else:
        if not config.is_file() or not database.is_file():
            parser.error("First seed this state directory.")
        account = json.loads(config.read_text())
    os.environ.update(DATABASE_URL="sqlite:///" + str(database), SECRET_KEY=account["key"],
                      CORS_ORIGINS="http://127.0.0.1:3381,http://localhost:3381")
    if args.action == "serve":
        import uvicorn
        uvicorn.run("main:app", host="127.0.0.1", port=8000)
        return

    from database import SessionLocal, init_db
    from eleven_import import apply_import, parse_xlsx
    from models import User
    from scripts.setup_eleven_fresh import ensure_eleven_fresh
    from services.platform_history_import import apply_history_pack, extract_history_csvs

    workbook = parse_xlsx(args.workbook.read_bytes())
    if workbook.errors():
        raise ValueError(f"Workbook validation errors: {len(workbook.errors())}")
    history = extract_history_csvs(args.history.read_bytes())
    init_db()
    with SessionLocal() as db:
        restaurant = ensure_eleven_fresh(db, owner_email=account["email"], owner_password=account["password"],
                                         tenant_name="Aviary", restaurant_name="Aviary")
        owner = db.query(User).filter_by(tenant_id=restaurant.tenant_id).one()
        main_rows = apply_import(db, restaurant.id, owner, workbook)
        history_rows = apply_history_pack(db, restaurant.id, owner, history)
        errors = {sheet: value["failed"][:3] for sheet, value in history_rows.items() if value["failed"]}
        if errors:
            raise ValueError(f"Unapplied history rows: {errors}")
        db.commit()
    config.write_text(json.dumps(account))
    (state / "import-summary.json").write_text(json.dumps({"workbook": main_rows, "history": history_rows}, indent=2))
    print("Aviary seeded. Import counts and local sign-in are in the private state directory.")


if __name__ == "__main__":
    main()

