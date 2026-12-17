# Start of a run: SKILL.md § 1 in full (read once, at the start)

Read before step 0 of a new run or a resumed one. `SKILL.md` § 1 keeps the summary the rest of the run needs; this page holds the
steps. Section numbers (§ 0.5, § 3, § 8 ...) are those of `SKILL.md`.


> ### 🔴 Conversion: Service Studio 11.55.99 or later converts, unattended
> Unless the user asked to finish a conversion that is already open, step 2b converts the Traditional module with `convertToReactive`,
> unattended: no dialog reaches the skill, and a producer that is not converted does not stop the run (its mock stand-ins are
> context, § 1 step 2b). **One exception**: step 2a reads the Traditional module's references first and may convert a producer that
> is not converted before the module ([`reference/convert-producers-first.md`](convert-producers-first.md)), deciding from the user's
> words. On an earlier Service Studio the user converts the module first and the run starts from the Reactive module they
> left open. **Nothing is written to the project until the conversion has completed**: steps 0 to 2b create no run folder, run no
> `reset-run` and write no change log, so a run that ends "NOT started" before step 3 writes nothing at all (§ 9). Never open an
> existing Reactive module from the environment. The two exceptions are both a module the skill itself converted: reopening the run's
> own module to recover lost work (§ 0.5), and reopening a module of a producer plan that the plan takes back to bind its stand-ins
> ([`reference/convert-producers-first.md`](convert-producers-first.md), "Going back"), by the key `plan-status` gives.
> The call, its parameters and its checks:
> [`reference/convert-to-reactive.md`](convert-to-reactive.md).

In this order:
0. **Agents**, before anything else: the Agent tool lists all eight `t2r-*` agents (or `trad-to-reactive:` forms); else "NOT started:
   agent <name> is not installed". Never substitute `general-purpose`, `Explore` or any other type.
1. **`createSessionToken`** (`clientName`: the skill's name): it waits until the user answers an approval dialog in Service Studio,
   with no sign that the dialog is showing. Just before the call, tell the user in one line to approve it there (it may be behind
   other windows): a notice, not a question. Pass the token on every call and reuse it all run, and reuse one the session already holds without calling `createSessionToken` again (a reconnect needs no new token). If a call says it
   needs a valid token (Service Studio restarted), create a new one and carry on. A call that hangs or fails: § 0.5 (retry once after 30 s).
2. **`listOpenModules`**: an open Traditional module (`moduleType: "Traditional"`); none, or several with none
   named by the request → "NOT started: open the Traditional module". Its open Reactive module, when there is one (`moduleType: "Reactive"`,
   description `Converted from <Traditional name> (`, or the name `<Traditional name>_Reactive`), is used as it is when the user's
   words ask to **finish, complete or verify** a conversion that exists ("finish the conversion of X", "complete the converted module"),
   and when Service Studio cannot convert (before 11.55.99, or without `convertToReactive`): step 2b is skipped and the manager logs
   `unattended: used the open Reactive module <name>, not converted again`. A request to **convert** ("convert X", "a new conversion",
   "convert it again") runs step 2b whatever Reactive module is open where Service Studio can convert: it makes another one, and the
   open one is left alone. When the words say neither, use the open Reactive module if there is one. The skill never opens a Reactive
   module that is not open (except the run's own, to recover lost work, § 0.5, and a module of a producer plan it takes back, "Going
   back" in the producer page). With both open, Reactive active. Without a Reactive module, step 2b makes it; where Service Studio cannot
   convert: "NOT started: convert <Traditional name> to Reactive with Service Studio's Convert to Reactive command, keep both modules
   open, and start again". Record the Reactive `name`
   (`<ModuleName>`; the app URL is what `t2r_tools app-url --module <ModuleName>` prints, § 8) and `key`. After the baseline read of step 5, look at the
   Traditional module first, then the Reactive one.
2a. **Producer check** (only when step 2b is going to convert **and** `runQuery`, `searchApps` and `openModule` are among the tools;
   else skipped, no message). Before step 3 and before any conversion, so nothing is written to the project and nothing is converted
   yet. Read the Traditional module's references (`runQuery`), keep the Traditional modules the environment lists (`searchApps`, exact
   name) that have no Reactive counterpart: those are the producers **that are not converted** (page, "Finding the producers"). None:
   step 2b. The user's words say who decides, the modules say what: leave the producers ("leave the producers"): step 2b converts with
   stand-ins; include them ("and its producers", "including its dependencies"): convert first; words that
   leave the decisions to the skill ("until it is fully done", "completely", "end to end": finish the named module, deciding what that
   takes) mean **decide without asking, from the reference probe**: a producer the module takes anything from is converted first, one
   it takes nothing from is not; a bare request ("convert A", "get it working") means **ask the user** before converting (what converting now
   would leave as stand-ins; convert `<B>` first or not). Say what the modules show as the reason, never the wording. Never infer a
   producer, a chain or a cycle from a module's name or from the words: the references say what a module uses. A producer is found by its exact name, and what a producer itself uses is read from its
   references, never by opening its conversion dialog. Chains go leaf first; for a cycle the manager breaks it at the module that takes
   least from the others, and the plan (`plan:` line) makes the later modules of the plan stand-ins in the earlier runs, so the check
   never reverses the order. Each module of the plan is run from step 2 as the module being converted, the one the user named last.
   A module converted before a producer of the plan (a cycle) holds stand-ins for it until that producer is published; when the plan
   has finished, the manager takes each such module back and binds them to the producer's Reactive module (`t2r_tools plan-status`;
   page, "Going back"). Rules, wording of the question, order and bounds:
   [`reference/convert-producers-first.md`](convert-producers-first.md). Nothing else here is asked of the user.
2b. **Convert** (only on Service Studio 11.55.99 or later with `convertToReactive`, and unless step 2 uses an open Reactive module; nothing is written to the project before it has completed; the call and its checks are in
   [`reference/convert-to-reactive.md`](convert-to-reactive.md)): `convertToReactive` on the Traditional module, unattended
   (the parameters: that page, "The call"). No other Service Studio call in the meantime.
   - **A producer that is not converted** to Reactive does not stop the conversion: the converted module holds the converter's mock
     stand-ins for that producer's blocks and references. § 2 replaces the ones whose Reactive equivalent it can find and add
     (`reference/dependency-mappings.md`). For the rest, that is context for everything after this step: `missing-refs` (step 6) names
     those producers and elements, the fixes that need one of the stand-ins' producers wait for it (an element a producer the module already
     references holds is bound, never parked: step 6), and § 9 lists them (reference page, "A producer that is not converted"). Converting the producer first is step 2a's decision (when the user's words or answer ask for it); here, where it was skipped, declined or the producer cannot be converted, the skill never does it.
   - When the call returns, `listOpenModules` decides (the call's own `status` is not trusted, see the reference page): the Reactive module
     is open and active (`moduleType: "Reactive"`, description containing `Converted from <Traditional name> (`, or the name `<Traditional name>_Reactive`)
     and the run goes on from step 3 with both modules open. No such module: "NOT started: the conversion failed: <message>".
3. **Run folder**, only now that both modules are open (after `listOpenModules` shows the converted module, or when step 2 used an open Reactive module): `bash "<skill>/scripts/hook.sh" run_control reset-run --module-key <key> --module-name <name> --traditional-name <Traditional name>`
   (asks the user; `<key>` and `<name>` are the Reactive module's). Every module has its own folder,
   `<project>/t2r-runs/<Traditional name>_<first 8 characters of the Reactive key>/`, with the run in `run/`, its
   merge counter in `state/` and earlier runs in `archive/`; `reset-run` makes that run the current one (`t2r-runs/current.json`) and
   moves no other module's run. It prints `runFolder`: that path is `$R` for the rest of the run. It refuses (exit 2) on this module's
   own run with merges spent or a Security return: then `--resume --module-key <key>` and log its `merges spent: N of 5` (a current run
   that names no module is adopted). Never `--new-run`; never delete or move a folder under `t2r-runs/`.
   First line of `$R/changelog.md`: module name and Reactive key; second line: `target: as connected in Service Studio (not
   verified by the skill)`. When a producer plan exists (step 2a), the third line is its `plan:` line
   ([`reference/convert-producers-first.md`](convert-producers-first.md), "Converting the producer first").
   - You write `units.json`, `screens.json`, `validation.json`, `changelog.md`, `baseline/` and runtime results; `ledger.json` only
     through `t2r_tools ledger --append` and `add-key` (§ 8).
   - **Never write** hook files: `merges.log`, `last-apply`, `applies/`, `gate-passes.log`, `security-<N>.json`, `security-final.json`,
     `returns/`, `module.json`, `next-session.md`, `migration/`, `runtime/`, `milestones.jsonl`, the module folder's `state/` and `archive/`, `t2r-runs/current.json`,
     `session-token`, `project.json`, and never a credentials file. The file guard stops the
     obvious routes; the rule binds regardless.
   - The hooks act only on the current run (`t2r-runs/current.json`) while it is active, for the session that started it and the
     run's module.
4. **Gate:** `bash "<skill>/scripts/hook.sh" selftest` must end with `selftest ok` (else "NOT started: the gate self-test
   failed"). Then, before any apply, call `omlMerge` once with `mutatedOmlPath` = `$R/probe-does-not-exist.oml`;
   a live gate answers `omlMerge blocked: probe: the merge gate is wired …` (always, whatever the run's state) and counts nothing. Any other answer, or none: "NOT started: the merge gate is not wired".
   Never probe with a path that could merge. Repeat the probe right before the first real merge, and after anything that may have
   changed the session (backgrounding, a resume, a "continued" notice): if it is not blocked then, the hooks are gone and the run
   stops with "stopped: the session lost the skill's hooks — start a new Claude Code session in the foreground, invoke the skill and
   type continue" (a listed stop: § 0, "Keep the run in the foreground session"; § 0.5 "What ends a run").
4b. **Data mode: always `own`, never asked.** The runtime test creates, edits and deletes only the `t2r_test_` records it makes. Only
   when the user's own words ask for something else, no data changes (`readonly`) or no runtime test (`none`), record it:
   `t2r_tools runtime-mode --run-dir $R --mode readonly|none --quote "<the user's words>"` (the quote is checked against the prompts
   they typed). It writes `tester-data.json`, which only that command may write and `drive.js`, `check-runtime` and the apply guard
   read; without it the run is `own`.
5. **Baseline:** right after the Reactive enumeration read (§ 3 item 2: its read-only apply makes the host snapshot the module) and
   before any Traditional read or any saving apply, run
   `t2r_tools baseline --run-dir $R --module <Reactive name>` (the newest `<hash>-in.oml` of the last 15
   minutes whose header names that module, in every temp folder the host may use; `--from <folder>` when the read tool names another).
   Exit 0 = copied and identical. Never search for the file by hand or guess where Service Studio runs. Exit 3 (not found) or 1 (copy
   differs, after one retry): log `unattended: baseline …` with its `searched` folders, follow its `fallback` and go on; § 9 says so.
6. **The one startup question, sent early.** Its place in the order is right after § 3 item 1 (the first validation read, a few
   minutes into the run), before the enumeration and the bulk dumps: the user who starts a run and steps away answers it before
   leaving, and a compaction cannot lose it. Ask everything only the user can give that the run is likely to need, in this one
   message, rather than one thing now and another later. Run, in one turn:
   `t2r_tools missing-refs --run-dir $R` (it reads the validation § 3 item 1 saved), `t2r_tools permissions-check`,
   and `t2r_tools app-url --module <Reactive name> --traditional-module <Traditional name>`. With no domain typed or saved for the
   project and no `appBaseUrl` in `~/.claude/t2r-runtime.json`, `app-url` takes the environment Service Studio is connected to (the one
   the run publishes to) from the `environment` of a `searchApps` result of this session and says so (`domainFrom`). It keeps it for this
   run only (`runtime-target.json`, `"source": "environment"`), never as the project's domain, so the user's `appBaseUrl` always wins; when the session has made no
   `searchApps` call yet, make one first (`search`: the Traditional module's name). `askDomain` is true only when there is none.
   Missing, and so asked, are:
   - the **test account**, unless one is set in the environment (`T2R_TEST_USER` / `T2R_TEST_PASSWORD`, per role
     `T2R_TEST_USER_<ROLE>`; `resume-brief` lists them) or the user typed one in this session. Ask for it whatever the module looks like:
     nearly every converted app has a sign-in, and `needs-login` (after the survey) decides later whether a pass uses it. Without one,
     the runtime pass opens a visible browser and the user signs in by hand there, with a low-privilege test user and never their own
     account (say so in the question); the session stays in the run's browser profile until `end-run`;
   - the **references** (`missing-refs` `ask`): a producer, a Forge or platform component the converted module needs and does not
     reference (for example OutSystems UI, or the Reactive version of a migration module);
   - the **allow rules** (`permissions-check` `ask`: each tool in `missing` written as the settings rule, for the user to add in
     `/permissions`, and each one in `denied` or `asked`, whose deny or ask rule wins over any allow, for the user to remove; without
     them, Claude Code's own review can refuse a lambda in an unwatched run, § 0.5);
   - the **domain**, only when `askDomain` is true (a host name, never localhost: a Reactive app does not run there; both apps are `https://<domain>/<ModuleName>/`, so it is one question per project
     and every later module and run reuses it);
   - where to test **blocks no screen places**, only when the module looks like a block library already (`getScreenNames` lists no
     screen, or fewer screens than `getWebBlockNames` lists blocks): the URL of an app that places them (a consumer app, or one the
     user builds for it), `test screen` (the run adds screens that place them, § 8 "Blocks no screen uses"; they are tested signed in,
     with the test account or a sign-in by hand), or `skip`. When `unplaced-blocks` (after `split-bulk`) says `blockLibrary: true` and this was not asked, there is no
     second question: use `skip`, log `unattended: block library verified statically (not asked at startup)` and say so in § 9.
   Say in the same message, as statements and not questions, the defaults the run takes so the user can object in the same reply:
   the user info keeps the Reactive template's behaviour (no My Info screen or link,
   [`rules/topics/widget-mapping.md`](rules/topics/widget-mapping.md) → "User info"), and visual differences within the tolerance are
   not fixed ([`ui-fidelity.md`](ui-fidelity.md) → "Tolerance"). Placeholder text in a prompt (`<Traditional app URL>`) is
   no answer. If any is missing, send **one** message whose first line is `T2R-QUESTION:` and that asks for all of them (the account: type it in
   chat; setting `T2R_TEST_USER` / `T2R_TEST_PASSWORD` needs a restart of Claude Code, which ends this session, so offer it only for a
   later run), and **carry on in the same turn: never end the turn or wait for the
   answer** (the Stop hook blocks a turn that ends on it). The survey, analysts, fixes, merge and publish need none of it, so they go
   on; only the runtime test (§ 8) needs the domain and the account. When the answer arrives (a user message, mid-turn or at the next
   turn), `app-url … --domain <as typed>` (a URL typed with its scheme, a prompt that is the host alone, or the host in the reply to
   that question; a host met in passing is refused) and go on from where the run is; ask nothing again. If § 8 is reached with the
   domain still unanswered, the tester is not dispatched: log `runtime: blocked (no domain)`, the run goes on to § 8.5 and the
   report, and § 9 lists runtime testing as not done (the run is not complete).
   An account typed in chat is reused for every pass of this session and never written anywhere: it goes to the tester only as a
   `T2R_TEST_USER=… T2R_TEST_PASSWORD=…` prefix for its `node drive.js` command.
   While `missing-refs` has an `ask`, the apply guard refuses every analyst, solver, reviewer and tester launch until a message of yours
   has the `T2R-QUESTION:` line: placeholders the user could replace in a minute otherwise cost whole fix and capture rounds.
   **References § 2 could not add** (`addDependency` blocked, or the element not tried) are what `missing-refs` lists here, since a
   stand-in § 2 replaced is gone by now. A stand-in whose element § 2 logged `not found` has no reference to add: `missing-refs` lists it
   under `noEquivalent`, not in the question, its errors stay out of the fix rounds for good (`--resolved` does not bring them back) and § 9 lists it
   as "no Reactive equivalent found" ([`dependency-mappings.md`](dependency-mappings.md), item 4). The errors of the others wait (`error-groups` leaves out `missing-refs`
   `awaiting`): never send a solver or analyst round at them, never stop the loop for them, and fix everything else meanwhile. When the user says they
   added them: § 2 again, `missing-refs --resolved`, `error-groups`, and continue. A producer the user left unconverted is one of them: it is converted to Reactive first, then its Reactive version is added.
   **A module the producer plan converts after this one** (`missing-refs` `waitingForPlan`) has no Reactive module yet, so it is never in
   the question: its stand-ins stay, their errors stay out of the fix rounds like the parked ones, § 9 lists them, and the plan binds them
   when it takes this module back ([`convert-producers-first.md`](convert-producers-first.md), "Going back").
   **An action nothing defines** (`missing-refs` `notFoundByName`) is not yet a missing reference: a name lookup cannot tell a producer the
   module lacks from an element a reference it already has holds (a role action sits under the reference's roles, not among its server
   actions: [`reference/model-api-mechanics.md`](model-api-mechanics.md)), so an empty lookup is never evidence. Probe what each
   reference in `referencesPresent` holds (a throw-probe listing its server actions and each role's role actions), bind in the fix
   rounds every name one holds, and only for the names none holds run `missing-refs --confirmed-missing <names>`: those wait and go in
   the question when it has not gone out yet; after it, they are not a second question: § 9 lists them under "Needs manual
   attention" with the reference to add, and the run fixes everything else. When a producer plan exists, first read which module the
   Traditional module takes those names from (its references): names of a module the plan converts after this one go as
   `missing-refs --confirmed-missing <names> --from-plan <that module>`, so they join `waitingForPlan` and are never asked. A solver's
   lookup that returns nothing is judged the same way, by the manager's probe, before its fix is parked.
   The Logic and UI packets carry what waits (`waitingStandIns`, from `missing-refs.json`), so the analysts leave those alone. A Logic
   or UI `error` finding on one anyway is closed `contested: <unit> — waits for <producer> (missing-refs <refs|noEquivalent|waitingForPlan>)`:
   the fix is out of the run's reach, and § 9 already lists it there (§ 5.9 → "Closing an analyst `error` finding").
