#!/usr/bin/env python3
"""Run a task on a GPT agent through Codex CLI, with the 90% guard and usage recording.

  python tools/run_codex.py <astra|sol> --title "write tests" --prompt-file task.md [--cd DIR]
  python tools/run_codex.py sol --title "research X" --prompt "..." --sandbox read-only

Exit codes: 0 ok, 1 codex failed, 3 blocked by the usage guard.
Run it in the background to work in parallel with other agents.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ma  # noqa: E402

CACHED_WEIGHT = 0.1  # cached input is far cheaper; count 10% of it toward the budget


def usage_tokens(u):
    inp = u.get("input_tokens", 0)
    cached = u.get("cached_input_tokens", 0)
    out = u.get("output_tokens", 0) + u.get("reasoning_output_tokens", 0)
    return int(max(0, inp - cached) + cached * CACHED_WEIGHT + out)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("agent", choices=["astra", "sol"])
    p.add_argument("--title", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--prompt")
    g.add_argument("--prompt-file")
    p.add_argument("--cd", default=os.getcwd(), help="working dir: the project or a worktree (default: current dir)")
    p.add_argument("--sandbox", default="workspace-write",
                   choices=["read-only", "workspace-write"])
    p.add_argument("--effort", help="reasoning effort, e.g. low|medium|high")
    p.add_argument("--timeout", type=int, default=3600)
    a = p.parse_args()

    cfg = ma.load_config()
    ok, pc = ma.check(a.agent)
    if not ok:
        print("BLOCKED: " + ma.alert_text(cfg, a.agent, pc))
        sys.exit(3)

    prompt = a.prompt if a.prompt is not None else Path(a.prompt_file).read_text(encoding="utf-8")
    tid = ma.task_add(a.agent, a.title, worktree=a.cd)
    out_dir = ma.STATE / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"task-{tid}-{a.agent}.md"
    log_file = out_dir / f"task-{tid}-{a.agent}.jsonl"

    cmd = [shutil.which("codex") or "codex", "exec", "-m", cfg["agents"][a.agent]["model"], "--json",
           "--skip-git-repo-check", "-s", a.sandbox, "-C", a.cd,
           "-c", "approval_policy=never", "-o", str(out_file)]
    if a.effort:
        cmd += ["-c", f"model_reasoning_effort={a.effort}"]
    cmd.append("-")  # prompt from stdin (avoids Windows command-line length limits)

    tokens, rc, final_text = 0, 1, ""
    try:
        proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=a.timeout)
        rc = proc.returncode
        log_file.write_text(proc.stdout + "\n--- stderr ---\n" + proc.stderr, encoding="utf-8")
        for line in proc.stdout.splitlines():
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("type") == "turn.completed" and "usage" in ev:
                tokens += usage_tokens(ev["usage"])
            item = ev.get("item") or {}
            if item.get("type") == "agent_message":
                final_text = item.get("text", final_text)
        if tokens == 0:  # format changed or no usage event: estimate
            tokens = ma.estimate_tokens(prompt) + ma.estimate_tokens(proc.stdout)
    except subprocess.TimeoutExpired:
        tokens = ma.estimate_tokens(prompt)
        print(f"task #{tid} timed out after {a.timeout}s")

    alert = ma.record(a.agent, tokens, task=str(tid))
    if not out_file.exists() and final_text:
        out_file.write_text(final_text, encoding="utf-8")
    ma.task_done(tid, "done" if rc == 0 else "failed", str(out_file))

    print(f"task #{tid} [{a.agent}] {'done' if rc == 0 else 'FAILED (rc=%s)' % rc}; "
          f"{tokens:,} tokens; output: {out_file}")
    if alert:
        print("USAGE WARNING: " + alert)
    sys.exit(0 if rc == 0 else 1)


if __name__ == "__main__":
    main()
