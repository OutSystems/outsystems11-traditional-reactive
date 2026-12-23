# § 6 and § 7 in full: merge and publish

Read before the first merge. Section numbers are those of `SKILL.md`.

## § 6 — Merge (single merge per iteration; Service Studio may auto-accept or ask the user)
- After every § 5 edit of the iteration is applied, re-validated and audited (§ 5.9): run `t2r_tools gate-check`, then **`omlMerge` once**
  with the **latest** `mutatedOmlPath` (its only inputs are `eSpaceName` and `mutatedOmlPath`). It blocks until it returns `{ merged, message }`.
- If Service Studio asks the user to accept, wait for the call. `merged: false` because the user rejected or closed it: do not merge
  again; end the loop with "merge not accepted by the user" at the top of § 9. A timeout: retry once; a second timeout is reported the same way.
- **Exactly one merge per iteration**; never merge partial progress. A checkpoint is a reported plan (what is fixed, what remains), never
  an extra partial merge. Apply **all** the iteration's fixes (every open defect you can fix now) before it: a merge spent on one small fix
  is a merge the cap no longer has. Before applying a CSS fix, inject it into the live published page in a Playwright session (yours
  or the tester's) and check the rendered result; apply only CSS that takes.
- The merge counts toward the cap of five once the gate lets it through. When it blocks, fix the named cause (Security analyst, history
  entry) or stop at a bound; never work around it, edit its files or hand-write a return. An unfixable block ends the run (§ 8.5, § 9);
  a refusal marked `work left` is never one (§ 5.9).
- **References, before merge 1:** the change log has `refresh: edit session restarted` (§ 2), and `runQuery`
  `Root { References { Name } }` on the Reactive module (it reads the working copy) lists the producers logged after the refresh.
  A missing or extra producer means the working copy predates the refresh: do not merge; `omlReset`, start a new edit session
  and re-apply. (Names only: a stale version of the same producer shows only in Service Studio's Manage Dependencies, which is
  why the § 2 restart is the fix and this is the check.)
- **Pre-merge checklist (yours; § 9 reports it). Do not call `omlMerge` until all four hold:** (1) every deleted or rebound object has a
  logged `getReferrers` from before the first apply that touched it (unused, or every referrer handled), and `getValidationMessages` on
  the working copy shows no dangling-target or undefined-name error for the units involved. That is the after-check before the merge;
  `getReferrers` runs again after it for a rebound object only (a deleted one no longer exists: the lookup fails). It takes
  nested targets too (`attribute`, `aggregate`, `dataAction`, `variable`, `event`, `screenAction`) and a `compoundKey`; for a widget,
  node or argument, the before lookup is the unit's dump. A removal with no logged lookup: run it now; log which one you used. Run this
  checklist before **every** merge, not only the first; (2) the leak sweep is current (`leak-check.json` newer than the last apply that
  changed a unit, § 5.9). When every apply since the last merge changes no unit (after merge 1; `changed-units` lists no unit and no
  `reviewApplies`), skip (2), `dump-refresh`, `leak-check` and the Security call: the gate asks for none of them; (3) no whole unit was deleted unless the user's request named it or it went through `gen-leftovers` (otherwise put it back before merging and list it in § 9). Before every merge, after the iteration's other applies, run `gen-leftovers` (its probe, then `--apply`) and follow up its `stillReferencedStandIns` (manager-procedures.md → "Converter leftovers");
  (4) `t2r_tools gen-node-check` (one read-only call, every action of the module, or `--names` for the units you changed) reports
  no overlapping pair in a flow you changed; a pair it lists there is fixed by making room as § 5 says, then checked again;
  (5) `selector-check` and `script-risks` ran after the last apply that changed a unit, and what they report is fixed or explained
  (§ 3 item 6; the gate checks that they ran).
- **Act on the result:** `merged: true` → § 7. "Service Studio is busy …" → nothing merged; retry when idle. "Theme Icon Library is not
  supported" → set the theme `IconLibrary` back to `null`, `omlReset`, re-apply, merge (model-api-mechanics.md, "Theme Icon Library
  quirk"). Anything else → re-read validation, fix in a new § 5 pass, merge again.
- Always merge the latest snapshot: the merge takes the snapshot side wholesale, so an older path silently drops later edits.

---

## § 7 — Publish (compilation gate)
- `omlPublish` compiles the **live** module: only after `merged: true`. Pass `sessionToken` as a top-level argument, as on every call. It does **not** end the module's edit
  session (neither does a merge): the next apply goes on in the same session, with no `startOmlEditSession` (one now fails with
  "already started").
- **After every merge, before the publish: the checks that read the live module.** `getDataExposure` and `getReferrers` read the
  module open in Service Studio, which `omlMerge` writes into, never the edit session's working copy: before a merge they show the
  module as the last merge left it, without the iteration's applies. So look a target up with `getReferrers` before the iteration's
  first apply that touches it; for one an earlier unmerged apply already changed, read the working copy instead (the unit's dump,
  `getValidationMessages`). After the merge, the first reads that see the iteration's changes, run `getDataExposure` once, with
  `includeSources:false`, and `includeServerSide:true` for merge 1 and whenever the iteration changed a server action (`changed-units`
  lists one: the default leaves out the aggregates and SQL queries inside server actions, yet a server action that a client action
  calls sends its outputs to the browser); otherwise the client-side read is enough (it is several times smaller, and `leak-check`
  covers what server actions return). Compare it with the previous read, and run `getReferrers` again on every object
  this iteration rebound (nothing may still target the old one). Not on an object the merge deleted (one you removed, or a leftover
  `gen-leftovers --apply` removed): it no longer exists, so the lookup fails with "not found" and proves nothing. For a deleted object
  the after-check is the `getValidationMessages` of checklist item (1): no dangling target, no undefined name. The § 3 `getDataExposure` read is the one that runs before a
  merge: nothing is merged then, so the live module is the converter's output. The gate refuses `omlPublish` without a
  `getDataExposure` read made after the last merge. A new sensitive attribute, a wider selection or a leftover
  referrer: do not publish; fix it in § 5, have the fix audited, and merge again (that merge counts toward the cap).
- `status: "blocked"` → the "automatic merge and publish" permission is not granted in Service Studio's MCP Server dialog. Nothing
  was published, no fix applies and nothing after it can be tested: do not retry. The run stops (a listed stop, § 0.5 "What ends a
  run") with "publish blocked: allow automatic merge and publish in the MCP Server dialog, or publish from Service Studio" at the top
  of § 9 (runtime testing not done), and goes on to § 8.5; a request the user types afterwards is a follow-up that publishes again.
- `status: "success"` → `served-check --url <app-url> --applies <the applies since the last publish>` (or `--expect <file>` naming the
  CSS / JavaScript strings), before any runtime pass. Exit 1: the change is not served; never merge the same edit again: CSS that is
  not served goes into the next `T2RStyles` block (`gen-css --layout`, a new file), and a JavaScript
  node whose new content is not served is replaced, not edited ([model-api-mechanics.md](model-api-mechanics.md), "Edits the
  published build does not show"). A publish that runs long: send a background `served-check … --wait 1800 --interval 60` with it and
  go on to § 8 as soon as it exits 0. Then § 8. `Upload Skipped` → the edits were not merged: merge, publish again. Generic `Internal Error` or `Object not found:
  NodesNotShownInESpaceTree…` with clean TrueChange → a disabled node: delete it and rewire (§ 5.0), merge, publish.
- Other failures: read the `messages` (each names the unit and rule). Still generic → (1) `getValidationMessages` on the live module,
  (2) the whole-module static checks in [defect-categories.md](defect-categories.md) → "Publish-only defects", (3) what
  changed since the last good publish (`changed-units`, change log). Fix in § 5 with the "Fixable blockers" ladder, re-merge, re-publish.
