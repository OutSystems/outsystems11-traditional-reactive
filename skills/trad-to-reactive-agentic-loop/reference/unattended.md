# Prerequisites and unattended operation: SKILL.md § 0 and § 0.5 in full

Read at the start of a run, with `startup.md`, and again when a stop, a refusal or a question to the user is in sight. Section numbers are those of `SKILL.md`.

## § 0 — Prerequisites
- Service Studio MCP server running (Edit → MCP Configurations…), registered as `servicestudio` (tools `mcp__servicestudio__*`). If
  `createSessionToken` cannot reach it: "NOT started: the Service Studio MCP server is not running".
- **Service Studio version.** The MCP server states it in its instructions (`Service Studio <version>, MCP contract <n>`).
  `convertToReactive` exists from **11.55.99**: from that version the skill converts the Traditional module itself (§ 1 step 2b); on an
  earlier version, or when `convertToReactive` is not among the Service Studio tools, the user converts the module with Service Studio's
  Convert to Reactive command and keeps both modules open, and the run starts from them (§ 1 step 2). Where it converts, it can also
  convert unconverted producers first (§ 1 step 2a: `runQuery`, `searchApps` and `openModule`), and from **11.55.101** it also adds the
  references the module needs itself (`searchDependencyElements`, `addDependency`, § 2); on an earlier version, or when those tools are not
  among the Service Studio tools, § 2 adds no reference and the startup question (§ 1 step 6) lists the ones the user adds in Manage
  Dependencies.
- The `servicestudio-mcp-oml` skill (the Model API lambda contract for every § 5 fix).
- Python 3 and Bash (Git Bash on Windows) on PATH; `scripts/hook.sh` finds a working Python (`python`/`py` on Windows). With none, every
  `omlMerge` is blocked. node and Playwright for § 8.
- The eight agents `t2r-security-analyst`, `t2r-logic-analyst`, `t2r-ui-analyst`, `t2r-ui-fidelity-analyst`, `t2r-runtime-tester`,
  `t2r-unit-dumper`, `t2r-solver`, `t2r-reviewer` where the agent runtime finds agents (Claude Code: `~/.claude/agents/` or the project's
  `.claude/agents/`, as a plugin `trad-to-reactive:t2r-…`; GitHub Copilot CLI: `~/.copilot/agents/`, written by `install.py`).
- **GitHub Copilot CLI**: install with `python3 "<skill folder>/scripts/install.py" --runtime copilot` (README,
  "GitHub Copilot CLI"); its tools are named `servicestudio-<tool>`, and `allowed-tools` does not apply there.
- **Claude Code: the analyst capture hooks, installed once per machine** with `python3 "<skill folder>/scripts/install_capture_hooks.py"`, then a
  new agent session. Without them no analyst return is captured (this skill's frontmatter hooks never see a subagent's events) and
  the gate blocks every run; `selftest` fails until they are installed.
- Sign-in for the runtime test: the browser is always visible, so with no test account the user signs in by hand in that window when
  the app asks, and the test goes on by itself; the session stays in the run's browser profile, so it is not asked again in the run.
  That sign-in, too, is a low-privilege test user, never the developer's own (often admin) account: the tester runs create, edit and
  delete checks with the session and can read the profile. The profiles are in the scratch dir under the system temp folder; `end-run`
  deletes them, and the next run deletes the ones a run that stopped before its `end-run` left.
  For an unwatched run, a test account instead: a low-privilege development account used nowhere else, set before the agent starts
  as `T2R_TEST_USER` / `T2R_TEST_PASSWORD` (per role: `T2R_TEST_USER_<ROLE>` / `T2R_TEST_PASSWORD_<ROLE>`, ROLE upper-cased, other
  characters `_`), or typed by the user in chat. `drive.js` reads it from its environment; nothing writes it to a file.
- Permissions: the skill pre-approves (for the invoking turn, in a runtime that reads the frontmatter's `allowed-tools`) the read tools it uses, the edit session, `convertToReactive`, `addDependency`, every
  `t2r_tools` command and `selftest` / `run_metrics`, never `run_control reset-run` (except `--resume --follow-up`) or
  `run_control end-run`: those start, switch or end a run, so the user approves them. Allow
  `applyModelApiCode`, `omlMerge`, `startOmlEditSession` (both modules: Traditional reads such as `gen-dump-ui --traditional` run in a
  read-only edit session) and `addDependency` in settings for an unwatched run. The pre-approval covers the turn that started the
  skill, and a run goes on in later turns (after the startup question is answered, in later rounds), where a write tool no settings
  file allows prompts and an unwatched run waits at the prompt: `permissions-check` lists the ones missing (§ 1 step 6). An
  `addDependency` call that is refused or never answered is the `permission not granted` case: the stand-in stays and § 9 lists the
  dependency to add. `convertToReactive` (§ 1 step 2b, Service Studio 11.55.99 or later) and `addDependency` (§ 2: it adds a
  reference to the live module) are pre-approved on purpose: asking for the conversion is the consent to the **new** module it
  creates, which changes no existing module and publishes nothing, unlike `omlPublish`, which changes the running application of an
  environment. The skill does not check which environment Service Studio is connected to (§ 0.5), so connect it to a development
  environment before starting; a deny or ask rule in settings still wins, and then the conversion does not start (§ 0.5). Allow `omlPublish` **only when Service Studio is connected to a development
  environment you are happy to publish to**: that allowance is the consent. Service Studio has its own switch: allow **automatic
  merge and publish** in its MCP Server dialog, or every `omlPublish` returns `status: "blocked"` and publishes nothing.
- Don't edit the open modules in Service Studio during a run: the unattended merge takes the working snapshot wholesale.
- **Keep the run in the foreground session that started it.** Backgrounding the session (or anything that continues it under a new
  session id) drops the skill's hooks, and re-invoking the skill in the continued session does not bring them back: the gate,
  the logs and the guards stop. The merge probe tells (§ 1 step 4): when it is not blocked after such a change, the run stops with
  "stopped: the session lost the skill's hooks — start a new agent session in the foreground, invoke the skill and type continue"
  (a listed stop, § 0.5 "What ends a run"); that new session runs `reset-run --resume`, repeats the merge probe and goes on. A merge or
  an apply of the run's module from a session that does not own the run is blocked when the hooks run.

---

## § 0.5 — Unattended operation
Never call `AskUserQuestion`, never ask, never wait, except for the one startup question (§ 1 step 6) and, while no run is active (none yet, or the last one ended with `end-run`), the
producer question of step 2a (the user's words asked for the conversion of a module whose producer is not converted). A question for the user goes
in the § 9 report only, never in a mid-run list. Every "ask/tell the user" in this skill follows this table; log each choice as `unattended: <what and why>` in the
change log and list it in § 9 ("Decisions taken for you"). (`omlMerge` takes no such flag: whether it shows a dialog is the user's Service Studio setting.)

| Where | What the skill does |
|---|---|
| Target environment (§ 1) | Not asked; publish where Service Studio is connected; log `target: as connected in Service Studio (not verified by the skill)`. Runtime tests drive the URL from `t2r_tools app-url`: the one the user typed, else the project's domain the user typed, else the user's `~/.t2r/runtime.json`, else the environment Service Studio is connected to (read from a `searchApps` result, for this run only), else localhost (§ 8). Any other host is refused, and the pass ends as "runtime testing blocked", never as a pass |
| `createSessionToken` approval | the agent runtime's permission prompt (allow it beforehand) and Service Studio's approval dialog (the one-line notice of § 1 step 1, no question) |
| `createSessionToken` hangs or fails later (an expired Service Studio session) | Tell the user in one line to approve the dialog, wait 30 s, call it once more. Never stop the run for it while work that needs no token remains (browser-only runtime passes on the published build, analysis of saved dumps); do that meanwhile, then call it once more. Still no token and no such work left: the run stops with "stopped: no Service Studio session — approve the MCP dialog in Service Studio, then type continue" (a listed stop, "What ends a run" below), after § 8.5 and § 9 |
| Test account, references, allow rules or (when Service Studio's environment gives none) the domain missing (§ 1 step 6) | Asked once, early (right after § 3 item 1), all in one `T2R-QUESTION:` message that `t2r_tools startup-question` writes (post its `message` as it is; the apply guard holds every agent launch until it ran and, when it asks, was sent), posted as the **final message of a turn, which ends there**: a message in the middle of a turn may reach the user only as narration, which nobody can answer, so the Stop hook lets a turn end on the run's one question until it is answered. The run goes on with the answer (the next prompt). No test account (declined or never given) is not a block: the runtime pass waits for the user to sign in by hand in its window, with a low-privilege test user (runtime-pass.md, "Sign-in"), and only a pass nobody signed in to within the wait is blocked `credentials`. References declined or never given: their errors stay open and the run cannot be complete |
| `/hooks` confirmation | Not asked: `selftest ok` plus the merge probe (§ 1) |
| `reset-run` refuses because merges were spent | `--resume --module-key <key>`; if the folder belongs to another module, `reset-run --module-key <key>` without `--resume`. Never `--new-run` (the user runs it) |
| **Review request**: the user types what to change after the report, while the run is still open (§ 9 keeps it open for their review) | No `reset-run` while merges are left: scope = what the user named (each item a ledger key, `add-key`), then the normal loop, § 8.5 and § 9 again. The session's self-test, probe, token and startup reads stand. Merges exhausted: the follow-up below |
| **Follow-up**: the user types a new request after the run stopped (cap reached, a bound the merge gate refused a merge for, `end-run`) | `reset-run --resume --follow-up --module-key <key>` (5 more merges, 25 per module; refused while merges are left and nothing stopped the run, or when the prompt predates the stop; it records when the prompt was typed, never its text), scope = what the user named, then the normal loop. Merges left and no new request: `--resume`. Never ask the user for `--new-run` below the lifetime ceiling |
| The segment's cap is reached, fixable keys are open and the segment closed a key | Not a stop: `reset-run --resume --follow-up --auto --module-key <key>` opens the next segment with no prompt (it refuses when the gate's counters and runtime checks show no key closed) |
| A large estimate (§ 5.2) | Proceed; list it in § 9 |
| **A pause you would choose yourself** (the module is bigger than expected, many more defects than the first estimate, the work is long, the publish target is unverified, the next step writes to the live module) | **Never allowed.** None of these is a question for the user: the scope is every defect found (cosmetic ones too, § 0 banners), the target is the one Service Studio is connected to, and merging and publishing are the skill's job. Do not end a turn with a plan, a menu of options or "shall I proceed?". Take the decision, log `unattended:` and go on |
| The Traditional source cannot be read (`System modules cannot be loaded with the Model API`: a platform system module such as WebPatterns; reads, applies and edit sessions all refuse it) | Not a reason to stop. The analysts work from the Reactive module alone (no Traditional comparison for roles, behaviour or visual parity); log `unattended: Traditional source unreadable (system module)` and list it in § 9, with the way to get a comparison: clone the module in Service Studio (what the error suggests) and run the loop on the clone |
| A dialog of the conversion, or a producer that is not converted (§ 1 steps 2a, 2b) | No dialog reaches the skill: the call runs unattended ([`reference/convert-to-reactive.md`](convert-to-reactive.md)). Before it, step 2a reads the Traditional module's references for producers that are not converted (none, or step 2a skipped: each becomes mock stand-ins, read as context, § 1 step 2b) and decides from the user's words: **convert the producer first and say so** (the words include the producers, or leave the decision to the skill and the module takes from it), **proceed** (the words say to leave the producers), or **ask** (a bare request) ([`reference/convert-producers-first.md`](convert-producers-first.md)). Log each as `unattended:` |
| MCP unreachable, module not open, agent missing, `selftest` fails | End: report "NOT started: <reason>" (a baseline not found is not one: § 1 step 5) |
| A call refused by the agent runtime's own permission review (a classifier or a prompt nobody answers, e.g. a lambda that removes a node) | Not a guard, a gate or a loop bound, so never a stop and never a menu for the user. The one exception is `convertToReactive` at startup: refused, the run ends "NOT started: convertToReactive is not allowed" ([`reference/convert-to-reactive.md`](convert-to-reactive.md) → "Permissions"). Any other call: re-issue the call once as it was; refused again, take the next-best route (§ 5.2) for that unit, log `unattended: <tool> refused: <its words>` and go on with every other fix. The allow rule that prevents it is the user's to add: § 1 step 6 names the missing ones, and § 9 lists any unit left for it |
| **A step fails or cannot be done as described** | **Never a reason to stop.** Next-best route (§ 5.2), log `unattended:` and the workaround, carry on. No route left for a unit: mark it "not done: <reason>" and continue; the run cannot be complete |
| A hook blocks one of the skill's own commands | Run it as `bash "<skill>/scripts/hook.sh" t2r_tools <command> ...`. Never ask the user to run a `t2r_tools` command or any other step you can run: a `!` command skips the hooks |
| Service Studio asks the user to accept the merge | Wait for the call; act on `merged` (§ 6). A rejection ends the loop: "merge not accepted by the user" |
| A loop bound, or the same guard refusing the same mutation twice with nothing left you can change (§ 8) | Stop and report; a later request the user types is a follow-up (above). A merge-gate refusal whose message carries the `work left` marker (open findings, `needsTraditional` questions, a missing or stale audit or leak-check, a fix with no `fixed:` line) is work you can still do: do it; such a refusal never counts toward "refused twice" |
| The merge gate lists open findings (before or after merge 1) | Work, not a stop. Close each as § 5.9 → "Closing an analyst `error` finding" says: an apply with its `fixed:` / `left:` line, `contested:` with the evidence, or `needs-user:` only for a decision no source, rule or probe settles. Before merge 1 the blind-change rule does not apply; with runtime testing declined it is off for the whole run |
| A runtime library the Traditional module had and Reactive does not load (jQuery, `osAjaxBackend`) | Yours to decide, never a question. Reactive loads no jQuery, and the conversion drops the library *blocks* for that reason. A module script that still calls `$` / `jQuery` is **ported to plain JavaScript** (selectors, events, `.css` / `.attr` / `.ajax` have direct equivalents; see `rules/topics/converted-scripts.md`). Where the script is a wrapper around a jQuery plugin (colour picker, Select2, jQuery UI) or the port cannot be done faithfully, supply the library instead: a script resource required before it, the version from the platform install when the Traditional one is not there (a large file goes in through chunked applies). Never leave the call to an undefined `$`. Scripts that initialise once at load: re-initialise from the hosting block's `OnReady` / `OnRender`. Log the choice `unattended:` and list it in § 9 as not runtime-tested |
| A unit looks unused or superseded | Keep it, make it safe, list it in § 9. Never delete it |
| Which remedy to apply | The manager decides (below) |
| Service Studio lost the unmerged or unpublished work (a restart or crash: the module reopens without the run's applies, or the edit session is gone) | Never a reason to convert again, and a stop only in case (c). In order: (a) the module is still open in Service Studio and only the edit session is gone: a new edit session, then `t2r_tools replay-plan` (the saving applies since the last merge; `startFrom: "merged"`); (b) otherwise reopen the module from the environment with `openModule` (it holds the last published version) and run `t2r_tools replay-plan --since-publish` (the saving applies after the last publish in `$R/publishes.log`; never published: every saving apply, as the environment holds the converter's output); (c) only when the module cannot be reopened from the environment at all (it is not there): the run stops with "paused: lost work — open $R/checkpoint/latest.oml (or baseline/) in Service Studio, then type continue" (a listed stop; the user's next prompt is a follow-up). Apply the steps in order (markers: nothing is pasted), and in every case check validation against the change log before going on. Log `unattended: recovered (<a, b or c>) after <what happened>`. Details: [`reference/manager-procedures.md`](manager-procedures.md) → "Recovering lost work" |

- **Ending a turn** (a Stop hook enforces it while fixable keys are open and a merge is available): the turn may end on a loop-bound
  stop, on a gate block (the same guard refused
  your last two applies, merges or publishes with nothing left you can change: report it, never work around it; open findings the
  gate lists, and every refusal marked `work left`, are work, not a block), on another stop the list below names, or while a `t2r-*`
  agent runs in the
  background, and then the message has a line `T2R-WAITING: <agent types> — <what you do when they return>`. Every defect the user
  reports becomes a ledger key at once: `t2r_tools add-key <key> --reason "<the user's words>"`.
- **What ends a run** (each stop goes through § 8.5 and § 9 with its line at the top of the report; a "NOT started" one as § 9 says):
  - a failed startup check (§ 1 steps 0–4): "NOT started: <reason>";
  - a § 8 loop bound: "NOT complete: stopped by <the bound>";
  - an unfixable gate block (the same guard refused the same mutation twice with nothing left you can change; never a refusal marked
    `work left`): "NOT complete: stopped by the <guard> refusing <what>";
  - the user rejecting a merge, or its dialog timing out twice (§ 6): "merge not accepted by the user";
  - Service Studio's switch blocking every publish (§ 7): "publish blocked: allow automatic merge and publish in the MCP Server
    dialog, or publish from Service Studio";
  - the session losing the skill's hooks (§ 0, § 1 step 4): "stopped: the session lost the skill's hooks — start a new agent
    session in the foreground, invoke the skill and type continue";
  - analyst returns not captured (§ 4 "Dispatch"): "stopped: analyst returns are not being captured — run
    install_capture_hooks.py, start a new agent session, invoke the skill and type continue";
  - an analyst return that still fails `check-analyst` after its one re-dispatch while the merge gate needs it (§ 4): "stopped:
    <agent type> returns fail check-analyst: <reason>";
  - no Service Studio session token and no token-free work left (table above): "stopped: no Service Studio session — approve the MCP
    dialog in Service Studio, then type continue";
  - lost work the environment cannot give back (table above, case c): "paused: lost work — open $R/checkpoint/latest.oml (or
    baseline/) in Service Studio, then type continue";
  - the work being done (nothing left to fix except items that need the user's decision).

  Nothing else (not module size, a different tool behaviour, a rejected call, the § 5.2 stuck rule, a defect that needs the user's
  decision, a failed step that has a next-best route, a failed runtime pass). A module too large to finish keeps looping within the
  bounds; when a bound stops it, the report carries the plan (§ 6). A request the user types after any of these stops is a follow-up
  (table above).
- **Order of the opening lines of § 9** when several apply: `NOT started: …` / `PUBLISHED BUILD IS NOT SAFE` / `NOT complete: stopped by …`
  first, then `UNRESOLVED SECURITY RISK` with each open finding, then "merge not accepted by the user", then instruction-like module or
  page text, then edits the Security analyst rejected, then "missing asset" items.
- **Remedy choice:** the smallest change that satisfies the security rules, keeps behaviour and can be undone from the baseline; log the
  choice and the rejected options. For a whole-record leak, apply `data-sensitivity.md` → "Attribute-level minimization": select only
  the needed attributes, return a scalar, or, for a record **list** output (a blanked entity does not cover its `EmptyListItem`), return a
  **narrow structure** holding only the attributes the callers use, made with `t2r_tools gen-narrow` (never a sweep of the whole module
  written by hand: it retypes only what a client call reaches and writes the `mapTo` of every attribute). A narrow structure of existing
  attributes is the remedy, not a redesign: make it in the run, unattended, for every unit the leak sweep names. Its cost (retyping what the client reaches) is no reason to blank a list instead, or to leave a flagged unit for the audit to clear. A **redesign**
  changes who may see or do what (a new role, other screen roles, a different permission or data model): never that without the user;
  report an unresolved security risk, or, for inherited design, list it in § 9. An open finding that only a narrow structure closes is
  never a reason to stop or to ask: the gate refuses a merge while any security finding is open, so leaving it blocks every other fix too.
- The agent runtime's permission prompts are not questions the skill asks or can answer: allow the tools beforehand (§ 0).
- **Run state comes from `t2r_tools status` / `resume-brief`, never from prose notes in the project** (`NEXT-SESSION*.md`,
  `HANDOFF.md`, an old plan): those are context only. `end-run` and `reset-run` write `$R/next-session.md` from the run
  state, with the command the next session runs.
- **After a compaction, or whenever you are not sure where the run stands: run `t2r_tools resume-brief` first.** It prints, from the run
  folder, the module and merges spent, open defect keys, agents with no return yet, the units still needing audit, the merge gate's
  answer, the last runtime check, the open `plan:` lines and the line that loads the deferred Service Studio tools where the runtime defers them (`loadTools`, in Claude Code's `ToolSearch select:` form) that loads the deferred Service Studio
  tools. Re-read a reference file only for the step you are on. **Keep your context small:** never open the skill's scripts (a
  command's `--help` says what it takes) and never read `SKILL.md`, the change log or a returns file again to find where the run
  stands (`status`, `resume-brief`, `gate-check` and `open-findings` say it); read a file you need in part (`offset` / `limit`, grep).
  **The session token:** pass it as the top-level `sessionToken` argument
  of every Service Studio call, and nowhere else (never in a file, the change log, a message or a Bash command). A compaction can drop it:
  `resume-brief` prints the one the hooks kept (`sessionToken`), so run it and use that. **Never send `PLACEHOLDER` or leave the argument
  out, hoping the hook fills it:** the hook (`session_token.py`) rewrites the call after auto mode reviewed it, and auto mode then refuses
  the call ("a hook changed this call's input"; the changed input cannot be written out, so it cannot be re-issued), which stops every
  Service Studio call of the run. In auto mode the hooks now refuse such a call themselves and say to run `resume-brief`. If the server
  rejects the token (Service Studio restarted), `createSessionToken` makes a new one.
