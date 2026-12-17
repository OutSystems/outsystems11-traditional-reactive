# Rulebook context & how it applies to this skill

These rule files were **ported from a prior Traditional→Reactive migration tool**. They carry that
tool's accumulated **security** and **Reactive best-practice** learnings, which this skill keeps in full.
The framing rules for reading this tool's rules (one conversion, OSRM is kept, Model API, verify don't assume) now sit at
the top of [`README.md`](README.md), which every packet loads. They are not repeated here.

## Security & best-practice learnings carried over (the prior tool's v3→v7 evolution)
- **Security**: anonymous-role REST exposure; never trust a client `InputParameter` for data scoping
  (filter by `GetUserId()` server-side); ServerActions called from ScreenActions are the exposed surface;
  CSP / `unsafe-inline` / `unsafe-eval`; classify session data **FIRST** (L0–L3), default **LAST**.
- **Reactive concepts**: `ScreenAggregate` is a server query whose variable values come from the client (untrusted) / `DataAction` runs entirely on the server;
  `IsDataFetched` / `HasFetchError`; per-field validation (`<Input>.Valid` + `<Input>.ValidationMessage`);
  lifecycle (`OnAfterFetch` fires before render; `OnParametersChanged` re-fetch for parent blocks).
- **Widgets**: ComboBox/Dropdown text-data-type caveat; RadioButton → RadioGroup; ListBox multi-select
  reconstruction; Image Width/Height → `CustomStyle`.
- **Logic**: client-side `ExceptionHandler` IS supported (only `Abort Transaction` is server-only); Save
  reconstruction with form-level + per-field validation.
