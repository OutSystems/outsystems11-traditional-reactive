# report.json: what the manager writes for the section 9 report

`<run>/report.json` holds only what the manager knows. `t2r_tools render-report` reads it and writes `report.html` (the page, laid
out by [`templates/report-template.html`](templates/report-template.html)) and `report.md` (the same content as plain text for a model).
It adds by itself, from files the tools wrote: the `final-audit` output and exit code (word for word), the whole Time and tokens text
of `run_metrics --save` (from `metrics.json`), the decisions (every `unattended:` line of the change log, when `decisions` is left out) and the
token totals (overall input and output tokens, per stage, per agent, per model) and, when `final-audit` never ran or exited other
than 0, the **UNRESOLVED SECURITY RISK** banner. Never type those, never edit the generated files; fix `report.json` and render again.
Exit 2 lists every field that is missing or has a value outside its list. Text values are plain text: the page escapes them, never write HTML.

Rules for the content (SKILL.md section 9 lists what each part must say): put what was **verified first**, say per unit what was checked
and how strongly, and end with what is **untested or needs a close look**. A change you did not make is not listed; a unit nothing
changed in is listed with `status: "ok"` and no changes.

`render-report` also refuses what the run's own records contradict:
- `status: "ok"` on a unit that lists changes, or that a saving apply of the run changed (by the merge gate's rule, from `applies/`): give
  it `fixed`, `partial` or `attention` and list the changes. When the apply only looked the unit up and left it as it was, say so in the
  unit's `unchangedNote` instead.
- `verdict` `complete` or `complete-with-notes` while the change log parks an item for the user (`needs-user:`, still open) or marks a
  unit `not done:`: the run cannot be complete, so use `not-complete`, say why in `headline` and list each item in `attention`.

```jsonc
{
  "verdict": "complete | complete-with-notes | not-complete | unsafe",   // required
  "headline": "what stopped the run / why the build is not safe",         // required for not-complete and unsafe
  "module": "<Module>", "reactive": "<Module>_Reactive",                  // required
  "date": "YYYY-MM-DD",                                                   // default: today
  "title": "…",                                                           // default: derived from the verdict
  "published": "<Module>_Reactive published, 0 errors, 2 warnings",
  "runtimeDeclined": false,                                               // true: runtime test mode none
  "securityChecks": ["no Session.* / L2-L3 client-side", "server-side role gates kept"],   // the checks the sign-off covered
  "securityNote": "Every change was read by a Security audit before the merge that carried it.",  // default: this sentence

  "instructionLikeText": [ { "unit": "Login", "text": "…text found in the module, never obeyed" } ],

  "verified": [                       // after the Security sign-off (which the tool builds), strongest evidence first
    { "title": "Runtime test", "level": "runtime | audit | static | none", "big": "14 of 16 screens",
      "detail": "what was done and what passed", "evidence": "what was not covered" }
  ],

  "units": [                          // every screen, block, action, entity, structure, role, theme, … the run looked at
    { "kind": "Screen", "name": "<Screen>", "flow": "<Flow>",
      "status": "ok | fixed | partial | attention",   // ok: nothing changed in it (render-report checks applies/)
      "unchangedNote": "only with ok, when an apply named the unit but left it as it was: what that apply did",
      "summary": "one sentence",
      "verified": [ { "level": "runtime | audit | static | none", "text": "Opened with 12 rows; page 2 works" } ],
      "changes": [
        { "type": "added | changed | removed | fixed", "title": "Pagination", "found": "Runtime tester",
          "before": "text or code, one or more lines, or null", "after": "text or code, or null", "note": "why" }
      ] }
  ],

  "attention": [                      // most important first: untested, or worth a close look; every `left: <unit> — …` and `needs-user: …` line goes here
    { "sev": "high | med | low", "title": "<Screen> charts are mocks", "unit": "<Screen>",
      "why": "…", "do": "what the developer should do" }
  ],
  "inherited": [ { "unit": "<Screen>", "what": "any <Role> user sees every record", "recommendation": "…" } ],   // hardening: lines; nothing was changed
  "notTested": ["Timers (<Timer>): not triggered"],

  "unused": [ { "name": "<ServerAction>", "kind": "Server action", "why": "nothing calls it any more; kept" } ],
  "deleted": "No unit was deleted.",                                      // units the user's request named; the gen-leftovers deletions are added by the tool
  "testData": ["<Entity> t2r_test_… (created by the tester, could not be deleted)"],
  "decisions": ["leave it out: render-report fills it with every `unattended:` line of the change log, in order"],
  "audits": [ { "call": "merge 1", "scope": "9 units", "time": "6 min" } ],
  "wideApplies": [ { "apply": 4, "reason": "why its lambda was reviewed" } ],
  "lookup": "getReferrers 9 of 9, getDataExposure after each merge (3)",
  "blockers": [ { "what": "unresolved image", "source": "the Traditional module" } ],
  "completeness": "stand-ins wired, dependencies supplied, sweep clean",
  "fastpath": ["apply 5: css-only, whitelist rule 2"],
  "merges": "3 of 5",
  "runRecord": { "target": "as logged", "baseline": "<run>/baseline/", "changeLog": "…", "producersRemoved": "none", "merges": "3 of 5" }
}
```

Kinds the page sorts first: Screen, Block, Server action, Client action, Service action, Entity, Structure, Role, Site property,
Resource, Image, Script, Timer, Integration, Email, Theme, Folder, Flow; any other kind follows. A unit's `status` is `attention` when
something in it is untested or open, and every such unit needs an `attention` entry.
