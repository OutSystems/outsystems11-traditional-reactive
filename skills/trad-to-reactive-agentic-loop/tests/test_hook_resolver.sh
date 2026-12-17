#!/usr/bin/env bash
# Tests the SKILL.md frontmatter hooks: how each hook finds the skill's scripts (project, then user, then plugin), the
# exit policy, and the hooks end to end through the real scripts. Run: bash tests/test_hook_resolver.sh
# It reads the four hook commands from ../SKILL.md (CRs dropped, so CRLF files read the same), so it tests what is installed.
set -u
here=$(cd "$(dirname "$0")" && pwd)
skill=$(cd "$here/.." && pwd)
md=$(tr -d '\r' < "$skill/SKILL.md")
hook(){ printf '%s\n' "$md" | grep -F 'command:' | grep -m1 -F -- "\"\$s\" $1" | sed "s/^ *command: '//; s/'\$//"; }
MERGE=$(hook merge_gate)
GUARD=$(hook file_guard)
LOG=$(hook run_log)
CAPTURE=$(hook capture_return)
[ -n "$MERGE" ] && [ -n "$GUARD" ] && [ -n "$LOG" ] && [ -n "$CAPTURE" ] || { echo "FAIL: hook commands (merge_gate, file_guard, run_log, capture_return) not found in $skill/SKILL.md"; exit 1; }
cd "$(mktemp -d)"
S=trad-to-reactive-agentic-loop/scripts
mkdir -p h/.claude/skills/$S p/.claude/skills/$S pl/skills/$S
fail=0
ok(){ echo "ok   $1"; }
bad(){ echo "FAIL $1"; fail=1; }

# Frontmatter wiring: each hook is attached to the matcher that feeds it.
fm=$(printf '%s\n' "$md" | awk 'NR==1 && /^---/ {f=1; next} f && /^---/ {exit} f {print}')
wired(){ # wired <label> <matcher regex line> <function> : the matcher line is followed (before the next matcher) by that function
  if printf '%s\n' "$fm" | awk -v m="$2" -v fn="\"\$s\" $3" 'index($0, "matcher: \"" m "\"") {on=1; next} /matcher:/ {on=0} on && index($0, fn) {found=1} END {exit found ? 0 : 1}'; then ok "wired: $1"; else bad "wired: $1"; fi; }
wired "omlMerge -> merge_gate" 'mcp__.*__omlMerge' merge_gate
wired "Write|Edit|MultiEdit|NotebookEdit|Bash -> file_guard" 'Write|Edit|MultiEdit|NotebookEdit|Bash' file_guard
wired "omlMerge|omlPublish|applyModelApiCode|getValidationMessages -> run_log" 'mcp__.*__omlMerge|mcp__.*__omlPublish|mcp__.*__applyModelApiCode|mcp__.*__getValidationMessages' run_log
wired "Agent -> capture_return" 'Agent' capture_return
# The SubagentStop entry (background subagents) is checked when the frontmatter has one: its matcher must name the analysts.
if printf '%s
' "$fm" | grep -q 'SubagentStop:'; then
  sub=$(printf '%s
' "$fm" | awk '/SubagentStop:/ {on=1; next} on && /matcher:/ {print; exit}')
  case "$sub" in *t2r-security-analyst*t2r-logic-analyst*|*t2r-logic-analyst*t2r-security-analyst*) ok "SubagentStop matcher names the analysts";; *) bad "SubagentStop matcher does not name the analysts: $sub";; esac
  wired "SubagentStop -> capture_return" "$(printf '%s' "$sub" | sed 's/^ *- matcher: "//; s/"$//')" capture_return
else
  echo "note SubagentStop entry not in SKILL.md frontmatter yet (background subagents are captured through it)"
fi

# t <label> <command> <want exit> <want install that ran, or none> <env...>
t(){ label=$1; cmd=$2; want=$3; wused=$4; shift 4; rm -f used
     echo '{}' | env "$@" /bin/bash -c "$cmd" >/dev/null 2>&1; got=$?; used=$(cut -d: -f1 used 2>/dev/null || echo none)
     if [ $got -eq $want ] && [ "$used" = "$wused" ]; then ok "$label"; else bad "$label (exit $got want $want; ran $used want $wused)"; fi; }

# The stub reports its first argument too ("<install>:<function>"), so the right function is checked as well.
stubf(){ printf '#!/usr/bin/env bash\ncat >/dev/null; echo "%s:$1" > "%s/used"; exit %s\n' "$1" "$PWD" "$2"; }
stubf h 0 > h/.claude/skills/$S/hook.sh; stubf p 0 > p/.claude/skills/$S/hook.sh; stubf pl 0 > pl/skills/$S/hook.sh
for pair in "merge_gate:$MERGE" "file_guard:$GUARD" "run_log:$LOG" "capture_return:$CAPTURE"; do
  fn=${pair%%:*}; cmd=${pair#*:}
  t "$fn: project install wins over user and plugin" "$cmd" 0 p HOME=$PWD/h CLAUDE_PROJECT_DIR=$PWD/p CLAUDE_PLUGIN_ROOT=$PWD/pl
  t "$fn: then the user install" "$cmd" 0 h HOME=$PWD/h CLAUDE_PROJECT_DIR=$PWD/x CLAUDE_PLUGIN_ROOT=$PWD/pl
  t "$fn: then the plugin install" "$cmd" 0 pl HOME=$PWD/x CLAUDE_PROJECT_DIR=$PWD/x CLAUDE_PLUGIN_ROOT=$PWD/pl
  used_fn=$(cut -d: -f2 used 2>/dev/null)
  if [ "$used_fn" = "$fn" ]; then ok "$fn: the launcher is called with $fn"; else bad "$fn: the launcher was called with '$used_fn'"; fi
done
t "merge: nothing installed blocks" "$MERGE" 2 none HOME=$PWD/x CLAUDE_PROJECT_DIR=$PWD/x
stubf p 2 > p/.claude/skills/$S/hook.sh
t "merge: the gate's own block holds" "$MERGE" 2 p HOME=$PWD/x CLAUDE_PROJECT_DIR=$PWD/p
t "guard: the guard's own block holds" "$GUARD" 2 p HOME=$PWD/x CLAUDE_PROJECT_DIR=$PWD/p
stubf h 1 > h/.claude/skills/$S/hook.sh
t "merge: a launcher crash with exit 1 still blocks" "$MERGE" 2 h HOME=$PWD/h CLAUDE_PROJECT_DIR=$PWD/x
stubf h 127 > h/.claude/skills/$S/hook.sh
t "merge: exit 127 still blocks" "$MERGE" 2 h HOME=$PWD/h CLAUDE_PROJECT_DIR=$PWD/x

# Real scripts from here on: a copy of this skill's scripts under a fake HOME.
rm -rf h; mkdir -p h/.claude/skills/trad-to-reactive-agentic-loop; cp -r "$skill/scripts" h/.claude/skills/trad-to-reactive-agentic-loop/scripts
# a run folder in the layout of run_paths.py: t2r-runs/<module folder>/run, named by t2r-runs/current.json
mkrun(){ mkdir -p "$1/t2r-runs/M_1/run"; printf '%s' '{"folder":"M_1"}' > "$1/t2r-runs/current.json"; }
mkdir -p x; mkrun y
# g <label> <want exit> <command> <hook input JSON> [env...]: one hook command through the resolver, in project $proj (x: no run
# folder; y: a run folder with no module.json, which counts as an active run)
proj=y
g(){ label=$1; want=$2; cmd=$3; json=$4; shift 4
     printf '%s' "$json" | env HOME=$PWD/h USERPROFILE=$PWD/h CLAUDE_PROJECT_DIR=$PWD/$proj "$@" /bin/bash -c "$cmd" >/dev/null 2>&1; got=$?
     if [ $got -eq $want ]; then ok "$label"; else bad "$label (exit $got want $want)"; fi; }
g "guard: merges.log blocked (POSIX path)" 2 "$GUARD" '{"tool_name":"Write","tool_input":{"file_path":"/w/p/t2r-runs/M_1/run/merges.log"}}'
g "guard: last-apply blocked (Windows path)" 2 "$GUARD" '{"tool_name":"Edit","tool_input":{"file_path":"C:\\w\\p\\t2r-runs\\M_1\\run\\last-apply"}}'
g "guard: T2R-RUNS case variant blocked" 2 "$GUARD" '{"tool_name":"Write","tool_input":{"file_path":"C:\\w\\p\\T2R-RUNS\\M_1\\RUN\\Merges.log"}}'
g "guard: relative path blocked" 2 "$GUARD" '{"tool_name":"Write","tool_input":{"file_path":"t2r-runs/M_1/run/applies/3.json"}}'
g "guard: security-1.json blocked" 2 "$GUARD" '{"tool_name":"Write","tool_input":{"file_path":"/w/p/t2r-runs/M_1/run/security-1.json"}}'
g "guard: gate script blocked" 2 "$GUARD" '{"tool_name":"Write","tool_input":{"file_path":"/h/.claude/skills/trad-to-reactive-agentic-loop/scripts/merge_gate.py"}}'
g "guard: Bash redirect into merges.log blocked" 2 "$GUARD" '{"tool_name":"Bash","tool_input":{"command":"echo 1 > t2r-runs/M_1/run/merges.log"}}'
g "guard: ledger.json blocked (t2r_tools ledger / add-key write it)" 2 "$GUARD" '{"tool_name":"Write","tool_input":{"file_path":"/w/p/t2r-runs/M_1/run/ledger.json"}}'
g "guard: an unrelated file is allowed" 0 "$GUARD" '{"tool_name":"Write","tool_input":{"file_path":"/w/p/src/app.cs"}}'
g "guard: the pre-approved helper command is allowed" 0 "$GUARD" '{"tool_name":"Bash","tool_input":{"command":"bash /h/.claude/skills/trad-to-reactive-agentic-loop/scripts/hook.sh t2r_tools check-analyst --packet /p/t2r-runs/M_1/run/p.json --return /p/t2r-runs/M_1/run/returns/t2r-ui-analyst-toolu_1.json"}}'
g "guard: works with no jq and no python on PATH" 2 "$GUARD" '{"tool_name":"Write","tool_input":{"file_path":"/w/p/t2r-runs/M_1/run/merges.log"}}' PATH=/usr/bin:/bin
g "guard: with no Python at all it blocks (fails closed)" 2 "$GUARD" '{"tool_name":"Write","tool_input":{"file_path":"/w/p/src/app.cs"}}' PATH=/nonexistent
proj=x
g "guard: outside a run nothing is blocked" 0 "$GUARD" '{"tool_name":"Write","tool_input":{"file_path":"/w/p/t2r-runs/M_1/run/merges.log"}}'

# The merge gate through the real launcher: with no Python at all it must block.
g "merge: no usable python blocks" 2 "$MERGE" '{"tool_name":"mcp__servicestudio__omlMerge"}' PATH=/nonexistent
# ...but with Python and no run folder there is no run, so the merge is not the gate's business.
g "merge: no run folder passes" 0 "$MERGE" '{"tool_name":"mcp__servicestudio__omlMerge"}'
g "merge: empty stdin blocks" 2 "$MERGE" ''
g "merge: malformed stdin blocks" 2 "$MERGE" '{bad'
g "merge: a non-merge tool passes" 0 "$MERGE" '{"tool_name":"mcp__servicestudio__getScreen"}'
# The logger and the capture hook exit 2 (visible to the model) when they cannot do their job; with no run there is no job.
g "log: no run folder logs nothing (exit 0)" 0 "$LOG" '{"tool_name":"mcp__servicestudio__omlMerge"}'
g "log: malformed stdin is reported (exit 2)" 2 "$LOG" '{bad'
g "capture: malformed stdin is reported (exit 2)" 2 "$CAPTURE" '{bad'
g "capture: another agent is ignored" 0 "$CAPTURE" '{"tool_name":"Agent","tool_input":{"subagent_type":"Explore"},"tool_response":"x"}'

# A whole merge cycle through the four resolver commands, in a real run folder.
mkrun x
printf '%s' '{"fastPathed":[],"history":[]}' > x/t2r-runs/M_1/run/ledger.json
printf '%s' '{"units":["Header"]}' > x/t2r-runs/M_1/run/units.json
# the apply comes first: a merge with nothing applied since the last one owes no audit, so it would pass (and spend a gate pass)
g "cycle: apply is logged" 0 "$LOG" '{"tool_name":"mcp__servicestudio__applyModelApiCode","tool_input":{"code":"eSpace => { var w = eSpace.Foo(\"Header\"); w.AddRole(r); }"}}'
g "cycle: merge without a Security return blocks" 2 "$MERGE" '{"tool_name":"mcp__servicestudio__omlMerge"}'
sleep 1
g "cycle: the Security return is captured" 0 "$CAPTURE" '{"tool_name":"Agent","tool_use_id":"toolu_1","tool_input":{"subagent_type":"t2r-security-analyst","prompt":"p"},"tool_response":{"content":"{\"role\":\"security\",\"auditedUnits\":[\"Header\"],\"reviewedApplies\":[1],\"findings\":[]}"}}'
g "cycle: merge with the captured return passes" 0 "$MERGE" '{"tool_name":"mcp__servicestudio__omlMerge"}'
g "cycle: merge is logged" 0 "$LOG" '{"tool_name":"mcp__servicestudio__omlMerge"}'
if [ "$(wc -l < x/t2r-runs/M_1/state/gate-passes.log)" -eq 1 ] && [ "$(wc -l < x/t2r-runs/M_1/run/merges.log)" -eq 1 ]; then ok "cycle: the counter outside the run folder and merges.log hold one merge"; else bad "cycle: logs"; fi

# The gate self-test through the installed copy. It also needs the analyst capture hooks (install_capture_hooks.py):
# first without them (it must fail), then with the repo's agents and the settings hook installed in the fake home.
env HOME=$PWD/h USERPROFILE=$PWD/h CLAUDE_PROJECT_DIR=$PWD/x /bin/bash "$PWD/h/.claude/skills/$S/hook.sh" selftest > st.out 2> st.err; got=$?
if [ $got -eq 2 ] && grep -q 'capture hooks are not installed' st.err; then ok "selftest: fails while the capture hooks are not installed"; else bad "selftest without capture hooks (exit $got): $(cat st.out st.err)"; fi
mkdir -p h/.claude/agents; cp "$skill/../../agents"/t2r-*.md h/.claude/agents/
PY=; for c in python3 python py; do if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys' >/dev/null 2>&1; then PY=$c; break; fi; done   # python3 can be a Windows Store stub that only prints a message
env HOME=$PWD/h USERPROFILE=$PWD/h "$PY" "$PWD/h/.claude/skills/$S/install_capture_hooks.py" >/dev/null 2>&1
env HOME=$PWD/h USERPROFILE=$PWD/h CLAUDE_PROJECT_DIR=$PWD/x /bin/bash "$PWD/h/.claude/skills/$S/hook.sh" selftest > st.out 2> st.err; got=$?
if [ $got -eq 0 ] && grep -q 'selftest ok' st.out && grep -q "scripts folder: .*$S" st.out; then ok "selftest: ok and prints the scripts folder"; else bad "selftest (exit $got): $(cat st.out st.err)"; fi
env PATH=/nonexistent /bin/bash "$PWD/h/.claude/skills/$S/hook.sh" selftest >/dev/null 2>&1; got=$?
if [ $got -eq 2 ]; then ok "selftest: no Python exits 2"; else bad "selftest: no Python (exit $got want 2)"; fi
exit $fail
