#!/usr/bin/env bash
# Launcher for the SKILL.md hooks and the helper scripts: finds a working Python 3.9+ and runs hook.py with the same arguments and
# stdin. Every route, its exit policy, the --only filter (GitHub Copilot CLI), the run_control check and the selftest are in hook.py;
# this file only does what Python cannot do for itself: find Python. On Windows `python3` is often a Microsoft Store stub that exits
# with an error, so `python` and `py` are tried first there. It never needs jq.
# Usage: hook.sh <route> [--only <a|b>] [args]   (the routes: hook.py)
#
# With no working Python it applies hook.py's policy itself: the hooks that never block (decision_log, keep_going, after_compact,
# tester_guard) let the call through; capture_return exits 0 on a subagent's stop event (exit 2 there would keep the subagent from
# stopping) and 2 otherwise; everything else exits 2, so the merge gate and the guards fail closed.
here=$(cd "$(dirname "$0")" && pwd)
# Every script reads and writes UTF-8 (hook payloads, dumps, JSON output); the Windows default is cp1252
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8
case "$(uname -s 2>/dev/null)" in MINGW*|MSYS*|CYGWIN*) cands="python py python3";; *) cands="python3 python py";; esac
for c in $cands; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
    exec "$c" "$here/hook.py" "$@"
  fi
done

msg="no working Python 3.9+ on PATH (tried $cands); install one and re-run the selftest (SKILL.md)"
case "${1:-}" in
  decision_log|keep_going|after_compact|tester_guard) exit 0 ;;
  capture_return)
    IFS= read -r -d '' in || true  # builtin, so it still works when PATH is empty
    echo "capture_return: $msg; the analyst return was not saved, so the merge gate will block" >&2
    case "$in $*" in *SubagentStop*|*'"Stop"'*|*--agent-type*) exit 0 ;; esac
    exit 2 ;;
  *) echo "${1:-hook.sh}: $msg" >&2; exit 2 ;;
esac
