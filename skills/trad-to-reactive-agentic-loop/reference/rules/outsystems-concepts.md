# OutSystems Domain Concepts

This file covers the OutSystems **object model** — the concepts, vocabulary,
and containment hierarchy used throughout the codebase.

> **Scope**: this file is the *conceptual vocabulary*. The exact Model API
> type/property surface (class names, method signatures) is documented by the
> `servicestudio-mcp-oml` skill, and the MCP read tools (`getScreen`,
> `getDataModel`, `getServerAction`, etc.) return Model API **C# code** for the
> objects you inspect. Use this file to understand *what each object is* and how
> objects nest; use those sources for the precise API you call through
> `applyModelApiCode`.

## OML File

An **OML** (OutSystems Module) file is a binary file that stores a complete
OutSystems application module. It contains all the app's metadata, logic,
data model, and UI in a proprietary binary format. The `OutSystems.ModelAPI`
library loads and saves `.oml` files as `IESpace` objects.

## IESpace (the module)

`IESpace` is the top-level model object for an OutSystems module — it represents
the whole application module and is the root of the object hierarchy.

Key top-level collections:

| Collection | Contains |
|---|---|
| `UIFlows` | Reactive/ODC UI flows (screens, blocks, emails) |
| `TraditionalFlows` | Traditional (WebResponsive) UI flows |
| `Entities` | Database entities and static entities |
| `ServerActions` | Server-side action logic |
| `ClientActions` | Client-side (JavaScript) action logic |
| `References` | Public elements referenced from other modules |
| `Structures` | Data structure definitions |
| `Resources` | Static files (images, scripts, etc.) |
| `Roles` | Application roles |
| `Settings` | Site properties (app-level settings) |
| `Timers` | Scheduled tasks |
| `ServiceAPIs` | Exposed REST/SOAP endpoints |
| `Integrations` | Consumed REST/SOAP services |

## App Types

`AppType` distinguishes the runtime style of the module:
- **`Reactive`** — CrossDevice apps. Uses `UIFlows`.
- **`Traditional`** — WebResponsive apps. Uses `TraditionalFlows`.

## Entities

An **Entity** maps to a database table.

| Kind | Meaning |
|---|---|
| Server entity | Regular database entity |
| Static entity | Enum-like entity with fixed records |
| Referenced entity | A read-only entity imported from another module |

- Entities have `Attributes` (columns).
- Each entity automatically gets CRUD `EntityActions` (Create, Read, Update, Delete).
- Almost all entities have an `Id` attribute as their identifier.
- At most one attribute can be of type `BinaryData`.
- Referenced entities are read-only; their entity actions cannot be called to modify them.

## UI Flows and Screens

A **UIFlow** groups screens and blocks. Typical flows: `MainFlow`, `Common`,
`Emails`, `Layouts`.

| Object type | Meaning |
|---|---|
| `UIFlow` | Flow container for screens/blocks |
| `UIScreen` | A screen (page) |
| `UIBlock` | A reusable UI component |
| `UIEmail` | An email template |
| `UITheme` | A theme definition |

Screens and blocks contain:
- `LocalVariables` — screen-scoped variables
- `InputParameters` — parameters passed to the screen
- `ScreenAggregates` — data fetched for the screen
- `ScreenActions` — event handlers and local actions
- `Widgets` — the UI widget tree

## Widgets

The UI is built as a tree of widgets. Key widget types:

| Object type | Meaning |
|---|---|
| `Container` | Generic HTML div; has `content` child list |
| `Input` | Text input; binds to a variable via `Variable` |
| `Button` | Clickable button |
| `Link` | Hyperlink |
| `Dropdown` | Select/combo box |
| `UIBlockInstanceWidget` | Instance of a block; has `PlaceholdersContent` |
| `TableRecords` | Repeating table; has `row` and `headerRow` children |
| `List` | Repeating list; has `listItem` children |
| `Image` (IImageWidget) | Image widget |
| `*Signature` | Referenced widget from a library |

Widget positioning uses a **12-column grid**:
- `Width` — number of columns (e.g. `"3 col"`, `"(fill parent)"`)
- `MarginLeft` — left gutter; `"Adaptive"` auto-gutters non-full-width widgets
- `Style` — CSS class expression (runtime-evaluated; must be quoted, e.g. `"\"card\""`)
- `ExtendedClass` — CSS utility classes passed as expression to blocks

Blocks (`UIBlockInstanceWidget`) do **not** have `Width`, `MarginTop`, `Style`,
or `CustomStyle`. Use their arguments or wrap in a `Container` to style them.

## Actions and Nodes

Actions are visual flow diagrams. Nodes are stored in a **flat list** and linked
by `Target` references (not nested). To read an action, start from `StartNode`
and follow `Target` chains.

### Node types

| Object type | Description | Final? |
|---|---|---|
| `StartNode` | Entry point; every action has exactly one | No |
| `AssignNode` | Variable assignments | No |
| `IfNode` | Branch; has `Target` (true) and `FalseTarget` | No |
| `ForEachNode` | Loop; has `Target` (body) and `CycleTarget` | No |
| `SwitchNode` | Multi-branch; has `SwitchConditions` with `Target` | No |
| `AggregateNode` | Inline aggregate query | No |
| `RunServerActionNode` | Calls a server action | No |
| `RunClientActionNode` | Calls a client action | No |
| `RefreshDataNode` | Refreshes a screen aggregate | No |
| `DestinationNode` | Navigate to screen (Screen/Client actions) | Yes |
| `DownloadNode` | Send file download (Screen/Client actions) | Yes |
| `MessageNode` | Show feedback message (Screen/ClientActions) | No |
| `EndNode` | End of flow | Yes |
| `RaiseExceptionNode` | Throws an exception | Yes |
| `ExceptionHandler` | Global try/catch for an action scope | — |

**Final nodes** (`EndNode`, `RaiseExceptionNode`, `DownloadNode`, `DestinationNode`)
have no `Target` property.

`ExceptionHandler` graphs must be independent — they never rejoin the main flow.

### Action types

| Object type | Where it lives | Notes |
|---|---|---|
| `ServerAction` | top-level `ServerActions` | Runs server-side |
| `ClientAction` | top-level `ClientActions` | Runs client-side (JS) |
| `ScreenAction` | inside a `UIScreen` | Event handlers |
| `EntityAction` | auto-generated per entity | Create/Read/Update/Delete |

Special nodes only available in specific action types:
- `DownloadNode`, `DestinationNode`, `MessageNode` — ScreenActions and ClientActions
- `RecordListToExcelNode`, `ExcelToRecordListNode`, `SendEmailNode` — ServerActions

## Aggregates

An **Aggregate** is a visual query builder. Key properties:
- `Sources` — the entities/structures being queried
- `Filters` — WHERE conditions
- `Sorts` — ORDER BY expressions
- `MaxRecords` — LIMIT
- When empty, `.Current` is an empty record (not null).

`ScreenAggregate` — aggregate defined directly on a screen, fetched at start or
on demand.

## References

When an element is imported from another module, its type name ends with
`Signature` (e.g. `UIBlockInstanceWidgetSignature`, `ServerEntitySignature`).
These objects are **read-only** — you can reference them but not modify them.

## Containment Hierarchy (top-level shape)

The module (`IESpace`) is the root. It holds top-level collections such as
`UIFlows`, `Entities`, `ServerActions`, `ClientActions`, and `References`.
A `UIFlow` contains screens/blocks (`UIScreen`, `UIBlock`, `UIEmail`); each
`UIScreen` in turn contains `LocalVariables`, `InputParameters`,
`ScreenAggregates`, `ScreenActions`, and a `Widgets` tree. An entity
(`ServerEntity`, `StaticEntity`) contains `Attributes`. Use the MCP read tools
(`getScreen`, `getDataModel`, `getServerAction`, etc.) to inspect these objects
as Model API C#, and the `servicestudio-mcp-oml` skill for the exact
type/property surface you mutate via `applyModelApiCode`.
