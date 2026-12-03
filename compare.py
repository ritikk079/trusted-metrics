"""Compare every saved evaluation run, one row per model. Sends nothing.   python compare.py"""
import csv

import evaluate
from trusted.db import ROOT


def row(model, results, total):
    """results is a list of CSV rows as dictionaries. A run with fewer than total is marked."""
    if len(results) < total:
        model += " (incomplete, do not compare)"
    cells = [model, f"{len(results)}/{total}"]
    for column in ("raw_correct", "certified_correct"):
        for kinds in (("number",), ("blocked", "unanswerable"), ("number", "blocked", "unanswerable")):
            group = [r for r in results if r["kind"] in kinds]
            cells.append(f"{sum(r[column] == 'True' for r in group)}/{len(group)}")
    return "| " + " | ".join(cells) + " |"


def table():
    """The Markdown table of every saved run on the real data."""
    lines = ["| Model | Questions | SQL: numbers | SQL: refusals | SQL: all "
             "| Certified: numbers | Certified: refusals | Certified: all |", "|---" * 8 + "|"]
    total = len(list(evaluate.questions()))
    for path in sorted((ROOT / "results").glob("evaluation_real_*.csv")):
        with open(path, newline="", encoding="utf-8") as f:
            lines.append(row(path.stem.removeprefix("evaluation_real_"), list(csv.DictReader(f)), total))
    return chr(10).join(lines)


def main():
    print(table())


if __name__ == "__main__":
    main()
