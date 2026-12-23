#!/usr/bin/env python3
"""The launcher's logic, for the SKILL.md hooks and the helper scripts. hook.sh finds a working Python 3.9+ and runs this file with
the same arguments and stdin; everything else is here, so the only shell code left is the part Python cannot do for itself.

Usage: hook.sh <merge_gate|apply_guard|tester_guard|after_compact|run_log|capture_return|decision_log|decision_report|run_metrics|
                file_guard|deny_tool|token_fill|keep_going|selftest|t2r_tools|run_control|rules_provenance> [--only <a|b>] [args]

Under GitHub Copilot CLI the hooks come from ~/.copilot/hooks/t2r.json (written by install.py --runtime copilot), which has no
matchers: each entry passes --only <tool names> and the call is skipped unless its payload names one of them. The scripts read the
payload through runtime.py, which turns Copilot's shape into Claude Code's. capture_return serves PostToolUse on Agent and a
subagent's stop event (SubagentStop from ~/.claude/settings.json, or the Stop hook in a t2r-* agent file, which passes --agent-type
<name>; see install_capture_hooks.py). The hook JSON arrives on stdin.

Each script runs in this process (runpy, as __main__), so a hook call starts one Python, not two. Its exit code is mapped by the
route's policy (POLICY):
  block   merge_gate, run_log, file_guard, apply_guard, tester_guard: any failure exits 2. For a PreToolUse hook that blocks the call;
          for run_log on PostToolUse it cannot undo the call but shows the message to the model, so a broken logger is seen.
  stop    capture_return: exits 2 on failure, except on a subagent's stop event (SubagentStop, a "Stop" payload, or --agent-type),
          where exit 2 would keep the subagent from stopping: there every failure prints its message and exits 0.
  quiet   decision_log, keep_going, after_compact, token_fill: never block; a failure only means nothing was logged or added.
  pass    decision_report, run_metrics, rules_provenance, t2r_tools, run_control: the script's own exit code.
hook.sh applies the same policy when there is no Python at all (the gates block, the quiet hooks pass).

t2r_tools and run_control: reset-run and end-run start, switch or end a run, so they go through run_control, which no permission rule
pre-approves (only `run_control reset-run --resume --follow-up`), and `t2r_tools *` can be pre-approved as a whole. The subcommand is
the first argument that is not an option: a leading `--` and options are skipped (`t2r_tools -- end-run` reaches end-run), and a later
argument that happens to be the same word (`t2r_tools add-key end-run`) is a value. T2R_RUN_CONTROL, which t2r_tools.py requires for
both, is set only by run_control and removed for t2r_tools, so the caller cannot pass it in.
"""
import io, json, os, runpy, subprocess, sys, tempfile, traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = "trad-to-reactive-agentic-loop"
ROUTES = {   # route: (script, policy)
    "merge_gate": ("merge_gate.py", "block"), "run_log": ("run_log.py", "block"), "file_guard": ("file_guard.py", "block"),
    "apply_guard": ("apply_guard.py", "block"), "tester_guard": ("tester_guard.py", "block"),
    "capture_return": ("capture_return.py", "stop"),
    "decision_log": ("decision_log.py", "quiet"), "keep_going": ("keep_going.py", "quiet"), "after_compact": ("after_compact.py", "quiet"),
    "token_fill": ("token_fill.py", "quiet"),
    "decision_report": ("decision_report.py", "pass"), "run_metrics": ("run_metrics.py", "pass"),
    "rules_provenance": ("rules_provenance.py", "pass"), "t2r_tools": ("t2r_tools.py", "pass"), "run_control": ("t2r_tools.py", "pass"),
}
USAGE = ("usage: hook.sh <merge_gate|apply_guard|run_log|capture_return|decision_log|decision_report|run_metrics|file_guard|keep_going|"
         "selftest|t2r_tools|run_control|rules_provenance> [args]")


def run_script(name, args, stdin_text=None):
    """Run scripts/<name> as __main__ in this process with argv `args`; its exit code (an uncaught exception is 1, as for python).
    run_module, not run_path: it loads the code through the import system, so the compiled file in __pycache__ is reused. run_path
    compiles the whole script on every call, which was 60 ms of every t2r_tools call (3 400 lines)."""
    path = str(HERE / name)
    if stdin_text is not None:
        sys.stdin = io.StringIO(stdin_text)
    sys.argv = [path, *args]
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    try:
        runpy.run_module(Path(name).stem, run_name="__main__", alter_sys=True)
    except SystemExit as e:
        if e.code is None:
            return 0
        if isinstance(e.code, int):
            return e.code
        print(e.code, file=sys.stderr)
        return 1
    except BaseException:
        traceback.print_exc()
        return 1
    return 0


def only_matches(only, payload):
    """--only <a|b>: the payload's tool_name is one of the tools (the name itself, or an MCP tool <server>-<name> /
    mcp__<server>__<name>). Only tool_name counts: a command or file content that merely mentions a tool does not. A payload that is
    not JSON, or has no tool_name, runs the hook (its script then refuses or ignores it): never a silent skip."""
    try:
        name = json.loads(payload).get("tool_name")
    except (ValueError, AttributeError):
        return True
    if not isinstance(name, str) or not name:
        return True
    return any(p and (name == p or name.endswith("-" + p) or name.endswith("__" + p)) for p in only.split("|"))


def subcommand(args):
    """The first argument that is not an option: the t2r_tools subcommand."""
    return next((a for a in args if not a.startswith("-")), None)


def selftest():
    """Proves, in a throw-away project folder, that this install blocks a merge that has no Security return, that the file guard
    blocks a write to the gate's counter, and that capture_return saves a return the gate can read. It runs the scripts on synthetic
    JSON; it does NOT call omlMerge and does not prove the frontmatter matchers are wired, so it prints the matcher strings it reads
    from SKILL.md for the user to compare with /hooks. Prints the scripts folder that ran, and warns when another install of the skill
    differs from it."""
    print(f"scripts folder: {HERE.as_posix()} (python: {sys.executable})")
    for d in (Path(os.environ.get("CLAUDE_PROJECT_DIR") or "/nonexistent") / ".claude" / "skills",
              Path(os.environ.get("HOME") or Path.home()) / ".claude" / "skills",
              Path(os.environ.get("CLAUDE_PLUGIN_ROOT") or "/nonexistent") / "skills"):
        o = d / SKILL / "scripts"
        if (o / "merge_gate.py").is_file() and o.resolve() != HERE:
            same = all((o / f).is_file() and (o / f).read_bytes() == (HERE / f).read_bytes() for f in ("merge_gate.py", "hook.sh", "hook.py"))
            if same:
                print(f"also installed (identical): {o.as_posix()}")
            else:
                print(f"WARNING: another install differs from the one running: {o.as_posix()} (the hooks use the first copy they find; "
                      "remove or update the stale one)", file=sys.stderr)
    sm = HERE.parent / "SKILL.md"
    if sm.is_file():
        print("hook matchers in the SKILL.md frontmatter (confirm once with /hooks that the omlMerge, guard and capture entries are listed):")
        lines = sm.read_text(encoding="utf-8").replace("\r", "").split("\n")
        ev = ""
        for i, line in enumerate(lines):
            if i == 0:
                continue
            if line.startswith("---"):
                break
            s = line.strip()
            if line.startswith("  ") and not line.startswith("   ") and s.rstrip(":") in ("PreToolUse", "PostToolUse", "PostToolUseFailure", "SubagentStop"):
                ev = s
            elif "matcher:" in line:
                print(f"  {ev} {s[2:] if s.startswith('- ') else s}")
    else:
        print("SKILL.md not found next to scripts/: the matchers are not shown")

    def fail(msg):
        print(f"selftest FAILED: {msg}", file=sys.stderr)
        sys.exit(2)

    with tempfile.TemporaryDirectory() as tmp:
        proj = Path(tmp)
        run = proj / "t2r-runs" / "SelfTest_00000000" / "run"   # the layout run_paths.py describes
        (run / "applies").mkdir(parents=True)
        (proj / "t2r-runs" / "current.json").write_text('{"folder":"SelfTest_00000000"}', encoding="utf-8")
        (run / "ledger.json").write_text('{"fastPathed":[],"history":[]}', encoding="utf-8")
        (run / "units.json").write_text('{"units":["SelfTest"]}', encoding="utf-8")
        # an apply that changed a unit the audit reads (a merge with nothing to audit needs no Security return)
        (run / "applies" / "1.json").write_text('{"tool_input":{"code":"eSpace => { eSpace.ServerActions.Named(\\"SelfTest\\").Public = false; }"}}',
                                                encoding="utf-8")
        (run / "last-apply").write_text("", encoding="utf-8")
        env = {**os.environ, "T2R_PROJECT_DIR": str(proj)}

        def py(script, payload, *args):
            r = subprocess.run([sys.executable, str(HERE / script), *args], input=payload, capture_output=True, text=True, env=env)
            return r.returncode, r.stderr

        merge = '{"tool_name":"mcp__selftest__omlMerge","tool_input":{}}'
        rc, err = py("merge_gate.py", merge)
        if rc != 2 or "Security return" not in err:
            fail(f"a merge with no Security return was not blocked by the gate (exit {rc}: {err.strip()})")
        rc, _ = py("file_guard.py", '{"tool_name":"Write","tool_input":{"file_path":"' + (run / "merges.log").as_posix() + '"}}')
        if rc != 2:
            fail(f"the file guard did not block a Write to merges.log (exit {rc})")
        ret = '{\\"role\\":\\"security\\",\\"auditedUnits\\":[\\"SelfTest\\"],\\"findings\\":[]}'
        rc, _ = py("capture_return.py", '{"tool_name":"Agent","tool_use_id":"toolu_selftest","tool_input":{"subagent_type":"t2r-security-analyst",'
                                        '"prompt":"x"},"tool_response":{"status":"completed","content":[{"type":"text","text":"' + ret + '"}]}}')
        if rc != 0 or not (run / "security-1.json").is_file():
            fail(f"capture_return did not save security-1.json (exit {rc})")
        rc, _ = py("merge_gate.py", merge)
        if rc != 0:
            fail(f"a hook-captured clean Security return did not pass the gate (exit {rc})")
        # The route background analysts actually use: an agent file's own Stop hook. Its payload may say "Stop", carry no agent_type or
        # agent_id, and point transcript_path at the subagent's agent-<id>.jsonl, whose SubagentHandback holds the report.
        tx = proj / "tx" / "selftest-session" / "subagents"
        tx.mkdir(parents=True)
        (tx / "agent-selftest01.jsonl").write_text(
            '{"message":{"role":"user","content":"T2R-PHASE: merge"}}\n'
            '{"message":{"role":"assistant","content":[{"type":"tool_use","name":"SubagentHandback","input":{"message":"' + ret + '"}}]}}\n',
            encoding="utf-8")
        rc, _ = py("capture_return.py", '{"hook_event_name":"Stop","transcript_path":"' + (tx / "agent-selftest01.jsonl").as_posix() + '"}',
                   "--agent-type", "t2r-security-analyst")
        if rc != 0 or not (run / "returns" / "t2r-security-analyst-selftest01.json").is_file():
            fail(f"capture_return did not save an agent-scoped Stop return (exit {rc})")
    # The routes must be installed: without them a background analyst's return is never captured (capture_return.py docstring).
    if any(os.environ.get(k) for k in ("COPILOT_HOOK_DIR", "COPILOT_CLI", "COPILOT_PROJECT_DIR")):
        if subprocess.run([sys.executable, str(HERE / "install.py"), "--runtime", "copilot", "--check"]).returncode != 0:
            fail("the Copilot CLI hooks, agents or models are not installed. From a terminal run: python3 "
                 f'"{HERE.as_posix()}/install.py" --runtime copilot, then start a NEW Copilot CLI session')
    elif subprocess.run([sys.executable, str(HERE / "install_capture_hooks.py"), "--check"]).returncode != 0:
        fail(f'the analyst capture hooks are not installed. From a terminal run: python3 "{HERE.as_posix()}/install_capture_hooks.py", '
             "then start a NEW agent session (agent files and settings hooks load at session start)")
    print("selftest ok")
    return 0


def main(argv):
    what, args = (argv[0], argv[1:]) if argv else ("", [])
    payload = None
    if args[:1] == ["--only"]:
        only, args = (args[1] if len(args) > 1 else ""), args[2:]
        payload = sys.stdin.read()
        if not only_matches(only, payload):
            return 0   # another tool: this hook entry is not for it
    if what == "deny_tool":
        # Copilot CLI has no disallowed-tools: a hooks entry with --only <tool names> sends the tools SKILL.md disallows here. The
        # frontmatter disallows none today, so install.py writes no such entry.
        print("blocked: the trad-to-reactive-agentic-loop skill does not allow this tool (see disallowed-tools in SKILL.md)", file=sys.stderr)
        return 2
    if what == "selftest":
        return selftest()
    if what not in ROUTES:
        print(USAGE, file=sys.stderr)
        return 2
    script, policy = ROUTES[what]
    if what == "t2r_tools":
        sub = subcommand(args)
        if sub in ("reset-run", "end-run"):
            print(f'{{"error": "use: bash <skill>/scripts/hook.sh run_control {sub} ...: {sub} starts, switches or ends a run, so the '
                  'user approves it"}', file=sys.stderr)
            return 2
        os.environ.pop("T2R_RUN_CONTROL", None)
    elif what == "run_control":
        if (args[:1] or [None])[0] not in ("reset-run", "end-run"):
            print('{"error": "run_control runs only reset-run and end-run; every other command is: hook.sh t2r_tools <command>"}', file=sys.stderr)
            return 2
        os.environ["T2R_RUN_CONTROL"] = "1"
    stop_event = False
    if policy == "stop":
        if payload is None:
            payload = sys.stdin.read()
        stop_event = "SubagentStop" in payload or '"Stop"' in payload or any(a == "--agent-type" or a.startswith("--agent-type=") for a in args)
    rc = run_script(script, args, payload)
    if rc == 0 or policy == "pass":
        return rc
    return {"block": 2, "stop": 0 if stop_event else 2, "quiet": 0}[policy]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
