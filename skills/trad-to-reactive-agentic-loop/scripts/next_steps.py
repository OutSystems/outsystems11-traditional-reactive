#!/usr/bin/env python3
"""The step that comes after each t2r_tools command of the run's main sequence, in one table.

A model that follows the run step by step reads what a command prints, not a procedure hundreds of lines away (a step the skill text
names is easier to skip than one a command's output names). So every command's JSON output that does not say what comes next
itself (a `next`, `nextCommand`, `then` or `step` field) gets the `next` of this table, on success only (exit 0). t2r_tools.out,
t2r_extra.out and t2r_checks._out all pass through with_next; t2r_tools.main sets CURRENT to the command being run.

Keep each entry short, general (true for any module) and in the order SKILL.md gives. A command that is not in the sequence (a
helper such as ident or compare) has no entry.
"""

CURRENT = None   # the t2r_tools command this process runs (t2r_tools.main)
OWN = ("next", "nextCommand", "then", "step")

NEXT = {
    "baseline": "§ 2: log the references (runQuery), endOmlEditSession, refreshReferences, add the dependencies the stand-ins need, "
                "startOmlEditSession, then rewire the ToBeFixed stand-ins in one apply, all before the validation read (reference/phase-2-references.md)",
    "permissions-check": "nothing to do with it by hand: `t2r_tools startup-question` reads it and puts what is missing in the one question",
    "needs-login": "nothing to do with it by hand: `t2r_tools startup-question` decides whether the question asks for a test account",
    "app-url": "before the first runtime pass: `t2r_tools startup-question` (when it has not run yet) asks for a domain only when this says askDomain",
    "enum-to-units": "the Traditional module too (gen-enum --traditional on it, enum-to-units --traditional), then gen-dump-all on each module "
                     "(one read-only apply each) and split-bulk each result",
    "split-bulk": "for the Reactive dumps: `t2r_tools script-risks --append-to <run>/checks.json` and `t2r_tools selector-check --append-to "
                  "<run>/checks.json` (the merge gate asks for both after the last apply that changed a unit); on the first dumps, then "
                  "gen-dump-themes / split-themes, gen-facts / facts-from-read, scan and error-groups",
    "selector-check": "fix each finding in this iteration (ledger key sel|<unit>|<widget>) or explain it in the change log; give "
                      "<run>/checks.json to build-packets --helper-results",
    "script-risks": "fix each rerunUnsafe script, settle each missingDependencies entry (port the script or supply the library, § 0.5), "
                    "list movesRenderedDom in § 9; give <run>/checks.json to build-packets --helper-results",
    "split-themes": "the UI packets carry the stylesheets and migration-blocks.json: go on with gen-facts and scan",
    "facts-from-read": "scan --dumps <dumps>/reactive --out-dir <run>/scan, then error-groups",
    "scan": "error-groups --run-dir <run> --reactive-dumps <dumps>/reactive (its completeness findings join the groups)",
    "popup-check": "build-packets --role logic and --role ui (it carries these groups), then dispatch the first-loop analysts in one message",
    "build-packets": "dispatch one Agent call per packet (or shard) it wrote, all in one message, each prompt with its T2R-PHASE / T2R-SHARD "
                     "line; check-analyst each return when it comes back",
    "check-analyst": "fix-refs --run-dir <run> --return <the returns file> for its lambdas (a solver's fixes need the reviewers first), then "
                     "open-findings",
    "open-findings": "each item goes into this iteration's applies (hasLambda: through fix-refs), each fix with its `fixed:` line; then gate-check",
    "apply-summary": "fix what is new in validation in this iteration's next apply, or explain it in the change log",
    "gen-node-check": "make room for each overlapping pair in a flow you changed (SKILL.md, Where a new node goes), then check again",
    "changed-units": "next-audit builds the targeted Security audit of these units (none needed when it lists no unit and no reviewApplies)",
    "leak-check": "fix each flagged unit (gen-narrow for a list output), dump-refresh, leak-check again until flagged is empty",
    "gate-check": "each reason is work for this iteration: do it, then gate-check again. When it would allow: the pre-merge checklist "
                  "(gen-leftovers, gen-node-check), then omlMerge with the latest mutatedOmlPath",
    "dump-refresh": "apply the lambda (its `code`) on the Reactive module, then split-bulk the reads file into <dumps>/reactive",
    "served-check": "exit 0: runtime-scope (after the first pass), then the tester call with its T2R-PASS line; exit 1: the change is not "
                    "served (SKILL.md § 7)",
    "runtime-scope": "one t2r-runtime-tester call with `T2R-PASS: <mode>` and these screens; check-runtime --screens <these screens> after it",
    "check-runtime": "ledger --append --keys-file <its ledgerKeys>; then the UI-fidelity analyst on the capture (visual-packet), fix every "
                     "open key in one batch (§ 5), audit, merge, publish, test again",
    "visual-packet": "dispatch one t2r-ui-fidelity-analyst per packet; check-analyst its return and fix its findings in the next batch",
    "ledger": "open keys: § 5 with all of them in one batch; none: § 8.5 (next-audit --final, final-audit)",
    # final-audit has no entry: its output is saved and quoted in the report word for word (final-audit.json)
    "render-report": "endOmlEditSession on each module the run opened a session on (the Stop hook refuses to end the run while one is "
                     "open), then the last message: the verdict, the report path and what needs the user",
    "add-key": "fix it in this iteration's batch",
    "needs-user": "go on with every other open key; the report lists this one under Needs manual attention and the run is not complete",
}


def with_next(obj, code=0):
    """obj with the table's `next` for the current command, when the command succeeded and says nothing about what comes next."""
    if code not in (0, None) or not isinstance(obj, dict) or CURRENT not in NEXT or any(k in obj for k in OWN):
        return obj
    return {**obj, "next": NEXT[CURRENT]}
