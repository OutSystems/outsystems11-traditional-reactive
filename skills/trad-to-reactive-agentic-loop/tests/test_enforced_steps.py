"""Tests for the steps a real run skipped and the tools now enforce or prepare: the startup question written by
`startup-question` and held for by the apply guard; the static checks the merge gate asks for; the report checks of render-report;
the edit sessions run_log records and the Stop hook closes after the report; the `next` step every command prints; deleted units
leaving units.json; a refresh dump judged against its own module; runtime-scope with no paths file; missing-refs and elements § 2
already added.

Run from the skill folder:  python -m unittest discover -s tests
Every case runs the real scripts against a throw-away project folder; nothing live is called.
"""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of  # noqa: E402  (tests/t2r_layout.py)

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
GUARD, LOG, GATE, KEEP, TOOL = (SCRIPTS / n for n in ("apply_guard.py", "run_log.py", "merge_gate.py", "keep_going.py", "t2r_tools.py"))


def py(script, root, evt=None, args=(), env_extra=None):
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root), **(env_extra or {})}
    for k in ("COPILOT_HOOK_DIR", "COPILOT_CLI", "COPILOT_PROJECT_DIR", "T2R_TEST_USER", "T2R_TEST_PASSWORD"):
        if k not in (env_extra or {}):
            env.pop(k, None)
    r = subprocess.run([sys.executable, str(script), *map(str, args)], input=json.dumps(evt) if evt is not None else "",
                       capture_output=True, text=True, env=env)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def tool(root, *args, env_extra=None):
    rc, out, err = py(TOOL, root, None, args, env_extra)
    try:
        body = json.loads(out) if out else None
    except ValueError:
        body = out
    return rc, body, err


class Project(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.addCleanup(self._t.cleanup)
        self.root = Path(self._t.name)
        self.home = self.root / "home"; self.home.mkdir()
        self.run_ = run_of(self.root); self.run_.mkdir()
        self.state = state_of(self.root); self.state.mkdir()
        (self.run_ / "module.json").write_text(json.dumps({"key": "k-1", "name": "ModA", "traditional": "ModT", "active": True, "session": "S1"}))

    def write(self, name, obj):
        p = self.run_ / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")
        return p


class StartupQuestion(Project):
    """The one question is written by the tool, and no round after the survey starts before it ran and, when it asks, was sent."""

    def question(self, *args, env_extra=None):
        env = {"HOME": str(self.home), "USERPROFILE": str(self.home), **(env_extra or {})}
        return tool(self.root, "startup-question", "--run-dir", self.run_, *args, env_extra=env)

    def launch(self, typ="t2r-logic-analyst", transcript=None):
        evt = {"hook_event_name": "PreToolUse", "session_id": "S1", "tool_name": "Agent",
               "tool_input": {"subagent_type": typ, "prompt": "T2R-PASS: behaviour\nscreens: A"}}
        if transcript is not None:
            evt["transcript_path"] = str(transcript)
        return py(GUARD, self.root, evt)

    def test_it_needs_missing_refs_first(self):
        rc, _, err = self.question()
        self.assertEqual(rc, 2)
        self.assertIn("missing-refs", err)

    def test_the_question_asks_for_the_account_references_and_permissions_in_one_message(self):
        self.write("missing-refs.json", {"ask": "References to add in Service Studio: OutSystemsUI: Carousel"})
        rc, body, err = self.question()
        self.assertEqual(rc, 0, err)
        self.assertTrue(body["ask"])
        self.assertTrue(body["message"].startswith("T2R-QUESTION:"))
        for what in ("account", "references", "permissions"):
            self.assertIn(what, body["items"])
        self.assertIn("OutSystemsUI: Carousel", body["message"])
        self.assertIn("never your own or an admin account", body["message"])
        self.assertIn("post `message`", body["next"])
        saved = json.loads((self.run_ / "startup-question.json").read_text())
        self.assertEqual(saved["items"], body["items"])

    def test_an_account_in_the_environment_or_typed_is_not_asked_again(self):
        self.write("missing-refs.json", {"ask": None})
        for env, args in (({"T2R_TEST_USER": "u", "T2R_TEST_PASSWORD": "p"}, ()), ({}, ("--account-given",))):
            with self.subTest(env=bool(env)):
                rc, body, err = self.question(*args, env_extra=env)
                self.assertEqual(rc, 0, err)
                self.assertNotIn("account", body["items"])

    def test_permissions_alone_never_end_the_turn(self):
        self.write("missing-refs.json", {"ask": None})
        (self.root / "t2r-runs" / "project.json").write_text(json.dumps({"domain": "https://dev.example.test"}))
        rc, body, err = self.question("--account-given")
        self.assertEqual(rc, 0, err)
        self.assertFalse(body["ask"])                      # nothing but permissions: no T2R-QUESTION, the run goes on
        self.assertNotIn("message", body)
        self.assertIn("mcp__servicestudio__applyModelApiCode", body["permissionsNote"])
        self.assertIn("never as the final message", body["next"])

    def test_a_tool_that_ran_or_was_asked_about_in_another_run_of_the_project_is_not_asked_again(self):
        self.write("missing-refs.json", {"ask": "References to add in Service Studio: X"})
        other = self.root / "t2r-runs" / "Prod_11111111" / "run"; other.mkdir(parents=True)
        (other / "decision-log.jsonl").write_text(json.dumps({"event": "PostToolUse", "tool": "mcp__servicestudio__applyModelApiCode"}) + "\n")
        (other / "startup-question.json").write_text(json.dumps({"ask": True, "items": ["permissions"],
                                                                  "message": "T2R-QUESTION: ...\n1. Allow these tools: mcp__servicestudio__omlMerge."}))
        rc, body, err = self.question("--account-given")
        self.assertEqual(rc, 0, err)
        msg = body.get("message", "") + body.get("permissionsNote", "")
        self.assertNotIn("mcp__servicestudio__applyModelApiCode", msg)   # it ran in the producer's run
        self.assertNotIn("mcp__servicestudio__omlMerge", msg)            # the producer's question named it
        self.assertIn("mcp__servicestudio__startOmlEditSession", msg)
        self.assertIn("waits for your reply", body["message"])

    def test_no_round_before_the_question_is_prepared_and_sent(self):
        rc, _, err = self.launch()
        self.assertEqual(rc, 2)
        self.assertIn("startup-question", err)
        self.assertEqual(self.launch("t2r-unit-dumper")[0], 0)                 # the survey's own reads go first
        self.write("missing-refs.json", {"ask": None})
        time.sleep(0.05)
        self.write("startup-question.json", {"ask": True, "items": ["account"], "message": "T2R-QUESTION: a test account"})
        tr = self.root / "t.jsonl"
        thinking = {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "thinking", "thinking": "T2R-QUESTION: I need a test account"}]}}
        tr.write_text(json.dumps(thinking) + "\n")
        rc, _, err = self.launch(transcript=tr)
        self.assertEqual(rc, 2)                                                  # written in the reasoning only: not sent
        self.assertIn("not sent", err)
        sent = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "T2R-QUESTION: a test account"}]}}
        with open(tr, "a", encoding="utf-8") as f:
            f.write(json.dumps(sent) + "\n")
        self.assertEqual(self.launch(transcript=tr)[0], 0)

    def test_nothing_to_ask_lets_the_rounds_go(self):
        self.write("missing-refs.json", {"ask": None})
        time.sleep(0.05)
        self.write("startup-question.json", {"ask": False, "items": []})
        self.assertEqual(self.launch()[0], 0)

    def test_a_question_older_than_missing_refs_is_prepared_again(self):
        self.write("startup-question.json", {"ask": False, "items": []})
        p = self.write("missing-refs.json", {"ask": "OutSystemsUI: Carousel"})
        later = time.time() + 30
        os.utime(p, (later, later))
        rc, _, err = self.launch()
        self.assertEqual(rc, 2)
        self.assertIn("older than missing-refs.json", err)


class MissingRefs(Project):
    def test_an_element_section_2_added_is_rewired_not_asked(self):
        msg = {"id": "e1", "type": "Warning", "message": "Mock replacement", "unit": "Navigation_Tabs",
               "detail": "Mock replacement of 'OutSystemsUIWeb Navigation\\Tabs'", "path": "ToBeFixed/Navigation_Tabs"}
        self.write("validation.json", {"errors": [], "warnings": [msg]})
        self.write("units.json", {"units": ["Navigation_Tabs", "Home"]})
        rc, body, err = tool(self.root, "missing-refs", "--run-dir", self.run_)
        self.assertEqual(rc, 0, err)
        self.assertTrue(body["ask"])                                              # not added: a reference for the user
        self.write("changelog.md", "ModA k-1\ndependency: OutSystemsUI.Tabs added\n")
        rc, body, err = tool(self.root, "missing-refs", "--run-dir", self.run_)
        self.assertEqual(rc, 0, err)
        self.assertIsNone(body["ask"])
        self.assertEqual(body["addedNotRewired"][0]["standIns"], ["Navigation_Tabs"])
        self.assertIn("rewire", body["next"])


class StaticChecksGate(Project):
    """Merge 1 and every merge that changed a unit need selector-check and script-risks run after the last such apply."""

    def setUp(self):
        super().setUp()
        for kind, name, body in (("screen", "Home", "### Home\n  Container name=C1 class=\"x\"\n"),
                                 ("script", "Lib", "### Lib\nfunction f(a) { return a; }\n")):
            self.write(f"dumps/reactive/{kind}/{name}.txt", body)
        self.write("units.json", {"units": ["Home", "Lib"]})
        self.write("unit-kinds.json", {"Home": "screen", "Lib": "script"})

    def test_the_checks_stamp_their_run_and_refuse_stale_dumps(self):
        rc, body, err = tool(self.root, "selector-check")
        self.assertEqual(rc, 0, err)
        stamps = json.loads((self.run_ / "static-checks.json").read_text())
        self.assertIn("selector-check", stamps)
        self.assertIn("next", body)
        # an apply that changed Home after its dump: the dump is stale, and the check refuses to describe the old module
        self.write("applies/1.json", {"eSpaceName": "ModA", "code": 'eSpace => { eSpace.MobileFlows.Named("Main").Nodes.OfType<IMobileScreen>().Named("Home").Description = "x"; }'})
        later = time.time() + 30
        os.utime(self.run_ / "applies" / "1.json", (later, later))
        (self.run_ / "last-apply").write_text("x"); os.utime(self.run_ / "last-apply", (later, later))
        rc, _, err = tool(self.root, "script-risks")
        self.assertEqual(rc, 2)
        self.assertIn("dump-refresh", err)

    def test_the_checks_refuse_a_unit_with_no_dump(self):
        # a script with no dump would be skipped, and the stamp would still say the check covered it
        self.write("units.json", {"units": ["Home", "Lib", "Lib2"]})
        self.write("unit-kinds.json", {"Home": "screen", "Lib": "script", "Lib2": "script"})
        rc, _, err = tool(self.root, "script-risks")
        self.assertEqual(rc, 2)
        self.assertIn("missing", err)
        self.assertIn("Lib2", err)
        self.assertFalse((self.run_ / "static-checks.json").exists())

    def test_two_checks_at_once_keep_both_stamps(self):
        import threading
        ts = [threading.Thread(target=tool, args=(self.root, c)) for c in ("selector-check", "script-risks") * 3]
        for t in ts:
            t.start()
        for t in ts:
            t.join(timeout=120)
        stamps = json.loads((self.run_ / "static-checks.json").read_text())
        self.assertEqual(sorted(stamps), ["script-risks", "selector-check"])

    def test_static_gate(self):
        import merge_gate
        calls = []
        orig = merge_gate.block
        merge_gate.block = lambda msg, work=False: (calls.append((msg, work)), (_ for _ in ()).throw(SystemExit(2)))
        try:
            with self.assertRaises(SystemExit):
                merge_gate.static_gate(self.run_, 1, set(), [])
            self.assertIn("selector-check and script-risks", calls[-1][0])
            self.assertTrue(calls[-1][1])                                          # work left: never a stuck gate
            self.write("static-checks.json", {"selector-check": {"at": time.time() + 60}, "script-risks": {"at": time.time() + 60}})
            merge_gate.static_gate(self.run_, 1, set(), [])                         # both ran after the last change: passes
            merge_gate.static_gate(self.run_, 2, set(), [])                         # a later merge that changed nothing needs none
            self.write("static-checks.json", {"selector-check": {"at": 1}})
            merge_gate.static_gate(self.run_, 2, set(), [])
            with self.assertRaises(SystemExit):
                merge_gate.static_gate(self.run_, 2, {"Home"}, [])
        finally:
            merge_gate.block = orig


class ReportChecks(Project):
    def report(self, **kw):
        rep = {"verdict": "complete", "module": "ModT", "reactive": "ModA", "verified": [], "attention": [],
               "units": [{"kind": "Screen", "name": "Home", "status": "ok"}], **kw}
        return rep

    def test_ok_on_a_changed_unit_is_refused(self):
        import render_report
        self.write("units.json", {"units": ["Home", "Other"]})
        self.write("applies/1.json", {"eSpaceName": "ModA", "code": 'eSpace => { eSpace.MobileFlows.Named("Main").Nodes.OfType<IMobileScreen>().Named("Home").Description = "x"; }'})
        bad = render_report.validate_run(self.report(), self.run_)
        self.assertTrue(any("apply 1 changed it" in b for b in bad), bad)
        rep = self.report(units=[{"kind": "Screen", "name": "Home", "status": "ok", "unchangedNote": "the apply only read it"}])
        self.assertEqual(render_report.validate_run(rep, self.run_), [])
        rep = self.report(units=[{"kind": "Screen", "name": "Other", "status": "ok", "changes": [{"type": "fixed", "title": "x"}]}])
        self.assertTrue(any("lists 1 change" in b for b in render_report.validate_run(rep, self.run_)))
        # a style-only apply needs no audit but still changed how the block it names looks
        import style_block
        self.write("units.json", {"units": ["Home", "Other", "LayoutTopMenu"]})
        self.write("applies/2.json", {"eSpaceName": "ModA", "code": style_block.build("T2RStyles", [("Common", "LayoutTopMenu")], ".x { color: red; }")})
        self.assertIn("LayoutTopMenu", render_report.changed_by_applies(self.run_))

    def test_a_complete_verdict_with_a_parked_item_is_refused(self):
        import render_report
        self.write("changelog.md", "ModA k-1\nneeds-user: screen:Customers:layout \u2014 the user decides\n")
        self.write("ledger.json", {"history": [["screen:Customers:layout"]]})
        bad = render_report.validate_run(self.report(), self.run_)
        self.assertTrue(any("cannot be complete" in b for b in bad), bad)
        self.assertEqual(render_report.validate_run(self.report(verdict="not-complete", headline="x"), self.run_), [])
        self.write("ledger.json", {"history": [["screen:Customers:layout"], []]})   # closed since: no longer open
        self.assertEqual(render_report.validate_run(self.report(), self.run_), [])
        self.write("changelog.md", "ModA k-1\nnot done: Home \u2014 no route left\n")
        self.assertTrue(render_report.validate_run(self.report(verdict="complete-with-notes"), self.run_))
        # a follow-up run keeps the change log: a later closing line for the unit clears the earlier `not done`
        self.write("changelog.md", "ModA k-1\nnot done: Home \u2014 no route left\nfixed: Home \u2014 rebuilt in the follow-up\n")
        self.assertEqual(render_report.not_done(self.run_), [])
        self.write("changelog.md", "ModA k-1\nfixed: Home \u2014 x\nnot done: Home \u2014 broke again\n")
        self.assertEqual(render_report.not_done(self.run_), ["Home"])


class EditSessions(Project):
    """run_log records the edit sessions; the Stop hook asks for endOmlEditSession once the report is rendered."""

    def session_evt(self, tool_name, response=None, error=None, module="ModA"):
        e = {"hook_event_name": "PostToolUseFailure" if error else "PostToolUse", "session_id": "S1",
             "tool_name": f"mcp__servicestudio__{tool_name}", "tool_input": {"sessionToken": "t", "input": {"eSpaceName": module}}}
        if error:
            e["error"] = error
        else:
            e["tool_response"] = response
        return e

    def sessions(self):
        import run_log
        return run_log.edit_sessions(self.run_)

    def stop(self):
        payload = {"hook_event_name": "Stop", "session_id": "S1", "stop_hook_active": False, "last_assistant_message": "Report ready."}
        rc, out, err = py(KEEP, self.root, payload, env_extra={"HOME": str(self.home), "USERPROFILE": str(self.home)})
        self.assertEqual(rc, 0, err)
        return json.loads(out) if out else None

    def test_start_already_started_and_end_are_recorded(self):
        self.assertEqual(py(LOG, self.root, self.session_evt("startOmlEditSession", {"started": True}))[0], 0)
        self.assertTrue(self.sessions()["ModA"]["open"])
        self.assertTrue(self.sessions()["ModA"]["run"])
        err = "An OML edit session is already started for this module. Call endOmlEditSession before starting a new one."
        self.assertEqual(py(LOG, self.root, self.session_evt("startOmlEditSession", error=err, module="ModT"))[0], 0)
        self.assertTrue(self.sessions()["ModT"]["open"])
        self.assertFalse(self.sessions()["ModT"]["run"])
        self.assertEqual(py(LOG, self.root, self.session_evt("endOmlEditSession", {"ended": True, "discardedChanges": False}))[0], 0)
        self.assertFalse(self.sessions()["ModA"]["open"])
        py(LOG, self.root, self.session_evt("endOmlEditSession", error="No OML edit session is started", module="ModT"))
        self.assertTrue(self.sessions()["ModT"]["open"])                         # a failed end closes nothing

    def test_an_already_started_session_keeps_its_save_baseline(self):
        # the host's session and its count of unmerged saves did not restart: a redundant start must not reset the baseline
        for i in range(1, 4):
            self.write(f"applies/{i}.json", {"code": "x"})
        py(LOG, self.root, self.session_evt("startOmlEditSession", {"started": True}))
        self.assertEqual(self.sessions()["ModA"]["startApply"], 3)
        for i in range(4, 15):
            self.write(f"applies/{i}.json", {"code": "x"})
        err = "An OML edit session is already started for this module. Call endOmlEditSession before starting a new one."
        py(LOG, self.root, self.session_evt("startOmlEditSession", error=err))
        self.assertEqual(self.sessions()["ModA"]["startApply"], 3)
        py(LOG, self.root, self.session_evt("endOmlEditSession", {"ended": True, "discardedChanges": False}))
        py(LOG, self.root, self.session_evt("startOmlEditSession", {"started": True}))   # a real new session starts counting again
        self.assertEqual(self.sessions()["ModA"]["startApply"], 14)

    def test_after_the_report_the_run_does_not_end_with_a_session_open(self):
        self.write("ledger.json", {"history": [[]]})
        (self.state / "gate-passes.log").write_text(f"1 {time.time() - 100:.3f}\n")
        self.write("merges.log", "m\tapplies=1\tmerged=true\n")
        self.write("applies/1.json", {"code": "x"})
        self.write("last-apply", "x"); os.utime(self.run_ / "last-apply", (time.time() - 60, time.time() - 60))
        py(LOG, self.root, self.session_evt("startOmlEditSession", {"started": True}))
        py(LOG, self.root, self.session_evt("startOmlEditSession", {"started": True}, module="ModT"))
        self.assertIsNone(self.stop())                                            # no report yet: nothing asked
        self.write("report.md", "# Report\n")
        out = self.stop()
        self.assertEqual(out["decision"], "block")
        self.assertIn("endOmlEditSession", out["reason"])
        self.assertIn("ModA", out["reason"]); self.assertIn("ModT", out["reason"])
        for m in ("ModA", "ModT"):
            py(LOG, self.root, self.session_evt("endOmlEditSession", {"ended": True, "discardedChanges": False}, module=m))
        self.assertIsNone(self.stop())

    def test_unmerged_applies_keep_the_run_module_out_of_the_request(self):
        import keep_going
        self.write("applies/1.json", {"code": "x"}); self.write("applies/2.json", {"code": "y"})
        self.write("merges.log", "m\tapplies=1\tmerged=true\n")
        self.assertTrue(keep_going.unmerged_applies(self.run_))
        self.write("merges.log", "m\tapplies=1\tmerged=true\nm\tapplies=2\tmerged=false\n")
        self.assertTrue(keep_going.unmerged_applies(self.run_))                   # a refused merge took nothing
        self.write("merges.log", "m\tapplies=2\tmerged=true\n")
        self.assertFalse(keep_going.unmerged_applies(self.run_))


class NextSteps(unittest.TestCase):
    def test_the_table_adds_next_only_on_success_and_never_over_a_command_s_own(self):
        import next_steps
        old = next_steps.CURRENT
        try:
            next_steps.CURRENT = "split-bulk"
            self.assertIn("selector-check", next_steps.with_next({"units": 3})["next"])
            self.assertEqual(next_steps.with_next({"units": 3, "next": "mine"})["next"], "mine")
            self.assertNotIn("next", next_steps.with_next({"error": "x"}, 2))
            next_steps.CURRENT = "ident"
            self.assertNotIn("next", next_steps.with_next({"identifier": "x"}))
        finally:
            next_steps.CURRENT = old

    def test_every_entry_names_a_real_command(self):
        import next_steps, t2r_extra
        known = set(t2r_extra.EXTRA) | {"ledger", "add-key", "needs-user", "final-audit", "render-report", "check-analyst", "changed-units",
                                        "apply-summary", "check-runtime", "served-check", "popup-check", "visual-packet", "split-themes"}
        self.assertEqual(sorted(set(next_steps.NEXT) - known), [])


class DeletedUnits(Project):
    def test_a_unit_the_read_does_not_find_leaves_units_json(self):
        self.write("units.json", {"units": ["Home", "Content_Tag"]})
        self.write("unit-kinds.json", {"Home": "screen", "Content_Tag": "block"})
        self.write("dumps/reactive/block/Content_Tag.txt", "### Content_Tag\n")
        res = self.write("reads/1.txt", "### Home\nkind=screen\n  Container name=C1\n### Content_Tag NOT FOUND\n")
        rc, body, err = tool(self.root, "split-bulk", "--result", res, "--out-dir", self.run_ / "dumps" / "reactive")
        self.assertEqual(rc, 0, err)
        self.assertEqual(body["removedFromUnits"], ["Content_Tag"])
        units = json.loads((self.run_ / "units.json").read_text())
        self.assertEqual(units["units"], ["Home"])
        self.assertIn("Content_Tag", units["removedByRun"])
        self.assertNotIn("Content_Tag", json.loads((self.run_ / "unit-kinds.json").read_text()))
        self.assertFalse((self.run_ / "dumps" / "reactive" / "block" / "Content_Tag.txt").exists())

    def test_the_traditional_dumps_never_touch_units_json(self):
        self.write("units.json", {"units": ["Home"]})
        res = self.write("reads/1.txt", "### Other\nkind=screen\n### Home NOT FOUND\n")
        rc, body, err = tool(self.root, "split-bulk", "--result", res, "--out-dir", self.run_ / "dumps" / "traditional")
        self.assertEqual(rc, 0, err)
        self.assertNotIn("removedFromUnits", body)
        self.assertEqual(json.loads((self.run_ / "units.json").read_text())["units"], ["Home"])


class RefreshDumpTarget(Project):
    def test_a_reactive_refresh_is_not_taken_for_a_traditional_dump(self):
        import apply_guard
        names = [f"U{i}" for i in range(10)]
        self.write("units.json", {"units": names})
        self.write("traditional.json", {"units": {n: {"kind": "screen"} for n in names}})
        for n in names:
            self.write(f"dumps/traditional/screen/{n}.txt", f"### {n}\n")
            self.write(f"dumps/reactive/screen/{n}.txt", f"### {n}\n")
        arr = ", ".join(f'"{n}"' for n in names)
        code = (f"eSpace => {{ var blockTargets = new string[] {{ }}; var screenTargets = new string[] {{ {arr} }}; "
                f"var serverNames = new string[] {{ }}; throw new Exception(\"x\"); }}")
        # every Reactive dump is stale (one apply changed each unit after it): the refresh dump the real run had refused
        body = " ".join(f'eSpace.ServerActions.Named("{n}").Description = "x";' for n in names)
        p = self.write("applies/1.json", {"eSpaceName": "ModA", "code": f"eSpace => {{ {body} }}"})
        later = time.time() + 30
        os.utime(p, (later, later))
        calls = []
        orig = apply_guard.block
        apply_guard.block = lambda msg: (calls.append(msg), (_ for _ in ()).throw(SystemExit(2)))
        try:
            apply_guard.check_full_dump(self.run_, code, "Reactive")   # judged against the Reactive module only: allowed
            self.assertEqual(calls, [])
            with self.assertRaises(SystemExit):                         # the same names as a Traditional dump: a second dump
                apply_guard.check_full_dump(self.run_, code, "Traditional")
            self.assertIn("Traditional module's dumps are already", calls[-1])
        finally:
            apply_guard.block = orig


class ProducerUsage(unittest.TestCase):
    """The producer check counts only UI uses as a reason to convert a producer first (Service Studio's own rule)."""

    def test_the_lambda_counts_ui_and_skips_platform_and_server_side_producers(self):
        with tempfile.TemporaryDirectory() as d:   # no run folder: step 2a runs before reset-run, so the lambda is printed
            r = subprocess.run([sys.executable, str(TOOL), "gen-producer-usage"], capture_output=True, text=True,
                               env={**os.environ, "CLAUDE_PROJECT_DIR": d})
        self.assertEqual(r.returncode, 0, r.stderr)
        code = r.stdout
        self.assertTrue(code.startswith("eSpace => {"), code[:80])
        for name in ("(System)", "Users", "OutSystemsChartsWeb", "RichWidgets", "OutSystemsUIWeb", "ECT_Provider", "EPA_Taskbox", "PerformanceProbe"):
            self.assertIn(f'"{name}"', code)
        for needle in ('"WebResponsive"', "IWebBlockInstanceWidget", "IBuiltinEvent", "IDestinationNode", "DefaultWebTheme", "r.Images",
                       "no UI used: server-side producer, stays Traditional", "UI used: a producer to convert first"):
            self.assertIn(needle, code)
        self.assertNotIn("@@", code)
        self.assertTrue(code.rstrip().endswith("}"))
        # server-side elements are reported, never counted as a reason to convert
        ui_line = next(l for l in code.splitlines() if "int ui =" in l)
        self.assertNotIn("calls", ui_line)
        self.assertNotIn("Entities", ui_line)


class RuntimeScopeDefaults(Project):
    def test_runtime_scope_needs_no_paths_file(self):
        self.write("units.json", {"units": ["Home", "Act"]})
        self.write("screens.json", ["Home"])
        self.write("dumps/reactive/screen/Home.txt", '### Home\n  Link name=L1 onclick=Act\n')
        self.write("dumps/reactive/server/Act.txt", "### Act\nkind=server\n")
        rc, body, err = tool(self.root, "runtime-scope", "--changed", self.write("changed.json", {"units": ["Act"]}))
        self.assertEqual(rc, 0, err)
        self.assertIn("screens", body)


if __name__ == "__main__":
    unittest.main()
