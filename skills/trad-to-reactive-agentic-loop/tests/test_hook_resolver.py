"""Tests the SKILL.md frontmatter hooks: how each hook finds the skill's scripts (project, then user, then plugin), the exit policy
(the merge gate and the file guard fail closed: nothing installed, a launcher crash, no Python), and the hooks end to end through the
real launcher and scripts. It reads the hook commands from ../SKILL.md (CRs dropped), so it tests what is installed. Each command
runs in bash, as Claude Code runs it; the cases are skipped when no working bash is found (Git Bash on Windows).
Run from the skill folder:  python -m unittest tests.test_hook_resolver
"""
import json, os, re, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from test_hooks import BASH  # noqa: E402  (the bash that runs hook.sh: Git Bash on Windows, never WSL)
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
import t2r_layout  # noqa: E402,F401  (tests/t2r_layout.py: scripts start from their compiled files)

SKILL_DIR = Path(__file__).resolve().parent.parent
SKILL_MD = SKILL_DIR / "SKILL.md"
S = "trad-to-reactive-agentic-loop/scripts"


def frontmatter():
    md = SKILL_MD.read_text(encoding="utf-8").replace("\r", "")
    return md.split("\n---", 1)[0]


def hook_command(fn):
    """The frontmatter command of the first hook that calls `"$s" <fn>`."""
    for line in frontmatter().split("\n"):
        s = line.strip()
        if s.startswith("command:") and f'"$s" {fn}' in s:
            return re.sub(r"^command: '|'$", "", s)
    return None


def wired(matcher, fn):
    """True when the frontmatter line `matcher: "<matcher>"` is followed, before the next matcher, by a command that calls fn."""
    on = False
    for line in frontmatter().split("\n"):
        if f'matcher: "{matcher}"' in line:
            on = True
            continue
        if "matcher:" in line:
            on = False
        if on and f'"$s" {fn}' in line:
            return True
    return False


@unittest.skipIf(BASH is None, "no working bash (Git Bash on Windows) to run the hook commands")
class Resolver(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.addCleanup(self._t.cleanup)
        self.d = Path(self._t.name)
        self.cmds = {fn: hook_command(fn) for fn in ("merge_gate", "file_guard", "run_log", "capture_return")}
        self.assertTrue(all(self.cmds.values()), f"hook commands not found in {SKILL_MD}: {self.cmds}")
        for base in ("h/.claude/skills", "p/.claude/skills", "pl/skills"):
            (self.d / base / S).mkdir(parents=True)

    def p(self, rel):
        return (self.d / rel).as_posix()

    def sh(self, cmd, stdin="{}", **env):
        e = {**os.environ, **{k: v for k, v in env.items()}}
        for k in ("CLAUDE_PLUGIN_ROOT", "COPILOT_HOOK_DIR", "COPILOT_CLI", "COPILOT_PROJECT_DIR"):
            if k not in env:
                e.pop(k, None)
        r = subprocess.run([BASH, "-c", cmd], input=stdin, capture_output=True, text=True, env=e, cwd=self.d)
        return r.returncode, r.stdout, r.stderr

    def stub(self, where, code):
        """A hook.sh that records "<install>:<route>" in <tmp>/used and exits with `code`."""
        base = {"h": "h/.claude/skills", "p": "p/.claude/skills", "pl": "pl/skills"}[where]
        (self.d / base / S / "hook.sh").write_text(
            f'#!/usr/bin/env bash\ncat >/dev/null; echo "{where}:$1" > "{self.p("used")}"; exit {code}\n', encoding="utf-8", newline="\n")

    def used(self):
        f = self.d / "used"
        return f.read_text().strip() if f.is_file() else "none"

    def run_stub(self, cmd, **env):
        (self.d / "used").unlink(missing_ok=True)
        return self.sh(cmd, **env)[0], self.used()

    # ---------------------------------------------------------------- frontmatter wiring
    def test_each_hook_is_attached_to_the_matcher_that_feeds_it(self):
        for matcher, fn in (("mcp__.*__omlMerge", "merge_gate"), ("Write|Edit|MultiEdit|NotebookEdit|Bash", "file_guard"),
                            ("mcp__.*__omlMerge|mcp__.*__omlPublish|mcp__.*__applyModelApiCode|mcp__.*__getValidationMessages|mcp__.*__getDataExposure|"
                             "mcp__.*__startOmlEditSession|mcp__.*__endOmlEditSession", "run_log"),
                            ("Agent", "capture_return")):
            self.assertTrue(wired(matcher, fn), f"{matcher} -> {fn}")
        fm = frontmatter()
        if "SubagentStop:" in fm:   # background subagents are captured through it: its matcher names the analysts
            sub = re.search(r'SubagentStop:\s*\n\s*- matcher: "([^"]+)"', fm).group(1)
            self.assertIn("t2r-security-analyst", sub)
            self.assertIn("t2r-logic-analyst", sub)
            self.assertTrue(wired(sub, "capture_return"))

    # ---------------------------------------------------------------- where the scripts are found
    def test_project_then_user_then_plugin_install(self):
        for w in ("h", "p", "pl"):
            self.stub(w, 0)
        for fn, cmd in self.cmds.items():
            with self.subTest(fn=fn):
                self.assertEqual(self.run_stub(cmd, HOME=self.p("h"), CLAUDE_PROJECT_DIR=self.p("p"), CLAUDE_PLUGIN_ROOT=self.p("pl")), (0, f"p:{fn}"))
                self.assertEqual(self.run_stub(cmd, HOME=self.p("h"), CLAUDE_PROJECT_DIR=self.p("x"), CLAUDE_PLUGIN_ROOT=self.p("pl")), (0, f"h:{fn}"))
                self.assertEqual(self.run_stub(cmd, HOME=self.p("x"), CLAUDE_PROJECT_DIR=self.p("x"), CLAUDE_PLUGIN_ROOT=self.p("pl")), (0, f"pl:{fn}"))

    def test_the_merge_gate_and_the_guard_fail_closed(self):
        merge, guard = self.cmds["merge_gate"], self.cmds["file_guard"]
        self.assertEqual(self.run_stub(merge, HOME=self.p("x"), CLAUDE_PROJECT_DIR=self.p("x")), (2, "none"))   # nothing installed
        self.stub("p", 2)
        self.assertEqual(self.run_stub(merge, HOME=self.p("x"), CLAUDE_PROJECT_DIR=self.p("p")), (2, "p:merge_gate"))
        self.assertEqual(self.run_stub(guard, HOME=self.p("x"), CLAUDE_PROJECT_DIR=self.p("p")), (2, "p:file_guard"))
        for code in (1, 127):   # a launcher crash still blocks the merge
            self.stub("h", code)
            self.assertEqual(self.run_stub(merge, HOME=self.p("h"), CLAUDE_PROJECT_DIR=self.p("x")), (2, "h:merge_gate"), code)


@unittest.skipIf(BASH is None, "no working bash (Git Bash on Windows) to run the hook commands")
class RealScripts(unittest.TestCase):
    """The real launcher and scripts, copied under a fake HOME (the user install)."""

    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.addCleanup(self._t.cleanup)
        self.d = Path(self._t.name)
        self.home = self.d / "h"
        dest = self.home / ".claude" / "skills" / "trad-to-reactive-agentic-loop"
        dest.mkdir(parents=True)
        shutil.copytree(SKILL_DIR / "scripts", dest / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(SKILL_MD, dest / "SKILL.md")
        self.launcher = dest / "scripts" / "hook.sh"
        (self.d / "x").mkdir()
        self.mkrun(self.d / "y")   # a run folder with no module.json: counts as an active run
        self.cmds = {fn: hook_command(fn) for fn in ("merge_gate", "file_guard", "run_log", "capture_return")}

    def mkrun(self, proj):
        (proj / "t2r-runs" / "M_1" / "run").mkdir(parents=True, exist_ok=True)
        (proj / "t2r-runs" / "current.json").write_text('{"folder":"M_1"}')

    def g(self, fn, payload, proj="y", **env):
        e = {**os.environ, "HOME": self.home.as_posix(), "USERPROFILE": str(self.home), "CLAUDE_PROJECT_DIR": (self.d / proj).as_posix(), **env}
        for k in ("CLAUDE_PLUGIN_ROOT", "COPILOT_HOOK_DIR", "COPILOT_CLI", "COPILOT_PROJECT_DIR"):
            e.pop(k, None)
        raw = payload if isinstance(payload, str) else json.dumps(payload)
        return subprocess.run([BASH, "-c", self.cmds[fn]], input=raw, capture_output=True, text=True, env=e, cwd=self.d).returncode

    def write(self, path):
        return {"tool_name": "Write", "tool_input": {"file_path": path}}

    def test_the_file_guard_through_the_resolver(self):
        for label, want, payload in (
                ("merges.log (POSIX path)", 2, self.write("/w/p/t2r-runs/M_1/run/merges.log")),
                ("last-apply (Windows path)", 2, {"tool_name": "Edit", "tool_input": {"file_path": "C:\\w\\p\\t2r-runs\\M_1\\run\\last-apply"}}),
                ("T2R-RUNS case variant", 2, self.write("C:\\w\\p\\T2R-RUNS\\M_1\\RUN\\Merges.log")),
                ("relative path", 2, self.write("t2r-runs/M_1/run/applies/3.json")),
                ("security-1.json", 2, self.write("/w/p/t2r-runs/M_1/run/security-1.json")),
                ("gate script", 2, self.write("/h/.claude/skills/trad-to-reactive-agentic-loop/scripts/merge_gate.py")),
                ("Bash redirect into merges.log", 2, {"tool_name": "Bash", "tool_input": {"command": "echo 1 > t2r-runs/M_1/run/merges.log"}}),
                ("ledger.json", 2, self.write("/w/p/t2r-runs/M_1/run/ledger.json")),
                ("an unrelated file", 0, self.write("/w/p/src/app.cs")),
                ("the pre-approved helper command", 0, {"tool_name": "Bash", "tool_input": {"command": (
                    "bash /h/.claude/skills/trad-to-reactive-agentic-loop/scripts/hook.sh t2r_tools check-analyst --packet "
                    "/p/t2r-runs/M_1/run/p.json --return /p/t2r-runs/M_1/run/returns/t2r-ui-analyst-toolu_1.json")}})):
            with self.subTest(label):
                self.assertEqual(self.g("file_guard", payload), want)
        self.assertEqual(self.g("file_guard", self.write("/w/p/t2r-runs/M_1/run/merges.log"), PATH="/usr/bin:/bin"), 2)   # no jq needed
        self.assertEqual(self.g("file_guard", self.write("/w/p/src/app.cs"), PATH="/nonexistent"), 2)   # no Python at all: fails closed
        self.assertEqual(self.g("file_guard", self.write("/w/p/t2r-runs/M_1/run/merges.log"), proj="x"), 0)   # outside a run

    def test_the_merge_gate_logger_and_capture_through_the_resolver(self):
        merge = {"tool_name": "mcp__servicestudio__omlMerge"}
        self.assertEqual(self.g("merge_gate", merge, proj="x", PATH="/nonexistent"), 2)   # no usable Python blocks
        self.assertEqual(self.g("merge_gate", merge, proj="x"), 0)                        # no run folder: not the gate's business
        self.assertEqual(self.g("merge_gate", "", proj="x"), 2)                           # empty stdin blocks
        self.assertEqual(self.g("merge_gate", "{bad", proj="x"), 2)                       # malformed stdin blocks
        self.assertEqual(self.g("merge_gate", {"tool_name": "mcp__servicestudio__getScreen"}, proj="x"), 0)
        self.assertEqual(self.g("run_log", merge, proj="x"), 0)                           # no run: nothing to log
        self.assertEqual(self.g("run_log", "{bad", proj="x"), 2)                          # a logger that cannot log says so
        self.assertEqual(self.g("capture_return", "{bad", proj="x"), 2)
        self.assertEqual(self.g("capture_return", {"tool_name": "Agent", "tool_input": {"subagent_type": "Explore"}, "tool_response": "x"}, proj="x"), 0)

    def test_a_whole_merge_cycle(self):
        proj = self.d / "x"
        self.mkrun(proj)
        run = proj / "t2r-runs" / "M_1" / "run"
        (run / "ledger.json").write_text('{"fastPathed":[],"history":[]}')
        (run / "units.json").write_text('{"units":["Header"]}')
        apply = {"tool_name": "mcp__servicestudio__applyModelApiCode",
                 "tool_input": {"code": 'eSpace => { var w = eSpace.Foo("Header"); w.AddRole(r); }'}}
        self.assertEqual(self.g("run_log", apply, proj="x"), 0)
        self.assertEqual(self.g("merge_gate", {"tool_name": "mcp__servicestudio__omlMerge"}, proj="x"), 2)   # no Security return
        time.sleep(1)
        ret = {"tool_name": "Agent", "tool_use_id": "toolu_1", "tool_input": {"subagent_type": "t2r-security-analyst", "prompt": "p"},
               "tool_response": {"content": json.dumps({"role": "security", "auditedUnits": ["Header"], "reviewedApplies": [1], "findings": []})}}
        self.assertEqual(self.g("capture_return", ret, proj="x"), 0)
        self.assertEqual(self.g("merge_gate", {"tool_name": "mcp__servicestudio__omlMerge"}, proj="x"), 0)
        self.assertEqual(self.g("run_log", {"tool_name": "mcp__servicestudio__omlMerge"}, proj="x"), 0)
        passes = (proj / "t2r-runs" / "M_1" / "state" / "gate-passes.log").read_text().splitlines()
        self.assertEqual((len(passes), len((run / "merges.log").read_text().splitlines())), (1, 1))

    def selftest(self, **env):
        e = {**os.environ, "HOME": self.home.as_posix(), "USERPROFILE": str(self.home), "CLAUDE_PROJECT_DIR": (self.d / "x").as_posix(), **env}
        for k in ("CLAUDE_PLUGIN_ROOT", "COPILOT_HOOK_DIR", "COPILOT_CLI", "COPILOT_PROJECT_DIR"):
            e.pop(k, None)
        return subprocess.run([BASH, self.launcher.as_posix(), "selftest"], capture_output=True, text=True, env=e)

    def test_the_selftest_needs_the_capture_hooks_and_a_python(self):
        r = self.selftest()
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("capture hooks are not installed", r.stderr)
        agents = self.home / ".claude" / "agents"
        agents.mkdir(parents=True)
        for f in (SKILL_DIR.parent.parent / "agents").glob("t2r-*.md"):
            shutil.copy(f, agents / f.name)
        subprocess.run([sys.executable, str(self.launcher.parent / "install_capture_hooks.py")], capture_output=True,
                       env={**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home)})
        r = self.selftest()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("selftest ok", r.stdout)
        self.assertRegex(r.stdout, rf"scripts folder: .*{re.escape(S)}")
        self.assertEqual(self.selftest(PATH="/nonexistent").returncode, 2)   # no Python: the selftest fails


if __name__ == "__main__":
    unittest.main()
