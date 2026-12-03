"""Commit and push the evaluation results, and nothing else.   python publish.py

Only results/evaluation_real_*.csv and the generated results/PROGRESS.md are ever committed.
Nothing is pushed if other unpushed commits are waiting or a file looks like it holds a key.
"""
import fnmatch
import os
import re
import shutil
import subprocess

import compare
from trusted.db import ROOT

PROGRESS = "results/PROGRESS.md"
ALLOWED = ("results/evaluation_real_*.csv", PROGRESS)
KEY = re.compile(rb"AQ\.[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}")


def allowed(name):
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in ALLOWED)


def git(root, *args):
    """Run git without ever waiting for someone to sign in."""
    exe = shutil.which("git") or r"C:\Program Files\Git\cmd\git.exe"
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    done = subprocess.run([exe, *args], cwd=root, env=env, capture_output=True, text=True,
                          timeout=180, stdin=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode:
        raise RuntimeError(f"git {args[0]} failed: {done.stderr.strip()[-500:]}")
    return done.stdout


def progress_page():
    return ("# Evaluation progress\n\nGenerated from the saved runs by `publish.py`. "
            "Incomplete runs must not be compared.\n\n" + compare.table() + "\n")


def publish(root=ROOT, secret="", page=progress_page):
    """Returns "" if GitHub is up to date, otherwise why it is not."""
    try:
        if git(root, "rev-parse", "--abbrev-ref", "HEAD").strip() != "main":
            return "Not published: the project is not on the main branch."
        (root / PROGRESS).write_text(page(), encoding="utf-8", newline="\n")
        status = git(root, "status", "--porcelain", "--untracked-files=all", "--", "results")
        files = [line[3:] for line in status.splitlines() if allowed(line[3:])]
        for name in files:
            path = root / name
            content = path.read_bytes() if path.exists() else b""
            if KEY.search(content) or (secret and secret.encode() in content):
                return f"Not published: {name} looks like it contains a key."
        if files:
            git(root, "add", "--", *files)
            git(root, "commit", "-m", "chore: update evaluation results", "--", *files)
        waiting = git(root, "log", "--format=", "--name-only", "origin/main..HEAD").split("\n")
        others = sorted({name for name in waiting if name and not allowed(name)})
        if others:
            return f"Not published: other unpushed changes are waiting ({', '.join(others[:3])})."
        if git(root, "rev-list", "--count", "origin/main..HEAD").strip() != "0":
            git(root, "push", "origin", "main")
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as e:
        return f"Not published: {e}"
    return ""


if __name__ == "__main__":
    print(publish() or "GitHub is up to date.")
