#!/usr/bin/env python3
"""Global error memory shared by all projects (state/lessons.jsonl in the setup folder).

Usage:
  python tools/lessons.py add --project X --agent coder-2 --error "..." --cause "..." --fix "..." [--tags a,b] [--task T]
  python tools/lessons.py find [--tags a,b] [--text "words"] [--limit 5]
  python tools/lessons.py list
  python tools/lessons.py remove <id>
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pipeline  # noqa: E402
import ma  # noqa: E402


def store():
    return pipeline.state_dir() / "lessons.jsonl"


def load():
    try:
        lines = store().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _save(items):
    p = store()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(i) + "\n" for i in items), encoding="utf-8")
    ma.safe_replace(tmp, p)


def norm(text):
    return " ".join((text or "").lower().split())


def _tags(tags):
    if isinstance(tags, str):
        tags = tags.split(",")
    return [t.strip().lower() for t in (tags or []) if t.strip()]


def add(project, agent, error, cause="", fix="", tags=None, task=None):
    items = load()
    today = dt.date.today().isoformat()
    key = norm(error)
    for it in items:
        if norm(it["error"]) == key:
            it["count"] = it.get("count", 1) + 1
            it["date"] = today
            if fix:
                it["fix"] = fix
            it["tags"] = sorted(set(it.get("tags", [])) | set(_tags(tags)))
            _save(items)
            _log(task or project, it)
            return it
    it = {"id": max([i["id"] for i in items], default=0) + 1, "date": today, "project": project,
          "agent": agent, "error": error, "cause": cause, "fix": fix, "tags": _tags(tags), "count": 1}
    items.append(it)
    _save(items)
    _log(task or project, it)
    return it


def _log(task, it):
    pipeline.log("LESSON", task, f"#{it['id']} x{it['count']} - {it['error'][:70]}")


def find(tags=None, text=None, limit=5):
    want_tags = set(_tags(tags))
    words = set(re.findall(r"\w+", (text or "").lower()))
    hits = []
    for it in load():
        hay = norm(" ".join([it["error"], it.get("cause", ""), " ".join(it.get("tags", []))]))
        hay_words = set(re.findall(r"\w+", hay))
        if (want_tags & set(it.get("tags", []))) or (words & hay_words):
            hits.append(it)
    hits.sort(key=lambda i: (-i.get("count", 1), i["id"]))
    return hits[:limit]


def render(items):
    if not items:
        return ""
    lines = ["Lessons from past errors:"]
    for it in items:
        fix = f" Fix: {it['fix']}" if it.get("fix") else ""
        err = it["error"].rstrip(". ")
        lines.append(f"- [x{it.get('count', 1)}] {err}.{fix}")
    return "\n".join(lines)


def remove(lesson_id):
    items = load()
    kept = [i for i in items if i["id"] != lesson_id]
    if len(kept) == len(items):
        return False
    _save(kept)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="Global error memory")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add")
    for f in ("project", "agent", "error"):
        p.add_argument(f"--{f}", required=True)
    p.add_argument("--cause", default="")
    p.add_argument("--fix", default="")
    p.add_argument("--tags", default="")
    p.add_argument("--task")
    p = sub.add_parser("find")
    p.add_argument("--tags")
    p.add_argument("--text")
    p.add_argument("--limit", type=int, default=5)
    sub.add_parser("list")
    p = sub.add_parser("remove")
    p.add_argument("id", type=int)
    a = ap.parse_args(argv)
    if a.cmd == "add":
        add(a.project, a.agent, a.error, a.cause, a.fix, a.tags, a.task)
    elif a.cmd == "find":
        out = render(find(a.tags, a.text, a.limit))
        if out:
            print(out)
    elif a.cmd == "list":
        for it in load():
            tags = ",".join(it.get("tags", []))
            print(f"#{it['id']}  x{it.get('count', 1)}  {it['project']}  {it['agent']}  [{tags}]  {it['error']}")
    else:
        if not remove(a.id):
            print(f"error: no lesson #{a.id}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
