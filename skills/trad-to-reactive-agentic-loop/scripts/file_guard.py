#!/usr/bin/env python3
"""PreToolUse hook (matcher Write|Edit|MultiEdit|NotebookEdit|Bash): keeps the manager's own tools off the gate's files.

Exit 2 blocks (the message goes to the model). Unreadable input also exits 2: only exit 2 blocks, so this guard fails closed.

Protected (any letter case, / or \\ separators, relative or absolute, `.` and `..` resolved). <run> is a run folder,
t2r-runs/<module folder>/run (run_paths.py):
  <run>/merges.log, last-apply, gate-passes.log, applies/, reads/, producers/, security-*, returns/, final-audit.json   hook- and tool-written run files
  <run>/ledger.json                                                                    the loop bounds' history: only `t2r_tools ledger --append` and
                                                                                       `add-key` write it (append-only, one entry per merge)
  <run>/module.json, .module.json.tmp                                                  the run's module and whether it is active (reset-run,
                                                                                       end-run, and run_scope.py when it claims the run)
  <run>/t2r-credentials.json                                                           never written: the test account lives in the environment
  <run>/next-session.md                                                                the handoff note end-run / reset-run generate from the run state
  <run>/migration/, <run>/runtime/, <run>/milestones.jsonl                                 the run's documents (run_docs.py, written by write-docs,
                                                                                       render-report, reset-run and end-run), the checked
                                                                                       runtime passes (check-runtime) and the metrics
                                                                                       milestones (decision_log.py)
  <run>/runtime-target.json, <run>/transcripts.jsonl, .claude/projects/                the app URL the user gave in the request, as
                                                                                       verified by `t2r_tools app-url --url`, and the
                                                                                       transcripts it is verified against (and the
                                                                                       subagent transcripts capture_return.sweep reads)
  t2r-runs/<module folder>/state/, archive/ and anything else in a module folder       the merge counter kept outside the run folder,
                                                                                       and the module's earlier runs
  t2r-runs/ itself, a module folder and a run folder as a whole                        created, switched or archived only by reset-run
  t2r-runs/current.json, session-token, failed-login.json                             the current run, the MCP session token, the tester's failed sign-ins
  t2r-runs/project.json                                                                the project's domain (`t2r_tools app-url --domain`),
                                                                                       which every module's runtime-target.json derives from
  the skill's scripts/ (anything under trad-to-reactive-agentic-loop/scripts/, or a file called hook.sh, merge_gate.py,
    run_log.py, capture_return.py, file_guard.py, apply_guard.py, t2r_tools.py or drive.js in a folder called scripts)
  .claude/settings.json, .claude/settings.local.json, .claude/agents/t2r-*, and the installed skill's SKILL.md
  .copilot/session-state/, .copilot/hooks/, .copilot/agents/t2r-*, .copilot/t2r-models.json, .copilot/mcp-config.json  Copilot CLI
  ~/.t2r/ (runtime.json) and .claude/t2r-runtime.json                                 the hosts the runtime tester may drive (the user's)

Read (the manager's, not a subagent's): a whole read of a <run>/reads/ file over 4 000 characters is blocked. That file is a
saved bulk result for split-bulk / enum-to-units; read part of it (offset / limit) or grep it, never all of it into the context.

Outside an active run (run_scope.py: no current run, after `run_control end-run`, another session's run) nothing is protected.

Write, Edit, MultiEdit, NotebookEdit: blocked when file_path / notebook_path is one of the above.
Bash: blocked when a command WRITES to a protected path. A relative path is read from the folder the command is in (the
session's cwd, then each cd / pushd before it), so `cd t2r-runs && rm current.json` is a write of t2r-runs/current.json; a cd
the guard cannot follow (`cd "$D"`) still leaves the run's own names (run, state, current.json ...) protected once the command
mentions t2r-runs. An interpreter run from inside t2r-runs/ is blocked like one that names a protected path. A command writes when
  - a redirect (>, >>) targets it;
  - mkdir, tee, rm, rmdir, mv, truncate, dd, chmod, chown, shred, unlink, touch, del, erase, move, ren, Set-Content, Out-File and
    similar name it as any argument; `find` names it with -delete or -exec; sed/perl/ruby -i names it;
  - cp, install, ln, rsync, copy end in it (the LAST argument is the destination; copying FROM a protected path is allowed);
  - an interpreter (python, python3, py, node, perl, ruby, powershell, pwsh) runs in a command that also names a protected run,
    state or config path. "Runs" means the interpreter is in a command position (the first word of a command, after env
    assignments and wrappers such as env, sudo, xargs or `bash -c`, or after find -exec), so the word "node" in an argument or a
    note is not an interpreter (the scripts folder is excluded here so that running the skill's own scripts is allowed; `python3
    <skill>/scripts/t2r_tools.py ...` is read as `bash <skill>/scripts/hook.sh t2r_tools ...`, OWN_TOOL).
Reading is allowed: cat, grep, ls, wc, `cp <protected> /tmp/x`, `git rm --cached`.
Exempt: the whole command is exactly `bash <path ending in /trad-to-reactive-agentic-loop/scripts/hook.sh> selftest` or
`... t2r_tools <ident|style|icon|cluster|slice|fastpath|cache-bust|check-runtime|check-analyst|final-audit|render-report|compare> ...` or
`... run_control reset-run --resume --follow-up ...` (it refuses without a prompt the user typed after the run stopped)
with none of ; & | < > backtick, $( or a newline (any other `reset-run`, and `end-run`, are deliberately not on the list: they need
the user's approval).

What this does NOT stop: it stops the obvious routes. A deliberate write that does not name the path literally (a path built
in a variable or by string concatenation inside python -c / node -e, a glob expanded by the shell, a script written first and
run later, `eval`, $(...) substitution, a hook-owned file deleted by the user) still gets through. The gate therefore also
refuses a Security return that lacks the capture hook's stamp, but a determined write of that stamp is not stopped by this file.
"""
import posixpath, re, sys
from pathlib import Path

OWNED_FILES = ("merges.log", "publishes.log", "last-apply", "gate-passes.log", "decision-log.jsonl", "module.json", ".module.json.tmp", "final-audit.json", "ledger.json",
               "runtime-target.json", "transcripts.jsonl", "next-session.md", "audited-surface.json", "runtime-check.json", "runtime-scope.json", "leak-check.json", "hardening.json", "tester-data.json",
               "milestones.jsonl", "edit-sessions.json", "static-checks.json", "startup-question.json")  # the app URL the user gave (t2r_tools app-url) and the transcripts it is checked against
OWNED_DIRS = ("applies", "returns", "reads", "producers", "checkpoint", "migration", "runtime")
SCRIPT_NAMES = {"hook.sh", "hook.py", "merge_gate.py", "run_log.py", "capture_return.py", "decision_log.py", "decision_report.py", "file_guard.py", "t2r_tools.py", "run_scope.py", "run_paths.py", "run_docs.py", "drive.js", "apply_guard.py", "session_token.py", "token_fill.py", "keep_going.py"}
SKILL = "trad-to-reactive-agentic-loop"
SAFE = r"ident|style|icon|cluster|slice|fastpath|cache-bust|check-runtime|check-analyst|final-audit|render-report|compare"
HOOK_PATH = r"""(?:"[^"`$]*/""" + SKILL + r"""/scripts/hook\.sh"|'[^']*/""" + SKILL + r"""/scripts/hook\.sh'|[^\s"'`$()]*/""" + SKILL + r"""/scripts/hook\.sh|"?\$\{CLAUDE_SKILL_DIR\}/scripts/hook\.sh"?)"""
HELPER = re.compile(r"^bash\s+" + HOOK_PATH + r"\s+(?:selftest|t2r_tools\s+(?:" + SAFE + r")(?:\s.*)?|run_control\s+reset-run\s+--resume\s+--follow-up(?:\s.*)?)\s*$", re.I | re.S)
HELPER_FORBIDDEN = re.compile(r"[;&|<>`\n\r]|\$\(")

DESTRUCTIVE = {"mkdir", "md", "rm", "rmdir", "mv", "truncate", "dd", "chmod", "chown", "shred", "unlink", "touch", "del", "erase", "move", "ren",
               "rename", "set-content", "add-content", "out-file", "new-item", "remove-item", "move-item", "clear-content"}
COPYLIKE = {"cp", "install", "ln", "rsync", "copy", "copy-item"}
INTERPRETERS = re.compile(r"^(?:python[\d.]*|py|node|nodejs|perl|ruby|powershell|pwsh)(?:\.exe)?$")
WRAPPERS = {"env", "sudo", "nohup", "exec", "command", "time", "nice", "xargs", "builtin", "start"}
SHELLS = {"bash", "sh", "zsh", "dash", "cmd", "cmd.exe"}
SED_I = re.compile(r"^(?:-[a-z]*i[a-z]*|--in-place(?:=.*)?)$")
# protected names written without their folder, only meaningful when the command also mentions t2r-runs. `cd t2r-runs/M_1 && rm -rf state`
# is caught by following the cd (bash_reason); these also catch a `cd` the guard cannot follow (`cd "$D" && rm -rf ../state`).
# Leading ./ and ../ are dropped first.
BARE = re.compile(r"^(?:merges\.log|publishes\.log|last-apply|gate-passes\.log|decision-log\.jsonl|ledger\.json|\.?module\.json(?:\.tmp)?|security-[^/]*|"
                  r"(?:applies|returns|reads|producers|checkpoint|migration|runtime|state|archive)(?:/.*)?|run|"
                  r"runtime-target\.json|transcripts\.jsonl|audited-surface\.json|runtime-check\.json|runtime-scope\.json|leak-check\.json|hardening\.json|"
                  r"tester-data\.json|milestones\.jsonl|next-session\.md|current\.json|project\.json|session-token|failed-login\.json|\.gitignore)$")
# these four names are specific enough to protect even with no folder in the command (a bare `echo x > security-final.json`)
BARE_ALWAYS = re.compile(r"^(?:merges\.log|last-apply|gate-passes\.log|decision-log\.jsonl|security-(?:\d+|final)\.json)$")
GLOB_IN_RUN = re.compile(r"t2r-runs/+[^\s]*[*?\[]")
ABSOLUTE = re.compile(r"^(?:/|~|[a-z]:/|\$)")
_MOD = r"t2r-runs/+[^/\s]+"
SUBPROT = re.compile(_MOD + r"/+run/+(?:merges\.log|last-apply|gate-passes\.log|decision-log\.jsonl|ledger\.json|\.?module\.json|security-|applies|returns|"
                     r"checkpoint|runtime-target|transcripts\.jsonl|audited-surface|runtime-check|leak-check|hardening|tester-data|reads|migration|runtime(?![\w.-])|milestones\.jsonl)|"
                     + _MOD + r"/+(?!run(?![\w.-]))|" + _MOD + r"/+run(?![/\w.-])|t2r-runs(?:/+[^/\s]+)?(?![/\w.-])|"
                     r"\.claude/settings|\.claude/agents/t2r-|\.claude/t2r-runtime|\.claude/projects|\.t2r(?:/|$|(?=[\s'\"]))|"
                     r"\.copilot/(?:session-state|hooks|agents/t2r-|t2r-models|mcp-config)")


def block(msg):
    print(f"file guard blocked: {msg}", file=sys.stderr)
    sys.exit(2)


def norm_path(p):
    p = p.replace("\\", "/").lower()
    parts = [c if c in (".", "..") else c.rstrip(". ") for c in p.split("/")]  # NTFS ignores trailing dots and spaces
    return posixpath.normpath("/".join(parts))


def protected_path(p):
    """The category of a protected path ('run', 'state', 'rundir', 'scripts', 'config'), or None."""
    parts = [c for c in norm_path(p).split("/") if c]
    if "t2r-runs" in parts:
        rest = parts[parts.index("t2r-runs") + 1:]
        if not rest:
            return "rundir"
        first = rest[0].split(":")[0]  # name::$DATA and friends
        if len(rest) == 1:
            if first == "project.json":
                return "project"
            if first.startswith(("current.json", "session-token", "failed-login.json")):
                return "state"
            return "rundir"   # a module folder as a whole
        if rest[1].split(":")[0] != "run":
            return "archive" if rest[1].startswith("archive") else "state"
        if len(rest) == 2:
            return "rundir"
        first = rest[2].split(":")[0]
        if first.startswith("t2r-credentials"):
            return "secret"
        if first in OWNED_DIRS or first.startswith(OWNED_FILES) or first.startswith("security-"):
            return "run"
        return None
    if SKILL in parts:
        i = parts.index(SKILL)
        if i + 1 < len(parts) and parts[i + 1] == "scripts":
            return "scripts"
        if parts[-1].split(":")[0] == "skill.md" and parts[-2:-1] == [SKILL]:
            return "config"
    if len(parts) >= 2 and parts[-2] == "scripts" and parts[-1].split(":")[0] in SCRIPT_NAMES:
        return "scripts"
    if len(parts) >= 2 and parts[-2] == ".claude" and parts[-1].split(":")[0] in ("settings.json", "settings.local.json", "t2r-runtime.json"):
        return "config"
    if ".t2r" in parts[:-1] or (parts and parts[-1].split(":")[0] == ".t2r"):
        return "config"   # the user's settings file, ~/.t2r/runtime.json (run_paths.runtime_config), and its folder
    if len(parts) >= 3 and parts[-3] == ".claude" and parts[-2] == "agents" and parts[-1].startswith("t2r-"):
        return "config"
    if any(parts[i] == ".claude" and parts[i + 1] == "projects" for i in range(len(parts) - 1)):
        return "config"  # session transcripts: `app-url --url` trusts only prompts the user typed there
    # GitHub Copilot CLI: its session logs (the transcripts app-url reads), the hooks and agents install.py writes, the model tiers
    if any(parts[i] == ".copilot" and parts[i + 1] in ("session-state", "hooks") for i in range(len(parts) - 1)):
        return "config"
    if len(parts) >= 3 and parts[-3] == ".copilot" and parts[-2] == "agents" and parts[-1].startswith("t2r-"):
        return "config"
    if len(parts) >= 2 and parts[-2] == ".copilot" and parts[-1].split(":")[0] in ("t2r-models.json", "mcp-config.json"):
        return "config"
    return None


WHY = {
    "run": "merges.log, last-apply, gate-passes.log, decision-log.jsonl, transcripts.jsonl, milestones.jsonl, applies/, producers/, security-* and returns/ are written by hooks, migration/ by `t2r_tools write-docs` (and render-report, reset-run, end-run), runtime/ by check-runtime, runtime-target.json by `t2r_tools app-url --url`, next-session.md by end-run / reset-run, ledger.json by `t2r_tools ledger --append` (after each merge) and `t2r_tools add-key` (a defect the user reported)",
    "secret": "the test account is never written to a file: drive.js reads T2R_TEST_USER / T2R_TEST_PASSWORD from the environment "
              "(SKILL.md section 0); credentials given in chat go only into the environment of the one drive.js command",
    "project": "t2r-runs/project.json holds the project's domain the user typed, written by `t2r_tools app-url --domain` (or --url)",
    "archive": "t2r-runs/<module>/archive/ holds a module's earlier runs ; reset-run reads them back (the module's key, its app URL), so only reset-run writes them",
    "rundir": "t2r-runs/ and its module and run folders hold the gate's counters; only `run_control reset-run` (with the user's approval) creates, switches or archives them",
    "state": "t2r-runs/<module>/state/ holds the merge counter, written by the merge gate; t2r-runs/current.json, session-token and failed-login.json are written by reset-run and the hooks",
    "scripts": "the skill's scripts are not writable from this session",
    "config": "hook settings, the t2r agent files, the user's settings file (~/.t2r/runtime.json), session transcripts (~/.claude/projects, ~/.copilot/session-state), the Copilot hooks, agents, model tiers and MCP config, and the installed SKILL.md are not writable from this session",
}


def last_token_arg(toks):
    args = [t for t in toks[1:] if not t.startswith("-")]
    return args[-1] if args else None


def command_words(c):
    """The words in a command position: the first word of each command (after VAR=value, wrappers and `bash -c`), and the word
    after find -exec / -execdir / -ok."""
    out = []
    for seg in re.split(r"\|\||&&|[;|&\n]", c):
        toks = seg.split()
        i = 0
        while i < len(toks):
            t = posixpath.basename(toks[i])
            if re.match(r"^[a-z_][a-z0-9_]*=", toks[i]) or t in WRAPPERS or (t == "timeout" and i + 1 < len(toks)):
                i += 2 if t == "timeout" and i + 1 < len(toks) and toks[i + 1][:1].isdigit() else 1
                continue
            if t in SHELLS and i + 1 < len(toks) and toks[i + 1] in ("-c", "/c", "-lc", "/k"):
                i += 2
                continue
            out.append(t)
            break
        out += [posixpath.basename(toks[j + 1]) for j, t in enumerate(toks[:-1]) if t in ("-exec", "-execdir", "-ok")]
    return out


def runs_interpreter(c):
    return any(INTERPRETERS.match(w) for w in command_words(c))


# The skill's own command-line tool run by its interpreter (`python3 <skill>/scripts/t2r_tools.py dump-refresh --run-dir <run>`)
# is the same program hook.sh runs: it is read as `bash <skill>/scripts/hook.sh t2r_tools ...`, so the interpreter rule does not block
# it while every other rule still applies. A fake t2r_tools.py cannot be planted there: writes to it are blocked (SCRIPT_NAMES).
OWN_TOOL = re.compile(r"""(?<![\w./-])(?:python[\d.]*|py)(?:\.exe)?\s+(?:-[IBEsu]+\s+)*("|'|)([^\s"']*/""" + SKILL +
                      r"""/scripts/)t2r_tools\.py\1(?=\s|$)""", re.I)


def as_hook_form(cmd):
    return OWN_TOOL.sub(lambda m: f"bash {m.group(1)}{m.group(2)}hook.sh{m.group(1)} t2r_tools", cmd.replace("\\", "/"))


def bash_reason(cmd, cwd=None):
    cmd = as_hook_form(cmd)
    if not HELPER_FORBIDDEN.search(cmd) and HELPER.match(cmd):
        return None
    c = cmd.lower().replace("\\", "/").replace("'", "").replace('"', "")
    in_ctx = "t2r-runs" in c
    c = re.sub(r"\d*>&\d+|\d*>>?\s*/dev/null|&>>?\s*/dev/null", " ", c)
    c = c.replace("&>", ">")
    whole = c  # the interpreter rule looks at the whole command: `python -c "import os; os.remove(...)"` has a ; inside
    c = re.sub(r"`|\$\(|\)", ";", c)  # a command inside backticks or $( ) is a command of its own

    here = [norm_path(cwd) if cwd else None]  # the folder the command is in: the session's, then each cd / pushd

    def prot(tok):
        for t in {tok, tok.split("=", 1)[-1]}:
            t = t.strip("(){},;")
            if not t:
                continue
            for p in [t] + ([posixpath.join(here[0], t)] if here[0] and not ABSOLUTE.match(t) else []):
                cat = protected_path(p)
                if cat:
                    return cat
                if GLOB_IN_RUN.search(p):
                    return "run"
            if (in_ctx and BARE.match(re.sub(r"^(?:\.\.?/+)+", "", t).rstrip("/"))) or BARE_ALWAYS.match(t):
                return "run"
        return None

    for seg in re.split(r"\|\||&&|[;|&\n]", c):
        toks = seg.split()
        if not toks:
            continue
        if toks[0].lstrip("({") in ("cd", "pushd", "set-location", "sl", "chdir"):
            dest = next((t for t in toks[1:] if not t.startswith("-")), None)
            if dest is None or dest.startswith("$"):
                here[0] = None  # home, or a folder the guard cannot know (BARE still catches the run's names)
            else:
                here[0] = norm_path(dest if ABSOLUTE.match(dest) or not here[0] else posixpath.join(here[0], dest))
            continue
        for m in re.finditer(r"(?:\d*|&)>>?\s*([^\s<>|&;]+)", seg):
            cat = prot(m.group(1))
            if cat:
                return f"a redirect writes a protected path: {WHY[cat]}"
        verbs = {posixpath.basename(t) for t in toks}
        hits = [(t, prot(t)) for t in toks]
        hits = [(t, cat) for t, cat in hits if cat]
        if hits and "--cached" in toks:
            continue  # git rm --cached only touches the index
        if hits:
            names = verbs & (DESTRUCTIVE | {"tee"})
            if names:
                return f"`{sorted(names)[0]}` names a protected path: {WHY[hits[0][1]]}"
            if any(SED_I.match(t) for t in toks) and verbs & {"sed", "perl", "ruby"}:
                return f"in-place edit of a protected path: {WHY[hits[0][1]]}"
            if "find" in verbs and any(t in ("-delete", "-exec", "-execdir", "-ok") for t in toks):
                return f"find with -delete or -exec on a protected path: {WHY[hits[0][1]]}"
            if verbs & COPYLIKE:
                k = [i for i, t in enumerate(toks) if posixpath.basename(t) in COPYLIKE][0]
                dest = last_token_arg(toks[k:])
                cat = prot(dest) if dest else None
                if cat == "rundir":
                    # into the run folder itself: fine unless one of the copied names is a hook-owned file there
                    srcs = [t for t in toks[k + 1:] if not t.startswith("-") and t != dest]
                    owned = [s for s in srcs if protected_path(dest.rstrip("/") + "/" + posixpath.basename(s.rstrip("/")))]
                    if owned:
                        return f"copy onto a protected path: {WHY['run']}"
                elif cat:
                    return f"copy or link onto a protected path: {WHY[cat]}"
    if runs_interpreter(c):
        m = SUBPROT.search(whole) or (cwd and re.search(r"(?:^|/)t2r-runs(?:/|$)", norm_path(cwd)))
        if m:
            return (f"an interpreter runs in a command that names a protected path ({m.group(0)}), or from inside t2r-runs/. To run one of the skill's tools, "
                    "use `bash <skill dir>/scripts/hook.sh t2r_tools <command> ...` (or `python3 <skill dir>/scripts/t2r_tools.py ...`); "
                    "never ask the user to run it")
    return None


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import runtime
    try:
        evt = runtime.read_event(sys.stdin.read())
    except runtime.Unclassified as e:
        block(f"hook input could not be read as a known runtime's payload ({e})")
    except ValueError as e:
        block(f"hook input is not JSON ({e})")
    if not isinstance(evt, dict):
        block("hook input is not a JSON object")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from run_scope import run_scope  # inside the try of __main__, so a missing run_scope.py blocks
    scope = run_scope(evt)
    if scope is None:
        return  # outside an active run nothing is protected
    try:  # a background subagent's return the SubagentStop hook did not save (capture_return.sweep)
        import capture_return
        capture_return.sweep(scope[0], evt)
    except Exception:
        pass
    tool = str(evt.get("tool_name", ""))
    ti = evt.get("tool_input")
    if not isinstance(ti, dict):
        block("hook input has no tool_input object")
    if tool == "Read" and not (evt.get("agent_id") or evt.get("agent_type")) and not ti.get("limit"):
        p = Path(str(ti.get("file_path", "")))
        try:
            whole = p.resolve().parent == (scope[0] / "reads").resolve() and p.stat().st_size > 4000
        except OSError:
            whole = False
        if whole:
            block(f"{p} is a saved bulk result ({p.stat().st_size} bytes): pass it to split-bulk / enum-to-units, grep it, or Read part "
                  "of it with offset and limit; never read all of it into your context (SKILL.md § 5.9)")
    if tool in ("Read", "Grep", "Glob", "LS", "WebFetch", "WebSearch"):
        return  # read-only tools; the SKILL.md matcher never sends them
    # Decide by what the input holds, not only by tool_name, so a renamed or missing tool_name cannot skip the check.
    if tool == "Bash" or "command" in ti:
        cmd = ti.get("command")
        if not isinstance(cmd, str):
            block("Bash tool_input.command is not a string")
        why = bash_reason(cmd, evt.get("cwd") if isinstance(evt.get("cwd"), str) else None)
        if why:
            block(why)
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit") or any(k in ti for k in ("file_path", "notebook_path")):
        paths = [ti.get(k) for k in ("file_path", "notebook_path", "path") if k in ti]
        if not any(k in ti for k in ("file_path", "notebook_path")) or not all(isinstance(p, str) for p in paths):
            block(f"{tool or 'tool'} has no readable file_path")
        for p in paths:
            cat = protected_path(p)
            if cat:
                block(f"{p}: {WHY[cat]}")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        block(f"guard error, failing closed: {e!r}")
    sys.exit(0)
