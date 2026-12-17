"""Aviary-only demand planning. Quantities stay in the recipe unit."""


def estimate(history, horizon, method):
    recent = sum(history[-7:]) / 7
    base = sum(history[-30:]) / 30
    if method == "recent":
        return horizon * (recent or base)
    if method == "monthly":
        return horizon * base
    # Shrink noisy weekday estimates toward the 30-day mean.
    return sum((base + sum(history[-7 + i % 7::-7][:4]) / 4) / 2
               for i in range(horizon))


def miss(history, cycle, method):
    errors = []
    for cut in (46, 53):
        predicted = estimate(history[:cut], cycle, method)
        actual = sum(history[cut:cut + cycle])
        errors.append(abs(predicted - actual))
    return sum(errors) / len(errors)


def choose_method(items, histories):
    # Compare like quantities by converting each error to purchase increments.
    errors = {}
    for method in ("monthly", "recent", "weekday"):
        total = 0
        for x in items:
            history = histories[x["item_id"]]
            pack = float(x["order_increment"]) * float(x["base_per_buy_unit"])
            total += miss(history, int(x["cycle"]), method) / pack
        errors[method] = total / len(items)
    return min(errors, key=errors.get)


def projection(history, cycle, method):
    if len(history) != 60 or not 1 <= cycle <= 7:
        raise ValueError("Incomplete Aviary stock history or invalid delivery cycle")
    week = [estimate(history, n, method) for n in range(1, 8)]
    return dict(
        method=method,
        week=[round(q, 5) for q in week],
        miss=round(miss(history, cycle, method), 4),
        active=sum(q > 0 for q in history[-30:]),
        previous=sum(history[-14:-7]),
        issued=sum(history[-7:]),
    )


def need(week, days):
    n, rem = divmod(days, 7)
    return n * week[-1] + (week[rem-1] if rem else 0)


def apply_plan(item, history, method):
    cycle = int(item["cycle"])
    plan = projection(history, cycle, method)
    week = plan["week"]
    rate = week[-1] / 7
    # Count full days covered, including days with no projected issues.
    cover = None
    if rate:
        weeks = int(item["qty"] // week[-1])
        cover = weeks * 7 + sum(weeks * week[-1] + q <= item["qty"] + 1e-8 for q in week)
    item.update(plan=plan, rate=rate, cover=cover, target=round(need(week, cycle+3), 2))
