#!/usr/bin/env python3
"""PreToolUse hook (matcher mcp__.*__applyModelApiCode|Agent): turns SKILL.md rules that are easy to skip into checks.

applyModelApiCode, any module of an active run:
  - a lambda that disables a node (`.IsDisabled = true`) is blocked: the node is TrueChange-clean but the publish fails on it
    (`Internal Error`, `Object not found: NodesNotShownInESpaceTree…`); delete the node and rewire instead.
  - the first apply of the run waits until the manager has read reference/model-api-mechanics.md;
  - a lambda that calls `.Delete(` waits until the manager has read reference/manager-procedures.md;
  - a lambda the manager wrote (not one passed by reference) that works on widgets or block instances (WIDGET_API), a throw-probe
    included, waits until the manager has read
    reference/widget-recipes.md: without it, probes compile against names that file says do not exist (Placeholders, a widget's
    Name), and a Dropdown is reported as having no empty option when its recipe sets one.
  Each read counts once per session: one made for another run of the project in the same session (a producer's) is enough.
  - a gen-leftovers apply (converter_leftovers.py: the converter's unused mocks, client copies and GetAll<Entity> functions) waits until
    the probe of the same names ran after the last saving apply, and is refused when it names a server action the Traditional module
    has. It changes no unit the audit reads (merge_gate counts it as fastpath), so the runtime-pass and shared-edit checks skip it.
  - after the first merge, a lambda that changes behaviour (deletes, rewires, changes a condition, a value, a default or a role check) is
    blocked until a runtime pass of the merged module has been checked (`check-runtime` saves runtime-check.json): without one the change
    is blind. The exceptions: a failed publish (a compile error); a pass of results made since the last merge that was blocked at the
    module's own sign-in (runtime/pass-<k>.json, verdict blocked, kind `login-module`: the same account signs in to the Traditional app,
    or `login-page`: the module's own login screen has nothing to sign in with; the module is what blocks the test, so waiting would
    deadlock; a pass blocked by the setup, a wrong test account included, lifts nothing); and a lambda the merge gate scopes to named
    units that edits only units with an open `security` finding in the newest Security return (a security fix never waits for a
    runtime pass; a unit it only compares a name with or points a call at is not edited).
  - a lambda that edits a unit three or more other units call (a role helper, a shared action) is blocked until the change log has a line
    `reconciled: <unit> — <the proposals compared and why this one>`; a reviewed solver fix is exempt.
  - with <run>/facts.json (gen-facts), a lambda that looks up a unit a reference does not have, or writes an attribute its entity does
    not have, is blocked (t2r_extra.names_exist; `// t2r:names-ok <why>` waives it).
  - a lambda whose only changes are the Text or IsReminder of comment nodes is blocked: it closes no gap and switches off a reminder.
  - a full-module dump lambda (gen-dump-all without --names) is blocked when the module's dumps already exist and most of them are
    still current: `t2r_tools dump-refresh` reads just the units an apply changed since their dump.
  - a lambda that is a solver's fix (its text is a modelApiLambda of a hook-saved t2r-solver return, fixes.py) waits until the
    newest t2r-reviewer return of each standard it needs accepts it: logic always, ui as well when it edits widgets. A rejection
    blocks it for good: the fix goes back to the solver, and the corrected lambda is a new fix with a new hash.
  A read counts when the decision log has a manager Read, Grep or Bash call that names the file (any part of it).
  - a lambda that changes the module (a read-only lambda ends in `throw`) is blocked while a Security audit of this run is running
    (a merge or final-phase launch with no saved return yet): the audit reads dumps taken before the apply, so an apply made
    while it runs makes it stale and costs a second audit. Wait for every shard's return, then apply what the audit found. A lambda
    that changes no unit (merge_gate.classify_apply says "fastpath": whitelist, inert-ui, css-only, layout-only) stales no audit and goes ahead.
Agent, subagent t2r-runtime-tester (check_tester):
  - the prompt says which pass it is, on one line `T2R-PASS: behaviour | visual | css-trial | probe`: a run that never asked was
    always a full behaviour pass, about 4x the time of a visual one after a style-only change.
  - after the first trusted pass, a behaviour or visual pass waits for `t2r_tools runtime-scope` run after the last apply (it saves
    runtime-scope.json). `visual` needs a scope whose mode is visual (every apply style-only): a visual pass after a behaviour change
    would leave that change untested. `behaviour` when the scope says visual is a checkpoint and says so: `T2R-PASS: behaviour
    checkpoint` (before the wrap-up, final-audit wants one; or the user asked). css-trial and probe are never a pass (check-runtime
    refuses their results) and go at any time.
Agent, any t2r agent but the unit dumper (check_question):
  - the launch waits until `t2r_tools startup-question` has written startup-question.json (newer than missing-refs.json) and, when it
    asks something (or missing-refs.json has an unresolved `ask`), until a main-agent message has sent the question (a line
    `T2R-QUESTION: ...`): a question asked late, never, or only in the model's reasoning leaves the rounds before it working on
    placeholder layouts and a tester with no account.
Agent, subagent t2r-unit-dumper:
  - any list entry is blocked: every kind has a bulk read (gen-dump for server actions, gen-dump --client, gen-dump-ui for blocks,
    gen-dump-ui --screens), and the hook saves the result to <run>/reads/. A prompt line `T2R-DUMPER-FALLBACK: <reason>` lets the
    call through when the bulk lambda for that kind did not compile; log the reason in the change log.

A lambda passed by reference (`code` is the marker `//@t2r:file=<run>/gen/....cs` a gen-* command printed, code_ref.py) is
replaced by the file's text before anything else: the checks above read the expanded lambda, and the hook hands it to the host as
`updatedInput`. A marker that names anything but a gen/ file is blocked. This runs with or without an active run.

An apply on the run's module from a session that does not own the run (run_scope.foreign_run: a backgrounded or continued
session) is blocked: run_log would not record it, so the gate could not audit it.

Exit 2 blocks (the message goes to the model). Outside an active run (run_scope.py) nothing is checked. Unreadable hook input
exits 2. A decision log that cannot be read counts as "not read yet" for the trigger reads.
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))
import run_paths
import json, re, sys, time
from pathlib import Path

DISABLE = re.compile(r"\.\s*IsDisabled\s*=\s*true\b")
DELETE = re.compile(r"\.\s*Delete\s*\(")
MECHANICS, PROCEDURES, RECIPES = "model-api-mechanics.md", "manager-procedures.md", "widget-recipes.md"
# Model API names a lambda uses only when it works on a screen's or block's widgets or block instances
WIDGET_API = re.compile(r"\bSourceBlock\b|\bPlaceholders(?:Content)?\b|BlockInstanceWidget\b|\bIDropdown\b|\bCreateWidget\s*<"
                        r"|\bGetAllDescendantsOfType\s*<")
FALLBACK = re.compile(r"^\s*T2R-DUMPER-FALLBACK:\s*\S", re.M)
BULK_KINDS = ("server", "block", "client", "screen")
STALE_AFTER = 90 * 60   # a launch with no return after this long is lost, not running: it no longer holds the applies back
DUMP_ARRAYS = re.compile(r"var\s+(?:blockTargets|screenTargets|serverNames|clientNames|scriptNames)\s*=\s*new\s+string\s*\[\s*\]\s*\{([^}]*)\}")
DUMP_KINDS = ("server", "client", "screen", "block", "script")
LIST_FILE = re.compile(r"""([A-Za-z]:)?[^\s"'`<>|]*?\.json\b""")


def block(msg):
    print(f"apply_guard: {msg}", file=sys.stderr)
    sys.exit(2)


def is_read_only(code):
    """True only when the lambda's body ENDS in an unconditional top-level `throw ...;`: the shape of a dump or a read, which the host
    discards (it saves nothing and returns the message). A `throw` anywhere else is not a read: `x ?? throw ...`, one in a string or a
    comment, or the read-back guard `if (...) { throw ...; }` that a generator's mutating lambda carries. False on any doubt, so a
    lambda this cannot read is held like any change."""
    try:
        import t2r_tools
        s = t2r_tools._scan(code)[0].strip().rstrip(";").rstrip()   # strings and comments are blanked
    except Exception:
        return False
    first = s.find("{")
    if first < 0 or not s.endswith("}"):
        return False
    depth = 0
    for i in range(first, len(s)):   # the lambda's own braces open at `first` and close only at the very end
        depth += (s[i] == "{") - (s[i] == "}")
        if depth == 0 and i != len(s) - 1:
            return False
    body = s[first + 1:-1].rstrip()
    if not body.endswith(";"):
        return False
    body, depth, cut = body[:-1], 0, -1
    for i, c in enumerate(body):   # the last statement starts after the last top-level `;` or closed block
        if c in "{([":
            depth += 1
        elif c in "})]":
            depth -= 1
            if c == "}" and depth == 0:
                cut = i
        elif c == ";" and depth == 0:
            cut = i
    return bool(re.match(r"\s*throw\b", body[cut + 1:]))


def lambda_code(inp):
    if not isinstance(inp, dict):
        return ""
    v = inp.get("input", inp)
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return v
    return str(v.get("code", "")) if isinstance(v, dict) else ""


def manager_rows(run):
    p = run / "decision-log.jsonl"
    rows = []
    try:
        lines = p.read_text(encoding="utf-8").splitlines() if p.is_file() else []
    except OSError:
        return rows
    for l in lines:
        try:
            r = json.loads(l)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("agent", "manager") == "manager":
            rows.append(r)
    return rows


def session_rows(run, session):
    """The manager's rows of this run, plus its rows in the other runs of the project from the same session: a reference read for the
    producer's run of a session counts for the consumer's run of that session (the file is still in the manager's context)."""
    rows = manager_rows(run)
    if not session:
        return rows
    for d in Path(run).parent.parent.glob("*/run"):
        if d.resolve() != Path(run).resolve():
            rows.extend(r for r in manager_rows(d) if r.get("session") == session)
    return rows


def by_reference(evt):
    """True when the call passed its lambda by reference (a gen-* command or fix-refs wrote it, code_ref.py): the manager did not write
    that code, so the widget-recipes read it needs does not apply to it."""
    try:
        import code_ref
        return code_ref.reference(code_ref.code_of(evt.get("tool_input"))) is not None
    except Exception:
        return False


def has_read(rows, name):
    for r in rows:
        if r.get("tool") in ("Read", "Grep", "Bash") and not r.get("failed") and name in json.dumps(r.get("in", {})):
            return True
    return False


def applied_before(run):
    applies = run / "applies"
    return applies.is_dir() and any(applies.glob("*.json"))


def changes_no_unit(code, run=None):
    """True when the merge gate counts the lambda as changing no unit, so it cannot make a running audit stale. False on any error."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import merge_gate, t2r_tools
        prior = merge_gate.prior_texts(Path(run) / "applies") if run is not None else ()
        return merge_gate.classify_apply([code], [], t2r_tools.fastpath, t2r_tools._scan, t2r_tools.covers, prior)[0] == "fastpath"
    except Exception:
        return False


def check_names(run, code):
    """With a facts.json (gen-facts, facts-from-read) a lambda that looks up a unit a reference does not have, or writes an attribute its
    entity does not have, is blocked before it runs: the analyst's proposal named something that was never there (an
    attribute `Entity.Id` the entity does not have, a block `OutSystemsUI.CardSectioned` the reference does not offer). Nothing is checked without the file, and a read-only lambda is not checked."""
    facts = Path(run) / "facts.json"
    if not facts.is_file() or is_read_only(code):
        return
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import t2r_extra
        problems = t2r_extra.names_exist(code, json.loads(facts.read_text(encoding="utf-8")))
    except Exception as e:   # an unreadable facts file or a scan error is not a reason to refuse an apply, but it is reported
        print(f"apply_guard: the facts.json name check could not run ({type(e).__name__}: {str(e)[:200]}); the apply goes ahead "
              "unchecked", file=sys.stderr)
        return
    if problems:
        block("this lambda names something the module does not have (facts.json, from gen-facts): " + "; ".join(problems[:6])
              + (f" and {len(problems) - 6} more" if len(problems) > 6 else "")
              + ". Correct the name against facts.json. When the lambda creates the thing itself (a new attribute, a unit another apply "
                "made since facts.json was read), add the comment `// t2r:names-ok <why>` to it, or read the facts again.")


COMMENT_PROPS = {"Text", "IsReminder"}


def is_comment_only(code):
    """True when the lambda's only changes are the Text or IsReminder of comment nodes (a comment type is named, every call is a read).
    Nothing a user sees changes, and a converter reminder (IsReminder) is the developer's cue: switching it off hides it. False on any
    error."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import t2r_tools
        nostr = t2r_tools._scan(code)[0]
        reads = t2r_tools.READ_CALLS
    except Exception:
        return False
    sets = re.findall(r"\.\s*(\w+)\s*(?:<<|>>|\?\?|[+\-*/|&^%])?=(?![=>])", nostr)
    if not sets or any(p not in COMMENT_PROPS for p in sets) or not re.search(r"\bI?CommentNode\b", nostr):
        return False
    # Every assignment is on a plain variable that holds a comment node: the loop variable of a foreach over comment nodes, a lambda
    # parameter in a statement that selects them, or a variable set from them. A Text set on a widget, in a lambda that merely mentions
    # ICommentNode elsewhere, is a real change and is not comment-only.
    receivers = re.findall(r"(?<![\w.])([A-Za-z_]\w*)\s*\.\s*(\w+)\s*(?:<<|>>|\?\?|[+\-*/|&^%])?=(?![=>])", nostr)
    if len(receivers) != len(sets) or not all(_holds_comment_node(nostr, r) for r, _ in receivers):
        return False
    # ForEach runs the assignments the receivers above vouch for; any other call has to be a read
    return all(m in reads or m == "ForEach" for m in re.findall(r"\.\s*(\w+)\s*(?:<[^<>()]*>)?\s*\(", nostr))


COMMENT_NODE_SOURCE = re.compile(r"\w\s*<\s*(?:[\w.]*\.)?I?CommentNode\s*>|\b(?:is|as)\s+(?:[\w.]*\.)?I?CommentNode\b")


def _comment_source(text):
    """True when `text` selects comment nodes: a generic call on a comment type (OfType, Cast, GetAllDescendantsOfType, CreateNode), or an
    `is` / `as` one that is not negated (`!(x is ICommentNode)` selects everything else)."""
    for m in COMMENT_NODE_SOURCE.finditer(text):
        if not re.search(r"!\s*\(\s*\w+\s*$", text[:m.start()]):
            return True
    return False


def _close(text, i):
    """The index of the `)` that closes the `(` at text[i], or len(text)."""
    depth = 0
    for k in range(i, len(text)):
        if text[k] == "(":
            depth += 1
        elif text[k] == ")":
            depth -= 1
            if depth == 0:
                return k
    return len(text)


def _holds_comment_node(nostr, var):
    """True when the variable `var` is bound to comment nodes in `nostr` (code with its strings blanked)."""
    v = re.escape(var)
    for m in re.finditer(rf"\bforeach\s*\(\s*[\w.<>?]+\s+{v}\s+in\b", nostr):
        if _comment_source(nostr[m.end():_close(nostr, nostr.index("(", m.start()))]):
            return True
    for m in re.finditer(rf"(?<![\w.]){v}\s*=>", nostr):
        start = max(nostr.rfind(c, 0, m.start()) for c in ";{}") + 1   # the statement the lambda sits in
        if _comment_source(nostr[start:m.start()]):
            return True
    for m in re.finditer(rf"\b(?:var|[\w.<>?]+)\s+{v}\s*=\s*([^;]*);", nostr):
        if _comment_source(m.group(1)):
            return True
    return re.search(rf"\bis\s+I?CommentNode\s+{v}\b|\bI?CommentNode\s+{v}\b", nostr) is not None


def check_apply(run, evt, code=None):
    code = lambda_code(evt.get("tool_input")) if code is None else code
    if DISABLE.search(code):
        block("this lambda disables a node (`IsDisabled = true`). A disabled node passes TrueChange but fails the publish "
              "(`Internal Error` / `Object not found: NodesNotShownInESpaceTree…`). Delete it and rewire the flow, or replace it with a "
              "Reactive node that does what it did (model-api-mechanics.md → \"Never disable a node\").")
    if not is_read_only(code) and not changes_no_unit(code, run):
        running = audit_in_flight(run)
        if running:
            desc = ", ".join(f"{a} ({ph}, {mins} min)" for a, ph, mins in running[:6])
            block(f"a Security audit of this run is still running ({desc}). This lambda changes the module, and the audit reads dumps "
                  "taken before it: the audit would be stale and would have to run again. Wait until every shard has returned (its "
                  "return is saved by the hook), read the findings, then apply all the fixes together. A read-only lambda (one that "
                  "ends in `throw`) is not held back.")
    rows = None
    if not applied_before(run):
        rows = session_rows(run, evt.get("session_id"))
        if not has_read(rows, MECHANICS):
            block(f"read reference/{MECHANICS} before the first applyModelApiCode of the run (SKILL.md trigger line), then send this call again.")
    if DELETE.search(code):
        rows = session_rows(run, evt.get("session_id")) if rows is None else rows
        if not has_read(rows, PROCEDURES):
            block(f"this lambda deletes something. Read reference/{PROCEDURES} → \"Never delete a unit just because nothing uses it\" "
                  "and \"§ 5.0\" before the first removal of the run, then send this call again.")
    if WIDGET_API.search(code) and not by_reference(evt):
        rows = session_rows(run, evt.get("session_id")) if rows is None else rows
        if not has_read(rows, RECIPES):
            block(f"this lambda works on widgets or block instances. Read reference/{RECIPES} (\"Names that do not exist\", \"Finding "
                  "things\" and the recipe for the widget you change) before the first one of the run, a probe included, then send "
                  "this call again.")
    leftovers = check_leftovers(run, code)
    import fixes
    gap = fixes.review_gap(run, code)
    if gap:
        block(gap)
    check_css_trial(run, code)
    check_full_dump(run, code, target_label(run, evt))
    if not is_read_only(code) and is_comment_only(code):
        block("this lambda only edits the Text or IsReminder of comment nodes: no behaviour changes, and a converter reminder is the "
              "developer's cue. Close a stand-in gap by reaching the real implementation (re-point the callers), or explain it in the change "
              "log (`left: <unit> — why nothing needs implementing`). A comment that is stale because of a real fix goes in the apply that "
              "makes the fix.")
    check_names(run, code)
    if not is_read_only(code) and not leftovers:
        check_blind(run, code)
        check_shared_edit(run, code)


def check_leftovers(run, code):
    """True for a gen-leftovers apply that may go ahead; blocks one that may not. False for any other lambda (a probe included)."""
    import converter_leftovers as L
    info = L.parse(code)
    if not info or info["mode"] != "apply":
        return False
    trad = L.traditional_server_names(run)
    if trad is None:
        block("this gen-leftovers apply cannot be checked: traditional.json has no units, so the Traditional server actions cannot be ruled "
              "out. Build it (gen-enum --traditional, enum-to-units --traditional) and run gen-leftovers again.")
    hit = sorted((set(info["server"]) & trad) | {n for n in info["server"] if not L.GETALL.match(n)})
    if hit:
        block(f"this gen-leftovers apply names server actions that are not converter leftovers ({', '.join(hit[:5])}): a server action the "
              "Traditional module has is never deleted. Run gen-leftovers again instead of editing its list.")
    if not L.probe_seen(run, info["digest"]):
        block("run the gen-leftovers probe of these names first (gen-leftovers without --apply) and check its result has no new validation "
              "error; a saving apply since the probe needs a new probe.")
    return True


def audit_in_flight(run):
    """The Security launches (merge or final phase) of this run that have no saved return yet and are younger than STALE_AFTER:
    [(agent id, phase, minutes since launch)]."""
    import capture_return as cr
    rd, now, out = run / "returns", time.time(), []
    for lp in sorted(rd.glob("launch-*.json")) if rd.is_dir() else []:
        try:
            rec = json.loads(lp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(rec, dict):
            continue
        typ, aid = cr.agent_name(rec.get("subagent_type")), cr.safe(rec.get("agentId"))
        if typ != "t2r-security-analyst" or not aid or rec.get("phase") == "precheck" or (rd / f"{typ}-{aid}.json").exists():
            continue
        age = now - lp.stat().st_mtime
        if age <= STALE_AFTER:
            out.append((aid, rec.get("phase") or "merge", round(age / 60, 1)))
    return out


EDIT_AFTER = re.compile(r"\.\s*(?:Nodes|LocalVariables|InputParameters|OutputParameters|Delete|SetCondition|CreateNode|CreateAssignment|"
                        r"CreateLocalVariable|CreateInputParameter|CreateOutputParameter)\b")
NAMED_ACTION = re.compile(r'\.\s*(?:ServerActions|ClientActions|Actions)\s*\.\s*Named\s*\(\s*"([^"]+)"\s*\)')
FANIN = 3
VALUE_EDIT = re.compile(r"\.\s*SetCondition\s*\(|\.\s*Condition\s*=(?!=)|\bCreateAssignment\s*\(|\bSetValue\s*\(|\.\s*Value\s*=(?!=)")


def merged_count(run):
    try:
        return sum(1 for l in (run / "merges.log").read_text(encoding="utf-8").splitlines() if "merged=true" in l)
    except OSError:
        return 0


PUBLISHED = re.compile(r'"published":(true|false)')


def publish_flag(out):
    """The `published` flag of a logged omlPublish result, or None when it cannot be found. The decision log keeps the MCP
    content list as text, with the tool's JSON nested inside it as an escaped string, and cuts long results short, so the text
    is matched with whitespace and backslashes removed rather than parsed."""
    m = PUBLISHED.search(re.sub(r"[\s\\]", "", str(out or "")))
    return None if m is None else m.group(1) == "true"


def last_publish_failed(rows):
    for r in reversed(rows):
        if str(r.get("tool", "")).endswith("__omlPublish"):
            return bool(r.get("failed")) or publish_flag(r.get("out")) is False
    return False


# drive.js kinds where the module's own sign-in is what blocks the test: login-module (the same account signs in to the Traditional app
# and not to the Reactive one) and login-page (the module's own login screen has nothing to sign in with). Plain `login` (a wrong test
# account looks the same) is not one.
MODULE_BLOCKED = ("login-module", "login-page")


def blocked_pass_since_merge(run):
    """The reason of a runtime pass whose results were made after the last merge and that was blocked at the module's own sign-in
    (runtime/pass-<k>.json: verdict `blocked`, kind in MODULE_BLOCKED; `resultsAt` is the results file's time, so checking an old
    results file again proves nothing), or None. The module is what stops the test: fixes may go ahead. A pass blocked by the setup
    (no account, a wrong one, nobody signed in, an identity provider, a missing profile) lifts nothing."""
    ml = run / "merges.log"
    if not ml.is_file() or not (run / "runtime").is_dir():
        return None
    since = ml.stat().st_mtime
    for p in (run / "runtime").glob("pass-*.json"):
        try:
            v = json.loads(p.read_text(encoding="utf-8"))
            if not (isinstance(v, dict) and v.get("verdict") == "blocked" and v.get("kind") in MODULE_BLOCKED):
                continue
            at = v.get("resultsAt")
            if (float(at) if isinstance(at, (int, float)) else p.stat().st_mtime) > since:
                return str(v.get("reason") or "blocked")
        except (OSError, ValueError):
            continue
    return None


POINT = r"(?:\b(?:Action|Destination|SourceBlock)\s*=(?!=)|\bSet(?:Action|Destination|SourceBlock)\s*\()\s*"
POINTS_AT = re.compile(POINT + r"[\w.]*$")
VAR_DECL = re.compile(r"\b(?:var|[A-Za-z_][\w.<>]*)\s+([A-Za-z_]\w*)\s*=(?!=)\s*[\w.]*$")


def pointed_only(text, unit):
    """True when every `.Named("<unit>")` in the lambda only says where a call, a link or a block instance points (`n.Action = ...
    .Named("X")`, `SetAction(...Named("X"))`, or a variable `var a = ...Named("X");` used only that way): the lambda does not edit
    the unit itself. `text` is the lambda with comments removed and strings kept."""
    found = False
    for m in re.finditer(r'\.\s*Named\s*\(\s*@?"' + re.escape(unit) + r'"\s*\)', text):
        found = True
        head = text[max(0, m.start() - 200):m.start()]
        if POINTS_AT.search(head):
            continue
        d = VAR_DECL.search(head)
        if not (d and re.match(r"\s*;", text[m.end():])):
            return False
        tail = text[m.end():]
        uses = list(re.finditer(rf"\b{re.escape(d.group(1))}\b", tail))
        if not uses or any(not re.search(POINT + r"$", tail[max(0, u.start() - 60):u.start()]) for u in uses):
            return False
    return found


def security_fix_units(run, code):
    """The units with an open `security` finding in the newest Security return (security-<N>.json, highest N) that the lambda edits,
    when those are the only units it edits: the lambda fixes a security finding, which never waits for a runtime pass. Empty (the
    lambda waits like any other) when it edits any other unit too, or when the merge gate cannot scope it to named units (it reaches
    units another way). A unit the lambda only compares a name with (`n.Action.Name == "X"`) or only points a call at is not edited."""
    best, ret = -1, None
    for p in run.glob("security-*.json"):
        m = re.fullmatch(r"security-(\d+)\.json", p.name)
        if m and int(m.group(1)) > best:
            best, ret = int(m.group(1)), p
    if ret is None:
        return []
    try:
        v = json.loads(ret.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    sec = {str(f.get("unit")) for f in (v.get("findings") or [])
           if isinstance(f, dict) and str(f.get("severity", "")).lower() == "security" and f.get("unit")}
    if not sec:
        return []
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import merge_gate, t2r_tools
        try:
            doc = json.loads((run / "units.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = {}
        known = [u for u in (doc.get("units") or []) if isinstance(u, str)] if isinstance(doc, dict) else []
        kind, touched, _ = merge_gate.classify_apply([code], sorted(set(known) | sec), t2r_tools.fastpath, t2r_tools._scan,
                                                     t2r_tools.covers)
        if kind != "precise":
            return []
        text = merge_gate.flow_route(t2r_tools._scan(code, keep_strings=True)[0].replace("\n", " "))
    except Exception:
        return []
    edited = {u for u in touched if not pointed_only(text, u)}
    return sorted(edited) if edited and edited <= sec else []


def check_blind(run, code):
    if merged_count(run) < 1:
        return
    import t2r_extra
    if t2r_extra.data_mode(run) == "none":   # the user declined runtime testing: no pass will ever come (SKILL.md § 8; § 9 says so)
        return
    rc, ml = run / "runtime-check.json", run / "merges.log"
    if rc.is_file() and ml.is_file() and rc.stat().st_mtime > ml.stat().st_mtime:
        try:   # check-runtime saves the file for every verdict: only a trusted pass or fail is evidence, an `untrusted` pass is not
            if json.loads(rc.read_text(encoding="utf-8")).get("verdict") in ("pass", "fail"):
                return
        except (OSError, ValueError, AttributeError):
            pass
    import t2r_tools
    text = t2r_tools._scan(code)[0]
    why = next((w for rx, w in t2r_tools.BEHAVIOUR if rx.search(text)), None) or ("changes a condition or a value" if VALUE_EDIT.search(text) else None)
    if not why or last_publish_failed(manager_rows(run)):
        return
    if blocked_pass_since_merge(run) or security_fix_units(run, code):
        return   # logged by the manager as `unattended: … changed before a checked runtime pass (<reason>)` (SKILL.md § 5)
    block(f"this lambda changes behaviour ({why}) after merge {merged_count(run)}, and no runtime pass of the merged module has been checked yet "
          "(check-runtime saves runtime-check.json with a `pass` or `fail` verdict; an `untrusted` one, or none, does not count): the change would be blind. Run the runtime pass (SKILL.md § 8) and check it, then "
          "fix what it found. If runtime testing is blocked by the setup (credentials, nobody signed in, an identity provider), report the rest in "
          "§ 9 instead of changing the module blind; a pass blocked at the module's own sign-in (kind login-module / login-page) lets fixes "
          "through, and so does a lambda that edits only units with an open security finding. "
          "A compile error from the last publish lets a mechanical fix through.")


def fan_in(run, names):
    """{unit: number of other units whose dump calls or instantiates it} from dumps/reactive."""
    callers = {n: set() for n in names}
    root = run / "dumps" / "reactive"
    for f in root.glob("*/*.txt") if root.is_dir() else []:
        try:
            t = f.read_text(encoding="utf-8")
        except OSError:
            continue
        refs = set(re.findall(r"\baction=(\w+)", t)) | set(re.findall(r"\bsrc=(\w+)", t))
        for n in names:
            if n in refs and f.stem != n:
                callers[n].add(f.stem)
    return {n: len(c) for n, c in callers.items()}


def edited_actions(code):
    """The server and client actions the lambda edits (their nodes, parameters or variables), not those it only points a call at."""
    res = set()
    flat = code.replace("\n", " ")
    for m in NAMED_ACTION.finditer(flat):
        if re.search(r"(?:Action\s*=|SetAction\s*\()\s*[\w.]*$", flat[max(0, m.start() - 40):m.start()]):
            continue
        if EDIT_AFTER.search(flat[m.end():m.end() + 160]):
            res.add(m.group(1))
    return res


def check_shared_edit(run, code):
    import fixes
    if fixes.solver_match(run, code)[1] is not None:
        return   # a reviewed solver fix (review_gap held it back otherwise)
    names = edited_actions(code)
    if not names:
        return
    heavy = {u: n for u, n in fan_in(run, names).items() if n >= FANIN}
    if not heavy:
        return
    try:
        log = (run / "changelog.md").read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        log = ""
    import merge_gate
    missing = [u for u in heavy if not merge_gate.logged(log, "reconciled", u)]
    if missing:
        block(f"this lambda edits {missing[0]}, which {heavy[missing[0]]} other units call{' (and ' + str(len(missing) - 1) + ' more like it)' if len(missing) > 1 else ''}: "
              "a change there reaches every caller (a role helper that raised for every caller once broke the login of every screen). First compare every "
              f"proposal for it (`t2r_tools conflicts --run-dir <run> --unit {missing[0]}`), write one edit, and log `reconciled: {missing[0]} — <the proposals "
              "compared and why this one>`, then send the call again.")


def full_dump_names(code):
    """The unit names of a gen-dump-all lambda (its target arrays), or None when the lambda is not one."""
    found = DUMP_ARRAYS.findall(code)
    if len(found) < 3:
        return None
    return {n for body in found for n in re.findall(r'"([^"]+)"', body)}


def target_label(run, evt):
    """"Reactive" when the apply acts on the run's module, "Traditional" otherwise (the only other module a run reads in full)."""
    try:
        from run_scope import same_module, _read_module
        return "Reactive" if same_module(evt, _read_module(run)) else "Traditional"
    except Exception:
        return None


def check_css_trial(run, code):
    """A style-only block (style_block.parse: the lambda `gen-css --layout` builds) carrying the UI-fidelity analyst's CSS goes in
    only after that CSS was tried in the page: a css-trial capture packed by visual-packet (trial/tried.jsonl) since the newest
    candidate collect-css wrote. A trial costs no merge, no publish and no audit; CSS tried in the module costs all three
    (ui-fidelity.md, "Try CSS in the page first"). A run with no UI-fidelity CSS (a producer run, which has no paired capture, or
    CSS moved from a Traditional stylesheet the Reactive app does not serve) has nothing to try: its style block goes in as is. A
    check that cannot run blocks: it never lets a style block through unchecked."""
    try:
        import style_block, visual_parity
        if not style_block.parse(code):
            return
        has_fidelity_css = any(visual_parity.css_findings(r) for _, _, r in visual_parity.fidelity_returns(run))
    except Exception as e:
        block(f"blocked: the CSS-trial check could not run ({type(e).__name__}: {str(e)[:200]}). This is a skill bug: report it, and "
              "do not work around the guard.")
    td = Path(run) / "trial"
    cands = sorted(td.glob("candidate-*.css"), key=lambda p: p.stat().st_mtime) if td.is_dir() else []
    if not cands and not has_fidelity_css:
        return
    if not cands:
        block("blocked: [work left] this style block's CSS was never tried in the page. CSS comes from the UI-fidelity analyst's "
              "proposedEdit.css: `t2r_tools collect-css`, one tester call with `T2R-PASS: css-trial` on that candidate, `visual-packet` on "
              "its capture, then the CSS that worked goes in here (ui-fidelity.md, \"Try CSS in the page first\").")
    newest = cands[-1].stat().st_mtime
    tried = []
    try:
        for line in (td / "tried.jsonl").read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if isinstance(r, dict) and isinstance(r.get("at"), (int, float)):
                tried.append(r["at"])
    except (OSError, ValueError):
        pass
    if not any(t >= newest for t in tried):
        block(f"blocked: [work left] {cands[-1].name} was not tried yet: one tester call with `T2R-PASS: css-trial` and "
              f"T2R_TRY_CSS={cands[-1]}, then `visual-packet` on its capture (the analyst keeps what worked), then this apply.")


def check_full_dump(run, code, target=None):
    """A gen-dump-all lambda that dumps (nearly) the whole module again while its dumps exist. The lambda is judged against the module
    it runs on (`target`: "Reactive" or "Traditional"): the two modules of a conversion share most unit names, so a refresh of many
    Reactive units would otherwise read as a second dump of the Traditional module, and dump-refresh would be refused."""
    names = full_dump_names(code)
    if not names:
        return
    pools = []
    try:
        pools.append(("Reactive", set(json.loads((run / "units.json").read_text(encoding="utf-8")).get("units") or []), "reactive"))
    except (OSError, ValueError, AttributeError):
        pass
    try:
        pools.append(("Traditional", set((json.loads((run / "traditional.json").read_text(encoding="utf-8")).get("units") or {}).keys()), "traditional"))
    except (OSError, ValueError, AttributeError):
        pass
    for label, pool, folder in pools:
        if target is not None and label != target:
            continue
        hit = names & pool
        if not pool or len(hit) < 0.8 * len(pool):
            continue
        root = run / "dumps" / folder
        dump = lambda n, root=root: next((root / k / f"{n}.txt" for k in DUMP_KINDS if (root / k / f"{n}.txt").is_file()), None)
        have = [n for n in hit if dump(n)]
        if len(have) < 0.9 * len(hit):
            continue   # the first dump of the module
        if label == "Traditional":
            block("the Traditional module's dumps are already in dumps/traditional and no apply changes that module: read the file you need "
                  "instead of dumping it all again")
        import t2r_extra
        touched = t2r_extra.last_touch(run)
        stale = [n for n in have if n in touched and dump(n).stat().st_mtime < touched[n]]
        if len(stale) < 0.5 * len(have):
            block(f"this dumps the whole {label} module again, and only {len(stale)} of its {len(have)} dumps are out of date. Run "
                  "`t2r_tools dump-refresh --run-dir <run>`: it prints a read-only lambda for just the units an apply changed since "
                  "their dump (and says when a created unit needs the enumeration first), then split-bulk as for the first dumps.")


def list_entries(prompt, cwd):
    out = []
    for m in LIST_FILE.finditer(prompt):
        p = Path(m.group(0))
        if not p.is_absolute():
            p = cwd / p
        try:
            v = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
        except (OSError, ValueError):
            continue
        if isinstance(v, list):
            out += [e for e in v if isinstance(e, dict)]
    return out


PASS_LINE = re.compile(r"^[ \t]*T2R-PASS:[ \t]*(behaviou?r|visual|css-trial|probe)(?:[ \t]+(checkpoint))?[ \t]*$", re.M | re.I)


def check_tester(run, evt):
    inp = evt.get("tool_input") if isinstance(evt.get("tool_input"), dict) else {}
    if not str(inp.get("subagent_type", "")).endswith("t2r-runtime-tester"):
        return
    found = {(m.group(1).lower().replace("behavior", "behaviour"), bool(m.group(2))) for m in PASS_LINE.finditer(str(inp.get("prompt", "")))}
    if not found:
        block("say which pass this tester call is, on its own line of the prompt: `T2R-PASS: behaviour` (the full checks), `T2R-PASS: "
              "visual` (after style-only applies: the screens and the paired capture), `T2R-PASS: css-trial` (a CSS trial) or `T2R-PASS: "
              "probe` (a look at what the app does now, no pass). After the first pass, run `t2r_tools runtime-scope` first: its `mode` "
              "says which a pass may be (reference/runtime-pass.md)")
    if len(found) > 1:
        block("the prompt has two different T2R-PASS lines: keep one")
    kind, checkpoint = next(iter(found))
    if kind in ("css-trial", "probe"):
        return
    try:
        passes = json.loads((run / "runtime-check.json").read_text(encoding="utf-8")).get("passes")
    except (OSError, ValueError, AttributeError):
        passes = None
    if not (isinstance(passes, list) and passes) and kind == "behaviour":
        return   # the first pass: every screen, the full checks
    try:
        scope = json.loads((run / "runtime-scope.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        scope = None
    last = run / "last-apply"
    since = last.stat().st_mtime if last.is_file() else 0
    if not isinstance(scope, dict) or not isinstance(scope.get("at"), (int, float)) or scope["at"] < since:
        block("run `t2r_tools runtime-scope` (reference/runtime-pass.md, Later passes) after the last apply and before this pass: its `mode` "
              "decides whether the pass is visual (every apply since the last pass style-only) or behaviour, and its `screens` what to open")
    mode = scope.get("mode")
    if kind == "visual" and mode != "visual":
        block(f"runtime-scope says this pass is {mode!r}, not visual: an apply since the last pass changes behaviour, so the pass runs the "
              "full checks of its screens (`T2R-PASS: behaviour`)")
    if kind == "behaviour" and mode == "visual" and not checkpoint:
        block("runtime-scope says every apply since the last pass is style-only: run a visual pass (`T2R-PASS: visual`, T2R_PASS_MODE=visual: "
              "the screens and the paired capture, about a quarter of the time). A full pass now is a checkpoint and says so: `T2R-PASS: "
              "behaviour checkpoint` (before the wrap-up, which final-audit asks for, or when the user asked)")


QUESTION_LINE = re.compile(r"^[ \t>*_-]*T2R-QUESTION:", re.M)
# The survey's own agents may run before the question; every round after it (analysts, solvers, reviewers, testers) may not.
SURVEY_AGENTS = ("t2r-unit-dumper",)


def question_sent(run, evt):
    """True when a main-agent message of this run has a line `T2R-QUESTION: ...` (SKILL.md § 1 step 6). Reads the launching session's
    transcript and the run's other main transcripts, Claude Code or Copilot CLI (t2r_extra._transcript_entries: only the main agent's
    own messages count, as the skill text quotes the marker too). Fails closed: a transcript it cannot read proves nothing."""
    try:
        import t2r_extra
    except Exception:
        return False
    paths = [evt.get("transcript_path")] if isinstance(evt.get("transcript_path"), str) else []
    try:
        paths += [str(t) for t in t2r_extra._run_transcripts(run)]
    except Exception:
        pass
    for t in dict.fromkeys(paths):
        try:
            if any(kind == "assistant" and QUESTION_LINE.search(text) for kind, _, text in t2r_extra._transcript_entries(t)):
                return True
        except Exception:
            continue
    return False


def check_question(run, evt):
    """The run's one question (SKILL.md § 1 step 6) goes out before the first round after the survey: references the converted module
    lacks, a test account, allow rules and a domain can only come from the user, and every round run without them is spent on
    placeholders or a tester with no account (a question asked late, never, or composed in the model's reasoning but never sent
    leaves the first tester with no account). So no analyst, solver, reviewer or tester launch until:
      - `t2r_tools startup-question` has run (it writes startup-question.json, hook-protected, newer than missing-refs.json), and
      - when it had something to ask (`ask: true`), a main-agent message carried its `T2R-QUESTION:` line.
    The question is the final message of a turn (keep_going.py lets that turn end), and the run goes on with the answer. A run whose
    missing-refs.json has an unresolved `ask` is held the same way, whatever the file."""
    inp = evt.get("tool_input") if isinstance(evt.get("tool_input"), dict) else {}
    typ = str(inp.get("subagent_type", ""))
    if not typ.startswith("t2r-") or typ in SURVEY_AGENTS:
        return
    sq_p, refs_p = run / "startup-question.json", run / "missing-refs.json"
    try:
        sq = json.loads(sq_p.read_text(encoding="utf-8"))
        sq = sq if isinstance(sq, dict) else None
    except (OSError, ValueError):
        sq = None
    try:
        refs = json.loads(refs_p.read_text(encoding="utf-8"))
        refs = refs if isinstance(refs, dict) else {}
    except (OSError, ValueError):
        refs = {}
    refs_open = bool(refs.get("ask")) and not refs.get("resolvedAt")
    stale = sq is not None and refs_p.is_file() and refs_p.stat().st_mtime > sq_p.stat().st_mtime + 1
    if sq is None or stale:
        if question_sent(run, evt):
            return   # asked by hand (a run started before startup-question existed): the question went out
        block(("startup-question.json is older than missing-refs.json: run `t2r_tools startup-question` again" if stale else
               "the run's one question has not been prepared: run `t2r_tools startup-question`") +
              " (after missing-refs). It writes the question from missing-refs, permissions-check, the test accounts and app-url. "
              "When it prints `ask: true`, post its `message` as it is as your final message (first line `T2R-QUESTION:`) and end the "
              "turn: a question in the middle of a turn may reach the user only as narration. The run goes on with their answer "
              "(SKILL.md § 1 step 6)")
    if (sq.get("ask") or refs_open) and not question_sent(run, evt):
        block("the run's one question is not sent yet: post the `message` of startup-question.json (`t2r_tools startup-question` prints it "
              "again) as your final message, first line `T2R-QUESTION:`, and end the turn. A question written in your reasoning, or "
              "in the middle of a turn, is not sent: it reaches the user only as narration they cannot answer. Launch this agent "
              "after their answer arrives")


def check_model(evt):
    """Every t2r agent runs on the model of the session that starts it (agent-roster.md -> Models): the model the user picked for the
    conversion. A dispatch that names a model (the dispatch tool's `model` field, whatever the runtime) would override it for that
    agent, so it is refused, in a run or not."""
    inp = evt.get("tool_input") if isinstance(evt.get("tool_input"), dict) else {}
    typ = str(inp.get("subagent_type", "")).split(":")[-1]
    m = inp.get("model")
    if typ.startswith("t2r-") and m not in (None, "", "inherit"):
        block(f"{typ} was dispatched with model {str(m)[:40]!r}: every t2r agent runs on the session's model, the one the user picked "
              "for the conversion (agent-roster.md -> Models). Dispatch it again without `model`")


def check_dumper(run, evt):
    inp = evt.get("tool_input") if isinstance(evt.get("tool_input"), dict) else {}
    if not str(inp.get("subagent_type", "")).endswith("t2r-unit-dumper"):
        return
    prompt = str(inp.get("prompt", ""))
    if FALLBACK.search(prompt):
        return
    bulk = [f"{e.get('kind')}:{e.get('name')}" for e in list_entries(prompt, run_paths.project_of(run)) if str(e.get("kind", "")).lower() in BULK_KINDS]
    if bulk:
        block(f"the dumper list names units that have a bulk read ({', '.join(bulk[:8])}{' …' if len(bulk) > 8 else ''}). Read them in a "
              "read-only apply: `t2r_tools gen-dump --names-file <list> --json` (server actions; `--client` for client actions), "
              "`gen-dump-ui --names-file <list> --json` (blocks; `--traditional` for Traditional blocks, `--screens` for screens). The hook "
              "saves the result to <run>/reads/<k>.txt for split-bulk. If the lambda for that kind did not compile, add the line "
              "`T2R-DUMPER-FALLBACK: <the error>` to the prompt and log it in the change log.")


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import runtime
    try:
        evt = runtime.read_event(sys.stdin.read())
    except runtime.Unclassified as e:
        block(f"hook input could not be read as a known runtime's payload ({e})")
    except ValueError as e:
        block(f"hook input is not JSON ({e})")
    if not isinstance(evt, dict):
        block("hook input is not a JSON object")
    tool = str(evt.get("tool_name", ""))
    is_apply, is_agent = tool.endswith("__applyModelApiCode"), tool == "Agent"
    if not (is_apply or is_agent):
        return
    if is_agent:
        check_model(evt)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from run_scope import run_scope, same_module, foreign_run, foreign_message, project_dir
    run_scope_project = project_dir
    import code_ref
    expanded = None
    if is_apply and code_ref.reference(code_ref.code_of(evt.get("tool_input"))) is not None:
        expanded, why = code_ref.resolve(run_paths.current_or_placeholder(project_dir(evt)), code_ref.code_of(evt.get("tool_input")))
        if expanded is None:
            block(f"{why}. Pass the `code` line a t2r_tools gen-* command printed, or the lambda itself")
    scope = run_scope(evt)
    if scope is not None:
        try:  # a background subagent's return the SubagentStop hook did not save (capture_return.sweep)
            import capture_return
            capture_return.sweep(scope[0], evt)
        except Exception:
            pass
    if scope is None:
        other = foreign_run(evt)
        if is_apply and other and same_module(evt, other[1]):
            block(foreign_message(other[1]) + "; an apply here would not be logged, so the gate could not audit it")
    elif is_apply:
        import session_token   # a call that has no token in auto mode cannot be refilled there (session_token.refusal)
        why = session_token.refusal(evt, evt.get("tool_input"))
        if why:
            block(why)
        check_apply(scope[0], evt, expanded)
    else:
        check_question(scope[0], evt)
        check_dumper(scope[0], evt)
        check_tester(scope[0], evt)
    new = code_ref.with_code(evt["tool_input"], expanded) if expanded is not None else None
    if is_apply and scope is not None:
        import session_token   # a call that lost its session token gets the run's (session_token.py)
        filled = session_token.fill(new if new is not None else evt.get("tool_input"), run_scope_project(evt))
        new = filled if filled is not None else new
    if new is not None:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": new}}))


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        block(f"unexpected error {e!r}")
    sys.exit(0)
