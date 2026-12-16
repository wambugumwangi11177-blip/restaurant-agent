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
const pages = [
    "Home",
    "Money",
    "Stock",
    "Prep",
    "More",
    "Orders",
    "Forecast",
    "Reports",
    "Ask OS",
    "Team",
    "Settings",
  ],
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
    lead("Sales detail", span(), tabs()) +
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
    lead("Full profit and loss", span(), tabs()) +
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
        link("Targets", "Change the target margin"),
      ),
    )
  );
}
function portionCheck(n) {
  const lines = D.recipes.filter((r) => r.sku === sku);
  if (!Number.isInteger(n) || n < 1 || n > 500)
    return p("Use 1 to 500 whole portions.");
  if (!lines.length) return p("No recipe quantities recorded.");
  const rows = lines.map((r) => {
    const x = S[r.ingredient_id],
      qty = +r.standard_raw_qty * n,
      known = x && x.recipe_unit === r.unit;
    const gap = known ? qty - x.qty : null;
    return row(
      I[r.ingredient_id].ingredient,
      fmt(qty) + " " + r.unit,
      fmt(+r.standard_prepared_qty * n) + " " + r.unit + " prepared",
      !known
        ? "Check count"
        : gap > 0
          ? fmt(gap) + " " + r.unit + " short"
          : "In stock",
      !known || gap > 0 ? "down" : "up",
    );
  });
  return (
    p("Raw amounts compared with closing stock for this dish alone.") +
    rows.join("") +
    link("Stock", "Review stock")
  );
}
const portionControl = () =>
  '<label>Plan portions<input id="portions" type="number" required min="1" max="500" step="1" value="1"></label><div id="portionList" aria-live="polite">' +
  portionCheck(1) +
  "</div>";
function recipe() {
  let m = M[sku],
    c = +m.standard_food_kes,
    price = +m.menu_price_kes;
  return (
    tag(m.source_doc + " · p. " + m.source_page + " · " + sku) +
    title(m.offering) +
    (view === "Prep" ? portionControl() : "") +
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
    (view === "Prep" ? "" : portionControl())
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
    chips(
      go("Orders", "Reorder list"),
      go("Checks", "Missing stock"),
      go("Usage", "Use trends"),
      go("Deliveries", "Supplier reliability"),
      go("Waste"),
    ) +
    wrap("overviewGap")(stockOverview()) +
    grid(
      box(
        title(
          ["Top up", "All", "No usage"].includes(filter)
            ? "Stock levels"
            : filter + " · Stock levels",
        ),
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
          link("Targets", "Manage targets"),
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
          : filter === "No usage"
            ? D.stock.filter((x) => !x.rate)
            : shopping().filter((x) => stockRisk(x) === filter);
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
          : inventoryLine(x),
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
      dailyRanges(a, top),
      hero(
        tag("Expected weekly sales"),
        '<div class="value">' + kes(sum(a, "predicted_revenue")) + "</div>",
        row(
          "Highest estimate",
          top.day,
          dt(top.date),
          kes(top.predicted_revenue),
          "up",
        ),
        p(
          "Check bookings before increasing prep. Estimates use weekday averages adjusted for recent sales.",
        ),
        link("Prep", "Check Saturday quantities"),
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
          "Units per Saturday, oldest to newest. Includes free items. Select a dish to check ingredients for any number of portions.",
        ),
        a
          .map(([k, v]) =>
            prepLine(
              k,
              v,
              D.days
                .filter((x) => sat(x.day))
                .map((x) => z[k].filter((t) => t.service_date === x.day)),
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
    lead("Targets", "Aviary · Owner demo") +
    grid(
      box(
        title("Stock and pricing"),
        field("goal", "Monthly sales target in KES", sim.goal, 1),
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
    lead(
      "Ask Aviary",
      "Answers calculated from 60 days of records · AI offline",
    ) +
    box(
      '<label>Try a dish, ingredient, cash, waste or profit<input id="askInput" maxlength="120" placeholder="What was October profit?"></label>',
      action("ask", "Find answer"),
      '<div id="reply" aria-live="polite"></div>',
    ) +
    "<br>" +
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
// Owner workflows. State is per browser and cannot change any restaurant data.
const seed = {
  goal: 208333,
  decisions: {},
  cash: {},
  notes: [],
  alerts: true,
  reminder: 2,
  schedule: {},
  limit: 48,
  daysOff: 6,
  permits: {},
  report: "Weekly",
  language: "English",
  counts: {},
};
let sim = structuredClone(seed),
  answer = "",
  scope = 59;
try {
  let s = JSON.parse(localStorage.getItem("aviary-owner-2"));
  if (s) sim = { ...sim, ...s };
} catch {}
function persist() {
  try {
    localStorage.setItem("aviary-owner-2", JSON.stringify(sim));
  } catch {}
}
function record(t) {
  sim.notes.unshift(t);
  sim.notes.length = Math.min(50, sim.notes.length);
  persist();
}
const escapeText = (v) =>
    String(v)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;"),
  today = () => D.days.at(-1),
  lines = (i) => D.till_lines.filter((l) => l.service_date === D.days[i].day),
  cash = (i) =>
    sum(
      lines(i).filter((x) => x.tender === "Cash"),
      "gross_till_kes",
    ),
  bills = () =>
    D.supplier_invoices
      .filter((x) => +x.open_payable_kes)
      .sort((a, b) => a.due_date.localeCompare(b.due_date)),
  due = () =>
    bills().filter(
      (x) =>
        Date.parse(x.due_date) - Date.parse(today().day) <=
        sim.reminder * 86400000,
    ),
  sub = (name, t) => lead(name, t),
  pad = wrap("stack"),
  mini = wrap("mini"),
  badge = wrap("badge"),
  daysMenu = () =>
    '<select id="scope" aria-label="Trading day">' +
    D.days
      .map(
        (x, i) =>
          '<option value="' +
          i +
          '" ' +
          (i === scope ? "selected" : "") +
          ">" +
          dt(x.day) +
          "</option>",
      )
      .reverse()
      .join("") +
    "</select>",
  field = (id, label, v, min = 0, max = 100000000, step = "any") =>
    "<label>" +
    label +
    '<input id="' +
    id +
    '" type="number" required min="' +
    min +
    '" max="' +
    max +
    '" step="' +
    step +
    '" value="' +
    Number(v) +
    '"></label>',
  action = (n, t) => btn("act", n, t, "primary"),
  bar = (amount, total) =>
    '<meter aria-label="Share" max="1" value="' +
    Math.min(1, amount / (total || 1)) +
    '"></meter>',
  empty = (t) => '<p class="quiet">' + t + "</p>",
  countBy = (rows, key) => new Set(rows.map((x) => x[key])).size;
function moneyChanges() {
  const groups = group(D.receiving, "ingredient_id");
  return Object.entries(groups)
    .filter(([k, v]) => v.length > 1)
    .map(([k, v]) => {
      let first = +v[0].supplier_price_kes,
        last = +v.at(-1).supplier_price_kes;
      return { k, first, last, delta: last / first - 1, rows: v };
    })
    .sort((a, b) => b.delta - a.delta);
}
function tasks() {
  let a = shopping(),
    u = due(),
    v = moneyChanges()[0],
    out = [];
  if (a.length)
    out.push([
      "order",
      "Review " + a.length + " stock top-ups",
      a[0].ingredient +
        " has " +
        fmt(a[0].qty) +
        " " +
        a[0].recipe_unit +
        " left. Review quantities by supplier.",
      "Orders",
    ]);
  if (u.length)
    out.push([
      "bills",
      "Review " + kes(sum(u, "open_payable_kes")) + " in bills",
      u.length +
        " due within " +
        sim.reminder +
        " days. First due " +
        dt(u[0].due_date) +
        ".",
      "Suppliers",
    ]);
  if (sim.cash[59] !== cash(59))
    out.push([
      "cash",
      "Check the cash drawer",
      sim.cash[59] == null
        ? kes(cash(59)) + " expected from cash sales."
        : kes(Math.abs(sim.cash[59] - cash(59))) + " difference to explain.",
      "Cash",
    ]);
  if (v && v.delta > 0.05)
    out.push([
      "price",
      "Check a supplier price",
      I[v.k].ingredient +
        " rose " +
        pct(v.delta) +
        " between the first and last delivery.",
      "Prices",
    ]);
  return out;
}
const pending = () => tasks().filter((x) => !sim.decisions[x[0]]),
  waiting = () =>
    tasks().filter((x) => sim.decisions[x[0]] === "Review with team"),
  taskRow = (x) => row(x[1], "›", x[2], "", "up", attr("task", x[0])),
  proof = (x) =>
    tag("Owner decision · Simulation") +
    title(x[1]) +
    p(x[2]) +
    link(x[3], "See the records") +
    p(
      "Save a decision on this device. No payment, order or message will be sent.",
    ) +
    chips(
      ...["Reviewed", "Review with team", "Reopen"].map((v, i) =>
        btn("resolve", x[0] + "-" + i, v),
      ),
    ) +
    (sim.decisions[x[0]] ? p("Status · " + sim.decisions[x[0]]) : "");
const toolNames = {
  Home: "Home",
  Money: "Money",
  Stock: "Stock",
  Prep: "Kitchen prep",
  Sales: "Sales & tickets",
  Statement: "Profit and loss",
  Orders: "Supplier orders",
  Pricing: "Recipes & pricing",
  Dishes: "Menu performance",
  Targets: "Stock and margin targets",
  Forecast: "Sales forecast",
  Reports: "Reports",
  Cash: "Cash drawer",
  Handovers: "Kitchen handovers",
  Bills: "Cash after bills",
  Prices: "Supplier prices",
  Usage: "Ingredient use",
  Checks: "Stock checks",
  Deliveries: "Supplier reliability",
  Suppliers: "Supplier invoices",
  Waste: "Waste",
  Activity: "Team activity",
  Team: "Team",
  Schedule: "Schedule",
  Alerts: "Alerts",
  Approvals: "Decisions",
  Settings: "Settings",
  More: "All tools",
  "Ask OS": "Ask Aviary",
  Staff: "Staff access",
  Restaurant: "Restaurant",
  Rules: "Rules",
  Language: "Language",
  Connections: "Connections",
  Notifications: "Notifications",
  "Report settings": "Report settings",
  Import: "Data import",
  Help: "Help",
  Till: "Till",
};
const glyph = (path) =>
  '<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' +
  path +
  '"/></svg>';
const findIcon = glyph("M18 10a8 8 0 1 1-16 0a8 8 0 1 1 16 0M16 16l6 6");
const bird =
  '<svg aria-hidden="true" width="34" height="35" viewBox="0 0 40 40" fill="currentColor"><path d="M2 6Q14 7 22 20Q24 9 34 12L40 16L32 16Q30 25 18 29L3 36L12 26Q19 24 23 22Q11 25 2 6"/><path d="M10 3Q24 5 22 16Z" opacity=".55"/></svg>';
let selectedDay = 59,
  periodOverride;
function trading() {
  const d = D.days[selectedDay],
    prior = D.days[selectedDay - 1],
    diff = d.sales - prior.sales;
  const a = D.days.slice(-7),
    max = Math.max(...a.map((x) => x.sales));
  return `<div class="tradeHead"><span>${selectedDay === 59 ? "Today's sales" : "Sales · " + dt(d.day)}</span><button data-inspect="${selectedDay}">View statement ↗</button></div>
 <div class="tradeBody"><div><div class="headline"><span>KES</span> ${fmt(d.sales)}</div>
 <div class="delta"><b class="${tone(diff)}">${diff >= 0 ? "↗" : "↘"} ${pct(Math.abs(diff / prior.sales))}</b> vs ${dt(prior.day)}</div>
 <small>${kes(prior.sales)} on ${dt(prior.day)}</small></div>
 <div class="trend">${a.map((x, i) => `<button data-trade="${53 + i}" aria-pressed="${selectedDay === i + 53}" aria-label="${dt(x.day)} sales ${kes(x.sales)}"><span>${fmt(x.sales, 0)}</span><svg viewBox="0 0 32 80" preserveAspectRatio="none"><rect x="1" width="30" height="${(78 * x.sales) / max}" y="${79 - (78 * x.sales) / max}" rx="4" fill="currentColor"/></svg>${["Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Fri"][i]}</button>`).join("")}</div></div>
 <div class="reading">${[
   ["Result", signedValue(d.net, 2), tone(d.net)],
   ["Tickets", d.tickets, ""],
   ["Cash due", fmt(cash(selectedDay)), ""],
 ]
   .map(
     ([k, v, c]) =>
       `<button data-${k === "Cash due" ? "drawer" : "inspect"}="${selectedDay}"><small>${k === "Cash due" ? "Cash expected" : k === "Result" ? "Operating result" : k}</small><b class="${c}">${v}</b></button>`,
   )
   .join("")}</div>`;
}
function shortage() {
  return shopping()
    .filter((x) => x.qty <= 0)
    .map((x) => {
      const step = +x.order_increment || 1 / x.base_per_buy_unit;
      const packs = Math.ceil(
        (target(x) - x.qty) / x.base_per_buy_unit / step - 1e-9,
      );
      const last = D.receiving
        .filter((r) => r.ingredient_id === x.item_id)
        .at(-1);
      return {
        ...x,
        step,
        packs,
        price: last ? step * Number(last.supplier_price_kes) : null,
      };
    });
}
const draftKey = (xs) => JSON.stringify(xs.map((x) => [x.item_id, x.packs]));
function urgent() {
  const xs = shortage(),
    suppliers = [...new Set(xs.map((x) => x.supplier))],
    saved = xs.length && sim.draft?.key === draftKey(xs);
  if (!xs.length)
    return box(
      title("Stock review"),
      p(shopping().length + " below target"),
      link("Orders", "Check quantities"),
    );
  const price = xs.every((x) => x.price !== null)
    ? xs.reduce((s, x) => s + x.price * x.packs, 0)
    : null;
  return `<div class="priority"><div class="flex"><span class="kicker">${saved ? "Draft saved" : "Before the next shift"}</span><strong>${xs.length} out of stock</strong></div>
 <h2>${saved ? "Review your draft" : "Restock " + xs.length + " items"}</h2><p>${suppliers.join(" · ")}</p>
 <div class="stockNames">${xs.map((x, i) => btn("item", x.item_id, "<span>" + x.ingredient + "</span><b>" + (saved ? Number(sim.draft.counts[i]) : x.packs) + " × " + fmt(x.step * +x.base_per_buy_unit) + " " + x.recipe_unit + "</b>")).join("")}</div>
 <div class="flex"><div><small>${saved ? "Draft estimate" : "Suggested total"}</small><b>${price == null ? "Check prices" : kes(saved ? sim.draft.total : price)}</b></div>
 ${btn("draft", "open", saved ? "View draft →" : "Review order →", "primary")}</div></div>`;
}
function draftSheet() {
  const xs = shortage(),
    saved = sim.draft?.key === draftKey(xs) ? sim.draft : null;
  openPane(
    tag("Demo · Nothing is sent") +
      title("Restock essentials") +
      p(
        "Rounded up to full packs using your stock targets and last purchase prices.",
      ) +
      xs
        .map(
          (x, i) =>
            `<div class="draftLine"><div><b>${x.ingredient}</b><small>${x.supplier} · ${x.cycle}-day cycle</small><small>Target ${fmt(target(x))} ${x.recipe_unit} · ${fmt(x.step * x.base_per_buy_unit)} ${x.recipe_unit} per pack</small><small>${x.price == null ? "Missing price" : kes(x.price) + " per pack"}</small></div><label>Packs<input min="0" max="999" step="1" required type="number" aria-label="${escapeText(x.ingredient)} packs" data-pack="${i}" value="${saved?.counts[i] ?? x.packs}"></label></div>`,
        )
        .join("") +
      '<div id="draftTotal" aria-live="polite"></div>' +
      chips(
        btn("draft", "save", "Save draft", "primary"),
        btn("draft", "reset", "Reset quantities"),
        go("Orders", "All shortages"),
      ) +
      p("Saved in this browser only. No orders or stock counts change."),
  );
  draftTotal();
}
function draftTotal(saveDraft = false) {
  const xs = shortage(),
    fields = [...pane.querySelectorAll("[data-pack]")],
    counts = fields.map((e) => e.valueAsNumber);
  const enabled =
    fields.every((e) => e.validity.valid) &&
    counts.some((n) => n > 0) &&
    xs.every((x, i) => !counts[i] || x.price != null);
  const total = xs.reduce((s, x, i) => s + counts[i] * x.price, 0);
  const n = xs.filter((x, i) => counts[i] < x.packs).length;
  $("#draftTotal").innerHTML = enabled
    ? row(
        "Estimated order",
        kes(total),
        n ? n + " below target after delivery" : "All targets covered",
      )
    : p("Enter whole packs and include at least one priced item.");
  pane.querySelector('[data-draft="save"]').disabled = !enabled;
  if (saveDraft && enabled) {
    sim.draft = { counts, total, key: draftKey(xs) };
    record("Saved restock draft · " + kes(total));
    modal.close();
    render();
  }
}
function dashboard() {
  const d = today(),
    a = D.days.slice(-7),
    week = sum(a, "net"),
    need = pending(),
    wait = waiting();
  const activities = need.filter((x) => x[0] !== "order");
  return (
    `<div class="briefHead"><div><div class="kicker">Service overview</div><h1>Friday, 30 October</h1></div>${btn("go", "Reports", "View reports ↗", "reportLink")}</div>
 <div class="workbench"><div class="service" id="service">${trading()}</div>${urgent()}
 <div class="insight">${tag("This week · 24–30 Oct") + title("A profitable Friday, a loss for the week") + p("Today added " + kes(d.net) + ". Across seven days, " + kes(sum(a, "sales")) + " in sales left a " + kes(-week) + " loss after costs and the demo reserve.") + btn("lastweek", 1, "See the seven days →", "link")}</div>
 <div class="queue">${title("Shift checks") + activities.map((x) => row({ cash: "Count the drawer", bills: "Check upcoming bills", price: "Review a price rise" }[x[0]], "›", x[2], "", "up", attr("go", x[3]))).join("") + link("Approvals", "All decisions · " + need.length + " open")}</div></div>` +
    grid(
      box(
        title("Tomorrow’s shift"),
        row(
          "Saturday sales estimate",
          kes(D.forecast[0].predicted_revenue),
          "31 Oct",
          "Forecast ›",
          "up",
          attr("go", "Forecast"),
        ),
        jump("Prep", "Plan Saturday prep", "Compare earlier Saturdays"),
        jump("Handovers", "Kitchen handovers"),
      ),
      box(
        title("Shift record"),
        jump("Activity", d.tickets + " tickets recorded", "Today’s activity"),
        jump(
          "Handovers",
          D.production_batches.filter((x) => x.service_date === d.day).length +
            " batches prepared",
        ),
        jump("Approvals", wait.length + " waiting on others"),
      ),
    )
  );
}
function lookup(q) {
  const needle = q.toLowerCase().trim(),
    has = (s) => s.toLowerCase().includes(needle);
  const tools = Object.entries(toolNames)
    .filter(([id, label]) => has(id + " " + label))
    .map(([id, label]) => jump(id, label));
  const food = needle
    ? D.menu
        .filter((x) => has(x.offering))
        .slice(0, 8)
        .map((x) =>
          row(x.offering, "Recipe ›", x.section, "", "up", attr("sku", x.sku)),
        )
    : [];
  const stock = needle
    ? D.stock
        .filter((x) => has(x.ingredient + " " + x.supplier))
        .slice(0, 12)
        .map((x) =>
          row(
            x.ingredient,
            fmt(x.qty) + " " + x.recipe_unit,
            x.supplier,
            "",
            "up",
            attr("item", x.item_id),
          ),
        )
    : [];
  $("#lookupResults").innerHTML =
    [...tools, ...stock, ...food].join("") ||
    p("No matches. Try a dish, an ingredient or a tool.");
}
function stockRisk(x) {
  if (x.qty >= target(x)) return "On target";
  if (x.qty <= 0) return "Out";
  if (x.cover == null) return "Check usage";
  return x.cover < x.cycle ? "Before delivery" : "Buffer";
}
function stockOverview() {
  const a = shopping();
  const labels = [
    ["Out", "Out of stock"],
    ["Before delivery", "May run out before delivery"],
    ["Buffer", "Below safety target"],
    ["Check usage", "No usage estimate"],
  ];
  const counts = labels.map(([k, label]) => [
    k,
    label,
    a.filter((x) => stockRisk(x) === k).length,
  ]);
  return hero(
    wrap("moneyTop")(
      wrap("outcome")(
        tag("Below target"),
        '<div class="value ' +
          (a.length ? "down" : "up") +
          '">' +
          a.length +
          " <small>of " +
          D.stock.length +
          " ingredients</small></div>",
        kes(sum(D.stock, "worth")) + " in stock",
        p(D.stock.filter((x) => !x.rate).length + " with no recent use"),
      ),
      wrap("monthlyChart")(
        title("Order priorities"),
        counts
          .filter(([k, l, n]) => n)
          .map(([k, l, n]) =>
            btn(
              "risk",
              k,
              "<span>" + l + "</span><b>" + n + " ›</b>",
              "riskRow" + (filter === k ? " active" : ""),
            ),
          )
          .join("") || p("All ingredients meet their targets."),
        p("Delivery timing uses each supplier’s usual cycle."),
      ),
    ),
  );
}
function inventoryLine(x) {
  const goal = target(x),
    unit = " " + x.recipe_unit,
    low = x.qty < goal;
  return btn(
    "item",
    x.item_id,
    wrap("flex")(
      "<b>" + x.ingredient + "</b>",
      '<span class="' +
        (low ? "down" : "") +
        '">' +
        fmt(x.qty) +
        unit +
        " ›</span>",
    ) +
      (goal ? bar(Math.max(x.qty, 0), goal) : "") +
      wrap("flex")(
        "<small>" +
          (x.cover == null ? "No estimate" : fmt(x.cover) + " days left") +
          "</small>",
        "<small>Target " + fmt(goal) + unit + "</small>",
      ) +
      (low
        ? '<small class="short">' +
          fmt(goal - x.qty) +
          unit +
          " short · " +
          x.cycle +
          "-day delivery cycle</small>"
        : ""),
    "inventoryLine",
  );
}
function dailyRanges(a, top) {
  const scale = 100 / Math.max(...a.map((x) => x.confidence_high));
  return box(
    title("Daily sales outlook"),
    p(
      "The vertical line marks expected sales. The band shows the estimated range in KES.",
    ),
    a
      .map((x, i) =>
        btn(
          "future",
          i,
          wrap("flex")(
            "<b>" + x.day + " · " + dt(x.date) + "</b>",
            '<b class="' +
              (x === top ? "up" : "") +
              '">' +
              fmt(x.predicted_revenue) +
              " ›</b>",
          ) +
            '<svg viewBox="0 0 100 20" preserveAspectRatio="none" aria-hidden="true"><rect y="8" height="4" width="100" fill="#ffffff19"/><rect y="5" height="10" x="' +
            x.confidence_low * scale +
            '" width="' +
            (x.confidence_high - x.confidence_low) * scale +
            '" fill="#91cbfa70"/><path d="M' +
            x.predicted_revenue * scale +
            ' 1v18" stroke="#95ffdd" stroke-width="1.4"/></svg><small>' +
            fmt(x.confidence_low) +
            " – " +
            fmt(x.confidence_high) +
            "</small>",
          "rangeLine",
        ),
      )
      .join(""),
  );
}
function prepLine(k, v, history) {
  const served = history.map(
    (d) => sum(d, "paid_units") + sum(d, "free_units"),
  );

  return btn(
    "sku",
    k,
    wrap("flex")(
      "<b>" + M[k].offering + "</b>",
      "<span>" + fmt(v / history.length) + " / Sat ›</span>",
    ) +
      wrap("prepStrip")(
        ...served.map(
          (n) => '<span class="' + (n ? "up" : "") + '">' + n + "</span>",
        ),
      ) +
      "<small>" +
      v +
      " served · Ordered on " +
      served.filter(Boolean).length +
      " of " +
      history.length +
      " Saturdays</small>",
    "prepLine",
  );
}
function decisions(alerts = false) {
  return (
    sub(
      alerts ? "Alerts" : "Approvals",
      "30 Oct · Simulated decisions stay in this browser",
    ) +
    grid(
      box(
        title("Open"),
        pending().map(taskRow).join("") || empty("Nothing pending."),
        alerts ? jump("Notifications", "Alert preferences") : "",
      ),
      box(
        title("Reviewed or assigned"),
        tasks()
          .filter((x) => sim.decisions[x[0]])
          .map((x) =>
            row(x[1], "›", sim.decisions[x[0]], "", "", attr("task", x[0])),
          )
          .join("") || empty("No decisions saved yet."),
        link("Activity", "Review activity"),
      ),
    )
  );
}
function todayCash() {
  let amount = cash(scope),
    v = sim.cash[scope],
    delta = v - amount;
  return (
    sub(
      "Cash check",
      "Compare cash takings with a drawer count after removing the opening float.",
    ) +
    grid(
      box(
        title("Cash sales"),
        daysMenu(),
        row("Expected", kes(amount)),
        field("count", "Counted in KES", v ?? "", 0, 1e8, 0.01).replace(
          'value="0"',
          v == null ? 'value=""' : 'value="0"',
        ),
        action("cash", "Compare count"),
        v != null
          ? row(
              delta === 0 ? "Balanced" : delta > 0 ? "Over" : "Short",
              kes(Math.abs(delta)),
              "Saved on this device",
              "",
              delta ? "down" : "up",
            )
          : "",
      ),
      box(
        title("Cash tickets"),
        lines(scope)
          .filter((x) => x.tender === "Cash")
          .map((x) =>
            row(
              M[x.sku].offering,
              kes(x.gross_till_kes),
              x.ticket_id,
              x.time_eat,
            ),
          )
          .join("") || empty("No cash tickets."),
        btn("inspect", scope, "Open daily statement →", "link"),
      ),
    )
  );
}
const signedValue = (v, k = 0) =>
  (v < 0 ? "−" : v > 0 ? "+" : "") +
  Math.abs(v).toLocaleString("en-KE", {
    minimumFractionDigits: k,
    maximumFractionDigits: k,
  });
function compareLine(label, values, cls = "") {
  return (
    '<div class="compareLine ' +
    cls +
    '"><span>' +
    label +
    "</span>" +
    values.map((v) => "<span>" + v + "</span>").join("") +
    "</div>"
  );
}
function moneyComparison(a, sales, food, goal) {
  const totals = (rows) => {
    const sales = sum(rows, "sales"),
      result = sum(rows, "net"),
      tickets = sum(rows, "tickets");
    return [sales, sales - result, result, tickets, sales / tickets];
  };
  const first = totals(D.days.slice(0, 30)),
    last = totals(D.days.slice(30)),
    net = sum(a, "net");
  const axisMax = Math.max(Math.abs(first[2]), Math.abs(last[2]), 1) * 1.12;
  const compare = [first, last]
    .map((m, i) => {
      const w = (Math.abs(m[2]) * 50) / axisMax;
      return `<div class="monthly ${tone(m[2])}"><div class="flex"><span>${i ? "1–30 Oct" : "1–30 Sep"}</span><b>${signedValue(m[2], 2)}</b></div>
 <svg aria-hidden="true" viewBox="0 0 100 12" preserveAspectRatio="none"><rect x="0" y="2" width="100" height="8" fill="#091c29"/><rect x="${m[2] < 0 ? 50 - w : 50}" y="2" width="${w}" height="8" fill="currentColor"/><path d="M50 0V12" stroke="white" stroke-width=".35"/></svg></div>`;
    })
    .join("");
  const table = ["Sales", "Costs", "Result", "Tickets", "Avg. ticket"]
    .map((name, j) => {
      const renderValue = (v) => (j === 2 ? signedValue(v) : fmt(v, 0)),
        delta = last[j] - first[j];
      return compareLine(
        name,
        [
          renderValue(first[j]),
          renderValue(last[j]),
          '<span class="' +
            tone(j === 1 ? -delta : delta) +
            '">' +
            signedValue(delta) +
            "</span>",
        ],
        j === 2 ? "total" : "",
      );
    })
    .join("");
  return pad(
    hero(
      wrap("moneyTop")(
        wrap("outcome")(
          tag("Operating " + (net < 0 ? "loss" : "profit") + " · KES"),
          '<div class="value ' +
            tone(net) +
            '">' +
            signedValue(net, 2) +
            "</div>",
          pct(net / sales) + " margin · " + sum(a, "tickets") + " tickets",
          p("Includes a 15% demo reserve."),
        ),
        wrap("monthlyChart")(
          wrap("flex")(
            "<small>Loss</small><small>0</small><small>Profit</small>",
          ),
          compare,
        ),
      ),
    ),
    wrap("grid moneyGrid")(
      box(
        title("Why October fell behind"),
        p(
          "Sales fell faster than costs. The result dropped by " +
            kes(Math.round(first[2] - last[2])) +
            ".",
        ),
        compareLine("KES", ["Sep", "Oct", "Change"], "muted"),
        table,
        "<small>30 days each · Costs include the reserve · Rounded to KES</small>",
      ),
      box(
        title(span()),
        wrap("equation")(
          ...[
            ["Sales", fmt(sales, 0)],
            ["Costs", fmt(sales - net, 0)],
            ["Result", signedValue(net)],
          ].map(
            ([label, v], i) =>
              "<div><small>" +
              label +
              '</small><b class="' +
              (i === 2 ? tone(net) : "") +
              '">' +
              v +
              "</b></div>",
          ),
        ),
        row(
          "Sales target",
          pct(sales / goal),
          kes(sales) + " of " + kes(goal),
          goal > sales ? kes(goal - sales) + " to go" : "Reached",
        ),
        bar(sales, goal),
        row(
          "Ingredient cost",
          pct(food / sales),
          "Includes waste, staff meals and promotions",
          "Target " + (100 - prefs.margin) + "%",
        ),
        link("Targets", "Adjust targets"),
      ),
    ),
    box(
      wrap("flex")(
        title("Daily result"),
        badge(a.filter((x) => x.net < 0).length + " loss days of " + a.length),
      ),
      p("Above zero is profit. Choose a day to see its figures."),
      '<div id="dailyResult">' + profitBars(a) + "</div>",
      link("Sales", "Daily sales & tickets"),
    ),
  );
}
function profitBars(a) {
  const max = Math.max(...a.map((x) => Math.abs(x.net)), 1),
    index = Math.max(0, a.indexOf(D.days[day])),
    d = a[index];
  const bars = a
    .map((x, i) => {
      const h = (Math.abs(x.net) * 48) / max,
        label = dt(x.day) + " · " + kes(x.net);
      return `<button data-result="${i}" aria-label="${label}" title="${label}" aria-pressed="${x === d}" class="${tone(x.net)}"><svg viewBox="0 0 10 100" preserveAspectRatio="none"><rect fill="currentColor" x="1" width="8" y="${x.net < 0 ? 50 : 50 - h}" height="${h}" rx="1"/></svg></button>`;
    })
    .join("");
  return (
    wrap("profitBars")(bars) +
    wrap("flex")(
      "<small>" +
        dt(a[0].day) +
        "</small><small>" +
        dt(a.at(-1).day) +
        "</small>",
    ) +
    wrap("dayReadout")(
      '<button data-result="' +
        ((index + a.length - 1) % a.length) +
        '" aria-label="Previous day">‹</button>',
      row(
        dt(d.day),
        signedValue(d.net, 2),
        d.tickets + " tickets",
        kes(d.sales) + " sales ›",
        tone(d.net),
        attr("inspect", D.days.indexOf(d)),
      ),
      '<button data-result="' +
        ((index + 1) % a.length) +
        '" aria-label="Next day">›</button>',
    )
  );
}
let windowDays = 1,
  forecastIndex = 0,
  menuSort = "contribution";
const moneyDates = () => D.days.slice(-windowDays);
function moneyProfit(a) {
  const sales = sum(a, "sales"),
    net = sum(a, "net"),
    prior = D.days.slice(-2 * windowDays, -windowDays),
    change = net - sum(prior, "net");
  return hero(
    wrap("flex")(
      tag(net < 0 ? "Operating loss" : "Operating profit"),
      btn("ledger", "open", "Full P&L →", "textAction"),
    ),
    '<div class="moneyAmount ' +
      tone(net) +
      '"><span>KES</span> ' +
      fmt(net) +
      "</div>",
    prior.length === windowDays
      ? '<small><b class="' +
          tone(change) +
          '">' +
          signedValue(change, 2) +
          "</b> vs " +
          (windowDays === 1
            ? "yesterday"
            : "previous " + windowDays + " days") +
          "</small>"
      : p("Entire 60-day sample"),
    wrap("moneyStrip")(
      ...[
        ["Sales", fmt(sales)],
        ["Costs + reserve", fmt(sales - net)],
        ["Margin", pct(net / sales)],
      ].map(([l, v]) => mini(l, "<b>" + v + "</b>")),
    ),
    p("Includes a 15% illustrative reserve."),
  );
}
function drawerSummary() {
  const dayIndex = D.days.length - 1,
    counts = sim.cash[dayIndex],
    delta = counts - cash(dayIndex);
  const total = today().sales,
    colors = ["#95efd6", "#99c6ff", "#c9bafd", "#ffc8af"];
  const amounts = Object.entries(group(lines(dayIndex), "tender"))
    .map(([name, a]) => [name, sum(a, "gross_till_kes")])
    .sort(([x], [y]) => Number(y === "Cash") - Number(x === "Cash"));
  let left = 0;
  const track = amounts
    .map(([, n], i) => {
      let x = left;
      left += n;
      return `<rect x="${x}" width="${n}" height="10" fill="${colors[i % 4]}"/>`;
    })
    .join("");
  return box(
    wrap("flex")(title("Cash drawer"), badge(dt(today().day))),
    p("Expected cash sales"),
    '<div class="moneyAmount cashSum"><span>KES</span> ' +
      fmt(cash(dayIndex)) +
      "</div>",
    `<svg class="payStrip" aria-hidden="true" viewBox="0 0 ${total} 10" preserveAspectRatio="none">${track}</svg>`,
    wrap("payLabels")(
      ...amounts.map(
        ([k, n], i) =>
          `<span><svg width="8" height="8"><circle cx="4" cy="4" r="4" fill="${colors[i % 4]}"/></svg> ${k} ${fmt(n)}</span>`,
      ),
    ),
    wrap("flex")(
      "<small>" +
        (counts == null
          ? "Awaiting count"
          : delta === 0
            ? "Balanced"
            : kes(Math.abs(delta)) + (delta < 0 ? " short" : " over")) +
        "</small>",
      btn(
        "drawer",
        dayIndex,
        counts == null ? "Count cash →" : "Check again →",
        "primary",
      ),
    ),
  );
}
function forecastWhy(x) {
  const weekday = (d) => new Date(d + "T12:00Z").getUTCDay(),
    a = D.days.filter((d) => weekday(d.day) === weekday(x.date)),
    avg = sum(a, "sales") / a.length,
    typical = sum(D.days, "sales") / D.days.length;
  const growth =
    sum(D.days.slice(-7), "sales") / sum(D.days.slice(-14, -7), "sales") - 1;
  return (
    p(
      "The last " +
        a.length +
        " " +
        x.day +
        "s averaged " +
        kes(avg) +
        ", " +
        pct(Math.abs(avg / typical - 1)) +
        (avg >= typical ? " above" : " below") +
        " a typical day.",
    ) +
    p(
      "Sales " +
        (growth >= 0 ? "rose " : "fell ") +
        pct(Math.abs(growth)) +
        " last week. The model uses 30% of that change, adjusting the estimate " +
        (growth >= 0 ? "up " : "down ") +
        pct(Math.abs(growth * 0.3)) +
        ".",
    )
  );
}
function moneyForecast() {
  const a = D.forecast,
    x = a[forecastIndex],
    peak = Math.max(...a.map((r) => r.predicted_revenue));
  return wrap("forecastWrap")(
    wrap("forecastColumns")(
      ...a.map((r, i) => {
        const h = (r.predicted_revenue * 98) / peak;
        return `<button data-outlook="${i}" aria-pressed="${i === forecastIndex}" aria-label="${r.day}, ${kes(r.predicted_revenue)}">${fmt(r.predicted_revenue)}<svg viewBox="0 0 30 100" preserveAspectRatio="none"><rect width="30" height="${h}" y="${99 - h}" rx="3"/></svg>${r.day.slice(0, 3)}</button>`;
      }),
    ),
    '<div aria-live="polite" class="forecastWhy">' +
      tag(x.day + " · " + dt(x.date)) +
      title(kes(x.predicted_revenue)) +
      forecastWhy(x) +
      p(
        "Estimated range · " +
          fmt(x.confidence_low) +
          " – " +
          fmt(x.confidence_high),
      ) +
      "</div>",
  );
}
function rankedDishes() {
  const from = moneyDates()[0].day,
    items = new Map();
  for (const t of D.till_lines) {
    if (t.service_date < from) continue;
    if (!items.has(t.sku))
      items.set(t.sku, { sku: t.sku, sales: 0, units: 0, contribution: 0 });
    const dish = items.get(t.sku);
    dish.sales += +t.gross_till_kes;
    dish.units += +t.paid_units;
    dish.contribution += +t.gross_till_kes;
  }
  for (const t of D.production_batches)
    if (t.service_date >= from && items.has(t.sku))
      items.get(t.sku).contribution -= +t.ingredient_cost_kes;
  return [...items.values()]
    .filter((x) => x.units > 0)
    .sort((x, y) => y[menuSort] - x[menuSort]);
}
function dishRows(limit) {
  return (
    rankedDishes()
      .slice(0, limit)
      .map((x) =>
        row(
          M[x.sku].offering,
          menuSort === "units" ? x.units + " sold ›" : fmt(x[menuSort]) + " ›",
          menuSort === "sales"
            ? x.units + " sold · " + kes(x.contribution) + " contribution"
            : (menuSort === "units" ? "" : x.units + " sold · ") +
                kes(x.sales) +
                " sales",
          "",
          x[menuSort] < 0 ? "down" : "",
          attr("dish", x.sku),
        ),
      )
      .join("") || p("No paid items in this period.")
  );
}
function moneyTips() {
  const invoices = due(),
    owed = sum(invoices, "open_payable_kes"),
    id = "tomato_p",
    history = D.receiving
      .filter((r) => r.ingredient_id === id && +r.accepted_qty > 0)
      .sort((a, b) => a.received_date.localeCompare(b.received_date));
  const previous = history.at(-2),
    last = history.at(-1),
    recipes = D.recipes.filter((x) => x.ingredient_id === id),
    pizza = recipes.find((x) => x.sku === "F040");
  const tips = [];
  if (invoices.length) {
    tips.push(
      wrap("moneyTip")(
        wrap("flex")(
          title(
            "Check " +
              invoices.length +
              (invoices.length === 1 ? " upcoming bill" : " upcoming bills"),
          ),
          badge(kes(owed)),
        ),
        p(
          invoices
            .slice(0, 2)
            .map(
              (x) =>
                x.supplier +
                " is due " +
                kes(x.open_payable_kes) +
                " on " +
                dt(x.due_date) +
                ". ",
            )
            .join("") +
            (invoices.length > 2
              ? "Another " +
                (invoices.length - 2) +
                " fall within your reminder window. "
              : "") +
            "Confirm what’s already paid, then set aside the unpaid balance before placing another order.",
        ),
        link("Bills", "Check cash after bills"),
      ),
    );
  }
  if (
    previous &&
    last &&
    pizza &&
    +last.supplier_price_kes > +previous.supplier_price_kes
  ) {
    const diff = last.supplier_price_kes - previous.supplier_price_kes,
      impact = (diff * pizza.standard_raw_qty) / I[id].base_per_buy_unit;
    tips.push(
      wrap("moneyTip")(
        wrap("flex")(
          title("Review tomato passata"),
          '<b class="down">+' +
            pct(diff / previous.supplier_price_kes) +
            "</b>",
        ),
        p(
          "The last two deliveries cost " +
            kes(previous.supplier_price_kes) +
            " and " +
            kes(last.supplier_price_kes) +
            " per kg. " +
            recipes.length +
            " recipes use it.",
        ),
        p(
          "At the new price, each Margarita pizza would cost " +
            kes(impact) +
            " more to make. Ask " +
            S[id].supplier +
            " for a fresh quote before changing menu prices.",
        ),
        btn(
          "evidence",
          "passata",
          "See deliveries and affected dishes →",
          "link",
        ),
      ),
    );
  }
  return box(
    wrap("flex")(title("Suggestions"), badge("As of " + dt(today().day))),
    tips.join("") || p("No upcoming bills or passata increases to review."),
    details(
      "Test a pizza price",
      p(
        "Compare the selling price with the recipe cost. This won’t change your menu.",
      ) + btn("sku", "F040", "Open price simulator →", "link"),
    ),
  );
}
function moneyHub() {
  const a = moneyDates();
  return (
    lead(
      "Money",
      (windowDays === 1 ? "Friday, " : dt(a[0].day) + " – ") +
        dt(today().day) +
        " 2026 · KES",
      wrap("tabs moneyPeriods")(
        ...[1, 7, 30, 60].map((n) =>
          btn(
            "window",
            n,
            n === 1 ? "Today" : n + " days",
            windowDays === n ? "active" : "",
          ),
        ),
      ),
    ) +
    wrap("stack moneyMain")(
      grid(moneyProfit(a), drawerSummary()),
      box(
        wrap("flex")(
          title("Revenue forecast"),
          btn("go", "Forecast", "Full forecast →", "textAction"),
        ),
        p(
          dt(D.forecast[0].date) +
            " – " +
            dt(D.forecast.at(-1).date) +
            " · Choose a day to see why",
        ),
        '<div id="moneyForecast">' + moneyForecast() + "</div>",
      ),
      grid(
        box(
          wrap("flex")(
            title("Dish performance"),
            selectField(
              "rank",
              ["Contribution", "Sales", "Units"],
              menuSort[0].toUpperCase() + menuSort.slice(1),
            ).replace('aria-label="rank"', 'aria-label="Rank dishes"'),
          ),
          p(
            "Contribution is sales less batch ingredients, before fees and overhead.",
          ),
          '<div id="dishRank">' + dishRows(4) + "</div>",
          btn("alldishes", 1, "All menu items sold →", "link"),
        ),
        moneyTips(),
      ),
      box(
        title("Money tools"),
        chips(
          go("Sales", "Sales & tickets"),
          go("Statement", "P&L history"),
          go("Dishes", "Menu analysis"),
          go("Pricing", "Pricing"),
          go("Prices", "Supplier prices"),
          go("Waste"),
          go("Targets"),
        ),
      ),
      details("Monthly comparisons, targets and busiest hours", moneyHistory()),
    )
  );
}
function moneyClick(d) {
  if (d.window) {
    windowDays = +d.window;
    render();
    return true;
  }
  if (d.ledger) {
    const a = moneyDates();
    openPane(
      tag(dt(a[0].day) + " – " + dt(today().day) + " · KES") +
        title("Profit & loss") +
        statement(a) +
        details(
          "Daily results",
          a
            .map((x) =>
              row(
                dt(x.day),
                kes(x.net),
                kes(x.sales) + " sales",
                "View ›",
                tone(x.net),
                attr("inspect", D.days.indexOf(x)),
              ),
            )
            .join(""),
        ),
    );
    return true;
  }
  if (d.outlook != null) {
    forecastIndex = +d.outlook;
    $("#moneyForecast").innerHTML = moneyForecast();
    $("#moneyForecast [aria-pressed=true]").focus({ preventScroll: true });
    return true;
  }
  if (d.alldishes) {
    openPane(
      title("All menu items sold") +
        p(
          windowDays +
            " day" +
            (windowDays === 1 ? "" : "s") +
            " · Ranked by " +
            menuSort,
        ) +
        dishRows(),
    );
    return true;
  }
  if (d.dish) {
    const x = rankedDishes().find((t) => t.sku === d.dish);
    openPane(
      tag(windowDays === 1 ? "Today" : "Last " + windowDays + " days") +
        title(M[x.sku].offering) +
        row("Sales", kes(x.sales), x.units + " paid units") +
        row(
          "Batch ingredients",
          kes(x.sales - x.contribution),
          "Includes free and unsold portions",
        ) +
        row(
          "Contribution",
          kes(x.contribution),
          "Before fees and overhead",
          "",
          tone(x.contribution),
        ) +
        chips(
          btn("sku", x.sku, "Recipe & price"),
          btn("alldishes", 1, "All items"),
        ),
    );
    return true;
  }
  if (d.evidence === "passata") {
    const id = "tomato_p",
      a = D.receiving
        .filter((x) => x.ingredient_id === id && +x.accepted_qty > 0)
        .sort((x, y) => x.received_date.localeCompare(y.received_date))
        .slice(-2);
    openPane(
      tag(S[id].supplier) +
        title("Tomato passata") +
        a
          .map((x) =>
            row(
              dt(x.received_date),
              kes(x.supplier_price_kes) + " / kg",
              x.supplier_invoice_id,
            ),
          )
          .join("") +
        p(
          "Estimated extra ingredient cost per serving if you buy at the latest price. Select a dish to check its recipe.",
        ) +
        D.recipes
          .filter((r) => r.ingredient_id === id)
          .map((r) =>
            row(
              M[r.sku].offering,
              "+" +
                kes(
                  ((a[1].supplier_price_kes - a[0].supplier_price_kes) *
                    r.standard_raw_qty) /
                    I[id].base_per_buy_unit,
                ),
              fmt(r.standard_raw_qty) + " g",
              "Recipe ›",
              "down",
              attr("sku", r.sku),
            ),
          )
          .join("") +
        btn("item", id, "Full price history →", "link"),
    );
    return true;
  }
  return false;
}

function moneyHistory() {
  const a = days(),
    sales = sum(a, "sales"),
    food = ["food", "staff", "waste", "spoil", "promo"].reduce(
      (v, k) => v + sum(a, k),
      0,
    ),
    hours = Object.entries(
      group(
        D.till_lines
          .filter(range)
          .map((t) => ({ ...t, h: t.time_eat.slice(0, 2) })),
        "h",
      ),
    )
      .map(([h, v]) => [h, countBy(v, "ticket_id"), sum(v, "gross_till_kes")])
      .sort((a, b) => b[1] - a[1]),
    goal = sim.goal * (period ? 1 : 2);
  return (
    lead("History", span(), tabs()) +
    moneyComparison(a, sales, food, goal) +
    grid(
      pad(
        box(
          title("Busiest hours"),
          p("By number of tickets · Nairobi time"),
          hours
            .slice(0, 5)
            .map(
              ([h, n, s]) =>
                row(h + ":00 – " + h + ":59", kes(s), n + " tickets") +
                bar(n, hours[0][1]),
            )
            .join(""),
        ),
        box(
          title("How customers paid"),
          payments(),
          link("Cash", "Check the drawer"),
        ),
      ),
      pad(
        box(
          title("Where the money went"),
          statement(a),
          link("Statement", "Full profit and loss"),
        ),
        box(
          title("Check a decision"),
          jump("Dishes", "Dish performance"),
          jump("Pricing", "Test menu prices"),
          jump("Prices", "Supplier price changes"),
          jump("Bills", "Cash after bills"),
          jump("Forecast", "Next week’s sales"),
          jump("Waste", "Waste & giveaways"),
        ),
      ),
    )
  );
}
function billsView() {
  let owed = sum(bills(), "open_payable_kes");
  return (
    sub("Cash after bills", "As of 30 October · Outstanding invoices only") +
    grid(
      box(
        title("What remains available?"),
        p(
          "Enter the cash and bank balance you can spend. The import does not include a bank balance.",
        ),
        field("balance", "Available KES", 0, 0, 1e9, 0.01).replace(
          'value="0"',
          'value=""',
        ),
        row("Unpaid invoices", kes(owed)),
        '<div id="left"></div>',
        link("Suppliers", "See payment history"),
      ),
      box(
        title("Upcoming payments"),
        bills()
          .map((x) =>
            row(
              x.supplier,
              kes(x.open_payable_kes),
              x.invoice_id,
              "Due " + dt(x.due_date),
            ),
          )
          .join(""),
      ),
    )
  );
}
function priceTrends() {
  let a = moneyChanges();
  return (
    sub("Supplier prices", "First versus latest accepted delivery · 60 days") +
    box(
      title("Changes per purchase unit"),
      p("Select an ingredient for the full price history."),
      a
        .map((x) =>
          row(
            I[x.k].ingredient,
            (x.delta > 0 ? "+" : "") + pct(x.delta),
            S[x.k].supplier,
            kes(x.first) + " → " + kes(x.last) + " / " + S[x.k].buy_unit,
            x.delta > 0 ? "down" : "up",
            attr("item", x.k),
          ),
        )
        .join(""),
    )
  );
}
function dishMap() {
  let a = D.menu.filter((x) => x.sold),
    gridRow = (m) =>
      row(
        m.offering,
        kes(m.gross - m.cost),
        m.sold + " paid · " + kes(m.gross) + " sales",
        "Recipe ›",
        tone(m.gross - m.cost),
        attr("sku", m.sku),
      );
  return (
    sub(
      "Dish performance",
      "60 days · Sales less actual batch ingredients, before fees and overhead",
    ) +
    grid(
      box(
        title("Most ordered"),
        a
          .slice()
          .sort((x, y) => y.sold - x.sold || y.gross - x.gross)
          .slice(0, 12)
          .map(gridRow)
          .join(""),
      ),
      box(
        title("Lowest contribution"),
        p(
          "Review recipe cost, discarded portions and giveaways before changing a price.",
        ),
        a
          .slice()
          .sort((x, y) => x.gross - x.cost - (y.gross - y.cost))
          .slice(0, 12)
          .map(gridRow)
          .join(""),
        link("Pricing", "All recipes & prices"),
      ),
    )
  );
}
function orderList() {
  const groups = group(shopping(), "supplier");
  return (
    sub(
      "Reorder list",
      "Grouped by supplier · Quantities round up to the next pack size.",
    ) +
    pad(
      shortage().length ? urgent() : "",
      ...Object.entries(groups).map(([supplier, xs]) =>
        box(
          title(supplier),
          xs
            .map((x) => {
              let pack = +x.order_increment || 1 / x.base_per_buy_unit,
                n =
                  Math.ceil((target(x) - x.qty) / x.base_per_buy_unit / pack) *
                  pack,
                latest = D.receiving
                  .filter((r) => r.ingredient_id === x.item_id)
                  .at(-1);
              return row(
                x.ingredient,
                fmt(n) + " " + x.buy_unit,
                fmt(x.qty) + " of " + fmt(target(x)) + " " + x.recipe_unit,
                latest
                  ? kes(n * latest.supplier_price_kes) + " estimated"
                  : "Price unavailable",
                "up",
                attr("item", x.item_id),
              );
            })
            .join(""),
        ),
      ),
      box(
        p(
          "Estimates use the last purchase price. No supplier will receive an order.",
        ),
        link("Approvals", "Review decisions"),
      ),
    )
  );
}
function checks() {
  let transfers = D.ingredient_handovers.filter((t) => t.raw_issued_qty !== ""),
    gaps = transfers.filter(
      (t) =>
        Math.abs(
          +t.raw_issued_qty - t.received_by_station_qty - t.prep_trim_qty,
        ) > 0.01,
    ),
    emptyStock = D.stock.filter((x) => x.qty === 0);
  return (
    sub("Stock checks", "30 October close") +
    grid(
      pad(
        hero(
          title("Check a physical count"),
          p("A zero balance alone does not mean stock went missing."),
          '<label>Ingredient<select id="countItem">' +
            D.stock
              .map(
                (x) =>
                  '<option value="' +
                  x.item_id +
                  '">' +
                  x.ingredient +
                  " · " +
                  fmt(x.qty) +
                  " " +
                  x.recipe_unit +
                  "</option>",
              )
              .join("") +
            "</select></label>" +
            field("actual", "Quantity counted", 0).replace(
              'value="0"',
              'value=""',
            ),
          action("count", "Save count"),
          Object.entries(sim.counts)
            .filter(([k]) => S[k])
            .map(([k, v]) =>
              row(
                S[k].ingredient,
                fmt(v - S[k].qty) + " " + S[k].recipe_unit,
                "Counted " + fmt(v),
                "Difference",
                v === S[k].qty ? "up" : "down",
              ),
            )
            .join(""),
        ),
        box(
          title("Kitchen transfer checks"),
          row(
            "Unexplained differences",
            gaps.length,
            transfers.length + " measured transfers",
            "",
            gaps.length ? "down" : "up",
          ),
          p(
            "Issued less prep trim is compared to quantity received. Water and ice used directly are excluded. Physical counts are separate.",
          ),
        ),
      ),
      box(
        title("Zero on hand · " + emptyStock.length),
        emptyStock
          .map((x) =>
            row(
              x.ingredient,
              "›",
              target(x) > 0 ? "Below target" : "No active target",
              "",
              "",
              attr("item", x.item_id),
            ),
          )
          .join(""),
      ),
    )
  );
}
function usage() {
  const dates = index(D.production_batches, "batch_id");
  const a = group(
    D.ingredient_handovers.filter((x) => x.raw_issued_qty !== ""),
    "ingredient_id",
  );
  let records = Object.entries(a)
    .map(([k, v]) => {
      let total = (cut) =>
          sum(
            v.filter(
              (x) =>
                dates[x.batch_id].service_date >= cut[0] &&
                dates[x.batch_id].service_date <= cut[1],
            ),
            "raw_issued_qty",
          ),
        last = total(["2026-10-24", "2026-10-30"]),
        prev = total(["2026-10-17", "2026-10-23"]);
      return {
        k,
        last,
        prev,
        cost: sum(
          v.filter((x) => dates[x.batch_id].service_date >= "2026-10-24"),
          "issued_food_kes",
        ),
      };
    })
    .filter((x) => x.last || x.prev)
    .sort((a, b) => b.cost - a.cost);
  return (
    sub(
      "Ingredient use",
      "17–23 Oct compared with 24–30 Oct · Kitchen issues before trim",
    ) +
    box(
      title("Highest spend first"),
      p(
        "The arrow compares last week with this week. Check sales and portions before treating a rise as waste.",
      ),
      records
        .map(({ k, last, prev, cost }) =>
          row(
            I[k].ingredient,
            prev ? (last > prev ? "+" : "") + pct(last / prev - 1) : "New use",
            fmt(prev) + " → " + fmt(last) + " " + I[k].recipe_unit,
            kes(cost),
            last > prev ? "down" : "",
            attr("item", k),
          ),
        )
        .join(""),
    )
  );
}
function deliveries() {
  let a = D.supplier_invoices;
  return (
    sub(
      "Delivery checks",
      "60 days · A rejected line can still have accepted units.",
    ) +
    grid(
      box(
        title("Supplier reliability"),
        p(
          "Share of deliveries without rejected items. Promised delivery times were not recorded.",
        ),
        Object.entries(group(a, "supplier"))
          .map(([k, v]) => {
            let bad = v.filter((i) =>
              D.receiving.some(
                (x) =>
                  x.supplier_invoice_id === i.invoice_id && +x.rejected_qty,
              ),
            );
            return row(
              k,
              pct(1 - bad.length / v.length),
              v.length + " deliveries",
              bad.length + " with rejections",
            );
          })
          .join(""),
        link("Suppliers", "All invoices & receipts"),
      ),
      box(
        title("Rejected quantities"),
        D.receiving
          .filter((x) => +x.rejected_qty)
          .map((x) =>
            row(
              I[x.ingredient_id].ingredient,
              fmt(x.rejected_qty) + " " + I[x.ingredient_id].buy_unit,
              x.supplier_invoice_id,
              dt(x.received_date),
            ),
          )
          .join(""),
      ),
    )
  );
}
function activity() {
  let a = D.production_batches.filter(
    (x) => x.service_date === D.days[scope].day,
  );
  return (
    sub("Activity", "Choose a day to check the till, kitchen and deliveries.") +
    grid(
      box(
        daysMenu(),
        title("Till activity"),
        lines(scope)
          .map((x) =>
            row(
              x.time_eat + " · " + M[x.sku].offering,
              kes(x.gross_till_kes),
              x.ticket_id,
              x.tender,
              "",
              attr("inspect", scope),
            ),
          )
          .join(""),
      ),
      pad(
        box(
          title("Kitchen & store"),
          row("Batches prepared", a.length),
          row("Portions prepared", sum(a, "units_prepared")),
          row(
            "Delivery lines",
            D.receiving.filter((x) => x.received_date === D.days[scope].day)
              .length,
          ),
          btn("handoff", scope, "Open handovers →", "link"),
        ),
        box(
          title("Demo actions"),
          sim.notes.map((x) => row(escapeText(x), "✓")).join("") ||
            empty("Your decisions will appear here."),
        ),
      ),
    )
  );
}
function report() {
  let activePeriod = periodOverride || sim.report,
    periodDays = { Daily: 1, Weekly: 7, Monthly: 30 }[activePeriod] || 7,
    a = D.days.slice(-periodDays),
    b = D.days.slice(-2 * periodDays, -periodDays),
    s = sum(a, "sales");
  return (
    sub("Reports", dt(a[0].day) + " – 30 Oct · " + escapeText(activePeriod)) +
    chips(
      ...["Daily", "Weekly", "Monthly"].map((t) =>
        btn("interval", t, t, t === activePeriod ? "active" : ""),
      ),
    ) +
    stats(
      card("Sales", kes(s), pct(s / sum(b, "sales") - 1) + " vs prior period"),
      card(
        "Operating result",
        kes(sum(a, "net")),
        sum(a, "tickets") + " tickets",
        tone(sum(a, "net")),
      ),
      card(
        "Waste",
        kes(sum(a, "waste") + sum(a, "spoil")),
        "Store and kitchen",
      ),
    ) +
    grid(
      box(
        title("By trading day"),
        p("Rounded to KES · Select a day for exact figures."),
        compareLine("Day", ["Tickets", "Sales", "Result"], "muted"),
        a
          .map((x) =>
            btn(
              "inspect",
              D.days.indexOf(x),
              compareLine(dt(x.day), [
                x.tickets,
                fmt(x.sales, 0),
                '<span class="' +
                  tone(x.net) +
                  '">' +
                  signedValue(x.net) +
                  "</span>",
              ]),
              "reportDay",
            ),
          )
          .join(""),
      ),
      box(
        title("What shaped the result"),
        row("Sales", kes(s)),
        row(
          "Ingredients and waste",
          kes(
            ["food", "staff", "promo", "waste", "spoil"].reduce(
              (n, k) => n + sum(a, k),
              0,
            ),
          ),
        ),
        row("Operating expenses", kes(sum(a, "overhead"))),
        row("Fees", kes(sum(a, "fees"))),
        row("Demo reserve", kes(sum(a, "reserve"))),
        row("Result", kes(sum(a, "net")), "", "", tone(sum(a, "net"))),
        details(
          "Report options",
          p("Download all 60 days with sales, costs and operating result.") +
            chips(btn("act", "csv", "Download CSV"), go("Report settings")),
        ),
      ),
    )
  );
}
function demoTeam() {
  return (
    sub("Team", "Role-based demo · No personal staff records") +
    grid(
      box(
        title("Today’s work"),
        jump("Activity", "Service · " + today().tickets + " tickets"),
        jump(
          "Handovers",
          "Kitchen · " +
            D.production_batches.filter((x) => x.service_date === today().day)
              .length +
            " batches",
        ),
        jump("Deliveries", "Store · supplier receipts"),
        jump("Approvals", "Owner · " + pending().length + " decisions"),
      ),
      box(
        title("Plan the team"),
        jump("Schedule", "Weekly coverage"),
        jump("Rules", "Team rules"),
        jump("Staff", "Staff permissions"),
        p(
          "The CSV pack has no clock-in or attendance records. Coverage is a planning exercise.",
        ),
      ),
    )
  );
}
const roles = ["Service", "Kitchen", "Store"],
  week = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
function schedule() {
  return (
    sub(
      "Schedule",
      "Plan a sample week · Hours per role, not employee attendance",
    ) +
    pad(
      ...roles.map((name, i) => {
        let a = week.map((d, j) =>
            Number(sim.schedule[i + "-" + j] ?? (j < 6 ? 8 : 0)),
          ),
          n = a.reduce((s, x) => s + x, 0),
          streak = a
            .map((x) => (x ? "1" : "0"))
            .join("")
            .split("0")
            .reduce((m, s) => Math.max(m, s.length), 0);
        return box(
          title(name),
          wrap("week")(
            ...a.map((h, j) => field("shift" + i + j, week[j], h, 0, 24, 0.5)),
          ),
          row(
            "Planned hours",
            n + " h",
            streak + " consecutive days",
            n > sim.limit || streak > sim.daysOff
              ? "Review coverage"
              : "Within rules",
            n > sim.limit || streak > sim.daysOff ? "down" : "up",
          ),
        );
      }),
      chips(
        action("schedule", "Save & check hours"),
        go("Rules", "Change rules"),
      ),
    )
  );
}
function settingsHub() {
  return (
    sub("Settings", "Aviary · Changes stay in this browser") +
    grid(
      box(
        title("Restaurant"),
        jump("Restaurant", "Restaurant & permits"),
        jump("Targets", "Sales, food cost & stock targets"),
        jump("Notifications", "Notifications"),
        jump("Report settings", "Report schedule"),
        jump("Language", "Language"),
        jump("Rules", "Team rules"),
      ),
      box(
        title("Access & data"),
        jump("Staff", "Logins & permissions"),
        jump("Connections", "Connections"),
        jump("Till", "Till evidence"),
        jump("Import", "Import checks"),
        p("The public demo has no passwords or staff login controls."),
        action("clear", "Reset this demo"),
      ),
    )
  );
}
function preferences() {
  const heading = (desc, body) => lead(view, desc) + box(body),
    permits = ["Fire", "Food handling", "Liquor"];
  switch (view) {
    case "Restaurant":
      return heading(
        "Nairobi · KES · Africa/Nairobi",
        title("Permit reminders") +
          p(
            "Enter example expiry dates. Days remaining are measured from 30 October 2026.",
          ) +
          permits
            .map((x, i) => {
              let v = sim.permits[i] || "",
                n = (Date.parse(v) - Date.parse(today().day)) / 86400000;
              return (
                "<label>" +
                x +
                " · " +
                (v ? (n < 0 ? "Expired" : n + " days left") : "No date") +
                '<input type="date" id="permit' +
                i +
                '" value="' +
                escapeText(v) +
                '"></label>'
              );
            })
            .join("") +
          action("permits", "Save dates"),
      );
    case "Rules":
      return heading(
        "Planning limits for the sample schedule",
        field("limit", "Maximum weekly hours", sim.limit, 1, 168) +
          field("daysOff", "Maximum consecutive days", sim.daysOff, 1, 7, 1) +
          chips(action("rules", "Save rules"), go("Schedule")),
      );
    case "Notifications":
      return heading(
        "On-screen alerts only",
        field(
          "reminder",
          "Show bills due within this many days",
          sim.reminder,
          1,
          30,
          1,
        ) +
          '<label><input type="checkbox" id="alerts" ' +
          (sim.alerts ? "checked" : "") +
          "> Show pending count on the bell</label>" +
          chips(action("alerts", "Save alerts"), go("Alerts")),
      );
    case "Report settings":
      return heading(
        "Choose the default period for your report screen. No emails are sent.",
        selectField("report", ["Daily", "Weekly", "Monthly"], sim.report) +
          chips(action("report", "Save period"), go("Reports")),
      );
    case "Staff":
      return heading(
        "Demo permissions · No account changes",
        row("Owner", "Decisions and finances") +
          row("Store", "Deliveries and issues") +
          row("Kitchen", "Prep and handovers") +
          row("Service", "Till activity") +
          p(
            "Invitations, PINs and password resets are reserved for the private app.",
          ) +
          link("Team", "See role activity"),
      );
    case "Connections":
      return heading(
        "Demo sources",
        row("Till", "Imported CSV") +
          row("OpenRouter", "Offline") +
          row("Supplier orders", "Simulation only") +
          row("Reports", "Local downloads") +
          link("Till", "Inspect import evidence"),
      );
    case "Import":
    case "Till":
      return heading(
        "Read-only import summary",
        row("Trading days", D.days.length) +
          row("Tickets", countBy(D.till_lines, "ticket_id")) +
          row("Till lines", D.till_lines.length) +
          row("Menu offerings", D.menu.length) +
          row("Recipe lines", D.recipes.length) +
          row("Receipts", D.receiving.length) +
          row(
            "Sales difference",
            kes(sum(D.till_lines, "gross_till_kes") - sum(D.days, "sales")),
          ) +
          p(
            "The demo validates daily sales, stock value and operating results when loading. File uploads require private access.",
          ) +
          link("Sales", "Trace a sale"),
      );
    case "Language":
      return heading(
        "Choose the language for navigation labels.",
        selectField("language", ["English", "Kiswahili"], sim.language) +
          action("language", "Save language") +
          p("Reports and ingredient names stay in their original language."),
      );
    case "Help":
      return heading(
        "A short walkthrough",
        jump(
          "Home",
          "1 · Check today’s priorities",
          "Open a decision and assign it for review.",
        ) +
          jump(
            "Sales",
            "2 · Trace a sale",
            "Pick a bar and open its statement. Expand a ticket to see the ingredients.",
          ) +
          jump(
            "Pricing",
            "3 · Test a price",
            "Search Thai green chicken curry and compare the margin at KES 2,600.",
          ) +
          jump(
            "Stock",
            "4 · Choose a stock target",
            "Search papaya and compare current stock to delivery needs.",
          ) +
          jump("Reports", "5 · Export a report"),
      );
  }
}
function selectField(k, list, current) {
  return (
    '<select aria-label="' +
    k +
    '" id="' +
    k +
    '">' +
    list
      .map(
        (x) =>
          "<option " +
          (x === current ? "selected" : "") +
          ">" +
          x +
          "</option>",
      )
      .join("") +
    "</select>"
  );
}
function moreHub() {
  return (
    sub("All tools", "Operations and owner tools") +
    chips(
      go("Ask OS", "Ask Aviary"),
      go("Reports"),
      go("Forecast"),
      go("Orders"),
      go("Settings"),
    ) +
    grid(
      pad(
        box(
          title("People"),
          jump("Team", "Team"),
          jump("Staff", "Staff access"),
          jump("Schedule", "Schedule"),
          jump("Activity", "Team activity"),
        ),
        box(
          title("Owner controls"),
          jump("Approvals", "Approvals"),
          jump("Alerts", "Alerts"),
          jump("Settings", "Permits & settings"),
          jump("Help", "Help & walkthrough"),
        ),
      ),
      pad(
        box(
          title("Daily operations"),
          jump("Cash", "Cash check"),
          jump("Deliveries", "Deliveries"),
          jump("Handovers", "Handovers"),
          jump("Prep", "Prep list"),
          jump("Orders", "Reorder list"),
        ),
        box(
          title("Records"),
          jump("Pricing", "Dishes & recipes"),
          jump("Sales", "Sales detail"),
          jump("Reports", "Reports"),
          jump("Import", "Import checks"),
        ),
      ),
    )
  );
}

function askRecords(q) {
  let s = q.trim().toLowerCase(),
    a = /sep/.test(s)
      ? D.days.slice(0, 30)
      : /oct/.test(s)
        ? D.days.slice(30)
        : /yesterday/.test(s)
          ? [D.days[58]]
          : /today/.test(s)
            ? [today()]
            : D.days;
  let periodLabel =
      dt(a[0].day) + (a.length > 1 ? " – " + dt(a.at(-1).day) : ""),
    match,
    dest;
  const hits = (xs, k) =>
    xs
      .filter(
        (x) => x[k].toLowerCase().includes(s) || s.includes(x[k].toLowerCase()),
      )
      .sort((a, b) => b[k].length - a[k].length);
  if (!s) return "";
  if (/forecast|next week|tomorrow/.test(s)) {
    match =
      "Next week’s estimated sales are " +
      kes(sum(D.forecast, "predicted_revenue")) +
      ". Tomorrow’s estimate is " +
      kes(D.forecast[0].predicted_revenue) +
      ".";
    dest = "Forecast";
  } else if (/bill|owe|unpaid/.test(s)) {
    match =
      bills().length +
      " unpaid bills total " +
      kes(sum(bills(), "open_payable_kes")) +
      ". The first is due " +
      dt(bills()[0].due_date) +
      ".";
    dest = "Bills";
  } else if (/waste|discard|spoil/.test(s)) {
    match =
      periodLabel +
      " · Discards and spoilage cost " +
      kes(sum(a, "waste") + sum(a, "spoil")) +
      ".";
    dest = "Waste";
  } else if (/cash/.test(s)) {
    match =
      periodLabel +
      " · Cash tickets total " +
      kes(a.reduce((v, x) => v + cash(D.days.indexOf(x)), 0)) +
      ". This excludes card and M-Pesa.";
    dest = "Cash";
  } else if (/profit|loss|lose|earn|sales|revenue/.test(s)) {
    let total = sum(a, "sales"),
      net = sum(a, "net");
    match =
      periodLabel +
      " · " +
      kes(total) +
      " in sales less " +
      kes(total - net) +
      " in costs and reserves left " +
      kes(net) +
      ". Operating expenses accounted for " +
      kes(sum(a, "overhead")) +
      ".";
    dest = "Money";
  } else if (/reorder|stock|buy|top up/.test(s)) {
    match =
      shopping().length +
      " ingredients are below target at the close of 30 October.";
    dest = "Orders";
  } else {
    let item = hits(D.stock, "ingredient")[0],
      dish = hits(D.menu, "offering")[0];
    if (item)
      return row(
        item.ingredient,
        fmt(item.qty) + " " + item.recipe_unit,
        "30 Oct · On hand",
        "See target ›",
        "up",
        attr("item", item.item_id),
      );
    if (dish)
      return row(
        dish.offering,
        kes(dish.gross),
        "60-day sales",
        "Recipe ›",
        "up",
        attr("sku", dish.sku),
      );
    return p(
      "No matching record. Try “October profit”, “cash today”, “waste”, “reorder”, “papaya” or a dish name.",
    );
  }
  return p(match) + link(dest, "Check the figures");
}
function selectView(name, back = false) {
  if (!Object.hasOwn(toolNames, name)) return;
  if (!back && view !== name)
    history.pushState({ page: name }, "", "#" + encodeURIComponent(name));
  if (name === "Home") selectedDay = 59;
  if (name !== "Reports") periodOverride = null;

  if (modal.open) modal.close();
  if (view === "Ask OS") {
    let q = $("#askInput")?.value.toLowerCase() || "";
    period = q.includes("sep") ? 1 : q.includes("oct") ? 2 : 0;
    if (name === "Money" && period === 1) {
      name = "Statement";
      history.replaceState({ page: name }, "", "#Statement");
    }
    if (name === "Money")
      windowDays = period === 2 ? 30 : q.includes("today") ? 1 : 60;
    scope = q.includes("yesterday") ? 58 : 59;
  }
  if (name === "Handovers") {
    day = 59;
    period = 0;
  }
  if (name === "Stock") filter = "Top up";
  if (name === "Cash" && view !== "Ask OS") scope = 59;
  if (name === "Sales" && !days().includes(D.days[day]))
    day = days().includes(today()) ? 59 : 29;
  view = name;
  render();
  scrollTo(0, 0);
}
function exportCSV() {
  let rows = [
    "Date,Tickets,Sales_KES,Reserve_KES,Ingredients_KES,Waste_KES,Fees_KES,Overhead_KES,Result_KES",
    ...D.days.map((x) =>
      [
        x.day,
        x.tickets,
        ...[
          x.sales,
          x.reserve,
          x.food + x.promo + x.staff,
          x.waste + x.spoil,
          x.fees,
          x.overhead,
          x.net,
        ].map((v) => v.toFixed(2)),
      ].join(","),
    ),
  ];
  let a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([rows.join("\n")], { type: "text/csv" }),
  );
  a.download = "Aviary-60-days.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
function handle(d) {
  if (d.task) {
    openPane(proof(tasks().find((x) => x[0] === d.task)));
    return true;
  }
  if (d.resolve) {
    let [id, i] = d.resolve.split("-"),
      state = ["Reviewed", "Review with team", "Reopened"][i];
    if (i === "2") delete sim.decisions[id];
    else sim.decisions[id] = state;
    record(state + " · " + tasks().find((x) => x[0] === id)[1]);
    modal.close();
    render();
    return true;
  }
  if (d.handoff != null) {
    selectView("Handovers");
    day = +d.handoff;
    period = 0;
    render();
    return true;
  }
  if (!d.act) return false;
  const number = (k) => +$("#" + k).value;
  if (d.act === "csv") {
    exportCSV();
    return true;
  }
  if (d.act === "ask") {
    $("#reply").innerHTML = askRecords($("#askInput").value);
    return true;
  }
  if (d.act === "clear") {
    sim = structuredClone(seed);
    prefs = structuredClone(defaults);
    save();
    persist();
    period = 0;
    day = scope = 59;
    selectView("Home");
    return true;
  }
  if (![...app.querySelectorAll("input")].every((x) => x.reportValidity()))
    return true;
  let message = "Saved on this device";
  switch (d.act) {
    case "cash":
      sim.cash[scope] = number("count");
      if (scope === 59) delete sim.decisions.cash;
      message = "Cash count · " + dt(D.days[scope].day);
      break;
    case "count":
      sim.counts[$("#countItem").value] = number("actual");
      message = "Stock count · " + I[$("#countItem").value].ingredient;
      break;
    case "permits":
      for (let i = 0; i < 3; i++) sim.permits[i] = $("#permit" + i).value;
      break;
    case "schedule":
      roles.forEach((_, i) =>
        week.forEach(
          (_, j) => (sim.schedule[i + "-" + j] = number("shift" + i + j)),
        ),
      );
      break;
    case "rules":
      sim.limit = number("limit");
      sim.daysOff = number("daysOff");
      break;
    case "alerts":
      sim.reminder = number("reminder");
      sim.alerts = $("#alerts").checked;
      delete sim.decisions.bills;
      break;
    case "language":
      sim.language = $("#language").value;
      break;
    case "report":
      sim.report = $("#report").value;
      break;
  }
  record(message + " · " + view);
  render();
  app.insertAdjacentHTML(
    "afterbegin",
    '<div class="notice" role="status">' + escapeText(message) + "</div>",
  );
  return true;
}
function ownerRender() {
  const extra = {
    Home: dashboard,
    Money: moneyHub,
    Sales: home,
    Statement: money,
    Stock: stockPage,
    More: moreHub,
    Settings: settingsHub,
    Targets: settings,
    Approvals: () => decisions(),
    Alerts: () => decisions(true),
    Cash: todayCash,
    Prices: priceTrends,
    Dishes: dishMap,
    Bills: billsView,
    Orders: orderList,
    Checks: checks,
    Usage: usage,
    Deliveries: deliveries,
    Reports: report,
    Activity: activity,
    Schedule: schedule,
    Team: demoTeam,
  };
  const moneyViews = [
      "Sales",
      "Statement",
      "Prices",
      "Dishes",
      "Bills",
      "Pricing",
      "Forecast",
      "Cash",
    ],
    stockViews = [
      "Orders",
      "Checks",
      "Usage",
      "Deliveries",
      "Handovers",
      "Prep",
      "Waste",
      "Suppliers",
    ];
  let parent = moneyViews.includes(view)
    ? "Money"
    : stockViews.includes(view)
      ? "Stock"
      : "More";
  let nav = pages.includes(view) ? view : parent;
  $("nav").innerHTML = pages
    .map((x, i) =>
      btn(
        "go",
        x,
        '<svg viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' +
          [
            icons[0],
            icons[1],
            icons[3],
            "M5 14a5 5 0 1 1 3-9a5 5 0 0 1 8 0a5 5 0 1 1 3 9v6H5zM5 16h14",
            icons[4],
            "M3 3h3l3 13h10l2-9H7M9 20h1M18 20h1",
            "M3 18l6-7 4 3 8-10M15 4h6v6",
            "M4 20V9M12 20V4M20 20v-8",
            icons[2],
            "M9 11a4 4 0 1 0 0-8a4 4 0 0 0 0 8M2 21a7 7 0 0 1 14 0M16 5q6 3 0 6M17 15q5 0 5 6",
            "M3 6h3m4 0h11M3 18h11m4 0h3M10 6a2 2 0 1 1-4 0a2 2 0 1 1 4 0M18 18a2 2 0 1 1-4 0a2 2 0 1 1 4 0",
          ][i] +
          '"/></svg>' +
          (sim.language === "Kiswahili"
            ? [
                "Mwanzo",
                "Fedha",
                "Stoo",
                "Jikoni",
                "Zaidi",
                "Oda",
                "Makadirio",
                "Ripoti",
                "Uliza",
                "Timu",
                "Mipangilio",
              ][i]
            : [
                "Home",
                "Money",
                "Stock",
                "Kitchen",
                "More",
                "Orders",
                "Forecast",
                "Reports",
                "Ask Aviary",
                "Team",
                "Settings",
              ][i]),
        nav === x ? "active" : "",
      ),
    )
    .join("");

  $("header").innerHTML =
    btn("go", "Home", bird + "Aviary", "brand") +
    '<div class="controls"><em>Demo · 2026</em><button data-find="1" aria-label="Search">' +
    findIcon +
    '<span>Search</span></button><button data-go="Alerts" aria-label="Alerts">' +
    glyph("M5 10a7 7 0 0 1 14 0v4l2 4H3l2-4zM10 20q2 3 4 0") +
    (sim.alerts && pending().length ? "<b>" + pending().length + "</b>" : "") +
    '</button><button data-go="Settings" aria-label="Settings">' +
    glyph(
      "M3 6h3m4 0h11M3 18h11m4 0h3M10 6a2 2 0 1 1-4 0a2 2 0 1 1 4 0M18 18a2 2 0 1 1-4 0a2 2 0 1 1 4 0",
    ) +
    "</button></div>";
  $(".logo").innerHTML = bird + "Aviary";
  $("aside footer").innerHTML = "<small>NAIROBI</small>Owner demo";
  return { extra, parent };
}
function render() {
  let f = {
    Home: home,
    Money: money,
    "Ask OS": askPage,
    Stock: stockPage,
    Pricing: pricing,
    Settings: settings,
    Suppliers: suppliers,
    Waste: waste,
    Forecast: forecast,
    Prep: prep,
    Handovers: handovers,
  };
  const { extra, parent } = ownerRender();
  let content = (extra[view] || f[view] || preferences)();
  app.innerHTML =
    (pages.slice(0, 5).includes(view)
      ? ""
      : btn("go", parent, "‹ " + parent, "back")) + content;
  if ($("#query")) matches();
}
function openPane(html) {
  pane.innerHTML = html;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
}
document.onkeydown = (e) => {
  if (e.key === "Enter" && e.target.id === "askInput") handle({ act: "ask" });
};
document.oninput = (e) => {
  if (e.target.id === "portions")
    $("#portionList").innerHTML = portionCheck(e.target.valueAsNumber);
  if (e.target.id === "lookup") lookup(e.target.value);
  if (e.target.dataset.pack != null) draftTotal();
  if (e.target.id === "query") matches();
  if (e.target.id === "price") priceCheck();
  if (e.target.id === "balance") {
    let n = +e.target.value - sum(bills(), "open_payable_kes");
    $("#left").innerHTML =
      e.target.value && e.target.validity.valid
        ? row(
            n < 0 ? "Shortfall" : "After bills",
            kes(Math.abs(n)),
            "",
            "",
            tone(n),
          )
        : "";
  }
};
document.onchange = (e) => {
  if (e.target.id === "rank") {
    menuSort = e.target.value.toLowerCase();
    $("#dishRank").innerHTML = dishRows(4);
    return;
  }
  if (e.target.id === "scope") {
    scope = +e.target.value;
    render();
    return;
  }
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
  if (moneyClick(d)) return;
  if (d.risk) {
    filter = d.risk;
    render();
    $("#query").scrollIntoView({ block: "center" });
    return;
  }
  if (d.find) {
    openPane(
      title("Search Aviary") +
        '<input id="lookup" type="search" aria-label="Search tools, dishes or stock" placeholder="Find tools, dishes or stock"><div id="lookupResults"></div>',
    );
    lookup("");
    $("#lookup").focus();
    return;
  }
  if (d.trade != null) {
    selectedDay = +d.trade;
    $("#service").innerHTML = trading();
    $("#service [aria-pressed=true]").focus({ preventScroll: true });
    return;
  }
  if (d.drawer != null) {
    selectView("Cash");
    scope = +d.drawer;
    render();
    return;
  }
  if (d.draft) {
    if (d.draft === "save") draftTotal(true);
    else if (d.draft === "reset") {
      shortage().forEach(
        (x, i) =>
          (pane.querySelector('[data-pack="' + i + '"]').value = x.packs),
      );
      draftTotal();
    } else draftSheet();
    return;
  }
  if (d.lastweek) {
    periodOverride = "Weekly";
    selectView("Reports");
    return;
  }
  if (d.interval) {
    periodOverride = d.interval;
    render();
    return;
  }
  if (d.go) {
    selectView(d.go);
    return;
  }
  if (d.result != null) {
    const a = days();
    day = D.days.indexOf(a[+d.result]);
    $("#dailyResult").innerHTML = profitBars(a);
    const next = b.getAttribute("aria-label");
    (next?.endsWith("day")
      ? $("#dailyResult [aria-label='" + next + "']")
      : $("#dailyResult [aria-pressed=true]")
    ).focus({ preventScroll: true });
    return;
  }
  if (handle(d)) return;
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
    if (!days().includes(D.days[day])) period = 0;
    if (view !== "Money") render();
    openPane(daily());
    return;
  }
  if (d.future != null) {
    let x = D.forecast[d.future];
    openPane(
      title(x.day + " · " + dt(x.date)) +
        row("Expected sales", kes(x.predicted_revenue)) +
        forecastWhy(x) +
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
    delete sim.decisions.order;
    persist();
    save();
    modal.close();
    render();
    return;
  }
  if (d.save || d.reset) {
    if (d.reset) {
      prefs = structuredClone(defaults);
      sim.goal = seed.goal;
    } else {
      if (!["#buffer", "#margin", "#goal"].every((k) => $(k).reportValidity()))
        return;
      sim.goal = +$("#goal").value;
      prefs.buffer = +$("#buffer").value;
      prefs.margin = +$("#margin").value;
    }
    delete sim.decisions.order;
    persist();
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
  if (d.period != null && view === "Money") {
    const historyPanel = b.closest("details");
    historyPanel.innerHTML =
      "<summary>Monthly comparisons, targets and busiest hours</summary>" +
      moneyHistory();
    historyPanel.querySelector(".tabs .active").focus({ preventScroll: true });
    return;
  }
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
    const route = () => {
      try {
        const v = decodeURIComponent(location.hash.slice(1));
        return Object.hasOwn(toolNames, v) ? v : "Home";
      } catch {
        return "Home";
      }
    };
    window.onpopstate = () => selectView(route(), true);
    view = route();
    render();
  })
  .catch(() => {
    app.innerHTML =
      title("Aviary couldn’t load its records.") +
      p("Refresh to retry. No values have been estimated.");
  });
