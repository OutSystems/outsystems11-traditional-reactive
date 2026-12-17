# Data Sensitivity & Security Classification for OutSystems Migration

> **Usage**: the security classification this skill applies on **every** run (SKILL.md, the security gate section and the final report — always
> verify, even when the converter output looks clean). Ported from the prior migration tool; the rules
> are transport-agnostic — apply them via the Model API. The Security analyst applies this file, `topics/security-tampering.md`,
> `topics/roles-permissions.md`, `topics/login-auth.md` and the classification and F1 sections of `topics/state-variables.md`.

---

## Why This Matters for Migration

OutSystems Reactive is a **split architecture**: UI and client actions run in the browser
(JavaScript), while aggregates and server actions run on the server. Traditional Web apps
are fully server-side — every action runs on the server before the page renders.

When migrating, **data that was implicitly safe in Traditional** (because everything was
server-side) **may become exposed in Reactive** if placed in the wrong layer. The LLM must
classify each piece of data and ensure it stays on the appropriate side.

**Core rule**: _Never trust the client side. Code on the client side can be read, modified,
and replayed by any user with browser developer tools._

---

## Data Classification Levels

Use this four-level taxonomy (aligned with NIST, ISO 27001, OWASP):

| Level | Label | Examples | Where it can live in Reactive |
|---|---|---|---|
| L0 | **Public** | Product names, published prices, UI labels, static content | Anywhere — client or server |
| L1 | **Internal** | User display names, non-sensitive record counts, generic status values | Client variables, local variables, or server |
| L2 | **Confidential** | User emails, phone numbers, full names, business logic outputs, role membership | May be **displayed** in UI via ScreenAggregate (filtered server-side by `GetUserId()`). **Never** stored in ClientVariable or passed as InputParameter. |
| L3 | **Restricted** | Passwords, authentication tokens, payment card data, health records, PII under GDPR, encryption keys, session tokens | Server-side only; never transmitted to client; never logged |

---

## What Makes Data Sensitive — Decision Checklist

Ask these questions about any data item being migrated:

```
1. Is it authentication or authorization data?
   → Passwords, tokens, session IDs: ALWAYS server-side, never passed to the client.
   → Role membership: may reach the client only as a UI-only boolean returned by a ServerAction (never stored in a
     ClientVariable, never accepted back as an InputParameter); every action it gates re-checks the role on the server.

2. Is it personally identifiable information (PII)?
   → Full name + contact info together, national ID numbers, passport numbers,
     health/medical data, biometric data, financial account numbers
   → L2/L3. Keep server-side or transmit only what the UI strictly needs.

3. Is it payment/financial data?
   → Credit card numbers (PAN), CVV, bank account numbers (PCI-DSS scope)
   → L3. Must never reach the client layer under any circumstances.

4. Is it a primary key / record identifier?
   → Sequential integer ids are guessable: never use an id as the only authorisation. Every ServerAction
     that takes an id re-checks ownership or role (security-tampering.md, rule 2).
   → If it's a user ID or role ID: treat as L2.

5. Is it a business rule or logic output?
   → "IsManager", "HasAccess", "CanEdit", "UserBudgetLimit"
   → L2. Cannot come from a client variable — attackers can modify these in the browser.
     Must be computed server-side and returned from a ServerAction or Data Action.

6. Is it a configuration or infrastructure value?
   → API keys, database connection strings, third-party service credentials
   → L3. Must live in Site Properties (server-side) or encrypted settings.
     Never hardcode in client-side logic.

7. Is it used to control access or flow?
   → "IsAdmin", "CurrentUserRole", screen navigation decisions based on role
   → L2. Must be checked server-side even if also checked client-side (for UI only).
```

---

## OutSystems-Specific Storage Rules

| Storage location | Visibility | Rule |
|---|---|---|
| `LocalVariable` | Screen memory only, reset on navigation | Safe for session-scoped UI state. Do NOT use for auth data. |
| `ClientVariable` | Browser localStorage, shared across app | **Never store L2/L3 data.** Use only for L0/L1 preferences. |
| `InputParameter` | Passed in URL or navigation, can be inspected | Do NOT use for L2/L3. Use server-side lookup by user session instead. |
| `ServerAction` output | Server → client, single response | Safe to return L2 if the user is authorized. Minimize what is returned. |
| `ScreenAggregate` | Server-side query, result sent to client | Filter results server-side using `GetUserId()`. Never return more rows **or attributes** than the user is entitled to see. The platform sends only the attributes the screen uses, unless a record or list flows whole (see "Attribute-level minimization" below, "What the platform prunes"). |
| `Site Property` | Server-side only | Safe for L2/L3 configuration. Never expose in client actions directly. |

---

## Attribute-level minimization — what reaches the client (🔴 CRITICAL, always check)

On Platform Server 11.12.0 or later, server-to-client data transfer optimization analyses how data flows and
sends a `ScreenAggregate`'s or client-facing `Data Action`'s output to the browser only as far as the client uses
it (OutSystems 11 docs, "Server-to-client data transfer optimization"). It is a performance feature: the
documentation doesn't list every case it can't prune, so the rules below say when it is enough (verified at runtime)
and when to minimise explicitly. Verify in the browser: the runtime-test probe fails the run if a screen-data
response carries a value for a key whose last path segment is Password, Passwd, Pwd, Salt, SecurityStamp, Secret or ApiKey, or ends in
Password, Token, Secret or ApiKey (case-insensitive; keys listed in `T2R_ALLOW_KEYS` are skipped), as the logged-in tester.
A module whose screens make no screen-data requests reports 'nothing to check'. It does not cover other L3 data (card numbers, national ids), other users'
rows or Anonymous endpoints: those are audited statically: by the Security analyst before the merge, and by `getDataExposure` after it, before the publish.
TrueChange and the canvas show nothing either way.

- **What the platform prunes (verified at runtime).** A screen aggregate and a screen
  data action send the browser only the attributes the screen uses: on a test screen whose aggregate on `User` was shown
  only as `User.Name`, every other attribute (Password included) arrived as an empty default, and a data action bound to
  `User.Id` / `User.Name` sent only those two, for every row. A **server action** called from the client is not pruned:
  its entity-typed output sends every attribute (Password included, verified at runtime). So:
  - a screen aggregate or data action is a finding only when the screen **uses** a sensitive attribute, or the record or
    list flows whole: assigned to a variable or an output, passed to a block, a client action or a server action, used in
    JavaScript, or bound to a widget that takes the whole record. One whose used attributes are all non-sensitive is not a
    finding: do not replace it;
  - a server action's entity output is always a finding when its entity carries an L2/L3 attribute.
  The runtime-test probe is the backstop for both: a sensitive key with a value in any screen-data response fails the run.
- **The canonical trap — the `(System)/User` entity.** A server action that outputs `User` records (to show `User.Name`)
  **also ships `User.Password` (the hash), plus salt / security-stamp / token columns, to the browser** — an **L3
  exposure**. The same holds for a screen aggregate or data action whose `User` record flows whole (above). **Never let
  the whole `User` (or any account/credential) record leave the server.**
- **Rules — for ANY entity, and MANDATORY for `User`/account/credential entities:**
  1. Need one attribute (Name, Email) client-side? **Select ONLY that attribute** — set the aggregate/data
     action output to the single column (or a small explicit struct), never the full entity record.
  2. Better still: return the scalar from a **`ServerAction`** whose output is just e.g. `Text Name` — the
     entity never crosses to the client at all.
  3. If an entity mixes safe + sensitive columns, **project the safe ones only**; treat any entity carrying
     an L3 attribute (`Password`, tokens, keys, PII) as never-client-facing as a whole record.
  4. **A replacement never sends more than what it replaces.** When a fix replaces a data source, the new output holds only
     the attributes the screen uses (an explicit structure or a scalar) and keeps the source's filters, sorts and row limit.
     A whole-entity output with columns blanked is only for a server action whose entity output already exists; it is never
     the replacement for a screen aggregate, which the platform already prunes.
- **This rule applies to changes the migration itself introduces**, not only to the converter's output — a
  reconstruction that *adds* a fetch (e.g. replacing `GetUser()`) must be minimized the same way.

> **⚠ Known `applyModelApiCode` limitations blocking the fix above (confirmed, re-test before trusting —
> see the re-test note below).** When the over-fetching source is a pre-existing aggregate the converter itself
> produced (not something this migration's own edit introduced), both of the following have been tried and
> reproducibly fail as of the builds tested:
> 1. **Directly minimizing `AttributesInPreview`** down to the needed columns (the Model-API equivalent of
>    unchecking columns in the aggregate editor) throws `"Specified cast is not valid"` — reproduced across
>    multiple object-resolution strategies for the same aggregate.
> 2. **A narrow-output wrapper server action** (`ForEach`+`ListAppend` reconstruction exposing only the safe
>    columns) fails because a **newly-created** `IExecuteServerActionNode` calling a **foreign/cross-reference**
>    action cannot have its own output referenced in a later expression — fails with `"Can't identify
>    'NodeName' element in expression"` even when a diagnostic throw confirms the node's `.Name` matches
>    exactly.
>
> **A list output gets a narrow structure, not a blanked entity (verified at runtime).** The platform sends every record
> list with an `EmptyListItem` placeholder, and an `Assign` on `<List>.EmptyListItem.<Entity>.<Attr>` is rejected on this host (it cannot be
> assigned: do not try it again). So for a record **list** the remedy is a narrow output structure (only the attributes the callers use),
> with the callers retyped. Blanking is for a **single record** output (below), where no placeholder travels with it. The manager makes this
> structure in the run, unattended (SKILL.md § 0.5 "Remedy choice": a narrow structure of existing attributes is not a redesign).
>
> **Make it with `t2r_tools gen-narrow`, not with a sweep of your own.** A hand-written sweep retypes every
> object in the module whose type holds `User`, and leaves some outputs with a `mapTo` that has no `User` in it: the labels and dropdown values
> come back empty and nothing flags it but a Security warning. Unlike blanking (done at the producer so every caller is covered), a
> narrow structure is made where the data leaves the server: `gen-narrow` retypes the server actions a client call reaches, the screens, blocks
> and client actions, and writes the `mapTo` of **every** attribute of the structure on each output assigned from a query. `leak-check` then
> checks the mapping (`unmapped-narrow`) as well as the exposure. The first lambda is a probe that saves nothing; apply it with the counts it printed.
> The `mapTo` is written on server-action outputs only: an assignment in a screen, block or client action that takes a query's list into a
> variable the retype changed keeps the whole entity flowing into it, and the platform's own mapping can leave the attributes empty without a
> validation error. `gen-narrow` lists those assignments (`clientReview` in `scan/narrow-plan.json`); map each one by hand where the variable
> holds the narrowed entity.
>
> **The interim fix for a single record (verified at runtime): blank the sensitive columns at the
> server action that produces it.** Splice a `ForEach` over the output list after the producer's output assignment
> (`Output Variables` / `SetOutputs`) with one `Assign` in its cycle (`List.Current.<Entity>.<Attr> = ""`, or `NullBinary()` for a
> binary column), then the End. It works on the aggregate the converter produced, needs no change of the output type and compiled clean.
> - Do it at the **non-exposed producer** (`Get…ServerAction`) so every caller is covered. Leave one producer unstripped only when a
>   server-side caller needs the real value (for example the action that restores keys on save), and strip that producer's output at
>   the exposed wrapper that returns it.
> - A client that sends the whole record back must not be able to wipe the column: the writing action re-reads the stored row on the
>   server and takes from it the blanked columns and every column the Traditional form does not bind to a widget (the key, the bookkeeping
>   dates, a flag the form never showed). A column the Traditional form binds to a widget (an input, a checkbox or a dropdown on the
>   record) is a form field and comes from the client's record: restoring it from the stored row silently drops the user's edit. Read
>   the bindings in the Traditional screen's dump (`<Record>.<Attribute>` on a widget) before choosing the columns.
> - Generate the splice with `t2r_tools gen-strip` (it also lays the nodes out). Verify with `t2r_tools scan` that no producer still
>   returns an unstripped sensitive column.
> - **It does not cover a list's `EmptyListItem`.** With the list producers blanked this way, the runtime probe can still find a
>   non-empty `Password` at `.data.<Output>.List.EmptyListItem.User.Password`, and not on every pass, so the probe must run on every
>   pass. That record cannot be assigned, so a **list** output is never accepted with blanking alone: it takes a narrow structure, and
>   the analyst reports a list that is only blanked as a finding.
> - **A sensitive key with a value in any response is a failed probe, whatever was blanked.** `check-runtime` reports it, saves it in
>   `runtime-check.json`, and `final-audit` fails while the newest pass shows one. The run then reports it as an unresolved security
>   risk. Fix it in the next batch (a narrow structure for the producers the probe names, step 8 of the security gate section), not at the end of the run.
>
> If you still want the durable fix (a narrow output structure), try the two approaches above **once** on a throwaway aggregate
> with a one-line probe lambda; do not retry them every session.
---

## Roles and Permissions — Migration Rules

### The Two-Layer Security Model

OutSystems Reactive requires **two independent role checks**:

| Layer | Purpose | Where | Bypassable? |
|---|---|---|---|
| **Client-side check** | Show/hide UI elements (menus, buttons, sections) | ScreenAction using `Check<Role>Role()` — makes a server round-trip but result is a client boolean | Yes — result can be modified in DevTools |
| **Server-side check** | Enforce access before any data write or sensitive read | ServerAction calling `Check<Role>Role()` before any entity action | No — runs entirely on server |

**CRITICAL**: The client-side check is for **user experience only** — it controls what the
user sees, not what they can do. It can be bypassed by modifying the boolean result in
browser DevTools before the next If node evaluates it.

The server-side check is the **real security gate** and is mandatory for any write operation
or access-controlled read. Both layers are required — one for UX, one for enforcement.

### Screen-Level Role Assignment

- Assign roles to screens in the screen properties (`Roles` field)
- When a screen requires a role, all ScreenAggregates, data actions and server-action calls made from that
  screen's own actions are automatically protected — the platform checks the role before executing them. A
  server action that a block, a client action or a screen with other roles also calls is not covered: it
  checks the role itself
- **Separate screens per role** is preferred over one mixed screen with conditional UI:
  - Easier to audit
  - Eliminates risk of client-side role bypass
  - Cleaner navigation model

### Migration Pattern: Traditional Role Check → Reactive

**Traditional** (server-side Screen Action or Preparation — implicitly safe):
```
Preparation:
  If: CheckManagerRole() = False → Exception or Redirect
  Aggregate: GetManagerData (no extra filter needed, role check already done)
```

**Reactive** (must be explicit — client ≠ server):
```
Screen → Roles: [ManagerRole]          ← Screen-level protection (platform enforced)

ScreenAggregate: GetManagerData
  (no UserId filter: the Roles field gates the screen; add `UserId = GetUserId()` only when the data is per-user)

ScreenAction: OnSave
  → ExecuteServerActionNode: SaveRecord_Server
      ServerAction: SaveRecord_Server
        Node: CheckManagerRole()        ← needed when the action is also reachable from a block, a client
                                          action or a screen with other roles, or when only some of the
                                          screen's roles may write; a call from this screen alone is
                                          already checked against its Roles
        If: not Manager → RaiseException("Unauthorized")
        Node: CreateOrUpdate entity
```

### Never Do This in Reactive

```
❌ ScreenAction: using CheckRole() result to GATE a write or data access
     If: CheckManagerRole() → CreateOrUpdate...
     → The boolean result is client-side and can be tampered with before the If evaluates.
     → CheckRole() for UI show/hide is acceptable; for security gates, use ServerAction.

❌ ScreenAction:
     Assign: IsManager = True           ← hardcoded or from a local variable — can be modified
     If: IsManager → sensitive operation

❌ ClientVariable: IsAdmin = True       ← stored in browser localStorage, can be edited

❌ ServerAction receives role flags from client Input Parameter
     → If IsAdmin: True (or any role result) comes from the client, it can be spoofed.
     → Always call CheckRole() inside the ServerAction itself, never trust the client's word.
```

**Summary rule**: `CheckRole()` in a ScreenAction is acceptable **only** for showing/hiding
UI elements. Any security-sensitive decision (writes, reads of L2/L3 data, navigation to
restricted areas) must call `CheckRole()` inside a `ServerAction`.

### Correct Pattern for Data Owned by the Current User

Any aggregate that returns user-specific data must include the user filter inside the aggregate: add the
condition `Record.UserId = GetUserId()`. OutSystems' Reactive security guidance says the same: "A common good
practice is to place the GetUserId() inside the aggregate." (Reactive Web Security Best Practices,
https://success.outsystems.com/documentation/best_practices/security/reactive_web_security_best_practices/, checked 15 Oct 2026). `GetUserId()` runs on the server from the session, so a
client cannot spoof it. Variable values the client supplies (`LocalVariable`, `ClientVariable`, `InputParameter`)
are untrusted and must never decide whose data is returned. The exception is role-gated administration (see
[`topics/security-tampering.md`](topics/security-tampering.md), rule 2).

---

## Migration Classification Workflow

When the LLM encounters data or logic in a Traditional screen, apply this decision tree:

```
Is this data or logic?
│
├─ DATA
│   ├─ Run through L0–L3 checklist above
│   ├─ L0/L1 → May live in LocalVariable; avoid ClientVariable for anything with user context
│   ├─ L2   → Must come from ServerAction or ScreenAggregate (server-side)
│   └─ L3   → Must stay server-side; never sent to client even as output parameter
│
└─ LOGIC (action nodes)
    ├─ Does it READ sensitive data (L2/L3)?
    │   → Move to ServerAction
    ├─ Does it WRITE to the database?
    │   → Move to ServerAction (entity actions are always server-side)
    ├─ Does it call User_Login, User_Logout?
    │   → Move to ServerAction
    ├─ Does it check a role (CheckRole())?
    │   → Move to ServerAction
    ├─ Does it call an external service (REST, SOAP)?
    │   → Move to ServerAction
    ├─ Does it navigate (DestinationNode) or show feedback (MessageNode)?
    │   → Keep in ScreenAction (client-side only)
    └─ Does it assign to a LocalVariable or call RefreshDataNode?
        → Keep in ScreenAction
```

---

## OutSystems-Specific Security Components

### Identity / User Management Module

OutSystems O11 ships a built-in `Users` module that manages authentication and user records.
When migrating screens that interact with it:

- `User_Login` / `User_Logout` → must remain in `ServerAction` (server-side only)
- `GetUserId()` → available both client and server; for security decisions use it inside the aggregate or a ServerAction, never from a client-supplied value
- `CheckRole()` built-ins → see Roles and Permissions section above

### Forge Authentication Components

If the Traditional app uses a Forge authentication component (e.g. LDAP, SAML, OAuth):
- Identify the component's server actions and ensure they are never called from client-side ScreenActions
- Any token or session artifact returned by these components is **L3 — Restricted**

### OutSystems Timers

Traditional **Timers** (scheduled server actions) have no client-side equivalent:
- If a screen triggers or monitors a Timer, the trigger call must be in a `ServerAction`
- Timer state and output are server-side only; never expose in client variables

---

## Security fast-path — per-change inert-edit whitelist (deny-by-default)

The **per-change** security audit (the security gate section of SKILL.md) runs before every merge that changed a unit: the Security analyst reads the changed units and the
merge gate requires its return. Edits that change no unit (this whitelist, widget-only and CSS-only applies) are listed in one place: SKILL.md, the security gate section, "Edits that change no unit". An edit that is **provably security-inert by its structure** — *never* because it
"looks clear" — may use the lighter lambda-only review: the manager sends the analyst the fast-pathed lambdas instead of
fresh dumps (the return then lists `auditedUnits: []`). Judgment is exactly what fails here: the canonical
`User.Password` over-fetch came from a change that looked like a trivial reconstruction. So the gate is structural,
not confidence-based.

🔴 **The end-of-run check is NEVER skipped.** Every audit runs before the merge that carries the change, never after the publish,
with one exception: when a loop bound or a gate block stopped the run, one catch-up audit reads the units still unaudited (the
end-of-run check section of SKILL.md, step 3).
At the end of the run, and on runs that stopped early too, `t2r_tools final-audit` on `units-final.json` (`changed-units
--since-whole`: every unit changed that no audit has read since its last change, and the `reviewApplies` lambdas) fails while any is
left, and fails on a sensitive key the newest runtime pass found. A run may report PASS only when that command exits 0. It is the
safety net for the lighter per-change review: anything a fast-pathed edit might have done is still caught before the run is
declared done.

**An edit may use the lighter review only if it satisfies ALL of:**
- it touches only **UI widget properties/arguments** that `t2r_tools fastpath` accepts (the script's answer decides, not
  this list): setting `Width`,
  `Height`, `CustomStyle`, `Style`, `ExtendedClass`, margins, position, `Name` / `Label`, `Icon` / `IconSize` /
  `IsDefault`, and the `List_Counter` `StartIndex` rebind (see [`topics/pagination.md`](topics/pagination.md)).
  Everything else, including node deletion, event conversion, action rebinds and `mapTo` restoration, gets the full
  per-change audit;
- it adds **no** data source (Aggregate / DataAction / SQL / fetch) and changes **no** filter,
  `MaxRecords`, or data scope;
- it touches **no** entity, attribute selection, or output-parameter type, and **no** client/server
  boundary;
- it touches **no** role / `CheckRole` / `GetUserId` / anonymous access / CSP, and adds **no**
  ClientVariable.

**Deny-by-default:** an edit qualifies only if the manager's run of `t2r_tools fastpath <the lambda saved as
a file>` (SKILL.md → the command list at its end) exits 0. The merge gate re-runs the check on each recorded apply
(`<run>/applies/<n>.json`, written by the run-log hook) and counts every apply the check rejects as a change to the
units it names; when it cannot tell which, to the units the
apply names plus a review of its lambda (`reviewedApplies`); the Security return must cover them. Anything the script sends to the audit
is in scope for the full per-change audit. **Ambiguity ⇒ audit.** Keep the whitelist small and conservative; widen it
(in the script and here together) only with evidence.

> **Scope of the saving (don't oversell).** In a normal mixed-batch iteration the Security analyst runs on full dumps
> anyway (most iterations contain at least one non-inert change). The lighter review only saves cost on a batch where
> every edit is inert (for example every `List_Counter` `StartIndex` rebind). It never replaces the pre-merge audit.

---

## References

- [OWASP Proactive Control C2 — Protect Data](https://top10proactive.owasp.org/the-top-10/c2-crypto/)
- [NIST CSF 2.0](https://www.nist.gov/cyberframework)
- [GDPR Article 32 — Security of Processing](https://gdpr-info.eu/art-32-gdpr/)
- [PCI DSS v4 Data Classification Requirements](https://pcidssguide.com/pci-dss-data-classification-requirements/)
- [OutSystems: Reactive Web Security Best Practices](https://success.outsystems.com/documentation/best_practices/security/reactive_web_security_best_practices/)
- [OutSystems: Securing Reactive and Mobile Apps](https://www.outsystems.com/blog/posts/securing-reactive-and-mobile-apps/)
- [OutSystems: 10 Rules of Role-Based Access Control](https://medium.com/noesis-low-code-solutions/outsystems-react-mobile-the-10-rules-of-role-based-access-control-953dba243dc)
