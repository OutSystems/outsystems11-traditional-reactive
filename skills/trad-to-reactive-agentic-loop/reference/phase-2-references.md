# § 2 in full: refresh references, add dependencies, rewire the stand-ins

Read when SKILL.md's phase map reaches § 2 (after the baseline, before the validation read), and again before a later round adds a dependency. Section numbers are those of `SKILL.md`.

## § 2 — Refresh references
- The baseline (§ 1, or its logged fallback) exists first; the same steps run again when the user has added references (§ 1 step 6). **Refresh before the chain starts**: the refresh acts on the live module, and an open edit
  session's working copy (taken at the enumeration read) would keep the old references, so the merge would write them back and the publish would fail. On the Reactive module, in this order:
  1. log the references (`runQuery` `Root { References { Name } }`);
  2. `endOmlEditSession` (it drops the working copy: on the first pass no apply has run, so nothing is lost; on a re-run the saving
     applies since the last merge are redone in step 6);
  3. `refreshReferences` (`sessionToken` top-level, `eSpaceName` inside `input`; no `producers`, so every outdated reference is
     refreshed and references to producers that are gone are removed). It refuses while an edit session is open, which is why step 2
     comes first;
  4. `startOmlEditSession`: the next read (validation, then the bulk dump) takes a fresh copy of the refreshed module;
  5. query the references again and log which producers are broken or gone, and `refresh: edit session restarted`;
  6. when a saving apply ran since the last merge (a re-run: this section's rewiring apply and the fixes of the rounds so far), redo them
     on the fresh copy: `t2r_tools replay-plan` and its checks ([`reference/manager-procedures.md`](manager-procedures.md) →
     "Recovering lost work", case (a)), and validation must end where the change log says it was. Never merge to save them first: the
     merge gate refuses a merge before the round is audited, and every merge counts toward the cap.
  **Dependencies the module lacks** (Service Studio 11.55.101 or later: `searchDependencyElements` and `addDependency` are among the
  tools; otherwise skip this and `missing-refs` puts every reference in the startup question) are added in this window too, after step 3
  and before step 4 (`addDependency` refuses while an edit
  session is open): the stand-ins the converter left in the `ToBeFixed` flow (`getWebBlockNames`, descriptions `<Library> <flow>\<name>`)
  and the library elements the Traditional module uses that have a Reactive equivalent. The tools, the search order, what each stand-in
  maps to and how it is rewired are in [`reference/dependency-mappings.md`](dependency-mappings.md). A module the producer plan
  converts after this one is not searched for here (its Reactive module does not exist yet): the plan binds it later, by this same
  step, when it takes the module back (`reference/convert-producers-first.md`, "Going back"). Add only what a stand-in,
  an unknown action or a defect needs; log each as `dependency: <producer>.<element> added`, or `not added (permission not granted)` (goes in § 9, never worked
  around), or, when the search found nothing, `dependency: <element> not found (searched <modules>)` (`missing-refs` reads this line:
  such a stand-in is not a reference for the user to add). A later round that finds another missing element does not merge for it: it
  logs `dependency: <producer>.<element> needed` and keeps working with the stand-in, because a merge before the round is audited is
  refused and every merge counts toward the cap. After the round's § 6 merge and § 7 publish it runs `endOmlEditSession`, adds the
  dependency and runs `startOmlEditSession`; the next round's § 5 apply rewires it.
  **Rewire the stand-ins before the survey.** Once the session is restarted (step 4) and before § 3 reads validation, rewire every
  `ToBeFixed` stand-in and every `Action == null` node whose replacement the added dependencies provide, in one full-lambda apply
  ([`reference/dependency-mappings.md`](dependency-mappings.md)): the converter's errors come mostly from them, so § 3's
  validation, the dumps and every analyst then see the module without them, and no solver is sent at an error the replacement clears.
  The guard makes this first apply wait until `reference/model-api-mechanics.md` is read, and, because it deletes the replaced stand-ins,
  until `reference/manager-procedures.md` is read. A lambda that works on widgets or block instances (a probe included)
  waits until `reference/widget-recipes.md` is read: read it before the first one, usually the rebuild of a block with unresolved
  `ToBeFixed\…` instances (§ 5.0).
  Callers: `getReferrers` on each stand-in; `Action == null` nodes: one throw-probe. That apply also deletes each replaced block and the
  `ToBeFixed` flow when nothing is left in it (manager-procedures.md → "The ToBeFixed UIFlow" rule 3). It needs no survey: the baseline
  (§ 1 step 5) already exists, no merge happens here (§ 6 merges once), and the security audit of § 4 reads dumps taken after it, so the
  change is audited like any other. Log `rewired: <stand-in> → <element>` for each.
  **Order matters:** rewire here, before § 3 item 1 reads validation, not after the survey. A stand-in left in place reaches every
  later step (validation, the dumps, the error groups, the analysts) and has to be read again once it is rewired. `missing-refs`
  (§ 3 item 1) lists a stand-in whose element this section added but did not rewire under `addedNotRewired`, never in the question to
  the user: rewire it at once, then `dump-refresh` and `error-groups` again.
  Each gone producer goes in the change log and § 9 as "missing server dependency: redeploy X"; its dangling calls (`Action == null`
  nodes) are handled in § 5.0.
- Note `hasErrors` / `hasWarnings`; re-baseline validation in § 3. Do not read validation before the refresh: § 3 item 1 reads it
  once, after it (a read before it returns the same list a second time). Resolve refresh errors that block reads before the fan-out.
