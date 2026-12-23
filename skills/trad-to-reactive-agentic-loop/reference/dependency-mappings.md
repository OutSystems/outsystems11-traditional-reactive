# Dependencies and the Reactive replacements of Traditional libraries (SKILL.md § 2, § 5.2)

The converter leaves a **stand-in** for what it could not map: a block in the `ToBeFixed` flow whose description reads
`<Library> <flow>\<name>` (for example `OutSystemsUIWeb Navigation\Tabs`), or a Run Server Action node with `Action == null` whose arguments
are still attached. Many have a Reactive equivalent in a module the Reactive module does not reference yet, or references only in part.
Finding it, adding the dependency and rewiring the stand-in is **in scope for the run** ("Fixable blockers are never a reason to ask").

## The tools

Both tools exist from **Service Studio 11.55.101**. On an earlier version (neither is among the Service Studio tools) § 2 adds no
reference: the stand-ins stay, `missing-refs` lists their producers, and the user adds them in Manage Dependencies when the startup
question asks (SKILL.md § 1 step 6); § 2 then runs again and rewires them.

| Tool | Use |
|---|---|
| `searchDependencyElements` | `eSpaceName`, optional `producer` (key or exact name) and `textFilter` (case-insensitive part of an element name). Returns each module the open one can reference with its public elements: `name`, `key`, `kind` (`ReferenceWebBlock`, `ReferenceClientAction`, `ReferenceAction`, `ReferenceStructure`, `ReferenceStaticEntity`, ...) and `isReferenced`. **Never call it unfiltered** (about 1 MB; the result is saved to a file). Names repeat across modules and inside one (`Card`, `Alert`): pass **keys**. |
| `addDependency` | `eSpaceName`, `producer`, `elements` (keys or exact names). Answers `status: added` (with `added`, `alreadyReferenced`, `notPublic`, `missing`, `circularWarning`, `hasErrors`, `hasWarnings`) or `blocked`. An unknown element fails the whole call with nothing added. It may import more than was named (an element's own structures). |

- **It refuses while an edit session is open for the module**: add dependencies where § 2 has ended the session. A later round that
  needs another one does not merge for it (the merge gate refuses a merge before the round is audited, and every merge counts toward
  the cap): it logs `dependency: <producer>.<element> needed`, and after the round's § 6 merge and § 7 publish it runs
  `endOmlEditSession`, adds, and runs `startOmlEditSession` again (a new working copy is taken, so the added references are in it).
- `status: blocked` means the user has not granted Service Studio's write permission for it, and a call the agent runtime's permission mode
  refuses (a deny or ask rule in settings, or no allow rule once the turn that started the skill is over: SKILL.md § 0, Permissions;
  `permissions-check` lists the tool) is the same case. Do not work around it (never by
  another route to the same reference): log `dependency: <producer>.<element> not added (permission not granted)`, keep the stand-in
  and list it in § 9 under "Needs manual attention" (`migration/HANDOFF.md` lists it too).
- An element the answer lists in `missing`, or a call that fails because the element is unknown: try **once** more with the key
  `searchDependencyElements` gives for it (names repeat), then stop. Never try other spellings, the flow's name, another producer form
  or the same call in a later round: the element cannot be referenced from this module (a defect of the producer, or an element that is
  not public there). Log `dependency: <element> not found (addDependency answers missing: <producer>)`, keep the stand-in, park its
  ledger key with `t2r_tools needs-user <key> --reason "<producer>.<element> cannot be referenced"` and list it in § 9.
- `hasErrors` / `hasWarnings` describe the whole module, not the new reference. Re-read validation to see what the dependency fixed.
- There is **no tool to remove a dependency** in this Service Studio. An unused reference is left and listed in § 9; never claim one was removed.
- A name that exists in two referenced modules gets a numeric suffix in the Reactive module (`Orientation2`, `Trigger2`). An entity
  resolves in expressions only **once it is a dependency**: before it is, `Entities.<Name>` is unknown, and `Entities.<Name>.<Record>`
  fails with "Record X does not exist" when the wrong module's entity is meant. Read the records of a static entity from the producer's own
  module with `runQuery` `Root { Entities { Name Records { Identifier } } }` (the field is `Identifier`; asking for `Name` fails with a very
  long error).

## Finding the replacement

1. Read the stand-in's description for the Traditional element. For an action node, take the name of the missing action from its
   validation message ("Unknown 'X' Action").
2. **Where to look depends on the stand-in's library** (the `<Library>` of its description).
   - **`RichWidgets` or `OutSystemsUIWeb`**: search `OutSystemsUI` (blocks, client actions, structures, static entities) and
     `OutSystemsReactiveMigration` (Reactive versions of `RichWidgets`, `OutSystemsUIWeb` helpers and the layouts) with
     `searchDependencyElements` (`producer` + `textFilter`). When the migration module holds an element with the Traditional name **and
     the Traditional inputs**, that one is used (it reproduces the Traditional behaviour:
     [`widget-mapping.md`](rules/topics/widget-mapping.md) → "Migration reference modules"); otherwise the `OutSystemsUI` one. **Check the native Reactive widgets before saying "no equivalent"**:
     `ButtonGroup`, `Dropdown`, `Input` and others are widgets of the platform, not blocks of a library; a search of `OutSystemsUI` alone
     does not find them. `OutSystemsCharts` is not searched for these.
   - **`Charts` or `OutSystemsChartsWeb`**: look in `OutSystemsCharts` only, and in no other module. Not `OutSystemsUI`,
     `OutSystemsReactiveMigration` or the native widgets.
   - For both, a same-named element is the usual match; confirm with the inputs (item 5).
   - **A module of the producer plan** (`convert-producers-first.md`): its Reactive module is the one `t2r_tools plan-status` names,
     passed to `searchDependencyElements` and `addDependency` by its **key**, never found by name (every conversion makes a new
     module, so a name can match several), and nothing else is searched for these stand-ins. When the plan **has published** it
     (`plan-status` `published`), this § 2 binds it now. When the plan converts it **after** this module (`missing-refs`
     `waitingForPlan`), it is not searched for at all: it is bound when the plan takes this module back ("Going back"), where its
     `circularWarning` is expected, not a refusal.
   - **Any other library** (a Forge component, another producer of the environment): none of those replacement modules or native widgets
     has its elements, so they are **not searched**. Look for the library's own Reactive counterpart on the server instead: take the
     library's name without a `Traditional`, `Web` or `Reactive` part (`FunWidgetsTraditional` → `FunWidgets`) and call
     `searchDependencyElements` with `producer` set to the exact name of each likely candidate (`FunWidgets`, `FunWidgetsReactive`, the
     base name with `_Reactive`) and `textFilter` the element's name. When no candidate name matches a module, call it once with only
     `textFilter` (the element's name) and keep the modules whose name contains that base name. A module found only as Traditional cannot
     be referenced from a Reactive module and is no counterpart. Confirm the match with the inputs and placeholders (item 5): the same
     name in an unrelated module is not a match.
3. Found: add the module's element (`addDependency`) and rewire as in "Rewiring a block stand-in".
4. Nothing found: **leave the stand-in as it is**, log `dependency: <element> not found (searched <modules>)` (the element is the name
   in the stand-in's description; `missing-refs` reads this line, so the startup question does not ask the user to add a reference that
   does not exist), and say so in § 9 as "no Reactive equivalent found": the Traditional library and element, the candidate names searched,
   and that its Reactive version has to exist in the environment (be published or installed) before the element can be wired.
5. Read the producer's real signature before wiring: a throw-probe printing `block.InputParameters`, the instance's `EventHandlers`
   (`Event.Name` and `Event.InputParameters`) and `PlaceholdersContent`, on a throwaway instance created and never saved.

## Rewiring a block stand-in

- **Retarget the instance in place** (`instance.SourceBlock = <real block signature>`): its children are kept, and a placeholder of the
  same name keeps its content. Then remove what the new block does not have: arguments with `Parameter == null`, placeholder contents
  with `Placeholder == null` (**only when empty; refuse and rebuild when one holds content**, and delete nothing else). Re-set every
  argument that has an equivalent (names differ: below). Item blocks inside a placeholder whose name changed are recreated by the platform as the
  replacement's items; for a placeholder that keeps its name they stay the old items and each is retargeted too.
- **A placeholder with the same name but another meaning swaps its content** (a tooltip's trigger and its text). Detect it from the
  placeholders' descriptions; rebuild the contents in the right placeholders (create the same widgets again, copy the texts and the click
  destinations) instead of keeping the retargeted ones.
- **Move content by rebuilding it, never with `Copy`.** On Service Studio 11.55.103, `Copy` of a Table Records widget, and of the
  widgets in a columns placeholder, crashes the runner (`Unrecoverable Exception`, nothing saved); one run spent six crashing applies
  finding that out. Create the widgets again with `CreateWidget` in the target placeholder and set their texts, values, bindings and
  styles from the unit's dump (`model-api-mechanics.md` → "`Copy` crashes the runner").
- A pattern that **enhanced a native widget next to it** (a Traditional dropdown or date input found by id) has no counterpart: the native
  widget is the replacement. Delete the stand-in instance only, fix the variable's type (below), and keep the widget.
- A stand-in's **argument typed with the library's static entity** (orientation, position, trigger) must use the Reactive library's entity:
  add that entity as a dependency, then use the suffixed name (`Entities.Orientation2.Vertical`). Add it **in the same window as the
  block** (§ 2, before the edit session restarts): `addDependency` refuses once a session is open, so an entity or structure found
  missing during the rewiring costs another end-and-restart of the session. Read the stand-ins' arguments first and name every entity
  and structure they are typed with in the one `addDependency` call.
- Name the new widget as the old one when other expressions use it (`<Name>.Id`): delete the stand-in first, then create the widget.
- **Delete the stand-in block once every caller is rewired** (`getReferrers` empty), in the apply that rewires the last one, and the
  `ToBeFixed` flow when no unit is left in it (`manager-procedures.md` → "The ToBeFixed UIFlow", rule 3). A stand-in this run did not
  replace is left alone. Name each deletion in the change log and in § 9.

## Mapping: `OutSystemsUIWeb` / `RichWidgets` → `OutSystemsUI` / `OutSystemsReactiveMigration` / native

Verified against Service Studio 11.55.101, `OutSystemsUI` 3.0.0, `OutSystemsUIWeb` 1.12.9. `n/v` = not verified in a running app.

Where [`widget-mapping.md`](rules/topics/widget-mapping.md) has a row for the same element, it is the source for the input renames and
drops; this page adds how to find the element, add it and rewire a stand-in. The two must not differ: a difference is a defect in one
of them and is fixed there.

### Blocks and widgets

| Traditional stand-in | Reactive replacement | Inputs and placeholders |
|---|---|---|
| `Navigation\Tabs`, `TabsHeaderItem`, `TabsContentItem` | `OutSystemsUI` `Tabs`, `TabsHeaderItem`, `TabsContentItem` | `Orientation` → `TabsOrientation` (entity `Orientation` of `OutSystemsUI`); `ActiveTab` + `ActiveTabAsIndex` → `StartingTab` (an index); `IsRight` → `TabsVerticalPosition` (n/v); `IsJustified` → `OptionalConfigs = "{ JustifyHeaders: <bool> }"` (never dropped); an item's `DataTab`: dropped; `ExtendedClass` same. Placeholders `Tabs_Header` / `Tabs_Content` → `Header` / `Content`. Adding `Tabs` also imports `TabsOptionalConfigs`. |
| `Navigation\Breadcrumbs`, `BreadcrumbsItem` | `OutSystemsUI` `Breadcrumbs`, `BreadcrumbsItem` | `ExtendedClass`; placeholders `Content`, `Title`, `Icon` keep their names: retarget the parent **and each item**. |
| `Content\Tooltip` | `OutSystemsUI` `Tooltip` (flow `Content2`) | Inputs as in [`widget-mapping.md`](rules/topics/widget-mapping.md) (the Tooltip row: `IsVisible` → `StartsOpen`, `Position`, `Trigger`); the entities `Position` (`Top`, `Bottom`, `Left`, `Right`, `Center`, `TopLeft`, `TopRight`, `BottomLeft`, `BottomRight`) and `Trigger` (`OnHover`, `OnClick`) are `OutSystemsUI`'s. Stand-in `Widget` (the anchor) → `Content`; stand-in `Content` (the text) → `Tooltip`: **swapped by name, rebuild**. |
| `Content\Balloon` | `OutSystemsUI` `Tooltip` with `Trigger.OnClick` | `OutSystemsUI` has no `Balloon`. The anchor widget (found by `WidgetId` in Traditional) moves **inside** `Tooltip`'s `Content` placeholder: recreate it there (style, variable, width), balloon text in `Tooltip`. n/v. |
| `Controls\DatePicker` | `OutSystemsUI` `DatePickerRange` when `SelectInterval = True`, else `DatePicker` | Inputs, `OptionalConfigs` (`InitialDate`, `MinDate`, `MaxDate`: never dropped) and the inner `Input`'s variable as in [`widget-mapping.md`](rules/topics/widget-mapping.md) (the DatePicker row and "DatePicker inner Input + OnSelected handler"). The range block has its own `OnSelected(DatePickerId, SelectedStartDate, SelectedEndDate)` and the inner `Input` in placeholder `Datepicker` needs a `Variable` and the event its handler. The sibling native input is deleted. |
| `Controls\Dropdown`, `DropdownSelect` | the **native `Dropdown` widget** | The pattern only enhanced the native dropdown next to it: delete the stand-in instance. For a `Dropdown` that built its list from links, create the native widget (`SetList`, `SetLabels`, `SetValues`, `SetVariable`). A variable bound to `<Entity>.Id` must have the entity's identifier type (`IServerEntitySignature.IdentifierType`), not Text or Integer. `OutSystemsUI` `DropdownSearch`, `DropdownTags`, `DropdownServerSide` are the choice for search, tags or server-side lists (inputs `OptionsList`, `StartingSelection`, `OptionalConfigs`). |
| `Controls\ButtonGroup`, `ButtonGroupItem` | the **native `ButtonGroup` widget** with `ButtonGroupItem` children | Creating the widget adds three items with no value: delete those. Item `Value` is an expression (`"1"`), its text in the item. `IsJustified`: dropped. For a stand-in this is the replacement; the radio group of [`widget-recipes.md`](widget-recipes.md) → "Form widgets" is for a group the converter already turned into radio buttons. |
| `ListBox` (RichWidgets, left as `ListBoxNotImported`) | as the ListBox row of [`widget-mapping.md`](rules/topics/widget-mapping.md): a `Container` of `Checkbox` widgets or `DropdownSearch` with `AllowMultipleSelection: True` (multiple selection), the native `Dropdown` (single selection) | Nothing is lost: the selection kind of the Traditional widget decides which. |
| `Sidebar` block | `OutSystemsUI` `Sidebar` | Already mapped by the converter; its event `OnToggle(SidebarId, IsOpen)`. |

### Actions

| Traditional action (`WidgetId`, ...) | Reactive replacement |
|---|---|
| `ToggleElement` | `OutSystemsReactiveMigration` client action `ToggleElement(WidgetId, TriggerButtonId)`. |
| `SetFocus` | `OutSystemsUI` client action `SetFocus(WidgetId)` (no server call); the migration module's server `SetFocus` still works. |
| `ScrollToElement` | `OutSystemsUI` client action `ScrollToElement(WidgetId*, IsSmooth, OffSet, ElementParentClass, ScrollDelay)`. |
| `ToggleSidebar` | the `OutSystemsUI` client action `ToggleSidebar` when `searchDependencyElements` finds it ([`widget-mapping.md`](rules/topics/widget-mapping.md) names it a direct equivalent). When it does not (the search of the Service Studio this page was written with found only these), `SidebarOpen` / `SidebarClose(WidgetId)` driven by a Boolean local, with the sidebar's `OnToggle(SidebarId, IsOpen)` handler assigning it (else the variable drifts when the user closes the sidebar). `DEPRECATED_SidebarToggle` is not a choice. |
| `Widget_Hide`, `Widget_Show` (RichWidgets), `HideElement`, `ShowElement` | the `OutSystemsUI` client action `HideElement` / `ShowElement` when the search finds it (the `Widget_Hide` row of [`widget-mapping.md`](rules/topics/widget-mapping.md)); otherwise its other option, a Boolean local variable bound to the widget's `Visible` (`True` / `False` assigned in the action; the Traditional `hidden` class removed). |

How an unknown action is rewired: a **screen action is a client action**, so its Run Server Action node with `Action == null` is replaced
by an Execute Client Action node (same name plus `Call`, the old argument kept as the `WidgetId`, same position, the start and the old
node's target reconnected, the old node deleted in the same apply). Inside a **server** action there is no client equivalent: delete the
dead node, reconnect its neighbours, and call the client action from the screen action that calls the server one.

## Mapping: `Charts` → `OutSystemsCharts`

| Traditional (`Charts`) | Reactive (`OutSystemsCharts`) |
|---|---|
| Blocks `AreaChart`, `BarChart`, `ColumnChart`, `LineChart`, `PieChart` | The same names in `OutSystemsCharts` (flow `Charts`): **the converter already maps them**, with the add-on blocks `ChartXAxis`, `ChartYAxis`, `ChartLegend`, `ChartSeriesStyling` (flow `Charts2`) and the structure `DataPoint`. The `_v1` blocks (flow `Version1`, `AreaChart_v1` ...) keep the old Traditional signature. `DonutChart` and `RadarChart` are new. |
| Structures `DataPoint`, `ChartFormat`, `XAxisFormat`, `YAxisFormat`, `AdvancedFormat`, `AdvancedDataPointFormat`, `AdvancedDataSeriesFormat` | `DataPoint` (new API) or `Legacy_DataPoint`, `Legacy_ChartFormat`, `Legacy_XAxisFormat`, `Legacy_YAxisFormat`, `Legacy_AdvancedFormat`, `Legacy_AdvancedDataPointFormat`, `Legacy_AdvancedDataSeriesFormat` |
| Actions `DataPoint_Init`, `DataPoint_InitMissing`, `ChartFormat_Init`, `XAxisFormat_Init`, `YAxisFormat_Init`, `AdvancedFormat_Init` | The same names with the suffix `_v1` (client actions), returning the `Legacy_*` structures. |
| Static entities `StackingType`, `LegendPosition`, `ValuesType` | `StackingType`, `LegendPosition`, `ValuesType`; the `_v1` entities (`StackingType_v1`, `LegendPosition_v1`, `XAxisValuesType_v1`) go with the `_v1` blocks. |
| `DataPoint_GetClicked` (called in the chart's On Click) | no action: the block event `OnDataPointClick` carries the clicked point. |
| Server actions of the old library (`GetHighChartsJSON`, `*ToHighCharts`, `InternalSeries*`, `Internal*`) | internal; nothing to map. A call to one is a defect to report. |

Pick the new-API block when the converter did (no re-wiring); use the `_v1` block and `Legacy_*` structures only when the Traditional
screen builds the data with the old `*_Init` actions. The chart rows were read from the two libraries' public elements and the converted
screen; they were not exercised in a running app (n/v).

## What this page does not change

- The rewiring runs in § 2, right after the dependencies are added and before the survey (§ 3), so the validation and the analysts see the
  module without the stand-ins. A later round that finds another stand-in or unknown action rewires it in the § 5 apply of the next
  round, once the dependency is added after the round's merge (see "The tools"). Every change is a full-lambda apply with `getReferrers`
  before a removal, audited like any other, and merged once per iteration.
- A replacement may change behaviour (a dropped input, a state variable, a multi-select lost): log each as
  `unattended: <unit>: <what changed> (Traditional: <the behaviour it replaces>)`, so § 9 lists it under "Decisions taken for you".
