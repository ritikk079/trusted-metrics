"""Create a SYNTHETIC sample (fixed seed) shaped like the real export, with a few planted errors."""
import csv
import random
from datetime import date, timedelta

from trusted.db import ROOT

OUT = ROOT / "data" / "sample"


def main():
    rnd = random.Random(7)
    sessions, orders = [], []
    first = date(2020, 11, 1)
    for i in range(30000):
        day = first + timedelta(days=rnd.randrange(92))
        device = rnd.choices(["desktop", "mobile", "tablet"], [58, 39, 3])[0]
        country = rnd.choices(["United States", "India", "Canada", "Germany"], [60, 20, 12, 8])[0]
        channel = rnd.choices(["organic", "(none)", "referral", "cpc"], [40, 30, 22, 8])[0]
        viewed = int(rnd.random() < 0.40)
        added = int(viewed and rnd.random() < 0.22)
        checkout = int(added and rnd.random() < 0.45)
        bought = int(checkout and rnd.random() < (0.40 if device == "desktop" else 0.32))
        sid = f"s{i:06d}"
        sessions.append([sid, f"u{rnd.randrange(22000):05d}", day.isoformat(), device, country,
                         channel, viewed, added, checkout, bought])
        if bought:
            items = rnd.randint(1, 5)
            orders.append([f"o{len(orders):05d}", sid, round(items * rnd.uniform(8, 45), 2), items])

    # Planted errors, so the data checks have something to find.
    sessions += [list(r) for r in rnd.sample(sessions, 40)]
    orders += [list(r) for r in rnd.sample(orders, 6)]
    buyers = [r[0] for r in sessions if r[9]]
    orders += [["(not set)", rnd.choice(buyers), 20.0, 1] for _ in range(5)]
    orders += [[f"bad{i}", rnd.choice(buyers), -10.0, 1] for i in range(3)]

    OUT.mkdir(parents=True, exist_ok=True)
    for name, header, rows in (
            ("sessions", "session_id user_id date device country channel viewed_product "
                         "added_to_cart began_checkout purchased", sessions),
            ("orders", "order_id session_id revenue_usd items", orders)):
        with open(OUT / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header.split())
            w.writerows(rows)
    print(f"SYNTHETIC sample: {len(sessions)} session rows, {len(orders)} order rows -> {OUT}")


if __name__ == "__main__":
    main()
