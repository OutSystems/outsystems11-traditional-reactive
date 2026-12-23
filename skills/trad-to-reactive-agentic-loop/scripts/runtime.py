#!/usr/bin/env python3
"""Which agent runtime runs the hooks, Claude Code or GitHub Copilot CLI, and the one payload shape every hook script reads.

The scripts (merge_gate, file_guard, apply_guard, capture_return, run_log, decision_log) read Claude Code's hook payload. Under
Copilot CLI, read_event() turns Copilot's payload into that shape first, so the gate logic has one copy. What a Copilot payload
looks like comes from two probes (Copilot CLI 1.0.105, macOS, 2026-11-03), not from a run in this repo:
  - hooks registered under their PascalCase names get hook_event_name, session_id, tool_name, tool_input, cwd;
  - an MCP tool is named <server>-<tool> (servicestudio-omlMerge), its arguments in the same {"input": {...}} shape;
  - built-in tools are bash, view, edit, create, task, grep, glob;
  - PostToolUse carries tool_result {result_type, text_result_for_llm}; the task (agent) tool runs synchronously;
  - SubagentStop carries agent_type, agent_id, last_assistant_message and transcript_path (the main session's events.jsonl);
  - hooks also fire for a subagent's own tool calls, with agent_id and the subagent's own session_id;
  - the project folder is COPILOT_PROJECT_DIR (COPILOT_HOOK_DIR is also set).

Fail closed: under Copilot, a tool event that has no tool_name or no tool_input object raises Unclassified; the blocking
hooks (merge gate, guards) block on it, the logging hooks skip it. Normalising never turns a blocking event into a passing
one: a name this module does not know is passed on unchanged, and the scripts treat an unknown tool as they always have.
Under Claude Code the payload is returned as it came.
"""
import json, os, re

COPILOT_ENV = ("COPILOT_HOOK_DIR", "COPILOT_CLI", "COPILOT_PROJECT_DIR")
BUILTIN = {"bash": "Bash", "view": "Read", "edit": "Edit", "create": "Write", "task": "Agent", "grep": "Grep", "glob": "Glob"}
MCP_NAME = re.compile(r"^(?P<server>[a-z0-9][a-z0-9_.]*)-(?P<tool>[a-z][A-Za-z0-9_]*)$")
TOOL_EVENTS = ("PreToolUse", "PostToolUse", "PostToolUseFailure")


class Unclassified(ValueError):
    """A Copilot hook payload this module cannot map onto the shape the scripts read."""


def is_copilot(evt=None):
    """True under GitHub Copilot CLI: one of its hook environment variables is set, or the payload already says so."""
    return any(os.environ.get(k) for k in COPILOT_ENV) or (isinstance(evt, dict) and evt.get("runtime") == "copilot")


def is_claude():
    """True when Claude Code runs this: it sets CLAUDECODE in its shell and CLAUDE_PROJECT_DIR for hooks. Copilot CLI is never taken
    for it, and neither is a runtime that sets neither (any other agent)."""
    return not is_copilot() and bool(os.environ.get("CLAUDECODE") or os.environ.get("CLAUDE_PROJECT_DIR"))


def name(evt=None):
    """copilot, claude, or other (an agent runtime this module does not recognise)."""
    return "copilot" if is_copilot(evt) else "claude" if is_claude() else "other"


def tool_name(n):
    """Copilot's tool name in Claude Code's form: servicestudio-omlMerge -> mcp__servicestudio__omlMerge, bash -> Bash."""
    if not isinstance(n, str):
        return n
    if n in BUILTIN:
        return BUILTIN[n]
    m = MCP_NAME.match(n)
    return f"mcp__{m.group('server')}__{m.group('tool')}" if m else n


def project_dir_env():
    """Copilot names the project folder COPILOT_PROJECT_DIR. run_paths.env_project reads it; the hook command lines that look for
    the skill under <project>/.claude/skills read CLAUDE_PROJECT_DIR, so it is copied there too."""
    if not os.environ.get("CLAUDE_PROJECT_DIR") and os.environ.get("COPILOT_PROJECT_DIR"):
        os.environ["CLAUDE_PROJECT_DIR"] = os.environ["COPILOT_PROJECT_DIR"]


def normalize(evt):
    """A Copilot payload in Claude Code's shape (a copy); a Claude Code payload unchanged."""
    if not is_copilot(evt):
        return evt
    if not isinstance(evt, dict):
        raise Unclassified("hook input is not a JSON object")
    out = dict(evt, runtime="copilot")
    ev = out.get("hook_event_name")
    if ev in TOOL_EVENTS or "tool_name" in out:
        if not isinstance(out.get("tool_name"), str) or not out["tool_name"]:
            raise Unclassified(f"{ev or 'tool'} event without a tool_name")
        if not isinstance(out.get("tool_input"), dict):
            raise Unclassified(f"{ev or 'tool'} event for {out['tool_name']} without a tool_input object")
        out["copilotToolName"] = out["tool_name"]
        out["tool_name"] = tool_name(out["tool_name"])
        if out["tool_name"] == "Agent":
            ti = dict(out["tool_input"])
            for k in ("agent_type", "agent", "agentName", "name"):
                if not ti.get("subagent_type") and isinstance(ti.get(k), str):
                    ti["subagent_type"] = ti[k]
            out["tool_input"] = ti
    tr = out.get("tool_result")
    if isinstance(tr, dict) and "tool_response" not in out:
        text = tr.get("text_result_for_llm")
        ok = str(tr.get("result_type", "success")).lower() == "success"
        resp = {"status": "completed" if ok else "failed", "content": [{"type": "text", "text": text if isinstance(text, str) else ""}]}
        for k in ("agent_id", "agentId"):
            if isinstance(tr.get(k), str):
                resp["agentId"] = tr[k]
        out["tool_response"] = resp
    return out


def read_event(raw):
    """Parse a hook's stdin and normalise it. Raises ValueError for text that is not JSON and Unclassified for a Copilot payload
    that cannot be mapped."""
    project_dir_env()
    evt = json.loads(raw)
    return normalize(evt)
