## WebBlock Conversion

This topic applies when the unit being fixed is a **WebBlock** rather than a screen. WebBlock conversion uses the same widget-mapping rules as screens for the inner widget tree, but the block's public surface and lifecycle differ from a screen's. **Do not apply screen-specific rules** (Preparation classification, OnStart DataAction, MainContent placeholder semantics, `Save` ScreenAction patterns, etc.) to a block — none of those concepts exist on a block.

### Block vs Screen — what's different

| Concept | Screen | Block |
|---|---|---|
| Top-level node `Object` | `UIScreen` / `WebScreen` | `UIBlock` / `WebBlock` |
| Preparation flow | Yes (handled by `Preparation → ScreenAggregate / Data Action` rule) | **No** — blocks have no Preparation |
| OnStart DataAction | Yes (when Preparation has server-only logic) | **No** — blocks have no DataAction lifecycle |
| MainContent placeholder | Yes (the layout's content slot) | **No** — block placeholders are user-defined and arbitrary |
| Public surface | URL parameters | **Properties + OutputParameters + CustomEvents + Placeholders** |
| Consumers | Other screens (rare; usually leaf) | Every screen / block that places a `UIBlockInstanceWidget` for this block |

### The public surface — PRESERVE EVERY NAME

A WebBlock's contract with its consumers is the set of named **Properties** (Input Parameters), **Output Parameters**, **Custom Events**, and **Placeholders** it exposes. Every screen that uses the block binds to those names. Renaming or dropping any of them silently breaks every consumer at compile time.

**Hard rule:** the converted Reactive block MUST keep every Property / OutputParameter / CustomEvent / Placeholder name from the Traditional source. You may:
- **Add** new helper LocalVariables, ScreenActions, or nested widgets inside the block.
- **Change** internal widget kinds (e.g. `ExpressionWidget` → `Expression`, `WebBlockInstanceWidget` → `UIBlockInstanceWidget`) per the standard widget-mapping rules.
- **Reorder** widgets within their containers.

You may NOT:
- Rename a Property (e.g. `ItemId` → `ItemIdentifier`).
- Drop an OutputParameter.
- Rename a CustomEvent or change its parameters list.
- Rename a Placeholder.

Keep the block's public contract (Input/Output Parameters, Events, Placeholders) intact — renaming or dropping any of them breaks every consumer; verify with `getValidationMessages` after the edit. Better to produce a smaller correct edit than a larger one that breaks consumers.

### Block lifecycle equivalents

Traditional blocks expose a `Postback` custom event used during full-page submit cycles. In Reactive there is no postback; the equivalent is to convert any `Postback`-driven logic into a normal `CustomEvent` that the consumer screen handles via an event handler. Don't drop the event — preserve its name and parameter list.

### Widget tree conversion

The widget tree inside the block is governed by exactly the same `widget-mapping.md` rules as a screen's widget tree. All Bucket A renames, Bucket B parameter mappings, anchor-style Link → Container rules, DatePicker inner-Input wiring, etc. apply identically.

The block does NOT have a "MainContent" placeholder — its placeholders are whatever the user defined (e.g. `Header`, `Footer`, `Content` and others). When emitting widgets that fill a placeholder, target the placeholder by its actual `Name` / `TemplateName`, not by `MainContent`.

### LocalVariables inside the block

Blocks can have their own LocalVariables (scoped to the block, not shared with the host screen). Preserve all of them by name and type. The dead-Preparation trimmer does not apply to blocks (blocks have no Preparation).

### Locating the block

Identify the block by its flow name and block name (from `getWebBlockNames` / the validation ledger). Addressing the target object by name is handled by the Model API — see the `servicestudio-mcp-oml` skill.

### When the block contains UIBlockInstanceWidgets

If the block under conversion places instances of other blocks (e.g. a `MapSelectorWB` block instance), convert those nested blocks **before** this one so their dependencies exist first. Once a nested block is converted to a Reactive `UIBlock`, reference it as a `UIBlockInstanceWidget` with the same `SourceBlock` value the Traditional source used — the name is preserved at the dependency-conversion step.
