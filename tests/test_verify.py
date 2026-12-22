import subprocess
import unittest
from pathlib import Path
from unittest import mock

from _env import StateTestCase
import lessons
import pipeline
import verify

PASS = "VERDICT: PASS\nSUMMARY: 5 checks, 5 passed, 0 failed, 0 n/a\n\nFINDINGS:\n1. [minor] typo\n2. [minor] wording\n\nSUSPECTED: none\n"
FAIL = ("VERDICT: FAIL\n\nFINDINGS:\n1. [critical] sql injection\n2. [major] no 404\n3. [major] bad limit\n"
        "4. [major] crash\n5. [minor] msg\n\nSUSPECTED:\n- 1. [minor] not counted? (it is, by format)\n")


class Fake:
    """Replaces subprocess.run: pretends to be run_codex.py."""
    def __init__(self, test, report=None, rc=0, stdout=None):
        self.test, self.report, self.rc, self.stdout, self.cmds = test, report, rc, stdout, []

    def __call__(self, cmd, **kw):
        self.cmds.append(cmd)
        out = self.stdout
        if out is None:
            f = self.test.state / f"codex-out-{len(self.cmds)}.md"
            f.write_text(self.report or "", encoding="utf-8")
            out = f"task #1 [astra] done; 10 tokens; output: {f}\n"
        return subprocess.CompletedProcess(cmd, self.rc, out, "")


class VerifyTests(StateTestCase):
    def setUp(self):
        super().setUp()
        self.proj = self.state / "proj"
        self.proj.mkdir()
        self.spec = self.state / "spec.md"
        self.spec.write_text("Build GET /ping returning pong", encoding="utf-8")

    def prompt(self, **kw):
        return verify.build_prompt(self.proj, "ping-api", self.spec, **kw)

    def test_prompt_contents(self):
        p = self.prompt(parts="coder-1:auth routes,coder-2:db models", ports="9000-9005", note="be quick")
        self.assertIn("# Verify agent", p)
        self.assertIn("# Your task", p)
        self.assertIn(str(self.proj), p)
        self.assertIn("Build GET /ping returning pong", p)
        self.assertIn("coder-1:auth routes", p)
        self.assertIn("coder-2:db models", p)
        self.assertIn("9000-9005", p)
        self.assertIn("ProxyHandler({})", p)
        self.assertIn("only inside the project folder and your scratch folder", p)
        self.assertIn("be quick", p)

    def test_defaults(self):
        p = self.prompt()
        self.assertIn("one coder", p)
        self.assertIn("8800-8809", p)
        self.assertIn("Lessons from past errors: none.", p)

    def test_big_spec_not_inlined(self):
        self.spec.write_text("x" * 30000, encoding="utf-8")
        p = self.prompt()
        self.assertIn(str(self.spec), p)
        self.assertNotIn("x" * 100, p)

    def test_lessons_included(self):
        lessons.add("p", "coder-1", "ping endpoint returned 500", fix="check None", tags="http")
        p = self.prompt(tags="http")
        self.assertIn("Lessons from past errors:", p)
        self.assertIn("ping endpoint returned 500", p)
        self.assertNotIn("errors: none", p)
        self.assertIn("ping endpoint returned 500", self.prompt())  # matched via task-name words

    def test_parse_pass(self):
        r = verify.parse_report(PASS)
        self.assertEqual((r["verdict"], r["critical"], r["major"], r["minor"]), ("PASS", 0, 0, 2))

    def test_parse_fail(self):
        r = verify.parse_report(FAIL)
        self.assertEqual((r["verdict"], r["critical"], r["major"]), ("FAIL", 1, 3))

    def test_parse_malformed(self):
        for text in ("", "all good!", "FINDINGS: none"):
            r = verify.parse_report(text)
            self.assertEqual(r["verdict"], "FAIL")
            self.assertTrue(r["unreadable"])

    def test_pass_with_major_is_fail(self):
        self.assertEqual(verify.parse_report("VERDICT: PASS\n1. [major] x\n")["verdict"], "FAIL")

    def go(self, fake):
        with mock.patch.object(verify.subprocess, "run", fake):
            return verify.run(self.proj, "ping-api", self.spec)

    def log(self):
        return (self.state / "pipeline.log").read_text(encoding="utf-8")

    def test_run_pass(self):
        fake = Fake(self, PASS)
        self.assertEqual(self.go(fake), 0)
        cmd = fake.cmds[0]
        self.assertIn("astra", cmd)
        self.assertEqual(cmd[cmd.index("--title") + 1], "verify ping-api")
        self.assertEqual(cmd[cmd.index("--sandbox") + 1], "workspace-write")
        self.assertEqual(cmd[cmd.index("--cd") + 1], str(self.proj))
        self.assertTrue((self.state / "prompts" / "verify-ping-api-1.md").is_file())
        self.assertEqual((self.state / "verify" / "ping-api-1.md").read_text(encoding="utf-8"), PASS)
        self.assertIn("started - attempt 1", self.log())
        self.assertIn("pass - 0 critical, 0 major, 2 minor", self.log())

    def test_run_fail_and_attempt_numbering(self):
        self.assertEqual(self.go(Fake(self, FAIL)), 1)
        self.assertIn("fail - 1 critical, 3 major, 1 minor", self.log())
        self.assertEqual(self.go(Fake(self, PASS)), 0)
        self.assertTrue((self.state / "verify" / "ping-api-2.md").is_file())
        self.assertTrue((self.state / "prompts" / "verify-ping-api-2.md").is_file())
        self.assertIn("attempt 2", self.log())

    def test_run_unreadable(self):
        self.assertEqual(self.go(Fake(self, "garbage")), 1)
        self.assertIn("unreadable", self.log())

    def test_run_blocked(self):
        fake = Fake(self, rc=3, stdout="BLOCKED: astra at 95%\n")
        self.assertEqual(self.go(fake), 3)
        self.assertIn("blocked - astra over budget", self.log())
        self.assertFalse((self.state / "verify").exists())

    def test_main_usage_errors(self):
        self.assertEqual(verify.main(["--project", str(self.proj)]), 2)
        self.assertEqual(verify.main(["--project", "nope", "--task", "t", "--spec", str(self.spec)]), 2)
        self.assertEqual(verify.main(["--project", str(self.proj), "--task", "t", "--spec", "nope"]), 2)


if __name__ == "__main__":
    unittest.main()
