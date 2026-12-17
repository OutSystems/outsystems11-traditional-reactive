#!/usr/bin/env python3
"""Whether a hook acts on an event: the hooks follow the run, not the session.

Claude Code keeps a skill's hooks for the rest of the session once the skill has been invoked. Without this check the merge
gate, the file guard and the logs would go on acting on everything the session does after the run, on any module. So every
hook first asks `run_scope(evt)` and does nothing (exit 0, no block, no log line) when it answers None.

A run is active when the run folder t2r-runs/current.json names exists (run_paths.py) and its module.json does not say
"active": false. With current.json gone (deleted by hand, or unreadable), the session's own claimed run stays its run (fail closed). Only that run: the other modules' run folders under t2r-runs/ are left alone until reset-run switches to one:
  - `run_control reset-run` (every form, --resume too) writes "active": true and "session": null;
  - the first hook event after that claims the run for its session ("session": <session_id>), so another session that also
    loaded the skill is outside the run;
  - `run_control end-run` (the last step of SKILL.md section 9; not pre-approved, so the user approves it) writes "active": false.
A run folder whose module.json is missing, unreadable or has no "active" field counts as active for every session, so a run is
never left unguarded (fail closed). A run that stops or crashes stays active until end-run.

`same_module(evt, module)`: whether an event targets the run's module (module.json "name", or its "key" / a tabId that holds the
key, names_module). The apply checks leave another module's
events alone; run_log logs its applies and merges under <run>/producers/<module>/ as producer fixes, and the merge gate's producer
lane (merge_gate.producer_gate) lets such a merge through when its applies are fast path or a Security return on them is clean.
Reads are not affected. An event or a module.json that names no module counts as the run's own.

`foreign_run(evt)`: the active run when it is claimed by another session. A session that is backgrounded or continued gets a new
session id, so the run's own work can arrive from a session that does not own it; run_scope then answers None and every hook
would let it through. The merge gate and the apply guard use this to block a merge or an apply of the run's module from such a
session (`reset-run --resume` in the new session hands the run over) instead of letting it pass unguarded.
"""
import json, os
from pathlib import Path

import run_paths


def project_dir(evt):
    return run_paths.project_dir(evt)


def current_run(evt):
    """The run folder the session works on (t2r-runs/current.json), or None.

    When current.json is missing or unreadable, the run this session claimed (an active run whose module.json names the event's
    session; the newest claim when there are several) is still its run: deleting current.json must not switch the hooks off."""
    project = project_dir(evt)
    if run_paths.current_folder(project) is not None:
        return run_paths.current_run(project)
    session = evt.get("session_id") if isinstance(evt, dict) else None
    if not session:
        return None
    owned = []
    for run in run_paths.all_runs(project):
        m = _read_module(run)
        if m.get("active") is not False and m.get("session") == session:
            try:
                owned.append(((run / "module.json").stat().st_mtime, str(run), run))
            except OSError:
                pass
    return max(owned)[2] if owned else None


def _read_module(run):
    p = run / "module.json"
    if not p.exists():
        return {}
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}  # unreadable: treated as an old folder, so it stays guarded
    return v if isinstance(v, dict) else {}


def _claim(run, module, session):
    module = dict(module, session=session)
    tmp = run / ".module.json.tmp"
    try:
        tmp.write_text(json.dumps(module, indent=2), encoding="utf-8")
        tmp.replace(run / "module.json")
    except OSError:
        pass
    return module


def run_scope(evt):
    """(run folder, module.json content) when the event belongs to an active run, else None."""
    run = current_run(evt)
    if run is None or not run.is_dir():
        return None
    module = _read_module(run)
    if module.get("active") is False:
        return None
    session = evt.get("session_id") if isinstance(evt, dict) else None
    if "session" in module and session:
        if module["session"] is None:
            module = _claim(run, module, session)
        elif module["session"] != session:
            return None
    return run, module


def foreign_run(evt):
    """(run folder, module.json content) when an active run exists and is claimed by a session other than the event's, else None."""
    run = current_run(evt)
    if run is None or not run.is_dir():
        return None
    module = _read_module(run)
    session = evt.get("session_id") if isinstance(evt, dict) else None
    if module.get("active") is False or not session or not module.get("session") or module["session"] == session:
        return None
    return run, module


def foreign_message(module):
    return (f"the trad-to-reactive run of {module.get('name') or 'this module'} belongs to session {module.get('session')}, not this one "
            "(a backgrounded or continued session gets a new id, and the skill's hooks may not have come with it). Start a new session, "
            "invoke the skill, run `run_control reset-run --resume` there, repeat the merge probe (SKILL.md section 1), then go on")


def _names(evt):
    """(eSpaceName at the top of tool_input, eSpaceName inside its "input" object), each stripped or None."""
    ti = evt.get("tool_input") if isinstance(evt, dict) else None
    if not isinstance(ti, dict):
        return None, None
    get = lambda h: h["eSpaceName"].strip() if isinstance(h, dict) and isinstance(h.get("eSpaceName"), str) and h["eSpaceName"].strip() else None
    return get(ti), get(ti.get("input"))


def event_module(evt):
    """The eSpaceName a tool call acts on. An MCP call carries its arguments in an "input" object, and the host reads the name only
    there: when that object is present, a name at the top of tool_input is ignored (name_conflict reports one that differs)."""
    ti = evt.get("tool_input") if isinstance(evt, dict) else None
    top, inner = _names(evt)
    return inner if isinstance(ti, dict) and isinstance(ti.get("input"), dict) else top


def name_conflict(evt):
    """The two names when tool_input names one module at its top and another inside "input" (a decoy the hooks must not be
    steered by), else None."""
    top, inner = _names(evt)
    return (top, inner) if top and inner and top.lower() != inner.lower() else None


def names_module(target, module):
    """Whether an eSpaceName names the run's module. The MCP accepts a module's name, its key, or the tabId of the tab it is open in
    ("Window 1+2/<key without hyphens>"), and listOpenModules recommends the tabId; all three count, case-insensitively. In a run,
    a tabId once made the hooks log the run's own applies as a producer module's."""
    if not isinstance(target, str) or not isinstance(module, dict):
        return False
    t = target.strip().lower()
    name = module.get("name")
    if isinstance(name, str) and name.strip() and t == name.strip().lower():
        return True
    key = module.get("key")
    if not isinstance(key, str) or not key.strip():
        return False
    key = key.strip().lower()
    compact = key.replace("-", "")
    return t in (key, compact) or ("/" in t and t.rsplit("/", 1)[1] in (key, compact))


def same_module(evt, module):
    """Whether the event acts on the run's module, by name, key or tabId (names_module). A call whose two names differ
    (name_conflict) counts as the run's own, so its apply is logged and guarded; the merge gate refuses a merge or publish of it
    outright."""
    name = module.get("name") if isinstance(module, dict) else None
    target = event_module(evt)
    if not isinstance(name, str) or not name.strip() or not target or name_conflict(evt):
        return True
    return names_module(target, module)
