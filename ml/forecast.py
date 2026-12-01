"""Weekly sales forecasting on UCI Online Retail II.

Run from the project folder:  python ml/forecast.py

Linear Regression and Random Forest are compared with three simple baselines,
forecasting 1 week ahead and 4 weeks ahead. Each forecast is made using only
the weeks that were already known (rolling origin). Settings are chosen on a
26-week validation period; the 26 weeks after it are the test period.
"""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression

from train import OUT, SEED, clean, load_raw

HORIZONS = (1, 4)
TEST_WEEKS = VALIDATION_WEEKS = 26
BASELINES = ("Last known week", "Average of last 4 weeks", "Same week last year")
RECENT = ["last", "previous", "mean_4"]
CALENDAR = ["sin_1", "cos_1", "sin_2", "cos_2", "trend"]
FEATURE_SETS = {"recent weeks": RECENT, "recent weeks + calendar": RECENT + CALENDAR}


def weekly_sales(lines):
    """Net sales (cancellations subtracted) for complete Monday-to-Sunday weeks."""
    week = lines.InvoiceDate.dt.to_period("W-SUN")
    totals = lines.groupby(week).value.sum()
    totals = totals.reindex(pd.period_range(totals.index.min(), totals.index.max(), freq="W-SUN"), fill_value=0)
    return totals.iloc[1:-1]  # the data starts and ends part-way through a week


def feature_table(y, weeks, h):
    """Row t holds what is known h weeks before week t, plus week t's calendar position."""
    s = pd.Series(y)
    angle = 2 * np.pi * np.array([w.start_time.dayofyear for w in weeks]) / 365.25
    return pd.DataFrame({
        "last": s.shift(h), "previous": s.shift(h + 1), "mean_4": s.shift(h).rolling(4).mean(),
        "sin_1": np.sin(angle), "cos_1": np.cos(angle), "sin_2": np.sin(2 * angle), "cos_2": np.cos(2 * angle),
        "trend": np.arange(len(s)),
    })


def baseline(name, y, t, h):
    if name == "Last known week":
        return y[t - h]
    if name == "Average of last 4 weeks":
        return y[t - h - 3:t - h + 1].mean()
    return y[t - 52]


def rolling(model, x, y, targets, h):
    """Refit before every target week, using only weeks known h weeks earlier."""
    first = x.dropna().index[0]
    out = []
    for t in targets:
        known = slice(first, t - h)  # label slice: includes week t - h
        model.fit(x.loc[known], y[first:t - h + 1])
        out.append(model.predict(x.loc[[t]])[0])
    return np.array(out)


def candidates():
    for features in FEATURE_SETS:
        yield "Linear Regression", {"inputs": features}, LinearRegression()
        for leaf in (2, 5):
            yield "Random Forest", {"inputs": features, "min_samples_leaf": leaf}, RandomForestRegressor(
                n_estimators=200, min_samples_leaf=leaf, random_state=SEED, n_jobs=-1)


def errors(actual, predicted):
    e = actual - predicted
    sold = actual > 0  # percentage error is undefined for closed weeks
    return {"mae": float(np.abs(e).mean()), "mse": float((e ** 2).mean()), "rmse": float(np.sqrt((e ** 2).mean())),
            "mape": float((np.abs(e[sold]) / actual[sold]).mean() * 100)}


def evaluate(y, weeks, h):
    n = len(y)
    validation = range(n - TEST_WEEKS - VALIDATION_WEEKS, n - TEST_WEEKS)
    test = range(n - TEST_WEEKS, n)
    results, predictions = {}, {}
    for name in BASELINES:
        val = np.array([baseline(name, y, t, h) for t in validation])
        pred = predictions[name] = np.array([baseline(name, y, t, h) for t in test])
        results[name] = {"validation_mae": errors(y[list(validation)], val)["mae"], "settings": {},
                         **errors(y[list(test)], pred)}

    table = feature_table(y, weeks, h)
    best = {}
    for name, settings, model in candidates():
        x = table[FEATURE_SETS[settings["inputs"]]]
        mae = errors(y[list(validation)], rolling(model, x, y, validation, h))["mae"]
        if name not in best or mae < best[name][0]:
            best[name] = (mae, settings, model, x)
    for name, (mae, settings, model, x) in best.items():
        pred = predictions[name] = rolling(model, x, y, test, h)
        results[name] = {"validation_mae": mae, "settings": settings, **errors(y[list(test)], pred)}

    selected = min(results, key=lambda name: results[name]["validation_mae"])
    return {"selected_on_validation": selected, "results": results}, predictions


def draw(y, weeks, report, predictions):
    figures = OUT / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    dates = [w.start_time for w in weeks[-TEST_WEEKS:]]
    actual = y[-TEST_WEEKS:] / 1000
    fig, axes = plt.subplots(len(HORIZONS), 1, figsize=(10, 7), layout="constrained", sharex=True, sharey=True)
    for ax, h in zip(axes, HORIZONS):
        results = report[f"{h}_week_ahead"]["results"]
        model = min(("Linear Regression", "Random Forest"), key=lambda m: results[m]["validation_mae"])
        simple = min(BASELINES, key=lambda m: results[m]["validation_mae"])
        for values, label, colour, width, dash in (
                (actual, "Actual", "#0b0b0b", 2.4, "-"),
                (predictions[h][model] / 1000, model, "#2a78d6", 2, "-"),
                (predictions[h][simple] / 1000, f"Baseline: {simple.lower()}", "#eda100", 2, "--")):
            ax.plot(dates, values, label=label, color=colour, linewidth=width, linestyle=dash, marker="o", markersize=3)
        ax.set_title(f"{h} week{'s' if h > 1 else ''} ahead, test period", loc="left", fontsize=11, fontweight="bold")
        ax.set_ylabel("net sales, GBP thousands", color="#52514e")
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(color="#e1e0d9", linewidth=0.8)
        ax.set_axisbelow(True)
        ax.legend(frameon=False, fontsize=9, loc="upper left")
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    axes[0].set_ylim(0)
    fig.savefig(figures / "forecast_test.png", dpi=160, facecolor="white")
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    lines, _ = clean(load_raw())
    totals = weekly_sales(lines)
    y, weeks = totals.to_numpy(float), totals.index

    report = {"unit": "weekly net sales, GBP", "weeks": len(y),
              "first_week": str(weeks[0].start_time.date()), "last_week": str(weeks[-1].start_time.date()),
              "test_from": str(weeks[-TEST_WEEKS].start_time.date()),
              "validation_from": str(weeks[-TEST_WEEKS - VALIDATION_WEEKS].start_time.date()),
              "average_test_week": float(y[-TEST_WEEKS:].mean())}
    predictions = {}
    for h in HORIZONS:
        report[f"{h}_week_ahead"], predictions[h] = evaluate(y, weeks, h)

    (OUT / "forecast.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    table = pd.DataFrame({"week_start": [w.start_time.date() for w in weeks[-TEST_WEEKS:]],
                          "actual": y[-TEST_WEEKS:],
                          **{f"{name} ({h}w)": p for h in HORIZONS for name, p in predictions[h].items()}})
    table.round(0).to_csv(OUT / "forecast_test.csv", index=False)
    draw(y, weeks, report, predictions)

    print({k: v for k, v in report.items() if not k.endswith("ahead")})
    for h in HORIZONS:
        r = report[f"{h}_week_ahead"]
        print(f"\n{h} week(s) ahead; selected on validation: {r['selected_on_validation']}")
        print(f"{'method':25}{'val MAE':>9}{'MAE':>9}{'RMSE':>9}{'MSE':>11}{'MAPE':>7}  settings")
        for name, m in r["results"].items():
            print(f"{name:25}{m['validation_mae']:9.0f}{m['mae']:9.0f}{m['rmse']:9.0f}{m['mse']:11.3g}"
                  f"{m['mape']:6.1f}%  {m['settings']}")


if __name__ == "__main__":
    main()
