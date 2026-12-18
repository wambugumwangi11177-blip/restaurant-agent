"""Anonymous Aviary analytics. Only a fixed, synthetic in-memory dataset is available."""

from contextlib import closing
from pathlib import Path
from collections import defaultdict, Counter
from types import SimpleNamespace as Obj
from datetime import datetime, timedelta
import sqlite3, io, csv, zipfile, base64, os, hashlib
from ai.inventory_predictor import _analyze_single_item
from ai.pricing.analysis import analyse_item, ItemVelocity
from ai.profit.intelligence import _build_contribution_margins
from ai.revenue_forecaster import _forecast_next_7
from models import StockMovementType
from .prepare import FIELDS
from .stock_plan import plan_ingredient

# Aggregate independently to avoid counting multi-line tickets and batches twice.
SUMMARY = """
with t as (select service_date,count(distinct ticket_id) tickets,sum(gross_till_kes) sales,
 sum(packaging_kes+tender_fee_kes) fees from till_lines group by service_date),
 b as (select service_date,sum(food_on_paid_kes) food,sum(food_on_free_kes) promo,
 sum(staff_food_kes) staff,sum(discard_food_kes) waste from production_batches group by service_date),
 e as (select service_date,sum(expense_kes) overhead from expenses group by service_date),
 s as (select service_date,sum(spoilage_kes) spoil,sum(closing_value_kes) stock from daily_store group by service_date)
select service_date day,tickets,sales,fees,food,promo,staff,waste,overhead,spoil,stock,
demo_inclusive_charge_reserve_kes+0 reserve,model_operating_result_kes+0 expected,
gross_till_kes+0 gross_check,closing_store_value_kes+0 stock_check
from day_totals join t using(service_date) join b using(service_date)
join e using(service_date) join s using(service_date) order by day
"""


def inventory(db, anchor):
    moves = defaultdict(list)
    history = defaultdict(list)
    losses = defaultdict(list)
    for day, k, n, qty, cost in db.execute(
        """select service_date,ingredient_id,raw_to_prep_qty+0,spoiled_qty+0,spoilage_kes+0
        from daily_store order by service_date"""
    ):
        history[k].append(n)
        if qty or cost:
            losses[k].append(dict(day=day, qty=qty, cost=cost))
        if n <= 0 or day < (anchor - timedelta(days=30)).date().isoformat():
            continue
        moves[k].append(
            Obj(
                movement_type=StockMovementType.OUT,
                quantity=n,
                created_at=datetime.fromisoformat(day),
                reason="consumption",
            )
        )
    results = []
    for rec in db.execute(
        """select i.*,fictional_supplier supplier,delivery_cycle_days+0 cycle,
        closing_qty+0 qty, closing_value_kes+0 worth from daily_store s
        join ingredients i on i.item_id=s.ingredient_id join suppliers using(supplier_id)
        where service_date=(select max(service_date) from daily_store)"""
    ):
        x = dict(rec)
        item = Obj(
            id=x["item_id"],
            item_name=x["ingredient"],
            unit=x["recipe_unit"],
            quantity=x["qty"],
            low_stock_threshold=0,
            par_level=0,
            expiry_days=None,
            default_supplier=Obj(avg_lead_days=x["cycle"]),
            cost_per_unit=x["worth"] / x["qty"] if x["qty"] else 0,
        )
        p = _analyze_single_item(
            item,
            moves[item.id],
            anchor,
            anchor - timedelta(days=30),
            anchor - timedelta(days=7),
        )["prediction"]
        x.update(recent_rate=p["daily_usage_recent_7d"], losses=losses[item.id])
        results.append(x)
    for x in results:
        plan_ingredient(x, history[x["item_id"]])
    return results


def prices(d, anchor):
    lines = defaultdict(list)
    costs = Counter()
    for r in d["till_lines"]:
        lines[r["sku"]].append(r)
    for r in d["production_batches"]:
        costs[r["sku"]] += float(r["ingredient_cost_kes"])
    for num, m in enumerate(d["menu"]):
        sku = m["sku"]
        m.update(
            cost=costs[sku],
            gross=sum(float(x["gross_till_kes"]) for x in lines[sku]),
            sold=sum(int(x["paid_units"]) for x in lines[sku]),
        )
        if not m["menu_price_kes"]:
            continue
        item = Obj(
            id=num,
            name=m["offering"],
            category=m["section"],
            price=round(float(m["menu_price_kes"]) * 100),
            cost_price=round(float(m["standard_food_kes"] or 0) * 100),
        )
        dates = set()
        dow, hour = Counter(), Counter()
        qty = rev = week = 0
        for x in lines[sku]:
            date = datetime.fromisoformat(x["service_date"])
            age = (anchor - date).days
            n = int(x["paid_units"])
            if age > 30 or not n:
                continue
            dates.add(date)
            qty += n
            rev += round(float(x["gross_till_kes"]) * 100)
            week += n if age <= 7 else 0
            dow[date.weekday()] += n
            hour[int(x["time_eat"][:2])] += n
        base = qty / 30
        smooth = 0.7 * week / 7 + 0.3 * (qty - week) / 23
        vel = ItemVelocity(
            num,
            qty,
            len(dates),
            base,
            smooth,
            smooth / max(base, 0.001),
            dow,
            hour,
            rev,
            week,
        )
        insight = analyse_item(item, vel, False) or {}
        if insight.get("suggested_price"):
            m["suggestion"] = insight["suggested_price"] / 100
        if qty:
            margin = _build_contribution_margins(
                [item],
                {num: dict(qty=qty, profit=rev - item.cost_price * qty, revenue=rev)},
            )[0]
            m.update(
                margin=margin["margin_pct"],
                contribution=margin["total_profit_30d"] / 100,
            )


def fixture():
    # Only the pinned synthetic fixture can be exposed by this route.
    local = Path(__file__).with_name("sample.zip")
    parts = [
        os.environ[f"AVIARY_DEMO_PART_{i}"]
        for i in range(1, int(os.environ.get("AVIARY_DEMO_PARTS", "0")) + 1)
    ]
    raw = (
        local.read_bytes()
        if not parts
        else base64.b64decode("".join(parts), validate=True)
    )
    if (
        hashlib.sha256(raw).hexdigest()
        != "37b65b87a2b01202a91bd562929a7284aca0b53619ed4ec2de21e1265d9c2ace"
    ):
        raise ValueError("Incorrect demo input")
    return io.BytesIO(raw)


# Only the fixed demo tables can be loaded. Bind every CSV value.
INSERT_SQL = {
    "day_totals": "INSERT INTO day_totals VALUES (?,?,?,?,?)",
    "till_lines": "INSERT INTO till_lines VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
    "expenses": "INSERT INTO expenses VALUES (?,?,?)",
    "menu": "INSERT INTO menu VALUES (?,?,?,?,?,?,?)",
    "recipes": "INSERT INTO recipes VALUES (?,?,?,?,?)",
    "ingredients": "INSERT INTO ingredients VALUES (?,?,?,?,?,?,?)",
    "suppliers": "INSERT INTO suppliers VALUES (?,?,?)",
    "daily_store": "INSERT INTO daily_store VALUES (?,?,?,?,?,?,?)",
    "production_batches": "INSERT INTO production_batches VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
    "ingredient_handovers": "INSERT INTO ingredient_handovers VALUES (?,?,?,?,?,?,?)",
    "supplier_invoices": "INSERT INTO supplier_invoices VALUES (?,?,?,?,?,?,?)",
    "receiving": "INSERT INTO receiving VALUES (?,?,?,?,?,?)",
}


def build():
    with closing(sqlite3.connect(":memory:")) as db, zipfile.ZipFile(
        fixture()
    ) as source:
        db.row_factory = sqlite3.Row
        d = {}
        for name, fields in FIELDS.items():
            rows = csv.reader(
                io.TextIOWrapper(source.open(name + ".csv"), encoding="utf8")
            )
            if next(rows) != fields.split():
                raise ValueError(name)
            db.execute(f"create table {name} ({','.join(fields.split())})")
            if name in ("day_totals", "daily_store", "suppliers"):
                db.executemany(INSERT_SQL[name], rows)
            else:
                columns = fields.split()
                d[name] = [dict(zip(columns, row, strict=True)) for row in rows]
                db.executemany(INSERT_SQL[name], (tuple(row.values()) for row in d[name]))
        db.execute("pragma query_only=on")
        days = d["days"] = [dict(r) for r in db.execute(SUMMARY)]
        weekly = defaultdict(list)
        if len(days) != 60:
            raise ValueError("Incomplete daily history")
        for row in days:
            row["net"] = row["sales"] - sum(
                row[k]
                for k in (
                    "fees",
                    "reserve",
                    "food",
                    "promo",
                    "staff",
                    "waste",
                    "spoil",
                    "overhead",
                )
            )
            for key, check in [
                ("net", "expected"),
                ("stock", "stock_check"),
                ("sales", "gross_check"),
            ]:
                if abs(row[key] - row.pop(check)) > 0.01:
                    raise ValueError(row["day"] + " " + key)
            weekly[datetime.fromisoformat(row["day"]).strftime("%A")].append(
                row["sales"]
            )
        anchor = datetime.fromisoformat(days[-1]["day"]) + timedelta(days=1)
        d["stock"] = inventory(db, anchor)
        prices(d, anchor)
        prior = sum(r["sales"] for r in days[-14:-7])
        growth = 100 * (sum(r["sales"] for r in days[-7:]) / prior - 1) if prior else 0
        d["forecast"] = _forecast_next_7(
            [
                dict(day=k, avg_revenue=sum(v) / len(v), days_sampled=len(v))
                for k, v in weekly.items()
            ],
            [dict(revenue=r["sales"]) for r in days],
            dict(week_over_week_growth=growth),
            as_of=anchor - timedelta(days=1),
        )
        return d
