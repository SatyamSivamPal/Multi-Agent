#!/usr/bin/env python3
"""Run the verify agent (GPT-6.3 Astra) on a task and log the result.

  python tools/verify.py --project DIR --task NAME --spec FILE
                         [--parts "coder-1:auth routes,coder-2:db models"]
                         [--tags a,b] [--ports 8800-8809] [--note "extra context"]

Exit codes: 0 PASS, 1 FAIL, 2 usage error, 3 blocked by the usage guard.
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import lessons  # noqa: E402
import pipeline  # noqa: E402

AGENT = "astra"
SPEC_INLINE_LIMIT = 20 * 1024
DEFAULT_PORTS = "8800-8809"
PROXY_NOTE = ("This machine may have a system proxy. HTTP clients calling 127.0.0.1 must bypass it "
              "(in Python: urllib.request.build_opener(urllib.request.ProxyHandler({}))).")
_FINDING = re.compile(r"^\s*\d+\.\s*\[(critical|major|minor)\]", re.I | re.M)
_VERDICT = re.compile(r"^\s*VERDICT:\s*(PASS|FAIL)\b", re.I | re.M)
_OUTPUT = re.compile(r"output:\s*(.+?)\s*$", re.M)


def _words(task):
    return " ".join(w for w in re.split(r"[^A-Za-z0-9]+", task) if w)


def build_prompt(project, task, spec, parts=None, tags=None, ports=DEFAULT_PORTS, note=None):
    spec = Path(spec)
    instructions = (ROOT / "prompt" / "verifier.md").read_text(encoding="utf-8").rstrip()
    out = [instructions, "", "# Your task", "",
           f"Task: {task}",
           f"Project folder: {Path(project)}",
           f"Spec file: {spec}"]
    try:
        if spec.stat().st_size < SPEC_INLINE_LIMIT:
            out += ["", "Spec content:", "```", spec.read_text(encoding="utf-8").rstrip(), "```"]
    except OSError:
        pass
    out += ["", "Parts (who wrote what):"]
    if parts:
        out += [f"- {p.strip()}" for p in parts.split(",") if p.strip()]
    else:
        out.append("- one coder")
    out += ["",
            f"Ports: if you start a server, use ports {ports or DEFAULT_PORTS}.",
            "Work only inside the project folder and your scratch folder.",
            "Environment: " + PROXY_NOTE]
    if note:
        out += ["", f"Note: {note}"]
    block = lessons.render(lessons.find(tags=tags, text=_words(task)))
    out += ["", block or "Lessons from past errors: none."]
    return "\n".join(out) + "\n"


def parse_report(text):
    m = _VERDICT.search(text or "")
    counts = {"critical": 0, "major": 0, "minor": 0}
    findings = re.split(r"(?m)^\s*(?:SUSPECTED|CHECKS):", text or "")[0]  # count only the FINDINGS section
    for sev in _FINDING.findall(findings):
        counts[sev.lower()] += 1
    if not m:
        return {"verdict": "FAIL", "unreadable": True, **counts}
    verdict = m.group(1).upper()
    if counts["critical"] or counts["major"]:
        verdict = "FAIL"
    return {"verdict": verdict, "unreadable": False, **counts}


def _attempt(task):
    d = pipeline.state_dir() / "verify"
    return 1 + len(list(d.glob(f"{task}-*.md"))) if d.is_dir() else 1


def _log(task, msg):
    pipeline.log("VERIFY", task, msg)


def run(project, task, spec, parts=None, tags=None, ports=DEFAULT_PORTS, note=None):
    """Run the verify agent. Returns the exit code (0 PASS, 1 FAIL, 3 blocked)."""
    state = pipeline.state_dir()
    n = _attempt(task)
    prompt = build_prompt(project, task, spec, parts, tags, ports, note)
    pdir = state / "prompts"
    pdir.mkdir(parents=True, exist_ok=True)
    pfile = pdir / f"verify-{task}-{n}.md"
    pfile.write_text(prompt, encoding="utf-8")
    _log(task, f"started - attempt {n}")

    cmd = [sys.executable, str(HERE / "run_codex.py"), AGENT, "--title", f"verify {task}",
           "--prompt-file", str(pfile), "--cd", str(project), "--sandbox", "workspace-write"]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode == 3:
        print((proc.stdout or proc.stderr).strip())
        _log(task, "blocked - astra over budget")
        return 3

    report_text, src = "", None
    m = _OUTPUT.search(proc.stdout or "")
    if m and Path(m.group(1)).is_file():
        src = Path(m.group(1))
        report_text = src.read_text(encoding="utf-8", errors="replace")
    vdir = state / "verify"
    vdir.mkdir(parents=True, exist_ok=True)
    dest = vdir / f"{task}-{n}.md"
    if src:
        shutil.copyfile(src, dest)
    else:
        dest.write_text("", encoding="utf-8")

    r = parse_report(report_text)
    word = "pass" if r["verdict"] == "PASS" else "fail"
    msg = f"{word} - {r['critical']} critical, {r['major']} major, {r['minor']} minor"
    if r["unreadable"]:
        msg += " (report unreadable)"
    _log(task, msg)
    print(dest)
    return 0 if r["verdict"] == "PASS" else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run the verify agent on a task")
    ap.add_argument("--project", required=True)
    ap.add_argument("--task", required=True)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--parts")
    ap.add_argument("--tags")
    ap.add_argument("--ports", default=DEFAULT_PORTS)
    ap.add_argument("--note")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    if not Path(a.project).is_dir():
        print(f"error: project folder not found: {a.project}", file=sys.stderr)
        return 2
    if not Path(a.spec).is_file():
        print(f"error: spec file not found: {a.spec}", file=sys.stderr)
        return 2
    if not re.fullmatch(r"[\w.-]+", a.task):
        print("error: task name may only contain letters, digits, _ . -", file=sys.stderr)
        return 2
    return run(a.project, a.task, a.spec, a.parts, a.tags, a.ports, a.note)


if __name__ == "__main__":
    sys.exit(main())
