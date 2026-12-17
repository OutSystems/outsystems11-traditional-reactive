#!/usr/bin/env bash
# Launcher for the SKILL.md hooks and for the helper scripts.
# Usage: hook.sh <merge_gate|apply_guard|tester_guard|after_compact|run_log|capture_return|decision_log|decision_report|run_metrics|file_guard|deny_tool|token_fill|keep_going|selftest|t2r_tools|run_control|rules_provenance> [--only <a|b>] [args]
# Under GitHub Copilot CLI the hooks come from ~/.copilot/hooks/t2r.json (written by install.py --runtime copilot), which has no
# matchers: each entry passes --only <tool names> and the call is skipped unless its payload names one of them. The scripts read
# the payload through runtime.py, which turns Copilot's shape into Claude Code's.
# capture_return serves PostToolUse on Agent and a subagent's stop event (SubagentStop from ~/.claude/settings.json, or the Stop
# hook in a t2r-* agent file, which passes --agent-type <name>; see install_capture_hooks.py). The hook JSON arrives on stdin. It finds a Python 3.9+ that actually runs (on Windows `python3` is often a Microsoft
# Store stub that exits with an error, so `python` or `py` is tried next) and never needs jq.
#
# Exit policy: every hook function exits 2 on every failure path, with one exception. For merge_gate, apply_guard and file_guard
# (PreToolUse) exit 2 blocks the call. For run_log and capture_return on PostToolUse it cannot undo the call but shows the
# message to the model, so a broken logger is seen instead of silent. capture_return on SubagentStop exits 0 on failure
# (message on stderr): there exit 2 would keep the subagent from stopping. No Python means merge_gate and file_guard block.
here=$(cd "$(dirname "$0")" && pwd)
what=${1:-}
[ $# -gt 0 ] && shift
if [ "${1:-}" = "--only" ]; then
  # run this hook only for the tool names listed (a quoted name, or an MCP tool <server>-<name>); any other call passes untouched
  only=${2:-}; shift; [ $# -gt 0 ] && shift
  IFS= read -r -d '' payload || true
  hit=1
  IFS='|' read -ra pats <<< "$only"
  for p in "${pats[@]}"; do
    [ -n "$p" ] || continue
    case "$payload" in *"\"$p\""*|*"-$p\""*|*"__$p\""*) hit=0;; esac
  done
  [ "$hit" -eq 0 ] || exit 0
  exec 0<<<"$payload"  # a here-string: no /dev/fd, which a bash started from Python on Windows may lack
fi

# Every script reads and writes UTF-8 (hook payloads, dumps, JSON output); the Windows default is cp1252, which fails on the first
# character outside it
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8
py=""
# On Windows (Git Bash) `python3` is usually the Microsoft Store stub: trying it first costs about 200 ms on every hook call
case "$(uname -s 2>/dev/null)" in MINGW*|MSYS*|CYGWIN*) cands="python py python3";; *) cands="python3 python py";; esac
for c in $cands; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
    py=$c
    break
  fi
done

need_py() { # need_py <what it would have done>
  [ -n "$py" ] || { echo "$1: no working Python 3.9+ on PATH (tried python3, python, py); install one and re-run the selftest (SKILL.md)" >&2; exit 2; }
}

case "$what" in
  merge_gate)
    need_py "omlMerge or omlPublish blocked"
    "$py" "$here/merge_gate.py" || exit 2
    ;;
  run_log)
    need_py "run_log: merges and applies are not being logged"
    "$py" "$here/run_log.py" || exit 2
    ;;
  capture_return)
    # On SubagentStop an exit 2 would keep the subagent running (hooks documentation), so there every failure, including a
    # missing Python, prints its message and exits 0. On PostToolUse exit 2 only shows the message to the model.
    # `capture_return --agent-type <name>` comes only from the Stop hook in a t2r-* agent file (a subagent's own stop event):
    # it never exits 2 either.
    IFS= read -r -d '' in || true  # builtin, so it still works when PATH is empty
    stop=2
    case "$in" in *SubagentStop*|*'"Stop"'*) stop=0;; esac
    case " $* " in *" --agent-type "*|*" --agent-type="*) stop=0;; esac
    [ -n "$py" ] || { echo "capture_return: no working Python 3.9+ on PATH; the analyst return was not saved, so the merge gate will block" >&2; exit "$stop"; }
    printf '%s' "$in" | "$py" "$here/capture_return.py" "$@" || exit "$stop"
    ;;
  decision_log)
    # Never blocks and never fails the run: a missing Python or an error only means this call is not logged.
    [ -n "$py" ] || exit 0
    "$py" "$here/decision_log.py" || exit 0
    ;;
  decision_report)
    [ -n "$py" ] || { echo 'no working Python 3.9+ on PATH (tried python3, python, py)' >&2; exit 2; }
    "$py" "$here/decision_report.py" "$@"
    ;;
  run_metrics)
    [ -n "$py" ] || { echo 'no working Python 3.9+ on PATH (tried python3, python, py)' >&2; exit 2; }
    "$py" "$here/run_metrics.py" "$@"
    ;;
  file_guard)
    need_py "file guard blocked the call"
    "$py" "$here/file_guard.py" || exit 2
    ;;
  apply_guard)
    need_py "apply guard blocked the call"
    "$py" "$here/apply_guard.py" || exit 2
    ;;
  keep_going)
    # Stop hook of the main agent (keep_going.py): blocks the end of a turn while the run can still fix something. Never blocks on
    # its own failure: a missing Python or an error lets the turn end.
    [ -n "$py" ] || exit 0
    "$py" "$here/keep_going.py" || exit 0
    ;;
  after_compact)
    # SessionStart(compact) hook from the user's settings (after_compact.py): puts resume-brief into the context of the session that
    # owns the active run. Never blocks: a missing Python or an error adds nothing.
    [ -n "$py" ] || exit 0
    "$py" "$here/after_compact.py" || exit 0
    ;;
  tester_guard)
    # the t2r-runtime-tester's own Bash calls (the hook in its agent file): bounds one pass (tester_guard.py). It limits effort and
    # protects nothing, so a missing Python or any error lets the call through
    [ -n "$py" ] || exit 0
    "$py" "$here/tester_guard.py" || exit 2
    ;;
  token_fill)
    # puts the run's session token on a Service Studio call that has none (session_token.py); never blocks
    need_py "token fill skipped"
    "$py" "$here/token_fill.py" || exit 0
    ;;
  deny_tool)
    # Blocks the call it is given. Copilot CLI has no disallowed-tools: a hooks entry with --only <tool names> sends the tools that
    # SKILL.md's frontmatter disallows here. The frontmatter disallows none today, so install.py writes no such entry.
    echo "blocked: the trad-to-reactive-agentic-loop skill does not allow this tool (see disallowed-tools in SKILL.md)" >&2
    exit 2
    ;;
  selftest)
    # Proves, in a throw-away project folder, that this install blocks a merge that has no Security return, that the file
    # guard blocks a write to the gate's counter, and that capture_return saves a return the gate can read. It runs the scripts
    # on synthetic JSON; it does NOT call omlMerge and does not prove the frontmatter matchers are wired, so it prints the
    # matcher strings it reads from SKILL.md for the user to compare with /hooks. Prints the scripts folder that ran, and
    # warns when another install of the skill differs from it.
    need_py "selftest failed"
    echo "scripts folder: $here (python: $py)"
    sk=trad-to-reactive-agentic-loop
    for d in "${CLAUDE_PROJECT_DIR:-}/.claude/skills" "$HOME/.claude/skills" "${CLAUDE_PLUGIN_ROOT:-/nonexistent}/skills"; do
      o="$d/$sk/scripts"
      if [ -f "$o/merge_gate.py" ] && [ "$(cd "$o" && pwd)" != "$here" ]; then
        if cmp -s "$o/merge_gate.py" "$here/merge_gate.py" && cmp -s "$o/hook.sh" "$here/hook.sh"; then
          echo "also installed (identical): $o"
        else
          echo "WARNING: another install differs from the one running: $o (the hooks use the first copy they find; remove or update the stale one)" >&2
        fi
      fi
    done
    sm="$here/../SKILL.md"
    if [ -f "$sm" ]; then
      echo "hook matchers in the SKILL.md frontmatter (confirm once with /hooks that the omlMerge, guard and capture entries are listed):"
      tr -d '\r' < "$sm" | awk 'NR==1 && /^---/ {f=1; next} f && /^---/ {exit} f && /^  (PreToolUse|PostToolUse|PostToolUseFailure|SubagentStop):/ {ev=$1} f && /matcher:/ {sub(/^ *- /, ""); print "  " ev " " $0}'
    else
      echo "SKILL.md not found next to scripts/: the matchers are not shown"
    fi
    tmp=$(mktemp -d 2>/dev/null) || { echo "selftest failed: cannot create a temp folder" >&2; exit 2; }
    proj=$(cygpath -m "$tmp" 2>/dev/null || printf '%s' "$tmp")
    trap 'rm -rf "$tmp"' EXIT
    # a run in the layout run_paths.py describes: t2r-runs/<module folder>/run, named by t2r-runs/current.json
    run="$tmp/t2r-runs/SelfTest_00000000/run"
    mkdir -p "$run"
    printf '%s' '{"folder":"SelfTest_00000000"}' > "$tmp/t2r-runs/current.json"
    printf '%s' '{"fastPathed":[],"history":[]}' > "$run/ledger.json"
    printf '%s' '{"units":["SelfTest"]}' > "$run/units.json"
    # an apply that changed a unit the audit reads (a merge with nothing to audit needs no Security return)
    mkdir -p "$run/applies"
    printf '%s' '{"tool_input":{"code":"eSpace => { eSpace.ServerActions.Named(\"SelfTest\").Public = false; }"}}' > "$run/applies/1.json"
    : > "$run/last-apply"
    err=$(printf '%s' '{"tool_name":"mcp__selftest__omlMerge","tool_input":{}}' | CLAUDE_PROJECT_DIR="$proj" "$py" "$here/merge_gate.py" 2>&1 >/dev/null); rc=$?
    case "$err" in *"Security return"*) ;; *) rc=0;; esac
    [ "$rc" -eq 2 ] || { echo "selftest FAILED: a merge with no Security return was not blocked by the gate (exit $rc: $err)" >&2; exit 2; }
    printf '%s' '{"tool_name":"Write","tool_input":{"file_path":"'"$proj"'/t2r-runs/SelfTest_00000000/run/merges.log"}}' | CLAUDE_PROJECT_DIR="$proj" "$py" "$here/file_guard.py" >/dev/null 2>&1; rc=$?
    [ "$rc" -eq 2 ] || { echo "selftest FAILED: the file guard did not block a Write to merges.log (exit $rc)" >&2; exit 2; }
    printf '%s' '{"tool_name":"Agent","tool_use_id":"toolu_selftest","tool_input":{"subagent_type":"t2r-security-analyst","prompt":"x"},"tool_response":{"status":"completed","content":[{"type":"text","text":"{\"role\":\"security\",\"auditedUnits\":[\"SelfTest\"],\"findings\":[]}"}]}}' | CLAUDE_PROJECT_DIR="$proj" "$py" "$here/capture_return.py" >/dev/null 2>&1; rc=$?
    { [ "$rc" -eq 0 ] && [ -f "$run/security-1.json" ]; } || { echo "selftest FAILED: capture_return did not save security-1.json (exit $rc)" >&2; exit 2; }
    printf '%s' '{"tool_name":"mcp__selftest__omlMerge","tool_input":{}}' | CLAUDE_PROJECT_DIR="$proj" "$py" "$here/merge_gate.py" >/dev/null 2>&1; rc=$?
    [ "$rc" -eq 0 ] || { echo "selftest FAILED: a hook-captured clean Security return did not pass the gate (exit $rc)" >&2; exit 2; }
    # The route background analysts actually use: an agent file's own Stop hook. Its payload may say "Stop", carry no agent_type
    # or agent_id, and point transcript_path at the subagent's agent-<id>.jsonl, whose SubagentHandback holds the report.
    tx="$tmp/tx/selftest-session/subagents"; mkdir -p "$tx"
    printf '%s\n' '{"message":{"role":"user","content":"T2R-PHASE: merge"}}' \
      '{"message":{"role":"assistant","content":[{"type":"tool_use","name":"SubagentHandback","input":{"message":"{\"role\":\"security\",\"auditedUnits\":[\"SelfTest\"],\"findings\":[]}"}}]}}' > "$tx/agent-selftest01.jsonl"
    txp=$(cygpath -m "$tx/agent-selftest01.jsonl" 2>/dev/null || printf '%s' "$tx/agent-selftest01.jsonl")
    printf '%s' '{"hook_event_name":"Stop","transcript_path":"'"$txp"'"}' | CLAUDE_PROJECT_DIR="$proj" "$py" "$here/capture_return.py" --agent-type t2r-security-analyst >/dev/null 2>&1; rc=$?
    { [ "$rc" -eq 0 ] && [ -f "$run/returns/t2r-security-analyst-selftest01.json" ]; } || { echo "selftest FAILED: capture_return did not save an agent-scoped Stop return (exit $rc)" >&2; exit 2; }
    # The routes must be installed: without them a background analyst's return is never captured (capture_return.py docstring).
    if [ -n "${COPILOT_HOOK_DIR:-}${COPILOT_CLI:-}${COPILOT_PROJECT_DIR:-}" ]; then
      "$py" "$here/install.py" --runtime copilot --check || { echo "selftest FAILED: the Copilot CLI hooks, agents or models are not installed. From a terminal run: python3 \"$here/install.py\" --runtime copilot, then start a NEW Copilot CLI session" >&2; exit 2; }
    else
      "$py" "$here/install_capture_hooks.py" --check || { echo "selftest FAILED: the analyst capture hooks are not installed. From a terminal run: python3 \"$here/install_capture_hooks.py\", then start a NEW Claude Code session (agent files and settings hooks load at session start)" >&2; exit 2; }
    fi
    echo "selftest ok"
    ;;
  t2r_tools)
    # reset-run and end-run start, switch or end a run: they go through run_control, which no permission rule pre-approves
    # (only `run_control reset-run --resume --follow-up`), so `t2r_tools *` can be pre-approved as a whole. The subcommand is the
    # first argument that is not an option: a leading `--` and options are skipped (`t2r_tools -- end-run` reaches end-run), and a
    # later argument that happens to be the same word (`t2r_tools add-key end-run`) is a value, not the subcommand. T2R_RUN_CONTROL,
    # which t2r_tools.py requires for both, is removed so the caller cannot pass it in.
    for arg in "$@"; do
      case "$arg" in
        -*) continue;;
        reset-run|end-run)
          echo "{\"error\": \"use: bash <skill>/scripts/hook.sh run_control $arg ...: $arg starts, switches or ends a run, so the user approves it\"}" >&2; exit 2;;
        *) break;;
      esac
    done
    [ -n "$py" ] || { echo '{"error": "no working Python 3.9+ on PATH (tried python3, python, py)"}' >&2; exit 2; }
    unset T2R_RUN_CONTROL
    "$py" "$here/t2r_tools.py" "$@"
    ;;
  run_control)
    case "${1:-}" in reset-run|end-run) ;; *)
      echo '{"error": "run_control runs only reset-run and end-run; every other command is: hook.sh t2r_tools <command>"}' >&2; exit 2;;
    esac
    [ -n "$py" ] || { echo '{"error": "no working Python 3.9+ on PATH (tried python3, python, py)"}' >&2; exit 2; }
    T2R_RUN_CONTROL=1 "$py" "$here/t2r_tools.py" "$@"
    ;;
  rules_provenance)
    [ -n "$py" ] || { echo '{"error": "no working Python 3.9+ on PATH (tried python3, python, py)"}' >&2; exit 2; }
    "$py" "$here/rules_provenance.py" "$@"
    ;;
  *)
    echo "usage: hook.sh <merge_gate|apply_guard|run_log|capture_return|decision_log|decision_report|run_metrics|file_guard|keep_going|selftest|t2r_tools|run_control|rules_provenance> [args]" >&2
    exit 2
    ;;
esac
