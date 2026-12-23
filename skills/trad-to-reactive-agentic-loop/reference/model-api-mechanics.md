# Model API mechanics and known tooling quirks

Moved out of `SKILL.md` so the manager's context carries them only when needed. Section numbers (§ n) refer to `SKILL.md`. Read this file before the first `applyModelApiCode` of a run, and again when one of the cases below comes up.

## The restricted code sandbox, and the 20-apply limit

**Service Studio checks every lambda against a C# subset before it compiles it** (the `servicestudio-mcp-oml` skill,
`reference/lambda-contract.md` → "The sidecar's check"): no `for`, `while` or `do` (only `foreach`, with `break`), no `try`/`catch`, no
`Func<...>` / `Action<...>` variable and no lambda except as a method-call argument, no local function and no call that is not on a member
access (`f(x)`), no static call outside `string.Join`, `string.IsNullOrEmpty` and `Math.Max`, no anonymous object (`new { ... }`), no sized
array. One violation rejects the whole call (`restrictionErrors: (line,col) error: ...`). The `gen-*` lambdas already pass: `t2r_tools`
inlines their one-line helpers and checks each against these rules (`scripts/sandbox_check.py`; a `sandboxWarning` in a command's output
means a generator broke the rules: send the lambda anyway and report it). Write your own lambdas, and judge an agent's, the same way:
a walk of unknown length is a `foreach` over a list sized to the worst case (the action's nodes, a literal `new[] { 1, ..., 32 }`) that
`break`s when done; recursion is a list used as a stack; a helper is inlined.

**Service Studio refuses every apply, read-only ones too, after 20 saving applies without a merge** (`Too many unmerged changes`).
From the 15th, `run_log` adds to each apply's result how many are left: do the reads the merge still needs (`dump-refresh` of the
changed units, `gen-node-check`, `leak-check`) before the 20th, put the remaining fixes into as few applies as possible, and merge.
Read-only applies do not count; the count starts again at each merge and at each new edit session.

## Unresolved asset reference: worked example

**Worked example (illustrative, not the only case) — a theme stylesheet that references an image by a path
that no longer resolves.** Publish fails with stylesheet errors such as an unknown image/`url(...)` path. The
Traditional theme pointed at an image resource that the Reactive module also carries as its own image. Don't
stop: list the Reactive module's images (`runQuery`; probe the facet name with one tiny query first, § 5.2), find the same-named one, and repoint each
`url(...)` in the stylesheet to it — either the Reactive module's own resource path, or, if the stylesheet
cannot reference a module image directly, embed it as a `data:image/<type>;base64,…` URI built from that
image's bytes (reflected `Binary` property). Replace every occurrence, re-validate, and continue the loop.
The same pattern (find the asset in the Reactive module first, repoint) applies to fonts, scripts and other
assets referenced by path.

## Theme Icon Library quirk

**Known tooling quirk — Theme Icon Library (stale Service Studio).** Editing a theme (e.g. its `StyleSheet`)
makes the sidecar report an `InvalidIconLibrary` validation error, and "fixing" it by setting `IconLibrary` to
a value such as `"FontAwesome4.0"` makes `omlMerge` fail with *"Update Service Studio to merge the module. The
feature Theme Icon Library is not supported in this version."* This means the user's Service Studio build
predates that feature — it is **not** a defect in your edit and not a reason to stop. Handle it as follows:
- Leave `IconLibrary` as **`null`**; a null value merges fine. Treat the sidecar-only `InvalidIconLibrary`
  message as a false alarm on such builds, and never set a non-null icon library.
- If a merge already failed on this, the failed merge **cleared the session pointer** — `omlReset`, then
  re-apply the iteration's work (non-theme changes first, then the theme edit in its own chain with
  `IconLibrary` null) and merge once.
- Do not ask the user to upgrade Service Studio; continue with `IconLibrary = null`. Mention it once in § 9 as
  a tooling note.

## Field-tested edit mechanics

- **Lambdas may call ONLY the OutSystems Model API.** `applyModelApiCode` enforces an allowlist: a
  `System.*` / `Microsoft.*` root, reflection *pivots* (`.Assembly` / `.Module` access, enumerating
  `GetMethods` / `GetProperties` / `InvokeMember`, `MakeGenericMethod` / `MakeGenericType`), and any `import`
  outside `OutSystems.Model*` are **rejected** — the call comes back with a `compilationErrors` / argument
  error and an empty `mutatedOmlPath`. Singular by-name reflection you legitimately need
  (`x.GetType().GetProperty("Identifier").SetValue(...)`) still works, and referencing the `(System)`
  *module* via `eSpace.References.Named("(System)")` is fine (that's a module name, not the `System` namespace).
- **Preflight the two first-apply gotchas that otherwise cost a retry round-trip.** Each retry re-runs the
  apply *and* re-reads its `validationOutput` — expensive per § 3.5 move 5 — so get these right on the first try:
  - **Never `import` `System.Linq` (or any `System.*`).** LINQ (`.Where` / `.Select` / `.FirstOrDefault` / …)
    is **already available by default** inside the lambda; listing it in `imports` trips the allowlist and comes
    back with a `compilationErrors` / argument error and an empty `mutatedOmlPath`. Use LINQ freely — just do
    not import it.
  - **Fully-qualify ambiguous node types.** `IStartNode` / `IEndNode` (and other node interfaces) exist in
    **both** `OutSystems.Model.Logic.Nodes` and `OutSystems.Model.BusinessProcesses.Nodes`, so a bare name is an
    ambiguous-reference compile error. In logic / action flows always write the full
    `OutSystems.Model.Logic.Nodes.IStartNode` / `…IEndNode`.
- **Scope of every `Delete()` in this file: nodes, widgets, variables and arguments *inside* a unit, never a whole unit.** A screen, block, action, entity, role,
  site property, resource or theme is never deleted because it is unused or superseded; keep it and report it in § 9 under "Unused units left in place"
  (`manager-procedures.md` → "Never delete a unit just because nothing uses it"). A whole unit is deleted only when the user's request names it.
- **Never disable a node to silence an error — delete it (and rewire) instead.** This holds for every node kind, not only a
  converter node whose action was dropped (`IExecuteServerActionNode` with `Action == null`): a JS node, a call to a Traditional-only
  action, a dead branch. A node with `IsDisabled = true` is TrueChange-clean, **but the code generator still fails at publish**, either
  with a generic **`Internal Error`** or with **`Object not found: NodesNotShownInESpaceTree…`**. `node.Delete()` removes it and
  auto-relinks a linear flow (verify with `getValidationMessages` — no dangling-target errors). If the node did something the unit
  still needs, replace it with a node that does it in Reactive (read the Traditional unit to know what it did). Scope deletes to
  **named units**, never a blind module-wide sweep. The apply guard rejects an apply that sets `IsDisabled = true`.
- **Dropped NotifyWidget nodes → a Block Event trigger, not just a delete.** A converter
  `Deprecated_NotifyWidget` / `NotifyWidget_Deprecated` node (an `IExecuteServerActionNode` with
  `Action == null`) is the old RichWidgets "notify the parent" call. Prefer **replacing it with an
  `ITriggerNode` of the block's own event** (e.g. `Postback`) — mirror the block's existing event/handler
  pattern: `notify.CreateNode<ITriggerNode>("Postback")`, `trigger.Event = block.Events.Named("Postback")`,
  rewire `start → trigger → end`, then `dead.Delete()` — so the notify-parent behavior survives. Delete
  outright only if the block has no event to raise.
- **Dead Traditional-only env/stack checks — collapse to the .NET path.** Reactive always runs on .NET, so
  `GetApplicationServerType() = "J2EE"` (and kin) is a **dead branch**. Simplify it, minding the
  LOGIC-vs-WIDGET distinction:
  - **Logic `IIfNode`:** **DELETE the node** and rewire the predecessor straight to the live (.NET) target
    (`pred.Target = ifNode.TrueTarget; ifNode.Delete();`). Do **not** just `SetCondition("True"/"False")` —
    a constant-condition If is dead code that survives into the generated bundle.
  - **`If` *widget* (`IIfWidget`):** the converter itself emits constant-`False` `IIfWidget` wrappers with
    the live content in the **`FalseBranch`** — that's a converter idiom, not a bug. Point the condition at
    the live branch and **delete the genuinely-dead widgets in the now-unreachable branch** (e.g. a base64
    `<img>` `UnescapedExpression`, also a CSP smell). Treat *unwrapping* the constant-`False` container
    (promote child, delete wrapper) as an **optional cosmetic pass**, not a correctness fix — a widget
    reparent risks re-ordering siblings.
  - **Argument expression:** replace `If(GetApplicationServerType()="J2EE", <java>, <net>)` with `<net>`.
- **Confirm structural removals by RE-READING the unit.** A removal is the one case the apply response can't
  self-verify: when `validationOutput` is **already 0**, a failed node/widget `Delete()` or flow rewire leaves
  the count at 0 too, so a clean response doesn't prove the removal took. After any **removal or flow rewire**,
  re-read the unit (`getWebBlock`/`getScreen`) and confirm the node/widget is actually gone before merging.
- **A Service Studio crash resets the MCP session — reapply from baseline.** `applyModelApiCode` mutates an
  in-memory snapshot and `getWebBlock`/`getValidationMessages` read *that snapshot*, not the live module —
  **only an accepted `omlMerge` writes to the live module.** If Service Studio crashes / the MCP reconnects
  before you merged+accepted, the in-memory session is gone and the module reloads from disk at its
  **pre-fix baseline**. Re-validate to confirm you're back to the original error set, then **reapply every
  change** — you can consolidate all the now-understood edits into a **single final lambda** targeting the
  original structure.
- **`Copy` crashes the runner on some widgets: rebuild them instead.** On Service Studio 11.55.103 an apply that calls `Copy` on a
  Table Records widget, or on the widgets of a columns placeholder, ends with `Unrecoverable Exception` and saves nothing (six crashes
  in one run while moving a stand-in's content; `Copy` of a Tabs header item worked). Do not bisect it again: create the widgets with
  `CreateWidget` where they belong and set their texts, values, bindings and styles from the unit's dump
  (`dependency-mappings.md` → "Rewiring a block stand-in").
- **Find nodes by `Name` or position, not by `.ToString()` of the node/widget.** `IAssignment.Variable.ToString()` / `IExpression.ToString()` can return the **type name**
  (`ServiceStudio.Expressions.AbstractExpression`), so a substring match finds nothing or corrupts the rewrite
  (symptom: `Can't identify 'ServiceStudio'`; see `topics/state-variables.md`); where a stored value's own
  `.Value.ToString()` does return text it carries a trailing ` [Value[…]]` suffix that must be stripped before
  writing back (defect-categories.md "Mechanics trap"). Read the expression text from the unit dump or the
  validation message, then target the node by `Name` or position: rewrite assignments from a known ordered list
  (`foreach asg in node.Assignments` → `asg.SetVariable(targets[i++])`) or `SetValue` the whole expression; for
  `IIfWidget` / `IIfNode`, select by `Name` and `SetCondition` (or delete it per the J2EE rule above). For call
  arguments use `node.SetArgumentValue(node.Action.InputParameters.Named("<Param>"), "<expr>")`.
- **Aggregate filters:** `agg.AsDatabaseAggregate.Filters.First().SetCondition("…")` (add a missing input
  param first if the filter must reference one).
- **List length is a property, not a function:** use `<agg>.List.Length`, **not** `Length(<list>)`
  (`Length()` is Text-only → "Text required instead of Record List").
- **Traverse with** `unit.GetAllDescendantsOfType<T>()`; resolve System/referenced entities via
  `eSpace.References.Named("(System)")…` (never `eSpace.Entities`, which is local-only).
- **Ordering that avoids a wasted publish:** `omlPublish` compiles the **LIVE** module, so **merge before
  you publish**. Batch edits → merge (accept) → publish. Publishing right after new un-merged edits
  compiles the *previous* state (symptom: `Upload Skipped` + the same failure). See § 7.
- **Post-login redirect loops → navigate to a Screen, not `GetOwnerURLPath()`.** The converter can leave a
  login `DestinationNode` pointed at an `ExternalURL` of `GetOwnerURLPath()` (both the after-`User_Login`
  navigation and the already-logged-in `Preparation` guard) — in Reactive this causes "Too many redirects."
  Fix: `dn.Destination = <homeScreen>` in both places. An unconditional destination drops `OriginalURL`
  deep-link return; add `If(OriginalURL<>"", …, home)` only if that's required.
- **Advanced SQL (`ISQLNode`) → output-structure column mapping is positional/typed.** A query mapped to a
  Structure compiles clean but throws `DataBaseException` at runtime if the `SELECT` column order/types
  don't match the structure's attributes. Fix: alias each column to the attribute name and order them to
  match. Inspect the structure's attribute order/type via `runQuery`
  (`Root { References { Structures { Attributes { Name DataType } } } }`) — the browser only shows a masked
  error, so diagnose from the model, not the response body.
- **Aggregate reconstruction (works on blocks too):** `unit.CreateScreenAggregate(false, "Name")` on a
  **screen or block**, then `agg.AsDatabaseAggregate.CreateSource(<entity>)`,
  `agg.AsDatabaseAggregate.CreateFilter().SetCondition("Entity.Attr = …")`, and reference it as
  `Name.List.Current.Entity.Attr`. Useful e.g. to replace a Traditional `GetUser(GetUserId()).User.Name`.
  **🔴 Before merging, re-audit this against § 5.9** — a client-side aggregate ships every selected
  attribute, so reconstructing one on an entity with sensitive columns needs the same minimization there.
- **Upload widget reconstruction (RichWidgets `Popup_Upload` → Reactive `Upload`).**
  `ServiceStudio.Plugin.NRWidgets.IUpload` **binds to variables** (not read-only outputs): set
  `up.Accept = …Enumerations.Accept.Any` **immediately** (it regenerates children), then
  `up.SetFileContent("<BinaryVar>")` + `up.SetFileName("<TextVar>")` (**FileName is mandatory**), and wire
  `up.OnChange.Destination = <screenAction>`. Then repoint the dropped `Popup_Upload_GetFile.*` expressions
  to those vars, delete the dead nodes, retire the old `Popup_Editor` + trigger link, and set any
  now-unused mandatory notify `Message` param to `IsMandatory = false`.
- **Find a container by `.Parent`, or by its children.** `widget.Parent` and `.IndexInParent` compile and run, in read-only lambdas
  and in an apply (one that picks one of two identical instances by a substring of `w.Parent.ToString()`: see `widget-recipes.md`).
  An apply that uses `.Parent` counts as every unit for the merge gate. To add a widget as a sibling of an existing one, create it on
  its container: `container.CreateWidget<…>()`, the container being `<child>.Parent`, or
  `unit.GetAllDescendantsOfType<…NRWidgets.IContainer>().First(c => c.Widgets.Contains(<child>))`.
- **One in-flight `oml_*` call PER MODULE — don't batch multiple reads at the *same* module.** Every read
  snapshots the live module to a per-module `<hash>-in.oml` and runs the sidecar; two concurrent calls to the
  **same** module race that snapshot (one consumes/overwrites what the other expects) → `OML not found
  …-in.oml`. Overlapping **one** Reactive read with **one** Traditional read is fine (different modules →
  different pointers) — that IS the § 3 paired-read batch — but firing two reads at the same module in one
  message will race and some will fail. This is the same root cause as the golden rule's single stateful
  session, just applied to reads. Recover a stale snapshot with `omlReset` + a sequential retry. (Unrelated
  handy fact: large unit dumps auto-persist to a `tool-results` file when they exceed the token limit —
  `grep`/slice that file instead of loading it into context.)

## Bulk dumps (every unit: the scan, the leak-check and the analysts' packets)

The audits (SKILL.md § 5.9, § 8.5) need units as text. Routes, in this order:

0. **Server actions: `t2r_tools gen-dump`.** It writes the compact node-listing lambda for a list of action names (`--names-file`), about 80 to 150 names per call. Pass the `code` line it prints (a marker the apply guard expands: SKILL.md § 5.9 "Generated lambdas go by reference") to `applyModelApiCode`, save the result with `t2r_tools apply-summary` / the saved file, then split it per unit (`t2r_tools build-packets` does this). **Page by name, never by index:** `eSpace.ServerActions.Skip(n).Take(m)` returned a different order on each call, so the same actions came back twice and others were missed. A read-only lambda is not an apply and costs no audit round. Do not use dumper agents for server actions: the MCP serialises reads, and four parallel dumpers were no faster than the lambda.
0b. **Blocks, Reactive or Traditional: `t2r_tools gen-dump-ui`**. One lambda lists many blocks in a single call. For each block it prints the input parameters, events, local variables and lifecycle, every screen action and data action as a numbered node list (assigns, ifs, calls with their arguments, refresh, trigger, aggregates with sources, joins, filters, sorts, group-bys and sums, and on Traditional the SQL statement), and then the widget tree in document order, indented: block instances with the source block and arguments (`src=<UNRESOLVED>` marks an instance whose source block does not resolve), placeholders, `If` branches, texts, expressions, containers (visibility, style, width; on Traditional also height and margins), links and buttons with their destination, lists and tables with their source, inputs, dropdowns and radio groups with their variable. A widget it cannot read prints `!!error:` and the dump goes on.
   - **Run it:** `t2r_tools gen-dump-ui --names-file <list.json>` (add `--traditional` to read the Traditional module), pass its `code` line to `applyModelApiCode`, then `t2r_tools split-bulk --result <saved result file> --out-dir <dumps/reactive/block>` writes one `<Block>.txt` per unit and prints the counts (blocks, not found, widget errors, unresolved instances). The lambda finds the block's flow itself; there is no flow to pass. If an install of `t2r_tools` lacks these commands, take `reference/templates/uidump-reactive.cs` (or `uidump-traditional.cs`), replace `@@TARGETS@@` with the quoted block names and paste it.
   - **Cost and fidelity:** many blocks in one call come back several times smaller than the same blocks read one by one through `getWebBlock`, and carry nearly all of the expression, text and argument literals of the one-read dumps (on Traditional, the misses are whitespace in inline JavaScript and no data of use). The one-read-per-unit route costs a tool call and minutes of host time for every unit.
   - **It reads blocks that `getWebBlockTraditional` cannot.** A block can fail there with `Specified cast is not valid` while the lambda reads it completely. When that error appears, use `gen-dump-ui --traditional` for that block instead of analysing it Reactive-only.
   - **A read-only lambda still needs an edit session on the module**, Traditional included (`startOmlEditSession`, else `No OML edit session is started`). Allow it for the Traditional module in settings before an unattended run. Nothing is saved; the host returns the text in `exceptionMessage` and an empty `mutatedOmlPath`.
   - **What it leaves out:** layout-only and default-value properties (heights of Reactive widgets, spacing, animation). Visual parity (sizes, spacing) is planned for the runtime test, on the rendered page, not read from dumps. A widget type the template does not name prints only its type; add a cast branch for it.
   - **Screens are not covered.** The template reads blocks only; read screens and client actions with the one-read route below.
   - Indentation comes from `.Parent` and the order from `.IndexInParent`; both work on this host. `Func<…>` helpers that only return strings are fine in a read; the crash reported for `Func` delegates concerns ones that create or return Model API objects.
   UI units that route 0b does not cover (screens, client actions) are one read per unit (route 2); shrink each saved dump with `t2r_tools compact <file>` before it goes to an analyst (it drops default-value and layout-only lines, usually 2 to 3 times smaller, and keeps bindings, events, visibility, destinations, scripts, expressions and parameters).
1. **One read-only lambda that returns many units** (`throw new Exception(text)`). The host rejects a lambda that contains the token `System` anywhere (`'code' must only reference the OutSystems Model API ... (found 'System')`): that covers `System.Text.StringBuilder`, `System.Exception`, `System.Reflection` and an `import` of any `System.*`. Build the text with plain `string` concatenation and `string.Join`, and throw `Exception` with no namespace. A timer is rejected too (`System.Diagnostics.Stopwatch`); `DateTime.UtcNow` differences work if a lambda has to time itself, and they show that the lambda's own work is milliseconds: on a large Traditional module every call took tens of seconds of host time whatever it returned (a few thousand or several hundred thousand characters), so the number of calls, not their size, is what a read costs. Pack reads into as few calls as the result allows. Enumerating members by reflection (`GetProperties()`, `GetMethods()`) is rejected too, so a generic "print every property of every node" dump cannot be written: the lambda has to name the node interfaces and members it prints (an `IAssignNode`'s assignments, a call node's action and arguments, an aggregate's source and filters, an expression's text). Probe with a tiny lambda on two units before writing the full one (SKILL.md § 5.2).
2. **One read per unit** (`getServerAction`, `getClientAction`, `getScreen`, `getWebBlock`), when no lambda is accepted or it keeps failing. Hand the reads to the `t2r-unit-dumper` agent in batches of one shard each (SKILL.md § 5.9), so they do not fill the manager's context. Reads of one module go one at a time. A result too large to show is saved by the host in the `tool-results` folder and its path is in the answer; a short one comes back inline and is saved to `dumps/<kind>/<unit>.txt`. The dumper's manifest lists the path of every unit; give each shard's analyst its manifest.

Neither route is a reason to stop or to shrink the audit: a module of 800 units is 800 reads (§ 0.5).

## Standard recipes (generated, tested on a live host) and two quirks

`t2r_tools` writes the lambdas the hardening pass needs. Each makes room for its nodes locally (the nodes at or below the insertion row move down one row of the flow's own spacing; nothing else moves) and ends in a read-back that throws if a link did not take (nothing is saved then):
- `gen-gate` splices an `If` labelled `Role gate` after Start in each exposed server action (false branch raises `NotAuthorized`, or ends the action as a silent no-op).
- `gen-strip` splices the column-blanking `ForEach` after an action's output assignment (see data-sensitivity.md, "The interim fix that works").
- `gen-dump` (above), `gen-catalog` (which entity columns look sensitive), `gen-node-check` (read-only: every pair of nodes closer than about half a grid step, which Service Studio draws on top of each other), `gen-layout` (a breadth-first re-layout of a whole action: only for a flow the run created, never on a converter flow, which keeps its layout; the `servicestudio-mcp-oml` skill's `examples/LayoutActionFlow.cs` is the better pass for a new flow).
- **Placing a node by hand** (SKILL.md § 5, "Where a new node goes"): read the positions of the two nodes you insert between, take their vertical distance as the row (1371 when it is under 600), add that row to every node at or below the insertion point, then set the new node's `HorizontalPosition` / `VerticalPosition` to the freed slot and wire it. `ConnectedBelow(x)` alone places the node one fixed step under `x`, on top of whatever is already there.
They read plan files that `t2r_tools scan` writes. Use `--scoped` when the list is short and the apply must stay scopable for the gate (one `.Named("<Unit>")` literal per unit); the default form walks a name list and counts as every unit, which is fine in the first loop, before the one whole audit.
- **Foreign (referenced-module) actions.** A node you create that calls a foreign action cannot have its output referenced in a later expression (`Can't identify 'Node' element`). Call a local server action that already wraps the foreign one instead (the wrappers the converter made), or change the argument on the existing node (`node.Arguments.First(...).SetValue(...)`, `SetArgumentValue` on the existing node's parameter). A node that calls a local action can be referenced normally.
- **Row context.** The converter passes a whole list (`GetX.List`) to a server action where the Traditional action used the clicked row (`List.Current`). Inside the callee `Current` is the first row. Pass the row's scalar (`List.Current.Entity.Id`) from the client action and read the row on the server by that id.
- **Client mocks of server functions.** A client function whose comment says `Mock of server function X from dependency Y` returns defaults (for example an empty domain). Inside a server action the real server function `X()` resolves; use it there.

## Edits the published build does not show

An apply can succeed, merge and publish and still not reach the served build: seen with a new `JavaScript` value set on an existing
JavaScript node, whose `.mvc.js` kept the old code over three merges. After every publish `t2r_tools served-check --url <app-url>
--applies <the applies since the last publish>` fetches the module's own `.css` / `.js` (the list from `moduleservices/moduleinfo`) and
names every StyleSheet or JavaScript literal of those applies that none of them holds (`--expect <file>` names other strings).
- **Missing after a publish that finished:** do not merge the same edit again. For a JavaScript node, replace the node in one apply:
  `CreateNode<IJavaScriptNode>("<new name>")` in the same action with the new `JavaScript`, the old node's input and output parameters
  (`CreateInputParameter` / `CreateOutputParameter`, same names and types) and argument values (`SetArgumentValue`), re-point every
  node whose `Target` was the old node to the new one, set the new node's `Target` to the old one's, re-point expressions that read
  `<old name>.<output>`, then delete the old node; merge, publish and run `served-check` again. For a stylesheet, read it back
  (`getTheme`) to see whether the apply saved it; when it did and the build still serves the old file, the environment is not
  rewriting that CSS file: put the rules in the next style-only block (`t2r_tools gen-css --layout`, `SKILL.md` § 5.9 "Edits that
  change no unit"), whose stylesheet is a new file. Seen on one environment from the second publish on, for the theme and a screen
  stylesheet alike, while every new stylesheet was served at once.
- **An inline style cannot win over a base-theme rule marked `!important`** (React sets inline styles without it, so an `!important`
  written in a style attribute is dropped): read the computed style and the rule that sets it, then override it in the style-only
  block with a more specific selector and `!important`.
- **A publish that runs long** (`omlPublish` has taken over 800 s while the new build was already served): start `served-check …
  --wait 1800 --interval 60` in the background next to it; it polls every minute and exits 0 as soon as every string is served.

## Model API members the runs keep looking up
Checked against the interface files of the `servicestudio-mcp-oml` skill (`docs/*.Generated.cs`). A `string` converts to
`ExpressionDefinition` implicitly, so `SetX("...")` takes OutSystems expression text (a text value needs its own quotes:
`"\"Hello\""`).

| Need | Member |
|---|---|
| Reactive widget style (Button, Link, Container, Input, ...) | `w.SetStyle("\"btn btn-primary\"")`; read it as `w.Style` (`IExpression`) |
| Plain style on any widget | `IWidget.CustomStyle` (`string`, get/set) |
| Default button of a form | `IButton.IsDefault` (`bool`); it must sit inside a Form, or validation warns. A Form created for it (`ServiceStudio.Plugin.NRWidgets.IForm`) defaults to Style `"form card"`, a bordered box: set `form.SetStyle("\"\"")` unless the Traditional screen had a card there |
| Default styles of new widgets | A widget created with the Model API gets the OutSystems UI default classes of its type (a Form `form card`, and likewise for other widgets). After creating one, read its Style back and set the classes that reproduce the Traditional look, or none when it only carries behaviour |
| Button click target | `IButton.OnClick.Destination` (`IBuiltinEvent`) |
| HTML element tag / attributes | `IAdvancedHtml.Tag` (`string`), `IAdvancedHtml.ExtendedProperties`, `CreateExtendedProperty()` |
| Image size | `IImage.Width` (`string`), `MarginLeft`, `MarginTop` (Reactive `ServiceStudio.Plugin.NRWidgets.IImage`; no Height) |
| Input type | `IInput.InputType` (`ServiceStudio.Plugin.NRWidgets.Enumerations.InputType`) |
| Table sort handler | `ITableRecords.OnSort.Destination` |
| Table row style (striping) | `ITableRecords.SetStyleRow("If(Mod(<List>.CurrentRowNumber, 2) = 0, \"<even class>\", \"<odd class>\")")` |
| Block instances of one block | `unit.GetAllDescendantsOfType<OutSystems.Model.UI.Mobile.Widgets.IMobileBlockInstanceWidget>().Where(w => w.SourceBlock != null && w.SourceBlock.Name == "<Block>")`; `w.Delete()` removes one |
| If widget with a text, placed before a sibling | `var ifw = parent.CreateWidget<OutSystems.Model.UI.Mobile.Widgets.IIfWidget>(); ifw.SetCondition("<expr>"); ifw.TrueBranch.CreateWidget<ServiceStudio.Plugin.NRWidgets.IExpression>().SetValue("\"<text>\""); ifw.MoveBeforeSibling(<sibling>);` |
| Data action on a screen or block | `IMobileScreen.CreateDataAction(name)` / `IMobileBlock.CreateDataAction(name)`; `IDataAction.OnAfterFetch.Destination`. It comes with an output `Out1`: reuse it (set its `Name` and `DataType`) or delete it in the same lambda; left unassigned, validation reports "Invalid Data Action" |
| Screen aggregate after-fetch | `IScreenAggregate.OnAfterFetch.Destination` |
| Variable / parameter / attribute default | `SetDefaultValue("<expression>")` |
| A new role | `eSpace.CreateRole("<Name>")` returns `IAppRole`; check it with `Check<Name>Role()` in expressions |
| Screen roles and anonymous access | `screen.Roles` (`ICollection<IRoleSignature>`: `Add` / `Remove`), `IMobileScreen.AnonymousAccess` (`bool`) |
| Navigation (destination) node | `OutSystems.Model.Logic.Nodes.IDestinationNode`: `.Destination` (`.ToString()` gives `Screen1 (NRNodes.WebScreen:…)` or `ExternalURL (…)`) and `.Arguments` (`x.Parameter.Name`, `x.Value.Text`). It has no `Name` (CS1061). The dumps print it as `DESTINATION <target> args=…` |
| A flow's OnException handler | The full Reactive dump prints it (`<dumps>/flow/<Flow>.txt`). Read by hand: `fl.GetAllDescendantsOfType<OutSystems.Model.Logic.Nodes.IActionNode>().Where(x => x.Parent != null && x.Parent.ToString().Contains("FlowExceptionHandler"))`; casting a handler's `.Parent` to `IAction` gives null |
| Remainder in an expression | `Mod(a, b)` (an OutSystems built-in function); `a mod b` is a syntax error |
| Resolve an `ownerKey` / `compoundKey` | `getReferrers` with `type: "compoundKey"`, or a read-only lambda. This host does not serve `getObjectByCompoundKey` ("method not found") |
| `sessionToken` on every call | A top-level argument, never inside `input`: `refreshReferences` and `omlPublish` too (a call without it fails) |
| Label of an If or Assign node | `IIfNode.Label`, `IAssignNode.Label` (`string`); nodes have no `Name` (CS1061). Call nodes (`IExecuteServerActionNode`, aggregates) do have `Name` |
| References after `refreshReferences` | The refresh changes the live module and refuses while an edit session is open on it: end the session before it and start a new one after it (SKILL.md § 2), so the working copy holds the refreshed references |
| An element a reference holds | A role action sits on the reference's role, not among its `ServerActions`: `eSpace.References.Named("<Producer>").Roles.Named("<Role>").GrantRoleAction` and `.RevokeRoleAction`, assigned to the call node's `Action` (checked on a live run; `RoleActions`, `GrantAction` and `Grant` do not exist on `IAppRoleSignature`, CS1061). A lookup that finds nothing says only that this collection lacks the name, never that the producer is missing: list what the reference holds (its `ServerActions`, each role's members) with a throw-probe before concluding anything is missing |
| `omlPublish` answers `status: "blocked"` | The user has not allowed automatic merge and publish in Service Studio's MCP Server dialog: nothing was published; do not retry: the run stops and reports it (a listed stop, SKILL.md § 7 and § 0.5 "What ends a run") |

## Write applies the gate can scope

The merge gate reads each logged apply as text and decides which units it changed (SKILL.md § 5.9). An apply it can scope (precise) is audited on exactly the units it names. An apply it cannot scope (wide) is, after the run's one whole-module audit, audited on the units it names in string literals plus a review of its lambda (`changed-units` → `reviewApplies`; the Security return lists the apply in `reviewedApplies`). It never brings a second whole-module audit, but it costs that review and the units you must add from `getReferrers`, so keep applies precise. Below, "wide" is what each pattern costs:

- **One literal per unit.** Reach each unit as `eSpace.<Collection>.Named("<Unit>")` with the name written out, where `<Collection>` is one of `ServerActions`, `ClientActions`, `Screens`, `Blocks`, `WebBlocks`, `WebScreens` or `Actions`. On a Reactive module `eSpace.Screens` and `eSpace.Blocks` do not compile, so reach a screen or block through its flow with the unit named by a literal: `eSpace.MobileFlows.Named("MainFlow").Nodes.OfType<IMobileScreen>().Named("Screen1")` (`IMobileBlock` for a block; a namespace-qualified type name is fine). The gate reads that form as naming `Screen1`. Any other use of `MobileFlows` (a walk over a flow's nodes, `.Single(s => s.Name == ...)`) is wide. A helper such as `Wrap(string name)` that calls `.Named(name)`, a name built with `+` or `$"..."`, or a name read from an array makes the apply wide. Write one block per unit, or one apply per unit.
- **Basic types are fine as values.** `p.DataType = eSpace.TextType` (likewise `BooleanType`, `IntegerType`, `LongIntegerType`, `DecimalType`, `CurrencyType`, `DateType`, `TimeType`, `DateTimeType`, `BinaryDataType`, `EmailType`, `PhoneNumberType`) reads a type handle and keeps the apply precise. Doing anything to it (`eSpace.TextType.X`, a call, an assignment) is wide. Taking the type from a parameter of the unit you already named (`blk.InputParameters.First(x => x.Name == "InputId").DataType`) is always precise.
- **Do not read a node handle into a variable.** `var next = n.Target;` (or `.Destination.ToString()` in a self-check) makes the apply
  wide; find the next node by type or name inside the unit and only *set* `.Target`. Write strings as ordinary escaped C# literals:
  a raw `"""` string makes the apply wide too. These two patterns are the commonest cause of a wide apply.
- **Names inside a unit are fine.** `blk.LocalVariables.Named("LocalVar1")`, `.InputParameters`, `.OutputParameters`, `.ScreenActions`, `.DataActions`, `.Aggregates`, `.Events`, `.Variables` and `.Widgets` `.Named("<literal>")` on a unit you reached by a literal stay in that unit and keep the apply precise. Off a node handle (`n.Action.InputParameters.Named("p")`) they reach another unit and are wide.
- **Loops are fine inside a unit.** `foreach (var n in a.Nodes.ToList())`, `.Where(...)` and `.Select(...)` over the nodes, widgets or parameters of a unit you reached by a literal change that unit only, and are not held against the apply.
- **Do not walk the module.** `eSpace.ServerActions.Where(...)`, `foreach (var s in eSpace.Screens)`, `var e = eSpace;`, `eSpace.GetAllDescendantsOfType<...>()`, `.GetESpace()`, `.Flow`, `.Parent` and the `Services` API are all wide. Find the units first (a read-only lambda, `getReferrers`), then write the apply with their names.
- **Do not change another unit through a node.** `n.Action.CreateInputParameter(...)`, `n.Action.InputParameters.Named("p").Delete()` and `n.Action.Description = "x"` change the unit the node calls, and so do an alias (`var t = n.Action;`), a projection (`.Select(n => n.Action)`), an indexer, `?.` and a compound assignment (`|=`): any use of `.Action`, `.SourceBlock`, `.Destination`, `.Callee`, `.Screen`, `.Block` and similar properties other than a comparison is wide. Reading it (`n.Action.Name == "X"`, `n.Action != null`) is fine. Reflection (`GetType()`, `GetProperty`), `Action<...>` / `Func<...>` helpers (write the code inline per unit instead), unicode escapes in identifiers and raw `"""` strings are also wide. To change the callee, name it: `eSpace.ServerActions.Named("Callee")`.
- **Module-level properties and non-unit collections name no unit.** `eSpace.UseDefaultThemeExceptionHandler = true`, and anything reached through `ClientVariables`, `Roles`, `Entities`, `Structures`, `SiteProperties`, `References` or `Themes`, are wide (an entity and a screen can share a name). Put such a change in an apply of its own, and add the units that reference the object (`getReferrers`) to the targeted packet next to its `reviewApplies` entry. A theme `StyleSheet` edit that is CSS only is the exception: it changes no unit, so neither it nor the theme's referrers are audited (SKILL.md § 5.9, "Edits that change no unit").
- **Reads are not logged as applies.** A lambda that ends in `throw new Exception(<dump>)` saves nothing: the host returns an empty `mutatedOmlPath` together with the `exceptionMessage`, the hook does not log it, and it does not make the last Security audit stale (a read still costs tokens and a validation block in the result). The message must never be empty: a lambda that throws an empty message is taken as a clean save (the host returns a `mutatedOmlPath` and the hook logs an apply the gate cannot scope, which the whole audit must then review). The generators throw `T2R-READ: nothing found` when they find nothing; end a read you write the same way. Use it for dumps and read-backs, and never for a change: the skip rests on the host discarding the lambda when it throws, which is the documented contract above (the pointer advances only on a clean save) and it holds: read-only lambdas (the bulk dumps above) leave `t2r_tools status` at the same apply count and the last Security return not stale. Do not mutate and then throw to return a dump. Results too large to show are saved to a file by the host: read them with `t2r_tools apply-summary`, not by opening the file. Every read-only result, small or large, is also saved by the hook as `<run>/reads/<k>.txt` (the hook names the file): pass that file to `split-bulk` / `enum-to-units` / `catalog-from-scan`.
- **`getReferrers` reads the live module.** After applies that are not merged yet it can list referrers you already removed (or miss
  new ones): look up before the apply, and check the result with `getValidationMessages` or a dump of the working copy.
- **`omlPublish` ends the edit session.** The next apply fails with `No OML edit session is started` until `startOmlEditSession` runs again.
- **Check the plan before the merge.** `t2r_tools changed-units` prints what the gate will demand: the units, the `reviewApplies` entries and, for each wide apply, the reason.
