#!/usr/bin/env python3
"""Multi-agent helper: usage tracking, 90% guard and task board.

Usage:
  python tools/ma.py status
  python tools/ma.py record <agent> <tokens> [--task ID] [--note TEXT]
  python tools/ma.py check <agent>          # exit 0 = ok, 2 = at/over warn_at
  python tools/ma.py task add <agent> <title>
  python tools/ma.py task done <id> [--status done|failed|paused] [--output PATH]
  python tools/ma.py task list
  python tools/ma.py reset [<agent>]
"""
import argparse
import datetime as dt
import json
import os
import time
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "agents.json"
STATE = Path(os.environ.get("MA_STATE_DIR") or ROOT / "state")
USAGE = STATE / "usage.json"
TASKS = STATE / "tasks.json"
ALERTS = STATE / "alerts.log"

# Claude Code model aliases -> agent id
CLAUDE_MODEL_TO_AGENT = {"opus": "opus", "sonnet": "sonnet", "haiku": "haiku", "fable": "fable"}


def load_config():
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def _read(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def safe_replace(src, dst, tries=10):
    """os.replace that retries briefly: on Windows, antivirus or indexing can lock the file for a moment."""
    for i in range(tries):
        try:
            return os.replace(src, dst)
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.05 * (i + 1))


def _write(path, data):
    STATE.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    safe_replace(tmp, path)


def today():
    """The current usage 'day'. It starts at reset_time (local HH:MM) from agents.json, default 00:00.

    Counts reset automatically the first time anything reads them after that time.
    """
    try:
        hh, mm = (int(x) for x in load_config().get("reset_time", "00:00").split(":"))
    except (ValueError, OSError):
        hh, mm = 0, 0
    shifted = dt.datetime.now() - dt.timedelta(hours=hh, minutes=mm)
    return shifted.date().isoformat()


def load_usage():
    u = _read(USAGE, {})
    if u.get("date") != today():  # daily reset
        u = {"date": today(), "agents": {}, "sessions": {}, "subagents": {}}
    u.setdefault("agents", {})
    u.setdefault("sessions", {})
    u.setdefault("subagents", {})
    return u


def agent_tokens(u, agent):
    a = u["agents"].get(agent, {})
    tokens = a.get("tokens", 0)
    # orchestrator session totals (set, not incremented) for opus
    if agent == "opus":
        tokens += sum(u["sessions"].values())
    # Claude subagent totals read from their transcripts (set, not incremented)
    tokens += sum(v["tokens"] for v in u.get("subagents", {}).values() if v.get("agent") == agent)
    return tokens


def pct(u, cfg, agent):
    budget = cfg["agents"][agent]["daily_budget"]
    return agent_tokens(u, agent) / budget if budget else 0.0


def notify(title, message):
    """Windows balloon notification (best effort, non-blocking)."""
    ps = (
        "Add-Type -AssemblyName System.Windows.Forms;"
        "$n=New-Object System.Windows.Forms.NotifyIcon;"
        "$n.Icon=[System.Drawing.SystemIcons]::Warning;$n.Visible=$true;"
        f"$n.ShowBalloonTip(10000,'{title}','{message}','Warning');"
        "Start-Sleep -Seconds 11;$n.Dispose()"
    ).replace("\n", " ")
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError:
        pass


def alert_text(cfg, agent, p):
    name = cfg["agents"][agent]["name"]
    return (f"{name} is at {p:.0%} of its daily budget "
            f"(warn at {cfg['warn_at']:.0%}). Its tasks are paused; ask the user before reassigning.")


def maybe_alert(u, cfg, agent):
    """Fire one alert per agent per day when crossing warn_at. Returns text or None."""
    p = pct(u, cfg, agent)
    a = u["agents"].setdefault(agent, {"tokens": 0})
    if p < cfg["warn_at"]:
        a["alerted"] = False  # e.g. budget was raised: allow a fresh alert later
    elif not a.get("alerted"):
        a["alerted"] = True
        msg = alert_text(cfg, agent, p)
        STATE.mkdir(exist_ok=True)
        with ALERTS.open("a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now().isoformat(timespec='seconds')} {msg}\n")
        notify("Agent usage warning", msg)
        return msg
    return None


def record(agent, tokens, task=None, note=None):
    cfg = load_config()
    if agent not in cfg["agents"]:
        raise SystemExit(f"unknown agent '{agent}'")
    u = load_usage()
    a = u["agents"].setdefault(agent, {"tokens": 0})
    a["tokens"] = a.get("tokens", 0) + int(tokens)
    a["calls"] = a.get("calls", 0) + 1
    msg = maybe_alert(u, cfg, agent)
    _write(USAGE, u)
    return msg


def set_session(session_id, tokens):
    """Set the orchestrator's own token total for a session (counts toward opus)."""
    cfg = load_config()
    u = load_usage()
    u["sessions"][session_id] = int(tokens)
    msg = maybe_alert(u, cfg, "opus")
    _write(USAGE, u)
    return msg


def set_subagents(totals):
    """totals: {agent_id: (agent, tokens)}. Returns list of alert texts."""
    cfg = load_config()
    u = load_usage()
    touched = set()
    for aid, (agent, tokens) in totals.items():
        if agent in cfg["agents"]:
            u["subagents"][aid] = {"agent": agent, "tokens": int(tokens)}
            touched.add(agent)
    alerts = [m for m in (maybe_alert(u, cfg, a) for a in touched) if m]
    _write(USAGE, u)
    return alerts


def model_to_agent(model_id):
    m = (model_id or "").lower()
    for key in ("haiku", "sonnet", "opus", "fable"):
        if key in m:
            return key
    return None


def check(agent):
    cfg = load_config()
    u = load_usage()
    p = pct(u, cfg, agent)
    return p < cfg["warn_at"], p


def estimate_tokens(text):
    return max(1, len(text or "") // 4)


# ---------- tasks ----------

def tasks_load():
    return _read(TASKS, {"next_id": 1, "tasks": []})


def task_add(agent, title, worktree=None):
    t = tasks_load()
    tid = t["next_id"]
    t["next_id"] += 1
    t["tasks"].append({
        "id": tid, "agent": agent, "title": title, "status": "running",
        "worktree": worktree, "output": None,
        "started": dt.datetime.now().isoformat(timespec="seconds"), "ended": None,
    })
    _write(TASKS, t)
    return tid


def task_done(tid, status="done", output=None):
    t = tasks_load()
    for task in t["tasks"]:
        if task["id"] == tid:
            task["status"] = status
            task["ended"] = dt.datetime.now().isoformat(timespec="seconds")
            if output:
                task["output"] = output
            break
    else:
        raise SystemExit(f"no task {tid}")
    _write(TASKS, t)


def status_text():
    cfg = load_config()
    u = load_usage()
    t = tasks_load()
    lines = [f"Usage for {u['date']} (warn at {cfg['warn_at']:.0%}, budgets are estimates)"]
    for aid, a in cfg["agents"].items():
        p = pct(u, cfg, aid)
        bar = "#" * min(20, int(p * 20))
        flag = "  << PAUSED: ask user" if p >= cfg["warn_at"] else ""
        lines.append(f"  {aid:7} {a['name']:24} [{bar:<20}] {p:6.1%}  "
                     f"{agent_tokens(u, aid):>10,} / {a['daily_budget']:,}{flag}")
    running = [x for x in t["tasks"] if x["status"] == "running"]
    lines.append(f"Running tasks: {len(running)}")
    for x in running:
        lines.append(f"  #{x['id']} [{x['agent']}] {x['title']}")
    recent = [x for x in t["tasks"] if x["status"] != "running"][-5:]
    if recent:
        lines.append("Recent:")
        for x in recent:
            lines.append(f"  #{x['id']} [{x['agent']}] {x['status']}: {x['title']}")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description="multi-agent helper")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    r = sub.add_parser("record")
    r.add_argument("agent")
    r.add_argument("tokens", type=int)
    r.add_argument("--task")
    r.add_argument("--note")
    c = sub.add_parser("check")
    c.add_argument("agent")
    rs = sub.add_parser("reset")
    rs.add_argument("agent", nargs="?")
    tk = sub.add_parser("task")
    tsub = tk.add_subparsers(dest="tcmd", required=True)
    ta = tsub.add_parser("add")
    ta.add_argument("agent")
    ta.add_argument("title")
    ta.add_argument("--worktree")
    td = tsub.add_parser("done")
    td.add_argument("id", type=int)
    td.add_argument("--status", default="done", choices=["done", "failed", "paused"])
    td.add_argument("--output")
    tsub.add_parser("list")
    a = p.parse_args(argv)

    if a.cmd == "status":
        print(status_text())
    elif a.cmd == "record":
        msg = record(a.agent, a.tokens, a.task, a.note)
        print(msg or "recorded")
    elif a.cmd == "check":
        ok, pc = check(a.agent)
        print(f"{a.agent}: {pc:.1%} {'ok' if ok else 'OVER LIMIT - ask user'}")
        sys.exit(0 if ok else 2)
    elif a.cmd == "reset":
        u = load_usage()
        if a.agent:
            u["agents"].pop(a.agent, None)
            u["subagents"] = {k: v for k, v in u["subagents"].items() if v.get("agent") != a.agent}
            if a.agent == "opus":
                u["sessions"] = {}
        else:
            u = {"date": today(), "agents": {}, "sessions": {}, "subagents": {}}
        _write(USAGE, u)
        print("reset")
    elif a.cmd == "task":
        if a.tcmd == "add":
            print(task_add(a.agent, a.title, a.worktree))
        elif a.tcmd == "done":
            task_done(a.id, a.status, a.output)
            print("ok")
        else:
            for x in tasks_load()["tasks"]:
                print(f"#{x['id']} [{x['agent']}] {x['status']}: {x['title']}")


if __name__ == "__main__":
    main()
