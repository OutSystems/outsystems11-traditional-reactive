# Manager procedures read on demand

Moved out of `SKILL.md` so the manager's context carries them only when needed. Section numbers (§ n) refer to `SKILL.md`. The rules that must never be skipped stay in `SKILL.md`; this file holds the procedure and the examples.

## § 3.5 — Scaling to large modules (error-first · sharded waves · disk-backed state)
A large converted module overflows context if § 3 reads every unit both-sides up front. Don't. Scale the run
with four moves — **without ever weakening the security invariant** (§ 4 / § 5.9):

1. **Module map, not a unit sweep (Phase 0).** Build a compact, **on-disk** map from cheap facets instead of
   reading every unit: the **validation ledger** (§ 3.1, grouped — see Phase 1), the **enumeration** (§ 3.2),
   `runQuery` facets for the logic/data/reference graph — `Root { ServerActions { Name } }`,
   `{ ClientActions { Name } }`, `{ Entities { … } }`, `{ References { Name } }` (all verified working) — and
   **`getDataExposure(eSpaceName)`** for the data-exposure facet, once as is and once with `includeServerSide:true` (the default
   leaves out the aggregates and SQL queries inside server actions, whose outputs a client action can send to the browser): every
   aggregate/SQL query/data action/client/session variable, grouped by entity, each source carrying a `key`
   for direct follow-up. This is the whole-module, no-unit-dump facet the security pass below relies on.
   **Not available via ModelQL** on the current build: the UI graph (`Root { Screens }` does **not** resolve)
   — so screens/blocks are still enumerated with `getScreenNames` / `getWebBlockNames` and read **lazily**
   (move 3) for whatever `getDataExposure` doesn't cover (see the security callout below).

2. **Error-first, grouped by root cause (Phase 1) — do FIRST.** `t2r_tools error-groups` reads the validation ledger
   (`<run>/validation.json`) and groups the errors by what each one cannot resolve and by the screens and
   blocks its fix touches, never by message text: two "Unknown action" errors on different screens are two causes, and an
   expression that reads a dangling node's output belongs to that node's error. The groups go to the Logic analyst in its packet
   (`errorGroups`), one design per group, each known pattern's recipe ([`reference/defect-categories.md`](defect-categories.md))
   across all its instances; with many groups that need judgement, `error-groups` turns the solver flow on and each group goes
   to a solver instead. Either way the manager applies the fixes by reference, which collapses the error count before any later
   step reasons over the module.

3. **Lazy, targeted unit reads (refines § 3.3).** Pull a full BOTH-sides dump only for a unit that (a) the
   validation ledger flags, (b) the long tail needs, or (c) the mandatory security / UI-fidelity coverage
   requires (below). Never the whole module up front.

4. **Sharded analyst waves (refines § 4) + disk-backed state.** For a module too big to fan out in one pass,
   shard by **UIFlow / feature** and run the § 4 analyst set **per shard in sequential waves**, bounded per
   wave. The manager keeps only the **disk-backed ledger + change log + module map** between waves (pointers +
   a compact summary in context; re-read slices on demand) — this is what keeps the *long-lived manager*
   context flat regardless of module size, and makes a too-big run **resumable** (checkpoint by reporting a
   plan; in the next session start § 1 with `reset-run --resume --module-key <key>`, which keeps the disk state and the spent-merge count; at a segment's cap see SKILL.md § 0.5 (automatic segment, follow-up); only at the lifetime ceiling a user-approved `reset-run --new-run` continues).

5. **Prune verbose tool output the moment you've read it (context hygiene).** The dominant token cost on a
   run is **not** new reasoning — it is re-reading accumulated context every turn from prompt cache, most of
   it large `validationOutput` dumps returned after *every* `applyModelApiCode` plus full screen/block dumps
   left sitting in context. Don't let raw dumps linger: after each apply keep only the **delta** — the
   `error` line(s) for the units in play plus a warning **count-by-pattern** — and drop the full
   `validationOutput` blob (`t2r_tools apply-summary <file> --baseline …/validation.json` prints exactly that for a result the host saved to a file); after a large `getScreen` / `getWebBlock`, extract the specific node/expression
   you needed (spill to disk and slice for oversized units — § 5.1) and drop the rest. Carry compact
   summaries + disk pointers, never the verbose bodies — this is the single biggest lever on run cost.

> **🔴 Security is NOT error-gated — the one thing sharding / error-first must never do is skip it.** The error
> track is opportunistic; **Security is never error-gated** (§ 4, § 5.9): the converter's output is checked by the deterministic scan, the leak-check and the exposure reads. A
> client-facing over-fetch (`User.Password` shipped to the browser) is validation-clean, so it will **never**
> appear in the error ledger. **`getDataExposure`** (Phase 0, above) closes this specific gap cheaply and
> whole-module, no unit dump needed: call it once with `includeSources:false` for the compact
> `distinctAttributes` list and scan it for anything sensitive; for a hit, the full result (`includeSources`
> defaults to `true`) gives the exact source (owner/kind/name) and its `key` to go straight to the offending
> aggregate/data-action/variable.
>
> **Also call it once with `includeServerSide: true`** (it defaults to `false`, client-facing sources only) —
> this is the cheap, whole-module way to inventory **Session Variables and server-only aggregates**, which the
> default call never sees at all (they're `isClientFacing: false` by design). This is not a cosmetic extra
> pass: it directly serves the Security analyst's own checklist item — a Session Variable carrying an L2/L3
> value (token, role flag, PII) is exactly what this surfaces, before chasing it further with `getReferrers` to
> confirm whether anything client-facing reads it. Pair this with the raw `sessionVariables` list already in
> the analyst's context packet (names/types only) — `getDataExposure(includeServerSide:true)` is what shows
> what those variables (and any server-only aggregate) actually expose.
>
> **This covers attribute-level over-fetch only — it does NOT cover the rest
> of the security checklist** (`Session.*` client-side, `ClientVariable` L2/L3 storage,
> `CheckRole()`/`User_Login` placement, Anonymous defaults, CSP): those still require reading the unit itself,
> so the analyst reads each unit the scan flags and each unit a fix changed (shard into waves if needed, but do **not** drop units from it
> to save context). Error-first *supplements* the security track; it never replaces it.

> **Silent runtime defects are NOT error-gated either.** A handful of known defect shapes compile clean,
> validate clean, and never appear in the error ledger — they only fail when the app runs
> ([reference/defect-categories.md](defect-categories.md) § "Silent runtime defects"). Check for
> them proactively during this survey, same as the `getDataExposure` sweep above: every `ISQLNode`'s output
> column order/types against its bound structure, and every `UnescapedExpression`/`AnonymousUnescapedExpr*`
> block instance for a multi-word `styleClasses` argument. Both are cheap, whole-module, `runQuery`/grep-based
> checks — do not wait for § 8 runtime testing to find what a two-minute proactive scan would have caught.

## § 5-pre — Lookup before you mutate
Reach for the dedicated read tool **at the moment of the trigger**, not after a failed apply. Each row is a
deterministic one-call answer that the alternatives (re-reading dumps, a hand-rolled `GetAllDescendantsOfType`
scan, a diagnostic `throw`-lambda, trial-and-error names) answer more slowly, more expensively, and with more
retry risk.

| Trigger (you are about to…) | Call first | Why |
|---|---|---|
| **Delete** an aggregate / data action / widget / node / variable / argument / attribute **inside a unit** (never a whole unit: see "Never delete a unit" below) | `getReferrers(eSpaceName, name, type)` | Empty result = nothing else points at it, so removing it from inside the unit is safe. Non-empty = rebind or fix every referrer in the **same** apply. An empty result for a **unit** (screen, block, action, entity, role, site property, resource, theme) is **not** permission to delete it |
| **Rebind / rename / repoint** something (e.g. expression → new data action, new server action replacing an old one) | `getReferrers` on the **old** object before the apply, and again after the merge (it reads the live module: SKILL.md § 7) | Finds every consumer to repoint; the post-check proves nothing still targets the old object |
| **Change a shared/reusable object** (shared action, block, structure, client/session variable) | `getReferrers` | Lists the call sites that inherit the change (propagate the fix to each) |
| **Reconstruct or add any data fetch / expression / client-server split** (the § 5.9 over-fetch trap) | `getDataExposure` → inspect `byEntity` (add `includeServerSide:true` if the fetch is inside a server action whose output reaches the client) | Shows which attributes (Password, tokens, PII) a source ships; `includeSources:false` is the compact whole-module attribute list. It reads the live module: the new fetch shows only after the merge (SKILL.md § 7) |
| **Re-address a specific object** you already located (a referrer's `compoundKey`, a validation message's `ownerKey`) | `getReferrers` with `type:"compoundKey"`, `getObjectByCompoundKey` (reads the working copy), or a read-only lambda on a host without it ("method not found") | Resolves the exact object (incl. a renumbered same-type instance like `Popup_Editor3`/`4`) — no name-guessing, no `Sequence contains no matching element` |
| **Search/inspect the model** (find expressions containing X, list a unit's nodes/widgets, read a property such as a `CustomStyle`) | `runQuery`, or the `get*` read for that unit | Cheap read. See the rule below |

> **Prefer the dedicated tool when one answers the question exactly.** A read-only lambda (ending in
> `throw new Exception(<dump>)`; the run log ignores it, so it does not make a Security audit stale) is still fine for properties or queries no read tool exposes (e.g. a
> widget's `CustomStyle`/`ExtendedProperties`, or a computed check across several objects). The one case to
> avoid is hand-rolling a `GetAllDescendantsOfType<T>().Where(...)` sweep to answer "what else uses X" — that
> is `getReferrers`.
>
> **Analysts can't call MCP**, so when an analyst's finding hinges on a usage/exposure/identity question it
> can't answer from the dump, it should return it as a **"needs lookup: `<tool>(<args>)`"** item — the manager
> runs the call and feeds the result back before applying that fix.

## Never delete a unit just because nothing uses it
**A unit is any top-level object of the module:** a screen, block, server / client / service action, entity, structure, role,
site property, resource (image, script, font), theme, folder or flow. **Unused is not a reason to delete one.** Neither is "the new
design replaces it", a validation `Unused action` / `Unused element` warning, or an analyst proposing its removal. The manager cannot know
whether the developer wants it later, and a delete that is merged and published is not easy to take back. (Rule stated in `SKILL.md`; this is the working form.)

- **Leave it in place and report it.** Put it in § 9 under **"Unused units left in place"**: name, kind, and why nothing uses it any more.
  If leaving it as it is would break the compile or a security rule, **rewire, neutralise or harden it** (re-point its callers, remove its
  client-callable surface, fix what the audit found) without deleting the unit.
- **What may be removed is smaller than a unit:** a node, widget, variable, local, input/output parameter or argument *inside* a unit that is broken
  or is the converter's debris and that is rewired in the same apply (a dead J2EE branch, a dropped-widget wrapper, a placeholder node, an
  argument for a parameter that no longer exists, a widget being replaced, a node with `Action == null` whose effect you can name as not
  needed: it does nothing, or something else already carries it, and the change log says what). Run `getReferrers` first. Each node is
  judged on its own, never removed in a loop by name.
- **What stays inside a unit even when validation calls it unused:** the converter's `PostbackHandler` screen actions, the `IsLoadingScreen` local variable and
  the Postback handler wiring on the block instances that use them. They are warnings only, they are the converter's own pattern, and removing them
  across many blocks gains nothing. Remove one only when it causes an error, or the Traditional unit has no such handler and the change log says why.
- **Converter leftovers are the first exception** (next section): deleted only through `gen-leftovers`, never by a hand-written lambda. The second is a `ToBeFixed` stand-in this run replaced ("The ToBeFixed UIFlow", rule 3).
- **Deleting any other whole unit needs the user's explicit instruction in their request** (for example "delete <Entity>_Edit"). Unattended mode
  is not that instruction, and nothing else in this skill, no analyst finding and no validation message is either. Any step below or in another
  reference file that says "delete the screen / action / block / mock" means: keep the unit and report it, except a converter leftover,
  which `gen-leftovers` deletes ("Converter leftovers", below).
- **A replacement does not make the old unit disposable.** If a new unit supersedes an old one (for example a Traditional screen that was an upload
  endpoint), keep the old unit, make it safe (no security finding, no broken flow), say in its description that it is superseded, and list it in § 9.
- **A restore request from the user is followed as asked.** If the user says a deleted unit must come back, restore it under its original name (from the baseline
  copy, the dump or the Traditional module), fix what the audits found in it instead of reinstating the defect, and do not re-delete anything else.

### Changing an action's signature
A different list of inputs or outputs is an **edit of the action**, not a new design that replaces it. Building a second action
(`<Owner>_<Action>2Srv` beside `<Owner>_<Action>Srv`) and neutralising the old one in an apply of its own behind a
literal `False` costs an extra apply and an extra audit, for a unit nothing calls.

1. `getReferrers` on the action: who calls it, in this module and in others.
2. **Edit it in place.** Add the new inputs, retype or remove the obsolete ones (a parameter is inside the unit: the section above allows it),
   and rewire **every** caller in the **same** apply (its arguments, and the variables that receive its outputs). Log `signature changed:
   <action> — callers <list>`.
3. A **replacement unit** is for the case where it cannot be done in place: another module consumes the action (`Public = Yes`), or the callers
   cannot all be rewired together. Name it for what it does, say in the old unit's description that it is superseded, and then leave the old
   unit alone: once no screen action calls a server action nothing can reach it from the client (security-tampering.md, rule 3), so it needs
   no neutralising edit and no audit of its own. List it in § 9 under "Unused units left in place".
4. A check that a row belongs to the user is an aggregate filtered by the row's id and its parent key and an `If` on `Empty`, not a
   `ForEach` over the whole list (`MaxRecords=100000`) that compares every row.

## Converter leftovers
The converter makes units the Traditional module never had, and many end up unused, each drawing a warning: client mocks of server
functions (`TODO: Mock of server function …`) once their callers read the real server logic, client copies of server actions, and a
`GetAll<Entity>` server function per static entity. `t2r_tools gen-leftovers` deletes those, and only those:
- **Which:** a private client action flagged `UnusedUserAction` that holds the mock comment or shares its name with a server action; a
  private, one-aggregate `GetAll<Entity>` server function flagged `UnusedUserAction` whose name the Traditional module does not have
  (`traditional.json`). Never a server action the Traditional module has, used or not; never a unit this run created; never an
  `<Owner>_<Action>Srv` (that is lost wiring: `defect-categories.md` → "Lost trigger"); never a mock whose name the Traditional module
  uses (a widget argument, a call: the conversion dropped that use, `defect-categories.md` → "Dropped use"; it stays until the use is
  restored); never a block event or a client variable.
- **Unused by what:** the `UnusedUserAction` warnings of the newest validation of the working copy, which every apply result carries
  (one result lists them all; `getReferrers` reads the live module and misses the unmerged applies).
- **How:** before every merge, after the iteration's other applies, run `gen-leftovers`, apply its probe (read-only: it deletes in
  memory and throws the list), check the result has no new validation error, then `gen-leftovers --apply` and apply that. Nothing to
  delete (exit 1) is fine. The lambda
  checks each unit again before deleting it. The apply guard refuses the apply without a probe of the same names since the last saving
  apply, or with a server name the Traditional module has; the merge gate counts it as changing no unit. `render-report` lists what
  was deleted in § 9. Its deletions need no `getReferrers` of yours, before or after the merge: the `UnusedUserAction` warning is the
  lookup, and after the merge the unit is gone, so a lookup fails with "not found" (the pre-merge checklist's lookup covers what you
  delete yourself).
- **What it also tells you:** `stillReferencedStandIns`, converter mocks something still calls. Each is a caller the repointing missed
  (an extended property, an argument, a condition: `getReferrers` on the mock after the merge lists them), unless the change log says
  why it stays (a producer the user must add).

## § 5.0 — Keep vs. reconstruct vs. delete
Two different things get called "broken"; they have **opposite** dispositions, and the manager picks the
right one **by itself** — this is never a question for the user. ("Delete" in this section always means a node or branch **inside** a unit,
never the unit itself: see the section above.)

- **A call orphaned by a missing external producer** — the § 2 refresh removes references to producer modules
  not on the server, leaving the calls that dangled off them as `Action == null` / dangling nodes. **Do NOT
  just delete these to clean up errors** — that hides a real deployment gap and can strip intended
  functionality. Where the feature is real, **reconstruct the consumer the Reactive way and route around the
  producer**; where it genuinely cannot be resolved, **quarantine** the dead path (exclude it from the
  compile-clean gate and skip it in runtime testing) and **surface it loudly in the § 9 report** as "missing
  server dependency — redeploy X." Delete outright only a **provably dead node or branch inside a unit** that nothing uses; never the unit.

- **An in-module converter artifact that is a hard error and cannot work in Reactive** — a client action
  called from server context, an `Action == null` execute node, a
  dead J2EE/env branch, a dropped RichWidgets call. This is **the conversion's own unfinished work, not a
  missing dependency**, so resolving it is exactly this skill's job. **Prefer to RECONSTRUCT it the Reactive
  way so the intent survives** (e.g. a client action called from a server action → move the call to the *client*
  caller; for a server-side feedback-message call left with `Action = null`, follow
  [reference/rules/topics/conversion-residuals.md](rules/topics/conversion-residuals.md) and bind the null node instead). **Remove the node only when there is genuinely no intent
  to preserve** (a true no-op), and never the unit that holds it. Reconstructing or removing such an artifact is **not** "hiding a dependency"
  — the don't-blindly-delete rule above is about *producer-orphaned calls*, not converter debris.

**The test:** does the broken thing point at a **missing external producer** → reconstruct/route-around (else
quarantine + report); or an **in-module converter artifact / client-server-split** → reconstruct (else
remove the no-op node). Apply it and move on —
**never stop to ask which case it is, whether to delete, or how to reconstruct.**

**Before deleting or repointing anything, check `getReferrers` — don't guess.** A safe-delete decision here
is exactly "what else points at this object," and that's a single deterministic lookup
(`getReferrers(eSpaceName, name, type)`), not something to work out by re-reading dumps, a manual
`GetAllDescendantsOfType<T>()` scan, or trial-and-error. Reach for it whenever you're about to: delete a
widget/node/action and need to confirm nothing else still calls it; repoint a reference after a delete and
aren't sure which *other* object(s) still target the old one; resolve which instance of a same-type object
(e.g. a renumbered `Popup_Editor3` vs `Popup_Editor4` after a sibling was deleted — instance names shift) is
the one actually wired to what you're fixing; or propagate a fix to every caller of a reusable action. This
applies generally, not only to the delete-safety case above.

`name` is the object's own name, as `getActionNames` or the dump prints it: `Item_Tag`, never a folder path such as
`ToBeFixed/Item_Tag` (folders are not part of a name, and that lookup fails). A nested target alone is a path, and only through its
owner: `Entity.Attribute`, or `<Owner>/<Name>` with the nested type (`aggregate`, `dataAction`, `variable`, `screenAction`). Look an
object up before you delete it, never after: once a merge removed it (you, or `gen-leftovers --apply`), `getReferrers` answers "not
found".

## § 5.2 — Effort budget, channel choice & stuck detection
A fix can be correct in principle and still be a bad use of the run because the only available *channel* for it
is slow, lossy or fragile. Decide that **before** starting, not after the tenth failed call.

- **Know the channel's limits up front.** The mutation channel is a sandboxed lambda: it cannot read files or
  reach the network, only the Model API is callable, and everything it receives has to pass through the
  conversation (size per call, transcription accuracy, context cost). Anything that needs bulk, binary or
  highly repetitive content to be moved *into* the model is the expensive case — treat it as one.
- **Pick the cheapest route that preserves intent, in this order:**
  1. **Already in reach inside the model/environment** — an object in the Traditional source, a reference, a
     producer, or another module that already holds it. Copy/link it model-to-model within the lambda rather
     than re-transmitting it.
  2. **A lighter equivalent** — a platform-provided or shared asset, a reference instead of a copy, or a
     smaller substitute that satisfies the same requirement. Accept it only if behaviour/appearance is
     preserved; say so in the report.
  3. **Bulk transfer through the lambda** — last resort. Design it so an error costs one unit, not the whole
     transfer: small units, an integrity check per unit, self-reported progress, resume-from-last-verified,
     copy **verbatim from the most recent output** (never from memory or by retyping), and keep the progress
     marker somewhere that survives a context reset.
- **Estimate before you commit.** Roughly count (units × size per call) and compare with the value of the
  fix. If it is large relative to the rest of the run, write the estimate in the change log and go on:
  the skill never waits for an answer (SKILL.md § 0.5), and § 9 lists the estimate and what it cost. The
  size of a module (or of one step) is never a reason to stop.
- **Probe, don't guess.** Constraints you can verify with one tiny call (allowed APIs, exact property and
  parameter names, required arguments, schema fields) are verified with a minimal probe *before* writing the
  large lambda. A big lambda that fails on a naming or schema detail wastes the whole payload.
- **Stuck detection (hard rule).** If the same step has failed **3 times**, or you have made a long run of
  near-identical calls without the visible state changing, **stop and reassess**: state in one or two
  sentences what is failing and why, then change method (back to the list above) or escalate to § 9. Never
  repeat a failing approach with cosmetic variations.
- **Keep the user informed.** On any long-running step, post a short status at natural milestones (what is
  done, what remains, roughly how long) and immediately when you change plan. Silence over a long sequence of
  tool calls reads as being stuck even when progress is being made.
- **Report workarounds.** If a limitation of the channel forced an expensive or degraded workaround, record
  it in § 9 (what failed, what it cost).

## Recovering lost work
The run's applies live in Service Studio's edit session until the merge, and a merge stays unsaved in Service Studio until a
publish. When Service Studio restarts or crashes, the module reopens without the unmerged applies (or the edit session is gone), and
without the unpublished merges too when Service Studio closed. Converting again makes a different module with another key, so a
later merge would overwrite the whole module: never convert again, recover the same module. `run_log` logs every publish to
`<run>/publishes.log`, so the tools know what the environment already holds. First, in every case: a new session token if Service
Studio restarted; `run_control reset-run --resume --module-key <key>` in a new agent session when the old one is gone; reopen or
re-create the Traditional comparison base (a clone of a system module is cloned again; it gets a new key, so log it). Then the first
case that fits:
- **(a) The module is still open in Service Studio and only the edit session is gone:** start a new edit session and run
   `t2r_tools replay-plan`: the saving applies since the last merge, in order, each saved to `gen/` as a marker (reads and failed
   applies left out, `unverified` ones to check against the change log first; `startFrom: "merged"`).
- **(b) Otherwise reopen the module from the environment** with the MCP `openModule` (it holds the last published version, same key),
   start a new edit session and run `t2r_tools replay-plan --since-publish`: the saving applies after the last publish in
   `publishes.log`. Never published: every saving apply, as the environment holds the converter's output.
- **(c) Only when the module cannot be reopened from the environment at all** (it is not there): nothing in the MCP opens a file, so the
   run stops (a listed stop, SKILL.md § 0.5) with "paused: lost work — open <run>/checkpoint/latest.oml (or baseline/) in Service
   Studio, then type continue". `checkpoint/latest.oml` is the module as the newest saving apply left it (`run_log` copies it after
   every saving apply; `checkpoint/latest.json` names the apply); `baseline/<module>-baseline.oml` is the converter's output. The user
   copies one elsewhere first, so the run's copy stays as it is. Their next prompt is a follow-up (SKILL.md § 0.5): from a checkpoint, replay
   only the steps of `replay-plan` after its apply; from `baseline/`, `replay-plan --from-baseline` (every saving apply onto it).

`--batch N` joins N applies into one lambda (fewer calls; a join that does not compile goes back to `--batch 1`). Apply the steps in
order. In every case validation must then end where the change log says it was before the loss; then go on from where the run was.
Log `unattended: recovered (<a, b or c>, <what was replayed>) after <restart | crash>`.

## The ToBeFixed UIFlow
The conversion command parks artifacts it **cannot yet migrate itself** into a `ToBeFixed` flow — placeholder
screens/blocks for legacy RichWidgets and layouts (e.g. `RichWidgets_Popup_Upload`,
`RichWidgets_ApplicationSwitcher`, `RichWidgets_Input_SetFocus`, `RichWidgets_RemovePopups`,
`Layouts_Layout_London`, `LayoutsOther_Layout_Email`). What those units do is the **conversion command's**
open work, **not this skill's**, so two rules apply, and they do not conflict:

1. **Runtime behaviour is left alone.** Do not convert, repair, complete or re-implement a `ToBeFixed` unit,
   and do not change what the module does at runtime to make one work. Warnings and infos whose owner path is
   under `ToBeFixed` are expected scaffolding, not defects. What you DO fix is a **real** unit that *depends*
   on a dropped `ToBeFixed` artifact (e.g. a screen calling `Popup_Upload_GetFile`): rebuild that dependency
   the Reactive way (e.g. an inline `Upload` widget) and route around the placeholder. If your workaround
   leaves a `ToBeFixed` block orphaned, that's **advisory dead payload** for the § 9 report — not something
   to chase. A stand-in this run **replaced** with its real equivalent is not orphaned payload: rule 3.
2. **A validation `Error` under `ToBeFixed` is fixed.** An error stops the module from publishing wherever it
   sits, so one whose owner path is under `ToBeFixed` goes into the same iteration's fixes as any other error
   and is cleared before the § 6 merge. Make the smallest edit that clears it and changes no runtime
   behaviour: correct the broken reference, type or default (for example an input parameter typed as an
   identifier of a type that does not exist: give it the type that does exist, or `Text` / `Integer` /
   `Long Integer` when nothing uses the parameter). **Never delete the unit**, even when nothing uses it: if no smaller edit clears the
   error, report it at the top of § 9 as a blocker that needs the user's decision (name the unit and what deleting it would remove).
   Never add logic and never wire a caller to it. Write each such edit
   in the change log and under "Blockers resolved autonomously" in § 9. If a publish has already succeeded
   with the error still open, leave it and say so.
3. **A replaced stand-in is deleted, and the flow when it is empty.** This is done in § 2, before the survey, not after the analysts.
   When the dependency step (`reference/dependency-mappings.md`) rewires every caller of a `ToBeFixed` block to its real Reactive equivalent, delete that block in the apply that rewires the last
   caller, after `getReferrers` shows no other referrer (a caller you could not rewire keeps the block). Then, in the same apply,
   delete the `ToBeFixed` flow when no unit is left in it (`eSpace.MobileFlows.Named("ToBeFixed").Nodes` empty). A stand-in that no run
   step replaced is not touched, and neither is a flow that still holds one. Log each deleted block and flow as
   `unattended: deleted <block or flow> (replaced by <producer>.<element>)`, so § 9 lists it under "Decisions taken for you". This is the second exception to "Never delete a unit just because nothing uses it".
