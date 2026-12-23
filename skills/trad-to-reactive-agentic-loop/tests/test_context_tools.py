"""Tests for what keeps a long run from losing or redoing work: the session token the hooks put back, `dump-refresh` (only the
dumps an apply made stale), the guard against dumping the whole module again, `next-audit` (the targeted audit's choreography in
one command) and `resume-brief` (the state of a run for a manager whose context was compacted).

Run from the skill folder:  python -m unittest discover -s tests
Every case runs the real scripts against a throw-away project folder.
"""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SCRIPTS))
from test_run_rules import GUARD, DLOG, Project, apply_evt, py, tool  # noqa: E402
from test_merge_gate import GateCase, APPLY, OMLMERGE, env_for, w  # noqa: E402
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)

SAVED = {"exceptionMessage": "", "mutatedOmlPath": "C:/tmp/abc-out.oml", "validationMessages": []}

TOKEN = "11111111-2222-3333-4444-555555555555"
OTHER = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
MECH = {"tool": "Read", "in": {"file_path": "C:\\s\\reference\\model-api-mechanics.md"}}


def ss(name):
    return "mcp__servicestudio__" + name


class SessionToken(Project):
    def state(self):
        return self.root / "t2r-runs" / "session-token"

    def post(self, tool_name, tool_input, response=None, event="PostToolUse"):
        evt = {"hook_event_name": event, "tool_name": tool_name, "tool_input": tool_input}
        if response is not None:
            evt["tool_response"] = response
        return py(DLOG, self.root, evt)

    def test_the_token_of_a_call_that_worked_is_kept(self):
        self.post(ss("startOmlEditSession"), {"sessionToken": TOKEN, "input": {"eSpaceName": "S"}}, [{"type": "text", "text": "ok"}])
        self.assertEqual(self.state().read_text(), TOKEN)

    def test_the_kept_token_is_never_written_to_the_decision_log(self):
        # resume-brief prints it into a Bash result: the log of that result must not keep it
        self.post(ss("createSessionToken"), {"clientName": "claude"}, [{"type": "text", "text": TOKEN}])
        self.post("Bash", {"command": "resume-brief"}, '{"sessionToken": "' + TOKEN + '"}')
        log = (self.run_ / "decision-log.jsonl").read_text(encoding="utf-8")
        self.assertNotIn(TOKEN, log)

    def test_the_token_folder_keeps_the_token_out_of_version_control(self):
        self.post(ss("createSessionToken"), {"clientName": "claude"}, [{"type": "text", "text": TOKEN}])
        ignore = (self.root / "t2r-runs" / ".gitignore").read_text(encoding="utf-8").splitlines()
        for line in ("session-token", "*/state/", "browser-profiles.json"):
            self.assertIn(line, ignore)

    def test_the_token_createSessionToken_returned_is_kept(self):
        self.post(ss("createSessionToken"), {"clientName": "claude"}, [{"type": "text", "text": TOKEN}])
        self.assertEqual(self.state().read_text(), TOKEN)

    def test_a_token_the_server_rejected_or_a_failed_call_is_not_kept(self):
        self.post(ss("omlMerge"), {"sessionToken": TOKEN}, "Error: -32002 This tool requires a valid session token")
        self.post(ss("omlPublish"), {"sessionToken": TOKEN}, "boom", event="PostToolUseFailure")
        self.post(ss("omlPublish"), {"sessionToken": "PLACEHOLDER"}, "ok")
        self.assertFalse(self.state().exists())

    def hook(self, tool_name, tool_input, script="token_fill.py"):
        evt = {"hook_event_name": "PreToolUse", "tool_name": tool_name, "tool_input": tool_input}
        return py(SCRIPTS / script, self.root, evt)

    def updated(self, out):
        return json.loads(out)["hookSpecificOutput"]["updatedInput"] if out else None

    def test_a_call_without_a_valid_token_gets_the_kept_one(self):
        self.state().parent.mkdir(exist_ok=True)
        self.state().write_text(TOKEN)
        for bad in (None, "", "PLACEHOLDER", "abc"):
            with self.subTest(bad=bad):
                ti = {"input": {"eSpaceName": "S"}} if bad is None else {"sessionToken": bad, "input": {"eSpaceName": "S"}}
                rc, out, _ = self.hook(ss("omlPublish"), ti)
                self.assertEqual(rc, 0)
                self.assertEqual(self.updated(out), {"sessionToken": TOKEN, "input": {"eSpaceName": "S"}})

    def test_a_valid_token_is_never_replaced_and_createSessionToken_is_left_alone(self):
        self.state().parent.mkdir(exist_ok=True)
        self.state().write_text(TOKEN)
        self.assertEqual(self.hook(ss("omlPublish"), {"sessionToken": OTHER})[1], "")
        self.assertEqual(self.hook(ss("createSessionToken"), {"clientName": "c"})[1], "")
        self.assertEqual(self.hook("Bash", {"command": "ls"})[1], "")

    def test_nothing_is_filled_when_no_token_was_kept(self):
        self.assertEqual(self.hook(ss("omlPublish"), {"sessionToken": "PLACEHOLDER"})[1], "")

    def auto(self, tool_name, tool_input, script):
        evt = {"hook_event_name": "PreToolUse", "tool_name": tool_name, "tool_input": tool_input, "permission_mode": "auto"}
        return py(SCRIPTS / script, self.root, evt)

    def test_in_auto_mode_a_call_without_a_token_is_refused_with_the_way_to_the_token_not_rewritten(self):
        # auto mode refuses a call a hook rewrote ("a hook changed this call's input"): say how to get the token instead
        self.state().parent.mkdir(exist_ok=True)
        self.state().write_text(TOKEN)
        for bad in (None, "", "PLACEHOLDER"):
            with self.subTest(bad=bad):
                ti = {"input": {"eSpaceName": "S"}} if bad is None else {"sessionToken": bad, "input": {"eSpaceName": "S"}}
                rc, out, err = self.auto(ss("omlPublish"), ti, "token_fill.py")
                self.assertEqual((rc, out), (2, ""))
                self.assertIn("resume-brief", err)
        self.assertEqual(self.auto(ss("omlPublish"), {"sessionToken": TOKEN}, "token_fill.py")[:2], (0, ""))   # a valid token goes through untouched
        self.assertEqual(self.auto(ss("createSessionToken"), {"clientName": "c"}, "token_fill.py")[:2], (0, ""))
        evt = {"hook_event_name": "PreToolUse", "tool_name": ss("omlPublish"), "tool_input": {"sessionToken": "PLACEHOLDER"}, "permission_mode": "default"}
        rc, out, _ = py(SCRIPTS / "token_fill.py", self.root, evt)   # any other mode keeps the refill
        self.assertEqual((rc, self.updated(out)), (0, {"sessionToken": TOKEN}))

    def test_in_auto_mode_the_apply_guard_refuses_an_apply_without_a_token(self):
        self.state().parent.mkdir(exist_ok=True)
        self.state().write_text(TOKEN)
        (self.run_ / "returns").mkdir()
        self.log_rows(MECH)
        evt = apply_evt('eSpace => { throw new Exception("x"); }')
        evt["tool_input"]["sessionToken"] = "PLACEHOLDER"
        evt["permission_mode"] = "auto"
        rc, out, err = py(GUARD, self.root, evt)
        self.assertEqual((rc, out), (2, ""))
        self.assertIn("resume-brief", err)
        evt["tool_input"]["sessionToken"] = TOKEN
        self.assertEqual(py(GUARD, self.root, evt)[:2], (0, ""))

    def test_the_apply_guard_fills_an_apply_and_still_expands_a_lambda_marker(self):
        self.state().parent.mkdir(exist_ok=True)
        self.state().write_text(TOKEN)
        (self.run_ / "returns").mkdir()
        self.log_rows(MECH)
        evt = apply_evt('eSpace => { throw new Exception("x"); }')
        evt["tool_input"]["sessionToken"] = "PLACEHOLDER"
        rc, out, err = py(GUARD, self.root, evt)
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.updated(out)["sessionToken"], TOKEN)
        (self.run_ / "gen").mkdir()
        (self.run_ / "gen" / "1-gen-x.cs").write_text('eSpace => { throw new Exception("from the file"); }')
        evt = apply_evt("//@t2r:file=" + (self.run_ / "gen" / "1-gen-x.cs").as_posix())
        evt["tool_input"]["sessionToken"] = "PLACEHOLDER"
        rc, out, err = py(GUARD, self.root, evt)
        self.assertEqual(rc, 0, err)
        up = self.updated(out)
        self.assertEqual(up["sessionToken"], TOKEN)
        self.assertIn("from the file", json.dumps(up))

    def test_the_merge_gate_fills_an_allowed_merge(self):
        pass  # covered by GateFillsTheToken below


class GateFillsTheToken(GateCase):
    SEED_APPLY = True   # a change to audit, so a merge without a Security return is blocked

    def test_an_allowed_merge_without_a_token_gets_the_kept_one(self):
        self.state.mkdir(exist_ok=True)
        (self.root / "t2r-runs" / "session-token").write_text(TOKEN)
        self.verdict(1)
        r = subprocess.run([sys.executable, str(SCRIPTS / "merge_gate.py")], input=json.dumps({"tool_name": ss("omlMerge"), "tool_input": {"sessionToken": "PLACEHOLDER", "input": {}}}),
                           capture_output=True, text=True, env=env_for(self.root))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["hookSpecificOutput"]["updatedInput"]["sessionToken"], TOKEN)

    def test_in_auto_mode_a_merge_without_a_token_is_refused_before_it_is_counted(self):
        self.state.mkdir(exist_ok=True)
        (self.root / "t2r-runs" / "session-token").write_text(TOKEN)
        self.verdict(1)   # the gate would allow this merge
        evt = {"tool_name": ss("omlMerge"), "tool_input": {"sessionToken": "PLACEHOLDER", "input": {}}, "permission_mode": "auto"}
        r = subprocess.run([sys.executable, str(SCRIPTS / "merge_gate.py")], input=json.dumps(evt), capture_output=True, text=True, env=env_for(self.root))
        self.assertEqual((r.returncode, r.stdout.strip()), (2, ""))
        self.assertIn("resume-brief", r.stderr)
        self.assertFalse((self.state / "gate-passes.log").exists())   # a refused call does not use up one of the run's merges
        evt["tool_input"]["sessionToken"] = TOKEN
        r = subprocess.run([sys.executable, str(SCRIPTS / "merge_gate.py")], input=json.dumps(evt), capture_output=True, text=True, env=env_for(self.root))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, ""))

    def test_a_blocked_merge_prints_nothing(self):
        self.state.mkdir(exist_ok=True)
        (self.root / "t2r-runs" / "session-token").write_text(TOKEN)
        r = subprocess.run([sys.executable, str(SCRIPTS / "merge_gate.py")], input=json.dumps({"tool_name": ss("omlMerge"), "tool_input": {"sessionToken": "PLACEHOLDER"}}),
                           capture_output=True, text=True, env=env_for(self.root))
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout.strip(), "")


class PreApprovedCommands(unittest.TestCase):
    def test_the_commands_skill_md_makes_mandatory_are_pre_approved(self):
        # an unattended run stalls on a Bash call that is not on allowed-tools; resume-brief is the way back to the session token
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        allowed = next(l for l in skill.splitlines() if l.startswith("allowed-tools:"))
        self.assertIn('Bash(bash "${CLAUDE_SKILL_DIR}/scripts/hook.sh" t2r_tools *)', allowed)
        for gone in ("t2r_tools reset-run", "t2r_tools end-run", "run_control end-run", "new-run"):
            self.assertNotIn(gone, allowed, gone)

    def test_the_t2r_tools_route_refuses_the_commands_the_user_approves(self):
        import shutil
        hook = SKILL / "scripts" / "hook.sh"
        bash = shutil.which("bash") or "bash"  # on Windows a bare "bash" may start WSL, not the Git Bash on PATH
        for cmd in ("reset-run", "end-run"):
            r = subprocess.run([bash, str(hook), "t2r_tools", cmd, "--help"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, cmd)
            self.assertIn("run_control", r.stderr)
        r = subprocess.run([bash, str(hook), "run_control", "status"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        r = subprocess.run([bash, str(hook), "run_control", "reset-run", "--help"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_run_control_command_after_the_first_argument_is_refused_too(self):
        import shutil
        hook = SKILL / "scripts" / "hook.sh"
        bash = shutil.which("bash") or "bash"
        for args in (["--", "end-run", "--help"], ["--", "reset-run", "--help"]):
            r = subprocess.run([bash, str(hook), "t2r_tools", *args], capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, args)
            self.assertIn("run_control", r.stderr)

    def test_the_same_word_as_a_value_of_another_command_is_not_refused(self):
        # only the subcommand (the first argument that is not an option) is checked: `add-key end-run` adds a key named end-run
        import shutil
        hook = SKILL / "scripts" / "hook.sh"
        bash = shutil.which("bash") or "bash"
        for args in (["add-key", "end-run", "--help"], ["add-key", "--help", "reset-run"], ["--", "add-key", "end-run", "--help"]):
            r = subprocess.run([bash, str(hook), "t2r_tools", *args], capture_output=True, text=True)
            self.assertNotIn("so the user approves it", r.stderr, args)
            self.assertEqual(r.returncode, 0, (args, r.stderr))
        for args in (["-h", "end-run"], ["--", "--", "reset-run"]):
            r = subprocess.run([bash, str(hook), "t2r_tools", *args], capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, args)
            self.assertIn("run_control", r.stderr)

    def test_t2r_tools_run_directly_refuses_reset_run_and_end_run(self):
        import tempfile
        tool = SKILL / "scripts" / "t2r_tools.py"
        with tempfile.TemporaryDirectory() as d:
            env = {k: v for k, v in os.environ.items() if k != "T2R_RUN_CONTROL"}
            env["CLAUDE_PROJECT_DIR"] = d
            for args in (["end-run"], ["end-run", "--skip-report-check", "x"], ["reset-run", "--new-run"]):
                r = subprocess.run([sys.executable, str(tool), *args], capture_output=True, text=True, env=env)
                self.assertEqual(r.returncode, 2, args)
                self.assertIn("run_control", r.stderr)
                self.assertEqual(r.stdout.strip(), "")
            self.assertFalse((run_of(Path(d))).exists())


class Dumps(GateCase):
    """dump-refresh and the guard against a second full dump."""

    UNITS = ["A1", "A2", "A3", "A4"]

    def setUp(self):
        super().setUp()
        self.fresh_state(units=self.UNITS)
        w(self.run_ / "unit-kinds.json", {u: "server" for u in self.UNITS})
        self.dumps = self.run_ / "dumps" / "reactive" / "server"
        self.dumps.mkdir(parents=True)
        for u in self.UNITS:
            (self.dumps / f"{u}.txt").write_text(f"### {u}\nfolder= public=False function=False\nN0 End\n")
        time.sleep(0.05)

    def edit(self, *units):
        time.sleep(0.05)
        body = " ".join(f'eSpace.ServerActions.Named("{u}").Public = false;' for u in units)
        self.post(APPLY, {"eSpaceName": "S", "code": "eSpace => { " + body + " }"}, SAVED)
        time.sleep(0.05)

    def refresh(self):
        return tool(self.root, "dump-refresh", "--run-dir", self.run_)

    def test_nothing_is_dumped_when_every_dump_is_current(self):
        c, body, _ = self.refresh()
        self.assertEqual(c, 0)
        self.assertTrue(body["nothingToDump"])

    def test_only_the_units_an_apply_changed_after_their_dump_are_dumped(self):
        self.edit("A2")
        c, body, err = self.refresh()
        self.assertEqual(c, 0, err)
        self.assertEqual(body["stale"], ["A2"])
        self.assertEqual(body["units"], 1)
        self.assertTrue(body["code"].startswith("//@t2r:file="))
        lam = Path(body["code"].split("=", 1)[1]).read_text()
        self.assertIn('"A2"', lam)
        self.assertNotIn('"A1"', lam)

    def test_a_dump_taken_after_the_apply_is_current(self):
        self.edit("A2")
        (self.dumps / "A2.txt").write_text("### A2\nfolder= public=False function=False\nN0 End\n")
        self.assertTrue(self.refresh()[1]["nothingToDump"])

    def test_a_created_unit_is_registered_by_the_hook_and_dumped_without_a_new_enumeration(self):
        time.sleep(0.05)
        self.post(APPLY, {"eSpaceName": "S", "code": 'eSpace => { var n = eSpace.CreateServerAction("Brand_New"); }'}, SAVED)
        self.assertIn("Brand_New", json.loads((self.run_ / "units.json").read_text())["units"])
        body = self.refresh()[1]
        self.assertEqual((body["newUnits"], body["missing"]), ([], ["Brand_New"]))
        self.assertNotIn("enumerateFirst", body)

    def test_a_created_unit_the_hook_could_not_register_still_asks_for_the_enumeration_first(self):
        time.sleep(0.05)
        (self.run_ / "applies").mkdir(exist_ok=True)
        w(self.run_ / "applies" / "1.json", {"input": {"code": 'eSpace => { var n = eSpace.CreateServerAction("Brand_New"); }'}})
        body = self.refresh()[1]
        self.assertEqual(body["newUnits"], ["Brand_New"])
        self.assertIn("enumerateFirst", body)

    def full_dump(self):
        arr = lambda names: "new string[] { " + ", ".join(f'"{n}"' for n in names) + " }"
        return ("eSpace => { var blockTargets = " + arr(["A1"]) + "; var screenTargets = " + arr(["A2"]) + "; var serverNames = " + arr(["A3", "A4"])
                + "; throw new Exception(\"x\"); }")

    def guard(self, code):
        (self.run_ / "returns").mkdir(exist_ok=True)
        with open(self.run_ / "decision-log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"agent": "manager", "t": time.time(), "ts": "x", **MECH}) + "\n")
        return py(GUARD, self.root, apply_evt(code))

    def test_a_second_full_dump_with_mostly_current_dumps_is_blocked(self):
        self.edit("A2")
        rc, _, err = self.guard(self.full_dump())
        self.assertEqual(rc, 2)
        self.assertIn("dump-refresh", err)

    def test_a_full_dump_is_allowed_when_most_dumps_are_out_of_date_or_there_are_none(self):
        self.edit("A1", "A2", "A3")
        self.assertEqual(self.guard(self.full_dump())[0], 0)
        for f in self.dumps.glob("*.txt"):
            f.unlink()
        self.assertEqual(self.guard(self.full_dump())[0], 0)       # the first dump of the module

    def test_a_partial_dump_is_never_blocked(self):
        partial = ('eSpace => { var blockTargets = new string[] { }; var screenTargets = new string[] { }; var serverNames = new string[] { "A1" }; '
                   'throw new Exception("x"); }')
        self.assertEqual(self.guard(partial)[0], 0)


class NextAudit(GateCase):
    """The audit choreography in one command: dump first, then launch."""

    UNITS = ["Header", "Login", "Menu"]

    def setUp(self):
        super().setUp()
        self.fresh_state(units=self.UNITS)
        w(self.run_ / "unit-kinds.json", {u: "screen" for u in self.UNITS})
        self.dumps = self.run_ / "dumps" / "reactive" / "screen"
        self.dumps.mkdir(parents=True)
        for u in self.UNITS:
            (self.dumps / f"{u}.txt").write_text(f"### {u}\nflow=F public=False\nROLES anonymous=False roles=R\nWIDGETS\n")
        self.verdict(1, auditedUnits=self.UNITS, findings=[])          # an audit of the module
        time.sleep(0.05)

    def run_next(self, *extra):
        return tool(self.root, "next-audit", "--run-dir", self.run_, "--module", "S_Reactive", "--traditional", "S", "--skill-dir", SKILL, *extra)

    def edit(self, unit):
        time.sleep(0.05)
        self.post(APPLY, {"eSpaceName": "S", "code": f'eSpace => {{ eSpace.Screens.Named("{unit}").Title = "t"; }}'}, SAVED)
        time.sleep(0.05)

    def test_nothing_changed_means_no_audit(self):
        c, body, err = self.run_next()
        self.assertEqual(c, 0, err)
        self.assertEqual(body["step"], "none")

    def test_a_changed_unit_with_a_stale_dump_goes_to_the_dump_step_first(self):
        self.edit("Login")
        c, body, err = self.run_next()
        self.assertEqual(c, 0, err)
        self.assertEqual(body["step"], "dump")
        self.assertTrue(body["code"].startswith("//@t2r:file="))

    def test_with_a_current_dump_it_builds_the_packets(self):
        self.edit("Login")
        (self.dumps / "Login.txt").write_text("### Login\nflow=F public=False\nROLES anonymous=False roles=R\nWIDGETS\n")
        c, body, err = self.run_next()
        self.assertEqual(c, 0, err)
        self.assertEqual(body["step"], "launch", body)
        pk = json.loads(Path(body["packets"][0]).read_text())
        self.assertEqual([u["name"] for u in pk["units"]], ["Login"])         # a body-less change: no neighbours
        self.assertTrue((self.run_ / "audited-surface.json").is_file())

    def test_final_needs_no_module_traditional_or_skill_dir(self):
        self.edit("Login")
        c, body, err = tool(self.root, "next-audit", "--run-dir", self.run_, "--final")
        self.assertEqual(c, 0, err)
        self.assertEqual(body["step"], "unaudited")
        self.assertTrue((self.run_ / "units-final.json").is_file())
        c, _, err = tool(self.root, "next-audit", "--run-dir", self.run_, "--module", "S_Reactive")   # not --final: all three
        self.assertEqual(c, 2)
        self.assertIn("--traditional, --skill-dir", err)


# A theme CSS apply as a run wrote it (Reactive: the theme is in eSpace.MobileThemes, the guard throws when the block is there already)
THEME_APPLY = ('eSpace => { var th = eSpace.MobileThemes.Named("App"); var css = th.StyleSheet.ToString(); '
               'if (css.Contains("t2r parity 3")) { throw new Exception("T2R-READ: css 3 already present"); } '
               'th.StyleSheet = css + "\\n/* t2r parity 3 */\\n.banner .x { margin-left: auto; }\\n"; }')


class OneClassification(NextAudit):
    """next-audit, changed-units, gate-check and the merge gate give one answer (merge_gate.audit_owed) for every kind of apply."""

    def setUp(self):
        super().setUp()
        self.state.mkdir(exist_ok=True)   # merge 1 is done: the leak sweep of merge 1 is behind
        (self.state / "gate-passes.log").write_text(f"1 {time.time():.3f}\n")
        # the static checks ran after every apply of these cases (merge_gate.static_gate; tests/test_enforced_steps.py tests it)
        w(self.run_ / "static-checks.json", {"selector-check": {"at": time.time() + 3600}, "script-risks": {"at": time.time() + 3600}})
        self.post(OMLMERGE, response={"merged": True})
        w(self.run_ / "ledger.json", {"history": [["a"]]})
        time.sleep(0.05)

    def answers(self):
        c, nxt, err = self.run_next()
        self.assertEqual(c, 0, err)
        _, ch, _ = tool(self.root, "changed-units", "--run-dir", self.run_)
        _, gc, _ = tool(self.root, "gate-check")
        return nxt, ch, gc

    def sweep(self):
        """What merge 2 asks when a unit changed: a fresh leak-check and a getDataExposure read after the change."""
        time.sleep(0.05)
        w(self.run_ / "leak-check.json", {"flagged": [], "status": "clean"})
        with open(self.run_ / "decision-log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"tool": "mcp__servicestudio__getDataExposure", "t": time.time()}) + "\n")

    def test_a_css_only_apply_needs_nothing_from_any_of_them(self):
        self.post(APPLY, {"eSpaceName": "S", "code": THEME_APPLY}, SAVED)
        nxt, ch, gc = self.answers()
        self.assertEqual(nxt["step"], "none")
        self.assertEqual((ch["units"], ch["reviewApplies"], ch["applies"][0]["reasons"]), ([], [], ["css-only"]))
        self.assertTrue(gc["wouldAllow"], gc)    # no leak-check, getDataExposure read, dump-refresh or Security return asked for
        self.assertIn("css-only", gc["noAudit"])

    def test_a_logic_apply_is_owed_an_audit_by_all_of_them_until_it_has_one(self):
        self.edit("Login")
        (self.dumps / "Login.txt").write_text("### Login\nflow=F public=False\nROLES anonymous=False roles=R\nWIDGETS\n")
        nxt, ch, gc = self.answers()
        self.assertEqual(nxt["step"], "launch")
        self.assertEqual(ch["units"], ["Login"])
        self.assertFalse(gc["wouldAllow"])
        self.assertIn("leak-check", gc["reason"])          # the merge routine runs: a unit changed
        self.sweep()
        self.assertIn("older than", tool(self.root, "gate-check")[1]["reason"])
        self.verdict(2, auditedUnits=["Login"], findings=[])
        nxt, ch, gc = self.answers()
        self.assertEqual((nxt["step"], ch["units"], gc["wouldAllow"]), ("none", [], True), gc)

    def test_a_wide_apply_that_names_no_unit_gets_a_review_only_packet(self):
        time.sleep(0.05)
        self.post(APPLY, {"eSpaceName": "S", "code": 'eSpace => { var st = eSpace.CreateStructure("Info"); st.Description = "d"; }'}, SAVED)
        nxt, ch, gc = self.answers()
        k = ch["reviewApplies"][0]["apply"]
        self.assertEqual((nxt["step"], ch["units"]), ("launch", []), nxt)   # once: "nothing to audit" while the gate asked for an audit
        pk = json.loads(Path(nxt["packets"][0]).read_text())
        self.assertEqual((pk["units"], [r["apply"] for r in pk["reviewApplies"]]), ([], [k]))
        self.assertFalse(gc["wouldAllow"])
        ret = self.run_ / "ret.json"
        w(ret, {"role": "security", "auditedUnits": [], "findings": [], "reviewedApplies": [k]})
        c, body, err = tool(self.root, "check-analyst", "--packet", nxt["packets"][0], "--return", ret)
        self.assertEqual(c, 0, body)
        self.sweep()
        self.verdict(2, auditedUnits=[], findings=[], reviewedApplies=[k])
        nxt, ch, gc = self.answers()
        self.assertEqual((nxt["step"], ch["reviewApplies"], gc["wouldAllow"]), ("none", [], True), gc)


class ResumeBrief(Project):
    def test_it_says_where_the_run_stands_and_prints_the_kept_token(self):
        for name, text in {"module.json": json.dumps({"name": "M_Reactive", "key": "k1", "active": True}),
                           "units.json": json.dumps({"units": ["A"]}), "ledger.json": json.dumps({"history": [["d1", "d2"]]}),
                           "changelog.md": "plan: iteration 2 = functional\ninherited: noise\nmetrics: x\nunattended: a choice\n"}.items():
            (self.run_ / name).write_text(text)
        (state_of(self.root)).mkdir()
        (self.root / "t2r-runs" / "session-token").write_text(TOKEN)
        (self.run_ / "returns").mkdir()
        (self.run_ / "returns" / "launch-abc123.json").write_text(json.dumps({"agentId": "abc123", "subagent_type": "t2r-security-analyst", "phase": "merge"}))
        c, body, err = tool(self.root, "resume-brief", "--run-dir", self.run_)
        self.assertEqual(c, 0, err)
        self.assertEqual(body["module"]["name"], "M_Reactive")
        self.assertEqual(body["merges"]["cap"], 5)
        self.assertEqual(body["openDefects"], ["d1", "d2"])
        self.assertEqual(body["agentsWithNoReturnYet"][0]["agent"], "t2r-security-analyst")
        self.assertEqual(body["openPlanLines"], ["plan: iteration 2 = functional"])
        self.assertNotIn("inherited:", json.dumps(body["lastChangelogLines"]))
        self.assertTrue(body["loadTools"].startswith("ToolSearch select:mcp__servicestudio__"))
        self.assertEqual(body["sessionToken"], TOKEN)   # the manager passes it itself: a hook-rewritten call is refused in auto mode
        self.assertIn("PLACEHOLDER", body["sessionTokenUse"])
        self.assertEqual(body["startupQuestion"]["asked"], False)   # no transcript holds it: the brief says to send it now
        self.assertIn("T2R-QUESTION", body["startupQuestion"]["next"])
        self.assertEqual(body["pastAttemptBudget"], {})

    def test_it_names_the_keys_past_their_attempt_budget(self):
        (self.run_ / "module.json").write_text(json.dumps({"name": "M_Reactive", "key": "k1", "active": True}))
        (self.run_ / "ledger.json").write_text(json.dumps({"history": [["vis:A|w", "b"], ["vis:A|w"], ["vis:A|w"]]}))
        c, body, err = tool(self.root, "resume-brief", "--run-dir", self.run_)
        self.assertEqual(c, 0, err)
        self.assertEqual(body["pastAttemptBudget"], {"vis:A|w": {"passes": 3, "budget": 2}})

    def test_without_a_kept_token_it_says_so_and_prints_none(self):
        (self.run_ / "module.json").write_text(json.dumps({"name": "M_Reactive", "key": "k1", "active": True}))
        c, body, err = tool(self.root, "resume-brief", "--run-dir", self.run_)
        self.assertEqual(c, 0, err)
        self.assertIsNone(body["sessionToken"])

    def test_a_missing_run_folder_is_bad_input(self):
        self.assertEqual(tool(self.root, "resume-brief", "--run-dir", self.root / "nope")[0], 2)



class ScopeSinceThePass(OneClassification):
    """runtime-scope reads the applies the newest runtime pass has not seen, across merges: the scope is taken after the merge and
    publish, when the merge window is already empty (a CSS-only round then still gets its visual pass)."""

    def pass_saw(self, n):
        w(self.run_ / "runtime-check.json", {"passes": [{"at": time.time(), "keys": [], "mode": "behaviour", "screens": [], "throughApply": n}]})
        time.sleep(0.05)

    def merge(self):
        with open(self.state / "gate-passes.log", "a", encoding="utf-8") as f:
            f.write(f"2 {time.time():.3f}\n")
        self.post(OMLMERGE, response={"merged": True})

    def publish(self):
        """A publish of the merged module, as run_log writes it: the highest apply saved by then."""
        n = max((int(f.stem) for f in (self.run_ / "applies").glob("*.json") if f.stem.isdigit()), default=0)
        with open(self.run_ / "publishes.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\tapplies={n}\tok=true\n")
        time.sleep(0.05)

    def scope(self):
        (self.root / "screens.json").write_text(json.dumps(self.UNITS))
        (self.root / "paths.json").write_text("{}")
        c, r, err = tool(self.root, "runtime-scope", "--units", self.run_ / "units.json", "--screens", self.root / "screens.json",
                         "--dumps", self.run_ / "dumps", "--paths", self.root / "paths.json")
        self.assertEqual(c, 0, err)
        return r, json.loads((self.run_ / "runtime-scope.json").read_text())

    def test_a_css_round_merged_before_the_scope_is_a_visual_pass(self):
        self.edit("Login")                                       # apply 1, tested by the last pass
        self.pass_saw(1)
        self.post(APPLY, {"eSpaceName": "S", "code": THEME_APPLY}, SAVED)    # apply 2: theme CSS only
        self.merge()
        self.publish()
        _, ch, _ = tool(self.root, "changed-units", "--run-dir", self.run_)
        self.assertEqual(ch["applies"], [])                      # the merge window is empty once merged: the scope cannot use it
        r, saved = self.scope()
        self.assertEqual((r["mode"], r["screens"]), ("visual", self.UNITS))
        self.assertEqual((saved["mode"], saved["throughApply"]), ("visual", 2))

    def test_a_change_the_pass_has_not_seen_is_a_behaviour_pass_of_its_screen(self):
        self.pass_saw(0)
        self.post(APPLY, {"eSpaceName": "S", "code": THEME_APPLY}, SAVED)    # apply 1: CSS
        self.edit("Login")                                       # apply 2: logic, not tested yet
        r, _ = self.scope()
        self.assertEqual((r["mode"], r["screens"]), ("behaviour", ["Login"]))
        self.pass_saw(2)
        r, _ = self.scope()
        self.assertEqual((r["mode"], r["screens"]), ("behaviour", []))   # nothing since the pass: nothing to retest

    def test_an_apply_saved_after_the_publish_is_left_for_the_next_pass(self):
        self.pass_saw(0)
        self.edit("Login")                                       # apply 1: merged and published
        self.merge()
        self.publish()
        self.edit("Login")                                       # apply 2: after the publish, not in the build the pass tests
        _, saved = self.scope()
        self.assertEqual(saved["throughApply"], 1)
        self.pass_saw(saved["throughApply"])
        _, ch, _ = tool(self.root, "changed-units", "--run-dir", self.run_, "--since-pass")
        self.assertEqual(ch["window"], [2])

    def test_with_nothing_published_a_scope_marks_no_apply_seen(self):
        self.edit("Login")
        _, saved = self.scope()
        self.assertEqual(saved["throughApply"], 0)

    def test_a_pass_with_no_through_apply_counts_only_the_published_applies(self):
        self.edit("Login")                                       # apply 1: published
        self.merge()
        self.publish()
        self.edit("Login")                                       # apply 2: saved before the pass, never published
        time.sleep(1.1)                                          # publishes.log stamps hold whole seconds
        w(self.run_ / "runtime-check.json", {"passes": [{"at": time.time(), "keys": [], "mode": "behaviour", "screens": []}]})
        _, ch, _ = tool(self.root, "changed-units", "--run-dir", self.run_, "--since-pass")
        self.assertEqual(ch["window"], [2])



# ScopeSinceThePass inherits OneClassification for its helpers only and keeps its setup, so the inherited tests would run a second time
# unchanged: run its own tests only.
for _name in [n for n in dir(OneClassification) if n.startswith("test_") and n not in ScopeSinceThePass.__dict__]:
    setattr(ScopeSinceThePass, _name, None)

if __name__ == "__main__":
    unittest.main()
