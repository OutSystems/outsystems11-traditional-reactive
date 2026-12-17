## Roles & Permissions

**Copy the Traditional roles** (`security-tampering.md` rule 0): each converted screen keeps its Traditional screen's roles
and Anonymous setting, and each server action it calls checks those roles server-side. Never create a role, and never add or
remove a screen's roles, to fix a finding; a weakness the Traditional module already had is inherited design, reported to the
developer.

`CheckRole()` in a Reactive ScreenAction is fine for **UI show/hide** (it round-trips to the server and returns a client boolean), but it must **never** be the security *gate*. Any role-gated data read/write must be enforced inside a `ServerAction` (do the work / return the boolean there), called from the ScreenAction via `ExecuteServerActionNode`.

> Full two-layer security model (client UX check + server enforcement) is in [`../data-sensitivity.md`](../data-sensitivity.md) under **Roles and Permissions**. Always apply both layers.

> **CRITICAL — Anonymous-role REST exposure (severity `security`)**: Every `ScreenAggregate` and
> every `ServerAction` called via `ExecuteServerActionNode` from a screen with the
> **Anonymous** role is auto-published as a **public REST endpoint**. This means:
> - Migrating a Traditional screen to a Reactive screen with `Roles: ["Anonymous"]`
>   silently exposes every aggregate's underlying query and every wrapper Server Action
>   to unauthenticated callers — they are reachable without a session.
> - The role-fallback pattern below (lowest named role) MUST NOT default to
>   Anonymous. If the screen genuinely needs anonymous access, every aggregate and Server
>   Action it touches must be reviewed for whether anonymous read/write is acceptable.
> - Set `Roles` to a specific named role wherever possible. Use `Anonymous` only after
>   explicit security review.

> **CRITICAL — `CheckRole()` on the screen is UI-only**: A `Roles` field on a UIScreen
> blocks navigation, but inside a multi-role screen (the fallback pattern), an `IfWidget`
> driven by `CheckRole()` is **client-side cosmetic**. An attacker can flip the boolean
> in DevTools and reveal the hidden branch. Therefore: any **sensitive data** placed
> inside a hidden `IfWidget` branch is leaked. Only put sensitive content behind a
> separate `UIScreen` (with `Roles`) or behind a `ServerAction` that re-checks the role.

### Role-Gated Screen Structure Pattern

When a Traditional screen shows different content per role using conditional visibility
(`IfWidget` checking `CheckRole()` in the Preparation), the Reactive migration must **split
it into separate UIScreens** — one per role. Do not replicate the conditional-visibility
approach in Reactive; the client-side boolean that controls the `IfWidget` can be tampered
with in browser DevTools.

**Detecting split boundaries:**
1. Scan the Traditional Preparation for `AssignNode` where `Value` calls `Check<X>Role()`.
   Track the variable name (e.g., `IsAdmin`).
2. Scan the widget tree for `IfWidget` nodes whose `Condition` references that variable.
   Each such `IfWidget` is a split boundary.

**Classifying widgets for the split:**
- Widgets **outside** any role-gated `IfWidget` → shared content → goes to **all** resulting screens
- Widgets inside the `TrueBranch` of `IfWidget[Condition=IsAdmin]` → role-specific screen only
- Widgets inside the `FalseBranch` (or outside the `IfWidget`) → general screen
- If there is no `FalseBranch`: the general screen gets everything except the `TrueBranch`
  content; the role-specific screen gets shared content **plus** the `TrueBranch` content
- **Data dependencies follow the widgets** — if a role-specific widget references
  `GetAdminStats.List.Current`, that aggregate moves to the role-specific screen.
  Shared aggregates (referenced by widgets on both screens) are duplicated to both.

**Three-part pattern:**

1. **Separate screens per role** — one `UIScreen` per role, each containing only the widgets
   relevant to that audience. The admin screen includes the full admin experience (not just the
   admin-only widgets).
2. **`Roles` field on each UIScreen** — platform-enforced at navigation time and on every server
   call the screen makes (its aggregates, data actions and the server actions its screen actions
   call). Users without the required role are blocked before the screen loads and before any of
   those calls runs. A server action that a block or a client action also calls is not covered
   by it: that action checks the role itself.
3. **Navigation routing** — a "gateway" ScreenAction on the general screen calls a
   `ServerAction` that checks the user's role, reads the result, and routes to the correct
   role-specific screen via `DestinationNode`. Only the general screen has this routing logic;
   the role-specific screen does **not** redirect back.

**Surface as a finding (feeds the final report):** When a screen is split, record: `⚠️ ROLE-SPLIT:
<OriginalScreenName> split into <N> screens (<list of new screen names>) based on role-gated IfWidget
boundaries. Review the split to confirm widget and data-dependency placement is correct.`

> For CheckRole() extraction mechanics (moving from ScreenAction to ServerAction), see the
> rule above. For the full two-layer security model, see
> [`../data-sensitivity.md`](../data-sensitivity.md) under **Roles and Permissions — Migration Rules**.

**Before — Traditional** (single `WebScreen` `Dashboard`, `Roles: ["Registered"]`, conditional visibility):
- Preparation flow: `StartNode` → `AssignNode CheckRole` that assigns `IsAdmin = CheckAdminRole()` → `AggregateNode GetDashboardData` → `EndNode`.
- Widget tree: a `Container RegularContent` (regular-user widgets), plus an `IfWidget AdminSection` with `Condition: IsAdmin` whose `TrueBranch` holds the admin-only widgets.

**After — Reactive** (separate screens + navigation routing). Build all three objects in the `applyModelApiCode` body, ordered so referenced objects exist first — create the `CheckDashboardRole` ServerAction and the `DashboardAdmin` screen before wiring the `Dashboard` screen's routing that references them:

Screen 1 — regular users, `UIScreen Dashboard`, `Roles: ["Registered"]`:
- ScreenAggregate `GetDashboardData` fetched at start.
- ScreenAction `OnInitialize` (gateway routing): `StartNode` → `ExecuteServerActionNode CheckRole` calling ServerAction `CheckDashboardRole` → `IfNode IfAdmin` with `Condition: CheckRole.IsAdmin` (`True` → `DestinationNode GoToAdmin` navigating to `DashboardAdmin`; `False` → `EndNode`).
- Widget tree: `Container RegularContent` (regular-user widgets) only.

Screen 2 — admin users, `UIScreen DashboardAdmin`, `Roles: ["Admin"]`:
- ScreenAggregate `GetAdminDashboardData` fetched at start.
- Widget tree: `Container RegularContent` (regular-user widgets) plus `Container AdminContent` (admin-only widgets).

ServerAction for the role check, `CheckDashboardRole`:
- Output parameter `IsAdmin` (Boolean).
- Nodes: `StartNode` → `AssignNode AssignRole` assigning `IsAdmin = CheckAdminRole()` → `EndNode`.

See the `servicestudio-mcp-oml` skill for the exact Model API calls to create screens, aggregates, actions, parameters, and nodes.

**Fallback — when splitting is impractical:**

A clean split is not always possible: deeply interleaved role checks (individual form fields
gated by role), a single small element (one "Delete" button) visible only to admins, shared
form state across roles, or 3+ overlapping role combinations on the same screen.

When a screen cannot be cleanly split, apply this minimum-security pattern instead:
1. Keep a single `UIScreen` with `Roles` set to the lowest named role that every intended user holds (for example `Registered`). Never `Anonymous` unless the Traditional screen was Anonymous and every aggregate and ServerAction it touches has been reviewed (see the Anonymous note above)
2. Move all role-conditional **data fetching** into separate `ServerAction`s — do not fetch
   role-specific data in shared `ScreenAggregate`s. Each `ServerAction` must call
   `CheckRole()` before returning the data.
3. `IfWidget` visibility is acceptable for **UI cosmetics only** (show/hide a button) as long
   as no sensitive data is exposed in the hidden branch
4. All **write operations** gated by role must have `CheckRole()` inside the `ServerAction`
   (this is already covered by the extraction rule above)

**Surface as a finding (feeds the final report):** When the fallback is used instead of a
full split, record: `⚠️ ROLE-FALLBACK: <ScreenName> has role-gated
content but could not be cleanly split (<reason: interleaved role checks | single-element
visibility | shared form state | overlapping roles>). Applied minimum-security fallback:
role-gated data moved to ServerActions, IfWidget kept for UI-only visibility. Manual review
required to confirm no sensitive data is exposed in hidden branches.`

Worked fallback shape: `Item_Detail` keeps a single screen — its role-gated audit-log data is moved into a `ServerAction` (which calls `CheckRole()` before returning), while an `IfWidget` is kept only for a cosmetic admin-only button.

---

