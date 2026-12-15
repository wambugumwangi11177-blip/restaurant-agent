"use strict";
const $ = (s) => document.querySelector(s),
  app = $("article"),
  modal = $("dialog"),
  pane = $("section");
const fmt = (v, k = 2) =>
    (+v).toLocaleString("en-KE", { maximumFractionDigits: k }),
  kes = (v) =>
    "KES " +
    (+v).toLocaleString("en-KE", {
      minimumFractionDigits: Number.isInteger(+v) ? 0 : 2,
      maximumFractionDigits: 2,
    }),
  pct = (x) => fmt(100 * x, 1) + "%",
  dt = (d) =>
    new Date(d + "T12:00:00Z").toLocaleDateString("en-GB", {
      day: "numeric",
      month: "short",
      timeZone: "UTC",
    }),
  sum = (a, k) => a.reduce((v, x) => v + Number(x[k]), 0),
  tone = (v) => (v < 0 ? "down" : "up"),
  group = (a, k) =>
    Object.fromEntries(
      [...new Set(a.map((x) => x[k]))].map((v) => [
        v,
        a.filter((x) => x[k] === v),
      ]),
    ),
  index = (a, k) => Object.fromEntries(a.map((x) => [x[k], x]));
let D,
  M,
  I,
  S,
  period = 0,
  day = 59,
  view = "Home",
  filter = "Top up",
  sku,
  question = 0;
const defaults = { buffer: 3, margin: 65, par: {} };
let prefs = structuredClone(defaults);
try {
  const saved = JSON.parse(localStorage.getItem("aviary-v1"));
  if (
    saved &&
    Number.isInteger(saved.buffer) &&
    saved.buffer >= 0 &&
    saved.buffer <= 30 &&
    Number.isInteger(saved.margin) &&
    saved.margin >= 1 &&
    saved.margin <= 99 &&
    saved.par &&
    typeof saved.par === "object" &&
    Object.values(saved.par).every(
      (v) => Number.isFinite(v) && v >= 0 && v <= 1e7,
    )
  )
    prefs = saved;
} catch {}
function save() {
  try {
    localStorage.setItem("aviary-v1", JSON.stringify(prefs));
  } catch {}
}
const pages = ["Home", "Money", "Ask OS", "Stock", "More"],
  icons = [
    "M3 10 12 3 21 10V21H15V14H9V21H3Z",
    "M3 6H21V20H3ZM3 6 17 3V6M21 11H14V15H21",
    "M4 4H20V17H11L5 21V17H4ZM8 9H16M8 13H13",
    "M3 7 12 2 21 7V17L12 22 3 17ZM3 7 12 12 21 7M12 12V22",
    "M4 12h1m6 0h1m6 0h1",
  ];
const attr = (k, v) => "data-" + k + '="' + v + '"',
  btn = (k, v, t, c = "") =>
    "<button " + attr(k, v) + ' class="' + c + '">' + t + "</button>",
  go = (k, t = k) => btn("go", k, t),
  link = (k, t) => btn("go", k, t + " →", "link"),
  tag = (t) => '<div class="tag">' + t + "</div>",
  title = (t) => "<h2>" + t + "</h2>",
  p = (t) => "<p>" + t + "</p>",
  wrap =
    (k) =>
    (...a) =>
      '<div class="' + k + '">' + a.join("") + "</div>",
  box = wrap("card"),
  hero = wrap("card hero"),
  stack = wrap("stack"),
  stats = wrap("stats"),
  grid = wrap("grid"),
  chips = wrap("chips"),
  card = (a, b, c, cl = "") =>
    box(
      "<h3>" +
        a +
        '</h3><div class="value ' +
        cl +
        '">' +
        b +
        "</div><small>" +
        c +
        "</small>",
    ),
  row = (a, b, c = "", d = "", cls = "", action = "") =>
    "<" +
    (action ? "button " + action : "div") +
    ' class="row"><span>' +
    a +
    "<small>" +
    c +
    '</small></span><span class="' +
    cls +
    '">' +
    b +
    "<small>" +
    d +
    "</small></span></" +
    (action ? "button" : "div") +
    ">",
  lead = (a, b, c = "") =>
    wrap("lead flex")("<div><h1>" + a + "</h1>" + p(b) + "</div>", c),
  details = (t, b) =>
    "<details><summary>" + t + "</summary>" + b + "</details>",
  tabs = () =>
    wrap("tabs")(
      ...["60 days", "Sep", "Oct"].map((x, i) =>
        btn("period", i, x, period === i ? "active" : ""),
      ),
    ),
  days = () => D.days.slice(period === 2 ? 30 : 0, period === 1 ? 30 : 60),
  range = (x) =>
    !period || x.service_date.slice(5, 7) === (period === 1 ? "09" : "10"),
  span = () => dt(days()[0].day) + " – " + dt(days().at(-1).day) + " 2026",
  jump = (k, t, h = "") => row(t, "›", h, "", "up", attr("go", k));
function chart(a, f = false) {
  let key = f ? "predicted_revenue" : "sales",
    max = Math.max(...a.map((x) => x[key])),
    date = (x) => dt(x.date || x.day);
  return (
    '<div class="plot">' +
    a
      .map((x, j) => {
        let i = f ? j : D.days.indexOf(x),
          label = date(x) + " · " + kes(x[key]),
          h = (100 * x[key]) / max;
        return (
          "<button " +
          attr(f ? "future" : "day", i) +
          ' title="' +
          label +
          '" aria-label="' +
          label +
          '" class="' +
          (!f && day === i ? "selected" : "") +
          '"><svg viewBox="0 0 10 100" preserveAspectRatio="none" class="' +
          (x.net < 0 ? "loss" : "") +
          '"><rect x="0" y="' +
          (100 - h) +
          '" width="10" height="' +
          h +
          '" rx="2"/></svg></button>'
        );
      })
      .join("") +
    "</div>" +
    wrap("flex axis")(
      date(a[0]),
      "<span>" + date(a[Math.floor(a.length / 2)]) + "</span>",
      date(a.at(-1)),
    )
  );
}
function statement(a) {
  let g = (k) => sum(a, k);
  return (
    row("Till sales", kes(g("sales"))) +
    row("Reserve", fmt(g("reserve")), "15% illustrative assumption") +
    row("Ingredients sold", fmt(g("food"))) +
    row("Promos & staff meals", fmt(g("promo") + g("staff"))) +
    row("Discards & spoilage", fmt(g("waste") + g("spoil"))) +
    row("Packaging & payment fees", fmt(g("fees"))) +
    row("Operating expenses", fmt(g("overhead")), "Includes payroll and rent") +
    row(
      "<b>Operating result</b>",
      kes(g("net")),
      "",
      pct(g("net") / g("sales")) + " of sales",
      tone(g("net")),
    )
  );
}
function batch(b) {
  return (
    row(
      "Full batch cost",
      kes(b.ingredient_cost_kes),
      b.batch_id,
      b.units_prepared + " prepared",
    ) +
    p(
      "Includes free and unsold portions. Each row shows the amount issued and its cost.",
    ) +
    D.ingredient_handovers
      .filter((t) => t.batch_id === b.batch_id)
      .map((t) => {
        let i = I[t.ingredient_id];
        return row(
          i.ingredient,
          kes(t.issued_food_kes),
          t.invoice_or_water_bill,
          t.raw_issued_qty
            ? fmt(t.raw_issued_qty) + " " + i.recipe_unit
            : "Direct use",
        );
      })
      .join("") +
    btn("sku", b.sku, "Recipe & price →", "link")
  );
}
function daily() {
  let x = D.days[day],
    lines = D.till_lines.filter((l) => l.service_date === x.day);
  return (
    tag(dt(x.day) + " · " + x.tickets + " tickets") +
    title("Daily statement") +
    statement([x]) +
    p("Open a till line to trace its batch back to the supplier invoice.") +
    lines
      .map((l) =>
        details(
          l.time_eat +
            " · " +
            M[l.sku].offering +
            " · " +
            kes(l.gross_till_kes),
          p(l.ticket_id + " · " + l.tender + " · " + l.channel) +
            row("Paid / free", l.paid_units + " / " + l.free_units) +
            batch(D.production_batches.find((b) => b.batch_id === l.batch_id)),
        ),
      )
      .join("")
  );
}
function payments() {
  let l = D.till_lines.filter(range);
  return Object.entries(group(l, "tender"))
    .map(([n, a]) =>
      row(
        n,
        kes(sum(a, "gross_till_kes")),
        "",
        pct(sum(a, "gross_till_kes") / sum(l, "gross_till_kes")),
      ),
    )
    .join("");
}
function home() {
  let a = days(),
    net = sum(a, "net"),
    sales = sum(a, "sales"),
    n = sum(a, "tickets"),
    x = D.days[day],
    best = [...a].sort((x, y) => y.sales - x.sales)[0],
    sep = D.days.slice(0, 30),
    oct = D.days.slice(30);
  return (
    lead("The owner’s view", span(), tabs()) +
    stats(
      card(
        "Till sales",
        kes(sales),
        n + " tickets · " + kes(sales / n) + " average",
      ),
      card(
        net < 0 ? "Operating loss" : "Operating profit",
        kes(Math.abs(net)),
        pct(net / sales) + " operating margin",
        tone(net),
      ),
      card(
        "Profitable days",
        a.filter((x) => x.net > 0).length + " / " + a.length,
        "After all modelled costs",
      ),
    ) +
    grid(
      stack(
        box(
          title("Daily sales"),
          p("Coral marks a loss. Pick a day, then open its statement."),
          chart(a),
          wrap("detail")(
            row(
              dt(x.day) + " · " + x.tickets + " tickets",
              kes(x.sales),
              "View statement ›",
              "Result " + kes(x.net),
              tone(x.net),
              attr("inspect", day),
            ),
          ),
        ),
        box(
          title("How customers paid"),
          payments(),
          link("Money", "See the cost breakdown"),
        ),
      ),
      stack(
        hero(
          tag("Month to month"),
          title(
            "Sales fell " +
              pct(1 - sum(oct, "sales") / sum(sep, "sales")) +
              " in October",
          ),
          p(
            "September earned " +
              kes(sum(sep, "net")) +
              ". October lost " +
              kes(-sum(oct, "net")) +
              ". Both periods cover 30 trading days.",
          ),
          link("Money", "Compare costs"),
        ),
        box(
          title("Before the next shift"),
          jump(
            "Stock",
            shopping().length + " items below target",
            "At the 30 Oct close",
          ),
          row(
            "Best sales day",
            dt(best.day),
            kes(best.sales),
            "View tickets ›",
            "",
            'data-inspect="' + D.days.indexOf(best) + '"',
          ),
          jump(
            "Forecast",
            "Plan next week",
            kes(sum(D.forecast, "predicted_revenue")) + " expected sales",
          ),
          jump("Prep", "Check the prep list"),
        ),
      ),
    )
  );
}
function money() {
  let a = days(),
    ex = group(D.expenses.filter(range), "category"),
    tot = Object.entries(ex)
      .map(([k, v]) => [k, sum(v, "expense_kes")])
      .sort((a, b) => b[1] - a[1]);
  return (
    lead("Money", span(), tabs()) +
    chips(
      go("Pricing", "Menu prices"),
      go("Forecast", "Sales outlook"),
      go("Suppliers", "Supplier bills"),
      go("Waste", "Waste & giveaways"),
    ) +
    grid(
      stack(
        box(
          title("Profit and loss"),
          statement(a),
          p("Before financing and income tax."),
        ),
        box(title("Payment mix"), payments()),
      ),
      stack(
        hero(
          tag("Menu performance"),
          title("What each dish keeps"),
          p(
            "Compare printed prices with ingredient costs and test a new price.",
          ),
          link("Pricing", "Explore all " + D.menu.length + " offerings"),
        ),
        box(
          title("Where overhead goes"),
          tot
            .slice(0, 5)
            .map(
              ([k, v]) =>
                row(k, kes(v)) +
                '<meter aria-label="' +
                k +
                '" value="' +
                v / sum(a, "overhead") +
                '"></meter>',
            )
            .join(""),
          details(
            "Remaining costs",
            tot
              .slice(5)
              .map(([k, v]) => row(k, kes(v)))
              .join(""),
          ),
        ),
      ),
    )
  );
}
const search = (label) =>
  '<input type="search" aria-label="' +
  label +
  '" placeholder="' +
  label +
  '…" id="query"><div id="matches"></div>';
function pricing() {
  return (
    lead("Menu prices", "All 60 days · Select an offering to test its price.") +
    grid(
      box(title("Menu & recipes"), search("Search dishes, drinks or SKU")),
      hero(
        title("Top earners"),
        p(
          "Sales less actual batch costs, including free and discarded portions. Overhead and fees are excluded.",
        ),
        D.menu
          .filter((m) => m.sold)
          .sort((a, b) => b.gross - b.cost - (a.gross - a.cost))
          .slice(0, 6)
          .map((m) =>
            row(
              m.offering,
              kes(m.gross - m.cost),
              m.sold + " sold",
              "View ›",
              "up",
              attr("sku", m.sku),
            ),
          )
          .join(""),
        link("Settings", "Change the target margin"),
      ),
    )
  );
}
function recipe() {
  let m = M[sku],
    c = +m.standard_food_kes,
    price = +m.menu_price_kes;
  return (
    tag(m.source_doc + " · p. " + m.source_page + " · " + sku) +
    title(m.offering) +
    row("Printed price", price ? kes(price) : "Unpriced") +
    row("Standard recipe", kes(c)) +
    row("60-day till sales", kes(m.gross), m.sold + " paid units") +
    row("All batch costs", kes(m.cost), "Includes unsold portions") +
    (m.margin != null
      ? row(
          "October contribution",
          kes(m.contribution),
          "Paid units at standard cost",
          m.margin + "% margin",
        )
      : "") +
    p(
      m.suggestion
        ? "Suggested price " + kes(m.suggestion)
        : "No automatic price change suggested.",
    ) +
    '<h3>Try a price</h3><label>Price in KES<input type="number" id="price" min="1" max="1000000" value="' +
    price +
    '"></label><div id="outcome"></div>' +
    p(
      "Tests the price against standard ingredients only. Your menu stays unchanged.",
    ) +
    "<h3>Recipe for one order</h3>" +
    D.recipes
      .filter((r) => r.sku === sku)
      .map((r) =>
        row(
          I[r.ingredient_id].ingredient,
          fmt(r.standard_prepared_qty) + " " + r.unit,
          "Before prep",
          fmt(r.standard_raw_qty) + " " + r.unit,
        ),
      )
      .join("")
  );
}
function priceCheck() {
  let v = +$("#price").value,
    c = +M[sku].standard_food_kes;
  $("#outcome").innerHTML =
    v > 0 && v <= 1000000
      ? row(
          "Left per order",
          kes(v - c),
          "Ingredient margin",
          pct(1 - c / v),
          tone(1 - c / v - prefs.margin / 100),
        ) +
        p(
          "At a " +
            prefs.margin +
            "% target, the minimum whole-shilling price is " +
            kes(Math.ceil(c / (1 - prefs.margin / 100))) +
            ".",
        )
      : p("Enter a positive price up to KES 1,000,000.");
}
const suggest = (x) =>
    prefs.buffer === 3
      ? x.target
      : Math.round(100 * x.rate * (x.cycle + prefs.buffer)) / 100,
  target = (x) => prefs.par[x.item_id] ?? suggest(x),
  shopping = () =>
    D.stock
      .filter((x) => x.qty < target(x))
      .sort((a, b) => (a.cover ?? Infinity) - (b.cover ?? Infinity));
function stockPage() {
  return (
    lead("Stock", "Closing count · 30 Oct 2026") +
    stats(
      card(
        "Stock on hand",
        kes(sum(D.stock, "worth")),
        D.stock.length + " tracked ingredients",
      ),
      card("Below target", shopping().length, "Check before ordering", "down"),
      card(
        "No recent use",
        D.stock.filter((x) => !x.rate).length,
        "No daily rate to project",
      ),
    ) +
    grid(
      box(
        title("What needs topping up?"),
        chips(
          ...["Top up", "All", "No usage"].map((x) =>
            btn("filter", x, x, filter === x ? "active" : ""),
          ),
        ),
        search("Search all ingredients or suppliers"),
      ),
      stack(
        hero(
          tag("Stock targets"),
          title("How much should I keep?"),
          p(
            "We use the last 7 days of consumption, or a 30-day average when the week is quiet. Cover the delivery cycle plus " +
              prefs.buffer +
              " spare days. Tap an ingredient to set your own target.",
          ),
          link("Settings", "Manage targets"),
        ),
        box(
          title("Next steps"),
          jump("Prep", "Plan the next shift", "Recent demand by dish"),
          jump(
            "Suppliers",
            "Review purchases",
            "Prices, quantities and unpaid bills",
          ),
          jump("Waste", "Review losses", "Kitchen and store"),
          jump("Handovers", "Check kitchen handovers"),
        ),
      ),
    )
  );
}
function matches() {
  let q = $("#query").value.trim().toLowerCase(),
    food = view === "Pricing";
  let a = food
    ? D.menu.filter((x) =>
        (x.offering + " " + x.section + " " + x.sku).toLowerCase().includes(q),
      )
    : q
      ? D.stock.filter((x) =>
          (x.ingredient + " " + x.supplier).toLowerCase().includes(q),
        )
      : filter === "Top up"
        ? shopping()
        : filter === "All"
          ? D.stock
          : D.stock.filter((x) => !x.rate);
  $("#matches").innerHTML =
    "<small>" +
    a.length +
    " results</small>" +
    a
      .map((x) =>
        food
          ? row(
              x.offering,
              x.menu_price_kes ? kes(x.menu_price_kes) : "Unpriced",
              x.sold + " sold · " + x.section,
              "Recipe ›",
              "",
              attr("sku", x.sku),
            )
          : row(
              x.ingredient,
              fmt(x.qty) + " " + x.recipe_unit,
              x.cover == null
                ? "No usage estimate"
                : fmt(x.cover) + " days left",
              "Target " + fmt(target(x)) + " ›",
              x.qty < target(x) ? "down" : "",
              attr("item", x.item_id),
            ),
      )
      .join("");
}
function stockDetail(id) {
  let x = S[id],
    u = " " + x.recipe_unit,
    short = Math.max(0, target(x) - x.qty),
    step = +x.order_increment;
  let order = step
    ? Math.ceil(short / (x.base_per_buy_unit * step)) * step
    : short / x.base_per_buy_unit;
  return (
    tag(x.supplier) +
    title(x.ingredient) +
    row("On hand", fmt(x.qty) + u, "Stock value", kes(x.worth)) +
    row(
      "Used per day",
      fmt(x.rate) + u,
      "Estimated time left",
      x.cover == null ? "No estimate" : fmt(x.cover) + " days",
    ) +
    row(
      "Suggested target",
      fmt(suggest(x)) + u,
      x.cycle + " days between deliveries + " + prefs.buffer + " spare days",
    ) +
    row(
      "Current target",
      fmt(target(x)) + u,
      short ? "Order to the next pack size" : "No top-up needed",
      short ? fmt(order) + " " + x.buy_unit : "",
      short ? "down" : "up",
    ) +
    "<label>Set your own target (" +
    x.recipe_unit +
    ')<input id="par" type="number" required min="0" step="any" max="10000000" value="' +
    target(x) +
    '"></label>' +
    chips(btn("set", id, "Save target"), btn("auto", id, "Use suggestion")) +
    p("Changes only affect this browser.") +
    "<h3>Supplier price history</h3>" +
    (D.receiving
      .filter((r) => r.ingredient_id === id)
      .reverse()
      .map((r) =>
        row(
          dt(r.received_date),
          kes(r.supplier_price_kes) + " / " + x.buy_unit,
          r.supplier_invoice_id,
          fmt(r.accepted_qty) + " accepted",
        ),
      )
      .join("") || p("No deliveries in this period."))
  );
}
function forecast() {
  let a = D.forecast,
    top = [...a].sort((x, y) => y.predicted_revenue - x.predicted_revenue)[0];
  return (
    lead("Next week", "31 Oct – 6 Nov 2026 · After the last trading day") +
    grid(
      box(
        tag("Expected sales"),
        title(kes(sum(a, "predicted_revenue"))),
        chart(a, true),
        p(
          "Tap a bar to see the range. Estimates use weekday averages adjusted for recent changes in weekly sales.",
        ),
      ),
      hero(
        title("Busiest day expected"),
        p(
          top.day +
            " leads at " +
            kes(top.predicted_revenue) +
            ". Check bookings before increasing prep.",
        ),
        a
          .map((x, i) =>
            row(
              dt(x.date) + " · " + x.day,
              kes(x.predicted_revenue),
              "",
              "Range ›",
              x === top ? "up" : "",
              attr("future", i),
            ),
          )
          .join(""),
        link("Prep", "Check prep quantities"),
      ),
    )
  );
}
function prep() {
  let sat = (x) => new Date(x + "T12:00Z").getUTCDay() === 6,
    z = group(
      D.till_lines.filter((x) => sat(x.service_date)),
      "sku",
    ),
    n = D.days.filter((x) => sat(x.day)).length;
  let a = Object.entries(z)
    .map(([k, v]) => [k, sum(v, "paid_units") + sum(v, "free_units")])
    .sort((a, b) => b[1] - a[1]);
  return (
    lead("Saturday prep", "31 Oct · Based on " + n + " earlier Saturdays") +
    grid(
      box(
        title("Most requested on Saturdays"),
        p(
          "Units served include free items. Prepare occasional orders on demand.",
        ),
        a
          .map(([k, v]) =>
            row(
              M[k].offering,
              fmt(v / n) + " per Saturday",
              v + " served",
              "Recipe ›",
              "",
              attr("sku", k),
            ),
          )
          .join(""),
      ),
      hero(
        title("Before you prep"),
        p("Demand is sparse. Check bookings and stock before making batches."),
        link("Stock", "Check ingredients"),
      ),
    )
  );
}
function suppliers() {
  let a = D.supplier_invoices,
    open = a.filter((x) => +x.open_payable_kes > 0);
  return (
    lead("Supplier bills", "60 days · As of 30 October") +
    stats(
      card(
        "Accepted deliveries",
        kes(sum(a, "accepted_value_kes")),
        a.length + " invoices",
      ),
      card("Paid", kes(sum(a, "paid_kes")), "Within the period"),
      card(
        "Still owed",
        kes(sum(open, "open_payable_kes")),
        open.length + " unpaid bills",
        "down",
      ),
    ) +
    grid(
      box(
        title("Outstanding bills"),
        open
          .sort((a, b) => a.due_date.localeCompare(b.due_date))
          .map((i) =>
            row(
              i.supplier,
              kes(i.open_payable_kes),
              i.invoice_id,
              "Due " + dt(i.due_date),
            ),
          )
          .join(""),
      ),
      box(
        title("Delivery history"),
        Object.entries(group(a, "supplier"))
          .map(([k, v]) =>
            details(
              k + " · " + kes(sum(v, "accepted_value_kes")),
              v
                .map((i) =>
                  details(
                    dt(i.invoice_date) +
                      " · " +
                      i.invoice_id +
                      " · " +
                      kes(i.accepted_value_kes),
                    D.receiving
                      .filter((r) => r.supplier_invoice_id === i.invoice_id)
                      .map((r) =>
                        row(
                          I[r.ingredient_id].ingredient,
                          fmt(r.accepted_qty) +
                            " " +
                            I[r.ingredient_id].buy_unit,
                          "Accepted",
                          fmt(r.rejected_qty) + " rejected",
                        ),
                      )
                      .join(""),
                  ),
                )
                .join(""),
            ),
          )
          .join(""),
      ),
    )
  );
}
function handovers() {
  let a = D.production_batches.filter(
    (b) => b.service_date === D.days[day].day,
  );
  return (
    lead("Kitchen handovers", "Select a day to follow stock into each batch.") +
    box(
      '<select aria-label="Trading day" id="date">' +
        D.days
          .map(
            (d, i) =>
              '<option value="' +
              i +
              '" ' +
              (i === day ? "selected" : "") +
              ">" +
              dt(d.day) +
              "</option>",
          )
          .join("") +
        "</select>",
      a
        .map((b) =>
          details(
            M[b.sku].offering + " · " + b.units_prepared + " prepared",
            batch(b) +
              title("Received after trim") +
              D.ingredient_handovers
                .filter((t) => t.batch_id === b.batch_id)
                .map((t) =>
                  row(
                    I[t.ingredient_id].ingredient,
                    fmt(t.received_by_station_qty) +
                      " " +
                      I[t.ingredient_id].recipe_unit,
                    "Trim",
                    fmt(t.prep_trim_qty) + " " + I[t.ingredient_id].recipe_unit,
                  ),
                )
                .join(""),
          ),
        )
        .join(""),
    )
  );
}
function waste() {
  let a = days(),
    b = D.production_batches.filter(range);
  return (
    lead("Waste & giveaways", span(), tabs()) +
    grid(
      box(
        title("Where the cost went"),
        row(
          "Discarded portions",
          kes(sum(a, "waste")),
          sum(b, "discarded_units") + " portions",
        ),
        row("Store spoilage", kes(sum(a, "spoil"))),
        row(
          "Staff meals",
          kes(sum(a, "staff")),
          sum(b, "staff_units") + " portions",
        ),
        row(
          "Promotions",
          kes(sum(a, "promo")),
          sum(b, "free_units") + " free items",
        ),
        p(
          "Staff meals and promotions are intentional costs. They’re shown separately from waste.",
        ),
      ),
      box(
        title("Discarded in the kitchen"),
        b
          .filter((x) => +x.discarded_units)
          .map((x) =>
            row(
              M[x.sku].offering,
              kes(x.discard_food_kes),
              dt(x.service_date),
              "Recipe ›",
              "",
              attr("sku", x.sku),
            ),
          )
          .join(""),
      ),
    )
  );
}
function settings() {
  return (
    lead("Settings", "Aviary · Owner demo") +
    grid(
      box(
        title("Stock and pricing"),
        '<label>Extra stock coverage in days<input type="number" required value="' +
          prefs.buffer +
          '" min="0" max="30" id="buffer"></label>',
        p(
          "Start with 3 days. Lower it for short-lived ingredients or raise it if deliveries often slip. Individual targets take priority.",
        ),
        '<label>Target ingredient margin (%)<input type="number" required id="margin" min="1" max="99" value="' +
          prefs.margin +
          '"></label>',
        p(
          "A 65% target leaves 35% of the selling price for ingredients, before overhead and charges.",
        ),
        chips(btn("save", 1, "Save settings"), btn("reset", 1, "Reset demo")),
        '<p id="saved" role="status"></p>',
        link("Stock", "Set individual stock targets"),
      ),
      box(
        title("How this demo works"),
        row("Restaurant", "Aviary", "Nairobi", "KES"),
        row(
          "Sales history",
          "60 days",
          "Original dates",
          sum(D.days, "tickets") + " tickets",
        ),
        row("Source", "CSV pack", "Synthetic data", "Read-only"),
        row("OpenRouter", "Offline", "Ask OS uses calculations"),
        p(
          "Settings stay in this browser. Reset restores the defaults. No orders, messages or payments leave this demo.",
        ),
        Object.entries(prefs.par)
          .filter(([id]) => S[id])
          .map(([id, v]) =>
            row(
              S[id].ingredient,
              fmt(v) + " " + S[id].recipe_unit,
              "Custom target",
              "Edit ›",
              "",
              attr("item", id),
            ),
          )
          .join(""),
      ),
    )
  );
}
function askPage() {
  let a = shopping(),
    b = D.days.slice(30),
    top = [...D.forecast].sort(
      (x, y) => y.predicted_revenue - x.predicted_revenue,
    )[0];
  let qs = [
    [
      "Why did we lose money?",
      "Across 60 days, costs and the reserve totalled " +
        kes(sum(D.days, "sales") - sum(D.days, "net")) +
        " against " +
        kes(sum(D.days, "sales")) +
        " in sales. October alone lost " +
        kes(-sum(b, "net")) +
        ".",
      "Money",
    ],
    [
      "What should I buy?",
      a.length
        ? a.length +
          " ingredients are below target. Start with " +
          a[0].ingredient +
          " at " +
          fmt(a[0].qty) +
          " " +
          a[0].recipe_unit +
          " on hand."
        : "No ingredients are below your targets.",
      "Stock",
    ],
    [
      "Which day looks busiest?",
      top.day +
        " " +
        dt(top.date) +
        " is estimated at " +
        kes(top.predicted_revenue) +
        ". Review the range before you order.",
      "Forecast",
    ],
    [
      "What did we waste?",
      "Discarded portions and spoiled inventory cost " +
        kes(sum(D.days, "waste") + sum(D.days, "spoil")) +
        " over 60 days. Staff meals and promotions are separate.",
      "Waste",
    ],
  ];
  let x = qs[question];
  return (
    lead("Ask OS", "Guided answers from the records · Live AI offline") +
    grid(
      box(
        qs
          .map(([q], i) =>
            row(q, "›", "", "", i === question ? "up" : "", attr("ask", i)),
          )
          .join(""),
      ),
      hero(
        tag("Aviary records"),
        title(x[0]),
        p(x[1]),
        link(x[2], "Check the figures"),
      ),
    )
  );
}
function more() {
  return (
    lead("More", "Restaurant operations") +
    grid(
      box(
        title("Run the shift"),
        jump("Prep", "Saturday prep"),
        jump("Handovers", "Kitchen handovers"),
        jump("Suppliers", "Bills & deliveries"),
        jump("Waste", "Waste & giveaways"),
        jump("Forecast", "Sales outlook"),
      ),
      box(
        title("Manage Aviary"),
        jump("Pricing", "Recipes & prices"),
        jump("Settings", "Settings & stock targets"),
        jump("Money", "Operating statement"),
        jump("Stock", "Ingredients"),
      ),
    )
  );
}
function render() {
  let f = {
    Home: home,
    Money: money,
    "Ask OS": askPage,
    Stock: stockPage,
    More: more,
    Pricing: pricing,
    Settings: settings,
    Suppliers: suppliers,
    Waste: waste,
    Forecast: forecast,
    Prep: prep,
    Handovers: handovers,
  };
  $("nav").innerHTML = pages
    .map((x, i) =>
      btn(
        "go",
        x,
        '<svg viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' +
          icons[i] +
          '"/></svg>' +
          x,
        (pages.includes(view) ? view : "More") === x ? "active" : "",
      ),
    )
    .join("");
  app.innerHTML = f[view]();
  if ($("#query")) matches();
}
function openPane(html) {
  pane.innerHTML = html;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
}
document.oninput = (e) => {
  if (e.target.id === "query") matches();
  if (e.target.id === "price") priceCheck();
};
document.onchange = (e) => {
  if (e.target.id === "date") {
    day = +e.target.value;
    period = 0;
    render();
  }
};
document.onclick = (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  let d = b.dataset;
  if (d.go) {
    if (view === "Ask OS") period = 0;
    view = d.go;
    render();
    scrollTo(0, 0);
    return;
  }
  if (d.sku) {
    sku = d.sku;
    openPane(recipe());
    priceCheck();
    return;
  }
  if (d.item) {
    openPane(stockDetail(d.item));
    return;
  }
  if (d.inspect != null) {
    day = +d.inspect;
    render();
    openPane(daily());
    return;
  }
  if (d.future != null) {
    let x = D.forecast[d.future];
    openPane(
      title(x.day + " · " + dt(x.date)) +
        row("Expected sales", kes(x.predicted_revenue)) +
        p(
          "Illustrative range " +
            kes(x.confidence_low) +
            " – " +
            kes(x.confidence_high) +
            ". This reflects variation in earlier sales, not a guarantee.",
        ),
    );
    return;
  }
  if (d.set || d.auto) {
    if (d.set) {
      if (!$("#par").reportValidity()) return;
      prefs.par[d.set] = +$("#par").value;
    } else delete prefs.par[d.auto];
    save();
    modal.close();
    render();
    return;
  }
  if (d.save || d.reset) {
    if (d.reset) prefs = structuredClone(defaults);
    else {
      if (!["#buffer", "#margin"].every((k) => $(k).reportValidity())) return;
      prefs.buffer = +$("#buffer").value;
      prefs.margin = +$("#margin").value;
    }
    save();
    render();
    $("#saved").textContent = d.reset
      ? "Demo settings restored."
      : "Saved for this browser.";
    return;
  }
  if (d.period != null) {
    period = +d.period;
    day = period === 1 ? 29 : 59;
  } else if (d.day != null) day = +d.day;
  else if (d.filter) filter = d.filter;
  else if (d.ask != null) question = +d.ask;
  else return;
  render();
};
fetch("/aviary/data")
  .then((r) => {
    if (!r.ok) throw Error();
    return r.json();
  })
  .then((data) => {
    D = data;
    M = index(D.menu, "sku");
    I = index(D.ingredients, "item_id");
    S = index(D.stock, "item_id");
    render();
  })
  .catch(() => {
    app.innerHTML =
      title("Aviary couldn’t load its records.") +
      p("Refresh to retry. No values have been estimated.");
  });
