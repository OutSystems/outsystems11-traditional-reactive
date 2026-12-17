## Conversion residuals

> Recipes for converter leftovers that apply to only some modules, moved out of `actions-logic.md` so every Logic packet
> does not pay for them. Read this file only when a validation message matches a signature listed in `actions-logic.md`
> ("Conversion residuals").

### `Feedback_Message` server-action calls left `Action = null` (the `FeedbackMessage` Forge module)

**This is a different path from the RichWidgets one.** `RichWidgets\Feedback_Message` is pre-converted to a
native `MessageNode` (see [`widget-mapping.md`](widget-mapping.md)). The case here is apps that use the
**`FeedbackMessage` Forge module**, whose **server-side** action `Feedback_Message2` queues a message shown
on the next screen render — so it is **valid to call from a `ServerAction`** in Reactive (confirm by checking
that sibling nodes in the same action already call `FeedbackMessage.Feedback_Message2` and compile clean).
The converter keeps these as
`ExecuteServerActionNode` calls, but leaves **some nodes `Action = null`** — most often the exception-handler
node (named `ExceptionFeedbackMessage`), and some inline ones.

- **Validation signature:** `RequiredPropertyValue_PropertyIn_WithPrevious` — *"Unknown 'Feedback_Message'
  Action in '<Node>' Run Server Action."* (the node's `Action` is null).
- **Do NOT** read this as "a client action is being called server-side" and refactor it away, and do **not**
  turn it into a `MessageNode`. It's a converter **binding gap**, not an architecture problem — the fix is to
  bind it, exactly like its already-working siblings.

**Fix — rebind the `Action`; DERIVE the target, GUARD availability, never hardcode.**

**The producer reference is NOT guaranteed to be present.** Earlier guidance hardcoded
`eSpace.References.Named("FeedbackMessage").ServerActions.Named("Feedback_Message2")` — but `References.Named(...)`
**throws** when the reference is absent, and the module/action may not even carry those exact names in a
different app. Derive the target instead:

1. **Identify the real target from the Traditional source.** Read the *same* node in the Traditional module
   (`getServerAction` on the `*_Core`/source eSpace); its bound `Action` names the actual producer module +
   action. In apps seen so far that's `FeedbackMessage.Feedback_Message2` (the module's only server action) —
   but treat that as the *observed* case, not a constant.
2. **Resolve + guard, then rebind only if it exists.** `FirstOrDefault` (not `.Named(...)`) so an absent
   reference is a `null` to branch on, not a throw:
   ```csharp
   var refFb = eSpace.References.FirstOrDefault(r => r.Name == "<FeedbackModule>");   // name from step 1
   var fb    = refFb?.ServerActions.FirstOrDefault(a => a.Name == "<FeedbackAction>");
   if (fb != null) {
     foreach (var n in eSpace.GetAllDescendantsOfType<OutSystems.Model.Logic.Nodes.IExecuteServerActionNode>()
         .Where(n => n.Action == null && n.Name != null && n.Name.Contains("Feedback")))
       n.Action = fb;   // args re-associate by name; see below
   }
   ```
3. **If the reference/action does NOT resolve → this is a missing-producer defect, NOT a rebind.** Do not
   invent a binding. Route it exactly like any dropped producer (the keep-vs-reconstruct-vs-delete section of SKILL.md): keep/quarantine the broken node,
   **re-add the dependency** (Manage Dependencies / redeploy the producer / reconstruct), then rebind. Only if
   there is genuinely **no** server-side feedback action available does the stricter-architecture fallback
   apply (return an error output / let the exception propagate / `MessageNode` at the UI — behaviour-changing;
   see the alternative below). **Verify the FeedbackMessage reference is actually present** (e.g. `runQuery`
   `Root { References { Name } }`) before assuming the rebind path.

- **Do NOT set `MessageText` / `MessageType` — the arguments are PRESERVED.** The converter nulled *only*
  the `Action`; the node's `MessageText` / `MessageType` (and `Timeout` / `HideAnimation`) argument
  expressions are still on the node and **re-associate with the action's parameters by name** the moment you
  rebind.
- ⚠ **Read the Traditional source ONLY to identify the target action (step 1) — NOT to "recover" the message
  text.** The messages were never lost; `getServerAction` just can't *render* a node's args while its `Action`
  is null, so they **look** absent in the dump when they aren't. Rebinding restores the render — recovering
  the text from the Traditional source instead would overwrite it with `""`. Keep the two uses of the
  Traditional source distinct: **target = yes, message args = no**.

**Security:** an action rebind is not on the fast-path whitelist (`t2r_tools fastpath` rejects it), so it gets the full per-change audit. Re-adding a missing dependency in that section's path changes the module's reference surface; audit it accordingly.

> **Stricter-architecture alternative (behavior-changing — only if the app owner asks).** A reusable Core
> `ServerAction` arguably shouldn't surface UI feedback at all; the cleaner Reactive shape is to **return an
> error output** (or let the exception propagate) so only the *consumer screen* shows the message (see
> "Exception Handling" above). **Prefer the rebind** to preserve behavior unless a refactor is explicitly
> wanted — and note the earlier "Feedback_Message is a client action, return an output" framing is only
> correct when there is **no** server-side feedback action available; when the `FeedbackMessage` module is
> referenced, its `Feedback_Message2` **is** that server-side action.

---

### Structure `mapTo` dropped its nested/dotted attribute entries (the converter's `TypeConversion` gap)

When an assignment maps an aggregate record/record-list to a **Structure** whose type it doesn't match
1:1 (`<Var> = <Aggregate>.List[.Current]`), the converter inserts an implicit `TypeConversion` (a `mapTo`).
It **preserves the flat `attr:` mappings but silently DROPS every nested/dotted `substruct.attr:` entry** —
typically a nested static-entity-shaped sub-structure (`kind` / `status` with
`.Id/.Label/.Order/.Is_Active`). The result is a broken conversion whose correct values are sitting
**verbatim in the Traditional source assignment**.

- **Validation signature (paired):** `ExpressionInvalidExpressionTypeWithTypeConversion` (*"Invalid Data
  Type … requires a value of '<Struct>' … define a mapping from '<entities> Record' to '<Struct>'"*) on the
  **Assignment**, plus one `AttributeMappingRequiredExpression` (*"A valid expression must be set for
  attribute '<substruct>.<attr>'"*) per dropped dotted entry underneath
  `…/TypeConversion/AttributeMapping/AttributeMappingSource`.
- **Root cause is the converter, not the model** — the structure and the aggregate are both fine. Do **not**
  add joins, redesign the structure, or delete the sub-structure attribute. Just restore the dropped
  mappings.

**Fix — copy the Traditional assignment's full `mapTo` back onto the Reactive assignment.** The source of
truth is the *same* server action in the Traditional module (read it with `getServerAction` on the
`*_Core` / source eSpace). Its assignment value string is the complete, correct `mapTo` (flat **and**
dotted); set it wholesale:

```csharp
// per broken action — guard on single-assignment so nothing else is clobbered
var a = eSpace.ServerActions.Named("<ActionName>");
var asgs = a.GetAllDescendantsOfType<OutSystems.Model.Logic.Nodes.IAssignNode>()
            .SelectMany(n => n.Assignments).ToList();
var mapTo = @"<the Traditional source's full mapTo string, verbatim; double every "">";
if (asgs.Count == 1) asgs[0].SetValue(mapTo);
```

- Use **`SetValue(string)`** with the whole `GetX.List mapTo { … }` expression — it re-parses the mapTo, so
  you don't fight the `.ToString()` trap (you can't read the current Reactive expression text back reliably;
  see [`state-variables.md`](state-variables.md)). Copy the string **verbatim from the Traditional dump** so
  every value (`NullIdentifier()`, `owner.isactive`, calc-attrs like `FullName`, self-refs like
  `<OutputParam>.Current.<attr>`) is exactly what compiled before — do not hand-author the sub-values.
- The **single-assignment guard** (`asgs.Count == 1`) is what makes wholesale-replace safe: these
  list-builder actions have exactly one Assignment. If an action has more, match the target instead of
  looping.
- **Batch it.** Every broken action takes the identical recipe — drive a local `void Fix(name, expr)` over a
  list of `(actionName, mapToString)` pairs in one `applyModelApiCode` lambda.

**Sibling sub-case — entity-list output retyped to a structure-list.** When the Traditional output param was
an **entity** list (`mapTo { Value: <Entity> }`) and the converter retyped it to a **structure** list, the
Traditional mapTo is **not** reusable — the converter emits an *empty* mapTo and every structure attribute
reports `AttributeMappingRequiredExpression`. Rebuild it 1:1 from the aggregate's entity source, referencing
the source by its bare alias in the list `mapTo`:
`GetX.List mapTo { Id: <Entity>.Id, <Attr>: <Entity>.<Attr>, … }` (the unmapped-attribute errors enumerate
exactly the attributes you must supply).

**Security:** a `mapTo` restoration over an existing aggregate adds no new data source, but `t2r_tools fastpath` rejects
it, so it gets the full per-change audit. If the restored `mapTo` threads an L2/L3 entity or attribute into a client-facing
structure, that is a security finding.

---

### Aggregate referenced after a branch merge — `Can't identify '<Aggregate>'` (Reactive dominator scope)

**Why this happens (the Traditional vs Reactive difference — internalize it, it drives the fix).** In
**Traditional Web** a query is effectively an **action-scoped variable**: its name (`GetX.List`) is visible to
*every* node in the action, and on a path where the query node never executed its `.List` is simply an **empty
default**. In **Reactive** an aggregate is **dominator-scoped**: `GetX` is in scope only at nodes where
**every** execution path passes through the aggregate first. So when the converter leaves an aggregate on one
branch of an `If` but a node **downstream of where the branches merge** references it, the reachable-via-the-
other-branch path puts the name out of scope → design-time `Can't identify 'GetX' element in expression`
(often paired with a bogus `Unused Aggregate 'GetX'` warning — same cause: the validator sees it as unreachable
at the consumer). Traditional compiled the identical flow; Reactive does not.

**Do NOT restructure the flow to fix this.** Hoisting the aggregate above the branch *works* but needlessly
changes execution order and layout, and reviewers will (rightly) object. Keep the branching **byte-for-byte
identical to Traditional** and make the value available on all paths via a **local variable** instead.

**Fix, in priority order:**

1. **The value is already in a local variable on every path → just reference it.** If a `LocalVariable` is
   assigned the same value on each branch before the consumer (e.g. `ParentId` set to
   `GetX.List.Current….Id` on the true branch and `NullIdentifier()` on the false branch, and the failing
   expression is `If(<cond>, GetX.List.Current….Id, NullIdentifier())`), the expression is just a **redundant
   re-derivation** of that variable. Replace it with the local variable name. Zero new nodes.

2. **Otherwise, capture the aggregate into a local variable right after it runs.** Insert **one Assign node on
   the aggregate's own branch, immediately after the aggregate** that copies `GetX.List` into a new
   list-typed local var, then rewrite the consumer to use that var. Because the assign only runs on the branch
   that ran the aggregate, the var stays an **empty list** on the other branch — reproducing Traditional's
   "unrun query = empty" exactly, so `.Empty` / `.Current.<attr>` behave identically:

   ```csharp
   // 1) build the local var's type = the aggregate's output list type.
   //    attribute names are the aggregate's SOURCE ALIASES; types are the source entity signatures.
   //    imports: ["OutSystems.Model.Types"]  (for ITypeSignature)
   var core = eSpace.References.Named("<ProducerRef>");
   var e1 = core.Entities.OfType<OutSystems.Model.Data.IServerEntitySignature>().Named("<sourceAlias1>");
   var e2 = core.Entities.OfType<OutSystems.Model.Data.IServerEntitySignature>().Named("<sourceAlias2>");
   var listType = eSpace.GetOrCreateListType(eSpace.GetOrCreateAnonymousStructure(
       Tuple.Create<string, ITypeSignature>("<sourceAlias1>", e1),
       Tuple.Create<string, ITypeSignature>("<sourceAlias2>", e2)));   // one Tuple per source
   var lv = act.CreateLocalVariable("<Aggregate>Capture"); lv.DataType = listType;

   // 2) splice one Assign in right after the aggregate, keeping its old Target.
   var gx = act.GetAllDescendantsOfType<OutSystems.Model.Logic.Nodes.IAggregateNode>().First(n => n.Name == "<Aggregate>");
   var after = gx.Target;
   var asg = act.CreateNode<OutSystems.Model.Logic.Nodes.IAssignNode>();
   asg.HorizontalPosition = gx.HorizontalPosition + 1140;   // place in the flow direction; read gx's coords
   asg.VerticalPosition   = gx.VerticalPosition;            // (right of / below gx — make it visually sensible)
   gx.Target = asg; asg.Target = after;
   asg.CreateAssignment("<Aggregate>Capture", "<Aggregate>.List");

   // 3) in the consumer's argument/expression, replace every "<Aggregate>.List" with the local var.
   //    e.g.  If(GetX.List.Empty, <fallback>, GetX.List.Current.attr)
   //       →  If(<Aggregate>Capture.Empty, <fallback>, <Aggregate>Capture.Current.attr)
   ```

- The reconstructed `GetOrCreateListType(GetOrCreateAnonymousStructure(alias→entity, …))` canonicalises to
  the **same** type as `GetX.List`, so `lv = GetX.List` type-checks. A single-source aggregate still exposes
  its row as `.Current.<sourceAlias>` — build a one-attribute struct. Preserve any
  `.Empty` guard by keeping it against the local var (`<var>.Empty`); a consumer with no guard just becomes
  `<var>.Current.<attr>`.
- The `<fallback>` in step 3 is usually a *different* aggregate that runs unconditionally before the branch
  (the first aggregate in the action) — leave it as-is; it's already in scope.
- **Placement:** read `gx.HorizontalPosition/VerticalPosition` and offset in the flow's direction so the new
  node reads cleanly (the aggregate's outgoing edge was rightward → put the assign to its right; a downward
  chain → below it). One inserted node on an existing edge is the whole visual change.
- **Security:** capturing an already-present aggregate adds a node and a local variable. It is not on the fast-path whitelist,
  so it gets the full per-change audit.

---

### `RaiseException` lost its exception — the target was a **RoleException** externalised on conversion

The converter can leave a `RaiseException` node with `Exception = null` (validation:
`RequiredPropertyValue_Property` — *"Exception must be set"*) while **preserving its message**
(`SetExceptionMessage`). A frequent cause: in Traditional the node raised a **RoleException** (a Role's implicit
security exception, `RoleExceptions.Single(e => e.Role.Name == "<role>")`), and on conversion the **Role +
its exception were externalised to a referenced security module** — so the Reactive module's own
`getRoleExceptions` reads **empty**, which is easy to misread as "the exception is gone."

It is **not** gone — bind to the **same** exception, don't substitute a generic `UserException`:

```csharp
// eSpace.RoleExceptions DOES include referenced role exceptions (unlike the getRoleExceptions read tool,
// which lists only the module's own). getRoleNames shows the role as "IsReferenced": true.
var target = eSpace.RoleExceptions.Single(e => e.Role.Name == "<role>");
foreach (var r in eSpace.GetAllDescendantsOfType<OutSystems.Model.Logic.Nodes.IRaiseExceptionNode>()
                        .Where(n => n.Exception == null))
  r.Exception = target;   // message already preserved on the node
```

Confirm the intended role by reading the **Traditional** action (`getServerAction` on the source eSpace) — its
`RaiseExceptionNode.Exception` names the role. Substituting a `UserException` compiles and clears the error but
**changes the exception type**, which matters to any handler catching that specific RoleException — so match
the original. (Same "rebind the dropped binding, message already preserved" shape as the `Feedback_Message`
and `mapTo` cases above.)

---

### Referenced RichWidgets / System actions left unknown (`Unknown '<Name>' Action`, `Unknown function '<Name>'`)

> **DRAFT.** The procedure below is settled. The per-action remedies in the table are not: they are filled in from a converted module
> not guessed. Until a row says `settled`, treat it as an open case and record what you did in the change log.

**What the converter does.** It deletes every `RichWidgets` reference action. A call survives only when OutSystemsReactiveMigration
provides a **server function** of the same name (`Date_MonthName`, `Date_PrettyFormat`, `DateTime_PrettyFormat`, `FormatAddress`,
`SanitizeSQLOrderBy`): the call binds by name and needs nothing from you (when the module already has its own function of that name the
migration one is added as `<Name>2` and the call binds to the local one). Any other referenced action or function the module still
calls is left as a **validation error** on purpose, so that it is rebuilt here and not hidden behind a stand-in:

- a Run Server Action node whose `Action` is `null`: *"Unknown '<Name>' Action in '<Node>' Run Server Action"*
  (`RequiredPropertyValue_PropertyIn_WithPrevious`);
- an expression, argument or filter that names it: *"Unknown function '<Name>'"* (`ExpressionUnknownFunction`) or
  *"Can't identify '<Name>' element"* (`ExpressionUnknownObject`, the output of the lost node).

**Procedure (every case).**

1. **Find what it did.** Read the same node (or expression) in the **Traditional** unit (`getServerAction` / `getScreen` on the source
   module): which action it ran, with which arguments, and what its outputs fed. The name alone is not enough.
2. **Classify it**, then apply the matching remedy:
   - **Deprecated or Traditional-only, nothing in Reactive replaces it:** remove the node and rewire its outputs' consumers in the
     same apply (`getReferrers` first), and say in the change log what behaviour went away. This is removal *inside* a unit, which the
     "never delete a unit" rule allows.
   - **A Reactive equivalent exists** (an OutSystemsUI / platform action, a widget, an OutSystemsReactiveMigration action or function):
     rebind to it.
   - **The behaviour is needed and has no equivalent:** rebuild it as a real local action (for example the inline `Upload` widget
     replacing `Popup_Upload_GetFile`).
3. **Never** bind the node to a stub that echoes or returns defaults, leave `Action = null` in a node you did not remove, or add the
   `RichWidgets` reference back to resolve the name. A stand-in that only compiles is a completeness defect (`SKILL.md`, Completeness).
4. A node you create that calls a foreign action cannot have its outputs referenced later (`model-api-mechanics.md`, "Foreign actions"):
   call a local action that wraps it, or change the arguments of the existing node.

**Known cases.** `settled` = a recipe verified on a converted module; `open` = fill in after the module has been converted and analysed.

| Name | Where it shows up | Remedy | Status |
|---|---|---|---|
| `Popup_Upload_GetFile` | server action behind an upload popup (for example an `<Entity>_Edit_ChangePictureSrv`), and the `Filename` / `Content` / `Type` arguments that read its outputs | The real action reads and deletes an `UploadCache` row by `Id`, which the Reactive upload never writes. Rebuild with the inline `Upload` widget: the action takes the uploaded file name and content as inputs, the dead node is removed (`manager-procedures.md` → `ToBeFixed`; `model-api-mechanics.md` upload recipe) | settled (the picture refresh is confirmed at runtime, see "Picture does not refresh after an upload" below) |
| `Deprecated_NotifyWidget`, `NotifyWidget_Deprecated`, `Deprecated_NotifyGetMessage` | blocks and screens that notify their parent | A Block `Event` plus a parent handler (`lifecycle-events.md`, `defect-categories.md` #10) | settled |
| `RecentItem_Add`, `RecentItem_Remove` | the `*_PreparationSrv` of a screen that records the visit | read what the Traditional "recent items" feature fed (a menu list, a screen) and whether Reactive still has a consumer | open |
| `GetApplicationName` (server action) | server actions that build a title or a message | the Reactive client function returns the application name; decide whether a server action may use a site property or a constant | open |
| `GetUser` | an expression in a block (for example a login-info block) and an argument of a screen action | OutSystemsReactiveMigration already has a client action named `GetUser`, yet the call stays unknown: find out whether this is a converter binding gap (then it is reported, not fixed here) before choosing a remedy | open |
| `Login` (node) | a login block's flow | read the Traditional flow and what the node's outputs fed | open |

When a case is settled, add the recipe (the Traditional evidence, the chosen remedy, the lambda) under the table and change its status.

---

### Runtime recipes confirmed in a run (RichWidgets and OutSystems UI leftovers that compile clean)

> Each recipe below was applied to a converted module and **confirmed in the running app** afterwards (what was checked is stated).
> They show only at runtime: no validation message, nothing in the dump flags them. Pagination has the same kind of recipe in
> [`pagination.md`](pagination.md) (F7). A symptom that matches none of them is diagnosed, not guessed: read the Traditional unit and the
> migration block's own definition first.

#### Export to Excel leaves the list empty

*Symptom:* the file downloads, but the list shows "0 records" (the counter is gone) afterwards.
*Cause:* the screen action assigns the whole list from the export server action's output (an Assign named like "Action Output" after the
call), and the export loads with the current page's `StartIndex` and `MaxRecords`, so the output is one page or nothing.
*Fix:*
1. Rewire the call past that Assign: `call.Target = ((OutSystems.Model.Logic.Nodes.IAssignNode)call.Target).Target;`. The Assign is then
   unreachable: remove it in the same or the next apply (removal inside a unit: the dump as the before lookup, validation as the after
   lookup, `manager-procedures.md`).
2. Make the export read every row: on the node that loads the list in the export server action, `StartIndex` = `0` and `MaxRecords` =
   `LongIntegerToInteger(<Aggregate>.Count)` (`SetArgumentValue(node.Action.InputParameters.Named("MaxRecords"), ...)`). The exported
   file then holds every row, not only the page the broken screen showed.
3. `MaxRecords` then comes from a client-sent count: list it under hardening (`client-supplied-size`, a server-side cap is defence in
   depth); the Traditional export did the same.

*Confirmed:* the download worked and the rows were still shown afterwards.

#### Picture does not refresh after an upload (inline `Upload` that replaced `Popup_Upload`)

*Symptom:* after the user picks a file the picture keeps the default image, and after Save there is no new picture.
*Cause:* the server action behind the upload assigned the record the **client sent** (the screen's record input) to the picture
instead of the **saved** record the create-or-update action returns.
*Fix:* in that server action, the Assign that writes the picture record into the record the screen shows reads the output of the
create-or-update action, not the input `Record`:

```csharp
foreach (var an in action.Nodes.OfType<OutSystems.Model.Logic.Nodes.IAssignNode>())
    foreach (var s in an.Assignments)
        if (s.Variable.ToString().StartsWith("<the picture record variable> ") && s.Value.ToString().StartsWith("Record "))
            s.SetValue("<CreateOrUpdatePicture>.Record");   // the ToString() texts end with " [..]": match the start, with the space
```

This completes the `Popup_Upload_GetFile` recipe in the table above (the inline `Upload` widget, the dead node removed, and this
assignment). *Confirmed:* the picture's `src` changed right after the upload, and the screen showed the new picture after Save.

#### Top menu present but invisible on desktop

*Symptom:* the menu items are in the page (their `visibility` is `hidden`), none shows at desktop width, so every screen has no
navigation.
*Cause:* the Traditional menu container carries the mobile animation classes (`Menu_TopMenus animate enter-left leave-left`); the script
that toggled them does not exist in Reactive, so the items stay hidden. The Traditional dump shows them as the container's `class=`.
*Fix:* set the container's style to the plain class:

```csharp
foreach (var c in menu.GetAllDescendantsOfType<ServiceStudio.Plugin.NRWidgets.IContainer>())
    if (c.Style != null && c.Style.ToString().Contains("Menu_TopMenus animate")) c.SetStyle("\"Menu_TopMenus\"");
```

*Confirmed:* at 1920x1080 the items were visible and had positions. A narrow (phone) width was **not** checked: if the module has a
hamburger menu, look at it once at a phone width.

#### Animated label over its value

*Symptom:* an `AnimatedLabel` field (usually the sign-in screen's user name and password) shows its label small and floated over the
typed value, and floated even while the input is empty, where the Traditional label is a placeholder in the empty input and floats
**above** the value once it has one. It shows in every state: empty, focused, typed and blurred.
*Cause:* the converter places the migration module's `AnimatedLabel` (`OutSystemsReactiveMigration`), whose root keeps the class `active`
whatever the input holds, on a 40px input with no top padding, so nothing makes room for the floated label. OutSystems UI's
`AnimatedLabel` floats as it should: the gap is only for the migration module's block.
*Detect:* `t2r_tools scan` → `animated-label` on each screen or block with an `src=AnimatedLabel` instance and no script setting
`t2r-empty`, and `error-groups` makes it the gap `gap:animated-label:<unit>` (dropped when `facts.json` shows that no migration module
has the block). At runtime the paired capture flags it as `overlap` (phase `focused` or `blurred`).
*Fix:* in the unit that holds the instances, an `OnReady` JavaScript node that marks each label's root `t2r-empty` while its input has no
value (autofill counts as one) and injects the rules that show an empty, unfocused label as the placeholder and give the value room
under the floated label. A screen with no `OnReady`:

```csharp
var scr = eSpace.MobileFlows.SelectMany(f => f.Nodes.OfType<OutSystems.Model.UI.Mobile.IMobileScreen>()).First(s => s.Name == "<Screen>");
var onReady = scr.CreateScreenAction("OnReady");
var start = onReady.CreateNode<OutSystems.Model.Logic.Nodes.IStartNode>();
var js = onReady.CreateNode<OutSystems.Model.Logic.Nodes.IJavaScriptNode>("FloatAnimatedLabels").ConnectedBelow(start);
js.JavaScript = @"if (!document.getElementById('t2r-animated-label')) {
    var st = document.createElement('style');
    st.id = 't2r-animated-label';
    st.textContent = '.animated-label-inline .animated-label-input .input{height:auto!important;padding:var(--space-m) 0 var(--space-s) 0!important}'
        + '.animated-label.t2r-empty:not(:focus-within) .animated-label-text{font-size:var(--font-size-s)!important;top:15px!important}';
    document.head.appendChild(st);
}
Array.prototype.forEach.call(document.querySelectorAll('.animated-label'), function (root) {
    var input = root.querySelector('.animated-label-input input, .animated-label-input textarea');
    if (!input || input.__t2rLabel) { return; }
    input.__t2rLabel = true;
    var sync = function () {
        var filled = !!input.value;
        if (!filled) { try { filled = input.matches(':-webkit-autofill') || input.matches(':autofill'); } catch (e) { } }
        root.classList.toggle('t2r-empty', !filled);
    };
    ['input', 'change', 'focus', 'blur', 'animationstart'].forEach(function (name) { input.addEventListener(name, sync); });
    sync();
    setTimeout(sync, 500);
    setTimeout(sync, 1500);
});";
onReady.CreateNode<OutSystems.Model.Logic.Nodes.IEndNode>().ConnectedBelow(js);
scr.OnReady.Destination = onReady;
```

A unit that already has an `OnReady` gets the same JavaScript node in it, between its Start and the node Start led to: never a second
`OnReady`. A block gets it in its own `OnReady`. The script binds the labels on the page when it runs, so a label rendered later (inside an
`If` that turns true afterwards, a list row, a popup) needs the same node where it renders. Keep the class name `t2r-empty`: the scan reads
it to know the unit is fixed. Leave the Traditional quirks as they are (a Traditional label already floated while its input is empty is
not changed in Reactive), and check the result running: the label is the placeholder while empty and unfocused, and sits above the value
focused, typed and blurred.
*Confirmed:* on the sign-in screens of two converted modules, both labels matched the Traditional ones in every state (empty, focused,
typed, blurred, autofilled), with no console error.

#### Enter no longer signs in

*Symptom:* on the sign-in screen, Enter in the user name or password field does nothing; the user has to click Log In. The Traditional
screen signed in on Enter.
*Cause:* a Traditional page is one HTML form, and Enter in a field clicks its default button. The converter puts the Reactive inputs in
no `Form` widget, so Enter has nothing to submit.
*Detect:* `t2r_tools scan` → `enter-submit` on a screen or block with an Input named or bound to a password, no `Form` in the unit and no
script carrying `t2rEnter` in its OnReady (one elsewhere is reported as misplaced); `error-groups` makes it the gap `gap:enter-submit:<unit>`. At runtime the driver signs in with Enter first
and `check-runtime` reports a Login that Enter does not submit.
*Fix:* a JavaScript node in the screen's `OnReady` that makes Enter in each input click the sign-in button. Never put it in
`Preparation`: in a converted screen that runs before the widgets are drawn, so the script finds no element and attaches nothing (seen
in a published module: the node ran, every `getElementById` returned null, Enter still did nothing). The node takes the widgets' ids,
so it holds no layout class. Name the inputs and the button when they have no name (the `.Id` runtime property needs one). When the
screen has no `OnReady`, the lambda creates one:

```csharp
var scr = eSpace.MobileFlows.SelectMany(f => f.Nodes).OfType<IMobileScreen>().Single(s => s.Name == "<Screen>");
var btn = scr.GetAllDescendantsOfType<ServiceStudio.Plugin.NRWidgets.IButton>().Single();   // the sign-in button: narrow with a Where when the screen has more
if (string.IsNullOrEmpty(btn.Name)) { btn.Name = "LoginButton"; }
OutSystems.Model.Logic.Nodes.IJavaScriptNode js;
var ready = scr.OnReady.Destination as OutSystems.Model.UI.Mobile.IScreenAction;
if (ready == null) {                                        // no OnReady: Start -> script -> End, bound to the screen
    var act = scr.CreateScreenAction("OnReady");
    var st = act.CreateNode<OutSystems.Model.Logic.Nodes.IStartNode>();
    js = act.CreateNode<OutSystems.Model.Logic.Nodes.IJavaScriptNode>("SubmitOnEnter").ConnectedBelow(st);
    act.CreateNode<OutSystems.Model.Logic.Nodes.IEndNode>().ConnectedBelow(js);
    scr.OnReady.Destination = act;
} else {                                                    // an OnReady already: the script goes first in it
    var st = ready.Nodes.OfType<OutSystems.Model.Logic.Nodes.IStartNode>().Single();
    var next = st.Target;
    js = ready.CreateNode<OutSystems.Model.Logic.Nodes.IJavaScriptNode>("SubmitOnEnter");
    st.Target = js;
    js.Target = next;
}
var pu = js.CreateInputParameter("UserInputId"); pu.DataType = eSpace.TextType;
var pp = js.CreateInputParameter("PasswordInputId"); pp.DataType = eSpace.TextType;
var pb = js.CreateInputParameter("ButtonId"); pb.DataType = eSpace.TextType;
js.JavaScript = @"var b = document.getElementById($parameters.ButtonId);
[$parameters.UserInputId, $parameters.PasswordInputId].forEach(function (id) {
    var el = document.getElementById(id);
    if (!el || !b || el.t2rEnterSubmit) { return; }
    el.t2rEnterSubmit = true;
    el.addEventListener('keydown', function (e) {
        if (e.key !== 'Enter' || e.isComposing || b.disabled) { return; }
        e.preventDefault();
        el.dispatchEvent(new Event('change', { bubbles: true }));
        b.click();
    });
});";
js.SetArgumentValue(pu, "<UserNameInput>.Id");
js.SetArgumentValue(pp, "<PasswordInput>.Id");
js.SetArgumentValue(pb, btn.Name + ".Id");
```

In an existing `OnReady`, move the nodes below the insertion row down one row so none share a cell. Keep the marker `t2rEnterSubmit`:
the scan reads `t2rEnter` to know the unit is fixed. Wrapping the inputs in a `Form` is the other fix; the script leaves the layout
untouched.
*Confirmed:* on a freshly converted sign-in screen, published and driven in a browser: before the fix Enter sent nothing; after it,
Enter in either field sent the login request with the typed user name and showed the same "Invalid username or password." as
Traditional. The PlantMaintenance run's sign-in screen, fixed in `OnReady`, also signs in on Enter. Not shown: that the `change` event
carries a value the browser autofilled (a value set from a script did not reach the variable; real autofill raises its own input events).

#### Multi-line text box shown as one line

*Symptom:* a field that is a multi-line text box in Traditional (several lines high, wrapping its text) is a single-line input in Reactive.
*Cause:* Traditional Web draws an `Input` bound to a long Text attribute as a multi-line box; a Reactive `Input` is always one line, and the
converter keeps the `Input`. The dumps do not show the difference (both say `Input`), so it is found running.
*Detect:* the paired capture flags it `control` (a Traditional `textarea` matched to, or at the place of, a Reactive single-line `input`).
*Fix:* replace the Input with a Text Area bound to the same variable, with the same style classes, the Traditional number of lines, and the
labels that targeted the Input re-targeted; then delete the Input and give the Text Area its name:

```csharp
var scr = eSpace.MobileFlows.SelectMany(f => f.GetAllDescendantsOfType<OutSystems.Model.UI.Mobile.IMobileScreen>()).Single(s => s.Name == "<Screen>");
var inp = scr.GetAllDescendantsOfType<ServiceStudio.Plugin.NRWidgets.IInput>().Single(x => x.Name == "<Input>");
var parent = (OutSystems.Model.UI.Mobile.Widgets.IContent)inp.Parent;
var ta = parent.CreateWidget<ServiceStudio.Plugin.NRWidgets.ITextArea>();
ta.SetVariable("<the Input's variable>");
ta.SetStyle("\"<the Input's style classes>\"");
ta.TextLines = <the Traditional box's lines>;
ta.MoveAfterSibling(inp);
foreach (var l in scr.GetAllDescendantsOfType<ServiceStudio.Plugin.NRWidgets.ILabel>().Where(l => l.TargetWidget == inp).ToList()) l.TargetWidget = ta;
var name = inp.Name;
inp.Delete();
ta.Name = name;
```

An `OnChange` on the Input moves to the Text Area. The number of lines is the Traditional box's height over its line height (the capture
gives both boxes). *Confirmed:* on five fields of two converted modules, the Text Area matched the Traditional box's size.

#### Desktop window shown as a tablet (migration DeviceDetection)

*Symptom:* at 1366x768 or 1280x720 (any landscape window up to 1024px high) the Reactive app shows its tablet layout: the top menu
collapses into a hamburger, inputs and buttons grow. At 1920x1080 the body has `desktop-small` where Traditional has `desktop-hd`.
Traditional shows the desktop layout.
*Cause and rule:* `widget-mapping.md` → "Migration reference modules", DeviceDetection. The capture flags it `layout-mode`.
*Fix:* an `OnReady` JavaScript node in each layout block the screens use (the module's own layout block, never the migration module's)
that sets the device and size classes from the window width, as Traditional does, and sets them again after a resize:

```csharp
var blk = eSpace.MobileFlows.SelectMany(f => f.Nodes).OfType<IMobileBlock>().Single(b => b.Name == "<LayoutBlock>");
if (blk.OnReady.Destination != null) { throw new Exception("the block has an OnReady: add the node to it instead"); }
var act = blk.CreateScreenAction("OnReady");
var st = act.CreateNode<OutSystems.Model.Logic.Nodes.IStartNode>();
var js = act.CreateNode<OutSystems.Model.Logic.Nodes.IJavaScriptNode>("DeviceByWidth").ConnectedBelow(st);
js.JavaScript = @"var fix = function () {
    var b = document.body, w = window.innerWidth;
    var device = w < 420 ? 'phone' : w <= 1024 ? 'tablet' : 'desktop';
    var size = device !== 'desktop' ? '' : w < 1366 ? 'desktop-small' : w < 1600 ? '' : w < 1920 ? 'desktop-big' : 'desktop-hd';
    ['phone', 'tablet', 'desktop'].forEach(function (c) { b.classList.toggle(c, c === device); });
    ['desktop-small', 'desktop-big', 'desktop-hd'].forEach(function (c) { b.classList.toggle(c, c === size); });
};
fix();
setTimeout(fix, 0);
if (!window.t2rDeviceFix) {
    window.t2rDeviceFix = true;
    var t;
    window.addEventListener('resize', function () { clearTimeout(t); t = setTimeout(fix, 400); });
}";
act.CreateNode<OutSystems.Model.Logic.Nodes.IEndNode>().ConnectedBelow(js);
blk.OnReady.Destination = act;
```

Check it signed in against Traditional at 1920x1080, 1366x768, 1280x720 and a window under 1025px wide (the capture's `layout-mode`
flag goes).
*Confirmed:* published in the module's own layout block of one converted module and compared, signed in, with its Traditional app.
The body's device and size classes matched at 1920x1080 (`desktop desktop-hd`), 1700x900 (`desktop desktop-big`), 1366x768
(`desktop`), 1280x720 (`desktop desktop-small`), 1000x700 (`tablet`) and 400x800 (`phone`). The menu toggle showed only where
Traditional shows it (1000 and 400 wide), and a window resized from 1920x1080 to 1280x720 got `desktop desktop-small`, as in
Traditional. Before the fix the same module had `tablet` and the menu toggle at 1280x720, and `desktop-small` at 1920x1080.
Checked only on screens that use that block.

---

### Two smaller conversion residuals (quick reference)

- **Timer `Timeout in Minutes` > 60 → `InvalidPropertyValue_PropSmaller`.** Reactive **hard-caps** a timer's
  timeout at **60 minutes**; Traditional allowed more. The only in-place fix is to clamp:
  `eSpace.Timers.Named("<Timer>").TimeoutInMinutes = 60;`. This is a **behaviour change** (a job that legitimately
  ran longer now gets less wall-clock) — the clean alternative is a self-rescheduling / chained timer, which is a
  redesign. Clamp by default, but flag it to the owner rather than silently assuming 60 is enough.
- **Advanced SQL references an attribute the entity no longer has → `InvalidSQL_UnknownAttribute`
  (*"<Attr> is an unknown attribute of <Entity>"*).** Usually a stale/renamed identifier carried over verbatim
  (e.g. `{Entity}.[Id2]` where the entity's key is `Id`). Fix the SQL text in place — read it with the real
  string property and `.Replace(...)` the token (`sqlNode.Statement = sqlNode.Statement.Replace("[Id2]", "[Id]")`),
  which sidesteps the `.ToString()` trap. Confirm the correct attribute name against the entity's data model
  before replacing; don't guess. Embed the token text as C# verbatim strings, as in the `mapTo` recipe.
