"""Hooks that must not stop the run on a malformed input: tester_guard with a limit that is not a number, and capture_return with a
review verdict whose fix id or hash is a list or an object.

Run from the skill folder:  python -m unittest discover -s tests -p test_hook_robustness.py
"""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))


class TesterLimitsFromTheEnvironment(unittest.TestCase):
    LAUNCH = "cd /tmp/s/playwright && APP_URL=http://localhost/App/ node drive.js"

    def go(self, root, **env):
        evt = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": self.LAUNCH}, "session_id": "S1",
               "agent_id": "a1", "agent_type": "t2r-runtime-tester"}
        r = subprocess.run([sys.executable, str(SCRIPTS / "tester_guard.py")], input=json.dumps(evt), capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(root), **env})
        return r.returncode, r.stderr

    def test_a_limit_that_is_not_a_number_falls_back_to_the_default(self):
        with tempfile.TemporaryDirectory() as d:
            run = run_of(Path(d))
            run.mkdir()
            (run / "module.json").write_text(json.dumps({"key": "k", "name": "App", "active": True, "session": "S1"}))
            bad = {"T2R_TESTER_MAX_LAUNCHES": "ten", "T2R_TESTER_BUDGET_MIN": "35 min"}
            rc, err = self.go(d, **bad)
            self.assertEqual(rc, 0, err)                      # before: a ValueError at import, exit 1, which hook.sh turns into a block
            self.assertEqual(json.loads((run / "tester-runs.json").read_text())["a1"]["launches"], 1)   # the guard still counts
            for _ in range(9):
                self.go(d, **bad)
            self.assertEqual(self.go(d, **bad)[0], 2)        # the default limit of 10 holds

    def test_the_parser(self):
        import tester_guard
        old = dict(os.environ)
        try:
            for raw, want in (("4", 4), ("", 10), ("x", 10), ("-3", 10), ("0", 10), ("2.5", 10)):
                os.environ["T2R_X"] = raw
                self.assertEqual(tester_guard._env_number("T2R_X", int, 10), want, raw)
            os.environ["T2R_X"] = "12.5"
            self.assertEqual(tester_guard._env_number("T2R_X", float, 35.0), 12.5)
        finally:
            os.environ.clear()
            os.environ.update(old)


class ReviewVerdictsOfTheWrongShape(unittest.TestCase):
    def test_a_fix_or_sha256_that_is_not_a_string_is_skipped(self):
        import capture_return
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            (run / "packet-review-logic.json").write_text(json.dumps({"solutions": [
                {"fix": "F1", "sha256": "a" * 64}, {"fix": ["F2"], "sha256": "b" * 64}, {"fix": "F3", "sha256": {"x": 1}}]}))
            obj = {"role": "review-logic", "reviews": [
                {"fix": ["F1"], "verdict": "accept"}, {"fix": {"id": "F1"}, "verdict": "accept"},
                {"fix": "F1", "sha256": ["a" * 64], "verdict": "accept"}, {"fix": "F1", "sha256": {"h": 1}, "verdict": "accept"},
                {"fix": "F1", "verdict": "accept"}, "not a verdict"]}
            capture_return.resolve_review_hashes(run, obj)    # before: TypeError (unhashable), and the return was lost
            r = obj["reviews"]
            self.assertNotIn("sha256From", r[0]); self.assertNotIn("sha256From", r[1])
            self.assertEqual(r[2]["sha256"], ["a" * 64]); self.assertEqual(r[3]["sha256"], {"h": 1})   # left for check-analyst to refuse
            self.assertEqual((r[4]["sha256"], r[4]["sha256From"]), ("a" * 64, "fix"))                 # a well-formed one still resolves


if __name__ == "__main__":
    unittest.main()
