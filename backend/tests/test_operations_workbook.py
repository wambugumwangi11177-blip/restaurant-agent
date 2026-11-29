"""Operations workbook import fills an existing restaurant through the platform API."""
from __future__ import annotations

import io
from datetime import date, datetime, time
from pathlib import Path

from openpyxl import Workbook

import models
from eleven_import import parse_xlsx
from operations_workbook import is_operations_workbook
from routers.overview import _is_direct_source_name
from tests.test_admin_platform_staff import _service_headers
from tests.test_data_wall_eleven import _seed_pair, _token


def _ops_workbook() -> bytes:
    book = Workbook()
    daily = book.active
    daily.title = "Daily"
    daily.append(["Aviary daily restaurant operations"])
    daily.append(["Source menus are from Aviary. Recipes and sales in this pack are simulated."])

    suppliers = book.create_sheet("Suppliers")
    suppliers.append(["Suppliers"])
    suppliers.append(["All suppliers in this pack are fictional."])
    suppliers.append(["Supplier id", "Fictional supplier", "Supply category", "Delivery cycle days", "Credit days"])
    suppliers.append(["P", "Mtoni Produce Co.", "Fresh produce", 2, 4])
    suppliers.append(["A", "Jua Cellar Merchants", "Drinks", 7, 7])

    ingredients = book.create_sheet("Ingredients")
    ingredients.append(["Ingredients"])
    ingredients.append(["Procurement prices and yields."])
    ingredients.append([
        "Item id", "Ingredient", "Supplier id", "Recipe unit", "Buy unit",
        "Base units / buy unit", "Reference KSh per buy unit", "Prep yield",
        "Order increment", "Assumed g per base unit", "Store prep",
        "Opening base qty", "Opening stock KSh",
    ])
    ingredients.append(["papaya", "Green papaya", "P", "g", "kg", 1000, 140, 0.72, 0.25, 1, "Trim", 125, 17.5])
    ingredients.append(["smir", "Smirnoff Red", "A", "ml", "bottle", 750, 1945, 1, 1, 1, "", 0, 0])

    menu = book.create_sheet("Menu")
    menu.append(["Menu"])
    menu.append(["Filter by department."])
    menu.append([
        "Menu SKU", "Menu offering", "Printed item name", "Section", "Department",
        "Sale unit", "Menu price KSh", "Source doc", "PDF page", "Printed listing",
        "Printed size", "Assumed covers per order", "Happy-hour pair",
        "Demo preparation method", "Menu note", "Reference ingredient KSh / sale unit",
        "Target finished g / sale unit", "Recipe start", "Recipe lines",
    ])
    menu.append([
        "F001", "Som tum (Papaya salad) — Plate", "Som tum (Papaya salad)",
        "Thai fusion", "Food", "Plate", 800, "Food menu", 2, "Som tum (Papaya salad)",
        "", 1, False, "Shred papaya and toss.", "", 57.27, 225.9, 1, 1,
    ])
    menu.append([
        "B369", "Basil Caprioska — Glass", "Basil Caprioska",
        "Cocktails", "Bar", "Glass", 900, "Drinks menu", 4, "Basil Caprioska",
        "", 1, False, "Build over ice.", "", 147.4, 169, 1, 1,
    ])

    recipes = book.create_sheet("Recipes")
    recipes.append(["Recipes"])
    recipes.append(["One line per ingredient per sale unit."])
    recipes.append([])
    recipes.append([
        "Menu SKU", "Menu offering", "Ingredient id", "Ingredient",
        "Prepared qty / sale unit", "Unit", "Raw qty / sale unit", "Prep yield",
        "Supplier", "Ingredient basis", "Quantity basis", "Reference line cost KSh",
    ])
    recipes.append([
        "F001", "Som tum (Papaya salad) — Plate", "papaya", "Green papaya",
        145, "g", 201.39, 0.72, "Mtoni Produce Co.", "Menu ingredient", "Demo", 28.19,
    ])
    recipes.append([
        "B369", "Basil Caprioska — Glass", "smir", "Smirnoff Red",
        45, "ml", 45, 1, "Jua Cellar Merchants", "Menu ingredient", "Demo", 116.7,
    ])

    till = book.create_sheet("Till sales")
    till.append(["Till sales"])
    till.append(["Paid and free promo units are separate."])
    till.append([
        "Service date", "Ticket id", "Line id", "Time eat", "Menu SKU", "Menu offering",
        "Batch id", "Paid units", "Free units", "Delivered units", "List price KSh",
        "Gross till KSh", "Tender", "Channel", "Packaging KSh", "Tender fee KSh", "Cashier",
    ])
    till.append([
        datetime(2026, 9, 1), "T-260901-0001", "T-260901-0001-0001", time(12, 30),
        "F001", "Som tum (Papaya salad) — Plate", "B-260901-F001",
        2, 0, 2, 800, 1600, "M-Pesa", "Dine-in", 0, 0, "Kamau N.",
    ])
    till.append([
        datetime(2026, 9, 1), "T-260901-0002", "T-260901-0002-0001", time(18, 15),
        "B369", "Basil Caprioska — Glass", "B-260901-B369",
        1, 1, 2, 900, 900, "Cash", "Dine-in", 0, 0, "Kamau N.",
    ])

    receiving = book.create_sheet("Receiving")
    receiving.append(["Receiving"])
    receiving.append(["Each accepted supplier line."])
    receiving.append([
        "Received date", "Supplier", "Po id", "Po date", "Delivery note", "Grn id",
        "Supplier invoice id", "Receipt line", "Ingredient id", "Ingredient", "Buy unit",
        "Ordered qty", "Delivered qty", "Rejected qty", "Accepted qty",
        "Accepted store qty", "Store unit", "Supplier price KSh", "Invoiced qty",
        "Invoice value KSh", "Stock key", "Signed by supplier", "Received by",
    ])
    receiving.append([
        datetime(2026, 9, 1), "Mtoni Produce Co.", "PO-P-260901", datetime(2026, 8, 31),
        "DN-P-260901", "GR-P-260901", "INV-P-260901", "GR-P-260901-papaya",
        "papaya", "Green papaya", "kg", 0.25, 0.25, 0, 0.25, 250, "g", 140, 0.25, 35,
        "260901-papaya", "P dispatch", "Mumo A.",
    ])

    stock = book.create_sheet("Store stock")
    stock.append(["Store stock"])
    stock.append(["One dated stock card per item."])
    stock.append([
        "Service date", "Stock key", "Ingredient id", "Ingredient", "Unit",
        "Opening qty", "Accepted qty", "Raw to prep qty", "Spoiled qty", "Closing qty",
        "Opening value KSh", "Receipts KSh", "Store cost KSh / buy unit",
        "Issued KSh", "Spoilage KSh", "Closing value KSh", "Latest grn",
    ])
    stock.append([
        date(2026, 9, 1), "260901-papaya", "papaya", "Green papaya", "g",
        125, 250, 201, 0, 174, 17.5, 35, 140, 28, 0, 24.36, "GR-P-260901",
    ])
    stock.append([
        date(2026, 10, 30), "261030-papaya", "papaya", "Green papaya", "g",
        80, 0, 0, 0, 80, 11.2, 0, 140, 0, 0, 11.2, "GR-P-260901",
    ])
    stock.append([
        date(2026, 10, 30), "261030-smir", "smir", "Smirnoff Red", "ml",
        300, 0, 45, 0, 255, 778, 0, 1945, 116.7, 0, 661.3, "GR-A-260901",
    ])

    # Sheets the importer should skip as records.
    for title, header in (
        ("Day totals", ["Service date", "Paid units"]),
        ("Handovers", ["Service date", "Batch id"]),
        ("Batches", ["Service date", "Batch id"]),
        ("Expenses", ["Service date", "Expense id"]),
        ("Invoices", ["Invoice id", "Supplier"]),
        ("Opening purchases", ["Received date", "Supplier"]),
        ("Assumptions", ["Assumptions and source notes"]),
        ("Checks", ["Control", "Difference"]),
        ("Daily item costs", ["Service date", "Menu SKU"]),
        ("Units by date", ["Menu SKU", "Menu offering"]),
    ):
        sheet = book.create_sheet(title)
        sheet.append([title])
        sheet.append(["Note"])
        sheet.append(header)

    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def test_official_template_is_not_an_operations_pack():
    from eleven_import import build_template, parse_xlsx
    parsed = parse_xlsx(build_template())
    assert parsed.format == "template"
    assert parsed.ready("items") == []


def test_operations_parser_maps_headers_and_latest_stock():
    data = _ops_workbook()
    parsed = parse_xlsx(data)
    assert parsed.format == "operations"
    assert parsed.restaurant_name == "Aviary"
    assert parsed.latest_stock_date == "2026-10-30"
    assert not parsed.errors()
    assert {row.values["name"] for row in parsed.ready("suppliers")} == {
        "Mtoni Produce Co.",
        "Jua Cellar Merchants",
    }
    items = {row.values["item_name"]: row.values for row in parsed.ready("items")}
    papaya = items["Green papaya"]
    assert papaya["unit"] == "g"
    assert papaya["buying_unit"] == "kg"
    assert papaya["units_per_buy"] == 1000
    assert abs(papaya["cost_per_unit_kes"] - 0.14) < 1e-9
    assert papaya["default_supplier_name"] == "Mtoni Produce Co."
    assert papaya["yield_fraction"] == 0.72
    opening = {row.values["item_name"]: row.values["quantity"] for row in parsed.ready("opening")}
    assert opening["Green papaya"] == 80  # latest close, not the Sep 1 or opening 125
    assert opening["Smirnoff Red"] == 255
    menu = {row.values["dish_name"]: row.values for row in parsed.ready("menu")}
    assert menu["Som tum (Papaya salad) — Plate"]["price_kes"] == 800
    assert menu["Som tum (Papaya salad) — Plate"]["category"] == "Thai fusion"
    assert len(parsed.ready("recipes")) == 2
    assert len(parsed.ready("sales")) == 2
    assert len(parsed.ready("receiving")) == 1
    skipped = {row["sheet"] for row in parsed.skipped_sheets}
    assert "Expenses" in skipped
    assert "Handovers" in skipped
    assert "Store stock" in skipped


def test_direct_source_includes_demo_suffix():
    assert _is_direct_source_name("Aviary (demo)")
    assert _is_direct_source_name("eleven")
    assert not _is_direct_source_name("Eleven's other site")


def test_platform_import_fills_a_new_restaurant_and_leaves_eleven_alone(client, db_session, monkeypatch):
    owner, _, _, eleven_r, _ = _seed_pair(db_session)
    headers = _service_headers(monkeypatch, owner.email)
    created = client.post(
        "/api/v1/admin/platform/restaurants",
        headers=headers,
        json={"tenant_name": "Aviary (demo)", "restaurant_name": "Aviary (demo)"},
    )
    assert created.status_code == 200, created.text
    restaurant_id = created.json()["restaurant_id"]
    eleven_item_count = (
        db_session.query(models.InventoryItem)
        .filter(models.InventoryItem.restaurant_id == eleven_r.id)
        .count()
    )

    data = _ops_workbook()
    preview = client.post(
        f"/api/v1/admin/platform/restaurants/{restaurant_id}/import/preview",
        headers=headers,
        files={"file": ("aviary.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["format"] == "operations"
    assert body["error_count"] == 0
    assert body["restaurant_name"] == "Aviary"

    confirmed = client.post(
        f"/api/v1/admin/platform/restaurants/{restaurant_id}/import/confirm",
        headers=headers,
        files={"file": ("aviary.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert confirmed.status_code == 202, confirmed.text
    job_id = confirmed.json()["job_id"]
    status = None
    for _ in range(120):
        polled = client.get(
            f"/api/v1/admin/platform/restaurants/{restaurant_id}/import/jobs/{job_id}",
            headers=headers,
        )
        assert polled.status_code == 200, polled.text
        status = polled.json()
        if status["status"] in ("done", "failed"):
            break
    assert status is not None and status["status"] == "done", status
    sheets = status["sheets"]
    assert sheets["suppliers"]["inserted"] == 2
    assert sheets["items"]["inserted"] == 2
    assert sheets["menu"]["inserted"] == 2
    assert sheets["recipes"]["inserted"] == 2
    assert sheets["sales"]["inserted"] == 2
    assert sheets["receiving"]["inserted"] == 1

    dishes = db_session.query(models.MenuItem).filter_by(restaurant_id=restaurant_id).all()
    by_name = {dish.name: dish for dish in dishes}
    som = by_name["Som tum (Papaya salad) — Plate"]
    assert som.price == 80000  # cents
    assert som.category == "Thai fusion"
    papaya = db_session.query(models.InventoryItem).filter_by(
        restaurant_id=restaurant_id, item_name="Green papaya"
    ).one()
    assert papaya.quantity == 80
    assert papaya.unit == "g"
    assert papaya.cost_per_unit_cents == 14  # 0.14 KES
    assert papaya.buying_unit == "kg"
    assert papaya.default_supplier_id is not None
    assert db_session.query(models.MenuIngredient).filter_by(menu_item_id=som.id).count() == 1
    orders = db_session.query(models.Order).filter_by(restaurant_id=restaurant_id).all()
    assert len(orders) == 2
    assert all(order.is_paid and order.status == models.OrderStatus.SERVED for order in orders)
    tickets = {order.notes.split(" · ")[0]: order for order in orders}
    assert tickets["T-260901-0001"].total == 160000
    assert tickets["T-260901-0001"].payment_method == models.PaymentMethod.MPESA
    caprioska = tickets["T-260901-0002"]
    # one paid line and one free line
    lines = db_session.query(models.OrderItem).filter_by(order_id=caprioska.id).all()
    assert sorted((line.quantity, line.unit_price) for line in lines) == [(1, 0), (1, 90000)]
    assert db_session.query(models.DeliveryReceipt).filter_by(restaurant_id=restaurant_id).count() == 1

    # Idempotent, and Eleven is untouched.
    again = client.post(
        f"/api/v1/admin/platform/restaurants/{restaurant_id}/import/confirm",
        headers=headers,
        files={"file": ("aviary.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert again.status_code == 202, again.text
    again_id = again.json()["job_id"]
    again_status = None
    for _ in range(120):
        polled = client.get(
            f"/api/v1/admin/platform/restaurants/{restaurant_id}/import/jobs/{again_id}",
            headers=headers,
        )
        again_status = polled.json()
        if again_status["status"] in ("done", "failed"):
            break
    assert again_status is not None and again_status["status"] == "done"
    again_sheets = again_status["sheets"]
    assert again_sheets["menu"]["inserted"] == 0
    assert again_sheets["sales"]["skipped"] == 2
    assert db_session.query(models.Order).filter_by(restaurant_id=restaurant_id).count() == 2
    assert (
        db_session.query(models.InventoryItem)
        .filter(models.InventoryItem.restaurant_id == eleven_r.id)
        .count()
        == eleven_item_count
    )
    assert db_session.query(models.Order).filter_by(restaurant_id=eleven_r.id).count() == 0


def test_real_aviary_workbook_parses_without_row_errors():
    path = Path("/workspace/demo-aviary/aviary.xlsx")
    if not path.exists():
        return
    parsed = parse_xlsx(path.read_bytes())
    assert parsed.format == "operations"
    assert parsed.restaurant_name == "Aviary"
    assert not parsed.errors(), [ (row.sheet, row.row_number, row.message) for row in parsed.errors()[:20] ]
    skipped_menu = [row for row in parsed.rows if row.sheet == "menu" and row.status == "skipped"]
    assert [row.values["dish_name"] for row in skipped_menu] == ["Heineken zero — Single"]
    assert len(parsed.ready("menu")) == 423
    assert len(parsed.ready("suppliers")) == 9
    assert len(parsed.ready("items")) == 341
    assert len(parsed.ready("recipes")) >= 1000
    assert len(parsed.ready("sales")) >= 200
    assert len(parsed.ready("receiving")) >= 300
