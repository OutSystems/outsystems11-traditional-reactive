# § 8 in full: the loop rules around the runtime test

Read with `runtime-pass.md` before the first runtime pass. Section numbers are those of `SKILL.md`.

## § 8 — End agent: runtime testing
**Read [`reference/runtime-pass.md`](runtime-pass.md) before the first pass, and again before a pass that follows a
compaction**: data mode, test account, scratch dir, scope of each pass, the tester brief, `check-runtime`, the sensitive-key probe, the
paired visual capture and block libraries; the tester's own method is in [`reference/runtime-testing.md`](runtime-testing.md). In short: one tester call per pass, every screen on the first pass and `runtime-scope`
after it; `check-runtime` after every pass, never skipped; the verdict is the script's. A measured size, gap or edge difference counts
only beyond the tolerance, and a visible defect the side-by-side image shows always counts (`reference/ui-fidelity.md` → "Tolerance").
Every tester call carries one `T2R-PASS:` line (behaviour, visual, css-trial or probe), and after the first pass the apply guard
holds it until `runtime-scope` ran after the last apply: after style-only applies a pass is visual-only (`runtime-scope` → `mode`),
and the full behaviour checks run at the checkpoints. What the paired capture could not see (a failed opener, a popup without its
record) is a `visual:capture:` key that keeps the pass open. Proposed
CSS is tried in the page before it is applied (runtime-pass.md → "Try CSS in the page first"). You never investigate CSS or layout
yourself: the UI-fidelity analyst does. The rules below hold for the whole loop.

- **Any § 8 problem → new iteration** (§ 5 all fixes → § 6 → § 7 → § 8 with a new tester call).
- **A defect that needs the user's decision never stops the loop.** That means a decision no source, rule or probe settles (a new role, a
  redesign): never a missing library, a shim, how a script re-initialises, a wrapper per placeholder or an "untested" fix, which you decide
  (§ 0.5). Park a ledger key with `t2r_tools needs-user <key> --reason "<the decision and the options>"`: it checks the key is open, as
  spelled in the ledger, and writes the `needs-user:` line (a line by hand with a unit name or a reworded key parks nothing). Also park
  a key that no change of the module can close: a stand-in for an element the module cannot reference, or test data the tester itself
  changed. For an analyst `error` finding, write `needs-user: <unit> — …`,
  which also closes it for the merge gate: § 5.9 → "Closing an analyst `error` finding"
  (§ 9 "Needs manual attention" lists it), then fix every other defect and go on merging, publishing and testing within the bounds.
  Ask about it once, at the end, in the report; never end the run, delete the scratch dir or run `end-run` while other defects you can
  fix are open: `end-run` refuses while merges remain and a ledger key that is not `polish` or `needs-user:` is open. A visible
  difference from the Traditional app beyond the tolerance (`parity` / `visual` / `layout-mode` keys, UI-fidelity findings) is never `needs-user:` and
  `--accept-open` does not cover it: it is fixed, left after the run's one UI-fidelity round and its one CSS trial (`left:`,
  runtime-pass.md → "Try CSS in the page first"), or the user accepts it in their own words, logged `user-accepted: <key> — <quote>` (the quote's prompt
  says accept / leave it / keep it / ignore / won't fix / fine as is AND names the key or its unit; "continue" or a request to fix accepts nothing).
- **Done** only when publish succeeds, runtime is clean on every screen, the module fully complies with security, the completeness
  sweep finds nothing, and every visible difference from the Traditional app beyond the tolerance ([`reference/ui-fidelity.md`](ui-fidelity.md) →
  "Tolerance") is fixed, accepted by the user (above), left after the run's one CSS trial, or left after its attempt budget (§ 5.2, "Retry cap"). Only advisory
  items with no visible difference, or items that need a human decision or external input, may stay open (tech debt, orphaned
  `ToBeFixed` payload, third-party CSP smells, an asset that exists in no source), each with its reason in § 9. The user info is not
  a visible difference to fix: it keeps the Reactive template's `UserInfo` (name, Login / Logout, no My Info screen;
  [`reference/rules/topics/widget-mapping.md`](rules/topics/widget-mapping.md) → "User info: the Reactive default, not the
  Traditional behaviour"), and no ledger key is opened for it.
- **Loop bounds** (enforced by the gate; they win over every "never stop" line): after each pass (merge, publish, test), before the next
  § 5, append exactly one `history` entry with `t2r_tools ledger --append --keys-file <JSON list>` (or `--key <k>` repeated; one entry
  per merge, `[]` when nothing is open; `ledger.json` is not written by hand): the open defect keys, spelled the same every pass (`unit|ruleCite`,
  `val|<cluster signature>`, `pub|<signature>`, `gap|<unit>|<name>`, and the runtime keys `check-runtime` prints as `ledgerKeys`:
  failed behaviours, `console:<Screen>`, `sensitive:<key>`, `crossOrigin:<host>` (the app requested a host that is neither a web-font /
  CDN / platform host nor one in `t2r-runtime.json`). A runtime key closes only on evidence: `ledger --append` keeps (`kept`) every key
  the newest pass since the previous entry still reports, and every runtime key whose screen that pass did not test, so a key never
  leaves the ledger to come back at the next full pass as a "reappeared" stop; one the run cannot fix is parked with `needs-user` (it
  stays in the ledger and never counts as reappearing). Its `harness` items are the driver's doing: report them, never ledger them (a
  `harness:` key counts as a defect unless `runtime-check.json` lists it; segments start where `segments.log` says, not at a ledger marker);
  empty = converged). The gate refuses a merge while `history` has fewer entries than merges done, a sixth merge of the run or
  follow-up (a retry with no new apply does not count; at the cap see § 0.5 for the automatic segment), a 26th of the module, two iterations in a row that closed no key, or a
  closed key open again (a runtime key: on the same assertion); those two read the current follow-up only and skip an empty latest entry. Then the run stops **NOT complete**, every open defect is listed, and it
  still goes through § 8.5. A later request the user types continues it as a follow-up (§ 0.5).
- **A fix that belongs in a producer** (a script, block, theme or action another open module supplies, often found by the runtime
  pass): fix it there in this run, never hand it to the user. `applyModelApiCode` and `omlMerge` with that module's `eSpaceName`, then
  `omlPublish` it, `refreshReferences` on the run's module (with `producers: [<that module>]`; it refuses while the run's edit session is open, so run it inside § 2's steps 2–6: end the session, refresh, start a new one, replay any saving apply since the last merge), and publish that. The run logs the producer's applies in
  `$R/producers/<module>/`. The merge gate lets a styling-only fix through; anything else needs a `t2r-security-analyst` return
  on those lambdas that names the module and has no open error or security finding. Up to 5 merges per producer, apart from the
  run's own count. List each producer change in § 9.
