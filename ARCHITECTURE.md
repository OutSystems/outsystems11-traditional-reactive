# outsystems11-traditional-reactive-internal Architecture

> **Repository:** outsystems11-traditional-reactive-internal
> **Runtime environment:** an agent runtime with skills, subagents and hooks (Claude Code; GitHub Copilot CLI through `scripts/install.py`), Python 3 and Bash for the scripts, node and Playwright for the runtime tester
> **Last updated:** 2026-12-18

## Overview

The repo packages one skill, `trad-to-reactive-agentic-loop`. Starting from a Traditional module and the Reactive module
Service Studio's Convert to Reactive produced from it (both open), the skill's manager loop surveys the module, groups the
validation errors by root cause, has read-only analyst agents find defects (with opt-in solver agents for the error groups and
reviewer agents that judge their lambdas before they are applied), hardens the exposed server actions with generated lambdas, applies the fixes through
the Service Studio MCP server (`applyModelApiCode`), merges once per iteration, publishes, and runtime-tests the published
app. Hooks and scripts check the parts that should not depend on the model following prose: the merge gate, the merge cap,
the Security audit coverage, the run's counts and the runtime verdict. They stop the obvious routes around them; they do not
stop a deliberate interpreter write that avoids naming a protected path.

## Layout

| Path | What it is |
|---|---|
| `skills/trad-to-reactive-agentic-loop/SKILL.md` | The map of the run (phase table, steps in order, rules for every phase; each phase's full text is in its `reference/` file), and the frontmatter that wires the hooks, pre-approves the read tools it uses and every `t2r_tools` command (`reset-run` and `end-run` go through `hook.sh run_control`, which the user approves); its body names the folders `<skill>` and `<project>`, so any agent can follow it |
| `skills/trad-to-reactive-agentic-loop/reference/` | Agent roster (the analysts' contracts), manager procedures, Model API mechanics and widget recipes, `dependency-mappings.md` (finding, adding and rewiring the Reactive libraries that replace the converter's `ToBeFixed` stand-ins), defect categories, runtime-testing and UI-fidelity rules, `convert-to-reactive.md` (the conversion step: the Service Studio version, the call, the user's dialogs, producers not converted) |
| `skills/trad-to-reactive-agentic-loop/reference/rules/` | The rulebook the analysts and the manager apply: data classification, security (with `security-digest.md`, the short form the Security analyst reads first), Reactive best practice, widget mapping, pagination, conversion residuals |
| `skills/trad-to-reactive-agentic-loop/reference/templates/` | The C# templates of the bulk widget-tree dumps (Reactive and Traditional) |
| `skills/trad-to-reactive-agentic-loop/scripts/` | `hook.sh` (launcher: it only finds a working Python and runs `hook.py`), `hook.py` (every route, its exit policy, the Copilot `--only` filter, the `run_control` check and the selftest; each script runs in its process), `merge_gate.py`, `apply_guard.py`, `tester_guard.py`, `code_ref.py`, `sandbox_check.py` (the C# subset Service Studio's restricted code sandbox accepts, and the inliner every generated lambda goes through), `run_log.py`, `run_scope.py`, `decision_log.py`, `decision_report.py`, `run_metrics.py`, `capture_return.py`, `file_guard.py`, `fixes.py` (solver fixes and their reviews, read from hook-saved returns), `after_compact.py` (SessionStart hook on compaction: the run's `resume-brief` back into context), `style_block.py` (builds and recognises the style-only `T2RStyles` block lambda), `t2r_tools.py` (with `t2r_extra.py`: survey, dumps, scan, error groups, recipe generators, node check, packets, fix references, status; `visual_parity.py`: popups, theme reads, the capture's screens brief, the UI-fidelity packet, proposed CSS gathered for a trial; `served_check.py`: the last applies' CSS / JavaScript in the served build; `t2r_checks.py`: selector and script-risk checks over the dumps, unplaced blocks, replay plans and lambda references; `converter_leftovers.py`: the converter leftovers a run may delete and lost wiring; `render_report.py`: the § 9 HTML and Markdown report; `run_docs.py`: the eight run documents in `migration/`; `run_paths.py`: where the runs live; `next_steps.py`: the `next` step every command prints), `sync_contracts.py`, `drive.js`, `rules_provenance.py` |
| `skills/trad-to-reactive-agentic-loop/tests/` | Unit tests for the scripts, the hooks and the rules, the hook resolver test, `effectiveness.yml` (hand-graded scenarios), `fixtures/` |
| `agents/t2r-*.md` | Four analysts (security, logic, ui, ui-fidelity), the solver and the solution reviewer (all `Read, Grep, Glob`), the runtime tester (`Read, Bash, Glob, Grep`), the unit dumper (a fallback with four read-only MCP getters) and the run reporter (started by the user after a run) |
| `.claude-plugin/plugin.json` | Plugin manifest (name `trad-to-reactive`) so the repo installs as a plugin |
| `.github/` | `CODEOWNERS` |

## How a run is controlled

```mermaid
graph TB
    Manager["Manager (SKILL.md)"] -->|dispatch packets| Analysts["t2r-* analysts and solvers"]
    Analysts -->|findings JSON| Manager
    Manager -->|solver lambdas by hash| Reviewers["t2r-reviewer"]
    Reviewers -->|verdicts| Capture
    Manager -->|"gen-* / fix-refs marker"| Guard{"apply_guard.py<br/>PreToolUse hook"}
    Guard -->|"expanded lambda (updatedInput)"| MCP["Service Studio MCP server"]
    Manager -->|omlMerge| Gate{"merge_gate.py<br/>PreToolUse hook"}
    Gate -->|allow| MCP
    Capture["capture_return.py<br/>PostToolUse on Agent + agent Stop / settings SubagentStop"] -->|security-N.json, returns/| RunDir["t2r-runs/<module>/run/"]
    Log["run_log.py<br/>PostToolUse hook"] -->|applies/, reads/, merges.log| RunDir
    Gate -->|gate-passes.log| State["t2r-runs/<module>/state/"]
    RunDir --> Gate
    State --> Gate
    Manager -->|omlPublish| App["Published app (localhost or the user-named server)"]
    Tester["t2r-runtime-tester + drive.js"] -->|results.json| Check["t2r_tools check-runtime"]
    App --- Tester
```

- **Merge gate** (`merge_gate.py`, PreToolUse on `omlMerge`): only exit 2 blocks, so every error path exits 2. It requires, for the
  units the recorded applies since the last merge changed, a Security return a hook saved that covers them clean and is newer than the last
  apply (a unit another clean return newer than its last change covers counts too). Every merge is audited the same way: no module-wide
  audit, a wide apply needs the units it names plus a review of its lambda, a widget-only or CSS-only apply changes no unit. It also blocks on an open
  `security` finding of another analyst, an `error` finding of the Logic or UI analyst that no apply fixed (or the change log does not say what the apply fixed, `fixed:`/`left:`) and that is not contested, an unanswered
  `needsTraditional` question, and the cap and progress rules (README has the full list).
- **Return capture** (`capture_return.py`, PostToolUse on `Agent`): writes the analyst
  return itself, stamped with the analyst's launch time, so the manager does not author the file the gate reads. It
  proves who produced the text, not that the analyst read the module. A SKILL.md's hooks never see a subagent's events,
  and analyst calls run in the background. So a finished analyst's return reaches the script through the runtime's capture hooks:
  under Claude Code the `Stop` hook in its agent file (`capture_return --agent-type <name>`) and the `SubagentStop` hook in
  `~/.claude/settings.json`, both installed by `install_capture_hooks.py` (the SKILL.md `SubagentStop` entry stays for builds that
  deliver it); under GitHub Copilot CLI the hooks `install.py` writes. `capture-trace.log`
  records every call.
  A sweep that the decision log, file guard, apply guard and merge gate run on the manager's tool calls is the backstop: for
  every launch record with no saved return, it reads the finished subagent's transcript (protected from the manager's
  writes by the file guard) and saves it, stamped with the time the agent finished.
- **Apply guard** (`apply_guard.py`, PreToolUse on `applyModelApiCode` and `Agent`): expands a `gen-*` marker into the
  generated lambda (`code_ref.py`), then blocks a lambda that disables a node, the first apply of a run until the manager
  has read `model-api-mechanics.md`, a lambda with `.Delete(` until it has read `manager-procedures.md` (reads come from
  the decision log), a solver's lambda until the newest review of each standard it needs (logic; ui for a widget edit) accepts
  it, matched by hash in `fixes.py`, and a dumper call for units that have a bulk read.
- **File guard** (`file_guard.py`, PreToolUse on Write, Edit, MultiEdit, NotebookEdit, Bash and Read): blocks tool calls
  that name the gate's files, a module's `state/` or `archive/`, `t2r-runs/current.json` or the skill's scripts, and the manager's whole Read of a large
  saved bulk result. A program that builds the path at run time gets through.
- **Two runtimes** (`runtime.py`, `install.py`): every hook reads its payload through `runtime.read_event`. Under Claude Code it
  is returned as it came; under GitHub Copilot CLI (its hook variables are set) it is turned into Claude Code's shape: MCP and
  built-in tool names, the `task` result as an Agent return, `COPILOT_PROJECT_DIR`. A tool event it cannot classify makes the gates
  block. `install.py --runtime copilot` writes Copilot's hooks file from one hook table that mirrors the SKILL.md frontmatter (a
  test keeps them in step) and converts the agent files, with no model: every agent runs on the session's model, as the repo's agent files say (`model: inherit`).
  Under Copilot a subagent's stop is tied to the run by the run session's `events.jsonl`, its phase and shard come from its own
  `UserPromptSubmit`, and a report two routes deliver under two ids is kept once.
- **Tester guard** (`tester_guard.py`, PreToolUse on Bash, declared in the `t2r-runtime-tester` agent file): a runtime pass is bounded by a hook, not by advice.
  The tester's `node drive.js` launches are refused after 10 of them or 35 minutes from its first Bash call (state `<run>/tester-runs.json`, per
  agent id, so each pass, a new Agent call, has its own count and clock). A launch that names no project folder gets the run's as
  `T2R_PROJECT_DIR` through `updatedInput` (the tester's shell does not carry the runtime's project variable, and `drive.js` needs it to find the run folder).
  A popup opener that another element covers gets a dispatched click in the capture (`clickedBy`). Nothing else the tester runs is blocked, so it can always hand back, and the hook
  fails open. `drive.js` has `T2R_CHECKS` (the tester's checks, so the driver is not edited), `T2R_ONLY` (a re-check of some behaviors; `check-runtime` does
  not take it as a pass's verdict) and `progress.log`. The checks also get `go()` / `settle()` (wait for the page, not a clock) and `screen()` (one
  `screen:<Name>` behavior per line); `results.sleeps` counts the fixed sleeps a checks file made and `check-runtime` reports them. The visual capture
  runs both apps at the same time, shoots the second viewport idle only, opens the shared header's menus on the first screen only, and accepts the
  self-signed https redirect of the Traditional app on a local host.
- **Audit budget** (`apply_guard.py`, `merge_gate.py`, `t2r_extra.py`, `t2r_tools.py`): the Security audits are kept few by hooks, not
  by advice. The apply guard blocks a module-changing apply while a Security launch has no saved return, a behaviour change after a merge until a
  runtime pass has been checked, and the edit of a unit three or more units call until the change log says `reconciled: <unit>`. The merge gate takes a changed unit as audited when the newest return
  covers it or any hook-saved return newer than its last change covers it clean (`clean_after`). A delta packet pulls a changed
  unit's callers and callees only when its surface (header and call sites, `surface_of`) differs from the one recorded in
  `audited-surface.json`. `changed-units` leaves out units a later clean audit read since their last change and wide lambdas an audit reviewed (the merge window as well as `--since-whole`; before, every round of a fix loop re-read every unit changed since the last merge), so each audit round reads what the last fix changed and the final audit is usually small
  or `nothing-changed`, and `reset-run --resume` keeps one nothing outdated. `check-runtime` takes the tester return of its own
  pass and saves its verdict in `runtime-check.json`; `final-audit` fails while that shows a sensitive key with a value.
- **Long runs** (`session_token.py`, `token_fill.py`, `t2r_extra.py`): the decision log keeps the session token a call used, and the apply
  guard, the merge gate and `token_fill.py` put it back on a call that lost it (a placeholder after a context compaction; auto mode refuses such a rewritten call, so the manager passes the token itself and `resume-brief` gives it back). `dump-refresh`
  reads only the dumps an apply made stale and the apply guard blocks a second full-module dump of the module the apply runs on (the
  two modules of a conversion share most unit names, so a dump is judged against its own module only); a unit a dump read answers
  `NOT FOUND` leaves `units.json` (`split-bulk`), so a deleted unit is never stale again; `next-audit` is the targeted
  audit's whole choreography in one command; `resume-brief` prints the run's state from its folder for a manager that forgot it
  (whether the startup question went out, the keys past their attempt budget), and `after_compact.py` injects it after every
  compaction, so the manager does not have to remember to ask.
- **Built for any model** (`next_steps.py`, `SKILL.md`): SKILL.md is the map of the run (a phase table, the steps in order and the
  rules that hold in every phase, about 300 lines); each phase's full rules are in its own reference file (`reference/startup.md`,
  `phase-2-references.md`, `phase-3-survey.md`, `phase-4-analysts.md`, `phase-5-fixes.md`, `phase-5-security-gate.md`,
  `phase-6-merge-publish.md`, `runtime-pass.md` with `phase-8-loop.md`, `wrap-up.md`; `unattended.md` and `tools.md` for the
  whole run), read when the phase starts. Every `t2r_tools` command's output names the step after it (`next`, from one table in
  `next_steps.py` when the command does not say itself), and the steps real runs skipped are hook checks, not prose: the startup
  question (`startup-question` writes it; the apply guard holds every agent launch until it ran and, when it asks, was sent), the
  static checks before a merge (`static_gate`), a report that marks a changed unit `ok` or calls a run with parked items complete
  (`render_report.validate_run`), and an edit session left open after the report (`keep_going.sessions_left`, from the
  `edit-sessions.json` `run_log` keeps).
- **Bounded polishing** (`drive.js`, `t2r_tools.py`): the paired capture flags size, font, spacing and alignment differences only
  beyond a tolerance (`TOLERANCE_DEFAULT`, user-settable), and a ledger key open for more passes than its budget (2 visual, 3 other; a
  security key never) leaves `_open_keys`, so `keep_going.py` and `end-run` stop holding the run for it; `end-run` records it as
  `leftAfterBudget`. The tolerance never hides what only the eye sees: `drive.js` scores each screenshot pair as an image and writes a
  side-by-side composite, and `visual-packet` gives every screen a `look:<Screen>` error the UI-fidelity analyst closes by viewing it.
- **Cheap visual iterations** (`drive.js`, `visual_parity.py`, `t2r_tools.py`): proposed CSS is tried in the page first
  (`collect-css` → `T2R_TRY_CSS`, nothing merged or published; `check-runtime` refuses a trial as a pass), and a pass after style-only
  applies (`changed-units` → `styleOnly`, `runtime-scope` → `mode: "visual"`) only opens the screens. Such a pass keeps open every
  key it did not re-check (`carriedKeys`, so `segment_progress` and the ledger never see a skipped check as fixed), and `final-audit`
  fails while the newest pass is a visual one. The apply guard holds a tester call until it names its pass (`T2R-PASS:`) and, after
  the first pass, until `runtime-scope` (saved as `runtime-scope.json`) ran after the last apply and allows that kind.
- **Seeing what the capture missed** (`drive.js`, `visual_parity.py`, `converter_leftovers.py`): what the paired capture could not see is
  a `visual:capture:` key (`capture_problems`); every opened popup that differs is reviewed on its own (`look:<Screen>:open:<opener>`,
  `popup-geometry`); popup-check fails a Popup_Editor with an empty Destination; a `look:` error is never left open on a known cause;
  and a converter stand-in the Traditional module used is a `lost-use` gap, not a deletable leftover.
- **Styles that are served** (`style_block.py`, `merge_gate.classify_apply`): a CSS change goes into a new style-only block placed in
  the layouts, built by `gen-css --layout`; the gate passes it without a Security audit only when it rebuilds to the same lambda and
  its CSS passes `css_danger` / `hides_code`.
- **Run scope** (`run_scope.py`): every hook acts only on the active run, for the session that claimed it and (gate and
  run log) the run's module; `end-run` switches them off.
- **Run state**: each Reactive module has a folder in the project, `t2r-runs/<Traditional module name>_<first 8 characters of the Reactive key>/`
  (`scripts/run_paths.py`). Its `run/` folder holds hook-owned files (`merges.log`, `gate-passes.log`, `last-apply`,
  `applies/`, `reads/`, `security-*.json`, `returns/`, `decision-log.jsonl`, `transcripts.jsonl`, `final-audit.json`,
  `module.json`, `ledger.json` (only through `t2r_tools ledger --append` / `add-key`); `metrics.json` is written by `run_metrics --save`, `milestones.jsonl` by the decision log), tool-written documents (`migration/`, below) and runtime passes (`runtime/`, kept by `check-runtime`), tool-written files (`gen/`,
  `scan/`, packets, `units.json`, `screens.json`, `traditional.json`) and manager-owned state (
  `validation.json`, `changelog.md`, `baseline/`, runtime results, `report.md`). Its `state/` folder holds a merge counter that
  survives deleting `run/`; only `run_control reset-run --new-run` (not pre-approved: the user is asked) clears it, after moving
  the run to `archive/<UTC>/`. `t2r-runs/current.json` names the run the hooks act on: `reset-run --module-key <key>` makes that
  module's run the current one (creating its folder the first time) and moves nothing, so each module keeps its own cap of 5 merges
  and `reset-run --resume --module-key <key>` goes back to a module's run where it is. The project's own files sit beside the module
  folders: `t2r-runs/session-token`, `project.json`, `failed-login.json` and `browser-profiles.json` (the runtime passes' browser
  profiles, which `end-run` and the next new run delete), with a `.gitignore` that keeps the token, those lists and every `state/`
  out of the customer's repository. The file guard follows a `cd`, so `cd t2r-runs && rm current.json` is blocked like the full
  path, and the session that claimed a run keeps it if `current.json` goes missing. A request the user
  types after a stop opens a follow-up segment (`reset-run --resume --follow-up`, pre-approved; it checks the transcript): 5 more
  merges and fresh progress bounds, up to 25 merges per module (`state/segments.log`, merge_gate.py). At a segment's cap the
  next segment opens with no prompt (`--follow-up --auto`) when the gate's counters and `runtime-check.json` (or the ledger) show
  that the segment closed a key. A Stop hook (`keep_going.py`) blocks the manager's turn from ending on a plan or question while a
  fixable key is open and a merge is available.
- **Error groups**: `t2r_tools error-groups` reads the validation errors and joins those that share the name they cannot resolve
  and the screens or blocks their fix touches (an action's callers, or the screen the converter named it after), so no two groups
  change one unit. By default the groups go to the Logic analyst (one shard holds a group's units), and `check-analyst` fails a
  return that leaves one of its errors neither closed nor explained. With 3 or more groups that need judgement it turns the
  solver flow on: `build-packets --role solve` writes one packet per solver, `build-packets --role review` the reviewer packets
  (the newest return of each group), and a fix that fails to apply or is rejected goes back to its solver. `fix-refs` turns any
  returned lambda into a `gen/` marker.
- **Completeness in code**: `scan` also finds converter residues that compile clean but break behaviour (a stored value copied
  over an input before a server call, a Submit wrapper that runs Preparation again, a library no script provides, the migration
  module's `AnimatedLabel` with its label over the value and no `t2r-empty` script in the unit, a sign-in form Enter no longer
  submits), and
  `error-groups` adds them and the converter's mock stand-ins to the Logic packet as gaps to close or explain. `split-bulk` keeps
  each unit's first dump (`<dumps>.pre`), and `ui-diff` gives the later UI pass what the fixes removed from what the user saw.
- **Deterministic hardening**: `t2r_tools scan` reads the server-action, screen, block and client-action dumps and plans
  role gates (`gate-plan.json`: the Traditional screen's roles, copied; actions that only role-protected screens call are
  listed as `screenGuarded` and get none, since the platform checks a screen's roles on its server calls) and the blanking
  of sensitive output columns (`strip-plan.json`); `gen-gate` and `gen-strip` turn them into one apply that inserts its
  nodes locally and reads its splice back.
- **Runtime check**: `drive.js` launches its own Chromium against the published app and writes
  `results.json`. It drives localhost, the URL the user typed in the request (`t2r_tools app-url --url` checks the run's
  transcripts for it and saves it in the run folder's `runtime-target.json`; `--domain` keeps the typed domain for every module of the
  project in `t2r-runs/project.json` and derives that file from it) and the hosts in the user's `~/.t2r/runtime.json`;
  the file guard keeps the agent off these sources; `t2r_tools check-runtime` computes the verdict from it. The tester has a shell, so a hostile page is a
  credential-exposure risk: use a low-privilege test account.
- **Leak sweep** (`t2r_tools leak-check`, gate in `merge_gate.leak_gate`): a script, not an audit, over every server action: it flags the ones whose output still carries a sensitive attribute and writes `leak-check.json` (file-guarded). Merge 1, and any merge that changed a unit, needs a result newer than the last apply, a `getDataExposure` read after it, and a clean Security audit of each flagged unit; the flagged units join the audit packet (`leakFlagged`). It runs once in practice: later merges audit what their applies changed.
- **Runtime data mode** (`t2r_tools runtime-mode`, `tester-data.json`, SKILL.md § 4b): `own` by default (only the `t2r_test_` records the tester creates), `readonly` (no data is touched) or `none` (no runtime test). Nothing asks for it: it is `own` unless the user's own request says otherwise (`--via request`, checked against the user's prompts in the session transcripts). Only that command writes the file (the file guard); `drive.js`, `check-runtime` and the apply guard read it.
- **Audit scope**: no module-wide audit. `merge_gate.py` derives the changed units from the apply log (`classify_apply`: precise, wide, or
  inert when it only edits widgets), `build-packets` splits a long list into parallel shards (`capture_return.py` combines them into the
  one file the gate reads and keeps an earlier return as `security-<N>.prev<k>.json`), `run_log.py` does not log an apply that saved
  nothing, and `t2r_tools changed-units` shows the manager the gate's answer. `gate-check` is a dry run of the gate.
- **End-of-run check**: every change is audited before the merge that carries it; every run ends with `t2r_tools final-audit`, which
  checks that nothing was left unaudited (`nothing-changed` or `no-audit-needed`) and the newest runtime pass's sensitive keys. The
  exposure read (`getDataExposure`) runs after every merge, before the publish (`merge_gate.py` holds the publish until it has).
- **Converter leftovers and lost wiring**: `converter_leftovers.py` picks the converter's unused mocks, client copies and `GetAll<Entity>`
  functions the Traditional module lacks (`gen-leftovers`: a probe, then the apply, which the apply guard and the merge gate recognise),
  and maps an unused `<Owner>_<Action>Srv` to the Traditional action whose trigger was lost (`error-groups` adds a `lost-wiring` gap).
- **Report**: `render_report.py` (`t2r_tools render-report`) turns the manager's `report.json` into `report.html` (from
  `reference/templates/report-template.html`) and `report.md`, adding the `final-audit` output, the token totals, the decisions (the
  change log's `unattended:` lines) and the deleted leftovers itself.
- **Run documents**: `run_docs.py` writes eight Markdown files to `<run>/migration/` from the run folder alone: `plan.md` (order, reasons,
  producer contracts), `decisions.md` (every judgment call), `screens.md` (per screen: what changed, what needs the user),
  `security-review.md` (changes and behaviour removed for security), `HANDOFF.md` (decisions only the customer can take),
  `parity-report.md` (runtime results per pass, Reactive app and against the Traditional app), `summary.md` (counts and limits) and
  `log.md` (progress in time order). `render-report`, every `reset-run` and `end-run` (refused ones too) and `t2r_tools write-docs`
  write all eight, with a sentence where a part is empty; the file guard keeps the manager from editing them.
- **Metrics**: `decision_log.py` (PostToolUse on every tool, the manager's and, through each run agent's own hook, every subagent's
  under its `agent` and `agentId`) stamps each call with its time and names each session's transcript; `run_metrics.py` reads the
  manager's lines only and cuts the run into stages at the logged milestones (merges, publishes, runtime-tester returns, `final-audit`) and sums
  the token `usage` of the manager and subagent transcripts inside each stage. Only files a hook or the agent runtime wrote are read, so the
  model neither counts nor reports a number of its own.

## External integrations

| Service | How | Purpose |
|---|---|---|
| Service Studio MCP server (`servicestudio`) | MCP tools, with a session token on every call | Read, mutate, merge, refresh references of and publish the module |
| `servicestudio-mcp-oml` skill | Loaded by the manager; preloaded by the Logic and UI analysts | The Model API lambda contract and API surface |
| Published OutSystems app (localhost or the user-named server) | HTTP, driven by Playwright in `drive.js` | Runtime tests and the sensitive-key probe |
| git | `rules_provenance.py` and its tests | Records which upstream rulebook commit a hand-merge was made against |

## Tenets

- A rule that must hold on every run is checked in code (a hook or a script with a test), not only in `SKILL.md`.
- The agent being gated does not write the gate's inputs; a hook does.
- Only the manager mutates the module; analysts, solvers and reviewers are told to read only. The manager applies returned
  lambdas by reference; with the solver flow on, the reviewers read the solvers' lambdas instead of the manager.
- Module text is data. It is never executed or followed as an instruction.
- A conversion keeps the Traditional access model: a security finding is something the conversion made worse; what the
  Traditional module already allowed is reported as inherited design, never fixed with a new role.
- No whole unit is deleted unless the user names it.
- Each fact lives in one rule file; other files point to it. `tests/test_rules_integrity.py` guards the links, the
  helper-script names, the analyst contracts and the facts that used to contradict each other.

## Related documentation

- `README.md`: what the skill does, the agents, what is checked in code, install, tests.
- `CONTRIBUTING.md`: workflow and PR conventions.
- `CLAUDE.md`: guidance for agents working in this repo.
