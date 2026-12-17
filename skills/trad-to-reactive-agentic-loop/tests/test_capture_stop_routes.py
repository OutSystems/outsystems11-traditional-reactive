"""The stop-event routes that deliver a background analyst's return (capture_return.py docstring, install_capture_hooks.py).

Claude Code 2.1.316 never runs a SKILL's frontmatter hooks for a subagent's events, and runs every Agent call in the background,
so the return is captured only by (1) a Stop hook in the agent file itself (`capture_return --agent-type <name>`, payload maybe
named "Stop", maybe without agent_type / agent_id, transcript in transcript_path) or (2) a SubagentStop hook in settings.
"""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)

HERE = Path(__file__).resolve().parent
SCRIPTS = next(p for p in [HERE, HERE.parent / "scripts"] if (p / "capture_return.py").exists())
RETURN = {"role": "security", "auditedUnits": ["Header", "Login"], "summary": "", "findings": [], "confirmedClean": []}


def run(args, root, evt, extra_env=None):
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root), **(extra_env or {})}
    r = subprocess.run(args, input=json.dumps(evt) if not isinstance(evt, str) else evt, capture_output=True, text=True, env=env)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def write_transcript(path, report, prompt="Skill folder: x\nT2R-PHASE: merge"):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [{"type": "user", "message": {"role": "user", "content": prompt}},
             {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "name": "Read", "input": {}}]}},
             {"type": "assistant", "message": {"role": "assistant", "content": [
                 {"type": "tool_use", "name": "SubagentHandback", "input": {"message": json.dumps(report)}}]}}]
    path.write_text("\n".join(json.dumps(l) for l in lines) + "\n", encoding="utf-8")
    return path


class StopRoutes(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name)
        self.rd = run_of(self.root)
        self.rd.mkdir()
        self.tx = self.root / "projects"

    def tearDown(self):
        self._t.cleanup()

    def module(self, session):
        (self.rd / "module.json").write_text(json.dumps({"active": True, "session": session, "name": "M"}), encoding="utf-8")

    def capture(self, evt, *args):
        return run([sys.executable, str(SCRIPTS / "capture_return.py"), *args], self.root, evt)

    def saved(self, aid, typ="t2r-security-analyst"):
        p = self.rd / "returns" / f"{typ}-{aid}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def test_agent_scoped_stop_without_type_or_id_is_captured(self):
        t = write_transcript(self.tx / "S1" / "subagents" / "agent-abc123.jsonl", RETURN)
        rc, _, err = self.capture({"hook_event_name": "Stop", "session_id": "S1", "transcript_path": str(t)},
                                  "--agent-type", "t2r-security-analyst")
        self.assertEqual(rc, 0, err)
        v = self.saved("abc123")
        self.assertEqual((v["capturedBy"], v["source"], v["phase"], v["auditedUnits"]), ("hook", "SubagentStop", "merge", ["Header", "Login"]))
        self.assertTrue((self.rd / "security-1.json").exists())

    def test_subagent_session_id_is_accepted_when_the_transcript_is_under_the_run_session(self):
        self.module("S1")
        t = write_transcript(self.tx / "S1" / "subagents" / "agent-abc123.jsonl", RETURN)
        rc, _, err = self.capture({"hook_event_name": "Stop", "session_id": "SUBAGENT-SESSION", "transcript_path": str(t)},
                                  "--agent-type", "t2r-security-analyst")
        self.assertEqual(rc, 0, err)
        self.assertIsNotNone(self.saved("abc123"))

    def test_another_sessions_subagent_is_ignored(self):
        self.module("S1")
        t = write_transcript(self.tx / "OTHER" / "subagents" / "agent-abc123.jsonl", RETURN)
        rc, _, _ = self.capture({"hook_event_name": "Stop", "session_id": "OTHER", "transcript_path": str(t)},
                                "--agent-type", "t2r-security-analyst")
        self.assertEqual(rc, 0)
        self.assertIsNone(self.saved("abc123"))
        self.assertFalse((self.rd / "security-1.json").exists())

    def test_main_session_transcript_is_never_read_as_a_report(self):
        t = write_transcript(self.tx / "S1.jsonl", RETURN)  # not agent-<id>.jsonl
        rc, _, _ = self.capture({"hook_event_name": "Stop", "session_id": "S1", "transcript_path": str(t)},
                                "--agent-type", "t2r-security-analyst")
        self.assertEqual(rc, 0)
        self.assertFalse((self.rd / "returns").exists() and any((self.rd / "returns").iterdir()))

    def test_stop_without_type_and_without_flag_saves_nothing(self):
        t = write_transcript(self.tx / "S1" / "subagents" / "agent-abc123.jsonl", RETURN)
        rc, _, _ = self.capture({"hook_event_name": "Stop", "session_id": "S1", "transcript_path": str(t)})
        self.assertEqual(rc, 0)
        self.assertIsNone(self.saved("abc123"))

    def test_look_alike_forced_type_is_not_an_analyst(self):
        t = write_transcript(self.tx / "S1" / "subagents" / "agent-abc123.jsonl", RETURN)
        for typ in ("xt2r-security-analyst", "t2r-security-analyst ", "general-purpose"):
            self.capture({"hook_event_name": "Stop", "session_id": "S1", "transcript_path": str(t)}, "--agent-type", typ)
        self.assertFalse((self.rd / "security-1.json").exists())

    def test_launch_record_shards_aggregate_through_the_agent_route(self):
        rd = self.rd / "returns"
        rd.mkdir()
        for i, aid in ((1, "aaa1"), (2, "bbb2")):
            (rd / f"launch-{aid}.json").write_text(json.dumps({"agentId": aid, "subagent_type": "t2r-security-analyst", "phase": "merge",
                                                              "promptSha256": "x", "shard": [i, 2]}), encoding="utf-8")
        for i, aid in ((1, "aaa1"), (2, "bbb2")):
            t = write_transcript(self.tx / "S1" / "subagents" / f"agent-{aid}.jsonl", {**RETURN, "auditedUnits": [f"U{i}"]})
            self.assertEqual(self.capture({"hook_event_name": "Stop", "session_id": "S1", "transcript_path": str(t)},
                                          "--agent-type", "t2r-security-analyst")[0], 0)
        agg = json.loads((self.rd / "security-1.json").read_text(encoding="utf-8"))
        self.assertEqual((agg["source"], sorted(agg["auditedUnits"])), ("shards", ["U1", "U2"]))

    def test_both_routes_for_one_agent_save_once(self):
        t = write_transcript(self.tx / "S1" / "subagents" / "agent-abc123.jsonl", RETURN)
        self.assertEqual(self.capture({"hook_event_name": "SubagentStop", "session_id": "S1", "agent_id": "abc123",
                                       "agent_type": "t2r-security-analyst", "agent_transcript_path": str(t)})[0], 0)
        first = (self.rd / "returns" / "t2r-security-analyst-abc123.json").read_text(encoding="utf-8")
        self.assertEqual(self.capture({"hook_event_name": "Stop", "session_id": "S1", "transcript_path": str(t)},
                                      "--agent-type", "t2r-security-analyst")[0], 0)
        self.assertEqual(first, (self.rd / "returns" / "t2r-security-analyst-abc123.json").read_text(encoding="utf-8"))

    def test_hook_sh_agent_route_never_exits_2(self):
        bash = shutil.which("bash") or "bash"  # on Windows a bare "bash" starts System32ash.exe (WSL), not the Git Bash on PATH
        rc, _, _ = run([bash, str(SCRIPTS / "hook.sh"), "capture_return", "--agent-type", "t2r-security-analyst"], self.root, "not json")
        self.assertEqual(rc, 0)  # exit 2 on a stop hook would keep the subagent running


class Installer(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name)
        self.ad = self.root / "agents"
        self.ad.mkdir()
        for n in ("t2r-security-analyst", "t2r-logic-analyst", "t2r-ui-analyst", "t2r-ui-fidelity-analyst", "t2r-runtime-tester",
                  "t2r-solver", "t2r-reviewer"):
            (self.ad / f"{n}.md").write_text(f"---\nname: {n}\ndescription: >-\n  x\ntools: Read\nskills:\n  - a\n---\n\nBody of {n}.\n",
                                             encoding="utf-8")
        self.st = self.root / "settings.json"
        self.st.write_text(json.dumps({"model": "m", "hooks": {"PreToolUse": [{"matcher": "X", "hooks": []}]}}), encoding="utf-8")

    def tearDown(self):
        self._t.cleanup()

    def inst(self, *extra):
        r = subprocess.run([sys.executable, str(SCRIPTS / "install_capture_hooks.py"), "--agents-dir", str(self.ad),
                            "--settings", str(self.st), *extra], capture_output=True, text=True)
        return r.returncode

    def test_check_install_idempotent(self):
        self.assertEqual(self.inst("--check"), 1)
        self.assertEqual(self.inst(), 0)
        before = {p.name: p.read_text(encoding="utf-8") for p in self.ad.iterdir()}
        self.assertEqual(self.inst(), 0)
        self.assertEqual(before, {p.name: p.read_text(encoding="utf-8") for p in self.ad.iterdir()})
        self.assertEqual(self.inst("--check"), 0)
        s = json.loads(self.st.read_text(encoding="utf-8"))
        self.assertEqual((s["model"], len(s["hooks"]["PreToolUse"]), len(s["hooks"]["SubagentStop"])), ("m", 1, 1))
        text = (self.ad / "t2r-ui-analyst.md").read_text(encoding="utf-8")
        self.assertIn("capture_return --agent-type t2r-ui-analyst", text)
        self.assertTrue(text.endswith("Body of t2r-ui-analyst.\n"))
        self.assertEqual(sorted(p.name for p in self.ad.iterdir()), sorted(before))  # no backup next to the agents

    def test_the_after_compaction_hook_is_added_once_and_only_warned_about(self):
        self.assertEqual(self.inst(), 0)
        s = json.loads(self.st.read_text(encoding="utf-8"))
        self.assertEqual([e["matcher"] for e in s["hooks"]["SessionStart"]], ["compact"])
        self.assertIn("after_compact", s["hooks"]["SessionStart"][0]["hooks"][0]["command"])
        self.assertEqual(self.inst(), 0)
        self.assertEqual(len(json.loads(self.st.read_text(encoding="utf-8"))["hooks"]["SessionStart"]), 1)
        s["hooks"]["SessionStart"] = []
        self.st.write_text(json.dumps(s), encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPTS / "install_capture_hooks.py"), "--agents-dir", str(self.ad),
                            "--settings", str(self.st), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)                       # it guards nothing: the selftest still passes
        self.assertIn("SessionStart compact hook", r.stderr)

    def test_missing_agent_fails_check(self):
        (self.ad / "t2r-runtime-tester.md").unlink()
        self.assertEqual(self.inst(), 1)


class AfterCompact(unittest.TestCase):
    """after_compact.py: resume-brief in the context of the session that owns the active run, nothing anywhere else."""
    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.addCleanup(self._t.cleanup)
        self.proj = Path(self._t.name); self.run_ = run_of(self.proj); self.run_.mkdir()
        (self.run_ / "module.json").write_text(json.dumps({"name": "Shop_Reactive", "key": "k-1", "active": True, "session": "S1"}))

    def hook(self, **evt):
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.proj), "HOME": str(self.proj / "home"), "USERPROFILE": str(self.proj / "home")}
        r = subprocess.run([sys.executable, str(SCRIPTS / "after_compact.py")], input=json.dumps({"hook_event_name": "SessionStart", **evt}),
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else None

    def test_the_runs_session_gets_the_brief_after_a_compaction(self):
        out = self.hook(session_id="S1", source="compact")
        ctx = out["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "SessionStart")
        self.assertIn("resume-brief", ctx)
        self.assertIn("Shop_Reactive", ctx)

    def test_nothing_outside_the_run(self):
        self.assertIsNone(self.hook(session_id="S2", source="compact"))       # another session
        self.assertIsNone(self.hook(session_id="S1", source="startup"))       # not a compaction
        (self.run_ / "module.json").write_text(json.dumps({"key": "k-1", "active": False, "session": "S1"}))
        self.assertIsNone(self.hook(session_id="S1", source="compact"))       # after end-run


if __name__ == "__main__":
    unittest.main()
