#!/usr/bin/env python3
"""PostToolUse / PostToolUseFailure hook: appends one JSON line per tool call to <run>/decision-log.jsonl.

The log is the independent record of a run, written by a hook the manager cannot skip: what was called, by whom (the manager or a
subagent), with which arguments (shortened, secrets removed) and how it came out. `decision_report.py` and the t2r-run-reporter
agent turn it into the report on the run's decisions. It records actions, not reasoning: the reasoning that led to a call is in the
transcript (the line names its path once), and the manager's own account is <run>/changelog.md.

One line:  {"ts", "t", "event", "tool", "agent", "agentId", "toolUseId", "session", "in": {...shortened...}, "out": "...shortened...",
"failed": bool}. `agent` is "manager" or the subagent's type, and `agentId` (subagents only) tells two calls of the same agent apart.
The subagents log their calls too: each run agent's file declares this hook for its own calls (Claude Code), and under Copilot CLI the
session's hooks see every agent's calls. Its reasoning is in that agent's transcript.
`t` is the same instant as `ts` in epoch seconds with milliseconds (`run_metrics.py` reads it). The first call of each session also adds a
line to <run>/transcripts.jsonl naming that session's transcript.
`in` keeps every string argument up to LIMIT characters; a longer one (the Model API code of an apply, a packet) is replaced by
{"len": N, "sha256": "...", "head": "first characters"} so the log stays small and a change is still identifiable.

After a call that closes a metrics stage (a merge that merged, a publish, a runtime-tester return, the final audit; see
run_metrics.milestone) it appends the `run_metrics --brief` line to <run>/milestones.jsonl (migration/log.md lists it in time order) and
hands the same line to the model, so the manager never has to run it at a milestone.

Never blocks and never fails the run: outside an active run (run_scope.py: no current run, after end-run, another session's
run) it writes nothing, and any error goes to stderr with exit 0.
"""
import hashlib, json, os, re, sys, time
from pathlib import Path

def append_line(path, text):
    """Append one line under an exclusive lock on <path>.lock (file_lock.py). The manager and its subagents run this hook at the same
    moment, and an append is not atomic on every platform (on Windows the C runtime seeks to the end, then writes): two writers
    can overwrite each other and lose a row. A lock that cannot be taken within about 10 seconds falls back to a plain append (the
    hook never fails). The .lock file stays: removing it while another writer waits on it would let two writers in at once."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import file_lock
    data = (text.rstrip("\n") + "\n").encode("utf-8")
    with file_lock.locked(path):
        with open(path, "ab") as f:
            f.write(data)


LIMIT = 400          # characters of a string argument kept whole
OUT_LIMIT = 500      # characters of the result kept
HEAD = 160           # characters kept of a string that was shortened


TOKEN = re.compile(r"(session\s*token[^0-9a-fA-F]{0,24})[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}", re.I)


TEST_ACCOUNT_ENV = re.compile(r"^T2R_TEST_(?:USER|PASSWORD)(?:_\w+)?$")
# T2R_TEST_USER=... / T2R_TEST_PASSWORD_<ROLE>=... typed into a command (credentials given in chat, passed to one drive.js run)
TEST_ACCOUNT_ARG = re.compile(r"""(\bT2R_TEST_(?:USER|PASSWORD)\w*\s*[=:]\s*)(?:"[^"]*"|'[^']*'|[^\s;&|]+)""")


def credential_values(run):
    """The test user's name and password, to be redacted from every logged line: the T2R_TEST_USER* / T2R_TEST_PASSWORD*
    environment variables (SKILL.md section 0). Values shorter than 4 characters are not redacted (they would blank ordinary text)."""
    vals = [v for k, v in os.environ.items() if TEST_ACCOUNT_ENV.match(k)]
    return sorted({x for x in vals if isinstance(x, str) and len(x) >= 4}, key=len, reverse=True)


def redact(text, secrets):
    for s in secrets:
        text = text.replace(s, "<redacted>")
    return TEST_ACCOUNT_ARG.sub(lambda m: m.group(1) + "<redacted>", text)


def short(v, secrets):
    if isinstance(v, dict):
        return {str(k): ("<redacted>" if str(k).lower() == "sessiontoken" else short(x, secrets)) for k, x in list(v.items())[:40]}
    if isinstance(v, str):
        v = redact(v, secrets)
        v = TOKEN.sub(lambda m: m.group(1) + "<redacted>", v)
        if len(v) <= LIMIT:
            return v
        return {"len": len(v), "sha256": hashlib.sha256(v.encode("utf-8", "replace")).hexdigest()[:16], "head": v[:HEAD]}
    if isinstance(v, list):
        return [short(x, secrets) for x in v[:40]] + (["... %d more" % (len(v) - 40)] if len(v) > 40 else [])
    return v


def result_text(evt, secrets):
    r = evt.get("tool_response", evt.get("error"))
    if r is None:
        return ""
    try:
        t = r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)
    except (TypeError, ValueError):
        t = str(r)
    t = redact(t, secrets)
    return t if len(t) <= OUT_LIMIT else t[:OUT_LIMIT] + "...(%d characters)" % len(t)


def register_transcript(run, evt, t):
    """One line per session in <run>/transcripts.jsonl, so a run that continues in a new session (resume) still finds every transcript.
    Only the manager's own calls register: a subagent's hook event may name its own file."""
    path, sid = evt.get("transcript_path"), evt.get("session_id")
    if not path or not sid or evt.get("agent_id") or evt.get("agent_type"):
        return
    reg = run / "transcripts.jsonl"
    try:
        if reg.is_file() and any(json.loads(l).get("session") == sid for l in reg.read_text(encoding="utf-8").splitlines() if l.strip()):
            return
        with open(reg, "a", encoding="utf-8") as f:
            f.write(json.dumps({"session": sid, "transcript": str(path), "t": t, "runtime": evt.get("runtime") or "claude"}) + "\n")
    except (OSError, ValueError):
        pass



def _subagent_scope(evt):
    """(run folder, module.json content) for a subagent's own tool call that carries its own session id (GitHub Copilot CLI,
    runtime.py): it belongs to the run when the run recorded the launch of that agent id (returns/launch-<id>.json). An event of any
    other session stays out."""
    aid = evt.get("agent_id") if isinstance(evt, dict) else None
    if not isinstance(aid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", aid):
        return None
    from run_scope import foreign_run
    scope = foreign_run(evt)
    if scope is None or not (scope[0] / "returns" / f"launch-{aid}.json").is_file():
        return None
    return scope

def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import runtime
    try:
        evt = runtime.read_event(sys.stdin.read())
    except ValueError:  # Unclassified included: a log line is never worth blocking a call
        print("decision_log: hook input is not JSON; nothing logged", file=sys.stderr)
        return
    if not isinstance(evt, dict):
        return
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from run_scope import run_scope
    import run_paths
    scope = run_scope(evt) or _subagent_scope(evt)
    if scope is None:
        return
    run = scope[0]
    try:  # a background subagent's return the SubagentStop hook did not save (capture_return.sweep)
        import capture_return
        capture_return.sweep(run, evt)
    except Exception:
        pass
    import session_token
    session_token.learn(evt, run_paths.project_of(run))   # the token the manager used, so a lost one can be put back (session_token.py)
    secrets = credential_values(run)
    kept = session_token.current(run_paths.project_of(run))   # resume-brief prints it for the manager: never into the log
    if kept:
        secrets = sorted({*secrets, kept}, key=len, reverse=True)
    event = str(evt.get("hook_event_name", ""))
    line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": event, "tool": str(evt.get("tool_name", "")),
            "agent": str(evt.get("agent_type") or evt.get("agent_id") or "manager"),
            **({"agentId": str(evt["agent_id"])} if evt.get("agent_id") else {}), "toolUseId": evt.get("tool_use_id"),
            "session": evt.get("session_id"), "in": short(evt.get("tool_input", {}), secrets), "out": result_text(evt, secrets),
            "failed": event == "PostToolUseFailure"}
    cmd = (evt.get("tool_input") or {}).get("command") if isinstance(evt.get("tool_input"), dict) else None
    if line["tool"] == "Bash" and isinstance(cmd, str):
        # `T="bash <skill>/scripts/hook.sh t2r_tools"; $T gen-enum` (tools.md) names the subcommand through $T: counted when the
        # same command defines T as the t2r_tools launcher (shell variables do not outlive a Bash call)
        via_t = r"|\$\{?T\}?" if re.search(r"(?<![\w$])T=[\"']?[^\n;&]*t2r_tools", cmd) else ""
        subs = re.findall(r"(?:t2r_tools|run_control" + via_t + r")\s+([a-z][a-z-]*)", cmd)
        if subs:
            line["t2r"] = subs  # kept whole: a long command is shortened above, and run_metrics needs the subcommand
    if line["tool"] == "AskUserQuestion":
        # the user may type a test account under Other, in any form; the answers stay in the session transcript, so the log keeps
        # that the call was made and never what was answered
        line["out"] = "(the user's answers are in the session transcript, not in this log)"
    line["t"] = round(time.time(), 3)  # epoch seconds with milliseconds: run_metrics cuts the transcripts at these instants
    log = run / "decision-log.jsonl"
    if not log.exists() and evt.get("transcript_path"):
        line["transcript"] = str(evt["transcript_path"])  # said once, on the first line
    register_transcript(run, evt, line["t"])
    append_line(log, json.dumps(line, ensure_ascii=False))
    if line["agent"] == "manager":
        metrics_line(run, line)


def metrics_line(run, line):
    """At a milestone: the brief metrics line, appended to <run>/milestones.jsonl (migration/log.md shows it in time order) and returned to
    the model as additional context. The change log stays the manager's own account."""
    try:
        import run_metrics
        if not run_metrics.milestone(line):
            return
        rep = run_metrics.build(run, line["t"] + 0.001)
        if rep is None:
            return
        text = run_metrics.brief(rep)
        with open(run / "milestones.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": line["t"], "text": text}, ensure_ascii=False) + "\n")
        ctx = f"{text} (kept for migration/log.md by the hook; quote it in your next message as it is)"
        if line["event"] == "PostToolUse":  # a failed call's hook gets no context field; milestones.jsonl still has the line
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": ctx}}))
    except Exception as e:  # metrics never block the run
        print(f"decision_log: metrics line not written ({e!r})", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # a broken logger must not stop the run
        print(f"decision_log: unexpected error {e!r}; this call was not logged", file=sys.stderr)
    sys.exit(0)
