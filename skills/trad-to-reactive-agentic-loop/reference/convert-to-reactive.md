# The conversion step (SKILL.md § 1, step 2b)

The run starts from the Traditional module open. On Service Studio 11.55.99 or later, step 2b converts it with `convertToReactive`, and
the run goes on from two open modules (Traditional source and Reactive module, Reactive active). On an earlier Service Studio the user
converts the module with its Convert to Reactive command and leaves both open: step 2 finds the Reactive module, and the run starts
from it.

**Nothing is written to the project until this step has completed.** Steps 0 to 2b (the agent check, `createSessionToken`,
`listOpenModules`, the conversion) create no run folder, run no `reset-run` (which asks the user and makes another module's run the current one)
and write no change log. The run folder (step 3) comes after the module is made. A conversion that makes none therefore
leaves the project exactly as it was; the only thing it touches is in Service Studio: the module it makes on `Success`. A run that
ends "NOT started" here writes no `report.md` and runs no `end-run` either: the reason goes only in the chat message (SKILL.md § 9).

## Which Service Studio converts

The MCP server states its version in its instructions: `Service Studio <version>, MCP contract <n>`. `convertToReactive` exists from
**11.55.99**. Step 2b runs when the version is 11.55.99 or later and `convertToReactive` is among the Service Studio tools (a version
that is not stated is judged by the tool list alone). Otherwise the step does not run: see "Where the step is skipped".

## The call

`convertToReactive` with `eSpaceName` = the Traditional module and the session token. Before it, while no run is active (none yet,
or the last one ended), step 2a reads the Traditional module's references for a producer that is not converted (SKILL.md § 1 step 2a,
[`convert-producers-first.md`](convert-producers-first.md)); what that step decides leads here, to the one call below, made
unattended. The skill is unattended for the user: it never asks during the call, and it never reads or answers a conversion dialog. So
the conversion must go through its dialogs without a human, and what that takes depends on the tool in front of you:
- **Its schema has an `unattended` parameter** (the tool's own description says to pass `true` only when the user explicitly asks for
  an unattended conversion; Service Studio 11.55.100 and later have it, defaulting to `false`): pass `{ "input": { "eSpaceName":
  "<Traditional module tabId>", "unattended": true } }`. Starting this skill is that request. `unattended: true` accepts every dialog
  without anyone answering it. Left at `false`, Service Studio shows each dialog to the user and the call waits for their answer,
  which this skill never relies on.
- **No `unattended` parameter:** pass `{ "input": { "eSpaceName": "<Traditional module tabId>" } }` alone: that conversion accepts its
  dialogs itself.

Either way no dialog reaches the skill, and the answer given is the one that goes on: "Proceed", and "Proceed Anyway" when a producer
is not converted. When the call returns, `listOpenModules` says whether the module was made (below).

### A producer that is not converted

When a producer module whose UI the Traditional module uses (its screens, web blocks, themes or images) has not been converted to
Reactive, the conversion warns about it, and the unattended conversion goes on: the converted module holds mock stand-ins for that
producer's blocks and references. A Traditional producer the module takes only server actions, entities or structures from is not one
of them: the Reactive module references those directly, Service Studio does not warn about it, and it is never converted
([`convert-producers-first.md`](convert-producers-first.md), "Only UI makes a producer one to convert"). Converting the
producer first avoids them. Step 2a decides it before the conversion, from the module's references and the user's words
([`convert-producers-first.md`](convert-producers-first.md)); where it was skipped, or the user chose the stand-ins, this call goes on
unattended and the skill neither stops the conversion for it nor converts a producer itself.

When the converted module holds such stand-ins, the manager treats them as context, not as defects to repair:
- They are the converter's `Mock replacement of '<Producer> <Folder>\<Block>'` reminders and the blocks of the `ToBeFixed` flow, which
  the `ToBeFixed` UIFlow rule covers (`manager-procedures.md`). One with a Reactive equivalent is rewired to it and deleted in SKILL.md § 2
  ([`dependency-mappings.md`](dependency-mappings.md)); any other is never repaired, converted or deleted.
- `t2r_tools missing-refs` (SKILL.md § 1 step 6) names each producer and the elements the module takes from it. For a producer that is
  not converted and that § 2 found no equivalent for, the reference to add is its Reactive version: it is converted first, then added in Manage Dependencies. The errors
  and gaps on those stand-ins wait for it and stay out of the fix rounds; an element of a producer the module already references is
  not one of them (SKILL.md § 1 step 6).
- § 9 lists each of those producers, with the units that wait for it.

## Verify with `listOpenModules`, never with the call's own `status`

The tool is flaky:
- never call it concurrently (two overlapping conversions deadlock Service Studio), so no other Service Studio call is in flight while
  it runs;
- its success poll matches `"<Name>_Reactive"`, so a long module name that truncates to `"…_Re"` returns `Failed` for a
  conversion that succeeded: check `listOpenModules` first;
- it is not idempotent: every run creates another `_Reactive` module, so never retry on a false `Failed`;
- Service Studio can stop answering during or right after a conversion (the call returns `Failed`, then every call gets
  `ECONNREFUSED`). Do not call it again: when Service Studio answers (a restart needs a new `createSessionToken`),
  `listOpenModules` says whether the module was created, and a created one is used.

A converted module is recognised by `listOpenModules` as `moduleType: "Reactive"`, `isOpen: true`, with a description that contains `Converted from
<Traditional name> (` (the conversion writes it: "Converted from <Traditional name> (…). Remove this line when all consumers are converted."), or
by the name `<Traditional name>_Reactive`. Its `name` and `key` are what the rest of the run uses.

## Permissions

`convertToReactive` is in `allowed-tools`: starting the skill is the user's consent to a conversion that creates a module in the
environment Service Studio is connected to (SKILL.md § 0, Permissions). A call a deny or ask rule in settings still refuses is not worked
around: report it as `NOT started: convertToReactive is not allowed`. This is the one permission refusal that ends a run (SKILL.md § 0.5).

## Where the step is skipped

- **The user asked to finish a conversion that exists**, and a Reactive module converted from this module is open: a resumed run
  (`reset-run --resume`), a conversion done by hand, "finish the conversion of X". It is used as it is, and the manager logs
  `unattended: used the open Reactive module <name>, not converted again`. A request to **convert** ("convert X", "a new conversion",
  "convert it again") never skips the step where Service Studio has the command, whatever Reactive module is open: it makes another, and
  leaves the open one alone. Words that say neither: the open Reactive module is used. The skill never opens a Reactive module that is
  not open, except one it converted itself: the run's own module to recover lost work (SKILL.md § 0.5), and a module of a producer plan
  that the plan takes back ([`convert-producers-first.md`](convert-producers-first.md), "Going back").
- **Service Studio before 11.55.99, or without `convertToReactive`:** the user converts the module with Service Studio's Convert to
  Reactive command and keeps both modules open. With a Reactive module converted from this one open, the run starts from it (step 2).
  Without one: `NOT started: convert <Traditional name> to Reactive with Service Studio's Convert to Reactive command, keep both modules
  open, and start again`.
- **Several Traditional modules are open** and the request names none: `NOT started`, because the skill never asks.
