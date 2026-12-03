"""Add one model to the 40-question evaluation, continuing from the saved questions.
Uses a saved GEMINI_API_KEY, or asks for one without showing or saving it.
    python run_model.py [model]
    python run_model.py --auto    (for the daily Windows task: no prompt, logs to logs/auto_run.log, publishes the results,
                                   and once finished reminds you to delete the key)
"""
import csv
import ctypes
import getpass
import os
import subprocess
import sys
from datetime import datetime

import evaluate
from publish import publish
from trusted.db import ROOT

TASK = "TrustedMetricsDaily"
LOG = ROOT / "logs" / "auto_run.log"
QUEUED = ["gemini-3.8-flash"]  # wanted, but with no saved question yet


def one_copy(text):
    """A hidden prompt invites pasting again. The same text n times in a row counts once."""
    text = text.strip()
    for n in range(20, 1, -1):
        if text and len(text) % n == 0 and text == text[: len(text) // n] * n:
            return text[: len(text) // n]
    return text


def user_variable():
    """GEMINI_API_KEY as saved in the user's Windows environment variables, or ""."""
    if sys.platform != "win32":
        return ""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as env:
            return one_copy(winreg.QueryValueEx(env, "GEMINI_API_KEY")[0])
    except OSError:
        return ""


def saved_questions(model):
    data = "real" if (ROOT / "data" / "real" / "sessions.csv").exists() else "sample"
    path = ROOT / "results" / f"evaluation_{data}_{model}.csv"
    if not path.exists():
        return 0
    with open(path, newline="", encoding="utf-8") as f:
        return len(list(csv.DictReader(f)))


def evaluate_with(model, key, **options):
    env = dict(os.environ, GEMINI_MODEL=model, GEMINI_API_KEY=key, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, str(ROOT / "evaluate.py"), "--yes", "--resume"],
                          cwd=ROOT, env=env, **options)


def notify(text):
    """A Windows message box that stays until it is closed."""
    ctypes.windll.user32.MessageBoxW(None, text, "Trusted Metrics", 0x40 | 0x40000)


def remove_task():
    subprocess.run(["schtasks", "/Delete", "/TN", TASK, "/F"], capture_output=True)


def started_models(first):
    """The main model, then every other model with saved results. Renamed older runs are left alone."""
    saved = {p.stem.split("_", 2)[2] for p in (ROOT / "results").glob("evaluation_real_*.csv")}
    found = sorted(saved | set(QUEUED))
    return [first] + [m for m in found if m != first and "_" not in m]


def run_logged(model, key):
    """Resume one model, append what it prints to the log and return that text."""
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as log:
        log.write(f"\n--- {datetime.now():%Y-%m-%d %H:%M} {model} ---\n")
        log.flush()
        start = log.tell()
        evaluate_with(model, key, stdout=log, stderr=subprocess.STDOUT)
    with open(LOG, encoding="utf-8", errors="replace") as log:
        log.seek(start)
        return log.read()


def publish_results(key):
    problem = publish(secret=key)
    if problem:
        notify(problem)
    return not problem


def auto(first):
    total = len(list(evaluate.questions()))
    key = user_variable()
    pending = [m for m in started_models(first) if saved_questions(m) < total]
    if pending:
        if not key:
            notify("The daily benchmark did not run: no GEMINI_API_KEY is saved.")
            return
        unexpected = []
        for model in pending:
            output = run_logged(model, key)
            # the daily limit, a busy model and a timeout are expected ways to stop; tomorrow tries again
            if saved_questions(model) < total and not any(c in output for c in ("HTTP 429", "HTTP 503", "timed out")):
                unexpected.append(model)
        published = publish_results(key)
        if unexpected:
            notify(f"The daily benchmark stopped unexpectedly for {', '.join(unexpected)}. See {LOG}")
        if any(saved_questions(m) < total for m in pending):
            return
    else:
        published = publish_results(key)
    if user_variable():
        notify(f"All {total} questions are done.\n\nNOW DELETE YOUR GEMINI KEY:\n"
               "1. Delete it at https://aistudio.google.com/apikey\n"
               "2. Delete GEMINI_API_KEY in 'Edit environment variables for your account'\n\n"
               "This reminder returns daily until the variable is gone.")
    elif published:  # otherwise keep the task, so that publishing is tried again
        remove_task()


def main():
    names = [a for a in sys.argv[1:] if a != "--auto"]
    model = names[0] if names else "gemini-4-hydrogen"
    if "--auto" in sys.argv:
        return auto(model)
    key = one_copy(os.environ.get("GEMINI_API_KEY", "")) or user_variable()
    while not key:
        key = one_copy(getpass.getpass(f"Paste the Gemini key for {model} once (hidden), then press Enter: "))
    print(f"Received {len(key)} characters. Starting.")
    evaluate_with(model, key)
    total = len(list(evaluate.questions()))
    if saved_questions(model) >= total:
        print("\nAll questions are done. Now delete your Gemini key in AI Studio and the "
              "GEMINI_API_KEY variable.")


if __name__ == "__main__":
    main()
