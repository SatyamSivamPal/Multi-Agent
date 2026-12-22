import json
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


if __name__ == "__main__":
    unittest.main()
