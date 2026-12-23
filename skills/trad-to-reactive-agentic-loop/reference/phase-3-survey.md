# § 3 and § 3.5 in full: survey and gather context

Read when SKILL.md's phase map reaches § 3 (right after the stand-ins are rewired). Section numbers are those of `SKILL.md`.

## § 3 — Survey & gather context (manager)
1. **Validation:** `getValidationMessages` (`["error","warning"]`), after the § 2 restart. The `run_log` hook saves it as
   `validation.json` (errors and warnings, each with its unit: the shape `build-packets` and `apply-summary` read); never write that
   file yourself. Every `error` is a defect. A warning is one only when it means behaviour is wrong (a value that is lost, a call
   that no longer passes its input); a type, unused-element or reminder warning alone is not, and gets no apply of its own. The
   converter's mock reminders become completeness gaps (item 4). Send the Traditional module's `startOmlEditSession` and enumeration
   read in the same message (two modules may run together). **Then the startup question** (§ 1 step 6), before item 2:
   `t2r_tools missing-refs --run-dir $R`, then `t2r_tools startup-question` (`--account-given` when the user already typed a test
   account in this session). When it prints `ask: true`, post its `message` exactly as it is as your **final message**, and end the turn.
   Permissions alone never make it ask: with nothing else to ask it prints `ask: false` and a `permissionsNote` you mention in one line
   as you go on (a write tool that already ran in a run of this project, or that an earlier startup question of the project named, is
   not named again). A message in the middle of a turn may reach the user only as the model's narration, which they cannot answer, so the question is always the last thing in a turn. The run goes on when the answer arrives as the next prompt: then go on with item 2.
   The apply guard holds every analyst, solver, reviewer and tester launch until this is done.
2. **Enumerate in one call** (first read [`reference/model-api-mechanics.md`](model-api-mechanics.md): the apply guard holds
   back the run's first `applyModelApiCode`, read-only ones too, until you have): pass the `code` line `t2r_tools gen-enum` prints (a marker: § 5.9 "Generated lambdas go by reference") to `applyModelApiCode` on the Reactive module (read-only, ends in a
   throw); the hook saves its result as `$R/reads/<k>.txt` and tells you the path. Run `t2r_tools enum-to-units --result <that file> --run-dir $R` (writes `units.json`
   `{"units": [...]}` with every screen, block, action **and script**, `screens.json` `[...]` and `unit-kinds.json`; prints flows). If it does not compile, use `getScreenNames`,
   `getWebBlockNames`, `getActionNames`, `getScriptNames` and write the two files yourself, before the first merge: `units.json` holds
   every screen, block and action name as a bare name (`Detail`, not `MainFlow/Detail`), `screens.json` every screen name. Add `getDataModel`,
   `getClientVariables`, `getSessionVariables` only when there are entities or variables to classify. Note shared objects.
   **Traditional module, one call too:** pass the `code` line of `t2r_tools gen-enum --traditional` to a read-only apply on the Traditional
   module (its edit session first), then `t2r_tools enum-to-units --traditional --result <the reads/ file> --run-dir
   $R`. It writes `traditional.json`: every own screen, block, server action and script with its flow, each
   screen's role set (screens sharing a set point at one `roleSets` entry) and a fingerprint (parameters, variables, widgets, nodes,
   aggregates, SQL / JS nodes, actions called, blocks used), plus `flagged` units whose logic a conversion can lose. Do not use
   `getScreenNamesTraditional` / `getWebBlockNamesTraditional` for this: each is a call of its own (tens of seconds on a large module) and
   the block list includes every referenced module's blocks. Give the Security packets `traditional.json`'s role sets for the
   roles-parity check (`build-packets` adds them). If the lambda does not compile, fall back to those name tools and log it.
   **Themes and migration modules, MCP reads (never a lambda: the sandbox refuses the reflection a theme read needs):**
   `gen-dump-themes --module <name> [--traditional]` prints the calls (`getThemeNames` → `getTheme` per theme, `runQuery` of the
   module's references → `searchDependencyElements` per referenced Reactive module; `…Traditional` tools on the Traditional module) and where to save each result; run it again
   once the name lists are saved, then `split-themes [--traditional] --reads <its readsDir> --run-dir $R`: the stylesheets go to
   `$R/themes/` and the public blocks of referenced migration modules (`OutSystemsReactiveMigration`, any name ending in
   `Migration`, or blocks mirroring RichWidgets names such as `Popup_Editor`, `LayoutPopup`) to `migration-blocks.json`; the UI packets
   carry both. Keep those modules referenced, and never call a Traditional widget unsupported before checking their blocks
   (`topics/widget-mapping.md` → "Migration reference modules").
   **Model facts, one read (typed, no reflection):** pass the `code` line `t2r_tools gen-facts` prints to a read-only apply on the Reactive
   module, then `t2r_tools facts-from-read --result <that reads file> --out $R/facts.json`. It lists every
   entity with its attributes, and the blocks and client actions of the module's references (the migration modules included), so a name
   can be checked: the analysts and solvers check every attribute, block and action a `proposedEdit` names against `facts.json` (it sits
   next to the `dumps` folder of their units), and the apply guard refuses a lambda that looks up a unit a reference does not have, or
   writes an `Entity.Attribute` the entity does not have (`// t2r:names-ok <why>` waives it for a lambda that creates the thing itself).
   Only a lookup in a collection `facts.json` lists (a reference's blocks, client actions and entities) is checked; a server action, theme,
   structure, script or an attribute of an entity looked up by name is not.
   Read the facts again after an apply that creates entities or attributes. If the lambda does not compile, log it and go on without:
   nothing is checked then.
   The startup question (§ 1 step 6) has already gone out, right after item 1; anything found later is not a second question.
3. **Read units lazily, both sides:** the paired Reactive + Traditional dump only for units the validation flags, the long tail needs,
   or the first-loop Security / UI coverage requires. Pass `eSpaceName` on every read (`getScreen` / `getWebBlock` /
   `getServerAction` on Reactive; `getScreenTraditional` / `getWebBlockTraditional` / `getServerAction` on Traditional) and fire each
   Reactive + Traditional pair in one batch (two different modules). On a large module every call costs about half a minute
   whatever it returns (model-api-mechanics.md → "Bulk dumps"), so count calls, not characters. A Traditional block that `getWebBlockTraditional` cannot read
   (`Specified cast is not valid`, `NotImplementedException`) is read with `t2r_tools gen-dump-ui --traditional` in a read-only edit
   session; only if that fails too, go Reactive-only for that unit and say so in the packet. Large modules: § 3.5.
4. **Scan, error groups, then packets.** With the dumps on disk and validation read, first `t2r_tools scan --dumps
   <dumps>/reactive --out-dir $R/scan` (no catalog needed yet): its completeness findings
   (`session-overwrite`, `submit-rerun-preparation`, `missing-script-dependency`, `list-mutated-on-server`, `animated-label`: the
   migration module's `AnimatedLabel`, whose label sits over the value, and `enter-submit`: a sign-in form Enter no longer submits, both
   found in every converted sign-in screen so far) and the converter's mock stand-ins (its
   `Reminder` warnings) and the unused converter `*Srv` actions (`lost-wiring`) join the error groups as gaps, which the Logic analyst
   closes or explains like the errors. Then
   `t2r_tools error-groups --run-dir
   $R --reactive-dumps <dumps>/reactive` writes `error-groups.json`: every error with the name it cannot
   resolve, joined with the errors that share its cause and the screens or blocks its fix touches (an action's callers, or the
   screen the converter named it after), so no two groups change one unit. A group keeps its id (`G<n>`) on every later run while its
   units stay the same; a group with other units gets a number no earlier group had, so a solver return or a review never points at
   another group's units. It also decides the flow (`solvers` in its output):
   - **Analyst flow (the default):** fewer than 3 groups need judgement. The Logic analyst owns the errors: its packet carries
     `errorGroups`, it fixes each group with one design, and `check-analyst` fails a return that leaves one of the errors neither
     closed (`closesErrors`) nor explained (`openErrors`). The Logic packet keeps every unit of a group in one shard.
   - **Solver flow:** 3 or more groups need judgement (`--solvers` forces it, `--no-solvers` turns it off). `build-packets --role
     solve` (same dump arguments) writes one solver packet per bin (`packet-solve[-<i>of<n>].json`, with the prompt lines it
     prints); recipe groups (defect-categories.md `[DET]`) share one solver. The Logic packet built after it leaves those
     errors out. Errors reported as `unplaced` (no unit) go to the matching group's solver with `--group`, or in the report.
   **Packets:** `t2r_tools build-packets --role logic` and `--role ui` (with `--reactive-dumps <dumps>/reactive --traditional-dumps
   <dumps>/traditional`: no paths file) write `$R/packet-logic-errors.json` and `packet-ui-best-practices.json`: bare unit
   names, both dump paths, `ruleFiles` with `reference/rules/README.md`, the validation slice. `--helper-results <file>` adds the
   `ident` / `style` / `icon` results, `--rule-files` the widget-mapping slice. The UI packet also carries the `popup-check` groups
   (`PP`: a Traditional popup whose Reactive screen opens as a page; `parity`, closed or explained like the other groups). Screens and blocks with no validation error reach the
   Logic analyst as logic views (no widget tree; the full dump is `fullReactiveDumpPath`). Above 40 units the Logic packet comes as
   shards (`packet-logic-errors-<i>of<n>.json` and the prompt lines the command prints). Never build a packet by hand.
   `check-analyst` compares the return with it.
5. **Check each packet before dispatching.** You do not need to read `agent-roster.md` for this (the analysts carry their contract
   in their agent files): a packet is `{"role", "moduleName", "traditionalModule", "units": [{"name", "kind", "reactiveDumpPath",
   "traditionalDumpPath"}], "ruleFiles": ["reference/rules/README.md", ...], "validation": [...], "helperResults": [...], "knownOpen":
   [...], "reviewApplies": [...]}`; `role` is `security`, `logic-errors` or `ui-best-practices`; every unit has its dump
   paths on disk. The return is one JSON object `{"role",
   "auditedUnits", "reviewedApplies", "summary", "findings": [{"unit", "area", "defect", "severity", "ruleCite", "evidence",
   "proposedEdit": {"description", "modelApiLambda", "editKind"}, "traditionalEvidence", "needsTraditional"}], "moduleTextReports",
   "confirmedClean"}`; `check-analyst` checks it. Say in the packet, and in § 9, what is genuinely missing.
6. **Completeness sweep (every run, not error-gated):** the scan and `error-groups` (item 4) find the known gaps in code; with
   `runQuery` / greps over the dumps, list the rest: stand-ins (TODO/mock/implement-me
   comments, actions that only echo their output or a default, client actions shadowing a server or producer action; find each real
   implementation and its callers with `getReferrers`) and implicit runtime dependencies (code calling names nothing defines, scripts
   whose dependencies are not required first), lost wiring (every `lost-wiring` gap: before the Logic packet, run the
   `getReferrers` on the Traditional module that its detail names, unless the Traditional dump already shows the trigger, and log
   `lookup: getReferrers <Owner>/<Action> (Traditional) — <referrers or none>`; a caller found means the trigger is restored in this
   run, none means it was dead in Traditional too), and converted scripts that assume the Traditional page structure (rules
   `topics/converted-scripts.md`: give it to the Logic packet whenever the module has scripts or JavaScript nodes). Put them in the Logic
   packet and the change log. Two static checks over the Reactive dumps, every run and again after every apply that changes a script, an
   element id passed to one, or a block's top widgets (dump-refresh first): `t2r_tools selector-check` (an id passed to a script whose
   selectors cannot match, `UnsupportedInReactive*.RuntimeId` placeholders: defects, ledger key `sel|<unit>|<widget>`) and `t2r_tools
   script-risks` (callbacks that stack handlers when they run again: a defect once the run makes scripts run again; scripts that move
   elements React renders: § 9 runtime risks and the runtime tester's scope; `missingDependencies`: a script library, jQuery mostly,
   that the scripts, JavaScript nodes or pattern blocks use and no script of the module or reference supplies). Run `script-risks`
   right after the dumps, before the first saving apply, and settle each `missingDependencies` entry as § 0.5 says (a runtime library
   the Reactive module does not load): port the script to plain JavaScript, or supply the library. When another module supplies it,
   add it now, in one end-add-restart of the edit session (`searchDependencyElements` with `textFilter` the library's name, then
   `addDependency`, logged `dependency: <producer>.<element> added`; § 2 "Dependencies the module lacks", step 6 when an apply
   already ran). Found later, that dependency waits for the round's merge like any other. `--append-to $R/checks.json` on both, then
   `build-packets … --helper-results $R/checks.json`, so the analysts see them. Both refuse to run over a dump an apply made stale
   (dump-refresh and split-bulk first), and the merge gate refuses merge 1, and every merge whose applies changed a unit, until both
   ran after the last such apply (`static-checks.json`, which only they write). Recipes:
   [reference/defect-categories.md](defect-categories.md) § "Completeness gaps".

> **`ToBeFixed` UIFlow:** a stand-in with a Reactive replacement is rewired and deleted in § 2, before this survey
> ([`reference/dependency-mappings.md`](dependency-mappings.md)). What is left in it is not converted, repaired or deleted, and
> its validation noise is expected. Fix a real unit that depends on a dropped `ToBeFixed` artifact the Reactive way; an orphaned
> `ToBeFixed` block no mapping replaced is advisory payload for § 9. Examples:
> [`reference/manager-procedures.md`](manager-procedures.md) → "The ToBeFixed UIFlow".

---

## § 3.5 — Scaling to large modules (error-first · sharded waves · disk-backed state)
For a large module, before reading units, read [`reference/manager-procedures.md`](manager-procedures.md) → "§ 3.5" (on-disk
module map, error groups, lazy reads, sharded waves, pruning tool output).

> **🔴 Security is NOT error-gated.** Run `getDataExposure` with `includeSources:false` and with `includeServerSide: true`, scan both for
> sensitive attributes, follow a hit with `getReferrers` and the source `key`, and run the deterministic `scan` (§ 5.9) over every unit:
> leaks, missing gates and client-supplied identifiers are found without reading the units one by one.
>
> **Silent runtime defects are not error-gated** ([reference/defect-categories.md](defect-categories.md) § "Silent runtime
> defects"): during the survey check each `ISQLNode`'s output column order and types against its bound structure, each `UnescapedExpression` /
> `AnonymousUnescapedExpr*` instance for a multi-word `styleClasses`, and each non-`SELECT` advanced query read through `List`/`Count`
> ("Publish-only defects").
