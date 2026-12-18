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
  jump = (k, t, h = "") => row(t, "›", h, "", "up", attr("go", k));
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
const search = (label) =>
  '<input type="search" aria-label="' +
  label +
  '" placeholder="' +
  label +
  '…" id="query"><div id="matches"></div>';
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
      "<b>" + I[r.ingredient_id].ingredient + "</b>",
      "Raw · " + fmt(qty) + " " + r.unit,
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
    p(
      "The raw amount is what the store issues. Prepared quantities are what reach the plate.",
    ) +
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
          "Share left after ingredients",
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
let supplyDay = 0,
  delayDays = 0,
  prepDay = 0;
function projected(x, n) {
  const w = x.plan?.week;
  return w
    ? Math.floor(n / 7) * w[6] + (n % 7 ? w[(n % 7) - 1] : 0)
    : x.rate * n;
}
// Demo dates are Nairobi service dates. Keep the original closing count for audit.
const leadDays = x => x.lead || x.cycle;
const horizon = (x, buffer = prefs.buffer) => leadDays(x) + buffer;
const entries = x => sim.stockEntries?.[x.item_id] || [];
const dayOffset = e => (Date.parse(e.when.slice(0, 10)) - Date.parse(today().day)) / 86400000;
const counted = x => sim.counts[x.item_id] ?? x.book;
const lots = x => entries(x).filter(e => e.kind === "lot");
const inbound = (x, days) => sum(entries(x).filter(e =>
  e.kind === "due" && dayOffset(e) > 0 && dayOffset(e) <= days), "qty");

// Use earliest expiry first. Only count full service days before each expiry.
function usableThrough(x, days) {
  let allocated = 0, discarded = 0;
  for (const e of lots(x).sort((a,b) => dayOffset(a) - dayOffset(b))) {
    if (dayOffset(e) > days) break;
    const use = Math.min(e.qty, Math.max(0, projected(x, Math.max(0, dayOffset(e)-1)) - allocated));
    discarded += e.qty - use;
    allocated += use;
  }
  return Math.max(0, counted(x) - discarded);
}
const prepAvailable = (x, day) => Math.max(0, counted(x) -
  sum(lots(x).filter(e => dayOffset(e) <= day),"qty"));
function purchaseGap(x, buffer = prefs.buffer) {
  const days = horizon(x, buffer);
  const goal = prefs.par[x.item_id] ?? Math.round(projected(x, days)*100)/100;
  return Math.max(0, Math.round((goal - usableThrough(x, days) - inbound(x, days))*1e5)/1e5);
}
function refreshBalances() {
  for (const x of D.stock) {
    x.book ??= x.qty;
    x.qty = usableThrough(x, 0);
    x.cover = null;
    if (!x.rate) continue;
    let lo = 0, hi = 7 * (Math.floor(x.qty / x.plan.week[6]) + 1);
    while (hi - lo > 1) {
      const mid = Math.floor((lo + hi)/2);
      if (projected(x, mid) <= usableThrough(x, mid) + 1e-8) lo = mid;
      else hi = mid;
    }
    x.cover = lo;
  }
}
function stockInputs(x) {
  const k = x.item_id, u = " " + x.recipe_unit, n = horizon(x);
  let warning = "";
  if (inbound(x,n)) {
    for (let day = 1; day <= n; day++) {
      const gap = projected(x,day) - usableThrough(x,day) - inbound(x,day-1);
      if (gap > 1e-5) {
        warning = p("Possible gap of " + fmt(gap) + u + " by day " + day +
          ". Confirm delivery before service or arrange a substitute.");
        break;
      }
    }
  }
  return row("Usable through target date", fmt(usableThrough(x,n))+u,
    "Confirmed due within " + n + " days", fmt(inbound(x,n))+u) + warning +
    p("Book count " + fmt(x.book)+u + " · Physical count " +
      (sim.counts[k] == null ? "unverified" : fmt(counted(x))+u) +
      " · No expiry recorded for " + fmt(counted(x)-sum(lots(x),"qty"))+u) +
    entries(x).map((e,i) => row(e.kind === "lot" ? "Batch expiry" : "Confirmed arrival",
      fmt(e.qty)+u, escapeText(e.when.replace("T"," ")), "Remove", "", attr("removeentry", k+"|"+i))).join("") +
    chips(btn("adjust", k, "Count, expiry or delivery →", "primary"));
}
function editBalance(x) {
  const k = x.item_id, u = " (" + x.recipe_unit + ")";
  openPane(title(x.ingredient) + p("Demo · Saved on this device. Book value and historical costs stay unchanged.") +
    field("physical","Physical count"+u,counted(x)) +
    chips(btn("recount", k, "Apply count","primary"), btn("undoqty", k, "Use book count")) +
    title("Record a batch or delivery") +
    p("Enter each batch separately. Stock expiring during a service day is excluded for that day. Only confirm orders the supplier has accepted.") +
    '<label>Record<select id="movement"><option value="lot">Batch already on hand</option><option value="due">Confirmed incoming order</option></select></label>' +
    field("movementQty","Quantity"+u,0,0.00001) +
    '<label>Expiry or arrival · Nairobi time<input id="whenDue" type="datetime-local" required></label>' +
    btn("addentry", k, "Add record","primary") + '<p id="balanceError" role="alert"></p>' +
    btn("item",k,"Back to ingredient","link"));
}
function changeBalance(d) {
  const [k, index] = (d.removeentry || d.recount || d.undoqty || d.addentry).split("|");
  const x = S[k], fail = message => { $("#balanceError").textContent = message; };
  if (d.removeentry) entries(x).splice(+index, 1);
  else if (d.addentry) {
    if (!$("#movementQty").reportValidity() || !$("#whenDue").reportValidity()) return;
    const e = {kind: $("#movement").value, qty: $("#movementQty").valueAsNumber, when: $("#whenDue").value};
    if (e.kind === "due" && dayOffset(e) <= 0) return fail("Choose an arrival after the 30 October close.");
    if (e.kind === "lot" && sum(lots(x),"qty")+e.qty > counted(x)+1e-8) return fail("Batch quantities exceed the physical count.");
    sim.stockEntries ??= {};
    (sim.stockEntries[k] ??= []).push(e);
  } else {
    if (!d.undoqty && !$("#physical").reportValidity()) return;
    const qty = d.undoqty ? x.book : $("#physical").valueAsNumber;
    if (qty < sum(lots(x),"qty")-1e-8) return fail("Remove excess batch quantities first.");
    if (d.undoqty) delete sim.counts[k];
    else sim.counts[k] = qty;
  }
  delete sim.draft;
  delete sim.decisions.order;
  refreshBalances();
  record("Stock update · " + x.ingredient);
  if (modal.open) modal.close();
  render();
}

const suggest = (x) =>
    Math.round(projected(x, horizon(x)) * 100) / 100,
  target = (x) => prefs.par[x.item_id] ?? suggest(x),
  byRisk = (a, b) =>
    (a.cover ?? Infinity) - (b.cover ?? Infinity) || a.qty - b.qty,
  shopping = () => D.stock.filter((x) => purchaseGap(x) > 0).sort(byRisk);
function supplyNote(x, delayDays = 0) {
  const u = " " + x.recipe_unit,
    n = leadDays(x) + delayDays,
    req = projected(x, n),
    diff = usableThrough(x,n) - req;
  return (
    row("On hand", fmt(x.qty) + u, x.supplier, kes(x.worth) + " book value") +
    row(
      "Expected kitchen use",
      fmt(req) + u,
      n + " days · " + (delayDays ? "delay included" : "estimated lead time"),
    ) +
    row(
      diff < 0 ? "Possible shortage" : "Expected remainder",
      fmt(Math.abs(diff)) + u,
      "Before restocking",
      "",
      diff < 0 ? "down" : "up",
    ) +
    (x.plan
      ? details(
          "Why this estimate?",
          p(
            {
              monthly: "30-day average",
              recent:
                "Last week’s pace, or the monthly average in a quiet week",
              weekday:
                "The last four matching weekdays blended with the monthly average",
            }[x.plan.method] +
              ". Kitchen issues on " +
              x.plan.active +
              " of the last 30 days. Spoilage is excluded.",
          ) +
            row(
              "Last week",
              fmt(x.plan.issued) + u,
              "Week before",
              fmt(x.plan.previous) + u,
            ) +
            row(
              "Recent pace per day",
              fmt(x.recent_rate) + u,
              "7 days or 30 if quiet",
            ) +
            row(
              "Average miss",
              fmt(x.plan.miss) + u,
              (31 - leadDays(x)) + " earlier " + leadDays(x) + "-day tests",
            ) +
            p(
              "Each ingredient starts with its monthly average. A different method must reduce historical error by over 10% with at least five active days. " +
                (x.plan.active < 5
                  ? "Use is infrequent. Check actual portions before ordering."
                  : "Check upcoming bookings before ordering."),
            ),
        )
      : "")
  );
}
// Service replay uses one shared balance. A blocked serving consumes nothing.
function replayShift(lines, recipes, stock, extras = {}) {
  const available = Object.fromEntries(
    Object.entries(stock).map(([id, x]) => [id, x.qty + (extras[id] || 0)]),
  );
  const requests = {},
    unchecked = new Set(),
    rows = [];
  let total = 0,
    risk = 0,
    served = 0,
    portions = 0;
  for (const line of [...lines].sort((a, b) =>
    a.time_eat.localeCompare(b.time_eat),
  )) {
    const paid = +line.paid_units,
      count = paid + +line.free_units;
    const price = paid ? Number(line.gross_till_kes) / paid : 0;
    const req = {},
      missing = new Set(),
      parts = recipes[line.sku] || [];
    for (const r of parts) {
      const k = r.ingredient_id;
      if (
        !stock[k] ||
        stock[k].recipe_unit !== r.unit ||
        !(+r.standard_raw_qty > 0)
      ) {
        unchecked.add(k);
        continue;
      }
      req[k] = (req[k] || 0) + Number(r.standard_raw_qty);
    }
    const tracked = Object.keys(req);
    if (!tracked.length) unchecked.add("recipe");
    const result = { ...line, missing, count, made: 0, risk: 0 };
    for (let i = 0; i < count; i++) {
      portions++;
      const gaps = tracked.filter((k) => available[k] + 1e-8 < req[k]);
      for (const k of tracked) requests[k] = (requests[k] || 0) + req[k];
      if (!tracked.length) continue;
      if (gaps.length) {
        gaps.forEach((k) => missing.add(k));
        if (i < paid) result.risk += price;
      } else {
        tracked.forEach((k) => (available[k] -= req[k]));
        result.made++;
        served++;
      }
    }
    total += Number(line.gross_till_kes);
    risk += result.risk;
    rows.push(result);
  }
  const gaps = Object.entries(requests)
    .filter(([id, n]) => n > stock[id].qty + 1e-8)
    .map(([id, n]) => {
      const x = stock[id],
        gap = n - x.qty,
        step = +x.order_increment,
        pack = step * x.base_per_buy_unit;
      const packs = Math.ceil(gap / pack - 1e-9);
      return {
        id,
        gap,
        required: n,
        add: packs * pack,
        buy: packs * step,
        packs,
      };
    });
  return { rows, unchecked, served, portions, total, risk, gaps };
}
// End of service replay
let replayIndex = 0,
  stagedPacks = new Set(),
  focusItem = "chick",
  stockQuery = "";
function replayFor(i, extras) {
  const date = D.days.at(i - 7).day;
  return replayShift(
    D.till_lines.filter((l) => l.service_date === date),
    recipeMap,
    Object.fromEntries(D.stock.map(x => [x.item_id, {
      ...x, qty: prepAvailable(x,i+1)
    }])),
    extras,
  );
}
let recipeMap;
function latestPrice(id) {
  return D.receiving
    .filter(
      (v) =>
        v.ingredient_id === id &&
        +v.accepted_qty > 0 &&
        v.supplier_price_kes !== "",
    )
    .sort((a, b) => b.received_date.localeCompare(a.received_date))[0];
}
function restockPrice(g) {
  const r = latestPrice(g.id);
  return r ? g.buy * r.supplier_price_kes : null;
}
function replayBar(r) {
  const fraction = r.total ? (100 * r.risk) / r.total : 0;
  return (
    '<svg class="serviceBar" viewBox="0 0 100 5" preserveAspectRatio="none" aria-hidden="true"><rect width="100" height="5" fill="var(--mint)"/><rect x="' +
    (100 - fraction) +
    '" width="' +
    fraction +
    '" height="5" fill="var(--coral)"/></svg>' +
    wrap("flex")(
      '<span class="up">' + kes(r.total - r.risk) + " covered*</span>",
      '<span class="down">' + kes(r.risk) + " at risk</span>",
    )
  );
}
function replayCaveat(r) {
  return p(
    "*30 Oct stock against past orders. " +
      (r.unchecked.size
        ? "Verify " +
          Array.from(
            r.unchecked,
            (k) => I[k]?.ingredient.toLowerCase() || "missing recipe",
          ).join(" and ") +
          " separately. "
        : "") +
      "Sales at risk are hypothetical.",
  );
}
function replayList(r) {
  return r.rows
    .map((t) =>
      row(
        M[t.sku].offering,
        t.made + " / " + t.count,
        t.time_eat +
          " · " +
          (t.missing.size
            ? Array.from(t.missing, (k) => S[k].ingredient).join(", ")
            : t.made === t.count
              ? "Tracked ingredients covered"
              : "Check recipe"),
        t.risk ? kes(t.risk) + " at risk" : "View recipe ›",
        t.missing.size ? "down" : "up",
        attr("sku", t.sku),
      ),
    )
    .join("");
}
function replayPage() {
  const base = replayFor(replayIndex),
    selected = base.gaps.filter((g) => stagedPacks.has(g.id)),
    r = replayFor(
      replayIndex,
      Object.fromEntries(selected.map((g) => [g.id, g.add])),
    ),
    cost = selected.some((g) => restockPrice(g) == null)
      ? null
      : selected.reduce((s, g) => s + restockPrice(g), 0);
  return (
    lead("Can we serve it?", "Replay one shift at a time · No purchases sent") +
    wrap("weekdayPicker")(
      ...D.forecast.map((d, i) =>
        btn(
          "replay",
          i,
          d.day.slice(0, 3) +
            "<br><small>" +
            D.days.at(i - 7).day.slice(-2) +
            " Oct</small>",
          i === replayIndex ? "chosen" : "",
        ),
      ),
    ) +
    pad(
      hero(
        tag("If " + dt(D.days.at(replayIndex - 7).day) + " repeated"),
        wrap("flex")(
          title(r.served + " of " + r.portions + " portions covered*"),
          "<strong>" + kes(r.total) + " in orders</strong>",
        ),
        replayBar(r),
        replayCaveat(r),
      ),
      grid(
        box(
          title("Test a top-up"),
          p(
            "Choose what arrives before service. Quantities round up to supplier pack sizes.",
          ),
          base.gaps
            .map((g) => {
              const x = S[g.id],
                price = restockPrice(g);
              return wrap("packTest")(
                btn(
                  "togglepack",
                  g.id,
                  "<strong>" +
                    (stagedPacks.has(g.id) ? "✓ " : "＋ ") +
                    x.ingredient +
                    "</strong><span>" +
                    (price === null ? "No price" : kes(price)) +
                    "</span><small>" +
                    fmt(g.gap) +
                    " " +
                    x.recipe_unit +
                    " short · Add " +
                    fmt(g.buy, 4) +
                    " " +
                    x.buy_unit +
                    "</small>",
                  stagedPacks.has(g.id) ? "picked" : "",
                ),
                btn("item", g.id, "Why?", "link"),
              );
            })
            .join("") || p("No tracked ingredient needs topping up."),
          base.gaps.length
            ? chips(
                btn("packset", "all", "Test all", "primary"),
                btn("packset", "reset", "Reset"),
              )
            : "",
          '<div aria-live="polite">' +
            row(
              "Estimated purchase",
              cost === null ? "Check prices" : kes(cost),
              "Last accepted prices",
            ) +
            row(
              "Sales at risk",
              kes(base.risk) + " → " + kes(r.risk),
              "Same orders, same sequence",
            ) +
            "</div>",
          link("Orders", "Compare with par orders"),
        ),
        box(
          title("Orders in service order"),
          p(
            "Each serving uses stock once. A blocked serving leaves its ingredients available for the next order.",
          ),
          replayList(r),
          link("Prep", "Try different portions"),
        ),
      ),
    )
  );
}
function priorityItem() {
  return (
    D.stock
      .filter((x) => x.rate && x.cover < leadDays(x))
      .sort((a, b) => b.plan.active - a.plan.active || byRisk(a, b))[0] ||
    shopping()[0] ||
    D.stock[0]
  );
}
function stockPage() {
  const r = replayFor(0),
    blocked = r.rows
      .filter((t) => t.missing.size)
      .sort((a, b) => b.risk - a.risk)[0],
    atRisk = D.stock.filter((x) => x.rate && x.cover < leadDays(x)),
    idle = D.stock.filter((x) => !x.rate && x.qty > 0),
    focus = priorityItem(),
    a = D.days.slice(-7),
    used = sum(
      D.ingredient_handovers.filter((t) => batchDates[t.batch_id] >= a[0].day),
      "issued_food_kes",
    );
  const trend = D.forecast.map(
    (d, i) => D.stock.filter((x) => x.rate && x.cover <= i).length,
  );
  return (
    lead(
      "Stock",
      "30 Oct 2026 · After close",
      btn("go", "Levels", "All " + D.stock.length + " counts →", "link"),
    ) +
    wrap("stockStory")(
      wrap("stockLead")(
        wrap("scenario")(
          tag("If last Saturday repeats"),
          "<h2><strong>" +
            r.served +
            "</strong> of " +
            r.portions +
            " portions covered*</h2>",
          replayBar(r),
          blocked
            ? '<div class="blockedDish"><b>' +
                M[blocked.sku].offering +
                "</b>" +
                Array.from(blocked.missing, (id) => {
                  const g = r.gaps.find((g) => g.id === id);
                  return row(
                    S[id].ingredient,
                    fmt(g.gap) + " " + S[id].recipe_unit + " short ›",
                    "",
                    "",
                    "down",
                    attr("item", id),
                  );
                }).join("") +
                "</div>"
            : p("The recorded orders fit the tracked count."),
          btn("go", "Replay", "Test a top-up →", "primary"),
          replayCaveat(r),
        ),
        wrap("stockForecast")(
          tag("Next seven days"),
          title(atRisk.length + " ingredients may run short before delivery"),
          p(
            "Based on historical order-to-receipt times. Arrival dates are unconfirmed.",
          ),
          '<div class="miniCover">' +
            trend
              .map((v, i) =>
                btn(
                  "coverday",
                  i,
                  "<b>" +
                    v +
                    '</b><svg viewBox="0 0 30 80" preserveAspectRatio="none"><rect y="' +
                    (80 - (78 * v) / (trend[6] || 1)) +
                    '" width="30" height="' +
                    (78 * v) / (trend[6] || 1) +
                    '" rx="4"/></svg><small>' +
                    D.forecast[i].day.slice(0, 3) +
                    "</small>",
                ),
              )
              .join("") +
            "</div>",
          p("Bars count shortages by day if nothing arrives."),
          link("Outlook", "Simulate a delay"),
        ),
      ),
      wrap("stockMetrics")(
        btn(
          "topups",
          "1",
          tag("Stock value") +
            "<b>" +
            kes(sum(D.stock, "worth")) +
            "</b><small>" +
            shopping().length +
            " items due for top-up ›</small>",
        ),
        btn(
          "idle",
          "1",
          tag("No use in 30 days") +
            "<b>" +
            kes(sum(idle, "worth")) +
            "</b><small>" +
            idle.length +
            " items still on hand ›</small>",
        ),
        btn(
          "go",
          "Usage",
          tag("Sent to kitchen · 7d") +
            "<b>" +
            kes(used) +
            "</b><small>See what changed ›</small>",
        ),
        btn(
          "go",
          "Waste",
          tag("Waste · 7d") +
            "<b>" +
            kes(sum(a, "waste") + sum(a, "spoil")) +
            "</b><small>Discards and spoilage ›</small>",
        ),
      ),
      grid(
        box(
          tag("Before service"),
          title(focus.ingredient),
          p(
            "Used on " +
              focus.plan.active +
              " of the last 30 days. " +
              fmt(focus.qty) +
              " " +
              focus.recipe_unit +
              " left against " +
              fmt(projected(focus, leadDays(focus))) +
              " " +
              focus.recipe_unit +
              " expected over " +
              leadDays(focus) +
              " days.",
          ),
          btn("item", focus.item_id, "Trace use and dish impact →", "link"),
          '<div id="stockIdea"></div>',
        ),
        box(
          title("Run the shift"),
          jump("Prep", "Plan portions", "Check shared ingredients"),
          jump("Handovers", "Review kitchen handovers"),
          jump("Orders", "Build the reorder list"),
          jump("Targets", "Set stock targets"),
          jump("Checks", "Reconcile counts"),
        ),
      ),
    )
  );
}
let batchDates;
function levelsPage() {
  return (
    lead(
      "Stock levels",
      "30 Oct · Search across all ingredients and suppliers",
    ) +
    pad(
      stockOverview(),
      box(
        chips(
          ...["Top up", "All", "Idle", "No usage"].map((x) =>
            btn("filter", x, x, filter === x ? "active" : ""),
          ),
        ),
        search("Search all ingredients or suppliers"),
      ),
    )
  );
}
function flowFor(id) {
  const x = S[id],
    u = " " + x.recipe_unit,
    dates = D.days.slice(-14).map((d) => d.day),
    batches = index(D.production_batches, "batch_id"),
    moves = D.ingredient_handovers
      .filter(
        (t) => t.ingredient_id === id && dates.includes(batchDates[t.batch_id]),
      )
      .map((t) => ({
        ...t,
        ...{ date: batchDates[t.batch_id], sku: batches[t.batch_id].sku },
      })),
    amounts = dates.map((d) =>
      sum(
        moves.filter((t) => t.date === d),
        "raw_issued_qty",
      ),
    ),
    max = Math.max(...amounts, 1),
    drivers = Object.entries(group(moves, "sku"))
      .map(([sku, rows]) => {
        const prev = sum(
            rows.filter((t) => t.date < dates[7]),
            "raw_issued_qty",
          ),
          now = sum(
            rows.filter((t) => t.date >= dates[7]),
            "raw_issued_qty",
          );
        return { sku, prev, now, delta: now - prev };
      })
      .sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta));
  const total = sum(drivers, "delta"),
    lead = drivers.find((t) => t.delta * total > 0);
  return box(
    tag("Kitchen use · Before trim"),
    title(fmt(x.plan.previous) + " → " + fmt(x.plan.issued) + u),
    '<div class="usageBars">' +
      amounts
        .map((q, i) =>
          btn(
            "issueday",
            i,
            '<svg viewBox="0 0 18 76" preserveAspectRatio="none"><rect y="' +
              (76 - (75 * q) / max) +
              '" height="' +
              (75 * q) / max +
              '" width="18" rx="2"/></svg><small>' +
              dates[i].slice(-2) +
              "</small>",
            i >= 7 ? "current" : "",
          ),
        )
        .join("") +
      "</div>",
    wrap("flex")("<small>17–23 Oct</small>", "<small>24–30 Oct</small>"),
    p(
      lead
        ? M[lead.sku].offering +
            " had the largest " +
            (total > 0 ? "increase" : "decrease") +
            " in use, " +
            fmt(Math.abs(lead.delta)) +
            u +
            "."
        : drivers.length
          ? "Total use was unchanged."
          : "No kitchen issues over these two weeks.",
    ),
    drivers
      .map((t) =>
        row(
          M[t.sku].offering,
          fmt(t.now) + u,
          "Previous week " + fmt(t.prev) + u,
          (t.delta > 0 ? "+" : "") + fmt(t.delta) + u + " ›",
          "",
          attr("sku", t.sku),
        ),
      )
      .join(""),
    details(
      "What left the store? · 14 days",
      row(
        "Issued",
        fmt(sum(moves, "raw_issued_qty")) + u,
        "Kitchen cost",
        kes(sum(moves, "issued_food_kes")),
      ) +
        row(
          "Received after trim",
          fmt(sum(moves, "received_by_station_qty")) + u,
          "Trim",
          fmt(sum(moves, "prep_trim_qty")) + u,
        ) +
        row(
          "Spoilage",
          fmt(
            sum(
              x.losses.filter((l) => l.day >= dates[0]),
              "qty",
            ),
          ) + u,
          "Excluded from demand",
        ),
    ),
    link("Handovers", "Open handovers"),
  );
}
function dishLimits(id) {
  const dishes = D.menu
    .filter((m) => recipeMap[m.sku]?.some((r) => r.ingredient_id === id))
    .sort((a, b) => b.sold - a.sold);
  return box(
    tag("Dish capacity"),
    title("What can we serve?"),
    p(
      "Each recipe starts with the full count. Limits exclude uncounted ingredients. Use Prep to combine dishes.",
    ),
    ...dishes.map((m) => {
      const parts = recipeMap[m.sku],
        checked = parts
          .filter(
            (r) =>
              S[r.ingredient_id]?.recipe_unit === r.unit &&
              +r.standard_raw_qty > 0,
          )
          .map((r) => ({
            k: r.ingredient_id,
            n: Math.floor(prepAvailable(S[r.ingredient_id],1) / r.standard_raw_qty),
          }))
          .sort((a, b) => a.n - b.n);
      const first = checked[0],
        own = checked.find((t) => t.k === id);
      if (!own) return row(m.offering, "Check units");
      return row(
        m.offering,
        first.n + " portions",
        own.n +
          " from " +
          S[id].ingredient +
          " alone · " +
          m.sold +
          " sold in 60 days",
        (first.n ? "Limited by " : "Short of ") +
          checked
            .filter((t) => t.n === first.n)
            .map((t) => S[t.k].ingredient)
            .join(", ") +
          " ›",
        first.n ? "up" : "down",
        attr("sku", m.sku),
      );
    }),
    link("Prep", "Combine dishes"),
  );
}
function ingredientPage() {
  const x = S[focusItem] || priorityItem(),
    id = x.item_id,
    u = " " + x.recipe_unit,
    gap = projected(x, leadDays(x)) - usableThrough(x,leadDays(x)),
    days = D.days.slice(-30).map((d) => d.day),
    byDay = days.map((d) =>
      sum(
        D.ingredient_handovers.filter(
          (t) => t.ingredient_id === id && batchDates[t.batch_id] === d,
        ),
        "raw_issued_qty",
      ),
    ),
    windows = byDay
      .slice(x.cycle - 1)
      .map((_, i) => byDay.slice(i, i + x.cycle).reduce((a, b) => a + b, 0)),
    exceeded = windows.filter((n) => n > x.qty + 1e-8).length;
  return (
    lead(
      x.ingredient,
      x.supplier + " · 30 Oct close",
      btn("go", "Levels", "All counts →", "link"),
    ) +
    pad(
      hero(
        tag("On hand · " + kes(x.worth)),
        title(fmt(x.qty) + u + " left"),
        bar(x.qty, Math.max(target(x), x.qty, 1)),
        wrap("flex")(
          "<small>Target " + fmt(target(x)) + u + "</small>",
          "<small>" + x.cycle + "-day supplier cycle</small>",
        ),
        p(
          (gap > 0
            ? "Expect a gap of " +
              fmt(gap) +
              u +
              " before estimated arrival. Confirm the next drop and check planned portions."
            : x.rate
              ? "Expected use fits the current count through estimated arrival."
              : "No recorded kitchen use in 30 days. Check upcoming orders before buying.") +
            " In " +
            exceeded +
            " of the last " +
            windows.length +
            " overlapping " +
            x.cycle +
            "-day periods, the kitchen used more than you have now.",
        ),
        chips(
          go("Prep", "Check portions"),
          go("Orders", "Reorder list"),
          go("Outlook", "Test a delay"),
        ),
      ),
      grid(
        stack(flowFor(id), dishLimits(id)),
        box(title("Target and purchase size"), stockDetail(id)),
      ),
    )
  );
}
function stockOutlook() {
  const risk = D.stock.filter((x) => x.rate && x.cover < 7).sort(byRisk),
    days = D.forecast.map((d, i) => risk.filter((x) => x.cover <= i)),
    active = days[supplyDay],
    late = D.stock
      .filter((x) => x.cover != null && x.cover < leadDays(x) + delayDays)
      .sort(byRisk),
    extra = late.filter((x) => x.cover >= leadDays(x));
  return (
    lead("Stock forecast", "31 Oct – 6 Nov · Assuming no new deliveries") +
    pad(
      hero(
        tag("Ingredients short by end of day"),
        title(active.length + " by " + D.forecast[supplyDay].day),
        wrap("runway")(
          ...days.map((a, i) =>
            btn(
              "supply",
              i,
              "<b>" +
                a.length +
                '</b><svg viewBox="0 0 32 80" preserveAspectRatio="none"><rect x="0" y="' +
                (80 - (78 * a.length) / (risk.length || 1)) +
                '" width="32" height="' +
                (78 * a.length) / (risk.length || 1) +
                '" rx="4"/></svg><span>' +
                D.forecast[i].day.slice(0, 3) +
                "</span>",
              i === supplyDay ? "chosen" : "",
            ),
          ),
        ),
        p(
          "Select a day to see all gaps by then. Quantities are estimates, not pack sizes.",
        ),
      ),
      grid(
        box(
          title("At risk by " + dt(D.forecast[supplyDay].date)),
          active
            .map((x) =>
              row(
                x.ingredient,
                fmt(projected(x, supplyDay + 1) - usableThrough(x,supplyDay+1)) +
                  " " +
                  x.recipe_unit +
                  " short",
                x.qty
                  ? "First short · " + dt(D.forecast[Math.floor(x.cover)].date)
                  : "Already empty",
                fmt(x.qty) + " on hand ›",
                "down",
                attr("item", x.item_id),
              ),
            )
            .join("") || p("No projected gaps."),
        ),
        stack(
          box(
            tag("Delivery planning"),
            title("What if deliveries slip?"),
            chips(
              ...[0, 1, 2, 3].map((n) =>
                btn(
                  "delay",
                  n,
                  n ? "+" + n + "d" : "Usual",
                  delayDays === n ? "active" : "",
                ),
              ),
            ),
            row(
              "Below expected need",
              late.length,
              "Before estimated arrival",
              extra.length + " additional",
            ),
            p(
              "Timing starts at close and uses historical order-to-receipt days. Confirm arrival with the supplier. This test leaves your order unchanged.",
            ),
            (delayDays ? extra : late)
              .map((x) =>
                row(
                  x.ingredient,
                  fmt(projected(x, leadDays(x) + delayDays) - usableThrough(x,leadDays(x)+delayDays)) +
                    " " +
                    x.recipe_unit,
                  x.supplier,
                  "Gap · " + (leadDays(x) + delayDays) + " days ›",
                  "down",
                  attr("item", x.item_id),
                ),
              )
              .join("") || p("No additional shortages."),
            link("Orders", "Review normal orders"),
          ),
          box(
            title("Before changing prep"),
            p(
              "Averages can hide a single large order. Check all the ingredients for your planned portions.",
            ),
            link("Prep", "Check dishes together"),
          ),
        ),
      ),
    )
  );
}
function matches() {
  const q = $("#query").value.trim().toLowerCase();
  const a = q
    ? D.stock.filter((x) =>
        (x.ingredient + " " + x.supplier).toLowerCase().includes(q),
      )
    : filter === "Idle"
      ? D.stock.filter((x) => !x.rate && x.qty > 0)
      : filter === "Top up"
        ? shopping()
        : filter === "All"
          ? D.stock
          : filter === "No usage"
            ? D.stock.filter((x) => !x.rate)
            : shopping().filter((x) => stockRisk(x) === filter);
  $("#matches").innerHTML =
    "<small>" + a.length + " results</small>" + a.map(inventoryLine).join("");
}
function stockDetail(id) {
  let x = S[id],
    u = " " + x.recipe_unit,
    short = Math.max(0, purchaseGap(x)),
    step = +x.order_increment;
  let order = step
    ? Math.ceil(short / (x.base_per_buy_unit * step) - 1e-9) * step
    : short / x.base_per_buy_unit;
  return (
    stockInputs(x) +
    p(x.lead_orders ? "Median arrival in " + x.lead + " day(s) across " + x.lead_orders + " supplier orders. Delivery cycle · " + x.cycle + " days." : "No order history. Using delivery frequency as an estimate.") +
    supplyNote(x) +
    row(
      "Expected per day",
      fmt(x.rate) + u,
      "Estimated time left",
      x.cover == null
        ? "No estimate"
        : x.qty <= 0
          ? "Empty"
          : x.cover === 0
            ? "Under a day"
            : fmt(x.cover) + (x.cover === 1 ? " full day" : " full days"),
    ) +
    row(
      "Suggested target",
      fmt(suggest(x)) + u,
      leadDays(x) + " day(s) to arrive + " + prefs.buffer + " spare days",
    ) +
    row(
      "Current target",
      fmt(target(x)) + u,
      short ? "Order to the next pack size" : "Target covered by stock or receipts",
      short ? fmt(order) + " " + x.buy_unit : "",
      short ? "down" : "up",
    ) +
    (short && order * x.base_per_buy_unit > short + 0.01
      ? p(
          "Rounding to the next pack leaves " +
            fmt(order * x.base_per_buy_unit - short) +
            u +
            " above target. Check shelf life before buying. ",
        )
      : "") +
    "<label>Set your own target (" +
    x.recipe_unit +
    ')<input id="par" type="number" required min="0" step="any" max="10000000" value="' +
    target(x) +
    '"></label>' +
    chips(btn("set", id, "Save target"), btn("auto", id, "Use suggestion")) +
    p("Changes only affect this browser.") +
    details(
      "Which dishes used it? · 60 days",
      Object.entries(
        group(
          D.ingredient_handovers
            .filter((t) => t.ingredient_id === id && +t.raw_issued_qty > 0)
            .map((t) => ({
              ...t,
              sku: D.production_batches.find((b) => b.batch_id === t.batch_id)
                .sku,
            })),
          "sku",
        ),
      )
        .sort(
          (a, b) => sum(b[1], "issued_food_kes") - sum(a[1], "issued_food_kes"),
        )
        .map(([k, a]) =>
          row(
            M[k].offering,
            fmt(sum(a, "raw_issued_qty")) + u,
            fmt(M[k].sold) + " sold · " + kes(M[k].gross) + " sales",
            kes(sum(a, "issued_food_kes")) + " issued ›",
            "",
            attr("sku", k),
          ),
        )
        .join("") || p("No recorded kitchen issues."),
    ) +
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
function prepRecords() {
  const dates = D.days.filter(
      (d) =>
        new Date(d.day + "T12:00Z").getUTCDay() ===
        new Date(D.forecast[prepDay].date + "T12:00Z").getUTCDay(),
    ),
    lines = group(
      D.till_lines.filter((x) => dates.some((d) => d.day === x.service_date)),
      "sku",
    );
  return Object.entries(lines)
    .map(([k, v]) => {
      const series = dates
        .map((d) => v.filter((x) => x.service_date === d.day))
        .map((a) => sum(a, "paid_units") + sum(a, "free_units"));
      return {
        k,
        series,
        total: series.reduce((a, b) => a + b, 0),
        last: series.at(-1),
      };
    })
    .sort((a, b) => b.total - a.total);
}
function planSummary() {
  const el = $("#planAnchor");
  if (!el) return;
  const n = Object.values(sim.portions?.[prepDay] || {}).reduce(
    (a, b) => a + b,
    0,
  );
  el.innerHTML = n
    ? btn("checkplan", "1", n + " portions · Check ingredients ↑", "primary")
    : "";
}
function prepCheck() {
  const needs = {},
    plan = sim.portions?.[prepDay] || {};
  const missing = new Set(),
    uncounted = {};
  let total = 0;
  for (const [id, n] of Object.entries(plan)) {
    if (!n) continue;
    total += n;
    const lines = D.recipes.filter((x) => x.sku === id);
    if (!lines.length) missing.add(M[id].offering);
    for (const r of lines) {
      const k = r.ingredient_id;
      if (!S[k] || S[k].recipe_unit !== r.unit || !(+r.standard_raw_qty > 0)) {
        if (!S[k] && I[k]?.recipe_unit === r.unit && +r.standard_raw_qty > 0)
          uncounted[k] = (uncounted[k] || 0) + n * r.standard_raw_qty;
        else missing.add(M[id].offering);
        continue;
      }
      needs[k] = (needs[k] || 0) + n * r.standard_raw_qty;
    }
  }
  if (!total)
    return p("Choose portions to compare the whole list with the store count.");
  const available = id => prepAvailable(S[id], prepDay+1);
  const list = Object.entries(needs).sort(
      ([a, q], [b, v]) => Number(v > available(b)) - Number(q > available(a)),
    ),
    gaps = list.filter(([id, n]) => n > available(id));
  return (
    row(
      "Planned portions",
      total,
      "Ingredients short",
      gaps.length,
      gaps.length ? "down" : "up",
    ) +
    (missing.size
      ? p("Check recipe quantities for " + [...missing].join(", ") + ".")
      : "") +
    Object.entries(uncounted)
      .map(([k, n]) =>
        row(
          I[k].ingredient,
          fmt(n) + " " + I[k].recipe_unit,
          "No store count",
          "Check separately",
        ),
      )
      .join("") +
    list
      .map(([id, n]) => {
        const x = S[id],
          u = " " + x.recipe_unit;
        return row(
          x.ingredient,
          fmt(n) + " " + x.recipe_unit,
          fmt(available(id)) + u + " usable that day",
          n > available(id) ? fmt(n - available(id)) + u + " short" : "Enough",
          n > available(id) ? "down" : "up",
          attr("item", id),
        );
      })
      .join("") +
    link("Orders", "Check reorder list")
  );
}
function plateCheck(k) {
  const rows = D.recipes.filter((r) => r.sku === k && +r.standard_raw_qty > 0),
    limited = rows
      .filter((r) => S[r.ingredient_id]?.recipe_unit === r.unit)
      .map((r) => ({
        name: S[r.ingredient_id].ingredient,
        n: Math.floor(prepAvailable(S[r.ingredient_id],1) / r.standard_raw_qty),
      }))
      .sort((a, b) => a.n - b.n)[0];
  return !limited
    ? "Verify recipe"
    : limited.n === 0
      ? "Short for one · " + limited.name
      : "Up to " + fmt(limited.n) + " from " + limited.name;
}
function prep() {
  const a = prepRecords(),
    d = D.forecast[prepDay];
  return (
    lead(
      "Prep list",
      d.day +
        " · " +
        dt(d.date) +
        " · " +
        a[0].series.length +
        " earlier " +
        d.day +
        "s",
    ) +
    wrap("weekdayPicker")(
      ...D.forecast.map((x, i) =>
        btn("prepday", i, x.day.slice(0, 3), i === prepDay ? "chosen" : ""),
      ),
    ) +
    '<div class="planAnchor" id="planAnchor"></div>' +
    grid(
      box(
        title("Plan " + d.day),
        p(
          "Paid and free portions on matching days, oldest first. Try the last shift as a scenario. Each day is an independent check against current stock, excluding batches expiring by that day. Check bookings before prep.",
        ),
        chips(
          btn("fill", "prior", "Use last " + d.day + "’s orders"),
          btn("fill", "clear", "Clear"),
        ),
        a
          .map(({ k, series, last }) =>
            wrap("dishPlan")(
              btn(
                "sku",
                k,
                "<b>" +
                  M[k].offering +
                  " ›</b>" +
                  wrap("prepStrip")(
                    ...series.map(
                      (v) =>
                        '<span class="' +
                        (v ? "up" : "") +
                        '">' +
                        v +
                        "</span>",
                    ),
                  ) +
                  "<small>Served on " +
                  series.filter(Boolean).length +
                  " of " +
                  series.length +
                  " · " +
                  (last ? last + " last time" : "None last time") +
                  "</small><small>" +
                  plateCheck(k) +
                  "</small>",
              ),
              '<label>Portions<input data-portion="' +
                k +
                '" aria-label="Portions for ' +
                escapeText(M[k].offering) +
                '" type="number" step="1" min="0" max="500" required value="' +
                (sim.portions?.[prepDay]?.[k] || 0) +
                '"></label>',
            ),
          )
          .join(""),
      ),
      wrap("stack prepSummary")(
        hero(
          tag("Shared ingredients"),
          title("Can we make it all?"),
          '<div id="needs" aria-live="polite">' + prepCheck() + "</div>",
        ),
        box(
          p(
            "Each day starts from the 30 Oct count. Dish limits use tracked ingredients only. Plans stay on this device.",
          ),
          link("Outlook", "See the stock forecast"),
        ),
      ),
    )
  );
}
function suppliers() {
  let a = D.supplier_invoices,
    open = a.filter((x) => +x.open_payable_kes > 0);
  return (
    lead("Suppliers", "60 days · As of 30 October") +
    chips(
      go("Prices", "Supplier prices"),
      go("Deliveries", "Delivery checks"),
      go("Orders", "Reorder list"),
    ) +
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
    stats(
      card(
        "Served",
        fmt(sum(a, "paid_units") + sum(a, "free_units")),
        sum(a, "free_units") + " free portions",
      ),
      card(
        "Staff meals",
        fmt(sum(a, "staff_units")),
        kes(sum(a, "staff_food_kes")),
      ),
      card(
        "Discarded",
        fmt(sum(a, "discarded_units")),
        kes(sum(a, "discard_food_kes")),
      ),
    ) +
    box(
      row(
        a.length + " batches",
        kes(sum(a, "ingredient_cost_kes")),
        sum(a, "units_prepared") + " portions prepared",
        "Ingredient cost",
      ),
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
                    t.received_by_station_qty === ""
                      ? "Direct use"
                      : fmt(t.received_by_station_qty) +
                          " " +
                          I[t.ingredient_id].recipe_unit,
                    t.raw_issued_qty === ""
                      ? "No store transfer"
                      : "Issued " +
                          fmt(t.raw_issued_qty) +
                          " " +
                          I[t.ingredient_id].recipe_unit,
                    t.prep_trim_qty === ""
                      ? ""
                      : "Trim " +
                          fmt(t.prep_trim_qty) +
                          " " +
                          I[t.ingredient_id].recipe_unit,
                  ),
                )
                .join(""),
          ),
        )
        .join(""),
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
          " ingredients are due for top-up. Start with " +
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
    lead("Ask Aviary", "Answers calculated from 60 days of records") +
    (topic
      ? hero(tag("Ask OS · From your records"), explanation(topic)) + "<br>"
      : "") +
    box(
      '<label>Try a dish, ingredient, cash, waste or profit<input id="askInput" maxlength="120" placeholder="What was October profit?"></label>',
      action("ask", "Find answer"),
      '<div id="reply" aria-live="polite"></div>',
    ) +
    "<br>" +
    ideaPanel() +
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
  Home: "Ask", Overview: "Shift overview", Inventory: "Stock analysis", Ledger: "Money tools", Invoices: "Invoices",
  Money: "Money",
  Stock: "Stock",
  Levels: "Stock levels",
  Replay: "Service replay",
  Ingredient: "Ingredient details",
  Outlook: "Stock forecast",
  Prep: "Kitchen prep",
  Sales: "Sales & tickets",
  Statement: "Profit and loss",
  Orders: "Supplier orders",
  Pricing: "Recipes & pricing",
  Dishes: "Menu performance",
  Targets: "Store par levels",
  Goals: "Money goals",
  Suggestions: "Suggestions",
  Dish: "Recipe details",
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
        (purchaseGap(x)) / x.base_per_buy_unit / step - 1e-9,
      );
      const last = latestPrice(x.item_id);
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
      p(shopping().length + " due for top-up"),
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
        n ? n + " due for top-up after delivery" : "Draft covers these items",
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
  if (!purchaseGap(x)) return "On target";
  if (x.qty <= 0) return "Out";
  if (x.cover == null) return "Check usage";
  return x.cover < leadDays(x) ? "Before delivery" : "Buffer";
}
function stockOverview() {
  const a = shopping();
  const labels = [
    ["Out", "Empty · Order needed"],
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
        tag("Needs ordering"),
        '<div class="value ' +
          (a.length ? "down" : "up") +
          '">' +
          a.length +
          " <small>of " +
          D.stock.length +
          " ingredients</small></div>",
        kes(sum(D.stock, "worth")) + " at book value",
        p(
          "Of " +
            D.stock.filter((x) => x.qty === 0).length +
            " empty items, " +
            shortage().length +
            " are due for top-up.",
        ),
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
        p("Orders use historical arrival times. Confirmed deliveries reduce purchase needs. Open any ingredient to update counts, batches or deliveries."),
      ),
    ),
  );
}
function inventoryLine(x) {
  const goal = target(x),
    unit = " " + x.recipe_unit,
    low = purchaseGap(x) > 0;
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
          (x.cover == null
            ? "No estimate"
            : x.qty <= 0
              ? "Empty"
              : x.cover === 0
                ? "Under a day"
                : fmt(x.cover) + (x.cover === 1 ? " full day" : " full days")) +
          "</small>",
        "<small>Target " + fmt(goal) + unit + "</small>",
      ) +
      (low
        ? '<small class="short">' +
          fmt(purchaseGap(x)) +
          unit +
          " short · " +
          leadDays(x) +
          "-day wait</small>"
        : ""),
    "inventoryLine",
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
let forecastIndex = 0;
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
        (x.signals
          ? "Estimate ± average daily miss · "
          : "Estimated range · ") +
          fmt(x.confidence_low) +
          " – " +
          fmt(x.confidence_high),
      ) +
      "</div>",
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
        askButton("bills"),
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
        askButton("passata"),
      ),
    );
  }
  return box(
    wrap("flex")(title("Suggestions"), badge("As of " + dt(today().day))),
    tips.join("") || p("No upcoming bills or passata increases to review."),
    view === "Money" ? link("Suggestions", "All suggestions") : "",
  );
}
let spanMode = "day",
  anchorDay = 59,
  catalogType = "Food menu",
  sortMode = "contribution",
  focusSku = "F040",
  topic = "",
  dishOrigin = "Pricing";
const spans = {
  day: "Daily",
  week: "Weekly",
  month: "Monthly",
  7: "7 days",
  30: "30 days",
  60: "60 days",
  year: "Yearly",
};
function financePeriod(mode = spanMode, end = anchorDay) {
  const d = D.days[end].day;
  let start = end,
    stop = end;
  if (mode === "7" || mode === "30" || mode === "60")
    start = Math.max(0, end - Number(mode) + 1);
  else if (mode === "week") {
    const mon = end - ((new Date(d + "T12:00Z").getUTCDay() + 6) % 7);
    start = Math.max(0, mon);
    stop = Math.min(59, mon + 6);
  } else if (mode === "month" || mode === "year") {
    const prefix = d.slice(0, mode === "month" ? 7 : 4);
    start = D.days.findIndex((x) => x.day.startsWith(prefix));
    stop = D.days.findLastIndex((x) => x.day.startsWith(prefix));
  }
  return D.days.slice(start, stop + 1);
}
const moneyDates = () => financePeriod();
function dateCaption(a) {
  return (
    (a.length === 1 ? dt(a[0].day) : dt(a[0].day) + " – " + dt(a.at(-1).day)) +
    " 2026"
  );
}
const inPeriod = (a, items) =>
  items.filter(
    (t) => t.service_date >= a[0].day && t.service_date <= a.at(-1).day,
  );
function dateTools(a) {
  const from = D.days.indexOf(a[0]),
    to = D.days.indexOf(a.at(-1)),
    cal = ["year", "week", "month"].includes(spanMode),
    step = cal ? 1 : a.length;
  const earlier = cal ? from - 1 : to - step,
    later = cal ? to + 1 : to + step;
  const button = (n, t) =>
    '<button data-anchor="' +
    n +
    '" ' +
    (n < 0 || n > 59 || (spanMode === "30" && n < 29) ? "disabled" : "") +
    ">" +
    t +
    "</button>";
  return (
    wrap("intervals")(
      ...["day", "week", "month", "7", "30", "60", "year"].map((k) =>
        btn("spanmode", k, spans[k], spanMode === k ? "chosen" : ""),
      ),
    ) +
    wrap("dateScope")(
      button(earlier, "‹ Earlier"),
      "<b>" + dateCaption(a) + "</b>",
      button(later, "Later ›"),
    ) +
    (spanMode === "year"
      ? p(
          "Partial year · Only 60 trading days are available. No annual projection.",
        )
      : spanMode === "week" && a.length < 7
        ? p("Partial calendar week · " + a.length + " days recorded.")
        : spanMode === "month" && to === 59
          ? p("October through the 30th · The 31st isn’t in the sample.")
          : "")
  );
}
const financialHead = (name, a) => lead(name, "Aviary · KES") + dateTools(a);
function previous(a) {
  const i = D.days.indexOf(a[0]);
  return i >= a.length ? D.days.slice(i - a.length, i) : [];
}
function financialSummary(a) {
  const s = sum(a, "sales"),
    n = sum(a, "net"),
    prior = previous(a),
    delta = n - sum(prior, "net");
  return hero(
    wrap("flex")(
      tag(n < 0 ? "Operating loss" : "Operating profit"),
      link("Statement", "Full P&L"),
    ),
    '<div class="moneyAmount ' +
      tone(n) +
      '"><span>KES</span> ' +
      fmt(n) +
      "</div>",
    prior.length
      ? p(signedValue(delta, 2) + " compared with " + dateCaption(prior))
      : "",
    wrap("moneyStrip")(
      mini("Sales", "<b>" + fmt(s) + "</b>"),
      mini("Costs + reserve", "<b>" + fmt(s - n) + "</b>"),
      mini("Margin", "<b>" + pct(n / s) + "</b>"),
    ),
    p("Includes a 15% illustrative reserve."),
    link("Sales", "Explore sales"),
  );
}
function totalsBar(list, scale) {
  return list
    .map(([l, v, sub, action]) =>
      wrap("quant")(
        row(
          l,
          kes(v),
          sub || "",
          action ? "Open ›" : "",
          v < 0 ? "down" : "",
          action || "",
        ),
        bar(Math.abs(v), scale),
      ),
    )
    .join("");
}
function resultStory(a) {
  const prev = previous(a),
    sales = sum(a, "sales"),
    net = sum(a, "net"),
    cost = sales - net;
  if (!prev.length)
    return p(
      kes(sales) +
        " in sales covered " +
        pct(sales / cost) +
        " of costs and reserve. Earlier records are unavailable for an equal comparison.",
    );
  const ds = sales - sum(prev, "sales"),
    dc = cost - (sum(prev, "sales") - sum(prev, "net")),
    change = ds - dc;
  const movement = (v) =>
    Math.abs(v) < 0.005
      ? "held steady"
      : (v < 0 ? "fell by " : "rose by ") + kes(Math.abs(v));
  return (
    title("The result " + movement(change)) +
    p(
      "Compared with " +
        dateCaption(prev) +
        ", sales " +
        movement(ds) +
        " and costs including the reserve " +
        movement(dc) +
        ".",
    ) +
    compareLine("KES", ["Earlier", "Selected", "Change"], "muted") +
    [
      ["Sales", sales, ds],
      ["Costs", cost, dc],
      ["Result", net, change],
    ]
      .map(([l, v, c]) =>
        compareLine(
          l,
          [fmt(v - c, 0), fmt(v, 0), signedValue(c)],
          l === "Result" ? "total" : "",
        ),
      )
      .join("") +
    p(
      "Rounded to whole shillings. Both periods cover " +
        a.length +
        " trading " +
        (a.length === 1 ? "day." : "days."),
    )
  );
}
function breakEven(a) {
  const sales = sum(a, "sales"),
    overhead = sum(a, "overhead"),
    available = overhead + sum(a, "net");
  if (available <= 0)
    return box(
      title("Break-even estimate"),
      p(
        "Sales did not cover variable costs. Check waste and pricing before projecting a break-even point.",
      ),
    );
  const threshold = (overhead * sales) / available,
    diff = sales - threshold;
  return box(
    tag("Planning estimate"),
    title("Break-even sales · " + kes(Math.ceil(threshold))),
    p(
      "Sales were " +
        kes(Math.abs(diff)) +
        (diff < 0 ? " below" : " above") +
        " this estimate. It assumes the same sales mix, ingredient, fee and reserve shares, with operating expenses unchanged.",
    ),
    link("Goals", "Review sales goal"),
  );
}
function money() {
  const a = moneyDates(),
    s = sum(a, "sales"),
    net = sum(a, "net"),
    g = (k) => sum(a, k),
    over = g("overhead"),
    direct = g("food") + g("staff") + g("promo") + g("waste") + g("spoil"),
    expenses = Object.entries(group(inPeriod(a, D.expenses), "category"))
      .map(([k, v]) => [k, sum(v, "expense_kes")])
      .sort((x, y) => y[1] - x[1]);
  return (
    financialHead("Profit & loss", a) +
    pad(
      hero(
        tag(net < 0 ? "Operating loss" : "Operating profit"),
        '<div class="moneyAmount ' + tone(net) + '">' + kes(net) + "</div>",
        p(
          kes(s) +
            " in sales less " +
            kes(s - net) +
            " in costs and reserve. " +
            pct(net / s) +
            " operating margin.",
        ),
      ),
      grid(
        pad(
          box(
            title("Statement"),
            row("Sales", kes(s), g("tickets") + " tickets"),
            row("Ingredients sold", kes(g("food"))),
            row("Staff meals", kes(g("staff"))),
            row("Giveaways", kes(g("promo"))),
            row(
              "Waste & spoilage",
              kes(g("waste") + g("spoil")),
              "See what was lost",
              "›",
              "",
              attr("go", "Waste"),
            ),
            row("<b>After ingredient costs</b>", kes(s - direct)),
            row("Packaging & payment fees", kes(g("fees"))),
            row("Operating expenses", kes(over)),
            row("Result before reserve", kes(net + g("reserve"))),
            row(
              "Demo reserve",
              kes(g("reserve")),
              "15% of sales · Illustrative",
            ),
            row(
              "<b>Operating result</b>",
              kes(net),
              "Before financing and income tax",
              pct(net / s),
              tone(net),
            ),
            p("Costs are deducted once. Figures use unrounded amounts."),
          ),
          box(title("Operating expenses"), totalsBar(expenses, over)),
        ),
        pad(
          box(resultStory(a), askButton("profit")),
          breakEven(a),
          box(
            title("Where each KES 100 went"),
            totalsBar(
              [
                ["Ingredients & waste", (100 * direct) / s],
                ["Operations", (100 * over) / s],
                ["Fees", (100 * g("fees")) / s],
                ["Reserve", (100 * g("reserve")) / s],
              ],
              100,
            ),
            p(
              net < 0
                ? "Costs exceeded each KES 100 in sales by " +
                    kes((-100 * net) / s) +
                    "."
                : kes((100 * net) / s) + " remained per KES 100 in sales.",
            ),
          ),
          box(
            link("Sales", "See payment mix & tickets"),
            "<br>",
            link("Suggestions", "Review suggestions"),
          ),
        ),
      ),
    )
  );
}
function sales() {
  const a = moneyDates(),
    lines = inPeriod(a, D.till_lines),
    s = sum(a, "sales"),
    n = sum(a, "tickets"),
    by = (k) =>
      Object.entries(group(lines, k))
        .map(([key, v]) => [
          key,
          sum(v, "gross_till_kes"),
          countBy(v, "ticket_id") + " tickets",
        ])
        .sort((x, y) => y[1] - x[1]),
    hours = Object.entries(
      group(
        lines.map((x) => ({ ...x, h: x.time_eat.slice(0, 2) })),
        "h",
      ),
    )
      .map(([h, v]) => [h, countBy(v, "ticket_id"), sum(v, "gross_till_kes")])
      .sort((x, y) => y[1] - x[1] || y[2] - x[2]);
  const groups =
    a.length <= 14
      ? a.map((x) => [x])
      : Array.from({ length: Math.ceil(a.length / 7) }, (_, i) =>
          a.slice(i * 7, i * 7 + 7),
        );
  return (
    financialHead("Sales", a) +
    stats(
      card("Sales", kes(s), dateCaption(a)),
      card("Tickets", n, "Distinct till receipts"),
      card("Average ticket", kes(s / n), "Sales divided by tickets"),
    ) +
    grid(
      pad(
        box(
          title(a.length <= 14 ? "Sales by day" : "Sales in seven-day groups"),
          p(
            "Choose a date to see its tickets. Short groups use only recorded days.",
          ),
          groups
            .map((v) => {
              const val = sum(v, "sales"),
                label =
                  v.length === 1
                    ? dt(v[0].day)
                    : dt(v[0].day) + " – " + dt(v.at(-1).day);
              const tickets = v
                .map((x) =>
                  row(
                    dt(x.day),
                    kes(x.sales),
                    x.tickets + " tickets",
                    "View ›",
                    "",
                    attr("inspect", D.days.indexOf(x)),
                  ),
                )
                .join("");
              return (
                (v.length === 1
                  ? tickets
                  : details(label + " · " + kes(val), tickets)) +
                bar(val, Math.max(...groups.map((t) => sum(t, "sales"))))
              );
            })
            .join(""),
        ),
        box(
          title("Busiest hours"),
          p("Ranked by tickets · Nairobi time"),
          hours
            .map(
              ([h, num, amount]) =>
                row(
                  h + ":00 – " + h + ":59",
                  num + " tickets",
                  "",
                  kes(amount) + " sales",
                ) + bar(num, hours[0][1]),
            )
            .join(""),
        ),
      ),
      pad(
        box(title("How customers paid"), totalsBar(by("tender"), s)),
        box(title("Sales by channel"), totalsBar(by("channel"), s)),
        box(
          title("Keep exploring"),
          jump("Dishes", "Dish performance"),
          jump("Statement", "Profit & loss"),
          jump("Goals", "Monthly sales target"),
        ),
      ),
    )
  );
}
function forecastEvidence(x) {
  const dow = (d) => new Date(d + "T12:00Z").getUTCDay(),
    a = D.days.filter((v) => dow(v.day) === dow(x.date)),
    avg = sum(a, "sales") / a.length,
    typical = sum(D.days, "sales") / D.days.length,
    checks = sum(a, "tickets"),
    basket = sum(a, "sales") / checks,
    regular = sum(D.days, "tickets") / D.days.length;
  const growth =
    sum(D.days.slice(-7), "sales") / sum(D.days.slice(-14, -7), "sales") - 1;
  const volume = ((checks / a.length - regular) * typical) / regular,
    price = avg - typical - volume;
  return { a, avg, typical, basket, checks, growth, volume, price };
}
function forecastWhy(x) {
  const { a, avg, typical, checks, basket, volume, price, growth } =
    forecastEvidence(x);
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
      "They averaged " +
        fmt(checks / a.length, 1) +
        " tickets at " +
        kes(basket) +
        " each. " +
        (Math.abs(volume) > Math.abs(price)
          ? (volume < 0 ? "Fewer" : "More") + " tickets"
          : (price < 0 ? "Lower" : "Higher") + " spending per ticket") +
        (Math.abs(volume) > Math.abs(price)
          ? " explain most of the difference."
          : " explains most of the difference."),
    ) +
    (x.signals
      ? p(
          "Last " +
            x.day +
            " brought in " +
            kes(x.signals[2]) +
            ". The recent daily average of " +
            kes(x.signals[1]) +
            " and those sales put the estimate " +
            (x.predicted_revenue < avg ? "below" : "above") +
            " the weekday average.",
        )
      : p(
          "Sales " +
            (growth >= 0 ? "rose " : "fell ") +
            pct(Math.abs(growth)) +
            " last week. The forecast applies 30% of that change, moving the weekday average " +
            (growth >= 0 ? "up " : "down ") +
            pct(Math.abs(growth * 0.3)) +
            ".",
        ))
  );
}
function forecastAudit() {
  const errors = [],
    baseline = [];
  for (let i = D.days.length - 28; i < D.days.length; i += 7) {
    const history = D.days.slice(0, i),
      growth =
        sum(history.slice(-7), "sales") / sum(history.slice(-14, -7), "sales") -
        1;
    for (let j = i; j < i + 7; j++) {
      const matches = history.filter((_, k) => (j - k) % 7 === 0),
        avg = sum(matches, "sales") / matches.length;
      const observed = D.days[j].sales;
      errors.push(Math.abs(observed - Math.trunc(avg * (1 + growth * 0.3))));
      baseline.push(Math.abs(observed - D.days[j - 7].sales));
    }
  }
  const mean = (a) => a.reduce((n, v) => n + v, 0) / a.length;
  return { error: mean(errors), baseline: mean(baseline) };
}
function forecast() {
  const x = D.forecast[forecastIndex],
    e = forecastEvidence(x),
    audit = D.learning || forecastAudit(),
    peak = Math.max(...e.a.map((t) => t.sales)),
    best = [...D.forecast].sort(
      (a, b) => b.predicted_revenue - a.predicted_revenue,
    )[0];
  return (
    lead("Revenue forecast", "31 Oct – 6 Nov 2026 · Sales estimates in KES") +
    pad(
      hero(
        wrap("flex")(
          title("Seven days · " + kes(sum(D.forecast, "predicted_revenue"))),
          badge("Highest · " + best.day),
        ),
        p("Choose a bar for the sales history behind that day."),
        '<div id="moneyForecast">' + moneyForecast() + "</div>",
      ),
      grid(
        pad(
          box(
            title("What shaped " + x.day + "’s estimate?"),
            row("Average trading day", kes(e.typical)),
            row(
              "Ticket count effect",
              signedValue(e.volume, 2),
              "At the usual average ticket",
            ),
            row(
              "Spend per ticket effect",
              signedValue(e.price, 2),
              "At this weekday’s ticket count",
            ),
            row(x.day + " average", kes(e.avg)),
            x.signals
              ? forecastMix(x)
              : row(
                  "Recent trend",
                  signedValue(x.predicted_revenue - e.avg, 2),
                  "Includes whole-shilling rounding",
                ),
            row("<b>Expected sales</b>", kes(x.predicted_revenue)),
            p(
              "This explains the arithmetic. Bookings, weather and local events aren’t recorded.",
            ),
            askButton("forecast"),
          ),
          box(
            title("How close was this method?"),
            row(
              "Average absolute miss",
              kes(audit.error),
              "Per day · Last 28 days",
            ),
            row(
              "Repeating last week",
              kes(audit.baseline),
              "Average daily miss",
            ),
            learningHistory(),
            p(
              "Four historical seven-day forecasts used only earlier sales. " +
                (audit.error < audit.baseline
                  ? "The adjusted method had a smaller average error."
                  : "Repeating last week did at least as well.") +
                " This is a historical test, not a guarantee.",
            ),
          ),
        ),
        pad(
          box(
            title("Previous " + x.day + "s"),
            e.a
              .map(
                (t) =>
                  row(
                    dt(t.day),
                    kes(t.sales),
                    t.tickets + " tickets",
                    "",
                    "",
                    attr("inspect", D.days.indexOf(t)),
                  ) + bar(t.sales, peak),
              )
              .join(""),
          ),
          box(
            tag("Idea to test"),
            title(
              x.predicted_revenue > e.typical
                ? "Prepare for a busier shift"
                : "Keep the first batch small",
            ),
            p(
              x.predicted_revenue > e.typical
                ? "Compare confirmed bookings with earlier " +
                    x.day +
                    "s before adding a shift. Check the ingredients for likely bestsellers."
                : "Check reservations and release the second batch only as tickets come in. Record leftovers and compare with the next " +
                    x.day +
                    ".",
            ),
            link("Pricing", "Check recipes"),
          ),
        ),
      ),
    )
  );
}
function rankedDishes() {
  const a = moneyDates(),
    items = new Map();
  for (const t of inPeriod(a, D.till_lines)) {
    if (!items.has(t.sku))
      items.set(t.sku, { sku: t.sku, sales: 0, units: 0, contribution: 0 });
    const d = items.get(t.sku);
    d.sales += +t.gross_till_kes;
    d.units += +t.paid_units;
    d.contribution += +t.gross_till_kes;
  }
  for (const t of inPeriod(a, D.production_batches))
    if (items.has(t.sku))
      items.get(t.sku).contribution -= +t.ingredient_cost_kes;
  return [...items.values()]
    .filter((x) => x.units > 0)
    .sort((a, b) => b[sortMode] - a[sortMode]);
}
const itemLine = (l, v) =>
  "<span><small>" + l + "</small><b>" + v + "</b></span>";
function dishRows(limit, query = "") {
  const a = rankedDishes().filter((x) =>
    M[x.sku].offering.toLowerCase().includes(query.toLowerCase().trim()),
  );
  return (
    a
      .slice(0, limit)
      .map((x, i) =>
        btn(
          "dish",
          x.sku,
          wrap("flex")(
            "<b>" + (i + 1) + ". " + M[x.sku].offering + "</b>",
            "<small>View ›</small>",
          ) +
            wrap("metricLine")(
              itemLine("Units sold", x.units),
              itemLine("Sales", fmt(x.sales)),
              itemLine("Ingredients", fmt(x.sales - x.contribution)),
              itemLine("Left", fmt(x.contribution)),
            ),
          "dishLine",
        ),
      )
      .join("") || p("No paid sales.")
  );
}
const dishGuide = () =>
  p(
    "Left = sales minus batch ingredients, including free and discarded portions. Fees and operating expenses still have to come out.",
  );
function dishMap() {
  const a = moneyDates(),
    rank = rankedDishes(),
    best = rank[0],
    low = [...rank].sort((x, y) => x.contribution - y.contribution)[0],
    labels = {
      contribution: "Left after ingredients",
      sales: "Sales",
      units: "Units sold",
    };
  return (
    financialHead("Dish performance", a) +
    wrap("grid dishView")(
      box(
        title("Rank by"),
        chips(
          ...Object.entries(labels).map(([k, v]) =>
            btn("rankby", k, v, k === sortMode ? "active" : ""),
          ),
        ),
        dishGuide(),
        '<input type="search" id="dishFilter" aria-label="Find a sold item" placeholder="Find a sold dish or drink"><div id="rankList">' +
          dishRows() +
          "</div>",
      ),
      pad(
        hero(
          tag("Top item · " + labels[sortMode]),
          title(M[best.sku].offering),
          p(
            best.units +
              " sold for " +
              kes(best.sales) +
              ". Ingredients cost " +
              kes(best.sales - best.contribution) +
              ", leaving " +
              kes(best.contribution) +
              ".",
          ),
          btn("dish", best.sku, "See the breakdown →", "link"),
        ),
        box(
          title("Lowest total contribution"),
          p(
            M[low.sku].offering +
              " left " +
              kes(low.contribution) +
              " across " +
              low.units +
              " sold. Check volume and cost per serving before changing the price.",
          ),
          btn("dish", low.sku, "Review this item →", "link"),
        ),
        box(link("Pricing", "Browse menu prices and recipes")),
      ),
    )
  );
}
function dishPage() {
  const m = M[focusSku],
    a = moneyDates(),
    d = rankedDishes().find((x) => x.sku === focusSku),
    v = +m.menu_price_kes,
    c = +m.standard_food_kes;
  sku = focusSku;
  return (
    lead(
      m.offering,
      m.section + " · " + m.sku + " · " + m.source_doc + " p. " + m.source_page,
    ) +
    wrap("grid recipeView")(
      pad(
        hero(
          tag("One standard serving"),
          row("Menu price", v ? kes(v) : "Price missing"),
          row("Ingredients", kes(c)),
          row(
            "<b>Left before other costs</b>",
            v ? kes(v - c) : "—",
            "",
            v ? pct(1 - c / v) : "",
          ),
          p(
            "This estimate uses the recipe. Actual batch costs vary with waste and giveaways.",
          ),
        ),
        box(
          title(dateCaption(a)),
          d
            ? row("Units sold", d.units) +
                row("Sales", kes(d.sales)) +
                row("Actual batch ingredients", kes(d.sales - d.contribution)) +
                row("Left after ingredients", kes(d.contribution)) +
                p(
                  "That’s " +
                    kes(d.contribution / d.units) +
                    " per paid serving, before fees and overhead.",
                )
            : p("No paid sales for this selection."),
          link("Dishes", "Compare dishes"),
        ),
        box(
          title("Try a different price"),
          field("price", "Selling price in KES", v || "", 1, 1000000),
          '<div id="outcome"></div>',
          p("Preview only. A price change can also change demand."),
          link("Goals", "Set pricing goals"),
        ),
      ),
      box(
        title("Recipe & portions"),
        portionControl(),
        p(
          "Uses closing counts on 30 Oct. A missing count requires a physical check.",
        ),
        link("Pricing", "Browse all recipes"),
      ),
    )
  );
}
function pricing() {
  return (
    lead(
      "Menu & recipes",
      D.menu.length +
        " menu entries · Food and drinks include separate sizes and variants.",
    ) +
    pad(
      box(
        wrap("flex")(title("Choose a menu"), link("Goals", "Pricing goals")),
        chips(
          ...["Food menu", "Drinks menu"].map((k) =>
            btn(
              "catalog",
              k,
              k + " · " + D.menu.filter((x) => x.source_doc === k).length,
              catalogType === k ? "active" : "",
            ),
          ),
        ),
        p(
          "Compare the printed price with ingredients for one standard serving. Select an item for its recipe, actual sales and price test.",
        ),
        '<input type="search" id="findMenu" aria-label="Search selected menu" placeholder="Search by name, section or code"><div id="menuResults">' +
          menuRows("") +
          "</div>",
      ),
    )
  );
}
function menuRows(q) {
  const list = D.menu.filter(
    (x) =>
      x.source_doc === catalogType &&
      [x.sku, x.offering, x.section]
        .join(" ")
        .toLowerCase()
        .includes(q.trim().toLowerCase()),
  );
  return (
    Object.entries(group(list, "section"))
      .map(([k, items]) =>
        details(
          k + " · " + items.length,
          items
            .map((m) => {
              const v = +m.menu_price_kes,
                c = +m.standard_food_kes;
              return btn(
                "dish",
                m.sku,
                wrap("flex")(
                  "<b>" + m.offering + "</b>",
                  "<small>Recipe ›</small>",
                ) +
                  wrap("metricLine")(
                    itemLine("Price", v ? fmt(v) : "Missing"),
                    itemLine("Ingredients", fmt(c)),
                    itemLine("Left", v ? fmt(v - c) : "—"),
                    itemLine("Margin", v ? pct(1 - c / v) : "—"),
                  ),
                "dishLine",
              );
            })
            .join(""),
        ).replace(
          "<details>",
          q.trim() || items === list ? "<details open>" : "<details>",
        ),
      )
      .join("") || p("No match in this menu. Try the other menu.")
  );
}
function waste() {
  const a = moneyDates(),
    b = inPeriod(a, D.production_batches),
    lost = sum(a, "waste") + sum(a, "spoil"),
    voluntary = sum(a, "staff") + sum(a, "promo"),
    categories = [
      ["Kitchen discards", "discard_food_kes", "discarded_units"],
      ["Staff meals", "staff_food_kes", "staff_units"],
      ["Giveaways", "food_on_free_kes", "free_units"],
    ];
  return (
    financialHead("Waste & giveaways", a) +
    grid(
      pad(
        hero(
          tag("Lost to waste"),
          title(kes(lost)),
          p(
            "Kitchen discards cost " +
              kes(sum(a, "waste")) +
              " and spoiled stock cost " +
              kes(sum(a, "spoil")) +
              ". These costs are already in the P&L.",
          ),
          askButton("waste"),
        ),
        box(
          title("Cost by destination"),
          totalsBar(
            [
              ["Discarded portions", sum(a, "waste")],
              ["Store spoilage", sum(a, "spoil")],
              ["Staff meals", sum(a, "staff")],
              ["Giveaways", sum(a, "promo")],
            ],
            lost + voluntary || 1,
          ),
          p(
            kes(voluntary) +
              " went to staff meals and promotions. These are separate from waste.",
          ),
        ),
      ),
      pad(
        ...categories.map(([label, cost, units]) => {
          const records = b
            .filter((x) => +x[units] > 0)
            .sort((x, y) => y[cost] - x[cost]);
          return box(
            title(label),
            p(sum(records, units) + " portions · " + kes(sum(records, cost))),
            records
              .map((t) =>
                row(
                  M[t.sku].offering,
                  kes(t[cost]),
                  dt(t.service_date) + " · " + t[units] + " portions",
                  "Recipe ›",
                  "",
                  attr("dish", t.sku),
                ),
              )
              .join("") || p("None recorded."),
          );
        }),
        box(
          title("Spoilage by ingredient"),
          ...D.stock
            .map((x) => ({
              x,
              l: (x.losses || []).filter((t) => a.some((d) => d.day === t.day)),
            }))
            .filter((r) => r.l.length)
            .sort((a, b) => sum(b.l, "cost") - sum(a.l, "cost"))
            .map(({ x, l }) =>
              row(
                x.ingredient,
                kes(sum(l, "cost")),
                fmt(sum(l, "qty")) + " " + x.recipe_unit,
                "Review target ›",
                "",
                attr("item", x.item_id),
              ),
            ),
          title("Spoilage by day"),
          a
            .filter((t) => t.spoil > 0)
            .map((t) => row(dt(t.day), kes(t.spoil)))
            .join("") || p("None recorded."),
        ),
      ),
    )
  );
}
function goals() {
  const a = financePeriod("month", 59),
    s = sum(a, "sales"),
    left = sim.goal - s;
  return (
    lead("Money goals", "Only sales and menu pricing · Saved on this device") +
    grid(
      box(
        title("Monthly sales"),
        p(
          "The total you want to sell before expenses. The starting goal is a demo assumption.",
        ),
        field("goal", "Monthly goal in KES", sim.goal, 1),
        bar(s, sim.goal),
        row(
          "October through the 30th",
          kes(s),
          pct(s / sim.goal) + " of saved goal",
          kes(Math.abs(left)) + (left > 0 ? " to go" : " above goal"),
        ),
      ),
      box(
        title("What should each plate keep?"),
        p(
          "Choose the share of the selling price left after paying for ingredients. It still needs to cover rent, staff and fees.",
        ),
        field(
          "margin",
          "Share left after ingredients (%)",
          prefs.margin,
          1,
          99,
          1,
        ),
        '<div id="example">' + marginExample(prefs.margin) + "</div>",
      ),
    ) +
    chips(
      btn("save", 1, "Save money goals", "primary"),
      btn("reset", 1, "Reset money goals"),
    ) +
    '<p id="saved" role="status"></p>'
  );
}
function marginExample(n) {
  return n >= 1 && n <= 99
    ? p(
        "On a KES 1,000 dish, allow up to " +
          kes(10 * (100 - n)) +
          " for ingredients. That leaves " +
          kes(10 * n) +
          " before other expenses.",
      )
    : "";
}
function settings() {
  return (
    lead(
      "Store · Par levels",
      "Par is how much you want on hand after restocking.",
    ) +
    grid(
      box(
        title("Delivery time plus a buffer"),
        p(
          "A three-day buffer means keeping three extra days of expected use in case delivery slips. It doesn’t mean only three days of stock.",
        ),
        field("buffer", "Extra days to keep", prefs.buffer, 0, 30, 1),
        '<div id="parExample">' + parExample(prefs.buffer) + "</div>",
        p(
          "Historical order-to-receipt days estimate arrival. Delivery frequency is the fallback. Reduce the buffer for perishables if they would spoil. Manual ingredient targets take priority.",
        ),
        chips(
          btn("save", 1, "Save buffer", "primary"),
          btn("reset", 1, "Restore 3 days"),
        ),
        '<p id="saved" role="status"></p>',
      ),
      box(
        title("Individual targets"),
        row(
          "Using your own targets",
          Object.keys(prefs.par).length,
          "Other ingredients use the forecast",
        ),
        p(
          "Open an ingredient to check its use, delivery cycle, recipe limits and order quantity.",
        ),
        link("Stock", "Choose an ingredient"),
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
function parExample(n) {
  return n >= 0 && n <= 30 && Number.isInteger(n)
    ? row(
        "Needs ordering with this buffer",
        D.stock.filter(
          (x) =>
            purchaseGap(x,n) > 0,
        ).length,
        "Preview · Includes custom targets",
      ) +
        p(
          "Example · Using 2 kg daily with a 4-day wait means 8 kg until delivery plus " +
            fmt(2 * n) +
            " kg spare. Suggested par is " +
            fmt(2 * (4 + n)) +
            " kg.",
        )
    : "";
}
const askButton = (k) => btn("explain", k, "Ask OS →", "link explain");
function explanation(k) {
  const a = moneyDates(),
    b = inPeriod(a, D.production_batches);
  if (k === "profit") {
    const sales = sum(a, "sales"),
      net = sum(a, "net");
    return (
      title("What did we keep?") +
      p(
        dateCaption(a) +
          " · " +
          kes(sales) +
          " in sales less " +
          kes(sales - net) +
          " in costs and the reserve left " +
          kes(net) +
          ". Operating expenses alone used " +
          pct(sum(a, "overhead") / sales) +
          " of sales.",
      ) +
      link("Statement", "See the full statement")
    );
  }
  if (k === "forecast") {
    const x = D.forecast[forecastIndex];
    return (
      title("Why " + x.day + "?") +
      forecastWhy(x) +
      link("Forecast", "Check earlier sales")
    );
  }
  if (k === "waste") {
    const top = [...b].sort(
      (x, y) => y.discard_food_kes - x.discard_food_kes,
    )[0];
    return (
      title("What was lost?") +
      p(
        dateCaption(a) +
          " · " +
          kes(sum(a, "waste")) +
          " in discarded portions and " +
          kes(sum(a, "spoil")) +
          " in spoilage. " +
          (+top?.discard_food_kes > 0
            ? "The largest discarded batch was " +
              M[top.sku].offering +
              " on " +
              dt(top.service_date) +
              ", costing " +
              kes(top.discard_food_kes) +
              ". Compare portions prepared with tickets before adjusting prep."
            : "No discarded portions were recorded."),
      ) +
      link("Waste", "See costs")
    );
  }
  if (k === "bills")
    return (
      title("How much should I set aside?") +
      p(
        kes(sum(due(), "open_payable_kes")) +
          " falls inside your reminder window. Total unpaid invoices are " +
          kes(sum(bills(), "open_payable_kes")) +
          ". Enter your available balance to check what remains.",
      ) +
      link("Bills", "Check cash after bills")
    );
  if (k === "passata")
    return (
      title("Why check the supplier first?") +
      p(
        "The price change applies to future purchases. The cost of an existing batch stays on its original invoice. Check how much each recipe uses before deciding whether the change justifies a menu adjustment.",
      ) +
      btn("evidence", "passata", "Show the calculation →", "link")
    );
  return "";
}
function forecastMix(x) {
  const names = [
    "Weekday with recent trend",
    "Last 14 days",
    "Same day last week",
  ];
  return x.signals
    .map((v, i) =>
      row(
        names[i],
        kes(v),
        fmt(100 * D.learning.weights[i], 1) + "% of the estimate",
      ),
    )
    .join("");
}
function learningHistory() {
  if (!D.learning) return "";
  const l = D.learning;
  return (
    row("Previous method", kes(l.prior), "Average daily miss") +
    "<details><summary>Compare the four weeks</summary>" +
    p(
      "Average daily miss in KES. Lower is better. Each week was predicted before its sales entered the calculation.",
    ) +
    l.weeks
      .map((w) =>
        row(
          "Week of " + dt(w.start),
          fmt(w.errors[0]),
          "Adaptive estimate",
          "Previous " + fmt(w.errors[1]),
        ),
      )
      .join("") +
    p(
      "The model adjusts after each recorded day, giving recent errors more weight. It keeps the previous method if the adaptive forecast loses this comparison. The demo ends on " +
        dt(D.days.at(-1).day) +
        ".",
    ) +
    "</details>"
  );
}

function experiments() {
  const top = [...D.menu].sort((a, b) => b.sold - a.sold)[0];
  const popular = escapeText(top.offering);
  const high = [...D.forecast].sort(
    (a, b) => b.predicted_revenue - a.predicted_revenue,
  )[0];
  const loss = sum(D.days, "waste") + sum(D.days, "spoil");
  return [
    [
      "Prep",
      "Split the first batch",
      high.day +
        " has the highest sales estimate at " +
        kes(high.predicted_revenue) +
        ".",
      "Hold part of prep until the first orders come in. Compare leftover portions and wait times with the previous " +
        high.day +
        ".",
    ],
    [
      "Menu",
      "Try a pairing",
      popular + " led the menu with " + fmt(top.sold) + " paid portions.",
      "Offer a matching drink at its normal price. Compare the share of these orders that include drinks across similar shifts.",
    ],
    [
      "Waste",
      "Find the last batch that sold",
      kes(loss) + " went to waste and spoilage over 60 days.",
      "Mark the time of the last sale before each discard. Look for a repeated gap before trimming late prep.",
    ],
    [
      "Prep",
      "Rehearse the rush",
      high.day + " leads the forecast, but sales alone cannot predict queues.",
      "Stage serving equipment before service. Compare ticket times with another " +
        high.day +
        " at a similar order count.",
    ],
    [
      "Menu",
      "Test menu placement",
      popular + " sold " + fmt(top.sold) + " portions in 60 days.",
      "Feature it on the specials board for one shift. Check total contribution per ticket in case it replaces a more profitable dish.",
    ],
    [
      "Waste",
      "Check what comes back",
      kes(loss) + " in recorded losses makes a waste review worth testing.",
      "Separate plate returns from unused prep for a shift. Compare the cost of each before changing portions.",
    ],
  ];
}
// Explore each category, then favor useful ones while continuing to sample alternatives.
function ideaContent() {
  const stats = sim.ideaStats || {},
    count = sim.ideaCount || 0;
  const score = ([key]) => {
    const [yes, n] = stats[key] || [0, 0];
    return n ? yes / n + Math.sqrt((2 * Math.log(count + 1)) / n) : Infinity;
  };
  const options = experiments().filter((x) => x[1] !== sim.previousIdea);
  const best = Math.max(...options.map(score));
  const choices = options.filter((x) => score(x) === best);
  const [key, name, evidence, plan] =
    choices[Math.floor(Math.random() * choices.length)];
  return (
    '<section data-category="' +
    key +
    '" data-trial="' +
    name +
    '">' +
    tag("Idea to test · " + key) +
    title(name) +
    p(evidence) +
    p(plan) +
    wrap("flex")(
      btn("rate", "yes", "Useful", "primary"),
      btn("rate", "no", "Skip"),
    ) +
    p("Feedback tailors ideas on this device · " + count + " rated") +
    "</section>"
  );
}
function ideaPanel() {
  return box(
    '<div id="trial" aria-live="polite">' +
      ideaContent() +
      '</div><div id="creative"></div>',
  );
}
let cloudRequest, stockRequest;
function showCloud() {
  if ($("#stockIdea")) {
    stockRequest ??= fetch("/aviary/stock-ideas")
      .then((r) => r.json())
      .catch(() => ({ status: "unavailable" }));
    stockRequest.then((r) => {
      if ($("#stockIdea") && r.status === "ready" && S[r.item] && S[r.item].cover != null && S[r.item].cover < leadDays(S[r.item]) && purchaseGap(S[r.item]))
        $("#stockIdea").innerHTML =
          tag(r.source === "model" ? "AI-selected check" : "Stock check") +
          p(escapeText(r.idea)) +
          btn("item", r.item, "Check the figures →", "link");
    });
  }
  if (!$("#creative") && !$("#cloudState")) return;
  cloudRequest ??= fetch("/aviary/ideas")
    .then((r) => r.json())
    .catch(() => ({ status: "unavailable" }));
  cloudRequest.then((result) => {
    if ($("#cloudState"))
      $("#cloudState").textContent =
        { ready: "Connected", unconfigured: "No key configured" }[
          result.status
        ] || "Unavailable";
    if ($("#creative") && result.status === "ready")
      $("#creative").innerHTML =
        tag("OpenRouter · Experiment to consider") + p(escapeText(result.idea));
  });
}

function suggestions() {
  const a = moneyDates(),
    loss = sum(a, "waste") + sum(a, "spoil"),
    net = sum(a, "net");
  return (
    lead(
      "Suggestions",
      "Current bills and prices · Performance for " + dateCaption(a),
    ) +
    grid(
      moneyTips(),
      pad(
        ideaPanel(),
        box(
          tag("Operating result"),
          title(net < 0 ? "Check the shortfall" : "Check what remains"),
          p(
            (net < 0
              ? "Costs exceeded sales by "
              : "Sales exceeded costs by ") +
              kes(Math.abs(net)) +
              ". Review the biggest expense lines before changing menu prices.",
          ),
          link("Statement", "Open P&L"),
          askButton("profit"),
        ),
        box(
          tag("Waste"),
          title(kes(loss) + " lost"),
          p(
            "Discarded portions and spoiled ingredients reduce the result. Check the affected batches before trimming prep. Staff meals and promotions are tracked separately.",
          ),
          link("Waste", "Trace costs"),
          askButton("waste"),
        ),
        box(
          tag("Idea to test"),
          title("Plan the next shift"),
          p(
            "Compare bookings with the weekday estimate before changing prep. Record unused portions so you can check the decision afterward.",
          ),
          link("Forecast", "Review forecast"),
          askButton("forecast"),
        ),
      ),
    )
  );
}
function moneyHub() {
  const a = moneyDates();
  return (
    financialHead("Money", a) +
    wrap("stack moneyMain")(
      grid(financialSummary(a), drawerSummary()),
      box(
        wrap("flex")(
          title("Revenue forecast"),
          link("Forecast", "Full forecast"),
        ),
        p("31 Oct – 6 Nov · Choose a day to see why"),
        '<div id="moneyForecast">' + moneyForecast() + "</div>",
      ),
      grid(
        box(
          wrap("flex")(title("Dish performance"), link("Dishes", "All dishes")),
          p(
            "Ranked by the amount left after ingredients, before fees and overhead. All figures in KES.",
          ),
          dishRows(3),
        ),
        moneyTips(),
      ),
      box(
        title("Money tools"),
        chips(
          go("Sales", "Sales & busy hours"),
          go("Statement", "Profit & loss"),
          go("Pricing", "Menu & recipes"),
          go("Waste", "Waste & giveaways"),
          go("Goals", "Money goals"),
          go("Bills", "Cash after bills"),
          go("Suggestions"),
        ),
      ),
    )
  );
}
function moneyClick(d) {
  if (d.whyday != null) {
    forecastIndex = +d.whyday;
    selectView("Forecast");
    return true;
  }
  if (d.spanmode || d.anchor != null) {
    if (d.spanmode) {
      spanMode = d.spanmode;
      anchorDay = 59;
    } else anchorDay = +d.anchor;
    render();
    return true;
  }
  if (d.explain) {
    topic = d.explain;
    selectView("Ask OS");
    return true;
  }
  if (d.catalog) {
    catalogType = d.catalog;
    render();
    return true;
  }
  if (d.dish) {
    dishOrigin = view;
    focusSku = d.dish;
    selectView("Dish");
    return true;
  }
  if (d.rankby) {
    sortMode = d.rankby;
    render();
    return true;
  }
  if (d.outlook != null) {
    forecastIndex = +d.outlook;
    if (view === "Forecast") render();
    else $("#moneyForecast").innerHTML = moneyForecast();
    $("#moneyForecast [aria-pressed=true]").focus({ preventScroll: true });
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
function orderList() {
  const items = shopping().map((x) => {
    const step = +x.order_increment || 1 / x.base_per_buy_unit,
      buy =
        Math.ceil((purchaseGap(x)) / x.base_per_buy_unit / step - 1e-9) *
        step;
    return { ...x, buy, cost: restockPrice({ id: x.item_id, buy }) };
  });
  const spend = (a) =>
    a.some((x) => x.cost === null) ? "Check prices" : kes(sum(a, "cost"));
  const groups = group(items, "supplier");
  return (
    sub("Reorder list", "30 Oct · Usable stock and confirmed arrivals deducted before pack rounding") +
    pad(
      hero(
        tag("To reach your targets"),
        title(spend(items)),
        p(
          items.length +
            " ingredients across " +
            Object.keys(groups).length +
            " suppliers. Pack sizes can leave extra stock.",
        ),
        ...[
          ["Out", "Empty"],
          ["Before delivery", "May run short before delivery"],
          ["Buffer", "Below the buffer"],
          ["Check usage", "Check demand"],
        ].map(([key, label]) => {
          const part = items.filter((x) => stockRisk(x) === key);
          return part.length
            ? row(label, spend(part), part.length + " ingredients")
            : "";
        }),
        link("Targets", "Adjust your buffer"),
      ),
      shortage().length ? urgent() : "",
      ...Object.entries(groups).map(([supplier, xs]) =>
        box(
          wrap("flex")(title(supplier), "<b>" + spend(xs) + "</b>"),
          xs
            .map((x) =>
              row(
                x.ingredient,
                fmt(x.buy, 4) + " " + x.buy_unit,
                fmt(x.qty) +
                  " of " +
                  fmt(target(x)) +
                  " " +
                  x.recipe_unit +
                  " · " +
                  stockRisk(x),
                spend([x]) + " ›",
                x.qty ? "" : "down",
                attr("item", x.item_id),
              ),
            )
            .join(""),
        ),
      ),
      box(
        p(
          "The empty-item draft is included in the suggested quantities above. Saving it sends no orders.",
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
          p("Saving updates prep and purchases on this device. Differences compare against the original book count."),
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
                fmt(v - S[k].book) + " " + S[k].recipe_unit,
                "Counted " + fmt(v),
                "Difference",
                v === S[k].book ? "up" : "down",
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
              purchaseGap(x) ? "Order needed" : "No top-up needed",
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
let useDays = 7;
function usage() {
  const last = D.days.slice(-useDays),
    prev = D.days.slice(-2 * useDays, -useDays),
    rows = D.ingredient_handovers.filter(
      (t) =>
        S[t.ingredient_id] &&
        +t.raw_issued_qty > 0 &&
        batchDates[t.batch_id] >= prev[0].day,
    ),
    items = Object.entries(group(rows, "ingredient_id"))
      .map(([id, a]) => {
        const recent = a.filter((t) => batchDates[t.batch_id] >= last[0].day),
          earlier = a.filter((t) => batchDates[t.batch_id] < last[0].day);
        return {
          id,
          now: sum(recent, "raw_issued_qty"),
          prior: sum(earlier, "raw_issued_qty"),
          cost: sum(recent, "issued_food_kes"),
          before: sum(earlier, "issued_food_kes"),
        };
      })
      .sort((a, b) => b.cost - a.cost);
  const now = sum(items, "cost"),
    prior = sum(items, "before"),
    delta = now - prior;
  return (
    lead("Kitchen use", dateCaption(last) + " vs " + dateCaption(prev)) +
    chips(
      ...[1, 7, 14, 30].map((n) =>
        btn(
          "usedays",
          n,
          n === 1 ? "Last day" : n + " days",
          useDays === n ? "active" : "",
        ),
      ),
    ) +
    pad(
      hero(
        tag("Raw ingredients sent to prep"),
        title(kes(now)),
        p(
          kes(Math.abs(delta)) +
            (delta < 0 ? " less" : " more") +
            " than the prior period. This includes trim. Spoilage stays in Waste.",
        ),
        ...items
          .slice(0, 4)
          .map((x) =>
            btn(
              "item",
              x.id,
              wrap("flex")(
                "<b>" + S[x.id].ingredient + "</b>",
                kes(x.cost) + " ›",
              ) + bar(x.cost, items[0].cost || 1),
              "inventoryLine",
            ),
          ),
      ),
      box(
        title("Which quantities changed?"),
        p(
          "Previous → current · Select an ingredient for its two-week dish breakdown.",
        ),
        ...items.map((x) =>
          row(
            S[x.id].ingredient,
            x.prior
              ? (x.now > x.prior ? "+" : "") + pct(x.now / x.prior - 1)
              : "New use",
            fmt(x.prior) + " → " + fmt(x.now) + " " + S[x.id].recipe_unit,
            kes(x.cost) + " ›",
            "",
            attr("item", x.id),
          ),
        ),
      ),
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
        link("Invoices", "All invoices & receipts"),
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
        jump("Goals", "Sales and pricing goals"),
        jump("Targets", "Store par levels"),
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
          row("OpenRouter", '<span id="cloudState">Checking…</span>') +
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
            "Open Stock levels and search papaya to check delivery needs.",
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
      go("Suppliers"),
      go("Suggestions"),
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
  if (/\b(ideas?|experiments?|suggestions?)\b/i.test(q))
    return (
      p("Try the experiment below, or rate it to explore another.") +
      link("Suggestions", "Review suggestions")
    );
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
  if (
    /serve|sales at risk|short.*dish|blocked dish/.test(s) &&
    /saturday|last shift|stock|at risk|blocked|tomorrow/.test(s)
  ) {
    const test = replayFor(0);
    return (
      title(test.served + " of " + test.portions + " portions covered*") +
      p(
        kes(test.risk) +
          " in orders would be at risk if last Saturday repeated.",
      ) +
      replayCaveat(test) +
      link("Replay", "Check each ticket")
    );
  }
  const ingredient =
    hits(D.stock, "ingredient").find(
      (x) =>
        s === x.ingredient.toLowerCase() ||
        (" " + s.replace(/[^a-z0-9]+/g, " ") + " ").includes(
          " " + x.ingredient.toLowerCase() + " ",
        ) ||
        (s.length >= 4 && x.ingredient.toLowerCase().includes(s)),
    ) ||
    (/stock|left|running low|reorder|inventory/.test(s) &&
      D.stock.find((x) =>
        s
          .split(/\W+/)
          .some(
            (w) =>
              w.length >= 5 &&
              x.ingredient.toLowerCase().split(/\W+/).includes(w),
          ),
      ));
  if (ingredient)
    return (
      title(ingredient.ingredient) +
      supplyNote(ingredient) +
      btn("item", ingredient.item_id, "Check target and dishes →", "link")
    );
  if (
    /stock forecast|run out|running low|stockout|shortage|stock left|restock|inventory forecast/.test(
      s,
    )
  ) {
    const risks = D.stock.filter((x) => x.rate && x.cover < 7).sort(byRisk);
    return (
      title(risks.length + " ingredients could fall short in a week") +
      p(
        "Without deliveries, " +
          risks.filter((x) => x.cover === 0).length +
          " may be short on the first day.",
      ) +
      link("Outlook", "See each day")
    );
  }
  const weekday = D.forecast.find((x) => s.includes(x.day.toLowerCase()));
  if (weekday)
    return (
      title(weekday.day + " · " + kes(weekday.predicted_revenue)) +
      forecastWhy(weekday) +
      btn("whyday", D.forecast.indexOf(weekday), "See full forecast →", "link")
    );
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
      " ingredients are due for top-up at the close of 30 October.";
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
  if (!back && (view !== name || name === "Ingredient"))
    history.pushState(
      { page: name },
      "",
      "#" +
        encodeURIComponent(name) +
        (name === "Ingredient" ? "/" + encodeURIComponent(focusItem) : ""),
    );
  if (name === "Home") selectedDay = 59;
  if (name !== "Reports") periodOverride = null;

  if (modal.open) modal.close();
  if (view === "Ask OS" || (view==="Home" && $("#askInput")?.value)) {
    let q = $("#askInput")?.value.toLowerCase() || "";
    period = q.includes("sep") ? 1 : q.includes("oct") ? 2 : 0;
    if (!topic && !back && ["Money", "Waste"].includes(name)) {
      spanMode = period ? "month" : /today|yesterday/.test(q) ? "day" : "60";
      anchorDay = period === 1 ? 29 : q.includes("yesterday") ? 58 : 59;
    }
    topic = "";
    scope = q.includes("yesterday") ? 58 : 59;
  }
  if (name === "Handovers") {
    day = 59;
    period = 0;
  }
  if (name === "Stock" || name === "Inventory") {
    filter = "Top up";
    stockQuery = "";
  }
  if (name === "Cash" && view !== "Ask OS") scope = 59;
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
  if (d.adjust) { editBalance(S[d.adjust]); return true; }
  if (d.recount || d.addentry || d.removeentry || d.undoqty) {
    changeBalance(d);
    return true;
  }
  if (d.checkplan) {
    $("#needs").scrollIntoView({ block: "center" });
    return true;
  }
  if (d.supply != null || d.delay != null || d.prepday != null || d.fill) {
    if (d.supply != null) supplyDay = +d.supply;
    if (d.delay != null) delayDays = +d.delay;
    if (d.prepday != null) prepDay = +d.prepday;
    if (d.fill) {
      sim.portions ??= {};
      sim.portions[prepDay] =
        d.fill === "clear"
          ? {}
          : Object.fromEntries(prepRecords().map((x) => [x.k, x.last]));
      persist();
    }
    render();
    return true;
  }
  if (d.rate) {
    const t = $("#trial"),
      { category, trial } = t.firstElementChild.dataset;
    sim.ideaStats ??= {};
    const stat = (sim.ideaStats[category] ??= [0, 0]);
    if (d.rate === "yes") stat[0]++;
    stat[1]++;
    sim.ideaCount = (sim.ideaCount || 0) + 1;
    sim.previousIdea = trial;
    persist();
    t.innerHTML = ideaContent();
    return true;
  }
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
    refreshBalances();
    prefs = structuredClone(defaults);
    save();
    persist();
    period = 0;
    spanMode = "day";
    anchorDay = 59;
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
      if (number("actual") < sum(lots(S[$("#countItem").value]),"qty")-1e-8) {
        openPane(p("Remove excess batch quantities before lowering the count."));
        return true;
      }
      sim.counts[$("#countItem").value] = number("actual");
      delete sim.draft;
      delete sim.decisions.order;
      refreshBalances();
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
// Compact landing screens. All amounts come from the existing Aviary payload.
let demoRole = "Owner";
const recentIssues = () => sim.demoIssues || [];
const drawerStatus = () => {
  const v = sim.cash[59];
  if (v == null) return "Awaiting count";
  const diff = Math.round((v - cash(59)) * 100);
  return !diff ? "Balanced" : kes(Math.abs(diff)/100) + (diff > 0 ? " over" : " short");
};
const summaryLink = (key, label, value, note = "") =>
  row(label, value + " ›", note, "", "", attr("go", key));
function simpleHead(name) {
  return lead(name, "Demo records through " + dt(today().day) + " 2026");
}
function simpleAsk() {
  const prompts = ["Profit today", "What should I buy?", "Next week’s forecast"];
  return simpleHead("Ask Aviary") + stack(
    box(
      '<div class="quickAsk"><input aria-label="Ask Aviary" id="askInput" maxlength="120" placeholder="Ask about sales, stock or a dish…">' +
      action("ask", "Ask") + '</div>',
      chips(...prompts.map(q=>btn("prompt", q, q))),
      '<div id="reply" aria-live="polite"></div>'
    ),
    box(title("Creative"), '<div id="trial">' + ideaContent() + '</div><div id="creative"></div>'),
    box(title("Suggestions & alerts"),
      pending().filter(([id])=>id!=="cash").slice(0,2).map(([id,label,why])=>row(label,"›",why,"","",attr("task",id))).join("") || p("No outstanding checks."),
      recentIssues().length ? summaryLink("Stock","Latest handover",escapeText(recentIssues()[0])) : "",
      summaryLink("Cash","Cash drawer",drawerStatus()),
      chips(link("Alerts","All alerts"),link("Overview","Shift overview")))
  );
}
function simpleStock(){
  const need = shopping(), emptyCount = need.filter(x=>x.qty<=0).length;
  const timing = D.stock.filter(x=>{
    const n=horizon(x);
    if (!inbound(x,n)) return false;
    for(let i=1;i<=n;i++) if(projected(x,i)-usableThrough(x,i)-inbound(x,i-1)>1e-5) return true;
    return false;
  });
  const last=D.days.slice(-7);
  const issued=D.ingredient_handovers.filter(r=>last.some(d=>batchDates[r.batch_id]===d.day));
  return simpleHead("Stock")+stack(
    box(title("Available stock"),
      summaryLink("Levels","All ingredients",D.stock.length,"Current count in recipe units"),
      row("Needs a top-up",need.length+" ›",emptyCount+" empty and needed","","",attr("topups","1")),
      ...timing.map(x=>row(escapeText(x.ingredient),"Check ›","May run short before delivery","","down",attr("item",x.item_id))),
      link("Inventory","Full stock analysis")),
    box(summaryLink("Usage","Usage",kes(sum(issued,"issued_food_kes")),"Issued to kitchen · last 7 days"),
      summaryLink("Outlook","Stock forecast","7 days","Demand and available cover")),
    box(title("Handovers"), ...recentIssues().slice(0,3).map(t=>row(escapeText(t),"Kitchen","Local demo")),
      summaryLink("Handovers","Batch history",dt(today().day),"Recorded kitchen production"),
      link("Checks","Count stock"))
  );
}
function simpleSuppliers(){
  const groups=Object.entries(group(D.supplier_invoices,"supplier"));
  const rejected=new Set(D.receiving.filter(r=>+r.rejected_qty>0).map(r=>r.supplier_invoice_id));
  return simpleHead("Suppliers")+stack(
    box(summaryLink("Invoices","Supplier invoices",D.supplier_invoices.length,kes(sum(bills(),"open_payable_kes"))+" unpaid"),
        summaryLink("Prices","Price changes","Compare"),summaryLink("Orders","Order list",shopping().length+" ingredients")),
    box(title("Supplier ratings"),p("Deliveries without rejected items · 60 days"),
      ...groups.map(([s,a])=>row(escapeText(s),pct(1-a.filter(x=>rejected.has(x.invoice_id)).length/a.length),a.length+" deliveries")),
      link("Deliveries","Check deliveries")),
    box(summaryLink("Prep","Prep list","Plan portions","Check ingredient needs before ordering"))
  );
}
function simpleMoney(){
  const a=moneyDates(), net=sum(a,"net"), total=sum(a,"sales");
  const best=rankedDishes().sort((a,b)=>b.contribution-a.contribution)[0];
  const popular=rankedDishes().sort((a,b)=>b.units-a.units)[0];
  return simpleHead("Money")+stack(
    box(title("Profit & loss"),
      chips(...["day","week","month","year"].map(k=>btn("spanmode",k,spans[k],spanMode===k?"chosen":""))),
      p(dt(a[0].day)+(a.length>1?" – "+dt(a.at(-1).day):"")+" · "+a.length+" recorded day"+(a.length===1?"":"s")),
      '<div class="simpleNet '+(net<0?"down":"up")+'">'+kes(net)+'</div>',
      row("Sales",kes(total)),row("Costs & reserve",kes(total-net)),
      chips(link("Statement","Full P&L"),link("Ledger","Money tools"))),
    box(summaryLink("Forecast","Sales forecast",kes(sum(D.forecast,"predicted_revenue")),"Next 7 days · "+dt(D.forecast[0].date)+" – "+dt(D.forecast.at(-1).date))),
    box(title("Dish performance"),best?row(escapeText(M[best.sku].offering),kes(best.contribution),"Highest contribution after ingredients")+
      row(escapeText(M[popular.sku].offering),popular.units+" sold","Most popular"):p("No paid dishes in this period."),link("Dishes","All dishes")),
    box(summaryLink("Cash","Cash drawer",drawerStatus(),dt(today().day)+" · "+kes(cash(59))+" expected"))
  );
}
function staffTask(){
  const local=p("Practice on this device only. No restaurant records change.");
  if(demoRole==="Manager") return simpleHead("Cash drawer")+box(
    row("Cash sales",kes(cash(59)),"Exclude the opening float"),
    '<form id="demoCash"><label>Counted cash (KES)<input required type="number" min="0" max="100000000" step="0.01" name="amount"></label><button class="primary">Confirm count</button></form>',
    row("Drawer",drawerStatus(),sim.cash[59]==null?"":"Counted "+kes(sim.cash[59])),local);
  const choices=D.stock.filter(x=>counted(x)-sum(lots(x),"qty")>1e-8).sort((a,b)=>a.ingredient.localeCompare(b.ingredient));
  return simpleHead("Handovers")+box(title("Stores → Kitchen"),
    '<form id="demoIssue"><label>Ingredient<select required name="ingredient">'+
    choices.map(x=>'<option value="'+escapeText(x.item_id)+'">'+escapeText(x.ingredient)+' · '+fmt(counted(x)-sum(lots(x),"qty"),5)+' '+escapeText(x.recipe_unit)+'</option>').join("")+
    '</select></label><label>Quantity in the selected unit<input name="amount" required type="number" min="0.00001" step="any"></label><button class="primary">Record handover</button></form>',
    p("Only quantities outside dated batches are available here."),local,
    ...recentIssues().map(t=>row(escapeText(t),"Kitchen")));
}
document.addEventListener("submit",e=>{
  const form=e.target;
  if(!["demoIssue","demoCash"].includes(form.id))return;
  e.preventDefault();
  const field=form.elements.amount, qty=field.valueAsNumber;
  if(!Number.isFinite(qty)||!form.checkValidity())return;
  if(form.id==="demoCash"){
    sim.cash[59]=qty;
    record("Manager · Drawer · "+drawerStatus());
  }else{
    const x=S[form.elements.ingredient.value];
    if(!x||qty>counted(x)-sum(lots(x),"qty")+1e-8){
      field.setCustomValidity("Enter a quantity within available stock.");
      field.reportValidity();
      form.oninput=()=>field.setCustomValidity("");
      return;
    }
    sim.counts[x.item_id]=Math.max(0,counted(x)-qty);
    delete sim.draft;
    delete sim.decisions.order;
    refreshBalances();
    const entry=fmt(qty,5)+" "+x.recipe_unit+" · "+x.ingredient;
    sim.demoIssues=[entry,...recentIssues()].slice(0,50);
    record("Stock keeper · "+entry);
  }
  render();
});

function ownerRender() {
  const extra = {
    Home: simpleAsk, Overview: dashboard,
    Money: simpleMoney, Ledger: moneyHub, Suppliers: simpleSuppliers, Invoices: suppliers,
    Sales: sales,
    Goals: goals,
    Suggestions: suggestions,
    Dish: dishPage,
    Statement: money,
    Stock: simpleStock, Inventory: stockPage,
    Levels: levelsPage,
    Replay: replayPage,
    Ingredient: ingredientPage,
    Outlook: stockOutlook,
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
      "Goals",
      "Suggestions",
      "Dish",
      "Waste",
      "Dishes",
      "Bills",
      "Pricing",
      "Forecast",
      "Cash",
    ],
    stockViews = [
      "Levels",
      "Replay",
      "Ingredient",
      "Outlook",
      "Orders",
      "Checks",
      "Usage",
      "Deliveries",
      "Handovers",
      "Prep",
      "Waste",
      "Suppliers",
    ];
  let parent =
    view === "Prices"
      ? "Suppliers"
      : view === "Targets"
        ? "Stock"
        : view === "Dish"
          ? dishOrigin
          : moneyViews.includes(view)
            ? "Money"
            : stockViews.includes(view)
              ? "Stock"
              : "More";
  if (["Invoices","Prices","Deliveries","Orders","Prep"].includes(view)) parent="Suppliers";
  if (view==="Ledger") parent="Money";
  if (view==="Inventory") parent="Stock";
  if (["Overview","Ask OS"].includes(view)) parent="Home";
  const tabs=["Home","Stock","Suppliers","Money","More"];
  const active=tabs.includes(view)?view:parent;
  const labels=sim.language==="Kiswahili"?["Uliza","Stoo","Wauzaji","Fedha","Zaidi"]:["Ask","Stock","Suppliers","Money","More"];
  $("nav").innerHTML=tabs.map((k,i)=>btn("go",k,glyph([icons[2],icons[3],"M3 4h12v13H3zM15 9h4l3 5v3h-7M7 17a2 2 0 1 0 .01 0M18 17a2 2 0 1 0 .01 0",icons[1],icons[4]][i])+labels[i],active===k?"active":"")).join("");
  const switcher='<select id="demoRole" aria-label="Switch demo user">'+["Owner","Stock keeper","Manager"].map(r=>'<option '+(demoRole===r?'selected':'')+'>'+r+'</option>').join("")+'</select>';
  document.body.classList.toggle("demoStaff",demoRole!=="Owner");
  if(demoRole!=="Owner"){
    $("header").innerHTML='<div class="brand">'+bird+'Aviary</div>'+switcher;
    return {extra,parent};
  }
  $("header").innerHTML =
    btn("go", "Home", bird + "Aviary", "brand") +
    '<div class="controls">' + switcher + '<button data-find="1" aria-label="Search">' +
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
    Home: dashboard,
    Money: money,
    "Ask OS": askPage,
    Stock: simpleStock, Inventory: stockPage,
    Outlook: stockOutlook,
    Pricing: pricing,
    Settings: settings,
    Suppliers: suppliers,
    Waste: waste,
    Forecast: forecast,
    Prep: prep,
    Handovers: handovers,
  };
  const { extra, parent } = ownerRender();
  if (demoRole!=="Owner"){app.innerHTML=staffTask(); return;}
  let content = (extra[view] || f[view] || preferences)();
  app.innerHTML =
    (["Home","Money","Stock","Suppliers","More"].includes(view)
      ? ""
      : btn("go", parent, "‹ " + (parent==="Home"?"Ask":parent), "back")) + content;
  planSummary();
  showCloud();
  if ($("#query")) {
    $("#query").value = stockQuery;
    matches();
  }
  if (view === "Dish") priceCheck();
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
  if (e.target.dataset.portion) {
    if (!e.target.validity.valid) {
      $("#needs").innerHTML = p("Enter whole portions from 0 to 500.");
      return;
    }
    sim.portions ??= {};
    sim.portions[prepDay] ??= {};
    sim.portions[prepDay][e.target.dataset.portion] = e.target.valueAsNumber;
    persist();
    planSummary();
    $("#needs").innerHTML = prepCheck();
    return;
  }
  if (e.target.id === "dishFilter")
    $("#rankList").innerHTML = dishRows(undefined, e.target.value);
  if (e.target.id === "findMenu")
    $("#menuResults").innerHTML = menuRows(e.target.value);
  if (e.target.id === "margin")
    $("#example").innerHTML = marginExample(+e.target.value);
  if (e.target.id === "buffer")
    $("#parExample").innerHTML = parExample(+e.target.value);
  if (e.target.id === "portions")
    $("#portionList").innerHTML = portionCheck(e.target.valueAsNumber);
  if (e.target.id === "lookup") lookup(e.target.value);
  if (e.target.dataset.pack != null) draftTotal();
  if (e.target.id === "query") {
    stockQuery = e.target.value;
    matches();
  }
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
  if(e.target.id==="demoRole"){
    demoRole=e.target.value;
    if(modal.open)modal.close();
    history.replaceState(null,"","#Home");
    selectView("Home",true);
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
  if (demoRole!=="Owner") return;
  if (d.prompt) {
    $("#askInput").value=d.prompt;
    handle({act:"ask"});
    return;
  }
  if (moneyClick(d)) return;
  if (d.replay != null) {
    replayIndex = +d.replay;
    stagedPacks.clear();
    render();
    return;
  }
  if (d.togglepack || d.packset) {
    if (d.togglepack) {
      if (stagedPacks.has(d.togglepack)) stagedPacks.delete(d.togglepack);
      else stagedPacks.add(d.togglepack);
    } else
      stagedPacks = new Set(
        d.packset === "all" ? replayFor(replayIndex).gaps.map((g) => g.id) : [],
      );
    render();
    return;
  }
  if (d.issueday != null) {
    selectView("Handovers");
    day = D.days.length - 14 + Number(d.issueday);
    render();
    return;
  }
  if (d.go === "Levels") {
    filter = ["Stock","Inventory"].includes(view) ? "All" : "Top up";
    stockQuery = "";
  }
  if (d.topups) {
    filter = "Top up";
    stockQuery = "";
    selectView("Levels");
    return;
  }
  if (d.go === "Replay" && view === "Stock") {
    replayIndex = 0;
    stagedPacks.clear();
  }
  if (d.go === "Waste" && view === "Stock") {
    spanMode = "7";
    anchorDay = 59;
  }
  if (d.go === "Usage" && view === "Stock") {
    useDays = 7;
  }
  if (d.usedays) {
    useDays = Number(d.usedays);
    render();
    return;
  }
  if (d.idle) {
    stockQuery = "";
    filter = "Idle";
    selectView("Levels");
    return;
  }
  if (d.coverday != null) {
    supplyDay = +d.coverday;
    selectView("Outlook");
    return;
  }
  if (d.risk) {
    stockQuery = "";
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
  if (handle(d)) return;
  if (d.sku) {
    if (
      ["Money", "Pricing", "Dishes", "Suggestions", "Waste", "Dish"].includes(
        view,
      )
    ) {
      focusSku = d.sku;
      selectView("Dish");
      return;
    }
    sku = d.sku;
    openPane(recipe());
    priceCheck();
    return;
  }
  if (d.item) {
    if (Object.hasOwn(S, d.item)) {
      focusItem = d.item;
      selectView("Ingredient");
    }
    return;
  }
  if (d.inspect != null) {
    day = +d.inspect;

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
            (x.signals
              ? ". Based on the average daily miss in the last four weeks."
              : ". This reflects variation in earlier sales, not a guarantee."),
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
    const store = view === "Targets";
    if (d.reset) {
      if (store) prefs.buffer = defaults.buffer;
      else {
        prefs.margin = defaults.margin;
        sim.goal = seed.goal;
      }
    } else if (store) {
      if (!$("#buffer").reportValidity()) return;
      prefs.buffer = +$("#buffer").value;
    } else {
      if (!$("#margin").reportValidity() || !$("#goal").reportValidity())
        return;
      prefs.margin = +$("#margin").value;
      sim.goal = +$("#goal").value;
    }
    if (store) delete sim.decisions.order;
    save();
    persist();
    render();
    $("#saved").textContent = d.reset
      ? "Defaults restored."
      : "Saved on this device.";
    return;
  }
  if (d.day != null) day = +d.day;
  else if (d.filter) {
    stockQuery = "";
    filter = d.filter;
  } else if (d.ask != null) question = +d.ask;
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
    refreshBalances();
    recipeMap = group(D.recipes, "sku");
    batchDates = Object.fromEntries(
      D.production_batches.map((b) => [b.batch_id, b.service_date]),
    );
    const route = () => {
      try {
        const v = decodeURIComponent(location.hash.slice(1));
        if (v.startsWith("Ingredient/")) {
          const id = v.slice(11);
          if (!Object.hasOwn(S, id)) return "Levels";
          focusItem = id;
          return "Ingredient";
        }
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
