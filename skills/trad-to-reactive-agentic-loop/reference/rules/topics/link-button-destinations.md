## Link / Button Destinations

- Traditional `Destination` → `WebScreen` names; Reactive → `UIScreen` names inside `UIFlow`
- Verify every `Link`/`Button` `Destination` points to a valid Reactive screen name

Navigation with input parameters: give the `Link`/`Button` navigation event a `Destination` of
the target Reactive screen (e.g. `Item_Detail`) with `Transition` `Inherited` and no built-in
validations, and add one `Argument` per target input parameter — mapping the parameter (e.g.
`ItemId`) to its value expression (e.g. `GetItems.List.Current.Item.Id`). See the
`servicestudio-mcp-oml` skill for the exact Model API surface.

---

