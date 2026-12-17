## State & Variables

**Session Variables → ClientVariable / LocalVariable — classify FIRST**

Migrating a Session Variable is a **security decision**, not a default. Every Session
Variable must be classified against the L0–L3 rubric in [../data-sensitivity.md](../data-sensitivity.md)
before it becomes a `ClientVariable`. `ClientVariable` storage lives in the user's browser and is
visible/tamperable through DevTools.

Decision order:

1. **Classify the variable** (L0/L1/L2/L3).
2. **L2 or L3** (emails, tokens, role flags, audit identifiers, anything PII or
   security-sensitive) → DO NOT migrate to `ClientVariable`. Either delete the variable
   and re-derive the value server-side inside a `ServerAction`/`DataAction`, or migrate
   to `LocalVariable` if the value is intentionally transient and stays inside a single
   screen lifecycle.
3. **L0/L1 only** (UI state like search keyword or current filter selection) → migrate to
   `ClientVariable`. This persists across navigation so the user returns to the screen with
   state intact, and `ClientVariable` values flow automatically into `ScreenAggregate`/`DataAction`
   filters. Sort and paging state are the exception: `TableSort`, `StartIndex` and `MaxRecords`
   are screen `LocalVariable`s, never `ClientVariable`s (see "Replace Session variables" below).

When the value must be read inside a **ServerAction body**: keep the `ClientVariable` on
the client; pass its current value as an `InputParameter` on the `ExecuteServerActionNode`
call. **NEVER trust an `InputParameter` for data scoping** — see "Input parameter scoping
prohibition" under Security & Tampering below.

> **Security gate**: `ClientVariable` must never hold L2/L3 data. If in doubt, treat the
> variable as L2 and re-derive server-side. The default is **server-side**, not client-side.

> **Converter note**: the conversion command now performs the `Session.*`→`ClientSession`
> rewrite everywhere it has client context (screens, client actions, and the auto-generated
> `*Srv` / `ExposedToClientSide` server actions). The rewrite does **not** reach **reusable
> (non-`ExposedToClientSide`) server actions and functions** — `Session.*` survives *only*
> there. Handle that residual with the rule below; apply the L0/L1/L2/L3 gate above whenever
> you *add* a variable while filling a gap.

**Replace Session variables in all three locations:**
Aggregate/DataAction filters, ScreenAction assignment resets, and Input `Variable` property
bindings. This file is the one place that says where search, paging and sort state live:
`SearchKeyword: Text` is a `ClientVariable`; `StartIndex: Integer = 0`, `MaxRecords: Integer`
(default: the Traditional `LineCount`, else 10) and `TableSort: Text` (default `""`) are screen
`LocalVariable`s, **never** `ClientVariable`s. `TableSort` is concatenated into the aggregate's Sort,
and a `ClientVariable` can be edited in the browser's local storage (see `actions-logic.md`, sort
sanitization). A `LocalVariable` starts again when the screen is reopened, which is the wanted behaviour for `StartIndex` and
`MaxRecords`. A `LocalVariable` is still a value the client supplies: the control for `TableSort` is the allow-list in
`actions-logic.md`, applied where the Sort expression is built. Reference these in the `ScreenAggregate`'s `MaxRecords` and `StartIndex` properties.

**Site Properties**: Must be read in a `ServerAction` or `DataAction` — cannot be read directly in a `ScreenAction`.

---

### F1 — Residual `Session.*` inside reusable server actions / functions (post-command-update)

The command rewrites session vars to the client `ClientSession` model everywhere it has client
context, but **cannot** inside **reusable (non-`ExposedToClientSide`) server actions and functions**
— so `Session.<path>` survives *only* there. Sensitive session state is entity-backed by the command
and stays server-side (never thread it client-ward); this rule is for the **non-sensitive working
state**.

**Before threading, check each leaf's use in the action (every run, no judgment needed).** A `Session.<path>` leaf
that F1 would turn into `ClientSession…` is client-controlled afterwards. If the action uses it in an aggregate
filter, an SQL `WHERE`, a `CheckRole`/role test, or as the key of an entity write, apply `security-tampering.md` in
the same change: keep the parameter, and add `<Entity>.UserId = GetUserId()` (or the entity's ownership path to the
current user) to that filter or write, so a tampered value can only reach the user's own records. If the unit is
role-gated, that role check is the scope only when it is a `CheckRole()` for an administrative role named in the module's
role list, made server-side inside the ServerAction before the id is accepted (security-tampering.md, role-gated
administration); a `CheckRole()` test on a Session leaf is itself client-controlled and does not count. If the entity has no path to the current user and the unit is not role-gated, don't thread the leaf:
report a `security` finding for the unit. The merge gate blocks on a `security` finding in the Security return and in
the latest UI, Logic or UI-fidelity return; the Security analyst audits this section too and repeats the finding, so it
stays open until the value is re-derived server-side.

**Mirror the command's own convention — read a handled `*Srv` / `ExposedToClientSide` action first
and replicate it; do not invent a shape.** The observed convention:

- Adds an **input parameter `ClientSession`** — an *anonymous* structure
  (`GetOrCreateAnonymousStructure(...)`) containing **only the attributes this action uses** — or,
  for a single leaf, the **flattened `ClientSession_<AttrPath>`** typed as that leaf's type
  (e.g. `ClientSession_UserCode : Text`).
- Rewrites every `Session.<path>` → the param (`ClientSession.<path>` or the flattened
  `ClientSession_<path>`) **directly**, with no intermediate local.
- If the action **writes** the session state, also adds an **output parameter `Out_ClientSession`**
  (same anonymous-structure type) and assigns `Out_ClientSession = ClientSession` before each End.

**Deterministic fix:**
1. Collect the distinct `Session.<path>` leaves the action references. **Match raw `Session.` ONLY —
   exclude `ClientSession.` and `ServerSession.`** (those are the command's *already-migrated* holders, not
   residual session vars; matching them on the `Session.` substring is a false positive that will send you
   "fixing" already-correct code). **Also exclude dangling call nodes** whose `Action` is `null` (e.g. a
   dropped reference action from a removed producer): those are **not** F1 — they are a missing-producer
   defect (the keep-vs-reconstruct-vs-delete section of SKILL.md / F2), even when their downstream expressions (`X.Data.Code`, `X.Output`, …) look
   session-ish. **These are missing-producer references, not `Session.*`.** The refresh-references step
   (`refreshReferences` without `producers`) removes the broken producer reference by
   design, leaving the calls that dangled off it as `Action == null` orphan nodes. Resolve those per the keep-vs-reconstruct-vs-delete section of SKILL.md
   (reconstruct the Reactive way / route around / redeploy the producer and surface it in the final report) —
   don't mistake them for session-variable work.
2. **Read-only** (no assignment targets a `Session.*` leaf) → add the input param(s); whole
   `ClientSession` (anon struct of the used attributes) when several are used, else the flattened
   `ClientSession_<leaf>`. Rewrite usages.
3. **Read-write** → additionally add `Out_ClientSession`, assign it from the working `ClientSession`
   before each End.
4. **Propagate to callers.** These reusable units are usually **Functions** (called *inline in
   expressions*, not via `ExecuteAction` nodes), so propagation = rewriting each **call-site
   expression** to pass the new argument (and, read-write, capture the output), threaded up the call
   chain until it lands on the UI-level `ClientSession` local variable.
5. **Do NOT** touch the client-variable ↔ `ClientSession` JSON serialize/deserialize — the command
   owns that boundary; the skill only threads the value through server-side parameters.

> **⚠ Identifier cap — flattened names truncate at 50 chars.** OutSystems caps a parameter identifier at
> **50 characters** and silently stores the truncation — the command's own names show it
> (`ClientSession_FilterItemsST_NameOrCodeOrOwnerNameS`). If you create a `ClientSession_<AttrPath>` longer
> than 50 chars and then reference the **full** name in the rewritten expressions, the param is stored
> truncated and every expression fails with `Can't identify '…'`. **Don't count the characters by hand:** bind the name to one variable in the lambda and use it for both the
> `CreateInputParameter` name and every rewritten expression. When it builds the Logic packet, the manager runs
> `t2r_tools ident <ClientSession_AttrPath>` for each leaf (SKILL.md → the command list at its end) and passes the result in the
> packet's `helperResults`: set that variable to the `identifier` it printed, the identical string, so the two can't
> drift. The manager runs it again for any new parameter before applying.

> **Write-case mechanics + the `.ToString()` trap.** For a read-write action, the output param is typically
> an **anonymous structure** (`GetOrCreateAnonymousStructure(Tuple.Create<string, ITypeSignature>("Attr",
> type), …)`, `imports: ["OutSystems.Model.Types"]`) reconstructed from the **Traditional session variable's**
> type (read it with `getSessionVariables` on the *source* module — that's where the exact attribute list +
> nested list/anon types live). Then:
> - **Do NOT rewrite an existing expression by reading `.ToString()` and string-matching** — on this build
>   `IAssignment.Variable.ToString()` / `IExpression.ToString()` return the **type name**
>   (`ServiceStudio.Expressions.AbstractExpression`), not the expression text, so any `Contains("Session.")`
>   match silently corrupts the rewrite (symptom: `Can't identify 'ServiceStudio'`). Instead rewrite
>   **by position** from a known ordered list of new targets (`foreach asg in node.Assignments` → `asg.SetVariable(targets[i++])`),
>   or delete + `CreateAssignment(newVar, knownValue)`.
> - For `ExecuteServerActionNode` **arguments**, match the node by `ex.Name` and set with
>   `ex.SetArgumentValue(ex.Action.InputParameters.Named("<Param>"), "<newExpr>")` — `ex.Arguments`/`.Value`
>   iteration returns wrapper objects, not the expression text.

> **Built-in `Session.Username` (and other platform session built-ins) in a reusable server action.** These
> are **not** custom session variables — they're platform built-ins the command's `ClientSession` rewrite
> doesn't cover, and they don't exist server-side in Reactive. Do **not** thread a `ClientSession` param for
> them. Replace `Session.Username` **in place** with the server-side lookup of the current user from the
> `(System)` `User` entity: **`GetUser(GetUserId()).User.Username`** (`GetUserId()` is available server-side;
> `GetUser` is the `User` entity's Get action; `.User.Username` is the login) — this works both as a node
> argument (`SetArgumentValue(..., "GetUser(GetUserId()).User.Username")`) and inline in an expression
> (`SetValue` the whole expression with `Session.Username` swapped in). Match the right assignment by node
> position when a variable is assigned in many branches (see the `.ToString()` trap above — you can't read
> the value back to find it). For `Session.UserId` use `GetUserId()` directly.

> **Tooling — use `getReferrers` for step 4's caller/usage graph.** Call
> `getReferrers(eSpaceName, name: "<ActionName>", type: "serverAction")` (or `type: "clientAction"` for a
> client-side Function) — it returns every call site in one lookup (`name`, `kind`, `key`, `location`), no
> body/expression scanning needed. Each referrer's `key` is a compound key, so a caller that itself needs
> editing can be jumped to directly rather than re-resolved by name. The fix stays deterministic — **no
> user interrogation.**

---

