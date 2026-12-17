#!/usr/bin/env python3
"""PreToolUse hook (matcher: the Service Studio MCP tools): puts the run's session token on a call that has none.

The apply guard and the merge gate do this themselves for applyModelApiCode and omlMerge (they already rewrite or inspect those calls,
and two hooks that both rewrite one call would overwrite each other). This hook covers every other Service Studio tool: publish, the
edit-session calls, reads and queries. createSessionToken is left alone. See session_token.py.

Outside an active run (run_scope.py) nothing happens. Any problem leaves the call as it was. The one block: a call with no valid token
in auto mode (`permission_mode`), which would be refused after the rewrite anyway, gets the way to the token (`resume-brief`).
"""
import json, sys
from pathlib import Path

HANDLED_ELSEWHERE = ("__applyModelApiCode", "__omlMerge", "__createSessionToken")


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import runtime
    try:
        evt = runtime.read_event(sys.stdin.read())
    except ValueError:
        return
    if not isinstance(evt, dict):
        return
    tool = str(evt.get("tool_name", ""))
    if "servicestudio" not in tool or tool.endswith(HANDLED_ELSEWHERE):
        return
    from run_scope import run_scope, project_dir
    if run_scope(evt) is None:
        return
    import session_token
    why = session_token.refusal(evt, evt.get("tool_input"))
    if why:   # auto mode would refuse the rewritten call with an opaque message: say how to get the token instead
        print(f"token_fill: {why}", file=sys.stderr)
        sys.exit(2)
    filled = session_token.fill(evt.get("tool_input"), project_dir(evt))
    if filled is not None:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": filled}}))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"token_fill: {e!r}; the call was left as it was", file=sys.stderr)
    sys.exit(0)
