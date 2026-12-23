# Converting a producer first (SKILL.md § 1, step 2a)

A Traditional module that uses the **UI** of a **producer** that has not been converted yet (its screens, web blocks, themes or images)
converts into a module full of the converter's mock stand-ins for those elements (`convert-to-reactive.md` → "A producer that is not
converted"). Converting the producer first avoids them. The skill finds those producers in the Traditional module's own references
**before it creates anything**, and decides what to do with them before the one `convertToReactive` call.

**Only UI makes a producer one to convert.** A Reactive module references a Traditional module's server actions, entities, static
entities and structures directly, so a Traditional producer that supplies only those (a **server-side producer**) stays Traditional: it
is never converted, never asked about and never a stand-in, and the converted module keeps its reference to it. This is the rule
Service Studio's own conversion applies before it warns about producers that are not converted (a Traditional, non-extension
reference, not a platform module, whose screens, web blocks, themes or images the module uses). Each one is logged `unattended: <name> kept as a Traditional producer — the module
uses none of its UI`, so § 9 lists it under "Decisions taken for you".

## When this step runs

All of these hold, else the step is skipped and step 2b runs on its own (unattended, producers become stand-ins):

1. Step 2b is going to convert (SKILL.md § 1 step 2: a request to convert, or no Reactive module is open for it). It never runs when
   the user asked to finish a conversion that already exists.
2. **The skill can find and open producers**: `runQuery`, `searchApps` and `openModule` are among the Service Studio tools (Service
   Studio 11.55.99 has them). One missing: skip, no message. When the skipped step would have converted a producer (the user's words
   included the producers or left the decision to the skill, below), say in § 9 that the stand-ins stay because Service Studio could
   not open the producers.
3. The module is a Traditional module the skill converts itself, not a system module.
4. **No run is active.** For the first module of a request that holds. For a later module of a plan, the previous module's run has
   ended (§ 9, "Last step" in [`wrap-up.md`](wrap-up.md): `run_control end-run`), because the Stop hook blocks a turn that ends on a question while a
   run is active, and the run's rules still bind it. Finish and end that run first.

It runs **before step 3**: no `reset-run`, no new run folder, no change log of the new run, nothing new in the project. Everything it does is in Service
Studio (reads, a producer that is opened) and in the chat. A session token already held is reused.

## Finding the producers

The conversion's dialogs never reach the skill: an attended call has Service Studio show them to the user, and `unattended: true`
accepts them. So the producers are read from the Traditional module, before `convertToReactive` is called, and no conversion runs
during this step:

1. **`runQuery`** on the Traditional module: `Root { References { Name ModuleType Kind } }`. A candidate is a reference with
   `Kind: "eSpace"` and `ModuleType: "WebResponsive"` (the Model API's name for a Traditional Web module; a Reactive one is
   `CrossDevice`). `Service`, `ReactiveLibrary`, `Mobile` and `Extension` references are never candidates, and neither are the
   platform modules Service Studio never asks to convert: `(System)`, `Users`, `OutSystemsChartsWeb`, `RichWidgets`,
   `OutSystemsUIWeb`, `ECT_Provider`, `EPA_Taskbox` and `PerformanceProbe`.
2. **What the module uses of each candidate**: one read-only apply on the Traditional module (its edit session reads only, and is
   ended before the conversion) with the lambda `t2r_tools gen-producer-usage` prints. It throws one line per reference, with its
   verdict: `ui=` counts the module's uses of that producer's screens (links, buttons and destinations), web blocks (instances), themes
   (the module's or a flow's) and images; `server:` counts the actions it calls and the entities and structures it imports; the
   platform modules above are marked as never converted. A candidate with `ui=0` (`no UI used`) is a **server-side producer**, which
   stays Traditional and does not take part (log `unattended: <name> kept as a Traditional producer — the module uses none of its
   UI`). Only the candidates marked `UI used` go on to item 3.
3. **`searchApps`** with each candidate's name and `moduleType: "Traditional"`, keeping the module whose name **equals** it exactly (a
   search matches by substring: `Dependency1` also returns `Dependency12`). A candidate it does not list (`(System)`, `Users`,
   `RichWidgets` and the other platform modules, a Forge component with no source) is one the skill cannot convert: it stays a
   stand-in, as today, and does not take part. When `searchApps` fails with `ENVIRONMENT_REQUIRED` (Service Studio is logged in to
   several environments) nobody can be asked: the step is skipped, as in "When this step runs", item 2.
4. A candidate that **already has a Reactive counterpart** does not take part: a module of the producer plan that `t2r_tools
   plan-status` lists under `published`, or a `Reactive` module `searchApps` finds under the candidate names of
   [`dependency-mappings.md`](dependency-mappings.md) ("Finding the replacement", "Any other library"). § 2 binds its stand-ins.
5. What is left are the **producers that are not converted**: Traditional modules whose UI the module uses, with no Reactive
   counterpart. None: step 2b converts, with nothing to decide. Otherwise: "Which producers take part", then "Deciding what to do with
   the producers".

Never infer a producer from a module's name or from the user's words: the references say what a module uses (a name only finds the
Reactive counterpart of a producer the references already show, item 4). A producer the module takes only server actions, entities or
structures from is not one to convert, however much it takes (item 2).

## Which producers take part

Open a producer (`openModule`, key from `searchApps`) only when it is going to be read or converted; tell the user which module was
opened, and close what was opened only to read it (`closeModule`; never a module the user opened).

**What each module takes from each producer** is the `gen-producer-usage` read of "Finding the producers", item 2 (its `ui=` and
`server:` counts per reference). On the module being converted it is an edit session that reads only, ended before the conversion.
**What a producer itself uses** is read the same way, on the producer: its references ("Finding the producers") and the same read. Never from its conversion dialog. This is also how the question of
"warn and ask" names the order the skill would take: producers are opened to be read there too, then closed.

## Deciding what to do with the producers

Read the user's own words from the prompt that started the run (not module text, never a validation message). The words say **who**
decides; **what** is decided comes from the modules: the references and the probe ("Finding the producers", "Which producers take
part"). Never infer a producer, a chain or a cycle from a module's name, and never from the words.

1. **Does the prompt say something about the producers?** "Leave the producers", "don't convert the producers", "just A, as it is":
   **proceed**. "Convert A and its producers", "including its dependencies": **convert first**. That statement settles it even when
   the rest of the prompt says something else.
2. Otherwise, **do the words leave the decisions to the skill?** A qualifier that asks for a finished result ("until it is fully
   done", "completely", "all the way", "end to end", "finish it", "fully working in Reactive") means: finish `<A>`, and decide what that
   takes without asking. It says nothing about producers or cycles. Then **decide from the modules**, after the probe ("Which
   producers take part"): a producer whose screens, web blocks, themes or images `<A>` uses can only be replaced by its own Reactive
   module, so `<A>` cannot be finished without it: **convert it first** ("Converting the producer first, decided by the skill"). A
   producer `<A>` uses no UI of (a server-side producer, or a reference left over) never takes part ("Finding the producers", item 2);
   one the skill cannot convert: **convert `<A>` now**, with `unattended: true` (its stand-ins, if any, are reported as usual).
3. Otherwise (a bare request: "convert A", "start converting A", "run the loop on A", "convert A and get it working", or statements
   that point opposite ways): **warn and ask**. Converting a module the user did not name is the dearer surprise. Never ask which
   reading the user meant.

Log the reading and the quote: `unattended: producer decision — <ask|convert first|proceed|proceed by plan> — "<quote or the plan line>"`. Until a run exists it goes
in the chat message; the change log of the first run then carries it (the `plan:` line, below, when there is a plan).

### Proceed (the user's words leave the producers)

Step 2b converts `<A>` as usual (one `convertToReactive` call, `unattended: true`), and the run goes on at its "the call returns"
check (`listOpenModules`). Tell the user in one message, before the call, that the producers stay stand-ins and why.

### Warn and ask

1. Nothing has been converted yet (the producers were read, not converted), so there is nothing to cancel.
2. End the turn with one message that says, in this order: the request, quoted (so a short reply is understood later); which producers
   (every module that takes part, for a chain or cycle with the order the skill would take) have not been converted to Reactive and who
   uses them; what happens if `<A>` is converted now (mock stand-ins for their blocks and references, which then wait for their Reactive
   versions); and the two choices: **convert the producers first, then `<A>`** or **convert `<A>` now with stand-ins**. Ask which. No run is active
   (none yet, or the last one ended with `end-run`: "When this step runs", item 4), so the turn may end on this question (no Stop hook is active); the answer is the next prompt, and the step starts again from
   step 2 with it as the decision. A reply that is neither choice: ask again in one line, once; never decide for the user.
3. On "convert B first": continue as in "Converting the producer first". On "convert A now": go on from step 2b (`unattended: true`: the
   user has chosen the stand-ins).

### Converting the producer first, decided by the skill

When the decision is made (the words include the producers, leave the decision to the skill, or the user chose it when asked), before
opening the producer to run it, tell the user in one message, not a question, what the modules show: `<A>` takes `<what>` (counts from
the probe) from `<B>`, which is not converted, so `<B>` is converted first. Give the facts, never the wording of the request as the
reason. Name a cycle only when the probe shows each module takes from the other. (For a chain or cycle, name every module and the
order, as the plan line does.) Then do the next section.

## Converting the producer first

1. **Nothing to undo.** No conversion of `<A>` has started (step 2a reads before anything is converted).
2. **Plan the order.** Read what each producer uses (above), then what *its* unconverted producers use, and so on until you reach
   modules that use no unconverted producer: the chain can be as deep as it is, with no fixed limit on how many modules. Build the
   list of modules to convert from the deepest producer up, last the one the user named:
   - **A chain** (`A` uses `B`, `B` uses `C`): `C`, then `B`, then `A`.
   - **A cycle** (`A` uses `B` and `B` uses `A`, or longer: `A` uses `B` uses `C` uses `A`): one module has to be converted first with a
     stand-in for the module it takes from. Break the cycle at the module that **takes least from the other modules of the cycle**
     (weigh blocks and screens above server actions and structures, and entities least: a stand-in for a block is a visible defect).
     Ties: prefer the lower layer (no screens, a library, a core or foundation module), then the module the user did **not** name, then
     the one with fewer elements. That module goes first; the others follow along the chain that leaves each with the real Reactive module
     of the one it uses (`A`→`B`→`C`→`A` broken at `C`: `C`, `B`, `A`). Say the order and the reason in one or two lines.
3. **Record the plan.** Between this decision and step 3 of the first run no change log exists, so the plan is in the chat message:
   `plan: convert <C>, <B>, <A> (requested: <A>; decided: <ask answer|finished-result words>)`. Step 3 of the first run writes that
   line as the **third** line of its change log, after the module line and the `target:` line that step 3 fixes as the first two (the
   scripts read the module key from the first), and each next run's change log carries the same line in the same place, with
   `; done: <C>, <B>` (the Traditional names of the modules published so far) added after its closing parenthesis. A run of the plan that
   has published adds one more line to its own change log before its `end-run`: `plan-done: <Traditional name> = <Reactive module name>`
   (SKILL.md § 9, "Run record"). A plan extended in a run (step 4) is written again, whole and with the same `done:`, as a new `plan:`
   line below the others: the **last** `plan:` line of a change log is the plan. The manager reads the plan at the start of each run
   (step 2a included, from the chat message) and after a compaction (`resume-brief` prints the plan lines); a module that is `done` is
   never converted again. `missing-refs` and `plan-status` read the same lines.
4. **Run the first module of the plan** (open it with `openModule`, key from `searchApps`; the user is told which module was opened).
   From here the skill's normal run starts on it from step 2, as the Traditional module, with its own producer check (step 2a again),
   run folder and publish. The module of the run is **the plan's module**, not the one the user named: it counts as named by the
   request (step 2's "named by the request"), as if the user had asked to convert it, and it is passed to every call by its own name
   or tab (the user's own module stays open, untouched). **A module that the plan lists is decided already**: when that producer check
   finds only modules the plan lists that it converts later (stand-ins for them, which is what breaks a cycle; one already `done` is
   not found at all, "Finding the producers" item 4), step 2b converts the module as usual, the manager tells the user in one message,
   logs `proceed by plan`, and neither asks nor converts them. After the conversion, a `done` module the new
   module still holds stand-ins for is bound to its Reactive version in the references step (§ 2), by the key `t2r_tools plan-status`
   lists for it under `published` (never by name: every conversion makes a new module). A module it finds that the plan
   does not list is not asked about: the plan exists because the user's words or answer chose converting the producers first, so the module
   is added to the plan by the order rules above (planned again from step 2, deepest first), said in one message, logged
   `unattended: plan extended with <module> — <the quote the plan came from>`, and the plan line written again (step 3).
5. **Next module.** When a run ends published, the next module of the plan is converted the same way, and so on up to the one the
   user named. Each of them now finds its producers converted, except the modules converted earlier in a cycle, which hold stand-ins
   for a module the plan converts after them. `missing-refs` names those stand-ins `waitingForPlan`: the user is **not** asked to add a
   reference (its Reactive module does not exist yet), their errors stay out of the fix rounds, and the module is published with them
   (the converter's stand-ins are mock blocks, so it still compiles). A block stand-in is recognised by its producer's name; an action
   the module calls and nothing defines is put there by the manager, once the Traditional module's references show which plan module
   holds it (`missing-refs --confirmed-missing <names> --from-plan <module>`, SKILL.md § 1 step 6). They are bound once the plan is
   done: "Going back" below.
6. **A run in the plan that ends not complete** (a bound, an unresolved security risk, a publish that fails) ends the plan there: the
   next modules are not converted on top of it (they would take stand-ins for what that run still lacks), nothing is taken back
   ("Going back" runs only for a plan that finished), nothing is asked, and § 9 of that run lists the modules of the plan that were not
   converted and why, and the published modules that still hold stand-ins for them. The user restarts the plan with a new request.

## Going back to the modules that wait

A module converted before a producer it uses (a cycle, or any order the plan had to break) was published with stand-ins for that
producer. A chain never needs this (leaf first leaves nothing waiting); a cycle always does, for any number of modules: the first
module converted waits for every module of the cycle it takes from, and so may others. The plan is not finished until each is bound
to the real Reactive module of its producer.

**When:** after the run of the module the user named has published and **ended** (its report written and its `end-run` done:
§ 9, "Last step" in [`wrap-up.md`](wrap-up.md)), so no run is active and none is left unended, **only for a plan that finished** (step 6
above). A plan with no `waitingForPlan` stand-in has nothing to do here. When the user's words stop the named module at its first
publish ("What this does not change"), nothing is taken back either: § 9 lists what waits, and a later request does it.

1. `t2r_tools plan-status`. Its `backfill` lists, in the order the plan converted them, each published module that holds stand-ins
   for a module the plan has now published: the module (`module`, `key`, `traditional`), where its run folder is (`runDir`, `active`),
   each producer to take (`reactive` name and `key`, the `elements` it needs, the `standIns` that hold them and the `callers` of its
   actions) and `mergesLeft` in the module's run. `waiting` lists the stand-ins whose module the plan has not published (nothing to do
   for them). `backfill` empty: this section is done.
2. **For each entry, in that order** (the first converted first):
   1. Tell the user in one message, not a question, which module is being taken back and for which producers.
   2. `mergesLeft` is 0: **do not take it back.** Nothing could be merged, and a follow-up segment opens only on a request the user typed
      after the stop (SKILL.md § 0.5). § 9 lists the module and the producers it waits for, and the last message says that a follow-up
      request on that module completes it. With merges left, the work spends them: the rewiring and any fix it needs share what the
      run has, and its bounds stop it as they stop any run.
   3. **Continue its run**: `run_control reset-run --resume --module-key <key>` (SKILL.md § 1 step 3; the user approves it, as for
      any run). Each module's run stays in its own folder (`runDir`), so this only makes that run the current one again and continues
      it: the same change log, counters and reports, and the merges it had left. Its `runFolder` is `$R` from here on. Never
      `--new-run`, and never `reset-run` without `--resume` here: that would archive the module's run and start an empty one.
   4. **Check the hooks again**, as after any resume (SKILL.md § 1 step 4): `selftest`, then the merge probe with the path that cannot
      merge. A probe that is not blocked is the listed stop "the session lost the skill's hooks". Reuse the session token; the domain,
      the test account and the data mode the first run of the module recorded still hold (nothing is asked again).
   5. **Open the two modules the run reads**: the Reactive one with `openModule` and the `key` of the entry (the plan's own module: one
      of the two Reactive modules the skill may reopen, SKILL.md § 1; never another Reactive module of a similar name), and the
      Traditional module it was converted from (`searchApps`, exact name `traditional`), because the survey and the analysts read both.
      Tell the user which were opened. `listOpenModules` confirms them.
   6. Append `plan-backfill: <Traditional producer>` to the module's change log for each producer taken now. From then on
      `missing-refs` treats those stand-ins as ordinary ones (asked of the user when no reference can be added, parked when § 2 finds
      nothing), and `plan-status` stops listing them.
   7. **§ 2 again on that module** (the references step; the edit session is ended first, as there): `searchDependencyElements` with
      `producer` = the **key** `plan-status` gives (a conversion makes a new module every time, so the name can match several; the plan's
      is the one it names) and `textFilter` each element, then `addDependency` with those keys. Add in the same call the structures and
      static entities the stand-ins' arguments are typed with (`dependency-mappings.md`, "Rewiring a block stand-in"). The stand-in and
      the real block carry the same name; read the real signature as that page says, and rewire in the one full-lambda apply § 2 describes,
      deleting each stand-in once nothing calls it. A call to an action (`callers`) is pointed at the producer's action the same way an
      unknown action is (`dependency-mappings.md`, "How an unknown action is rewired"). Log `dependency:` and `rewired:` lines as § 2 does.
      An element the producer's Reactive module does not hold is `dependency: <element> not found (searched <module>)`, as any other.
   8. **`circularWarning`** in the `addDependency` answer is expected here: the producer's module uses this one. Log it on the
      `dependency:` line and as `unattended: <module> and <producer> reference each other (as in Traditional)`, so § 9 lists them
      under "Decisions taken for you", and go on. If the platform later
      refuses the publish because of the cycle, that is a publish failure like any other (§ 7): fix it when something in the model can,
      otherwise report it in § 9 with the two modules. Never work around it by copying the producer's elements into this module or
      leaving stand-ins that look wired.
   9. **Everything after § 2 is the normal run**: survey (§ 3), the audits of what the rewiring changed, fixes, one merge, publish, and
      the runtime test of the screens that changed, with the module's own bounds and the merges it has left. The module was complete
      before; it is not exempt now.
   10. When it has published: its report again (§ 9), then `end-run` for that module (the user approves it), then the next entry. A
       module that ends not complete here stops the going back: the next entries are listed in § 9 as waiting, as in step 6.
3. The last message names each module bound to which Reactive producer, and each that still waits and why.

A stand-in for a module the plan does not list is not part of this: it follows the references step (§ 2).

## What this does not change

- The run, its gates and its bounds are the same, per module: each module has its own run folder, its own five merges, its own audits.
  One difference: a producer converted first gets one runtime pass after its fixes and no visual parity loop (no paired capture, no
  UI-fidelity analyst): the user asked for the look of the module they named, and its run reaches the producer's screens and blocks
  ([`runtime-pass.md`](runtime-pass.md) → "Producer modules").
- "Stop after the first publish" in the user's words applies to the module they named: a producer converted first is published once
  (its first publish ends **its** run), and the stop is the named module's. Going back publishes a module a second time, so it does
  not run under that stop.
- "Going back" adds no gate and no bound: a module taken back is a run of its own module with its own audits, its merges left and its
  publish, and it never asks the user for a reference (the producer's Reactive module is the plan's own).
- A consumer with no unconverted producer, or a Service Studio without the tools of "When this step runs", goes straight to step 2b.
