## Screen and Block Lifecycle Events

These events fire on **both Screens and Blocks** (with one Block-only exception:
`OnParametersChanged`). Pick the event by what you need from it, not by file location.

| Event | When | Notes |
|---|---|---|
| `OnInitialize` | Before the Screen/Block renders, before data fetch | Use for: setting LocalVariables to initial values, validating navigation input parameters. DO NOT touch widget DOM here — it doesn't exist yet. |
| `OnReady` | After the Screen/Block DOM is built, **before the transition starts** | Use for: third-party JS init that needs DOM, focus-on-load. The transition (page enter animation) has not run yet. |
| `OnRender` | After `OnReady` and after **every** data change that re-renders the tree | Fires often; keep handlers cheap. |
| `OnAfterFetch` | Right after a `ScreenAggregate` / `DataAction` finishes fetching, **before the data is rendered** | Use for: assigning first/last record to a variable, chaining a dependent fetch, computing derived state. Widget DOM is NOT yet updated with the new data — do not query it here. |
| `OnParametersChanged` | **Blocks only** — fires when the parent re-renders the block with new InputParameter values | Required hook for parent→child propagation (see Block Event Wiring). |
| `OnDestroy` | Before Screen/Block is removed from DOM | Use for: tearing down third-party JS, clearing intervals. |

Child → parent communication: replace `NotifyWidget`/`NotifyGetMessage` with a Block `Event` declared on the block, subscribed to by the parent screen's handler.

**Parent block re-fetching after child Block Event** (CRITICAL): when a child block fires
a Block Event that mutates server state (e.g. `OnSaved` after a save), the parent's
handler typically calls `RefreshDataNode` to update parent aggregates. If the **parent
itself is a block** that exposes those values to its own parent, the parent block must
also re-fetch. The canonical wiring: the grand-parent re-renders the parent block with
updated InputParameters → parent block's `OnParametersChanged` fires → parent
`OnParametersChanged` action calls `RefreshDataNode` on the dependent aggregates. Without
this, refreshes "stop one block up" and grandchild widgets show stale data.

### Block Event Wiring Pattern (CRITICAL)

Traditional `NotifyWidget`/`OnNotify` wiring does not exist in Reactive. Reconstruct
child→parent communication using Reactive **Block Events** via `applyModelApiCode`
(see the `servicestudio-mcp-oml` skill for the exact Model API surface). Three pieces
of wiring are required:

1. **Block declares the Event.** On the block (e.g. `ItemEditor`), declare a Block
   `Event` such as `OnSaved`. Inside the block's ScreenAction that mutated server state
   (e.g. `SaveItem`, which runs the `CreateOrUpdateItem_Server` server action), add a
   `TriggerNode` that raises that `OnSaved` event after the save completes. This
   replaces the Traditional `RunClientActionNode` calls to `Popup_Editor_Notify`.

2. **Parent subscribes via EventHandler.** On the parent screen's block instance
   (`UIBlockInstanceWidget` for `ItemEditor`), add an `EventHandler` mapping the block's
   `OnSaved` event to a handler ScreenAction (e.g. `HandleItemSaved`). This replaces the
   Traditional `OnNotify` mapping.

3. **Handler ScreenAction refreshes data.** The `HandleItemSaved` ScreenAction calls a
   `RefreshDataNode` on the parent's data source (e.g. `GetItems`) so the parent updates
   after the child's change.

To pass data from block to parent, add `InputParameters` to the block `Event` and
matching `Arguments` on the parent's `EventHandler`.

**Creation ordering**: declare the block `Event` and create the handler ScreenAction
before referencing them from the `TriggerNode` / `EventHandler`. Order the statements
in the `applyModelApiCode` body so each object exists before it is referenced.

---

