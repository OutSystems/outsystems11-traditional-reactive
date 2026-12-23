"""Tests for the decision log: the hook that records every tool call, the file guard's protection of the log, and the report.

Run from the skill folder:  python -m unittest discover -s tests   (or: python tests/test_decision_log.py)
Every case runs the real scripts as subprocesses against a throw-away project folder.
"""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)

HERE = Path(__file__).resolve().parent
SCRIPTS = next(p for p in [HERE, HERE.parent / "scripts"] if (p / "decision_log.py").exists())
LOG, REPORT, GUARD = SCRIPTS / "decision_log.py", SCRIPTS / "decision_report.py", SCRIPTS / "file_guard.py"


def run(script, root, evt=None, raw=None, extra_env=None, args=()):
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root), **(extra_env or {})}
    r = subprocess.run([sys.executable, str(script), *args], input=raw if raw is not None else json.dumps(evt or {}),
                       capture_output=True, text=True, env=env)
    return r.returncode, r.stdout, r.stderr


class DecisionLog(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name)
        self.run_ = run_of(self.root)
        self.run_.mkdir()
        self.log = self.run_ / "decision-log.jsonl"

    def tearDown(self):
        self._t.cleanup()

    def lines(self):
        return [json.loads(l) for l in self.log.read_text(encoding="utf-8").splitlines()]

    def test_one_line_per_call_with_who_what_and_outcome(self):
        evt = {"hook_event_name": "PostToolUse", "tool_name": "mcp__s__omlMerge", "tool_use_id": "t1", "session_id": "s", "transcript_path": "C:/x/t.jsonl",
               "tool_input": {"eSpaceName": "M", "unattended": True}, "tool_response": {"merged": True}}
        self.assertEqual(run(LOG, self.root, evt)[0], 0)
        run(LOG, self.root, {**evt, "tool_use_id": "t2", "agent_type": "t2r-security-analyst"})
        a, b = self.lines()
        self.assertEqual((a["tool"], a["agent"], a["toolUseId"], a["failed"], a["in"]["eSpaceName"]), ("mcp__s__omlMerge", "manager", "t1", False, "M"))
        self.assertIn('"merged": true', a["out"])
        self.assertEqual(a["transcript"], "C:/x/t.jsonl")
        self.assertNotIn("transcript", b)                       # said once, on the first line
        self.assertEqual(b["agent"], "t2r-security-analyst")

    def test_writers_at_the_same_moment_lose_no_row(self):
        # the manager and its subagents append at the same instant; an unlocked append once overwrote a row and left a fragment
        sys.path.insert(0, str(SCRIPTS))
        import decision_log
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import decision_log, json\n"
                "for i in range(60): decision_log.append_line(sys.argv[2], json.dumps({'w': sys.argv[3], 'i': i, 'pad': 'x' * 300}))\n")
        ps = [subprocess.Popen([sys.executable, "-c", code, str(SCRIPTS), str(self.log), str(w)]) for w in range(6)]
        for p in ps:
            self.assertEqual(p.wait(timeout=120), 0)
        rows = self.lines()                                        # every line parses: none was torn
        self.assertEqual(len(rows), 360)
        self.assertEqual({(r["w"], r["i"]) for r in rows}, {(str(w), i) for w in range(6) for i in range(60)})
        decision_log.append_line(self.log, "{}")
        self.assertTrue(self.log.read_bytes().endswith(b"}\n"))

    def test_a_subagent_call_is_logged_with_its_type_and_id(self):
        # each run agent's file declares this hook, so its calls are logged under its own name, and two calls of one agent are told apart
        for aid in ("a1", "a2"):
            run(LOG, self.root, {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_use_id": "u" + aid, "session_id": "s",
                                 "agent_type": "t2r-runtime-tester", "agent_id": aid, "tool_input": {"command": "node drive.js"}})
        rows = self.lines()
        self.assertEqual([(r["agent"], r["agentId"]) for r in rows], [("t2r-runtime-tester", "a1"), ("t2r-runtime-tester", "a2")])
        run(LOG, self.root, {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}})
        self.assertNotIn("agentId", self.lines()[-1])                  # the manager's own call
        self.assertFalse((self.run_ / "milestones.jsonl").exists())    # a subagent's call never closes a metrics stage

    def test_a_subagent_call_under_its_own_session_is_logged_when_the_run_launched_it(self):
        # GitHub Copilot CLI sends a subagent's own tool calls with the subagent's session id (runtime.py)
        (self.run_ / "module.json").write_text(json.dumps({"key": "k", "name": "M", "active": True, "session": "S1"}))
        (self.run_ / "returns").mkdir()
        (self.run_ / "returns" / "launch-c1.json").write_text("{}")
        evt = {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_use_id": "u1", "session_id": "SUB",
               "agent_id": "c1", "tool_input": {"command": "node drive.js"}}
        run(LOG, self.root, evt)
        run(LOG, self.root, {**evt, "agent_id": "zz", "tool_use_id": "u2"})            # not launched by this run
        run(LOG, self.root, {**evt, "agent_id": None, "tool_use_id": "u3"})            # another session's own call
        self.assertEqual([r["toolUseId"] for r in self.lines()], ["u1"])

    def test_every_run_agent_logs_its_own_calls(self):
        # one decision_log entry under PostToolUse and one under PostToolUseFailure in each run agent's frontmatter; the run reporter is
        # started after a run, by the user, and must not write into the log it reads
        for f in sorted((SCRIPTS.parent.parent.parent / "agents").glob("t2r-*.md")):
            fm = f.read_text(encoding="utf-8").split("\n---", 1)[0]
            want = 0 if f.stem == "t2r-run-reporter" else 2
            self.assertEqual(fm.count('bash "$s" decision_log'), want, f.name)
            for event in ("PostToolUse", "PostToolUseFailure"):
                self.assertEqual(f"\n  {event}:\n" in fm, bool(want), f"{f.name} {event}")

    def test_a_failed_call_is_marked(self):
        run(LOG, self.root, {"hook_event_name": "PostToolUseFailure", "tool_name": "Bash", "tool_input": {"command": "x"}, "error": "boom"})
        self.assertEqual((self.lines()[0]["failed"], self.lines()[0]["out"]), (True, "boom"))

    def test_long_arguments_are_shortened_but_identifiable_and_secrets_never_appear(self):
        code = "x" * 5000
        run(LOG, self.root, {"hook_event_name": "PostToolUse", "tool_name": "mcp__s__applyModelApiCode",
                             "tool_input": {"code": code, "note": "pass is p-secret-word"}, "tool_response": "u-secret-name"},
            extra_env={"T2R_TEST_USER": "u-secret-name", "T2R_TEST_PASSWORD": "p-secret-word"})
        row = self.lines()[0]
        self.assertEqual((row["in"]["code"]["len"], len(row["in"]["code"]["head"])), (5000, 160))
        self.assertEqual(len(row["in"]["code"]["sha256"]), 16)
        blob = self.log.read_text(encoding="utf-8")
        self.assertNotIn("p-secret-word", blob)
        self.assertNotIn("u-secret-name", blob)

    def test_the_test_account_from_the_environment_or_typed_into_a_command_never_reaches_the_log(self):
        env = {"T2R_TEST_USER": "env-user-name", "T2R_TEST_PASSWORD_ADMIN": "env-admin-pass"}
        run(LOG, self.root, {"hook_event_name": "PostToolUse", "tool_name": "Bash",
                             "tool_input": {"command": "T2R_TEST_USER=chat-user T2R_TEST_PASSWORD='chat pass' node drive.js"},
                             "tool_response": "signed in as env-user-name with env-admin-pass"}, extra_env=env)
        run(LOG, self.root, {"hook_event_name": "PostToolUse", "tool_name": "Agent",
                             "tool_input": {"prompt": 'run: T2R_TEST_USER="chat-user" T2R_TEST_PASSWORD=chat-pass2 node drive.js'}})
        blob = self.log.read_text(encoding="utf-8")
        for secret in ("env-user-name", "env-admin-pass", "chat-user", "chat pass", "chat-pass2"):
            self.assertNotIn(secret, blob)
        self.assertIn("node drive.js", blob)

    def test_the_run_control_commands_are_named_like_the_t2r_tools_ones(self):
        for cmd in ('bash "/s/scripts/hook.sh" run_control end-run', 'bash "/s/scripts/hook.sh" t2r_tools gate-check'):
            run(LOG, self.root, {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}})
        rows = [json.loads(l) for l in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r.get("t2r") for r in rows], [["end-run"], ["gate-check"]])

    def test_a_subcommand_named_through_the_t_variable_is_tagged(self):
        cmds = ('T="bash /s/scripts/hook.sh t2r_tools"; $T gen-enum && $T split-bulk --result r.txt',
                "T='bash /s/scripts/hook.sh t2r_tools'\n${T} gate-check",
                'T=other; $T gen-enum')                          # T is not the launcher: nothing to tag
        for cmd in cmds:
            run(LOG, self.root, {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}})
        rows = [json.loads(l) for l in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r.get("t2r") for r in rows], [["gen-enum", "split-bulk"], ["gate-check"], None])

    def test_a_session_token_never_reaches_the_log(self):
        tok = "5a37e95c-a905-4c1d-9ccd-7a27db04b09b"
        run(LOG, self.root, {"hook_event_name": "PostToolUse", "tool_name": "mcp__s__listOpenModules", "tool_input": {"sessionToken": tok}})
        run(LOG, self.root, {"hook_event_name": "PostToolUse", "tool_name": "Agent",
                             "tool_input": {"prompt": f"Dump these units. sessionToken: {tok} and the module key f00dfeed-7777-4888-9999-aaaabbbbcccc"}})
        blob = self.log.read_text(encoding="utf-8")
        self.assertNotIn(tok, blob)
        self.assertIn("f00dfeed-7777-4888-9999-aaaabbbbcccc", blob)      # other keys stay

    def test_no_run_folder_or_bad_input_writes_nothing_and_never_fails(self):
        other = self.root / "elsewhere"
        other.mkdir()
        rc, _, _ = run(LOG, other, {"tool_name": "Bash"})
        self.assertEqual((rc, list(other.iterdir())), (0, []))
        rc, _, err = run(LOG, self.root, raw="not json")
        self.assertEqual(rc, 0)
        self.assertIn("not JSON", err)
        self.assertFalse(self.log.exists())

    def test_the_file_guard_protects_the_log(self):
        target = str(self.log).replace("\\", "/")
        for evt in ({"tool_name": "Write", "tool_input": {"file_path": target}},
                    {"tool_name": "Bash", "tool_input": {"command": f"echo x > {target}"}},
                    {"tool_name": "Bash", "tool_input": {"command": "echo x > decision-log.jsonl"}}):
            with self.subTest(evt=evt["tool_name"]):
                self.assertEqual(run(GUARD, self.root, evt)[0], 2)
        self.assertEqual(run(GUARD, self.root, {"tool_name": "Bash", "tool_input": {"command": f"cat {target}"}})[0], 0)

    def test_the_file_guard_keeps_credentials_and_the_handoff_note_out_of_the_managers_hands(self):
        for name in ("t2r-credentials.json", "next-session.md"):
            target = str(self.run_ / name).replace("\\", "/")
            for evt in ({"tool_name": "Write", "tool_input": {"file_path": target, "content": "{}"}},
                        {"tool_name": "Bash", "tool_input": {"command": f"echo x > {target}"}}):
                with self.subTest(name=name, tool=evt["tool_name"]):
                    rc, _, err = run(GUARD, self.root, evt)
                    self.assertEqual(rc, 2)
                    if name.startswith("t2r-credentials"):
                        self.assertIn("T2R_TEST_USER", err)


class DecisionReport(unittest.TestCase):
    def test_it_lists_the_decision_points_gaps_failures_and_the_changelog_decisions(self):
        with tempfile.TemporaryDirectory() as t:
            run_ = run_of(Path(t))
            run_.mkdir()
            rows = [
                {"ts": "2026-10-19T10:00:00Z", "tool": "Agent", "agent": "manager", "in": {"subagent_type": "t2r-security-analyst", "description": "audit whole"}, "out": "", "failed": False, "transcript": "C:/x/t.jsonl"},
                {"ts": "2026-10-19T10:02:00Z", "tool": "mcp__s__applyModelApiCode", "agent": "manager", "in": {}, "out": '{"mutatedOmlPath":"","exceptionMessage":"dump"}', "failed": False},
                {"ts": "2026-10-19T10:03:00Z", "tool": "mcp__s__applyModelApiCode", "agent": "manager", "in": {}, "out": '{"mutatedOmlPath":"C:/o.oml"}', "failed": False},
                {"ts": "2026-10-19T10:30:00Z", "tool": "mcp__s__omlPublish", "agent": "manager", "in": {}, "out": '{"published":false,"status":"failure"}', "failed": False},
                {"ts": "2026-10-19T10:31:00Z", "tool": "Bash", "agent": "manager", "in": {"command": "x"}, "out": "oops", "failed": True},
            ]
            (run_ / "decision-log.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n", encoding="utf-8")
            (run_ / "changelog.md").write_text("target: x\nunattended: picked the smaller fix because it keeps the shape\n", encoding="utf-8")
            rc, out, _ = run(REPORT, t, raw="", args=["--run-dir", str(run_)])
        self.assertEqual(rc, 0)
        self.assertIn("5 (1 failed), 1 unreadable", out)
        self.assertIn("t2r-security-analyst: audit whole", out)
        self.assertIn("| apply | saved nothing |", out)
        self.assertIn("| apply | saved |", out)
        self.assertIn("| publish | failure |", out)
        self.assertIn("27 min, then omlPublish", out)
        self.assertIn("oops", out)
        self.assertIn("unattended: picked the smaller fix", out)

    def test_a_missing_log_is_an_error(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(run(REPORT, t, raw="", args=["--run-dir", str(run_of(Path(t)))])[0], 2)


if __name__ == "__main__":
    unittest.main()
