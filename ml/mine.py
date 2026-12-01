"""Customer behaviour mining on UCI Online Retail II.

Run from the project folder:  python ml/mine.py

1. K-Means customer segments on recency, frequency and monetary value (RFM).
2. FP-Growth association rules ("bought together"), mined on invoices before
   a cutoff and re-measured on later invoices.

FP-Growth is implemented here, so no extra library is needed.
"""
import json
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, davies_bouldin_score, silhouette_score
from sklearn.preprocessing import StandardScaler

from train import OUT, SEED, TEST_CUTOFF, clean, load_raw, snapshot

FIGURES = OUT / "figures"
RFM = ["recency_days", "orders", "spend"]
K_RANGE = range(2, 9)
K_ALLOWED = range(3, 7)  # two groups only separates active from inactive
MIN_SUPPORT, MIN_CONFIDENCE, MAX_ITEMS = 0.01, 0.3, 3
COLOURS = ["#2a78d6", "#1baf7a", "#eda100", "#008300", "#4a3aa7", "#e34948"]
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e1e0d9"


# ---------- clustering ----------
def kmeans(z, k, seed=SEED):
    return KMeans(n_clusters=k, n_init=20, random_state=seed).fit(z)


def stability(z, k, full, rounds=10):
    """Agreement (adjusted Rand index) between the full fit and fits on 80% samples."""
    rng = np.random.default_rng(SEED)
    scores = []
    for r in range(rounds):
        i = rng.choice(len(z), int(len(z) * 0.8), replace=False)
        scores.append(adjusted_rand_score(full.labels_, kmeans(z[i], k, SEED + r + 1).predict(z)))
    return float(np.mean(scores))


def segment(lines):
    end = lines.InvoiceDate.max().normalize() + pd.Timedelta(days=1)
    features, _ = snapshot(lines, end)  # past 365 days only; the label is unused here
    rfm = features[RFM]
    z = StandardScaler().fit_transform(np.log1p(rfm))

    table, models = [], {}
    for k in K_RANGE:
        m = models[k] = kmeans(z, k)
        table.append({"k": k, "inertia": float(m.inertia_),
                      "silhouette": float(silhouette_score(z, m.labels_)),
                      "davies_bouldin": float(davies_bouldin_score(z, m.labels_)),
                      "stability": stability(z, k, m)})
    k = max((r for r in table if r["k"] in K_ALLOWED), key=lambda r: r["silhouette"])["k"]

    # number the groups from highest to lowest median spend
    order = rfm.groupby(models[k].labels_).spend.median().sort_values(ascending=False).index
    number = {old: new + 1 for new, old in enumerate(order)}
    group = pd.Series([number[v] for v in models[k].labels_], index=rfm.index, name="segment")

    profiles = []
    for g, rows in rfm.groupby(group):
        profiles.append({"segment": int(g), "customers": len(rows), "customer_share": len(rows) / len(rfm),
                         "spend_share": float(rows.spend.sum() / rfm.spend.sum()),
                         **{f"median_{c}": float(rows[c].median()) for c in RFM}})
    # Names describe the three groups found on this data (ordered by spend); check
    # them against the profile table if the data or settings change.
    labels = ["Frequent high spenders", "Regular shoppers", "Occasional, lapsing"] if k == 3 else []
    for p in profiles:
        p["name"] = labels[p["segment"] - 1] if labels else f"Group {p['segment']}"
    return {"as_of": str(end.date()), "features": RFM, "chosen_k": k, "selection": table,
            "profiles": profiles}, rfm.assign(segment=group)


# ---------- FP-Growth ----------
class Node:
    __slots__ = ("item", "count", "parent", "children")

    def __init__(self, item, parent):
        self.item, self.parent, self.count, self.children = item, parent, 0, {}


def fp_growth(patterns, min_count, max_items, suffix=()):
    """patterns: list of (items, count). Yields (itemset, count) for frequent itemsets."""
    counts = defaultdict(int)
    for items, n in patterns:
        for item in items:
            counts[item] += n
    frequent = {i: c for i, c in counts.items() if c >= min_count}
    rank = {i: r for r, i in enumerate(sorted(frequent, key=lambda i: (-frequent[i], i)))}

    root, header = Node(None, None), defaultdict(list)
    for items, n in patterns:
        node = root
        for item in sorted((i for i in items if i in rank), key=rank.get):
            child = node.children.get(item)
            if child is None:
                child = node.children[item] = Node(item, node)
                header[item].append(child)
            child.count += n
            node = child

    for item in sorted(rank, key=rank.get, reverse=True):
        itemset = suffix + (item,)
        yield frozenset(itemset), frequent[item]
        if len(itemset) < max_items:
            base = []
            for node in header[item]:
                path, up = [], node.parent
                while up.item is not None:
                    path.append(up.item)
                    up = up.parent
                if path:
                    base.append((path, node.count))
            yield from fp_growth(base, min_count, max_items, itemset)


def baskets_of(lines):
    buys = lines[~lines.cancelled & lines["Customer ID"].notna()]
    code = buys.StockCode.str.upper()
    grouped = code.groupby(buys.Invoice).agg(set)
    when = buys.groupby("Invoice").InvoiceDate.min()
    names = buys.assign(code=code).dropna(subset=["Description"]).groupby("code").Description.agg(
        lambda s: s.mode().iat[0].strip())
    return grouped, when.loc[grouped.index], names


def association_rules(frequent, total):
    for itemset, count in frequent.items():
        if len(itemset) < 2:
            continue
        for consequent in itemset:
            antecedent = itemset - {consequent}
            confidence = count / frequent[antecedent]
            lift = confidence / (frequent[frozenset([consequent])] / total)
            if confidence >= MIN_CONFIDENCE and lift > 1:
                yield {"antecedent": tuple(sorted(antecedent)), "consequent": consequent, "count": count,
                       "support": count / total, "confidence": confidence, "lift": lift}


def mine_rules(lines):
    baskets, when, names = baskets_of(lines)
    early, late = baskets[when < TEST_CUTOFF], baskets[when >= TEST_CUTOFF]
    min_count = int(np.ceil(MIN_SUPPORT * len(early)))
    frequent = dict(fp_growth([(b, 1) for b in early], min_count, MAX_ITEMS))
    rules = list(association_rules(frequent, len(early)))

    where = defaultdict(set)  # item -> later baskets containing it
    for n, basket in enumerate(late):
        for item in basket:
            where[item].add(n)
    for r in rules:
        has = set.intersection(*(where[i] for i in r["antecedent"]))
        both = has & where[r["consequent"]]
        r["later_baskets_with_antecedent"] = len(has)
        r["later_confidence"] = len(both) / len(has) if has else np.nan
        r["later_lift"] = (r["later_confidence"] / (len(where[r["consequent"]]) / len(late))
                           if has and where[r["consequent"]] else np.nan)
    rules.sort(key=lambda r: (-r["lift"], -r["support"], r["antecedent"], r["consequent"]))
    table = pd.DataFrame(rules)
    label = lambda c: names.get(c, c)
    table.insert(0, "if_bought", table.antecedent.map(lambda a: " + ".join(label(c) for c in a)))
    table.insert(1, "also_bought", table.consequent.map(label))
    table["antecedent"] = table.antecedent.map(" ".join)

    summary = {
        "min_support": MIN_SUPPORT, "min_baskets": min_count, "min_confidence": MIN_CONFIDENCE,
        "max_items_per_set": MAX_ITEMS, "mined_baskets": len(early), "later_baskets": len(late),
        "frequent_itemsets": len(frequent), "rules": len(table),
        "median_confidence": float(table.confidence.median()), "median_lift": float(table.lift.median()),
        "median_later_confidence": float(table.later_confidence.median()),
        "median_later_lift": float(table.later_lift.median()),
        "share_with_later_lift_above_1": float((table.later_lift > 1).mean()),
    }
    return summary, table


# ---------- charts ----------
def style(ax, title):
    ax.set_title(title, loc="left", fontsize=11, color=INK, fontweight="bold")
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color("#c3c2b7")
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.grid(color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def save(fig, name):
    fig.savefig(FIGURES / name, dpi=160, facecolor="white", bbox_inches="tight")
    plt.close(fig)


def draw(segments, customers):
    FIGURES.mkdir(parents=True, exist_ok=True)
    table, k = pd.DataFrame(segments["selection"]), segments["chosen_k"]

    fig, axes = plt.subplots(1, 3, figsize=(12, 3.4), layout="constrained")
    for ax, column, title in zip(axes, ["inertia", "silhouette", "stability"],
                                 ["Elbow: inertia (lower)", "Silhouette (higher)", "Stability (higher)"]):
        style(ax, title)
        ax.plot(table.k, table[column], color=COLOURS[0], linewidth=2, marker="o", markersize=6)
        ax.axvline(k, color=MUTED, linewidth=1, linestyle="--")
        ax.set_xlabel(f"number of groups (dashed: chosen, {k})", color=MUTED, fontsize=9)
    save(fig, "choosing_k.png")

    fig, ax = plt.subplots(figsize=(9, 5.6), layout="constrained")
    style(ax, "Customer groups: how recently and how much they bought")
    jitter = np.random.default_rng(SEED).uniform(-0.4, 0.4, len(customers))
    for p, colour in zip(segments["profiles"], COLOURS):
        m = (customers.segment == p["segment"]).to_numpy()
        ax.scatter(customers.recency_days[m] + jitter[m], customers.spend[m], s=9, alpha=0.45, color=colour,
                   linewidths=0, label=f"{p['segment']}. {p['name']}")
    for p in segments["profiles"]:
        ax.annotate(str(p["segment"]), (p["median_recency_days"], p["median_spend"]), ha="center", va="center",
                    fontsize=11, fontweight="bold", color=INK,
                    bbox={"boxstyle": "circle", "fc": "white", "ec": INK})
    ax.set_yscale("log")
    ax.set_xlabel("days since last order (numbers mark each group's median)", color=MUTED)
    ax.set_ylabel("spend in the past year, GBP (log scale)", color=MUTED)
    ax.legend(frameon=False, fontsize=9, markerscale=2.5, loc="upper center", bbox_to_anchor=(0.5, -0.12), ncols=2)
    save(fig, "segments.png")

    profiles = segments["profiles"]
    y = np.arange(len(profiles))
    fig, ax = plt.subplots(figsize=(9, 0.8 * len(profiles) + 1.4), layout="constrained")
    style(ax, "Share of customers and share of spend by group")
    ax.grid(axis="y", visible=False)
    for offset, key, colour, label in ((-0.19, "customer_share", COLOURS[0], "customers"),
                                       (0.19, "spend_share", COLOURS[1], "spend")):
        values = [p[key] * 100 for p in profiles]
        bars = ax.barh(y + offset, values, height=0.34, color=colour, label=label)
        ax.bar_label(bars, fmt="%.0f%%", padding=3, fontsize=9, color=INK)
    ax.set_yticks(y, [f"{p['segment']}. {p['name']}" for p in profiles])
    ax.invert_yaxis()
    ax.set_xlabel("% of total", color=MUTED)
    ax.legend(frameon=False, fontsize=9, loc="lower right")
    save(fig, "segment_shares.png")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    lines, _ = clean(load_raw())
    segments, customers = segment(lines)
    rules_summary, rules = mine_rules(lines)

    draw(segments, customers)
    customers.round(2).to_csv(OUT / "customer_segments.csv")
    rules.round(4).to_csv(OUT / "rules.csv", index=False)
    (OUT / "mining.json").write_text(
        json.dumps({"segments": segments, "rules": rules_summary}, indent=2), encoding="utf-8")

    print(pd.DataFrame(segments["selection"]).round(3).to_string(index=False))
    print("chosen k:", segments["chosen_k"])
    print(pd.DataFrame(segments["profiles"]).round(3).to_string(index=False))
    print(json.dumps(rules_summary, indent=1))
    print(rules[["if_bought", "also_bought", "support", "confidence", "lift", "later_confidence"]]
          .head(10).round(3).to_string(index=False))


if __name__ == "__main__":
    main()
