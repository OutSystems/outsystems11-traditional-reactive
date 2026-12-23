#!/usr/bin/env python3
"""PreToolUse gate for omlMerge. Exit 2 blocks the merge and the message is shown to the model.

Fails closed: any error, missing file or unexpected shape blocks the merge. It acts only on an active run (run_scope.py): with no run folder,
after `run_control end-run` or in another session's run, the merge passes. A merge or publish (omlPublish) of a module other than the
active run's is blocked: the run's hooks neither log nor audit it (switch the run with `reset-run --module-key`). A publish of the run's
own module needs one thing (publish_gate): a getDataExposure read made after the last merge.

What this gate is and is not: it checks files. It does not see the module. The Security verdict it reads was saved by the
capture_return hook from the analyst's own return, so the manager did not type it; that proves who produced the text,
not that the analyst read the module (auditedUnits is the analyst's own claim). The hook-owned files below are protected
from Write, Edit and the obvious Bash routes by file_guard.py; a deliberate write through an interpreter that does not name
the path literally is not stopped, and neither is a user who deletes the folders by hand.

State, in the module's folder t2r-runs/<module>/ (run_paths.py):
  state/gate-passes.log   OUTSIDE the run folder, so deleting or archiving the run folder does not reset the merge cap.
                               This gate appends "<n> <unix time>" on every allow that counts as a new merge. Only
                               `run_control reset-run --new-run` (a user-approved command) clears it.
run/ (hook-written):
  merges.log          one line per omlMerge call: "<time>\tapplies=<k>\tmerged=<true|false|unknown>" (run_log.py)
  last-apply          touched by run_log.py after every applyModelApiCode call that saved a snapshot
  applies/<n>.json    the n-th applyModelApiCode tool_input (run_log.py)
  security-<k>.json   the Security analyst's return, saved by capture_return.py with "capturedBy": "hook"
  returns/            every t2r-* analyst return (capture_return.py)
run/ (manager-written, ledger.json only through `t2r_tools ledger` / `add-key`):
  ledger.json         {"history": [[defect key, ...], ...]}      (a "fastPathed" field, if present, is ignored). A dict entry
                      {"segment": k, ...} is the marker `reset-run --resume --follow-up` writes, for the report only: the progress
                      bounds read the list entries after the first <merges spent before> of segments.log (one entry per merge).
                      A "harness:" key never counts when the newest runtime-check.json lists it as harness; otherwise it is a defect.
  state/segments.log  "<merges spent before> <unix time>" per follow-up (reset-run --follow-up): each one opens a new segment
  state/stops.log     "<unix time> cap|progress" each time this gate refused a merge for a loop bound (a follow-up needs a
                      prompt the user typed after the stop)
  units.json          {"units": ["Name", ...]}: every screen, block and action, saved once before the first merge

Rules:
  - merge number n: the cap is 5 per segment (the run, then each follow-up) and LIFETIME_MERGES in all; n counts
    max(non-refused lines of merges.log, lines of gate-passes.log). A repeat call
    of a merge that was allowed but not confirmed (merged=false, busy, denied) with no applyModelApiCode since the previous
    allow is a retry: it needs no new Security call and does not count again.
  - the gate reads only the newest security-<k>.json that carries "capturedBy": "hook"; it must not be older than
    the last apply that changed a unit (last_unit_change: a fast-path apply does not count), role "security", findings with severities in error|security|best-practice|warning, none of them error or
    security, auditedUnits covering the changed units, and reviewedApplies listing every wide apply that needs a review (below).
  - changed units are derived from applies/ (window: applies since the last confirmed merge; an apply that saved nothing is
    not logged, see run_log.py). An apply that fastpath() clears touches nothing. Any other apply is wide unless
    classify_apply() finds it precise: every unit is reached by <module>.<Collection>.Named("<literal>") (a screen or block may
    be reached through its flow, <module>.MobileFlows.Named("<Flow>").Nodes.OfType<IMobileScreen|IMobileBlock>().Named("<literal>")),
    and the code neither uses the module parameter in any other way (a walk over a collection, an alias), nor leaves the named
    unit (.GetESpace(), .Flow, .Parent), nor uses what a node points at beyond comparing it (n.Action.Name == "X"). Loops and ToList over the
    nodes of a named unit are allowed, and so is reading a basic-type handle as a value (p.DataType = <module>.TextType, TYPE_READ_FMT). A precise apply touches the units whose names appear as string literals (comments do not
    count). `t2r_tools changed-units` prints this verdict and the reason an apply is wide.
  - one audit scope for every merge: the units the applies since the last merge changed. A precise apply needs its units, a wide apply the
    units it names in string literals plus a review of its lambda (its number in the return's reviewedApplies). There is no module-wide
    audit. An apply that only edits widgets and names nothing on the deny lists (t2r_tools.inert_ui), only sets CSS
    (t2r_tools.css_only), or only moves nodes and widgets on the canvas (t2r_tools.layout_only), changes no unit.
  - history: one entry per completed merge, always; the no-shrink and reappearance rules skip an empty latest entry, compare key
    sets (an iteration that closed any key made progress, whatever it added) and read only the current segment. A runtime key
    (runtime-check.json signatureHistory) reappears only when it fails on an assertion it failed on before.
  - t2r-ui and logic analyst and t2r-solver returns in returns/ block on a security-severity finding (the newest return of each
    type, newer than the previous merge) or when unparsed; re-run that analyst after fixing the finding. Returns of the
    Security analyst in returns/ (including T2R-PHASE: precheck calls) never count here.
  - an `error` finding of a UI or Logic analyst (error_findings, which `t2r_tools open-findings` lists too) blocks until it is fixed
    (an apply after the analyst was launched that changes the unit, plus a `fixed:` or `left:` line), contested (`contested: <unit> —
    <evidence>`), or parked for the user (`needs-user: <unit> — <the decision and the options>`; never a security finding, never
    while its needsTraditional question is unanswered).
  - the two static checks over the Reactive dumps (static_gate): merge 1, and any merge whose applies changed a unit, needs
    `t2r_tools selector-check` and `t2r_tools script-risks` run after the last apply that changed a unit (static-checks.json, which
    only those commands write, over current dumps).
  - a refusal the manager can still answer (an audit, a finding, a read, a ledger entry) starts "<tool> blocked: [work left] ";
    keep_going.gate_stuck never takes it for a stuck gate.
"""
import json, os, re, sys, time
from pathlib import Path

MAX_MERGES = 5            # per segment: the run, and each follow-up the user asked for (run_control reset-run --resume --follow-up)
LIFETIME_MERGES = 25      # per module, across segments: past it only a user-typed `reset-run --new-run` continues
SEGMENTS = "segments.log"
FOLLOW_UP = ("When the user has typed a request for more work since the stop, `run_control reset-run --resume --follow-up --module-key <key>` "
             "opens a new segment for it; never ask the user for `--new-run` below the lifetime ceiling")
AUTO_NEXT = ("If this segment closed a key, open the next one yourself with `run_control reset-run --resume --follow-up --auto --module-key <key>` "
             "(pre-approved, no prompt needed) and go on")
SEVERITIES = {"error", "security", "best-practice", "warning", "hardening"}   # hardening never blocks (BLOCKING below)
BLOCKING = {"error", "security"}
GATED_TYPES = {"t2r-ui-analyst", "t2r-ui-fidelity-analyst", "t2r-logic-analyst", "t2r-solver"}
ERROR_OWNERS = {"t2r-ui-analyst", "t2r-ui-fidelity-analyst", "t2r-logic-analyst"}   # their `error` findings are fixed or contested before a merge
PAIR_FMT = r'\b{p}\s*\.\s*([A-Za-z_]\w*)\s*\.\s*Named\s*\(\s*@?"([^"\\\n]*)"\s*\)'
NAMED_CALL = re.compile(r"\.\s*Named\s*\(")
# One parameter, optionally typed: `eSpace =>`, `(eSpace) =>`, `(IESpace eSpace) =>`. A comma in the header (two parameters) matches nothing.
LAMBDA_PARAM = re.compile(r"(?:\(\s*(?:[\w.<>\[\]?]+\s+)?([A-Za-z_]\w*)\s*\)|\b([A-Za-z_]\w*))\s*$")
# The collections whose members are the units of units.json. Anything else reached by name (Roles, Entities, Structures, SiteProperties,
# References, Themes, flows) is not a unit and makes the apply wide.
UNIT_COLLECTIONS = {"ServerActions", "ClientActions", "Screens", "Blocks", "WebBlocks", "WebScreens", "Actions", "Scripts"}
# On a Reactive module `eSpace.Screens` / `eSpace.Blocks` do not compile: a screen or block is reached through its flow,
# `eSpace.MobileFlows.Named("<Flow>").Nodes.OfType<IMobileScreen>().Named("<Unit>")`. That route names one unit, so it is read as
# `eSpace.Screens.Named("<Unit>")` (IMobileBlock: `.Blocks`). Any other use of MobileFlows stays wide.
FLOW_ROUTE = re.compile(r'\.\s*MobileFlows\s*\.\s*Named\s*\(\s*@?"[^"\\\n]*"\s*\)\s*\.\s*Nodes\s*\.\s*OfType\s*<\s*(?:[A-Za-z_][\w.]*\.)?'
                        r'(IMobileScreen|IMobileBlock)\s*>\s*\(\s*\)\s*(?=\.\s*Named\s*\()')
# The module's basic-type handles (eSpace.TextType, eSpace.BooleanType, ...) are read-only values a lambda passes as a DataType. Read as a
# value they change nothing, so they do not make an apply wide. Anything after them (a member access, a call, an assignment) still does.
TYPE_READ_FMT = (r"\b{p}\s*\.\s*(?:Text|Boolean|Integer|LongInteger|Decimal|Currency|Date|Time|DateTime|BinaryData|Email|PhoneNumber)Type\b"
                 r"(?!\s*(?:\.|\(|\[|\?|=(?!=)|\+=|-=|\|=|&=))")
# Ways a lambda can leave the named unit: through the parent flow, the module or the global Services API.
ESCAPE = re.compile(r"\.\s*(?:GetESpace|Flow|ParentFlow|Parent|Owner)\b|\bServices\b")
# Reflection, delegates and unicode escapes hide what a lambda reaches from a text scan.
OPAQUE = re.compile(r"\b(?:GetType|GetProperty|GetProperties|GetMethod|GetMethods|GetField|GetFields|GetMember|GetMembers|Invoke|DynamicInvoke|"
                    r"Activator|Assembly|typeof|nameof|delegate)\b|\b(?:Action|Func)\s*<|\\[uU][0-9A-Fa-f]{4}")
# What a node points at (the action it calls, the block it instantiates, the screen it goes to, the module it belongs to) is another unit
# or the module. The only uses that stay local are the ones in NODE_HANDLE_READS, right after the property: a comparison, a name test, or
# setting where the node points. Every other use (an alias, a call, an indexer, a cast, a compound assignment, a projection) counts as
# every unit. The property list is a guess at the Model API's navigation properties, kept wide on purpose.
NODE_HANDLE = re.compile(r"\.\s*(?:Action|SourceBlock|Destination|Signature|Callee|Screen|Block|Definition|Target|Reference|Entity|"
                         r"ESpace|Root|Container|ParentScreen|ParentBlock)\b")
NODE_TAIL = re.compile(NODE_HANDLE.pattern + r"\s*$")
# `.Named("x")` on a collection that lives inside a unit (its variables, parameters, screen actions, widgets) stays in that unit: the
# unit itself was reached by a literal, and every way out of it (ESCAPE, NODE_HANDLE) is checked on its own. So these calls do not
# count against the "every .Named( is <module>.<Collection>.Named" rule, unless they hang off a node handle (n.Action.InputParameters).
CHILD_NAMED = re.compile(r'\.\s*(?:LocalVariables|InputParameters|OutputParameters|ScreenActions|DataActions|Aggregates|Events|'
                         r'Variables|Widgets)\s*\.\s*Named\s*\(\s*@?"[^"\\\n]*"\s*\)')
PARAM_KEY = re.compile(r'\s*\.\s*(?:InputParameters|OutputParameters)\s*\.\s*Named\s*\(\s*""\s*\)(?!\s*\.)')
NODE_HANDLE_READS = [
    re.compile(r"(?:==|!=)"),
    re.compile(r"is\s+(?:not\s+)?null\b"),
    re.compile(r"\.\s*Name\s*(?:==|!=)"),
    re.compile(r"\.\s*Name\s*\.\s*(?:Contains|StartsWith|EndsWith|Equals)\s*\("),
    re.compile(r'\.\s*(?:InputParameters|OutputParameters)\s*\.\s*Named\s*\(\s*""\s*\)(?!\s*\.)'),
    re.compile(r"=(?!=)"),
]


PROBE = "probe-does-not-exist.oml"


def is_probe(evt):
    """The SKILL.md section 1 probe: a merge naming probe-does-not-exist.oml. It is blocked whatever the run's state, before any
    count, so the probe proves the hook runs (at startup, before the first real merge, after a session change) and never spends
    a gate pass."""
    ti = evt.get("tool_input") if isinstance(evt.get("tool_input"), dict) else {}
    for holder in (ti, ti.get("input") if isinstance(ti.get("input"), dict) else {}):
        p = holder.get("mutatedOmlPath")
        if isinstance(p, str) and p.replace("\\", "/").rstrip().lower().endswith(PROBE):
            return True
    return False


PRODUCER_MERGES = 5   # merges of one producer module within one run


def producer_gate(run, evt, tool):
    """A merge or publish of a module other than the run's: a producer fix the runtime pass found (a script, a block, an action the
    run's module consumes). Its applies are logged by run_log under <run>/producers/<module>/ while the run is active. A publish
    follows its merge. A merge is let through when every apply since that module's last merge is fast path (style, CSS, inert UI)
    or a hook-saved Security return newer than the last of them has no open error or security finding; at most PRODUCER_MERGES per
    module and run. It never spends the run's own merges."""
    from run_scope import event_module
    import run_log
    if tool.endswith("__omlPublish"):
        sys.exit(0)
    name = event_module(evt)
    d = run_log.producer_dir(run, name)
    applies, mlines = d / "applies", log_lines(d / "merges.log")
    if sum(1 for l in mlines if "merged=true" in l) >= PRODUCER_MERGES:
        block(f"{name} has been merged {PRODUCER_MERGES} times in this run as a producer fix; report what is left in section 9")
    seen = applies_seen(mlines)
    window = sorted(int(p.stem) for p in applies.glob("*.json") if int(p.stem) > seen) if applies.is_dir() else []
    if not window:
        block(f"no apply of {name} is logged in this run since its last merge: apply the producer fix with applyModelApiCode "
              f"(eSpaceName {name!r}) in this session, then merge", work=True)
    from t2r_tools import fastpath, covers, _scan
    owed = [k for k in window if classify_file(applies / f"{k}.json", [], fastpath, _scan, covers)[0] != "fastpath"]
    if not owed:
        sys.exit(0)
    last = max(mtime(applies / f"{k}.json") for k in owed)
    best = newest_security(run)
    if best is not None and name.lower() not in json.dumps(best[2]).lower():
        best = None   # the newest return is about the run's own module, not this producer
    if best is None or best[0] <= last:
        block(f"the producer fix to {name} (applies {', '.join(map(str, owed))} in <run>/producers/{d.name}/applies/) changes more "
              "than styling: dispatch t2r-security-analyst on those lambdas and the units they touch (the Traditional counterpart "
              f"too), then merge once its return (naming {name} in auditedUnits or its findings) is saved with no open error or security finding",
              work=True)
    if isinstance(best[2].get("findings"), list):
        check_findings(best[1].name, [f for f in best[2]["findings"] if isinstance(f, dict)])
    sys.exit(0)


VERB = "omlMerge"   # the tool the message names: _main sets "omlPublish" for a publish
# A refusal the manager can still answer (an audit to run, a finding to fix or answer, a read to make) carries this marker right after
# "<tool> blocked: ". keep_going.gate_stuck never counts a marked refusal as a stuck gate: it is work, not a stop. Loop bounds, a wrong
# module or session, a broken run folder and the gate's own errors carry no marker.
WORK_LEFT = "[work left]"


def block(msg, work=False):
    print(f"{VERB} blocked: {WORK_LEFT + ' ' if work else ''}{msg}", file=sys.stderr)
    sys.exit(2)


def load(p, kind):
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        block(f"cannot read {p.name} ({e})")
    if not isinstance(v, kind):
        block(f"{p.name} is not a JSON {kind.__name__}")
    return v


def strings(v):
    """Every string inside a tool_input, whatever its field names are."""
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)


def log_lines(p):
    return [l for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def applies_seen(lines):
    if lines and "applies=" in lines[-1]:
        return int(re.search(r"applies=(\d+)", lines[-1]).group(1))
    return 0


def logged(log, tag, unit):
    """True when the change log holds a line `<tag>: <unit>` for exactly this unit: the tag starts a word and the unit name ends one,
    so `fixed: item_edit` is no entry for `Item` and `unfixed: item` is none for `fixed: item`. A finding with no unit name is
    answered by any `<tag>:` line (nothing names it)."""
    u, log = str(unit or "").strip().lower(), str(log).lower()
    name = re.escape(u) + r"(?!\w)" if u else ""
    return re.search(rf"(?<!\w){re.escape(tag.lower())}:[ \t]*{name}", log) is not None


def mtime(p):
    return p.stat().st_mtime if p.exists() else 0.0


def flow_route(text):
    """The apply text with each FLOW_ROUTE reach rewritten to the unit collection it stands for."""
    return FLOW_ROUTE.sub(lambda m: ".Screens" if m.group(1) == "IMobileScreen" else ".Blocks", text)


def literal_units(vals, units, scan):
    """The units of units.json whose exact name is a string literal of the apply: what a wide apply is known to name."""
    lits = scan(flow_route("\n".join(vals)))[1]
    lits = set(lits.split("\n") if isinstance(lits, str) else lits)  # t2r_tools._scan joins the literals with newlines
    return {u for u in units if u in lits}


def prior_texts(applies, k=None):
    """The text of every logged apply numbered below k (all of them when k is None), for the css-only history check
    (t2r_tools.replace_danger). A record that cannot be read is skipped here; the gate's own load() blocks on it elsewhere."""
    out = []
    try:
        files = [p for p in Path(applies).glob("*.json") if p.stem.isdigit() and (k is None or int(p.stem) < int(k))]
    except OSError:
        return out
    for p in sorted(files, key=lambda p: int(p.stem)):
        try:
            key = (str(p), p.stat().st_mtime)
            if key not in _PRIOR:
                _PRIOR[key] = "\n".join(strings(json.loads(p.read_text(encoding="utf-8"))))
            out.append(_PRIOR[key])
        except (OSError, ValueError):
            continue
    return out


_PRIOR = {}


def prior_of(f):
    """prior_texts for the apply record at path f."""
    f = Path(f)
    return prior_texts(f.parent, int(f.stem)) if f.stem.isdigit() else prior_texts(f.parent)


PLAIN_VALUE = re.compile(r"[\w .:\-]{0,200}")   # a module name, key or namespace: no quote, brace, parenthesis or semicolon


_CLASSIFIED = {}


def classify_file(f, units, fastpath, scan, covers, vals=None):
    """classify_apply of the apply record at path f, computed once per process for each (path, mtime, size, units): the findings
    checks ask about the same applies for every finding, and classifying an apply also reads every earlier apply (prior_of), so
    without this one check costs findings x applies^2. vals: the record's strings when the caller has already read it. A record
    that cannot be read blocks (load); the result is a copy, so a caller cannot change the cached one."""
    f = Path(f)
    st = f.stat()
    key = (str(f), st.st_mtime_ns, st.st_size, tuple(units), id(fastpath), id(scan), id(covers))
    hit = _CLASSIFIED.get(key)
    if hit is None:
        hit = classify_apply(list(strings(load(f, dict))) if vals is None else vals, units, fastpath, scan, covers, prior_of(f))
        _CLASSIFIED[key] = hit
    return hit[0], set(hit[1]), list(hit[2])


def classify_apply(vals, units, fastpath, scan, covers, prior=()):
    """What one apply touches: ("fastpath", set(), []), ("precise", the named units, []) or ("wide", every unit, the reasons).

    A lambda is precise when every unit it reaches is reached by `<module>.<UnitCollection>.Named("<literal>")` (or by the
    FLOW_ROUTE form of it), and nothing in it
    can reach another unit: no other use of the module parameter (a walk over `<module>.Screens`, an alias `var e = eSpace`), no way
    out through `.GetESpace()` / `.Flow` / `.Parent` / `Services`, no reflection or delegate, and no use of what a node points at
    (`n.Action`) beyond comparing it. Loops and `.ToList()` over the nodes of a named unit are fine: they cannot leave it. The
    units a precise apply touches are the literals of those `Named` calls and nothing else. This reads text, not the model: it
    narrows the audit, and the final audit is the backstop for everything the text cannot show."""
    text = "\n".join(vals)
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import t2r_tools
    except ImportError:
        t2r_tools = None
    try:   # the generated delete of the converter's unused private leftovers, character for character (converter_leftovers.parse)
        import converter_leftovers
        # The gate passes every string of the apply record (eSpaceName, code, imports), the apply guard only the code: exactly one of
        # them is the generated apply, and every other one is a plain value (a module name, a namespace) that cannot carry code.
        gen = [v for v in vals if (converter_leftovers.parse(v) or {}).get("mode") == "apply"]
        if len(gen) == 1 and sum(1 for v in vals if v == gen[0]) == 1 and all(v == gen[0] or PLAIN_VALUE.fullmatch(v) for v in vals):
            return "fastpath", set(), ["converter leftovers"]
    except ImportError:
        pass
    try:   # the generated style-only block (style_block.build), character for character; its CSS is checked like any theme CSS
        import style_block
        gen = [v for v in vals if style_block.parse(v)]
        if t2r_tools is not None and len(gen) == 1 and sum(1 for v in vals if v == gen[0]) == 1 \
                and all(v == gen[0] or PLAIN_VALUE.fullmatch(v) for v in vals):
            css = style_block.parse(gen[0])["css"]
            if not t2r_tools.css_danger(css) and not t2r_tools.hides_code(css):
                return "fastpath", set(), ["css-only style block"]
    except ImportError:
        pass
    # No fast path for text that loads or runs something from CSS (an external url(), @import, expression(), a script URL, ...), read as
    # the string the literals add up to (`"@imp" + "ort ..."`) and as an expression of quoted pieces, nor for code the scan may misread
    # (a raw string literal, a \u escape or a non-ASCII character in a name), nor for a way out of the module (GetESpace, Services):
    # those are scoped as usual.
    closed = (t2r_tools is None or t2r_tools.hides_code(text) or bool(t2r_tools.dangerous_strings(text))
              or bool(re.search(r"\.\s*GetESpace\b|\bServices\b", scan(text)[0])))
    if not closed and fastpath(text)["fastPath"]:
        return "fastpath", set(), ["fast-path whitelist"]
    if not closed and t2r_tools.inert_ui(text):   # a widget-only edit that names nothing on the deny lists changes no unit the audit reads
        return "fastpath", set(), ["inert-ui"]
    # only CSS / style text, nothing it loads or runs (SKILL.md, "Edits that change no unit"); a Replace that would turn text earlier
    # applies wrote (`prior`) into something that loads or runs is not css-only (t2r_tools.replace_danger)
    if not closed and t2r_tools.css_only(text) and not t2r_tools.replace_danger(text, prior):
        return "fastpath", set(), ["css-only"]
    if not closed and t2r_tools.layout_only(text):   # only positions on the canvas (SKILL.md, "Edits that change no unit")
        return "fastpath", set(), ["layout-only"]
    text = flow_route(text)
    nostr, lits, interp = scan(text)
    kept = scan(text, True)[0]
    reasons = []
    if interp:
        reasons.append('an interpolated string ($"...") can build a unit name')
    if '"""' in text:
        reasons.append("a raw string literal can hide code from the scan")
    named = len(NAMED_CALL.findall(nostr))
    arrow = nostr.find("=>")
    head = LAMBDA_PARAM.search(nostr[max(0, arrow - 200):arrow]) if arrow > 0 else None
    if not head:
        reasons.append("no single-parameter `module => { ... }` lambda header found")
        rest, param = nostr, "eSpace"
    else:
        param = head.group(1) or head.group(2)
        rest = nostr[arrow + 2:]
    p = re.escape(param)
    pairs = re.findall(PAIR_FMT.format(p=p), kept[kept.find("=>") + 2:] if "=>" in kept else kept)
    named -= sum(1 for m in NODE_HANDLE.finditer(rest) if PARAM_KEY.match(rest[m.end():]))   # n.Action.InputParameters.Named("") is a read
    named -= sum(1 for m in CHILD_NAMED.finditer(rest) if not NODE_TAIL.search(rest[:m.start()]))   # info.LocalVariables.Named("x")
    if len(pairs) != named:
        reasons.append(".Named( is called on something other than `<module>.<Collection>` with a plain string literal")
    other = sorted({c for c, _ in pairs} - UNIT_COLLECTIONS)
    if other:
        reasons.append(f"reaches `{other[0]}`, which is not a unit collection (units: {', '.join(sorted(UNIT_COLLECTIONS))})")
    rest = re.sub(rf"\b{p}\s*\.\s*[A-Za-z_]\w*\s*\.\s*Named\s*\(\s*\"\"\s*\)", " ", rest)
    rest = re.sub(TYPE_READ_FMT.format(p=p), " ", rest)   # eSpace.TextType as a value (a parameter's DataType) changes nothing
    if re.search(rf"\b{p}\b", rest):
        reasons.append(f"uses `{param}` other than as `{param}.<Collection>.Named(\"<Unit>\")` (walks or aliases a whole collection)")
    if ESCAPE.search(rest):
        reasons.append(f"leaves the named unit through `{ESCAPE.search(rest).group(0).strip()}`")
    if OPAQUE.search(nostr):
        reasons.append(f"uses `{OPAQUE.search(nostr).group(0)}` (reflection, a delegate or a unicode escape hides what the code reaches)")
    for m in NODE_HANDLE.finditer(rest):
        tail = rest[m.end():].lstrip()
        if not any(rx.match(tail) for rx in NODE_HANDLE_READS):
            reasons.append(f"uses `{m.group(0).strip()}` other than to compare it or to set where it points (an alias or a call on it could change another unit)")
            break
    names = [lit for _, lit in pairs if _ in UNIT_COLLECTIONS]
    hit = {u for u in units if covers(names, u)}
    if not reasons and not hit:
        reasons.append("names no unit of units.json")
    return ("wide", set(units), reasons) if reasons else ("precise", hit, [])


def derive_changed(applies, window, units, fastpath, scan, covers):
    """(changed units, applies that are not fast-path, wide applies whose lambda the Security return must have reviewed). A wide
    apply touches the units it names in string literals, and its number goes on the review list: the Security call reads its lambda and
    lists the number in `reviewedApplies` (a wide apply can change what no unit dump shows: a script, a role, a resource)."""
    changed, rejected, review = set(), [], []
    for k in window:
        vals = list(strings(load(applies / f"{k}.json", dict)))
        kind, touched, _ = classify_file(applies / f"{k}.json", units, fastpath, scan, covers, vals)
        if kind == "fastpath":
            continue
        rejected.append(k)
        if kind == "wide":
            review.append(k)
            changed |= literal_units(vals, units, scan)
        else:
            changed |= touched
    return changed, rejected, review


def audit_owed(run, applies, window, units, fastpath, scan, covers):
    """The one answer to "what does a merge after the applies of `window` still need audited", for the gate and for changed-units /
    next-audit alike, so they never disagree: (changed, rejected, review, open units, open review). changed, rejected and review are
    derive_changed's. An open unit is a changed unit that no hook-saved Security return newer than its last change covers clean
    (clean_after); an open review is a wide apply that no Security return newer than it lists in reviewedApplies (reviewed_after)."""
    changed, rejected, review = derive_changed(applies, window, units, fastpath, scan, covers)
    last = last_changes(applies, window, units, fastpath, scan, covers)
    open_units = sorted(u for u in changed if not clean_after(run, u, last.get(u, 0.0), covers))
    done = reviewed_after(run, applies, review)
    return changed, rejected, review, open_units, [k for k in review if k not in done]


def last_changes(applies, window, units, fastpath, scan, covers):
    """{unit: time of the last apply of `window` that changed it}, by the rule derive_changed applies (a wide
    apply touches the units it names in literals; a fast-path apply touches none)."""
    last = {}
    for k in window:
        p = applies / f"{k}.json"
        vals = list(strings(load(p, dict)))
        kind, touched, _ = classify_file(p, units, fastpath, scan, covers, vals)
        if kind == "fastpath":
            continue
        for u in (literal_units(vals, units, scan) if kind == "wide" else touched):
            last[u] = max(last.get(u, 0.0), mtime(p))
    return last


def last_unit_change(run):
    """The time of the newest logged apply that is not fast-path (classify_apply), 0.0 when there is none: what a Security return
    must be newer than. A fast-path apply (whitelist, inert-ui, css-only, layout-only) changes no unit, so it does not make an audit stale. Fails
    closed: when applies/ or units.json cannot be read, or last-apply is newer than every apply record (run_log.py writes the record
    first), the time of last-apply (every apply counts)."""
    fallback = mtime(run / "last-apply")
    try:
        from t2r_tools import fastpath, covers, _scan
        units = json.loads((run / "units.json").read_text(encoding="utf-8")).get("units")
        files = sorted((run / "applies").glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not isinstance(units, list) or not files or fallback > files[0].stat().st_mtime + 0.02:
            return fallback
        for i, p in enumerate(files):
            v = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(v, dict):
                return fallback
            if classify_file(p, units, fastpath, _scan, covers, list(strings(v)))[0] != "fastpath":
                return max(p.stat().st_mtime, fallback) if i == 0 else p.stat().st_mtime
        return 0.0
    except Exception:
        return fallback


def fastpath_note(applies, window, units, fastpath, scan, covers):
    """One line naming the applies of `window` that change no unit and why (css-only, inert-ui, layout-only, fast-path whitelist), or ""."""
    by = {}
    for k in window:
        kind, _, why = classify_file(applies / f"{k}.json", units, fastpath, scan, covers)
        if kind == "fastpath":
            by.setdefault(why[0] if why else "fast-path", []).append(k)
    return "; ".join(f"applies {ks} change no unit ({w}): no audit for them" for w, ks in sorted(by.items()))


def reviewed(sec):
    """The apply numbers a Security return says it reviewed (`reviewedApplies`), as ints; None when the field is malformed."""
    v = sec.get("reviewedApplies", [])
    if not isinstance(v, list):
        return None
    got = set()
    for x in v:
        if isinstance(x, bool):
            return None
        if isinstance(x, int):
            got.add(x)
        elif isinstance(x, str) and x.strip().isdigit():
            got.add(int(x.strip()))
        else:
            return None
    return got


def check_findings(name, findings):
    for f in findings:
        sev = f.get("severity")
        if not isinstance(sev, str) or sev.lower() not in SEVERITIES:
            block(f"{name}: finding on {f.get('unit')!r} has severity {sev!r}; allowed: error, security, best-practice, warning, hardening. "
                  "Re-run the Security analyst on those units", work=True)
    bad = [f for f in findings if f["severity"].lower() in BLOCKING]
    if bad:
        block(f"{len(bad)} open error/security finding(s) in {name}, e.g. {bad[0].get('unit')}: {bad[0].get('defect')}", work=True)


def clean_after(run, unit, since, covers):
    """Whether a hook-saved merge-phase Security return saved after `since` (an epoch time) covers `unit` and has no security or
    error finding on it: the evidence that the unit, as it stands since its last change, was read and is clean."""
    for p in run.glob("security-*.json"):
        if not WHOLE_NAME.fullmatch(p.name) or p.stat().st_mtime <= since:
            continue
        try:
            v = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not (isinstance(v, dict) and v.get("capturedBy") == "hook" and v.get("role") == "security" and not v.get("unparsed")):
            continue
        audited, fs = v.get("auditedUnits"), v.get("findings")
        if not (isinstance(audited, list) and covers(audited, unit) and isinstance(fs, list)):
            continue
        if not any(isinstance(x, dict) and x.get("unit") == unit and str(x.get("severity", "")).lower() in BLOCKING for x in fs):
            return True
    return False


def applied_since(run, unit, since, units, fastpath, scan, covers):
    """Whether an apply made after `since` changed `unit` (a precise apply naming it, or a wide one). Each apply is classified once
    per process (classify_file), however many findings ask."""
    applies = run / "applies"
    for f in applies.glob("*.json") if applies.is_dir() else []:
        if f.stat().st_mtime <= since:
            continue
        kind, hit, _ = classify_file(f, units, fastpath, scan, covers)
        if kind == "wide" or (kind == "precise" and unit in hit):
            return True
    return False


def fastpath_applied_since(run, unit, since, units, fastpath, scan, covers):
    """Whether a fast-path apply (CSS, widget properties: no unit the Security audit reads) made after `since` names `unit` in a
    string. Such an apply changes how the unit looks, which is what a UI-fidelity finding asks for; it still needs no audit."""
    applies = run / "applies"
    needle = f'"{unit}"'
    for f in applies.glob("*.json") if applies.is_dir() else []:
        if f.stat().st_mtime <= since:
            continue
        kind, _, _ = classify_file(f, units, fastpath, scan, covers)
        if kind == "fastpath" and any(needle in s or s == unit for s in strings(load(f, dict))):
            return True
    return False


def cleared_by_audit(run, unit, since, units, fastpath, scan, covers):
    """Whether a security finding another analyst raised on `unit` (judged against the state at `since`: when that analyst was
    launched, else when its return was saved) is fixed and re-audited: an apply after `since` changed the unit (a precise apply
    naming it, or a wide one), and a hook-saved Security return newer than the last such apply covers the unit with no error or
    security finding on it. That return is the evidence the fix holds; the analyst that raised the finding is not run again just to
    say so. An apply made while the analyst ran counts: the analyst read the dumps from before it."""
    applies, last = run / "applies", None
    for f in applies.glob("*.json") if applies.is_dir() else []:
        t = f.stat().st_mtime
        if t <= since:
            continue
        kind, hit, _ = classify_file(f, units, fastpath, scan, covers)
        if kind == "wide" or (kind == "precise" and unit in hit):
            last = t if last is None else max(last, t)
    if last is None:
        return False
    return clean_after(run, unit, last, covers)


ANALYST_TYPE = re.compile(r"^(t2r-(?:ui-fidelity|ui|logic)-analyst|t2r-solver)\b")


def return_type(p, v):
    """The agent type of a saved return: its agentType (or the file name), without a plugin prefix, cut to the analyst's name."""
    typ = (v.get("agentType") if isinstance(v.get("agentType"), str) else p.stem).rsplit(":", 1)[-1]
    m = ANALYST_TYPE.match(typ)
    return m.group(1) if m else typ


def newest_gated(run, prev_merge, strict=True):
    """({(agent type, shard): (mtime, path, return)}, [returns that cannot be read]): the newest return of each UI and Logic
    analyst and solver saved after prev_merge, per shard when the analyst ran as shards (T2R-SHARD), so a finding in one shard is not
    hidden by a later shard's clean return; an older return of the same analyst and shard is superseded. strict (the gate): a return
    of any agent that cannot be read blocks. Not strict (open-findings): it is listed instead."""
    rd = run / "returns"
    newest, unreadable = {}, []
    for p in rd.glob("*.json") if rd.is_dir() else []:
        if p.name.startswith(".") or p.name.startswith("launch-"):
            continue
        if strict:
            v = load(p, dict)
        else:
            try:
                v = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                v = None
            if not isinstance(v, dict):
                unreadable.append(p.name)
                continue
        typ = return_type(p, v)
        t = p.stat().st_mtime
        key = (typ, v.get("shard") if isinstance(v.get("shard"), str) else None)
        if typ in GATED_TYPES and t > prev_merge and (key not in newest or t > newest[key][0]):
            newest[key] = (t, p, v)
    return newest, unreadable


def prev_merge_time(run):
    """The time the gate reads the analyst returns from: the later of merges.log's mtime and the last gate pass. open-findings uses
    the value the gate would use for the next merge."""
    return max(mtime(run / "merges.log"), next_merge(run, run.parent / "state")[3])


def change_log(run):
    try:
        return (run / "changelog.md").read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        return ""


def needs_user(log, unit):
    """True when the change log holds `needs-user: <unit> — <the decision and the options>` (an em dash, `-` or `--`, then a reason)
    for exactly this unit: an `error` finding only the user can settle (a new role, a redesign). It closes the finding for the gate;
    the line is listed in the report and the run cannot be complete with it."""
    u = str(unit or "").strip().lower()
    if not u:
        return False
    return re.search(rf"(?<!\w)needs-user:[ \t]*{re.escape(u)}(?!\w)[ \t]+(?:—|-{{1,2}})[ \t]+\S", str(log).lower()) is not None


def check_bug(log, key):
    """True when the change log holds `check-bug: <key> — <screenshot>: <what it shows>` for exactly this runtime key (t2r_tools
    check-bug writes it): the tester judged the failure a check that asserted the wrong thing and the manager confirmed the behaviour
    from the screenshot. The key is no defect to fix, and the report lists it as confirmed by screenshot."""
    k = str(key or "").strip().lower()
    if not k:
        return False
    return re.search(rf"(?<!\w)check-bug:[ \t]*{re.escape(k)}(?!\w)[ \t]+(?:—|-{{1,2}})[ \t]+\S", str(log).lower()) is not None


def reopened_check_bugs(run):
    """The keys whose latest trusted verdict (runtime-check.json latestVerdicts, kept across passes until the key is judged again;
    else the newest pass's testerVerdicts) is `defect`: newer evidence than any `check-bug:` line for them, so a confirmation by
    screenshot no longer closes them (a later change can break the same behaviour for real), even after a pass that did not test them."""
    try:
        rc = json.loads((Path(run) / "runtime-check.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if not isinstance(rc, dict):
        return set()
    latest = rc.get("latestVerdicts")
    if isinstance(latest, dict):
        return {str(k).strip().lower() for k, v in latest.items() if v == "defect" and k}
    vs = rc.get("testerVerdicts")
    return {str(v.get("name")).strip().lower() for v in vs or [] if isinstance(v, dict) and v.get("verdict") == "defect" and v.get("name")}


def launched_at(v, t):
    """When the analyst was launched (the hook's stamp; a return cannot set it), else when its return was saved."""
    la = v.get("launchedAt")
    return la if isinstance(la, (int, float)) and not isinstance(la, bool) and 0 < la <= t else t


def error_findings(run, prev_merge, units=(), fastpath=None, scan=None, covers=None, log=None, newest=None, strict=True):
    """Every `error` finding of a UI or Logic analyst the gate weighs before a merge: the newest return of each analyst and shard
    (newest_gated), severity error, not `kind: polish`, with a unit, a lambda or not. Also every UI-fidelity finding that carries a
    lambda (a widget, layout or property fix), whatever its severity: the run's one UI-fidelity round is its only look at the screens,
    so a fix it proposes is applied or contested, never parked (`needs-user:` does not close one; `user-accepted:` naming its unit
    does). One dict per finding: return (path), type, unit, area, defect, hasLambda, needsTraditional, state:
      closed  a `contested: <unit>` line; or a `needs-user: <unit> — <decision>` line (not while its needsTraditional question has
              no `traditional:` answer); or an apply made after the analyst was launched that changed the unit (applied_since) AND a
              `fixed: <unit>` or `left: <unit>` line saying what it did;
      unsaid  that apply, with no `fixed:` / `left:` line;
      open    no apply since the analyst was launched.
    The gate blocks on open and unsaid; `t2r_tools open-findings` lists them. strict=False: an apply record that cannot be read
    counts as no apply (the gate blocks on it itself)."""
    if newest is None:
        newest = newest_gated(run, prev_merge, strict)[0]
    if log is None:
        log = change_log(run)

    def applied(unit, since, fidelity=False):
        try:
            return applied_since(run, unit, since, units, fastpath, scan, covers) or \
                (fidelity and fastpath_applied_since(run, unit, since, units, fastpath, scan, covers))
        except SystemExit:
            if strict:
                raise
            return False

    res = []
    for (typ, _), (t, p, v) in sorted(newest.items(), key=lambda kv: (kv[0][0], kv[0][1] or "")):
        fs = v.get("findings")
        if typ not in ERROR_OWNERS or v.get("unparsed") is True or not isinstance(fs, list):
            continue
        since = launched_at(v, t)
        for f in fs:
            if not (isinstance(f, dict) and f.get("kind") != "polish" and isinstance(f.get("unit"), str) and f["unit"].strip()):
                continue
            pe = f.get("proposedEdit") if isinstance(f.get("proposedEdit"), dict) else {}
            lam = pe.get("modelApiLambda")
            sev = str(f.get("severity", "")).lower()
            fid_fix = (typ == "t2r-ui-fidelity-analyst" and sev != "security" and isinstance(lam, str) and bool(lam.strip()))
            if sev != "error" and not fid_fix:
                continue
            unit = f["unit"]
            nt = f["needsTraditional"] if isinstance(f.get("needsTraditional"), str) and f["needsTraditional"].strip() else None
            parked = (logged(log, "user-accepted", unit) if fid_fix else
                      needs_user(log, unit) and not (nt and not logged(log, "traditional", unit)))
            if logged(log, "contested", unit) or parked:
                state = "closed"
            elif covers is not None and applied(unit, since, fid_fix):
                # an apply on the unit is not enough: the change log says what it fixed (`fixed:`) or what it left undone (`left:`)
                state = "closed" if logged(log, "fixed", unit) or logged(log, "left", unit) else "unsaid"
            else:
                state = "open"
            res.append({"return": p, "type": typ, "unit": unit, "area": f.get("area"), "defect": f.get("defect"),
                        "hasLambda": isinstance(lam, str) and bool(lam.strip()), "needsTraditional": nt, "state": state})
    return res


WAYS_OUT = ("Three ways out: fix it with an apply that changes the unit, then log `fixed: <unit> — <what the apply fixed>`; or log "
            "`contested: <unit> — <the evidence that it is not a defect>`; or, only for a decision no source, rule or probe settles (a new "
            "role, a redesign), log `needs-user: <unit> — <the decision and the options>` (the report lists it and the run cannot be "
            "complete). An error is not left for the runtime test to find")


def other_returns(run, prev_merge, units=(), fastpath=None, scan=None, covers=None):
    """Blocks on the newest return of each UI and Logic analyst and solver (newest_gated): an unparsed return, an unanswered
    needsTraditional question, a security-severity finding (closed only when an apply has since fixed it and a later Security audit
    has covered the unit clean: cleared_by_audit; never by needs-user), and an `error` finding error_findings calls open or unsaid."""
    newest = newest_gated(run, prev_merge)[0]
    if not newest:
        return
    log = change_log(run)
    errors = error_findings(run, prev_merge, units, fastpath, scan, covers, log, newest) if covers is not None else []
    for (typ, _), (t, p, v) in newest.items():
        if v.get("unparsed") is True:
            block(f"returns/{p.name} ({typ}) could not be parsed as JSON; re-run that analyst", work=True)
        asks = [f for f in (v.get("findings") if isinstance(v.get("findings"), list) else []) if isinstance(f, dict)
                and isinstance(f.get("needsTraditional"), str) and f["needsTraditional"].strip()]
        open_ = [f for f in asks if not logged(log, "traditional", f.get("unit", ""))]
        if open_:
            block(f"returns/{p.name} ({typ}) asks {len(open_)} needsTraditional question(s) with no answer in the change log, e.g. "
                  f"{open_[0].get('unit')}: {open_[0]['needsTraditional'][:160]}. Read that Traditional unit (its dump), answer, and log "
                  "`traditional: <unit> — <what it does>`; when only the running app can tell, log that as the answer", work=True)
        fs = v.get("findings")
        sec = [f for f in fs if isinstance(f, dict) and str(f.get("severity", "")).lower() == "security"] if isinstance(fs, list) else []
        if covers is not None:
            since = launched_at(v, t)
            sec = [f for f in sec if not (isinstance(f.get("unit"), str) and cleared_by_audit(run, f["unit"], since, units, fastpath, scan, covers))]
        if sec:
            block(f"returns/{p.name} ({typ}) holds {len(sec)} open security finding(s), e.g. {sec[0].get('unit')}: {sec[0].get('defect')}. "
                  "Fix each one with an apply that changes its unit; the Security audit after that apply (a targeted "
                  f"audit) closes it when it covers the unit clean. Re-running the {typ} also clears it", work=True)
        mine = [e for e in errors if e["return"] == p]
        errs = [e for e in mine if e["state"] == "open"]
        unsaid = [e for e in mine if e["state"] == "unsaid"]
        if errs:
            block(f"returns/{p.name} ({typ}) holds {len(errs)} `error` finding(s) that no apply since the analyst ran has fixed and the change log "
                  f"does not answer, e.g. {errs[0]['unit']}: {str(errs[0]['defect'])[:160]}. {WAYS_OUT}", work=True)
        if unsaid:
            block(f"returns/{p.name} ({typ}) holds {len(unsaid)} `error` finding(s) on a unit an apply changed, but the change log does not say "
                  f"what the apply fixed, e.g. {unsaid[0]['unit']}: {str(unsaid[0]['defect'])[:160]}. Log `fixed: <unit> — <what the apply "
                  "fixed>`, and `left: <unit> — <what it did not fix and why>` for any part still open (§ 9 lists each `left:` line)", work=True)


def newest_security(run):
    """The newest security-<k>.json that carries the hook's stamp (k numeric; security-final.json is another gate)."""
    best = None
    for p in run.glob("security-*.json"):
        if not re.fullmatch(r"security-\d+\.json", p.name):
            continue
        try:
            v = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue  # unreadable: not a hook-written file
        if isinstance(v, dict) and v.get("capturedBy") == "hook" and (best is None or p.stat().st_mtime > best[0]):
            best = (p.stat().st_mtime, p, v)
    return best


WHOLE_NAME = re.compile(r"security-\d+(?:\.prev\d+)?\.json")


def reviewed_after(run, applies, ks):
    """The apply numbers in ks that some hook-saved Security return (any security-<N>[.prev<k>].json) newer than that apply lists
    in reviewedApplies. A lambda read once by any audit after it was written is reviewed; it is not read again."""
    rets = []
    for p in run.glob("security-*.json"):
        if not WHOLE_NAME.fullmatch(p.name):
            continue
        v = load(p, dict)
        if v.get("capturedBy") == "hook" and v.get("role") == "security" and not v.get("unparsed"):
            got = reviewed(v)
            if got:
                rets.append((p.stat().st_mtime, set(got)))
    done = set()
    for k in ks:
        t = mtime(applies / f"{k}.json")
        if any(rt > t and k in got for rt, got in rets):
            done.add(k)
    return done


def _security_return(run, best, changed, rejected, review, open_units, open_review):
    """The checks on the Security return a merge with something to audit needs (blocks with the reason; returns when they pass).
    open_units / open_review: audit_owed's, what no return has covered clean or reviewed since its change."""
    from t2r_tools import covers
    if best is None:
        block("no Security return saved by the capture_return hook (security-<k>.json with capturedBy 'hook'); the applies since the last merge changed "
              f"units an audit has not read ({sorted(changed)[:8]}{' ...' if len(changed) > 8 else ''}): run the Security analyst on them, and do not write or copy that file yourself",
              work=True)
    t, secp, sec = best
    if t < last_unit_change(run):   # a fast-path apply (css-only, inert-ui, layout-only) after the audit does not make it stale
        block(f"{secp.name} is older than the last applyModelApiCode call that changed a unit; re-run the Security analyst", work=True)
    if sec.get("role") != "security":
        block(f"{secp.name} is not a Security analyst return (role={sec.get('role')!r}); re-run the Security analyst", work=True)
    findings, audited = sec.get("findings"), sec.get("auditedUnits")
    if not isinstance(findings, list) or not all(isinstance(f, dict) for f in findings):
        block(f"{secp.name} findings must be a list of objects; re-run the Security analyst", work=True)
    if not isinstance(audited, list) or not all(isinstance(u, str) for u in audited):
        block(f"{secp.name} auditedUnits must be a list of unit names; re-run the Security analyst", work=True)
    check_findings(secp.name, findings)
    # The newest return need not cover every changed unit: a unit another hook-saved return covers clean, and that is newer than
    # the unit's last change, was read as it stands (audit_owed). So fixes can be audited as they are made, in small calls.
    missing = [u for u in open_units if not covers(audited, u)]
    if missing:
        block(f"the security audit did not cover changed units: {missing} (derived from applies {rejected}). A changed unit counts as "
              "audited when the newest return covers it, or when another hook-saved return newer than the unit's last change covers it "
              "with no security or error finding on it: audit the units listed, not everything again", work=True)
    if review:
        got = reviewed(sec)
        if got is None:
            block(f"{secp.name} reviewedApplies must be a list of apply numbers; re-run the Security analyst", work=True)
        unread = [k for k in open_review if k not in got]
        if unread:
            block(f"applies {unread} cannot be scoped to named units (t2r_tools changed-units says why), so the Security call must "
                  f"read their lambdas (<run>/applies/<n>.json) and list them in reviewedApplies; {secp.name} does not", work=True)


def exposure_checked(run, since):
    """True when a successful getDataExposure call was logged after `since` (epoch seconds): the browser-facing data was read after the
    last change. A call that FAILED after `since` counts too (a host without the tool), unless it failed on the session token
    (`valid session token` / -32002): that is the manager's to retry, not proof the tool is missing. A failure before `since` proves nothing
    about the data as it is now."""
    ok = failed = False
    try:
        lines = (run / "decision-log.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    for l in lines:
        try:
            r = json.loads(l)
        except ValueError:
            continue
        if isinstance(r, dict) and str(r.get("tool", "")).endswith("__getDataExposure"):
            if not (isinstance(r.get("t"), (int, float)) and r["t"] > since):
                continue
            if not r.get("failed"):
                ok = True
            elif not re.search(r"valid session token|-32002", str(r.get("out", "")), re.I):
                failed = True
    return ok or failed


def last_merge_time(merges):
    """Epoch seconds of the last real merge in merges.log, or None when it holds none. A real merge is any line but `merged=false`,
    as next_merge counts them: run_log appends a line for every omlMerge, a refused one included, and that one changed nothing.
    When the last line is a real merge the file's mtime is its time to the sub-second; when merged=false lines follow it, the time
    is the line's own stamp (stamp_time), rounded up to the next second so a read in the same second as the merge never counts as
    after it. A stamp that cannot be read falls back to the mtime (the later time: fails closed)."""
    lines = log_lines(merges)
    real = [l for l in lines if not l.rstrip().endswith("merged=false")]
    if not real:
        return None
    if not lines[-1].rstrip().endswith("merged=false"):
        return mtime(merges)
    t = stamp_time(real[-1].split("\t")[0])
    return mtime(merges) if t is None else t + 1


def stamp_time(s):
    """Epoch seconds of a merges.log / publishes.log stamp, or None. run_log writes UTC with a trailing Z ("%Y-%m-%dT%H:%M:%SZ"); an
    older line holds local time without it. A local time in the hour repeated when the clocks go back has two readings: the later one
    is taken (fails closed: a read must come after it)."""
    import calendar
    s = str(s or "").strip()
    try:
        if s.endswith("Z"):
            return float(calendar.timegm(time.strptime(s[:-1], "%Y-%m-%dT%H:%M:%S")))
        st = time.strptime(s, "%Y-%m-%dT%H:%M:%S")
    except (ValueError, OverflowError):
        return None
    found = []
    for dst in (-1, 0, 1):
        try:
            t = time.mktime(st[:8] + (dst,))
        except (ValueError, OverflowError):
            continue
        if tuple(time.localtime(t))[:6] == tuple(st)[:6]:
            found.append(t)
    return max(found) if found else None


def publish_gate(run):
    """Before the publish of the run's own module. getDataExposure runs inside Service Studio on the open module (never the edit
    session's working copy) and omlMerge writes into that module, so only a read made after the last merge sees what the merge
    changed. A run with dumps that has merged must hold one before it publishes. A publish with no merge in the run passes, and a
    merge the host refused (merged=false) is no merge: it does not ask for another read."""
    merges = run / "merges.log"
    if not (run / "dumps" / "reactive").is_dir() or not merges.is_file():
        return
    since = last_merge_time(merges)
    if since is not None and not exposure_checked(run, since):
        block("no getDataExposure read after the last merge: it reads the live module, so only a read after the merge sees what the "
              "merge changed. Read it (includeSources:false; includeServerSide:true for merge 1 or when the merge changed a server action) "
              "and compare it with the previous read. A new sensitive attribute or a "
              "wider selection: do not publish; fix it, audit the fix and merge again (SKILL.md section 7)", work=True)


def leak_gate(run, n, changed, review, last_apply, scoped, applies, units, fastpath):
    """The leak sweep before a merge: merge 1 always, a later merge when units changed. The run must hold a leak-check.json newer than
    the last apply, and every unit the sweep flagged must be covered clean by a Security audit. Applies only to a run with dumps (one
    with none has nothing to sweep). The getDataExposure read is publish_gate's: that tool reads the live module, never the edit
    session's working copy, so before the merge it cannot see the applies."""
    if not (run / "dumps" / "reactive").is_dir() or (n != 1 and not (changed or review)):
        return
    from t2r_tools import covers, _scan
    lc = run / "leak-check.json"
    la = last_unit_change(run)
    if not lc.is_file():
        block("no leak-check.json: run `t2r_tools leak-check --run-dir <run>` (after gen-catalog --dumps and catalog-from-scan): it sweeps every server "
              "action for an output that carries a sensitive attribute. Fix what it flags, then merge", work=True)
    if mtime(lc) < la:
        block("leak-check.json is older than the last apply: run dump-refresh and `t2r_tools leak-check` again (a script, seconds)", work=True)
    try:
        flagged = [f["unit"] for f in json.loads(lc.read_text(encoding="utf-8")).get("flagged") or [] if isinstance(f, dict) and isinstance(f.get("unit"), str)]
    except (OSError, ValueError):
        block("leak-check.json cannot be read: run `t2r_tools leak-check` again", work=True)
    last = last_changes(applies, scoped, units, fastpath, _scan, covers) if scoped is not None else {}
    open_ = [u for u in flagged if not clean_after(run, u, last.get(u, 0.0), covers)]
    if open_:
        block(f"the leak-check flags {open_[:8]}{' ...' if len(open_) > 8 else ''}: each needs a Security audit that covers it and finds no security finding "
              "(the packet includes them; `t2r_tools next-audit` builds it). Give an output that carries a sensitive attribute a narrow structure first",
              work=True)


STATIC_CHECKS = ("selector-check", "script-risks")


def static_gate(run, n, changed, review):
    """The static checks over the Reactive dumps before a merge (SKILL.md § 3 item 6): merge 1 always, a later merge when its applies
    changed a unit. Each of selector-check and script-risks must have run after the last apply that changed a unit, over current
    dumps (both refuse stale ones and record their run in static-checks.json, hook-protected). A run with no dumps has nothing to check."""
    if not (run / "dumps" / "reactive").is_dir() or (n != 1 and not (changed or review)):
        return
    try:
        v = json.loads((run / "static-checks.json").read_text(encoding="utf-8"))
        v = v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        v = {}
    since = last_unit_change(run)
    missing = []
    for check in STATIC_CHECKS:
        rec = v.get(check)
        at = rec.get("at") if isinstance(rec, dict) else None
        if not isinstance(at, (int, float)) or at < since:
            missing.append(check)
    if missing:
        block(f"{' and '.join(missing)} {'has' if len(missing) == 1 else 'have'} not run since the last apply that changed a unit: run "
              f"`t2r_tools {missing[0]} --append-to <run>/checks.json`" + (f" and `t2r_tools {missing[1]} --append-to <run>/checks.json`" if len(missing) > 1 else "")
              + " (scripts, seconds; dump-refresh and split-bulk first when they say a dump is out of date). Fix or explain what they report "
              "(SKILL.md section 3 item 6), then merge", work=True)


def next_merge(run, state):
    """(n, retry, mlines, last_allow): the number of the merge this call would be, whether it is a retry of an allowed merge the host
    did not confirm, the non-refused lines of merges.log, and the time of the last allow. The one place the cap arithmetic lives."""
    mlines = [l for l in log_lines(run / "merges.log") if not l.rstrip().endswith("merged=false")]
    plines = log_lines(state / "gate-passes.log")
    S, M = len(plines), len(mlines)
    last_allow = float(plines[-1].split()[1]) if plines else 0.0
    retry = S > 0 and S > M and mtime(run / "last-apply") <= last_allow
    return (S if retry else max(S, M) + 1), retry, mlines, last_allow


def merges_spent(run, state):
    """The merges counted so far (a retry of an allowed merge the host did not confirm counts as spent)."""
    n, retry = next_merge(run, state)[:2]
    return n if retry else n - 1


def segment_base(state):
    """(merges spent before the current segment, its start time): the last line of <module>/state/segments.log, (0, 0.0) without one.
    A line that cannot be read raises, so the gate fails closed."""
    lines = log_lines(state / SEGMENTS)
    if not lines:
        return 0, 0.0
    base, at = lines[-1].split()[:2]
    return int(base), float(at)


def cap_bound(n, base):
    """The reason merge n (lifetime number) may not happen with `base` merges spent before the current segment, or None."""
    if n > LIFETIME_MERGES:
        return (f"this would be merge {n} of this module; the lifetime ceiling is {LIFETIME_MERGES}. Stop and report to the user (loop bound). "
                "Only a user-typed `run_control reset-run --new-run` starts again")
    if n - base > MAX_MERGES:
        return (f"this would be merge {n - base} of this {'follow-up' if base else 'run'} ({n} of {LIFETIME_MERGES} for the module); the cap "
                f"is {MAX_MERGES}. {AUTO_NEXT}; when it refuses (no key closed in this segment), stop and report to the user (loop bound). "
                f"{FOLLOW_UP}")
    return None


def ledger_history(run):
    """ledger.json's history: a list whose entries are lists of key strings or {"segment": ...} markers; None when it is missing,
    unreadable or malformed."""
    try:
        v = json.loads((run / "ledger.json").read_text(encoding="utf-8")).get("history")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(v, list) or not all(isinstance(h, list) or (isinstance(h, dict) and "segment" in h) for h in v):
        return None
    return v


def harness_items(run):
    """The harness items of the newest check-runtime verdict (runtime-check.json, hook-protected), [] when there are none."""
    try:
        v = json.loads((run / "runtime-check.json").read_text(encoding="utf-8")).get("harness")
    except (OSError, ValueError, AttributeError):
        return []
    return [h for h in v if isinstance(h, str)] if isinstance(v, list) else []


def is_harness(key, items):
    """True when a ledger key is a test-harness artefact: it starts with "harness:" AND check-runtime listed it (the item itself, or
    the item's prefix up to a ':' or ' '). A key the manager merely prefixed with "harness:" is a defect like any other."""
    return (isinstance(key, str) and key.startswith("harness:") and len(key) > len("harness:")
            and any(h == key or h.startswith(key + ":") or h.startswith(key + " ") for h in items))


def segment_entries(hist, base=0, run=None):
    """The key sets of the history entries of the current segment: the list entries after the first `base` (one entry per merge, and
    `base` = the merges spent before the segment, from the hook-protected segments.log), harness keys (is_harness) left out. The
    {"segment": ...} markers in ledger.json are the manager's to write, so they never decide where a segment starts."""
    items = harness_items(run) if run is not None else []
    entries = [h for h in hist if isinstance(h, list)]
    return [{k for k in h if not is_harness(k, items)} for h in entries[base:]]


def _signatures(run):
    """{runtime key: [failure signature per failing pass]} from runtime-check.json (check-runtime); {} when it is missing."""
    try:
        v = json.loads((run / "runtime-check.json").read_text(encoding="utf-8")).get("signatureHistory")
    except (OSError, ValueError, AttributeError):
        return {}
    return v if isinstance(v, dict) else {}


def progress_bound(hist, run, base=None):
    """The reason the loop must stop because it made no progress, or None. Both rules read the current segment only and skip an
    empty latest entry. No progress: two iterations in a row closed no key (a new key found while another closed is progress).
    Reappeared: a key closed earlier in the segment is open again; for a runtime key, only when its newest failure has a signature
    it failed with before (a different assertion on the same behaviour is a new defect), and never a key parked with needs-user."""
    if base is None:
        base = segment_base(run.parent / "state")[0]
    seg = segment_entries(hist, base, run)
    if len(seg) >= 3 and seg[-1] and not (seg[-3] - seg[-2]) and not (seg[-2] - seg[-1]):
        return f"open defects have not shrunk for 2 iterations (no key closed); stop and report to the user. {FOLLOW_UP}"
    fixed = set().union(*(a - b for a, b in zip(seg, seg[1:])))
    sigs = _signatures(run)
    log = change_log(run)
    reopened = reopened_check_bugs(run)
    # a key parked for the user (`needs-user: <key> — …`) or confirmed by screenshot (`check-bug: <key> — …`) is not a fix that came
    # undone, so it never counts as reappearing; a check-bug the newest pass judged a defect counts again
    back = {k for k in (fixed & seg[-1] if seg else set())
            if not (isinstance(sigs.get(k), list) and len(sigs[k]) >= 2 and sigs[k][-1] not in sigs[k][:-1])
            and not needs_user(log, k) and not (check_bug(log, k) and k.lower() not in reopened)}
    if back:
        return f"previously fixed defects reappeared: {sorted(back)[:5]}; stop and report to the user. {FOLLOW_UP}"
    return None


def loop_stop(run, state):
    """Why no further merge is possible under the loop bounds (cap, lifetime ceiling, no progress, reappearance), or None.
    end-run uses it to tell whether merges remain."""
    n = next_merge(run, state)[0]
    stop = cap_bound(n, segment_base(state)[0])
    hist = ledger_history(run)
    return stop or (progress_bound(hist, run, segment_base(state)[0]) if hist is not None else None)


def segment_progress(run, state):
    """The keys the current segment closed, judged from data the manager cannot write, or [] (no progress shown). `reset-run --resume
    --follow-up --auto` opens the next segment without a user prompt only when this is not empty.
      - runtime: runtime-check.json `passes` (check-runtime appends one {"at", "keys"} per trusted pass): a key that failed in the
        pass in force when the segment began (the newest one at or before its start, else its first one) and does not fail in the
        newest pass. Hook-protected, so it is the strong evidence.
      - ledger: a key of the entry in force when the segment began (the last entry before it, else its first entry) that is absent
        from the newest entry. ledger.json is written through `t2r_tools ledger` / `add-key` (file_guard blocks a direct write) and
        those only append, but the keys themselves are the manager's: a manager that leaves a key out of an entry on purpose makes
        progress appear. The residual risk is merges, never an unaudited one: every merge still passes this gate, and the lifetime
        ceiling holds."""
    base, at = segment_base(state)
    closed = set()
    try:
        passes = json.loads((run / "runtime-check.json").read_text(encoding="utf-8")).get("passes")
    except (OSError, ValueError, AttributeError):
        passes = None
    if isinstance(passes, list):
        ps = sorted((p for p in passes if isinstance(p, dict) and isinstance(p.get("at"), (int, float)) and isinstance(p.get("keys"), list)),
                    key=lambda p: p["at"])
        before = [p for p in ps if p["at"] <= at]
        during = [p for p in ps if p["at"] > at]
        start = before[-1] if before else (during[0] if during else None)
        if start is not None and during and during[-1] is not start:
            closed |= set(start["keys"]) - set(during[-1]["keys"])
    hist = ledger_history(run)
    if hist is not None:
        items = harness_items(run)
        entries = [{k for k in h if isinstance(k, str) and not is_harness(k, items)} for h in hist if isinstance(h, list)]
        if len(entries) > base:
            start = entries[base - 1] if base > 0 else entries[base]
            closed |= start - entries[-1]
    return sorted(closed)


def auto_segment(run, state):
    """None when `reset-run --resume --follow-up --auto` may open the next segment now, else the reason it may not: the segment's cap
    is reached (counted by this gate, gate-passes.log), the lifetime ceiling is not, and segment_progress shows a closed key."""
    spent = merges_spent(run, state)
    base = segment_base(state)[0]
    if spent >= LIFETIME_MERGES:
        return f"the module has reached its lifetime ceiling of {LIFETIME_MERGES} merges"
    if spent - base < MAX_MERGES:
        return f"this segment still has {MAX_MERGES - (spent - base)} merge(s) left: go on with them"
    if not segment_progress(run, state):
        return "this segment closed no key (runtime-check.json passes and the ledger agree on no closed key): stop and report"
    return None


STOPS = "stops.log"


def record_stop(state, kind):
    """Append "<unix time> <kind>" to <module>/state/stops.log (hook-protected): when the gate refused a merge for a loop bound. A
    follow-up (run_control reset-run --resume --follow-up) needs a prompt the user typed after the run stopped."""
    try:
        state.mkdir(exist_ok=True)
        with open(state / STOPS, "a", encoding="utf-8") as f:
            f.write(f"{time.time():.3f} {kind}\n")
    except OSError:
        pass


def last_stop(state, after=0.0):
    """The time of the newest recorded loop-bound stop after `after`, or None."""
    times = []
    for l in log_lines(state / STOPS):
        try:
            times.append(float(l.split()[0]))
        except (ValueError, IndexError):
            continue
    times = [t for t in times if t > after]
    return max(times) if times else None


def _main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import runtime
    try:
        evt = runtime.read_event(sys.stdin.read())
    except runtime.Unclassified as e:
        block(f"hook input could not be read as a known runtime's payload ({e}); a merge is never let through unread")
    if not isinstance(evt, dict):
        block("hook input is not a JSON object")
    tool = str(evt.get("tool_name", ""))
    if not (tool.endswith("__omlMerge") or tool.endswith("__omlPublish")):
        sys.exit(0)
    global VERB
    VERB = "omlPublish" if tool.endswith("__omlPublish") else "omlMerge"
    if tool.endswith("__omlMerge") and is_probe(evt):
        block("probe: the merge gate is wired (a call naming probe-does-not-exist.oml is always blocked and counts nothing)")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from run_scope import run_scope, same_module, foreign_run, foreign_message, name_conflict  # inside the try: a missing run_scope.py blocks
    scope = run_scope(evt)
    conflict = name_conflict(evt)
    if conflict and (scope is not None or foreign_run(evt)):
        block(f"the call names two modules: {conflict[0]!r} at the top of its input and {conflict[1]!r} inside \"input\" (the one the host "
              "acts on). Name the module once, inside \"input\"")
    if scope is None and tool.endswith("__omlMerge"):
        other = foreign_run(evt)
        if other and same_module(evt, other[1]):
            block(foreign_message(other[1]))  # the run's own module from a session that does not own it: never unguarded
    if scope is not None and not same_module(evt, scope[1]):
        producer_gate(scope[0], evt, tool)   # a producer fix: logged by run_log, fast path or a clean Security return, its own cap
    if scope is not None and tool.endswith("__omlPublish"):
        publish_gate(scope[0])
    if scope is None or tool.endswith("__omlPublish"):
        sys.exit(0)  # no active run or another session's run; a publish of the run's own module follows its gated merge
    from t2r_tools import fastpath, covers, _scan  # inside the try, so a missing t2r_tools.py blocks instead of crashing open
    import session_token   # no token in auto mode: refuse before the gate counts a pass (the refill would be refused there)
    why = session_token.refusal(evt, evt.get("tool_input"))
    if why:
        block(why)
    run = scope[0]
    try:  # a background subagent's return the SubagentStop hook did not save (capture_return.sweep)
        import capture_return
        capture_return.sweep(run, evt)
    except Exception:
        pass
    import run_paths
    proj = run_paths.project_of(run)
    state = run_paths.state_dir(run)
    passes = state / "gate-passes.log"
    last_apply = run / "last-apply"

    n, retry, mlines, last_allow = next_merge(run, state)
    seen = applies_seen(mlines)
    base = segment_base(state)[0]
    stop = cap_bound(n, base)
    if stop:
        record_stop(state, "cap")
        block(stop)

    hist = ledger_history(run)
    if hist is None:
        block("ledger.json history must be a list of lists of defect keys (and the {\"segment\": ...} markers reset-run writes)")
    entries = [h for h in hist if isinstance(h, list)]
    if len(entries) < n - 1:
        block(f"ledger.json history has {len(entries)} entr{'y' if len(entries) == 1 else 'ies'}; merge {n} needs one per earlier merge ({n - 1}): append the open defect keys after every merge",
              work=True)
    stop = progress_bound(hist, run, base)
    if stop:
        record_stop(state, "progress")
        block(stop)

    units = load(run / "units.json", dict).get("units")
    if not isinstance(units, list) or not all(isinstance(u, str) for u in units):
        block('units.json must be {"units": ["Name", ...]}')
    applies = run / "applies"
    window = sorted(int(p.stem) for p in applies.glob("*.json") if int(p.stem) > seen) if applies.is_dir() else []
    for k in window:
        load(applies / f"{k}.json", dict)  # a record that cannot be read blocks, whether or not an audit came after it
    # Every merge is audited the same way: the units the applies since the last merge changed (a wide apply: the units it names and
    # its lambda), never the whole module. Edits that only touch widgets without data, logic or roles change no unit.
    changed, rejected, review, open_units, open_review = audit_owed(run, applies, window, units, fastpath, _scan, covers)
    scoped = window   # the applies whose units may be covered by more than one return
    leak_gate(run, n, changed, review, last_apply, scoped, applies, units, fastpath)

    best = newest_security(run)
    if not (changed or review):
        # nothing since the last merge needs an audit: no Security return is asked for. A return that exists still blocks while it holds
        # an open security or error finding.
        if best is not None and isinstance(best[2].get("findings"), list):
            check_findings(best[1].name, [f for f in best[2]["findings"] if isinstance(f, dict)])
    else:
        _security_return(run, best, changed, rejected, review, open_units, open_review)
    other_returns(run, max(mtime(run / "merges.log"), last_allow), units, fastpath, _scan, covers)
    static_gate(run, n, changed, review)   # last: the audit and the findings come first, these scripts take seconds

    if os.environ.get("T2R_GATE_DRYRUN"):   # gate-check shows why an apply needed no audit
        note = fastpath_note(applies, window, units, fastpath, _scan, covers)
        if note:
            print(note, file=sys.stderr)
    if not retry and not os.environ.get("T2R_GATE_DRYRUN"):  # gate-check runs this file with T2R_GATE_DRYRUN=1: nothing is counted
        state.mkdir(exist_ok=True)
        with open(passes, "a", encoding="utf-8") as f:  # an error here blocks too: the cap must never be skippable
            f.write(f"{n} {time.time():.3f}\n")
    if not os.environ.get("T2R_GATE_DRYRUN"):
        try:  # a merge that lost its session token gets the run's (session_token.py); the gate decision above is already made
            import session_token
            filled = session_token.fill(evt.get("tool_input"), proj)
            if filled is not None:
                print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": filled}}))
        except Exception:
            pass
    sys.exit(0)


def main():
    try:
        _main()
    except SystemExit:
        raise
    except Exception as e:  # fail closed
        block(f"gate error, failing closed: {e!r}")


if __name__ == "__main__":
    main()
