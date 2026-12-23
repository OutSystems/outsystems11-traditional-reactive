# UI-fidelity (visual/dimension parity) — rules for the UI and UI-fidelity analysts

Authority for the UI analyst's visible-change findings (`SKILL.md` § 4) and for the UI-fidelity analyst, who reads the paired
capture of the running apps (`visual-diff.json`, `runtime-testing.md` → "Visual parity"). Every difference from the Traditional
screen is kind `parity` (agent-roster.md, `kind`). Goal: the converted
Reactive UI should **look the same at runtime** as the Traditional source, within the tolerance below — widget widths, heights,
sizing, spacing, alignment, and column layout — or use a Reactive equivalent that renders the same.
Compilation and TrueChange verify none of this, so it runs on **every** pass.
One exception: the user info keeps the Reactive template's behaviour, not the Traditional one (no My Info link or screen,
[`rules/topics/widget-mapping.md`](rules/topics/widget-mapping.md) → "User info: the Reactive default, not the Traditional
behaviour"). Report no `parity` finding for it.

You are READ-ONLY. You receive, per unit, **both** the Traditional dump and the Reactive dump. Walk them
side by side and, for each widget, compare the dimension/layout properties below. Report mismatches as
findings with a `proposedEdit.modelApiLambda` (full `eSpace => { … }`) that sets the Reactive
property / `CustomStyle` / `Style` reproducing the Traditional value. Severity is `best-practice`
(cosmetic), or `error` only when a mismatch actually breaks layout; never `security`. Record `confirmedClean` for
widgets whose sizing already matches.

## Tolerance

The run seeks the Traditional look up to a defined tolerance, not pixel for pixel. The tolerance is for **measured amounts**: how far
a box's size, a font, a gap or an edge may be off. One set of numbers, used by every source of such a difference (the capture's flags,
an analyst's finding, the manager reading a screenshot):

| Difference | Inside the tolerance (no difference: no flag, no finding, no fix) |
|---|---|
| Width of a box | off by at most max(16 px, 25 % of the Traditional width) |
| Height of a box | off by at most max(8 px, 25 % of the Traditional height) |
| Font size | off by at most 1 px |
| Gap between two neighbours (`spacing`) | off by at most max(12 px, 25 % of the Traditional gap) |
| Edges lined up in Traditional (`alignment`: left edges of a column, middles of a row) | apart by at most 6 px in Reactive |
| The whole page (`look`) | at most 4 % of it differs as an image |
| Where a popup sits (`popup-geometry`) | its centre and size off by at most max(40 px, 25 % of the Traditional size) |

`drive.js` applies it when it writes `visual-diff.json` (its `tolerance` field says which numbers ran); the user can change any of them
in `~/.t2r/runtime.json` as `"visualTolerance": {"widthPx": …, "heightPx": …, "ratio": …, "fontPx": …, "gapPx": …, "alignPx": …, "lookShare": …, "popupPx": …}`.

- **A measured size, font, gap or edge difference inside the tolerance is no finding**: a difference of that kind is a `parity` finding
  when the capture flags it (`size`, `font-size`, `spacing`, `alignment`), with the two measurements from `visual-diff.json`. A
  dimension read from the dumps alone (a 307 px label column, a field width in a style) with no flag behind it is `polish`: listed in
  § 9, never applied.
- **Never within the tolerance** (a `parity` finding however small, whether or not a flag names it): an element missing, hidden or
  doubled; a different layout mode (a desktop shown as tablet, a collapsed menu); an overlap; a popup that opens as a page; a validation
  or feedback message missing or with other text; and what the eye sees and no box measures: a second (or missing) arrow, icon or
  caret on a control, a radio button or checkbox drawn another way, a border, underline, shadow or background that one side has and
  the other has not, text in another weight or colour, a different control (a text box where Traditional shows a dropdown).
- **Every screen is viewed once side by side.** `visual-packet` gives each screen a `look:<Screen>` error: the idle capture at the first
  viewport as one image (`<name>-…-look.png`, Traditional left, Reactive right, the differing cells tinted red; `look.share` and
  `look.regions` say how much differs and where). Compare the two halves and report every difference of the list above, and every
  measured difference that is plainly beyond the tolerance, as a finding that closes `look:<Screen>`; with none, list it in
  `openErrors` with what you compared. `otherStates` names the other captures of the screen whose image differs beyond `lookShare`:
  view those composites too. The tolerance never hides a visible defect, and the measurements never stand in for looking.
- **Every opened popup that differs is viewed too.** A state the capture opened (`open:<opener>`) whose image differs beyond
  `lookShare`, or that opened as something else or elsewhere (`popup-vs-page`, `popup-geometry`), gets its own
  `look:<Screen>:open:<opener>` error: the popup's content, place and size are part of the screen.
- **A `look:` error is left open only for a capture that is wrong** (the pair shows another page, a loading state, a clipped page),
  with what in the screenshots shows it. A cause that is known is still a cause: a reason that rests on `knownOpen`, a leftover, a
  stand-in or the scope is refused by `check-analyst`. A dropped chart format or a stand-in block is fixed as the Traditional widget
  behaves (`defect-categories.md`, Completeness gaps).
- **Each visible difference gets a bounded number of tries** (2 by default: `SKILL.md` § 5.2, "Retry cap"). The second try takes another
  approach (a probe of why the first did not take: the served CSS, the computed style, a rule with more specificity in the base theme),
  never the same edit with other values. After the budget the key is left, with its last measurement, in § 9.
- Prefer the OutSystems UI way of getting close (a column block, `(fill parent)`, a spacing class) over hand-sized pixels; reproduce a
  pixel value only when the Traditional screen set it explicitly and the capture shows the gap beyond the tolerance.

## What to compare (Traditional → Reactive equivalent)

| Aspect | Traditional (source) | Reactive equivalent that renders the same |
|---|---|---|
| **Grid width** | `Width = "N col"` + `Style`/class `ThemeGrid_WidthN` | a `ColumnsN` / column widget, or `col-N` class, or `Width="(fill parent)"` + `OSFillParent`, or explicit `CustomStyle: "width: …"`. Preserve the fraction of the row |
| **Fill width** | `Width = "(fill parent)"` / `ThemeGrid_WidthFill` | `Width="(fill parent)"` / `OSFillParent` |
| **Explicit width/height** | `Width`/`Height` px, or in `Style` (`width:…;height:…`) | same values via `CustomStyle: "width:…; height:…"` |
| **Image sizing** | `Image.Width` / `Image.Height` (px attributes) | move to `CustomStyle` (`width:…px; height:…px`) — Reactive `Image` has no px Width/Height attributes (see `widget-mapping.md` Image rule) |
| **Margins / padding** | inline `Style`/`ExtendedClass` spacing | same via `CustomStyle` / the matching OutSystemsUI spacing class |
| **Alignment / orientation** | `Align`, `AlignCenter`/`AlignRight`, `Orientation` | matching Reactive alignment prop / `AlignCenter` block `Orientation` argument |
| **Column split** | `Columns2..6` / grid rows | the matching `Columns2..6` Reactive block with the same per-device widths |
| **Inline sizing in Style** | `Style` / `ExtendedClass` carrying `width`/`height`/`font-size` | carry it into the Reactive `CustomStyle` / `Style` / `ExtendedClass` |

**Width-inside-inline-block caveat** (common real mismatch): when a widget is moved into a Reactive block
whose placeholder renders `inline-block` (e.g. a Tooltip/AlignCenter `Content`), a Traditional grid width
(`ThemeGrid_WidthN`) collapses to content width. Wrap it in a sized `Container` and use `(fill parent)` /
`OSFillParent` on the inner widget — see the Tooltip/Balloon "Width preservation (CRITICAL)" note in
[`rules/topics/widget-mapping.md`](rules/topics/widget-mapping.md).

**Conflicting `CustomStyle` + `Style` extended property** (real converter mismatch): an Image (or any)
widget can carry BOTH a `CustomStyle` (e.g. `"width: 100px"`) and a raw `style` **extended property**
(e.g. `"width:auto;height:auto;"`). These concatenate in the generated markup into **malformed CSS**
(`style="width: 100px width:auto;height:auto;"`) — the browser drops the invalid rule, so the size is
undefined. Worse, a forced pixel width on a **coordinate-anchored overlay** (e.g. an image feeding
ImageMapster `usemap` areas, whose clickable regions are computed against the natural image size)
**misaligns the overlay**. Fix: drop the spurious `CustomStyle` (`widget.CustomStyle = null`) and keep the
single intended declaration (usually the Traditional `width:auto;height:auto;`). Check for it from the
model: any widget with both a `CustomStyle` and a `style` extended property.

## Method
0. **Start from `priorFindings`** (in the CSS trial's packet, the run's only packet after the first): what the first round reported and what the manager logged about each
   (`managerSaid`). Do not diagnose those differences again. One that is still there although a `fixed:` line says it was fixed is
   reported with `repeatOf: <round>` and what the fix did not change; any other (nothing logged yet, waiting for a CSS trial, parked)
   closes its errors with the earlier finding as it was, `repeatOf: <round>`. The round's work is the differences that are new or that
   a fix made worse. (Without it, half of a run's second and third rounds re-derived the first round's findings.)
1. Enumerate widgets in the Traditional unit that carry any sizing/layout property above.
2. For each, find its counterpart in the Reactive dump (by name/position/mapping).
3. If the Reactive counterpart's rendered size differs beyond the tolerance (the capture's flag says so), propose the
   property/`CustomStyle` edit; a difference only the dumps show is `polish`.
4. Skip widgets already matching (→ `confirmedClean`). **Don't** rip out or rebuild working converter
   widgets — only adjust sizing/layout to match. Don't invent sizes the Traditional source didn't have.

## Triggered states (failed sign-in, required-field validation, feedback messages)
The paired capture also triggers states nothing shows at idle: a failed sign-in, the validation of empty required fields, and the
feedback message either shows, each followed by five frames over 600 ms (flags `validation`, `feedback`, `animation`;
`runtime-testing.md` → "Visual parity"). These messages are styled by theme CSS that every screen shares:
- Change the rule for the one message that differs with a selector no other message matches, or check what else the selector
  reaches: a global change made for one message (`.feedback-message-wrapper .feedback-message`) moved the other messages and removed
  their slide-in animation, and only that one message was looked at again. A CSS change makes the next capture cover every screen
  (`visual-packet` prints `sweep`).
- `animation`: keep the Traditional movement (its `transition` / `@keyframes` from the Traditional theme in `themeCss`), never drop it
  to make a position match.

## Runtime parity (informs the § 8 runtime tester)
Model-level parity isn't the whole story — flag runtime-only layout risks for the runtime agent to confirm
visually:
- **Responsive / device detection**: a desktop mis-detected as `tablet` collapses `LayoutMenuTop` into a hamburger — the
  menu/layout looks wrong though nothing errors (the rule and the fix: `rules/topics/widget-mapping.md` → "Migration reference
  modules", DeviceDetection; the capture flags it as `layout-mode`).
- **RichWidgets compat blocks** (e.g. `DropDownMenu`) may not render their top-level items in Reactive even
  when present in the model — a visual gap the runtime agent should screenshot.
Where a fix belongs in the model (widget dimension), propose it here; where it's a
theme/device-detection/runtime concern, describe it in your `summary` so the manager adds it to the runtime
tester's behaviors.

## Known differences of converted modules

Seen on more than one converted app, each a `parity` finding when the side-by-side shows it (OutSystems UI and migration-module classes,
not one app's). Check every screen for them; the CSS goes through the trial like any other:
- **Two arrows on a dropdown.** OutSystems UI draws a chevron (`.dropdown-container[data-dropdown]::after`) beside the select's own arrow.
  Traditional shows one: `.dropdown-container[data-dropdown]::after { display: none; }`, unless the Traditional arrow is that chevron.
- **Icons on their own line.** The converted RichWidgets `Icon` block renders a block-level `div` where Traditional rendered an inline
  `span`, so an icon pushes its text to the next line (a header's sign-out icon, a card's detail rows, an icon in a button):
  `[data-block$=".Icon"].OSBlockWidget { display: inline-block; }` (check the page's `data-block` value in `probes`).
- **A popup that is too small or pinned to the top.** OutSystems UI caps the `Popup_Editor` dialog (`.os-internal-Popup.popup-dialog`)
  at about 500px and pads it, so the page inside can switch to its phone layout (stacked buttons, an inner scroll). Give the Reactive
  `Popup_Editor` the Traditional instance's width and height (its arguments when the Reactive block takes them, else CSS), lift the cap and the padding and centre the dialog
  (`max-width: none; padding: 0; top: 50%; transform: translateY(-50%)`); `popup-geometry` and the opened-state image decide.
- **An inline style that carries `!important`.** React drops a declaration whose value ends in `!important` from a widget's `style`
  attribute, so the whole declaration is lost (a coloured border or background built in an expression). Remove `!important` from the
  attribute's expression; a theme rule that must win goes in the CSS instead.
- **A radio button's checked ring drawn smaller.** `input.radio-button:checked::before { box-sizing: content-box; }` gives the Traditional
  ring; OutSystems UI's margin on `.radio-group [data-radio-button]` makes the rows taller than Traditional's.
- **A multi-line text box shown as one line** (`control` flag) and **a desktop shown as a tablet** (`layout-mode`): model fixes, not CSS
  ([`rules/topics/conversion-residuals.md`](rules/topics/conversion-residuals.md)).

A fix changes only what differs: an element whose box already matches Traditional in the capture is left alone (a width set to 100%
to "fill" a card, or a pill flattened to a bar, has had to be undone).

## Finding the cause of a style difference
The manager never reads the theme or the served CSS to find why a style differs: the analyst does, with the evidence the capture gives.
- `probes` (on an error group): the computed style of an element on both sides, the stylesheet rules that match it and set a
  property (selector, sheet, media, `!important`, in document order: the last one that applies wins), and what its `::before` /
  `::after` draw. When a group has none and the cause is not plain from the dumps and `themeCss`, ask for one: `needsProbe:
  [{"screen", "selector", "traditional"?, "props"?}]` in your return, and the tester adds it to the screens brief of the next capture.
- A rule with more specificity in the base theme or OutSystems UI is the usual reason a style did not take: match its selector and add
  one class or element, never `!important` on a broad selector.

## Try CSS in the page first
A style fix is proposed as CSS (`proposedEdit.css`: plain rules, `selector { property: value }`, no `url()` to another origin, no
`@import`, no markup; `check-analyst` refuses the rest). Before anything is applied, `t2r_tools collect-css` puts the CSS of your return
in one trial file, the runtime tester runs the paired capture with it added to every Reactive page (`T2R_TRY_CSS`, nothing published),
and you get the trial capture as a packet (`trial` in it): keep the CSS whose errors are gone, change the CSS whose errors remain, and
say what still differs. There is one trial per run, so in its judgement keep each rule that closed its errors exactly as it was tried
and drop the others (a changed rule would go in untried); list what still differs in `openErrors`, with no new diagnosis. The manager
applies the kept CSS as one style-only block (`gen-css --layout`), merges and publishes once, and logs what still differs as `left:`. A change that is not CSS (a widget, a property, a block) still comes as a lambda.

## Output
Every `parity` finding you can fix carries the fix: CSS in `proposedEdit.css` (above) or the full lambda (`proposedEdit.modelApiLambda`)
for a widget or property change. One neither can fix says why in `proposedEdit.noLambda` (`check-analyst` refuses a parity finding
with none of them). Standard findings JSON (see `agent-roster.md`), `role: "ui-fidelity"`. Each finding: the widget/unit, the
Traditional value vs the Reactive value, and a `proposedEdit` setting the Reactive
property/`CustomStyle`/`Style`. Include `confirmedClean` for matched widgets.
