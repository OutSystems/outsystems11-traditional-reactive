"""Replay tests for GitHub Copilot CLI: its hook payloads, in the shapes recorded from Copilot CLI 1.0.105, go
through the same scripts as Claude Code's and must be gated the same way. Also the installer's Copilot output and its tie to the
SKILL.md frontmatter. No Copilot binary is needed; nothing here proves a live Copilot run.

Run from the skill folder:  python -m unittest discover -s tests
"""
import json, os, re, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import runtime, install  # noqa: E402
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)

TEXT = json.dumps({"role": "security", "auditedUnits": ["Users"], "findings": []})


def run(script, root, evt, *args, copilot=True, raw=None, home=None):
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PROJECT_DIR",) + runtime.COPILOT_ENV}
    if copilot:
        env.update(COPILOT_PROJECT_DIR=str(root), COPILOT_HOOK_DIR=str(root))
    else:
        env["CLAUDE_PROJECT_DIR"] = str(root)
    if home:
        env.update(HOME=str(home), USERPROFILE=str(home))
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *args], input=raw if raw is not None else json.dumps(evt),
                       capture_output=True, text=True, env=env)
    return r.returncode, r.stdout, r.stderr


class Adapter(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.pop(k) for k in runtime.COPILOT_ENV if k in os.environ}

    def tearDown(self):
        for k in runtime.COPILOT_ENV:
            os.environ.pop(k, None)
        os.environ.update(self._env)

    def test_tool_names_map_to_the_claude_names_the_scripts_read(self):
        self.assertEqual(runtime.tool_name("servicestudio-omlMerge"), "mcp__servicestudio__omlMerge")
        self.assertEqual(runtime.tool_name("servicestudio-applyModelApiCode"), "mcp__servicestudio__applyModelApiCode")
        self.assertEqual([runtime.tool_name(n) for n in ("bash", "view", "edit", "create", "task")], ["Bash", "Read", "Edit", "Write", "Agent"])
        self.assertEqual(runtime.tool_name("SomethingElse"), "SomethingElse")

    def test_a_claude_payload_is_left_as_it_is(self):
        evt = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}}
        self.assertIs(runtime.normalize(evt), evt)

    def test_a_copilot_payload_is_normalised(self):
        os.environ["COPILOT_HOOK_DIR"] = "x"
        evt = runtime.normalize({"hook_event_name": "PostToolUse", "tool_name": "task", "tool_input": {"agent_type": "t2r-security-analyst", "prompt": "p"},
                                 "tool_result": {"result_type": "success", "text_result_for_llm": TEXT}})
        self.assertEqual(evt["tool_name"], "Agent")
        self.assertEqual(evt["tool_input"]["subagent_type"], "t2r-security-analyst")
        self.assertEqual(evt["tool_response"], {"status": "completed", "content": [{"type": "text", "text": TEXT}]})
        self.assertEqual(evt["runtime"], "copilot")

    def test_an_unclassifiable_tool_event_is_refused(self):
        os.environ["COPILOT_HOOK_DIR"] = "x"
        for evt in ({"hook_event_name": "PreToolUse", "tool_input": {}}, {"hook_event_name": "PreToolUse", "tool_name": "bash"},
                    {"hook_event_name": "PreToolUse", "tool_name": "bash", "tool_input": "ls"}):
            with self.subTest(evt=evt):
                with self.assertRaises(runtime.Unclassified):
                    runtime.normalize(evt)


class CopilotRun(unittest.TestCase):
    """A run folder driven only by Copilot-shaped payloads."""
    SESSION = "copilot-session-1"

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name)
        self.run_ = run_of(self.root)
        self.run_.mkdir()
        (self.run_ / "module.json").write_text(json.dumps({"key": "k", "name": "S", "active": True, "session": self.SESSION}))
        (self.run_ / "ledger.json").write_text(json.dumps({"fastPathed": [], "history": []}))
        (self.run_ / "units.json").write_text(json.dumps({"units": ["Users"]}))
        self.state = self.root / "home" / ".copilot" / "session-state" / self.SESSION
        self.state.mkdir(parents=True)
        (self.state / "events.jsonl").write_text("")

    def tearDown(self):
        self._t.cleanup()

    def pre(self, tool, inp):
        return {"hook_event_name": "PreToolUse", "session_id": self.SESSION, "cwd": str(self.root), "tool_name": tool, "tool_input": inp}

    def test_the_merge_gate_blocks_a_copilot_merge_with_no_security_return(self):
        (self.run_ / "applies").mkdir(exist_ok=True)   # an apply that changed a unit the audit reads
        (self.run_ / "applies" / "1.json").write_text(json.dumps({"tool_input": {"code": 'eSpace => { eSpace.ServerActions.Named("S").Public = false; }'}}))
        (self.run_ / "last-apply").write_text("")
        rc, _, err = run("merge_gate.py", self.root, self.pre("servicestudio-omlMerge", {"input": {"eSpaceName": "S", "mutatedOmlPath": "C:/o.oml"}}))
        self.assertEqual(rc, 2)
        self.assertIn("Security return", err)

    def test_the_gates_fail_closed_on_a_payload_they_cannot_read(self):
        bad = {"hook_event_name": "PreToolUse", "session_id": self.SESSION, "tool_name": "servicestudio-omlMerge"}
        for script in ("merge_gate.py", "file_guard.py", "apply_guard.py"):
            with self.subTest(script=script):
                rc, _, err = run(script, self.root, bad)
                self.assertEqual(rc, 2, err)
                self.assertIn("known runtime", err)

    def test_the_file_guard_blocks_copilot_writes_to_the_gate_files(self):
        target = (self.run_ / "merges.log").as_posix()
        for tool, inp in (("create", {"file_path": target, "content": "x"}), ("edit", {"file_path": target}),
                          ("bash", {"command": f"echo x > {target}"})):
            with self.subTest(tool=tool):
                rc, _, err = run("file_guard.py", self.root, self.pre(tool, inp))
                self.assertEqual(rc, 2, err)

    def test_the_apply_guard_checks_a_copilot_apply(self):
        code = 'eSpace => { eSpace.ServerActions.Named("A").Nodes.First().IsDisabled = true; }'
        rc, _, err = run("apply_guard.py", self.root, self.pre("servicestudio-applyModelApiCode", {"input": {"eSpaceName": "S", "code": code}}))
        self.assertEqual(rc, 2)
        self.assertIn("IsDisabled", err)

    def test_the_startup_question_in_a_copilot_session_opens_the_rounds(self):
        (self.run_ / "missing-refs.json").write_text(json.dumps({"ask": "References to add in Service Studio: OutSystemsUI: Carousel"}))
        events = self.state / "events.jsonl"
        (self.run_ / "transcripts.jsonl").write_text(json.dumps({"session": self.SESSION, "transcript": str(events), "runtime": "copilot"}) + "\n")
        launch = self.pre("task", {"agent_type": "t2r-logic-analyst", "prompt": "audit"})
        not_asked = ({"type": "user.message", "data": {"content": "the skill says: send a line\nT2R-QUESTION: ...", "source": "skill"}},
                     {"type": "assistant.message", "data": {"content": "T2R-QUESTION: a subagent's line", "parentToolCallId": "call_9"}},
                     {"type": "assistant.message", "agentId": "a1", "data": {"content": "T2R-QUESTION: a subagent's line"}})
        events.write_text("\n".join(json.dumps(e) for e in not_asked) + "\n")
        rc, _, err = run("apply_guard.py", self.root, launch, home=self.root / "home")
        self.assertEqual(rc, 2, err)
        self.assertIn("T2R-QUESTION", err)
        with open(events, "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "assistant.message", "data": {"content": "Starting.\nT2R-QUESTION: three things only you can provide."}}) + "\n")
        rc, _, err = run("apply_guard.py", self.root, launch, home=self.root / "home")
        self.assertEqual(rc, 0, err)

    def test_the_task_tool_result_is_captured_once_even_when_the_stop_reports_it_again(self):
        post = {"hook_event_name": "PostToolUse", "session_id": self.SESSION, "cwd": str(self.root), "tool_name": "task",
                "tool_use_id": "call_1", "tool_input": {"agent_type": "t2r-security-analyst", "prompt": "audit\nT2R-PHASE: merge"},
                "tool_result": {"result_type": "success", "text_result_for_llm": TEXT}}
        rc, _, err = run("capture_return.py", self.root, post)
        self.assertEqual(rc, 0, err)
        self.assertTrue((self.run_ / "security-1.json").exists())
        stop = {"hook_event_name": "SubagentStop", "session_id": "sub-1", "agent_type": "t2r-security-analyst", "agent_id": "agent-1",
                "last_assistant_message": TEXT, "transcript_path": str(self.state / "events.jsonl"), "cwd": str(self.root)}
        rc, _, err = run("capture_return.py", self.root, stop)
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(list((self.run_ / "returns").glob("t2r-security-analyst-*.json"))), 1)
        other = {**stop, "agent_id": "agent-9", "last_assistant_message": json.dumps({"role": "security", "auditedUnits": ["Users"], "findings": [], "summary": "2nd"})}
        run("capture_return.py", self.root, other)  # a different report is a different return
        self.assertEqual(len(list((self.run_ / "returns").glob("t2r-security-analyst-*.json"))), 2)

    def test_a_subagent_stop_counts_only_under_the_run_sessions_log(self):
        stop = {"hook_event_name": "SubagentStop", "session_id": "sub-2", "agent_type": "t2r-logic-analyst", "agent_id": "agent-2",
                "last_assistant_message": json.dumps({"role": "logic-errors", "findings": []}), "cwd": str(self.root)}
        other = self.root / "home" / ".copilot" / "session-state" / "someone-else"
        other.mkdir(parents=True)
        run("capture_return.py", self.root, {**stop, "transcript_path": str(other / "events.jsonl")})
        self.assertFalse((self.run_ / "returns" / "t2r-logic-analyst-agent-2.json").exists())
        run("capture_return.py", self.root, {**stop, "transcript_path": str(self.state / "events.jsonl")})
        self.assertTrue((self.run_ / "returns" / "t2r-logic-analyst-agent-2.json").exists())

    def test_a_subagents_prompt_records_its_phase_and_shard(self):
        prompt = {"hook_event_name": "UserPromptSubmit", "session_id": "sub-3", "agent_id": "agent-3", "agent_type": "t2r-security-analyst",
                  "prompt": "audit\nT2R-PHASE: merge\nT2R-SHARD: 2/3", "transcript_path": str(self.state / "events.jsonl"), "cwd": str(self.root)}
        rc, _, err = run("capture_return.py", self.root, prompt)
        self.assertEqual(rc, 0, err)
        rec = json.loads((self.run_ / "returns" / "launch-agent-3.json").read_text(encoding="utf-8"))
        self.assertEqual((rec["phase"], rec["shard"]), ("merge", [2, 3]))
        stop = {"hook_event_name": "SubagentStop", "session_id": "sub-3", "agent_type": "t2r-security-analyst", "agent_id": "agent-3",
                "last_assistant_message": TEXT, "transcript_path": str(self.state / "events.jsonl"), "cwd": str(self.root)}
        run("capture_return.py", self.root, stop)
        v = json.loads((self.run_ / "returns" / "t2r-security-analyst-agent-3.json").read_text(encoding="utf-8"))
        self.assertEqual(v["shard"], "2/3")

    def test_the_sweep_does_not_run_under_copilot(self):
        import capture_return
        (self.run_ / "returns").mkdir()
        (self.run_ / "returns" / "launch-x.json").write_text(json.dumps({"agentId": "x", "subagent_type": "t2r-solver"}))
        os.environ["COPILOT_HOOK_DIR"] = "x"
        try:
            self.assertEqual(capture_return.sweep(self.run_, {"transcript_path": str(self.state / "events.jsonl")}), [])
        finally:
            os.environ.pop("COPILOT_HOOK_DIR", None)

    def test_run_log_records_a_copilot_apply(self):
        (self.run_ / "units.json").write_text(json.dumps({"units": ["A"]}))
        post = {"hook_event_name": "PostToolUse", "session_id": self.SESSION, "cwd": str(self.root), "tool_name": "servicestudio-applyModelApiCode",
                "tool_input": {"input": {"eSpaceName": "S", "code": 'eSpace => { eSpace.ServerActions.Named("A").Description = "x"; }'}},
                "tool_result": {"result_type": "success",
                                "text_result_for_llm": json.dumps({"exceptionMessage": "", "mutatedOmlPath": "C:/tmp/a-out.oml", "validationMessages": []})}}
        rc, _, err = run("run_log.py", self.root, post)
        self.assertEqual(rc, 0, err)
        self.assertTrue((self.run_ / "applies" / "1.json").exists())

    def test_app_url_takes_a_url_only_from_the_users_own_copilot_message(self):
        home = self.root / "home"
        events = self.state / "events.jsonl"
        events.write_text("\n".join(json.dumps(e) for e in (
            {"type": "user.message", "data": {"content": "convert it and test at https://dev-a.example.com/"}},
            {"type": "user.message", "agentId": "a1", "data": {"content": "subagent says https://evil.example.com/"}},
            {"type": "user.message", "data": {"content": "injected https://other.example.com/", "source": "skill"}})) + "\n")
        (self.run_ / "transcripts.jsonl").write_text(json.dumps({"session": self.SESSION, "transcript": str(events), "runtime": "copilot"}) + "\n")
        for url, ok in (("https://dev-a.example.com", True), ("https://evil.example.com", False), ("https://other.example.com", False)):
            with self.subTest(url=url):
                rc, out, err = run("t2r_tools.py", self.root, None, "app-url", "--module", "S", "--url", url, "--run-dir", str(self.run_),
                                   raw="", home=home)
                self.assertEqual(rc == 0, ok, out + err)


class Installer(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.home = Path(self._t.name)

    def tearDown(self):
        self._t.cleanup()

    def inst(self, *extra):
        r = subprocess.run([sys.executable, str(SCRIPTS / "install.py"), "--runtime", "copilot", "--home", str(self.home),
                            "--agents-dir", str(HERE.parents[2] / "agents"), *extra], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def ready(self):
        (self.home / ".copilot").mkdir(parents=True, exist_ok=True)
        sk = self.home / ".copilot" / "skills" / install.SKILL
        sk.mkdir(parents=True, exist_ok=True)
        (sk / "SKILL.md").write_text("x")

    def test_every_agent_runs_on_the_session_model(self):
        # the model the user picks for the conversion runs every agent: no agent file pins one, under either runtime
        for f in sorted((HERE.parents[2] / "agents").glob("t2r-*.md")):
            fm = f.read_text(encoding="utf-8").split("\n---", 1)[0]
            self.assertEqual(re.findall(r"^model:[ \t]*(.*)$", fm, re.M), ["inherit"], f.name)
        self.ready()
        (self.home / ".copilot" / "t2r-models.json").write_text(json.dumps({"standard": "model-s"}))   # an older install's tiers
        self.assertEqual(self.inst()[0], 0)
        for a in (self.home / ".copilot" / "agents").glob("t2r-*.agent.md"):
            self.assertNotIn("\nmodel:", a.read_text(encoding="utf-8").split("\n---", 1)[0], a.name)
        self.assertEqual(self.inst("--check")[0], 0)  # idempotent: a second check finds nothing to change

    def test_agents_are_converted_for_copilot(self):
        self.ready()
        self.inst()
        a = (self.home / ".copilot" / "agents" / "t2r-security-analyst.agent.md").read_text(encoding="utf-8")
        fm = a.split("---")[1]
        self.assertIn('tools: ["view", "grep", "glob"]', fm)
        self.assertNotIn("hooks:", fm)
        d = (self.home / ".copilot" / "agents" / "t2r-unit-dumper.agent.md").read_text(encoding="utf-8")
        self.assertIn("servicestudio-getServerAction", d.split("---")[1])
        self.assertIn("servicestudio-mcp-oml/SKILL.md", (self.home / ".copilot" / "agents" / "t2r-logic-analyst.agent.md").read_text(encoding="utf-8"))

    def test_the_hooks_file_carries_the_gates_with_their_tool_filters(self):
        self.ready()
        self.inst()
        h = json.loads((self.home / ".copilot" / "hooks" / "t2r.json").read_text(encoding="utf-8"))["hooks"]
        pre = " ".join(e["bash"] for e in h["PreToolUse"])
        self.assertIn("merge_gate --only 'omlMerge' || exit 2", pre)
        self.assertEqual({e["timeoutSec"] for e in h["PreToolUse"] if "merge_gate" in e["bash"]}, {120})
        self.assertIn("capture_return", " ".join(e["bash"] for e in h["SubagentStop"]))

    def test_every_frontmatter_hook_has_a_copilot_row(self):
        fm = (HERE.parent / "SKILL.md").read_text(encoding="utf-8").split("\n---", 1)[0]
        want, event = set(), None
        for line in fm.split("\nhooks:\n", 1)[1].splitlines():
            m = re.match(r"^  (\w+):\s*$", line)
            if m:
                event = m.group(1)
            for s in re.findall(r'hook\.sh" (\w+)', line):
                want.add((event, s))
        have = {(e, s) for e, s, *_ in install.HOOK_TABLE}
        self.assertFalse(want - have, f"frontmatter hooks with no Copilot row: {sorted(want - have)}")

    def test_each_mcp_hook_covers_the_same_tools_in_both_runtimes(self):
        # the getDataExposure route was added to the Copilot table only once, so under Claude Code nothing saved dataexposure.json
        fm = (HERE.parent / "SKILL.md").read_text(encoding="utf-8").split("\n---", 1)[0]
        claude, event, tools = {}, None, None
        for line in fm.split("\nhooks:\n", 1)[1].splitlines():
            m = re.match(r"^  (\w+):\s*$", line)
            if m:
                event = m.group(1)
            m = re.match(r'^\s*- matcher: "(.*)"', line)
            if m:
                tools = set(re.findall(r"mcp__\.\*__(\w+)", m.group(1)))
            for sc in re.findall(r'(?:hook\.sh|bash "\$s") (\w+)', line):
                if tools:
                    claude.setdefault((event, sc), set()).update(tools)
        copilot = {}
        for e, sc, ts, *_ in install.HOOK_TABLE:
            builtin = set(install.COPILOT_TOOLS.values()) | {"task"}   # Copilot's own tools (task is its Agent)
            mcp = {t for t in (ts or "").split("|") if t and t[0].islower() and t not in builtin}
            if mcp:
                copilot.setdefault((e, sc), set()).update(mcp)
        for k in sorted(set(claude) & set(copilot)):
            self.assertEqual(claude[k], copilot[k], k)
        self.assertIn("getDataExposure", claude[("PostToolUse", "run_log")])

    def test_copilot_denies_exactly_the_tools_the_frontmatter_disallows(self):
        # Copilot CLI has no disallowed-tools: the hooks file stands in for it (the frontmatter disallows none today, so nothing is denied).
        fm = (HERE.parent / "SKILL.md").read_text(encoding="utf-8").split("\n---", 1)[0]
        line = next((l for l in fm.splitlines() if l.startswith("disallowed-tools:")), "")
        disallowed = set(re.findall(r"mcp__\w+?__(\w+)", line))
        denied = {t for _, s, tools, *_ in install.HOOK_TABLE if s == "deny_tool" for t in (tools or "").split("|")}
        self.assertEqual(denied, disallowed)


class HookSh(unittest.TestCase):
    def sh(self, payload, *args):
        # shutil.which: on Windows a bare "bash" starts System32ash.exe (WSL) before the Git Bash on PATH
        r = subprocess.run([shutil.which("bash") or "bash", str(SCRIPTS / "hook.sh"), *args], input=payload, capture_output=True, text=True)
        return r.returncode, r.stderr

    def test_only_runs_the_hook_for_the_tools_it_names(self):
        self.assertEqual(self.sh(json.dumps({"tool_name": "servicestudio-convertToReactive", "tool_input": {}}), "deny_tool", "--only", "convertToReactive")[0], 2)
        self.assertEqual(self.sh(json.dumps({"tool_name": "bash", "tool_input": {"command": "ls"}}), "deny_tool", "--only", "convertToReactive")[0], 0)
        # a command that merely mentions the tool is not that tool
        mention = json.dumps({"tool_name": "bash", "tool_input": {"command": 'echo "convertToReactive"'}})
        self.assertEqual(self.sh(mention, "deny_tool", "--only", "convertToReactive")[0], 0)
        self.assertEqual(self.sh(json.dumps({"tool_name": "mcp__servicestudio__convertToReactive", "tool_input": {}}), "deny_tool", "--only", "convertToReactive")[0], 2)


if __name__ == "__main__":
    unittest.main()
