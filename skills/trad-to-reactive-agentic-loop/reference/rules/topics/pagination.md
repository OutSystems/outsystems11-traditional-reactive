## Pagination

The converter maps Traditional RichWidgets pagination to the OSRM compat blocks **`List_Navigation`** +
**`List_Counter`** (both operate on a List/Table widget by its `.Id`, and OSRM tracks the start index
per-widget). Per this skill's **keep-OSRM policy** (see [`../preamble.md`](../preamble.md)), the default is
to **keep and complete** these blocks — **not** rip them out. (The "replace with the OutSystemsUI
`Pagination` block" recipe below is the *old drop-OSRM framing* and is now an **optional** path, only for a
genuinely broken block.)

### F6 — the residual defect: `List_Counter.StartIndex` = `<ListVar>.StartIndex`
The converter binds `List_Counter`'s `StartIndex` to `<ListVariable>.StartIndex`, but a plain `RecordList`
has **no `.StartIndex`** property → `Can't identify 'StartIndex'`. (`TotalRowCount = <ListVar>.Length` and
`LineCount` are already correct — only `StartIndex` is wrong.)

**Precondition: the validation error.** Apply F6 only to a counter whose `StartIndex` binding fails validation with
`Can't identify 'StartIndex'`. When `<ListVariable>` is a record that has its own `StartIndex` (for example a
`{Count, List, StartIndex}` output the screen's navigation keeps current), the binding is valid and correct:
leave it. Rebinding it to the accessor then shows the wrong range once the user pages.

**Fix (keep-OSRM) — rebind `StartIndex` to the OSRM accessor:**
```
<ListVar>.StartIndex   →   List_Navigation_GetStartIndex(<TableRecords/List widget>.Id)
```
`List_Navigation_GetStartIndex` is the OSRM client-**function** companion to the
`List_Navigation_ResetStartIndex` the paired `List_Navigation` already calls; the widget is the same one
that navigation references (`ListWidgetId = <widget>.Id`).

**Programmatic recipe.** The text `getScreen` dump **omits deeply-nested counters** (inside modals /
Tooltip / If branches), so traverse the *model*, not the dump:
- `List_Counter` instances are `OutSystems.Model.UI.Mobile.Widgets.IMobileBlockInstanceWidget` whose
  `SourceBlock.Name == "List_Counter"`; the target widget is a
  `ServiceStudio.Plugin.NRWidgets.ITableRecords` (or `IList`).
- Use **`eSpace.GetAllDescendantsOfType<T>()`** — `GetAllChildrenOfType` does **not** exist on `IESpace`.
- For each counter, pick the **smallest enclosing `ServiceStudio.Plugin.NRWidgets.IContainer`** that
  contains the counter **and** a `ITableRecords`, then
  `counter.SetArgumentValue(counter.SourceBlock.InputParameters.Named("StartIndex"), "List_Navigation_GetStartIndex(" + table.Name + ".Id)")`.
- This is a **security-inert** edit (pure UI arg rebind): `t2r_tools fastpath` accepts exactly this `StartIndex`
  rebind, so it qualifies for the lighter per-change review in
  [`../data-sensitivity.md`](../data-sensitivity.md) § "Security fast-path".

### F7 — the pager does nothing on the first click, the counter reads "1 to 0", or the list is empty after paging

**Confirmed at runtime** (after the fix the first click on page 2 changed the rows and the counter, page 1
came back, and the counter read "1 to <page size> of <total>"). The OSRM `List_Navigation` and `List_Counter` blocks work only when the screen
cooperates with the way the block remembers the start index. Four causes, often seen together on one module:

- **The first click is lost.** `List_Navigation` resets the stored start index of its table when its own Preparation runs, unless
  `List_Navigation_GetStartIndex(<Table>.Id, True)` ran before it (`True` is the *remember* flag). A screen that makes the call only
  inside its refresh handler loses the first click. Assign the list's `StartIndex` from the accessor **before the load, in the
  Preparation and again before the load in every refresh or search handler**:
  `<Aggregate or server output>.StartIndex = List_Navigation_GetStartIndex(<Table>.Id, True)`.
- **Use the id the pager stores.** `<Table>` is the widget the `List_Navigation` instance names in its `ListWidgetId` argument, and the
  `List_Navigation_ResetStartIndex` call must name the same one. A refresh that read the id of another widget (`ItemTable.Id` where
  the pager stored `TableContainer.Id`) always read start index 0.
- **`MaxRecords` and `LineCount` are the page size**, the Traditional `List_Navigation.LineCount`: on the
  `List_Navigation` and `List_Counter` instances, and as `MaxRecords` of the load. Never feed them from the start-index function: a
  list whose `MaxRecords` came from it showed one row and "1 to 0".
- **A list that never assigns `StartIndex`** pages through the client but loads page 1 every time: it needs the same assignment.

A server action that takes the paging values as arguments: `call.SetArgumentValue(call.Action.InputParameters.Named("MaxRecords"), "50")`.
Insert the assignment before the node that loads the list, in the flow's own spacing (`SKILL.md` § 5, "Where a new node goes"; move the
nodes at and below that row down first):

```csharp
// `act` = the screen action that holds the load (Preparation or the refresh handler), `load` = the node that fetches the list
var a = act.CreateNode<OutSystems.Model.Logic.Nodes.IAssignNode>();
a.Label = "Get List_Navigation_GetStartIndex before load";
a.HorizontalPosition = load.HorizontalPosition; a.VerticalPosition = load.VerticalPosition;
a.CreateAssignment("<Aggregate>.StartIndex", "List_Navigation_GetStartIndex(<Table>.Id, True)");
foreach (var c in load.IncomingConnectors.ToList()) { c.Target = a; }
a.Target = load;
```

**Check at runtime:** the first click on page 2 changes the rows and the counter, page 1 restores them, and the counter reads
`1 to <page size> of <total>`.

### Optional — native reconstruction (only when deliberately dropping OSRM)
Use **only** if the OSRM pagination block is genuinely broken/unwanted (not the default — this skill keeps
OSRM). Replace `List_Navigation` + `List_Counter` with a single OutSystemsUI **`Pagination`** block.
**Creation ordering** — create the LocalVariables and `OnPaginationNavigate` ScreenAction *before* the
Pagination widget that references them.
1. Add `StartIndex` (Integer, default 0) and `MaxRecords` (Integer, default matching Traditional `LineCount`) as LocalVariables (`state-variables.md` is the one place that decides this).
2. Set `ScreenAggregate.StartIndex = StartIndex` and `ScreenAggregate.MaxRecords = MaxRecords`.
3. Add the `OnPaginationNavigate` ScreenAction: one mandatory Integer InputParameter `NewStartIndex`, assigns `StartIndex = NewStartIndex`, then a `RefreshDataNode` on the aggregate with `MaxRecords`/`StartIndex` bound to the LocalVariables.
4. Replace the bottom navigation container with a single Pagination block instance (`UIBlockInstanceWidget`, SourceBlock `Pagination`): **Arguments** `MaxRecords`/`StartIndex` → the LocalVariables, `TotalCount` → `<Aggregate>.Count`; **EventHandler** `OnNavigate` → `OnPaginationNavigate`; **Placeholders** `Previous`/`Next` hold an `Icon`.
5. Remove the `List_Navigation` / `List_Counter` / `List_Navigation_GetStartIndex` references.

---

