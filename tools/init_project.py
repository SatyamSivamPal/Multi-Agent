#!/usr/bin/env python3
"""Link a project folder to the shared multi-agent setup.

  python D:/Projects/Multi-agent/tools/init_project.py <project folder> [--no-git]

Creates or updates in the project:
  CLAUDE.md                            imports the shared orchestrator rules (@D:/Projects/Multi-agent/CLAUDE.md)
  .claude/settings.json                the usage hooks, pointing at the shared tools (existing settings kept)
  .claude/commands/agents-status.md    the /agents-status command
and runs `git init` if the folder is not a git repo yet.
The tools and the single usage counter stay in the multi-agent folder, so every project shares one budget.
"""
import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOKS = (ROOT / "tools" / "hooks.py").as_posix()
MA = (ROOT / "tools" / "ma.py").as_posix()
IMPORT_LINE = f"@{(ROOT / 'CLAUDE.md').as_posix()}"


def hook(mode, timeout):
    return {"type": "command", "command": f'python "{HOOKS}" {mode}', "timeout": timeout}


WANTED = {
    "PreToolUse": {"matcher": "Agent|Task", "hooks": [hook("pre", 15)]},
    "SubagentStop": {"hooks": [hook("substop", 30)]},
    "Stop": {"hooks": [hook("stop", 30)]},
}


def write_claude_md(proj):
    f = proj / "CLAUDE.md"
    if f.exists():
        text = f.read_text(encoding="utf-8")
        if IMPORT_LINE in text:
            return "CLAUDE.md already linked"
        f.write_text(f"{IMPORT_LINE}\n\n{text}", encoding="utf-8")
        return "CLAUDE.md: added the shared rules import at the top"
    f.write_text(
        f"{IMPORT_LINE}\n\n# This project\n"
        f"- What it is: (fill in)\n- Language / stack: (fill in)\n"
        f"- How to run tests: (fill in)\n"
        f"- GPT agents: pass `--cd {proj.as_posix()}` (or a worktree of it)\n",
        encoding="utf-8")
    return "CLAUDE.md: created (fill in the 'This project' section)"


# pin the model aliases so "sonnet"/"opus" (orchestrator and Agent-tool subagents) run these versions
MODEL_PINS = {
    "ANTHROPIC_DEFAULT_SONNET_MODEL": "claude-sonnet-5-6",
    "ANTHROPIC_DEFAULT_OPUS_MODEL": "claude-opus-5-6",
}


def write_settings(proj):
    f = proj / ".claude" / "settings.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    data.setdefault("model", "sonnet")  # the orchestrator runs on Sonnet
    env = data.setdefault("env", {})
    for k, v in MODEL_PINS.items():
        env.setdefault(k, v)
    hooks = data.setdefault("hooks", {})
    for event, entry in WANTED.items():
        lst = hooks.setdefault(event, [])
        if not any(HOOKS in h.get("command", "") for e in lst for h in e.get("hooks", [])):
            lst.append(entry)
    f.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return ".claude/settings.json: usage hooks and model pins set"


def write_command(proj):
    f = proj / ".claude" / "commands" / "agents-status.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(
        "---\ndescription: Show each agent's usage against its daily budget and the running tasks\n"
        f"allowed-tools: Bash(python {MA} status)\n---\n"
        f"!`python {MA} status`\n\n"
        "Show the status above to the user as-is. If any agent is marked PAUSED, say which one, "
        "and ask whether to move its pending work to another agent.\n",
        encoding="utf-8")
    return ".claude/commands/agents-status.md: /agents-status added"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("project")
    p.add_argument("--no-git", action="store_true")
    a = p.parse_args()
    proj = Path(a.project).resolve()
    proj.mkdir(parents=True, exist_ok=True)
    if proj == ROOT:
        raise SystemExit("that is the multi-agent folder itself; pick a project folder")
    for step in (write_claude_md, write_settings, write_command):
        print(step(proj))
    if not a.no_git and not (proj / ".git").exists():
        subprocess.run(["git", "init", "-q", "-b", "main", str(proj)], check=False)
        print("git: initialized (branch main)")
    print(f"\nReady. Next:\n  cd \"{proj}\"\n  claude --model sonnet")


if __name__ == "__main__":
    main()
