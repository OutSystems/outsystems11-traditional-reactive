#!/usr/bin/env python3
"""The Service Studio MCP session token, kept for the run so a lost one costs nothing.

The manager creates one token at the start (SKILL.md section 1) and passes it on every call. After its context is compacted it may
not have it any more: the first call after a compaction can go out with `sessionToken: PLACEHOLDER` and fail, and the
token then has to be recovered by grepping the transcript. Asking the server for a new one needs an approval dialog in Service Studio, which
can wait 15 minutes and, unattended, may not be answered.

learn(evt, project): called by the decision log after every tool call of an active run. It keeps the token the manager used (a call
    that did not fail with a token error) or the one createSessionToken returned, in <project>/t2r-runs/session-token.
fill(tool_input, project): called by the apply guard, the merge gate and token_fill.py before a call. When the call carries no valid
    token (missing, empty, a placeholder) it returns the tool input with the kept token in place; a valid token is never replaced
    (a new one made after Service Studio restarted is the manager's to use).

The refill does not work in auto mode: the hook rewrites the call after auto mode reviewed it, auto mode then gives no verdict and refuses it
("a hook changed this call's input"; the changed input, a token, cannot be written out, so it cannot be re-issued), and every Service Studio
call of the run is stuck. So the manager must pass the real token itself: `resume-brief` prints the kept one after a
compaction, and the decision log never writes it. The refill stays for hosts that let a hook change a call. When the hook input says the
session is in auto mode (`permission_mode`), a call with no valid token is blocked with that way out (refusal()) instead of rewritten.

The token is a GUID. It is already in the session transcript and in this process's input; the file adds one local copy (mode 600 where
the OS honours it) in the protected t2r-runs folder, which the file guard keeps the manager from writing.
"""
import json, os, re
from pathlib import Path

GUID = re.compile(r"^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$")
FIND = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")
REJECTED = re.compile(r"valid session token|-32002", re.I)


def path(project):
    return Path(project) / "t2r-runs" / "session-token"   # run_paths.SESSION_TOKEN


def valid(t):
    return isinstance(t, str) and GUID.match(t.strip()) is not None


def current(project):
    try:
        t = path(project).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return t if valid(t) else None


def _text(v):
    try:
        return json.dumps(v) if not isinstance(v, str) else v
    except (TypeError, ValueError):
        return str(v)


def learn(evt, project):
    """Keep the token of this call. Never raises."""
    try:
        tool = str(evt.get("tool_name", ""))
        if "servicestudio" not in tool or str(evt.get("hook_event_name", "")) == "PostToolUseFailure":
            return
        resp = _text(evt.get("tool_response"))
        token = None
        if tool.endswith("__createSessionToken"):
            m = FIND.search(resp)
            token = m.group(0) if m else None
        else:
            ti = evt.get("tool_input")
            t = ti.get("sessionToken") if isinstance(ti, dict) else None
            if valid(t) and not REJECTED.search(resp):
                token = t.strip()
        if not token or token == current(project):
            return
        p = path(project)
        p.parent.mkdir(exist_ok=True)
        import run_paths
        run_paths.ensure_ignore(project)   # never committed with the customer's documents in t2r-runs/
        p.write_text(token, encoding="utf-8")
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
    except Exception:
        return


def refusal(evt, tool_input):
    """The message to block a Service Studio call with when it carries no valid session token and the session is in auto mode (the hook's
    `permission_mode`), where the refill below would be refused with the opaque "a hook changed this call's input"; else None. The manager
    gets the way out instead: `resume-brief` prints the kept token. Other modes, and a host that sends no mode, still get the refill."""
    try:
        if not isinstance(tool_input, dict) or valid(tool_input.get("sessionToken")):
            return None
        if str(evt.get("permission_mode", "")).strip().lower() != "auto":
            return None
    except Exception:
        return None
    return ("this call carries no valid session token, and this session runs in auto mode, which refuses a call a hook has to rewrite to put "
            "one in. Run `t2r_tools resume-brief` (it prints the token the run kept), then send this "
            "call again with that sessionToken. Never send a placeholder, and never write the token to a file, the change log or a message")


def fill(tool_input, project):
    """tool_input with the kept token in place when the call has no valid one, else None."""
    if not isinstance(tool_input, dict) or valid(tool_input.get("sessionToken")):
        return None
    t = current(project)
    return {**tool_input, "sessionToken": t} if t else None
