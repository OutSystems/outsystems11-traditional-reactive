# § 5 in full: apply fixes (with § 5-pre, § 5.0, § 5.1 and § 5.2)

Read before the first batch of fixes. Section numbers are those of `SKILL.md`.

## § 5 — Apply fixes (manager, dependency order)
- Merge the analysts' findings (dedupe, resolve conflicts) into one plan. **Wait for every first-loop return before the first apply**,
  with one exception: while they run, do the deterministic server-action hardening (§ 5.9 "Harden deterministically first": catalog,
  scan, gate, narrow structures, and screen access against `traditional.json`'s role sets) on `ExposedToClientSide` server actions.
  When the returns come, check every finding on a hardened action against its current dump before applying it, and run `scan` again
  on the dumps taken after the analysts' fixes before you narrow: a fix that already keeps a record on the server (an output narrowed
  to a scalar) takes that output off the list.
- **Apply every analyst lambda by reference:** `fix-refs --return <returns file>` gives each one's marker; pass the marker as
  `code`. Pasting a lambda puts it in your context for the rest of the run.
- **A solver's fix that fails to apply** (compile error, exception, new validation errors in its units): do not debug it. Save the
  error lines (or `apply-summary` output) to `$R/retry-<group>.txt`, then `build-packets --role solve
  --group <id> --retry-file <that file> --fix-file <the fix's gen file>` and a new solver call. After two failed retries of a group,
  the § 5.2 stuck rule applies.
- **Check each proposed edit before you apply it** (agent-roster.md, "A finding needs a defect" and the two rules after it); for a
  solver's fix the reviewers make this check, so you read only their verdicts:
  - It fixes a defect the unit has now. A rule's prescribed form is not one: apply it only when the situation the rule starts from
    is present in this unit. When the current form works, apply nothing and log `not applied: <unit> <finding>, no defect (<why
    the current form works>)`.
  - Every element it names exists (attribute, variable, parameter, action, widget, role): check the dump, the catalog or
    `getDataModel` first. A part that names a missing element is dropped and logged, never applied to see what validation says.
  - A value it needs in several places is defined once per side (server, client) and referenced; a literal repeated at each use
    is rewritten that way before you apply it.
- `startOmlEditSession` on a module before its first `applyModelApiCode` of the run, read-only lambdas included (so on the Reactive
  module before `gen-enum` in § 3, and on the Traditional module before a `gen-dump-ui --traditional` read); once per module per run,
  plus the Reactive end and restart around the § 2 refresh (and around a dependency a later round adds, § 2).
  **A merge or a publish never ends an edit session**: only `endOmlEditSession` does, and it discards the edits no merge took. So the
  session stays open from the first apply to the end of the run, and a `startOmlEditSession` while it is open fails with "already
  started" (nothing is wrong: go on applying). End the session of **each** module (the Traditional one too) after `render-report`
  (§ 9), as the run's last step: the Stop hook refuses to end the run while one is open.
- **Before the first `applyModelApiCode` of a run (read-only ones too: the apply guard blocks it until then), read [`reference/model-api-mechanics.md`](model-api-mechanics.md)** (allowlist,
  first-apply gotchas: no `System.*`, fully qualified node types; recipes; "Write applies the gate can scope"; one in-flight call per
  module; bulk dumps). **Before rebuilding a block with unresolved `ToBeFixed\…` instances, or creating a chart, radio group or empty-list
  message, or fixing a static-entity getter, `UnsupportedInReactive…`, empty or partial chart `mapTo` or missing-element argument error, read
  [`reference/widget-recipes.md`](widget-recipes.md).**
- Pass a full `eSpace => { … }` lambda, **no** `eSpace.Save(...)`. Read `compilationErrors`, `exceptionMessage` and `validationOutput` from
  the response; `mutatedOmlPath` is set only on a clean save. Validation errors after a clean save are real follow-up work.
- A result the host saved to a file: do not open it; run `t2r_tools apply-summary <file> --baseline $R/validation.json`.
  A lambda that ends in `throw` saved nothing.
- **One `applyModelApiCode` per message; wait for its result before the next.** Parallel calls only for reads of different modules.
- Before an apply, run `t2r_tools ident <ClientSession_AttrPath>` for each new `ClientSession_…` parameter in the lambda, and
  `t2r_tools fastpath <lambda file>` for each apply you will claim as fast-path (log the result).
- Order: ① foundation (shared server actions, structures, roles, variables) → ② blocks → ③ screens. One apply per **unit group**: the changes that belong
  together (all the style tokens; the fixes of one screen and its server actions; one renamed signature and its callers), every unit
  named by a literal so the gate keeps the apply precise. Never mix unrelated groups. Fold a unit's follow-ups into its apply (a stale
  argument the fix leaves behind, a second finding on the same screen): every apply costs 12–15 s whatever it does. An apply that fails: split it and retry each part. Large modules: known-pattern batches first (§ 3.5 Phase 1).
- Apply **every** planned change of the iteration before `omlMerge`; never merge between batches.
- **Close the gate's bookkeeping as you go.** In the same step as an apply that fixes an analyst's finding, write its `fixed: <unit> — <what>`
  line (the other closing lines: § 5.9 → "Closing an analyst `error` finding"), and a `traditional: <unit> — <what the source shows>` line for each `needsTraditional` question the
  moment you answer it. Run `t2r_tools gate-check` (free) after each batch of applies, not only before the merge: refusals left for the
  end cost minutes and tokens.
- **No blind behaviour change after a merge.** Once merge 1 is done, a lambda that deletes, rewires, or changes a condition, a value, a
  default or a role check is blocked until a runtime pass of the merged module has been checked (`check-runtime`). Two exceptions: a pass
  run since the last merge that was blocked at the module's own sign-in (kind `login-module`: the same account signs in to the Traditional
  app; or `login-page`: the module's own login screen has nothing to sign in with; a pass blocked by the setup, a wrong test account
  included, lifts nothing), and a lambda that edits only units with an open `security` finding in the newest Security return, each
  looked up by name (a unit it only compares a name with or points a call at is not edited). Log each such change as `unattended: <unit> changed before a checked runtime
  pass (<reason>)`; the next pass checks it. **Editing a unit three or more units call** (a role helper, a shared action) needs a `reconciled: <unit> —
  <the proposals compared and why this one>` line in the change log first (`t2r_tools conflicts` lists the units two analysts proposed
  different edits for). The apply guard enforces both.
- **Where a new node goes.** Every flow the converter produced is an existing flow: keep its layout. Before placing a node, read
  the positions around the insertion point and work out the flow's own spacing (the vertical distance between the two nodes
  you insert between; the 1371 grid when they are closer than 600). Move every node at or below the insertion row down by one
  such row, in all columns, and put the new node in the freed slot, in the column of the node it now precedes; a branch target
  (a deny raise, a loop body) goes one column (1828) to the right in the same row. Never place a node with `ConnectedBelow` /
  `ToTheRightOf` onto a slot another node already holds, and never re-lay a whole converter flow. Recipe: the
  `servicestudio-mcp-oml` skill, `reference/model-api-tips.md` § "Inserting into an existing flow". A flow you create gets its
  positions in the lambda that creates it: Start at the top, one row (1371) per step below it in one column, a branch target one
  column (1828) to the right of its If (that skill's `examples/LayoutActionFlow.cs` does it). A layout pass in a later apply costs
  an apply.
- **Every path into an inserted node.** Before inserting a node, follow each path that reaches the insertion point (both branches
  of every If above it, create and update, signed-in and signed-out) and check that what the node reads exists on each one (a
  record read by an Id that is `NullIdentifier()` when creating, a list that can be empty). A node that is only right on some paths
  goes on those paths' branch, behind an If when the flow has none. This holds for the lambdas you write for Security findings
  too (they come back as descriptions): check create, update and the same action repeated before a save (two uploads, two
  edits), compare each with the Traditional unit, and log `traditional: <unit> — <what it did on those paths>`.
- **A finding an apply disproves** (its result names an unknown object or attribute the finding assumed exists): drop the
  finding, undo that part in the next apply of the unit, log `not applied: <unit> <finding>, false premise (<the message>)`, and
  request no audit for it.
- **A defect fixed on one unit is fixed on every unit that has it.** The scan lists the known converter patterns in every unit;
  for any other defect, grep every dump for the pattern the finding quotes and put the other instances in the same fix.
- **Compare an edited unit with the converter's output.** Before the merge, after `dump-refresh`, run `t2r_tools ui-diff --after <dumps>/reactive
  --names <the units you changed>`: against the run's first dump of each unit (the converter's output) it lists, besides the lost texts,
  labels, icons and styles, the `structure` it lost: block instances, event / Postback wiring, input defaults, actions and variables, and a
  falling widget count. Restore each loss, or explain it in the change log (the unit, what, why). Reaching 0 validation errors
  by emptying a unit (a container block without its child block instances, an input without its default) is not a fix.
- Keep a running per-unit change log in `$R/changelog.md`. A security fix that takes away something the Traditional module did (data
  it sent to the browser, a value it took from the client, an action anyone could call) also gets
  `security-removed: <unit> — <behaviour removed> — <why>`: `migration/security-review.md` lists those lines (§ 9, "The run's documents").

### § 5-pre — Lookup before you mutate (🔴 trigger → tool; the manager's checklist)
Before you delete, rebind, change a shared object, reconstruct a data fetch or re-address an object, read
[`reference/manager-procedures.md`](manager-procedures.md) → "§ 5-pre" and make its one-call lookup (`getReferrers` before
every delete or rebind, `getDataExposure` before reconstructing a fetch). A finding that says "needs lookup: `<tool>(<args>)`": run it
and feed the result back before applying. Log each lookup (tool, target, result) in the change log.
- **Both read the live module, never the edit session's working copy:** look a target up before the iteration's first apply that
  touches it, and again after the merge (§ 7).

### § 5.0 — Keep vs. reconstruct vs. delete (decide autonomously — never ask)
- A call orphaned by a missing external producer: reconstruct the consumer the Reactive way, else quarantine the dead path and report
  "missing server dependency: redeploy X".
- An in-module converter artifact that cannot work in Reactive (client action called from server context, `Action == null` node, dead
  J2EE branch, dropped RichWidgets call): reconstruct it so the intent survives; remove only a true no-op node inside its unit: one whose effect you can say is not needed, because it does
  nothing or something else already carries it (the change log names what), judged node by node, never in a loop by name.
- Never delete a whole unit; `getReferrers` before deleting or repointing anything. Examples: [`reference/manager-procedures.md`](manager-procedures.md) → "§ 5.0".

### § 5.1 — Field-tested edit mechanics
The triggers in § 5 name the two files: `model-api-mechanics.md` before the first apply, `widget-recipes.md` before the first lambda that works on widgets or block instances, a probe included (the apply guard holds both until they are read).

### § 5.2 — Effort budget, channel choice & stuck detection (🔴 applies to every fix, any kind)
- Route order: (1) already in reach (copy or link model-to-model), (2) a lighter equivalent that keeps behaviour and look (say so in § 9),
  (3) bulk transfer through the lambda, last.
- **Stuck rule:** the same step failed 3 times, or near-identical calls stopped changing the state → stop, say in 1–2 sentences what fails
  and why, take the next route; none left → record it in § 9 and go on. It never ends the run. Never retry with cosmetic variations.
- Before a large lambda or an estimate that dwarfs the rest of the run, read [`reference/manager-procedures.md`](manager-procedures.md) → "§ 5.2".
- **One merge per batch, not per fix.** Every merge, publish and runtime pass costs the same whatever it carries, so each iteration
  applies a fix for **every** open fixable key (the ledger's newest entry, the analysts' open findings, the runtime pass's failures)
  before it merges: never a merge for one key while others it could fix wait. A key a fix cannot reach this iteration (it waits on a
  reference, or the fix needs a runtime measurement first) is the only one left out, with its reason in the change log.
- **Retry cap (attempt budget, checked in code):** a ledger key that stayed open through more fix attempts than its budget (2 for a
  visible difference from the Traditional app, 3 for any other key; never for a security key) is past it. A merge is an attempt at a key
  only when its work aimed at it: an apply whose lambda names the key or a unit the key names, or a solver or analyst finding that closes
  the key or is on that unit; a key carried open through merges spent on other fixes (a visual pass's style fixes) uses none. Past it: `ledger --append` and `resume-brief`
  (`pastAttemptBudget`) name it, the Stop hook and `end-run` no longer count it, and no further fix is tried. Log `left: <key> — <what was
  tried, and the last measurement or error>` once, and § 9 lists it under what is left. The user can set the visual budget
  (`"visualTolerance": {"attempts": n}` in `~/.t2r/runtime.json`). Before the second attempt at a key, change approach (a
  different route, a probe of why the first did not take), never the same edit with other values.
