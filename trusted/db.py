"""Load sessions.csv and orders.csv into SQLite, run data checks, build the clean view."""
import csv
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCHEMA = """
CREATE TABLE sessions (session_id TEXT, user_id TEXT, date TEXT, device TEXT, country TEXT,
    channel TEXT, viewed_product INTEGER, added_to_cart INTEGER, began_checkout INTEGER,
    purchased INTEGER);
CREATE TABLE orders (order_id TEXT, session_id TEXT, revenue_usd REAL, items INTEGER);
"""

# One row per session id and per order id. Invalid orders are left out.
VIEWS = """
CREATE VIEW clean_sessions AS
    SELECT * FROM sessions
    WHERE rowid IN (SELECT MIN(rowid) FROM sessions GROUP BY session_id);
CREATE VIEW clean_orders AS
    SELECT * FROM orders
    WHERE rowid IN (SELECT MIN(rowid) FROM orders
                    WHERE order_id NOT IN ('', '(not set)') AND revenue_usd >= 0
                    GROUP BY order_id)
      AND session_id IN (SELECT session_id FROM sessions);
CREATE TABLE session_facts AS
    SELECT s.*, COALESCE(o.n, 0) AS order_count, COALESCE(o.rev, 0) AS revenue_usd
    FROM clean_sessions s
    LEFT JOIN (SELECT session_id, COUNT(*) AS n, SUM(revenue_usd) AS rev
               FROM clean_orders GROUP BY session_id) o USING (session_id);
CREATE INDEX idx_facts_date ON session_facts(date);
"""

CHECKS = {
    "duplicate_sessions": "SELECT COUNT(*) - COUNT(DISTINCT session_id) FROM sessions",
    "orders_without_id": "SELECT COUNT(*) FROM orders WHERE order_id IN ('', '(not set)')",
    "duplicate_orders": """SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM orders
                           WHERE order_id NOT IN ('', '(not set)')""",
    "orders_bad_revenue": "SELECT COUNT(*) FROM orders WHERE revenue_usd IS NULL OR revenue_usd < 0",
    "orders_without_session": """SELECT COUNT(*) FROM orders
                                 WHERE session_id NOT IN (SELECT session_id FROM sessions)""",
    "purchase_without_valid_order": """SELECT COUNT(*) FROM session_facts
                                       WHERE purchased = 1 AND order_count = 0""",
}

# If more than this share of rows fails a check, the metrics that use them are blocked.
LIMIT = 0.05
ORDER_METRICS = {"orders", "revenue", "average_order_value", "revenue_per_session"}


def data_dir():
    """Real export if present, otherwise the synthetic sample."""
    real = ROOT / "data" / "real"
    if (real / "sessions.csv").exists() and (real / "orders.csv").exists():
        return real
    return ROOT / "data" / "sample"


def _rows(path, columns):
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        missing = set(columns) - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path.name} is missing columns: {sorted(missing)}")
        for row in reader:
            yield [None if row[c] == "" and c == "revenue_usd" else row[c] for c in columns]


def connect(folder=None):
    folder = Path(folder) if folder else data_dir()
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA)
    for table in ("sessions", "orders"):
        columns = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
        marks = ",".join("?" * len(columns))
        con.executemany(f"INSERT INTO {table} VALUES ({marks})",
                        _rows(folder / f"{table}.csv", columns))
    con.executescript(VIEWS)
    con.commit()
    return con


def run_checks(con):
    return {name: con.execute(sql).fetchone()[0] for name, sql in CHECKS.items()}


def blocked_metrics(con, all_metrics):
    found = run_checks(con)
    sessions = con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    orders = con.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    if sessions == 0 or found["duplicate_sessions"] > LIMIT * sessions:
        return set(all_metrics)
    bad_orders = sum(found[k] for k in ("orders_without_id", "duplicate_orders",
                                        "orders_bad_revenue", "orders_without_session"))
    if orders == 0 or bad_orders > LIMIT * orders:
        return set(ORDER_METRICS)
    return set()
