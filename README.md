# Multi-agent setup

Claude Code on **Sonnet 5.6** acts as the orchestrator, the one agent you talk to. It splits your requests into subtasks and runs them in parallel on five agents:

- **Boss** (Claude Opus 5.6): architecture and design decisions, hard bugs, final review
- **Coder** (Claude Sonnet 5.6): main coding
- **Scout** (Claude Haiku 5.5): quick lookups, summaries, docs
- **Tester** (GPT 6.3 Astra, Codex CLI): tests, second-opinion review of code and designs, data analysis and math, backup coder
- **Researcher** (GPT 6.2 Sol, Codex CLI): web research, research write-ups, backup coder

When an agent reaches **90% of its daily budget**, you get a Windows notification and a message in the chat. That agent's new tasks are blocked, and the orchestrator asks you before moving its work to another agent.

## Use it
Start Claude Code in this folder with Sonnet 5.6 (`claude --model sonnet`), then just describe the work. The rules the orchestrator follows are in `CLAUDE.md`.

- `/agents-status`: each agent's usage and the running tasks
- `python tools/ma.py status`: the same, from a terminal
- `python tools/ma.py check sonnet`: exit code 2 if the agent is at 90% or more
- `python tools/run_codex.py sol --title "..." --prompt "..." --sandbox read-only`: run a GPT task yourself
- `python tools/ma.py reset [agent]`: clear usage counts (they also reset automatically every 24 hours at `reset_time`)

## Use it in a new project
All projects share this folder's tools and one usage counter, so the 90% warning sees your total daily use.

1. Open a terminal in the new project folder and type:
   ```
   setup claude
   ```
   You can also pass the folder: `setup claude D:\Projects\my-app`. The command is a small launcher, `%USERPROFILE%\.local\bin\setup.bat`, that calls this folder's `setup.bat`. If it is missing (a new computer, say), run `D:\Projects\Multi-agent\setup.bat` directly. It links the shared rules, pins the models, adds the hooks and commands, creates the folder structure below, and makes the first git commit. It asks no questions; `/start-project` suggests extra evals later. It's safe to run again, and it keeps existing files and settings.
2. Optional: write your idea in `docs/requirements.md`. Rough thoughts, sketches and links go in `docs/notes/`.
3. Run `claude` in that folder, answer **yes** when it asks to trust the folder and allow the external `CLAUDE.md` import (without it, the orchestrator's rules are not loaded), then type `/start-project`. It works in four steps and waits for your approval after each: requirements (it interviews you one question at a time), architecture and plan, design system (only if there are screens), then the build, one phase at a time.

### What setup creates
```
my-app/
  README.md              what the project is and how to run it
  CLAUDE.md              rules for Claude in this project
  docs/
    requirements.md      what to build: your idea, then numbered requirements
    notes/               your rough thoughts, sketches, links
    architecture.md      how it is built and why (Claude fills it in)
    plan.md              build phases and their status
    design.md            design system, screen states, accessibility rules
  context/
    progress.md          where things stand, kept up to date by Claude
    prompts.md           every prompt you type, logged automatically (not committed)
  src/  tests/  scripts/ empty until the kind of project is known
```
The layout is the same for a Java, Python or web project. Claude sets up the stack's own layout inside it once your requirements name one. If the folder already has code in it, setup only adds `docs/`, `context/` and the commands. To change what new projects get, edit `templates/project/`.

**Memory between sessions:** each new session starts with `progress.md` and your last 10 prompts already loaded. `prompts.md` stays out of git because prompts can contain passwords or private details.

The verifier, judge and base evals stay in this folder and work in every linked project. To add evals later, type `/add-eval <what to check>` in Claude Code, or run `python D:\Projects\Multi-agent\tools\add_evals.py` in the project folder.

## Tune the budgets
Nicknames are set by `nickname` and `name` in `agents.json`, and are used in status, warnings and reports. Edit `daily_budget` (tokens per day) in `agents.json`. Your subscriptions don't tell scripts how close you are to their limits, so these numbers are **estimates**:

- If you hit the real limit before the 90% warning, lower the budget.
- If you get warnings but still have plenty of real usage left, raise it.

`warn_at` sets the threshold (default `0.9`). `reset_time` (local `HH:MM`, default `00:00`) is when the counts reset to zero each day. Set it to the time your real limits reset.

## How usage is counted
- **Claude agents, including the orchestrator:** the Stop and SubagentStop hooks read the transcripts Claude Code writes and add up each message's real token counts, grouped by the model that ran. Background subagents are counted once they finish.
- **GPT agents:** `run_codex.py` reads `turn.completed.usage` from `codex exec --json`.
- **Cached input** counts at 10%.

Data is kept in `state/` (not committed): `usage.json`, `tasks.json`, `alerts.log`, and GPT output in `out/`.

## Files
- `agents.json`: agents, roles, budgets
- `tools/ma.py`: usage tracking, the 90% check, task board
- `tools/run_codex.py`: runs a GPT task through Codex CLI with the usage check
- `setup.bat`, `tools/init_project.py`: set up a project folder
- `templates/project/`: the folder structure new projects start with
- `tools/add_evals.py`, `evals/presets.json`: extra evals for one project
- `tools/hooks.py`: Claude Code hooks (block before start, count tokens from transcripts, log prompts, load past context)
- `.claude/settings.json`: connects the hooks
- `.claude/commands/agents-status.md`: the `/agents-status` command
- `CLAUDE.md`: the orchestrator's rules

## Known limits
- Usage is estimated, and use outside this repo (claude.ai, ChatGPT, other sessions) isn't counted.
- A subagent that is already running is not stopped. The check happens before each new task starts.
- Changes in Codex's JSON output can break token counting. If that happens, the tool falls back to estimates.
