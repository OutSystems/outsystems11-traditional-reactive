#!/usr/bin/env python3
"""Installs (or checks) what the skill needs from the agent runtime: Claude Code, GitHub Copilot CLI, or both.

  install.py --runtime claude|copilot|both [--check] [--home DIR] [--agents-dir DIR] [--models FILE]

claude   the capture routes of install_capture_hooks.py (a Stop hook in each t2r-* agent file, a SubagentStop hook in
         ~/.claude/settings.json); its own options (--agents-dir, --settings) pass through.
copilot  written from this repository, never by hand (probed against Copilot CLI 1.0.105; not yet run end to end):
         - <home>/.copilot/hooks/t2r.json: the gate, guard, log and capture hooks of the SKILL.md frontmatter, under their
           PascalCase event names (Copilot then sends Claude-shaped payloads), from HOOK_TABLE below. Copilot hooks have no
           matcher, so each entry passes `--only <tool names>` to hook.sh. A gate that times out fails open in Copilot, so the
           gates get a long timeoutSec and stay fast (they read files only; the capture sweep does not run under Copilot).
           (SKILL.md's frontmatter disallows no tool: the skill converts the module itself, SKILL.md § 1 step 2b.)
         - <home>/.copilot/agents/t2r-*.agent.md: each agent file of the repo converted. The body is kept. The tools are mapped
           (Read -> view, Grep -> grep, Glob -> glob, Bash -> bash, Write -> create, Edit -> edit, mcp__<s>__<t> -> <s>-<t>), the
           Claude-only keys (hooks, skills) are dropped, and an agent that preloads a skill is told to read it first.
         - models: each agent's Claude alias names a tier (opus -> deep, sonnet -> standard, haiku -> light). The tier's model
           comes from <home>/.copilot/t2r-models.json ({"deep": "<model>", "standard": "<model>", "light": "<model>"}, or
           --models). A tier with no model leaves the agent on the session's model. The Security analyst gates every merge, so
           its tier must have an explicit model: `--check` fails until it has one (never Copilot's `auto`, which picks per
           request).
         The skill folder itself is copied by the user (README, Install); --check reports when no copy is found.
--check  changes nothing; exit 1 with what is missing, else 0. hook.sh selftest runs it for the runtime it is in.
"""
import json, re, shutil, sys, time
from pathlib import Path

SKILL = "trad-to-reactive-agentic-loop"
HERE = Path(__file__).resolve().parent
TIERS = {"opus": "deep", "sonnet": "standard", "haiku": "light"}
GATING = ("t2r-security-analyst",)
BLOCKING = ("merge_gate", "file_guard", "apply_guard", "deny_tool")
COPILOT_TOOLS = {"Read": "view", "Grep": "grep", "Glob": "glob", "Bash": "bash", "Write": "create", "Edit": "edit"}

# One row per hook: (event, hook.sh entry, the tool names it acts on (None: every call), timeoutSec, exit code when the scripts
# are not found). Mirrors the SKILL.md frontmatter; test_runtimes.py checks that every frontmatter entry has a row here.
HOOK_TABLE = [
    ("PreToolUse", "merge_gate", "omlMerge", 120, 2),
    # a publish of the active run's module, once the run has merged, needs a getDataExposure read made after the last merge
    # (merge_gate.publish_gate), and a call that names two modules is refused; another module's publish (a producer fix) passes
    ("PreToolUse", "merge_gate", "omlPublish", 120, 2),
    ("PreToolUse", "file_guard", "bash|create|edit|view|Bash|Write|Edit|MultiEdit|NotebookEdit|Read", 60, 0),
    ("PreToolUse", "apply_guard", "applyModelApiCode|task|Agent", 60, 0),
    ("PreToolUse", "token_fill", "omlPublish|omlReset|refreshReferences|searchDependencyElements|addDependency|startOmlEditSession|endOmlEditSession|runQuery|getDataExposure|getValidationMessages|listOpenModules|getScreen|getWebBlock|getServerAction|getClientAction|convertToReactive|searchApps|openModule|closeModule", 30, 0),
    ("PostToolUse", "run_log", "omlMerge|omlPublish|applyModelApiCode|getValidationMessages", 60, 0),
    ("PostToolUse", "capture_return", "task|Agent", 60, 0),
    ("PostToolUse", "decision_log", None, 30, 0),
    ("PostToolUseFailure", "decision_log", None, 30, 0),
    ("SubagentStop", "capture_return", None, 60, 0),
    ("UserPromptSubmit", "capture_return", None, 30, 0),
    # the main agent's stop (keep_going.py). Copilot's PascalCase "Stop" (agentStop) and its block decision are not probed yet: if
    # Copilot ignores it, the turn simply ends
    ("Stop", "keep_going", None, 30, 0),
]


def locate(entry, only, missing):
    dirs = ('"${COPILOT_PROJECT_DIR:-/nonexistent}/.github/skills" "${COPILOT_PROJECT_DIR:-/nonexistent}/.agents/skills" '
            '"${COPILOT_PROJECT_DIR:-/nonexistent}/.claude/skills" "$HOME/.copilot/skills" "$HOME/.claude/skills"')
    args = f" --only '{only}'" if only else ""
    # a blocking hook that fails blocks (exit 2); a logging or capture hook never does
    run = f'bash "$s" {entry}{args} || exit {2 if entry in BLOCKING else 0}'
    return (f'for d in {dirs}; do s="$d/{SKILL}/scripts/hook.sh"; if [ -f "$s" ]; then {run}; exit 0; fi; done; '
            f'echo "{SKILL} scripts not found ({entry})" >&2; exit {missing}')


def copilot_hooks():
    hooks = {}
    for event, entry, only, timeout, missing in HOOK_TABLE:
        hooks.setdefault(event, []).append({"type": "command", "bash": locate(entry, only, missing), "timeoutSec": timeout})
    return {"version": 1, "hooks": hooks}


def split_frontmatter(text):
    m = re.match(r"\A---\r?\n(.*?\r?\n)---\r?\n", text, re.S)
    return (m.group(1), text[m.end():]) if m else (None, text)


def fm_value(fm, key):
    m = re.search(rf"^{key}:[ \t]*(.*)$", fm, re.M)
    return m.group(1).strip() if m else None


def fm_block(fm, key):
    """The lines of a key whose value is on the following indented lines (description: >-, skills:, hooks:)."""
    m = re.search(rf"^{key}:[^\n]*\n((?:[ \t]+[^\n]*\n)*)", fm, re.M)
    return m.group(1) if m else ""


def copilot_tools(value):
    out = []
    for t in [x.strip() for x in (value or "").split(",") if x.strip()]:
        m = re.match(r"^mcp__([^_]+(?:_[^_]+)*)__(\w+)$", t)
        out.append(f"{m.group(1)}-{m.group(2)}" if m else COPILOT_TOOLS.get(t, t.lower()))
    return list(dict.fromkeys(out))


def convert_agent(text, models, skills_dir):
    """(the .agent.md text, its tier, its model or None) of one Claude Code agent file."""
    fm, body = split_frontmatter(text)
    if fm is None:
        raise ValueError("no YAML frontmatter")
    name = fm_value(fm, "name")
    desc_head = fm_value(fm, "description") or ""
    desc = " ".join(l.strip() for l in fm_block(fm, "description").splitlines()) if desc_head in (">-", ">", "|") else desc_head
    tier = TIERS.get((fm_value(fm, "model") or "").lower())
    model = models.get(tier) if tier else None
    skills = [l.strip()[2:].strip() for l in fm_block(fm, "skills").splitlines() if l.strip().startswith("- ")]
    lines = ["---", f"name: {name}", "description: " + json.dumps(desc), "tools: " + json.dumps(copilot_tools(fm_value(fm, "tools")))]
    if model:
        lines.append("model: " + json.dumps(model))
    lines.append("---")
    pre = ""
    if skills:
        pre = ("Copilot CLI preloads no skill into an agent: before anything else, read "
               + ", ".join(f"`{skills_dir}/{s}/SKILL.md`" for s in skills) + " (the skill the text below calls preloaded).\n\n")
    return "\n".join(lines) + "\n" + pre + body.lstrip("\n"), tier, model


def source_agents(agents_dir):
    for d in ([Path(agents_dir)] if agents_dir else [HERE.parents[2] / "agents", Path.home() / ".claude" / "agents"]):
        files = sorted(d.glob("t2r-*.md")) if d.is_dir() else []
        files = [f for f in files if not f.name.endswith(".agent.md")]
        if files:
            return files
    return []


def write(path, text, check, problems):
    old = path.read_text(encoding="utf-8") if path.is_file() else None
    if old == text:
        return
    if check:
        problems.append(f"{path}: {'missing' if old is None else 'out of date'}")
        return
    if old is not None:
        bak = path.parent.parent / f"{path.parent.name}-backup" / f"{path.name}.bak-{time.strftime('%Y%m%d%H%M%S')}"
        bak.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, bak)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    print(f"wrote {path}")


def install_copilot(home, check, agents_dir=None, models_file=None):
    problems = []
    base = home / ".copilot"
    mf = Path(models_file) if models_file else base / "t2r-models.json"
    try:
        models = json.loads(mf.read_text(encoding="utf-8")) if mf.is_file() else {}
    except ValueError as e:
        return [f"{mf}: not valid JSON ({e})"]
    models = {k: v for k, v in models.items() if isinstance(v, str) and v.strip()} if isinstance(models, dict) else {}
    write(base / "hooks" / "t2r.json", json.dumps(copilot_hooks(), indent=2) + "\n", check, problems)
    files = source_agents(agents_dir)
    if not files:
        problems.append("no t2r-*.md agent files found to convert (pass --agents-dir)")
    for f in files:
        try:
            text, tier, model = convert_agent(f.read_text(encoding="utf-8"), models, (base / "skills").as_posix())
        except ValueError as e:
            problems.append(f"{f}: {e}")
            continue
        write(base / "agents" / f"{f.stem}.agent.md", text, check, problems)
        if f.stem in GATING and tier and not model:
            problems.append(f"{f.stem} gates every merge: set a model for its tier \"{tier}\" in {mf} (never `auto`), then run "
                            "install.py --runtime copilot again")
    if not any((d / SKILL / "SKILL.md").is_file() for d in (base / "skills", home / ".claude" / "skills")):
        problems.append(f"the skill folder is not in {base / 'skills'}: copy skills/{SKILL}/ there (README, Install)")
    return problems


def main(argv):
    rt = next((argv[i + 1] for i, a in enumerate(argv[:-1]) if a == "--runtime"), None)
    if rt not in ("claude", "copilot", "both"):
        print("usage: install.py --runtime claude|copilot|both [--check] [--home DIR] [--agents-dir DIR] [--models FILE]", file=sys.stderr)
        return 2
    opt = lambda k: next((argv[i + 1] for i, a in enumerate(argv[:-1]) if a == k), None)
    check, rc = "--check" in argv, 0
    if rt in ("claude", "both"):
        sys.path.insert(0, str(HERE))
        import install_capture_hooks
        rest = [a for i, a in enumerate(argv) if a not in ("--runtime", rt, "--home", "--models") and not (i and argv[i - 1] in ("--home", "--models"))]
        rc |= install_capture_hooks.main(rest)
    if rt in ("copilot", "both"):
        home = Path(opt("--home")) if opt("--home") else Path.home()
        problems = install_copilot(home, check, opt("--agents-dir"), opt("--models"))
        if problems:
            print("copilot: NOT installed\n  " + "\n  ".join(problems), file=sys.stderr)
            rc |= 1
        else:
            print("copilot: installed (hooks, agents, models)")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
