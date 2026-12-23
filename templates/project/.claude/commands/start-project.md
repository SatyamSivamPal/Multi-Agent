---
description: Start this project step by step - requirements, architecture and plan, design, build
argument-hint: your idea in a sentence or two (optional)
---
The user's idea, if given here: $ARGUMENTS

Read `CLAUDE.md`, `context/progress.md` and everything in `docs/` first. If progress shows that some steps are already approved, carry on from the next one. Otherwise start with step 1.

Stop after each step and wait for the user's approval.

## 1. Requirements
Interview the user about anything that would change what you build. Ask **one question at a time** and wait for the answer. Use simple words, and offer 2-4 options with your pick when the choices can be named. Skip whatever the docs already answer. Cover, where it matters: who it is for and the problem, the kind of project and language, must-have features, data and accounts, rules and limits, what is out of scope, and how the user will know it is done.

If the user says "you decide", choose, and record it as an assumption. When no open question would change the build, fill in `docs/requirements.md` with numbered requirements and testable acceptance criteria. Keep the user's own words in section 1.

With the finished requirements, suggest at most 3 extra evals that fit this project (see `.claude/commands/add-eval.md` for the ready-made list and how to add them). Add only the ones the user approves. The base evals always apply.

## 2. Architecture and plan
Fill in `docs/architecture.md` and `docs/plan.md`. For each big choice give 2 options, the trade-off and your pick. Every must-have requirement belongs to a phase, and every phase ends with something the user can try.

## 3. Design system
Only for projects with screens. Otherwise say it is skipped and go on to step 4.

Fill in section 1 of `docs/design.md`. Then use the `ui-ux-pro-max` skill to generate the design system for sections 2 to 6. If it is not installed, say so and use the `frontend-design` skill, or your own judgment without either. Show the palette, fonts and style with reasons. The accessibility rules in section 8 always win.

## 4. Build
Build one phase of `docs/plan.md` at a time, with tests, using the coding pipeline when the phase is big enough to split. Set up `src/` and `tests/` the standard way for the stack in the first phase, and write the check command (tests, plus lint and build if there are any) in `CLAUDE.md`. Run it and fix failures before calling a phase done. For screens, use only the design tokens, cover every state in section 7 of `docs/design.md`, and go through the checklist in section 9. Stop after each phase for approval.

## Rules
- No code before step 4.
- If something is unclear, ask. Do not guess.
- Do not build anything listed as out of scope.
- At the end of each step, say what you could not verify, and update `context/progress.md` with the step, whether it is approved, and what is next.
- These steps are the whole design process for this project. Do not run a separate brainstorming or planning skill on top.
