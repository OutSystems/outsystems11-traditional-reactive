#!/usr/bin/env python3
"""Installs (or checks) the two routes that deliver a t2r-* subagent's stop event to capture_return, and the SessionStart hook that
puts resume-brief into the context after a compaction (after_compact.py; a missing one is only a warning).

Why (verified on Claude Code 2.1.316): hooks in a SKILL's frontmatter are scoped to the main agent. They see none of a subagent's
events, so the SKILL.md SubagentStop entry never fires, and every Agent call runs in the background (the harness picks it), so
PostToolUse(Agent) only ever sees "async_launched". Without another route no Security return is ever captured and the merge
gate blocks every run. The routes:
  1. a `Stop` hook in each t2r-* agent file's own frontmatter (run as that subagent's SubagentStop), calling
     `hook.sh capture_return --agent-type <name>`;
  2. a SubagentStop hook in the user's settings (default ~/.claude/settings.json), matcher = the t2r-* agent types, calling
     `hook.sh capture_return`. capture_return does nothing outside an active run, so it is harmless in other projects.
Both may fire for one agent: capture_return ignores a second capture of the same agent id.

Usage:
  install_capture_hooks.py [--check] [--agents-dir DIR ...] [--settings FILE]
--check  changes nothing; exit 1 and a list of what is missing when a route is not installed, else exit 0.
Default agent folders: ~/.claude/agents, the agents folder beside this install (a plugin or a repo checkout: <root>/agents)
and, when it exists, $CLAUDE_PROJECT_DIR/.claude/agents; only folders holding t2r agents are used. Each t2r-* agent found
there is patched (the repo's own agent files already carry the hook); a missing agent file is reported (SKILL.md section 0
needs all of them).
This file is protected by the file guard while a run is active (scripts/), and so are the agent files and settings: run it
from a terminal (or `! <command>` in Claude Code), never from the manager.
"""
import json, os, re, shutil, sys, time
from pathlib import Path

CAPTURED = ("t2r-security-analyst", "t2r-logic-analyst", "t2r-ui-analyst", "t2r-ui-fidelity-analyst", "t2r-runtime-tester",
            "t2r-solver", "t2r-reviewer")
SKILL = "trad-to-reactive-agentic-loop"
LOCATE = ('for d in "$CLAUDE_PROJECT_DIR/.claude/skills" "$HOME/.claude/skills" "${CLAUDE_PLUGIN_ROOT:-/nonexistent}/skills"; do '
          's="$d/' + SKILL + '/scripts/hook.sh"; if [ -f "$s" ]; then bash "$s" capture_return{args}; exit 0; fi; done; '
          'echo "' + SKILL + ' scripts not found; the analyst return was not captured, so the merge gate will block" >&2; exit 0')
MARK = "capture_return --agent-type"
MATCHER = "|".join(list(CAPTURED) + [f"trad-to-reactive:{a}" for a in CAPTURED])


def agent_hook_block(name):
    cmd = LOCATE.replace("{args}", f" --agent-type {name}")
    return ("hooks:\n"
            "  Stop:\n"
            "    - hooks:\n"
            "        - type: command\n"
            "          shell: bash\n"
            f"          command: '{cmd}'\n")


def split_frontmatter(text):
    m = re.match(r"\A---\r?\n(.*?\r?\n)---\r?\n", text, re.S)
    return (m.group(1), text[m.end():]) if m else (None, text)


def patch_agent(path, check):
    text = path.read_text(encoding="utf-8")
    fm, body = split_frontmatter(text)
    name = path.stem
    if fm is None:
        return f"{path}: no YAML frontmatter"
    if MARK in fm:
        return None
    if re.search(r"^hooks:", fm, re.M):
        return f"{path}: already has a hooks: key without the capture hook; add the Stop entry by hand:\n{agent_hook_block(name)}"
    if check:
        return f"{path}: the Stop capture hook is missing"
    new = "---\n" + fm + agent_hook_block(name) + "---\n" + body
    # the backup goes outside the agents folder: a *.md.bak-* file next to the agent could be loaded as an agent definition
    bak = path.parent.parent / "agents-backup" / f"{path.name}.bak-{time.strftime('%Y%m%d%H%M%S')}"
    bak.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, bak)
    path.write_text(new, encoding="utf-8")
    print(f"patched {path}")
    return None


def patch_settings(path, check):
    data = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as e:
            return f"{path}: not valid JSON ({e}); add the SubagentStop hook by hand"
    hooks = data.setdefault("hooks", {}) if isinstance(data, dict) else None
    if not isinstance(hooks, dict):
        return f"{path}: 'hooks' is not an object"
    stop = hooks.setdefault("SubagentStop", [])
    ours = [e for e in stop if isinstance(e, dict) and "capture_return" in json.dumps(e) and SKILL in json.dumps(e)]
    if ours:
        # an entry that lacks one of the captured agent types loses that agent's returns, so it is widened to MATCHER
        names = {n for e in ours for n in str(e.get("matcher") or "").split("|")}
        lacking = [a for a in CAPTURED if a not in names]
        if not lacking:
            return None
        if check:
            return f"{path}: the SubagentStop capture hook's matcher lacks {', '.join(lacking)}"
        shutil.copy2(path, path.with_name(path.name + f".bak-{time.strftime('%Y%m%d%H%M%S')}"))
        for e in ours:
            e["matcher"] = MATCHER
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"widened the SubagentStop matcher in {path}")
        return None
    if check:
        return f"{path}: the SubagentStop capture hook is missing"
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + f".bak-{time.strftime('%Y%m%d%H%M%S')}"))
    stop.append({"matcher": MATCHER, "hooks": [{"type": "command", "command": LOCATE.replace("{args}", "")}]})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"patched {path}")
    return None


AFTER_COMPACT = ('for d in "$CLAUDE_PROJECT_DIR/.claude/skills" "$HOME/.claude/skills" "${CLAUDE_PLUGIN_ROOT:-/nonexistent}/skills"; do '
                 's="$d/' + SKILL + '/scripts/hook.sh"; if [ -f "$s" ]; then bash "$s" after_compact; exit 0; fi; done; exit 0')


def patch_session_start(path, check):
    """The SessionStart hook (matcher "compact") that puts resume-brief into the context after a compaction (after_compact.py). It
    saves tokens and guards nothing, so a missing one is a warning, never a failed check. Returns a warning or None."""
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except ValueError as e:
        return f"{path}: not valid JSON ({e}); add the SessionStart compact hook by hand"
    hooks = data.setdefault("hooks", {}) if isinstance(data, dict) else None
    if not isinstance(hooks, dict):
        return f"{path}: 'hooks' is not an object"
    start = hooks.setdefault("SessionStart", [])
    if not isinstance(start, list):
        return f"{path}: 'hooks.SessionStart' is not a list"
    if any(isinstance(e, dict) and "after_compact" in json.dumps(e) and SKILL in json.dumps(e) for e in start):
        return None
    if check:
        return f"{path}: the SessionStart compact hook (resume-brief after a compaction) is missing"
    shutil.copy2(path, path.with_name(path.name + f".bak-{time.strftime('%Y%m%d%H%M%S')}"))
    start.append({"matcher": "compact", "hooks": [{"type": "command", "command": AFTER_COMPACT}]})
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"added the SessionStart compact hook to {path}")
    return None


def main(argv):
    check = "--check" in argv
    dirs, settings = [], Path.home() / ".claude" / "settings.json"
    i = 0
    while i < len(argv):
        if argv[i] == "--agents-dir" and i + 1 < len(argv):
            dirs.append(Path(argv[i + 1])); i += 2; continue
        if argv[i] == "--settings" and i + 1 < len(argv):
            settings = Path(argv[i + 1]); i += 2; continue
        i += 1
    if not dirs:
        # the agents folder next to this install: ~/.claude/agents for a copied skill, <plugin root>/agents for a plugin or a
        # checkout of the repo (skills/<skill>/scripts/ -> ../../../agents)
        beside = Path(__file__).resolve().parents[3] / "agents"
        for d in (Path.home() / ".claude" / "agents", beside):
            if d.is_dir() and d not in dirs and any((d / f"{n}.md").is_file() for n in CAPTURED):
                dirs.append(d)
        proj = os.environ.get("CLAUDE_PROJECT_DIR")
        if proj and (Path(proj) / ".claude" / "agents").is_dir():
            dirs.append(Path(proj) / ".claude" / "agents")
        if not dirs:
            dirs = [Path.home() / ".claude" / "agents"]
    problems, found = [], set()
    for d in dirs:
        for name in CAPTURED:
            p = d / f"{name}.md"
            if p.is_file():
                found.add(name)
                err = patch_agent(p, check)
                if err:
                    problems.append(err)
    for name in CAPTURED:
        if name not in found:
            problems.append(f"agent {name} not found in {', '.join(str(d) for d in dirs)}")
    err = patch_settings(settings, check)
    if err:
        problems.append(err)
    warn = patch_session_start(settings, check) if not err else None
    if warn:
        print(f"warning: {warn} (run this script without --check to add it)", file=sys.stderr)
    if problems:
        print("capture hooks: NOT installed\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    print("capture hooks: installed (agent Stop hooks + settings SubagentStop)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
