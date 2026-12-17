## Converted scripts and JavaScript nodes

> For the Logic analyst, whenever the module has scripts (`Converted_*` included) or JavaScript nodes. A converted script
> compiles and passes validation while still assuming the Traditional page, so the defect shows only at runtime and costs a
> whole fix loop if it is found late. Check each script against the points below and
> report a mismatch as an `error` with the line that assumes it.

A Traditional screen is a full HTML document, rendered by the server on each request. A Reactive screen is a view inside a
single-page app: it is mounted into the layout's DOM, the browser does not load a new page when the user navigates, and a
block's content sits inside the block's own wrapper element. Verify, don't assume: read the Reactive screen or block the
script runs in (its dump) before you decide a selector or a structure is wrong.

### What to check

| The script assumes | Why it breaks in Reactive | What to propose |
|---|---|---|
| **Page-load timing**: `$(document).ready`, `window.onload`, `DOMContentLoaded`, code at the top level of a script | Runs once, when the app first loads, not when the screen or block is shown; the elements it looks for may not exist yet, and it does not run again on the next visit | Call the code from the screen's or block's `OnReady` (and `OnRender` when it depends on data), passing the element ids it needs |
| **`window` scrolling**: `window.onscroll`, `window.scrollTo`, `window.pageYOffset`, `document.body.scrollTop`, `offsetTop` measured against the page | In many Reactive layouts the window does not scroll: a layout container does, so the handler never fires and offsets are relative to the wrong element | Find the element that actually scrolls in the Reactive layout (read the layout block's widget tree) and attach to it; say in the finding that this was checked |
| **Sibling pages or a fixed page order**: `nextSibling` / `previousSibling` / `:nth-child` across page sections, `page-break` logic that counts the document's top-level children | The screen's content is nested inside the layout's and the blocks' wrappers, so the siblings and the children counted are different | Select by a class or id the module sets, scoped to the screen's or block's own container |
| **Global ids and `handle=` attributes** written in the Traditional markup | Reactive widgets get generated ids; Traditional `handle` / `id` attributes may not exist | Use the widget's `.Id` passed in from the screen, or a style class the module sets |
| **Libraries the Traditional runtime provided** (jQuery, RichWidgets helpers, `OsNotifyWidget`, `OutSystemsNative`) | Reactive does not load them | A completeness gap: supply the library from the module, a reference or the Traditional source, in load order (`SKILL.md` "Completeness"). Before reporting that no source has it, search the platform install too (its Traditional runtime and RichWidgets scripts) and say where you looked |
| **A block's `RuntimeId`** (`'#' + Block.RuntimeId`), or the id the conversion put in its place | A Traditional block renders a wrapper element whose id is `RuntimeId`, and every widget of the block is inside it. A Reactive block renders no wrapper, so the replacement has to be an element that **contains** what the script looks for: a script that builds `'#' + id + ' .X'`, or passes the id to a function that does, finds nothing when the element with that id is the `.X` element itself | Read the script that receives the id and every selector it builds from it. Pass the id of an element whose descendants match those selectors. When no element of the block does, wrap all its top widgets in a new container named `<Block>Wrapper` and pass `<Block>Wrapper.Id`: the block has several top widgets (or none), which is where the conversion leaves `UnsupportedInReactive<Block>.RuntimeId`, or its one top widget is itself the element the script searches for. Never pass the first of several containers: what sits outside it is missed, and nothing reports it. After the change, check that every element the script looks for is inside the element with that id. `t2r_tools selector-check` lists the selectors in the dumps that cannot match |
| **`document.write`**, synchronous `alert` flows, full-page reloads (`location.reload()`) to refresh data | Breaks or resets the single-page app | Use the screen's data refresh (Refresh Data / aggregate refresh) and the Reactive feedback message |
| **Print scripts** that clone the page, open `window.print()` on the whole document or rely on a print layout of the Traditional page | The whole app shell prints, or the cloned content lacks the Reactive styles | Scope the print to the screen's container and test it in the runtime pass |

### Not defects (do not report them)
- **An inline `<script>` in an unescaped expression runs.** The conversion turns a Traditional unescaped expression into an
  `UnescapedExpression` block instance of `OutSystemsReactiveMigration`, which re-creates each `<script>` element it renders so
  the browser executes it. Report such a script only for what the table above lists, never for "it never runs".
- **`If` with the condition `False` and the content in its False branch** is a Traditional idiom: the False branch always renders.
  The conversion keeps it. It is not dead code. Change the condition only when the
  content must wait for something, for example a script whose text uses a list the block fetches: then
  `not <DataAction or Aggregate>.IsDataFetched`.
- **Placeholder classes, extended properties and container margins** are in the Reactive dump (`class=`, `ext=`,
  `margin=<left>/<top>`). Compare them there with the Traditional dump before reporting that one was lost.

### Scripts that must run again after the screen changes
Traditional pages re-rendered parts of the page through ajax and called `osAjaxBackend.BindAfterAjaxRequest` callbacks after each
refresh; React re-renders whenever data changes, and nothing calls those callbacks. Whatever replaces that mechanism:
- **Prefer the block's lifecycle**: call the script's init from the hosting block's `OnReady`, and from `OnRender` when it depends
  on data, passing the block's own element ids. That runs it exactly when that block renders.
- **A shared shim is the fallback** (many blocks, one mechanism). It must re-run a callback only when the DOM change added nodes
  that callback is about (its root selector), never on any change in the page: animated widgets (carousels, counters,
  tooltips) change the DOM all the time. It counts its runs in `osAjaxBackend.__t2rRuns`, so the runtime tester can check that
  it settles when the page is idle (`reference/runtime-testing.md`).
- **Every callback that runs again must be safe to run again.** A callback that binds handlers (`.on(`, `.click(`, `.bind(`,
  `addEventListener(`) without removing them first (`.off(` / `.unbind(`) or marking what it already bound (a `data-` flag, a
  class) binds them twice: a toggle then fires twice and ends where it started. `t2r_tools script-risks` lists them.
- **Moving or removing elements React rendered** (`.remove()`, `.detach()`, `.append()` / `.prepend()` of rendered nodes,
  `.wrap()` / `.unwrap()`, `.replaceWith()`, `.html(...)` on a rendered container) breaks React's next re-render of that part of
  the page (errors in the console, content that comes back or disappears). Prefer a class or a style change; when the move is
  the pattern itself, keep it and list the block in § 9 as a runtime risk. `t2r_tools script-risks` lists these too.

### How to report
- One finding per script and assumption, `severity: error`, `ruleCite: topics/converted-scripts.md#what-to-check`, `evidence`:
  the exact line.
- A fix that rewrites the script is a behavioural edit: give `traditionalEvidence` (what the script does in the Traditional
  page) or ask `needsTraditional`.
- Name the screens or blocks that load the script, so the runtime tester covers them.
