#!/usr/bin/env python3
"""SessionStart hook with matcher "compact" (installed in the user's settings by install_capture_hooks.py, through
`hook.sh after_compact`): right after Claude Code compacts the session that owns the active run, it puts `t2r_tools resume-brief` into
the context, so the manager goes on from the run folder's state instead of re-reading the skill and the run files to find out where it
was (SKILL.md § 0.5, "After a compaction"). A run measured before this hook: 12 compactions, and resume-brief was never run by hand.

Outside the run (no run folder, after end-run, another session's run) it prints nothing. It never blocks: any error prints nothing
and exits 0."""
import json, os, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEAD = ("t2r run, resumed after a compaction. Below is `t2r_tools resume-brief`, computed now from the run folder: it is the run's "
        "state (merges, open keys and the ones past their attempt budget, agents still running, the startup question, the session "
        "token). Go on from its `next` and the last change-log lines; read a reference file only for the step you are on, and do not "
        "re-read SKILL.md sections or run files to find out where the run is.\n")
MAX = 9000   # characters of brief put in the context


def main():
    try:
        evt = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return 0
    if not isinstance(evt, dict) or evt.get("source") not in (None, "compact"):
        return 0
    sys.path.insert(0, str(HERE))
    import run_scope
    scope = run_scope.run_scope(evt)
    if not scope:
        return 0
    run, _ = scope
    import run_paths
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(run_paths.project_of(run)))   # the folder that holds t2r-runs/
    r = subprocess.run([sys.executable, str(HERE / "t2r_tools.py"), "resume-brief", "--run-dir", str(run)],
                       capture_output=True, text=True, env=env, timeout=120)
    brief = (r.stdout or "").strip()
    if r.returncode != 0 or not brief:
        return 0
    if len(brief) > MAX:
        brief = brief[:MAX] + "\n... (cut: run `t2r_tools resume-brief` for the rest)"
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": LEAD + brief}}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
