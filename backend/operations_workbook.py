"""Operations-workbook import: menu, recipes, store, till, and receiving.

The official template is still Items / Suppliers / Recipes / Opening count.
An operator may instead paste a richer pack whose sheets have a title, a
note, then a header row. This module detects that pack and maps it onto the
same import confirm path so existing owner screens fill. It never changes
prices after confirm, and it does not invent dashboards.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from sqlalchemy.orm import Session

import models
from eleven_import import (
    ParsedRow,
    ParsedWorkbook,
    _find_dish,
    _find_item,
    _find_supplier,
    _key_taken,
    _mark,
)
from time_utils import utcnow

NAIROBI = ZoneInfo("Africa/Nairobi")

SKIPPED_SHEETS = {
    "Daily": "A lookup sheet, not a record list.",
    "Day totals": "Derived daily totals; sales and costs are taken from source sheets.",
    "Daily item costs": "Derived from recipes and batches, not a record list.",
    "Units by date": "A pivot of till sales, not a record list.",
    "Batches": "Derived kitchen batches; till tickets and recipes are enough.",
    "Handovers": "In-app handovers need a signed issue and a recipient; this pack has neither.",
    "Expenses": "Existing bills are recurring running costs, not daily allocated expense lines.",
    "Invoices": "Kept as references on receiving rows; there is no separate payables list.",
    "Opening purchases": "Opening quantity comes from the stock card, not a second receipt.",
    "Assumptions": "Notes, not records.",
    "Checks": "Source-file reconciliation, not restaurant records.",
    "Store stock": "Only the latest closing quantity is used as today's stock. Daily cards are history.",
}

FOOD_STATIONS = {"food": "main", "kitchen": "main", "bar": "drinks", "drinks": "drinks", "beverage": "drinks"}


def _text(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _number(value) -> float | None:
    if value is None or _text(value) == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        if number != number or number in (float("inf"), float("-inf")):
            return None
        return number
    try:
        number = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _as_date(value) -> date | None:
    if value is None or _text(value) == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _text(value)
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(text[:19], fmt).date()
        except ValueError:
            continue
    return None


def _as_time(value) -> time | None:
    if value is None or _text(value) == "":
        return None
    if isinstance(value, datetime):
        return value.time()
    if isinstance(value, time):
        return value
    text = _text(value)
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    return None


def _nairobi_to_utc(day: date, clock: time | None) -> datetime:
    local = datetime.combine(day, clock or time(12, 0), tzinfo=NAIROBI)
    return local.astimezone(timezone.utc).replace(tzinfo=None)


def _header(rows: list, required: list[str]) -> tuple[int | None, dict[str, int]]:
    need = [name.lower() for name in required]
    for index, row in enumerate(rows[:15]):
        labels = {_text(cell).lower() for cell in row}
        if all(name in labels for name in need):
            mapping = {_text(cell).lower(): pos for pos, cell in enumerate(row) if _text(cell)}
            return index, mapping
    return None, {}


def _cell(row, mapping: dict[str, int], *names):
    for name in names:
        pos = mapping.get(name.lower())
        if pos is not None and pos < len(row):
            return row[pos]
    return None


def _kes_to_cents(value) -> int:
    number = _number(value)
    if number is None:
        return 0
    return max(0, int(round(number * 100)))


def _yield_fraction(value) -> tuple[float, str]:
    number = _number(value)
    if number is None:
        return 1.0, ""
    if number <= 0:
        return 1.0, "yield was missing or not positive, so 1 was used"
    if number > 1:
        return 1.0, "yield was above 1, so 1 was used"
    return number, ""


def is_operations_workbook(book: Workbook) -> bool:
    names = {(title or "").strip().lower() for title in book.sheetnames}
    return {"menu", "ingredients", "recipes", "suppliers"} <= names


def _sheet_rows(book: Workbook, title: str) -> list:
    if title not in book.sheetnames:
        return []
    return list(book[title].iter_rows(values_only=True))


def _restaurant_name(book: Workbook) -> str:
    rows = _sheet_rows(book, "Daily")
    if rows and rows[0] and rows[0][0]:
        title = _text(rows[0][0])
        marker = " daily restaurant operations"
        if marker in title.lower():
            cut = title.lower().index(marker)
            return title[:cut].strip()
    return ""


def _latest_stock(rows: list) -> tuple[date | None, dict[str, tuple[float, str]]]:
    header_at, mapping = _header(rows, ["Ingredient", "Closing qty"])
    if header_at is None:
        return None, {}
    latest: date | None = None
    closing: dict[str, tuple[float, str]] = {}
    for row in rows[header_at + 1 :]:
        name = _text(_cell(row, mapping, "Ingredient"))
        qty = _number(_cell(row, mapping, "Closing qty"))
        unit = _text(_cell(row, mapping, "Unit"))
        day = _as_date(_cell(row, mapping, "Service date"))
        if not name or qty is None or day is None:
            continue
        if latest is None or day > latest:
            latest = day
            closing = {name: (qty, unit)}
        elif day == latest:
            closing[name] = (qty, unit)
    return latest, closing


def parse_operations_workbook(book: Workbook) -> ParsedWorkbook:
    parsed = ParsedWorkbook(format="operations", restaurant_name=_restaurant_name(book))
    present = {(title or "").strip() for title in book.sheetnames}
    for title, reason in SKIPPED_SHEETS.items():
        if title in present:
            parsed.skipped_sheets.append({"sheet": title, "reason": reason})

    supplier_rows = _sheet_rows(book, "Suppliers")
    _parse_suppliers(parsed, supplier_rows)
    latest_day, closing = _latest_stock(_sheet_rows(book, "Store stock"))
    if latest_day:
        parsed.latest_stock_date = latest_day.isoformat()
    _parse_ingredients(parsed, _sheet_rows(book, "Ingredients"), closing, _supplier_code_names(supplier_rows))
    _parse_menu(parsed, _sheet_rows(book, "Menu"))
    _parse_recipes(parsed, _sheet_rows(book, "Recipes"))
    _parse_sales(parsed, _sheet_rows(book, "Till sales"))
    _parse_receiving(parsed, _sheet_rows(book, "Receiving"))
    return parsed


def _ok(sheet: str, row_number: int, values: dict, message: str = "") -> ParsedRow:
    return ParsedRow(sheet, row_number, values, "ok", message)


def _err(sheet: str, row_number: int, values: dict, message: str) -> ParsedRow:
    return ParsedRow(sheet, row_number, values, "error", message)


def _supplier_code_names(rows: list) -> dict[str, str]:
    header_at, mapping = _header(rows, ["Supplier id", "Fictional supplier"])
    if header_at is None:
        return {}
    codes = {}
    for row in rows[header_at + 1 :]:
        code = _text(_cell(row, mapping, "Supplier id"))
        name = _text(_cell(row, mapping, "Fictional supplier"))
        if code and name:
            codes[code.lower()] = name
    return codes


def _parse_suppliers(parsed: ParsedWorkbook, rows: list) -> None:
    header_at, mapping = _header(rows, ["Fictional supplier"])
    if header_at is None:
        header_at, mapping = _header(rows, ["name"])
    if header_at is None:
        parsed.rows.append(_err("suppliers", 1, {}, "Could not find a supplier name column"))
        return
    for offset, row in enumerate(rows[header_at + 1 :], start=header_at + 2):
        name = _text(_cell(row, mapping, "Fictional supplier", "name"))
        if not name:
            continue
        cycle = _number(_cell(row, mapping, "Delivery cycle days"))
        notes = _text(_cell(row, mapping, "Supply category", "notes"))
        values = {
            "name": name,
            "contact_phone": _text(_cell(row, mapping, "contact_phone")),
            "contact_email": _text(_cell(row, mapping, "contact_email")),
            "notes": notes,
            "avg_lead_days": cycle if cycle is not None else 1.0,
        }
        parsed.rows.append(_ok("suppliers", offset, values))


def _parse_ingredients(parsed: ParsedWorkbook, rows: list, closing: dict[str, tuple[float, str]], supplier_codes: dict[str, str] | None = None) -> None:
    header_at, mapping = _header(rows, ["Ingredient"])
    if header_at is None:
        parsed.rows.append(_err("items", 1, {}, "Could not find an Ingredient column"))
        return
    for offset, row in enumerate(rows[header_at + 1 :], start=header_at + 2):
        name = _text(_cell(row, mapping, "Ingredient"))
        if not name:
            continue
        unit = _text(_cell(row, mapping, "Recipe unit", "unit")) or "unit"
        buy_unit = _text(_cell(row, mapping, "Buy unit", "buying_unit"))
        units_per_buy = _number(_cell(row, mapping, "Base units / buy unit", "units_per_buy"))
        buy_cost = _number(_cell(row, mapping, "Reference KSh per buy unit", "cost_per_unit_kes"))
        cost = 0.0
        if buy_cost is not None and units_per_buy and units_per_buy > 0:
            cost = buy_cost / units_per_buy
        elif buy_cost is not None and not units_per_buy:
            cost = buy_cost
        increment = _number(_cell(row, mapping, "Order increment"))
        low = 0
        if increment is not None and units_per_buy and units_per_buy > 0:
            low = int(round(increment * units_per_buy))
        yld, ymsg = _yield_fraction(_cell(row, mapping, "Prep yield", "yield_fraction"))
        supplier_name = _text(_cell(row, mapping, "Supplier", "default_supplier_name"))
        supplier_code = _text(_cell(row, mapping, "Supplier id"))
        if not supplier_name and supplier_code and supplier_codes:
            supplier_name = supplier_codes.get(supplier_code.lower(), "")
        opening_qty = _number(_cell(row, mapping, "Opening base qty", "quantity"))
        stock_qty, stock_unit = closing.get(name, (None, ""))
        quantity = stock_qty if stock_qty is not None else (opening_qty if opening_qty is not None else 0)
        if stock_unit:
            unit = stock_unit or unit
        values = {
            "item_name": name,
            "unit": unit,
            "low_stock_threshold": low,
            "par_level": None,
            "cost_per_unit_kes": cost,
            "buying_unit": buy_unit or None,
            "units_per_buy": units_per_buy,
            "yield_fraction": yld,
            "default_supplier_name": supplier_name,
            "supplier_code": supplier_code,
            "item_id": _text(_cell(row, mapping, "Item id")),
        }
        parsed.rows.append(_ok("items", offset, values, ymsg))
        parsed.rows.append(_ok("opening", offset, {"item_name": name, "quantity": quantity, "unit": unit}))


def _parse_menu(parsed: ParsedWorkbook, rows: list) -> None:
    header_at, mapping = _header(rows, ["Menu offering", "Menu price KSh"])
    if header_at is None:
        header_at, mapping = _header(rows, ["Printed item name", "Menu price KSh"])
    if header_at is None:
        parsed.rows.append(_err("menu", 1, {}, "Could not find menu offering and price columns"))
        return
    for offset, row in enumerate(rows[header_at + 1 :], start=header_at + 2):
        name = _text(_cell(row, mapping, "Menu offering", "Printed item name", "dish_name"))
        if not name:
            continue
        price = _number(_cell(row, mapping, "Menu price KSh"))
        if price is None:
            parsed.rows.append(ParsedRow("menu", offset, {"dish_name": name}, "skipped", "No printed price, so this dish was left out."))
            continue
        if price < 0:
            parsed.rows.append(_err("menu", offset, {"dish_name": name}, "Menu price cannot be negative"))
            continue
        section = _text(_cell(row, mapping, "Section", "category"))
        department = _text(_cell(row, mapping, "Department"))
        category = section or department or "Menu"
        station = FOOD_STATIONS.get(department.lower(), "main") if department else "main"
        cost = _number(_cell(row, mapping, "Reference ingredient KSh / sale unit")) or 0
        method = _text(_cell(row, mapping, "Demo preparation method"))
        sku = _text(_cell(row, mapping, "Menu SKU"))
        description = " ".join(part for part in (f"SKU {sku}." if sku else "", method) if part)
        parsed.rows.append(_ok("menu", offset, {
            "dish_name": name,
            "category": category,
            "price_kes": price,
            "cost_kes": cost,
            "description": description.strip(),
            "prep_station": station,
            "sku": sku,
        }))


def _parse_recipes(parsed: ParsedWorkbook, rows: list) -> None:
    header_at, mapping = _header(rows, ["Menu offering", "Ingredient"])
    if header_at is None:
        parsed.rows.append(_err("recipes", 1, {}, "Could not find recipe dish and ingredient columns"))
        return
    unpriced = {
        row.values.get("dish_name", "").lower()
        for row in parsed.rows
        if row.sheet == "menu" and row.status == "skipped"
    }
    for offset, row in enumerate(rows[header_at + 1 :], start=header_at + 2):
        dish = _text(_cell(row, mapping, "Menu offering", "dish_name"))
        ingredient = _text(_cell(row, mapping, "Ingredient", "ingredient_name"))
        if not dish and not ingredient:
            continue
        if dish.lower() in unpriced:
            parsed.rows.append(ParsedRow("recipes", offset, {"dish_name": dish, "ingredient_name": ingredient}, "skipped", "Dish has no printed price, so this recipe line was left out."))
            continue
        if not dish or not ingredient:
            parsed.rows.append(_err("recipes", offset, {"dish_name": dish, "ingredient_name": ingredient}, "Dish and ingredient are required"))
            continue
        qty = _number(_cell(row, mapping, "Prepared qty / sale unit", "quantity"))
        if qty is None or qty <= 0:
            parsed.rows.append(_err("recipes", offset, {"dish_name": dish, "ingredient_name": ingredient}, "Quantity must be a positive number"))
            continue
        unit = _text(_cell(row, mapping, "Unit")) or "unit"
        yld, ymsg = _yield_fraction(_cell(row, mapping, "Prep yield", "yield_fraction"))
        parsed.rows.append(_ok("recipes", offset, {
            "dish_name": dish,
            "category": "",
            "ingredient_name": ingredient,
            "quantity": qty,
            "unit": unit,
            "yield_fraction": yld,
        }, ymsg))


def _parse_sales(parsed: ParsedWorkbook, rows: list) -> None:
    header_at, mapping = _header(rows, ["Ticket id", "Menu offering"])
    if header_at is None:
        return
    for offset, row in enumerate(rows[header_at + 1 :], start=header_at + 2):
        ticket = _text(_cell(row, mapping, "Ticket id"))
        dish = _text(_cell(row, mapping, "Menu offering"))
        if not ticket and not dish:
            continue
        paid = _number(_cell(row, mapping, "Paid units")) or 0
        free = _number(_cell(row, mapping, "Free units")) or 0
        if paid < 0 or free < 0:
            parsed.rows.append(_err("sales", offset, {"ticket_id": ticket}, "Units cannot be negative"))
            continue
        if paid == 0 and free == 0:
            continue
        if paid != int(paid) or free != int(free):
            parsed.rows.append(_err("sales", offset, {"ticket_id": ticket, "dish_name": dish}, "Units must be whole numbers"))
            continue
        day = _as_date(_cell(row, mapping, "Service date"))
        if day is None:
            parsed.rows.append(_err("sales", offset, {"ticket_id": ticket}, "Service date is required"))
            continue
        parsed.rows.append(_ok("sales", offset, {
            "ticket_id": ticket,
            "line_id": _text(_cell(row, mapping, "Line id")),
            "service_date": day.isoformat(),
            "time_eat": _text(_cell(row, mapping, "Time eat")),
            "dish_name": dish,
            "paid_units": int(paid),
            "free_units": int(free),
            "list_price_kes": _number(_cell(row, mapping, "List price KSh")) or 0,
            "gross_till_kes": _number(_cell(row, mapping, "Gross till KSh")) or 0,
            "tender": _text(_cell(row, mapping, "Tender")),
            "channel": _text(_cell(row, mapping, "Channel")),
            "cashier": _text(_cell(row, mapping, "Cashier")),
        }))


def _parse_receiving(parsed: ParsedWorkbook, rows: list) -> None:
    header_at, mapping = _header(rows, ["Grn id", "Ingredient"])
    if header_at is None:
        return
    for offset, row in enumerate(rows[header_at + 1 :], start=header_at + 2):
        grn = _text(_cell(row, mapping, "Grn id"))
        name = _text(_cell(row, mapping, "Ingredient"))
        if not grn and not name:
            continue
        qty = _number(_cell(row, mapping, "Accepted store qty", "Accepted qty"))
        if not grn or not name or qty is None:
            parsed.rows.append(_err("receiving", offset, {"grn_id": grn, "ingredient_name": name}, "GRN, ingredient, and accepted quantity are required"))
            continue
        day = _as_date(_cell(row, mapping, "Received date"))
        unit = _text(_cell(row, mapping, "Store unit", "Buy unit", "Unit")) or "unit"
        parsed.rows.append(_ok("receiving", offset, {
            "grn_id": grn,
            "received_date": day.isoformat() if day else "",
            "supplier": _text(_cell(row, mapping, "Supplier")),
            "po_id": _text(_cell(row, mapping, "Po id")),
            "invoice_id": _text(_cell(row, mapping, "Supplier invoice id")),
            "ingredient_name": name,
            "quantity": qty,
            "unit": unit,
            "receipt_line": _text(_cell(row, mapping, "Receipt line")),
            "buy_unit": _text(_cell(row, mapping, "Buy unit")),
            "buy_quantity": _number(_cell(row, mapping, "Accepted qty")),
            "buy_price": _number(_cell(row, mapping, "Supplier price KES", "Supplier price KSh")),
            "invoice_value": _number(_cell(row, mapping, "Invoice value KES", "Invoice value KSh")),
        }))


def _payment_method(label: str) -> models.PaymentMethod:
    text = (label or "").strip().lower().replace("-", "")
    if "pesa" in text or text == "mpesa":
        return models.PaymentMethod.MPESA
    if "cash" in text:
        return models.PaymentMethod.CASH
    if "card" in text:
        return models.PaymentMethod.CARD
    return models.PaymentMethod.MPESA


def _order_type(label: str) -> tuple[models.OrderType, models.DeliveryChannel]:
    text = (label or "").strip().lower().replace("_", " ")
    if "take" in text:
        return models.OrderType.TAKEOUT, models.DeliveryChannel.WALK_IN
    if "deliver" in text:
        return models.OrderType.DELIVERY, models.DeliveryChannel.APP
    return models.OrderType.DINE_IN, models.DeliveryChannel.WALK_IN


def apply_item_extras(item: models.InventoryItem, values: dict, db: Session, restaurant_id: int) -> None:
    if values.get("buying_unit"):
        item.buying_unit = values["buying_unit"]
    if values.get("units_per_buy"):
        item.units_per_buy = values["units_per_buy"]
    if values.get("yield_fraction"):
        item.yield_fraction = values["yield_fraction"]
    supplier_name = values.get("default_supplier_name") or ""
    if supplier_name:
        supplier = _find_supplier(db, restaurant_id, supplier_name)
        if supplier:
            item.default_supplier_id = supplier.id


def apply_operations_extras(db: Session, restaurant_id: int, user: models.User, parsed: ParsedWorkbook, summary: dict) -> None:
    """Create priced dishes, historical till tickets, and receiving records."""
    for key in ("menu", "sales", "receiving"):
        summary.setdefault(key, {"inserted": 0, "skipped": 0})

    for row in parsed.ready("menu"):
        name = row.values["dish_name"]
        key = name.lower()
        if _key_taken(db, restaurant_id, "menu", key):
            summary["menu"]["skipped"] += 1
            continue
        dish = _find_dish(db, restaurant_id, name)
        price_cents = _kes_to_cents(row.values["price_kes"])
        cost_cents = _kes_to_cents(row.values.get("cost_kes"))
        if dish is None:
            dish = models.MenuItem(
                restaurant_id=restaurant_id,
                name=name,
                category=row.values.get("category") or "Menu",
                price=price_cents,
                cost_price=cost_cents,
                description=row.values.get("description") or "",
                is_available=True,
                prep_station=row.values.get("prep_station") or "main",
            )
            db.add(dish)
        else:
            if not dish.price:
                dish.price = price_cents
            if not dish.cost_price:
                dish.cost_price = cost_cents
            if not dish.category:
                dish.category = row.values.get("category") or dish.category
            if row.values.get("description") and not dish.description:
                dish.description = row.values["description"]
            if row.values.get("prep_station"):
                dish.prep_station = row.values["prep_station"]
        _mark(db, restaurant_id, "menu", key)
        summary["menu"]["inserted"] += 1
    db.flush()

    tickets: dict[str, list] = defaultdict(list)
    for row in parsed.ready("sales"):
        tickets[row.values["ticket_id"]].append(row)

    for ticket_id, lines in tickets.items():
        key = ticket_id.lower()
        if _key_taken(db, restaurant_id, "sales", key):
            summary["sales"]["skipped"] += 1
            continue
        first = lines[0].values
        day = _as_date(first["service_date"])
        clock = _as_time(first.get("time_eat"))
        created = _nairobi_to_utc(day or date.today(), clock)
        order_type, channel = _order_type(first.get("channel") or "")
        order = models.Order(
            restaurant_id=restaurant_id,
            status=models.OrderStatus.SERVED,
            order_type=order_type,
            delivery_channel=channel,
            payment_method=_payment_method(first.get("tender") or ""),
            is_paid=True,
            customer_name="",
            notes=" · ".join(part for part in (ticket_id, first.get("cashier")) if part),
            total=0,
            created_at=created,
            completed_at=created,
        )
        db.add(order)
        db.flush()
        total = 0
        for line in lines:
            dish = _find_dish(db, restaurant_id, line.values["dish_name"])
            if dish is None:
                continue
            paid = int(line.values["paid_units"])
            free = int(line.values["free_units"])
            unit_price = _kes_to_cents(line.values.get("list_price_kes"))
            if paid > 0:
                db.add(models.OrderItem(
                    order_id=order.id,
                    menu_item_id=dish.id,
                    quantity=paid,
                    unit_price=unit_price,
                ))
                gross = _kes_to_cents(line.values.get("gross_till_kes"))
                total += gross if gross else unit_price * paid
            if free > 0:
                db.add(models.OrderItem(
                    order_id=order.id,
                    menu_item_id=dish.id,
                    quantity=free,
                    unit_price=0,
                ))
        order.total = max(0, total)
        _mark(db, restaurant_id, "sales", key)
        summary["sales"]["inserted"] += 1
    db.flush()

    receipts: dict[str, list] = defaultdict(list)
    for row in parsed.ready("receiving"):
        receipts[row.values["grn_id"]].append(row)
    for grn_id, lines in receipts.items():
        key = grn_id.lower()
        if _key_taken(db, restaurant_id, "receiving", key):
            summary["receiving"]["skipped"] += 1
            continue
        first = lines[0].values
        supplier = _find_supplier(db, restaurant_id, first.get("supplier") or "")
        day = _as_date(first.get("received_date"))
        received_at = _nairobi_to_utc(day, time(9, 0)) if day else utcnow()
        note_parts = [part for part in (grn_id, first.get("po_id") and f"PO {first['po_id']}", first.get("invoice_id") and f"Invoice {first['invoice_id']}") if part]
        receipt = models.DeliveryReceipt(
            restaurant_id=restaurant_id,
            supplier_id=supplier.id if supplier else None,
            received_by_user_id=user.id,
            received_at=received_at,
            notes=" · ".join(note_parts),
            status="keyed",
            record_source="import",
            grn_reference=grn_id,
            invoice_reference=first.get("invoice_id") or None,
        )
        db.add(receipt)
        db.flush()
        for line in lines:
            item = _find_item(db, restaurant_id, line.values["ingredient_name"])
            db.add(models.DeliveryReceiptLine(
                receipt_id=receipt.id,
                inventory_item_id=item.id if item else None,
                item_name=line.values["ingredient_name"],
                quantity=line.values["quantity"],
                unit=line.values.get("unit") or "",
                keyed_by_user_id=user.id,
                keyed_at=received_at,
                source_line=line.values.get("receipt_line") or None,
                buy_unit=line.values.get("buy_unit") or None,
                buy_quantity=line.values.get("buy_quantity"),
                buy_price_cents=_kes_to_cents(line.values["buy_price"]) if line.values.get("buy_price") is not None else None,
                invoice_value_cents=_kes_to_cents(line.values["invoice_value"]) if line.values.get("invoice_value") is not None else None,
            ))
        _mark(db, restaurant_id, "receiving", key)
        summary["receiving"]["inserted"] += 1
