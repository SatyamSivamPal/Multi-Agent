import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _env import StateTestCase
import add_evals
import evals

SCRIPT = Path(__file__).resolve().parent.parent / "tools" / "init_project.py"


class SetupTests(StateTestCase):
    def setUp(self):
        super().setUp()
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.proj = Path(t.name) / "my app"

    def setup_project(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), str(self.proj), *args],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)

    def ask(self, *answers):
        it = iter(answers)
        return lambda _prompt: next(it)

    def test_every_preset_is_valid(self):
        self.proj.mkdir()
        added = add_evals.save(self.proj, add_evals.presets())
        self.assertEqual(len(added), len(add_evals.presets()))
        evals.load(self.proj)

    def test_new_project_and_rerun(self):
        r = self.setup_project("--evals", "api-speed,data-privacy", "--no-git")
        self.assertEqual(r.returncode, 0, r.stderr)
        cfg = evals.load(self.proj)
        self.assertIn("api-speed", [e["id"] for e in cfg["scored"]])
        self.assertIn("data-privacy", [e["id"] for e in cfg["gates"]])
        (self.proj / "docs" / "requirements.md").write_text("mine", encoding="utf-8")
        files = {f: f.read_bytes() for f in self.proj.rglob("*") if f.is_file()}
        self.assertEqual(self.setup_project("--evals", "api-speed", "--no-git").returncode, 0)
        self.assertEqual(files, {f: f.read_bytes() for f in self.proj.rglob("*") if f.is_file()})

    def test_new_project_gets_neutral_structure(self):
        r = self.setup_project("--no-git")
        self.assertEqual(r.returncode, 0, r.stderr)
        for f in ("README.md", "docs/requirements.md", "docs/notes/README.md", "docs/architecture.md",
                  "docs/plan.md", "docs/design.md", ".claude/commands/start-project.md",
                  "context/progress.md", "src/.gitkeep", "tests/.gitkeep", "scripts/.gitkeep"):
            self.assertTrue((self.proj / f).is_file(), f)
        self.assertIn("# my app", (self.proj / "README.md").read_text(encoding="utf-8"))
        self.assertFalse((self.proj / "package.json").exists())
        self.assertIn("context/prompts.md", (self.proj / ".gitignore").read_text(encoding="utf-8").splitlines())
        hooks = json.loads((self.proj / ".claude" / "settings.json").read_text(encoding="utf-8"))["hooks"]
        self.assertIn("UserPromptSubmit", hooks)
        self.assertIn("SessionStart", hooks)

    def test_existing_project_keeps_its_layout(self):
        self.proj.mkdir()
        (self.proj / "pom.xml").write_text("<project/>", encoding="utf-8")
        self.assertEqual(self.setup_project("--no-git").returncode, 0)
        self.assertTrue((self.proj / "context" / "progress.md").is_file())
        for x in ("src", "tests", "scripts", "README.md", ".editorconfig"):
            self.assertFalse((self.proj / x).exists(), x)
        self.assertNotIn("build/", (self.proj / ".gitignore").read_text(encoding="utf-8").splitlines())

    def test_unknown_eval_creates_nothing(self):
        self.assertNotEqual(self.setup_project("--evals", "nope").returncode, 0)
        self.assertFalse(self.proj.exists())

    def test_menu_presets_and_custom(self):
        self.proj.mkdir()
        added = add_evals.menu(self.proj, self.ask(
            "99", "1", "Works offline", "App opens with no network", "n", "3",
            "Hindi text", "All screens have Hindi text", "y", ""))
        self.assertEqual(len(added), 3)
        data = json.loads((self.proj / ".claude" / "evals.json").read_text(encoding="utf-8"))
        self.assertEqual(data["add"][1]["weight"], 3)
        self.assertEqual(data["add_gates"][0]["id"], "hindi-text")

    def test_menu_none_writes_nothing(self):
        self.proj.mkdir()
        self.assertEqual(add_evals.menu(self.proj, self.ask("", "")), [])
        self.assertFalse((self.proj / ".claude").exists())

    def test_keeps_other_keys_and_skips_duplicates(self):
        f = self.proj / ".claude" / "evals.json"
        f.parent.mkdir(parents=True)
        f.write_text('{"pass_score": 9, "disable": ["docs"]}', encoding="utf-8")
        self.assertEqual(add_evals.save(self.proj, add_evals.pick(["seo", "seo"])), ["SEO"])
        self.assertEqual(json.loads(f.read_text(encoding="utf-8"))["pass_score"], 9)


if __name__ == "__main__":
    unittest.main()
