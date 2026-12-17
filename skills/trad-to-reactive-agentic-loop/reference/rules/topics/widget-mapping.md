## Traditional Widget → Reactive Widget Mapping

System widgets (Button, Input, Container, etc.) convert correctly. The mappings below cover
**compound blocks** from Traditional RichWidgets and OutSystemsUIWeb → native Reactive /
OutSystemsUI equivalents.

> **A stand-in left in the `ToBeFixed` flow, or an action the module no longer finds**, has its Reactive
> equivalent in a library the module may not reference yet (`OutSystemsUI`, `OutSystemsReactiveMigration`, `OutSystemsCharts`) or in a
> native widget. Finding it, adding the dependency and rewiring are in
> [`../../dependency-mappings.md`](../../dependency-mappings.md); read it before reporting "no equivalent".

> **Reading the examples below**: property names are the Model API setter names; `{Object: ...}` braces only name the
> property set, so set each as `widget.Property = value` in the lambda. Bindings such as
> `GetUsers.List.Current.User.Name` are shown for brevity: set the aggregate's output to only the attributes the screen
> shows (here `User.Id` and `User.Name`), never the whole `User` entity
> ([`../data-sensitivity.md`](../data-sensitivity.md), "Attribute-level minimization").

> **Scope note**: use these mappings to **fix broken or missing widget conversions** — a compound block
> left with no Reactive equivalent, an "Unknown Source Block", or a widget missing its binding. This
> skill **keeps** the migration reference modules (below) referenced: do **not** rip out working
> converter-produced widgets just to avoid them. Reconstruct a native equivalent only when the converted
> widget is actually broken or incomplete. (The original tool used these to eliminate OSRM entirely —
> that is not our goal; ignore the "reconstruct native to drop OSRM" framing.)

### Migration reference modules (CRITICAL)

A **migration reference module** is a module the Reactive module references whose public blocks mirror Traditional RichWidgets or
layout names with the same inputs: `OutSystemsReactiveMigration` (OSRM), or any referenced module whose name ends in `Migration`,
or one with blocks such as `Popup_Editor`, `LayoutPopup`, `List_Navigation`, `List_Counter`. The manager lists their public blocks
once per run in `<run>/migration-blocks.json` (SKILL.md § 3 item 2), and the UI packets carry it as `migrationBlocks`.
- **Look there first.** Never call a Traditional widget or block "Traditional-only" or "unsupported" before checking `migrationBlocks`:
  a block there with the Traditional name and inputs is the preferred replacement, because it reproduces the Traditional behaviour and
  look (a `Popup_Editor` on the caller's link plus the target screen on that module's `LayoutPopup` opens the screen as a popup, as in
  Traditional). Use the native mapping below when no such block exists, or when the block is itself broken.
- **Keep the module referenced**, even when a fix moves a screen to a native widget.
- **DeviceDetection.** OSRM's device detection (its `DeviceDetection` script) also tests the window height when the page body
  has the `landscape` class. OutSystems UI sets that class on every landscape window before the script runs, so a landscape window up
  to 1024 px high is a tablet whatever its width, and one 1025 to 1365 px high is `desktop-small`. At 1366x768 or 1280x720 the
  layout then shows the tablet variant (header navigation collapsed into a hamburger menu, larger inputs, dropdowns and buttons), and
  at 1920x1080 it carries `desktop-small` where the Traditional app has `desktop-hd`. Traditional's desktop pages have no
  `landscape` class, so the Traditional app classifies the device from the window width alone: `phone` below 420 px, `tablet` up
  to 1024 px, `desktop` above, with `desktop-small` below 1366 px, `desktop-big` from 1600 px and `desktop-hd` from 1920 px. It
  classifies again after a resize, and a desktop browser narrower than 1025 px gets its tablet layout. This is a difference from
  the Traditional screen to fix (kind `parity`), never an expected OutSystems UI difference: the paired capture reports it as
  `layout-mode` (a menu toggle, a `tablet` body class or another desktop size class at the same viewport). Fix it where the class
  is set, with the Traditional rule: device and size classes from the window width, set again after a resize. A user-agent rule
  makes the two apps differ (a desktop browser below 1025 px wide is a tablet in Traditional). A layout or menu difference between
  the two apps at the same viewport (a link such as a dashboard entry shown in one and not the other) is a parity defect in that
  classification to fix and check again at 1920x1080 and 1366x768, never a question for the user.

> **Note**: OutSystemsUI Reactive has many `DEPRECATED_*` blocks for backwards compatibility.
> Always target the **modern** (non-DEPRECATED) equivalent listed here.

### Preservation Principle (CRITICAL)

**Never silently drop an Argument value.** When migrating a Traditional widget, every
`Argument` whose `Value` carries information from the Traditional source MUST appear in
the Reactive output, either:
1. Mapped to the Reactive parameter the rules below specify (the normal path), **or**
2. If you cannot determine a clean Reactive equivalent / cannot coerce the value to the
   expected type, **keep the original Traditional `Value` verbatim** (as text/expression
   string) under the closest matching parameter name. A visible validation error in
   Service Studio is always preferable to silent data loss — a developer can fix a typed
   value; nobody can recover a deleted one.

This applies to enum identifiers (`Entities.PositionBase.Top`, `Entities.Trigger.Click`),
record literals (`OptionalConfigs = "{ JustifyHeaders: True }"`), date/time expressions
(`CurrDateTime()`, `NullDate()`), boolean-looking strings (`"True"` vs `True`), and any
other unfamiliar value. Do **not** omit the Argument just because validation will
complain — emit it, complain, and let the developer fix it.

**Embedding copied text.** Embed any text copied from the module as a C# verbatim string (`@"..."` with every `"`
doubled) bound to a variable, never spliced into the lambda by hand. The Security analyst reads the lambda source (the
per-change review) for any call outside the edit's stated purpose (Roles, Public, Anonymous, References) before it is
applied.

### `OptionalConfigs` Record Argument (CRITICAL)

Several Reactive OutSystemsUI blocks expose an `OptionalConfigs` input parameter whose
type is a structure (`TabsOptionalConfigs`, `DatePickerOptionalConfigs`,
`CarouselOptionalConfigs`, `DropdownOptionalConfigs`, `DropdownTagsOptionalConfigs`,
`NotificationOptionalConfigs`, `RangeSliderOptionalConfigs`, `TimePickerOptionalConfigs`,
`VideoOptionalConfigs`, `ProgressBarOptionalConfigs`, `ProgressCircleOptionalConfigs`,
`DatePickerRangeOptionalConfigs`). These structures hold the per-widget optional
configuration that in Traditional was exposed as individual top-level parameters
(`IsJustified`, `InitialDate`, `AllowMultipleSelection`, etc.).

When a Traditional widget exposes one of these parameters AND the Reactive widget has
an `OptionalConfigs` input, set the `OptionalConfigs` parameter to a **record literal** holding those fields — e.g. `OptionalConfigs = "{ JustifyHeaders: True, ContentAutoHeight: False }"`.

Specifically (non-exhaustive):
- **Tabs**: Traditional `IsJustified` → `OptionalConfigs.JustifyHeaders` (Boolean)
- **DatePicker**: Traditional `InitialDate` / `MinDate` / `MaxDate` → `OptionalConfigs.{InitialDate, MinDate, MaxDate}`
- **DropdownSearch / DropdownTags**: Traditional `SearchEnabled` / `AllowMultipleSelection` / `NoResultsText` / `SearchPrompt` → corresponding `OptionalConfigs` fields
- **Carousel**: Traditional `Autoplay` / `Loop` / `Navigation` → corresponding `OptionalConfigs` fields
- **TimePicker**: Traditional `MinTime` / `MaxTime` / `InitialTime` → `OptionalConfigs.{MinTime, MaxTime, InitialTime}`
- **Video**: Traditional `Autoplay` / `Loop` / `Muted` / `Controls` → corresponding `OptionalConfigs` fields

Do NOT omit `OptionalConfigs` simply because the inner field types include `Boolean` or
`Date Time` (which are written as text inside the record literal). Provide the literal as a string;
it is emitted as a record literal at write time. If a field's value can't
be coerced cleanly, keep the original Traditional expression as the field value (per the
Preservation Principle above).

### Widget Style Class Validation (CRITICAL)

The SS plugin's widget converters copy Traditional `StyleClasses` into the Reactive widget's
`Style` attribute verbatim, occasionally appending Traditional-only modifier tokens (e.g.,
`Is_Default` appended for Traditional `Button.IsDefault=true`). Many Traditional class names
— `Button`, `Is_Default`, `Label`, etc. — **coincidentally exist** in the Reactive OutSystemsUI
theme but render with different semantics than their Traditional counterparts. The result is
widgets that visually don't match the Traditional source (wrong background, wrong text color,
wrong size). The LLM must catch and fix this.

**Translate with the script, don't tokenize by hand.** For every widget whose `Style` carries a token from the
table below, the manager runs `t2r_tools style` (SKILL.md → the command list at its end) and passes the result in the `helperResults`
of the UI and UI-fidelity packets. Whichever analyst proposes the Style edit uses that value; neither runs the script
or tokenizes by hand. If a widget has no result in the packet, name it in the finding and the manager runs the command
before applying the edit.

```
t2r_tools style --widget <Button|…> --style '<the Style expression as the dump shows it>'
```

The script prints `{"style": …, "setProperties": {…}, "changed": …}`: set `Style` to `style` and each entry of
`setProperties` on the widget (for example `IsDefault=True`). It translates tokens inside every string literal of the
expression, keeps Reactive-style and developer-authored classes, and leaves an empty `Style` alone.

**Known Traditional → Reactive Style token translations** (the script's table; add a row here and in
`scripts/t2r_tools.py` `STYLE_TABLE` together):

| Widget | Traditional token(s) | Reactive token(s) | Also set property |
|---|---|---|---|
| `Button` | `Button` | `btn` | — |
| `Button` | `Is_Default` (appended by the SS plugin when Traditional `IsDefault=true`) | `btn-primary` | `IsDefault=true` (top-level) |

**What the script does** (per widget): tokenize each string literal by whitespace; replace each token that has a row
for this widget; set the row's "Also set property"; keep every other token; rejoin with single spaces, deduplicated,
keeping a leading or trailing space that joins the literal to a concatenation.

**Example transformations** (Button widget):

| Before (SS plugin output) | After (LLM) | Property change |
|---|---|---|
| `Style="Button"` | `Style="btn"` | — |
| `Style="Button Is_Default"` | `Style="btn btn-primary"` | `IsDefault=true` |
| `Style="primary-cta Button Is_Default"` | `Style="primary-cta btn btn-primary"` | `IsDefault=true` |
| `Style="btn btn-primary"` (already Reactive) | `Style="btn btn-primary"` (no-op) | unchanged |
| `Style=""` (empty) | `Style=""` (no-op; descriptor default applies) | unchanged |

**Heuristic for unknown class names** (not in the table above): Traditional convention is
PascalCase with underscores (`Button`, `Is_Default`, `MyCustom_Class`); Reactive convention
is lowercase kebab-case (`btn`, `btn-primary`, `align-center`). If you encounter a token
that looks Traditional (PascalCase + underscores) and matches a widely-known Reactive
equivalent (e.g., `Heading1` → `heading1`), translate. If you encounter a token that
looks Traditional but you don't know the Reactive equivalent, **preserve it** — a visible
style class is better than a stripped one; a developer can rename it later.

**Counter-cases (DON'T translate)**:
- Style values that are already Reactive-style (e.g., `btn btn-primary`, `align-center`) —
  leave alone, even if the widget would normally need translation.
- Developer-authored custom classes (e.g., `my-app-primary`, `feature-X-button`) —
  preserve as-is. The translation table only covers SS-plugin-emitted Traditional names.
- Empty `Style` values — leave empty; the Reactive widget's descriptor default applies.

**Why this rule is needed**: the SS plugin's `ConvertButton.cs` (and similar widget
converters) was written before the Reactive OutSystemsUI theme's class vocabulary diverged
from Traditional. Without this translation, primary buttons (Traditional `IsDefault=true`)
render with grey backgrounds in Reactive instead of the expected primary color; default
buttons render with primary-colored text on neutral backgrounds (often unreadable). This
isn't a theme bug to fix on the SS plugin side — it's a known divergence between Traditional
and Reactive class conventions that the LLM is positioned to bridge.

### Data Display Widgets

| Traditional | Reactive | Notes |
|---|---|---|
| EditRecord | **Form** + Input/Label pairs | Remove AdvancedHtml wrapper; reconstruct as Form with bound Inputs |
| ShowRecord | **Form** (read-only) or Container + Expressions | Same as EditRecord but read-only |
| TableRecords | **TableRecords** (same widget) | Wire sort via `HeaderCell.SortAttribute`, pagination via `StartIndex`/`MaxRecords` |
| ListRecords | **List** | Direct equivalent |
| EditableTable | **Table + inline editing** | Reconstruct: `TableRecords` with `Input` widgets in cells |
| ListBox | **Dropdown** (single-select case) or a **`Container` of `Checkbox` widgets** / **DropdownSearch with `AllowMultipleSelection: True`** (multi-select case) | Traditional `ListBoxWidget` is the **multi-select** equivalent of `ComboBoxWidget` (the HTML `<select multiple>` widget). When a `DropdownSelect` is attached to a `ListBoxWidget` via `WidgetId`, map to `DropdownSearch` with `OptionalConfigs.AllowMultipleSelection: True` (see the `DropdownSelect → DropdownSearch` row below). When `ListBox` stands alone with no attached search block, prefer a `Container` of `Checkbox` widgets bound to a list variable (there is no CheckboxGroup widget, see `ui-widgets.md`); reserve native `Dropdown` only for the rare single-select use of `ListBox`. |

### Anchor-style ExternalURL Links → Container (CRITICAL)

Traditional `LinkWidget` whose `OnClick.Destination == ExternalURL` AND whose `URL` argument is an anchor literal (`"#"` or any non-navigating placeholder) is **not a real navigation Link** — it's structural / decorative markup the developer used as a styled hook for client-side JavaScript handlers attached separately (often via a sibling `MapScript` / `WebJsScript` WebBlock or via inline `<script>` tags).

In Reactive, do **NOT** map this pattern to a Reactive `Link`. A Reactive `Link` requires either an `OnClick.BuiltinEvent.Destination` (screen navigation) or an explicit absence of `OnClick` AND `ExtendedProperties` — and the latter is a coin-flip-fragile validator state. The reliable conversion is:

**Convert the Traditional Link to a Reactive `Container`** with the same `Style` (`StyleClasses`) and `content`. Drop `OnClick` (no destination to map), drop `URL` (it was a placeholder), do NOT add `ExtendedProperties[href="#"]` (introducing href flips the validator's view to "interactive link" and demands an `OnClick.Destination` it doesn't have).

**Detection signal** (all of these together):
- Traditional `LinkWidget` with non-empty `StyleClasses`.
- Single `OnClick` entry with `Destination: ExternalURL` (or whatever the user's renamed `RedirectToURL` ExternalSite is).
- `Arguments` contains exactly one `URL` Argument whose `Value` is `"\"#\""` (an anchor placeholder).

**Worked example:** a Traditional `LinkWidget` (`StyleClasses: "save"`, a single `OnClick` → `ExternalURL` whose `URL` argument is `"#"`, containing a Text "Save") becomes a Reactive **`Container`** with `Style = "save"` and the same Text child — **RIGHT**. Do **not** produce a Reactive `Link` carrying `ExtendedProperties[href="#"]` (**WRONG**).
This wrong shape fails validation with `On Click must be set` because adding `ExtendedProperties[href]` flips the Link from "passive decoration" to "interactive navigation" — the validator then requires a populated `OnClick.BuiltinEvent.Destination` that the Traditional source can't provide.

**Real Reactive `Link` mapping is reserved for navigation Links** — Traditional Links whose `OnClick.Destination` is an actual screen name (e.g. `Destination: <Entity>_Edit`) AND whose URL argument is non-placeholder. Those become Reactive `Link` with `OnClick: [{Object: "BuiltinEvent", Destination: "<ScreenName>", BuiltInValidations: "None", Transition: "Inherited"}]`.

### RichWidgets Blocks → OutSystemsUI / Native Reactive

Navigation & Pagination:
| Traditional | Reactive | Replace with |
|---|---|---|
| List_Navigation | Keep the converter's OSRM `List_Navigation` block (OUI **Pagination** only if the block is genuinely broken) | See `pagination.md` |
| List_Counter | Keep the OSRM block; rebind `StartIndex` to `List_Navigation_GetStartIndex(<widget>.Id)` (`pagination.md`, F6) | Do not convert to Expression |
| List_SortColumn | **HeaderCell.SortAttribute** (built-in) | Remove block; set `SortAttribute` on `HeaderCell`; wire table `OnSort` event |
| List_BulkSelect | Checkbox column pattern | Add a `Checkbox` widget in each table row bound to a local selection list |
| List_Move | Custom drag-and-drop or reorder actions | No direct equivalent; reconstruct with ScreenAction logic |

Feedback:
| Traditional | Reactive | Replace with |
|---|---|---|
| Feedback_Message (server action call) | **`MessageNode`** (already converted by Service Studio) | The Service Studio plugin pre-converts every `RichWidgets\Feedback_Message` server-action call to a native Reactive `MessageNode` before the LLM ever sees the screen (see `ImportCommandSharedMethods.cs:CloneAndLinkNodes` / `CloneAndLinkExceptionNodes`). The `MessageText` argument becomes top-level `Message`; the `MessageType` argument becomes top-level `Type` (enum literal `Info`/`Success`/`Warning`/`Error`). **Do not convert these MessageNodes back to `ExecuteClientActionNode` calls** — there is no Reactive `FeedbackMessageShow` client action; the MessageNode is the native target. If you see a `Feedback_Message` action call in the input (which shouldn't happen after SS pre-processing), emit `{Object: "MessageNode", Label: <node Name>, Message: <text>, Type: <Info\|Success\|Warning\|Error>, Target: <same>, X: <same>, Y: <same>}` and drop the `Arguments` array. |
| Feedback_AjaxWait | Not needed | Remove — Reactive handles loading automatically |

Layouts:
| Traditional | Reactive |
|---|---|
| LayoutLogin | **Layout Login** (OutSystemsUI Layouts) |
| LayoutLoginSplit (OutSystemsUIWeb) | **Layout Login** (OutSystemsUI Layouts) |
| LayoutMenuSide | **Layout Side Menu** (OutSystemsUI Layouts) |
| LayoutMenuTop | **Layout Top Menu** (OutSystemsUI Layouts) |
| LayoutSimple (OutSystemsUIWeb) | **Layout Base** (OutSystemsUI Layouts) |
| LayoutWidgets | **Layout Base** (OutSystemsUI Layouts) |
| LayoutPopup / Layout_Popup | A migration reference module's `LayoutPopup` (target screen stays a popup), else the **Popup** widget (native Reactive, boolean-bound) |
| Layout_Chicago / Layout_London (RichWidgets) | **OutSystemsUI Layout** (use appropriate Layout block) |
| Layout_Email / LayoutEmail (RichWidgets/OutSystemsUIWeb) | Reactive email layout (OutSystemsUI) |

Popup & Modal:
| Traditional | Reactive | Replace with |
|---|---|---|
| Popup_Editor | A migration reference module's `Popup_Editor` (same inputs), else the **Popup** widget | Native: bind to `LocalVariable` boolean (`ShowPopup`) |
| Popup_Editor_Legacy / _WithToken / _ForUpload / _Vanilla | **Popup** widget | All variants collapse into one Reactive Popup |
| Popup_InfoBalloon | **Tooltip** (OutSystemsUI Content) | Use Tooltip with Position and Trigger params |
| Popup_Editor_Close | `ShowPopup = False` | Toggle boolean in ScreenAction |
| Popup_Editor_Notify | **Block Event** trigger | Use Reactive event system |
| Modal (OutSystemsUIWeb) | **Popup** widget | Bind to `LocalVariable` boolean; use Position param for placement |

### Popup_Editor Conversion Pattern (CRITICAL)

**SS plugin behavior (current converter builds)**: every Traditional `RichWidgets\Popup_Editor` and `RichWidgets\Popup_EditorVanilla` WebBlockInstance is now pre-converted to an empty native `Popup` widget at the same widget-tree slot. Likewise, the popup target screen's `Layouts\LayoutPopup` layout block is renamed to `OutSystemsUI\LayoutBase` so the target screen remains structurally valid until the LLM deletes it. The LLM is responsible for the structural reconstruction *around* the swap: boolean LocalVariable, OpenPopup/ClosePopup ScreenActions, caller rewiring, and body content lift from the popup screen.

**Slot caveat**: the SS plugin places the new Popup widget where the Traditional `Popup_Editor` reference lived. In Traditional, that was often inside a `LinkWidget`'s subtree (or wherever the developer dropped the block). The Reactive native `Popup` typically belongs at the **screen root** (sibling to the layout block, not inside a Link). The LLM should relocate it as needed.

**Worked example (via the Model API):**
- LocalVariables on the source screen: `ShowPopup As Boolean` and `SelectedUserId As User Identifier`.
- The trigger `Link`'s `OnClick` becomes a `BuiltinEvent` → `OpenPopup`, passing the row id (e.g. `GetUsers.List.Current.User.Id`) as a `UserId` argument.
- `OpenPopup` ScreenAction: input `UserId (User Identifier, mandatory)`; AssignNodes set `SelectedUserId = UserId` then `ShowPopup = True`.
- `ClosePopup` ScreenAction: AssignNode `ShowPopup = False` (add a `RefreshData` on the source aggregate only when the conditions below hold).
- The native `Popup` widget (placed at the screen root) binds its `ShowPopup` argument to the `ShowPopup` LocalVariable; its `content` holds the edit form bound to `SelectedUserId`.

**Body content source (CRITICAL)**: the popup body is **not** in the screen you're migrating — it lives on the Traditional **popup target screen**. That screen typically uses `Layouts\LayoutPopup` (or similar) as its layout and exists as a separate `WebScreen` in the Traditional module. To find it and lift its content:

1. **Identify the target** — read the Traditional `Popup_Editor` WebBlockInstance's caller. A `LinkWidget.OnClick` (or button OnClick) has the form `Destination: <PopupScreenName>` or `Destination: Popup_Editor` with a `URL` Argument naming the popup screen. The destination screen name is the body source (e.g. a screen literally named `Popup`).
2. **Read the popup target screen** — via the Service Studio MCP read tools (`getScreen` on the converted Reactive module, `getScreenTraditional` on the Traditional source). Find the target screen's layout block's `MainContent` placeholder (the SS plugin remaps `LayoutPopup` to a base layout); the widgets inside it are the popup body.
3. **Lift them** — clone the body widgets into the new native `Popup` widget's `content` placeholder on the source screen. Replace any references to the popup screen's InputParameters with references to the new LocalVariables on the source screen (e.g. the popup screen had an `UserId` InputParameter; the source screen now has a `SelectedUserId` LocalVariable; substitute everywhere).
4. **Leave the now-orphan popup screen in place** — after lifting the body, the target screen exists with no callers. **Do not delete it** (nor its flow): the developer may want it later (`manager-procedures.md` → "Never delete a unit just because nothing uses it"). List it in § 9 under "Unused units left in place". Delete the whole screen only if the user's request names it.

**Precondition**: this requires reading the target screen (the manager can `getScreen` any open screen in the module). If the target screen can't be read, fall back to leaving the Popup's `content` empty with a TODO marker.

**Refresh data on close — conditional, NOT automatic**: the previous version of this rule emitted a `RefreshDataNode` in `ClosePopup` unconditionally. Don't do that. Refresh is only needed when:
  - The popup body's Save action **mutates** entity data, AND
  - The source screen has an aggregate that **reads** that entity, AND
  - Reactive's automatic re-binding doesn't already cover the case (LocalVariable changes propagate automatically; only aggregate re-fetch needs explicit refresh).

If those conditions don't all hold, omit the `RefreshDataNode`. When in doubt, omit it — over-refreshing is a perf issue but easy to add back; missing data refresh is a correctness issue but visible at runtime. Prefer the safer default.

If refresh IS needed, place the `RefreshDataNode` inside the **Save action** (where the mutation happens), not inside `ClosePopup`. This matches how a developer would build the screen from scratch in Reactive.

**`Popup_Editor_Notify` — inline vs Block body**: the conversion of `Popup_Editor_Notify` depends on whether the popup body is inline content in the source screen (the typical case after the body lift above) or a separate Block:
  - **Inline body (typical)**: any `Popup_Editor_Notify` call inside the body becomes a direct ScreenAction call on the source screen (the body now lives on the source screen, so its ScreenActions can call `ClosePopup` and any handler directly). No Block Event needed.
  - **Separate Block body**: if you chose to keep the popup body as a standalone Block (rare; only do this when the body is reused across multiple parent screens), `Popup_Editor_Notify` becomes a **Block Event** the Block emits, and the parent screen's `EventHandler` calls `ClosePopup`. See the Block Event Wiring Pattern.

**`Popup_Editor_Close`**: in both inline and Block cases → `ShowPopup = False` AssignNode (inside `ClosePopup` ScreenAction).

**Multi-caller consolidation (CRITICAL)**: when multiple Traditional callers (Link, Button, etc.) open the **same** popup target screen via `Popup_Editor`, the SS plugin creates one native `Popup` widget per caller slot — but those are duplicates of the same popup. The LLM **must consolidate** them into a single Popup widget. Detection signal: two or more `Popup_Editor`/`Popup_EditorVanilla` WebBlockInstances on the same source screen whose caller `OnClick` destinations resolve to the **same target screen name** (read the `Destination` / `URL` argument in each caller). Consolidation steps:

1. **Keep one** native Popup widget (the one with the lifted body); delete the duplicates.
2. **Create ONE `OpenPopup` ScreenAction** with `InputParameters` covering every distinct value the callers pass. For example, if Link calls `Popup_Editor(Message: "Edit user")` and Button calls `Popup_Editor(Message: "Add user")`, the merged action is `OpenPopup(Message As Text)` and each caller passes its own value — input `Message As Text`; AssignNodes set `PopupMessage = Message` then `ShowPopup = True`.
3. **Create ONE `ClosePopup` ScreenAction** — all callers share it.
4. **All callers point at the same actions**: every Link/Button OnClick that was opening the popup in Traditional now has `BuiltinEvent → OpenPopup` with its specific argument values; every close trigger calls `ClosePopup`.
5. **Body references the merged LocalVariables**: inside the popup body, replace per-caller hardcoded text with references to the screen LocalVariables (`PopupMessage` in the example).
6. **Aggregate the LocalVariable set**: if different callers pass different *kinds* of data (e.g. one passes `Message`, another passes `UserId`), the merged `OpenPopup` takes both as InputParameters, and callers pass empty/default values for the ones that don't apply. Don't create separate actions for that — one action with optional-feeling parameters keeps the popup model clean.

Counter-case: two `Popup_Editor` callers point at **different** target screens (e.g., one for "edit user", another for "view audit log"). In that case, keep them as separate Popup widgets — one per target. The deduplication only applies when the target screen is the same.

#### Reference-module popup destinations (RichWidgets\Popup_Upload and similar)

When the popup destination screen lives in a **reference module** rather than in the user's own module — typically a `RichWidgets\<PopupName>` screen like `Popup_Upload`, or any other library popup — the plugin emits a placeholder `UIScreen` in the `ToBeFixed` flow (e.g. `RichWidgets_Popup_Upload`) tagged with a `TODO: Mock replacement of 'RichWidgets RichWidgets\<PopupName>'` reminder. This placeholder stands in for the popup body that the developer must populate manually post-migration.

**You must NOT try to read or convert the reference-module destination screen's body.** The plugin's mock UIScreen is the body container; its `Widgets` are placeholder image/note widgets, not the actual library content. Translating those produces nonsense; trying to look up the library content fails because reference modules aren't shown to you.

**Apply the standard Popup_Editor wiring on the source screen anyway:**

1. Create a `ShowPopup` boolean LocalVariable on the source screen.
2. Create an `OpenPopup` ScreenAction with `AssignNode(ShowPopup = True)`.
3. Create a `ClosePopup` ScreenAction with `AssignNode(ShowPopup = False)`.
4. Rewire the trigger Link's / Button's `OnClick.BuiltinEvent.Destination` from the reference-module screen name (e.g. `RichWidgets_Popup_Upload`) to `OpenPopup`.
5. Bind the native `Popup` widget's `ShowPopup` argument to the LocalVariable.
6. **Leave the destination mock UIScreen in `ToBeFixed`.** Do NOT emit patches modifying or removing it. The inner Link inside the native Popup widget retains its plugin-emitted `Destination` pointing at the mock — that's intentional; the mock screen is the popup's body container.
7. Leave the native Popup widget's `content` placeholder empty (or only with the plugin's default scaffolding). The developer fills it post-migration — typically with a native `Upload` widget for Popup_Upload, or whatever the original library popup provided.

Detection signal: the trigger Link's `OnClick.BuiltinEvent.Destination` resolves to a `UIScreen` whose `Name` starts with `RichWidgets_` (or similar reference-module prefix) and that screen lives inside the `ToBeFixed` `UIFlow`. When you see that, apply this rule instead of trying to inline the destination's body.

User Management:
| Traditional | Reactive | Replace with |
|---|---|---|
| EditMyInfo | (none) | **Not rebuilt**: see "User info: the Reactive default, not the Traditional behaviour" below |
| ChangePassword | (none) | **Not rebuilt**: same section |
| LoginForm | **Login Form** (OutSystemsUI Layouts) | Direct equivalent |

### OutSystemsUIWeb Blocks → OutSystemsUI Reactive

Content:
| Traditional (OutSystemsUIWeb) | Reactive (OutSystemsUI) | Notes |
|---|---|---|
| Accordion + AccordionItem | **Accordion** + **AccordionItem** (Content) | Direct equivalent. **AccordionItem renames**: `IsOpen`→`StartsExpanded`, `IsDisable`→`IsDisabled` (typo fix). Keep `ExtendedClass`. |
| Alert | **Alert** (Content) | Direct equivalent; map `AlertType`, `ShowCloseButton` params |
| Balloon | **Tooltip** (Content) | Different name. Map `Position`, `Trigger`. New optional: `StartsOpen`. Drop `AdvancedFormat` (no Reactive equivalent — use ExtendedClass for visual customisation). **Placeholder semantics (CRITICAL — easy to invert):** Reactive `Tooltip` has two placeholders with opposite meaning from what the names suggest at first glance: `Content` is the **TRIGGER** (the widget you hover/click to show the tooltip) and `Tooltip` is the **BODY** (what's shown when triggered). Traditional `Balloon` did NOT nest its trigger — it attached to a sibling widget via the `WidgetId` argument (e.g. `WidgetId: InputWidget.Id`), and its own `Content` placeholder held the popup body. Conversion steps: **(1)** Find the sibling widget referenced by `WidgetId` (the trigger — typically an Input, Button, or Container by its `.Id`). **(2)** MOVE that sibling widget into the Reactive Tooltip's `Content` placeholder, preserving its functional properties verbatim (`Variable`, `InputType`, etc. — see step 2a for width). **(2a) Width preservation (CRITICAL):** Reactive `Tooltip` renders its `Content` placeholder as an inline-block container. The Traditional sibling's grid-width class (e.g. `Width: "4 col"` + `Style: "...ThemeGrid_Width4"`) **does not work inside an inline-block parent** — the widget collapses to content width and looks visibly narrower than Traditional. To preserve the Traditional sizing: (i) wrap the Reactive Tooltip itself in a `Container` that owns the grid width: `var parent = unit.GetAllDescendantsOfType<ServiceStudio.Plugin.NRWidgets.IContainer>().First(c => c.Widgets.Contains(tooltip)); var box = parent.CreateWidget<ServiceStudio.Plugin.NRWidgets.IContainer>(); box.Width = "<N> col"; box.Style = "\"ThemeGrid_Width<N>\"";` then move the Tooltip into `box`, and (ii) on the moved trigger widget set `trigger.Width = "(fill parent)"` and replace `ThemeGrid_Width<N>` with `OSFillParent` in its `Style` string (`trigger.Style = "<same classes with OSFillParent>"`). Result: outer Container holds the grid width, Tooltip fills the Container, trigger widget fills the Tooltip's Content area. Worked shape: `Container[Width=4 col, Style="ThemeGrid_Width4"] > Tooltip > [Content: Input(Width=(fill parent), Style="form-control input OSFillParent")] + [Tooltip: <body widgets>]`. **(3)** MOVE the Traditional Balloon's `Content` placeholder body (Expressions / Text / Containers / etc.) into the Reactive Tooltip's `Tooltip` placeholder. **(4)** Drop the `WidgetId` argument (the attachment is now structural via parent-child nesting). **(5)** Drop the Traditional Balloon's `Title` and `Footer` placeholders (no Reactive equivalent). Common failures: (a) leaving the trigger sibling outside the Tooltip and putting the popup body in `Content` — produces a Tooltip that shows the body text as the trigger and has an empty popup. (b) keeping the trigger widget's grid-width class inside `Tooltip.Content` without wrapping the Tooltip in a sized Container — the widget collapses to content width and visibly mismatches Traditional. |
| BlankSlate | **Blank Slate** (Content) | Direct equivalent |
| Card | **Card** (Content) | Direct equivalent |
| CardSectioned | **CardSectioned** (Content) | Direct equivalent; map `Orientation`, `IsRight` params |
| CardBackground | **CardBackground** (Content) | Direct equivalent; map `Color`, `Height` params |
| ChatMessage | **ChatMessage** (Content) | Direct equivalent. **Mandatory `MessageStatus`** in Reactive — no Traditional equivalent; pick `"Sent"`/`"Delivered"`/`"Read"`/`"Failed"` (default `"Sent"`). Rename `IsRight`→`DisplayOnRight`. Drop `IsInline` (use `DisplayOnRight` instead). Keep `Color`. |
| LightBoxImage | **LightboxImage** (Interaction) | Direct equivalent; map `Title`, `Group`, `ImageURL` params |
| Panel | **Card** or **Section** (Content) | No direct equivalent; use Card for bordered content, Section for grouped content |
| Section | **Section** (Content) | Direct equivalent |
| Tag | **Tag** (Content) | Direct equivalent; map `Color`, `Shape`, `Size`, `IsLight` params |
| Tooltip (OutSystemsUIWeb) | **Tooltip** (Content) | Direct equivalent. Rename: `IsVisible`→`StartsOpen`. Map `Position`, `Trigger`. |
| Carousel | **Carousel** (Interaction) | Direct equivalent. Map `ItemsDesktop`/`ItemsTablet`/`ItemsPhone` directly. Map Traditional `Navigation`/`Autoplay`/`Loop` → `OptionalConfigs = "{ Navigation: <bool>, AutoPlay: <bool>, Loop: <bool> }"` (record literal — **never drop**; see OptionalConfigs section). **Drop** `AdvancedFormat` (no Reactive equivalent — use ExtendedClass for visual customisation). |
| FlipContent | **FlipContent** (Content) | Direct equivalent; map `Trigger` param |

Controls:
| Traditional (OutSystemsUIWeb) | Reactive (OutSystemsUI) | Notes |
|---|---|---|
| AnimatedLabel | **AnimatedLabel** (Interaction) | **DO NOT SKIP** — direct 1:1 equivalent exists in Reactive OutSystemsUI. Convert `WebBlockInstanceWidget` with `SourceBlock: "AnimatedLabel"` to `UIBlockInstanceWidget` with `SourceBlock: "AnimatedLabel"`. Map `InputWidget` param to the Input widget inside the placeholder. Drop `IsInline` param (Reactive uses inline behavior by default). Keep `Label` param as-is. |
| ButtonLoading | **ButtonLoading** (Utilities) | Direct equivalent. Rename: `ShowLoadingAndLabel`→`ShowLabelOnLoading`. Keep `IsLoading`. |
| DatePicker (OutSystemsUIWeb) | **DatePicker** (Interaction) | Direct equivalent. Map `DateFormat` directly. Map Traditional `InitialDate`/`MinDate`/`MaxDate` → `OptionalConfigs = "{ InitialDate: <expr>, MinDate: <expr>, MaxDate: <expr> }"` (record literal — **never drop**; see OptionalConfigs section). Use `CurrDateTime()` / `NullDate()` if the Traditional value is empty. **MANDATORY inner Input**: the Reactive `DatePicker` exposes a `Datepicker` placeholder containing an `Input` widget — that Input MUST have its `Variable` set to a `Date Time` LocalVariable, otherwise validation fails with `Variable must be set`. If Traditional has no Date/DateTime variable, create one (e.g. `SelectedDate As Date Time`) and bind it; see the `DatePicker inner Input wiring` section below. Same applies to the `Input_Calendar` Traditional widget (which also maps to `DatePicker`). |
| TimePicker | **TimePicker** (Interaction) | Direct equivalent. Rename: `Is24hFormat`→`Is24Hours`. Map Traditional `StartTime`/`MinTime`/`MaxTime` → `OptionalConfigs = "{ InitialTime: <expr>, MinTime: <expr>, MaxTime: <expr> }"` (record literal — **never drop**; see OptionalConfigs section). |
| DropdownSelect | **DropdownSearch** (Interaction) | OUI block (search-enabled variant, OutSystemsUI). This **IS a `UIBlockInstanceWidget`** (`SourceBlock=DropdownSearch`) and uses `Arguments`. Map `OptionsList` (mandatory, `DropdownOption List`), `StartingSelection`, `Prompt`. Map Traditional `SearchEnabled`/`NoResultsText`/`AllowMultipleSelection`/`IsDisabled` → `OptionalConfigs = "{ AllowMultipleSelection: <bool>, IsDisabled: <bool>, NoResultsText: <text>, SearchPrompt: <text> }"` (record literal — **never drop**). Wire the mandatory `OnChanged` event by adding an `EventHandler[@Event=OnChanged]` pointing at a ScreenAction with `(DropdownSearchId: Text, SelectedOptionList: DropdownOption List)` input parameters (create the ScreenAction if missing). **OptionsList sourcing (CRITICAL)**: Traditional `DropdownSelect` itself carries no data binding — the underlying record source lives on the screen's `Preparation` flow (e.g. an `AggregateNode` named `GetUsers` reading `User`). In Reactive that ``Preparation`` aggregate is exposed as a `ScreenAggregate` of the same name. Bind `OptionsList` to that aggregate using a row-context `ConvertList` expression that maps the entity row to a `DropdownOption` record: `OptionsList = ConvertList(<agg>.List, {Value: <Entity>.Id, Label: <Entity>.Name})` — for example `ConvertList(GetUsers.List, {Value: User.Id, Label: User.Name})`. Note the row-context form inside `ConvertList`'s mapper: reference the entity alias directly (`User.Id`), **not** the full `<agg>.List.Current.<Entity>.Id` path and **not** wrapped in a type-conversion function like `IntegerToText(...)`. If the screen has more than one usable aggregate, pick the one whose entity matches the dropdown's intent (use widget naming hints, surrounding context, or the existing entity link in the holding ComboBox's data type if set). **Skip empty placeholder aggregates** — a `ScreenAggregate` with no `Operations`, or with `Operations` whose `Sources` array is empty, is a Service Studio plugin stub (typically named `<RealAgg>2`, e.g. `GetUsers2` alongside the real `GetUsers`). Binding `OptionsList` to such a stub yields a dropdown with zero options; the stub is meant to be deleted, not used. When multiple `DropdownSelect` widgets on the same screen bind the **same conceptual entity** (e.g. all of them populate from `User`, evidenced by the same `Preparation` `AggregateNode`, the same Traditional `SelectionAttribute` like `User.Is_Active`, or the same holding-widget data type), **reuse the same `ScreenAggregate` for all of them** — do not split them across distinct aggregates just because one's a `ComboBox` and another's a `ListBox`. Distinct aggregates are warranted only when the dropdowns truly read from different entities or apply different filters. Do **not** create a stub `DropdownOption List` LocalVariable when an aggregate is available — that's a dead-end binding the developer would have to redo. **Smell check**: if your `OptionsList` expression ends up referencing a `DataAction`'s `OutputParameter` (e.g. `OnStart.UserList`, `MyDataAction.SomeList`), step back — that's a sign you've collapsed a `ScreenAggregate` you didn't need to collapse (see the `Preparation → ScreenAggregate / Data Action` rule and its no-op-nodes counter-example in `data-fetching`). The canonical source is `<ScreenAggregate>.List` directly; rebuild the ScreenAggregate rather than threading data through a DataAction output. **`AllowMultipleSelection` from holding-widget type (CRITICAL)**: Traditional `DropdownSelect`'s `WidgetId` argument points at a holding `ComboBoxWidget` **or** `ListBoxWidget`. The Traditional `ListBox` is the **multi-select** equivalent of `ComboBox` (the HTML `<select multiple>` widget). Therefore: when `WidgetId` references a `ListBoxWidget`, **set `OptionalConfigs.AllowMultipleSelection = True`**; when it references a `ComboBoxWidget`, set it to `False`. Do not omit this flag — its absence defaults to single-select, silently losing the multi-select intent. **Attachment-target collapse (CRITICAL)**: In Traditional, `DropdownSelect` was always **attached** to a sibling `ComboBoxWidget` (or `ListBoxWidget`) via its `WidgetId` argument (e.g. `WidgetId: SomeCombo.Id`) — the ComboBox/ListBox supplied the underlying `<select>` element and the holding variable, and `DropdownSelect` rendered the search UI on top of it. The Reactive `DropdownSearch` block is self-rendering and self-binding, so that sibling holding widget (and the small wrapper Container around it) is **redundant in Reactive and must be removed**. Concretely: when you see the Traditional pattern `Container > [DropdownSelectWidget (WidgetId=<X>.Id), Container > ComboBoxWidget\|ListBoxWidget (Name=<X>)]`, in the Reactive output drop the inner Container holding the redundant `Dropdown[@Name=<X>]` entirely. The Traditional ComboBox/ListBox's `Variable` (the holding LocalVariable) also becomes unused — the now-unused holding variable can be deleted. Do **not** keep the redundant `Dropdown` as a sibling to `DropdownSearch` — the SS plugin emits both side by side, but only `DropdownSearch` belongs in Reactive. |
| Dropdown (OutSystemsUIWeb) | Native **Dropdown** widget | The Service Studio plugin already replaces `OUIWeb\Controls\Dropdown` with an empty native `Dropdown` widget at the same parent slot (Object: `Dropdown`). Address by **Object type** (`.../Widgets/Dropdown` or `Dropdown[@Name=<the-name-SS-set>]`), **not** by the Traditional widget's name. Native Dropdown is **NOT a UIBlockInstanceWidget** — its parameters are **top-level keys on the widget object** (no `Arguments` array). See the `Native Dropdown wiring` section below for property names, modes, and a worked example. |
| FileUpload (OutSystemsUIWeb) | **Upload** (native widget) | The Service Studio plugin already replaces `OUIWeb\Controls\FileUpload` with an empty native `Upload` widget at the same parent slot (Object: `Upload`). Find this widget by **type** — `unit.GetAllDescendantsOfType<ServiceStudio.Plugin.NRWidgets.IUpload>().First(u => u.Name == "<the name SS set>")` (see the Upload recipe in the edit-mechanics section of SKILL.md) — **NOT** by the Traditional InputFilename's name (looking up `Upload1` will fail). The native Upload's name is the `WebBlockInstance.Name` if any, otherwise defaults to `"Upload"` (with collision suffixes `Upload2`, `Upload3`, …). **Always bind both mandatory properties** — never leave them empty: 1) Map Traditional `FileContent` Argument → Reactive `FileContent` (must reference a `Binary Data` LocalVariable). 2) Map Traditional `FileName` Argument → Reactive `FileName` (must reference a `Text` LocalVariable). 3) If Traditional has no `FileContent` / `FileName` bindings, **create the LocalVariables** on the screen in the same change — e.g. `UploadedFileContent As Binary Data` and `UploadedFileName As Text` — and bind Upload to them. Also map `Accept`, `Mandatory`. Drop the Traditional `WidgetId` argument (Reactive Upload doesn't use it). |
| FloatingActions + FloatingActionsItem | **FloatingActions** + **FloatingActionsItem** (Interaction) | Direct equivalent; map `Trigger` param |
| InputWithIcon | **InputWithIcon** (Interaction) | Direct equivalent; map `AlignIconRight` param |
| RangeSlider | **RangeSlider** (Interaction) | Direct equivalent. **NEW mandatory `StartingValue`** (no Traditional equivalent — default to `MinValue`). Map `MinValue`, `MaxValue` as top-level Arguments. Map Traditional `ShowPips`/`Step` → `OptionalConfigs = "{ ShowPips: <bool>, Step: <int> }"` (record literal — **never drop**; see OptionalConfigs section). |
| RangeSliderInterval | **RangeSliderInterval** (Interaction) | Direct equivalent. **NEW mandatory `StartingValueFrom` and `StartingValueTo`** (rename from `InitialIntervalStart`/`InitialIntervalEnd`). Map `MinValue`, `MaxValue`. |
| Search | **Search** (Interaction) | Direct equivalent |
| ToggleButton | native **Checkbox** or **Switch** | No direct block equivalent; use native widget |
| Video | **Video** (Interaction) | Direct equivalent. **Mandatory `URL`** in Reactive — rename from Traditional `SourceFile`. Map Traditional `Autoplay`/`Loop`/`Muted`/`Controls` → `OptionalConfigs = "{ AutoPlay: <bool>, Loop: <bool>, Muted: <bool>, Controls: <bool> }"` (record literal — **never drop**; see OptionalConfigs section). |
| CharacterCount | **Expression** + JS | No direct equivalent; use Expression with `Length()` function |
| ButtonGroup + ButtonGroupItem (OutSystemsUIWeb) | native Reactive **ButtonGroup** + **ButtonGroupItem** widgets (`ServiceStudio.Plugin.NRWidgets`) | Direct widget-level equivalent — the SS plugin performs a WebBlock→native swap (same mechanism as the OUIWeb `Dropdown` and `FileUpload` swaps). The plugin emits an empty native `ButtonGroup` at the parent slot and materializes a native `ButtonGroupItem` inside its `content` placeholder for each Traditional `ButtonGroupItem` child (no auto-default phantoms — those are cleared during the swap). Per the SS / LLM boundary, the LLM populates properties from the Traditional original: on the `ButtonGroup`, map `Variable` → `Variable`, `Style`/`ExtendedClass` → `Style`, `Enabled` → `Enabled`. On each `ButtonGroupItem`, map `Value` → `Value` and copy the label/content children. **Pair Reactive items with Traditional items by child index** in the parent's content placeholder — the SS plugin emits one native item per Traditional item in source order, so the N-th native `ButtonGroupItem` corresponds to the N-th Traditional `ButtonGroupItem` WebBlockInstance. Do not rely on `Name` for pairing — the SS plugin sometimes defaults item names to `"ButtonGroupItem"`. Do **not** reroute to `RadioGroup` or a custom Container — the native `ButtonGroup` is the canonical target. **Multi-select caveat**: the native `ButtonGroup` widget is single-select only. If the Traditional intent was multi-select (selection holds a List rather than a scalar, or items can be toggled independently), redirect to a `Container` of `Checkbox` widgets instead (there is no CheckboxGroup widget, see `ui-widgets.md`), leaving the native ButtonGroup unused (or deleting it). Signal: the Traditional `Variable` Argument's data type is a List type, or multiple items can be visibly "active" simultaneously in the source. |

#### Native Dropdown wiring (CRITICAL)

The native Reactive `Dropdown` is **not** a `UIBlockInstanceWidget` — its parameters are
**properties on the widget itself** (no `Arguments`, no `SetArgumentValue`). Find it with
`unit.GetAllDescendantsOfType<the Dropdown type as the getScreen dump prints it>().First(d => d.Name == "<the name the SS plugin set>")`
and set the properties below using the setter names the same dump shows. Wrong shape will either silently drop
the binding or produce a validation/compile error.

**Property mapping — Traditional `OUIWeb\Controls\Dropdown` Argument → Reactive `Dropdown` top-level key:**

| Traditional Argument `Parameter` | Reactive top-level key | Type |
|---|---|---|
| `Variable` | `Variable` | Text LocalVariable (e.g. `SelectedUserText`; always Text, see `ui-widgets.md`) |
| `OptionsList` | `List` | source RecordList Expression (e.g. `GetUsers.List`) |
| `OptionsText` | `Labels` | per-row label Expression (e.g. `GetUsers.List.Current.User.Name`) |
| `OptionsValue` | `Values` | per-row value Expression, as Text (e.g. `GetUsers.List.Current.User.Id` converted to Text) |
| `Prompt` | `EmptyValue` | empty-state text Expression (e.g. `"Select..."`) |
| `Mandatory` | `Mandatory` | Boolean Expression |
| `Enabled` | `Enabled` | Boolean Expression |
| `ExtendedClass` | (drop) — fold into `Style` if needed | — |
| `WidgetId` | (drop) — Reactive uses `.Id` runtime property automatically | — |

**Two modes** — controlled by `DropdownMode`:

- `"DropdownMode": "Text"` (default and **strongly preferred**) — data-driven. Set
  `Variable`, `List`, `Labels`, `Values`, optionally `EmptyValue`. Used whenever the
  Traditional Dropdown had data bindings **OR** whenever the `DropdownList` placeholder
  encodes a data binding via the **ListRecords+Link pattern** (see next paragraph).
- `"DropdownMode": "Custom"` — content-driven. Set the `Content` array with child
  widgets. **Reserved for genuinely non-list content** — mixed widget kinds, non-row
  Container nesting, dropdowns whose body is something other than a single click-to-pick
  list of records. If you find yourself recognising a list of records under `DropdownList`,
  you are in Text mode, not Custom mode.

**ListRecords+Link pattern → Text mode (CRITICAL — strong default):**

When the Traditional `DropdownList` placeholder contains a `ListRecordsWidget` whose
row template is a single `LinkWidget` displaying one `ExpressionWidget` of the form
`<List>.List.Current.<Entity>.<Attr>` and whose `OnClick` triggers a ScreenAction
(commonly named `<Name>Action`) that **assigns the same expression to a Variable**, the
**only** correct propagation is `DropdownMode: "Text"`. Map as follows:

| Reactive key | Source in Traditional |
|---|---|
| `Variable` | the `Variable` of the `AssignNode.Assignments[].Variable` inside the click ScreenAction (the LocalVariable being set; e.g. `DropdownValue`) |
| `List` | the `ListRecordsWidget.SourceRecordList` (e.g. `GetUsers.List`) |
| `Labels` | the row `ExpressionWidget.Value` (e.g. `GetUsers.List.Current.User.Name`) |
| `Values` | the right-hand side of the click ScreenAction's `Assignment.Value` — usually identical to `Labels` |
| `EmptyValue` | the `ExpressionWidget` in the `Prompt` placeholder, **if** it's a string literal; otherwise omit |

Do **not** preserve the inner List + Link subtree as Reactive `content` for this
pattern — that's the Custom-mode literal translation of structure, which discards the
clearly data-driven intent.

**OnChange wiring (CRITICAL — do not skip):** the Traditional click ScreenAction (the
one whose `AssignNode` set the Variable) is the user's selection-side-effect logic. It
**must be preserved and wired as the Reactive Dropdown's `OnChange` BuiltinEvent**, not
deleted. The Reactive `Dropdown` auto-assigns its Text `Variable` on selection, so only an inner
`AssignNode` that assigns that same Text variable to itself is redundant and can be dropped. The Traditional assignment
usually targeted the original (possibly non-Text) variable, so it is NOT redundant: keep it, converting the Text value
back as in `ui-widgets.md` (steps 1-3). The ScreenAction itself (with any side-effects beyond the redundant Assign) stays, renamed to `<DropdownName>OnChange` and wired as the Reactive `Dropdown`'s `OnChange` `BuiltinEvent` (Destination `<DropdownName>OnChange`, `BuiltInValidations: None`, `Transition: Inherited`).

Delete the ScreenAction and the OnChange wiring only when its only node was a self-assign of a variable that is already
Text. If it assigned the original-typed variable or had any other node (MessageNode, ExecuteServerAction, IfNode, etc.),
keep it, make it do the Text-to-original conversion, and wire OnChange.

**Worked example:** a Traditional `WebBlockInstanceWidget[SourceBlock=Dropdown]` with Arguments `Variable=SelectedUserId`, `OptionsList=GetUsers.List`, `OptionsText=GetUsers.List.Current.User.Name`, `OptionsValue=GetUsers.List.Current.User.Id`, `Prompt="Select a user"` → a native `Dropdown` with top-level keys `DropdownMode=Text`, `Variable=SelectedUserText` (a Text LocalVariable created in the same change), `List=GetUsers.List`, `Labels=GetUsers.List.Current.User.Name`, `Values` = `GetUsers.List.Current.User.Id` converted to Text, `EmptyValue="Select a user"` (no `Arguments` array). The Reactive `Dropdown` `Variable` is always Text (`ui-widgets.md`, ComboBox / Dropdown), so the `<DropdownName>OnChange` action parses `SelectedUserText` back into `SelectedUserId` (steps 1-3 there). **Security:** select only the attributes the screen shows ([`../data-sensitivity.md`](../data-sensitivity.md), "Attribute-level minimization"); never output the whole `User` entity.

**Empty-source case (no Traditional data wiring)**: keep `DropdownMode: "Text"` and emit
the property keys with empty-but-valid expressions (`"List": "NullObject()"` is not
valid; instead omit or leave a placeholder LocalVariable bind). If the Traditional
source had no bindings AND no child widgets in `DropdownList`, the developer never wired
this widget — leave it as the empty `{"Object": "Dropdown", "DropdownMode": "Text"}` the
plugin produced. Do not invent fake data.

#### DatePicker inner Input + OnSelected handler (CRITICAL — MANDATORY EVERY TIME)

The Reactive `DatePicker` block (and the `Input_Calendar`→`DatePicker` migration) has
TWO mandatory wirings that the converter and the LLM are both responsible for.
**Skipping either produces a broken DatePicker — the rule applies on every conversion,
not "when convenient".**

**Mandatory wirings — checklist (must produce BOTH for every DatePicker / Input_Calendar):**

- [ ] The `Datepicker` placeholder contains an `Input` widget bound via `Variable` to
      a `Date` or `Date Time` LocalVariable.
- [ ] The DatePicker UIBlockInstanceWidget has an `EventHandlers` entry for
      `OnSelected` pointing at a ScreenAction with input parameters
      `(DatePickerId: Text, SelectedDateTime: Date Time)`.

**Step-by-step (apply in this order, no skipping):**

1. Look at the Traditional source for any LocalVariable of type `Date` or `Date Time`
   that the developer intended to bind (often named `SelectedDate`, `DatePickerVar`,
   `CalendarVar`, etc.). Use that variable. If the Traditional Input was typed `Text`
   (a calendar-style input rather than a true date picker), a `Text` LocalVariable
   is acceptable on the inner Input — set `InputType: "Text"` accordingly.
2. If no LocalVariable of the right type exists, **create one** on the screen (e.g. `DatePickerVar As Date`), then bind `Input.Variable = "DatePickerVar"`.
3. Create the `OnSelected` ScreenAction if missing — `<WidgetName>OnSelected` with input parameters `DatePickerId (Text, mandatory)` and `SelectedDateTime (Date Time)` and an empty Start→End body.
4. Add an `OnSelected` EventHandler on the DatePicker widget → `<WidgetName>OnSelected`, forwarding the `DatePickerId` and `SelectedDateTime` arguments.

**Common mistakes (do not make them):**
- Omitting the inner Input. The placeholder cannot be empty.
- Skipping the OnSelected ScreenAction creation and EventHandler wiring just because
  the Traditional source didn't have an explicit OnChange action. The Reactive DatePicker
  block requires the OnSelected handler regardless — leaving it off yields a validator
  error and silently drops the user's selection logic.
- Binding the inner Input to a Text variable when the Traditional widget was a true
  date picker — type mismatch validator error.

**Worked example:** a Reactive `DatePicker` UIBlockInstanceWidget with `DateFormat="YYYY-MM-DD"`, an `OnSelected` EventHandler → `DatePickerOnSelected` (forwarding `DatePickerId`/`SelectedDateTime`), and a `Datepicker` placeholder containing an `Input` bound `Variable=DatePickerVar`, `InputType=Date`, `Width=(fill parent)`, `Style="form-control"`.

Navigation:
| Traditional (OutSystemsUIWeb) | Reactive (OutSystemsUI) | Notes |
|---|---|---|
| Breadcrumbs + BreadcrumbsItem | **Breadcrumbs** + **BreadcrumbsItem** (Navigation) | Direct equivalent |
| NavigationBar + NavigationBarItem | **Submenu** (Navigation) | Different structure; Reactive uses Submenu for top-level nav items |
| SectionIndex + SectionIndexItem | **SectionIndex** + **SectionIndexItem** (Navigation) | Direct equivalent. Rename: `IsSmooth`→`SmoothScrolling`. **Drop** `IsFixed` (no Reactive equivalent). |
| Sidebar (OutSystemsUIWeb) | **Sidebar** (Interaction) | Direct equivalent. **Drop** `HasOverlay` (no Reactive equivalent). New optional params available: `StartsOpen`, `Width`, `Direction`. |
| Tabs + TabsHeaderItem + TabsContentItem | **Tabs** + **TabsHeaderItem** + **TabsContentItem** (Navigation) | Direct equivalent. **Tabs renames**: `Orientation`→`TabsOrientation`. Map `ActiveTab` (now `StartingTab`, Integer). Map Traditional `IsJustified` → `OptionalConfigs = "{ JustifyHeaders: <bool> }"` (record literal, **never drop** — see OptionalConfigs section). **TabsHeaderItem / TabsContentItem**: drop `DataTab` (no Reactive equivalent — Reactive uses positional pairing). |
| Tabs_ClientSide (RichWidgets) | **Tabs** (Navigation) | Replace completely; use Tabs block with TabsHeaderItem/TabsContentItem |
| Timeline + TimelineItem | **TimelineItem** (Navigation) | Direct equivalent; map `Color` param |
| Wizard + WizardItem | **Wizard** + **WizardItem** (Navigation) | Direct equivalent. **Wizard rename**: `Orientation`→`IsVertical` (boolean: `True` for vertical, `False` for horizontal). **WizardItem mandatory `Status`** in Reactive (no Traditional equivalent — pick `"Pending"`/`"Active"`/`"Completed"`/`"Disabled"`); **drop** `Step` (replaced by `Status`). |

Numbers:
| Traditional (OutSystemsUIWeb) | Reactive (OutSystemsUI) | Notes |
|---|---|---|
| Badge | **Badge** (Numbers) | Direct equivalent; map `Number`, `Color`, `Shape`, `Size` params |
| Counter | **Counter** (Numbers) | Direct equivalent. Rename: `Orientation`→`IsVertical` (boolean). Keep `Height`. New optional `BackgroundColor` available. |
| IconBadge | **IconBadge** (Numbers) | Direct equivalent; map `Number`, `Color` params |
| ProgressBar | **ProgressBar** (Numbers) | Direct equivalent. **Mandatory `Progress`** in Reactive — rename from Traditional `Percentage`. Map Traditional `Color`/`Shape`/`Height` → `OptionalConfigs = "{ ProgressColor: <expr>, TrailColor: <expr>, Shape: <expr>, Height: <text> }"` (record literal — **never drop**; see OptionalConfigs section). |
| ProgressCircle | **ProgressCircle** (Numbers) | Direct equivalent. Map `Progress` directly. Rename: `CircleThickness`→`Thickness`. Map Traditional `ProgressColor`/`TrailColor`/`Thickness` → `OptionalConfigs = "{ ProgressColor: <expr>, TrailColor: <expr>, Thickness: <int> }"` (record literal — **never drop**; see OptionalConfigs section). **Drop** `AdvancedFormat` (no Reactive equivalent — use ExtendedClass for visual customisation). |
| UserInitials | **UserAvatar** (Content) | Different name; map `Name`, `Color`, `Shape`, `Size` params |

Structure & Adaptive:
| Traditional (OutSystemsUIWeb) | Reactive (OutSystemsUI) | Notes |
|---|---|---|
| AlignCenter | **AlignCenter** (Utilities) | Direct equivalent. Rename: `Orientation`→`IsHorizontal` (boolean: `True` for horizontal centering, `False` for vertical). |
| Columns2 | **Columns2** (Adaptive) | Direct equivalent; map `GutterSize`, `TabletBehavior`, `PhoneBehavior` params |
| Columns3 | **Columns3** (Adaptive) | Direct equivalent |
| Columns4 | **Columns4** (Adaptive) | Direct equivalent |
| Columns5 | **Columns5** (Adaptive) | Direct equivalent |
| Columns6 | **Columns6** (Adaptive) | Direct equivalent |
| ColumnsMediumLeft | **ColumnsMediumLeft** (Adaptive) | Direct equivalent |
| ColumnsMediumRight | **ColumnsMediumRight** (Adaptive) | Direct equivalent |
| ColumnsSmallLeft | **ColumnsSmallLeft** (Adaptive) | Direct equivalent |
| ColumnsSmallRight | **ColumnsSmallRight** (Adaptive) | Direct equivalent |
| Gallery | **Gallery** (Adaptive) | Direct equivalent. Renames: `ItemsDesktop`→`RowItemsDesktop`, `ItemsTablet`→`RowItemsTablet`, `ItemsPhone`→`RowItemsPhone`. |

Utilities:
| Traditional (OutSystemsUIWeb) | Reactive (OutSystemsUI) | Notes |
|---|---|---|
| Animate | **Animate** (Interaction) | Direct equivalent. **Mandatory `AnimationType`** in Reactive — pick from animation catalog (e.g., `"FadeIn"`, `"SlideInUp"`); replaces Traditional `EnterAnimation`/`LeaveAnimation` (both **dropped** — Reactive uses a single animation type). Map `Speed`, `Delay`. **Drop** `ExtendedClass` (no Reactive equivalent at this widget — apply via wrapping container). |
| Separator | **Separator** (Utilities) | Direct equivalent; map `Color`, `Space`, `IsVertical` params |
| Fieldset | Container + CSS class | No direct equivalent; use Container with `fieldset` CSS or Form |
| StackedIcon | No direct equivalent | Reconstruct with two nested Icon widgets and CSS positioning |
| Iframe (OutSystemsUIWeb) | **HTML Element** with `Tag = "iframe"` | Copy the pattern's properties into the element's Attributes: `SourceURL` → `src`, `Title` → `title`, `Height` → `height`, `Width` → `width` (keep each as the same expression; Height and Width default to `100%`). Don't use AdvancedHtml or an Expression with iframe HTML (`security-tampering.md`). The target site must allow being embedded. |

Responsive:
| Traditional (OutSystemsUIWeb) | Reactive (OutSystemsUI) | Notes |
|---|---|---|
| DisplayOnDevice | **DisplayOnDevice** (Adaptive) | Direct equivalent; map `Behavior` param |
| ResponsiveTableRecords | Native **TableRecords** | Reactive TableRecords is responsive by default; remove the wrapper |
| MoveOnDevice | No direct equivalent | Use CSS media queries or DisplayOnDevice with duplicated content |

### RichWidgets-Specific Blocks → Reactive

| Traditional (RichWidgets) | Reactive | Notes |
|---|---|---|
| Container_ExpandCollapse | **Accordion** (Content) | Use Accordion for expand/collapse pattern |
| Help_Contextual / Help_Screen | **Tooltip** (Content) | Use Tooltip with `StartsOpen` and position params |
| Icon (RichWidgets) | Native **Icon** widget | The Service Studio plugin already replaces `RichWidgets\Icon` with an empty native `Icon` widget at the same parent slot (Object: `Icon`). Your job: populate `Icon` and `IconSize` from the Traditional original (look up the matching `UIBlockInstanceWidget[@SourceBlock=Icon]` in the trad screen JSON by widget tree position). The manager runs `t2r_tools icon --name '<Traditional Name>' --size '<Traditional Size>'` for each one (SKILL.md → the command list at its end) and passes the result in the packet's `helperResults`: set `Icon` and `IconSize` to the values it
printed (name: underscores → hyphens, e.g. `sign_in` → `"sign-in"`; size: `Pixels12`/`Pixels14`/`FontSize` →
`FontSize`; `Twotimes`/`Threetimes`/`Fourtimes` unchanged). The script rejects a size outside that list instead of
guessing — report it. |
| NotifyWidget / FakeNotifyWidget | **Block Event** system | Replace with Reactive event architecture |
| RemovePopups | `ShowPopup = False` on all popup variables | Close all popups by resetting boolean LocalVariables |
| Widget_Tooltip | **Tooltip** (Content) | Direct equivalent |
| ApplicationSwitcher | No equivalent needed | Reactive apps handle this via native navigation |
| DropDownMenu | **Submenu** or **OverflowMenu** (Navigation) | Use Submenu for nav menus, OverflowMenu for action menus |
| MenuSlider | **Sidebar** (Interaction) or custom | Use Sidebar for slide-out menu pattern |

### jQuery & Library Blocks — DROP ENTIRELY

These blocks provide jQuery/JS library infrastructure that is not needed in Reactive.
OutSystemsUI Reactive bundles its own dependencies internally. **Remove all references** (the block *instances* inside this module's units; the library blocks themselves belong to the producer module and are not touched, and none of this module's own units is deleted: see `manager-procedures.md` → "Never delete a unit just because nothing uses it").

> **Guard — drop the block only if nothing still depends on what it provided.** Converted scripts and
> JavaScript nodes sometimes still call the library/helper these blocks used to load, and the library is
> *not* bundled for them. Before deleting, confirm that no remaining script, JavaScript node or expression
> in the module calls it. If something does, keep (or supply) the dependency instead — see
> [defect-categories.md](../../defect-categories.md) § "Completeness gaps" — and make sure it loads before
> its consumers.

| Traditional Block | Action |
|---|---|
| jQueryUI, jQueryComponents, jQueryCookie | Remove — not needed in Reactive |
| jQueryUICompatibility, jQueryUIInternal, jQueryUILoader | Remove — not needed in Reactive |
| Deprecated_jQueryCurvycorners | Remove — not needed in Reactive |
| Choices_v3_0_3, JSON5_2_1_0, Moment_2_29_4 | Remove — OutSystemsUI bundles equivalents |
| Tippy_3_0_6, NoUiSlider_14_1_1, ProgressBarJS_1_0_0 | Remove — OutSystemsUI bundles equivalents |
| wNumb_1_2_0 | Remove — OutSystemsUI bundles equivalents |
| CSSVarsPonyfill, ClosestPolyfill, ObjectAssignPolyfill | Remove — modern browsers don't need polyfills |
| MobileScripts, AllowAddToIOSHome, MobileAddToIPhoneHomeBubble | Remove — Reactive handles PWA natively |

### Server Actions → Client Actions / Reactive Equivalents

| Traditional Action | Reactive Equivalent | Notes |
|---|---|---|
| Feedback_Message (server action call) | **`MessageNode`** (already converted by Service Studio) | See the Feedback section above — the plugin pre-converts these so the LLM should never need to touch them; if one slips through, emit a `MessageNode` (not an `ExecuteClientActionNode`). |
| List_Navigation_GetStartIndex | Keep: OSRM accessor used by the `List_Counter` rebind | See `pagination.md`; a `StartIndex` variable only on the optional native path |
| List_Navigation_ResetStartIndex | Keep: OSRM function the paired `List_Navigation` calls | `StartIndex = 0` assignment only on the optional native path |
| List_SortColumn_GetOrderBy | `TableSort` LocalVariable (direct read) | Screen-scoped; never a ClientVariable (`actions-logic.md`, sort sanitization) |
| List_SortColumn_SetOrderBy | `TableSort = <column-name literal>` assignment | Direct assignment in the OnSort ScreenAction; literals you control only |
| Input_FocusFirstInvalid | Built-in Reactive form validation | Remove call — Reactive forms handle natively |
| Input_AutoComplete_GetIdentifier | DropdownSearch selected value | Use DropdownSearch widget's bound variable |
| Input_AutoComplete_ShowList | DropdownSearch (automatic) | DropdownSearch shows results automatically |
| Popup_Editor_Close | `ShowPopup = False` assignment | Toggle boolean in ScreenAction |
| Popup_Editor_Notify | Trigger Block Event | Use Reactive event system |
| Popup_Editor_GetMessage | Block Event parameter | Pass data via event input parameters |
| Widget_Show | `ShowElement` client action (OutSystemsUI) | Or set Container `Visible` property |
| Widget_Hide | `HideElement` client action (OutSystemsUI) | Or set Container `Visible` property to False |
| Widget_Click | No equivalent | Use JS interop if needed; prefer ScreenAction logic |
| Tabs_ClientSide_GetJavaScriptToActivateTab | `SetActiveTab` client action (OutSystemsUI) | Use Tabs block API |
| Tabs_ClientSide_GetJavaScriptToDisableTab | `Tabs` block params | Set TabsHeaderItem properties |
| Tabs_ClientSide_GetJavaScriptToEnableTab | `Tabs` block params | Set TabsHeaderItem properties |
| Tabs_ClientSide_SetNextActiveTab | `SetActiveTab` client action (OutSystemsUI) | Use Tabs block API |
| List_BulkSelectToggleEnabled | Custom ScreenAction | Manage selection state with LocalVariable list |
| Menu_GetStyle | CSS class conditional | Use `If(IsActive, "active", "")` in ExtendedClass |
| ScrollToElement (OutSystemsUIWeb) | `ScrollToElement` client action (OutSystemsUI) | Direct equivalent |
| SetFocus (OutSystemsUIWeb) | `SetFocus` client action (OutSystemsUI) | Direct equivalent |
| ToggleElement (OutSystemsUIWeb) | `ToggleElement` client action of `OutSystemsReactiveMigration` (`WidgetId`, `TriggerButtonId`) | Same name; found with `searchDependencyElements` ([`dependency-mappings.md`](../../dependency-mappings.md)) |
| ToggleModal (OutSystemsUIWeb) | `ShowPopup` boolean toggle | Use Popup widget with boolean binding |
| ToggleSidebar (OutSystemsUIWeb) | `ToggleSidebar` client action (OutSystemsUI) | Direct equivalent |

### Removing mock-of-server-function `ClientAction`s left by the converter

When the Traditional → Reactive converter cannot migrate a server function from a
Traditional reference module (e.g. `RichWidgets`, `OutSystemsUIWeb`, `OutSystemsUI`),
it emits a **local mock `ClientAction`** under a folder named after that module. Each
mock is empty except for a `CommentNode` shaped exactly like:

> `TODO: Mock of server function <ActionName> from dependency <ModuleName>`

The mock surfaces in validation as a `Reminder` and an `Unused user action`
warning. When its only callers were `UIBlockInstanceWidget`s you also removed (e.g. dropping the
`List_Navigation` widget from a Users screen makes `RichWidgets\List_Navigation_GetStartIndex`
orphan; replacing `Widget_Show` calls with the OutSystemsUI `ShowElement` client
action makes `OutSystemsUIWeb\Widget_Show` orphan), **leave the orphan mock `ClientAction` in place** and list it in § 9
under "Unused units left in place" (`manager-procedures.md` → "Never delete a unit just because nothing uses it"). Delete it only if the user's
request names it.

**Rule of thumb:** removing a `UIBlockInstanceWidget` whose
`SourceBlock` was sourced from a Traditional dependency module (RichWidgets,
OutSystemsUIWeb, OutSystemsUI, OutSystemsCharts, …) removes the **widget**, not the mock action it called. Never touch `List_Navigation_GetStartIndex` or `List_Navigation_ResetStartIndex` while a kept `List_Navigation` / `List_Counter` block (`pagination.md`) still uses them.

Common targets:
- `RichWidgets\List_Navigation_GetStartIndex`, `List_Navigation_ResetStartIndex`,
  `List_SortColumn_GetOrderBy`, `List_SortColumn_SetOrderBy`,
  `Input_FocusFirstInvalid`, `Tabs_ClientSide_*`
- `OutSystemsUIWeb\Widget_Show`, `Widget_Hide`, `Widget_Click`,
  `Popup_Editor_Close`, `Popup_Editor_Notify`, `Popup_Editor_GetMessage`

Leave the mock alone only when:
1. The patch keeps a `UIBlockInstanceWidget` that still legitimately calls it
   (some screens may keep a Traditional behaviour you can't fully migrate yet), or
2. A user-defined `ScreenAction`/`ClientAction` calls the mock outside of any
   removed widget — in that case the LLM should rewrite that call to the proper
   Reactive equivalent before removing the mock.

### Theme Mapping

| Traditional | Reactive |
|---|---|
| BaseTheme (London) / London / LondonFluid | **OutSystemsUI** theme |
| Chicago theme | **OutSystemsUI** theme (with custom CSS if needed) |
| Detroit theme | **OutSystemsUI** theme (with custom CSS if needed) |

### Traditional Web App Common-flow content → Reactive equivalents

When a Traditional Web App module is created from the platform's Web template,
its `Common` flow is seeded with a fixed set of WebBlocks / WebScreens
(`ApplicationTitle`, `Menu`, `Login`, `LayoutTopMenu`, …). The C# plugin
that produces the converted Reactive module **deletes those Traditional
template originals** and **clones their Reactive counterparts natively** from
`Template_ReactiveWebApp` (Common: `ApplicationTitle`, `Menu`, `MenuIcon`,
`UserInfo`, `Login`, `InvalidPermissions`, `RedirectToURL`; Layouts:
`LayoutBase`, `LayoutBaseSection`, `LayoutBlank`, `LayoutSideMenu`,
`LayoutTopMenu`; ClientVariables `LastURL`+`Username`; ServerActions
`Authentication\DoLogin`+`Authentication\DoLogout`).

Use this table when you encounter a Traditional reference to a Common-flow
template element and need to point it at the Reactive replacement. When the
Reactive cell is **None**, the user's intent must be re-implemented elsewhere
(usually as a new screen, a Common `OnException` handler tweak, or a layout
swap).

| Traditional (Common\…) | Reactive | Notes |
|---|---|---|
| `ApplicationTitle` (WebBlock) | `Common\ApplicationTitle` (UIBlock) | Same name, kept in Common |
| `Menu` (WebBlock) | `Common\Menu` (UIBlock) | Same name |
| `MenuIcon` (WebBlock) | `Common\MenuIcon` (UIBlock) | Same name |
| `LoginInfo` (WebBlock) | `Common\UserInfo` (UIBlock) | **Renamed** — patch `SourceBlock=LoginInfo` → `UserInfo`, and keep `UserInfo` as the template has it (section below) |
| `LayoutTopMenu` (WebBlock) | `Layouts\LayoutTopMenu` (UIBlock) | Moved from Common to the new Layouts flow |
| `LayoutSideMenu` (WebBlock) | `Layouts\LayoutSideMenu` (UIBlock) | Moved to Layouts flow |
| `Layout_Website` (WebBlock) | `Layouts\LayoutBase` (UIBlock) | Closest equivalent — adapt placeholders |
| `Login` (WebScreen) | `Common\Login` (UIScreen) | Same name; Login ScreenAction must call `Authentication\DoLogin` (see login-auth) |
| `InvalidPermissions` (WebScreen) | `Common\InvalidPermissions` (UIScreen) | Same name |
| `NoPermission` (WebScreen) | `Common\InvalidPermissions` (UIScreen) | **Collapsed** — point references at `InvalidPermissions` |
| `InternalError` (WebScreen) | (none — drop reference) | Reactive uses Common flow's `OnException` handler instead |
| `MyInfo` (WebScreen) | (none) | **Not rebuilt** — the Reactive user info links to no My Info screen (section below) |
| `ExternalURL` (ExternalSite) | `Common\RedirectToURL` (ExternalSite) | **Renamed**; same single URL parameter |

> The manager applies the Common-flow `SourceBlock` name swaps in the table above (driven by the
> converted module's validation errors), then propagates any customizations the user made to those
> Common-flow elements onto the freshly cloned Reactive equivalents, except the user info (next section).

### User info: the Reactive default, not the Traditional behaviour

The converted app's user info is the Reactive template's `Common\UserInfo` as the template ships it: the signed-in user's name
with a Logout action, and a Login link when nobody is signed in. It links to no My Info screen. That is the target, not the
Traditional `LoginInfo` / `MyInfo` behaviour:

- Every Traditional `LoginInfo` instance becomes a `Common\UserInfo` instance (table above). Do not repair, restyle or rebuild a
  converted `LoginInfo` block, and do not carry its customizations (a name lookup, truncation, an avatar, a link to My Info) onto
  `UserInfo`. A `LoginInfo` block that nothing places any more stays in the module unchanged (a unit is never deleted unasked),
  listed in § 9.
- Do not rebuild `MyInfo`, `EditMyInfo` or `ChangePassword`: no profile form, no password form, no new action or data source for
  them. Remove the links that lead to `MyInfo` (the user name, a menu entry), with `getReferrers` on the screen. The screen
  stays in the module, unlinked and unchanged, with its migration stand-ins, and is listed in § 9 so the developer can delete it.
- What the Traditional app offered there and the converted app does not (editing one's own profile, changing one's password) is
  one line in § 9 under the design differences, not a defect. When the Traditional `MyInfo` carries the app's own content beyond
  those two blocks, list that content under "Needs manual attention" instead.
- It is not a finding for any analyst: neither the missing My Info link, nor the look of the user name, nor an empty `MyInfo`
  screen is `parity` or `breaks`, and the runtime test has no behaviour for them. The user can still ask for My Info in their
  own words; that request is followed.
