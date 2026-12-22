#!/usr/bin/env python3
"""Pipeline stage tracking and terminal logging.

Usage:
  python tools/pipeline.py start <task> --parts "auth routes,db models,tests"
  python tools/pipeline.py log <STAGE> <task> "<message>"     # RETRY exits 4 past max_retries
  python tools/pipeline.py part <task> <coder> running|done|failed
  python tools/pipeline.py show [task]
  python tools/pipeline.py tail [-n 20]

State: <state>/pipeline.json and <state>/pipeline.log (state = ./state, or $MA_STATE_DIR).
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ma  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
STAGES = ("PLAN", "CODE", "MERGE", "VERIFY", "JUDGE", "RETRY", "LESSON", "DONE", "FAIL")
PART_STATUS = ("running", "done", "failed")
CODERS = 3
DEFAULT_MAX_RETRIES = 2
EXIT_RETRY_LIMIT = 4

_COLORS = {"PLAN": "36", "CODE": "34", "MERGE": "34", "VERIFY": "35", "JUDGE": "35",
           "RETRY": "33", "LESSON": "33", "DONE": "32", "FAIL": "31"}


class PipelineError(Exception):
    pass


class RetryLimit(PipelineError):
    pass


def state_dir():
    return Path(os.environ.get("MA_STATE_DIR") or ROOT / "state")


def max_retries():
    try:
        cfg = json.loads((ROOT / "agents.json").read_text(encoding="utf-8"))
        return int(cfg.get("max_retries", DEFAULT_MAX_RETRIES))
    except (OSError, ValueError):
        return DEFAULT_MAX_RETRIES


def _now():
    return dt.datetime.now().isoformat(timespec="seconds")


def _load():
    try:
        return json.loads((state_dir() / "pipeline.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"tasks": {}}


def _save(data):
    d = state_dir()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "pipeline.json.tmp"
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    ma.safe_replace(tmp, d / "pipeline.json")


def _ascii(text):
    return str(text).encode("ascii", "replace").decode("ascii").replace("\n", " ").strip()


def _use_color():
    return sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def _paint(text, code):
    return f"\033[{code}m{text}\033[0m"


def format_line(stage, task, message, when=None, date=False, color=False):
    when = when or dt.datetime.now()
    ts = when.strftime("%Y-%m-%d %H:%M:%S" if date else "%H:%M:%S")
    word = f"{stage:<6}"
    msg = _ascii(message)
    if color:
        word = _paint(word, _COLORS[stage])
        msg = re.sub(r"\b(pass)\b", lambda m: _paint(m.group(1), "32"), msg, count=1)
        msg = re.sub(r"\b(fail)\b", lambda m: _paint(m.group(1), "31"), msg, count=1)
    return f"{ts}  {word}  {_ascii(task)}  {msg}".rstrip()


def _emit(stage, task, message):
    now = dt.datetime.now()
    print(format_line(stage, task, message, now, color=_use_color()))
    d = state_dir()
    d.mkdir(parents=True, exist_ok=True)
    with (d / "pipeline.log").open("a", encoding="utf-8") as f:
        f.write(format_line(stage, task, message, now, date=True) + "\n")


def _task(data, task, create=False):
    t = data["tasks"].get(task)
    if t is None:
        if not create:
            raise PipelineError(f"unknown task '{task}' (use: start {task} --parts ...)")
        t = data["tasks"][task] = {"stage": None, "retries": 0, "parts": [],
                                   "started": _now(), "ended": None}
    return t


def log(stage, task, message=""):
    """Print and record one event. Raises PipelineError on a bad stage, RetryLimit past max_retries."""
    stage = (stage or "").upper()
    if stage not in STAGES:
        raise PipelineError(f"unknown stage '{stage}' (use: {', '.join(STAGES)})")
    if stage == "LESSON":  # informational: never creates or changes a task
        _emit(stage, task, message)
        return _load()["tasks"].get(task)
    data = _load()
    t = _task(data, task, create=True)
    if stage == "RETRY":
        limit = max_retries()
        if t["retries"] >= limit:
            raise RetryLimit(f"{task}: retry limit reached ({t['retries']}/{limit})")
        t["retries"] += 1
    t["stage"] = stage
    if stage in ("DONE", "FAIL"):
        t["ended"] = _now()
    _save(data)
    _emit(stage, task, message)
    return t


def start(task, parts):
    parts = [p.strip() for p in parts if p and p.strip()]
    if not parts:
        raise PipelineError("no parts given")
    data = _load()
    t = data["tasks"][task] = {"stage": "PLAN", "retries": 0, "started": _now(), "ended": None,
                               "parts": [{"name": p, "coder": f"coder-{i % CODERS + 1}", "status": "pending"}
                                         for i, p in enumerate(parts)]}
    _save(data)
    _emit("PLAN", task, f"split into {len(parts)} part{'s' if len(parts) != 1 else ''}")
    for p in t["parts"]:
        _emit("PLAN", task, f"{p['coder']} - {p['name']}")
    return t


def set_part(task, coder, status):
    if status not in PART_STATUS:
        raise PipelineError(f"unknown status '{status}' (use: {', '.join(PART_STATUS)})")
    data = _load()
    t = _task(data, task)
    hits = [p for p in t["parts"] if p["coder"] == coder]
    if not hits:
        raise PipelineError(f"{task}: no part assigned to '{coder}'")
    for p in hits:
        p["status"] = status
    if status == "running":
        t["stage"] = "CODE"
    _save(data)
    if status == "running":
        _emit("CODE", task, f"{coder} started - {hits[0]['name']}")
    return hits


def summary_line(name, t):
    parts = ", ".join(f"{p['coder']} {p['status']}" for p in t["parts"]) or "none"
    return f"{name}  {t['stage'] or '-':<6}  retries {t['retries']}/{max_retries()}  parts: {parts}"


def show(task=None):
    tasks = _load()["tasks"]
    if task:
        if task not in tasks:
            raise PipelineError(f"unknown task '{task}'")
        return [summary_line(task, tasks[task])]
    return [summary_line(n, t) for n, t in tasks.items() if not t.get("ended")]


def tail(n=20):
    try:
        lines = (state_dir() / "pipeline.log").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return lines[-n:] if n > 0 else []


def main(argv=None):
    ap = argparse.ArgumentParser(description="Pipeline stage tracking and logging")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("log")
    p.add_argument("stage")
    p.add_argument("task")
    p.add_argument("message", nargs="?", default="")
    p = sub.add_parser("start")
    p.add_argument("task")
    p.add_argument("--parts", required=True)
    p = sub.add_parser("part")
    p.add_argument("task")
    p.add_argument("coder")
    p.add_argument("status")
    p = sub.add_parser("show")
    p.add_argument("task", nargs="?")
    p = sub.add_parser("tail")
    p.add_argument("-n", type=int, default=20)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "log":
            log(a.stage, a.task, a.message)
        elif a.cmd == "start":
            start(a.task, a.parts.split(","))
        elif a.cmd == "part":
            set_part(a.task, a.coder, a.status)
        elif a.cmd == "show":
            for line in show(a.task):
                print(line)
        else:
            for line in tail(a.n):
                print(line)
    except RetryLimit as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_RETRY_LIMIT
    except PipelineError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
