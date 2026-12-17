#!/usr/bin/env python3
"""PreToolUse guard of the t2r-runtime-tester (the hook in its agent file). It bounds one tester call, which is one runtime pass.

A tester that is never stopped keeps investigating: with no bound it can spend an hour or more and dozens of driver launches
(exploration scripts, diagnostic scripts, repeated complete runs, some with the paired visual capture) to find out why the same
behaviors kept failing. Confirming a behavior takes one run. Diagnosing a failure is the
manager's work, from the evidence the run saved.

What it enforces, on the tester's own Bash calls only (the hook is declared in its agent file; an event naming another agent_type is ignored, and so is one
with no agent_id), per tester call (agent_id):
  - at most MAX_LAUNCHES launches of `node drive.js` (a complete run, a `T2R_ONLY` re-check, an exploration through `T2R_CHECKS`);
  - no launch once BUDGET_MIN minutes have passed since the tester's first Bash call.
A blocked launch says to hand back with the last complete results.json. Everything else (reading a file, `cat`, `ls`, `mkdir`,
the sleep loops that wait for a run, `npm`) is never blocked, so the tester can always finish and hand back. The limits can be set
with T2R_TESTER_MAX_LAUNCHES and T2R_TESTER_BUDGET_MIN (the user, before Claude Code starts). State: <run>/tester-runs.json, written
here only. Fail open: this limits effort, it protects nothing, so an unreadable event, state or run never blocks.
"""
import json, os, re, sys, time
from pathlib import Path

def _env_number(name, kind, default):
    """The limit from the environment, or the default when it is unset or not a number: a typo there must not block the tester."""
    try:
        v = kind(os.environ.get(name, "").strip())
        return v if v > 0 else default
    except (TypeError, ValueError, OverflowError):
        return default


MAX_LAUNCHES = _env_number("T2R_TESTER_MAX_LAUNCHES", int, 10)
BUDGET_MIN = _env_number("T2R_TESTER_BUDGET_MIN", float, 35.0)
DRIVER = re.compile(r"\bnode\s+(?:\./|[^\s]*/)?drive\.js\b")
TESTER = "t2r-runtime-tester"


def block(msg):
    print(f"tester_guard: {msg}", file=sys.stderr)
    sys.exit(2)


def load(p):
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def save(p, v):
    tmp = p.with_name(p.name + ".tmp")
    try:
        tmp.write_text(json.dumps(v, indent=1), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import runtime
    try:
        evt = runtime.read_event(sys.stdin.read())
    except Exception:
        return
    if not isinstance(evt, dict) or str(evt.get("tool_name", "")) not in ("Bash", "bash"):
        return
    kind = str(evt.get("agent_type") or "")
    if (kind and not kind.endswith(TESTER)) or not evt.get("agent_id"):
        return   # another agent's call; or no agent id to count per pass (the hook only runs for the tester, but a count shared by every pass would be wrong)
    from run_scope import run_scope
    try:
        scope = run_scope(evt)
    except Exception:
        return
    if scope is None:
        return
    run = scope[0]
    inp = evt.get("tool_input")
    cmd = str(inp.get("command", "")) if isinstance(inp, dict) else ""
    path = run / "tester-runs.json"
    state = load(path)
    aid = str(evt["agent_id"])
    mine = state.get(aid) if isinstance(state.get(aid), dict) else {}
    now = time.time()
    first = mine.get("first") if isinstance(mine.get("first"), (int, float)) else now
    launches = mine.get("launches") if isinstance(mine.get("launches"), int) else 0
    if DRIVER.search(cmd):
        minutes = (now - first) / 60
        if minutes > BUDGET_MIN:
            block(f"this tester has worked {minutes:.0f} minutes (the budget is {BUDGET_MIN:.0f}); no more driver runs. Hand back now with the "
                  "results.json of your last complete run and its path: the behaviors that fail are findings for the manager, who diagnoses "
                  "them from the evidence, so do not investigate them further.")
        if launches >= MAX_LAUNCHES:
            block(f"this tester has launched drive.js {launches} times (the limit is {MAX_LAUNCHES}); no more runs. Hand back now with the "
                  "results.json of your last complete run and its path: the behaviors that fail are findings for the manager, who diagnoses "
                  "them from the evidence, so do not investigate them further.")
        launches += 1
    state[aid] = {"first": first, "launches": launches}
    save(path, state)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        pass   # fail open
    sys.exit(0)
