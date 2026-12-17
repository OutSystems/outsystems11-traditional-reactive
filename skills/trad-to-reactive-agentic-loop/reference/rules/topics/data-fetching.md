## Data Fetching

> **Applies when the converted screen still has a `Preparation` flow.** If the converter already
> produced a `ScreenAggregate`/`DataAction`, verify it against the rules below and fix it in place —
> don't recreate it.

**Preparation → ScreenAggregate / Data Action**
- Preparation with only an aggregate → replace with `ScreenAggregate` (`Fetch: "AtStart"`).
- Preparation with **meaningful** logic → `DataAction` + `ServerAction`. "Meaningful" = an `IfNode` with a non-empty `Condition`, an `ExecuteServerActionNode` with an `Action` set, an `AssignNode` with at least one populated Assignment, or any node that does real work. No-op nodes don't count — empty AssignNodes, ExecuteServerActionNodes with no Action, conditionless IfNodes, StartNode/EndNode are scaffolding the developer never filled in. If removing the "logic" node wouldn't change behaviour, it's a no-op.
- **ScreenAggregate**: if one already exists on the screen, modify it in place — don't add a second aggregate.

**Creation ordering (CRITICAL)**: create objects before the things that reference them — ScreenAggregates and LocalVariables first, then the ScreenActions (`OnSearch`/`OnSort`/`OnPaginationNavigate`) that use them, then the widgets that reference those actions. (When batching into one `applyModelApiCode` body, emit the statements in this order.)

**DataAction preservation — complex aggregates with joins**: If the Reactive screen already has a DataAction whose aggregate joins multiple sources, **do not convert it to a ScreenAggregate — fix it in place**:
1. Add output parameter(s) to the DataAction (required or it is invalid)
2. Replace every `Session.*` in filter conditions and ScreenAction assignments with the corresponding `LocalVariable`
3. Set `RefreshDataNode.DataSource` to the DataAction name (not the inner AggregateNode name); wire `MaxRecords`/`StartIndex`

**Aggregate Filter Preservation (CRITICAL)**
Every filter in the Traditional Preparation aggregate must be preserved exactly in the Reactive `ScreenAggregate`. Commonly dropped filters:
- `User.Is_Active = True`
- Multi-field search across Name, Username, Email, MobilePhone
- Session variable references → replace with `LocalVariable` but keep filter logic

Preserve filters exactly; the aggregate's selected attributes are minimised separately ([`../data-sensitivity.md`](../data-sensitivity.md), "Attribute-level minimization").
Traditional filter (preserve exactly):
```
User.Is_Active = True
AND (User.Name like "%" + SearchKeyword + "%" OR User.Username like "%" + SearchKeyword + "%"
  OR User.Email like "%" + SearchKeyword + "%" OR User.MobilePhone like "%" + SearchKeyword + "%")
```

**Lifecycle Wiring**
- Primary data aggregates: `Fetch: "AtStart"`
- Conditional/secondary data: `Fetch: "OnDemand"`
- After save: add `RefreshDataNode` in the `ScreenAction` to re-trigger the `ScreenAggregate`

**Aggregate vs Data Action — runtime location**

A `ScreenAggregate` is a **server-side query** (the SQL runs on the database). The variable values in its filter
and sort (`LocalVariable`, `ClientVariable`, `InputParameter`) are supplied by the client and are **untrusted**: they must
never decide whose data is returned ([`../data-sensitivity.md`](../data-sensitivity.md), "Correct Pattern for Data
Owned by the Current User"). A built-in such as `GetUserId()` is evaluated on the server from the session, so putting
`GetUserId()` inside the aggregate's filter is a valid user scope (OutSystems: "A common good practice is to place the
GetUserId() inside the aggregate.", Reactive Web Security Best Practices, https://success.outsystems.com/documentation/best_practices/security/reactive_web_security_best_practices/, checked 15 Oct 2026). A `DataAction` is a **server-side** action whose body runs entirely on the server.
This affects what expressions you can use inside each:
- A `ScreenAggregate` filter cannot reference `Session.*`, encryption helpers or other server-only functions; it can
  use `LocalVariable`, `ClientVariable`, `InputParameter`, client-callable functions and `GetUserId()`.
- A `DataAction` body can call `ServerAction`s, encrypt/decrypt, read site properties, and use `GetUserId()`.
  Use a `DataAction` when the filter or body needs anything server-only.

**Post-fetch logic — use `OnAfterFetch`, not `OnReady`/`OnRender`**

For "do something once the data is ready" (e.g. assign first record to a `LocalVariable`,
chain a dependent fetch), wire the work into the aggregate or data action's
`OnAfterFetch` event. This event fires after the fetch completes but **before** the
data is rendered, so widget DOM state is not yet available.

**Loading and error state — runtime properties**

Each `ScreenAggregate` / `DataAction` exposes:
- `<Name>.IsDataFetched` — boolean, `True` once the fetch has completed at least once.
  Use this to gate widgets that must not render until data arrives.
- `<Name>.HasFetchError` — boolean, `True` when the last fetch raised. Use this to drive
  error-state UI (`If(GetUsers.HasFetchError, ...)`).
- `<Name>.IsLoading` — boolean, `True` while a fetch is in flight. Use this for
  spinners or skeleton states.

Do not write polling/timing logic to detect fetch completion — use these properties.

---

