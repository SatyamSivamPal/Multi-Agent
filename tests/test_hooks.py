import json
import os
import subprocess
import sys
import unittest

from _env import StateTestCase
import hooks
import ma


class HooksModelTests(StateTestCase):
    def transcript(self, *models):
        p = self.state / "t.jsonl"
        with p.open("w", encoding="utf-8") as f:
            for i, m in enumerate(models):
                f.write(json.dumps({"type": "assistant", "message": {"id": str(i), "model": m}}) + "\n")
            f.write("not json\n")
        return str(p)

    def test_model_mapping(self):
        self.assertEqual(ma.model_to_agent("claude-fable-5-2"), "fable")
        self.assertEqual(ma.model_to_agent("claude-sonnet-5-5"), "sonnet")
        self.assertIsNone(ma.model_to_agent("gpt-x"))

    def test_session_agent_uses_latest_message(self):
        self.assertEqual(hooks.session_agent(self.transcript("claude-opus-5-5", "claude-sonnet-5-5")), "sonnet")
        self.assertEqual(hooks.session_agent(self.transcript("claude-sonnet-5-5", "claude-opus-5-5")), "opus")

    def test_fallback_default_is_sonnet(self):
        self.assertEqual(hooks.session_agent(None), "sonnet")
        self.assertEqual(hooks.session_agent(str(self.state / "missing.jsonl")), "sonnet")
        self.assertEqual(hooks.session_agent(self.transcript("mystery")), "sonnet")

    def test_subagent_agent(self):
        tp = self.transcript("claude-opus-5-5")
        self.assertEqual(hooks.subagent_agent({"model": "haiku"}, tp), "haiku")
        self.assertEqual(hooks.subagent_agent({}, tp), "opus")
        self.assertEqual(hooks.subagent_agent({"subagent_type": "fork", "model": "haiku"}, tp), "opus")
        self.assertEqual(hooks.subagent_agent({"model": "fable"}, tp), "fable")

    def test_config_has_fable_and_max_retries(self):
        cfg = ma.load_config()
        self.assertEqual(cfg["max_retries"], 2)
        self.assertEqual(cfg["agents"]["fable"]["daily_budget"], 600000)


class SessionMemoryTests(StateTestCase):
    def run_hook(self, mode, **data):
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.state)}
        r = subprocess.run([sys.executable, hooks.__file__, mode], env=env, capture_output=True,
                           input=json.dumps({"session_id": "abcdef123456", **data}, ensure_ascii=False).encode("utf-8"))
        self.assertEqual(r.returncode, 0)
        self.assertFalse((self.state / "hook-errors.log").exists())
        return r.stdout.decode("utf-8")

    def context(self):
        return json.loads(self.run_hook("start"))["hookSpecificOutput"]["additionalContext"]

    def test_prompts_reach_the_next_session(self):
        (self.state / "context").mkdir()
        (self.state / "context" / "progress.md").write_text("Login is done", encoding="utf-8")
        for i in range(12):
            self.assertEqual(self.run_hook("prompt", prompt=f"\u0928\u092e\u0938\u094d\u0924\u0947 task-{i}."), "")
        text = self.context()
        self.assertIn("Login is done", text)
        self.assertIn("\u0928\u092e\u0938\u094d\u0924\u0947 task-11.", text)
        self.assertNotIn("task-1.", text)  # only the last 10
        log = (self.state / "context" / "prompts.md").read_text(encoding="utf-8")
        self.assertIn("task-0.", log)

    def test_long_and_system_prompts(self):
        self.run_hook("prompt", prompt="<task-notification>x</task-notification>")
        self.assertFalse((self.state / "context").exists())
        self.run_hook("prompt", prompt="a" * 9000)
        self.assertLess(len(self.context()), 1000)

    def test_nothing_stored_says_nothing(self):
        self.assertEqual(self.run_hook("start"), "")


if __name__ == "__main__":
    unittest.main()
