#!/usr/bin/env python3
"""Add project-specific evals on top of the global base set.

  python tools/add_evals.py [PROJECT]                    choose from a menu (default: current folder)
  python tools/add_evals.py [PROJECT] --pick api-speed,data-privacy
  python tools/add_evals.py [PROJECT] --name "Works offline" --checks "..." [--weight 2 | --gate]
  python tools/add_evals.py --list                       show the ready-made evals

Writes <project>/.claude/evals.json. The base evals always apply and are not copied.
Exit codes: 0 ok, 1 invalid.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evals  # noqa: E402

PRESETS = Path(__file__).resolve().parent.parent / "evals" / "presets.json"
RUBRIC = "5 = fully met; 3 = partly met; 1 = not met."


def presets():
    """[(kind, entry)] where kind is the project-file key the entry belongs to."""
    d = json.loads(PRESETS.read_text(encoding="utf-8"))
    return [("add", e) for e in d["scored"]] + [("add_gates", e) for e in d["gates"]]


def custom(name, checks, weight=2, gate=False):
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug or not checks.strip():
        raise evals.EvalsError("an eval needs a name (letters or digits) and what to check")
    entry = {"id": slug, "name": name.strip(), "checks": checks.strip()}
    if gate:
        return "add_gates", entry
    return "add", {**entry, "weight": weight, "rubric": RUBRIC}


def save(project, chosen):
    """Add entries, skipping ids already active. Returns the names added; leaves the file as it was on error."""
    cfg = evals.load(project)
    f = Path(project) / ".claude" / "evals.json"
    before = f.read_text(encoding="utf-8") if f.is_file() else None
    data = json.loads(before) if before else {}
    taken = {e["id"] for e in cfg["gates"] + cfg["scored"]} | set(data.get("disable", []))
    added = []
    for kind, entry in chosen:
        if entry["id"] in taken:
            continue
        taken.add(entry["id"])
        data.setdefault(kind, []).append({k: v for k, v in entry.items() if k != "for"})
        added.append(entry["name"])
    if not added:
        return added
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    try:
        evals.load(project)
    except evals.EvalsError:
        if before is None:
            f.unlink()
        else:
            f.write_text(before, encoding="utf-8")
        raise
    return added


def pick(ids):
    by_id = {e["id"]: (k, e) for k, e in presets()}
    unknown = [i for i in ids if i not in by_id]
    if unknown:
        raise evals.EvalsError(f"unknown eval: {', '.join(unknown)} (see --list)")
    return [by_id[i] for i in ids]


def print_presets(items):
    for n, (kind, e) in enumerate(items, 1):
        rule = "must pass" if kind == "add_gates" else f"weight {e['weight']}"
        print(f"  {n}. {e['id']:<18} {rule:<10} {e['for']}")


def menu(project, ask=input):
    cfg = evals.load(project)
    print(f"\nEvals: {len(cfg['gates'])} must-pass and {len(cfg['scored'])} scored are active"
          f" (pass score {cfg['pass_score']}).")
    active = {e["id"] for e in cfg["gates"] + cfg["scored"]}
    items = [p for p in presets() if p[1]["id"] not in active]
    chosen = []
    if items:
        print("Extra evals you can add for this project:")
        print_presets(items)
        while True:
            raw = ask("Numbers to add, separated by commas (Enter = none): ").replace(",", " ").split()
            if all(r.isdecimal() and 1 <= int(r) <= len(items) for r in raw):
                chosen = [items[int(r) - 1] for r in raw]
                break
            print(f"  Please use numbers from 1 to {len(items)}.")
    while True:
        name = ask("Your own eval - name (Enter = done): ").strip()
        if not name:
            break
        checks = ask("  What should the judge check? ").strip()
        gate = ask("  Must it always pass? (y/N): ").strip().lower().startswith("y")
        weight = 2
        if not gate:
            w = ask("  Importance 1-3 (Enter = 2): ").strip()
            weight = int(w) if w in ("1", "2", "3") else 2
        try:
            chosen.append(custom(name, checks, weight, gate))
        except evals.EvalsError as e:
            print(f"  Not added: {e}")
    return save(project, chosen)


def main(argv=None):
    p = argparse.ArgumentParser(description="Add project-specific evals")
    p.add_argument("project", nargs="?", default=".")
    p.add_argument("--list", action="store_true")
    p.add_argument("--pick", help="comma separated ids from --list")
    p.add_argument("--name")
    p.add_argument("--checks")
    p.add_argument("--weight", type=int, choices=(1, 2, 3), default=2)
    p.add_argument("--gate", action="store_true", help="must pass, instead of scored")
    a = p.parse_args(argv)
    if a.list:
        print_presets(presets())
        return 0
    if bool(a.name) != bool(a.checks):
        p.error("--name and --checks go together")
    try:
        chosen = pick([i.strip() for i in a.pick.split(",") if i.strip()]) if a.pick else []
        if a.name:
            chosen.append(custom(a.name, a.checks, a.weight, a.gate))
        added = save(a.project, chosen) if chosen else menu(a.project)
    except evals.EvalsError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print("evals added: " + (", ".join(added) if added else "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
