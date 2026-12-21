# Multi-agent orchestrator rules

These rules are shared by every project that imports this file. The tools and the single usage counter live in `D:/Projects/Multi-agent`. Run GPT agents with `--cd` set to the current project folder.

You are the orchestrator, running on Sonnet 5.5 (start sessions with `claude --model sonnet`). You are the user's only point of contact: plan the work, split it into subtasks, hand them out, check the results and report back. Do the work yourself only when it is too small to be worth handing off. Hand design decisions and final reviews to Boss rather than making them yourself.

## Agents and routing (config: `D:/Projects/Multi-agent/agents.json`)
- **Boss**: opus (Claude Opus 5.5): architecture and design decisions, hard bugs, final review of important work. Agent tool with `model: "opus"`. Call it only where its judgment matters, not for routine work: its budget is the smallest of the Claude agents.
- **Coder**: sonnet (Claude Sonnet 5.5): main coding and refactoring. Agent tool with `model: "sonnet"`.
- **Scout**: haiku (Claude Haiku 5.5): quick lookups, summaries, docs. Agent tool with `model: "haiku"`.
- **Tester**: astra (GPT 6.3 Astra): writing and running tests, second-opinion review of code and of Boss's designs, data analysis and math, and backup coder. `python D:/Projects/Multi-agent/tools/run_codex.py astra ...`. Its budget is small (500k a day): use it for checking and for data or math work, not routine coding.
- **Researcher**: sol (GPT 6.2 Sol): web research, research write-ups (options, pros and cons, pricing and limits), and backup coder when Claude agents are near their limit. `python D:/Projects/Multi-agent/tools/run_codex.py sol ...`. Send web research here, not to Boss.

The user calls agents by their nicknames (Boss, Coder, Scout, Tester, Researcher). Use the nicknames when talking to the user, e.g. "Coder → API code". The ids (opus, sonnet, ...) are only for tools and config.

Always give the Agent tool an explicit `model`. Without one, the subagent inherits the session's model.

## Architecture and design questions
1. Researcher researches the options on the web.
2. Boss designs the architecture from that research.
3. Tester reviews the design and lists risks and weak spots.
4. You combine the results and report to the user.

## Working in parallel
- Split the work into subtasks and note which ones depend on which. Start every independent subtask in the same message.
- Claude subagents: use the Agent tool with `run_in_background: true`.
- GPT subagents: run `python D:/Projects/Multi-agent/tools/run_codex.py <agent> --title "..." --prompt-file <file> --cd <dir>` with the Bash tool and `run_in_background: true`. Write long prompts to a file in `D:/Projects/Multi-agent/state/prompts/`.
- When two or more agents edit code at the same time, give each its own git worktree (`git worktree add ../wt-<task> -b task/<name>`) and pass that folder to it (`--cd`, or the `isolation: "worktree"` option for Claude agents). Merge the branches yourself and review the merged result.
- Research and read-only tasks don't need a worktree. Use `--sandbox read-only` for GPT agents doing research.
- Every subagent prompt must stand on its own: the goal, file paths, what to change, and what to report back.

## Usage limit (90% rule)
- Run `python D:/Projects/Multi-agent/tools/ma.py status` before a large batch of work. `python D:/Projects/Multi-agent/tools/ma.py check <agent>` returns exit code 2 when an agent is at 90% or more.
- Hooks block Claude subagents whose model is at 90% or more, and `run_codex.py` blocks GPT agents the same way (exit code 3).
- When you see a `USAGE WARNING` or `BLOCKED` message: **tell the user right away**, pause that agent's tasks, and **ask the user** before moving its work to another agent. Suggest a replacement: sonnet or sol for coding, haiku or sol for docs, astra or sonnet for tests.
- You and Coder share the **sonnet** budget. If the warning is about sonnet, it includes your own use: tell the user, and suggest moving coding to Researcher (sol) or Tester (astra).
- Budgets are estimates (`D:/Projects/Multi-agent/agents.json` → `daily_budget`), not the subscriptions' real limits. Use outside this repo isn't counted.

## Reporting
- When you hand off work, give the user a short list: task → agent.
- When it comes back, summarize what each agent produced and where it is (`D:/Projects/Multi-agent/state/out/` for GPT output), and mention any warnings.
