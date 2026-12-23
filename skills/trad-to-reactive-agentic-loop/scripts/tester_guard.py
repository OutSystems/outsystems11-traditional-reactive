#!/usr/bin/env python3
"""PreToolUse guard of the t2r-runtime-tester (the hook in its agent file). It bounds one tester call, which is one runtime pass.

A tester that is never stopped keeps investigating: with no bound it can spend an hour or more and dozens of driver launches
(exploration scripts, diagnostic scripts, repeated complete runs, some with the paired visual capture) to find out why the same
behaviors kept failing. Confirming a behavior takes one run. Diagnosing a failure is the
manager's work, from the evidence the run saved.

What it enforces, on the tester's own Bash calls only (the hook is declared in its agent file; an event naming another agent_type is ignored, and so is one
with no agent_id), per tester call (agent_id):
  - at most MAX_LAUNCHES launches of `node drive.js` (a complete run, a `T2R_ONLY` re-check, an exploration through `T2R_CHECKS`);
  - no launch once BUDGET_MIN minutes have passed since the tester's first Bash call;
  - at most MAX_FULL complete runs (a launch with no `T2R_ONLY`, outside a probe or a css trial): one run, and one more when the first
    did not finish. A second look at what failed is a `T2R_ONLY` re-check of those behaviors, seconds each; a pass once spent four
    complete runs (about 3 minutes each) after patching its own checks.
A launch that names no project folder gets T2R_PROJECT_DIR (the run's project folder) through updatedInput: the tester's shell does
not carry the runtime's project variable, and without a project folder drive.js cannot find the run folder (runtime-target.json) and
refuses every non-local host. In one run both testers' first launches were refused that way, and one of them counted as a complete run.
A blocked launch says to hand back with the last complete results.json. A fixed wait of more than 10 seconds (`sleep 90`) is refused
with the poll loop to use instead: a run longer than the runtime's foreground limit (180 s in one runtime) is moved to the background
whatever timeout the call set, and testers then slept 60 to 240 s for runs that had finished seconds after the sleep began, losing
up to 6 minutes in a conversion. Everything else (reading a file, `cat`, `ls`, `mkdir`, a poll loop with short sleeps, `npm`) is
never blocked, so the tester can always finish and hand back. The limits can be set
with T2R_TESTER_MAX_LAUNCHES and T2R_TESTER_BUDGET_MIN (the user, before the agent starts). State: <run>/tester-runs.json, written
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
MAX_FULL = _env_number("T2R_TESTER_MAX_FULL", int, 2)
BUDGET_MIN = _env_number("T2R_TESTER_BUDGET_MIN", float, 35.0)
DRIVER = re.compile(r"\bnode\s+(?:\./|[^\s]*/)?drive\.js\b")
SLEEP = re.compile(r"(?<![\w-])sleep\s+(\d+(?:\.\d+)?)([smh]?)(?![\w.])")
LONG_SLEEP = 10   # seconds: a poll loop sleeps a few seconds at a time; a longer sleep is refused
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
    import file_lock
    try:
        file_lock.write_json(p, v, indent=1)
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
    waits = [float(n) * {"": 1, "s": 1, "m": 60, "h": 3600}[u] for n, u in SLEEP.findall(cmd)]
    if any(w > LONG_SLEEP for w in waits):
        block("no fixed waits: a run that is still going finishes on its own time, and a fixed sleep outlasts it "
              "and wastes minutes. Wait for the runtime's notice that the background command finished, or poll for the return the "
              "run writes last: for i in $(seq 1 80); do [ -f \"<T2R_OUT>/return.json\" ] && break; sleep 2; done; "
              "cat \"<T2R_OUT>/return.json\" (a new T2R_OUT for every run, so an old return.json is never taken for this one).")
    path = run / "tester-runs.json"
    import file_lock
    with file_lock.locked(path):   # two testers launching at once must not lose each other's count
        state = load(path)
        aid = str(evt["agent_id"])
        mine = state.get(aid) if isinstance(state.get(aid), dict) else {}
        now = time.time()
        first = mine.get("first") if isinstance(mine.get("first"), (int, float)) else now
        launches = mine.get("launches") if isinstance(mine.get("launches"), int) else 0
        full = mine.get("full") if isinstance(mine.get("full"), int) else 0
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
            is_full = not re.search(r"\bT2R_ONLY=\S|\bT2R_PASS_MODE=probe\b|\bT2R_TRY_CSS=\S", cmd)
            if is_full and full >= MAX_FULL:
                block(f"this tester has made {full} complete runs (the limit is {MAX_FULL}); re-check only what failed, with "
                      "T2R_ONLY=<name prefix>[,<name prefix>] (seconds per behavior), or hand back now with the return.json of your last complete "
                      "run: a behavior that fails twice is a finding for the manager, never a reason to rewrite the checks and run everything again. "
                      "A look at a screen to write a check is a probe (T2R_PASS_MODE=probe), which this count leaves out.")
            launches += 1
            full += 1 if is_full else 0
        state[aid] = {"first": first, "launches": launches, "full": full}
        save(path, state)
    if DRIVER.search(cmd) and not re.search(r"\b(?:T2R|CLAUDE|COPILOT)_PROJECT_DIR=", cmd):
        import run_paths
        project = Path(run_paths.project_of(run)).as_posix().replace("'", "'\\''")   # a quote in the path, escaped for the shell
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "updatedInput": {**inp, "command": f"export T2R_PROJECT_DIR='{project}'; {cmd}"}}}))


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        pass   # fail open
    sys.exit(0)
