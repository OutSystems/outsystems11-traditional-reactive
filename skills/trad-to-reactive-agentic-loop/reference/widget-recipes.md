# Reactive widget and block recipes (verified)

Every recipe below was run against a live Service Studio during the conversion of a real module, came back with 0 validation errors and was published. They are the shortest routes to the shapes the converter drops most often (a Panel, a card, a chart, a radio group, a gated data action). Section numbers (§ n) refer to `SKILL.md`. Read this file before the first rebuild of a block that holds unresolved `ToBeFixed\…` instances (§ 5.0), before creating a chart or radio group, and before fixing an error that "Interim recipes for converter gaps" names, together with [`model-api-mechanics.md`](model-api-mechanics.md).

Contents: [Finding things](#finding-things) · [Setting expressions](#setting-expressions) · [Names that do not exist](#names-that-do-not-exist) · [Pattern blocks](#pattern-blocks-a-converted-ui-pattern-library) · [Charts](#charts-outsystemscharts) · [Form widgets](#form-widgets) · [A gated block data action](#a-gated-block-data-action) · [Wiring nodes](#wiring-nodes) · [Interim recipes for converter gaps](#interim-recipes-for-converter-gaps) · [Cleaning up after a rebuild](#cleaning-up-after-a-rebuild)

## Finding things

- **A block of this module, whatever its flow:** `eSpace.MobileFlows.SelectMany(f => f.Nodes.OfType<IMobileBlock>()).First(b => b.Name == "X")`. With the flow known: `eSpace.MobileFlows.Named("Flow1").Nodes.OfType<IMobileBlock>().Named("X")`. There is no `eSpace.Blocks`.
- **A block of a referenced module:** do not guess its flow name. `eSpace.References.Named("<PatternLibrary>_Reactive").GetAllDescendantsOfType<OutSystems.Model.UI.Mobile.IMobileBlockSignature>().First(b => b.Name == "Panel")` always works; `.MobileFlows.Named("Content")` failed (`Unable to find object with Name equal to Content`) because the Reactive flow names differ from the Traditional ones. `OutSystemsCharts` is the exception that works by flow: `.MobileFlows.Named("Charts")` and `.MobileFlows.Named("Charts2")`.
- **Unresolved instances** (the converter's `ToBeFixed\X` instances): `blk.GetAllDescendantsOfType<OutSystems.Model.UI.Mobile.Widgets.IMobileBlockInstanceWidget>().Where(w => w.SourceBlock == null)`. Such an instance has **no placeholders** (`PlaceholdersContent` is empty) until you set `inst.SourceBlock = <signature>`; set it first, then fill the placeholders. When a block has two broken instances, tell them apart by what encloses them (`w.Parent.ToString()` contains the placeholder name, for example `CardBack`).
- **A placeholder of an instance:** `inst.PlaceholdersContent.First(p => p.Placeholder != null && p.Placeholder.Name == "Content")`, then `.CreateWidget<T>()` on it.
- **Block inputs:** `inst.SetArgumentValue(sig.InputParameters.Named("Height"), "\"300\"")`. The second argument is the expression text.

## Setting expressions

- Every `SetValue`, `SetSource`, `SetCondition`, `SetStyle`, `SetVariable` takes the expression as a C# string. A **text literal needs its own quotes**: `SetStyle("\"Text_Note\"")`, `SetStyleClasses("\"Bold Text_large\"")`, `SetArgumentValue(p, "\"Count\"")`. An unquoted word is read as a variable and fails with `Can't identify`.
- **`IRadioButton.SetValue(string)` binds the `object` overload and leaves the value unset** (validation: `Value must be set`, on every radio). Declare an expression first: `OutSystems.Model.Expressions.ExpressionDefinition v = "0"; radio.SetValue(v);`.
- **A value that must be a Text from a LongInteger identifier:** `LongIntegerToText(IdentifierToLongInteger(x))`; `IdentifierToText` accepts only Text identifiers and warns otherwise.
- **`ServiceStudio.Plugin.NRWidgets.IExpression` must be written in full**; the short name collides with `OutSystems.Model.Expressions.IExpression` (see the `servicestudio-mcp-oml` skill, `reactive-widget-api.md`).

## Names that do not exist

These each cost a compile round-trip; use the right-hand column.

| Tried | Use |
|---|---|
| `ITable` | `ServiceStudio.Plugin.NRWidgets.ITableRecords` (`SetSource`, `HeaderRow` / `Row` with `CreateWidget<IHeaderCell>()` / `CreateWidget<IRowCell>()`; no `LineCount` or `StartIndex`: paging is done by the pager block, see `topics/pagination.md`) |
| `IMobileScreenAction` | `var` (`blk.ScreenActions.First(a => a.Name == "Save")`) |
| `IContainer.OnClick` | wrap the content in an `ILink` and set `link.OnClick.Destination` |
| `eSpace.Blocks` | does not compile on this host (`CS1061`); use the `MobileFlows` route above, ending in `.Nodes.OfType<IMobileBlock>().Named("<Block>")` with the name written out, which the merge gate scopes to that block (see `model-api-mechanics.md` → "Write applies the gate can scope") |
| `Entities.LegendPosition.Bottom` | `Entities.LegendPosition2.Bottom` (the charts library names its enums with a `2`) |
| `Entities.StackingType.Stacked` | `Entities.StackingType2.Stacked` |
| a `.Assembly` or `System.…` token in a lambda | rejected by the host; see `model-api-mechanics.md` |
| `IMobileBlockSignature.Placeholders` | the placeholders of an instance: set `inst.SourceBlock = sig` on a probe instance, then read `inst.PlaceholdersContent` (`p.Placeholder.Name`); see "Finding things" |
| `INode` | `OutSystems.Model.IFlowNode` (any node of a flow), or `IActionNode` for one that runs an action |
| `.Name` on a widget of a base type (`IWidget`, an `OfType<…>` of an interface without it) | cast to the concrete widget type first (`IContainer`, `IButton`, `IMobileBlockInstanceWidget` …); `obj.GetType().GetInterfaces()` says which it implements |
| `IExtendedProperty.Name` | `ep.Property` (the attribute's name), and `ep.Value` for its expression |
| `IScreenAction.Flow` | `action.Nodes` (a node has no `Name` either: tell nodes apart by type, `OfType<…>`, and by what they target) |
| `HomeScreen` in a `runQuery` | `Root { DefaultScreen { Name } }` |
| `widget.MoveToStart()` | `widget.MoveBeforeSibling(<first sibling>)`, or `MoveToStart(widget)` on the sequence that holds it (`ISequence<T>`) |

## Pattern blocks (a converted UI-pattern library)

Resolve each with `GetAllDescendantsOfType<IMobileBlockSignature>()` as above. Placeholder and input names, as read from the library:

| Block | Placeholders | Inputs |
|---|---|---|
| `Panel` | `Title`, `Actions`, `Content`, `TitleFooter`, `ActionsFooter` | `UseContentPadding`, `ShowFooter` |
| `CardSimple` | `Title`, `Content`, `Actions` | |
| `BlankSlate` | `Content`, `Actions` | `Icon` (an `OutSystemsReactiveMigration` `IconName` identifier), `DisplayLarge` |
| `Columns2` | `Column1`, `Column2` | `TabletBehavior`, `PhoneBehavior`, `MarginBottom`, `UseGutter`, `UseBorder` |
| `SmallRightColumn` | `Column1`, `Column2` | same as `Columns2` |
| `Counter` | `Number`, `Label` | `BackgroundColor` (`Entities.Color.Gray`), `Size` |
| `TileNumber` | `Text` | `BackgroundColor`, `Number` (Text), `TooltipText`, `Size` |
| `FlipContent` | `CardFront`, `CardBack` | `TriggerEvent`, `BackButtonWidgetId`, `FrontButtonWidgetId` |
| `Tooltip` | | `WidgetId`, `Message`, `TriggerId`, `PositionId`, `maxWidth` |
| `TooltipContainer` | `Content` | as `Tooltip` without `Message` |

Every one of them has a `Postback` event. A block of the Traditional pattern library maps to the block of the same name here with the same placeholders (checked for the seven that the converter replaces with `ToBeFixed\…`).

## Charts (OutSystemsCharts)

- Chart blocks (`ColumnChart`, `LineChart`, `PieChart`) are in flow `Charts`; their add-ons (`ChartLegend`, `ChartYAxis`, `ChartXAxis`, `ChartSeriesStyling`) are in flow `Charts2` and go in the chart's `AddOns_Placeholder`.
- **A new chart instance already holds default add-ons** in `AddOns_Placeholder` (`ChartLegend`, `ChartYAxis`, `ChartXAxis`, `ChartSeriesStyling`). Clear the placeholder first, `placeholder.Widgets.ToList().ForEach(w => w.Delete());` (the converter does the same: "delete default content in AddOns_Placeholder placeholder"), then create each add-on once; or keep a default add-on and set its inputs. Adding a second one leaves two legends or two Y axes. **Check:** exactly one add-on of each kind per chart.
- **Legend, axis titles and data-point labels.** Current converter builds carry them from the Traditional chart, in screens and in blocks. On a module converted with an older build they are missing: `Position` and `Visible` of `ChartLegend` stay null (a Traditional `LegendPosition = Hidden` shows as a visible legend), the `ChartXAxis` / `ChartYAxis` `Title` stays null and `ShowDataPointValues` is not set. A rebuild, or a parity check of a chart on such a module, sets them on the add-ons in the chart's `AddOns_Placeholder` from the Traditional `LegendPosition`, `XAxisFormat`, `YAxisFormat` and `ChartFormat` arguments: `LegendPosition.Bottom` → `Entities.LegendPosition2.Bottom` (`Right` the same way) and `Hidden` → `Visible` = `False` on `ChartLegend`; each axis title is the text the Traditional format call set (`YAxisFormat_Init` for the Y axis), as a quoted literal (read it before deleting that call, next bullet but one); `ShowDataPointValues` on `ChartSeriesStyling`.
- `DataPointList` takes a list of `DataPoint2` (`Value` Decimal, `Label`, `SeriesName`, `Color`, `Tooltip`). From another record list: `GetX.List mapTo { Label: Row.Date, Value: Row.Count, SeriesName: Row.Name, Tooltip: Row.Name }`. `Height` is a Text input: `"\"300\""` is the correct form. A bare `120` also validates and publishes, but it was not exercised at runtime, so prefer the quoted form.
- Legend: `ChartLegend` with `Position` = `Entities.LegendPosition2.Bottom` (or `Right`) and `Visible` = `False` to hide it. Y axis title: `ChartYAxis` with `Title` = `"\"Count\""`. Stacked columns: `StackingType` = `Entities.StackingType2.Stacked`.
- **The Traditional `AdvancedFormat_Init(HighchartsJSON …)` and `YAxisFormat_Init` calls have no Reactive equivalent.** Delete the calls, the locals that held their records, the assignments from their outputs, the matching parameters of the preparation action and the arguments that fed them. This also removes the function-literal CSP finding. What the JavaScript did (for example hiding one series on load) is not reproduced; report it.
- A client function `DataPoint_Init` that the converter mocked returns an empty record. Make it assign `DataPoint.DataPoint2.Label/Value/SeriesName/Tooltip/Color` from its inputs.

## Form widgets

- **Radio group** (replaces Traditional `ButtonGroup3` with three `RadioButton`s on one variable; a `ButtonGroup` left as a `ToBeFixed` stand-in is replaced by the native `ButtonGroup` instead, `dependency-mappings.md`; `ph(host, name)` is the placeholder lookup from "Finding things"):
  ```csharp
  var rg = ph(host, "Actions").CreateWidget<ServiceStudio.Plugin.NRWidgets.IRadioGroup>();
  rg.Name = "OptionRadioGroup";
  rg.Widgets.ToList().ForEach(x => x.Delete());   // a new IRadioGroup ships with default radio buttons
  rg.SetVariable("SelectedOption");
  rg.OnChange.Destination = blk.ScreenActions.First(a => a.Name == "RefreshOnChange");
  int i = 0;                                       // i = the Traditional value of the option; use the Traditional values when they are not 0, 1, 2
  foreach (var label in new[] { "Option A", "Option B", "Option C" }) {
    var rb = rg.CreateWidget<ServiceStudio.Plugin.NRWidgets.IRadioButton>();
    rb.Widgets.ToList().ForEach(x => x.Delete());  // a new IRadioButton ships with default widgets
    OutSystems.Model.Expressions.ExpressionDefinition v = i.ToString(); rb.SetValue(v); i++;
    rb.CreateWidget<OutSystems.Model.UI.Mobile.Widgets.ITextWidget>().Text = label;
  }
  ```
  The two deletes are what the converter's own output does (comment "Deleting Widgets that are created by default when instantiating an IRadioGroup / IRadioButton"); without them the group keeps the defaults beside the real options (an old run left the default radios beside the real options and then renumbered every radio, so the real options ended up with the wrong values). **Check after the apply:** the group holds exactly the Traditional option count and every radio's value equals the Traditional value. Never renumber the values to clear `Value must be set`; fix the missing value on the offending radio (the `ExpressionDefinition` line above).
- **Dropdown** (replaces `ComboBox`): `dd.SetVariable("SelectedItem"); dd.SetList("GetItems.List"); dd.SetValues("Item.Id"); dd.SetLabels("Item.Label"); dd.OnChange.Destination = action;` Values and labels name the record by entity, not by `GetX.List.Current`.
- **A filter Dropdown that starts empty** (a Traditional `ComboBox` with a special "All" or blank option, whose variable stays empty so the
  list shows every record; also called a prompt, an empty or null option, a placeholder option or an "All" option): give the Reactive Dropdown an empty value, `dd.SetEmptyValue("\"All\"")` (the Traditional option's own text),
  and keep its variable and `OnChange` as they are. Without it, when the variable's value is not in the list (an empty identifier never
  is), the Dropdown writes the list's first value into the variable as it renders and fires `OnChange`: the screen opens filtered by
  the first item instead of showing all. With an empty value set, the widget leaves the variable as it is and fires nothing. Do not
  work around it with a second variable or a flag that skips the first `OnChange`: a stand-in variable that the filter no longer reads
  stopped filtering altogether in one run, and a skip-once flag depends on the widget firing exactly once. Read the Traditional
  `ComboBox`'s special option first, and confirm at runtime that the screen opens unfiltered and that choosing an item filters.
- **Button:** `btn.SetStyle("\"btn\""); btn.OnClick.Destination = action; btn.CreateWidget<ITextWidget>().Text = "Reset";`. A Traditional button's label becomes the text child.
- **A list of cards:** `list.SetSource("GetItemData.ByCategory")`; the item is `list.Widgets.OfType<IContainer>().First()`; the converter's margin expression on that container's `class` extended property (`If(...CurrentRowNumber > 0, "ThemeGrid_MarginGutter", "")`) names the old source, so re-set it when you change the source: `foreach (var ep in c.ExtendedProperties.ToList()) if (ep.Property == "class") ep.SetValue("If(GetItemData.ByCategory.CurrentRowNumber > 0, \"ThemeGrid_MarginGutter\", \"\")");`.
- **If widget:** `iff.SetCondition("...")`, then `iff.TrueBranch.CreateWidget<T>()` and `iff.FalseBranch.CreateWidget<T>()`.

## A gated block data action

One block data action that calls real server actions, behind the signed-in gate (§ 5.9 parity remedy). Verified on real blocks, several in one apply; the validation errors it clears are the converter's `Mock of server function` stand-ins.

```csharp
var da = blk.CreateDataAction("GetItemData");
da.OutputParameters.ToList().ForEach(x => x.Delete());       // drop the default output
da.Fetch = OutSystems.Model.Enumerations.DataSourceFetch.AtStart;
var op = da.CreateOutputParameter("ItemsCount");
op.DataType = eSpace.ServerActions.Named("GetItemsCount").OutputParameters.Named("Count").DataType;
var s = da.CreateNode<OutSystems.Model.Logic.Nodes.IStartNode>();
var gate = da.CreateNode<OutSystems.Model.Logic.Nodes.IIfNode>().ConnectedBelow(s, 1500);
gate.Label = "Role gate";
gate.SetCondition("GetUserId() <> NullIdentifier()");
var raise = da.CreateNode<OutSystems.Model.Logic.Nodes.IRaiseExceptionNode>().ToTheRightOf(gate);
raise.Exception = eSpace.NotRegisteredException;
raise.SetExceptionMessage("\"Sign in to view this data.\"");
gate.FalseTarget = raise;
OutSystems.Model.Logic.Nodes.IExecuteServerActionNode prev = null;     // typed: IActionNode has no Target
var fn = eSpace.ServerActions.Named("GetItemsCount");
var call = da.CreateNode<OutSystems.Model.Logic.Nodes.IExecuteServerActionNode>("GetItemsCount");
call.Action = fn;
call.SetArgumentValue(fn.InputParameters.Named("OnlyActive"), "True");   // only for actions that have inputs
call.HorizontalPosition = gate.HorizontalPosition; call.VerticalPosition = gate.VerticalPosition + 1500;
gate.TrueTarget = call;
var asg = da.CreateNode<OutSystems.Model.Logic.Nodes.IAssignNode>();
asg.HorizontalPosition = call.HorizontalPosition; asg.VerticalPosition = call.VerticalPosition + 1500;
call.Target = asg;
asg.CreateAssignment("ItemsCount", "GetItemsCount.Count");
var end = da.CreateNode<OutSystems.Model.Logic.Nodes.IEndNode>();
end.HorizontalPosition = asg.HorizontalPosition; end.VerticalPosition = asg.VerticalPosition + 1500;
asg.Target = end;
```
Then bind widgets to `GetItemData.ItemsCount`. Compute counts inside the data action (`GetItemsList.Items.Length`) so no record list reaches the browser (§ 5.9 attribute minimisation). Give the data action's output parameters the type of the server action output (`...OutputParameters.Named("X").DataType`), as above; a count over a list needs a LongInteger output.

## Wiring nodes

- Set `.Target` on a variable **typed as the node interface** (`IExecuteServerActionNode`, `IAssignNode`); `IActionNode` itself has no `Target`. For an `IIfNode` use `TrueTarget` / `FalseTarget`.
- `ConnectedBelow(node, 1500)` sets the link and the position together; give any other node explicit `HorizontalPosition` / `VerticalPosition` (a node left at 0,0 sits on the Start node).
- Insert a node after Start: `var next = st.Target; var n = a.CreateNode<…>(); st.Target = n; n.Target = next;`.
- A screen action of a block: `blk.ScreenActions.First(a => a.Name == "Preparation")` (verified; `blk.ScreenActions` is read-only, create with `blk.CreateScreenAction("Name")`).

## Interim recipes for converter gaps

The converter leaves these shapes behind today; each form below validated on converted modules (0 errors for it). Use them until the converter does the same. Never write back the `ToString()` text of a stored expression (`defect-categories.md`, "Mechanics trap"); write the fixed text as a fresh string.

- **Static-entity getter call sites.** The getters the converter makes for Traditional functions that look up a static entity record (`Get<Entity>(Id)`) take a mandatory list input, and the converter passes it only inside Expression widgets. Every other call site, in an extended property or an argument, fails with `Input parameter '<Entities>' in function 'Get<Entity>' is mandatory and must be specified`. Add the list as the second argument, `StaticEntities.<the input's name>` (the name in the message): `Get<Entity>(<value>, StaticEntities.<Entities>).<Entity>.<Attribute>`. The block has a `StaticEntities` data action. Set it with `ep.SetValue(...)` on the extended property (see "A list of cards") or `inst.SetArgumentValue(...)` on the argument (see "Finding things"); grep every dump for the getter name so no call site is missed.
- **Identifier attribute of those getters.** The converter writes `<List>.Current.Id = Id` in each getter; when the entity's identifier attribute is not named `Id` the getter fails with `Can't identify 'Id'`. Compare with the entity's real identifier attribute instead, read from the entity: `<Entities>.Current.<IdentifierAttribute> = Id`.
- **A static-entity getter that does not exist** (`Unknown function 'Get<Entity>'`: the converter named a getter it never generated). Compare against the entity instead: `<Param> = Entities.<Entity>.<Record>` in place of `Get<Entity>(<Param>).<Entity>.Label = "<Record>"`; an expression built from the label becomes nested `If`s on those comparisons.
- **`UnsupportedInReactive<Name>.RuntimeId`** (a placeholder for the id of a block's Traditional `RuntimeId`, left when the block's content is not exactly one top-level container): which element's id replaces it, and when to wrap the top widgets in a `<Block>Wrapper` container, is in `rules/topics/converted-scripts.md`, row "A block's `RuntimeId`".
- **Runtime-only gaps behind a script that uses a block's id** (no validation message reports them, so find them by reading the scripts in the Traditional module and by the runtime test, § 8):
  - *A library the script needs* (for example jQuery, which the Traditional runtime loads on every page and Reactive does not): the script silently does nothing, or throws in the browser console. Supply the library as a resource or dependency of the module (§ 0 banner "Implicit runtime dependencies") and load it before the script.
  - *A script that runs on the first render*: a lookup that succeeds on the first render in Traditional can return nothing in Reactive and succeed only after a re-render. The runtime test must exercise the first render and a re-render; if the first one fails, move the script into the block's `OnReady` (or `OnRender`) client action and test again.
  - *The id element differs*: the Traditional id is on an outer `span`; the Reactive id is on the wrapper container (a `div`). Selectors that depend on the tag name, or that use the id itself rather than a descendant, need adjusting.
- **A chart `DataPointList` with an empty or partial mapping** (`mapTo {  }` or `mapTo { Label: Label }`; errors `Invalid Data Type ... requires a value of 'DataPoint2 List'` and `Required Property Value ... attribute 'Value'` / `'Label'`, ids `ExpressionInvalidExpressionTypeWithTypeConversion` and `AttributeMappingRequiredExpression`). The list is a record list, not `DataPoint2`, so each attribute of `DataPoint2` needs a source. Current converter builds carry the Traditional chart's `mapTo` (and its legend and axis settings) for charts in screens **and** in blocks; this is for a module converted with an older build, or for an entry the converter cannot carry because its source needs a conversion.
  - **Read the Traditional chart's `SourceDataPointList` argument** from the Traditional unit (`getWebBlockTraditional` / `getScreenTraditional`) and rewrite **every** entry, not only the ones validation names: `Label`, `Value`, `DataSeriesName` (named `SeriesName` in `DataPoint2`), `Tooltip`, `Color`. A mapping that satisfies the validator with `Value` and `Label` alone still validates after dropping `SeriesName` and `Tooltip`, and a chart that drew one line per series then draws a single line, with no message.
  - **Types:** `Label` is Text, so a date label needs a conversion (`Label: DateToText(<date attribute>)`); `Value` is Decimal and an integer attribute (`Value: <count attribute>`) is accepted as it is, a Text one needs `TextToDecimal(...)`.
  - A Traditional `mapTo {  }` (empty: attributes matched by name) is not a defect when the converted chart shows no `mapTo` at all and validates; leave it.
  - After the fix, compare the attribute set of each converted chart's mapping with the Traditional one, then check at runtime that the series count and the tooltips match.
  - For an entity list retyped to a structure list see `conversion-residuals.md` ("Sibling sub-case").
- **Chart legend, axis titles and data-point labels** missing on a module converted with an older build: see "Charts" above, bullet "Legend, axis titles and data-point labels". Highcharts `AdvancedFormat` JSON stays unreproducible: report it.
- **A table or list empty message.** Traditional `SetEmptyMessage` has no Reactive property; `t2r_tools scan` reports it as `lost-empty-text`. Show the text as an `If` on `<List>.Empty` after the table or list, with the Traditional text as its true branch: the "If widget with a text, placed before a sibling" row of `model-api-mechanics.md`, with `<expr>` = `<List>.Empty` and `<text>` = the quoted Traditional text (if the table is the last widget of its parent, `CreateWidget` already puts the `If` after it).

## Cleaning up after a rebuild

- **Do not delete an unreferenced client stand-in, or any other unused unit.** `getReferrers` (or the validation warning `UnusedUserAction`) showing nothing uses it is not permission to delete: leave it in place and list it in § 9 under "Unused units left in place" (`manager-procedures.md` → "Never delete a unit just because nothing uses it"). The one exception is a converter leftover (an unused converter mock or `GetAll<Entity>` function), which `t2r_tools gen-leftovers` deletes (`manager-procedures.md` → "Converter leftovers"). Nodes, widgets, variables and arguments *inside* a unit are different: those may be removed when you rewire the unit. **Exception:** keep the converter's `PostbackHandler` screen actions, the `IsLoadingScreen` local variable and the child instances' Postback handler wiring even when validation says "unused" (warnings only; `manager-procedures.md` → "Never delete a unit just because nothing uses it", bullet "What stays inside a unit").
- **A server function needs no client copy** that nothing calls (`defect-categories.md` → "Unconnected stand-in", step 2).
- **Arguments to a parameter that no longer exists** remain as `UnusedArgument` warnings. Remove them in one pass: for every `IExecuteServerActionNode c` in the unit, delete each `c.Arguments` entry whose `Parameter` is not among `c.Action.InputParameters` (`a.Delete()`). **The same call can carry an argument whose expression names an element the converted action no longer has** (`Can't identify '<name>'` on an argument of a server-action call): remove that argument, or re-bind it to a variable or output the action does have (check the Traditional call for what it passed).
- **Retyping a parameter to unblock a publish:** an input parameter whose type no longer resolves (`Unknown 'IconName2 Identifier' Data Type`) takes the type of the matching input of the real block: `p.DataType = real.InputParameters.Named("Icon").DataType;`. Do this to a converter placeholder only when the publish is blocked by it (`manager-procedures.md` → "The ToBeFixed UIFlow"), and do it in the first pass, not after a refused publish.
