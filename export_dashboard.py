"""Write one row per day, device, country and channel for Looker Studio.
Only additive counts are exported; define rates in Looker as SUM(x) / SUM(sessions)."""
import csv

from trusted.db import ROOT
from trusted.engine import Engine

SQL = """SELECT date, device, country, channel, COUNT(*) AS sessions,
    SUM(viewed_product) AS viewed_sessions, SUM(added_to_cart) AS cart_sessions,
    SUM(began_checkout) AS checkout_sessions, SUM(purchased) AS purchase_sessions,
    SUM(added_to_cart * (1 - purchased)) AS abandoned_carts,
    SUM(order_count) AS orders, ROUND(SUM(revenue_usd), 2) AS revenue_usd
FROM session_facts GROUP BY date, device, country, channel ORDER BY 1, 2, 3, 4"""


def main():
    engine = Engine()
    cursor = engine.con.execute(SQL)
    out = ROOT / "results" / f"daily_funnel_{engine.folder.name}.csv"
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([c[0] for c in cursor.description])
        rows = cursor.fetchall()
        w.writerows(rows)
    print(f"{len(rows)} rows -> {out}")


if __name__ == "__main__":
    main()
