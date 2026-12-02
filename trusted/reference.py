"""Second implementation of every metric in plain Python, used as the answer key and in tests.
It shares no SQL with the engine, so a mistake in metrics.yaml shows up as a disagreement."""
import csv
from pathlib import Path


def load(folder):
    def read(name):
        with open(Path(folder) / name, newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    sessions = {}
    for r in read("sessions.csv"):
        sessions.setdefault(r["session_id"], r)
    orders = {}
    for o in read("orders.csv"):
        if o["order_id"] in ("", "(not set)") or o["revenue_usd"] == "" or float(o["revenue_usd"]) < 0:
            continue
        if o["session_id"] in sessions:
            orders.setdefault(o["order_id"], o)
    return sessions, list(orders.values())


def value(data, metric, start, end, filters=None):
    sessions, orders = data
    chosen = {k: s for k, s in sessions.items()
              if start <= s["date"] <= end and all(s[f] == v for f, v in (filters or {}).items())}
    rows = list(chosen.values())
    mine = [float(o["revenue_usd"]) for o in orders if o["session_id"] in chosen]
    share = lambda col, base: sum(int(r[col]) for r in base) / len(base) if base else None
    if metric == "sessions":
        return len(rows)
    if metric == "users":
        return len({r["user_id"] for r in rows})
    simple = {"product_view_rate": "viewed_product", "add_to_cart_rate": "added_to_cart",
              "checkout_rate": "began_checkout", "conversion_rate": "purchased"}
    if metric in simple:
        return share(simple[metric], rows)
    if metric in ("cart_abandonment_rate", "checkout_abandonment_rate"):
        col = "added_to_cart" if metric.startswith("cart") else "began_checkout"
        bought = share("purchased", [r for r in rows if r[col] == "1"])
        return None if bought is None else 1 - bought
    if metric == "orders":
        return len(mine)
    if metric == "revenue":
        return sum(mine)
    if metric == "average_order_value":
        return sum(mine) / len(mine) if mine else None
    if metric == "revenue_per_session":
        return sum(mine) / len(rows) if rows else None
    raise KeyError(metric)
