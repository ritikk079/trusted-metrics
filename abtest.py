"""A/B test readout. The shop data holds no real experiment, so users are split into A and B
by a hash of their id (an A/A test: no true difference). --lift adds a SIMULATED effect.

    python abtest.py
    python abtest.py --lift 0.3
"""
import argparse
import hashlib
import math
import random
from statistics import NormalDist

from trusted.engine import Engine

N = NormalDist()


def sample_size(base, relative_lift, alpha=0.05, power=0.8):
    """Users needed per group to detect the lift with a two-sided test."""
    p1, p2 = base, base * (1 + relative_lift)
    mean = (p1 + p2) / 2
    top = (N.inv_cdf(1 - alpha / 2) * math.sqrt(2 * mean * (1 - mean))
           + N.inv_cdf(power) * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2)))
    return math.ceil((top / (p2 - p1)) ** 2)


def srm_p(n_a, n_b):
    """Sample ratio mismatch: chi-square test against a 50/50 split (1 degree of freedom)."""
    chi = (n_a - n_b) ** 2 / (n_a + n_b)
    return math.erfc(math.sqrt(chi / 2))


def compare(x_a, n_a, x_b, n_b, alpha=0.05):
    p_a, p_b = x_a / n_a, x_b / n_b
    pooled = (x_a + x_b) / (n_a + n_b)
    se0 = math.sqrt(pooled * (1 - pooled) * (1 / n_a + 1 / n_b))
    se = math.sqrt(p_a * (1 - p_a) / n_a + p_b * (1 - p_b) / n_b)
    z = N.inv_cdf(1 - alpha / 2)
    diff = p_b - p_a
    return {"a": p_a, "b": p_b, "diff": diff, "ci": (diff - z * se, diff + z * se),
            "p": 2 * (1 - N.cdf(abs(diff) / se0)) if se0 else 1.0}


def verdict(result, srm, needed, smallest_group):
    if srm < 0.001:
        return "Do not read the result: the groups are not split as planned."
    low, high = result["ci"]
    if low <= 0 <= high:
        text = "No clear difference between A and B."
    else:
        text = f"B is {'higher' if low > 0 else 'lower'} than A."
    if smallest_group < needed:
        text += " The test is smaller than planned, so a real effect could easily be missed."
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lift", type=float, default=0.0, help="simulated relative lift in B")
    parser.add_argument("--plan", type=float, default=0.15, help="smallest lift worth detecting")
    args = parser.parse_args()
    engine = Engine()
    # Users are what gets randomised, so the unit here is the user, not the session.
    users = engine.con.execute(
        "SELECT user_id, MAX(purchased) FROM session_facts GROUP BY user_id").fetchall()
    base = sum(p for _, p in users) / len(users)
    rnd = random.Random(1)
    n, x = [0, 0], [0, 0]
    for user, bought in users:
        group = hashlib.sha256(f"exp1:{user}".encode()).digest()[0] % 2
        if group and not bought and args.lift > 0:
            bought = int(rnd.random() < args.lift * base / (1 - base))
        n[group] += 1
        x[group] += bought
    needed = sample_size(base, args.plan)
    srm = srm_p(*n)
    r = compare(x[0], n[0], x[1], n[1])
    print(f"Data: {engine.folder.name}.  " +
          (f"SIMULATED lift of {args.lift:.0%} added to B." if args.lift else "A/A test."))
    print(f"Baseline user conversion {base:.2%}. Needed per group for a {args.plan:.0%} lift: {needed:,}")
    print(f"Users: A {n[0]:,}  B {n[1]:,}   sample ratio mismatch p = {srm:.3f}")
    print(f"Conversion: A {r['a']:.2%}  B {r['b']:.2%}")
    print(f"Difference {r['diff']*100:+.2f} points, 95% CI {r['ci'][0]*100:+.2f} to "
          f"{r['ci'][1]*100:+.2f}, p = {r['p']:.3f}")
    print("Summary:", verdict(r, srm, needed, min(n)))


if __name__ == "__main__":
    main()
