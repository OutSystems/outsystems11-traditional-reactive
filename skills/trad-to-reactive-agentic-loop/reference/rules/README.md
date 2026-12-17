# Ported migration rulebook — security & reactive best practices

These are the **full rules the original Traditional→Reactive migration fixer used** to make the LLM
respect **security** and **Reactive best practices**, ported here so this skill applies every learning
that tool accumulated. They are the authoritative guidance for the **Fix** phase (the fix section of SKILL.md).

## ⚠️ Read first: how these ported rules apply here (every packet loads this README)
These rules were ported from a prior Traditional→Reactive migration tool, so read them with these differences in mind
([`preamble.md`](preamble.md) keeps a short summary of that tool's security and Reactive learnings):

- **One conversion (no Stage-1/Stage-2 branching).** The prior tool handled two upstream converters ("Stage-1" stock
  output and "Stage-2" modernizer output) and branched on them. This skill has **one** conversion command that returns an
  **almost-complete** module. **Ignore any Stage-1 / Stage-2 branching** — apply the underlying rule to whatever the
  converter actually left.
- **OSRM is kept.** The prior tool's goal was clean native output with **no `OutSystemsReactiveMigration` dependency**, so
  it reconstructed native widgets specifically to drop OSRM. **This skill keeps OSRM** — its job is to *complete and
  verify* the converted module, not to strip OSRM. Ignore the "remove OSRM / reconstruct native to avoid the compat
  module" framing and the OSRM-removal-only fixes (collision renames like `Color2`/`Layouts2`, `Legacy_*` structure
  remaps). Use the widget mappings only to fix genuinely broken or missing widgets.
- **Model API, via `applyModelApiCode`.** Apply changes with the Model API (see the Mechanism note below). All rules,
  including [`topics/widget-mapping.md`](topics/widget-mapping.md)'s widget→parameter mappings, are Model-API prose.
- **Verify, don't assume.** The converter is expected to be correct and secure; this skill **verifies regardless** —
  always for security. Treat the rules as a checklist to confirm against, fixing only what's actually wrong.

## ⚠️ Mechanism — Model API via `applyModelApiCode`
You apply every change via the **`applyModelApiCode`** MCP tool (C# Model API, as a full `eSpace => { … }`
lambda ending in `}` with no `eSpace.Save(...)` — **not** body-only) — see the
**`servicestudio-mcp-oml`** skill for that contract. These rule files have been rewritten for the Model
API; they describe *what* to change (objects, properties, security constraints, Reactive patterns), which
you carry out with the Model API.

[`topics/widget-mapping.md`](topics/widget-mapping.md) holds the widget→Reactive mapping tables (about 170 table rows)
and style-token translations — apply them via the Model API like every other rule.

## How to use during the Fix phase
1. **Always** read [`data-sensitivity.md`](data-sensitivity.md) and
   [`topics/security-tampering.md`](topics/security-tampering.md) — the security rules are **CRITICAL and
   apply on every screen**; a miss is a runtime vulnerability that compilation and validation won't catch. The Security
   analyst also applies [`topics/roles-permissions.md`](topics/roles-permissions.md),
   [`topics/login-auth.md`](topics/login-auth.md) and the classification and F1 sections of
   [`topics/state-variables.md`](topics/state-variables.md).
2. For each defect, read the matching **best-practice topic** below. Read
   [`topics/conversion-residuals.md`](topics/conversion-residuals.md) only when a validation message matches one of the
   signatures listed in `topics/actions-logic.md`.
3. Fix with `applyModelApiCode`, then re-check `getValidationMessages`. Run the **security audit**
   (the security gate section of SKILL.md) before the merge/publish.
4. **Converter assumptions.** Several rules assume converter pre-conversions (Popup_Editor, Dropdown, FileUpload,
   ButtonGroup, Feedback_Message, Common-flow clones, `Session.*` → `ClientSession`). On the first run, check one
   instance of each in the `getScreen` output; where it is absent, apply the Traditional-side recipe and note the
   converter version in the final report.
5. **Wording.** A rule that names a severity uses the findings values `error`, `security`, `best-practice` or `warning`.

## Index

### Security & data protection — CRITICAL (read on every screen)
| File | Covers |
|---|---|
| [`data-sensitivity.md`](data-sensitivity.md) | The **L0–L3 data-classification rubric** — decides what may live client-side vs must stay server-derived. The classifier for session vars, client variables, logging. |
| [`topics/security-tampering.md`](topics/security-tampering.md) | Anonymous-role REST exposure; **never trust client `InputParameter`s for data scoping** (filter by `GetUserId()` inside the aggregate or ServerAction; role-gated administration is the exception); ServerAction-wrapper exposed-surface audit; cross-module `Public` review; CSP / `unsafe-inline` / `unsafe-eval`; sensitive data in client storage. |
| [`topics/roles-permissions.md`](topics/roles-permissions.md) | Role-gated screen handling; per-role screen split vs fallback; **never default to Anonymous**; role-gated data behind `CheckRole()`-guarded ServerActions. |
| [`topics/state-variables.md`](topics/state-variables.md) | Session→Client/Local variable rules; "classify FIRST, default LAST"; what UI state is safe to persist client-side (`TableSort`, `StartIndex` and `MaxRecords` are LocalVariables). |
| [`topics/login-auth.md`](topics/login-auth.md) | Login recipe: reuse `Authentication\DoLogin`, server-side `User_Login`, one generic error text, safe post-login destination. |

### Reactive best practices
| File | Covers |
|---|---|
| [`topics/data-fetching.md`](topics/data-fetching.md) | Preparation → `ScreenAggregate` (server query; its variable values come from the client and are untrusted) vs `DataAction`+`ServerAction` (all server); runtime location; `OnAfterFetch`; `IsDataFetched`/`HasFetchError`. |
| [`topics/conversion-residuals.md`](topics/conversion-residuals.md) | Converter leftovers that apply to only some modules: `Feedback_Message` rebind, dropped `mapTo` entries, dominator scope, lost RoleException, Timer timeout, Advanced SQL attribute, unknown RichWidgets/System actions, and the runtime recipes confirmed in a run (Export to Excel empties the list, picture upload, invisible top menu). Read only when a signature in `actions-logic.md` or `defect-categories.md` matches. |
| [`topics/converted-scripts.md`](topics/converted-scripts.md) | Converted scripts and JavaScript nodes that still assume the Traditional page: a full HTML document per screen, `window` scrolling, sibling pages, page-load timing. Read whenever the module has scripts or JavaScript nodes. |
| [`topics/actions-logic.md`](topics/actions-logic.md) | Client/server split; `RefreshDataNode`; focused actions; multi-aggregate refresh; per-field validation; client-side `ExceptionHandler`. |
| [`topics/ui-widgets.md`](topics/ui-widgets.md) | Reactive widget usage rules and structures (TableRecords, Forms, inputs). |
| [`topics/widget-mapping.md`](topics/widget-mapping.md) | The full **Traditional widget → Reactive widget** mapping tables (about 170 table rows) (RichWidgets/OUI blocks, ComboBox/RadioButton/ListBox, Image sizing, etc.). |
| [`topics/lifecycle-events.md`](topics/lifecycle-events.md) | Screen/Block lifecycle (`OnReady`, `OnAfterFetch`, `OnParametersChanged` re-fetch). |
| [`topics/pagination.md`](topics/pagination.md) | Keep and complete `List_Navigation`/`List_Counter` (OSRM stays, see the framing at the top of this README); OUI `Pagination` is optional. StartIndex/MaxRecords wiring, and F7: the pager that is one click behind (confirmed at runtime). |
| [`topics/block-conversion.md`](topics/block-conversion.md) | WebBlock → Reactive block conversion; block events. |
| [`topics/link-button-destinations.md`](topics/link-button-destinations.md) | Link/Button destinations and navigation arguments (anchor links are in `topics/widget-mapping.md`). |

> The old `known-failures.md` catalogue was merged into the skill's triage checklist —
> [`../defect-categories.md`](../defect-categories.md) (single-regime, OSRM kept). Use that as the
> "what can go wrong" index; use the topics above for the detailed fix rules.

### Foundations
| File | Covers |
|---|---|
| [`outsystems-concepts.md`](outsystems-concepts.md) | Model concept reference (OML file, IESpace, entities, flows and screens, widgets, actions and nodes, aggregates, references). Read on demand when an object or property name is unclear. |
| [`preamble.md`](preamble.md) | Short summary of the prior tool's security and Reactive learnings (v3→v7). The framing rules are at the top of this README. |

> Provenance: derived from the prior Traditional→Reactive migration tool's rulebook (its `rules/` and `RepoContext/`
> folders), then rewritten for the Model API and extended with local rules (attribute-level minimisation and its tool-bug
> note, the fast-path whitelist, the F1 scoping check, the login recipe, the role-gated administration exception,
> `topics/conversion-residuals.md`). These files are **not** a mirror: when upstream changes, merge by hand and do not
> re-copy over them, which would erase the local security rules. `scripts/rules_provenance.py` records the upstream commit a
> hand-merge was made against: `bash scripts/hook.sh rules_provenance record --source <upstream checkout> --files <paths>`
> writes `PROVENANCE.json` next to this README (source remote, commit, commit date, a sha256 of each upstream file), and
> `check --source <upstream checkout>` exits 1 and lists the upstream files that changed since. No `PROVENANCE.json` is
> committed yet, so the upstream commit these rules match is unknown until someone runs `record`.
