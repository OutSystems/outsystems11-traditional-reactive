# § 5.9 in full: the security gate

Read before the first hardening apply, the first Security audit and the first merge. Section numbers are those of `SKILL.md`.

### § 5.9 — Security gate: EVERY change must comply (🔴 hard gate, verified every run)
- Every mutation, including your own reconstructions, must comply. **You never audit your own changes**: the Security analyst does.
- **Audit scope: what the applies changed, never the whole module.** Before every merge the Security analyst reads the units the applies
  since the last merge changed (a wide apply: the units it names in literals, plus its lambda) and nothing else. The converter's output
  is checked without reading every unit: the deterministic `scan` (below), `getDataExposure` and the runtime probe; the analyst joins for
  the units the scan flags as needing judgement and for what you change. An apply that only edits widgets or CSS and names no data source,
  logic node, role or sensitive attribute changes no unit ("Edits that change no unit" below), and a merge with nothing to audit needs no
  Security call. The order: refresh references (§ 2); fix the errors with the § 4 analysts; apply every planned fix (§ 5); one
  targeted audit of what changed; merge (§ 6), publish (§ 7), runtime test (§ 8); fix the runtime failures, targeted audit of those
  fixes only, merge, publish, test again; then the end-of-run check (§ 8.5), which audits nothing itself: every audit is before a
  merge, except the one catch-up audit § 8.5 step 3 runs when a bound or a block stopped the run.
- **Keep the audits few.** The first rule is enforced by the apply guard:
  - **No applying while an audit runs.** An apply that changes the module is blocked while a Security call of the run (merge phase) has no saved return: the audit reads dumps from before it. Wait for every shard, read the findings, then apply them
    all. An edit that changes no unit (below) is not held back and stales no audit: do not postpone a cosmetic fix for an audit.
  - **Fix first, audit once.** Apply every fix of the iteration (and the errors left), then one targeted call (shards in parallel) for
    the units they changed plus the `reviewApplies` lambdas. No "closing" or "verified" rounds. The gate accepts a changed unit as
    audited when the newest return covers it or when any hook-saved return newer than its last change covers it clean.
    `changed-units` (and so `next-audit` and `build-packets --changed`) applies the same rule: it lists only the units no clean audit has
    read since their last change and the wide lambdas no audit has reviewed (`alreadyAudited` names the rest), so a round after the
    first reads what the last fix changed. A call whose unit list is far larger than the applies since the last audit is a reason to run
    `changed-units` and read its answer before building the packet.
  - **Neighbours only when the surface moved.** `build-packets --scope delta` adds the callers and callees of a changed unit only
    when its header, its calls and arguments, or anything it returns, gates or queries changed since a packet last held it
    (`audited-surface.json`, hook-protected); a change to a local variable or the layout adds none. `--neighbours all` adds every
    one-hop neighbour.
  - **A deterministic check settles a deterministic finding.** A leak class (`scan`), a missing gate or a client identifier is
    re-verified by re-running `scan`, and a sensitive key in a response by the runtime probe (§ 8): none needs an analyst call.
- **Findings.** `security` blocks the merge and must show that the conversion or an apply made it worse (`traditionalEvidence`, or
  `introducedByApply`), or be an L3 leak (`data-sensitivity.md`). Everything else the analyst notices (access the Traditional module
  already gave, defence in depth, best practice) goes in its `hardening` list: it never blocks, is never applied, and is listed in § 9
  as one line per class.
- **A finding you contest** (the Traditional unit did the same, or the cited path cannot run): launch the next Security call yourself, with
  your evidence in `knownOpen`. An apply is not needed to get an audit; a description-only apply made to force one costs an audit and
  tells the analyst nothing.
- **How the gate derives changed units** (from `$R/applies/<n>.json`; you never list them): an apply is **precise** when it reaches
  each unit by a literal, `eSpace.<Collection>.Named("<Unit>")`, or a screen/block by its flow,
  `eSpace.MobileFlows.Named("<Flow>").Nodes.OfType<IMobileScreen>().Named("<Unit>")` (`IMobileBlock`); basic-type handles read as values
  (`p.DataType = eSpace.TextType`) are fine. It is **wide** when it names no unit, walks or aliases a collection (`eSpace.Screens`,
  `var e = eSpace`), reaches a collection that is not a unit collection, leaves the unit (`.GetESpace()`, `.Flow`, `.Parent`, `Services`),
  changes a unit a node points at (`n.Action.Create…`), uses `Func<>`/`Action<>` or reflection, touches a module-level object
  (ClientVariable, Role, Site Property) or builds names from variables. Loops over
  a named unit's nodes are fine; a read that ends in `throw` is not logged. `t2r_tools changed-units` prints the gate's answer and reasons.
- **What you see of an apply result is trimmed** by the `run_log` hook: validation keeps the errors plus the warnings that are new
  since the previous result (`validationSummary`); a read-only result over 4 000 characters shows as a summary with its
  `reads/<k>.txt` path, sections and widget errors. The full results are on disk (`reads/`, `apply-results/`): read a file only when
  you need part of it, and never read a whole dump into your context (a guard refuses a whole `Read` of a `reads/` file over
  4 000 characters: pass it to `split-bulk`, grep it, or read part of it with `offset` / `limit`). `getValidationMessages` lists every message.
- **Generated lambdas go by reference.** Every `gen-*` command saves its lambda as `$R/gen/<n>-<command>.cs` and prints
  `{"code": "//@t2r:file=<that file>", "chars": …}`. Pass that `code` value, as it is, as the `applyModelApiCode` code: the apply guard
  puts the lambda in its place and checks it, and `run_log` records the lambda itself for the gate. Never print a generated file,
  retype it or trim it by hand (its empty loops cost nothing). If the call fails with a compile error that quotes the marker, the host
  ignored the hook: log `unattended: lambda pasted (marker not expanded)`, run the command again with `--print` and paste its output.
- **Code you generate yourself goes by reference too.** A lambda a script of yours writes (a resource loaded in chunks, a rewrite
  built from a template, a replay) is never read into your context and typed out again: `t2r_tools gen-ref --file <the .cs file>
  [--name <label>]` copies it to `gen/` and prints the marker. A chunked library or a set of replayed applies that you read and
  retype stays in your context, and every later call reads it again. Chunk a large text resource in as few applies as
  the tool accepts (halve a chunk only when a call is refused for its size).
- **Dumps: one read-only call per module.** `t2r_tools gen-dump-all --run-dir $R` (Reactive) and
  `gen-dump-all --run-dir … --traditional` print one lambda each for every block, screen, server action, client action and script
  (helpers written once); `split-bulk --result <reads file> --out-dir <dumps>` writes `<dumps>/<kind>/<unit>.txt` (the per-kind generators print the
  same `kind=` lines), plus `<dumps>/flow/<Flow>.txt` with each Reactive flow's OnException handler; destination nodes show their
  target and arguments. Use them for the
  first-loop dumps. If either variant fails on a module, quote the error in the change log and use the per-kind generators
  below for the rest of the run. `build-packets` refuses a dump older than the last apply to its unit. Per-kind generators: server actions with
  `t2r_tools gen-dump --names-file <list>` (a few hundred per read-only call), blocks with `gen-dump-ui` (+ `--traditional`; 32
  blocks per call) and `split-bulk`, client actions with `gen-dump --client`, screens with `gen-dump-ui --screens` (+ `--traditional`), scripts with
  `gen-dump-scripts` (the Security packet lists them as kind `script`). **No dumper agent** (either module): the bulk lambdas read
  hundreds in seconds, and the apply guard blocks a dumper call. The per-kind `--client` and `--screens` variants share
  `gen-dump-all`'s code; if one fails, quote its compile error in the change log and dispatch the `t2r-unit-dumper` for that kind with the prompt line
  `T2R-DUMPER-FALLBACK: <the error>`; shrink those dumps with `compact`. Every read-only
  result (either module) is saved by the hook as `$R/reads/<k>.txt`, small or large: pass that file to `split-bulk --result`, never
  copy a result into a file yourself. Only a unit
  changed after its dump is read again.
- **After the first dumps never dump the whole module again: `t2r_tools dump-refresh --run-dir $R`.** It
  finds the units an apply changed after their dump (and the units with none), and prints one lambda for just those; `split-bulk` it
  as for the first dumps. It says `newUnits` and `enumerateFirst` when an apply created a unit units.json does not list (`gen-enum`,
  `enum-to-units`, then again). The apply guard blocks a full-module dump while most dumps are current, and a second dump of the
  Traditional module.
- **`t2r_tools next-audit --run-dir … --module <R> --traditional <T> --skill-dir <skill>` runs the targeted
  audit's choreography** (`changed-units`, the units the packet holds, their stale dumps, `build-packets`) and says what comes next:
  `step: dump` (run its lambda, `split-bulk`, run it again), `step: launch` (the packets and the prompt lines for the analyst calls)
  or `step: none` (nothing is unaudited). Use it instead of building these by hand; never edit `changed-units`' output.
  **`next-audit --run-dir … --final`** (no other argument) is § 8.5 step 1: it writes `units-final.json` and builds no packet.
  `step: none` → run `final-audit`; `step: unaudited` lists units no audit has read since their last change → run the targeted audit
  of them (`next-audit` without `--final`, `T2R-PHASE: merge`), then `final-audit` again; merge and publish after it only while the
  § 8 loop bounds still allow a merge (§ 8.5 step 3).
- **Edits that change no unit:** an apply `t2r_tools fastpath` accepts, one that only edits widgets (`inert_ui`), or one that only
  sets CSS (`css_only`: a theme (`Themes`, `MobileThemes`), screen or block `StyleSheet`, or a widget's style properties or `style`/`class`
  attribute, set to literal text that loads and runs nothing: no `url()` / `image-set()` target other than a plain relative path (no scheme, host,
  backslash, query or `data:`), no `@import`, `expression()`, script URL or markup) needs no audit. A widget's `Style`,
  `StyleClasses`, `CustomStyle`, `ExtendedClass` or `style`/`class` value is an expression: it is fast-path only as C# string literals
  whose text is quoted OutSystems text alone (`"\"btn\""`); one naming a variable or attribute is audited (it can bring data to the
  client). The same holds for every widget value a fast-path or `inert_ui` apply sets (an Expression's `Value`, `Label`, `Visible`,
  an argument): quoted text, a boolean or a number only; an event binding, data source or variable binding is always audited.
  No fast path for a raw string literal (`"""`), a `\u` escape in a name, a tuple assignment, or an attribute named by
  anything but a plain literal. An edit that changes no unit
  does not make an earlier audit stale; an iteration made only of them needs no Security call. A theme edit is no exception:
  its referrers need no audit either. `changed-units` and `gate-check` give the reason (`css-only`). Put CSS in an apply of its
  own: mixed with any other change, the apply is scoped as usual. **CSS the run adds goes through `t2r_tools gen-css --layout
  <Flow>\<LayoutBlock> [--layout …] --css-file <file>`**: one new style-only block per iteration that adds CSS (`T2RStyles`, then
  `T2RStyles2`, …; the command picks the next name the module does not have, an earlier run's blocks included), holding that iteration's CSS and placed in every layout block the screens use. Its
  stylesheet is a new file, which a publish always serves, so no fix depends on the environment rewriting a theme or screen stylesheet
  (seen to stay unserved over several publishes). Never edit an earlier T2RStyles block: the next iteration's CSS goes in the next one,
  overriding by specificity (doubled classes), not by order. The gate reads it as `css-only style block` and it needs no audit.
  `gen-css --theme <theme> --marker <id> --css-file <file> [--remove-file <file>]` (`--traditional` for `Themes`) remains for an edit that
  must change the theme itself (removing a converter rule): it appends the block once (a second apply throws). Both refuse CSS the
  fast path would not take. Log each fast-path apply number (`applies/<n>.json`) in the change log.
  **A move on the canvas** (`layout_only`: only `HorizontalPosition` / `VerticalPosition`, each set to an integer literal or to the same
  property of the same receiver plus or minus an integer literal, the rest lookups) needs no audit either (reason `layout-only`). A
  lookup literal such as `n.Label == "Role gate"` does not count as a deny word there, because nothing in such an apply can use a string
  but to find a node. Put it in an apply of its own, and avoid needing it: give every node you create a position clear of its
  neighbours (`gen-node-check` lists the overlaps) instead of moving the old ones afterwards.
- **The leak sweep (once, then only what changed):** before the first merge, `gen-catalog --dumps <dumps>/reactive` → `catalog-from-scan`, apply
  the hardening, `dump-refresh`, then `t2r_tools leak-check --run-dir $R`. It is a script over every server action, not an audit: it flags each
  action whose output still carries an entity with a sensitive attribute, and writes `leak-check.json` (hook-protected). Read its `flagged`
  list yourself: a **list** output gets a narrow structure (its `EmptyListItem` cannot be assigned), a **single record**
  may be blanked. Fix, `dump-refresh`, run it again until `flagged` is empty or the Security analyst has cleared each flagged unit. Only a
  server action some screen, block or client action calls can send its output to the browser: `flagged` holds those, and `serverOnly`
  lists the units that carry the entity but no client call reaches (reported, they do not hold the gate; narrow at the boundary). A
  **Public** server action is never `serverOnly` (a module that consumes it can call it from its own client), and `leak-check` stops, naming
  the units, when any screen, block or client-action dump is out of date, missing or unreadable (what it calls is then unknown): run
  `dump-refresh` and `split-bulk` first. Every assignment of an output is judged, not only the first one with a `mapTo`.
  **The narrow structure:** name the attributes the callers use and their types once, `catalog-from-scan --scan-output … --out $R/catalog.json
  --narrow User=Id:Identifier,Name:Text` (types: Identifier, Text, Integer, Long Integer, Boolean), then `t2r_tools gen-narrow --run-dir $R`.
  Its first lambda is a probe: it makes the change in memory and throws what it would do (`retyped N objects, mapped M output assignments`),
  saving nothing. Run it, check the numbers are plausible for the module, then run `gen-narrow` again with `--expect N --expect-maps M` and
  apply that: it throws, and saves nothing, unless the counts are the same. It retypes only the server actions a client call reaches (and
  what they call), the screens, the blocks and the client actions, and writes `<query>.List mapTo { Entity.Attr: Entity.Attr, … }` on each
  output assigned from a query (`Q.List`, `Q.List.Current`); each attribute keeps the type the entity's own attribute has. Listed in
  `scan/narrow-plan.json` for you to map by hand: an assignment it cannot find by label or whose source is one entity record of a row
  (`manual`), and every assignment in a screen, block or client action that takes a query's list into a variable the retype changed
  (`clientReview`: the lambda writes no `mapTo` there and the dumps carry no variable types, so look at each one and map it where the
  variable holds the narrowed entity). `catalog-from-scan` run again without `--narrow` keeps the file's `narrow` section.
  A retype that leaves an output's `mapTo` without an attribute of the narrow structure compiles clean and returns empty values:
  `leak-check` flags it as `unmapped-narrow`. The flagged units join the next Security audit's packet (`changed-units` lists them as `leakFlagged`). The merge gate asks, for merge 1
  and for any merge that changed a unit: a `leak-check.json` newer than the last apply that changed a unit and a clean
  Security audit of every flagged unit. The `getDataExposure` read comes after the merge, before the publish (§ 7). After merge 1 nothing is swept again: later merges audit only what their applies changed,
  and a merge whose applies all change no unit needs none of the per-merge routine (§ 6 checklist).
- **Harden deterministically first:** `gen-catalog --dumps <dumps>/reactive` (it takes the entities the server actions return;
  `--names` takes entity names, never action names) → `catalog-from-scan`, then `t2r_tools scan --dumps <dumps>/reactive --catalog
  <catalog.json> --out-dir $R/scan --traditional-json $R/traditional.json
  --traditional-dumps <dumps>/traditional`.
  - Each gate takes the roles of the Traditional screen the action belongs to, or, for a block's action or a shared helper, of the
    screens that reach it through their blocks and calls. The weakest wins: one screen open to Anonymous means no gate (`skipped`).
  - The gates copy the Traditional roles (`security-tampering.md` rule 0). Never create a role, and never add or remove a
    screen's roles, to satisfy a finding.
  - `screenGuarded` (in `gate-plan.json`) lists exposed actions that only screens call, each closed to Anonymous with no role its
    Traditional screen lacked. The platform checks those screens' roles on every server call they make, so these get no gate.
    The scan needs the screen, block and client-action dumps for this; without them every exposed action is gated.
  - A client-supplied identifier the Traditional screen also took from the client is `id-input-inherited`: list it in § 9 under
    "Inherited from the Traditional design" and change nothing.
  - `id-input-unscoped` (the Traditional unit did not take that identifier from the client) is a conversion defect: scope the
    read as the Traditional unit did.
  - `client-record-write` (an exposed action saves a record the browser sends, as sent) needs a reading, not a script: the Security
    packet carries it as `scanJudge`. Where the Traditional page kept the record on the server, the fix reads it on the server by
    its Id and copies only the attributes the screen edits.
  - `unstripped-output` on a list output: a narrow structure (`gen-narrow`), never blanked columns.
  - `cond: null` means no Traditional screen accounts for the action: find the screen that calls it and copy its roles
    (`gen-gate` refuses a null `cond`).
  - A sign-in gate on a logout action ends the action instead of raising (`deny: "end"`), so an expired session still logs out.
  - Apply the gates in **one** apply: `gen-gate --plan …/gate-plan.json --scoped` (the scan writes no strip plan: a list output
    gets a narrow structure). It ends in read-back checks that throw, so a broken splice saves
    nothing. It places its nodes as "Where a new node goes" (§ 5) says: room made locally, the rest of the flow untouched.
    Do not run `gen-layout` on these flows.
  - The UI findings are fixes for you, applied after the first-loop returns: `leftover-block` (a RichWidgets block left beside the
    Reactive widget that replaces it) and `lost-empty-text` (a Traditional empty-list message the Reactive unit lost).
  - Re-dump and re-scan until only findings you decided to keep remain; log those decisions.
- **Packets:** above 60 server actions only, `t2r_tools unit-clusters --dumps <dumps>/server --out $R/clusters.json` (it
  clusters only dumps with nodes; below 60 it finds nothing worth the step: leave `--clusters` out), then `t2r_tools build-packets --run-dir
  $R --units $R/units.json --reactive-dumps <dumps>/reactive --traditional-dumps <dumps>/traditional --dumps <dumps>/reactive --catalog
  <catalog.json> --static $R/scan/static.json --clusters $R/clusters.json --module <module> --traditional <traditional>
  --skill-dir <skill> --changed <saved changed-units output>` (`--reactive-dumps` finds each unit's dump in split-bulk's
  `<kind>/<unit>.txt` folders, so you write no paths file; build-packets refuses a dump edited after `split-bulk` / `compact` wrote it,
  and, for `--scope delta`, a dump older than the last apply that changed its unit; it adds the Traditional role sets of the packet's
  screens as `traditionalRoles` and lists dumps no tool wrote as `unverifiedDumps`) (60 units per shard; `--changed` puts `reviewApplies` in shard 1;
  packets `$R/packet-security-<i>of<n>.json`, or `$R/packet-security.json` for one call). The analyst audits each cluster's
  representative and lists its `same` units, and lists the static units without reading them.
  Dispatch every shard at once (one message, one subagent call each; they run in the background, § 4), each prompt with `T2R-PHASE: merge` and its own line `T2R-SHARD: <i>/<n>` (≤ 60 units: one call, no
  shard line). The hook writes `security-<N>.json` once all shards are in, parsed and fresh. `check-analyst` each shard on its packet.
  A unit that cannot be read is reported not audited.
- **Audits:** `next-audit` (by hand: `changed-units`, re-dump only the changed units, `build-packets --scope delta --changed <file>`)
  builds one Security call (`T2R-PHASE: merge`; shards only above 60 units) over the changed units, their neighbours where the surface
  moved and the `reviewApplies` lambdas (no `getDataExposure` diff here: it is compared after the merge, § 7). A call that finds something starts another fix and another call.
- The Security analyst describes fixes; you write them (a generator where one fits); every fix is re-audited. Packets carry `knownOpen`: `build-packets` fills it
  (the latest ledger entry plus the advisory findings of the newest Logic and UI returns); add to it, never empty it.
- **You never write the Security return or any gate file.** The hook saves `security-<N>.json` and `returns/`. Prechecks never count as
  the merge's return. A retry of a refused or busy merge with no apply since needs no new Security call and is not counted again.
  `ledger.json` holds only the `history` (§ 8). `t2r_tools gate-check` is a free dry run; `t2r_tools status` shows where the run stands.
- **The gate refuses `omlMerge` while:** the applies since the last merge changed units (or wide lambdas) and the newest hook-saved
  Security return is missing, not `security`-role or older than the last apply; its `auditedUnits` miss a changed unit that no other
  clean return newer than its last change covers, or its `reviewedApplies` miss a `reviewApplies` entry; the newest Security return has a
  `security` or `error` finding (`hardening`, `best-practice` and `warning` never block); another analyst's `security` finding is open
  (no apply has changed its unit since that analyst was launched, or no Security audit after that apply covers the unit clean); a Logic
  or UI `error` finding is not closed (next bullet); a newest Logic or UI return asks a `needsTraditional` question with no
  `traditional: <unit>` line (§ 4); or the § 8 history and cap rules fail. A refusal for something you can still do (an open finding, a
  `needsTraditional` question, a missing or stale audit or leak-check, a fix with no `fixed:` line) carries the `work left` marker in
  its message: do that work; it never counts toward "the same guard refused twice" (§ 0.5).
- **Closing an analyst `error` finding** (the one full statement of the rule; every other place points here). A Logic or UI `error`
  finding (not `polish`) holds the merge until the change log closes it in one of three ways:
  1. **Fixed:** an apply that changes its unit, made after that analyst was launched (a fix you applied while it was still running
     counts: it read the state before your fix), plus `fixed: <unit> — <what>`, or `left: <unit> — <what and why>` for a part the fix
     does not cover (§ 9 "Needs manual attention" lists every `left:`). An apply on the unit without either line is not enough, and
     never make an apply only to have one after the return (a description or label edit).
  2. **Contested:** `contested: <unit> — <evidence>` when it is not a defect (a probe that shows the class, attribute or wiring is
     there, or the Traditional unit does the same), or when it is a stand-in or call that `missing-refs` holds back, which no fix in
     this run can reach (the evidence names its list: § 1 step 6).
  3. **Needs the user:** `needs-user: <unit> — <the decision and the options>`, only for a decision no source, rule or probe settles
     (a new role, a redesign), never for a `security` finding and never while a `needsTraditional` question on it is unanswered. § 9
     lists it under "Needs manual attention" and the run cannot be complete; every other fix goes on (§ 8).
- **Attribute over-fetch:** a client-facing aggregate or data action ships every attribute it selects (e.g. a `(System)/User` aggregate for
  `User.Name` also ships `Password`); never rely on the platform's server-to-client transfer optimization to prune it (verify in the
  browser); apply `data-sensitivity.md` → "Attribute-level minimization".
- **`getDataExposure` after every merge, before the publish**: it reads the live module and cannot see unmerged applies (§ 7). One
  read per merge, `includeSources:false` (§ 7 says when `includeServerSide:true` is needed). A second read with `includeSources:true`
  only when a hit needs its source.
- Never merge while a change fails a security check; security confirmations and corrections both go in § 9. `t2r_tools check-digest` fails when a source rule file of `security-digest.md`
  changed: review the digest against it, then run `check-digest --update` yourself, outside the skill.
