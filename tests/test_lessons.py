import contextlib
import io
import unittest

from _env import StateTestCase
import lessons


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = lessons.main(list(argv))
    return code, out.getvalue()


class LessonTests(StateTestCase):
    def test_add_and_dedupe(self):
        a = lessons.add("p1", "coder-2", "Unvalidated JSON body crashed", "no schema", "validate", "api")
        b = lessons.add("p2", "coder-1", "  unvalidated   JSON BODY crashed ", fix="use a schema", tags="json")
        self.assertEqual(a["id"], b["id"])
        items = lessons.load()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["count"], 2)
        self.assertEqual(items[0]["fix"], "use a schema")
        self.assertEqual(items[0]["tags"], ["api", "json"])

    def test_add_logs_lesson_line(self):
        lessons.add("p", "coder-1", "boom", task="login-api")
        log = (self.state / "pipeline.log").read_text(encoding="utf-8")
        self.assertIn("LESSON  login-api  #1 x1 - boom", log)

    def test_find_orders_by_count_and_formats(self):
        lessons.add("p", "c", "Off by one in paging", fix="use <=", tags="paging")
        lessons.add("p", "c", "Unvalidated JSON body crashed the handler.", fix="Validate with a schema before use.", tags="api")
        for _ in range(2):
            lessons.add("p", "c", "Unvalidated JSON body crashed the handler.")
        out = lessons.render(lessons.find(text="json handler paging"))
        lines = out.splitlines()
        self.assertEqual(lines[0], "Lessons from past errors:")
        self.assertEqual(lines[1], "- [x3] Unvalidated JSON body crashed the handler. Fix: Validate with a schema before use.")
        self.assertTrue(lines[2].startswith("- [x1] Off by one"))

    def test_find_by_tags_and_limit_and_empty(self):
        lessons.add("p", "c", "e1", tags="db")
        lessons.add("p", "c", "e2", tags="db")
        self.assertEqual(len(lessons.find(tags="db", limit=1)), 1)
        code, out = run("find", "--text", "nothing matches")
        self.assertEqual((code, out), (0, ""))

    def test_text_matches_cause_case_insensitive(self):
        lessons.add("p", "c", "crash", cause="Missing NULL check")
        self.assertEqual(len(lessons.find(text="null")), 1)

    def test_remove_and_list(self):
        lessons.add("p", "c", "e1")
        self.assertTrue(lessons.remove(1))
        self.assertFalse(lessons.remove(1))
        self.assertEqual(run("list")[1], "")

    def test_cli_add(self):
        code, _ = run("add", "--project", "p", "--agent", "coder-3", "--error", "x", "--tags", "a,b")
        self.assertEqual(code, 0)
        self.assertEqual(lessons.load()[0]["tags"], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
