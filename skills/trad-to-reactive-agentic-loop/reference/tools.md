# `t2r_tools` usage and the MCP tool quick reference

Every command also prints, as `next`, the step that comes after it; a command's `--help` lists its arguments.

## `t2r_tools` usage (no `--help` needed)
`T="bash <skill>/scripts/hook.sh t2r_tools"`, `C="bash <skill>/scripts/hook.sh run_control"` (only `reset-run` and `end-run`, which the user approves), `R=` the `runFolder` reset-run printed (`<project>/t2r-runs/<Traditional name>_<key8>/run`; `--run-dir` defaults to it):
```
$C reset-run [--resume [--follow-up [--auto]]] [--module-key <key> --module-name <name> --traditional-name <T>]      $T ledger --append --keys-file <f>      $T add-key <key> --reason "<…>"      $T needs-user <key> --reason "<…>"      $T baseline --run-dir $R --module <Reactive>
$T gen-producer-usage (step 2a: per Traditional reference, its UI uses and whether to convert it first)
$T gen-enum [--traditional]                                           $T enum-to-units [--traditional] --result <reads file> --run-dir $R
$T startup-question [--account-given]      $T needs-login --run-dir $R      $T permissions-check      $T app-url --module <Reactive> [--traditional-module <T>] [--domain|--url <as typed>]      $T missing-refs --run-dir $R [--resolved | --confirmed-missing <names> [--from-plan <module>]]      $T plan-status [--project-dir <p>]      $T write-docs [--run-dir $R]
$T gen-dump-all --run-dir $R [--traditional] [--names-file <list>]
$T split-bulk --result <reads file> --out-dir <dumps>                 $T gen-catalog --names <A,B> | --names-file <list>
$T catalog-from-scan --scan-output <reads file> --out <catalog.json>  $T scan --dumps <dumps>/reactive --catalog <catalog.json> --out-dir $R/scan --traditional-json $R/traditional.json --traditional-dumps <dumps>/traditional
$T gen-gate --plan $R/scan/gate-plan.json [--scoped]      $T gen-strip --plan <a strip plan written by hand> [--names <A,B>]
$T gen-css --layout <Flow>\<LayoutBlock> [--layout …] --css-file <file> [--block T2RStylesN]      $T gen-css --theme <theme> --marker <id> --css-file <file> [--remove-file <file>] [--traditional]
$T gen-node-check [--names <A,B>]      $T gen-layout --names <A,B> (only flows the run created)      $T style --widget <W> --style '<Style>' [--in-form yes|no]      $T icon --name 'Entities.IconName.<x>' [--size 'Entities.IconSize.<y>']
$T dump-refresh --run-dir $R      $T next-audit --run-dir $R (--module <R> --traditional <T> --skill-dir <skill> | --final)      $T resume-brief
$T changed-units [--since-whole]                                      $T build-packets --run-dir $R --units $R/units.json --reactive-dumps <dumps>/reactive [--role logic|ui --traditional-dumps <dumps>/traditional] --module <R> --traditional <T> --skill-dir <skill> [--scope delta --changed <file>] [--catalog …] [--static …] [--clusters …]
$T check-analyst --packet <packet> --return <returns file>            $T gate-check      $T open-findings      $T status
$T final-audit --units $R/units-final.json      $T render-report [--run-dir $R]
$T check-runtime --results <results.json> [--tester-return <file>] --screens <screens.json> [--since-file <file>]      $C end-run [--accept-open "<reason>"]
$T error-groups --run-dir $R --reactive-dumps <dumps>/reactive [--max-agents 6] [--solvers|--no-solvers]      $T fix-refs --run-dir $R --return <returns file>
$T build-packets --role solve|review (--group <id> --retry-file … --fix-file …; --standard logic|ui --fixes …)      $T ui-diff --after <dumps>/reactive [--names A,B]
$T slice <widget-mapping.md> --names <A,B,…> --out $R/wm-<packet>.md      $T ident <ClientSession_AttrPath>      $T fastpath <lambda file>      $T apply-summary <file> --baseline $R/validation.json
$T compact <dump> --out <file>      $T unit-clusters --dumps <dumps>/server --out $R/clusters.json      $T cluster $R/validation.json      $T compare --a <f> --b <f>
$T runtime-scope (every input defaults to the run folder)      $T cache-bust --current <results.json> --previous <results.json>
$T gen-dump-themes --module <M> [--traditional]      $T split-themes --reads <readsDir> --run-dir $R [--traditional]      $T popup-check --run-dir $R --reactive-dumps <d>/reactive --traditional-dumps <d>/traditional
$T visual-packet --run-dir $R --visual-diff <visual-diff.json> --reactive-dumps … --traditional-dumps … --module <R> --traditional <T> --skill-dir <skill> [--changed <file>]
$T served-check --url <app-url> (--applies <n,m> | --expect <file>) [--wait <s> --interval 60]
$T leak-check --run-dir $R      $T runtime-mode --run-dir $R --mode readonly|none --quote "<the user's words>"      $T conflicts --run-dir $R [--unit <U>]      $T check-digest [--update] (fails when a rule file of security-digest.md changed)
$T selector-check [--dumps <dumps>/reactive] [--append-to $R/checks.json]      $T script-risks [--dumps …] [--append-to …]      $T unplaced-blocks [--dumps …]
$T replay-plan [--run-dir $R] [--batch N] [--since-publish | --from-baseline]      $T gen-ref --file <lambda .cs> [--name <label>]
```
Every `gen-*` prints `{"code": "//@t2r:file=…"}`: pass that `code` value as the `applyModelApiCode` code (`--print`: the lambda itself).

## MCP tool quick reference
Wire names are `mcp__servicestudio__<name>`; only the manager calls them; every call takes a top-level `sessionToken` (never inside
`input`) and its arguments inside `input`, `eSpaceName` (a `listOpenModules` row's `tabId`, `key` or `name`) included; `listOpenModules`
takes no `input`. Reactive and Traditional reads of two different modules may
run together; two calls on one module never do.

| Phase | Tool | Use |
|---|---|---|
| § 1 | `createSessionToken` | First call; reuse the token all run |
| § 1 | `listOpenModules` | The Traditional module open, and its Reactive one when there is one, Reactive active; get `<ModuleName>` and key |
| § 1 | `convertToReactive` | Convert the Traditional module (step 2b, Service Studio 11.55.99 or later) |
| § 1 step 2a | `runQuery` | The Traditional module's references: the producers that are not converted ([`reference/convert-producers-first.md`](convert-producers-first.md)) |
| § 1 step 2a | `searchApps` / `closeModule` | Find a producer or a Reactive module by name; close a module the skill opened |
| § 0.5, § 1 | `openModule` | A Traditional producer step 2a reads or the plan converts, and, of Reactive modules, only one the skill converted itself: the run's own after lost work (case b), or a module of a producer plan it takes back (`reference/convert-producers-first.md`, "Going back") |
| § 2 | `refreshReferences` | Refresh before analyzing; refused while an edit session is open on the module |
| § 2, § 5.2 | `searchDependencyElements` / `addDependency` (11.55.101+) | Find a Reactive replacement's element (always with `producer` and `textFilter`) and add it; `addDependency` is refused while an edit session is open |
| § 3 | `getValidationMessages` | Baseline defects; whole-module re-scan |
| § 3 | `getScreenNames`, `getWebBlockNames`, `getActionNames`, `getDataModel`, `getClientVariables`, `getSessionVariables` | Fallback enumeration and shared objects |
| § 3 | `getScreen`, `getWebBlock`, `getScreenTraditional`, `getWebBlockTraditional`, `getServerAction`, `getClientAction` | Paired reads for packets |
| § 3 | `getThemeNames` / `getTheme`, `getThemeNamesTraditional` / `getThemeTraditional`, `runQuery` / `searchDependencyElements` | Theme stylesheets and migration blocks (`gen-dump-themes`) |
| § 3, § 7 | `getDataExposure` | Exposure facet of the live module; `includeSources:false` compact, `includeServerSide:true` full; after every merge, before the publish |
| § 3 / § 5-pre | `runQuery` | Cheap reads and searches |
| § 5-pre, § 7 | `getReferrers` | Reads the live module: before the first apply that touches the target, and again after the merge; nested targets and `type:"compoundKey"` accepted. `getObjectByCompoundKey` reads the working copy; a host without it ("method not found", builds before 11.55.97.65389): resolve an `ownerKey` with `getReferrers` or a read-only lambda |
| § 3.5, § 5.9 | *(`t2r-unit-dumper`)* | Screens and client actions to disk, one at a time; no other call on that module meanwhile |
| § 5, § 9 | `startOmlEditSession` / `endOmlEditSession` | Once per module before its first apply (a merge or a publish never ends it) / each module's, after `render-report`: the run's last step |
| § 5 | `applyModelApiCode` | Full lambda, no `Save`; one per message |
| § 6 | `omlMerge` | `eSpaceName` + latest `mutatedOmlPath`; § 7 only on `merged: true` |
| § 5 / § 6 | `omlReset` | Discard the snapshot after a failed merge, crash or stale snapshot, then re-apply (prompts: not pre-approved) |
| § 7 | `omlPublish` | Compile and deploy |
| § 8 | *(Playwright, in the tester)* | Runtime testing |
