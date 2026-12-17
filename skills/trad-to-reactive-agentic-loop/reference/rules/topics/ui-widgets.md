## UI Widgets

**Widget Type Mapping**

| Traditional (`Object`) | Reactive (`Object`) |
|---|---|
| `InputWidget` | `Input` |
| `CheckBoxWidget` | `Checkbox` |
| `ButtonWidget` | `Button` |
| `LinkWidget` | `Link` |
| `TableRecordsWidget` | `TableRecords` |
| `ContainerWidget` | `Container` |
| `WebBlockInstanceWidget` | `UIBlockInstanceWidget` |
| `ExpressionWidget` | `Expression` |
| `RadioButtonWidget` (single) | `RadioGroup` containing one radio (or merge sibling radios into one `RadioGroup`) |
| `ImageWidget` | `Image` (move `Width`/`Height` into `CustomStyle` CSS — Reactive `Image` does not accept pixel-size attributes directly) |

**ComboBox / Dropdown — Text-only data type (RUNTIME-BREAKING)**

Traditional `ComboBox` could bind to `Integer`, `Long Integer`, or Entity Identifier
variables directly. The Reactive `Dropdown` widget bound `Variable` is **always Text**.
When migrating a ComboBox bound to a non-Text variable:

1. Add a `LocalVariable` of type `Text` to hold the dropdown's bound value.
2. Bind the `Dropdown.Variable` to that `LocalVariable`.
3. On `OnChange`, parse the text back to the original type before using it (e.g.
   `IntegerToIdentifier(TextToInteger(SelectedText))`) and assign to the original variable.
4. For `SpecialList` scenarios (entity-source ComboBox), use a `DataAction` to load
   the options as `Text` records.

Failing to do this leaves the screen compiling but raising a runtime type-mismatch
the moment the user selects a value.

**RadioButton (multiple sibling RadioButtons) → single RadioGroup**

Traditional screens often have multiple sibling `RadioButtonWidget`s sharing a group
name. In Reactive, replace the cluster with **one** `RadioGroup` whose `OptionsList`
enumerates the choices, bound to a single variable. Do not emit one `RadioGroup`
per radio — that produces independent groups, not a single selectable cluster.

**ListBox**

There is no native multi-select `ListBox` in Reactive. Pick the reconstruction that
matches the original UX:
- **Single-select** → `Dropdown` (apply the Text-only rule above).
- **Multi-select** → `Container` of `Checkbox` widgets, each bound to a boolean entry
  in a `LocalVariable` selection list. (There is **no** "CheckboxGroup" widget — do
  not emit one.)

**TableRecords → Reactive Table Structure**

Traditional: `TableRecordsWidget → DataRow → RowWidget → CellWidget`
Reactive: `TableRecords → row → RowCell` / `headerRow → HeaderCell`

Key changes:
- `DataRow`/`HeaderRow` → `row`/`headerRow`
- `RowWidget` removed (implicit)
- `CellWidget` → `RowCell` (data) or `HeaderCell` (header)
- `List_SortColumn` WebBlock → `SortAttribute` property on `HeaderCell`

A sortable Reactive `HeaderCell` has `Source` set to the aggregate list (e.g.
`GetUsers.List`), a `SortAttribute` (e.g. `User.Name`), and its content holds the header
`TextWidget` (e.g. "Name"). **Security:** select only the attributes the screen shows ([`../data-sensitivity.md`](../data-sensitivity.md), "Attribute-level minimization"); never output the whole `User` entity.

**Column Widths**: Input widgets inside forms → `"Width": "(fill parent)"` in Reactive.

**Layout placeholders** (`LayoutTopMenu`, which the converter replaces with `Layouts\LayoutTopMenu`; see `widget-mapping.md`):
- Traditional: `Left`, `Center`, `Right`, `HeaderContent`, `Breadcrumbs`, `Title`, `Actions`, `MainContent`, `Footer`
- Reactive: `Header`, `Breadcrumbs`, `Title`, `Actions`, `MainContent`, `Footer`

These are two lists, not a row-by-row mapping. Move content by name where the same name exists on both sides
(`Breadcrumbs`, `Title`, `Actions`, `MainContent`, `Footer`), reading the placeholder's actual `Name` off the
Reactive layout block rather than assuming it. `Left`, `Center`, `Right` and `HeaderContent` are the Traditional
header region, and Reactive has one header placeholder: move their content into **`Header`**, in the order
`Left`, `Center`, `Right`, `HeaderContent`, keeping each widget's own properties (an inference from the
placeholder order and the OutSystems UI stylesheet — no source states it, so the runtime screenshots
confirm the result). Skip any block instance the Reactive `Layouts\LayoutTopMenu` already
places in its own header (read its dump; typically `ApplicationTitle`, `Menu`, `UserInfo`, and Traditional
`LoginInfo` maps to `UserInfo`), so nothing appears twice. Only if the Reactive layout block has no `Header`
placeholder, list the widgets, with their unit, under "needs manual attention" in the final report.

**DateTime Fields**: Replace the Traditional `InputWidget` (Text) + `Input_Calendar` WebBlock
with a single Reactive `Input` widget: set its `InputType` to `Datetime`, bind `Variable` to the
same value, set `Width` to `(fill parent)`, and `Style` to `form-control`.

**Form Binding**: Reactive `Form` widgets have no `SourceRecord`. Create the `Form` (e.g. `Form1`)
with `Style` `form card` and no `SourceRecord`, then re-point each input `Variable` from the
Traditional record path to the aggregate's current record:
- Traditional: `UserForm.Record.User.X`
- Reactive: `GetUserById.List.Current.User.X`

**Security:** select only the attributes the screen shows ([`../data-sensitivity.md`](../data-sensitivity.md), "Attribute-level minimization"); never output the whole `User` entity.

**Search Input**: If the Reactive app already has a `Search` block in its references/dependencies,
use it — add a `UIBlockInstanceWidget` with `SourceBlock` `Search`, and inside its `Input`
placeholder place an `Input` widget (e.g. `SearchInput`) with `InputType` `Search`, bound to
`SearchKeyword`, `Prompt` `"Search..."`, and `OnChange` wired to the `OnSearch` ScreenAction
(no built-in validations). If `Search` is NOT available in the app's references, use a raw `Input`
widget with `InputType` `Search`, bind to `SearchKeyword`, and wire `OnChange` → `OnSearch`
ScreenAction. See the `servicestudio-mcp-oml` skill for the exact Model API surface.

---

