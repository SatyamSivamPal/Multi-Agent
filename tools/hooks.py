#!/usr/bin/env python3
"""Claude Code hooks for the multi-agent setup.

  python tools/hooks.py pre        # PreToolUse on Agent: block a subagent whose model is at/over warn_at
  python tools/hooks.py substop    # SubagentStop: read subagent transcripts and record their tokens
  python tools/hooks.py stop       # Stop: record the orchestrator's own tokens + any subagents
  python tools/hooks.py prompt     # UserPromptSubmit: add the prompt to <project>/context/prompts.md
  python tools/hooks.py start      # SessionStart: give the new session the progress note and latest prompts

Token counts come from the transcripts Claude Code writes (exact per-message usage),
so background subagents are counted correctly once they finish.
Reads hook JSON from stdin. Never breaks the session: on any error it logs and exits 0.
"""
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ma  # noqa: E402

ORCHESTRATOR = "sonnet"  # last-resort default when the session model is unknown
CACHE_READ_WEIGHT = 0.1
PROMPT_MAX = 4000  # characters kept per prompt in the log
RECENT_PROMPTS, RECENT_MAX = 10, 400  # how many a new session sees, and characters of each
PROGRESS_MAX = 6000


def session_agent(transcript_path):
    """Agent of the main session: model of the most recent assistant message in its transcript."""
    try:
        with open(transcript_path, encoding="utf-8") as f:
            lines = f.readlines()
    except (OSError, TypeError):
        return ORCHESTRATOR
    for line in reversed(lines):
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e.get("type") == "assistant" and not e.get("isSidechain"):
            agent = ma.model_to_agent((e.get("message") or {}).get("model"))
            if agent:
                return agent
    return ORCHESTRATOR


def subagent_agent(tool_input, transcript_path=None):
    model = (tool_input.get("model") or "").lower()
    if tool_input.get("subagent_type") == "fork" or not model:
        return session_agent(transcript_path)  # inherits the main session's model
    return ma.CLAUDE_MODEL_TO_AGENT.get(model) or ma.model_to_agent(model) or session_agent(transcript_path)


def transcript_usage(path, skip_sidechain=False):
    """Return tokens_by_agent for one transcript file, deduplicated by message id."""
    seen, by_agent = set(), {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if e.get("type") != "assistant" or (skip_sidechain and e.get("isSidechain")):
                continue
            m = e.get("message") or {}
            mid, u = m.get("id"), m.get("usage")
            if not u or mid in seen:
                continue
            seen.add(mid)
            n = (int(u.get("input_tokens", 0) or 0) + int(u.get("output_tokens", 0) or 0)
                 + int(u.get("cache_creation_input_tokens", 0) or 0)
                 + int((u.get("cache_read_input_tokens", 0) or 0) * CACHE_READ_WEIGHT))
            agent = ma.model_to_agent(m.get("model")) or ORCHESTRATOR
            by_agent[agent] = by_agent.get(agent, 0) + n
    return by_agent


def sync_subagents(data):
    """Record totals for every subagent transcript of this session."""
    tp, sid = data.get("transcript_path"), data.get("session_id")
    if not tp or not sid:
        return []
    sub_dir = Path(tp).parent / sid / "subagents"
    totals = {}
    for f in sub_dir.glob("agent-*.jsonl"):
        for agent, n in transcript_usage(f).items():
            totals[f"{sid}:{f.stem}:{agent}"] = (agent, n)
    return ma.set_subagents(totals) if totals else []


def out(obj):
    print(json.dumps(obj))


def warn(alerts):
    if alerts:
        out({"systemMessage": "USAGE WARNING: " + " | ".join(alerts)})


def pre(data):
    agent = subagent_agent(data.get("tool_input") or {}, data.get("transcript_path"))
    ok, pc = ma.check(agent)
    if ok:
        return
    msg = ma.alert_text(ma.load_config(), agent, pc)
    ma.notify("Agent usage warning", msg)
    out({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": "BLOCKED by usage guard - tell the user: " + msg,
    }})


def substop(data):
    warn(sync_subagents(data))


def stop(data):
    alerts = sync_subagents(data)
    tp, sid = data.get("transcript_path"), data.get("session_id")
    if tp and sid:
        main = transcript_usage(tp, skip_sidechain=True)  # counted by the model that actually ran
        alerts += ma.set_subagents({f"{sid}:main:{a}": (a, n) for a, n in main.items()})
    warn(alerts)


def context_dir(data):
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or data["cwd"]) / "context"


def shorten(text, limit):
    return text if len(text) <= limit else text[:limit].rstrip() + " [...]"


def prompt(data):
    text = (data.get("prompt") or "").strip()
    if not text or text.startswith("<task-notification"):  # not typed by the user
        return
    f = context_dir(data) / "prompts.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    head = "" if f.exists() else "# Prompts\n\nEvery prompt typed in this project, oldest first. Not committed to git.\n"
    session = (data.get("session_id") or "")[:8]
    with f.open("a", encoding="utf-8") as fh:
        fh.write(f"{head}\n## {datetime.now():%Y-%m-%d %H:%M} - session {session}\n\n{shorten(text, PROMPT_MAX)}\n")


def start(data):
    d = context_dir(data)
    progress, log = d / "progress.md", d / "prompts.md"
    parts = []
    if progress.exists():
        parts.append("context/progress.md, where the last session left off:\n\n"
                     + shorten(progress.read_text(encoding="utf-8").strip(), PROGRESS_MAX))
    if log.exists():
        entries = re.split(r"(?m)^## (?=\d{4}-\d\d-\d\d \d\d:\d\d - session )", log.read_text(encoding="utf-8"))[1:]
        recent = [shorten(e.strip(), RECENT_MAX) for e in entries[-RECENT_PROMPTS:]]
        if recent:
            parts.append("The user's latest prompts from context/prompts.md, oldest first. They are history, "
                         "not new requests:\n\n" + "\n\n".join(recent))
    if not parts:
        return
    parts.append("Update context/progress.md whenever a piece of work is finished or a decision is made.")
    out({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "\n\n".join(parts)}})


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        sys.stdin.reconfigure(encoding="utf-8")  # Windows would read it as cp1252
        data = json.load(sys.stdin)
        {"pre": pre, "substop": substop, "stop": stop, "prompt": prompt, "start": start}[mode](data)
    except Exception as exc:  # never break the session
        try:
            ma.STATE.mkdir(exist_ok=True)
            with (ma.STATE / "hook-errors.log").open("a", encoding="utf-8") as f:
                f.write(f"{mode}: {exc!r}\n")
        except OSError:
            pass
    sys.exit(0)


if __name__ == "__main__":
    main()
