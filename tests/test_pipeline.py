import contextlib
import io
import unittest

from _env import StateTestCase
import pipeline


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = pipeline.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class PipelineTests(StateTestCase):
    def test_start_assigns_coders_in_order(self):
        code, out, _ = run("start", "t", "--parts", "auth routes,db models,tests")
        self.assertEqual(code, 0)
        self.assertIn("split into 3 parts", out)
        parts = pipeline._load()["tasks"]["t"]["parts"]
        self.assertEqual([p["coder"] for p in parts], ["coder-1", "coder-2", "coder-3"])

    def test_line_format_and_ascii(self):
        run("start", "t", "--parts", "a")
        _, out, _ = run("log", "VERIFY", "t", "pass \u2713 12/12 checks")
        line = out.strip()
        self.assertRegex(line, r"^\d\d:\d\d:\d\d  VERIFY  t  pass \? 12/12 checks$")
        line.encode("ascii")
        self.assertNotIn("\033", line)

    def test_log_file_has_date_no_color(self):
        run("log", "PLAN", "t", "hello")
        text = (self.state / "pipeline.log").read_text(encoding="utf-8")
        self.assertRegex(text, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d  PLAN    t  hello\n$")

    def test_unknown_stage_rejected(self):
        code, _, err = run("log", "NOPE", "t", "x")
        self.assertEqual(code, 1)
        self.assertIn("unknown stage", err)
        self.assertFalse((self.state / "pipeline.log").exists())

    def test_retry_limit(self):
        run("start", "t", "--parts", "a")
        self.assertEqual(run("log", "RETRY", "t", "1/2")[0], 0)
        self.assertEqual(run("log", "RETRY", "t", "2/2")[0], 0)
        code, out, err = run("log", "RETRY", "t", "3/2")
        self.assertEqual(code, 4)
        self.assertEqual(out, "")
        self.assertEqual(len(err.strip().splitlines()), 1)
        self.assertEqual(pipeline._load()["tasks"]["t"]["retries"], 2)

    def test_part_status_and_show(self):
        run("start", "t", "--parts", "a,b")
        run("part", "t", "coder-1", "done")
        _, out, _ = run("part", "t", "coder-2", "running")
        self.assertIn("coder-2 started - b", out)
        run("log", "VERIFY", "t", "pass")
        _, out, _ = run("show", "t")
        self.assertEqual(out.strip(), "t  VERIFY  retries 0/2  parts: coder-1 done, coder-2 running")
        self.assertEqual(run("part", "t", "coder-1", "bogus")[0], 1)

    def test_running_part_moves_stage_to_code(self):
        run("start", "t", "--parts", "a")
        run("part", "t", "coder-1", "running")
        self.assertEqual(pipeline._load()["tasks"]["t"]["stage"], "CODE")
        run("log", "MERGE", "t", "merged")
        run("part", "t", "coder-1", "done")
        self.assertEqual(pipeline._load()["tasks"]["t"]["stage"], "MERGE")

    def test_show_all_hides_finished(self):
        run("start", "a", "--parts", "x")
        run("start", "b", "--parts", "y")
        run("log", "DONE", "b", "pass")
        _, out, _ = run("show")
        self.assertIn("a  PLAN", out)
        self.assertNotIn("b  DONE", out)
        self.assertIsNotNone(pipeline._load()["tasks"]["b"]["ended"])

    def test_tail(self):
        for i in range(5):
            run("log", "CODE", "t", f"m{i}")
        _, out, _ = run("tail", "-n", "2")
        self.assertEqual(len(out.strip().splitlines()), 2)
        self.assertIn("m4", out)

    def test_lesson_does_not_change_stage(self):
        run("log", "VERIFY", "t", "x")
        run("log", "LESSON", "t", "y")
        self.assertEqual(pipeline._load()["tasks"]["t"]["stage"], "VERIFY")


if __name__ == "__main__":
    unittest.main()
