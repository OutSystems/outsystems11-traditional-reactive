"""Tests for the data mode (`runtime-mode`, tester-data.json): own unless the user's own words ask otherwise, who can write it, and what the
apply guard, check-runtime and drive.js do with each mode (own / readonly / none).

Run from the skill folder:  python -m unittest discover -s tests
"""
import json, os, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SCRIPTS))
from test_run_rules import GUARD, TOOL, Project, apply_evt, py, tool  # noqa: E402
from test_t2r_tools import STUB_PLAYWRIGHT, run as run_tool  # noqa: E402
from test_scale_down import MECH  # noqa: E402
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)

class RuntimeMode(Project):
    def setUp(self):
        super().setUp()
        self.home = self.root / "home"

    def mode(self, *args):
        r = subprocess.run([sys.executable, str(TOOL), "runtime-mode", "--run-dir", str(self.run_), *args], capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root), "HOME": str(self.home), "USERPROFILE": str(self.home)})
        try:
            body = json.loads(r.stdout) if r.stdout.strip() else None
        except ValueError:
            body = r.stdout
        return r.returncode, body, r.stderr.strip()

    def typed(self, text):
        """A prompt the user typed, in a session transcript the run knows."""
        t = self.home / ".claude" / "projects" / "-p" / "S1.jsonl"
        t.parent.mkdir(parents=True, exist_ok=True)
        with open(t, "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "origin": {"kind": "human"}, "promptSource": "typed",
                                "message": {"role": "user", "content": text}}) + "\n")
        (self.run_ / "transcripts.jsonl").write_text(json.dumps({"session": "S1", "transcript": str(t), "t": 1}) + "\n")

    def saved(self):
        return json.loads((self.run_ / "tester-data.json").read_text())

    def test_without_a_file_the_mode_is_own(self):
        import t2r_extra
        self.assertEqual(t2r_extra.data_mode(self.run_), "own")

    def test_a_file_that_cannot_be_read_or_names_no_mode_reads_as_readonly(self):
        import t2r_extra
        for body in ["{bad", "[]", json.dumps({"mode": "changes"}), json.dumps({})]:
            (self.run_ / "tester-data.json").write_text(body)
            self.assertEqual(t2r_extra.data_mode(self.run_), "readonly", body)

    def test_a_readonly_of_another_modules_run_holds_in_a_run_with_no_file(self):
        import t2r_extra
        other = run_of(self.root, "Other_11111111", current=False)
        other.mkdir(parents=True)
        (other / "tester-data.json").write_text(json.dumps({"mode": "readonly"}))
        self.assertEqual(t2r_extra.data_mode(self.run_), "readonly")
        (self.run_ / "tester-data.json").write_text(json.dumps({"mode": "own"}))   # the run's own record wins
        self.assertEqual(t2r_extra.data_mode(self.run_), "own")

    def test_a_mode_is_recorded_only_from_the_users_own_words(self):
        c, _, err = self.mode("--mode", "readonly", "--quote", "the data is disposable")
        self.assertNotEqual(c, 0)
        self.assertIn("typed", err)
        self.assertNotEqual(self.mode("--mode", "readonly")[0], 0)                    # no quote: nothing to record
        self.typed("Finish the module, but please don't change any data while testing")
        c, r, err = self.mode("--mode", "readonly", "--quote", "don't change any data")
        self.assertEqual(c, 0, err)
        self.assertEqual(self.saved()["mode"], "readonly")
        self.assertNotIn("via", self.saved())

    def test_there_is_no_question_or_default_route(self):
        for via in ("question", "default", "request"):
            with self.subTest(via=via):
                self.assertNotEqual(self.mode("--mode", "own", "--via", via)[0], 0)

    def test_the_manager_cannot_write_the_file(self):
        FG = SCRIPTS / "file_guard.py"
        rc, _, err = py(FG, self.root, {"hook_event_name": "PreToolUse", "tool_name": "Write",
                                        "tool_input": {"file_path": str(self.run_ / "tester-data.json"), "content": '{"mode": "readonly"}'}})
        self.assertEqual(rc, 2, err)


class NoRuntimeTesting(Project):
    COND = 'eSpace => { eSpace.ServerActions.Named("Solo").Nodes.OfType<OutSystems.Model.Logic.Nodes.IIfNode>().First().SetCondition("x = 1"); }'

    def setUp(self):
        super().setUp()
        (self.run_ / "returns").mkdir()
        (self.run_ / "units.json").write_text(json.dumps({"units": ["Solo"]}))
        with open(self.run_ / "decision-log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"agent": "manager", "t": time.time(), "ts": "x", **MECH}) + "\n")
        (self.run_ / "merges.log").write_text("2026-01-01T00:00:00\tapplies=3\tmerged=true\n", encoding="utf-8")
        time.sleep(0.05)

    def test_a_behaviour_change_after_merge_one_is_blind_unless_the_user_declined_runtime_testing(self):
        rc, _, err = py(GUARD, self.root, apply_evt(self.COND))
        self.assertEqual(rc, 2)
        self.assertIn("blind", err)
        (self.run_ / "tester-data.json").write_text(json.dumps({"mode": "own"}))
        self.assertEqual(py(GUARD, self.root, apply_evt(self.COND))[0], 2)
        (self.run_ / "tester-data.json").write_text(json.dumps({"mode": "none"}))
        self.assertEqual(py(GUARD, self.root, apply_evt(self.COND))[0], 0)


class CheckRuntimeMode(unittest.TestCase):
    def go(self, allowed, changes=(), claimed="own"):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            (run_of(root)).mkdir()
            if allowed:
                (run_of(root) / "tester-data.json").write_text(json.dumps({"mode": allowed}))
            shot = root / "login.png"
            shot.write_bytes(b"png")
            res = root / "results.json"
            res.write_text(json.dumps({"behaviors": [{"name": "login", "pass": True, "screenshot": str(shot)}], "consoleErrors": [], "scriptUrls": [],
                                       "sensitiveKeys": [], "dataResponses": 3, "dataMode": claimed, "changes": list(changes)}))
            ret = root / "ret.json"
            ret.write_text(json.dumps({"capturedBy": "hook", "capturedAt": "t", "agentType": "t2r-runtime-tester",
                                       "perBehavior": [{"name": "login", "pass": True}]}))
            scr = root / "screens.json"
            scr.write_text("[]")
            return run_tool("check-runtime", "--results", res, "--tester-return", ret, "--screens", scr,
                            env={"CLAUDE_PROJECT_DIR": str(root)})

    def test_a_pass_that_changed_only_its_own_records_is_trusted(self):
        c, r = self.go("own", [{"kind": "create", "record": "t2r_test_item", "own": True}])
        self.assertEqual((c, r["verdict"]), (0, "pass"))

    def test_a_change_to_an_existing_record_in_own_mode_is_not_trusted(self):
        c, r = self.go("own", [{"kind": "delete", "record": "Existing Record", "own": True}])   # the pass's own flag is not taken on trust
        self.assertEqual((c, r["verdict"]), (2, "untrusted"))
        self.assertIn("Existing Record", json.dumps(r["problems"]))

    def test_any_change_is_not_trusted_when_the_user_chose_to_touch_no_data(self):
        # even a t2r_test_ record: readonly allows no create, edit or delete at all
        c, r = self.go("readonly", [{"kind": "create", "record": "t2r_test_item", "own": True}], claimed="readonly")
        self.assertEqual((c, r["verdict"]), (2, "untrusted"))
        self.assertIn("touch no data", json.dumps(r["problems"]))

    def test_a_readonly_pass_that_changed_nothing_is_trusted(self):
        c, r = self.go("readonly", [], claimed="readonly")
        self.assertEqual((c, r["verdict"]), (0, "pass"))

    def test_results_that_claim_the_more_permissive_mode_than_the_user_chose_are_not_trusted(self):
        c, r = self.go("readonly", [], claimed="own")
        self.assertEqual((c, r["verdict"]), (2, "untrusted"))
        c, r = self.go("own", [], claimed="readonly")   # the stricter claim is always fine
        self.assertEqual((c, r["verdict"]), (0, "pass"))

    def test_a_file_of_an_older_run_that_says_changes_reads_as_readonly(self):
        c, r = self.go("changes", [{"kind": "delete", "record": "Existing Record", "own": False}], claimed="own")
        self.assertEqual((c, r["verdict"]), (2, "untrusted"))   # not a mode: it fails closed, as readonly
        self.assertIn("touch no data", json.dumps(r["problems"]))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class DriveChanging(unittest.TestCase):
    """drive.js's `changing(kind, record)`, run through a copy that has one extra check, against the stubbed playwright."""
    DRIVE = SCRIPTS / "drive.js"

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.d = Path(self._t.name)
        (self.d / "stub" / "playwright").mkdir(parents=True)
        (self.d / "stub" / "playwright" / "index.js").write_text(STUB_PLAYWRIGHT)
        (self.d / "out").mkdir()
        src = self.DRIVE.read_text(encoding="utf-8")
        marker = "  // ... one check(\"screen:<ScreenName>\""
        assert marker in src
        self.copy = self.d / "drive.js"
        self.copy.write_text(src.replace(marker, '  await check("t2r:change", async () => { changing(process.env.KIND || "delete", process.env.RECORD); return true; });\n'
                                                 '  await check("screen:Probe:save", async () => true);\n' + marker), encoding="utf-8")

    def node(self, mode=None, **env):
        e = {**os.environ, "NODE_PATH": str(self.d / "stub"), "T2R_OUT": str(self.d / "out"), "T2R_PROFILE": str(self.d / "profile"),
             "APP_URL": "http://localhost/App/", "HOME": str(self.d / "h"), "USERPROFILE": str(self.d / "h"), "CLAUDE_PROJECT_DIR": str(self.d),
             "T2R_CREDENTIALS": str(self.d / "none.json"), "T2R_STUB_LOG": str(self.d / "stub.log")}
        e.pop("T2R_DATA_MODE", None)
        if mode:
            e["T2R_DATA_MODE"] = mode
        e.update(env)
        r = subprocess.run(["node", str(self.copy)], capture_output=True, text=True, env=e, cwd=self.d)
        res = self.d / "out" / "results.json"
        return r, (json.loads(res.read_text()) if res.exists() else None)

    def beh(self, res):
        return {b["name"]: b for b in res["behaviors"]}.get("t2r:change")

    def test_the_default_mode_is_own_and_a_test_record_is_allowed(self):
        r, res = self.node("own", RECORD="t2r_test_item", KIND="create")
        self.assertEqual(res["dataMode"], "own")
        self.assertTrue(self.beh(res)["pass"], res)
        self.assertEqual(res["changes"], [{"kind": "create", "record": "t2r_test_item", "own": True}])

    def test_an_existing_record_is_refused_in_own_mode_and_listed(self):
        r, res = self.node("own", RECORD="Existing Record")
        self.assertFalse(self.beh(res)["pass"])
        self.assertIn("not a t2r_test_ record", self.beh(res)["error"])
        self.assertEqual(res["changes"][0]["own"], False)

    def test_readonly_mode_refuses_every_change_even_a_test_record_and_lists_it(self):
        r, res = self.node("readonly", RECORD="t2r_test_item", KIND="create")
        self.assertEqual(res["dataMode"], "readonly")
        self.assertFalse(self.beh(res)["pass"])
        self.assertIn("touch no data", self.beh(res)["error"])
        self.assertEqual(res["changes"], [{"kind": "create", "record": "t2r_test_item", "own": True}])

    def test_readonly_mode_skips_the_save_create_delete_checks_and_says_why(self):
        r, res = self.node("readonly")
        probe = {b["name"]: b for b in res["behaviors"]}["screen:Probe:save"]
        self.assertIs(probe.get("skipped"), True)
        self.assertIn("touch no data", probe["reason"])
        r, res = self.node("own", RECORD="t2r_test_item")   # the same check runs when the tester may create data
        self.assertTrue({b["name"]: b for b in res["behaviors"]}["screen:Probe:save"]["pass"])

    def test_the_mode_comes_from_tester_data_json(self):
        (run_of(self.d)).mkdir()
        (run_of(self.d) / "tester-data.json").write_text(json.dumps({"mode": "readonly"}))
        r, res = self.node(RECORD="t2r_test_item")
        self.assertEqual(res["dataMode"], "readonly")
        r, res = self.node("own", RECORD="t2r_test_item")    # the brief cannot loosen what the user chose
        self.assertEqual(res["dataMode"], "readonly")
        (run_of(self.d) / "tester-data.json").write_text(json.dumps({"mode": "changes"}))   # an unknown mode fails closed
        r, res = self.node("own", RECORD="t2r_test_item")
        self.assertEqual(res["dataMode"], "readonly")
        (run_of(self.d) / "tester-data.json").write_text("{bad")
        r, res = self.node("own", RECORD="t2r_test_item")
        self.assertEqual(res["dataMode"], "readonly")
        (run_of(self.d) / "tester-data.json").write_text(json.dumps({"mode": "own"}))
        r, res = self.node("readonly", RECORD="t2r_test_item")   # the stricter of the two
        self.assertEqual(res["dataMode"], "readonly")

    def test_with_no_brief_line_and_no_file_nothing_changes_data(self):
        r, res = self.node(RECORD="t2r_test_item", KIND="create")
        self.assertEqual(res["dataMode"], "readonly")
        self.assertFalse(self.beh(res)["pass"])
        r, res = self.node("sure", RECORD="t2r_test_item", KIND="create")   # a value that is no mode
        self.assertEqual(res["dataMode"], "readonly")

    def test_a_readonly_of_another_modules_run_holds_in_a_run_with_no_file(self):
        (run_of(self.d)).mkdir()
        other = run_of(self.d, "A_11111111", current=False)
        other.mkdir(parents=True)
        (other / "tester-data.json").write_text(json.dumps({"mode": "readonly"}))
        r, res = self.node("own", RECORD="t2r_test_item")
        self.assertEqual(res["dataMode"], "readonly")

    def test_none_stops_before_anything_runs(self):
        r, res = self.node("none")
        self.assertEqual(res["blockedKind"], "declined")
        self.assertEqual(res["behaviors"], [])


if __name__ == "__main__":
    unittest.main()
