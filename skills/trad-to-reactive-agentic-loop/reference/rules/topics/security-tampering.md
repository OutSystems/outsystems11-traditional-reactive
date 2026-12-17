## Security & Tampering (CRITICAL — apply on every screen)

These rules cover failure modes that the screen-by-screen migration loop will not catch
unless explicitly prompted. They are **not** stylistic; missing any one of them produces
a runtime security vulnerability that will not be visible in compliance checks.

### 0. Conversion parity: what is a security finding (read first)
A Traditional→Reactive conversion keeps the access model of the Traditional module. Compare every access or data finding
with the Traditional unit the Reactive one came from (its dump is in the packet) before you classify it:
- **Security finding (severity `security`): the conversion made it worse.** Data the Traditional page kept on the server
  now reaches the browser (a whole `User` row with `Password`, columns the page never showed, a `Session` value that is now
  client-side); a check the Traditional unit made is missing or weaker (a `Check<Role>Role()`, a `GetUserId()` filter, a
  sign-in requirement, a screen role); a value the Traditional unit derived on the server is now taken from the client; a
  screen that was closed to Anonymous is now open.
- **Compare with every Traditional route to the same data**, not only the unit's own counterpart: when any Traditional screen
  or action gave the same roles the same access to the same data, the Reactive route is no new exposure, even if its own
  Traditional counterpart was narrower.
- **The Traditional Preparation guarded every action of its screen.** A Traditional Preparation runs on every request, a postback and an
  Ajax refresh included, so a check or a server-derived value in it covered the screen's whole request: `CheckPermissionsFor<Entity>`
  before the actions of `<Entity>_Edit`, `Session.<Filter> = GetUserId()` for a user who is not a manager, a sort text or a date limit
  assigned from a session value. In Reactive the Preparation is one client call among others and each writer or sink is a call of its
  own, so what the Traditional Preparation checked or derived is **a check the Traditional unit made**: copy it into every Reactive
  writer and sink that takes the value from the client (for example access-check actions in the writers, an owner scope in
  a list-reading server action, a sort text built on the server that became an input). A finding is *inherited design* only
  when nothing in the Traditional request checked or derived the value, not when the check merely sat in the Preparation. Apply it to every
  writer of the screen, not to the ones an audit happened to read.
- **Inherited design: the Traditional module already allowed it, to the same roles, from the same client input.** For
  example, a `Registered` screen that takes `UserId` from its URL lets any signed-in user open and edit any user; the
  converted screen and its server actions, gated by the same sign-in, allow exactly that. Report it in the return's
  `hardening` list (the unit, a class, what any user of those roles can do and the Traditional evidence). It is not a `security` finding, and it is never fixed by creating a role, adding or removing a screen's roles,
  or adding a filter the Traditional unit did not have: that changes who can use the app, which is the developer's decision.
- **The server-side checks an endpoint needs are the Traditional screen's roles, copied:** `Check<Role>Role()` for each
  custom role, a sign-in check (`GetUserId() <> NullIdentifier()`) for `Registered`, none for `Anonymous` (whose endpoints
  are public: review what they return, rule 1). Never a role the Traditional module does not have.
- **Where that check lives.** The platform checks a Reactive screen's `Roles` on every server call the screen itself makes
  (its aggregates, data actions and the server actions its screen actions call), before the action runs. An action that
  only such screens call, each closed to Anonymous and holding no role its Traditional screen lacked, is therefore already
  checked: adding a gate inside it duplicates the platform. The check goes inside the action when something else can call
  it: a block or a client action (they carry no roles), a screen with weaker roles than the Traditional one, or `Public` /
  exposed as a service. A check the Traditional unit made itself is copied regardless.

### 1. Anonymous-role REST exposure
Already covered above under Roles & Permissions. Repeat here as a checklist item:
**every aggregate and every wrapper Server Action on an Anonymous-role screen is a
public REST endpoint**. Audit before shipping.

### 2. Input parameter scoping prohibition (severity `security`)
Server Actions and Data Actions migrated from Traditional often take `UserId`,
`RecordId`, `ItemId`, etc. as `InputParameter`s. **Never trust an `InputParameter`
for data-scoping reads** — the client controls these values. An attacker can call the
Server Action with another user's ID and read their data.

Mitigation: filter the aggregate by `GetUserId()` **inside** the Server Action /
Data Action / aggregate. Do not accept the user identity as an input parameter.
Pattern:
```
Aggregate inside a Server Action:
  Filter:  Item.UserId = GetUserId()
           AND Item.Id = ItemId        ← ItemId comes from the client; the GetUserId() filter prevents tampering
```
Without the `GetUserId()` filter the screen leaks across users. The same filter belongs in a `ScreenAggregate`
on a screen: variable values in its filter are client-supplied and untrusted, `GetUserId()` is evaluated on the server.

**Exception: role-gated administration.** A screen or action that is meant to read or write other users' records
(user management, manager dashboards) scopes by role, not by `GetUserId()`: the ServerAction must call `CheckRole()`
for an administrative role that is named in the module's role list, before any read or write, and the id parameter is
accepted only after that check. A role that every signed-in user holds (for example `Registered`) does not qualify.
Without such a role check, apply the `GetUserId()` filter. In a conversion, rule 0 decides first: when the Traditional screen
took the same identifier from the client under the same roles, the read is inherited design (`hardening`, reported not fixed); the filter
or the role check is required only when the Traditional unit had it, or derived the identifier on the server.

### 3. ServerAction wrapper audit (analog of `ExposedToClientSide`)
Every Server Action called via `ExecuteServerActionNode` from any ScreenAction is
reachable from the client. Treat the set of all such wrappers as the screen's exposed
surface. Audit checklist for each wrapper:
- Does it perform its own role check (`CheckRole`) before any sensitive read/write?
- Does every read filter by `GetUserId()` rather than by a client-supplied identifier? (Role-gated administration is the exception in rule 2.)
- Does it log inputs/outputs that contain L2/L3 data? (logging PII is itself a leak)
- Are hardcoded credentials or tokens absent from the body? (do not migrate Site
  Property reads of secrets to InputParameters)

### 4. Public flag on cross-module Server Action consumption
If the migration moves a Server Action from "consumed only inside this module" to
"consumed by a Data Action on a screen in a different module", the action's `Public`
flag must be reviewed. A `Public = Yes` Server Action is callable from any consuming
module — verify the role/scoping rules above hold under that broader exposure.

### 5. CSP / `unsafe-inline` / `unsafe-eval`
Reactive on platform 11.28+ supports a strict Content Security Policy that bans
`unsafe-inline` and `unsafe-eval`. Migrated screens must not require either:
- Do not emit inline `<script>` blocks — Traditional `JavaScript` nodes attached to
  screens convert to a script element, but inline string concatenation that builds
  HTML and executes it (`eval`, `Function(...)`, `setTimeout("string")`) breaks under
  strict CSP.
- Do not produce `Expression` widgets with `EscapeContent: "No"` whose value contains
  a `<script>` block — that's an inline-script vector.
- If a Traditional `Expression` rendered raw HTML to wire behavior, replace with a
  proper Reactive widget or move the JS into a JavaScript file under the screen.

### 6. Sensitive data in client-side storage
Already covered under State & Variables (classify FIRST). Listed here as the audit
gate: every `ClientVariable` introduced by migration must have a documented L0/L1
classification trail back to its Traditional Session Variable origin.

---

