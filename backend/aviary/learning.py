"""Walk-forward learning for the fixed, consecutive Aviary demo days only."""
from datetime import date, timedelta
from math import exp
from statistics import mean


def signals(history, ahead):
    recent = sum(history[-7:])
    earlier = sum(history[-14:-7])
    growth = recent / earlier - 1 if earlier else 0
    weekday = mean(history[-7 + ahead::-7])
    return [int(weekday * (1 + .3 * growth)), mean(history[-14:]), history[-7 + ahead]]


def fit(history):
    losses = [0., 0., 0.]
    for i in range(14, len(history)):
        guesses = signals(history[:i], 0)
        scale = max(1, guesses[1])
        for k, guess in enumerate(guesses):
            losses[k] = .95 * losses[k] + min(3, abs(history[i] - guess) / scale)
    scores = [exp(min(losses) - loss) for loss in losses]
    return [s / sum(scores) for s in scores]


def predict(values, weights):
    return round(sum(v * w for v, w in zip(values, weights)))


def enrich(data):
    days = data["days"]
    dates = [date.fromisoformat(d["day"]) for d in days]
    if len(days) < 42 or any(b-a != timedelta(days=1) for a,b in zip(dates,dates[1:])):
        return
    sales = [d["sales"] for d in days]
    audit = []
    for start in range(len(days)-28, len(days), 7):
        history = sales[:start]
        weights = fit(history)
        misses = []
        for j in range(7):
            inputs = signals(history, j)
            misses.append([abs(v-sales[start+j]) for v in
                           (predict(inputs, weights), inputs[0], inputs[2])])
        audit.append(dict(start=days[start]["day"], errors=list(map(mean,zip(*misses)))))
    adaptive, prior, baseline = map(mean,zip(*(week["errors"] for week in audit)))
    weights = fit(sales) if adaptive < prior else [1,0,0]
    error = min(adaptive, prior)
    data["learning"] = dict(weights=weights, weeks=audit, error=error,
                            prior=prior, baseline=baseline, adaptive=adaptive)
    for j, day in enumerate(data["forecast"]):
        inputs = signals(sales, j)
        value = predict(inputs, weights)
        day.update(predicted_revenue=value, signals=inputs,
                   confidence_low=max(0, round(value-error)), confidence_high=round(value+error))
        day.pop("confidence_pct", None)
