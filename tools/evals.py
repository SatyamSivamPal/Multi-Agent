#!/usr/bin/env python3
"""Eval config merging and scoring for the judge pipeline.

The judge agent writes a JSON verdict; this tool validates it and does the math.

Usage:
  python tools/evals.py show  [--project DIR]
  python tools/evals.py check [--project DIR]
  python tools/evals.py score <verdict.json> [--project DIR] [--task NAME] [--dry-run]
    exit 0 = pass, 1 = fail, 2 = invalid verdict or config
    --dry-run: same output and exit codes, but no JUDGE line in the pipeline log

Config: evals/base.json (setup folder) plus optional <project>/.claude/evals.json.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pipeline  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BASE_FILE = ROOT / "evals" / "base.json"
PROJECT_KEYS = {"pass_score", "add", "add_gates", "weights", "disable"}


class EvalsError(Exception):
    """Invalid config or verdict. .errors holds every problem found."""

    def __init__(self, errors):
        self.errors = [errors] if isinstance(errors, str) else list(errors)
        super().__init__("; ".join(self.errors))


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _read_json(path, what):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as e:
        raise EvalsError(f"cannot read {what} ({path}): {e.strerror or e}")
    except ValueError as e:
        raise EvalsError(f"{what} is not valid JSON ({path}): {e}")


def _check_entries(entries, kind, errors, need_weight):
    seen = set()
    for i, e in enumerate(entries):
        if not isinstance(e, dict) or not isinstance(e.get("id"), str) or not e["id"]:
            errors.append(f"{kind} #{i + 1}: needs a string 'id'")
            continue
        if e["id"] in seen:
            errors.append(f"{kind} '{e['id']}': duplicate id")
        seen.add(e["id"])
        if not e.get("name"):
            errors.append(f"{kind} '{e['id']}': missing 'name'")
        if need_weight and not (_is_num(e.get("weight")) and e["weight"] > 0):
            errors.append(f"{kind} '{e['id']}': weight must be a positive number")


def load(project_dir=None):
    """Return the merged config: {"gates": [...], "scored": [...], "pass_score": float}."""
    base = _read_json(BASE_FILE, "base evals")
    gates = [dict(g) for g in base.get("gates", [])]
    scored = [dict(s) for s in base.get("scored", [])]
    pass_score = base.get("pass_score", 8.0)
    errors = []
    _check_entries(gates, "base gate", errors, False)
    _check_entries(scored, "base eval", errors, True)
    if not _is_num(pass_score):
        errors.append("base pass_score must be a number")
    if errors:
        raise EvalsError(errors)
    base_gate_ids = {g["id"] for g in gates}

    proj = None
    if project_dir:
        f = Path(project_dir) / ".claude" / "evals.json"
        if f.is_file():
            proj = _read_json(f, "project evals")
            if not isinstance(proj, dict):
                raise EvalsError("project evals.json must be a JSON object")
    if proj is None:
        return {"gates": gates, "scored": scored, "pass_score": float(pass_score)}

    for k in sorted(set(proj) - PROJECT_KEYS):
        errors.append(f"project evals.json: unknown key '{k}'")

    if "pass_score" in proj:
        ps = proj["pass_score"]
        if not _is_num(ps):
            errors.append("pass_score must be a number")
        elif ps < pass_score:
            print(f"warning: project pass_score {ps} is below the base {pass_score}; ignored",
                  file=sys.stderr)
        else:
            pass_score = ps

    new_gates = proj.get("add_gates", [])
    new_scored = proj.get("add", [])
    if not isinstance(new_gates, list) or not isinstance(new_scored, list):
        raise EvalsError(errors + ["'add' and 'add_gates' must be lists"])
    _check_entries(new_gates, "added gate", errors, False)
    _check_entries(new_scored, "added eval", errors, True)
    taken = {e["id"] for e in gates + scored}
    for e in new_gates + new_scored:
        if isinstance(e, dict) and e.get("id") in taken:
            errors.append(f"added id '{e['id']}' collides with an existing id")
        elif isinstance(e, dict) and isinstance(e.get("id"), str):
            taken.add(e["id"])
    gates += [dict(g) for g in new_gates if isinstance(g, dict)]
    scored += [dict(s) for s in new_scored if isinstance(s, dict)]
    scored_ids = {s["id"] for s in scored if "id" in s}

    weights = proj.get("weights", {})
    if not isinstance(weights, dict):
        errors.append("'weights' must be an object of id: weight")
        weights = {}
    for k, w in weights.items():
        if k not in scored_ids:
            errors.append(f"weights: unknown eval id '{k}'")
        elif not (_is_num(w) and w > 0):
            errors.append(f"weights: '{k}' must be a positive number")
    for s in scored:
        if s.get("id") in weights and _is_num(weights[s["id"]]) and weights[s["id"]] > 0:
            s["weight"] = weights[s["id"]]

    disable = proj.get("disable", [])
    if not isinstance(disable, list):
        errors.append("'disable' must be a list of ids")
        disable = []
    for k in disable:
        if k in {g["id"] for g in gates}:
            errors.append(f"disable: '{k}' is a gate; gates cannot be disabled")
        elif k not in scored_ids:
            errors.append(f"disable: unknown eval id '{k}'")
    scored = [s for s in scored if s.get("id") not in disable]
    if not scored and not errors:
        errors.append("no scored evals left after 'disable'")
    if errors:
        raise EvalsError(errors)
    return {"gates": gates, "scored": scored, "pass_score": float(pass_score)}


def validate_verdict(verdict, config):
    """Return a list of error strings (empty when the verdict is valid)."""
    if not isinstance(verdict, dict):
        return ["verdict must be a JSON object"]
    errors = []
    gates = verdict.get("gates")
    scores = verdict.get("scores")
    if not isinstance(gates, dict):
        errors.append("'gates' must be an object of id: {pass, reason}")
        gates = {}
    if not isinstance(scores, dict):
        errors.append("'scores' must be an object of id: {score, reason}")
        scores = {}
    gate_ids = [g["id"] for g in config["gates"]]
    eval_ids = [s["id"] for s in config["scored"]]
    for label, want, got in (("gates", gate_ids, gates), ("scores", eval_ids, scores)):
        missing = [i for i in want if i not in got]
        extra = [i for i in got if i not in want]
        if missing:
            errors.append(f"{label}: missing {', '.join(missing)}")
        if extra:
            errors.append(f"{label}: unknown {', '.join(extra)}")
    for i in gate_ids:
        if i in gates and not (isinstance(gates[i], dict) and isinstance(gates[i].get("pass"), bool)):
            errors.append(f"gates.{i}: 'pass' must be true or false")
    for s in config["scored"]:
        i = s["id"]
        if i not in scores:
            continue
        v = scores[i]
        sc = v.get("score") if isinstance(v, dict) else None
        if not isinstance(v, dict) or "score" not in v:
            errors.append(f"scores.{i}: needs a 'score' field")
        elif sc is None:
            if not s.get("applies_when"):
                errors.append(f"scores.{i}: null (N/A) is not allowed; this eval always applies")
        elif isinstance(sc, bool) or not isinstance(sc, int) or not 1 <= sc <= 5:
            errors.append(f"scores.{i}: score must be an integer 1-5 or null, got {sc!r}")
    return errors


def score(verdict, config):
    """Validate and compute. Returns a result dict; raises EvalsError on an invalid verdict."""
    errors = validate_verdict(verdict, config)
    if errors:
        raise EvalsError(errors)
    num = den = 0.0
    rows = []
    for s in config["scored"]:
        v = verdict["scores"][s["id"]]
        if v["score"] is None:
            continue
        num += v["score"] / 5 * s["weight"]
        den += s["weight"]
        rows.append({"id": s["id"], "score": v["score"], "reason": str(v.get("reason") or "")})
    if den == 0:
        raise EvalsError("every scored eval is N/A; nothing to score")
    total = round(num / den * 10, 1)
    failed = [g["id"] for g in config["gates"] if not verdict["gates"][g["id"]]["pass"]]
    reasons = {g: str(verdict["gates"][g].get("reason") or "") for g in failed}
    lowest = sorted(rows, key=lambda r: r["score"])[:3]  # stable: ties keep config order
    return {"total": total, "pass_score": config["pass_score"], "failed_gates": failed,
            "gate_reasons": reasons, "lowest": lowest,
            "passed": not failed and total >= config["pass_score"]}


def _ascii(t):
    return str(t).encode("ascii", "replace").decode("ascii")


def render_show(config):
    out = ["GATES (all must pass)"]
    for g in config["gates"]:
        out.append(f"- {g['id']} | {g.get('name', '')}: {g.get('checks', '')}")
    out += ["", "SCORED (1-5 each; null = N/A only where applies_when is set)"]
    for s in config["scored"]:
        when = f" | applies when: {s['applies_when']}" if s.get("applies_when") else ""
        out.append(f"- {s['id']} | {s.get('name', '')} | weight {s['weight']:g}{when}")
        out.append(f"    checks: {s.get('checks', '')}")
        out.append(f"    rubric: {s.get('rubric', '')}")
    out += ["", f"PASS RULE: every gate passes AND total >= {config['pass_score']:.1f}/10.",
            "total = sum(score/5 * weight) / sum(weight of applicable evals) * 10"]
    return _ascii("\n".join(out))


def render_result(r):
    ps = r["pass_score"]
    lines = [f"{'PASS' if r['passed'] else 'FAIL'}  total {r['total']:.1f}/10 (needs {ps:.1f})"]
    if r["failed_gates"]:
        for g in r["failed_gates"]:
            why = f": {r['gate_reasons'][g]}" if r["gate_reasons"][g] else ""
            lines.append(f"failed gate  {g}{why}")
    else:
        lines.append("gates: all passed")
    lines.append("lowest scores:")
    for row in r["lowest"]:
        why = f" - {row['reason']}" if row["reason"] else ""
        lines.append(f"  {row['id']} {row['score']}/5{why}")
    return _ascii("\n".join(lines))


def log_line(r):
    if r["passed"]:
        return f"pass - {r['total']:.1f}/10"
    msg = f"fail - {r['total']:.1f}/10"
    if r["total"] < r["pass_score"]:
        msg += f", needs {r['pass_score']:.1f}"
    if r["failed_gates"]:
        msg += f" - gates failed: {', '.join(r['failed_gates'])}"
    return msg


def main(argv=None):
    ap = argparse.ArgumentParser(description="Eval config merging and scoring")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("show", "check", "score"):
        p = sub.add_parser(name)
        if name == "score":
            p.add_argument("verdict")
            p.add_argument("--task")
            p.add_argument("--dry-run", action="store_true",
                           help="validate and compute, but do not write the JUDGE log line")
        p.add_argument("--project")
    a = ap.parse_args(argv)
    try:
        config = load(a.project)
        if a.cmd == "show":
            print(render_show(config))
            return 0
        if a.cmd == "check":
            print("ok")
            return 0
        verdict = _read_json(a.verdict, "verdict")
        result = score(verdict, config)
    except EvalsError as e:
        if a.cmd == "check":
            print("errors:")
            print("\n".join(f"- {_ascii(x)}" for x in e.errors))
        else:
            print("error: " + "\n".join(_ascii(x) for x in e.errors), file=sys.stderr)
        return 1 if a.cmd == "check" else 2
    print(render_result(result))
    if not a.dry_run:
        task = a.task or (verdict.get("task") if isinstance(verdict.get("task"), str) else "") or "unknown"
        try:
            pipeline.log("JUDGE", task, log_line(result))
        except pipeline.PipelineError as e:
            print(f"warning: could not log: {e}", file=sys.stderr)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
