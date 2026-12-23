## Actions & Logic

> **Security note**: Classify data using [`../data-sensitivity.md`](../data-sensitivity.md) before deciding where logic runs. Any logic that reads/writes L2/L3 data, checks a role, calls an external service, or writes to the database **must** run in a `ServerAction`.

**Client/Server Split**
- Client-side (ScreenAction): navigation, UI state assignments, `RefreshDataNode`, `MessageNode`
- Server-side (ServerAction): entity actions, database reads/writes, business logic, `User_Login`, `CheckRole()`

Any entity action (`CreateEntity`, `UpdateEntity`, `DeleteEntity`, `CreateOrUpdateUser`) must move to a `ServerAction`.

**AjaxRefreshNode → RefreshDataNode**: replace each `AjaxRefreshNode` with a `RefreshDataNode` targeting the same data source (e.g. `GetUsers`) and forwarding the same pagination arguments (`MaxRecords`, `StartIndex`).

**Composite Action → Multiple Focused Actions**

| Traditional | Reactive |
|---|---|
| `RefreshUserTable(ResetFilters, ResetPagination)` | `OnSearch` — reset `StartIndex`, call `RefreshDataNode` |
| | `OnSort(SortBy)` — toggle `TableSort`, reset `StartIndex`, call `RefreshDataNode` |
| | `OnPaginationNavigate(NewStartIndex)` — set `StartIndex`, call `RefreshDataNode` |

**TableSort variable (REQUIRED for sorting)**: When the Traditional screen has `List_SortColumn` blocks or any sortable table, you MUST add a `TableSort` LocalVariable to persist sort state — a `Text` variable defaulting to the empty string (`""`), scoped to the screen. Then reference `TableSort` in the ScreenAggregate's dynamic `Sort` property, and update it in `OnSort`.

> **SECURITY — sort sanitization (severity `security`)**: `TableSort` is concatenated into the
> aggregate's `Sort` expression. If the aggregate's underlying source is a **SQL query**
> (advanced query, not a plain Aggregate over an Entity), unsanitized `TableSort`
> becomes a **SQL injection vector**. A `LocalVariable` is still a value the client supplies (any request can carry
> any value), so the control is an **allow-list applied at the point the Sort expression is built**: map the
> incoming value to a column-name literal you control and never concatenate the variable as received. In the
> generated `OnSort` action assign only such literals (e.g. `TableSort = "User.Name"` from a hard-coded literal
> tied to a `HeaderCell.SortAttribute`); for SQL-query data sources use an allow-list `IfNode` chain that maps
> incoming `SortBy` to a known-safe literal. `TableSort` is a screen `LocalVariable`, not a `ClientVariable`, for
> consistency with the other paging state and so that it is not kept in the browser's local storage
> (`state-variables.md` says where each paging and sort variable lives).
> The allow-list accepts **every spelling the sort value arrives in**: a Reactive `HeaderCell.SortAttribute` sends
> `Entity.Attribute` (for example `Customer.Name`), while an aggregate sort and code written for the Traditional screen use
> `{Entity}.[Attribute]`, each with an optional ` DESC`. Map both forms of each allowed column to one literal; a list
> that knows only one form sends every header click to the fallback, so sorting looks dead (and costs a
> merge, a publish and runtime passes to find). The runtime pass brief clicks each sortable header once to confirm it.

`OnSort` toggle pattern:
```
IfNode: TableSort = SortBy and SortBy <> ""
  True → Assign: TableSort = SortBy + " DESC"
  False → Assign: TableSort = SortBy
Assign: StartIndex = 0
RefreshDataNode: GetUsers
```

In one `applyModelApiCode` body: create the `TableSort` LocalVariable, set the aggregate's dynamic `Sort` to reference it, and add the `OnSort` action with the IfNode toggle.

### Complex Composite Action Patterns

Real apps often have more complex composite actions than the basic CRUD case above. Apply the same splitting principle — one focused action per user gesture:

| Traditional | Reactive |
|---|---|
| `RefreshTable(StatusFilter)` with dropdown | `OnStatusFilterChange` — set `StatusFilter` LocalVariable, reset `StartIndex = 0`, call `RefreshDataNode` |
| `RefreshTable(ResetFilters, ResetPagination, SortColumn)` with 3+ boolean flags | Split into `OnSearch`, `OnSort`, `OnPaginationNavigate`, `OnReset` — each action resets only its own state |
| Single action refreshing table + stats aggregates | Each focused action calls **all** dependent `RefreshDataNode`s — e.g., `OnSearch` refreshes both `GetUsers` and `GetUserStats` |

Multi-aggregate refresh pattern:
```
OnSearch:
  Assign: StartIndex = 0
  RefreshDataNode: GetUsers (MaxRecords, StartIndex)
  RefreshDataNode: GetUserStats
```

> **Key rule**: If the Traditional action refreshes N aggregates, every Reactive focused action
> that changes filter/sort/pagination state must also refresh all N aggregates.

Worked shape: `OnSearch` and `OnDateFilterChange` each reset their own state and then refresh **both** `GetItems` and `GetItemStats`.

**Save Action Reconstruction (CRITICAL)** — always reconstruct; auto-generated is always broken:

1. Form validation: `IfNode: Form1.Valid → proceed | False → EndNode`
2. Server call: `ExecuteServerActionNode` calling a **ServerAction wrapper** (e.g. `CreateOrUpdateUser_Server`) that internally calls the entity action (`CreateOrUpdateUser`). **NEVER call entity actions (`CreateEntity`, `UpdateEntity`, `DeleteEntity`, `CreateOrUpdateUser`) directly from a ScreenAction** — this exposes database operations client-side and triggers the validation warning: *"Security Warning: You're exposing a database operation in the client side."*
3. Success feedback: `MessageNode` (Success)
4. Navigation: `DestinationNode → Users screen`
5. Exception handling: `ExceptionHandler` inside the `ServerAction` wrapper for server-side errors; an additional `ExceptionHandler` MAY be added in the `ScreenAction` to catch client-side exceptions and surface a user message (see "Exception Handling" below).
6. Custom validation (e.g. `EmailAddressValidate()`): reproduce client-side `IfNode` or inside `ServerAction`. For per-field validation, use the `<Input>.Valid` + `<Input>.ValidationMessage` contract:
   ```
   IfNode: Not EmailAddressValidate(EmailInput.Variable)
     True → AssignNode:
              EmailInput.Valid = False
              EmailInput.ValidationMessage = "Please enter a valid email address."
            → EndNode
     False → continue to server call
   ```
   Setting `<Input>.Valid = False` on any field flips `Form1.Valid` to `False`, so a
   subsequent `IfNode: Form1.Valid` check will short-circuit save.

If a `ServerAction` wrapper for the entity action already exists in the Reactive app's ServerActions, point the `ExecuteServerActionNode` at it — check the app's existing ServerActions first. If none exists, create one via `applyModelApiCode`. The wrapper's shape: named `<Entity><Verb>` (e.g. `UserCreateOrUpdate`, `ItemUpdate`), with the InputParameters the entity action needs and Nodes that call the entity action (`CreateOrUpdateUser`, `UpdateEntity`, …) internally.

**Folder placement**: place the wrapper in a `Folder` named after the **entity it operates on** (e.g. `UserCreateOrUpdate` operating on `User` → `Folder: "User"`; `ItemUpdate` operating on `Item` → `Folder: "Item"`). If a ServerActions Folder with that entity name does not already exist, create it first, then create the wrapper referencing that Folder so it lands inside it rather than at the module root.

Because the wrapper references its Folder, and the `ExecuteServerActionNode` references the wrapper, order the statements in the `applyModelApiCode` body so each object is created before anything that references it: Folder first (skip if it already exists), then the wrapper ServerAction, then wire the `ExecuteServerActionNode`. See the `servicestudio-mcp-oml` skill for the exact Model API calls to create folders, actions, parameters, and nodes.

Remove the auto-generated placeholder `MessageNode` ("Navigate to another screen or implement...").

**Exception Handling**: Reactive supports `ExceptionHandler` flows in **both** `ServerAction` and `ScreenAction`. Use them as follows:
- **Server-side** (`ServerAction`): catch entity/database/integration errors, log if needed,
  return an error output parameter. The full exception object (with `Abort Transaction`)
  is available only on the server side.
- **Client-side** (`ScreenAction`): catch errors raised by `ExecuteServerActionNode` calls
  or client-side raises. The `Abort Transaction` property is **not available** client-side
  (transactions are server-only). Use the client-side handler to display a `MessageNode`
  (error feedback) and recover UI state — do not try to abort or commit anything.
- **Per-UIFlow** (`OnException` flow on the UIFlow): a fallback handler that runs when
  no screen-level handler matches. Use for app-wide error pages or telemetry.

Server-side exceptions still cannot propagate raw to the client — return error output
parameters from the `ServerAction` so the `ScreenAction` can surface them. The client-side
handler catches **client-side raises and platform errors** (network failure, validation
faults, etc.), not server exceptions caught by the server handler.

### Replacing a lookup with an expression
When a fix replaces a lookup (an entity `Get<Entity>(Id)`, a static-entity getter, a call that returns a label) with an
expression built from literals or comparisons, for example a chain of `If(X = Entities.T.A, "A", If(...))`:
- the result must match the lookup's for **every** input, including the empty or null identifier and a value the chain does not
  list. The final `else` gives what the lookup gave then (usually `""` or the type's default), never the last listed value;
- read the record values the chain copies (labels, attributes) from the entity itself, in this module or its reference
  (`eSpace.References`), and check them before writing the literals.

### Conversion residuals (separate file)

Recipes for converter leftovers that apply to only some modules live in [`conversion-residuals.md`](conversion-residuals.md):
`Feedback_Message` server-action calls left `Action = null`; `mapTo` entries dropped from a Structure assignment;
`Can't identify '<Aggregate>'` after a branch merge; a `RaiseException` that lost its RoleException; a Timer timeout over
60 minutes; Advanced SQL naming an unknown attribute; a referenced RichWidgets/System action or function left unknown
(`RecentItem_Add`, `Popup_Upload_GetFile`, `GetApplicationName`, ...). Read it only when `t2r_tools cluster` or the validation messages
show one of these signatures: `RequiredPropertyValue_PropertyIn_WithPrevious`,
`ExpressionInvalidExpressionTypeWithTypeConversion`, `AttributeMappingRequiredExpression`, `Can't identify`,
`Exception must be set`, `InvalidPropertyValue_PropSmaller`, `InvalidSQL_UnknownAttribute`, `ExpressionUnknownFunction`.

---

