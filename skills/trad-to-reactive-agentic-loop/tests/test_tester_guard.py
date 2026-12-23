"""Tests for tester_guard.py (the PreToolUse hook in the t2r-runtime-tester's agent file) and for the drive.js switches that keep a
runtime pass short (T2R_CHECKS, T2R_ONLY and progress.log are tested with drive.js in test_t2r_tools.py), and check-runtime's refusal of a filtered run as a pass's verdict.

Run from the skill folder:  python -m unittest discover -s tests
"""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SCRIPTS))
from test_run_rules import Project  # noqa: E402
import test_hooks  # noqa: E402  (the module only: its test classes are not collected here)
from test_t2r_tools import run as run_tool  # noqa: E402
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)

GUARD = SCRIPTS / "tester_guard.py"
LAUNCH = "cd /tmp/s/playwright && T2R_CHECKS=./checks.js T2R_OUT=/tmp/s/pass-1 APP_URL=http://localhost/App/ node drive.js"


def bash(cmd, agent="t2r-runtime-tester", agent_id="a1", session="S1"):
    e = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}, "session_id": session}
    if agent_id:
        e["agent_id"] = agent_id
    if agent:
        e["agent_type"] = agent
    return e


class TesterGuard(Project):
    def setUp(self):
        super().setUp()
        (self.run_ / "module.json").write_text(json.dumps({"key": "k", "name": "App", "active": True, "session": "S1"}))

    def go(self, evt, out=False, **env):
        r = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(evt), capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root), "T2R_TESTER_MAX_FULL": "99", **env})
        return (r.returncode, r.stderr.strip(), r.stdout) if out else (r.returncode, r.stderr.strip())

    def test_a_driver_launch_gets_the_project_folder(self):
        # the tester's shell has no project variable, and without one drive.js cannot find the run folder and refuses the app's host
        c, _, stdout = self.go(bash(LAUNCH), out=True)
        self.assertEqual(c, 0)
        cmd = json.loads(stdout)["hookSpecificOutput"]["updatedInput"]["command"]
        self.assertEqual(cmd, f"export T2R_PROJECT_DIR='{self.root.as_posix()}'; {LAUNCH}")
        for given in ("T2R_PROJECT_DIR=/p " + LAUNCH, "COPILOT_PROJECT_DIR=/p " + LAUNCH, "ls /tmp/s"):   # named already, or no launch: unchanged
            self.assertEqual(self.go(bash(given), out=True)[2].strip(), "", given)

    def test_a_quote_in_the_project_path_is_escaped_not_dropped(self):
        # a project under O'Connor must reach drive.js as O'Connor: the guard escapes the quote for the shell
        src = (SCRIPTS / "tester_guard.py").read_text(encoding="utf-8")
        self.assertIn(""".replace("'", "'\\\\''")""", src)
        path = "/home/o'connor/p"
        quoted = "'" + path.replace("'", "'\\''") + "'"
        self.assertEqual(quoted, "'/home/o'\\''connor/p'")      # close the quote, an escaped quote, reopen: the shell reads O'Connor

    def state(self):
        return json.loads((self.run_ / "tester-runs.json").read_text())

    def test_the_eleventh_driver_launch_is_refused_and_says_to_hand_back(self):
        for i in range(10):
            self.assertEqual(self.go(bash(LAUNCH))[0], 0, i)
        c, err = self.go(bash(LAUNCH))
        self.assertEqual(c, 2)
        self.assertIn("Hand back now", err)
        self.assertIn("10", err)
        self.assertEqual(self.state()["a1"]["launches"], 10)   # a refused launch is not counted

    def test_a_third_complete_run_is_refused_but_a_re_check_of_the_failures_is_not(self):
        for i in range(2):
            self.assertEqual(self.go(bash(LAUNCH), T2R_TESTER_MAX_FULL="2")[0], 0, i)
        c, err = self.go(bash(LAUNCH), T2R_TESTER_MAX_FULL="2")
        self.assertEqual(c, 2)
        self.assertIn("T2R_ONLY=", err)
        self.assertIn("return.json", err)
        for extra in ("T2R_ONLY=screen:Login ", "T2R_PASS_MODE=probe ", "T2R_TRY_CSS=./try.css "):
            self.assertEqual(self.go(bash(LAUNCH.replace("node drive.js", extra + "node drive.js")), T2R_TESTER_MAX_FULL="2")[0], 0, extra)
        self.assertEqual(self.state()["a1"]["full"], 2)

    def test_everything_but_a_driver_launch_is_never_refused(self):
        for i in range(12):
            self.assertEqual(self.go(bash(LAUNCH))[0] in (0, 2), True)
        for cmd in ("cat /tmp/s/pass-1/results.json", "ls /tmp/s", "mkdir -p /tmp/s/pass-2", "npm i playwright@1.63.0 --save-exact",
                    "for i in $(seq 1 5); do [ -s out.txt ] && break; sleep 10; done; tail -2 out.txt", "node -e 'console.log(1)'"):
            self.assertEqual(self.go(bash(cmd))[0], 0, cmd)

    def test_a_fixed_wait_is_refused_with_the_poll_loop_to_use(self):
        # a run moved to the background finished seconds after the tester began `sleep 90`; testers lost up to 6 minutes so
        for cmd in ("sleep 90; ls /tmp/s/pass-3", "sleep 2m && cat out.txt", "cd /tmp/s; sleep 11", "sleep 30.5"):
            c, err = self.go(bash(cmd))
            self.assertEqual(c, 2, cmd)
            self.assertIn("return.json", err)
            self.assertIn("sleep 2", err)
        for cmd in ("sleep 10", "for i in $(seq 1 80); do [ -f out/return.json ] && break; sleep 2; done; cat out/return.json",
                    "echo no-sleep 90", "grep -n sleep drive.js"):
            self.assertEqual(self.go(bash(cmd))[0], 0, cmd)
        self.assertEqual(self.go(bash("sleep 90", agent="t2r-security-analyst"))[0], 0)   # only the tester is held to it

    def test_a_launch_after_the_time_budget_is_refused(self):
        self.assertEqual(self.go(bash("ls"))[0], 0)   # the first call starts the tester's clock
        st = self.state()
        st["a1"]["first"] = time.time() - 36 * 60
        (self.run_ / "tester-runs.json").write_text(json.dumps(st))
        c, err = self.go(bash(LAUNCH))
        self.assertEqual(c, 2)
        self.assertIn("minutes", err)
        self.assertEqual(self.go(bash("cat /tmp/s/pass-1/results.json"))[0], 0)   # reading the results to hand back still works
        st["a1"]["first"] = time.time() - 20 * 60
        (self.run_ / "tester-runs.json").write_text(json.dumps(st))
        self.assertEqual(self.go(bash(LAUNCH))[0], 0)

    def test_each_tester_call_has_its_own_count_and_clock(self):
        for i in range(10):
            self.go(bash(LAUNCH, agent_id="a1"))
        self.assertEqual(self.go(bash(LAUNCH, agent_id="a1"))[0], 2)
        self.assertEqual(self.go(bash(LAUNCH, agent_id="a2"))[0], 0)   # the next pass is a new Agent call

    def test_only_the_tester_is_limited(self):
        for agent in ("t2r-security-analyst", "general-purpose"):
            for i in range(12):
                self.assertEqual(self.go(bash(LAUNCH, agent=agent))[0], 0, agent)
        for i in range(12):   # the manager's own calls carry no agent id
            self.assertEqual(self.go(bash(LAUNCH, agent=None, agent_id=None))[0], 0)
        self.assertFalse((self.run_ / "tester-runs.json").exists())
        self.assertEqual(self.go(bash(LAUNCH, agent="trad-to-reactive:t2r-runtime-tester"))[0], 0)   # the plugin form is the tester too
        self.assertEqual(self.go(bash(LAUNCH, agent=None))[0], 0)   # an event with an agent id and no type: it came from the tester's own hook
        self.assertEqual(self.state()["a1"]["launches"], 2)

    def test_limits_can_be_set_by_the_user(self):
        self.assertEqual(self.go(bash(LAUNCH), T2R_TESTER_MAX_LAUNCHES="1")[0], 0)
        self.assertEqual(self.go(bash(LAUNCH), T2R_TESTER_MAX_LAUNCHES="1")[0], 2)

    def test_no_run_an_unreadable_event_or_a_broken_state_lets_the_call_through(self):
        for i in range(12):
            (self.run_ / "module.json").write_text(json.dumps({"key": "k", "active": False}))
            self.assertEqual(self.go(bash(LAUNCH))[0], 0)   # no active run
        (self.run_ / "module.json").write_text(json.dumps({"key": "k", "name": "App", "active": True, "session": "S1"}))
        (self.run_ / "tester-runs.json").write_text("not json")
        self.assertEqual(self.go(bash(LAUNCH))[0], 0)
        r = subprocess.run([sys.executable, str(GUARD)], input="not json", capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)})
        self.assertEqual(r.returncode, 0)

    def test_the_agent_file_runs_it_on_bash_and_the_launcher_knows_the_entry(self):
        agent = (SKILL.parent.parent / "agents" / "t2r-runtime-tester.md").read_text(encoding="utf-8")
        head = agent.split("---")[1]
        self.assertIn("PreToolUse", head)
        self.assertIn("matcher: Bash", head)
        self.assertIn("tester_guard", head)
        self.assertIn("tester_guard)", (SCRIPTS / "hook.sh").read_text(encoding="utf-8"))
        if not test_hooks.BASH:
            self.skipTest("no working bash")
        r = subprocess.run([test_hooks.BASH, str(SCRIPTS / "hook.sh"), "tester_guard"], input=json.dumps(bash("ls")), capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)})
        self.assertEqual(r.returncode, 0, r.stderr)


class FilteredRunIsNoVerdict(Project):
    def test_check_runtime_does_not_take_a_t2r_only_run_as_the_verdict(self):
        shot = self.root / "s.png"
        shot.write_bytes(b"png")
        ret = run_of(self.root) / "returns"
        ret.mkdir(parents=True, exist_ok=True)
        for only, want in ((None, 0), (["screen:A"], 2)):
            res = self.root / "results.json"
            res.write_text(json.dumps({"behaviors": [{"name": "login", "pass": True, "screenshot": str(shot)}], "consoleErrors": [], "scriptUrls": [],
                                       "sensitiveKeys": [], **({"only": only} if only else {})}))
            r = self.root / "ret.json"
            r.write_text(json.dumps({"capturedBy": "hook", "capturedAt": "t", "agentType": "t2r-runtime-tester", "resultsPath": str(res),
                                     "perBehavior": [{"name": "login", "pass": True}]}))
            scr = self.root / "screens.json"
            scr.write_text("[]")
            c, body = run_tool("check-runtime", "--results", res, "--tester-return", r, "--screens", scr, env={"CLAUDE_PROJECT_DIR": str(self.root)})
            self.assertEqual(c, want, body)
            if only:
                self.assertEqual(body["verdict"], "untrusted")
                self.assertIn("T2R_ONLY", json.dumps(body["problems"]))


class RuntimeNotesAndPaths(Project):
    def test_check_runtime_names_a_login_that_ignores_enter_and_the_fixed_sleeps(self):
        shot = self.root / "s.png"
        shot.write_bytes(b"png")
        (run_of(self.root) / "returns").mkdir(parents=True, exist_ok=True)
        res = self.root / "results.json"
        res.write_text(json.dumps({"behaviors": [{"name": "login", "pass": True, "screenshot": str(shot)}], "consoleErrors": [], "scriptUrls": [],
                                   "sensitiveKeys": [], "enterDidNotSubmitLogin": True, "sleeps": {"ms": 9000, "long": 3}}))
        r = self.root / "ret.json"
        r.write_text(json.dumps({"capturedBy": "hook", "capturedAt": "t", "agentType": "t2r-runtime-tester", "resultsPath": str(res),
                                 "perBehavior": [{"name": "login", "pass": True}]}))
        scr = self.root / "screens.json"
        scr.write_text("[]")
        c, body = run_tool("check-runtime", "--results", res, "--tester-return", r, "--screens", scr, env={"CLAUDE_PROJECT_DIR": str(self.root)})
        self.assertEqual(c, 0, body)
        notes = " ".join(body["notes"])
        self.assertIn("DEFECT of the Login screen", notes)
        self.assertIn("3 time(s)", notes)

    def test_the_security_packet_lists_the_hardening_already_recorded_and_the_analyst_is_told_to_skip_it(self):
        import t2r_extra
        self.assertEqual(t2r_extra.known_hardening(self.run_), {})
        (self.run_ / "hardening.json").write_text(json.dumps({"client-supplied-id": ["A_Srv", 3, "B_Srv"], "bad": "x"}))
        self.assertEqual(t2r_extra.known_hardening(self.run_), {"client-supplied-id": ["A_Srv", "B_Srv"]})
        agent = (SKILL.parent.parent / "agents" / "t2r-security-analyst.md").read_text(encoding="utf-8")
        self.assertIn("knownHardening", agent)
        self.assertIn("under 600 characters", agent)

    def test_a_git_bash_path_names_the_same_file_as_the_windows_one(self):
        import t2r_tools
        n = t2r_tools._norm
        self.assertEqual(n("/c/Users/x/o/results.json", windows=True), n(r"C:\Users\x\o\results.json", windows=True))
        self.assertEqual(n("/tmp/s/results.json", windows=True), n(tempfile.gettempdir() + "/s/results.json", windows=True))
        self.assertEqual(n("/c/Users/x", windows=False), "/c/users/x")   # on another OS a path is left as it is


if __name__ == "__main__":
    unittest.main()
