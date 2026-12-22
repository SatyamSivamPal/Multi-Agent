#!/usr/bin/env python3
"""Link a project folder to the shared multi-agent setup.

  python D:/Projects/Multi-agent/tools/init_project.py [project folder] [--evals id,id | --no-evals] [--no-git]

Or run setup.bat inside the project folder. The default folder is the current one.

Creates or updates in the project:
  CLAUDE.md                            imports the shared orchestrator rules (@D:/Projects/Multi-agent/CLAUDE.md)
  .claude/settings.json                the usage hooks, pointing at the shared tools (existing settings kept)
  .claude/commands/agents-status.md    the /agents-status command
  .claude/commands/add-eval.md         the /add-eval command
  .claude/evals.json                   extra evals for this project, if you choose any
  docs/requirements.md                 a template to fill in (existing file kept)
  .gitignore                           ignores the pipeline's working folders
and, if needed, runs `git init` and makes the first commit (coders' worktrees need one).
The tools and the single usage counter stay in the multi-agent folder, so every project shares one budget.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_evals  # noqa: E402
import evals  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HOOKS = (ROOT / "tools" / "hooks.py").as_posix()
MA = (ROOT / "tools" / "ma.py").as_posix()
ADD_EVALS = (ROOT / "tools" / "add_evals.py").as_posix()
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


def write_eval_command(proj):
    f = proj / ".claude" / "commands" / "add-eval.md"
    f.write_text(
        "---\ndescription: Add an extra eval for this project\nargument-hint: what to check\n---\n"
        "Add an eval to this project's `.claude/evals.json`. What the user wants checked: $ARGUMENTS\n\n"
        f"1. Run `python {ADD_EVALS} --list`. If a ready-made eval fits, add it with "
        f"`python {ADD_EVALS} . --pick <id>`.\n"
        "2. Otherwise write a check the judge can measure and add it with "
        f"`python {ADD_EVALS} . --name \"...\" --checks \"...\" --weight 1-3`, or `--gate` instead of "
        "`--weight` if it must always pass. Ask the user if it is unclear which.\n"
        "3. If nothing was given above, show the list and ask what they want.\n"
        "4. Tell the user what was added.\n",
        encoding="utf-8")
    return ".claude/commands/add-eval.md: /add-eval added"


def write_requirements(proj):
    f = proj / "docs" / "requirements.md"
    if f.exists():
        return "docs/requirements.md: kept"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(
        "# Requirements\n\n## What the app does\n- \n\n## Features\n- \n\n"
        "## Rules it must follow\n- \n\n## What it must not do\n- \n",
        encoding="utf-8")
    return "docs/requirements.md: template created"


def write_gitignore(proj):
    f = proj / ".gitignore"
    text = f.read_text(encoding="utf-8") if f.exists() else ""
    missing = [x for x in (".claude/worktrees/", ".claude/settings.local.json", ".verify/", ".env")
               if x not in text.splitlines()]
    if missing:
        if text and not text.endswith("\n"):
            text += "\n"
        f.write_text(text + "\n".join(missing) + "\n", encoding="utf-8")
    return ".gitignore: ready"


SETUP_FILES = ["CLAUDE.md", ".gitignore", ".claude/settings.json", ".claude/commands/agents-status.md",
               ".claude/commands/add-eval.md", ".claude/evals.json", "docs/requirements.md"]


def git(proj, *args):
    return subprocess.run(["git", "-C", str(proj), *args], capture_output=True, text=True)


def setup_git(proj):
    """Init if needed and make the first commit, with the setup files only. Never commits to a repo with history."""
    if git(proj, "rev-parse", "--git-dir").returncode:
        git(proj, "init", "-q", "-b", "main")
    if git(proj, "rev-parse", "--verify", "HEAD").returncode == 0:
        return "git: existing repo; commit the setup files when you are ready"
    git(proj, "add", "--", *[x for x in SETUP_FILES if (proj / x).exists()])
    done = git(proj, "commit", "-q", "-m", "Set up the multi-agent pipeline")
    if done.returncode:
        return "git: first commit FAILED, make one before using the pipeline: " + (done.stderr or done.stdout).strip()
    left = git(proj, "status", "--short").stdout.strip()
    return "git: first commit made" + ("; your other files are not committed yet, commit them too" if left else "")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("project", nargs="?", default=".")
    p.add_argument("--evals", help="extra eval ids to add without the menu (see add_evals.py --list)")
    p.add_argument("--no-evals", action="store_true", help="skip the evals menu")
    p.add_argument("--no-git", action="store_true")
    a = p.parse_args()
    proj = Path(a.project).resolve()
    if proj == ROOT or ROOT in proj.parents:
        raise SystemExit("this is the multi-agent folder itself; run setup from your project folder, "
                         "or pass it: setup.bat D:\\Projects\\my-app")
    try:
        chosen = add_evals.pick([i.strip() for i in a.evals.split(",") if i.strip()]) if a.evals else []
    except evals.EvalsError as e:
        raise SystemExit(f"error: {e}")
    proj.mkdir(parents=True, exist_ok=True)
    print(f"Setting up {proj}")
    for step in (write_claude_md, write_settings, write_command, write_eval_command,
                 write_requirements, write_gitignore):
        print("  " + step(proj))
    try:
        if chosen:
            added = add_evals.save(proj, chosen)
        elif not a.no_evals and sys.stdin.isatty():
            added = add_evals.menu(proj)
        else:
            added = []
        cfg = evals.load(proj)
        print(f"  evals: {len(cfg['gates'])} must-pass, {len(cfg['scored'])} scored"
              + (f" (added: {', '.join(added)})" if added else ""))
    except evals.EvalsError as e:
        raise SystemExit(f"error in .claude/evals.json: {e}")
    if not a.no_git:
        print("  " + setup_git(proj))
    print(f"\nReady. Next:\n  1. Fill in docs/requirements.md and the 'This project' part of CLAUDE.md"
          f"\n  2. cd \"{proj}\"\n  3. claude"
          "\n  4. Type: Read docs/requirements.md and build it using the coding pipeline")


if __name__ == "__main__":
    main()
