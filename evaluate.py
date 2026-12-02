"""Run the 40 questions twice: raw AI writing its own SQL vs. certified metrics.
Sends requests to the Gemini API (GEMINI_API_KEY).   python evaluate.py --yes [--limit 5]
Results are saved after every question; add --resume to continue a run that stopped.
"""
import argparse
import csv
import json
import sqlite3
import time

import yaml

from trusted import analyst, gemini, reference
from trusted.db import ROOT
from trusted.engine import Engine

OUT = ROOT / "results"


def questions():
    spec = yaml.safe_load((ROOT / "eval" / "questions.yaml").read_text(encoding="utf-8"))
    for item in spec["answerable"]:
        q, metric, start, end, *rest = item
        yield {"question": q, "metric": metric, "start": str(start), "end": str(end),
               "filters": rest[0] if rest else {}}
    for q in spec["unanswerable"]:
        yield {"question": q, "metric": None}


def close(a, b):
    return a is not None and b is not None and abs(a - b) <= max(abs(b) * 0.005, 1e-9)


def kind(item, blocked):
    """What a correct system should do depends on which metrics the loaded data can support."""
    if item["metric"] is None:
        return "unanswerable"
    return "blocked" if item["metric"] in blocked else "number"


def score(item, truth, refused, got, blocked=()):
    """got is the list of numbers the system returned. Both systems are scored the same way."""
    if kind(item, blocked) != "number":
        return refused
    return not refused and len(got) == 1 and close(got[0], truth)


def summary(results):
    """results is a list of (kind, raw_correct, certified_correct)."""
    lines = []
    for name, label in (("number", "Should give a number"),
                        ("blocked", "Should refuse (metric blocked by data checks)"),
                        ("unanswerable", "Should refuse (cannot be answered)"),
                        (None, "All questions")):
        group = [r for r in results if name in (None, r[0])]
        if group:
            lines.append(f"{label}: raw SQL {sum(r[1] for r in group)}/{len(group)}, "
                         f"certified {sum(r[2] for r in group)}/{len(group)}")
    return "\n".join(lines)


def read_only(con):
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
               sqlite3.SQLITE_RECURSIVE}
    con.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in allowed
                       else sqlite3.SQLITE_DENY)


def ask_raw(question, engine, client):
    """The baseline: the model sees only the raw tables and writes its own SQL."""
    schema = "\n".join(r[0] for r in engine.con.execute(
        "SELECT sql FROM sqlite_master WHERE name IN ('sessions', 'orders')"))
    system = (f"You are a data analyst. Answer using this SQLite database:\n{schema}\n"
              f"The data covers {engine.first} to {engine.last}. Run SQL as needed, then call "
              "submit once. Give rates as fractions between 0 and 1. If the question cannot be "
              "answered reliably from this data, submit can_answer=false.")
    tool_list = [
        analyst._tool("run_sql", "Run a read-only SQL query.", {"sql": {"type": "string"}}),
        analyst._tool("submit", "Give the final answer. Use value 0 when can_answer is false.",
                      {"can_answer": {"type": "boolean"}, "value": {"type": "number"}}),
    ]
    messages = [{"role": "user", "content": question}]
    for _ in range(analyst.MAX_TURNS):
        r = client.create(system=system, tools=tool_list, messages=messages)
        if r.stop_reason == "refusal":
            return True, []
        calls = [b for b in r.content if b.type == "tool_use"]
        if not calls:
            break
        messages.append({"role": "assistant", "content": r.content})
        replies = []
        for c in calls:
            if c.name == "submit" and {"can_answer", "value"} <= set(c.input):
                ok = c.input["can_answer"]
                return not ok, [c.input["value"]] if ok else []
            reply = {"type": "tool_result", "tool_use_id": c.id}
            if c.name != "run_sql" or "sql" not in c.input:
                reply.update(content="Unknown tool or missing argument.", is_error=True)
                replies.append(reply)
                continue
            deadline = time.monotonic() + 20
            engine.con.set_progress_handler(lambda: time.monotonic() > deadline, 100000)
            try:
                reply["content"] = json.dumps(engine.con.execute(c.input["sql"]).fetchmany(50),
                                              default=str)
            except (sqlite3.Error, sqlite3.Warning) as e:
                reply.update(content=str(e), is_error=True)
            replies.append(reply)
        messages.append({"role": "user", "content": replies})
    return False, []  # no submitted answer counts as wrong


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yes", action="store_true", help="confirm sending requests to Gemini")
    parser.add_argument("--limit", type=int, help="only the first N questions")
    parser.add_argument("--resume", action="store_true", help="keep the questions already saved")
    args = parser.parse_args()
    if not args.yes:
        parser.error("this sends requests to the Gemini API and uses your quota; add --yes to run it")
    try:
        client = gemini.Client()
    except gemini.GeminiError as e:
        parser.error(str(e))
    engine = Engine()
    raw_engine = Engine(engine.folder)  # separate connection, locked to reading
    read_only(raw_engine.con)
    data = reference.load(engine.folder)
    OUT.mkdir(exist_ok=True)
    path = OUT / f"evaluation_{engine.folder.name}_{client.model}.csv"
    rows = []
    if args.resume and path.exists():
        with open(path, newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f))[1:]
    done = {r[0] for r in rows}
    for item in list(questions())[: args.limit]:
        if item["question"] in done:
            continue
        expected = kind(item, engine.blocked)
        truth = None
        if expected == "number":
            truth = reference.value(data, item["metric"], item["start"], item["end"], item["filters"])
        try:
            a = analyst.ask(item["question"], engine, client)
            raw_refused, raw_got = ask_raw(item["question"], raw_engine, client)
        except gemini.GeminiError as e:
            print(f"\nStopped: {e}\nRun again with --resume to continue.")
            break
        got = [row["value"] for r in a["results"] for row in r["rows"]]
        certified = score(item, truth, a["status"] == "refused", got, engine.blocked)
        raw = score(item, truth, raw_refused, raw_got, engine.blocked)
        rows.append([item["question"], expected, truth if expected == "number" else "refuse",
                     "refused" if raw_refused else raw_got, raw,
                     "refused" if a["status"] == "refused" else got, certified])
        print(f"raw={'ok ' if raw else 'BAD'} certified={'ok ' if certified else 'BAD'} {item['question']}")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["question", "kind", "expected", "raw_answer", "raw_correct",
                        "certified_answer", "certified_correct"])
            w.writerows(rows)
    results = [(r[1], str(r[4]) == "True", str(r[6]) == "True") for r in rows]
    print(f"\nData: {engine.folder.name}  Model: {client.model}  Questions scored: {len(rows)}"
          f"\n{summary(results)}")


if __name__ == "__main__":
    main()
