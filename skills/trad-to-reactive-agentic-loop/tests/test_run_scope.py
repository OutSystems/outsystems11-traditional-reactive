"""Tests for run_scope.py: the hooks follow the run, not the session.

Run from the skill folder:  python -m unittest discover -s tests   (or: python tests/test_run_scope.py)
Every hook case runs the real scripts as subprocesses against a throw-away project folder. A run is active while the run folder
t2r-runs/current.json names exists and its module.json does not say "active": false; it belongs to the session that first sends a hook event after reset-run, and
the run log logs another module's applies as producer fixes, which the merge gate lets through when fast path or audited clean.
"""
import importlib, json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)

HERE = Path(__file__).resolve().parent
SCRIPTS = next(p for p in [HERE, HERE.parent / "scripts"] if (p / "run_scope.py").exists())
GATE, LOG, CAPTURE = SCRIPTS / "merge_gate.py", SCRIPTS / "run_log.py", SCRIPTS / "capture_return.py"
DECISIONS, GUARD, TOOL = SCRIPTS / "decision_log.py", SCRIPTS / "file_guard.py", SCRIPTS / "t2r_tools.py"
MERGE, APPLY = "mcp__servicestudio__omlMerge", "mcp__servicestudio__applyModelApiCode"
RETURN = {"role": "security", "auditedUnits": ["Header", "Login"], "summary": "", "findings": [], "confirmedClean": []}


def py(script, root, evt=None, args=()):
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root)}
    if Path(script).name == "t2r_tools.py":   # reset-run / end-run run only on hook.sh's run_control route, which sets this
        env["T2R_RUN_CONTROL"] = "1"
    r = subprocess.run([sys.executable, str(script), *args], input=json.dumps(evt if evt is not None else {}),
                       capture_output=True, text=True, env=env)
    return r.returncode, r.stdout, r.stderr


def merge(module=None, session=None, nested=False):
    evt = {"hook_event_name": "PreToolUse", "tool_name": MERGE, "tool_input": {}}
    if module:
        evt["tool_input"] = {"input": {"eSpaceName": module}} if nested else {"eSpaceName": module}
    if session:
        evt["session_id"] = session
    return evt


def publish(module=None, nested=False):
    evt = merge(module, nested=nested)
    evt["tool_name"] = "mcp__servicestudio__omlPublish"
    return evt


def agent_event(session=None):
    evt = {"hook_event_name": "PostToolUse", "tool_name": "Agent", "tool_use_id": "toolu_1",
           "tool_input": {"subagent_type": "t2r-security-analyst", "prompt": "Audit", "description": "audit"},
           "tool_response": {"status": "completed", "agentId": "a1", "content": json.dumps(RETURN)}}
    if session:
        evt["session_id"] = session
    return evt


class Scope(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name)
        self.run_ = run_of(self.root)
        self.run_.mkdir()
        (self.run_ / "ledger.json").write_text('{"history": []}', encoding="utf-8")
        (self.run_ / "units.json").write_text('{"units": ["Header", "Login"]}', encoding="utf-8")
        if self.SEED_APPLY:   # an apply that changed a unit the audit reads: a merge then needs a Security return
            self.seed_apply()

    SEED_APPLY = True

    def seed_apply(self):
        (self.run_ / "applies").mkdir()
        (self.run_ / "applies" / "1.json").write_text(json.dumps({"tool_input": {"code": 'eSpace => { eSpace.ServerActions.Named("Login").Public = false; }'}}), encoding="utf-8")
        (self.run_ / "last-apply").write_text("", encoding="utf-8")

    def tearDown(self):
        self._t.cleanup()

    def module(self, **v):
        (self.run_ / "module.json").write_text(json.dumps(v), encoding="utf-8")

    def meta(self):
        return json.loads((self.run_ / "module.json").read_text(encoding="utf-8"))

    def gate(self, evt):
        return py(GATE, self.root, evt)[0]


class Gate(Scope):
    def test_an_ended_run_lets_every_merge_through_and_counts_nothing(self):
        self.module(name="ModA", active=False, session=None)
        self.assertEqual(self.gate(merge("ModA")), 0)          # no Security return, still allowed
        self.assertEqual(self.gate(merge()), 0)
        self.assertFalse((state_of(self.root)).exists())

    def test_another_session_cannot_merge_the_runs_module(self):
        # a backgrounded or continued session gets a new id: its merge of the run's module must not pass unguarded
        self.module(name="ModA", active=True, session="A")
        self.assertEqual(self.gate(merge("ModA", session="B")), 2)
        self.assertEqual(self.gate(merge("ModA", session="B", nested=True)), 2)
        self.assertEqual(self.gate(merge("ModB", session="B")), 0)   # another module is still not this gate's business
        self.assertEqual(self.gate(merge("ModA", session="A")), 2)   # the run's own session: no Security return, blocked
        self.assertEqual(self.meta()["session"], "A")                # the claim is not taken over by the other session

    STYLE = 'eSpace => { eSpace.Themes.Named("T").StyleSheet = ".a { color: red; }"; }'
    SCRIPT = 'eSpace => { var b = eSpace.Blocks.Named("Sparkline_Generic"); b.RequiredScripts.Add(eSpace.Scripts.Named("jquery_slim_min")); }'

    def producer_apply(self, code, module="ModB"):
        evt = {"hook_event_name": "PostToolUse", "tool_name": APPLY, "tool_input": {"input": {"eSpaceName": module, "code": code}},
               "tool_response": {"mutatedOmlPath": "/tmp/x-out.oml", "exceptionMessage": ""}}
        self.assertEqual(py(LOG, self.root, evt)[0], 0)

    def producer_merged(self, module="ModB"):
        evt = {**merge(module, nested=True), "hook_event_name": "PostToolUse", "tool_response": {"merged": True}}
        self.assertEqual(py(LOG, self.root, evt)[0], 0)

    def security_return(self, text):
        import time
        time.sleep(0.05)
        (self.run_ / "security-9.json").write_text(json.dumps({**RETURN, "capturedBy": "hook", "auditedUnits": [text]}), encoding="utf-8")

    def test_a_producer_fix_is_logged_apart_from_the_runs_module(self):
        self.module(name="ModA", active=True, session=None)
        self.producer_apply(self.SCRIPT)
        self.assertTrue((self.run_ / "producers" / "ModB" / "applies" / "1.json").is_file())
        self.assertEqual(sorted(p.name for p in (self.run_ / "applies").iterdir()), ["1.json"])   # the run's own applies untouched

    def test_a_styling_only_producer_fix_merges_and_publishes(self):
        self.module(name="ModA", active=True, session=None)
        self.assertEqual(self.gate(merge("ModB", nested=True)), 2)     # nothing logged for ModB: nothing to merge
        self.producer_apply(self.STYLE)
        for evt in (merge("ModB", nested=True), publish("ModB", nested=True)):
            self.assertEqual(self.gate(evt), 0, evt)
        self.assertFalse((state_of(self.root) / "gate-passes.log").exists())   # the run's merges are not spent

    def test_a_producer_fix_that_changes_more_than_styling_needs_a_clean_security_return_on_it(self):
        self.module(name="ModA", active=True, session=None)
        self.producer_apply(self.SCRIPT)
        rc, _, err = py(GATE, self.root, merge("ModB", nested=True))
        self.assertEqual(rc, 2)
        self.assertIn("t2r-security-analyst", err)
        self.security_return("Header")                                  # about the run's own module: not this producer's
        self.assertEqual(self.gate(merge("ModB", nested=True)), 2)
        self.security_return("ModB.Sparkline_Generic")
        self.assertEqual(self.gate(merge("ModB", nested=True)), 0)
        self.producer_merged()
        self.producer_apply(self.SCRIPT)                                # a later fix needs a newer return
        self.assertEqual(self.gate(merge("ModB", nested=True)), 2)

    def test_a_producer_has_its_own_merge_cap(self):
        self.module(name="ModA", active=True, session=None)
        for _ in range(5):
            self.producer_apply(self.STYLE)
            self.assertEqual(self.gate(merge("ModB", nested=True)), 0)
            self.producer_merged()
        self.producer_apply(self.STYLE)
        rc, _, err = py(GATE, self.root, merge("ModB", nested=True))
        self.assertEqual(rc, 2)
        self.assertIn("5 times", err)

    def test_outside_a_run_another_modules_merge_is_not_this_gates_business(self):
        self.module(name="ModA", active=True, session=None)
        self.assertEqual(self.gate({**merge("ModB"), "tool_name": "mcp__servicestudio__getScreen"}), 0)   # reads are not affected
        self.assertEqual(self.gate(publish("ModA")), 0)          # a publish of the run's own module follows its gated merge
        self.module(name="ModA", active=False, session=None)
        self.assertEqual(self.gate(merge("ModB")), 0)            # no active run
        self.assertEqual(self.gate(publish("ModB")), 0)

    def test_only_the_runs_module_is_audited(self):
        self.module(name="ModA", active=True, session=None)
        self.assertEqual(self.gate(merge("ModA")), 2)
        self.assertEqual(self.gate(merge("ModA", nested=True)), 2)
        self.assertEqual(self.gate(merge()), 2)                 # a merge that names no module counts as the run's own

    def test_a_folder_without_a_complete_module_json_stays_guarded(self):
        self.assertEqual(self.gate(merge("Anything", session="X")), 2)     # no module.json
        self.module(key="k", name="ModA", startedAt="2026-10-23T00:00:00+00:00")
        self.assertEqual(self.gate(merge("ModA", session="X")), 2)         # module.json without "active"
        self.assertNotIn("session", self.meta())                           # and is never claimed
        (self.run_ / "module.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(self.gate(merge("ModA", session="X")), 2)         # unreadable: guarded too

    def test_no_run_folder_lets_the_merge_through(self):
        shutil.rmtree(self.run_)
        self.assertEqual(self.gate(merge("ModA")), 0)


class Claim(Scope):
    def test_the_first_event_claims_the_run_for_its_session(self):
        self.module(name="ModA", active=True, session=None)
        self.assertEqual(self.gate(merge("ModA", session="S")), 2)
        self.assertEqual(self.meta()["session"], "S")
        self.assertEqual(self.meta()["name"], "ModA")
        self.assertFalse((self.run_ / ".module.json.tmp").exists())

    def test_an_event_without_a_session_claims_nothing(self):
        self.module(name="ModA", active=True, session=None)
        self.gate(merge("ModA"))
        self.assertIsNone(self.meta()["session"])

    def test_once_claimed_another_session_is_not_logged(self):
        self.module(active=True, session=None)
        py(DECISIONS, self.root, {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}, "session_id": "S"})
        py(DECISIONS, self.root, {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": "pwd"}, "session_id": "T"})
        rows = [json.loads(l) for l in (self.run_ / "decision-log.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["session"] for r in rows], ["S"])


class RunLog(Scope):
    SEED_APPLY = False

    def logged(self):
        return (self.run_ / "merges.log").exists() or (self.run_ / "applies").exists() or (self.run_ / "last-apply").exists()

    def post(self, tool, module=None):
        evt = {"hook_event_name": "PostToolUse", "tool_name": tool, "tool_input": {"eSpaceName": module} if module else {},
               "tool_response": {"merged": True}}
        return py(LOG, self.root, evt)

    def test_an_ended_run_logs_nothing(self):
        self.module(name="ModA", active=False)
        self.assertEqual(self.post(MERGE, "ModA")[0], 0)
        self.assertEqual(self.post(APPLY, "ModA")[0], 0)
        self.assertFalse(self.logged())

    def test_another_module_is_not_logged(self):
        self.module(name="ModA", active=True, session=None)
        self.assertEqual(self.post(MERGE, "ModB")[0], 0)
        self.assertEqual(self.post(APPLY, "ModB")[0], 0)
        self.assertFalse(self.logged())
        self.assertEqual(self.post(APPLY, "ModA")[0], 0)
        self.assertTrue((self.run_ / "applies" / "1.json").is_file())

    def test_no_run_folder_logs_nothing(self):
        other = self.root / "elsewhere"
        other.mkdir()
        rc, _, err = py(LOG, other, {"tool_name": APPLY, "tool_input": {}})
        self.assertEqual(rc, 0, err)
        self.assertEqual(list(other.iterdir()), [])


class DecisionAndCapture(Scope):
    def test_an_ended_run_gets_no_decision_line(self):
        self.module(active=False)
        self.assertEqual(py(DECISIONS, self.root, {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": "git status"}})[0], 0)
        self.assertFalse((self.run_ / "decision-log.jsonl").exists())

    def test_an_ended_run_saves_no_return(self):
        self.module(active=False)
        self.assertEqual(py(CAPTURE, self.root, agent_event())[0], 0)
        stop = {"hook_event_name": "SubagentStop", "agent_id": "a2", "agent_type": "t2r-security-analyst", "last_assistant_message": json.dumps(RETURN)}
        self.assertEqual(py(CAPTURE, self.root, stop)[0], 0)
        self.assertFalse((self.run_ / "returns").exists())
        self.assertFalse(list(self.run_.glob("security-*.json")))

    def test_an_active_run_still_saves_the_return(self):
        self.module(active=True, session=None)
        self.assertEqual(py(CAPTURE, self.root, agent_event(session="S"))[0], 0)
        self.assertTrue((self.run_ / "security-1.json").is_file())


class FileGuardScope(Scope):
    def guard(self, tool, **ti):
        return py(GUARD, self.root, {"tool_name": tool, "tool_input": ti})[0]

    def test_an_ended_run_protects_nothing(self):
        self.module(active=False)
        self.assertEqual(self.guard("Write", file_path=str(self.run_ / "merges.log")), 0)
        self.assertEqual(self.guard("Bash", command="echo 1 > t2r-runs/M_1/run/merges.log"), 0)

    def test_an_active_run_protects_the_run_files_and_module_json(self):
        self.module(active=True, session=None)
        self.assertEqual(self.guard("Write", file_path=str(self.run_ / "merges.log")), 2)
        self.assertEqual(self.guard("Write", file_path=str(self.run_ / "module.json")), 2)
        self.assertEqual(self.guard("Write", file_path=str(self.run_ / ".module.json.tmp")), 2)
        self.assertEqual(self.guard("Bash", command="echo {} > t2r-runs/M_1/run/module.json"), 2)
        self.assertEqual(self.guard("Bash", command="python -c x t2r-runs/M_1/run/.module.json.tmp"), 2)

    def test_a_folder_without_module_json_is_protected(self):
        self.assertEqual(self.guard("Write", file_path=str(self.run_ / "merges.log")), 2)

    def test_end_run_is_not_on_the_safe_list(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            fg = importlib.import_module("file_guard")
        finally:
            sys.path.pop(0)
        self.assertIsNone(fg.HELPER.match('bash "${CLAUDE_SKILL_DIR}/scripts/hook.sh" t2r_tools end-run'))
        self.assertIsNone(fg.HELPER.match('bash "${CLAUDE_SKILL_DIR}/scripts/hook.sh" run_control end-run'))


class Tools(Scope):
    def tool(self, *args):
        rc, out, err = py(TOOL, self.root, None, args)
        return rc, (json.loads(out) if out.strip() else None), err

    def fresh(self):
        shutil.rmtree(self.run_)

    def test_reset_run_marks_the_run_active_and_unclaimed(self):
        self.fresh()
        self.assertEqual(self.tool("reset-run")[0], 2)   # no key given and none to inherit: never a module.json with null key
        self.assertFalse(self.run_.exists())
        self.assertEqual(self.tool("reset-run", "--module-key", "k-1", "--module-name", "ModA")[0], 0)
        m = json.loads((self.root / "t2r-runs" / "ModA_k-1" / "run" / "module.json").read_text(encoding="utf-8"))   # its own folder
        self.assertEqual((m["active"], m["session"], m["key"], m["name"]), (True, None, "k-1", "ModA"))

    def report(self, text="NOT started: test"):
        (self.run_ / "report.md").write_text(text, encoding="utf-8")

    def test_end_run_writes_active_false_and_keeps_the_module(self):
        self.module(key="k-1", name="ModA", active=True, session="S")
        self.report()
        rc, out, err = self.tool("end-run")
        self.assertEqual(rc, 0, err)
        self.assertEqual((out["ended"], out["module"], out["runFolder"]), (True, "ModA", str(self.run_)))
        m = self.meta()
        self.assertEqual((m["active"], m["key"], m["name"], m["session"]), (False, "k-1", "ModA", "S"))
        self.assertEqual(self.gate(merge("ModA", session="S")), 0)

    def test_end_run_deletes_the_browser_profiles_the_passes_used(self):
        self.module(key="k-1", name="ModA", active=True, session="S")
        self.report()
        prof = self.root / "scratch" / "profile"
        (prof / "Default").mkdir(parents=True)
        (self.root / "t2r-runs" / "browser-profiles.json").write_text(json.dumps([str(prof)]))
        rc, out, err = self.tool("end-run")
        self.assertEqual(rc, 0, err)
        self.assertFalse(prof.exists())
        self.assertEqual(out["browserProfilesRemoved"], [str(prof)])

    def test_end_run_on_a_folder_without_module_json_creates_it(self):
        self.report()
        self.assertEqual(self.tool("end-run")[0], 0)
        m = self.meta()
        self.assertTrue(m.pop("endedAt"))   # a follow-up needs a prompt the user typed after this time
        self.assertEqual(m, {"active": False})
        self.assertEqual(self.gate(merge("ModA")), 0)

    def test_end_run_without_a_run_folder_is_bad_input(self):
        self.fresh()
        self.assertEqual(self.tool("end-run")[0], 2)
        self.assertFalse(self.run_.exists())

    def test_resume_reactivates_an_ended_run(self):
        self.module(key="k-1", name="ModA", active=False, session="S")
        rc, out, err = self.tool("reset-run", "--resume")
        self.assertEqual(rc, 0, err)
        m = self.meta()
        self.assertEqual((m["active"], m["session"], m["key"], m["name"]), (True, None, "k-1", "ModA"))
        self.assertEqual(self.gate(merge("ModA", session="T")), 2)     # active again, and claimed by the next session
        self.assertEqual(self.meta()["session"], "T")

    def test_resume_of_a_folder_without_module_json_adds_the_fields(self):
        rc, _, err = self.tool("reset-run", "--resume")
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.meta(), {"active": True, "session": None})


class Helpers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SCRIPTS))
        try:
            cls.rs = importlib.import_module("run_scope")
        finally:
            sys.path.pop(0)

    def test_event_module_reads_both_shapes(self):
        em = self.rs.event_module
        self.assertEqual(em({"tool_input": {"eSpaceName": " ModA "}}), "ModA")
        self.assertEqual(em({"tool_input": {"input": {"eSpaceName": "ModB"}}}), "ModB")
        for evt in [{}, {"tool_input": "x"}, {"tool_input": {"eSpaceName": ""}}, {"tool_input": {"eSpaceName": 5}}, None, []]:
            self.assertIsNone(em(evt), evt)

    def test_same_module_counts_an_unnamed_side_as_the_runs_own(self):
        sm = self.rs.same_module
        self.assertTrue(sm({"tool_input": {}}, {"name": "ModA"}))
        self.assertTrue(sm({"tool_input": {"eSpaceName": "ModB"}}, {}))
        self.assertTrue(sm({"tool_input": {"eSpaceName": "ModB"}}, {"name": None}))
        self.assertTrue(sm({"tool_input": {"eSpaceName": "ModA"}}, {"name": "ModA"}))
        self.assertFalse(sm({"tool_input": {"eSpaceName": "ModB"}}, {"name": "ModA"}))



class ProjectFolder(unittest.TestCase):
    """run_paths.project_dir: a folder inside a skill is never the project (a command run from the skill's reference folder once made
    <skill>/reference/t2r-runs/ and lost the run)."""
    def project(self, cwd):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
        import run_paths
        saved = {k: os.environ.pop(k, None) for k in ("CLAUDE_PROJECT_DIR", "COPILOT_PROJECT_DIR")}
        try:
            return run_paths.project_dir({"cwd": cwd})
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v

    def test_a_skill_folder_gives_the_folder_that_holds_its_claude_folder(self):
        root = Path(tempfile.gettempdir()) / "proj"
        self.assertEqual(self.project(str(root / ".claude" / "skills" / "s" / "reference")), root)
        self.assertEqual(self.project(str(root / ".copilot" / "skills" / "s")), root)
        self.assertEqual(self.project(str(root / "src")), root / "src")      # any other folder is taken as it is
        self.assertEqual(self.project(str(root / ".claude")), root / ".claude")


if __name__ == "__main__":
    unittest.main()
