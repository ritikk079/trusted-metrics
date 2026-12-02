"""Build dashboard.html, one self-contained page, from the clean data.

    python build_dashboard.py
"""
import json

from trusted import db
from trusted.engine import Engine

# furthest: 0 browsed only, 1 viewed a product, 2 cart, 3 checkout, 4 bought
SQL = """SELECT date, device, country, COUNT(*),
    SUM(viewed_product), SUM(added_to_cart), SUM(began_checkout), SUM(purchased),
    SUM(added_to_cart * (1 - purchased)), SUM(began_checkout * (1 - purchased)),
    SUM(f = 0), SUM(f = 1), SUM(f = 2), SUM(f = 3), SUM(f = 4)
FROM (SELECT *, CASE WHEN purchased THEN 4 WHEN began_checkout THEN 3
      WHEN added_to_cart THEN 2 WHEN viewed_product THEN 1 ELSE 0 END AS f FROM session_facts)
GROUP BY date, device, country"""


def payload(engine, top=8):
    rows = engine.con.execute(SQL).fetchall()
    totals = {}
    for r in rows:
        totals[r[2]] = totals.get(r[2], 0) + r[3]
    named = [c for c, _ in sorted(totals.items(), key=lambda t: -t[1]) if c != "(not set)"][:top]
    cells = {}
    for date, device, country, *counts in rows:
        key = (date, device, country if country in named else "Other")
        cells[key] = [a + b for a, b in zip(cells.get(key, [0] * len(counts)), counts)]
    checks = db.run_checks(engine.con)
    return {
        "synthetic": engine.folder.name == "sample",
        "first": engine.first,
        "last": engine.last,
        "countries": named,
        "rows": [[*k, *v] for k, v in sorted(cells.items())],
        "metrics": [{"name": n, "text": m["description"], "unit": m["unit"],
                     "blocked": n in engine.blocked} for n, m in engine.metrics.items()],
        "checks": checks,
        "orderRows": engine.con.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
    }


def main():
    engine = Engine()
    template = (db.ROOT / "dashboard_template.html").read_text(encoding="utf-8")
    data = json.dumps(payload(engine), separators=(",", ":")).replace("</", "<\\/")
    out = db.ROOT / "dashboard.html"
    out.write_text(template.replace("/*DATA*/null", data), encoding="utf-8")
    print(f"{out} ({out.stat().st_size / 1024:.0f} KB, data: {engine.folder.name})")


if __name__ == "__main__":
    main()
