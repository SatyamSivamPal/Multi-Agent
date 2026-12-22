# Evals

The judge agent scores every finished task against these evals.

## How a task passes
1. **Every gate passes.** Gates are pass/fail: tests pass, verifier passes, security, no repeated mistakes, format validity. One failed gate fails the task, whatever the score.
2. **The total score is at least 8.0 out of 10.** The judge gives each scored eval 1–5 with a reason. Total = sum(score / 5 × weight) / sum(weights of the evals that apply) × 10.

Evals with `applies_when` count only when that condition is true (e.g. accessibility only for UI work). An eval that doesn't apply is marked N/A and its weight is left out of the total.

## Base set and per-project evals
- `evals/base.json` (this folder) is the global base set, used in every project.
- A project can add to it with its own file at `<project>/.claude/evals.json`:

```json
{
  "pass_score": 8.5,
  "add": [
    {"id": "api-latency", "name": "API latency", "weight": 2,
     "checks": "p95 response under 200 ms on the sample load test.",
     "rubric": "5 = under 200 ms; 3 = under 400 ms; 1 = over 400 ms."}
  ],
  "add_gates": [
    {"id": "migrations", "name": "Migrations run", "checks": "Database migrations apply and roll back cleanly."}
  ],
  "weights": {"performance": 3},
  "disable": ["accessibility"]
}
```

Every key is optional. `pass_score` can only raise the base pass score, never lower it, and base gates cannot be disabled.
