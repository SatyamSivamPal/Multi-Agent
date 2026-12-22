import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from _env import StateTestCase
import evals

GATES = ["tests-pass", "verifier-pass", "security", "no-repeat-errors", "format-validity"]


def good_verdict(config=None, score_all=5):
    config = config or evals.load()
    v = {"task": "demo",
         "gates": {g["id"]: {"pass": True, "reason": "ok"} for g in config["gates"]},
         "scores": {s["id"]: {"score": score_all, "reason": "fine"} for s in config["scored"]}}
    for s in config["scored"]:
        if s.get("applies_when"):
            v["scores"][s["id"]] = {"score": None, "reason": "N/A"}
    return v


class EvalsCase(StateTestCase):
    def setUp(self):
        super().setUp()
        self._proj = tempfile.TemporaryDirectory()
        self.addCleanup(self._proj.cleanup)
        self.proj = Path(self._proj.name)

    def write_proj(self, data):
        (self.proj / ".claude").mkdir(exist_ok=True)
        (self.proj / ".claude" / "evals.json").write_text(json.dumps(data), encoding="utf-8")

    def load(self, data):
        self.write_proj(data)
        return evals.load(self.proj)

    def weight(self, cfg, i):
        return next(s["weight"] for s in cfg["scored"] if s["id"] == i)


class TestMerge(EvalsCase):
    def test_base_only(self):
        cfg = evals.load()
        self.assertEqual([g["id"] for g in cfg["gates"]], GATES)
        self.assertEqual(cfg["pass_score"], 8.0)
        self.assertEqual(evals.load(self.proj)["pass_score"], 8.0)  # no project file

    def test_pass_score_raise(self):
        self.assertEqual(self.load({"pass_score": 8.5})["pass_score"], 8.5)

    def test_pass_score_lower_ignored_with_warning(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            cfg = self.load({"pass_score": 6})
        self.assertEqual(cfg["pass_score"], 8.0)
        self.assertIn("ignored", err.getvalue())

    def test_gate_disable_refused(self):
        with self.assertRaises(evals.EvalsError) as c:
            self.load({"disable": ["security"]})
        self.assertIn("gates cannot be disabled", str(c.exception))

    def test_weights_override(self):
        self.assertEqual(self.weight(self.load({"weights": {"performance": 3}}), "performance"), 3)

    def test_unknown_ids_are_errors(self):
        for data in ({"weights": {"nope": 1}}, {"disable": ["nope"]}):
            with self.assertRaises(evals.EvalsError):
                self.load(data)

    def test_bad_weights(self):
        for w in (0, -1, "2", True):
            with self.assertRaises(evals.EvalsError):
                self.load({"weights": {"docs": w}})

    def test_add_eval_and_gate(self):
        cfg = self.load({"add": [{"id": "lat", "name": "Latency", "weight": 2, "checks": "c", "rubric": "r"}],
                         "add_gates": [{"id": "mig", "name": "Migrations", "checks": "c"}]})
        self.assertEqual(cfg["gates"][-1]["id"], "mig")
        self.assertEqual(self.weight(cfg, "lat"), 2)

    def test_add_collision(self):
        with self.assertRaises(evals.EvalsError):
            self.load({"add": [{"id": "docs", "name": "x", "weight": 1}]})
        with self.assertRaises(evals.EvalsError):
            self.load({"add_gates": [{"id": "security", "name": "x"}]})

    def test_add_nonpositive_weight(self):
        with self.assertRaises(evals.EvalsError):
            self.load({"add": [{"id": "x", "name": "x", "weight": 0}]})

    def test_disable_optional_eval(self):
        cfg = self.load({"disable": ["accessibility"]})
        self.assertNotIn("accessibility", [s["id"] for s in cfg["scored"]])

    def test_weight_on_added_eval(self):
        cfg = self.load({"add": [{"id": "lat", "name": "L", "weight": 2}], "weights": {"lat": 4}})
        self.assertEqual(self.weight(cfg, "lat"), 4)


class TestScore(EvalsCase):
    def test_perfect(self):
        r = evals.score(good_verdict(), evals.load())
        self.assertEqual(r["total"], 10.0)
        self.assertTrue(r["passed"])

    def test_worked_example(self):
        # Applicable weights: correctness 3, requirements 3, instruction 3, test-quality 3,
        # error-handling 2, code-quality 2, performance 1, docs 1 = 18.
        v = good_verdict()
        for k, s in {"correctness": 4, "requirements-coverage": 5, "instruction-following": 4,
                     "test-quality": 3, "error-handling": 5, "code-quality": 4,
                     "performance": 5, "docs": 3}.items():
            v["scores"][k]["score"] = s
        # num = 2.4 + 3 + 2.4 + 1.8 + 2 + 1.6 + 1 + 0.6 = 14.8; 14.8 / 18 * 10 = 8.22 -> 8.2
        r = evals.score(v, evals.load())
        self.assertEqual(r["total"], 8.2)
        self.assertTrue(r["passed"])
        self.assertEqual(r["lowest"][0]["id"], "test-quality")

    def test_na_excluded_from_weights(self):
        cfg = evals.load()
        v = good_verdict(cfg)
        v["scores"]["accessibility"] = {"score": 5, "reason": "ui"}
        v["scores"]["correctness"]["score"] = 1
        # applicable weight 18 + 2 = 20; num = 0.2*3 + (18-3) + 2
        num = 0.2 * 3 + 15 + 2
        self.assertEqual(evals.score(v, cfg)["total"], round(num / 20 * 10, 1))

    def test_low_score_fails(self):
        r = evals.score(good_verdict(score_all=3), evals.load())
        self.assertEqual(r["total"], 6.0)
        self.assertFalse(r["passed"])

    def test_gate_failure_overrides_high_score(self):
        v = good_verdict()
        v["gates"]["security"] = {"pass": False, "reason": "sql injection"}
        r = evals.score(v, evals.load())
        self.assertEqual(r["total"], 10.0)
        self.assertFalse(r["passed"])
        self.assertEqual(r["failed_gates"], ["security"])

    def test_exact_pass_score_passes(self):
        r = evals.score(good_verdict(score_all=4), evals.load())
        self.assertEqual(r["total"], 8.0)
        self.assertTrue(r["passed"])

    def test_missing_and_extra_ids(self):
        v = good_verdict()
        del v["scores"]["docs"]
        v["scores"]["bogus"] = {"score": 3}
        del v["gates"]["security"]
        text = " | ".join(evals.validate_verdict(v, evals.load()))
        self.assertIn("scores: missing docs", text)
        self.assertIn("scores: unknown bogus", text)
        self.assertIn("gates: missing security", text)
        with self.assertRaises(evals.EvalsError):
            evals.score(v, evals.load())

    def test_null_on_required_eval(self):
        v = good_verdict()
        v["scores"]["correctness"]["score"] = None
        errs = evals.validate_verdict(v, evals.load())
        self.assertTrue(any("correctness" in e and "N/A" in e for e in errs))

    def test_bad_score_values(self):
        for bad in (0, 6, 3.5, "4", True):
            v = good_verdict()
            v["scores"]["docs"]["score"] = bad
            self.assertTrue(evals.validate_verdict(v, evals.load()), bad)

    def test_bad_gate_pass_type(self):
        v = good_verdict()
        v["gates"]["tests-pass"]["pass"] = "yes"
        self.assertTrue(evals.validate_verdict(v, evals.load()))

    def test_non_object_verdict(self):
        self.assertTrue(evals.validate_verdict([], evals.load()))
        self.assertTrue(evals.validate_verdict({}, evals.load()))


class TestCli(EvalsCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = evals.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def verdict_file(self, v):
        p = self.proj / "verdict.json"
        p.write_text(json.dumps(v), encoding="utf-8")
        return str(p)

    def test_show_and_check(self):
        code, out, _ = self.run_cli("show")
        self.assertEqual(code, 0)
        self.assertIn("security", out)
        self.assertIn("PASS RULE", out)
        out.encode("ascii")
        self.assertEqual(self.run_cli("check")[:2], (0, "ok\n"))

    def test_check_reports_errors(self):
        self.write_proj({"disable": ["security"]})
        code, out, _ = self.run_cli("check", "--project", str(self.proj))
        self.assertEqual(code, 1)
        self.assertIn("security", out)

    def test_score_pass_logs(self):
        code, out, _ = self.run_cli("score", self.verdict_file(good_verdict()))
        self.assertEqual(code, 0)
        self.assertIn("PASS", out)
        log = (self.state / "pipeline.log").read_text(encoding="utf-8")
        self.assertIn("JUDGE", log)
        self.assertIn("demo  pass - 10.0/10", log)

    def test_score_fail_exit_1_and_log(self):
        v = good_verdict(score_all=3)
        v["gates"]["security"] = {"pass": False, "reason": "injection"}
        code, out, _ = self.run_cli("score", self.verdict_file(v), "--task", "other")
        self.assertEqual(code, 1)
        self.assertIn("failed gate  security: injection", out)
        log = (self.state / "pipeline.log").read_text(encoding="utf-8")
        self.assertIn("other  fail - 6.0/10, needs 8.0 - gates failed: security", log)

    def test_dry_run_same_summary_and_exit_but_no_log(self):
        for v, want in ((good_verdict(), 0), (good_verdict(score_all=3), 1)):
            f = self.verdict_file(v)
            real = self.run_cli("score", f)
            logged = (self.state / "pipeline.log").read_text(encoding="utf-8")
            self.assertIn("JUDGE", logged)
            (self.state / "pipeline.log").unlink()
            dry = self.run_cli("score", f, "--dry-run")
            self.assertEqual(dry[0], want)
            self.assertEqual(dry[0], real[0])
            self.assertEqual(real[1], dry[1] + "\n".join(  # real = dry summary + the echoed JUDGE line
                l for l in real[1].splitlines(True) if "JUDGE" in l))
            self.assertFalse((self.state / "pipeline.log").exists())

    def test_dry_run_invalid_still_exit_2(self):
        v = good_verdict()
        del v["scores"]["docs"]
        code, _, err = self.run_cli("score", self.verdict_file(v), "--dry-run")
        self.assertEqual(code, 2)
        self.assertIn("missing docs", err)

    def test_score_invalid_exit_2(self):
        v = good_verdict()
        del v["scores"]["docs"]
        code, _, err = self.run_cli("score", self.verdict_file(v))
        self.assertEqual(code, 2)
        self.assertIn("missing docs", err)
        self.assertFalse((self.state / "pipeline.log").exists())

    def test_score_unreadable_or_bad_json_exit_2(self):
        self.assertEqual(self.run_cli("score", str(self.proj / "nope.json"))[0], 2)
        (self.proj / "bad.json").write_text("{", encoding="utf-8")
        self.assertEqual(self.run_cli("score", str(self.proj / "bad.json"))[0], 2)

    def test_score_with_bad_project_config_exit_2(self):
        self.write_proj({"disable": ["security"]})
        code, _, _ = self.run_cli("score", self.verdict_file(good_verdict()), "--project", str(self.proj))
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
