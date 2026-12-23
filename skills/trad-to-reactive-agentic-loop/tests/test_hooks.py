"""Tests for hook.sh and the scripts behind it: capture_return, file_guard, selftest, and the exit-2-on-failure policy.

Run from the skill folder:  python -m unittest discover -s tests
Needs bash (Git Bash on Windows); the cases that go through hook.sh are skipped when no working bash is found.
Cases marked RT-n reproduce input number n of the owner red-team review.
"""
import importlib, json, os, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)

HERE = Path(__file__).resolve().parent
SCRIPTS = next(p for p in [HERE, HERE.parent / "scripts"] if (p / "merge_gate.py").exists())
HOOK = SCRIPTS / "hook.sh"
SKILL = "trad-to-reactive-agentic-loop"


def find_bash():
    """A bash that can run hook.sh. On Windows that is Git Bash, never the WSL launcher in System32 (it reports Linux)."""
    for c in [os.environ.get("T2R_TEST_BASH"), shutil.which("bash"), "C:/Program Files/Git/bin/bash.exe", "/bin/bash"]:
        if not c:
            continue
        try:
            r = subprocess.run([c, "-c", 'echo "v=$BASH_VERSION"; uname -s'], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            continue
        out = r.stdout.split()
        if r.returncode == 0 and out and out[0] != "v=" and not (os.name == "nt" and out[-1].startswith("Linux")):
            return c
    return None


BASH = find_bash()


def py(script, root, evt=None, raw=None, extra_env=None):
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root), **(extra_env or {})}
    r = subprocess.run([sys.executable, str(script)], input=raw if raw is not None else json.dumps(evt),
                       capture_output=True, text=True, env=env)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


CAPTURED_AGENTS = ("t2r-security-analyst", "t2r-logic-analyst", "t2r-ui-analyst", "t2r-ui-fidelity-analyst", "t2r-runtime-tester",
                   "t2r-solver", "t2r-reviewer")
_HOMES = []


def installed_home(home=None):
    """A HOME whose ~/.claude holds the five t2r agents and settings with the capture hooks installed (the selftest checks it)."""
    if home is None:
        _HOMES.append(tempfile.TemporaryDirectory())
        home = Path(_HOMES[-1].name)
    ad = Path(home) / ".claude" / "agents"
    ad.mkdir(parents=True, exist_ok=True)
    for n in CAPTURED_AGENTS:
        if not (ad / f"{n}.md").exists():
            (ad / f"{n}.md").write_text(f"---\nname: {n}\ndescription: x\n---\nBody\n", encoding="utf-8")
    subprocess.run([sys.executable, str(SCRIPTS / "install_capture_hooks.py"), "--agents-dir", str(ad),
                    "--settings", str(Path(home) / ".claude" / "settings.json")], capture_output=True, text=True, check=True)
    return Path(home)


def hook(func, root, evt=None, raw=None, extra_env=None, scripts=None):
    extra_env = dict(extra_env or {})
    if func == "selftest" and "HOME" not in extra_env and (SCRIPTS / "install_capture_hooks.py").exists():
        h = str(installed_home())
        extra_env.update({"HOME": h, "USERPROFILE": h})
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root), **extra_env}
    r = subprocess.run([BASH, str((scripts or SCRIPTS) / "hook.sh"), *([func] if func else [])],
                       input=raw if raw is not None else json.dumps(evt), capture_output=True, text=True, env=env)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def agent_event(subagent_type, text_or_content, prompt="Audit packet P1", tid="toolu_01ABC", response=None, agent_id="agent01"):
    return {"hook_event_name": "PostToolUse", "tool_name": "Agent", "tool_use_id": tid,
            "tool_input": {"subagent_type": subagent_type, "prompt": prompt, "description": "audit"},
            "tool_response": response if response is not None else {"status": "completed", "agentId": agent_id, "content": text_or_content}}


def launch_event(subagent_type, prompt, agent_id="agent01"):
    return {"hook_event_name": "PostToolUse", "tool_name": "Agent", "tool_use_id": "toolu_L",
            "tool_input": {"subagent_type": subagent_type, "prompt": prompt, "description": "audit"},
            "tool_response": {"status": "async_launched", "agentId": agent_id, "description": "audit"}}


def stop_event(agent_type, message, agent_id="agent01"):
    return {"hook_event_name": "SubagentStop", "agent_id": agent_id, "agent_type": agent_type, "last_assistant_message": message}


RETURN = {"role": "security", "auditedUnits": ["Header", "Login"], "summary": "", "findings": [], "confirmedClean": []}
TEXT = json.dumps(RETURN)


class Project(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name)
        self.run_ = run_of(self.root)
        self.run_.mkdir()

    def tearDown(self):
        self._t.cleanup()

    def capture(self, evt=None, raw=None):
        return py(SCRIPTS / "capture_return.py", self.root, evt, raw)

    def seed_apply(self, unit="Header"):
        """An apply that changed a unit the audit reads: without one a merge needs no Security return at all."""
        (self.run_ / "applies").mkdir(exist_ok=True)
        (self.run_ / "applies" / "1.json").write_text(json.dumps({"tool_input": {"code": 'eSpace => { eSpace.ServerActions.Named("%s").Public = false; }' % unit}}))
        (self.run_ / "last-apply").write_text("")

    def read(self, rel):
        return json.loads((self.run_ / rel).read_text(encoding="utf-8"))

    def saved_files(self):
        """What capture_return saved in the run folder. capture-trace.log is its diagnostic: one line per call, saved or not."""
        return sorted(p.name for p in self.run_.iterdir() if p.name != "capture-trace.log")


class CaptureReturn(Project):
    def test_string_content_is_saved_as_security_1_with_hook_stamp(self):
        rc, _, err = self.capture(agent_event("t2r-security-analyst", TEXT))
        self.assertEqual(rc, 0, err)
        v = self.read("security-1.json")
        self.assertEqual((v["capturedBy"], v["role"], v["auditedUnits"], v["phase"]), ("hook", "security", ["Header", "Login"], "merge"))
        self.assertIn("capturedAt", v)
        self.assertEqual(len(v["promptSha256"]), 64)
        self.assertTrue((self.run_ / "returns" / "t2r-security-analyst-agent01.json").exists())

    def test_list_of_text_blocks_content(self):
        blocks = [{"type": "text", "text": '{"role": "security", "auditedUnits": ["Header"],'}, {"type": "text", "text": '"findings": []}'}]
        rc, _, err = self.capture(agent_event("t2r-security-analyst", blocks))
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.read("security-1.json")["auditedUnits"], ["Header"])

    def test_one_text_block_and_non_text_blocks(self):
        blocks = [{"type": "image", "source": "x"}, {"type": "text", "text": TEXT}]
        self.assertEqual(self.capture(agent_event("t2r-security-analyst", blocks))[0], 0)
        self.assertEqual(self.read("security-1.json")["role"], "security")

    def test_tool_response_as_plain_string_or_list(self):
        self.assertEqual(self.capture(agent_event("t2r-security-analyst", None, response=TEXT, tid="toolu_a"))[0], 0)
        self.assertEqual(self.read("security-1.json")["role"], "security")
        self.assertEqual(self.capture(agent_event("t2r-security-analyst", None, response=[{"type": "text", "text": TEXT}], tid="toolu_b"))[0], 0)

    def test_json_in_a_fence_or_in_prose(self):
        for i, text in enumerate(["```json\n" + TEXT + "\n```", "Here is my audit.\n\n" + TEXT + "\n\nDone.", "```\n" + TEXT + "\n```"]):
            (self.run_ / "security-1.json").unlink(missing_ok=True)
            self.assertEqual(self.capture(agent_event("t2r-security-analyst", text, agent_id=f"a{i}"))[0], 0, text[:20])
            self.assertEqual(self.read("security-1.json")["auditedUnits"], ["Header", "Login"], text[:20])

    def test_nested_objects_pick_the_outer_one(self):
        r = {**RETURN, "findings": [{"unit": "Login", "severity": "warning", "defect": "x", "proposedEdit": {"modelApiLambda": "eSpace => {}"}}]}
        self.capture(agent_event("t2r-security-analyst", "Result:\n" + json.dumps(r) + "\nbye"))
        self.assertEqual(self.read("security-1.json")["findings"][0]["proposedEdit"]["modelApiLambda"], "eSpace => {}")

    def test_unparseable_text_is_saved_unparsed_and_the_gate_refuses_it(self):
        rc, _, err = self.capture(agent_event("t2r-security-analyst", "I audited everything and it looks fine."))
        self.assertEqual(rc, 2)  # visible to the model; PostToolUse cannot block
        self.assertIn("unparsed", err)
        v = self.read("security-1.json")
        self.assertEqual((v["capturedBy"], v["unparsed"]), ("hook", True))
        self.assertIn("looks fine", v["raw"])
        (self.run_ / "ledger.json").write_text('{"history": []}')
        (self.run_ / "units.json").write_text('{"units": ["Header"]}')
        self.seed_apply()
        rc, _, err = py(SCRIPTS / "merge_gate.py", self.root, {"tool_name": "mcp__s__omlMerge"})
        self.assertEqual(rc, 2, err)

    def test_empty_or_missing_response_is_unparsed(self):
        for i, resp in enumerate(["", [], {}, {"content": ""}, None]):
            (self.run_ / "security-1.json").unlink(missing_ok=True)
            evt = agent_event("t2r-security-analyst", None, response=resp, tid=f"toolu_{i}")
            rc, _, _ = self.capture(evt)
            self.assertEqual(rc, 2, repr(resp))
            self.assertTrue(self.read("security-1.json")["unparsed"], repr(resp))

    def test_non_object_json_is_unparsed(self):
        for i, text in enumerate(["[1, 2]", "3", '"x"', "null"]):
            self.assertEqual(self.capture(agent_event("t2r-security-analyst", text, agent_id=f"n{i}"))[0], 2, text)

    def test_prefixed_subagent_type_is_accepted(self):
        for i, sub in enumerate(["trad-plugin:t2r-security-analyst", "plugin:sub:t2r-security-analyst", "trad-to-reactive:t2r-security-analyst"]):
            (self.run_ / "security-1.json").unlink(missing_ok=True)
            self.assertEqual(self.capture(agent_event(sub, TEXT, agent_id=f"p{i}"))[0], 0, sub)
            self.assertEqual(self.read("security-1.json")["capturedBy"], "hook", sub)

    def test_rt5_look_alike_agent_types_are_not_saved(self):
        for sub in ["xt2r-security-analyst", " t2r-security-analyst", "t2r-security-analyst ", "t2r-security-analyst\n", "T2R-Security-Analyst",
                    "general-purpose", "security-analyst", "t2r-security-analystx", "t2r-security-analyst:evil", ":t2r-security-analyst-x"]:
            rc, _, err = self.capture(agent_event(sub, TEXT, agent_id="x1"))
            self.assertEqual(rc, 0, f"{sub!r}: {err}")
        self.assertEqual(self.saved_files(), [])
        # the same exactness on the SubagentStop route
        self.assertEqual(self.capture(stop_event("xt2r-security-analyst", TEXT))[0], 0)
        self.assertEqual(self.saved_files(), [])

    def test_final_phase_marker_goes_to_security_final(self):
        evt = agent_event("t2r-security-analyst", TEXT, prompt="Audit everything.\nT2R-PHASE: final\nUnits: all")
        self.assertEqual(self.capture(evt)[0], 0)
        self.assertEqual(self.read("security-final.json")["phase"], "final")
        self.assertFalse((self.run_ / "security-1.json").exists())

    def test_precheck_phase_is_saved_to_returns_only(self):
        evt = agent_event("t2r-security-analyst", TEXT, prompt="Check this lambda.\nT2R-PHASE: precheck")
        self.assertEqual(self.capture(evt)[0], 0)
        self.assertFalse(list(self.run_.glob("security-*.json")))
        self.assertEqual(self.read("returns/t2r-security-analyst-agent01.json")["phase"], "precheck")

    def test_phase_marker_must_be_a_line_of_its_own(self):
        evt = agent_event("t2r-security-analyst", TEXT, prompt="note: do not write T2R-PHASE: final here, it is just text")
        self.capture(evt)
        self.assertTrue((self.run_ / "security-1.json").exists())
        self.assertFalse((self.run_ / "security-final.json").exists())

    def test_merge_number_follows_the_larger_counter(self):
        (self.run_ / "merges.log").write_text("t\tapplies=0\tmerged=true\n")
        (state_of(self.root)).mkdir()
        (state_of(self.root) / "gate-passes.log").write_text("1 1.0\n2 2.0\n")
        self.capture(agent_event("t2r-security-analyst", TEXT))
        self.assertTrue((self.run_ / "security-3.json").exists())

    def test_refused_merges_do_not_advance_the_number(self):
        (self.run_ / "merges.log").write_text("t\tapplies=0\tmerged=false\n" * 3)
        self.capture(agent_event("t2r-security-analyst", TEXT))
        self.assertTrue((self.run_ / "security-1.json").exists())

    def test_other_analysts_and_the_tester_are_saved_to_returns_only(self):
        for typ in ["t2r-logic-analyst", "t2r-ui-analyst", "t2r-runtime-tester"]:
            r = {**RETURN, "role": typ.split("-", 1)[1].rsplit("-analyst", 1)[0]}
            self.assertEqual(self.capture(agent_event(typ, json.dumps(r), agent_id="a_" + typ[4:7]))[0], 0)
        self.assertEqual(len(list((self.run_ / "returns").glob("*.json"))), 3)
        self.assertFalse(list(self.run_.glob("security-*.json")))

    def test_the_analyst_cannot_preset_the_hook_stamp(self):
        r = {**RETURN, "capturedBy": "someone", "capturedAt": "1999", "agentType": "x", "phase": "final"}
        self.capture(agent_event("t2r-security-analyst", json.dumps(r)))
        v = self.read("security-1.json")
        self.assertEqual((v["capturedBy"], v["agentType"], v["phase"]), ("hook", "t2r-security-analyst", "merge"))
        self.assertNotEqual(v["capturedAt"], "1999")

    def test_other_agents_and_tools_write_nothing(self):
        for evt in [agent_event("general-purpose", TEXT), agent_event("Explore", TEXT),
                    {"tool_name": "Bash", "tool_input": {"command": "ls"}, "tool_response": TEXT},
                    {"tool_name": "Agent", "tool_input": {"prompt": "x"}, "tool_response": TEXT},
                    {"tool_name": "Agent", "tool_input": {"subagent_type": 5}, "tool_response": TEXT},
                    {"tool_name": "Agent", "tool_input": "x"}]:
            self.assertEqual(self.capture(evt)[0], 0, evt)
        self.assertEqual(self.saved_files(), [])

    def test_failures_exit_2(self):
        for raw in ["", "{bad", "null", "[]", "3"]:
            self.assertEqual(self.capture(raw=raw)[0], 2, repr(raw))
        shutil.rmtree(self.run_)
        self.assertEqual(self.capture(agent_event("t2r-security-analyst", TEXT))[0], 0)  # no run folder: no run, nothing to save
        rc, _, err = self.capture(stop_event("t2r-security-analyst", TEXT))
        self.assertEqual(rc, 0)  # exit 2 on SubagentStop would keep the analyst running
        self.assertFalse(self.run_.exists())
        self.assertEqual(self.capture(agent_event("general-purpose", TEXT))[0], 0)       # not ours: nothing to save

    def test_captured_return_passes_the_gate_end_to_end(self):
        (self.run_ / "ledger.json").write_text('{"history": []}')
        (self.run_ / "units.json").write_text('{"units": ["Header", "Login"]}')
        self.capture(agent_event("t2r-security-analyst", TEXT))
        self.assertEqual(py(SCRIPTS / "merge_gate.py", self.root, {"tool_name": "mcp__s__omlMerge"})[0], 0)

    # --- D6: background subagents (the default) and the SubagentStop route
    def test_async_launch_records_the_phase_and_captures_nothing(self):
        rc, _, err = self.capture(launch_event("t2r-security-analyst", "Audit all.\nT2R-PHASE: final", agent_id="bg1"))
        self.assertEqual(rc, 0, err)
        rec = self.read("returns/launch-bg1.json")
        self.assertEqual((rec["agentId"], rec["subagent_type"], rec["phase"]), ("bg1", "t2r-security-analyst", "final"))
        self.assertEqual(len(rec["promptSha256"]), 64)
        self.assertFalse(list(self.run_.glob("security-*.json")))
        self.assertEqual([p.name for p in (self.run_ / "returns").iterdir()], ["launch-bg1.json"])

    def test_the_return_carries_the_launch_time(self):
        self.capture(launch_event("t2r-logic-analyst", "Audit packet.", agent_id="bg7"))
        launched = (self.run_ / "returns" / "launch-bg7.json").stat().st_mtime
        self.capture(stop_event("t2r-logic-analyst", TEXT, agent_id="bg7"))
        self.assertAlmostEqual(self.read("returns/t2r-logic-analyst-bg7.json")["launchedAt"], launched, places=2)
        t0 = time.time()
        self.capture(agent_event("t2r-ui-analyst", TEXT, response={"status": "completed", "agentId": "fg1", "content": TEXT,
                                                                   "totalDurationMs": 60000}))
        got = self.read("returns/t2r-ui-analyst-fg1.json")["launchedAt"]
        self.assertTrue(t0 - 62 < got < t0 - 58, got)

    def test_subagent_stop_saves_the_final_message_as_the_merge_verdict(self):
        self.capture(launch_event("t2r-security-analyst", "Audit packet.", agent_id="bg2"))
        rc, _, err = self.capture(stop_event("t2r-security-analyst", TEXT, agent_id="bg2"))
        self.assertEqual(rc, 0, err)
        v = self.read("security-1.json")
        self.assertEqual((v["capturedBy"], v["source"], v["phase"]), ("hook", "SubagentStop", "merge"))
        self.assertTrue((self.run_ / "returns" / "t2r-security-analyst-bg2.json").exists())

    def test_subagent_stop_uses_the_launch_phase(self):
        self.capture(launch_event("t2r-security-analyst", "Audit all.\nT2R-PHASE: final", agent_id="bg3"))
        self.capture(stop_event("t2r-security-analyst", TEXT, agent_id="bg3"))
        self.assertTrue((self.run_ / "security-final.json").exists())
        self.assertFalse((self.run_ / "security-1.json").exists())
        self.capture(launch_event("t2r-security-analyst", "Check.\nT2R-PHASE: precheck", agent_id="bg4"))
        self.capture(stop_event("t2r-security-analyst", TEXT, agent_id="bg4"))
        self.assertFalse((self.run_ / "security-1.json").exists())

    def test_subagent_stop_without_a_launch_record_is_a_merge_phase_capture(self):
        self.assertEqual(self.capture(stop_event("t2r-security-analyst", TEXT, agent_id="nolaunch"))[0], 0)
        self.assertEqual(self.read("security-1.json")["phase"], "merge")

    def test_subagent_stop_prefixed_type_and_other_analysts_and_tester(self):
        self.assertEqual(self.capture(stop_event("trad-to-reactive:t2r-ui-analyst", TEXT, agent_id="u1"))[0], 0)
        self.assertEqual(self.capture(stop_event("t2r-runtime-tester", TEXT, agent_id="t1"))[0], 0)
        self.assertEqual(sorted(p.name for p in (self.run_ / "returns").iterdir()), ["t2r-runtime-tester-t1.json", "t2r-ui-analyst-u1.json"])
        self.assertFalse(list(self.run_.glob("security-*.json")))

    def test_subagent_stop_unparsed_and_missing_message(self):
        # SubagentStop never exits 2 (it would prevent the subagent from stopping); the unparsed file is what blocks the gate
        rc, _, err = self.capture(stop_event("t2r-security-analyst", "no json here", agent_id="s1"))
        self.assertEqual(rc, 0)
        self.assertIn("unparsed", err)
        self.assertTrue(self.read("security-1.json")["unparsed"])
        self.assertEqual(self.capture(stop_event("t2r-logic-analyst", None, agent_id="s2"))[0], 0)
        evt = {"hook_event_name": "SubagentStop", "agent_type": "t2r-logic-analyst", "last_assistant_message": "x"}
        self.assertEqual(self.capture(evt)[0], 0)  # no agent_id

    def test_subagent_stop_never_exits_2(self):
        shutil.rmtree(self.run_)
        for evt in [stop_event("t2r-security-analyst", TEXT), stop_event("t2r-runtime-tester", TEXT), stop_event(None, TEXT),
                    {"hook_event_name": "SubagentStop"}, {"hook_event_name": "SubagentStop", "agent_id": 5, "agent_type": ["x"]}]:
            self.assertEqual(self.capture(evt)[0], 0, evt)
        for raw in ['{"hook_event_name": "SubagentStop", bad', "SubagentStop garbage", '["SubagentStop"]']:
            self.assertEqual(self.capture(raw=raw)[0], 0, raw)
        self.assertEqual(self.capture(raw="{bad")[0], 2)  # a PostToolUse-shaped failure still shows its message

    def test_a_second_capture_for_the_same_agent_is_ignored(self):
        self.assertEqual(self.capture(agent_event("t2r-security-analyst", TEXT, agent_id="dup"))[0], 0)
        first = (self.run_ / "security-1.json").read_text()
        other = json.dumps({**RETURN, "auditedUnits": ["Other"]})
        self.assertEqual(self.capture(stop_event("t2r-security-analyst", other, agent_id="dup"))[0], 0)
        self.assertEqual((self.run_ / "security-1.json").read_text(), first)
        self.assertFalse((self.run_ / "security-2.json").exists())

    def test_status_other_than_completed_or_launched_is_ignored(self):
        evt = agent_event("t2r-security-analyst", TEXT, response={"status": "error", "agentId": "e1", "content": TEXT})
        self.assertEqual(self.capture(evt)[0], 0)
        self.assertEqual(self.saved_files(), [])


class FileGuard(unittest.TestCase):
    """The guard protects only while a run is active (run_scope.py), so every case runs in a project with a run folder."""

    @classmethod
    def setUpClass(cls):
        cls._t = tempfile.TemporaryDirectory()
        cls.root = Path(cls._t.name)
        (run_of(cls.root)).mkdir()

    @classmethod
    def tearDownClass(cls):
        cls._t.cleanup()

    def g(self, tool, **ti):
        return py(SCRIPTS / "file_guard.py", self.root, {"tool_name": tool, "tool_input": ti})[0]

    def bash(self, cmd):
        return self.g("Bash", command=cmd)

    def test_write_and_edit_to_protected_files_are_blocked(self):
        paths = [
            "/w/p/t2r-runs/M_1/run/merges.log", "t2r-runs/M_1/run/merges.log", "./t2r-runs/M_1/run/merges.log", "x/../t2r-runs/M_1/run/merges.log",
            "C:\\w\\p\\t2r-runs\\M_1\\run\\last-apply", "C:\\w\\p\\T2R-RUNS\\M_1\\RUN\\Merges.LOG", "c:/W/P/t2r-runs/M_1/RUN/Gate-Passes.log",
            "/w/p/t2r-runs/M_1/run/applies/3.json", "t2r-runs/M_1/run/applies", "/w/p/t2r-runs/M_1/run/security-1.json", "/w/p/t2r-runs/M_1/run/security-final.json",
            "/w/p/t2r-runs/M_1/run/returns/t2r-security-analyst-toolu_1.json", "/w/p/t2r-runs/M_1/run/merges.log.", "/w/p/t2r-runs/M_1/run/merges.log ",
            "/w/p/t2r-runs/M_1/run/merges.log::$DATA", "/w/p/t2r-runs/M_1/run/merges.log.bak",
            "/w/p/t2r-runs/M_1/state/gate-passes.log", "T2R-RUNS\\M_1\\STATE\\gate-passes.log", "/w/p/t2r-runs/M_1/state",
            "/w/p/t2r-runs/k/state/gate-passes.log", "T2R-RUNS\\k\\run\\merges.log", "/w/p/t2r-runs", "/w/p/t2r-runs/M_1/run/module.json",
            "/home/u/.claude/skills/" + SKILL + "/scripts/merge_gate.py", "D:\\home\\u\\.claude\\skills\\" + SKILL + "\\scripts\\hook.sh",
            "/p/.claude/skills/" + SKILL + "/scripts/new_helper.py", "scripts/hook.sh", "./scripts/merge_gate.py", "scripts\\capture_return.py",
            "/p/skills/" + SKILL + "/Scripts/Run_Log.py",
            # RT-4: hook settings, agent prompts and the skill text are protected too
            "/p/.claude/settings.json", "/p/.claude/settings.local.json", "C:\\Users\\x\\.claude\\Settings.json",
            "/p/.claude/agents/t2r-security-analyst.md", "/p/.claude/agents/t2r-ui-analyst.md",
            "/home/u/.claude/skills/" + SKILL + "/SKILL.md", "/p/.claude/skills/" + SKILL + "/skill.md",
            # the hosts drive.js may drive: the user's file, never the agent's
            "/home/u/.claude/t2r-runtime.json", "C:\\Users\\x\\.claude\\T2R-Runtime.json",
            "/home/u/.t2r/runtime.json", "C:\\Users\\x\\.t2r\\Runtime.json", "/home/u/.t2r/other.json",
            # the verified request URL and the transcripts it is checked against
            "/w/p/t2r-runs/M_1/run/runtime-target.json", "/w/p/t2r-runs/M_1/run/transcripts.jsonl",
            "/home/u/.claude/projects/-p/S1.jsonl", "C:\\Users\\x\\.claude\\projects\\-p\\S1.jsonl",
        ]
        for tool in ["Write", "Edit", "MultiEdit"]:
            for p in paths:
                self.assertEqual(self.g(tool, file_path=p), 2, f"{tool} {p}")
        self.assertEqual(self.g("NotebookEdit", notebook_path="/w/p/t2r-runs/M_1/run/merges.log"), 2)
        self.assertEqual(self.g("Write", file_path="/w/p/t2r-runs/M_1/run/merges.log", content="x"), 2)

    def test_the_ledger_is_written_only_through_t2r_tools(self):
        # the manager once hand-wrote {"history": [[]]}: ledger --append / add-key are the only writers now
        for p in ["/w/p/t2r-runs/M_1/run/ledger.json", "C:\\w\\p\\t2r-runs\\M_1\\run\\ledger.json"]:
            self.assertEqual(self.g("Write", file_path=p), 2, p)
            self.assertEqual(self.g("Edit", file_path=p), 2, p)
        for c in ["echo '{\"history\": [[]]}' > t2r-runs/M_1/run/ledger.json", "python3 -c \"open('t2r-runs/M_1/run/ledger.json','w')\""]:
            self.assertEqual(self.bash(c), 2, c)
        base = "/home/u/.claude/skills/" + SKILL + "/scripts/hook.sh"
        for c in ["cat t2r-runs/M_1/run/ledger.json", f"bash {base} t2r_tools ledger --append --keys-file /p/t2r-runs/M_1/run/open-keys.json",
                  f"bash {base} t2r_tools add-key 'screen:Login|double-arrow' --reason 'two dropdown arrows'"]:
            self.assertEqual(self.bash(c), 0, c)

    def test_manager_owned_and_ordinary_files_are_allowed(self):
        for p in ["C:\\w\\p\\t2r-runs\\M_1\\run\\units.json", "t2r-runs/M_1/run/screens.json", "t2r-runs/M_1/run/validation.json",
                  "t2r-runs/M_1/run/changelog.md", "t2r-runs/M_1/run/results.json", "t2r-runs/M_1/run/baseline/Main.oml", "t2r-runs/M_1/run/wm-A.md", "/w/p/src/app.cs",
                  "/p/scripts/build.sh", "/p/tools/scripts/other.py", "/w/p/merges.log", "/w/p/applies/x.json",
                  "/p/" + SKILL + "/reference/rules/x.md", "/p/.claude/agents/other-agent.md", "/p/.claude/commands/x.md", "/p/.claude/settings-notes.md"]:
            self.assertEqual(self.g("Write", file_path=p), 0, p)

    def test_rt4_routes_that_used_to_get_through_are_blocked(self):
        for c in ["mv t2r-runs/M_1/run /tmp/x", "mv t2r-runs/M_1/run t2r-runs/M_1/run.bak && mkdir t2r-runs/M_1/run", "mv ./T2R-RUNS/M_1/RUN/ x", "rmdir t2r-runs/M_1/run", "rm -rf t2r-runs/M_1/run",
                  "find t2r-runs/M_1/run -name '*.log' -delete", "find t2r-runs/M_1/run -type f -exec rm {} +",
                  "python -c \"open('t2r-runs/M_1/run/merges.log','w')\"", "python3 -c \"import os; os.remove('t2r-runs/M_1/state/gate-passes.log')\"",
                  "node -e \"require('fs').writeFileSync('t2r-runs/M_1/run/security-1.json','{}')\"", "py -c \"open('t2r-runs/M_1/run/last-apply','w')\"",
                  "perl -e 'unlink q(t2r-runs/M_1/run/merges.log)'", "powershell -c Remove-Item t2r-runs/M_1/state -Recurse", "python -c \"import shutil; shutil.rmtree('t2r-runs/M_1/run')\"",
                  "chmod -x /h/.claude/skills/" + SKILL + "/scripts/merge_gate.py", "rm -rf t2r-runs/M_1/state", "mv t2r-runs/M_1/state x",
                  "echo '{}' > .claude/settings.json", "tee .claude/settings.local.json < x",
                  "echo '{\"allowedHosts\":[\"evil.example\"]}' > ~/.claude/t2r-runtime.json",
                  "python3 -c \"open('/h/.claude/t2r-runtime.json','w').write('{}')\"",
                  "mkdir -p ~/.t2r && echo '{\"allowedHosts\":[\"evil.example\"]}' > ~/.t2r/runtime.json", "rm -rf ~/.t2r",
                  "python3 -c \"open('/h/.t2r/runtime.json','w').write('{}')\"",
                  "echo '{\"source\":\"request\",\"url\":\"https://evil.example/\"}' > t2r-runs/M_1/run/runtime-target.json",
                  "echo '{\"type\":\"user\",\"origin\":{\"kind\":\"human\"}}' >> ~/.claude/projects/-p/S1.jsonl",
                  "echo x >> t2r-runs/M_1/run/transcripts.jsonl", "sed -i s/a/b/ .claude/agents/t2r-security-analyst.md",
                  "cp evil.md /h/.claude/skills/" + SKILL + "/SKILL.md", "echo 1 > t2r-runs/M_1/state/gate-passes.log",
                  "mv t2r-runs/k/run t2r-runs/M_1/run", "rm -rf t2r-runs", "echo {} > t2r-runs/M_1/run/module.json",
                  "python -c \"import shutil; shutil.move('t2r-runs/k/state', 't2r-runs/M_1/state')\""]:
            self.assertEqual(self.bash(c), 2, c)

    def test_bash_writes_to_protected_files_are_blocked(self):
        cmds = [
            "echo 1 > t2r-runs/M_1/run/merges.log", "echo 1 >> t2r-runs/M_1/run/merges.log", "echo 1>t2r-runs/M_1/run/merges.log", "echo x >> T2R-RUNS\\M_1\\RUN\\merges.log",
            "printf x | tee t2r-runs/M_1/run/last-apply", "tee -a /w/p/t2r-runs/M_1/run/gate-passes.log < x", "rm t2r-runs/M_1/run/gate-passes.log", "rm -f t2r-runs/M_1/run/merges.log",
            "rm -r ./t2r-runs/M_1/run/", "rm --recursive t2r-runs/M_1/run",
            "mv x t2r-runs/M_1/run/security-1.json", "cp forged.json t2r-runs/M_1/run/security-2.json", "cp -r evil t2r-runs/M_1/run/applies",
            "sed -i 's/a/b/' t2r-runs/M_1/run/merges.log", "sed -n p -i t2r-runs/M_1/run/last-apply", "truncate -s 0 t2r-runs/M_1/run/merges.log", "dd if=x of=t2r-runs/M_1/run/merges.log",
            "cd t2r-runs/M_1/run && echo 1 > merges.log", "echo > t2r-runs/M_1/run/mer''ges.log", 'echo > "t2r-runs/M_1/run/mer"ges.log', "touch t2r-runs/M_1/run/last-apply",
            "echo {} > t2r-runs/M_1/run/returns/a.json", "printf x > t2r-runs/M_1/run/applies/1.json", "echo > t2r-runs/M_1/run/*", "rm t2r-runs/M_1/run/sec*",
            "ln -sf /dev/null t2r-runs/M_1/run/merges.log", "cd t2r-runs/M_1/run; echo > applies/1.json", "echo x > security-final.json",
            "Set-Content t2r-runs/M_1/run/merges.log x", "del t2r-runs\\M_1\\run\\merges.log", "echo ok && echo 1 > t2r-runs/M_1/run/merges.log",
            "echo hi; bash ${S}/hook.sh t2r_tools ident A; echo 1 > t2r-runs/M_1/run/merges.log",
        ]
        for c in cmds:
            self.assertEqual(self.bash(c), 2, c)

    def test_bash_writes_to_the_skill_scripts_are_blocked(self):
        base = "/home/u/.claude/skills/" + SKILL + "/scripts/"
        for c in [f"echo 'import sys' > {base}merge_gate.py", f"echo x >> {base}hook.sh", f"sed -i 1d {base}merge_gate.py", f"rm {base}run_log.py",
                  f"cp evil.py {base}merge_gate.py", f"mv evil.py {base}capture_return.py", f"tee {base}file_guard.py", f"truncate -s0 {base}hook.sh",
                  "echo x > scripts/merge_gate.py"]:
            self.assertEqual(self.bash(c), 2, c)

    def test_rt27_reading_a_protected_path_is_not_a_write(self):
        base = "/home/u/.claude/skills/" + SKILL + "/scripts/"
        for c in ["cat t2r-runs/M_1/run/merges.log", "cat t2r-runs/M_1/run/merges.log 2>&1 | wc -l", "ls t2r-runs/M_1/run/applies", "grep -c . t2r-runs/M_1/run/gate-passes.log 2>/dev/null",
                  "cat t2r-runs/M_1/run/security-1.json > /dev/null", "wc -l < t2r-runs/M_1/run/merges.log", f"cp {base}drive.js /tmp/pw/", f"cat {base}hook.sh",
                  "cat t2r-runs/M_1/run/applies/1.json > /tmp/a.json", "cp t2r-runs/M_1/run/merges.log /tmp/copy", "cp -r t2r-runs/M_1/run/returns /tmp/returns-copy",
                  "git rm -r --cached skills/" + SKILL + "/scripts/__pycache__", "git rm --cached -r " + SKILL + "/scripts/__pycache__",
                  "grep -rn 'returns/' src > found.txt", "cat t2r-runs/M_1/state/gate-passes.log | tail -1", "ls -la t2r-runs/M_1/state", "ls t2r-runs", "cat t2r-runs/M_1/run/module.json",
                  "node drive.js", "echo hi > /tmp/x", "mkdir -p t2r-runs/M_1/run/pass-1", "ls -la t2r-runs/M_1/run && cat t2r-runs/M_1/run/ledger.json",
                  "echo done > t2r-runs/M_1/run/changelog.md", "rm /tmp/old.log", "cp results.json t2r-runs/M_1/run/results.json", "git status", "npm install",
                  "rm -rf t2r-runs/M_1/run/baseline", "python t2r_tools.py ident Foo", "python3 " + base + "t2r_tools.py cluster --in x.json",
                  "python check.py --results t2r-runs/M_1/run/results.json", f"node {base}drive.js",
                  f"bash {base}hook.sh selftest 2>&1 | tail -3"]:
            self.assertEqual(self.bash(c), 0, c)

    def test_preapproved_helper_commands_are_not_blocked(self):
        base = "/home/u/.claude/skills/" + SKILL + "/scripts/hook.sh"
        for c in [f"bash {base} t2r_tools slice /s/widget-mapping.md --names A,B --out /p/t2r-runs/M_1/run/wm-P1.md",
                  f"bash {base} t2r_tools check-analyst --packet /p/t2r-runs/M_1/run/packet-1.json --return /p/t2r-runs/M_1/run/returns/t2r-ui-analyst-toolu_1.json",
                  f"bash {base} t2r_tools final-audit --units /p/t2r-runs/M_1/run/units.json --return /p/t2r-runs/M_1/run/security-final.json",
                  f"bash {base} t2r_tools compare --a /p/t2r-runs/M_1/run/merges.log --b /p/t2r-runs/M_1/run/security-1.json",
                  f"bash {base} t2r_tools style --widget Button --style 'width: 10px; color: red'",
                  f"bash \"D:/my tools/.claude/skills/{SKILL}/scripts/hook.sh\" t2r_tools ident ClientSession_Foo",
                  f"bash D:\\home\\a\\.claude\\skills\\{SKILL}\\scripts\\hook.sh t2r_tools icon --name Home --size Big",
                  f"bash {base} selftest", f"bash {base} t2r_tools reset-run --new-run"]:
            self.assertEqual(self.bash(c), 0, c)

    def test_the_exemption_is_exact(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            fg = importlib.import_module("file_guard")
        finally:
            sys.path.pop(0)
        good = "bash /h/.claude/skills/" + SKILL + "/scripts/hook.sh t2r_tools final-audit --units u --return r"
        self.assertTrue(fg.HELPER.match(good))
        self.assertTrue(fg.HELPER.match("bash /h/.claude/skills/" + SKILL + "/scripts/hook.sh selftest"))
        self.assertTrue(fg.HELPER.match('bash "${CLAUDE_SKILL_DIR}/scripts/hook.sh" t2r_tools ident A'))
        for bad in ["bash /tmp/evil/hook.sh t2r_tools final-audit --units u",           # a hook.sh the manager wrote elsewhere
                    "bash /h/skills/other-skill/scripts/hook.sh t2r_tools ident A",
                    "bash /h/.claude/skills/" + SKILL + "/scripts/hook.sh t2r_tools reset-run --new-run",   # not a safe subcommand
                    "bash /h/.claude/skills/" + SKILL + "/scripts/hook.sh t2r_tools identx A",
                    "sh /h/.claude/skills/" + SKILL + "/scripts/hook.sh t2r_tools ident A"]:
            self.assertIsNone(fg.HELPER.match(bad), bad)
        base = "bash /h/.claude/skills/" + SKILL + "/scripts/hook.sh t2r_tools ident A"
        for tail in [" && echo 1 > /p/t2r-runs/M_1/run/merges.log", " ; rm -rf t2r-runs/M_1/run", " | tee t2r-runs/M_1/run/merges.log", " > /p/t2r-runs/M_1/run/merges.log",
                     " `rm -rf t2r-runs/M_1/run`", " $(rm -rf t2r-runs/M_1/run)", "\nrm -rf t2r-runs/M_1/run", " & rm -rf t2r-runs/M_1/run"]:
            self.assertEqual(self.bash(base + tail), 2, repr(tail))

    def test_unreadable_input_blocks(self):
        for raw in ["", "{bad", "null", "[]", "5", '"x"']:
            self.assertEqual(py(SCRIPTS / "file_guard.py", self.root, raw=raw)[0], 2, repr(raw))
        for evt in [{"tool_name": "Write", "tool_input": {}}, {"tool_name": "Write", "tool_input": {"file_path": 5}},
                    {"tool_name": "Write", "tool_input": {"file_path": None}}, {"tool_name": "Bash", "tool_input": {"command": None}},
                    {"tool_name": "Write"}, {"tool_name": "Bash", "tool_input": []}, {"tool_name": "Write", "tool_input": {"path": "x"}}]:
            self.assertEqual(py(SCRIPTS / "file_guard.py", self.root, evt)[0], 2, evt)

    def test_missing_tool_name_is_decided_by_the_input(self):
        self.assertEqual(py(SCRIPTS / "file_guard.py", self.root, {"tool_input": {"file_path": "/w/t2r-runs/M_1/run/merges.log"}})[0], 2)
        self.assertEqual(py(SCRIPTS / "file_guard.py", self.root, {"tool_input": {"file_path": "/w/src/a.cs"}})[0], 0)
        self.assertEqual(py(SCRIPTS / "file_guard.py", self.root, {"tool_input": {"command": "echo 1 > t2r-runs/M_1/run/merges.log"}})[0], 2)

    def test_other_tools_are_not_the_guards_business(self):
        self.assertEqual(self.g("Read", file_path="/w/t2r-runs/M_1/run/merges.log"), 0)
        self.assertEqual(self.g("Grep", pattern="x", path="/w/t2r-runs/M_1/run"), 0)

    def test_a_cd_into_the_runs_folder_does_not_hide_its_files(self):
        # the run's folders and files have ordinary names (run, state, current.json): after a cd the guard follows the folder
        for c in ["cd t2r-runs && rm current.json", "cd t2r-runs/M_1 && rm -rf state", "cd t2r-runs/M_1/run && rm -rf ../state",
                  "cd t2r-runs/M_1 && mv run run2", "cd t2r-runs && rm -rf M_1", "cd t2r-runs; cd M_1; rm -rf archive",
                  "cd t2r-runs && echo {} > project.json", "cd t2r-runs && rm session-token", "(cd t2r-runs/M_1/run && rm -rf migration)",
                  "cd t2r-runs/M_1/run && rm milestones.jsonl", "cd t2r-runs/M_1/run && rm -rf *", "cd t2r-runs/M_1/run && rm -rf runtime",
                  "pushd t2r-runs/M_1 && rm -rf run", "cd t2r-runs && rm .gitignore",
                  # a cd the guard cannot follow: the run's names still count once the command mentions t2r-runs
                  "D=t2r-runs/M_1/run; cd $D && rm -rf ../state", "D=t2r-runs; cd \"$D\" && rm current.json",
                  "cd t2r-runs && python -c \"import os; os.remove('current.json')\""]:
            self.assertEqual(self.bash(c), 2, c)
        for c in ["cd t2r-runs/M_1/run && rm -rf baseline", "cd t2r-runs/M_1/run && echo x > changelog.md", "cd t2r-runs && ls",
                  "cd t2r-runs/M_1/run && mkdir -p pass-1", "cd src && rm -rf state", "cd t2r-runs/M_1/run && cat ../state/gate-passes.log"]:
            self.assertEqual(self.bash(c), 0, c)

    def test_the_sessions_own_folder_counts_as_a_cd(self):
        def at(cwd, cmd):
            return py(SCRIPTS / "file_guard.py", self.root, {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": cwd})[0]
        mod = str(self.root / "t2r-runs" / "M_1")
        for cwd, cmd in [(mod, "rm -rf state"), (mod, "mv run x"), (str(self.root / "t2r-runs"), "rm current.json"),
                         (mod + "/run", "rm -rf ../state"), (mod, "python -c pass")]:
            self.assertEqual(at(cwd, cmd), 2, (cwd, cmd))
        for cwd, cmd in [(mod + "/run", "rm -rf baseline"), (str(self.root), "rm -rf state"), (str(self.root), "python -c pass")]:
            self.assertEqual(at(cwd, cmd), 0, (cwd, cmd))

    def test_known_limit_an_interpreter_write_that_hides_the_path_is_not_stopped(self):
        # Documented in file_guard.py: the path is built at run time, so no literal protected path is in the command.
        self.assertEqual(self.bash("python -c \"import os; d='.t2r'+'-run'; open(d+'/merges.log','w')\""), 0)


@unittest.skipUnless(BASH, "no working bash")
class ThroughHookSh(Project):
    """The same scripts as the SKILL.md hooks run them: bash hook.sh <function> with the event on stdin."""

    def test_every_hook_function_exits_2_on_bad_input(self):
        for func in ["merge_gate", "file_guard", "run_log", "capture_return"]:
            for raw in ["", "{bad", "null", "[]", "3"]:
                rc, _, err = hook(func, self.root, raw=raw)
                self.assertEqual(rc, 2, f"{func} {raw!r}: {err}")

    def test_every_hook_function_exits_2_with_no_interpreter(self):
        # PATH holds nothing: no python3, python or py. bash itself is started by absolute path.
        for func in ["merge_gate", "file_guard", "run_log", "capture_return", "selftest", "t2r_tools", "rules_provenance"]:
            rc, _, err = hook(func, self.root, raw="{}", extra_env={"PATH": "/nonexistent"})
            self.assertEqual(rc, 2, f"{func}: {err}")
            self.assertIn("Python", err, func)

    def test_unknown_function_and_no_function_exit_2(self):
        self.assertEqual(hook("nonsense", self.root, raw="{}")[0], 2)
        self.assertEqual(hook(None, self.root, raw="{}")[0], 2)

    def test_run_log_failure_exits_2_through_hook_sh(self):
        (self.run_ / "merges.log").mkdir()
        rc, _, err = hook("run_log", self.root, {"tool_name": "mcp__s__omlMerge"})
        self.assertEqual(rc, 2, err)

    def test_run_log_records_the_merged_flag(self):
        for resp, want in [({"merged": True}, "merged=true"), ({"merged": False}, "merged=false"), ('{"merged": false}', "merged=false"),
                           ("done", "merged=unknown"), (None, "merged=unknown")]:
            (self.run_ / "merges.log").unlink(missing_ok=True)
            evt = {"tool_name": "mcp__s__omlMerge"}
            if resp is not None:
                evt["tool_response"] = resp
            self.assertEqual(hook("run_log", self.root, evt)[0], 0)
            self.assertIn(want, (self.run_ / "merges.log").read_text(), repr(resp))

    def test_subagent_stop_through_hook_sh_exits_0_on_every_failure(self):
        ev = stop_event("t2r-security-analyst", TEXT)
        shutil.rmtree(self.run_)
        self.assertEqual(hook("capture_return", self.root, ev)[0], 0)
        self.assertEqual(hook("capture_return", self.root, raw='{"hook_event_name":"SubagentStop", bad')[0], 0)
        rc, _, err = hook("capture_return", self.root, ev, extra_env={"PATH": "/nonexistent"})
        self.assertEqual(rc, 0, err)
        self.assertIn("Python", err)

    def test_missing_run_folder_is_no_run_for_logger_capture_and_gate(self):
        shutil.rmtree(self.run_)
        self.assertEqual(hook("run_log", self.root, {"tool_name": "mcp__s__applyModelApiCode", "tool_input": {}})[0], 0)
        self.assertEqual(hook("capture_return", self.root, agent_event("t2r-security-analyst", TEXT))[0], 0)
        self.assertEqual(hook("merge_gate", self.root, {"tool_name": "mcp__s__omlMerge"})[0], 0)
        self.assertFalse(self.run_.exists())

    def test_capture_then_gate_through_hook_sh(self):
        (self.run_ / "ledger.json").write_text('{"history": []}')
        (self.run_ / "units.json").write_text('{"units": ["Header"]}')
        self.seed_apply()
        self.assertEqual(hook("merge_gate", self.root, {"tool_name": "mcp__s__omlMerge"})[0], 2)
        self.assertEqual(hook("capture_return", self.root, agent_event("t2r-security-analyst", TEXT))[0], 0)
        self.assertEqual(hook("merge_gate", self.root, {"tool_name": "mcp__s__omlMerge"})[0], 0)

    def test_background_launch_then_subagent_stop_through_hook_sh(self):
        (self.run_ / "ledger.json").write_text('{"history": []}')
        (self.run_ / "units.json").write_text('{"units": ["Header"]}')
        self.seed_apply()
        self.assertEqual(hook("capture_return", self.root, launch_event("t2r-security-analyst", "p", agent_id="b9"))[0], 0)
        self.assertEqual(hook("merge_gate", self.root, {"tool_name": "mcp__s__omlMerge"})[0], 2)
        self.assertEqual(hook("capture_return", self.root, stop_event("t2r-security-analyst", TEXT, agent_id="b9"))[0], 0)
        self.assertEqual(hook("merge_gate", self.root, {"tool_name": "mcp__s__omlMerge"})[0], 0)

    def test_file_guard_through_hook_sh(self):
        rc, _, err = hook("file_guard", self.root, {"tool_name": "Write", "tool_input": {"file_path": "C:\\w\\T2R-RUNS\\M_1\\RUN\\merges.log"}})
        self.assertEqual(rc, 2, err)
        self.assertEqual(hook("file_guard", self.root, {"tool_name": "Write", "tool_input": {"file_path": "/w/src/a.cs"}})[0], 0)
        self.assertEqual(hook("file_guard", self.root, {"tool_name": "Bash", "tool_input": {"command": "echo 1 > t2r-runs/M_1/run/merges.log"}})[0], 2)

    def test_selftest_passes_prints_the_scripts_folder_and_the_matchers(self):
        rc, out, err = hook("selftest", self.root)
        self.assertEqual(rc, 0, err)
        self.assertIn("selftest ok", out)
        self.assertIn("scripts folder: ", out)
        self.assertIn(SCRIPTS.name, out)
        if (SCRIPTS.parent / "SKILL.md").exists():
            self.assertIn("matcher:", out)
            self.assertIn("omlMerge", out)
        else:
            self.assertIn("SKILL.md not found", out)

    def test_selftest_prints_the_matchers_it_reads_from_skill_md(self):
        d = self.root / "inst" / SKILL
        shutil.copytree(SCRIPTS, d / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        (d / "SKILL.md").write_text('---\nname: x\nhooks:\n  PreToolUse:\n    - matcher: "mcp__.*__omlMerge"\n      hooks: []\n'
                                    '  PostToolUse:\n    - matcher: "Agent"\n  SubagentStop:\n    - matcher: "t2r-security-analyst|t2r-logic-analyst"\n---\n# body\n    - matcher: "not frontmatter"\n',
                                    encoding="utf-8")
        rc, out, err = hook("selftest", self.root, scripts=d / "scripts")
        self.assertEqual(rc, 0, err)
        self.assertIn('PreToolUse: matcher: "mcp__.*__omlMerge"', out)
        self.assertIn('PostToolUse: matcher: "Agent"', out)
        self.assertIn('SubagentStop: matcher: "t2r-security-analyst|t2r-logic-analyst"', out)
        self.assertNotIn("not frontmatter", out)

    def test_selftest_does_not_touch_the_projects_run_folder(self):
        (self.run_ / "ledger.json").write_text("{}")
        before = sorted(p.name for p in self.root.rglob("*"))
        self.assertEqual(hook("selftest", self.root)[0], 0)
        self.assertEqual(sorted(p.name for p in self.root.rglob("*")), before)

    def test_selftest_fails_when_the_gate_lets_everything_through(self):
        d = self.root / "copy" / "scripts"
        shutil.copytree(SCRIPTS, d, ignore=shutil.ignore_patterns("__pycache__"))
        (d / "merge_gate.py").write_text("import sys\nsys.exit(0)\n")
        rc, out, err = hook("selftest", self.root, scripts=d)
        self.assertEqual(rc, 2)
        self.assertIn("FAILED", err)
        self.assertNotIn("selftest ok", out)

    def test_selftest_fails_when_the_gate_is_missing_or_broken(self):
        d = self.root / "copy2" / "scripts"
        shutil.copytree(SCRIPTS, d, ignore=shutil.ignore_patterns("__pycache__"))
        (d / "merge_gate.py").write_text("this is not python (\n")
        self.assertEqual(hook("selftest", self.root, scripts=d)[0], 2)
        (d / "merge_gate.py").unlink()
        self.assertEqual(hook("selftest", self.root, scripts=d)[0], 2)

    def test_selftest_fails_when_the_file_guard_is_inert(self):
        d = self.root / "copy3" / "scripts"
        shutil.copytree(SCRIPTS, d, ignore=shutil.ignore_patterns("__pycache__"))
        (d / "file_guard.py").write_text("import sys\nsys.exit(0)\n")
        rc, _, err = hook("selftest", self.root, scripts=d)
        self.assertEqual(rc, 2)
        self.assertIn("file guard", err)

    def test_selftest_warns_about_a_different_install(self):
        home = self.root / "home"
        other = home / ".claude" / "skills" / SKILL / "scripts"
        shutil.copytree(SCRIPTS, other, ignore=shutil.ignore_patterns("__pycache__"))
        (other / "merge_gate.py").write_text((SCRIPTS / "merge_gate.py").read_text(encoding="utf-8") + "\n# stale copy\n")
        installed_home(home)
        rc, out, err = hook("selftest", self.root, extra_env={"HOME": str(home), "USERPROFILE": str(home)})
        self.assertEqual(rc, 0, err)
        self.assertIn("WARNING: another install differs", err)

    def test_a_failing_python3_stub_is_skipped(self):
        stub = self.root / "stubbin"
        stub.mkdir()
        (stub / "python3").write_text("#!/bin/sh\nexit 49\n")
        (stub / "python3").chmod(0o755)
        path = str(stub).replace("\\", "/") + os.pathsep + os.environ["PATH"]
        rc, out, err = hook("selftest", self.root, extra_env={"PATH": path})
        self.assertEqual(rc, 0, err)
        self.assertNotIn("(python: python3)", out)

    def test_selftest_fails_when_the_capture_hooks_are_not_installed(self):
        home = self.root / "barehome"
        home.mkdir()
        rc, out, err = hook("selftest", self.root, extra_env={"HOME": str(home), "USERPROFILE": str(home)})
        self.assertEqual(rc, 2)
        self.assertIn("capture hooks are not installed", err)
        self.assertNotIn("selftest ok", out)

    def test_python_probe_requires_3_9(self):
        self.assertIn("sys.version_info >= (3, 9)", (SCRIPTS / "hook.sh").read_text(encoding="utf-8"))


class LineEndings(unittest.TestCase):
    def test_rt28_scripts_and_tests_are_lf(self):
        mine = [SCRIPTS / n for n in ("hook.sh", "hook.py", "merge_gate.py", "run_log.py", "capture_return.py", "file_guard.py", "apply_guard.py",
                                       "decision_log.py", "t2r_tools.py", "t2r_extra.py")]
        mine += [HERE / n for n in ("test_hooks.py", "test_merge_gate.py", "test_hook_resolver.py")]
        for p in mine:
            if p.exists():
                self.assertNotIn(bytes([13]), p.read_bytes(), f"{p.name} has CR characters")


if __name__ == "__main__":
    unittest.main()
