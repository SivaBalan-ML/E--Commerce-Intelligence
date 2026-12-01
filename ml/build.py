"""Build everything the admin site needs.

Run from the project folder:  python ml/build.py

1. Runs the churn, mining and forecasting scripts.
2. Loads the cleaned transactions into a SQLite star schema (data/warehouse.db)
   together with the results.
3. Saves the selected churn model (ml/results/churn_model.joblib).
4. Pairs each made-up demo shopper with one anonymised customer history, so the
   model can score them.
"""
import json
import sqlite3

import joblib
import numpy as np
import pandas as pd

import forecast
import mine
import train
from train import OUT, ROOT, SEED

WAREHOUSE = ROOT / "data" / "warehouse.db"
DEMO_SHOPPERS = 30

SCHEMA = """
CREATE TABLE dim_date    (date_key INTEGER PRIMARY KEY, date TEXT, year INTEGER, quarter INTEGER,
                          month INTEGER, week_start TEXT, day_name TEXT, day_number INTEGER);
CREATE TABLE dim_customer(customer_key INTEGER PRIMARY KEY, customer_id INTEGER);
CREATE TABLE dim_product (product_key INTEGER PRIMARY KEY, stock_code TEXT, description TEXT);
CREATE TABLE dim_country (country_key INTEGER PRIMARY KEY, country TEXT);
CREATE TABLE fact_sales  (sale_id INTEGER PRIMARY KEY,
                          date_key INTEGER REFERENCES dim_date,
                          customer_key INTEGER REFERENCES dim_customer,
                          product_key INTEGER REFERENCES dim_product,
                          country_key INTEGER REFERENCES dim_country,
                          invoice TEXT, quantity INTEGER, unit_price REAL, value REAL, is_cancellation INTEGER);
"""


def load_star(db, lines):
    db.executescript(SCHEMA)
    day = lines.InvoiceDate.dt.normalize()
    date_key = day.dt.strftime("%Y%m%d").astype(int)
    dates = pd.DataFrame({"date_key": date_key, "day": day}).drop_duplicates().sort_values("date_key")
    pd.DataFrame({
        "date_key": dates.date_key, "date": dates.day.dt.strftime("%Y-%m-%d"), "year": dates.day.dt.year,
        "quarter": dates.day.dt.quarter, "month": dates.day.dt.month,
        "week_start": (dates.day - pd.to_timedelta(dates.day.dt.weekday, unit="D")).dt.strftime("%Y-%m-%d"),
        "day_name": dates.day.dt.day_name(), "day_number": dates.day.dt.weekday,
    }).to_sql("dim_date", db, if_exists="append", index=False)

    # key 0 means the line has no customer ID
    customer_codes, customers = pd.factorize(lines["Customer ID"], sort=True)
    pd.DataFrame({"customer_key": np.arange(len(customers) + 1),
                  "customer_id": [None] + [int(c) for c in customers]}
                 ).to_sql("dim_customer", db, if_exists="append", index=False)

    code = lines.StockCode.str.upper()
    product_codes, products = pd.factorize(code, sort=True)
    names = lines.assign(code=code).dropna(subset=["Description"]).groupby("code").Description.agg(
        lambda s: s.mode().iat[0].strip())
    pd.DataFrame({"product_key": np.arange(1, len(products) + 1), "stock_code": products,
                  "description": [names.get(p, p) for p in products]}
                 ).to_sql("dim_product", db, if_exists="append", index=False)

    country_codes, countries = pd.factorize(lines.Country, sort=True)
    pd.DataFrame({"country_key": np.arange(1, len(countries) + 1), "country": countries}
                 ).to_sql("dim_country", db, if_exists="append", index=False)

    pd.DataFrame({
        "date_key": date_key, "customer_key": customer_codes + 1, "product_key": product_codes + 1,
        "country_key": country_codes + 1, "invoice": lines.Invoice, "quantity": lines.Quantity,
        "unit_price": lines.Price, "value": lines.value.round(4), "is_cancellation": lines.cancelled.astype(int),
    }).to_sql("fact_sales", db, if_exists="append", index=False, chunksize=50_000)
    db.executescript("CREATE INDEX ix_fact_date ON fact_sales(date_key);"
                     "CREATE INDEX ix_fact_customer ON fact_sales(customer_key);"
                     "CREATE INDEX ix_fact_product ON fact_sales(product_key);")


def load_results(db, lines, model, features, selected):
    metrics = json.loads((OUT / "metrics.json").read_text(encoding="utf-8"))
    mining = json.loads((OUT / "mining.json").read_text(encoding="utf-8"))
    fc = json.loads((OUT / "forecast.json").read_text(encoding="utf-8"))

    # score every customer active in the year before the data ends
    end = lines.InvoiceDate.max().normalize() + pd.Timedelta(days=1)
    x, _ = train.snapshot(lines, end)
    scores = x[features].copy()
    scores["probability"] = model.predict_proba(x[features])[:, 1]
    segments = pd.read_csv(OUT / "customer_segments.csv", index_col="Customer ID").segment
    scores["segment"] = segments.reindex(scores.index)
    scores.index = scores.index.astype(int)
    scores.index.name = "customer_id"
    scores.to_sql("churn_score", db)

    pd.read_csv(OUT / "rules.csv").to_sql("association_rule", db, index=False)

    test = pd.read_csv(OUT / "forecast_test.csv")
    rows = []
    for column in test.columns[2:]:
        method, horizon = column.rsplit(" (", 1)
        rows.append(pd.DataFrame({"week_start": test.week_start, "horizon": int(horizon[:-2]), "method": method,
                                  "actual": test.actual, "predicted": test[column]}))
    pd.concat(rows).to_sql("forecast_test", db, index=False)

    # the four weeks after the last complete week, using "same week last year"
    weekly = forecast.weekly_sales(lines)
    y, last = weekly.to_numpy(float), weekly.index[-1]
    upcoming = [{"week_start": str((last + k).start_time.date()),
                 "predicted": round(float(y[len(y) + k - 1 - 52]))} for k in range(1, 5)]

    totals = {"first_date": str(lines.InvoiceDate.min().date()), "last_date": str(lines.InvoiceDate.max().date()),
              "lines": len(lines), "customers": int(lines["Customer ID"].nunique()),
              "scored_customers": len(scores), "net_sales": round(float(lines.value.sum()))}
    db.execute("CREATE TABLE result_document (name TEXT PRIMARY KEY, body TEXT)")
    db.executemany("INSERT INTO result_document VALUES (?, ?)", [
        (name, json.dumps(body)) for name, body in
        (("churn", metrics), ("mining", mining), ("forecast", fc), ("upcoming", upcoming), ("totals", totals))])
    db.execute("CREATE TABLE model_info (selected TEXT, features TEXT)")
    db.execute("INSERT INTO model_info VALUES (?, ?)", (selected, json.dumps(features)))

    # demo shoppers: histories spread evenly from lowest to highest risk,
    # leaving out the biggest wholesale buyers
    pool = scores[scores.spend <= scores.spend.quantile(0.9)].sort_values(["probability", "spend"])
    picks = pool.iloc[np.linspace(0, len(pool) - 1, DEMO_SHOPPERS).round().astype(int)]
    picks = picks.sample(frac=1, random_state=SEED)
    picks[features + ["segment"]].reset_index(drop=True).to_sql("demo_history", db, index_label="slot")


def main():
    model, features, selected = train.main()
    mine.main()
    forecast.main()

    print("\nbuilding the warehouse ...", flush=True)
    lines, _ = train.clean(train.load_raw())
    joblib.dump(model, OUT / "churn_model.joblib")
    temp = WAREHOUSE.with_suffix(".building")
    temp.unlink(missing_ok=True)
    db = sqlite3.connect(temp)
    try:
        load_star(db, lines)
        load_results(db, lines, model, features, selected)
        db.commit()
    finally:
        db.close()
    temp.replace(WAREHOUSE)
    print(f"done: {WAREHOUSE.relative_to(ROOT)} ({WAREHOUSE.stat().st_size / 1e6:.0f} MB), selected model: {selected}")


if __name__ == "__main__":
    main()
