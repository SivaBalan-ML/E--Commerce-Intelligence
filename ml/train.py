"""Phase 1 churn pipeline on the public UCI Online Retail II dataset.

Run from the project folder:  python ml/train.py

Dataset: Chen, D. (2012). Online Retail II. UCI Machine Learning Repository.
https://doi.org/10.24432/C5CG6D  (CC BY 4.0)

Churn definition: a customer who bought in the 365 days before a cutoff date
and placed no order in the 90 days from that date.

The split is by time. Each training label window ends before the next cutoff,
and the test cutoff is used once, after every choice has been made.
"""
import json
import platform
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, average_precision_score, confusion_matrix,
                             f1_score, precision_score, recall_score, roc_auc_score)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler
from sklearn.tree import DecisionTreeClassifier, plot_tree

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "ml" / "results"

LOOKBACK = pd.Timedelta(days=365)
HORIZON = pd.Timedelta(days=90)
TEST_CUTOFF = pd.Timestamp("2011-09-10")
TRAIN_CUTOFFS = [TEST_CUTOFF - HORIZON * k for k in (3, 2, 1)]
SEED = 42


def load_raw():
    cache = RAW / "transactions.csv.gz"
    if not cache.exists():
        book = RAW / "online_retail_II.xlsx"
        if not book.exists():
            with zipfile.ZipFile(RAW / "online_retail_II.zip") as z:
                z.extract("online_retail_II.xlsx", RAW)
        sheets = pd.read_excel(book, sheet_name=None, dtype={"Invoice": str, "StockCode": str})
        pd.concat(sheets.values(), ignore_index=True).to_csv(cache, index=False)
    return pd.read_csv(cache, dtype={"Invoice": str, "StockCode": str}, parse_dates=["InvoiceDate"])


def clean(raw):
    """Return (product lines, summary of what was removed)."""
    steps = {"raw rows": len(raw)}
    d = raw.drop_duplicates()  # includes the 1-9 Dec 2010 overlap between the two sheets
    steps["after removing exact duplicates"] = len(d)
    d = d[d.StockCode.str.match(r"^\d{5}")]  # drops postage, fees, manual adjustments, vouchers
    steps["after removing non-product codes"] = len(d)
    cancelled = d.Invoice.str.startswith("C")
    valid_sale = ~cancelled & (d.Quantity > 0) & (d.Price > 0)
    valid_cancel = cancelled & (d.Quantity < 0) & (d.Price > 0)
    d = d[valid_sale | valid_cancel].copy()
    d["cancelled"] = d.Invoice.str.startswith("C")
    d["value"] = d.Quantity * d.Price
    steps["after removing invalid quantity or price"] = len(d)
    return d, steps


def snapshot(lines, cutoff):
    """One row per active customer: features from before the cutoff, label from after it."""
    known = lines.dropna(subset=["Customer ID"])
    past = known[(known.InvoiceDate >= cutoff - LOOKBACK) & (known.InvoiceDate < cutoff)]
    future = known[(known.InvoiceDate >= cutoff) & (known.InvoiceDate < cutoff + HORIZON)]
    buys = past[~past.cancelled]

    orders = buys.groupby(["Customer ID", "Invoice"]).agg(at=("InvoiceDate", "min"), value=("value", "sum")).reset_index()
    g = orders.groupby("Customer ID")
    f = pd.DataFrame({
        "recency_days": (cutoff - g["at"].max()).dt.days,
        "tenure_days": (cutoff - g["at"].min()).dt.days,
        "orders": g.size(),
        "spend": g["value"].sum(),
        "avg_order_value": g["value"].mean(),
    })
    f["avg_gap_days"] = np.where(f.orders > 1, (f.tenure_days - f.recency_days) / (f.orders - 1).clip(lower=1), f.tenure_days)
    recent = orders[orders["at"] >= cutoff - HORIZON].groupby("Customer ID")
    f["orders_last_90d"] = recent.size().reindex(f.index, fill_value=0)
    f["spend_last_90d"] = recent["value"].sum().reindex(f.index, fill_value=0)
    f["distinct_products"] = buys.groupby("Customer ID").StockCode.nunique()
    f["cancelled_invoices"] = past[past.cancelled].groupby("Customer ID").Invoice.nunique().reindex(f.index, fill_value=0)

    bought_again = set(future[~future.cancelled]["Customer ID"])
    y = pd.Series([0 if c in bought_again else 1 for c in f.index], index=f.index, name="churned")
    return f, y


def log_scale(x):
    return np.sign(x) * np.log1p(np.abs(x))


def candidates():
    """Each method with a few settings; the validation window picks one per method."""
    for c in (0.1, 1.0, 10.0):
        yield "Logistic Regression", {"C": c}, make_pipeline(
            FunctionTransformer(log_scale), StandardScaler(), LogisticRegression(C=c, max_iter=5000))
    for depth in (3, 4, 6):
        yield "Decision Tree", {"max_depth": depth}, DecisionTreeClassifier(
            max_depth=depth, min_samples_leaf=100, random_state=SEED)
    for leaf in (10, 30, 80):
        yield "Random Forest", {"min_samples_leaf": leaf}, RandomForestClassifier(
            n_estimators=400, min_samples_leaf=leaf, random_state=SEED, n_jobs=-1)
    for rate, nodes in ((0.02, 7), (0.05, 7), (0.05, 15)):
        yield "Gradient Boosting", {"learning_rate": rate, "max_leaf_nodes": nodes}, HistGradientBoostingClassifier(
            learning_rate=rate, max_leaf_nodes=nodes, max_iter=200, min_samples_leaf=40,
            early_stopping=False, random_state=SEED)


def best_threshold(y, score):
    options = np.unique(np.quantile(score, np.linspace(0.02, 0.98, 97)))
    return float(max(options, key=lambda t: f1_score(y, score >= t)))


def measure(y, score, threshold):
    pred = (score >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {
        "roc_auc": roc_auc_score(y, score),
        "pr_auc": average_precision_score(y, score),
        "precision": precision_score(y, pred, zero_division=0),
        "recall": recall_score(y, pred),
        "f1": f1_score(y, pred),
        "accuracy": accuracy_score(y, pred),
        "threshold": threshold,
        "churn_rate_in_top_10pct": float(np.asarray(y)[np.argsort(-score, kind="stable")[:len(score) // 10]].mean()),
        "confusion": {"true_stay": int(tn), "false_alarm": int(fp), "missed_churn": int(fn), "caught_churn": int(tp)},
    }


def bootstrap(y, scores, reference, rounds=2000):
    """95% intervals for each ROC-AUC and for its gain over the reference method."""
    rng = np.random.default_rng(SEED)
    y = np.asarray(y)
    samples = {name: [] for name in scores}
    for _ in range(rounds):
        i = rng.integers(0, len(y), len(y))
        for name, s in scores.items():
            samples[name].append(roc_auc_score(y[i], s[i]))
    base = np.array(samples[reference])
    return {name: {"roc_auc_95ci": np.percentile(v, [2.5, 97.5]).tolist(),
                   "gain_over_rule_95ci": np.percentile(np.array(v) - base, [2.5, 97.5]).tolist()}
            for name, v in samples.items()}


def draw_tree(model, features):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figures = OUT / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(18, 8), layout="constrained")
    plot_tree(model, max_depth=3, feature_names=features, class_names=["stays", "churns"],
              proportion=True, impurity=False, rounded=True, precision=2, fontsize=9, ax=ax)
    ax.set_title("Decision tree, first three levels (value = share staying, share churning)", loc="left")
    fig.savefig(figures / "decision_tree.png", dpi=140, facecolor="white")
    plt.close(fig)


def monthly_sales(lines):
    month = lines.InvoiceDate.dt.to_period("M").astype(str)
    out = pd.DataFrame({
        "gross_sales_gbp": lines[~lines.cancelled].groupby(month).value.sum(),
        "cancellations_gbp": lines[lines.cancelled].groupby(month).value.sum(),
        "orders": lines[~lines.cancelled].groupby(month).Invoice.nunique(),
    }).fillna(0)
    out["net_sales_gbp"] = out.gross_sales_gbp + out.cancellations_gbp
    out["complete_month"] = out.index != str(lines.InvoiceDate.max().to_period("M"))
    out.index.name = "month"
    return out.round(2)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    lines, cleaning = clean(load_raw())
    last = lines.InvoiceDate.max()
    assert TEST_CUTOFF + HORIZON <= last + pd.Timedelta(days=1), "test label window is incomplete"
    assert TRAIN_CUTOFFS[0] - LOOKBACK >= lines.InvoiceDate.min().normalize(), "not enough history"

    snaps = {c: snapshot(lines, c) for c in TRAIN_CUTOFFS + [TEST_CUTOFF]}

    def stack(cutoffs):
        return (pd.concat([snaps[c][0] for c in cutoffs], ignore_index=True),
                pd.concat([snaps[c][1] for c in cutoffs], ignore_index=True))

    x_fit, y_fit = stack(TRAIN_CUTOFFS[:-1])
    x_val, y_val = stack(TRAIN_CUTOFFS[-1:])
    x_all, y_all = stack(TRAIN_CUTOFFS)
    x_test, y_test = stack([TEST_CUTOFF])

    chosen = {}
    for name, params, model in candidates():
        score = model.fit(x_fit, y_fit).predict_proba(x_val)[:, 1]
        auc = roc_auc_score(y_val, score)
        if name not in chosen or auc > chosen[name]["val_auc"]:
            chosen[name] = {"val_auc": auc, "params": params, "model": model,
                            "threshold": best_threshold(y_val, score)}

    rule = "Recency rule"
    rule_val = x_val.recency_days.to_numpy(float)
    results = {rule: {"validation_roc_auc": roc_auc_score(y_val, rule_val), "settings": {},
                      **measure(y_test, x_test.recency_days.to_numpy(float), best_threshold(y_val, rule_val))}}
    scores = {rule: x_test.recency_days.to_numpy(float)}
    for name, c in chosen.items():
        score = c["model"].fit(x_all, y_all).predict_proba(x_test)[:, 1]
        scores[name] = score
        results[name] = {"validation_roc_auc": c["val_auc"], "settings": c["params"],
                         **measure(y_test, score, c["threshold"])}
        results[name]["mean_predicted_churn"] = float(score.mean())
    for name, interval in bootstrap(y_test, scores, rule).items():
        results[name].update(interval)

    selected = max(chosen, key=lambda n: chosen[n]["val_auc"])
    everyone = np.ones(len(y_test))
    report = {
        "dataset": "UCI Online Retail II (CC BY 4.0), https://doi.org/10.24432/C5CG6D",
        "churn_definition": "bought in the 365 days before the cutoff, no order in the 90 days from it",
        "cleaning": cleaning,
        "lines_without_customer_id": int(lines["Customer ID"].isna().sum()),
        "snapshots": [{"cutoff": str(c.date()), "use": "test" if c == TEST_CUTOFF else "train",
                       "customers": len(snaps[c][1]), "churn_rate": float(snaps[c][1].mean())} for c in snaps],
        "features": list(x_test.columns),
        "selected_on_validation": selected,
        "flag_everyone_baseline": {"precision": float(y_test.mean()), "recall": 1.0,
                                   "f1": f1_score(y_test, everyone), "accuracy": float(y_test.mean())},
        "results": results,
        "versions": {"python": platform.python_version(), "pandas": pd.__version__,
                     "numpy": np.__version__, "scikit-learn": sklearn.__version__},
    }
    (OUT / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    draw_tree(chosen["Decision Tree"]["model"], list(x_test.columns))
    monthly_sales(lines).to_csv(OUT / "monthly_sales.csv")

    print("cleaning:", cleaning)
    for s in report["snapshots"]:
        print(f"{s['use']:5} {s['cutoff']}  customers={s['customers']}  churn={s['churn_rate']:.1%}")
    print(f"\n{'method':20} {'val AUC':>7} {'AUC':>6} {'95% CI':>13} {'gain CI':>15} {'prec':>5} {'rec':>5} {'F1':>5} {'acc':>5}")
    for n, r in results.items():
        lo, hi = r["roc_auc_95ci"]
        g0, g1 = r["gain_over_rule_95ci"]
        print(f"{n:20} {r['validation_roc_auc']:7.3f} {r['roc_auc']:6.3f} {lo:.3f}-{hi:.3f} {g0:+.3f}..{g1:+.3f} "
              f"{r['precision']:5.2f} {r['recall']:5.2f} {r['f1']:5.2f} {r['accuracy']:5.2f}")
    print("top 10% churn rate:", {n: round(r["churn_rate_in_top_10pct"], 3) for n, r in results.items()})
    print("mean predicted churn:", {n: round(r["mean_predicted_churn"], 3) for n, r in results.items() if "mean_predicted_churn" in r})
    print("flag-everyone F1:", round(report["flag_everyone_baseline"]["f1"], 3))
    print("selected on validation:", selected, results[selected]["settings"], results[selected]["confusion"])
    return chosen[selected]["model"], list(x_test.columns), selected  # fitted on all training cutoffs


if __name__ == "__main__":
    main()
