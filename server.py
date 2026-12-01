"""Solewise local demo server.

Runs two separate sites from one process:

    Admin site           http://localhost:8765/
    Customer storefront  http://localhost:8766/

Databases (SQLite):
    data/warehouse.db  star schema and model results from the public UCI data
                       (built by ml/build.py, opened read-only here)
    data/app.db        the demo store: sample shoppers, orders, events, messages

The shoppers and their past shoe purchases are made up (sample_histories). Their
risk comes from a simple rule, days since the last order (shop_risk). The churn
model trained on the public dataset is only reported in the technical view.
Nothing is sent outside this computer. There is no sign-in, so keep it bound to
this computer only.

Needs numpy and scikit-learn (customer grouping).
"""

import argparse
import json
import os
import random
import sqlite3
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

BASE = Path(__file__).resolve().parent
WAREHOUSE = BASE / "data" / "warehouse.db"
APP_DB = BASE / "data" / "app.db"
PHOTO_DIR = BASE / "store" / "photos"
PHOTO_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
HOST = "127.0.0.1"
# Set these when an HTTPS proxy on the same machine publishes the sites (see deploy/).
# The server still listens on this computer only; the proxy adds HTTPS and the admin password.
PUBLIC = {"admin": os.environ.get("SHOPWISE_ADMIN_URL", "").rstrip("/"),
          "store": os.environ.get("SHOPWISE_STORE_URL", "").rstrip("/")}
# The dataset is in pounds; the sites show rupees at this fixed, approximate rate.
INR_PER_GBP = 125
MAX_BODY = 16 * 1024

NAMES = [
    "Aarav Mehta", "Mia Chen", "Noah Patel", "Zara Williams", "Ethan Kim", "Anaya Singh",
    "Leo Martin", "Isha Kapoor", "Oliver Brown", "Ava Wilson", "Rohan Das", "Amelia Garcia",
    "Kai Thompson", "Priya Nair", "Lucas Moore", "Sofia Ahmed", "Arjun Rao", "Ella Davis",
    "Ibrahim Khan", "Maya Foster", "Dev Shah", "Chloe Brooks", "Ryan Miller", "Nina Joseph",
    "Samir Gupta", "Grace Lee", "Adrian Clark", "Tara Menon", "Daniel Young", "Lina Perez",
    "Aditi Sharma", "Rahul Verma", "Sneha Iyer", "Karthik Reddy", "Pooja Nambiar",
    "Vikram Joshi", "Meera Pillai", "Aryan Kapoor", "Divya Krishnan", "Imran Sheikh",
    "Neha Bansal", "Rohit Menon", "Ananya Das", "Suresh Babu", "Fatima Noor",
    "Harish Kumar", "Lakshmi Raman", "Nikhil Jain", "Shreya Ghosh", "Gautham Raj",
]
# people who open an account later get a name from these
NEW_FIRST = ["Aakash", "Bhavya", "Charan", "Deepika", "Eshan", "Gayathri", "Hari", "Ishita", "Jeevan", "Kavya",
             "Manoj", "Nandini", "Pranav", "Ritika", "Sanjay", "Swathi", "Tarun", "Uma", "Varun", "Yamini"]
NEW_LAST = ["Agarwal", "Bhat", "Chandran", "Desai", "Hegde", "Kulkarni", "Mishra", "Naidu", "Prasad", "Saxena"]
MAX_CUSTOMERS = 200

# Invented demo shoes. Prices are whole rupees and only used for simulated orders;
# "was" is a made-up earlier price for the demo sale. colours: upper, panel, accent, sole.
def shoe(pid, name, category, price, was, shape, colours, summary, details):
    return {"id": pid, "name": name, "category": category, "price": price, "was": was,
            "shape": shape, "colours": colours, "summary": summary, "details": details}


PRODUCTS = [
    shoe("s-volt", "Volt Runner 90", "Running", 1499, 2999, "runner", ["#f3f3ee", "#17181a", "#e3ff1a", "#ffffff"],
         "A cushioned everyday runner with a thick, light midsole.", ["Mesh upper", "Foam midsole", "Lace closure"]),
    shoe("s-court", "Court Classic Low", "Court", 999, 1699, "low", ["#f6f5f0", "#202124", "#b9b9b2", "#efeee8"],
         "A clean low-top that goes with everything.", ["Synthetic leather upper", "Cupsole", "Padded collar"]),
    shoe("s-ridge", "Ridge Trail GT", "Trail", 6499, 10999, "trail", ["#2c313a", "#59616e", "#ff7a1a", "#d5d8dc"],
         "A grippy trail shoe for wet paths.", ["Ripstop upper", "Lugged outsole", "Toe guard"]),
    shoe("s-metro", "Metro High 88", "Street", 1999, 3999, "high", ["#ece8df", "#a92b22", "#161616", "#f5f2e9"],
         "A high-top with a retro court shape.", ["Leather-look upper", "Ankle support", "Rubber cupsole"]),
    shoe("s-glide", "Glide Slip-On", "Slip-on", 599, 999, "slip", ["#1d1d20", "#43434a", "#e3ff1a", "#f2f2ef"],
         "Step in and go, no laces.", ["Knit upper", "Elastic side panel", "Soft insole"]),
    shoe("s-pulse", "Pulse Knit 2", "Running", 1299, 2099, "runner", ["#3f5bdc", "#1b2970", "#e3ff1a", "#ffffff"],
         "A breathable knit runner for short daily runs.", ["Knit upper", "Rocker midsole", "Pull tab"]),
    shoe("s-gum", "Gumline Skate", "Street", 899, 1499, "low", ["#34432f", "#586b4b", "#f1e9d6", "#b9813f"],
         "A flat-soled low-top with a gum outsole.", ["Suede-look upper", "Gum outsole", "Reinforced toe"]),
    shoe("s-summit", "Summit Mid", "Trail", 7199, 13999, "mid", ["#7d5c3a", "#40301f", "#eadcc0", "#2b2b2b"],
         "A mid-height boot-style trail shoe.", ["Water-resistant finish", "Lugged outsole", "Padded ankle"]),
]
PRODUCT_BY_ID = {p["id"]: p for p in PRODUCTS}
SIZES = range(6, 13)  # UK sizes

CLIENT_EVENTS = {"sign_in", "view_product", "add_to_cart", "remove_from_cart"}

APP_SCHEMA = """
CREATE TABLE meta     (key TEXT PRIMARY KEY, value INTEGER NOT NULL);
CREATE TABLE customer (id TEXT PRIMARY KEY, name TEXT, email TEXT, segment INTEGER, risk INTEGER,
                       created_at TEXT, {features});
CREATE TABLE signup   (day TEXT, number INTEGER, customer_id TEXT, PRIMARY KEY (day, number));
CREATE TABLE history_order (customer_id TEXT REFERENCES customer, at TEXT, product_id TEXT,
                            price REAL, qty INTEGER);
CREATE TABLE demo_order      (id TEXT PRIMARY KEY, customer_id TEXT REFERENCES customer, total REAL, at TEXT);
CREATE TABLE demo_order_item (order_id TEXT REFERENCES demo_order, product_id TEXT, name TEXT,
                              price REAL, qty INTEGER);
CREATE TABLE event    (seq INTEGER PRIMARY KEY, type TEXT, customer_id TEXT REFERENCES customer,
                       at TEXT, detail TEXT);
CREATE TABLE notification (id TEXT PRIMARY KEY, customer_id TEXT REFERENCES customer, title TEXT,
                           message TEXT, sent_at TEXT, delivered_at TEXT, read_at TEXT);
"""

# Predefined warehouse queries; the browser can only choose one by name.
OLAP = {
    "quarter": ("Net sales by year and quarter", """
SELECT d.year AS Year, d.quarter AS Quarter,
       ROUND(SUM(f.value)) AS "Net sales (GBP)",
       COUNT(DISTINCT CASE WHEN f.is_cancellation = 0 THEN f.invoice END) AS Orders
FROM fact_sales f JOIN dim_date d USING (date_key)
GROUP BY d.year, d.quarter
ORDER BY d.year, d.quarter"""),
    "country": ("Top 10 countries by net sales", """
SELECT c.country AS Country,
       ROUND(SUM(f.value)) AS "Net sales (GBP)",
       COUNT(DISTINCT f.customer_key) AS "Customer keys"
FROM fact_sales f JOIN dim_country c USING (country_key)
GROUP BY c.country
ORDER BY SUM(f.value) DESC
LIMIT 10"""),
    "product": ("Top 10 products by net sales", """
SELECT p.description AS Product,
       SUM(f.quantity) AS "Net units",
       ROUND(SUM(f.value)) AS "Net sales (GBP)"
FROM fact_sales f JOIN dim_product p USING (product_key)
GROUP BY p.product_key
ORDER BY SUM(f.value) DESC
LIMIT 10"""),
    "weekday": ("Net sales by day of week", """
SELECT d.day_name AS Day,
       ROUND(SUM(f.value)) AS "Net sales (GBP)",
       COUNT(DISTINCT d.date_key) AS "Trading days"
FROM fact_sales f JOIN dim_date d USING (date_key)
GROUP BY d.day_number, d.day_name
ORDER BY d.day_number"""),
}

HTML = "text/html; charset=utf-8"
JS = "text/javascript; charset=utf-8"
CSS = "text/css; charset=utf-8"

# Only these files are ever served. The databases and everything else stay private.
STATIC = {
    "admin": {
        "/": ("admin/index.html", HTML),
        "/index.html": ("admin/index.html", HTML),
        "/admin.css": ("admin/admin.css", CSS),
        "/admin.js": ("admin/admin.js", JS),
    },
    "store": {
        "/": ("store/index.html", HTML),
        "/index.html": ("store/index.html", HTML),
        "/store.js": ("store/store.js", JS),
        "/store.css": ("store/store.css", CSS),
    },
}

lock = threading.Lock()
ports = {"admin": 8765, "store": 8766}
features = []
cache = {}


class ApiError(Exception):
    def __init__(self, message, status=HTTPStatus.BAD_REQUEST):
        super().__init__(message)
        self.status = status


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


# ---- databases and model ---------------------------------------------------

def connect_app():
    db = sqlite3.connect(APP_DB)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def connect_warehouse():
    db = sqlite3.connect(WAREHOUSE.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def rows(db, sql, *args):
    return [dict(r) for r in db.execute(sql, args)]


def shop_risk(days_since_order):
    """The shop's own rule, as a score out of 100. It is not a probability and not the churn model.

    Under 90 days: 0 to 49 (low). 90 to 179 days: 50 to 89 (medium). 180 days or more: 90 to 99 (high).
    """
    days = int(days_since_order)
    if days < 90:
        return round(days / 89 * 49)
    if days < 180:
        return 50 + round((days - 90) / 89 * 39)
    return 90 + min(9, (days - 180) // 20)


def load_model():
    """Check the warehouse is there and read the names of the customer measures."""
    global features
    if not WAREHOUSE.exists():
        sys.exit('The database is missing. Run "python ml/build.py" first.')
    db = connect_warehouse()
    try:
        features = json.loads(db.execute("SELECT features FROM model_info").fetchone()[0])
    finally:
        db.close()


def sample_histories():
    """Made-up past-year shoe purchases: one list of (days ago, product, qty) per starting customer."""
    rng = random.Random(7)  # fixed, so every reset gives the same shop
    # 39 ordered within 90 days, 6 are slipping (90 to 179 days) and 5 have lapsed (180 or more)
    kinds = ["loyal"] * 12 + ["regular"] * 27 + ["slipping"] * 6 + ["lapsed"] * 5
    rng.shuffle(kinds)
    shape = {"loyal": ((4, 7), (3, 30)), "regular": ((2, 3), (5, 60)),
             "slipping": ((1, 3), (95, 170)), "lapsed": ((1, 2), (190, 320))}
    weights = [10 if p["price"] <= 2000 else 1 for p in PRODUCTS]  # premium pairs are rare
    histories = []
    for kind in kinds:
        orders, newest = shape[kind]
        count, last = rng.randint(*orders), rng.randint(*newest)
        days = [last] + rng.sample(range(last + 10, 361), count - 1)
        histories.append([(d, rng.choices(PRODUCTS, weights)[0], 2 if rng.random() < 0.1 else 1)
                          for d in sorted(days)])
    return histories


def model_inputs(history):
    """The churn model's inputs for one history. Money is in pounds, as in its training data."""
    days = [d for d, _, _ in history]
    values = [p["price"] * q / INR_PER_GBP for _, p, q in history]
    count, spend, recency, tenure = len(history), sum(values), min(days), max(days)
    return {
        "recency_days": recency, "tenure_days": tenure, "orders": count, "spend": spend,
        "avg_order_value": spend / count,
        "avg_gap_days": (tenure - recency) / (count - 1) if count > 1 else tenure,
        "orders_last_90d": sum(d < 90 for d in days),
        "spend_last_90d": sum(v for d, v in zip(days, values) if d < 90),
        "distinct_products": len({p["id"] for _, p, _ in history}), "cancelled_invoices": 0,
    }


def group_customers(inputs):
    """K-Means on the shop's own customers; 1 is the highest-spending group."""
    import numpy as np
    from sklearn.cluster import KMeans
    from sklearn.preprocessing import StandardScaler
    rfm = np.array([[v["recency_days"], v["orders"], v["spend"]] for v in inputs], float)
    labels = KMeans(n_clusters=3, n_init=20, random_state=42).fit_predict(StandardScaler().fit_transform(np.log1p(rfm)))
    order = sorted(range(3), key=lambda k: -float(np.median(rfm[labels == k, 2])))
    return [order.index(k) + 1 for k in labels]


def seed(version=1):
    histories = sample_histories()
    inputs = [model_inputs(h) for h in histories]
    groups = group_customers(inputs)
    temp = APP_DB.with_suffix(".building")
    temp.unlink(missing_ok=True)
    db = sqlite3.connect(temp)
    db.row_factory = sqlite3.Row
    try:
        db.executescript(APP_SCHEMA.format(features=", ".join(f"{f} REAL" for f in features)))
        db.executemany("INSERT INTO meta VALUES (?, ?)", [("version", version), ("next_id", 1)])
        columns = ["id", "name", "email", "segment", "risk", "created_at", *features]
        now = datetime.now(timezone.utc)
        joined = random.Random(23)
        db.execute("INSERT INTO meta VALUES ('seeded_at', ?)", (int(now.timestamp()),))
        for i, (name, history, values, group) in enumerate(zip(NAMES, histories, inputs, groups)):
            cid = f"c{i + 1:02d}"
            # the account is opened before the first purchase, at a daytime hour
            opened = (datetime.now() - timedelta(days=max(d for d, _, _ in history) + joined.randint(1, 20))).replace(
                hour=joined.randint(9, 21), minute=joined.randint(0, 59), second=0, microsecond=0)
            record = [cid, name, name.lower().replace(" ", ".") + "@example.com",
                      group, shop_risk(values["recency_days"]), utc_text(opened), *(values[f] for f in features)]
            db.execute(f"INSERT INTO customer ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", record)
            db.executemany("INSERT INTO history_order VALUES (?, ?, ?, ?, ?)", [
                (cid, (now - timedelta(days=d)).isoformat(timespec="seconds"), p["id"], p["price"], q)
                for d, p, q in history])
        db.commit()
        ensure_auto_tables(db)
    finally:
        db.close()
    os.replace(temp, APP_DB)


def utc_text(local):
    """A local time as the UTC text stored in the database."""
    return local.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def signup_times(day):
    """1 or 3 people open an account each day; the same day always gives the same times."""
    rng = random.Random(day.toordinal())
    return [day.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(minutes=m)
            for m in sorted(rng.randint(8 * 60, 21 * 60 + 59) for _ in range(rng.choice([1, 3])))]


def add_signups(db, now=None):
    """Create the accounts whose time has come, including days when the server was off (up to 30)."""
    now = now or datetime.now()
    since = datetime.fromtimestamp(meta(db, "seeded_at"))
    day = max(since, now - timedelta(days=30)).replace(hour=0, minute=0, second=0, microsecond=0)
    added = 0
    while day <= now:
        for number, when in enumerate(signup_times(day)):
            if not since < when <= now:
                continue
            if db.execute("SELECT 1 FROM signup WHERE day = ? AND number = ?",
                          (day.date().isoformat(), number)).fetchone():
                continue
            count = db.execute("SELECT COUNT(*) FROM customer").fetchone()[0]
            if count >= MAX_CUSTOMERS:
                break
            taken = {r[0] for r in db.execute("SELECT name FROM customer")}
            rng = random.Random(f"{day.toordinal()}-{number}")
            name = rng.choice([f"{a} {b}" for a in NEW_FIRST for b in NEW_LAST if f"{a} {b}" not in taken])
            cid = f"c{count + 1:02d}"
            columns = ["id", "name", "email", "segment", "risk", "created_at", *features]
            # no order yet, so no churn score
            record = [cid, name, name.lower().replace(" ", ".") + "@example.com", 0, None, utc_text(when),
                      *(0 for _ in features)]
            db.execute(f"INSERT INTO customer ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", record)
            db.execute("INSERT INTO signup VALUES (?, ?, ?)", (day.date().isoformat(), number, cid))
            db.execute("INSERT INTO event (type, customer_id, at, detail) VALUES ('sign_up', ?, ?, '{}')",
                       (cid, utc_text(when)))
            added += 1
        day += timedelta(days=1)
    if added:
        commit(db)
    return added


def commit(db):
    db.execute("UPDATE meta SET value = value + 1 WHERE key = 'version'")
    db.commit()


def meta(db, key):
    return db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()[0]


def new_id(db, prefix):
    value = meta(db, "next_id")
    db.execute("UPDATE meta SET value = value + 1 WHERE key = 'next_id'")
    return f"{prefix}{value:05d}"


def find_customer(db, customer_id):
    row = db.execute("SELECT * FROM customer WHERE id = ?", (str(customer_id),)).fetchone()
    if not row:
        raise ApiError("Unknown sample customer.", HTTPStatus.NOT_FOUND)
    return dict(row)


def add_event(db, customer, kind, at=None, **detail):
    db.execute("INSERT INTO event (type, customer_id, at, detail) VALUES (?, ?, ?, ?)",
               (kind, customer["id"], at or stamp(), json.dumps(detail)))


def events(db, limit):
    found = rows(db, "SELECT e.*, c.name FROM event e JOIN customer c ON c.id = e.customer_id "
                     "ORDER BY seq DESC LIMIT ?", limit)
    return [{"id": e["seq"], "type": e["type"], "customerId": e["customer_id"], "customerName": e["name"],
             "at": e["at"], **json.loads(e["detail"])} for e in found]


def orders(db, where="", *args):
    found = rows(db, "SELECT o.*, c.name FROM demo_order o JOIN customer c ON c.id = o.customer_id "
                     f"{where} ORDER BY o.at DESC, o.id DESC LIMIT 100", *args)
    return [{"id": o["id"], "customerId": o["customer_id"], "customerName": o["name"], "total": o["total"],
             "at": o["at"], "simulated": True,
             "items": rows(db, "SELECT product_id AS productId, name, price, qty FROM demo_order_item "
                               "WHERE order_id = ?", o["id"])} for o in found]


def notifications(db, where="", *args):
    found = rows(db, "SELECT n.*, c.name, a.notification_id AS auto_id FROM notification n "
                     "JOIN customer c ON c.id = n.customer_id LEFT JOIN auto_send a ON a.notification_id = n.id "
                     f"{where} ORDER BY n.id DESC LIMIT 300", *args)
    return [{"id": n["id"], "customerId": n["customer_id"], "customerName": n["name"], "title": n["title"],
             "message": n["message"], "sentAt": n["sent_at"], "deliveredAt": n["delivered_at"],
             "readAt": n["read_at"], "auto": n["auto_id"] is not None,
             "status": "read" if n["read_at"] else "delivered" if n["delivered_at"] else "sent"} for n in found]


def text_field(body, key, limit):
    value = body.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ApiError(f"'{key}' is required.")
    value = value.strip()
    if len(value) > limit:
        raise ApiError(f"'{key}' must be {limit} characters or fewer.")
    return value


def product_for(product_id):
    product = PRODUCT_BY_ID.get(product_id) if isinstance(product_id, str) else None
    if not product:
        raise ApiError("Unknown product.")
    return product


# ---- Orders ----------------------------------------------------------------

# how many made-up purchases the shop gets in a day (fewest, most), between these hours
DAILY_ORDERS = (2, 5)
SALES_HOURS = (9, 21)


def insert_order(db, customer_id, lines, at):
    order_id = new_id(db, "SW-")
    total = sum(line["price"] * line["qty"] for line in lines)
    db.execute("INSERT INTO demo_order VALUES (?, ?, ?, ?)", (order_id, customer_id, total, at))
    db.executemany("INSERT INTO demo_order_item VALUES (?, ?, ?, ?, ?)",
                   [(order_id, l["productId"], l["name"], l["price"], l["qty"]) for l in lines])
    return order_id


def order_line(product, size, qty=1):
    return {"productId": product["id"], "name": f"{product['name']} \u00b7 UK {size}", "price": product["price"], "qty": qty}


def refresh_customers(db, now=None):
    """Order count, spend, days since the last order and risk, all from the one order list."""
    today = (now or datetime.now()).date()
    found = {}
    for r in db.execute("SELECT o.id, o.customer_id, o.at, o.total, i.product_id FROM demo_order o "
                        "JOIN demo_order_item i ON i.order_id = o.id"):
        when = datetime.fromisoformat(r["at"].replace("Z", "+00:00")).astimezone().date()
        history = found.setdefault(r["customer_id"], {})
        order = history.setdefault(r["id"], {"days": max(0, (today - when).days),
                                             "value": r["total"] / INR_PER_GBP, "products": set()})
        order["products"].add(r["product_id"])
    changed = 0
    for customer in rows(db, "SELECT * FROM customer"):
        history = list(found.get(customer["id"], {}).values())
        if not history:
            continue  # a new account with nothing bought yet
        days = [o["days"] for o in history]
        count, spend, recency, tenure = len(history), sum(o["value"] for o in history), min(days), max(days)
        values = {
            "recency_days": recency, "tenure_days": tenure, "orders": count, "spend": spend,
            "avg_order_value": spend / count,
            "avg_gap_days": (tenure - recency) / (count - 1) if count > 1 else tenure,
            "orders_last_90d": sum(d < 90 for d in days),
            "spend_last_90d": sum(o["value"] for o in history if o["days"] < 90),
            "distinct_products": len(set().union(*(o["products"] for o in history))), "cancelled_invoices": 0,
        }
        risk = shop_risk(recency)
        if risk == customer["risk"] and all(abs((customer[f] or 0) - values[f]) < 1e-6 for f in features):
            continue
        db.execute(f"UPDATE customer SET risk = ?, {', '.join(f'{f} = ?' for f in features)} WHERE id = ?",
                   (risk, *(values[f] for f in features), customer["id"]))
        changed += 1
    return changed


def place_order(db, customer, lines, at, daily=False):
    """Record a purchase, from the shop's checkout or from the day's made-up shoppers."""
    order_id = insert_order(db, customer["id"], lines, at)
    refresh_customers(db)
    after = db.execute("SELECT risk FROM customer WHERE id = ?", (customer["id"],)).fetchone()[0]
    detail = {"orderId": order_id, "total": sum(l["price"] * l["qty"] for l in lines),
              "itemCount": sum(l["qty"] for l in lines), "riskBefore": customer["risk"], "riskAfter": after}
    if daily:
        detail["daily"] = True
    add_event(db, customer, "checkout", at=at, **detail)
    return order_id


def sale_times(day):
    """When the day's purchases happen; the same day always gives the same times."""
    rng = random.Random(f"sales-{day.toordinal()}")
    start, end = SALES_HOURS
    minutes = sorted(rng.sample(range(start * 60, end * 60), rng.randint(*DAILY_ORDERS)))
    return [day.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(minutes=m) for m in minutes]


def add_daily_orders(db, now=None):
    """Made-up purchases whose time has come, including days when the computer was off (up to 30).

    Only customers at low risk and new accounts buy by themselves. Those at medium or high risk
    are the ones the shop is trying to win back, so they buy only when someone uses the shop.
    """
    now = now or datetime.now()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    db.execute("INSERT OR IGNORE INTO meta VALUES ('sales_from', ?)", (int(midnight.timestamp()),))
    day = max(datetime.fromtimestamp(meta(db, "sales_from")), midnight - timedelta(days=30))
    added = 0
    while day <= now:
        key = day.date().isoformat()
        for number, when in enumerate(sale_times(day)):
            if when > now or db.execute("SELECT 1 FROM sim_order WHERE day = ? AND number = ?", (key, number)).fetchone():
                continue
            at = utc_text(when)
            bought = {r[0] for r in db.execute("SELECT customer_id FROM sim_order WHERE day = ?", (key,))}
            pool = [c for c in rows(db, "SELECT * FROM customer ORDER BY rowid")
                    if (c["risk"] is None or c["risk"] < 50) and c["created_at"] <= at and c["id"] not in bought]
            if not pool:
                continue
            rng = random.Random(f"sale-{day.toordinal()}-{number}")
            customer = rng.choice(pool)
            # each purchase of a day is a different shoe; premium pairs come up rarely
            draw = random.Random(f"shoes-{day.toordinal()}")
            shelf = sorted(PRODUCTS, key=lambda p: draw.random() ** (1 / (10 if p["price"] <= 2000 else 1)), reverse=True)
            picked = [shelf[number % len(shelf)]]
            if rng.random() < 0.15:  # now and then a second, different pair
                picked.append(rng.choice([p for p in PRODUCTS if p["price"] <= 2000 and p["id"] != picked[0]["id"]]))
            size = random.Random(customer["id"]).randint(6, 11)  # each customer keeps one size
            place_order(db, customer, [order_line(p, size) for p in picked], at, daily=True)
            db.execute("INSERT INTO sim_order VALUES (?, ?, ?)", (key, number, customer["id"]))
            added += 1
        day += timedelta(days=1)
    if added:
        commit(db)
    else:
        db.commit()
    return added


def regroup(db):
    """K-Means groups again once a day, and when a new account makes its first purchase."""
    today = datetime.now().toordinal()
    buyers = rows(db, "SELECT * FROM customer WHERE orders > 0 ORDER BY rowid")
    done = db.execute("SELECT value FROM meta WHERE key = 'grouped_day'").fetchone()
    if done and done[0] == today and all(c["segment"] for c in buyers):
        return
    for customer, group in zip(buyers, group_customers(buyers)):
        db.execute("UPDATE customer SET segment = ? WHERE id = ?", (group, customer["id"]))
    db.execute("INSERT OR REPLACE INTO meta VALUES ('grouped_day', ?)", (today,))
    commit(db)


def update_shop(db):
    """Run by the scheduler: today's purchases, then days-since and risk, then the groups."""
    add_daily_orders(db)
    if refresh_customers(db):
        commit(db)
    regroup(db)


def move_past_purchases(db):
    """Past purchases become ordinary orders, so the shop's My orders shows what the admin counts."""
    found = rows(db, "SELECT * FROM history_order ORDER BY at")
    for r in found:
        rng = random.Random(f"{r['customer_id']}|{r['at'][:10]}")
        local = datetime.fromisoformat(r["at"].replace("Z", "+00:00")).astimezone().replace(
            hour=rng.randint(9, 20), minute=rng.randint(0, 59), second=0, microsecond=0, tzinfo=None)
        size = random.Random(r["customer_id"]).randint(6, 11)
        insert_order(db, r["customer_id"], [order_line(PRODUCT_BY_ID[r["product_id"]], size, r["qty"])], utc_text(local))
    if found:
        db.execute("DELETE FROM history_order")
        db.execute("UPDATE meta SET value = value + 1 WHERE key = 'version'")


# ---- Automatic messages ----------------------------------------------------

# (lowest risk score, messages a day): checked from the top
AUTO_PLAN = [(90, 3), (50, 2), (0, 1)]
# local-hour windows for each of the day's messages; every customer gets their own minute inside them
AUTO_WINDOWS = {1: ((10, 19),), 2: ((9, 13), (16, 20)), 3: ((9, 12), (13, 16), (18, 21))}
QUIET_HOURS = (8, 22)  # nothing is sent before 8 am or from 10 pm
AUTO_GAP = 60          # seconds between two automatic messages, so they never arrive in a bunch

# {name} is the first name, {shoe} the last shoe the customer bought
AUTO_MESSAGES = {
    "High": [
        ("We miss you, {name}", "It has been a long while since your {shoe}. Come and see what is on the shelves now."),
        ("{name}, come back for a look", "Your last pair was the {shoe}. The sale has pairs from \u20b9599."),
        ("Been a while, {name}", "How is the {shoe} holding up? If it is worn out, we have fresh pairs waiting."),
        ("A pair for your return", "{name}, runners, courts and trail shoes are marked down in the sale."),
        ("Still with us, {name}?", "We have not seen you since the {shoe}. Take two minutes to see the new markdowns."),
        ("Your size may be waiting", "{name}, check the sale for your size before you pick your next pair."),
        ("Up to 50% off, {name}", "Come back to Solewise. Selected pairs are at half price in the demo sale."),
        ("Time to replace the {shoe}?", "{name}, everyday pairs start at \u20b9599. Have a look when you can."),
    ],
    "Medium": [
        ("Time for a new pair, {name}?", "It has been a few months since your {shoe}. See what is in the sale."),
        ("Picked for you, {name}", "If you liked the {shoe}, take a look at the other pairs on sale."),
        ("{name}, something to go with it", "A second pair gives your {shoe} a rest. Prices start at \u20b9599."),
        ("Don't miss the sale", "{name}, Black Friday demo prices are on across running, court and street."),
        ("A quick hello from Solewise", "{name}, drop in and see the markdowns since your last order."),
        ("Weekend pair, {name}?", "Slip-ons and street pairs are marked down. See which one suits you."),
        ("Still enjoying your {shoe}?", "{name}, when you want another pair, the sale is a good time to look."),
    ],
    "Low": [
        ("Thanks, {name}", "We hope the {shoe} is treating you well."),
        ("This week at Solewise", "{name}, have a look at the latest sale pairs whenever you like."),
        ("Care tip for your {shoe}", "{name}, let it dry in the shade after a wet day, away from direct heat."),
        ("New markdowns, {name}", "A few prices have come down. Browse when you have a moment."),
        ("Good to have you, {name}", "Your orders are saved under My orders whenever you want to check them."),
        ("A tip from Solewise", "{name}, loosen the laces before taking your {shoe} off. The heel keeps its shape."),
        ("Pairs from \u20b9599", "{name}, if someone at home needs shoes, the sale starts at \u20b9599."),
        ("Keep them fresh", "{name}, a soft brush after use keeps your {shoe} looking new for longer."),
    ],
    "New": [
        ("Welcome to Solewise, {name}", "Your account is ready. Shoes start at \u20b9599."),
        ("Find your first pair, {name}", "Have a look at running, court, trail and street shoes in the sale."),
        ("Not sure where to start?", "{name}, filter by type on the shop page to narrow things down."),
        ("{name}, sizes 6 to 12", "Pick your size on any pair and add it to your bag."),
        ("Your first sale at Solewise", "{name}, selected pairs are up to 50% off right now."),
    ],
}


def level_of(risk):
    if risk is None:
        return "New"
    return "High" if risk >= 90 else "Medium" if risk >= 50 else "Low"


def send_time(customer_id, day, slot, count):
    """When this customer's message is due: their own minute, the same however often it is asked."""
    start, end = AUTO_WINDOWS[count][slot]
    minute = random.Random(f"{day.isoformat()}|{customer_id}|{slot}").randrange((end - start) * 60)
    return datetime(day.year, day.month, day.day, start) + timedelta(minutes=minute)


def last_shoe(db, customer_id):
    found = db.execute(
        "SELECT product_id FROM (SELECT at, product_id FROM history_order WHERE customer_id = ? "
        "UNION ALL SELECT o.at, i.product_id FROM demo_order o JOIN demo_order_item i ON i.order_id = o.id "
        "WHERE o.customer_id = ?) ORDER BY at DESC LIMIT 1", (customer_id, customer_id)).fetchone()
    product = PRODUCT_BY_ID.get(found[0]) if found else None
    return product["name"] if product else "last pair"


def per_day(risk):
    if risk is None:  # a new account with no order yet
        return 1
    return next(count for lowest, count in AUTO_PLAN if risk >= lowest)


def ensure_auto_tables(db):
    # one row per customer, day and time slot, so nothing is ever sent twice
    db.execute("CREATE TABLE IF NOT EXISTS auto_send (customer_id TEXT, day TEXT, slot INTEGER, "
               "notification_id TEXT, PRIMARY KEY (customer_id, day, slot))")
    db.execute("INSERT OR IGNORE INTO meta VALUES ('autopilot', 1)")
    db.execute("CREATE TABLE IF NOT EXISTS sim_order (day TEXT, number INTEGER, customer_id TEXT, "
               "PRIMARY KEY (day, number))")
    move_past_purchases(db)
    db.commit()


def auto_run(db, force=False, now=None):
    """Send at most one message: the one that has been due, highest risk first.

    force sends the next one in line without waiting for its time. If several of a customer's
    times were missed (the computer was off), only the latest is sent; the one-a-minute gap
    spreads the catching up.
    """
    now = now or datetime.now()  # local time
    day = now.date().isoformat()
    if not force:
        if not QUIET_HOURS[0] <= now.hour < QUIET_HOURS[1]:
            return 0
        last = db.execute("SELECT MAX(n.sent_at) FROM notification n "
                          "JOIN auto_send a ON a.notification_id = n.id").fetchone()[0]
        if last:
            since = now.astimezone(timezone.utc) - datetime.fromisoformat(last.replace("Z", "+00:00"))
            if 0 <= since.total_seconds() < AUTO_GAP:
                return 0
    queue = []
    for number, customer in enumerate(rows(db, "SELECT id, name, risk FROM customer ORDER BY rowid")):
        count = per_day(customer["risk"])
        done = rows(db, "SELECT slot, notification_id FROM auto_send WHERE customer_id = ? AND day = ?",
                    customer["id"], day)
        used = {d["slot"] for d in done}
        if sum(d["notification_id"] is not None for d in done) >= count:
            continue  # today's limit is reached
        waiting = [(slot, send_time(customer["id"], now.date(), slot, count))
                   for slot in range(count) if slot not in used]
        due = waiting[:1] if force else [(slot, when) for slot, when in waiting if now >= when]
        if not due:
            continue
        first = due[-1][1] if force else -(customer["risk"] or 0)
        queue.append((first, due[-1][1], number, customer, [slot for slot, _ in due]))
    if not queue:
        db.commit()
        return 0
    _, _, number, customer, due = min(queue, key=lambda item: item[:3])
    for missed in due[:-1]:
        db.execute("INSERT INTO auto_send VALUES (?, ?, ?, NULL)", (customer["id"], day, missed))
    total = db.execute("SELECT COUNT(*) FROM auto_send WHERE customer_id = ? AND notification_id IS NOT NULL",
                       (customer["id"],)).fetchone()[0]
    choices = AUTO_MESSAGES[level_of(customer["risk"])]
    # neighbours start at different places in the list, and each customer moves on every time
    words = {"name": customer["name"].split()[0], "shoe": last_shoe(db, customer["id"])}
    title, message = (text.format(**words) for text in choices[(number + total) % len(choices)])
    note_id = new_id(db, "n")
    db.execute("INSERT INTO notification (id, customer_id, title, message, sent_at) VALUES (?, ?, ?, ?, ?)",
               (note_id, customer["id"], title, message, utc_text(now)))
    db.execute("INSERT INTO auto_send VALUES (?, ?, ?, ?)", (customer["id"], day, due[-1], note_id))
    commit(db)
    return 1


def auto_summary(db):
    today = datetime.now().date().isoformat()
    counts, new = {}, 0
    for customer in rows(db, "SELECT risk FROM customer"):
        if customer["risk"] is None:
            new += 1
            continue
        n = per_day(customer["risk"])
        counts[n] = counts.get(n, 0) + 1
    return {
        "enabled": bool(meta(db, "autopilot")),
        "today": db.execute("SELECT COUNT(*) FROM auto_send WHERE day = ? AND notification_id IS NOT NULL",
                            (today,)).fetchone()[0],
        "plan": [{"minRisk": lowest, "perDay": n, "windows": AUTO_WINDOWS[n], "customers": counts.get(n, 0)}
                 for lowest, n in AUTO_PLAN],
        "new": {"perDay": 1, "windows": AUTO_WINDOWS[1], "customers": new},
    }


def admin_autopilot(db, body):
    if not isinstance(body.get("enabled"), bool):
        raise ApiError("'enabled' must be true or false.")
    db.execute("UPDATE meta SET value = ? WHERE key = 'autopilot'", (int(body["enabled"]),))
    commit(db)
    return auto_summary(db)


def admin_autopilot_run(db, _body):
    sent = auto_run(db, force=True)
    # the admin names who received it, since it goes to the next customer in line
    latest = "WHERE n.id = (SELECT notification_id FROM auto_send WHERE notification_id IS NOT NULL " \
             "ORDER BY rowid DESC LIMIT 1)"
    return {"sent": sent, "notification": notifications(db, latest)[0] if sent else None}


def housekeeping(db):
    """A public site collects data without limit, so old demo records are dropped."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat(timespec="seconds").replace("+00:00", "Z")
    db.execute("DELETE FROM notification WHERE sent_at < ?", (cutoff,))
    db.execute("DELETE FROM auto_send WHERE day < ?", ((datetime.now() - timedelta(days=14)).date().isoformat(),))
    db.execute("DELETE FROM event WHERE seq <= (SELECT MAX(seq) FROM event) - 1000")
    db.execute("DELETE FROM sim_order WHERE day < ?", ((datetime.now() - timedelta(days=40)).date().isoformat(),))
    old = "SELECT id FROM demo_order ORDER BY at DESC, id DESC LIMIT -1 OFFSET 5000"
    db.execute(f"DELETE FROM demo_order_item WHERE order_id IN ({old})")
    db.execute(f"DELETE FROM demo_order WHERE id IN ({old})")
    db.commit()


def scheduler():
    """Checks every 20 seconds while the server runs."""
    while True:
        try:
            call(lambda db, _: add_signups(db), None)
            call(lambda db, _: update_shop(db), None)
            call(lambda db, _: meta(db, "autopilot") and auto_run(db), None)
            call(lambda db, _: housekeeping(db), None)
        except sqlite3.Error as error:
            sys.stderr.write(f"[auto] {error}\n")
        time.sleep(20)


# ---- Admin API -------------------------------------------------------------

def shop_monthly(db):
    """Sales in each of the latest 12 months, given in pounds for the admin to convert."""
    found = db.execute("SELECT substr(at, 1, 7), SUM(total) FROM demo_order GROUP BY 1 ORDER BY 1 DESC LIMIT 12")
    return [[r[0], r[1] / INR_PER_GBP] for r in found][::-1]


def shop_pairings(db):
    """Shoes bought by the same customers, across their past purchases and new store orders.

    A simple count of pairs: at least 3 customers bought both, and more often than chance (lift above 1).
    """
    bought = {}
    for row in db.execute("SELECT customer_id, product_id FROM history_order UNION "
                          "SELECT o.customer_id, i.product_id FROM demo_order o "
                          "JOIN demo_order_item i ON i.order_id = o.id"):
        bought.setdefault(row[0], set()).add(row[1])
    buyers, together = {}, {}
    for shoes in bought.values():
        for a in shoes:
            buyers[a] = buyers.get(a, 0) + 1
            for b in shoes - {a}:
                together[a, b] = together.get((a, b), 0) + 1
    found = [{"ifBought": PRODUCT_BY_ID[a]["name"], "alsoBought": PRODUCT_BY_ID[b]["name"], "together": n,
              "buyers": buyers[a], "confidence": n / buyers[a], "lift": n / buyers[a] / (buyers[b] / len(bought))}
             for (a, b), n in together.items() if n >= 3 and a in PRODUCT_BY_ID and b in PRODUCT_BY_ID]
    return sorted((r for r in found if r["lift"] > 1),
                  key=lambda r: (-r["confidence"], -r["together"], r["ifBought"], r["alsoBought"]))


def admin_state(db, _query):
    return {
        "version": meta(db, "version"),
        "serverTime": stamp(),
        "inrPerGbp": INR_PER_GBP,
        "monthly": shop_monthly(db),
        "pairings": shop_pairings(db),
        "storeUrl": (PUBLIC["store"] or f"http://localhost:{ports['store']}") + "/",
        "customers": [{**c, "perDay": per_day(c["risk"])} for c in rows(
            db, "SELECT id, name, risk, segment, created_at AS createdAt, recency_days AS days, orders, spend "
                "FROM customer ORDER BY risk DESC, name")],
        "auto": auto_summary(db),
        "orders": orders(db),
        "events": events(db, 60),
        "notifications": notifications(db),
    }


def admin_analytics(_db, _query):
    if "analytics" not in cache:
        db = connect_warehouse()
        try:
            data = {r["name"]: json.loads(r["body"]) for r in rows(db, "SELECT * FROM result_document")}
            data["selected"] = db.execute("SELECT selected FROM model_info").fetchone()[0]
            data["risk_bands"] = dict(db.execute(
                "SELECT CASE WHEN probability >= 0.6 THEN 'High' WHEN probability >= 0.35 THEN 'Medium' "
                "ELSE 'Low' END, COUNT(*) FROM churn_score GROUP BY 1").fetchall())
            # net of cancellations, so a huge order that was cancelled does not count
            data["at_risk_valuable"] = rows(db, """
                WITH net AS (SELECT c.customer_id, SUM(f.value) AS spend
                             FROM fact_sales f JOIN dim_customer c USING (customer_key)
                             JOIN dim_date d USING (date_key)
                             WHERE d.date > date((SELECT MAX(date) FROM dim_date), '-365 days')
                             GROUP BY c.customer_id)
                SELECT s.customer_id, ROUND(s.probability * 100) AS risk, s.recency_days, s.orders,
                       ROUND(net.spend) AS spend
                FROM churn_score s JOIN net USING (customer_id)
                WHERE s.probability >= 0.6 ORDER BY net.spend DESC LIMIT 15""")
            data["rules_list"] = rows(
                db, "SELECT if_bought, also_bought, support, confidence, lift, later_confidence "
                    "FROM association_rule ORDER BY lift DESC")
            data["forecast_points"] = rows(db, "SELECT * FROM forecast_test ORDER BY horizon, method, week_start")
            data["table_counts"] = [
                {"table": t, "rows": db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]}
                for t in ("fact_sales", "dim_date", "dim_customer", "dim_product", "dim_country")]
        finally:
            db.close()
        data["queries"] = [{"name": k, "title": v[0]} for k, v in OLAP.items()]
        data["inr_per_gbp"] = INR_PER_GBP
        cache["analytics"] = data
    return cache["analytics"]


def admin_olap(_db, query):
    name = (query.get("query") or [""])[0]
    if name not in OLAP:
        raise ApiError("Unknown query.", HTTPStatus.NOT_FOUND)
    if name not in cache:
        title, sql = OLAP[name]
        db = connect_warehouse()
        try:
            cursor = db.execute(sql)
            cache[name] = {"title": title, "sql": sql.strip(), "columns": [c[0] for c in cursor.description],
                           "rows": [list(r) for r in cursor.fetchall()]}
        finally:
            db.close()
    return cache[name]


def admin_send(db, body):
    customer = find_customer(db, body.get("customerId"))
    title, message = text_field(body, "title", 80), text_field(body, "message", 400)
    note_id = new_id(db, "n")
    db.execute("INSERT INTO notification (id, customer_id, title, message, sent_at) VALUES (?, ?, ?, ?, ?)",
               (note_id, customer["id"], title, message, stamp()))
    commit(db)
    return {"notification": notifications(db, "WHERE n.id = ?", note_id)[0]}


def admin_reset(db, _body):
    version = meta(db, "version") + 1
    db.close()  # Windows cannot replace an open file
    seed(version)
    return {"ok": True}


# ---- Storefront API --------------------------------------------------------

def photo_name(product_id):
    """The photo file for a shoe, if one has been added to store/photos."""
    return next((product_id + ext for ext in PHOTO_TYPES if (PHOTO_DIR / (product_id + ext)).is_file()), None)

def store_catalog(db, _query):
    return {
        "products": [{**p, "photo": f"/photos/{photo_name(p['id'])}" if photo_name(p["id"]) else None}
                     for p in PRODUCTS],
        # The shopper picker needs names only.
        "shoppers": rows(db, "SELECT id, name FROM customer ORDER BY id"),
    }


def store_me(db, query):
    customer = find_customer(db, (query.get("customer") or [""])[0])
    return {
        "customer": {"id": customer["id"], "name": customer["name"]},
        "orders": orders(db, "WHERE o.customer_id = ?", customer["id"]),
    }


def store_event(db, body):
    customer = find_customer(db, body.get("customerId"))
    kind = body.get("type")
    if kind not in CLIENT_EVENTS:
        raise ApiError("Unsupported event type.")
    detail = {}
    if kind != "sign_in":
        product = product_for(body.get("productId"))
        detail = {"productId": product["id"], "productName": product["name"]}
    add_event(db, customer, kind, **detail)
    commit(db)
    return {"ok": True}


def store_checkout(db, body):
    customer = find_customer(db, body.get("customerId"))
    items = body.get("items")
    if not isinstance(items, list) or not items or len(items) > len(PRODUCTS):
        raise ApiError("The cart is empty or invalid.")
    lines = []
    for item in items:
        if not isinstance(item, dict):
            raise ApiError("Invalid cart item.")
        product = product_for(item.get("productId"))
        qty = item.get("qty")
        if type(qty) is not int or not 1 <= qty <= 10:
            raise ApiError("Quantity must be between 1 and 10.")
        # Prices always come from the server catalog, never from the browser.
        size = item.get("size", 8)
        if type(size) is not int or size not in SIZES:
            raise ApiError("Choose a size from UK 6 to 12.")
        lines.append({"productId": product["id"], "name": f"{product['name']} · UK {size}",
                      "price": product["price"], "qty": qty})
    order_id = place_order(db, customer, lines, stamp())
    commit(db)
    return {"order": orders(db, "WHERE o.id = ?", order_id)[0]}


def store_inbox_sync(db, body):
    """The storefront calls this to fetch its inbox. Fetching is what marks delivery."""
    customer = find_customer(db, body.get("customerId"))
    changed = db.execute("UPDATE notification SET delivered_at = ? WHERE customer_id = ? AND delivered_at IS NULL",
                         (stamp(), customer["id"])).rowcount
    if changed:
        commit(db)
    return {"notifications": notifications(db, "WHERE n.customer_id = ?", customer["id"])}


def store_inbox_read(db, body):
    customer = find_customer(db, body.get("customerId"))
    ids = body.get("ids")
    if not isinstance(ids, list):
        raise ApiError("'ids' must be a list.")
    # Only messages the storefront has already received can be marked read.
    unread = rows(db, "SELECT id, title FROM notification WHERE customer_id = ? AND delivered_at IS NOT NULL "
                      "AND read_at IS NULL", customer["id"])
    changed = [n for n in unread if n["id"] in ids]
    for note in changed:
        db.execute("UPDATE notification SET read_at = ? WHERE id = ?", (stamp(), note["id"]))
    if len(changed) == 1:
        add_event(db, customer, "notification_read", notificationTitle=changed[0]["title"])
    elif changed:
        add_event(db, customer, "notification_read", count=len(changed))
    if changed:
        commit(db)
    return {"notifications": notifications(db, "WHERE n.customer_id = ?", customer["id"])}


ROUTES = {
    "admin": {
        ("GET", "/api/state"): admin_state,
        ("GET", "/api/analytics"): admin_analytics,
        ("GET", "/api/olap"): admin_olap,
        ("POST", "/api/notifications"): admin_send,
        ("POST", "/api/reset"): admin_reset,
        ("POST", "/api/autopilot"): admin_autopilot,
        ("POST", "/api/autopilot/run"): admin_autopilot_run,
    },
    "store": {
        ("GET", "/api/catalog"): store_catalog,
        ("GET", "/api/me"): store_me,
        ("POST", "/api/events"): store_event,
        ("POST", "/api/checkout"): store_checkout,
        ("POST", "/api/inbox/sync"): store_inbox_sync,
        ("POST", "/api/inbox/read"): store_inbox_read,
    },
}


def call(route, argument):
    """Run one API call with its own connection; an error rolls everything back."""
    with lock:
        db = connect_app()
        try:
            return route(db, argument)
        finally:
            db.close()


def make_handler(site):
    class Handler(BaseHTTPRequestHandler):
        server_version = "SolewiseDemo"
        sys_version = ""

        def log_message(self, fmt, *args):
            # Polling would flood the console, so only problems are logged.
            if len(args) > 1 and str(args[1]).startswith(("4", "5")):
                sys.stderr.write(f"[{site}] {fmt % args}\n")

        def reply(self, status, body, content_type, cache="no-store"):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.end_headers()
            self.wfile.write(body)

        def reply_json(self, status, payload):
            self.reply(status, json.dumps(payload).encode("utf-8"),
                       "application/json; charset=utf-8")

        def local_only(self):
            """Reject other host names and other origins (protects the local API)."""
            allowed = {f"localhost:{ports[site]}", f"127.0.0.1:{ports[site]}"}
            if PUBLIC[site]:
                allowed.add(urlsplit(PUBLIC[site]).netloc)
            origin = self.headers.get("Origin")
            if self.headers.get("Host") not in allowed:
                return False
            return origin is None or urlsplit(origin).netloc in allowed

        def read_body(self):
            if self.headers.get_content_type() != "application/json":
                raise ApiError("Send JSON.", HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                raise ApiError("Content-Length is required.", HTTPStatus.LENGTH_REQUIRED)
            if not 0 <= length <= MAX_BODY:
                raise ApiError("Request is too large.", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                raise ApiError("Invalid JSON.")
            if not isinstance(body, dict):
                raise ApiError("Send a JSON object.")
            return body

        def handle_request(self, method):
            if not self.local_only():
                self.reply_json(HTTPStatus.FORBIDDEN, {"error": "Local requests only."})
                return
            url = urlsplit(self.path)
            route = ROUTES[site].get((method, url.path))
            try:
                if route:
                    argument = parse_qs(url.query) if method == "GET" else self.read_body()
                    self.reply_json(HTTPStatus.OK, call(route, argument))
                    return
                if method == "GET" and site == "store" and url.path.startswith("/photos/"):
                    stem, ext = os.path.splitext(url.path[len("/photos/"):])
                    # only <known product id>.<image type>, so no other file can be named
                    if stem in PRODUCT_BY_ID and ext in PHOTO_TYPES and (PHOTO_DIR / (stem + ext)).is_file():
                        self.reply(HTTPStatus.OK, (PHOTO_DIR / (stem + ext)).read_bytes(), PHOTO_TYPES[ext],
                                   "max-age=300")
                        return
                if method == "GET" and url.path in STATIC[site]:
                    name, content_type = STATIC[site][url.path]
                    self.reply(HTTPStatus.OK, (BASE / name).read_bytes(), content_type)
                    return
                self.reply_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
            except ApiError as error:
                self.reply_json(error.status, {"error": str(error)})
            except (OSError, sqlite3.Error) as error:
                sys.stderr.write(f"[{site}] {error}\n")
                self.reply_json(HTTPStatus.INTERNAL_SERVER_ERROR,
                                {"error": "The local server could not complete that."})

        def do_GET(self):
            self.handle_request("GET")

        def do_POST(self):
            self.handle_request("POST")

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, address reuse would let a second copy silently share the port.
    allow_reuse_address = os.name != "nt"


def main():
    parser = argparse.ArgumentParser(description="Run the Solewise local demo.")
    parser.add_argument("--admin-port", type=int, default=8765)
    parser.add_argument("--store-port", type=int, default=8766)
    args = parser.parse_args()
    ports.update(admin=args.admin_port, store=args.store_port)
    if sys.stderr is None:  # started without a console, as at Windows sign-in
        log = BASE / "data" / "server.log"
        if log.exists() and log.stat().st_size > 1_000_000:
            log.unlink()
        sys.stdout = sys.stderr = log.open("a", encoding="utf-8", buffering=1)
        print(f"--- started {datetime.now():%Y-%m-%d %H:%M}")

    load_model()
    servers = []
    for site in ("admin", "store"):
        try:
            servers.append(Server((HOST, ports[site]), make_handler(site)))
        except OSError as error:
            sys.exit(f"Port {ports[site]} is not available ({error}). "
                     "Stop whatever is using it, or pass --admin-port / --store-port.")
    if not APP_DB.exists():
        seed()
    call(lambda db, _: ensure_auto_tables(db), None)
    threading.Thread(target=scheduler, daemon=True).start()

    threading.Thread(target=servers[1].serve_forever, daemon=True).start()
    print("Solewise demo is running (this computer only).")
    print(f"  Admin site:          http://localhost:{ports['admin']}/")
    print(f"  Customer storefront: http://localhost:{ports['store']}/")
    print("Press Ctrl+C to stop.", flush=True)
    try:
        servers[0].serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        for server in servers:
            server.server_close()


if __name__ == "__main__":
    main()
