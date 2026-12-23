#!/usr/bin/env python3
"""Deterministic helpers for trad-to-reactive-agentic-loop. The model decides what to change; these compute values.

Run from the skill:  python ${CLAUDE_SKILL_DIR}/scripts/t2r_tools.py <command> ...
(or through hook.sh:  bash ${CLAUDE_SKILL_DIR}/scripts/hook.sh t2r_tools <command> ...)
Every command prints JSON. Exit codes are per command; 2 means bad input (an "error" on stderr), and for
check-runtime also a tester return that doesn't match its results ("verdict": "untrusted" on stdout).

  ident         identifier truncation at 50 characters             (state-variables.md, "Identifier cap")
  style         Traditional -> Reactive Style token translation    (widget-mapping.md, "Widget Style Class Validation")
  icon          RichWidgets Icon name/size -> native Icon values   (widget-mapping.md, "RichWidgets-Specific Blocks", Icon row)
  cluster       group validation messages by pattern signature     (SKILL.md, "Scaling to large modules", Phase 1)
  fastpath      is a lambda on the security fast-path whitelist?   (data-sensitivity.md, "Security fast-path")
  cache-bust    did the served controller/screen bundles change?   (SKILL.md, "End agent: runtime testing"; runtime-testing.md, "What to assert")
  check-runtime verify the runtime tester's return against its own artefacts and the screen list (runtime-testing.md)
  slice         the parts of widget-mapping.md a context packet needs, written to <run>/wm-<name>.md (agent-roster.md, UI analyst)
  reset-run     start a run (refuses if merges were spent), --module-key makes that module's run (t2r-runs/<Traditional>_<key8>/run) the current one, --resume keeps counters, --new-run archives and clears the cap (user-approved only)
  end-run       mark the run inactive, so the hooks stop acting on the session (user-approved only; SKILL.md section 9)
  ledger        --append: the history entry of the merge just done (ledger.json is written only by these commands)
  add-key       a defect the user reported, as a ledger key at once
  needs-user    park an open ledger key for the user's decision (the exact key, checked against the ledger)
  check-bug     close a runtime key the tester judged a wrong check, with the screenshot that shows the behaviour working
  final-audit   end-of-run check: no unit left that no audit read since its last change, and a clean runtime pass (SKILL.md, § 8.5)
  render-report write report.html and report.md from report.json, final-audit.json and metrics.json (SKILL.md, § 9)
  check-analyst verify an analyst return against the packet it was sent (agent-roster.md, "ANALYST output")
  compare       sha256 and length of two files; exit 0 when equal
  changed-units the units the merge gate will demand a Security audit for, the wide applies whose lambda it must review, and why (SKILL.md, "Security gate")
  apply-summary one screen for an applyModelApiCode result the host saved to a file (SKILL.md, "Apply fixes")
  error-groups, fix-refs and the other cost savers are in t2r_extra.py (its docstring lists them); visual parity in visual_parity.py;
  served-check (is the last applies' CSS / JavaScript in the served build?) in served_check.py
"""
import argparse, hashlib, json, os, re, shutil, sys, time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from t2r_extra import read_json, _read_json_obj  # noqa: E402  (t2r_extra imports this module only inside functions)
import run_paths  # noqa: E402

MAX_MERGES = 5  # the merge gate's cap per run and per follow-up segment (merge_gate.py)
MAX_SHARDS = 12  # most parallel Security analyst calls one audit may be split into (capture_return.py)
SEVERITIES = {"error", "security", "best-practice", "warning", "hardening"}   # hardening never blocks
# reset-run and end-run run only when hook.sh's `run_control` route set this variable (no permission rule pre-approves that
# route, so the user approves each call); its `t2r_tools` route unsets it, so `t2r_tools -- end-run` cannot reach them
RUN_CONTROL_CMDS = ("reset-run", "end-run")
RUN_CONTROL_ENV = "T2R_RUN_CONTROL"


def out(obj, code=0):
    import next_steps   # the step after this command, when it does not say (next_steps.py)
    print(json.dumps(next_steps.with_next(obj, code), indent=2, ensure_ascii=False))
    sys.exit(code)


def bad(msg):
    print(json.dumps({"error": msg}), file=sys.stderr)
    sys.exit(2)


# ------------------------------------------------------------------ unit names
def covers(audited, unit):
    """True when a unit named in units.json is covered by an auditedUnits list. One rule for the merge gate,
    final-audit and check-analyst: unit names are bare, exactly as in units.json (Detail). An audited entry may
    carry a Flow/ prefix (MainFlow/Detail); that prefix is stripped from the AUDITED side only. Plain string
    comparison, so a name with regex characters (Scr(1), a.b) is safe."""
    if not isinstance(unit, str) or not isinstance(audited, (list, tuple, set)):
        return False
    for a in audited:
        if not isinstance(a, str):
            continue
        if a == unit or ("/" in a and a.split("/", 1)[1] == unit):
            return True
    return False


# ------------------------------------------------------------------ ident
IDENT_MAX = 50  # state-variables.md, "Identifier cap": "OutSystems caps a parameter identifier at 50 characters"

def ident(name, limit=IDENT_MAX):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        bad(f"not an OutSystems identifier: {name!r}")
    return name[:limit]


# ------------------------------------------------------------------ style
# widget-mapping.md, "Widget Style Class Validation": the per-widget table and the one heuristic example the file names.
STYLE_TABLE = {
    "Button": {"Button": ("btn", {}), "Is_Default": ("btn-primary", {"IsDefault": "True"})},
}
STYLE_ANY_WIDGET = {"Heading1": ("heading1", {})}
_LIT = re.compile(r'"((?:[^"]|"")*)"')

def _tokens(s, widget, props):
    lead = " " if s[:1].isspace() else ""
    trail = " " if s[-1:].isspace() and s.strip() else ""
    seen, res = set(), []
    for tok in s.split():
        new, p = STYLE_TABLE.get(widget, {}).get(tok) or STYLE_ANY_WIDGET.get(tok) or (tok, {})
        props.update(p)
        if new not in seen:
            seen.add(new); res.append(new)
    return lead + " ".join(res) + trail

def style(value, widget, in_form=None):
    """Translate every string literal of a Style expression; a value with no quotes is a bare class list. in_form False (the button
    has no Form ancestor in the Reactive dump): IsDefault is not set, because a default button outside a Form is a validation
    warning ("Expected Form") and does nothing in Reactive; the note says so, for the report (Enter-to-submit is lost)."""
    props = {}
    if '"' not in value:
        new = _tokens(value, widget, props)
    else:
        new = _LIT.sub(lambda m: '"' + _tokens(m.group(1), widget, props).replace('"', '""') + '"', value)
    res = {"style": new, "setProperties": props, "changed": new != value or bool(props)}
    if in_form is False and props.pop("IsDefault", None) is not None:
        res["note"] = ("IsDefault not set: the button is in no Form, where Reactive rejects a default button (\"Expected Form\"). "
                       "Enter-to-submit is lost; say so in the report, or wrap the inputs and the button in a Form")
    return res


# ------------------------------------------------------------------ icon
ICON_SIZE = {"Pixels12": "FontSize", "Pixels14": "FontSize", "FontSize": "FontSize",
             "Twotimes": "Twotimes", "Threetimes": "Threetimes", "Fourtimes": "Fourtimes"}

def icon(name, size=None):
    m = re.fullmatch(r"\s*(?:Entities\.)?IconName\.([A-Za-z0-9_]+)\s*", name)
    if not m:
        bad(f"expected Entities.IconName.<x>, got {name!r}")
    res = {"Icon": '"' + m.group(1).replace("_", "-") + '"'}
    if size is not None:
        s = re.fullmatch(r"\s*(?:Entities\.)?IconSize\.([A-Za-z0-9_]+)\s*", size)
        if not s or s.group(1) not in ICON_SIZE:
            bad(f"unknown IconSize {size!r}; widget-mapping.md maps only {sorted(ICON_SIZE)}")
        res["IconSize"] = ICON_SIZE[s.group(1)]
    return res


# ------------------------------------------------------------------ cluster
def signature(msg):
    s = re.sub(r"(?<!\w)'[^']*'", "'<*>'", msg)  # (?<!\w) keeps the apostrophe in "Can't" out of it
    s = re.sub(r'"[^"]*"', '"<*>"', s)
    s = re.sub(r"\b\d+\b", "<n>", s)
    return re.sub(r"\s+", " ", s).strip()

def cluster(items, field):
    groups = {}
    for i, it in enumerate(items):
        if isinstance(it, str):
            msg = it
        elif isinstance(it, dict) and isinstance(it.get(field), str):
            msg = it[field]
        else:
            keys = sorted(it) if isinstance(it, dict) else type(it).__name__
            bad(f"item {i} has no string field {field!r} (has {keys}); pass --field")
        g = groups.setdefault(signature(msg), {"signature": signature(msg), "count": 0, "items": []})
        g["count"] += 1; g["items"].append(i)
    return sorted(groups.values(), key=lambda g: (-g["count"], g["signature"]))


# ------------------------------------------------------------------ fastpath
# data-sensitivity.md, "Security fast-path": the inert-edit whitelist. Deny by default: any mutation not listed here means "audit".
INERT_PROPS = {"Width", "Height", "CustomStyle", "Style", "ExtendedClass", "MarginLeft", "MarginTop",
               "HorizontalPosition", "VerticalPosition", "Name", "Label",
               "IsDefault", "Icon", "IconSize"}
READ_CALLS = {"GetAllDescendantsOfType", "OfType", "Named", "First", "FirstOrDefault", "Single",
              "SingleOrDefault", "Last", "LastOrDefault", "Where", "Select", "Any", "All", "Contains",
              "Count", "ToList", "ToArray", "Equals", "StartsWith", "EndsWith", "Replace", "Trim",
              "Substring", "IndexOf", "Format", "Join", "Concat", "Cast", "Skip", "Take", "OrderBy",
              "ThenBy", "Distinct", "GetType"}
DENY_WORDS = {"Aggregate", "ScreenAggregate", "ScreenAggregates", "CreateScreenAggregate", "AsDatabaseAggregate",
              "CreateSource", "Sources", "CreateFilter", "Filters", "SetCondition", "MaxRecords", "Statement",
              "SQLNode", "ISQLNode", "DataAction", "DataActions", "Entity", "Entities", "Attribute", "Attributes",
              "OutputParameter", "OutputParameters", "CreateOutputParameter", "CreateInputParameter", "DataType",
              "Roles", "Role", "CheckRole", "GetUserId", "Anonymous", "Public", "ClientVariable",
              "ClientVariables", "CreateClientVariable", "ExposedToClientSide", "Session", "ClientSession",
              "References", "ContentSecurityPolicy", "UnescapedExpression", "EscapeContent", "Delete",
              "Current", "GetUser"}

# Names that may be followed by "(" without a receiver: C# keywords and operators that are not calls.
BARE_OK = {"new", "nameof", "if", "for", "foreach", "while", "switch", "catch", "lock", "using", "return", "typeof",
           "sizeof", "default", "checked", "unchecked", "when", "await", "else", "do", "in", "is", "as", "out", "ref"}


def _scan(code, keep_strings=False, as_list=False):
    """Return (code with every string/char literal and comment blanked, the literals' text, saw an interpolated string).
    Scans left to right, so a '//' inside a string is not a comment, and a verbatim string (@"..." where "" is the
    only escape) ends where C# ends it, not at the first backslash-quote. With keep_strings=True the literals stay in
    the first element as written (comments are still blanked), for checks that read string arguments."""
    out, lits, i, n, interp = [], [], 0, len(code), False
    while i < n:
        c = code[i]
        if code.startswith("//", i):
            j = code.find("\n", i)
            i = n if j < 0 else j
            out.append(" ")
            continue
        if code.startswith("/*", i):
            j = code.find("*/", i + 2)
            i = n if j < 0 else j + 2
            out.append(" ")
            continue
        m = re.match(r'(\$@|@\$|\$|@)?"', code[i:i + 3])
        if m:
            pre = m.group(1) or ""
            interp = interp or "$" in pre
            verbatim = "@" in pre
            j = k = i + len(m.group(0))
            while k < n:
                if verbatim and code.startswith('""', k):
                    k += 2
                    continue
                if not verbatim and code[k] == "\\":
                    k += 2
                    continue
                if code[k] == '"':
                    break
                k += 1
            lits.append(code[j:k])
            out.append(code[i:k + 1] if keep_strings else '""')
            i = k + 1
            continue
        if c == "'":
            k = i + 1
            while k < n and code[k] != "'":
                k += 2 if code[k] == "\\" else 1
            lits.append(code[i + 1:k])
            out.append(code[i:k + 1] if keep_strings else "''")
            i = k + 1
            continue
        out.append(c)
        i += 1
    return "".join(out), (lits if as_list else "\n".join(lits)), interp


def literals(code):
    """Every string and char literal of `code` as written, each whole (a verbatim string keeps its newlines)."""
    return _scan(code, as_list=True)[1]


def hides_code(code):
    """True when the scan may disagree with C# about where code ends and text begins: a raw string literal (\"\"\"), whose quotes
    the scan reads as ordinary strings, a backslash outside every literal (a \\u escape in an identifier spells any name), or a
    non-ASCII character outside every literal and comment (C# ignores formatting characters such as U+200B inside an identifier, so
    `Ent<U+200B>ities` is `Entities` to the compiler and a different word to the scan)."""
    nostr = _scan(code)[0]
    return '"""' in code or "\\" in nostr or any(ord(c) > 127 for c in nostr)


def fastpath(code):
    reasons = []
    nostr, lits, interp = _scan(code)
    if not nostr.strip():
        reasons.append("empty code (or only comments): nothing to check")
    if interp:
        reasons.append('interpolated string ($"...") can hide calls inside {}')
    if hides_code(code):
        reasons.append('a raw string literal (""") or a backslash outside a literal (\\u escape in a name) can hide code from the scan')
    if TUPLE_SET.search(nostr):
        reasons.append("a tuple / deconstruction assignment ((a.X, b.Y) = ...) sets members the whitelist cannot see")
    reasons += widget_value_problems(code)
    # Words come from code AND literals (a data reference inside a Style string counts); an interface type I<Name>
    # counts as <Name>, so GetAllDescendantsOfType<IEntity>() hits "Entity".
    raw = set(re.findall(r"[A-Za-z_]\w*", nostr + " " + lits))
    words = raw | {w[1:] for w in raw if len(w) > 2 and w[0] == "I" and w[1].isupper()}
    hit = sorted(words & DENY_WORDS)
    if hit:
        reasons.append(f"touches {', '.join(hit)} (data source, filter, entity, role, boundary or deletion)")
    if re.search(r"\.\s*@", nostr):
        reasons.append("verbatim identifier after a dot (x.@Name) hides the member name from the whitelist")
    if re.search(r"@[A-Za-z_]", nostr):
        reasons.append("verbatim identifier (@name) is not on the whitelist")
    for m in re.finditer(r"(?<![\w.@])([A-Za-z_]\w*)\s*(?:<[^<>()]*>)?\s*\(", nostr):
        name = m.group(1)
        if name in BARE_OK or re.search(r"\bnew\s+(?:[\w.]+\s*\.\s*)?$", nostr[:m.start()]):
            continue
        reasons.append(f"calls {name}() without a receiver, which is not on the whitelist")
    for m in re.finditer(r"\.(\w+)\s*(?:<[^<>()]*>)?\s*\(", nostr):
        name = m.group(1)
        if name in READ_CALLS:
            continue
        if name == "SetArgumentValue":
            continue  # checked below
        reasons.append(f"calls .{name}(), which is not on the whitelist")
    for m in re.finditer(r"\.(\w+)\s*(?:<<|>>|\?\?|[+\-*/|&^%])?=(?!=)", nostr):
        if m.group(1) not in INERT_PROPS:
            reasons.append(f"sets .{m.group(1)}, which is not on the whitelist")
    for m in re.finditer(r"\bnew\s+(?!\[\]|string\s*\[|List\s*<\s*string\s*>)([\w.]+)", nostr):
        reasons.append(f"constructs {m.group(1)}")
    # The one inert argument rebind the rules name: List_Counter StartIndex (pagination.md).
    # The arguments are string literals, so this reads the scan with strings kept and comments blanked (comment text
    # such as /* Named("StartIndex") */ must not satisfy the check).
    kept = _scan(code, keep_strings=True)[0]
    for m in re.finditer(r"SetArgumentValue\s*\((.*?)\)\s*;", kept, flags=re.S):
        args = m.group(1)
        if not (re.search(r'Named\s*\(\s*"StartIndex"\s*\)', args) and '"List_Navigation_GetStartIndex(' in args):
            reasons.append("SetArgumentValue other than the List_Counter StartIndex rebind (pagination.md)")
    if "SetArgumentValue" in nostr and not re.search(r"SetArgumentValue\s*\(.*?\)\s*;", kept, flags=re.S):
        reasons.append("SetArgumentValue call could not be parsed")
    reasons = list(dict.fromkeys(reasons))
    return {"fastPath": not reasons, "reasons": reasons or ["only inert UI property sets / the StartIndex rebind"]}


# ------------------------------------------------------------------ cache-bust
BUNDLE = re.compile(r"(\.controller\.js|\.mvc\.js)$", re.I)

def _bundles(p):
    try:
        urls = json.loads(Path(p).read_text(encoding="utf-8")).get("scriptUrls")
    except (OSError, ValueError, AttributeError) as e:
        bad(f"cannot read scriptUrls from {p}: {e}")
    if not isinstance(urls, list):
        bad(f"{p}: scriptUrls must be a list")
    return sorted({u for u in urls if isinstance(u, str) and BUNDLE.search(u.split("?", 1)[0].split("#", 1)[0])})

def cache_bust(current, previous):
    cur = _bundles(current)
    if not cur:
        out({"error": "no controller.js / .mvc.js script requests recorded; the URL format differs from what this check expects"}, 3)
    if previous is None:
        out({"fresh": True, "baseline": True, "bundles": len(cur)}, 0)
    if not Path(previous).is_file():
        bad(f"--previous {previous} does not exist: omit --previous on the first pass, pass the earlier pass's results.json after that")
    prev = _bundles(previous)
    changed = sorted(set(cur) - set(prev))
    out({"fresh": bool(changed), "changed": changed[:20], "bundles": len(cur)}, 0 if changed else 1)


# ------------------------------------------------------------------ check-runtime
# The sensitive-key probe (runtime-testing.md). It looks at the LAST segment of a key's path: an exact name, or a name
# that ends in one of the four words. T2R_ALLOW_KEYS (comma list, exact names) lets the user clear a legitimate field.
SENS_EXACT = re.compile(r"^(password|passwd|pwd|salt|securitystamp|secret|apikey)$", re.I)
SENS_SUFFIX = re.compile(r"(password|token|secret|apikey)$", re.I)

def sensitive(key, allow=None):
    segs = [x for x in re.split(r"[./\[\]]+", str(key)) if x]
    last = segs[-1] if segs else ""
    if allow is None:
        allow = {a.strip().lower() for a in os.environ.get("T2R_ALLOW_KEYS", "").split(",") if a.strip()}
    if last.lower() in allow:
        return False
    return bool(SENS_EXACT.search(last) or SENS_SUFFIX.search(last))

def _covers(name, screen):
    """A behavior covers a screen when its name is screen:<Name>, or screen:<Name> followed by a non-identifier
    character (screen:Items, screen:Items:row click); screen:ItemsEdit does not cover Items."""
    p = f"screen:{screen}"
    return name == p or (name.startswith(p) and not (name[len(p)].isalnum() or name[len(p)] == "_"))


def _sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _norm(p, windows=None):
    """A path for comparing two spellings of one file. On Windows the Git Bash forms name the same file as the native ones: /c/Users/x and
    /tmp/x (the scratch dir `mktemp -d` makes) are C:/Users/x and the temp folder's x. A tester that returned /tmp/... made check-runtime
    call a good pass untrusted and cost a hand-back round."""
    s = str(p or "").replace("\\", "/").strip()
    if (os.name == "nt") if windows is None else windows:
        m = re.match(r"^/([A-Za-z])/(.*)$", s)
        if m:
            s = f"{m.group(1)}:/{m.group(2)}"
        elif s == "/tmp" or s.startswith("/tmp/"):
            import tempfile
            s = tempfile.gettempdir().replace("\\", "/") + s[4:]
    return s.lower()


def _tester_returns(rdir):
    """[(path, parsed)] of the runtime tester's hook-saved returns in rdir, rounds of a resumed tester included."""
    got = []
    for p in sorted(Path(rdir).glob("t2r-runtime-tester-*.json")) if Path(rdir).is_dir() else []:
        v = read_json(p)
        if isinstance(v, dict):
            got.append((p, v))
    return got


def tester_return_for(results_p, ret_p, rdir):
    """(path, note) of the tester return that describes results_p: ret_p when its resultsPath names the results file, else the
    return in rdir whose resultsPath does (a resumed tester hands back once per pass, and the manager passed an earlier one). path
    is None when no saved return names it."""
    want = _norm(results_p)
    have = _tester_returns(rdir)
    names = lambda v: _norm(v.get("resultsPath")) == want
    if ret_p:
        v = read_json(ret_p)
        if isinstance(v, dict) and (names(v) or not v.get("resultsPath")):
            return Path(ret_p), None   # it names these results, or makes no claim about which pass it describes
    hit = [(p, v) for p, v in have if names(v)]
    if hit:
        p = max(hit, key=lambda x: x[0].stat().st_mtime)[0]
        return p, (f"tester return {p.name} was used: it is the one whose resultsPath is this results.json"
                   + (f" ({Path(ret_p).name} describes another pass)" if ret_p else ""))
    return None, None


# A behaviour that failed because the driver itself broke (the browser closed, Playwright missing) says nothing about the module.
DRIVER_ERROR = re.compile(r"Target (?:page, context or browser has been )?closed|Browser has been closed|browser has disconnected|"
                          r"Executable doesn't exist|browserType\.launch", re.I)


def _signature(text):
    """A failure's assertion, comparable across passes: lower case, URLs and numbers blanked, at most 160 characters."""
    t = re.sub(r"https?://\S+", "<url>", str(text).lower())
    return re.sub(r"\s+", " ", re.sub(r"\d+", "#", t)).strip()[:160]


def _screen_of(name):
    parts = name.split(":")
    return parts[1] if parts[0] == "screen" and len(parts) > 1 and parts[1] else name


# Third-party hosts an app loads from as a matter of course (web fonts, public CDNs, the platform's own): a request to one that the
# driver's origin lock aborted is the harness's doing. A request to any other host (and not to a host the user listed in
# ~/.t2r/runtime.json) is the app sending something off its origin: a crossOrigin:<host> ledger key, never harness.
HARNESS_HOSTS = {"fonts.googleapis.com", "fonts.gstatic.com", "use.fontawesome.com", "cdnjs.cloudflare.com", "cdn.jsdelivr.net",
                 "unpkg.com"}
HARNESS_HOST_SUFFIXES = (".outsystems.com", ".outsystemsenterprise.com", ".outsystemscloud.com", ".outsystems.app")


def _user_hosts():
    """The hosts in the user's settings file (run_paths.runtime_config: ~/.t2r/runtime.json; appBaseUrl, allowedHosts), lower case;
    empty when it is missing or unreadable."""
    c = read_json(run_paths.runtime_config())
    if not isinstance(c, dict):
        return set()
    hosts = {h.strip().lower() for h in c.get("allowedHosts") or [] if isinstance(h, str) and h.strip()}
    m = re.match(r"^https?://([^/:?#]+)", str(c.get("appBaseUrl") or ""), re.I)
    return hosts | ({m.group(1).lower()} if m else set())


def _url_host(u):
    m = re.match(r"^[a-z][\w+.-]*://(?:[^/@?#]*@)?(\[[^\]]*\]|[^/:?#]+)", str(u), re.I)
    return m.group(1).lower() if m else None


def _harness_host(h, user):
    return bool(h) and (h in HARNESS_HOSTS or h in user or h.endswith(HARNESS_HOST_SUFFIXES))


LOAD_FAILED = re.compile(r"^Failed to load resource:.*\[(\S+)\]\s*$", re.I)


def _module_path(url):
    """The path of a URL below its module's root, lower case (https://h/App_Reactive/fonts/a.woff -> fonts/a.woff), or None."""
    m = re.match(r"^[a-z][\w+.-]*://[^/?#]+/+([^/?#]+)/+([^?#]+)", str(url or ""), re.I)
    return m.group(2).lower() if m else None


def _failure_id(status, url):
    """"<status> <module-relative path>" (404 fonts/a.woff), or None: a failure is the same only with the same status and resource."""
    q = _module_path(url)
    try:
        s = int(status)
    except (TypeError, ValueError):
        return None
    return f"{s} {q}" if q and 100 <= s <= 599 else None


def traditional_failed(diff):
    """"<status> <path>" for each resource the Traditional app failed to load during a paired capture (drive.js
    traditionalFailedResponses)."""
    rows = diff.get("traditionalFailedResponses") if isinstance(diff, dict) else None
    return {q for q in (_failure_id(r.get("status"), r.get("url")) for r in rows or [] if isinstance(r, dict)) if q}


def _inherited_error(e, trad_failed):
    """A console error that is only a failed resource load the Traditional app has as well: the same status for the same path (a
    font file neither module holds answers 404 in both). It is the Traditional app's, not a defect of the conversion. A different
    status (a Reactive 500 where Traditional answered 404) is the Reactive app's own."""
    m = LOAD_FAILED.match(str(e).strip())
    st = re.search(r"status of (\d{3})\b", str(e)) if m else None
    q = _failure_id(st.group(1), m.group(1)) if st else None
    return bool(q) and q in trad_failed


def _runtime_keys(res, by, failures, problems, trad_failed=(), inherited=None):
    """Split a pass's failures into ledger keys and test-harness artefacts. Returns (harness, the console errors that are the app's,
    {ledger key: failure signature} for failed behaviours and console keys). A console error that names a request the driver's
    origin lock aborted on a HARNESS_HOSTS host (a web font, a public CDN) is the harness's doing; one to any other host is the app
    sending something off its origin, a crossOrigin:<host> key (and the pass fails); so is a behaviour that failed with a driver
    error (it also makes the pass untrusted: re-run the tester). Console errors are their own key family, console:<Screen>, taken
    from the behaviour drive.js was running when they were logged (`console` on each behaviour), so a behaviour key fails only on
    its own assertion; errors logged outside every behaviour are console:unattributed. `failures` loses the harness behaviours.
    A failed resource load of a path the Traditional app also fails to load (`trad_failed`, from the paired capture) is inherited:
    it opens no key and goes to `inherited` (a list, when given)."""
    aborted = [u for u in res.get("abortedRequests") or [] if isinstance(u, str) and u]
    user = _user_hosts()
    benign = [u for u in aborted if _harness_host(_url_host(u), user)]
    foreign = [u for u in aborted if u not in benign]
    ours = lambda e: any(u in str(e) for u in aborted)
    harness, keys = [], {}
    for h in sorted({_url_host(u) or "unparsed" for u in foreign}):
        keys[f"crossOrigin:{h}"] = "the app requested another origin (aborted by the driver)"
    for name in list(failures):
        err = by[name].get("error")
        if isinstance(err, str) and DRIVER_ERROR.search(err):
            failures.remove(name)
            harness.append(f"harness:{name}: driver error ({err[:120]})")
            problems.append(f"{name}: failed with a driver error, not an app error ({err[:120]}): re-run the tester")
        else:
            keys[name] = _signature(err or "returned false")
    errs = []
    for e in res.get("consoleErrors") or []:
        if any(u in str(e) for u in benign):
            harness.append(f"harness:console: {str(e)[:160]} (a request the driver blocked)")
        elif ours(e):
            continue   # names a foreign request: its crossOrigin:<host> key carries it
        elif _inherited_error(e, trad_failed):
            if inherited is not None and str(e) not in inherited:
                inherited.append(str(e))
        else:
            errs.append(e)
    seen, groups = set(), {}
    for b in res["behaviors"]:
        con = b.get("console") if isinstance(b, dict) and isinstance(b.get("name"), str) else None
        for e in con if isinstance(con, list) else []:
            if _inherited_error(e, trad_failed):
                seen.add(str(e))
            elif not ours(e):
                groups.setdefault(f"console:{_screen_of(b['name'])}", []).append(e)
                seen.add(str(e))
    rest = [e for e in errs if str(e) not in seen]
    if rest:
        groups["console:unattributed"] = rest
    for k, es in groups.items():
        keys[k] = _signature(" | ".join(sorted({_signature(e) for e in es})))
    return harness, errs, keys


CAPTURE_KEY = "visual:capture:"
TESTER_VERDICTS = ("defect", "check-bug", "harness", "expected")


def check_runtime(results_p, ret_p, since, screens_p):
    ret_p, switch = _runtime_return(results_p, ret_p)
    def load(p):
        try:
            return json.loads(Path(p).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            bad(f"cannot read {p}: {e}")
    res, ret = load(results_p), load(ret_p)
    screens = load(screens_p)
    pre_notes = [switch] if switch else []
    if not isinstance(screens, list) or not all(isinstance(x, str) and x for x in screens):
        bad(f"{screens_p}: expected a JSON list of screen names")
    problems, failures, coverage, notes, not_run = [], [], [], list(pre_notes), []
    if not isinstance(ret, dict) or ret.get("capturedBy") != "hook" or ret.get("unparsed"):
        problems.append("the tester return is not the file the hook captured (capturedBy is not \"hook\", or it was unparsed): "
                        "pass the file from <run>/returns/, not a copy the manager wrote")
    if not isinstance(res, dict) or not isinstance(res.get("behaviors"), list):
        bad(f"{results_p}: expected {{behaviors: [...], consoleErrors: [...], scriptUrls: [...], sensitiveKeys: [...]}}")
    if since is not None and os.stat(results_p).st_mtime < since:
        problems.append(f"{results_p} predates the last merge: it is from an earlier run")
    if res.get("blocked"):
        if not problems:   # a stale results file or a return the hook did not capture is no pass of this run
            _keep_pass(results_p, res, screens, {"verdict": "blocked", "reason": res["blocked"], "kind": res.get("blockedKind") or "unspecified",
                                                 "resultsSha256": _sha256(results_p)})
        out({"verdict": "blocked", "reason": res["blocked"], "kind": res.get("blockedKind") or "unspecified"}, 4)
    if res.get("trialCss"):
        problems.append(f"{results_p} is a CSS trial (T2R_TRY_CSS): its Reactive pages carried CSS that is in no module, so it is never a "
                        "runtime pass; read its capture with visual-packet, apply the CSS that worked, publish, and run a pass without it")
    if res.get("passMode") == "probe":
        problems.append(f"{results_p} is a probe (T2R_PASS_MODE=probe): a look at what the app does now, never a runtime pass; run a "
                        "behaviour or visual pass for the verdict")
    if res.get("only"):
        problems.append(f"{results_p} is a T2R_ONLY re-check (only {str(res['only'])[:80]}): it holds part of the behaviors and is not the pass's "
                        "verdict; the tester hands back the results.json of its complete run")
    try:
        import t2r_extra
        allowed = t2r_extra.data_mode(_run_dir())
    except Exception:
        allowed = "own"
    ran = res.get("dataMode") if res.get("dataMode") in ("readonly", "own") else "own"
    if ran == "own" and allowed == "readonly":
        problems.append("the results say the pass was allowed to create data, but the user chose to touch no data (tester-data.json says "
                        f"{allowed}): the pass is not trusted")
    if allowed == "none":
        problems.append("the user declined runtime testing (tester-data.json): no runtime pass is run or checked")
    changes = [c for c in (res.get("changes") or []) if isinstance(c, dict)]
    if allowed == "readonly" and changes:
        problems.append(f"{len(changes)} data change(s) (e.g. {changes[0].get('kind')} {str(changes[0].get('record'))[:60]!r}), although the user "
                        "chose to touch no data: the pass is not trusted and the record is listed in § 9")
    elif allowed == "own":
        foreign = [c for c in changes if not str(c.get("record", "")).lower().startswith("t2r_test_")]
        if foreign:
            problems.append(f"{len(foreign)} change(s) to a record that is not a t2r_test_ record (e.g. {foreign[0].get('kind')} {str(foreign[0].get('record'))[:60]!r}), "
                            "although the user allowed only what the tester creates: the pass is not trusted and the record is listed in § 9")
    if not res["behaviors"] or (not any(isinstance(b, dict) and b.get("skipped") is not True for b in res["behaviors"])):
        coverage.append("results.json has no behaviors: nothing was tested")
    by = {}
    for b in res["behaviors"]:
        if isinstance(b, dict) and b.get("skipped") is True and isinstance(b.get("name"), str):
            if not isinstance(b.get("reason"), str) or not b["reason"].strip():
                problems.append(f"{b['name']}: marked skipped with no reason")
            else:
                not_run.append({"name": b["name"], "reason": b["reason"]})
            continue
        if not isinstance(b, dict) or not isinstance(b.get("name"), str) or not isinstance(b.get("pass"), bool):
            bad(f"{results_p}: each behavior needs a string name and a boolean pass (or skipped: true with a reason)")
        by[b["name"]] = b
        shot = b.get("screenshot")
        if not shot or not Path(shot).is_file() or Path(shot).stat().st_size == 0:
            problems.append(f"{b['name']}: screenshot {shot!r} missing or empty")
        elif since is not None and Path(shot).stat().st_mtime < since:
            problems.append(f"{b['name']}: screenshot predates the last merge")
        if not b["pass"]:
            failures.append(b["name"])
    claimed = ret.get("perBehavior") if isinstance(ret, dict) else None
    if not isinstance(claimed, list):
        problems.append("tester return has no perBehavior list")
        claimed = []
    names, overclaimed = set(), []
    for c in claimed:
        n = c.get("name") if isinstance(c, dict) else None
        names.add(n)
        if n in {x["name"] for x in not_run}:
            continue
        if n not in by:
            problems.append(f"tester reports {n!r}, which the script did not run")
        elif c.get("pass") is True and by[n]["pass"] is False:
            # the safe direction: the script's failure stands (a re-check the tester ran into another results file is not this pass),
            # so the pass is still judged; one claimed failure the script passed would hide a defect and keeps the pass untrusted
            overclaimed.append(n)
        elif c.get("pass") is not by[n]["pass"]:
            problems.append(f"{n}: tester says pass={c.get('pass')!r}, script recorded {by[n]['pass']}")
    for n in by:
        if n not in names:
            problems.append(f"{n}: recorded by the script but missing from the tester's return")
    if overclaimed:
        notes.append(f"the tester reports {', '.join(overclaimed)[:200]} as passing, but the results.json at resultsPath recorded a failure: "
                     "the script's result stands. A re-check the tester ran (T2R_ONLY) wrote another results file and is not this pass: "
                     "read its `why`, and confirm the behaviour in the next pass's brief")
    # the tester's verdict on each failure (agent file: defect, check-bug, harness or expected, with a one-line why) and what the check
    # observed: evidence for the manager, never a closed key (only check-runtime decides harness, and the manager a check-bug)
    verdicts = []
    for c in claimed:
        n = c.get("name") if isinstance(c, dict) else None
        if n not in by or by[n]["pass"] is not False:
            continue
        v = c.get("verdict") if c.get("verdict") in TESTER_VERDICTS else None
        verdicts.append({"name": n, "verdict": v or "none", **({"why": str(c["why"])[:300]} if c.get("why") else {}),
                         **({"observed": str(by[n]["observed"])[:300]} if by[n].get("observed") is not None else {})})
    if any(v["verdict"] == "none" for v in verdicts):
        notes.append("the tester gave no verdict (defect, check-bug, harness or expected) for "
                     f"{', '.join(v['name'] for v in verdicts if v['verdict'] == 'none')[:200]}: read their screenshots")
    bugs = [v["name"] for v in verdicts if v["verdict"] == "check-bug"]
    if bugs:
        notes.append(f"the tester judges {len(bugs)} failure(s) a check that asserted the wrong thing ({', '.join(bugs)[:200]}): read the "
                     "screenshot; when it shows the behaviour working, rewrite the check from its observed value in the next brief, and when "
                     "the check still fails that way at the end, `t2r_tools check-bug <key> --evidence <screenshot> --reason ...` (runtime-pass.md)")
    missing = [s for s in screens if not any(_covers(n, s) for n in by)]
    if missing and by:
        coverage.append(f"screens with no behavior named screen:<Name>: {missing}")
    if by and not (isinstance(res.get("dataResponses"), int) and res["dataResponses"] > 0):
        reqs = res.get("dataRequests")
        if not isinstance(reqs, int):
            reqs = sum(1 for u in res.get("scriptUrls") or [] if isinstance(u, str) and "/screenservices/" in u)
        if reqs == 0:
            notes.append("no screen-data requests were made (no /screenservices/ traffic), so the sensitive-key probe had nothing to check")
        else:
            problems.append("the sensitive-key probe saw no screen-data responses although the app made screen-data requests, so it checked nothing")
    # paths the Traditional app fails to load too (this pass's paired capture, else the ones an earlier pass saved): a Reactive
    # console error for one of them is inherited, not a key
    vd0 = Path(results_p).parent / "visual" / "visual-diff.json"
    trad_failed = set(_read_json_obj(_run_dir() / "runtime-check.json").get("traditionalFailed") or [])
    if vd0.is_file():
        try:
            trad_failed |= traditional_failed(json.loads(vd0.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    inherited = []
    harness, errs, keys_by = _runtime_keys(res, by, failures, problems, trad_failed, inherited)
    if inherited:
        notes.append(f"{len(inherited)} console error(s) are failed loads of paths the Traditional app fails to load too (inherited, "
                     f"no key; § 9 lists them as inherited): {'; '.join(inherited)[:300]}")
    only_role_errors = bool(errs) and all(re.search(r"role required|NotRegistered|not authorized", str(e), re.I) for e in errs)
    if only_role_errors:
        notes.append("every console error is a role or not-registered error: the browser session is probably not signed in, so the screen results say nothing about the module")
    if by and "login" not in by:
        notes.append("no behavior named login: nothing proves the run was signed in")
    hits = [k for k in (res.get("sensitiveKeys") or []) if sensitive(k.get("key", "") if isinstance(k, dict) else k)]
    # A key whose value was empty in every response is blanked at its producer (data-sensitivity.md, the interim fix): nothing leaves
    # the server, so it passes and is reported. A hit with a value, or with no `empty` field, still fails.
    leaking = {(k.get("key") if isinstance(k, dict) else k) for k in hits if not (isinstance(k, dict) and k.get("empty") is True)}
    keys = [k for k in hits if (k.get("key") if isinstance(k, dict) else k) in leaking]
    blanked = sorted({k.get("key") for k in hits if isinstance(k, dict)} - leaking)
    if blanked:
        notes.append(f"sensitive keys present but empty in every response (blanked at the producer, not a leak): {blanked}; a narrow "
                     "output structure would remove the keys themselves")
    if res.get("enterDidNotSubmitLogin") is True:
        notes.append("DEFECT of the Login screen: pressing Enter in the sign-in form does not submit it (the inputs are not in a Form widget with a default "
                     "button); the driver signed in with the button, so the other results stand. Fix the Login screen like any finding")
    sl = res.get("sleeps")
    if isinstance(sl, dict) and isinstance(sl.get("long"), int) and sl["long"] > 0:
        notes.append(f"the checks slept {sl.get('long')} time(s) a second or more ({round((sl.get('ms') or 0) / 1000)} s of fixed sleeps in all): the next pass "
                     "should use go() / settle() / screen(), which wait for the page, not for a clock")
    login_defect = res.get("loginDefect") if isinstance(res.get("loginDefect"), str) else None
    if login_defect:
        notes.append(f"the app's own login flow failed ({login_defect}): treat it as a defect of the module's Login, not as the environment")
    elif "login" in by and by["login"]["pass"] is False and not problems:
        _keep_pass(results_p, res, screens, {"verdict": "blocked", "reason": "the login check failed: there was no signed-in session",
                                             "kind": res.get("blockedKind") or "login", "resultsSha256": _sha256(results_p)})
        out({"verdict": "blocked", "reason": "the login check failed, so the screen results are not meaningful: there was no signed-in session",
             "kind": res.get("blockedKind") or "login", "failedBehaviors": failures[:10], "consoleErrors": errs[:5], "sensitiveKeys": keys[:20], "notes": notes}, 4)
    elif only_role_errors and failures and not problems:
        # whatever the tester claimed about login: failures plus nothing but role errors is a session that never signed in
        _keep_pass(results_p, res, screens, {"verdict": "blocked", "reason": "every failure comes with a role error: probably not signed in",
                                             "kind": "role-errors", "resultsSha256": _sha256(results_p)})
        out({"verdict": "blocked", "reason": "every failure comes with a role error: the browser session is probably not signed in (or the test user lacks the roles)",
             "kind": "login", "failedBehaviors": failures[:10], "consoleErrors": errs[:5], "sensitiveKeys": keys[:20], "notes": notes}, 4)
    for k in sorted({k.get("key") if isinstance(k, dict) else k for k in keys}):
        keys_by[f"sensitive:{k}"] = "sensitive"
    wide = _wide_later_pass(screens, len(by), _sha256(results_p))
    if wide:
        notes.append(wide)
    cross = sorted(k for k in keys_by if k.startswith("crossOrigin:"))
    # A visual pass (T2R_PASS_MODE=visual, after style-only applies) only opens the screens: a key of the newest pass stays open unless
    # this pass ran its behaviour and it passed, so a check that was not run never looks fixed (ledger, segment progress)
    mode = "visual" if res.get("passMode") == "visual" else "behaviour"
    # What the paired capture could not see (visual_parity.capture_problems): a failed opener, a stopped capture, a popup seen only empty.
    # Each is a visual:capture: key, so the pass stays open until a capture sees it; a pass with no capture keeps the last pass's keys.
    vd = Path(results_p).parent / "visual" / "visual-diff.json"
    if vd.is_file():
        try:
            import visual_parity
            diff = json.loads(vd.read_text(encoding="utf-8"))
            for k, why in visual_parity.capture_problems(diff, diff.get("spec") if isinstance(diff, dict) else None).items():
                keys_by[k] = _signature(why)
                notes.append(f"{k}: {why}")
        except (OSError, ValueError) as e:
            problems.append(f"{vd} cannot be read ({e}): the paired capture of this pass is unusable; re-run it")
    carried = [] if vd.is_file() else sorted(k for k in _newest_pass_keys() if k.startswith(CAPTURE_KEY) and k not in keys_by)
    if carried:
        notes.append(f"no paired capture in this pass: {len(carried)} capture problem(s) of the last pass stay open ({', '.join(carried[:3])})")
    if mode == "visual":
        ran_ok = {n for n, b in by.items() if b.get("pass") is True}
        carried = sorted(set(carried) | {k for k in _newest_pass_keys() if k not in keys_by and k not in ran_ok
                                         and not (vd.is_file() and k.startswith(CAPTURE_KEY))})   # this pass's capture decides those
        if carried:
            notes.append(f"a visual pass: {len(carried)} open key(s) of the last pass were not re-checked and stay open ({', '.join(carried[:5])}); "
                         "the next behaviour pass decides them")
    unseen = sorted(k for k in keys_by if k.startswith(CAPTURE_KEY))
    bad_run = bool(failures or errs or keys or coverage or cross or carried or unseen)
    verdict = {"verdict": "untrusted" if problems else ("fail" if bad_run else "pass"),
               "problems": problems, "coverageProblems": coverage, "missingScreens": missing, "notRun": not_run, "notes": notes,
               "failedBehaviors": failures, "testerVerdicts": verdicts[:30], "consoleErrors": errs[:20],
               "failedResponses": [r for r in res.get("failedResponses") or [] if isinstance(r, dict)][:20],
               "sensitiveKeys": keys[:20], "loginDefect": login_defect,
               "ledgerKeys": sorted(set(keys_by) | set(carried)), "crossOrigin": [k.split(":", 1)[1] for k in cross], "harness": harness[:20],
               "resultsSha256": _sha256(results_p), "passMode": mode, **({"carriedKeys": carried} if carried else {}),
               **({"inheritedConsole": inherited[:20]} if inherited else {}),
               **({"traditionalFailed": sorted(trad_failed)[:100]} if trad_failed else {})}
    _save_runtime_check(results_p, verdict, None if problems else keys_by, {"mode": mode, "screens": screens[:60], "carried": carried})
    _keep_pass(results_p, res, screens, verdict)
    out(verdict, 2 if problems else (1 if bad_run else 0))


LATER_PASS_BEHAVIORS = 15   # a later pass confirms each fix with one behavior (about ten) and covers the scoped screens


def _wide_later_pass(screens, ran, sha):
    """A note when this is a later pass (an earlier pass of the run was checked pass or fail, runtime/pass-<k>.json) and it was not
    narrowed: it ran the full screen list with no screens-scope.json written since the last merge, or far more behaviors than a
    later pass needs. Each full sweep costs 10 to 20 minutes (SKILL.md section 8, "Later passes")."""
    try:
        run = _run_dir()
        rdir = run / "runtime"
        earlier = [p for p in rdir.glob("pass-*.json") if (lambda v: v.get("verdict") in ("pass", "fail") and v.get("resultsSha256") != sha)(_read_json_obj(p))] if rdir.is_dir() else []
        if not earlier:
            return None
        full = read_json(run / "screens.json")
        ml, sc = run / "merges.log", run / "screens-scope.json"
        scoped = sc.is_file() and (not ml.is_file() or sc.stat().st_mtime > ml.stat().st_mtime)
        if not scoped and isinstance(full, list) and full and set(screens) >= set(full):
            return (f"a later pass that ran every screen ({len(screens)}): run `runtime-scope` after each merge and pass its "
                    "screens-scope.json to the tester and as --screens, with one behavior per fix of the iteration (SKILL.md section 8, "
                    "\"Later passes\"); a full sweep only when runtime-scope says so")
        if ran > max(LATER_PASS_BEHAVIORS, 2 * len(screens) + 5):
            return (f"a later pass that ran {ran} behaviors on {len(screens)} screen(s): the brief names one behavior per fix of the "
                    "iteration (about ten), not the checks of pass 1")
    except Exception:
        return None
    return None


def _keep_pass(results_p, res, screens, verdict):
    """A compact copy of this pass in <run>/runtime/ (run_docs.save_runtime_pass): its results.json lives in the scratch folder.
    A CSS trial (its pages carried CSS that is in no module) and a probe are never a runtime pass, blocked or not: they are not kept,
    so the run's documents never report them as the module's last pass and the apply guard never counts one as a blocked pass."""
    if isinstance(res, dict) and (res.get("trialCss") or res.get("passMode") == "probe"):
        return
    try:
        import run_docs
        run = _run_dir()
        if run.is_dir():
            run_docs.save_runtime_pass(run, results_p, res, verdict, screens, _covers)
    except Exception as e:
        print(f"runtime pass not kept ({e!r})", file=sys.stderr)


# ------------------------------------------------------------------ slice
def _mentions(text, names):
    return any(re.search(rf"(?<![A-Za-z0-9]){re.escape(n)}s?(?![A-Za-z0-9])", text) for n in names)

def slice_rules(md, names, always_until="### Data Display Widgets"):
    """Keep the general sections, every table row whose first cell names a widget, and every ###/#### section
    whose heading names one. A section heading, group label and table header are kept only above a kept row."""
    lines = md.replace("\r\n", "\n").split("\n")
    try:
        cut = next(i for i, l in enumerate(lines) if l.startswith(always_until))
    except StopIteration:
        bad(f"format changed: no {always_until!r} heading")
    keep = lines[:cut]
    h3, h3_out, label = None, False, None
    i, section_on = cut, False

    def emit_h3():
        nonlocal h3_out
        if h3 and not h3_out:
            keep.extend(["", h3]); h3_out = True

    while i < len(lines):
        l = lines[i]
        if l.startswith("### "):
            h3, h3_out, label = l, False, None
            section_on = _mentions(l, names)
            if section_on:
                emit_h3()
            i += 1; continue
        if l.startswith("#### "):
            section_on = _mentions(l, names)
            if section_on:
                emit_h3(); keep.extend(["", l])
            i += 1; continue
        if section_on:
            keep.append(l); i += 1; continue
        if l.startswith("|") and i + 1 < len(lines) and re.match(r"\|\s*-", lines[i + 1]):
            header = [l, lines[i + 1]]; i += 2; rows = []
            while i < len(lines) and lines[i].startswith("|"):
                if _mentions(lines[i].split("|")[1], names):
                    rows.append(lines[i])
                i += 1
            if rows:
                emit_h3(); keep.extend([""] + ([label] if label else []) + header + rows)
            continue
        if re.fullmatch(r"[A-Z][^|]*:\s*", l):
            label = l
        i += 1
    return "\n".join(keep).rstrip() + "\n"


# ------------------------------------------------------------------ run folder
def _project():
    p = Path(run_paths.env_project() or ".").resolve()
    # a command run from inside t2r-runs/ (a run folder, a module folder) still finds the project
    return run_paths.project_of(p / "_") if run_paths.RUNS_DIR in (c.lower() for c in p.parts) else p

def _run_dir():
    """The current run folder, <project>/t2r-runs/<module folder>/run (t2r-runs/current.json); a path that does not exist when no
    run was started."""
    return run_paths.current_or_placeholder(_project())

def _same(a, b):
    return os.path.normcase(str(a)) == os.path.normcase(str(b))

def slice_out_path(out_arg):
    """--out may only be <run>/wm-<name>.md. The command is pre-approved, so it must not be able to
    overwrite the gate's counters, the skill's scripts or any other file."""
    run = _run_dir().resolve()
    dst = Path(out_arg).resolve()
    if not _same(dst.parent, run) or not re.fullmatch(r"wm-[\w.-]+\.md", dst.name):
        bad(f"--out must be a file named wm-<name>.md directly inside {run}")
    return dst

def _count_lines(p):
    try:
        return len([l for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]) if p.is_file() else 0
    except (OSError, ValueError):
        return 0

def _state_dir(run=None):
    """The merge counter of a run (the current one by default): <module folder>/state."""
    return run_paths.state_dir(run if run is not None else _run_dir())

def merges_spent(run):
    """The cap counter: the larger of the run folder's merges.log and the gate's own state/gate-passes.log
    (which lives outside the run folder, so deleting the run folder does not reset it)."""
    return max(_count_lines(run / "merges.log"), _count_lines(_state_dir(run) / "gate-passes.log"))

def _retry(fn, tries=8):
    """Windows can refuse a rename or delete for a moment while another process (a scanner, an indexer, a test running
    in parallel) holds a handle inside the folder; try a few times before giving up."""
    for k in range(tries):
        try:
            return fn()
        except OSError:
            if k == tries - 1:
                raise
            time.sleep(0.25)


def _write_json(p, obj):
    p.write_text(json.dumps(obj, indent=2), encoding="utf-8")

KEY_RE = re.compile(r"[\w.-]{1,64}")
GUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

def _module_key_arg(key):
    if key is not None and not KEY_RE.fullmatch(key):
        bad("--module-key must be the Reactive module's key (letters, digits, '-', '_' and '.', at most 64 characters)")
    return key

def _own_key(run):
    """The key a run folder names in module.json (reset-run writes it), or None."""
    key = _read_json_obj(run / "module.json").get("key")
    return key if isinstance(key, str) and KEY_RE.fullmatch(key) else None

def _identity(run):
    """(key, name) of the module a run folder belongs to, from its module.json; (None, None) when it names none."""
    n = _read_module(run).get("name")
    return _own_key(run), (n.strip() if isinstance(n, str) and n.strip() else None)

def _run_owner(run):
    """The Reactive key of the module a run folder belongs to (_identity), or None."""
    return _identity(run)[0]

def _stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

def _iso_epoch(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return 0.0


def _stop_time(run, gate):
    """When the run stopped, or None while it has not: a follow-up opens only after a real stop. The stops, newest first:
    end-run after the segment began (endedAt, which needs the user's approval); the cap of the segment or the lifetime ceiling
    reached (the time of the last counted merge, or of the gate's refusal); a progress bound (no shrink, reappearance) the gate
    refused a merge for (state/stops.log, hook-protected: the ledger the bound reads is the manager's, so the bound alone
    does not prove a stop)."""
    state = _state_dir(run)
    base, seg_at = gate.segment_base(state)
    ended = _iso_epoch(_read_module(run).get("endedAt"))
    passes = _read_lines(state / "gate-passes.log")
    last_pass = float(passes[-1].split()[1]) if passes and len(passes[-1].split()) > 1 else 0.0
    recorded = gate.last_stop(state, seg_at)
    n = gate.next_merge(run, state)[0]
    times = []
    if ended > seg_at:
        times.append(ended)
    if gate.cap_bound(n, base):
        times.append(max(last_pass, recorded or 0.0))
    elif recorded is not None and gate.loop_stop(run, state):
        times.append(recorded)
    return max(times + [seg_at, _iso_epoch(_read_module(run).get("startedAt"))]) if times else None


def _read_lines(p):
    """The non-empty lines of a text file the manager or a hook wrote. A byte that is not UTF-8 (a note saved in the system code page)
    reads as U+FFFD instead of raising: the file is only ever parsed for plain ASCII keys, so end-run must not crash on it."""
    try:
        return [l for l in p.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    except OSError:
        return []


def _open_segment(run, auto=False):
    """reset-run --resume --follow-up: a new segment of the run for a request the user typed after it stopped. Refuses (exit 2) at
    the lifetime ceiling, while the run has not stopped (_stop_time) and when no prompt typed after the stop is in the run's
    transcripts; otherwise appends "<merges spent> <time>" to state/segments.log (the merge gate's segment base: the progress
    bounds start again after it) and a {"segment": k, ...} marker to ledger.json's history (for the report; it stores when and where
    the prompt was typed, never its text). Returns the marker.
    --auto: no prompt needed, but only at the segment's cap and when the segment closed a key (merge_gate.auto_segment, from the
    gate's counters and runtime-check.json); a progress stop or an end-run never opens one."""
    import merge_gate as gate, t2r_extra
    n, retry = gate.next_merge(run, _state_dir(run))[:2]
    spent = n if retry else n - 1
    if spent >= gate.LIFETIME_MERGES:
        bad(f"this module has spent {spent} of {gate.LIFETIME_MERGES} merges, its lifetime ceiling: a follow-up cannot open. Report it; "
            "only a user-typed `reset-run --new-run` continues")
    if auto:
        why = gate.auto_segment(run, _state_dir(run))
        if why:
            bad(f"no automatic segment: {why}. A request the user types after the stop opens a follow-up (`reset-run --resume --follow-up`)")
        hit = None
    else:
        since = _stop_time(run, gate)
        if since is None:
            bad("the run has not stopped: merges are left in this segment and the merge gate refused none for a loop bound, and end-run "
                "was not run since the segment began. A follow-up opens only after a stop; go on with the merges left (`reset-run --resume`)")
        hit = t2r_extra.prompt_after(run, since)
        if hit is None:
            bad("no prompt the user typed after the run stopped (" + datetime.fromtimestamp(since, timezone.utc).isoformat(timespec="seconds")
                + ") is in this run's transcripts: a follow-up answers a request the user typed. With merges left use `reset-run --resume`; "
                "at the cap of a segment that closed a key use `--follow-up --auto`; otherwise report and stop")
    try:
        ledger = json.loads((run / "ledger.json").read_text(encoding="utf-8"))
        hist = ledger.get("history")
        if not isinstance(hist, list):
            raise ValueError("history is not a list")
    except (OSError, ValueError, AttributeError) as e:
        bad(f"ledger.json cannot be read ({e}): fix it before a follow-up")
    marker = {"segment": 2 + len(_read_lines(_state_dir(run) / gate.SEGMENTS)), "mergesBefore": spent,
              "startedAt": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if auto:
        marker["auto"] = {"closedKeys": gate.segment_progress(run, _state_dir(run))[:20]}
    else:   # never the prompt's text: it may carry the test credentials
        marker.update({"promptAt": datetime.fromtimestamp(hit["at"], timezone.utc).isoformat(timespec="seconds"),
                       "promptTranscript": hit["transcript"]})
    _state_dir(run).mkdir(exist_ok=True)
    with open(_state_dir(run) / gate.SEGMENTS, "a", encoding="utf-8") as f:
        f.write(f"{spent} {time.time():.3f}\n")
    _write_json(run / "ledger.json", {**ledger, "history": hist + [marker]})
    return marker


def reset_run(resume, new_run, module_key=None, module_name=None, follow_up=False, auto=False, traditional_name=None):
    """Every run lives in its module's folder, <project>/t2r-runs/<Traditional>_<key8>/ (run/, state/, archive/; run_paths.py): the
    Traditional module's name (--traditional-name, else the Reactive name without its _Reactive suffix) and the first 8 characters of
    the Reactive key. An existing folder keeps its name. And
    t2r-runs/current.json names the one the session works on. Switching modules rewrites current.json and moves nothing.
    reset-run --module-key K [--module-name N]
                          start a run of K: in K's folder (created when K has none). Refuses (exit 2) when K's run has merges spent
                          or a security-*.json: then --resume. Writes module.json.
    reset-run --resume [--module-key K]
                          continue K's run (the current run without --module-key) and make it the current one: keep counters and state,
                          the merge-phase Security returns and returns/; delete only results*.json and a security-final*.json that an
                          apply or a merge outdated. This is also how the skill goes back to a module of a producer plan.
                          With --module-key K and no run of K: the current run is adopted as K's when it names no module, or names
                          K's module (--module-name) under another key (an earlier reset read the key wrongly).
    reset-run --resume --follow-up   also open a new segment for a request the user typed after the run stopped (_open_segment):
                          MAX_MERGES more merges, within the module's LIFETIME_MERGES (merge_gate.py). Pre-approved.
    reset-run --resume --follow-up --auto   the next segment with no prompt: only at the segment's cap when the segment closed a key
                          (merge_gate.auto_segment). Pre-approved.
    Without --module-key, a new run is the current run's module (its module.json) and refuses when there is no current run.
    reset-run --new-run   archive the run folder to <module folder>/archive/<UTC> and clear its state/ (the cap). NOT pre-approved:
                          SKILL.md leaves it off allowed-tools, so the agent runtime asks the user each time.
    Every form writes "active": true and "session": null to module.json, so the hooks act on the run again (run_scope.py)."""
    if resume and new_run:
        bad("use either --resume or --new-run, not both")
    if follow_up and not resume:
        bad("--follow-up goes with --resume")
    if auto and not follow_up:
        bad("--auto goes with --resume --follow-up")
    module_key = _module_key_arg(module_key)
    proj = _project()
    cur = run_paths.current_run(proj)
    cur = cur if cur is not None and cur.is_dir() else None
    adopted = None
    if module_key:
        folder = run_paths.find_folder(proj, module_key, _own_key)
        if folder is None and cur is not None:
            owner, owner_name = _identity(cur)
            same_name = bool(module_name and owner_name and owner_name.strip().lower() == module_name.strip().lower())
            if resume and (owner is None or same_name):
                # nothing else names the run's module, or the run is recorded under this module's name with another key (an earlier
                # reset read the key wrongly): the run is this module's; keep its counters and record the key
                folder = cur.parent
                adopted = {"key": module_key, **({"previousKey": owner} if owner else {})}
            elif not resume and not new_run and owner and owner != module_key and same_name:
                bad(f"the current run is recorded for {owner_name} under key {owner}, the module named here: a new run would leave its merge "
                    f"counters behind. Continue it with `reset-run --resume --module-key {module_key} --module-name {module_name}` (it keeps "
                    "the run and records the key)")
        if folder is None:
            if resume:
                bad(f"nothing to resume: no run of module {module_key} under {run_paths.runs_root(proj)}")
            folder = run_paths.new_folder(proj, traditional_name or run_paths.traditional_of(module_name) or "module", module_key)
        run = folder / run_paths.RUN
    else:
        if cur is None:
            bad("there is no current run (t2r-runs/current.json): pass --module-key <Reactive key> --module-name <name> from listOpenModules")
        run = cur
        if not resume:
            module_key, inherited_name = _identity(run)
            if not module_key:
                bad("reset-run without --module-key starts a run for the module of the current run folder, and its module.json names "
                    "none: pass --module-key <Reactive key> --module-name <name> from listOpenModules")
            module_name = module_name or inherited_name
    switched = str(cur) if cur is not None and not _same(cur, run) else None
    if resume:
        if not run.is_dir():
            bad(f"nothing to resume: {run} does not exist")
        if follow_up and switched:
            # the follow-up form needs no approval, so it never switches the current run: that would turn the hooks off for it
            bad(f"--follow-up continues the current run only ({cur}). To go to {run.parent.name}, run `reset-run --resume --module-key "
                f"{module_key}` first (the user approves it), then the follow-up")
        segment = _open_segment(run, auto) if follow_up else None
        run_paths.set_current(proj, run.parent)   # only once every check has passed
        run_paths.ensure_ignore(proj)
        # Kept: security-<N>[.prev<k>].json (the audits the gate and changed-units --since-whole read; the gate already
        # refuses a return older than the last apply) and returns/ (an open security finding of another analyst must not be forgotten).
        # Removed: the final audit and runtime results, which describe a state the resumed run goes on changing.
        # A final audit that is newer than the last apply and the last merge still describes the module (nothing changed since):
        # it is kept, so a pause that only waited for the user (the test credentials) does not cost the audit.
        edge = max((p.stat().st_mtime for p in (run / "last-apply", run / "merges.log") if p.exists()), default=0.0)
        removed, kept = [], []
        for f in list(run.glob("security-final*.json")) + list(run.glob("results*.json")):
            if not f.is_file():
                continue
            if f.name.startswith("security-final") and f.stat().st_mtime > edge:
                kept.append(f.name); continue
            f.unlink(); removed.append(f.name)
        (run / "returns").mkdir(exist_ok=True)
        (run / "applies").mkdir(exist_ok=True)
        if not (run / "ledger.json").is_file():
            _write_json(run / "ledger.json", {"history": []})
        module = {**_read_module(run), "active": True, "session": None}
        if adopted:
            module = {**module, "key": module_key, **({"name": module_name} if module_name else {}),
                      **({"previousKey": adopted["previousKey"]} if adopted.get("previousKey") else {})}
        if traditional_name and not module.get("traditional"):
            module = {**module, "traditional": traditional_name}
        _write_json(run / "module.json", module)
        _recover_runtime_target(run, module.get("key"))
        n = merges_spent(run)
        msg = (f"{'automatic' if auto else 'follow-up'} segment {segment['segment']}: {MAX_MERGES} merges "
               f"{'for the open keys' if auto else 'for the user' + chr(39) + 's request'} ({n} spent before it)" if segment
               else f"merges spent: {n} of {MAX_MERGES}")
        if switched:
            msg += f"; the current run was {switched} (left where it is)"
        out({"resumed": True, "mergesSpent": n, "message": msg, "removed": sorted(removed), "keptFinalAudit": sorted(kept),
             "runFolder": str(run), "switchedFrom": switched,
             **({"followUp": segment} if segment else {})})
    spent = merges_spent(run) if run.is_dir() else _count_lines(_state_dir(run) / "gate-passes.log")
    has_security = run.is_dir() and any(run.glob("security-*.json"))
    if not new_run and (spent > 0 or has_security):
        bad(f"refusing to reset: this module's run spent {spent} of {MAX_MERGES} merges"
            + (" and has security-*.json files" if has_security else "")
            + f". Use --resume{' --module-key ' + module_key if module_key else ''} to continue it, or --new-run (the user must "
            "approve it) to archive it and start over.")
    archived, left = None, {}
    if run.exists():
        left = {"appliesInArchived": len(list((run / "applies").glob("*.json"))) if (run / "applies").is_dir() else 0,
                "readsInArchived": len(list((run / "reads").glob("*.txt"))) if (run / "reads").is_dir() else 0,
                "archivedEnded": _read_module(run).get("active") is False}
        adir = run_paths.archive_dir(run)
        dst = _free_name(adir / run_paths.stamp())
        try:
            adir.mkdir(exist_ok=True)
            _retry(lambda: run.rename(dst))
        except OSError as e:
            bad(f"cannot archive {run}: {e}")
        archived = str(dst)
    st = _state_dir(run)
    if new_run and st.exists():
        try:
            _retry(lambda: shutil.rmtree(st))
        except OSError as e:
            bad(f"cannot clear {st}: {e}")
    run.mkdir(parents=True)
    (run / "applies").mkdir(); (run / "returns").mkdir()
    _write_json(run / "ledger.json", {"history": []})
    traditional_name = traditional_name or _read_module(Path(archived) if archived else run).get("traditional")
    _write_json(run / "module.json", {"key": module_key, "name": module_name,
                                      **({"traditional": traditional_name} if traditional_name else {}),
                                      "startedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                      "active": True, "session": None})
    run_paths.set_current(proj, run.parent)
    run_paths.ensure_ignore(proj)
    leftover_profiles = remove_browser_profiles(proj)   # a run that stopped before its end-run left them
    if archived:
        _write_json(run / "archive.json", {"archivedTo": archived, "mergesSpentInArchived": spent})
        _carry_runtime_target(Path(archived), run, module_key)
    _recover_runtime_target(run, module_key)
    if archived and not left.get("archivedEnded") and (left.get("appliesInArchived") or left.get("readsInArchived")):
        left["editSessions"] = ("the archived run read or changed a module and was not ended, so its edit sessions may still be open: "
                                "if startOmlEditSession says a session is already open, use it" + (
                                    " (it holds no unmerged change: the archived run made no saving apply)" if not left.get("appliesInArchived") else
                                    "; it may hold the archived run's unmerged applies: omlReset that module first, so this run starts from the live module"))
    out({"resumed": False, "archived": archived, "mergesSpentInArchived": spent, "stateCleared": bool(new_run), **left,
         "switchedFrom": switched, **({"browserProfilesRemoved": leftover_profiles} if leftover_profiles else {}),
         "message": (f"the current run was {switched} (left where it is); " if switched else "")
                    + (f"archived run had spent {spent} of {MAX_MERGES} merges" if archived else "no earlier run of this module"),
         "runFolder": str(run)})


def _free_name(path):
    dst, k = path, 1
    while dst.exists():
        dst = path.with_name(f"{path.name}-{k}"); k += 1
    return dst


def _carry_runtime_target(old, new, module_key):
    """The app URLs the user gave (runtime-target.json, t2r_tools app-url) belong to the module, not to one run: a new run of the same
    module (no --module-key, or the archived folder is that key's) starts with them, so the user is not asked again."""
    src = old / "runtime-target.json"
    if src.is_file() and (module_key is None or _run_owner(old) == module_key):
        try:
            shutil.copy2(src, new / "runtime-target.json")
        except OSError:
            pass

def _verified_target(folder, run):
    """runtime-target.json of `folder` as a dict when its URLs still check out, else None: the app URL's origin is the project's domain
    (t2r-runs/project.json, written by `app-url`) or the URL as typed is in a prompt the user typed (the folder's or this run's
    transcripts). A Traditional URL that does not check out is dropped. A file placed by hand in an archived run or another module's run folder is
    never trusted on its own word."""
    import t2r_extra as X
    rec = read_json(folder / "runtime-target.json")
    if not (isinstance(rec, dict) and rec.get("source") == "request"):
        return None
    dom = X._project_record(run_paths.runs_root(_project()) / run_paths.PROJECT_FILE).get("domain")

    def ok(url, typed):
        if not (isinstance(url, str) and X.BASE_URL.match(url)):
            return False
        if dom and X._origin(url) == X._origin(dom):
            return True
        return isinstance(typed, str) and X.BASE_URL.match(typed) is not None and any(
            X._request_url(d, typed) is not None for d in (folder, run))
    if not ok(rec.get("url"), rec.get("typed")):
        return None
    if "traditionalUrl" in rec and not ok(rec.get("traditionalUrl"), rec.get("traditionalTyped")):
        rec = {k: v for k, v in rec.items() if not k.startswith("traditional")}
    return rec


def _recover_runtime_target(run, key):
    """A run folder of `key` with no runtime-target.json gets the newest one any other run folder of the same module holds (another
    module folder's run, or an archived run under t2r-runs/<module>/archive/) whose URLs still check out (_verified_target): every
    reset, switch and new run keeps the URLs the user gave for the module."""
    if not key or not run.is_dir() or (run / "runtime-target.json").is_file():
        return
    proj = _project()
    cands = [c for c in run_paths.all_runs(proj) + run_paths.all_archives(proj) if not _same(c, run)]
    found = []
    for c in cands:
        f = c / "runtime-target.json"
        if f.is_file() and _run_owner(c) == key:
            found.append((f.stat().st_mtime, c))
    for _, c in sorted(found, key=lambda x: x[0], reverse=True):
        rec = _verified_target(c, run)
        if rec is not None:
            try:
                _write_json(run / "runtime-target.json", rec)
            except OSError:
                pass
            return

def _read_module(run):
    """module.json as a dict; {} when it is missing, unreadable or not an object."""
    return _read_json_obj(run / "module.json")

REPORT_SECTIONS = ("Security sign-off", "Time and tokens", "Unused units left in place", "Decisions taken for you",
                   "Needs manual attention", "Lookup discipline", "Audit effort")


def report_not_started(run) -> bool:
    """True when the § 9 report at <run>/report.md exists and its first non-blank line (headings, emphasis and quote marks
    stripped) starts with "NOT started" (any case): the run never began, so the report needs nothing else. False otherwise,
    including when report.md is missing or unreadable."""
    try:
        text = (Path(run) / "report.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    first = next((l.strip().lstrip("#*> ").strip() for l in text.splitlines() if l.strip()), "")
    return first.lower().startswith("not started")


def report_gaps(run):
    """What the § 9 report at <run>/report.md still lacks, as a list of reasons ([] = complete). A report whose first line starts
    with "NOT started" needs nothing else. Otherwise: every REPORT_SECTIONS heading; the final-audit result the tool saved
    (final-audit.json: its pass value and exit code), or "UNRESOLVED SECURITY RISK" when there is none; the Total row of the metrics
    unchanged (run_metrics --save), or the words "no decision log" when the hooks were not active."""
    p = run / "report.md"
    if not p.is_file():
        return [f"no report at {p}: write <run>/report.json and run `t2r_tools render-report` (SKILL.md § 9), then run end-run again"]
    if report_not_started(run):
        return []
    text = p.read_text(encoding="utf-8", errors="replace")
    low = text.lower()
    gaps = [f'report.md has no "{h}" section' for h in REPORT_SECTIONS if h.lower() not in low]
    if not (run / "report.html").is_file():
        gaps.append("no report.html: write <run>/report.json and run `t2r_tools render-report`, which writes report.html and report.md together")
    fa = run / "final-audit.json"
    if fa.is_file():
        try:
            v = json.loads(fa.read_text(encoding="utf-8"))
            res, code = v.get("output", {}), v.get("exitCode")
            if not re.search(r'"?pass"?\s*:\s*' + ("true" if res.get("pass") else "false"), text):
                gaps.append(f'report.md does not quote the final-audit output ("pass": {str(bool(res.get("pass"))).lower()}) word for word')
            if not re.search(r"exit(?:\s+code)?\s*[:=]?\s*" + re.escape(str(code).lower()) + r"\b", low):
                gaps.append(f"report.md does not give the final-audit exit code ({code})")
        except (OSError, ValueError, AttributeError):
            gaps.append("final-audit.json cannot be read")
    elif "unresolved security risk" not in low:
        gaps.append("no final-audit.json (t2r_tools final-audit never ran): run § 8.5, or open the report with UNRESOLVED SECURITY RISK")
    import run_metrics
    mm = run_metrics.saved_markdown(run)
    if mm:
        total = next((l.strip() for l in mm.splitlines() if l.lstrip().startswith("| Total")), None)
        if total and total not in text:
            gaps.append("report.md does not carry the metrics Total row unchanged (run `run_metrics --save`, then `render-report` again)")
    elif "no decision log" not in low:
        gaps.append("no metrics.json: run `run_metrics --save` before the report")
    return gaps


VISUAL_KEY = re.compile(r"^(?:parity|visual|vis|popup|ui-fidelity|fidelity)[:|]|layout-mode", re.I)
ACCEPTED_LINE = re.compile(r"\s*[-*]?\s*user-accepted:\s*(.+?)\s+(?:\u2014|-{1,2})\s+(\S.*)$", re.I)
MIN_QUOTE = 12   # characters: a shorter quote ("ok") is found in almost any prompt, so it proves nothing (unless it is the whole prompt)


def _norm_text(t):
    return re.sub(r"\s+", " ", str(t)).strip().strip("\"'\u201c\u201d").strip().lower()


def visual_keys(run, keys):
    """The keys of `keys` that name a visible difference from the Traditional app: a parity / visual / layout-mode key by name, or the
    unit|ruleCite of a finding of kind `parity` (any analyst) or of the UI-fidelity analyst (returns/, hook-written)."""
    found = set()
    for f in (run / "returns").glob("t2r-*.json") if (run / "returns").is_dir() else []:
        v = read_json(f)
        fid =isinstance(v, dict) and str(v.get("agentType", "")).endswith("t2r-ui-fidelity-analyst")
        for x in v.get("findings") or [] if isinstance(v, dict) else []:
            if isinstance(x, dict) and (fid or x.get("kind") == "parity"):
                found.add(f"{x.get('unit')}|{x.get('ruleCite')}")
    return [k for k in keys if isinstance(k, str) and (VISUAL_KEY.search(k) or k in found)]


def _key_opened_at(run, key):
    """When `key` was last opened: the time `t2r_tools ledger` / `add-key` wrote the first entry of its current streak (ledger.json
    entryTimes, userReported), else the run's start (an entry written by hand has no time)."""
    led = _read_json_obj(run / "ledger.json")
    entries =[h for h in led.get("history") or [] if isinstance(h, list)]
    times = led.get("entryTimes") if isinstance(led.get("entryTimes"), list) else []
    at = None
    for i in range(len(entries) - 1, -1, -1):
        if key not in entries[i]:
            break
        t = times[i] if i < len(times) else None
        at = t if isinstance(t, (int, float)) else at
    rep = (led.get("userReported") or {}).get(key) if isinstance(led.get("userReported"), dict) else None
    if isinstance(rep, dict) and isinstance(rep.get("at"), (int, float)):
        at = max(at or 0.0, rep["at"])
    return at if at is not None else _iso_epoch(_read_module(run).get("startedAt"))


# Words that say the user accepts a difference as it is (a prompt must hold one AND name the key or its unit)
ACCEPT_WORDS = re.compile(r"\b(?:accept(?:ed|s)?|ok(?:ay)?\s+to\s+leave|leave\s+it|keep\s+it|ignore(?:d)?|won'?t\s+fix|fine\s+as\s+(?:it\s+)?is)\b", re.I)
KEY_PREFIXES = {"parity", "visual", "vis", "popup", "ui-fidelity", "fidelity", "layout-mode"}


def _key_names(key):
    """The key and the names in it (its unit or screen, its rule) a user would type: "parity:Header|menu" -> key, Header, menu."""
    names = {key.lower()}
    for part in re.split(r"[|:/]", key):
        part = part.strip().lower()
        if len(part) >= 3 and part not in KEY_PREFIXES:
            names.add(part)
    return names


def user_accepted(run, keys):
    """{key: quote} for the keys of `keys` the user accepted: a change-log line `user-accepted: <key> — <the user's words>` whose words
    are in a prompt the user typed (t2r_extra._human_prompt_entries, the run's transcripts) after the key was opened, and that same
    prompt says it accepts (ACCEPT_WORDS) and names the key or its unit / screen (_key_names). Asking for a fix, or "continue",
    accepts nothing."""
    import t2r_extra
    claims = {}
    for line in _read_lines(run / "changelog.md"):
        m = ACCEPTED_LINE.match(line)
        if m:
            claims.setdefault(m.group(1).strip().lower(), []).append(m.group(2).strip())
    if not claims:
        return {}
    prompts = [(at, _norm_text(text)) for t in t2r_extra._run_transcripts(run) for at, text in t2r_extra._human_prompt_entries(t)
               if at is not None]
    ok = {}
    for k in keys:
        since = _key_opened_at(run, k)
        names = _key_names(k)
        names = {re.sub(r"[-_\s]+", " ", n) for n in names}   # menu-spacing is typed "menu spacing"
        said = [text for at, text in prompts if at > since and ACCEPT_WORDS.search(text)
                and any(re.search(r"(?<![\w-])" + re.escape(n) + r"(?![\w-])", re.sub(r"[-_\s]+", " ", text)) for n in names)]
        for quote in claims.get(k.lower(), []):
            q = _norm_text(quote)
            if q and any((len(q) >= MIN_QUOTE and q in text) or q == text for text in said):
                ok[k] = quote
                break
    return ok


# Attempt budget (SKILL.md § 5.2, "Retry cap"): how many ledger entries in a row a key may stay open before the run leaves it. Each entry
# follows a merge, so a key in N entries in a row has had N fix passes. A visible difference gets VISUAL_ATTEMPTS (the user can set
# "visualTolerance": {"attempts": n} in ~/.t2r/runtime.json), any other key FIX_ATTEMPTS. A security key is never left.
VISUAL_ATTEMPTS = 2
FIX_ATTEMPTS = 3
SECURITY_KEY = re.compile(r"sensitive|security|crossorigin|leak", re.I)


def visual_attempts():
    try:
        v = json.loads(run_paths.runtime_config().read_text(encoding="utf-8"))
        n = v.get("visualTolerance", {}).get("attempts") if isinstance(v, dict) and isinstance(v.get("visualTolerance"), dict) else None
    except (OSError, ValueError):
        n = None
    return n if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 10 else VISUAL_ATTEMPTS


def _security_finding_keys(run):
    """unit|ruleCite of every finding of severity security, and of every Security analyst finding (returns/, hook-written)."""
    found = set()
    for f in (run / "returns").glob("t2r-*.json") if (run / "returns").is_dir() else []:
        v = read_json(f)
        sec = isinstance(v, dict) and str(v.get("agentType", "")).endswith("t2r-security-analyst")
        for x in v.get("findings") or [] if isinstance(v, dict) else []:
            if isinstance(x, dict) and (sec or x.get("severity") == "security"):
                found.add(f"{x.get('unit')}|{x.get('ruleCite')}")
    return found


def _streak(hist, key, attempted=None):
    """How many fix attempts `key` has had while it stayed open: the history entries in a row, newest first, that hold it, counting only
    those `attempted(i, key)` says the work before them aimed at (i: the entry's index among the list entries). With no `attempted`
    (entry times unknown) every entry counts."""
    n = 0
    entries = [h for h in hist if isinstance(h, list)]
    for i in range(len(entries) - 1, -1, -1):
        if key not in entries[i]:
            break
        if attempted is None or attempted(i, key):
            n += 1
    return n


FIXING_AGENTS = ("t2r-solver", "t2r-logic-analyst", "t2r-ui-analyst", "t2r-ui-fidelity-analyst")   # their findings propose fixes


def _attempt_check(run, hist):
    """attempted(i, key) for _streak, or None when the entries' times are unknown (a history that is not ledger.json's, or an entry
    written without a time): then every entry counts, as before. Entry i was written after a merge; the work of that merge is what was
    applied and returned after entry i-1 and up to entry i: the apply records (applies/<n>.json) and the returns of the agents that
    propose fixes (FIXING_AGENTS: never the tester's or the Security analyst's, which report and do not fix). The merge aimed at `key`
    when one of them names the key itself (a lambda comment, a finding's closesErrors), or an apply's lambda names a unit the key names
    as a word, or a finding is on such a unit. A key nobody worked on (the visual passes carry the open behaviour keys forward, and the
    run may spend its merges on style fixes) uses no attempt: the merge cap still bounds it."""
    led = read_json(run / "ledger.json")
    entries = [h for h in hist if isinstance(h, list)]
    times = led.get("entryTimes") if isinstance(led, dict) else None
    if not (isinstance(led, dict) and isinstance(times, list) and [h for h in led.get("history") or [] if isinstance(h, list)] == entries
            and len(times) >= len(entries) and all(isinstance(t, (int, float)) for t in times[:len(entries)])):
        return None
    units = read_json(run / "units.json")
    units = [u for u in (units.get("units") or [] if isinstance(units, dict) else []) if isinstance(u, str) and u]
    by_lower = {}
    for u in units:
        by_lower.setdefault(u.lower(), []).append(u)
    files = []
    for f in (run / "applies").glob("*.json") if (run / "applies").is_dir() else []:
        try:
            v = read_json(f)
            when = f.stat().st_mtime
        except OSError:
            continue
        body = (v.get("input") if isinstance(v.get("input"), dict) else v) if isinstance(v, dict) else {}
        files.append((when, "apply", "\n".join(str(x) for x in body.values())))
    for f in (run / "returns").glob("*.json") if (run / "returns").is_dir() else []:
        if not f.name.startswith(FIXING_AGENTS):
            continue
        try:
            v = read_json(f)
            when = f.stat().st_mtime
        except OSError:
            continue
        files.append((when, "return", v.get("findings") if isinstance(v, dict) and isinstance(v.get("findings"), list) else []))
    windows = {}

    def window(i):
        if i not in windows:
            lo, hi = (times[i - 1] if i else float("-inf")), times[i]
            windows[i] = [(kind, body) for t, kind, body in files if lo < t <= hi]
        return windows[i]

    def attempted(i, key):
        named = {u for tok in re.split(r"[^A-Za-z0-9_]+", key) if tok for u in by_lower.get(tok.lower(), [])}
        for kind, body in window(i):
            if kind == "apply":
                if key in body or any(re.search(r"(?<![A-Za-z0-9_])" + re.escape(u) + r"(?![A-Za-z0-9_])", body) for u in named):
                    return True
            else:
                for x in body:
                    if isinstance(x, dict) and (x.get("unit") in named or key in json.dumps(x.get("closesErrors") or [])
                                                or key == x.get("key")):
                        return True
        return False

    return attempted


def exhausted_keys(run, hist, keys):
    """{key: {"passes", "budget"}} for the keys of `keys` that have had more fix attempts than their attempt budget while they stayed
    open (_streak, _attempt_check: a merge counts only when its work aimed at the key): the run leaves them (no further fix pass,
    `left:` in the change log, § 9 lists them with what was tried)."""
    sec = _security_finding_keys(run)
    visual = set(visual_keys(run, keys))
    vbudget = visual_attempts()
    attempted = _attempt_check(run, hist)
    out_ = {}
    for k in keys:
        if not isinstance(k, str) or SECURITY_KEY.search(k) or k in sec:
            continue
        budget = vbudget if k in visual else FIX_ATTEMPTS
        n = _streak(hist, k, attempted)
        if n > budget:
            out_[k] = {"passes": n, "budget": budget}
    return out_


def _open_keys(run, hist, gate):
    """The keys of the newest ledger entry the run could still fix (see fixable_open): not those past their attempt budget."""
    keys = _open_keys_all(run, hist, gate)
    spent = exhausted_keys(run, hist, keys)
    return [k for k in keys if k not in spent]


def _open_keys_all(run, hist, gate):
    """The keys of the newest ledger entry the run could fix if they had attempts left."""
    last = next((h for h in reversed(hist) if isinstance(h, list)), [])
    items = gate.harness_items(run)
    keys = [k for k in last if isinstance(k, str) and not gate.is_harness(k, items)]
    asked = set()
    reopened = gate.reopened_check_bugs(run)   # a check-bug the newest pass judged a defect is open again
    for line in _read_lines(run / "changelog.md"):
        m = (re.match(r"\s*[-*]?\s*(needs-user|check-bug):\s*(.+?)\s+\u2014\s+(\S.*)$", line, re.I)
             or re.match(r"\s*[-*]?\s*(needs-user|check-bug):\s*(.+?)\s+-{1,2}\s+(\S.*)$", line, re.I))
        if m and not (m.group(1).lower() == "check-bug" and m.group(2).strip().lower() in reopened):
            asked.add(m.group(2).strip().lower())
    polish = set()
    for f in (run / "returns").glob("t2r-*.json") if (run / "returns").is_dir() else []:
        v = read_json(f)
        for x in v.get("findings") or [] if isinstance(v, dict) else []:
            if isinstance(x, dict) and x.get("kind") == "polish":
                polish.add(f"{x.get('unit')}|{x.get('ruleCite')}")
    visual = set(visual_keys(run, keys))
    accepted = user_accepted(run, sorted(visual)) if visual else {}
    # a visible difference from the Traditional app is fixed unless the user accepted it: needs-user does not park it
    return [k for k in keys if k not in polish and (k not in accepted if k in visual else k.lower() not in asked)]


def fixable_open(run, bounded=True):
    """(open ledger keys the run could still fix, merges left in the segment). Empty when the § 9 report says "NOT started", when
    the loop bounds allow no further merge (merge_gate.loop_stop; bounded=False skips that check and gives the keys anyway), or when
    nothing is open. Left out: harness keys, keys a Logic or UI finding marks `polish`, keys the change log marks
    `needs-user: <key> — <reason>` (with a reason), visible differences (visual_keys) only when the user accepted them
    (user_accepted), and keys past their attempt budget (exhausted_keys). Added: the `work:` keys of the run's one UI-fidelity
    round that are still to run (visual_parity.fidelity_work: the CSS trial, its judgement, the style apply, the widget fixes)."""
    if report_not_started(run):
        return [], 0
    try:
        import merge_gate as gate
        if bounded and gate.loop_stop(run, _state_dir(run)):
            return [], 0
        hist = gate.ledger_history(run) or []
        n, retry = gate.next_merge(run, _state_dir(run))[:2]
        spent = n if retry else n - 1
        left = max(0, min(gate.MAX_MERGES - (spent - gate.segment_base(_state_dir(run))[0]), gate.LIFETIME_MERGES - spent))
        keys = _open_keys(run, hist, gate)
        return keys + [k for k in _fidelity_work(run) if k not in keys], left
    except Exception:
        return [], 0


def _fidelity_work(run):
    """The `work:` keys of the run's one UI-fidelity round still to run (visual_parity.fidelity_work), [] on any error."""
    try:
        import visual_parity
        return visual_parity.fidelity_work(run)
    except Exception:
        return []


def _merges_spent_gate(run):
    import merge_gate as gate
    n, retry = gate.next_merge(run, _state_dir(run))[:2]
    return n if retry else n - 1


def _load_ledger(run):
    try:
        led = json.loads((run / "ledger.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        led = {"history": []}
    except (OSError, ValueError) as e:
        bad(f"ledger.json cannot be read ({e})")
    if not isinstance(led, dict) or not isinstance(led.get("history"), list):
        bad("ledger.json has no history list")
    return led


def _check_key(k):
    if not isinstance(k, str) or not k.strip() or len(k) > 300 or re.search(r"[\r\n]", k):
        bad(f"bad ledger key {k!r}: one line, at most 300 characters")
    return k.strip()


RUNTIME_FAMILIES = ("screen:", "console:", "visual:capture:", "crossOrigin:")


def _key_screen(k):
    """The screen a runtime key is about (screen:<S>:…, console:<S>, visual:capture:<S>:…), or None (crossOrigin:, console:unattributed)."""
    for fam in ("screen:", "console:", "visual:capture:"):
        if k.startswith(fam):
            s = k[len(fam):].split(":")[0].strip()
            return s if s and s != "unattributed" else None
    return None


def runtime_carry(run, prev, entry, since):
    """The runtime keys a new ledger entry must keep, with why: {key: "still failing" | "not tested"}. A key the runtime tester raised
    (any pass, or check-runtime's signatureHistory) closes only on evidence: a pass newer than the previous entry (`since`) that tested
    its screen and no longer reports it. Keys of that pass the entry lacks are added too. Without this, a key dropped from an entry while
    the newest pass still failed on it (or never drove its screen) came back at the next full pass and the reappearance bound stopped
    the run."""
    rc = _read_json_obj(Path(run) / "runtime-check.json")
    passes = [p for p in rc.get("passes") or [] if isinstance(p, dict)] if isinstance(rc.get("passes"), list) else []
    born = set(rc.get("signatureHistory") or {}) if isinstance(rc.get("signatureHistory"), dict) else set()
    for p in passes:
        born.update(k for k in p.get("keys") or [] if isinstance(k, str))
    newest = None
    for p in passes:
        t = p.get("at")
        if isinstance(t, (int, float)) and (since is None or t > since) and (newest is None or t >= newest.get("at", 0)):
            newest = p
    carry = {}
    if newest is not None:
        for k in newest.get("keys") or []:
            if isinstance(k, str) and k not in entry:
                carry[k] = "still failing"
    tested = {str(s).lower() for s in (newest or {}).get("screens") or []}
    for k in prev:
        if k in entry or k in carry or k not in born or not k.startswith(RUNTIME_FAMILIES):
            continue
        if newest is None:
            carry[k] = "not tested"
            continue
        s = _key_screen(k)
        if s is not None and s.lower() not in tested:
            carry[k] = "not tested"
    return carry


def ledger_append(keys):
    """ledger --append: the one way to add a history entry (file_guard blocks writing ledger.json by hand). One entry per merge: refused
    while the history already has an entry for every merge spent, so a key can only leave the ledger in an entry written after a merge
    (and an earlier entry is never rewritten). Keys reported with add-key before this entry existed (pending) are added to it, and so
    are the runtime keys runtime_carry keeps (a key the newest pass still reports or did not test never leaves the ledger)."""
    run = _run_dir()
    if not run.is_dir():
        bad(f"no run: {run} does not exist")
    led = _load_ledger(run)
    hist = led["history"]
    entries = [h for h in hist if isinstance(h, list)]
    spent = _merges_spent_gate(run)
    if len(entries) >= spent:
        bad(f"the history has {len(entries)} entr{'y' if len(entries) == 1 else 'ies'} for {spent} merge(s): one entry per merge, appended "
            "after it. A defect found since the last entry goes into it with `t2r_tools add-key <key> --reason \"...\"`")
    pending = [k for k in led.get("pending") or [] if isinstance(k, str)]
    entry = []
    for k in [_check_key(k) for k in keys] + pending:
        if k not in entry:
            entry.append(k)
    times = led.get("entryTimes") if isinstance(led.get("entryTimes"), list) else []
    times = (times + [None] * len(entries))[:len(entries)]
    since = next((t for t in reversed(times) if isinstance(t, (int, float))), None) if entries else None
    carried = runtime_carry(run, [k for k in entries[-1] if isinstance(k, str)] if entries else [], entry, since)
    entry += [k for k in carried if k not in entry]
    times = times + [round(time.time(), 3)]
    prev = set(entries[-1]) if entries else set()
    led = {**led, "history": hist + [entry], "entryTimes": times}
    led.pop("pending", None)
    _write_json(run / "ledger.json", led)
    left_ = exhausted_keys(run, led["history"], entry)
    out({"appended": len(entries) + 1, "mergesSpent": spent, "keys": entry, "closed": sorted(prev - set(entry)),
         "opened": sorted(set(entry) - prev), **({"fromPending": pending} if pending else {}),
         **({"kept": carried, "keptWhy": "runtime keys close only when a pass newer than the last entry tested their screen and no "
             "longer reports them; park one the run cannot fix with `t2r_tools needs-user <key> --reason ...` (it stays in the ledger, "
             "and a parked key never counts as reappearing)"} if carried else {}),
         **({"exhausted": left_, "exhaustedNext": "these keys used their attempt budget: no further fix; log `left: <key> — <what was "
             "tried and the last measurement>` once, and § 9 lists them"} if left_ else {})})


def add_key(key, reason):
    """add-key <key> --reason "<the user's report>": a defect the user reported becomes a ledger key at once. It joins the newest history
    entry when that entry is the current merge's, else it waits in "pending" for the next `ledger --append`; userReported keeps the
    reason and the time (end-run's user_accepted reads the time), and the change log gets `user-reported: <key> — <reason>`."""
    run = _run_dir()
    if not run.is_dir():
        bad(f"no run: {run} does not exist")
    key = _check_key(key)
    if not (reason and reason.strip()):
        bad("--reason is required: the user's report, in a few words")
    reason = re.sub(r"\s+", " ", reason).strip()[:300]
    led = _load_ledger(run)
    hist = list(led["history"])
    idx = [i for i, h in enumerate(hist) if isinstance(h, list)]
    spent = _merges_spent_gate(run)
    where = "pending"
    if idx and len(idx) >= spent:
        last = list(hist[idx[-1]])
        if key not in last:
            last.append(key)
        hist[idx[-1]] = last
        where = f"entry {len(idx)}"
    else:
        pend = [k for k in led.get("pending") or [] if isinstance(k, str)]
        led["pending"] = pend + ([key] if key not in pend else [])
    rep = led.get("userReported") if isinstance(led.get("userReported"), dict) else {}
    rep[key] = {"reason": reason, "at": round(time.time(), 3)}
    _write_json(run / "ledger.json", {**led, "history": hist, "userReported": rep})
    try:
        with open(run / "changelog.md", "a", encoding="utf-8") as f:
            f.write(f"user-reported: {key} \u2014 {reason}\n")
    except OSError:
        pass
    out({"added": key, "to": where, "mergesSpent": spent})


def needs_user(key, reason):
    """needs-user <key> --reason "<the decision or input it needs>": park an open ledger key, so the Stop hook and end-run stop counting
    it as fixable. The key must be one fixable_open lists, spelled the same (a unit name or a reworded key parks nothing). A visible
    difference from the Traditional app is refused: only the user accepts one (user-accepted). Writes `needs-user: <key> — <reason>`
    to the change log."""
    run = _run_dir()
    if not run.is_dir():
        bad(f"no run: {run} does not exist")
    key = _check_key(key)
    reason = re.sub(r"\s+", " ", reason or "").strip()[:300]
    if not reason:
        bad("--reason is required: the decision or the input the key needs, and why the run cannot settle it")
    if re.match(r"(?:sensitive|crossOrigin):", key, re.I):
        bad(f"{key!r} is a leak the runtime pass saw: fix it (a security risk is never parked for the user)")
    if key.startswith("work:"):
        bad(f"{key!r} is a step of the run's one UI-fidelity round, not a decision: run it (runtime-pass.md, \"Visual parity\" and "
            "\"Try CSS in the page first\"). What still differs after the CSS trial is a `left:` line, not a question for the user")
    if "\u2014" in key:
        bad(f"{key!r}: a key with an em dash cannot be parked (the change-log line splits on it)")
    keys = fixable_open(run, bounded=False)[0]
    if key not in keys:
        near = [k for k in keys if key.lower() in k.lower() or any(p and p.lower() in key.lower() for p in k.split("|")[1:])]
        bad(f"{key!r} is not an open key of the ledger's newest entry. " + (f"Did you mean: {', '.join(near[:5])}? " if near else "")
            + f"Open keys: {', '.join(keys[:20]) or 'none'}")
    if key in visual_keys(run, [key]):
        bad(f"{key!r} is a visible difference from the Traditional app: fix it, or the user accepts it in their own words (user-accepted)")
    log = run / "changelog.md"
    try:
        # the manager writes changelog.md with Write / Edit, which may leave no newline at the end: the entry starts a line of its own,
        # or the parser (_open_keys reads `needs-user:` at the start of a line) never sees it
        lead = "\n" if log.is_file() and log.stat().st_size and not log.read_bytes().endswith(b"\n") else ""
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{lead}needs-user: {key} \u2014 {reason}\n")
    except OSError as e:
        bad(f"changelog.md cannot be written ({e})")
    still = fixable_open(run, bounded=False)[0]
    if key in still:
        bad(f"{key!r} was written to changelog.md but is still open: the change log's last line could not be read as a needs-user entry")
    out({"parked": key, "stillOpen": still})


def check_bug(key, evidence, reason):
    """check-bug <key> --evidence <screenshot> --reason "<what the screenshot shows>": close an open runtime key whose check asserted
    the wrong thing. Only a key the tester judged `check-bug` in the newest checked pass (runtime-check.json, hook-protected), with a
    screenshot that exists; never a console, sensitive, cross-origin, visual or harness key, which are the app's. Writes
    `check-bug: <key> — <screenshot>: <reason>` to the change log; the report lists it as confirmed by screenshot, not as work for the
    user, and the key stops counting as fixable."""
    run = _run_dir()
    if not run.is_dir():
        bad(f"no run: {run} does not exist")
    key = _check_key(key)
    reason = re.sub(r"\s+", " ", reason or "").strip()[:300]
    if not reason:
        bad("--reason is required: what the screenshot shows the behaviour doing")
    if re.match(r"(?:sensitive|crossOrigin|console|visual|harness):", key, re.I):
        bad(f"{key!r} is not a check's assertion: only a behaviour's key can be a check that asserted the wrong thing")
    if "\u2014" in key:
        bad(f"{key!r}: a key with an em dash cannot be closed (the change-log line splits on it)")
    shot = Path(evidence or "")
    if not shot.is_file() or shot.stat().st_size == 0:
        bad(f"--evidence {evidence!r} is not a screenshot that exists: name the failing check's screenshot from results.json")
    rc = _read_json_obj(run / "runtime-check.json")
    judged = {v.get("name") for v in rc.get("testerVerdicts") or [] if isinstance(v, dict) and v.get("verdict") == "check-bug"}
    if key not in judged:
        bad(f"{key!r}: the tester did not judge it a check-bug in the newest checked pass ({', '.join(sorted(judged)) or 'none was'}): "
            "rewrite the check in the next brief from its observed value, or fix the app")
    keys = fixable_open(run, bounded=False)[0]
    if key not in keys:
        bad(f"{key!r} is not an open key of the ledger's newest entry. Open keys: {', '.join(keys[:20]) or 'none'}")
    log = run / "changelog.md"
    try:
        lead = "\n" if log.is_file() and log.stat().st_size and not log.read_bytes().endswith(b"\n") else ""
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{lead}check-bug: {key} \u2014 {shot.as_posix()}: {reason}\n")
    except OSError as e:
        bad(f"changelog.md cannot be written ({e})")
    out({"confirmedByScreenshot": key, "stillOpen": fixable_open(run, bounded=False)[0]})


def end_run(skip_report=None, accept_open=None):
    """end-run: write "active": false to module.json (creating it when missing), so the hooks stop acting on the session
    (run_scope.py). NOT pre-approved: SKILL.md leaves it off allowed-tools and file_guard.py off its SAFE list, so the agent runtime
    asks the user each time and the model cannot switch the gate off in the middle of a run. It first checks the § 9 report at
    <run>/report.md (report_gaps); `--skip-report-check "<reason>"` ends the run anyway and records the reason in module.json.
    It also refuses while merges remain and a fixable key is open (fixable_open); `--accept-open "<reason>"` ends it anyway and
    records those keys, as unresolved, in module.json and at the end of report.md."""
    run = _run_dir()
    if not run.is_dir():
        bad(f"no run to end: {run} does not exist")
    gaps = report_gaps(run)
    if gaps and not (skip_report and skip_report.strip()):
        out({"ended": False, "reasons": gaps}, 2)
    open_, left = fixable_open(run)
    accepted = bool(accept_open and accept_open.strip())
    visible = visual_keys(run, open_)
    if open_ and accepted and visible:
        out({"ended": False, "openKeys": open_, "visualKeys": visible, "mergesLeft": left,
             "reasons": [f"{len(visible)} open key(s) are visible differences from the Traditional app ({', '.join(visible[:8])}): "
                         "--accept-open does not cover them. Fix them; only the user can accept one, and then the change log carries "
                         "`user-accepted: <key> — <the user's own words>` from a prompt typed after the key was opened"]}, 2)
    if open_ and not accepted:
        work = [k for k in open_ if k.startswith("work:")]
        out({"ended": False, "openKeys": open_, "mergesLeft": left,
             "reasons": [f"{len(open_)} open defect key(s) and {left} merge(s) left in this segment: fix them in another iteration (§ 5 to "
                         "§ 8). A key that needs the user's decision is logged `needs-user: <key> — <reason>` and the loop goes on with the "
                         "rest; `--accept-open \"<reason>\"` ends the run anyway and lists the keys as unresolved"]
                        + ([f"{', '.join(work)}: the run's one UI-fidelity round is not finished (runtime-pass.md, \"Visual parity\" and "
                            "\"Try CSS in the page first\"): the CSS trial, the analyst's judgement of it, one style-only block with the "
                            "CSS it kept, and its widget fixes. They are steps, not decisions: needs-user does not park them"] if work else [])}, 2)
    module = {**_read_module(run), "active": False, "endedAt": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if gaps:
        module["reportCheckSkipped"] = {"reason": skip_report.strip(), "gaps": gaps}
    try:   # keys the run left after their attempt budget: recorded, so nothing claims they were fixed
        import merge_gate as gate
        hist = gate.ledger_history(run) or []
        spent_keys = exhausted_keys(run, hist, _open_keys_all(run, hist, gate))
    except Exception:
        spent_keys = {}
    if spent_keys:
        module["leftAfterBudget"] = spent_keys
    if open_:
        module["openAccepted"] = {"reason": accept_open.strip(), "keys": open_, "mergesLeft": left}
        try:
            with open(run / "report.md", "a", encoding="utf-8") as f:
                f.write(f"\n## Unresolved at end-run\nThe run ended with {left} merge(s) left and these defects open "
                        f"(reason: {accept_open.strip()}):\n" + "".join(f"- {k}\n" for k in open_))
        except OSError:
            pass
    _write_json(run / "module.json", module)
    gone = remove_browser_profiles(run_paths.project_of(run))
    out({"ended": True, "runFolder": str(run), "module": module.get("name"), **({"unresolved": open_} if open_ else {}),
         **({"browserProfilesRemoved": gone} if gone else {})})


def remove_browser_profiles(project):
    """Delete the browser profiles drive.js listed in t2r-runs/browser-profiles.json (they hold the session the user or the test account
    signed in with), then the list. Only a folder under the system temp folder (never the temp folder itself) that looks like a profile
    (Chromium's `Local State` or `Default`, or drive.js's saved cookies) is deleted. end-run calls it, and so does the start of a new run,
    for a run that stopped before its end-run. Returns the folders removed."""
    import tempfile
    f = run_paths.runs_root(project) / run_paths.BROWSER_PROFILES
    listed = read_json(f)
    tmp = Path(tempfile.gettempdir()).resolve()
    removed = []
    for p in listed if isinstance(listed, list) else []:
        if not isinstance(p, str) or not p.strip():
            continue
        try:
            d = Path(p).resolve()
        except OSError:
            continue
        if not d.is_dir() or tmp not in d.parents or d.parent == tmp:
            continue
        if not any((d / m).exists() for m in ("Local State", "Default", "t2r-cookies.json")):
            continue
        shutil.rmtree(d, ignore_errors=True)
        if not d.exists():
            removed.append(p)
    try:
        f.unlink()
    except OSError:
        pass
    return removed


def _runtime_return(results_p, ret_p):
    """check-runtime's tester return: the one that belongs to results_p (see tester_return_for). Exits 2 with the reason when none
    is saved, instead of comparing the results with another pass's return and reporting dozens of false disagreements."""
    try:
        rdir = _run_dir() / "returns"
    except Exception:
        rdir = Path(ret_p).parent if ret_p else Path(".")
    p, note = tester_return_for(results_p, ret_p, rdir)
    if p is None:
        out({"verdict": "untrusted", "problems": [f"no hook-saved tester return in {rdir} names {results_p} as its resultsPath: the hand-back "
             "of this pass was not captured (or is not the tester's own). Ask the tester to hand back again (continue it: SendMessage in Claude Code; where the runtime cannot, run the pass with a new tester), then run "
             "check-runtime again"]}, 2)
    return str(p), note


def _newest_pass_keys():
    """The keys of the newest trusted pass in runtime-check.json (its own and the ones it carried), or []."""
    passes = _read_json_obj(_run_dir() / "runtime-check.json").get("passes")
    last = [x for x in passes if isinstance(x, dict) and isinstance(x.get("keys"), list)][-1:] if isinstance(passes, list) else []
    return [k for k in last[0]["keys"] if isinstance(k, str)] if last else []


def _through_apply():
    """{"throughApply": n}: the newest apply the pass being checked saw. The runtime-scope taken before the pass names it (the apply guard
    lets a later pass start only after a scope newer than the last apply); with no scope, or one older than the last apply, nothing."""
    run = _run_dir()
    scope = _read_json_obj(run / "runtime-scope.json")
    last = run / "last-apply"
    n = scope.get("throughApply")
    if isinstance(n, int) and not isinstance(n, bool) and isinstance(scope.get("at"), (int, float)) and \
            (not last.is_file() or scope["at"] >= last.stat().st_mtime):
        return {"throughApply": n}
    return {}


def _save_runtime_check(results_p, verdict, signatures=None, pass_info=None):
    """Keep the newest check-runtime verdict in <run>/runtime-check.json (hook-protected): final-audit reads its sensitive keys.
    signatureHistory keeps, per runtime ledger key, the failure signature of every trusted pass it failed in (a results.json checked
    twice counts once): the merge gate's reappearance rule compares them."""
    try:
        p = _run_dir() / "runtime-check.json"
        prev = _read_json_obj(p)
        hist = prev.get("signatureHistory") if isinstance(prev.get("signatureHistory"), dict) else {}
        if signatures and prev.get("signedSha256") != verdict.get("resultsSha256"):
            for k, sig in signatures.items():
                hist[k] = (hist.get(k) if isinstance(hist.get(k), list) else []) + [sig]
            signed = verdict.get("resultsSha256")
        else:
            signed = prev.get("signedSha256")
        # passes: one {"at", "keys", "sha", "mode", "screens"} per trusted pass (a results.json checked twice counts once);
        # merge_gate.segment_progress reads which runtime keys a segment closed from it, so an automatic next segment rests on this
        # hook-protected file. A visual pass's keys include the ones it carried (not re-checked), and final-audit reads the modes.
        passes = [x for x in prev.get("passes") or [] if isinstance(x, dict)] if isinstance(prev.get("passes"), list) else []
        if signatures is not None and not (passes and passes[-1].get("sha") == verdict.get("resultsSha256")):
            info = pass_info or {}
            passes = (passes + [{"at": round(time.time(), 3), "keys": sorted(set(signatures) | set(info.get("carried") or [])),
                                 "sha": verdict.get("resultsSha256"), "mode": info.get("mode") or "behaviour",
                                 "screens": list(info.get("screens") or []), **_through_apply()}])[-60:]
        # the latest trusted verdict per key: a pass that does not test a key leaves its verdict as it was (reopened_check_bugs)
        latest = dict(prev.get("latestVerdicts")) if isinstance(prev.get("latestVerdicts"), dict) else {}
        for v in verdict.get("testerVerdicts") or []:
            if isinstance(v, dict) and isinstance(v.get("name"), str) and isinstance(v.get("verdict"), str):
                latest[v["name"]] = v["verdict"]
        _write_json(p, {"at": _stamp(), "resultsPath": str(results_p), "verdict": verdict.get("verdict"),
                        "sensitiveKeys": verdict.get("sensitiveKeys") or [], "resultsSha256": verdict.get("resultsSha256"),
                        "ledgerKeys": verdict.get("ledgerKeys") or [], "harness": verdict.get("harness") or [],
                        "testerVerdicts": verdict.get("testerVerdicts") or [],
                        "traditionalFailed": sorted(set(verdict.get("traditionalFailed") or []) | set(prev.get("traditionalFailed") or []))[:100],
                        "latestVerdicts": dict(list(latest.items())[-200:]),
                        "signatureHistory": hist, "signedSha256": signed, "passes": passes})
    except Exception:
        pass


def _runtime_reasons(run):
    """The final audit's reasons from the runtime passes: a sensitive key the newest pass found (_runtime_leak_reasons), and a visual
    pass newer than every behaviour pass (a style-only change was checked by looks only: the wrap-up needs the full checks after it)."""
    return _runtime_leak_reasons(run) + _visual_pass_reasons(run)


def _visual_pass_reasons(run):
    try:
        passes = json.loads((Path(run) / "runtime-check.json").read_text(encoding="utf-8")).get("passes")
    except (OSError, ValueError, AttributeError):
        return []
    ps = [p for p in passes if isinstance(p, dict) and isinstance(p.get("at"), (int, float))] if isinstance(passes, list) else []
    last_full = max((p["at"] for p in ps if p.get("mode", "behaviour") != "visual"), default=None)
    late = [p for p in ps if p.get("mode") == "visual" and (last_full is None or p["at"] > last_full)]
    if not late:
        return []
    screens = sorted({s for p in late for s in p.get("screens") or [] if isinstance(s, str)})
    return [f"the newest runtime pass is a visual pass ({len(late)} since the last behaviour pass; screens {screens[:8]}): run one behaviour pass "
            "(T2R_PASS_MODE unset, the full checks of every screen the run changed) before the wrap-up, and check-runtime it"]


def _runtime_leak_reasons(run):
    """The final audit's reasons from the newest runtime pass: a sensitive key with a value in a response is a security finding the
    probe proved (no analyst needed to see it)."""
    p = Path(run) / "runtime-check.json"
    if not p.is_file():
        return []
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [f"{p.name} cannot be read"]
    keys = v.get("sensitiveKeys") if isinstance(v, dict) else None
    if not keys:
        return []
    where = sorted({str(k.get('path') or k.get('url') or k.get('key')) for k in keys if isinstance(k, dict)})[:5]
    return [f"the newest runtime pass ({v.get('at')}) found a sensitive key with a value in a response: {where}. Fix the producer, publish and "
            "run a runtime pass again; its check-runtime clears this"]


# ------------------------------------------------------------------ final-audit, check-analyst, compare
def _load_json(p, what):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")), None
    except (OSError, ValueError) as e:
        return None, f"cannot read {what} {p}: {e}"

def review_list(v):
    """Apply numbers from a reviewApplies list (ints, digit strings or {"apply": n} objects as changed-units prints them); [] when
    absent, None when malformed."""
    if v is None:
        return []
    if not isinstance(v, list):
        return None
    got = []
    for x in v:
        if isinstance(x, dict):
            x = x.get("apply")
        if isinstance(x, bool):
            return None
        if isinstance(x, int):
            got.append(x)
        elif isinstance(x, str) and x.strip().isdigit():
            got.append(int(x.strip()))
        else:
            return None
    return got

def _final_out(run, obj, code):
    """Print the final-audit result and keep it in <run>/final-audit.json (hook-protected), so end-run can check that the
    § 9 report quotes it."""
    try:
        _write_json(run / "final-audit.json", {"output": obj, "exitCode": code, "at": _stamp()})
    except OSError:
        pass
    out(obj, code)


def _final_nothing_changed(run, units_p):
    """final-audit when units-final.json is {"units": [], "reviewApplies": []}: every changed unit was read by a Security audit after its last change
    (changed-units --since-whole), so no new Security call is made. The newest merge-phase audit stands: the newest
    hook-saved merge-phase return (security-<N>.json) must exist, be a clean Security return and not be older than the last apply.
    A merge after it does not matter (a merge changes no content); an apply after it does."""
    reasons = []
    gate = _gate()
    units_doc, err = _load_json(run / "units.json", "units.json")
    all_units = units_doc.get("units") if isinstance(units_doc, dict) else None
    if err or not (isinstance(all_units, list) and all_units):
        reasons.append(err or f"{run / 'units.json'}: expected {{\"units\": [\"Name\", ...]}}")
    best = gate.newest_security(run)
    if best is None:
        # no change since the start needed an audit (every apply was inert or there were none): nothing to stand for
        reasons += _runtime_reasons(run)
        _final_out(run, {"pass": not reasons, "mode": "no-audit-needed", "note": f"{units_p} is empty and no Security return exists: no apply since the start changed what an audit reads",
                         "reasons": reasons}, 0 if not reasons else 1)
    t, p, sec = best
    if t < gate.last_unit_change(run):   # a fast-path apply (css-only, inert-ui, layout-only) changes no unit
        reasons.append(f"{p.name} is older than the last apply that changed a unit: something changed after it, so units-final.json cannot be empty; "
                       "run changed-units --since-whole again")
    if sec.get("unparsed") or sec.get("role") != "security":
        reasons.append(f"{p.name} is not a parsed Security return")
    findings = sec.get("findings")
    if not isinstance(findings, list):
        reasons.append(f"{p.name}: findings is missing or not a list")
    else:
        for i, f in enumerate(findings):
            sev = str(f.get("severity", "")).lower() if isinstance(f, dict) else ""
            if sev in ("security", "error") or sev not in SEVERITIES:
                reasons.append(f"{p.name}: finding {i} in {f.get('unit', '?') if isinstance(f, dict) else '?'} has severity {sev!r}")
    reasons += _runtime_reasons(run)
    _final_out(run, {"pass": not reasons, "mode": "nothing-changed", "standsFor": p.name,
                     "note": f"{units_p} is empty: every changed unit was read by a Security audit after its last change, so {p.name} (the newest audit) stands",
                     "reasons": reasons}, 0 if not reasons else 1)


def final_audit(units_p, run_dir=None):
    """End-of-run check (SKILL.md section 8.5). It makes no analyst call: every audit of a change runs before the merge that
    carries it (section 5.9). units-final.json is `changed-units --since-whole`: the units and wide lambdas no audit has read since
    their last change. Any left is a failure (audit them as before a merge, merge, publish and test again); none left lets the
    merged module's own audit stand (_final_nothing_changed). Both also fail on a sensitive key the newest runtime pass found."""
    reasons = []
    run = Path(run_dir) if run_dir else _run_dir()
    doc, err = _load_json(units_p, "units file")
    units = doc.get("units") if isinstance(doc, dict) else doc
    review_doc = review_list(doc.get("reviewApplies")) if isinstance(doc, dict) else []
    if err:
        reasons.append(err)
    elif not (isinstance(units, list) and all(isinstance(u, str) for u in units)):
        reasons.append(f"{units_p}: expected {{\"units\": [\"Name\", ...], \"reviewApplies\": [...]}}")
    elif review_doc is None:
        reasons.append(f"{units_p}: reviewApplies must be a list of apply numbers")
    elif not units and not review_doc:
        _final_nothing_changed(run, units_p)
    else:
        if units:
            reasons.append(f"units changed and no Security audit has read them since: {sorted(units)}")
        if review_doc:
            reasons.append(f"the lambdas of applies {review_doc} were not reviewed by a Security audit")
        reasons.append("every audit runs before the merge that carries the change: audit them as before a merge (SKILL.md section 5.9), "
                       "merge, publish, runtime test, then run changed-units --since-whole and this again")
    reasons += _runtime_reasons(run)
    _final_out(run, {"pass": not reasons, "reasons": reasons}, 0 if not reasons else 1)

# An edit that changes what a unit does needs the original as its spec: deleting or disabling a node, re-pointing a call, a new
# default or return value, a role check, a widget replaced. check-analyst rejects such an edit from the Logic or UI analyst unless it
# cites the Traditional unit (traditionalEvidence) or asks for it (needsTraditional). Mechanical edits (types, names, arguments,
# property values) need neither.
BEHAVIOUR_ROLES = ("logic-errors", "ui-best-practices", "ui-fidelity", "solve")
BEHAVIOUR = [
    (re.compile(r"\.\s*Delete\s*\("), "deletes something"),
    (re.compile(r"\bIsDisabled\b"), "disables a node"),
    (re.compile(r"\.\s*(?:Action|Destination|SourceBlock)\s*=(?!=)|\bSet(?:Action|Destination)\s*\("), "re-points a call or a destination"),
    (re.compile(r"\bSetDefaultValue\s*\(|\.\s*DefaultValue\s*=(?!=)"), "changes a default value"),
    (re.compile(r"\b(?:Roles|CheckRole|AnonymousAccess)\b"), "changes a role check"),
    (re.compile(r"\bCreateWidget\b"), "adds or replaces a widget"),
]
BEHAVIOUR_WORDS = re.compile(r"\b(?:delete|remove|disable|re-?point|replace|default value|role)\w*", re.I)


def _text(v):
    return isinstance(v, str) and bool(v.strip())


def behavioural(pe):
    """Why a proposedEdit changes behaviour, or None for a mechanical one. The lambda is read when there is one; a description-only
    edit counts only when it says editKind "behavioural" (the words of a description are too loose to judge on their own)."""
    if not isinstance(pe, dict):
        return None
    lam = pe.get("modelApiLambda")
    if _text(lam):
        for rx, why in BEHAVIOUR:
            if rx.search(lam):
                return why
        return None
    if str(pe.get("editKind", "")).lower() == "behavioural":
        m = BEHAVIOUR_WORDS.search(str(pe.get("description", "")))
        return "editKind behavioural" + (f": {m.group(0)}" if m else "")
    return None


def solve_reasons(packet, ret, findings, solver=True):
    """Every error of the packet's errorGroups is closed by a finding (its closesErrors) or explained (openErrors). A solver also gives
    each finding its group and a lambda (the manager applies it by reference and writes none); a Logic analyst's finding that closes no
    error needs neither."""
    rs = []
    groups = [g for g in packet.get("errorGroups") or [] if isinstance(g, dict)]
    want = {e.get("id") for g in groups for e in g.get("errors") or [] if isinstance(e, dict) and e.get("id")}
    gids = {g.get("id") for g in groups}
    closed = set()
    for i, f in enumerate(findings):
        if not isinstance(f, dict):
            continue
        ce = f.get("closesErrors", [])
        if not (isinstance(ce, list) and all(isinstance(x, str) for x in ce)):
            rs.append(f"finding {i}: closesErrors must be a list of error ids"); continue
        alien = [x for x in ce if x not in want]
        if alien:
            rs.append(f"finding {i} closes errors that are not in the packet: {alien[:5]}")
        closed |= set(ce)
        if not solver and not ce:
            continue
        if f.get("group") not in gids:
            rs.append(f"finding {i}: group {f.get('group')!r} is not one of the packet's errorGroups {sorted(gids)}")
        pe = f.get("proposedEdit")
        if solver and not _text(f.get("needsTraditional")) and not (isinstance(pe, dict) and _text(pe.get("modelApiLambda"))):
            rs.append(f"finding {i} has no proposedEdit.modelApiLambda: a solver writes the lambda (or asks needsTraditional)")
    oe = ret.get("openErrors", [])
    if not isinstance(oe, list):
        rs.append("openErrors must be a list of {\"id\", \"reason\"}"); oe = []
    left = {o.get("id") for o in oe if isinstance(o, dict) and _text(o.get("reason"))}
    gap = sorted(x for x in want if x not in closed and x not in left)
    if gap:
        rs.append(f"{len(gap)} error(s) of the packet are neither in a finding's closesErrors nor in openErrors with a reason: {gap[:5]}")
    return rs


def review_reasons(packet, ret):
    """A reviewer gives every solution of its packet a verdict, keyed by the lambda's sha256; a rejection says why and cites a rule."""
    rs = []
    sols = {s.get("sha256"): s.get("fix") for s in packet.get("solutions") or [] if isinstance(s, dict) and s.get("sha256")}
    if not sols:
        rs.append("the packet lists no solutions to review")
    revs = ret.get("reviews")
    if not isinstance(revs, list):
        return rs + ["reviews is missing or not a list"]
    seen = set()
    for i, r in enumerate(revs):
        if not isinstance(r, dict):
            rs.append(f"review {i} is not an object"); continue
        if r.get("sha256") not in sols:
            rs.append(f"review {i}: sha256 {str(r.get('sha256'))[:16]!r} is not a solution of the packet"); continue
        if r.get("verdict") not in ("accept", "reject"):
            rs.append(f"review {i} ({sols[r['sha256']]}): verdict must be accept or reject")
        elif r["verdict"] == "reject" and not (_text(r.get("reason")) and _text(r.get("ruleCite"))):
            rs.append(f"review {i} ({sols[r['sha256']]}) rejects without a reason and a ruleCite")
        seen.add(r["sha256"])
    gap = [f for s, f in sols.items() if s not in seen]
    if gap:
        rs.append(f"no verdict for {gap}")
    return rs


KINDS = ("breaks", "parity", "polish")


def triage_reasons(role, i, f):
    """Why finding i of a triaged packet (packet.triage) is not acceptable. Security: a `security` finding must show that the conversion
    or an apply made it worse (traditionalEvidence, introducedByApply) or be a sensitive-data leak (ruleCite into data-sensitivity.md);
    anything else is `hardening`, which never blocks and is never applied. Logic, UI and UI-fidelity: every finding says what kind it
    is, a `breaks` finding cites the failure it saw, a `parity` finding the Traditional behaviour, and `polish` is never an error and
    never closes a difference the packet lists (a difference visible against the Traditional screen is `parity`)."""
    out_, sev = [], f.get("severity")
    if role == "security":
        if sev == "security" and not (_text(f.get("traditionalEvidence")) or str(f.get("introducedByApply", "")).strip().isdigit()
                                       or "data-sensitivity" in str(f.get("ruleCite", ""))):
            out_.append(f"finding {i} is `security` with no evidence that the conversion or an apply made it worse (traditionalEvidence: what the "
                        "Traditional unit did, from its dump; or introducedByApply: the apply number): if the Traditional module allowed it, or you cannot "
                        "show otherwise, move it to the return's `hardening` list (it never blocks and is never applied)")
    elif role in ("logic-errors", "ui-best-practices", "ui-fidelity"):
        k = f.get("kind")
        if k not in KINDS:
            out_.append(f"finding {i} has no kind: breaks (an error, exception, missing dependency or wrong data, with its evidence), parity "
                        "(differs from the Traditional unit or screen, visibly or in behaviour, with the Traditional evidence) or polish "
                        "(a best-practice improvement that shows no difference from the Traditional screen, unused units)")
        elif k == "polish" and f.get("closesErrors"):
            out_.append(f"finding {i} is `polish` but closes {f['closesErrors'][:3]}: a difference the packet lists against the Traditional "
                        "screen (layout, missing or hidden element, size, overlap, popup or page, message) is `parity`, and is applied")
        elif k == "breaks" and not _text(f.get("evidence")):
            out_.append(f"finding {i} is `breaks` with no evidence: cite the validation message, the traced exception path or the runtime observation")
        elif k == "parity" and not (_text(f.get("traditionalEvidence")) or "raditional" in str(f.get("evidence") or "")):
            out_.append(f"finding {i} is `parity` with no Traditional evidence (what the Traditional unit does, from its dump)")
        elif k == "polish" and sev in ("error", "security"):
            out_.append(f"finding {i} is `polish` but has severity {sev}: a polish finding is best-practice or warning, and is listed for the report, never applied")
    return out_


def check_analyst(packet_p, ret_p):
    reasons = []
    packet, err = _load_json(packet_p, "packet")
    if err:
        bad(err)
    ret, err = _load_json(ret_p, "return")
    if err:
        out({"pass": False, "reasons": ["empty or unparsed return: " + err]}, 2)
    if not isinstance(packet, dict):
        bad(f"{packet_p}: the packet must be a JSON object")
    if not isinstance(ret, dict) or not ret:
        out({"pass": False, "reasons": ["the return is empty or not a JSON object"]}, 2)
    if ret.get("unparsed"):
        out({"pass": False, "reasons": ["the hook could not parse the analyst's return"]}, 2)
    if not packet.get("role"):
        reasons.append("the packet has no role to compare against")
    elif ret.get("role") != packet["role"]:
        reasons.append(f"role is {ret.get('role')!r}; the packet's role is {packet['role']!r}")
    names = [u.get("name") for u in packet.get("units") or [] if isinstance(u, dict) and isinstance(u.get("name"), str) and u["name"].strip()]
    if not names and not (packet.get("role") == "security" and review_list(packet.get("reviewApplies"))):
        # a Security packet may hold only reviewApplies: a wide apply that names no unit (build-packets --changed)
        reasons.append("the packet names no units (units is empty): an analyst packet must list the units it covers")
    rf = packet.get("ruleFiles")
    if not (isinstance(rf, list) and any(isinstance(x, str) and re.split(r"[\\/]", x)[-1] == "README.md" for x in rf)):
        reasons.append("the packet's ruleFiles does not list reference/rules/README.md")
    audited = ret.get("auditedUnits")
    # units the manager's script covers for the analyst: structurally identical clones of a listed representative, and static lookups
    via = [s for c in packet.get("equivalents") or [] if isinstance(c, dict) for s in (c.get("same") or []) if isinstance(s, str)]
    via += [s for s in packet.get("scannedStatic") or [] if isinstance(s, str)]
    if not isinstance(audited, list):
        reasons.append("auditedUnits is missing or not a list")
    else:
        gap = sorted(u for u in list(names) + via if not covers(audited, u))
        if gap:
            reasons.append(f"auditedUnits does not cover the packet's units (including equivalents.same and scannedStatic): {gap}")
    want = review_list(packet.get("reviewApplies"))
    if want is None:
        reasons.append("the packet's reviewApplies must be a list of apply numbers or {\"apply\": n} objects")
    elif want:
        got = _gate().reviewed(ret)
        if got is None:
            reasons.append("reviewedApplies must be a list of apply numbers")
        elif [k for k in want if k not in got]:
            reasons.append(f"reviewedApplies does not list the packet's reviewApplies: {[k for k in want if k not in got]}")
    findings = ret.get("findings")
    review = str(packet.get("role", "")).startswith("review-")
    if review and findings is None:
        findings = []
    if not isinstance(findings, list):
        reasons.append("findings is missing or not a list")
        findings = []
    if packet.get("role") == "solve":
        reasons += solve_reasons(packet, ret, findings)
    elif packet.get("role") in ("logic-errors", "ui-best-practices", "ui-fidelity") and packet.get("errorGroups"):
        reasons += solve_reasons(packet, ret, findings, solver=False)
    if packet.get("role") == "ui-fidelity":
        import visual_parity   # every fixable parity finding carries its lambda
        reasons += visual_parity.fidelity_reasons(findings, css_danger)
        reasons += visual_parity.fidelity_open_reasons(ret)
    if review:
        reasons += review_reasons(packet, ret)
    for i, f in enumerate(findings):
        if not isinstance(f, dict):
            reasons.append(f"finding {i} is not an object"); continue
        if not isinstance(f.get("unit"), str) or not f["unit"].strip():
            reasons.append(f"finding {i} has no unit")
        if f.get("severity") not in SEVERITIES:
            reasons.append(f"finding {i} severity {f.get('severity')!r} is not one of error|security|best-practice|warning|hardening")
        if not isinstance(f.get("ruleCite"), str) or not f["ruleCite"].strip():
            reasons.append(f"finding {i} has no ruleCite")
        if packet.get("triage") and f.get("severity") in SEVERITIES:
            reasons += triage_reasons(packet.get("role"), i, f)
        if "proposedEdit" in f:
            pe = f["proposedEdit"]
            lam = pe.get("modelApiLambda") if isinstance(pe, dict) else None
            desc = pe.get("description") if isinstance(pe, dict) else None
            # a fix is described (the manager writes the lambda); a lambda is optional, and one that is present has to be real
            if isinstance(pe, dict) and lam is not None and not isinstance(lam, str):
                reasons.append(f"finding {i} has a proposedEdit whose modelApiLambda is not a string")
            elif not (_text(lam) or _text(desc)):
                reasons.append(f"finding {i} has a proposedEdit with neither a description nor a modelApiLambda")
            elif packet.get("role") in BEHAVIOUR_ROLES:
                why = behavioural(pe)
                if why and not (_text(f.get("traditionalEvidence")) or _text(pe.get("traditionalEvidence")) or _text(f.get("needsTraditional"))):
                    reasons.append(f"finding {i} proposes a behavioural edit ({why}) without traditionalEvidence (what the Traditional unit "
                                   'does, from its dump, or "unavailable: <reason>") or a needsTraditional question')
    hard = ret.get("hardening")
    if hard is not None and not (isinstance(hard, list) and all(isinstance(h, dict) and isinstance(h.get("unit"), str) and h["unit"].strip()
                                                              and isinstance(h.get("class"), str) and h["class"].strip() for h in hard)):
        reasons.append("hardening must be a list of {unit, class, note} objects (class: a short name such as client-supplied-id or defence-in-depth)")
    out({"pass": not reasons, "reasons": reasons}, 0 if not reasons else 2)

def compare(a, b):
    info = {}
    for k, p in (("a", a), ("b", b)):
        try:
            data = Path(p).read_bytes()
        except OSError as e:
            bad(f"cannot read {p}: {e}")
        info[k] = {"path": p, "sha256": hashlib.sha256(data).hexdigest(), "length": len(data)}
    eq = info["a"]["sha256"] == info["b"]["sha256"]
    out({**info, "equal": eq}, 0 if eq else 1)


# ------------------------------------------------------------------ changed-units, apply-summary, shard_units
def _gate():
    """merge_gate.py next to this file; it is the one place that decides which units an apply touches."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import merge_gate
    return merge_gate

# What makes an apply a widget edit, for the UI pass after the first loop (SKILL.md section 4): creating, deleting or
# rewiring widgets, their events, bindings, styles or sizes. Logic-only applies (nodes, parameters, aggregates, roles) match none of these.
UI_EDIT = re.compile(r"\bCreateWidget\b|\bNRWidgets\b|\bUI\.Mobile\.Widgets\b|\bI(?:Mobile)?(?:Block)?InstanceWidget\b|\bIMobileWidget\b|\bIIfWidget\b|"
                     r"\.\s*(?:OnClick|OnChange)\b|\.\s*(?:Widgets|EventHandlers)\b|\bSet(?:Source|Variable|ImageContent)\s*\(|"
                     r"\.\s*(?:Style|StyleClasses|CustomStyle|ExtendedClass|Width|Height|Visible|Enabled|ShowHeader)\s*=(?!=)|"
                     r"\bGetAllDescendantsOfType\s*<\s*(?:[\w.]+\.)?I(?:Button|Link|Input|Container|Expression|Image|Icon|List|TableRecords|Dropdown|Checkbox|Switch|RadioGroup|Text\w*|Upload|Popup|Form)\b")


# An apply that only edits widgets and touches no data source, filter, entity, role, session, script, SQL, logic node or sensitive
# attribute reaches nothing the audit exists for: the gate counts it as changing no unit (kind "fastpath" in its output), like an
# edit the whitelist accepts. It is broader than the whitelist (any widget edit, not only the listed properties) and as strict about
# everything else: a single word of the deny lists makes it a change to audit.
INERT_EXTRA = {"Password", "PasswordHash", "Token", "Secret", "SecurityStamp", "ApiKey", "Script", "Scripts", "JavaScript", "Redirect",
               "ExternalURL", "SQL", "Sql", "User", "UserId", "Permission", "Permissions"}
LOGIC_NODES = re.compile(r"\bI(?:Assign|If|Switch|ForEach|Aggregate|SQL|Execute\w*|Raise\w*|JavaScript\w*|Destination|Message|RefreshData\w*|Trigger\w*)Node\b"
                         r"|\bCreateNode\s*<|\bIActionNode\b|\bServerActions\b|\bClientActions\b")


# An HTML attribute that runs script or loads a URL (onclick, href, src, ...), as a widget's extended property name; a style attribute
# is left to css_only, which reads its CSS.
RISKY_NAME = re.compile(r"\s*(?:on\w*|href|src\w*|action|formaction|data|xlink:href|ping|poster|background|style)\s*", re.I)
RISKY_ATTR = re.compile(r'(?:\.\s*Name\s*=|ExtendedProperties\s*\.\s*Named\s*\(|SetExtendedProperty\s*\()\s*@?"\s*'
                        r'(?:on\w*|href|src\w*|action|formaction|data|xlink:href|ping|poster|background|style)\s*"', re.I)
# (a.X, b.Y) = (...): a deconstruction sets members that no `.X =` pattern sees
TUPLE_SET = re.compile(r"\)\s*=(?![=>])")
_PLAIN_LIT = r'"([^"\\\n]*)"'   # a regular literal with no escape: its text is what the program sees


def _names_plain(nostr, kept, ok):
    """True when every `.Name =` sets a plain literal and every extended property is named (ExtendedProperties.Named(..),
    SetExtendedProperty(..)) by one, each accepted by `ok(name)`. A name built from a variable, a concatenation or an escape may
    spell anything (onclick), so it is never accepted."""
    sets = re.findall(r"\.\s*Name\s*=(?![=>])", nostr)
    plain = re.findall(r"\.\s*Name\s*=\s*" + _PLAIN_LIT + r"\s*[;)]", kept)
    if len(sets) != len(plain) or not all(ok(n) for n in plain):
        return False
    for m in re.finditer(r"(?:ExtendedProperties\s*\.\s*Named|SetExtendedProperty)\s*\(", kept):
        a = re.match(r"\s*" + _PLAIN_LIT + r"\s*[,)]", kept[m.end():])
        if not a or not ok(a.group(1)):
            return False
    return True


# The only members an inert widget edit reads straight off the module parameter: where the widgets are. Anything else (`eSpace.Settings`,
# `eSpace.Save()`, `eSpace.GetESpace()`) is a change to the module the audit reads, and an alias of the parameter hides what it reaches.
INERT_MODULE_MEMBERS = {"GetAllDescendantsOfType", "Screens", "Blocks", "WebScreens", "WebBlocks", "MobileFlows", "WebFlows", "Flows",
                        "Themes", "DefaultTheme"}


def _inert_scope_ok(nostr):
    """True when the lambda reaches the module only through INERT_MODULE_MEMBERS (the parameter is never aliased, passed on or used
    for another member) and names no static type (`Process.Start`, `File.WriteAllText`: a capitalised name that starts a member access).
    `nostr` is the code with literals and comments blanked."""
    arrow = nostr.find("=>")
    head = re.search(r"(?:\(\s*(?:[\w.<>\[\]?]+\s+)?([A-Za-z_]\w*)\s*\)|\b([A-Za-z_]\w*))\s*$", nostr[max(0, arrow - 200):arrow]) if arrow > 0 else None
    if not head:
        return False
    param = head.group(1) or head.group(2)
    body = nostr[arrow + 2:]
    if re.search(rf"\b{re.escape(param)}\b(?!\s*\.\s*(?:{'|'.join(sorted(INERT_MODULE_MEMBERS))})\b)", body):
        return False
    bare = re.sub(r"<[^<>()]*>", " ", body)   # type arguments (OfType<IContainerWidget>) are names, not receivers
    return not re.search(r"(?<![\w.@])[A-Z]\w*\s*\.\s*[A-Za-z_]", bare)


def inert_ui(code):
    """True when `code` only edits widgets and names nothing on the deny lists (see INERT_EXTRA and DENY_WORDS), names no extended
    property that runs script or loads a URL, binds no event, data source or variable, sets every widget value to a constant
    (widget_value_problems: quoted OutSystems text, a boolean or a number; a layout value for Width, Height, margins, icons), and
    reaches the module only through INERT_MODULE_MEMBERS with no static type (_inert_scope_ok)."""
    nostr, lits, interp = _scan(code)
    if interp or hides_code(code) or TUPLE_SET.search(nostr) or not UI_EDIT.search(nostr) or LOGIC_NODES.search(nostr):
        return False
    if not _inert_scope_ok(nostr):
        return False
    kept = _scan(code, keep_strings=True)[0]
    if RISKY_ATTR.search(kept) or not _names_plain(nostr, kept, lambda n: not RISKY_NAME.fullmatch(n)) or widget_value_problems(code):
        return False
    words = set(re.findall(r"[A-Za-z_]\w*", nostr + " " + lits))
    words |= {w[1:] for w in words if len(w) > 2 and w[0] == "I" and w[1].isupper()}
    return not (words & (DENY_WORDS | INERT_EXTRA))


# A CSS-only apply (SKILL.md, "Edits that change no unit"): it sets the StyleSheet of a theme, screen or block, a widget's style
# properties, or a widget's style/class attribute, to literal text, and does nothing else. CSS reaches no data, role or logic, so the
# gate counts it as changing no unit, like inert_ui. Unlike inert_ui, the deny words are looked for in the code only, not in CSS or
# class text (a class "Session-banner" or a selector ".login-Password-input" is not a session or a password). A widget's style value
# is an OutSystems expression: it must be quoted text alone (style_value_problems). The CSS must load nothing and run nothing.
STYLE_PROPS = {"StyleSheet", "Style", "StyleClasses", "CustomStyle", "ExtendedClass"}
STYLE_EXPR_PROPS = ("StyleClasses", "Style", "CustomStyle", "ExtendedClass")   # expressions; StyleSheet is CSS text
STYLE_CALLS = {"SetStyle", "SetStyleClasses", "SetExtendedProperty", "SetValue", "CreateExtendedProperty"}
STYLE_READS = STYLE_PROPS | {"Name", "Themes", "Theme", "DefaultTheme", "MobileThemes", "DefaultMobileTheme", "Screens", "Blocks",
                             "WebScreens", "WebBlocks", "MobileFlows", "WebFlows", "Flows", "Nodes", "Widgets", "ExtendedProperties",
                             "TrueBranch", "FalseBranch", "Count", "Length", "Empty"}
# Reads on top of READ_CALLS (which has Contains, Replace, IndexOf, Substring, Trim): the style text as a string, and a flattening LINQ
# read (eSpace.MobileFlows.SelectMany(f => f.Nodes...)) to find the widgets whose style is set.
STYLE_TEXT_CALLS = {"ToString", "LastIndexOf", "TrimStart", "TrimEnd", "SelectMany"}
# The idempotency guard of a CSS lambda: `throw new Exception("<literal>");` (literals joined by + allowed), as the scan sees it
# (strings blanked to ""). It only aborts the apply. `new` anywhere else (an object, a collection, an Exception of a variable) is refused.
CSS_GUARD = re.compile(r'\bthrow\s+new\s+(?:System\s*\.\s*)?Exception\s*\(\s*""(?:\s*\+\s*"")*\s*\)\s*;')
STYLE_ATTR = r'"(?:style|class)"'
CSS_DANGER = re.compile(r"@import|expression\s*\(|(?:java|vb)script\s*:|behavior\s*:|-moz-binding|<\s*[/!a-z]|//|"
                        r"url\s*\(\s*['\"]?\s*[a-z][\w+.-]*\s*:", re.I)
# CSS functions that load a resource; their target must be a plain relative path (no scheme, host, query or escape)
URL_FUNC = re.compile(r"(?<![\w-])(?:-webkit-)?(url|image-set|image|cross-fade|element|src)\s*\(", re.I)
PLAIN_TARGET = re.compile(r"[\w./-]*")
_CS_ESC = re.compile(r'\\(u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8}|x[0-9A-Fa-f]{1,4}|.)', re.S)
_CSS_ESC = re.compile(r"\\(?:([0-9A-Fa-f]{1,6})[ \t\n\f]?|\r?\n|(.))", re.S)
_LIT_AT = re.compile(r'@"(?:[^"]|"")*"|"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')


def _cs_unescape(raw, doubled=True):
    """A C# literal's text as the program sees it (a verbatim string's "" is also read as one quote; doubled=False: a regular
    string's text, where "" cannot occur unescaped)."""
    def one(m):
        e = m.group(1)
        if e[0] in "uUx" and len(e) > 1:
            try:
                return chr(int(e[1:], 16))
            except (ValueError, OverflowError):
                return "\ufffd"
        return {"n": "\n", "r": "\r", "t": "\t", "0": "\0"}.get(e, e)
    t = _CS_ESC.sub(one, raw)
    return t.replace('""', '"') if doubled else t


def _css_unescape(t):
    """CSS text with its escapes decoded, left to right in one pass (so `\\\\e` is a backslash and an e, not U+000E)."""
    def one(m):
        if m.group(1):
            return chr(min(int(m.group(1), 16), 0x10FFFF))
        return m.group(2) if m.group(2) is not None else ""
    return _CSS_ESC.sub(one, t)


def _url_target(t):
    """The first url() / image-set() / ... in decoded CSS whose target is not a plain relative path, or None."""
    for m in URL_FUNC.finditer(t):
        j = t.find(")", m.end())
        body = t[m.end():j if j >= 0 else len(t)]
        quoted = [a or b for a, b in re.findall(r"\"([^\"]*)\"|'([^']*)'", body)]
        targets = quoted or ([body] if m.group(1).lower() == "url" else [])
        for x in targets:
            x = x.strip()
            if not PLAIN_TARGET.fullmatch(x) or "//" in x:
                return f"{m.group(0)}{x[:40]}"
    return None


def css_danger(text):
    """The first thing in style text that loads or runs something (an external or non-plain url() / image-set() target, @import,
    expression(), a script URL, a binding, markup), or None. `text` may be a literal as written in C#: it is read as written and
    unescaped, each with CSS comments removed and CSS escapes decoded, and a backslash then read as a slash (a URL parser does), so
    `@\\69mport`, `\\u0040import`, `@im/**/port` and `url("/\\\\evil.example")` count."""
    for v in (text, _cs_unescape(text)):
        t0 = re.sub(r"/\*.*?\*/", "", v, flags=re.S)
        t = _css_unescape(t0).replace("\\", "/")
        m = CSS_DANGER.search(t0) or CSS_DANGER.search(t)
        if m:
            return m.group(0)
        u = _url_target(t)
        if u:
            return u
    return None


def _style_text(lit):
    """True when a literal is constant style text: an expression that is only quoted text ("\\"btn\\"" + "\\" x\\""), or CSS
    (outside quoted text it has { } ; or :, which no expression has). Anything else may be an expression that reads data."""
    rest = re.sub(r'"(?:[^"]|"")*"', "", lit)
    if '"' in lit and re.fullmatch(r"[\s+]*", rest):
        return True
    return bool(re.search(r"[{};:]", rest))


def _expr_end(text, i, stops):
    """Where the C# expression starting at i ends: the first character of `stops` at bracket depth 0 outside literals, or an
    unmatched closing bracket, or the end of the text."""
    depth = 0
    while i < len(text):
        m = _LIT_AT.match(text, i)
        if m:
            i = m.end()
            continue
        c = text[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                return i
            depth -= 1
        elif depth == 0 and c in stops:
            return i
        i += 1
    return i


def _literal_value(expr):
    """The text a C# expression made only of string literals joined by + evaluates to, or None when it is anything else."""
    parts, rest, pos = [], [], 0
    for m in _LIT_AT.finditer(expr):
        tok = m.group(0)
        if tok.startswith("'"):
            return None
        rest.append(expr[pos:m.start()])
        pos = m.end()
        parts.append(tok[2:-1].replace('""', '"') if tok.startswith("@") else _cs_unescape(tok[1:-1], doubled=False))
    rest.append(expr[pos:])
    if not parts or not re.fullmatch(r"[\s+()]*", "".join(rest)):
        return None
    return "".join(parts)


def _os_constant(v):
    """True when an OutSystems expression is quoted text alone ("btn" + " x"): it reads no variable, aggregate or action."""
    return "\\" not in v and re.fullmatch(r"[\s+]*", re.sub(r'"(?:[^"]|"")*"', "", v)) is not None


_OS_QUOTED = re.compile(r'"((?:[^"]|"")*)"')


def _os_text(v):
    """The text an OutSystems expression made of quoted pieces joined by + evaluates to (`"java" + "script:x"` is `javascript:x`), or
    None when it holds no quoted piece."""
    parts = _OS_QUOTED.findall(v)
    return "".join(p.replace('""', '"') for p in parts) if parts else None


# What an evaluated OutSystems text value must not be: script or markup, CSS that loads or runs something, or a URL to another origin
# (protocol-relative, backslashes, or with a scheme). A `//` in the middle of a sentence is just text.
OS_TEXT_DANGER = re.compile(r"(?:java|vb)script\s*:|<\s*[/!a-z]|@import|expression\s*\(|behavior\s*:|-moz-binding|"
                            r"^\s*(?:[a-z][\w+.-]*:)?[/\\]{2}|url\s*\(\s*['\"]?\s*[a-z][\w+.-]*\s*:", re.I)


def _os_text_danger(s):
    """The first thing in the evaluated OutSystems text `s` that loads or runs something, or None."""
    if not s:
        return None
    m = OS_TEXT_DANGER.search(s)
    return m.group(0) if m else _url_target(_css_unescape(s).replace("\\", "/"))


def _os_value_danger(v):
    """_os_text_danger of the text the OutSystems expression `v` evaluates to, or None: quoted pieces joined by + can spell a URL, a
    script URL or markup that no single piece shows."""
    return _os_text_danger(_os_text(v))


def dangerous_strings(code):
    """The first thing that loads or runs something (css_danger) in the text the string literals of `code` add up to, or None. Each
    literal is read alone, and each run of literals joined by + is read as the one string it evaluates to; every one of those is
    read as written and again as an OutSystems expression of quoted pieces (_os_text). So `"@imp" + "ort 'https:" + "//e.com/x.css'"`,
    and the widget expression text `"\\"java\\" + \\"script:alert(1)\\""`, are found though no single literal shows them."""
    kept = _scan(code, keep_strings=True)[0]
    toks = list(_LIT_AT.finditer(kept))
    values = [_literal_value(t.group(0)) for t in toks]
    i = 0
    while i < len(toks):
        j = i
        while j + 1 < len(toks) and re.fullmatch(r"[\s()]*\+[\s+()]*", kept[toks[j].end():toks[j + 1].start()]):
            j += 1
        if j > i:
            values.append(_literal_value(kept[toks[i].start():toks[j].end()]))
        i = j + 1
    for v in values:
        danger = (css_danger(v) if v else None) or (_os_value_danger(v) if v else None)
        if danger:
            return danger
    return None


def _style_attr_vars(kept, nostr, strict=True):
    """Variables that hold a style or class attribute: set once from ExtendedProperties.Named("style"|"class"), or from
    CreateExtendedProperty() and named by a literal `v.Name = "style"|"class";` (strict=False: named or not)."""
    out = set()
    for v, src in re.findall(r"\b([A-Za-z_]\w*)\s*=\s*[^;=]*?\.\s*(CreateExtendedProperty\s*\(\s*\)|ExtendedProperties\s*\.\s*Named\s*\(\s*"
                             + STYLE_ATTR + r"\s*\))\s*;", kept, re.I):
        if len(re.findall(rf"\b{v}\s*=(?![=>])", nostr)) != 1:
            continue
        if strict and src.startswith("Create") and not re.search(rf"\b{v}\s*\.\s*Name\s*=\s*" + STYLE_ATTR + r"\s*;", kept, re.I):
            continue
        out.add(v)
    return out


def style_value_problems(code):
    """Why a widget style value the code sets is not constant text, [] when each one is. Style, StyleClasses, CustomStyle,
    ExtendedClass and a style/class attribute hold an OutSystems expression: one that names a variable, an aggregate attribute or a
    function can bring data to the client (Reactive fetches only the attributes the screen uses) or run logic, so the value must be
    C# string literals joined by + whose text is quoted OutSystems text alone ("\\"btn\\""). A theme's StyleSheet is CSS, not an
    expression: css_danger reads it."""
    kept = _scan(code, keep_strings=True)[0]
    out = []

    def check(what, expr):
        v = _literal_value(expr)
        if v is None:
            out.append(f"{what} is set to something other than string literals (a variable, call or condition)")
        elif not _os_constant(v):
            out.append(f"{what} is set to an expression that is not quoted text alone ({v[:60]!r}): it can read data or run logic")
        elif _os_value_danger(v):
            out.append(f"{what} is set to quoted text that adds up to something that loads or runs code ({_os_value_danger(v)!r})")

    for m in re.finditer(r"\.\s*(" + "|".join(STYLE_EXPR_PROPS) + r")\s*\+?=(?![=>])", kept):
        check(m.group(1), kept[m.end():_expr_end(kept, m.end(), ";,")])
    for m in re.finditer(r"\.\s*(SetStyle|SetStyleClasses)\s*\(", kept):
        check(m.group(1), kept[m.end():_expr_end(kept, m.end(), "")])
    for m in re.finditer(r"\bSetExtendedProperty\s*\(", kept):
        a = _expr_end(kept, m.end(), ",")
        name = _literal_value(kept[m.end():a])
        if a < len(kept) and kept[a] == "," and (name is None or name.strip().lower() in ("style", "class")):
            check("a style/class attribute", kept[a + 1:_expr_end(kept, a + 1, ",")])
    attrs = _style_attr_vars(kept, _scan(code)[0], strict=False)
    recv = r"(?:ExtendedProperties\s*\.\s*Named\s*\(\s*" + STYLE_ATTR + r"\s*\)" + "".join(rf"|\b{v}" for v in attrs) + r")\s*"
    for m in re.finditer(recv + r"\.\s*SetValue\s*\(", kept, re.I):
        check("a style/class attribute", kept[m.end():_expr_end(kept, m.end(), "")])
    for m in re.finditer(recv + r"\.\s*Value\s*\+?=(?![=>])", kept, re.I):
        check("a style/class attribute", kept[m.end():_expr_end(kept, m.end(), ";,")])
    return list(dict.fromkeys(out))


# Widget values an apply sets. Every other value is an OutSystems expression (Expression/Text Value, Label, Visible, Enabled, Title,
# Placeholder, an argument, an extended property...): an identifier in it (an aggregate attribute, a variable, a function) can bring
# data to the client or run logic, so a fast path accepts only quoted OutSystems text, or a plain boolean or number.
LAYOUT_PROPS = {"Width", "Height", "MarginLeft", "MarginTop", "MarginRight", "MarginBottom", "HorizontalPosition", "VerticalPosition",
                "IconSize", "Icon"}   # layout values ("(fill parent)", "4 col", "plus"), not expressions
NEVER_FAST_PROPS = {"Source", "Action", "Destination", "Target", "Variable", "Handler", "Handlers", "EventHandlers", "DataSource"}
NEVER_FAST_CALLS = {"SetSource", "SetVariable", "SetImageContent", "SetHandler", "SetAction", "SetDestination", "SetTarget",
                    "SetEventHandler", "AddEventHandler", "CreateEventHandler"}
_PLAIN_SCALAR = re.compile(r"\s*(?:true|false|True|False|-?\d+(?:\.\d+)?[fFdDmM]?)\s*")


def _layout_value(v):
    """True for a layout value with no member access or call ("(fill parent)", "4 col", "100px", "plus")."""
    return (re.fullmatch(r"[\w\s().%,-]*", v) is not None and not re.search(r"[A-Za-z_]\w*\s*\(", v)
            and not re.search(r"\w\s*\.\s*[A-Za-z_]", v))


def widget_value_problems(code):
    """Why a widget value the code sets is not constant, [] when each one is (style values: style_value_problems). An event or
    action binding, a data source or a variable binding is never constant."""
    kept = _scan(code, keep_strings=True)[0]
    nostr = _scan(code)[0]
    out = list(style_value_problems(code))
    if re.search(r"\.\s*(?:On[A-Z]\w*|EventHandlers)\b", nostr):
        out.append("binds an event (OnClick, OnChange, an event handler): it runs logic")
    for m in re.finditer(r"\.\s*(" + "|".join(sorted(NEVER_FAST_CALLS)) + r")\s*\(", nostr):
        out.append(f"calls .{m.group(1)}(): a data source, variable or content binding")
    if re.search(r"\]\s*(?:[+\-*/|&^%]|<<|>>|\?\?)?=(?![=>])", nostr):
        out.append("assigns through an indexer, which no member check sees")
    if re.search(r"\bnew\b[^;{}()]*(?:\([^()]*\))?\s*\{[^{}]*\b[A-Za-z_]\w*\s*=(?![=>])", nostr):
        out.append("an object initializer sets members no member check sees")

    def check(what, expr, layout=False):
        if _PLAIN_SCALAR.fullmatch(expr):
            return
        v = _literal_value(expr)
        if v is None:
            out.append(f"{what} is set to something other than literals (a variable, call or condition)")
        elif not (_os_constant(v) or _PLAIN_SCALAR.fullmatch(v) or (layout and _layout_value(v))):
            out.append(f"{what} is set to an expression that is not quoted text, a boolean or a number ({v[:60]!r}): it can read data")
        elif _os_value_danger(v):
            out.append(f"{what} is set to quoted text that adds up to something that loads or runs code ({_os_value_danger(v)!r})")

    for m in re.finditer(r"\.\s*([A-Za-z_]\w*)\s*(?:<<|>>|\?\?|[+\-*/|&^%])?=(?![=>])", kept):
        p = m.group(1)
        if p in ("Name", "StyleSheet") or p in STYLE_EXPR_PROPS:
            continue   # names: _names_plain; StyleSheet: CSS (css_danger); style values: style_value_problems
        if p in NEVER_FAST_PROPS or p.startswith("On"):
            out.append(f"sets .{p}: a binding, data source or event")
            continue
        check(p, kept[m.end():_expr_end(kept, m.end(), ";,")], layout=p in LAYOUT_PROPS)
    for m in re.finditer(r"\.\s*SetValue\s*\(", kept):
        check("SetValue", kept[m.end():_expr_end(kept, m.end(), "")])
    for m in re.finditer(r"\bSetArgumentValue\s*\(", kept):
        args = kept[m.end():_expr_end(kept, m.end(), "")]
        if re.search(r'Named\s*\(\s*"StartIndex"\s*\)', args) and '"List_Navigation_GetStartIndex(' in args:
            continue   # the one inert argument rebind the rules name (pagination.md)
        a = _expr_end(args, 0, ",")
        check("an argument value", args[a + 1:] if a < len(args) else "")
    return list(dict.fromkeys(out))


_SS_LIT = r'(?:@"(?:[^"]|"")*"|"(?:[^"\\\n]|\\.)*")'
_SS_REPLACE = re.compile(r"\.\s*Replace\s*\(\s*(" + _SS_LIT + r")\s*,\s*(" + _SS_LIT + r")\s*\)")
_SS_READ = re.compile(r"\b[A-Za-z_]\w*(?:\s*\.\s*[A-Za-z_]\w*(?:\s*\(\s*" + _SS_LIT + r"\s*\))?)*\s*\.\s*StyleSheet\b")


def _stylesheet_edit_safe(expr, max_pieces=4):
    """True when `expr`, the right side of a StyleSheet assignment that is not literals alone, edits the stylesheet that is already
    there with literals only (`t.StyleSheet.Replace(".a{}", ".b{}") + ".c{}"`: reads of a StyleSheet, .Replace(literal, literal) and
    string literals joined by +) and nothing the text it adds can spell, in any order, loads or runs something. The text already in the
    stylesheet is not known here, and a Replace puts its new text anywhere in it, so every order of the added pieces is read (and more
    than `max_pieces` of them is not css-only: that is audited). What an earlier apply left in the stylesheet is for the audit of that apply."""
    from itertools import permutations
    pieces = [_literal_value(m.group(2)) for m in _SS_REPLACE.finditer(expr)]
    rest = _SS_READ.sub(" ", _SS_REPLACE.sub(" ", expr))
    rest = re.sub(_SS_LIT, lambda m: pieces.append(_literal_value(m.group(0))) or " ", rest)
    if not re.fullmatch(r"[\s+()]*", rest) or None in pieces or len(pieces) > max_pieces:
        return False
    return not any(css_danger(piece) for piece in pieces) and not any(css_danger("".join(p)) for p in permutations(pieces))


def css_only(code):
    """True when `code` only sets style text (STYLE_PROPS, a style/class extended property) to literals, CSS_DANGER finds nothing in
    them, every widget style value is quoted text alone (style_value_problems), and the code names nothing on the deny lists. Lookups
    by name, LINQ reads, string methods on the style text (STYLE_TEXT_CALLS), local variables and the idempotency guard (CSS_GUARD:
    `if (css.Contains("<marker>")) { throw new Exception("<literal>"); }`) are allowed; any other call, member, assignment (a tuple
    deconstruction included), `new` or construct the scan cannot read makes it False (the normal classification applies)."""
    nostr, _, interp = _scan(code)
    nostr = CSS_GUARD.sub(" ", nostr)
    if interp or hides_code(code) or not nostr.strip() or TUPLE_SET.search(nostr) or \
            re.search(r"[\\@#]|\+\+|--|\]\s*(?:[+\-*/|&^%]|<<|>>|\?\?)?=(?!=)|\bnew\b", nostr):
        return False
    if LOGIC_NODES.search(nostr):
        return False
    words = set(re.findall(r"[A-Za-z_]\w*", nostr))
    if (words | {w[1:] for w in words if len(w) > 2 and w[0] == "I" and w[1].isupper()}) & (DENY_WORDS | INERT_EXTRA):
        return False
    bare = re.sub(r"<[^<>()]*>", " ", nostr)   # type arguments (OfType<IMobileScreen>) are names, checked above
    for m in re.finditer(r"(?<![\w.])([A-Za-z_]\w*)\s*\(", bare):
        if m.group(1) not in BARE_OK:
            return False
    calls = set()
    for m in re.finditer(r"\.\s*([A-Za-z_]\w*)\s*(\()?", bare):
        if m.group(2):
            if m.group(1) not in (READ_CALLS - {"GetType"}) | STYLE_CALLS | STYLE_TEXT_CALLS:
                return False
            calls.add(m.group(1))
        elif m.group(1) not in STYLE_READS:
            return False
    sets = re.findall(r"\.\s*(\w+)\s*(<<|>>|\?\?|[+\-*/|&^%])?=(?![=>])", nostr)
    if any(p not in STYLE_PROPS | {"Name"} or op not in ("", "+") or (p == "Name" and op) for p, op in sets):
        return False
    kept = _scan(code, keep_strings=True)[0]
    # the only name a CSS-only apply sets or reads an attribute by is style or class, as a plain literal
    if not _names_plain(nostr, kept, lambda n: n.strip().lower() in ("style", "class")):
        return False
    if "SetValue" in calls:
        # only on an attribute named style or class: ExtendedProperties.Named("style").SetValue(..), or a variable set once from
        # ExtendedProperties.Named("style"), or from CreateExtendedProperty() and then named "style" / "class" by a literal
        attrs = _style_attr_vars(kept, nostr)
        for m in re.finditer(r"\.\s*SetValue\s*\(", kept):
            before = kept[:m.start()]
            if not (re.search(r"ExtendedProperties\s*\.\s*Named\s*\(\s*" + STYLE_ATTR + r"\s*\)\s*$", before, re.I)
                    or any(re.search(rf"\b{v}\s*$", before) for v in attrs)):
                return False
    if not (any(p in STYLE_PROPS for p, _ in sets) or calls & {"SetStyle", "SetStyleClasses", "SetExtendedProperty", "SetValue"}):
        return False
    if style_value_problems(code):
        return False
    if stylesheet_problem(code):
        return False
    if dangerous_strings(code):
        return False
    lits = [m.group(1) if m.group(1) is not None else m.group(2)
            for m in re.finditer(r'@"((?:[^"]|"")*)"|"((?:[^"\\\n]|\\.)*)"|\'(?:[^\'\\\n]|\\.)*\'', kept)
            if m.group(1) is not None or m.group(2) is not None]
    for raw in lits:
        lit = _cs_unescape(raw)
        if css_danger(raw):
            return False
        if not _style_text(lit) and set(re.findall(r"[A-Za-z_]\w*", lit)) & (DENY_WORDS | INERT_EXTRA):
            return False
    return True


# A layout-only apply (SKILL.md, "Edits that change no unit"): it moves nodes or widgets on the canvas and does nothing else. A position
# is a number the editor draws with; it reaches no data, role or logic, so the gate counts such an apply as changing no unit, like
# css_only. Nothing but a position may be assigned and the only calls are reads, so a string literal can only be a lookup key
# (`Named("X")`, `n.Label == "Role gate"`): the deny words are looked for in the code only, not in those literals. fastpath reads
# literals as well on purpose, because there a literal can be a value that reaches data; here it cannot. (A hand-written
# `node.VerticalPosition = node.VerticalPosition + 700`, found through `n.Label == "Role gate"`, would otherwise be audited because
# fastpath reads "Role" in that label and wants a literal for the position.)
POSITION_PROPS = ("HorizontalPosition", "VerticalPosition")
LAYOUT_READS = {"Nodes", "Widgets", "Screens", "Blocks", "WebScreens", "WebBlocks", "MobileFlows", "WebFlows", "Flows", "ServerActions",
                "ClientActions", "ScreenActions", "Name", "Label", "Count", "Length", "Empty", "Target", "TrueTarget", "FalseTarget",
                "CycleTarget"} | set(POSITION_PROPS)


def layout_only(code):
    """True when `code` only changes HorizontalPosition / VerticalPosition, each to an integer literal or to the same property of the
    same receiver plus or minus an integer literal (`n.VerticalPosition = n.VerticalPosition + 700`, `n.VerticalPosition += 700`), and
    the rest is lookups: named collections, LINQ reads and local variables. Any other assignment, call, member, `new`, or construct the
    scan cannot read makes it False, and so does a deny word in the code (not in a lookup literal)."""
    nostr, _, interp = _scan(code)
    if interp or hides_code(code) or not nostr.strip() or TUPLE_SET.search(nostr) or \
            re.search(r"[\\@#]|\+\+|--|\]\s*(?:[+\-*/|&^%]|<<|>>|\?\?)?=(?!=)|\bnew\b", nostr):
        return False
    words = set(re.findall(r"[A-Za-z_]\w*", nostr))
    if (words | {w[1:] for w in words if len(w) > 2 and w[0] == "I" and w[1].isupper()}) & (DENY_WORDS | INERT_EXTRA):
        return False
    # Type arguments of a generic call (`OfType<IIfNode>()`) are names, checked above. Only those are removed: a name, `.`, `,` and
    # nested `<>` between `<` and a `>` that a call's `(` follows. A comparison (`n.VerticalPosition < 100 && n.Foo > 2`) is no such
    # span (it starts with a number, or holds `&`, `|`, `=` or `;`), so the members inside it are read and checked like any others.
    bare = re.sub(r"(?<=\w)\s*<\s*[A-Za-z_][\w.,\s?<>\[\]]*>(?=\s*\()", " ", nostr)
    for m in re.finditer(r"(?<![\w.])([A-Za-z_]\w*)\s*\(", bare):
        if m.group(1) not in BARE_OK:
            return False
    for m in re.finditer(r"\.\s*([A-Za-z_]\w*)\s*(\()?", bare):
        if m.group(2):
            if m.group(1) not in READ_CALLS - {"GetType"}:
                return False
        elif m.group(1) not in LAYOUT_READS:
            return False
    sets = re.findall(r"\.\s*(\w+)\s*(<<|>>|\?\?|[+\-*/|&^%])?=(?![=>])", nostr)
    if not sets or any(p not in POSITION_PROPS or op not in ("", "+", "-") for p, op in sets):
        return False
    kept = _scan(code, keep_strings=True)[0]
    moves = list(re.finditer(r"([A-Za-z_][\w.]*)\s*\.\s*(HorizontalPosition|VerticalPosition)\s*([+\-]?)=(?![=>])", kept))
    if len(moves) != len(sets):   # a receiver that is a call or an index is not a plain name chain
        return False
    for m in moves:
        rhs = kept[m.end():_expr_end(kept, m.end(), ";")].strip()
        if re.fullmatch(r"-?\d+", rhs):
            continue
        same = re.fullmatch(rf"{re.escape(m.group(1))}\s*\.\s*{m.group(2)}\s*[+\-]\s*\d+", rhs)
        if not (same and not m.group(3)):
            return False
    return True


# What may follow the stylesheet's own text in `t.StyleSheet = <its text> + "<literal>"`: optional whitespace, then a character no
# token that loads or runs something can continue across (a selector, a block, a separator) or the opening of a comment. So the
# literal cannot complete a token the existing text ends with ("url(" + "http:evil.example/x)", "@im" + "port").
SAFE_HEAD = re.compile(r"\s*(?:[.#\[{};,>~]|/\*\s)")
TEXT_OPS = {"ToString", "Replace", "Substring", "Trim", "TrimEnd", "TrimStart"}   # what may run on the stylesheet's text on its way back


def _lit_code(code):
    """(code with comments blanked and each string or char literal replaced by \x01<n>\x02, the literals' values)."""
    kept = _scan(code, keep_strings=True)[0]
    vals = []

    def one(m):
        raw = m.group(0)
        if raw.startswith("@"):
            vals.append(raw[2:-1].replace('""', '"'))
        else:
            vals.append(_cs_unescape(raw[1:-1], doubled=False))
        return f"\x01{len(vals) - 1}\x02"
    return _LIT_AT.sub(one, kept), vals


def _split_top(expr, sep="+"):
    """expr split on `sep` outside parentheses and brackets."""
    parts, depth, cur = [], 0, ""
    for c in expr:
        if c in "([":
            depth += 1
        elif c in ")]":
            depth -= 1
        if c == sep and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += c
    return parts + [cur]


def _norm_recv(r, vals, aliases):
    r = re.sub(r"\s+", "", r)
    r = aliases.get(r, r)
    return re.sub(r"\x01(\d+)\x02", lambda m: repr(vals[int(m.group(1))]), r)


def stylesheet_problem(code):
    """_stylesheet_scan's reason, or None."""
    return _stylesheet_scan(code)[0]


def stylesheet_texts(code):
    """The literal text each StyleSheet assignment of `code` sets or appends, joined (_stylesheet_scan); [] when it cannot tell."""
    return _stylesheet_scan(code)[1]


def _stylesheet_scan(code):
    """(why a StyleSheet assignment is not plain CSS text or None, the joined literal texts the assignments add). Why a StyleSheet assignment is not plain CSS text, or None. Every `X.StyleSheet =` / `+=` must be either literal text (literals
    joined by +, or variables holding them) or X's OWN stylesheet text (read from X.StyleSheet, through ToString / Replace with literal
    arguments / Substring(0, n) / Trim()) followed by literal text that starts with SAFE_HEAD. The joined literal text is checked whole
    (css_danger), so "url(ht" + "tps:/" + "/x" is seen as one URL. A method call on a literal, another theme's stylesheet, a literal
    variable assigned twice and a stylesheet variable assigned anything else are refused."""
    lc, vals = _lit_code(code)
    texts = []
    if re.search(r"\x02\s*\.", lc):
        return "a method is called on a string literal", texts
    stmts = [s.strip() for s in re.split(r"[;{}]", lc)]
    consts, derived, aliases, assigned = {}, {}, {}, {}

    def lit_value(term):
        t = term.strip()
        while t.startswith("(") and t.endswith(")"):
            t = t[1:-1].strip()
        m = re.fullmatch(r"\x01(\d+)\x02", t)
        if m:
            return vals[int(m.group(1))]
        return consts.get(t) if re.fullmatch(r"[A-Za-z_]\w*", t) else None

    def lits_of(expr):
        out = []
        for term in _split_top(expr):
            v = lit_value(term)
            if v is None:
                return None
            out.append(v)
        return "".join(out)

    def sources(expr):
        """The receivers whose StyleSheet `expr` reads (directly or through a stylesheet variable), or None when it reads none."""
        src = set()
        for m in re.finditer(r"([\w.\s()\x01\x02]*?)\.\s*StyleSheet\b(?!\s*=[^=])", expr):
            src.add(_norm_recv(m.group(1).split("=")[-1].strip().lstrip("("), vals, aliases))
        for v in re.findall(r"(?<![\w.])([A-Za-z_]\w*)\b", expr):
            src |= derived.get(v, set())
        return src or None

    for st in stmts:
        m = re.fullmatch(r"(?:var|string)\s+([A-Za-z_]\w*)\s*=\s*(.+)", st, re.S)
        if m:
            name, rhs = m.groups()
            if name in assigned:
                return f"variable {name} is declared twice", texts
            assigned[name] = 1
            v = lits_of(rhs)
            if v is not None:
                consts[name] = v
            elif sources(rhs):
                derived[name] = sources(rhs)
            elif ".StyleSheet" not in rhs:
                aliases[name] = re.sub(r"\s+", "", rhs)
            continue
        m = re.fullmatch(r"(.*?)\.\s*StyleSheet\s*(\+?)=(?!=)\s*(.+)", st, re.S)
        if m:
            recv, plus, rhs = m.groups()
            target = _norm_recv(recv, vals, aliases)
            terms = _split_top(rhs)
            head = None if plus else terms[0]
            tail = terms if plus else terms[1:]
            if head is not None and lit_value(head) is not None:
                tail, head = terms, None
            if head is not None:
                src = sources(head)
                if src != {target}:
                    return f"the StyleSheet of {target} is set from {sorted(src) if src else 'something that is not its own text'}", texts
                # what runs on the stylesheet text: the calls after `<receiver>.StyleSheet` (the receiver itself may be `X.Named("T")`)
                head_ops = re.sub(r"[\w.\s()\x01\x02]*?\.\s*StyleSheet\b", "", head, count=1)
                if re.search(r"\x01", head_ops) and not all(c in TEXT_OPS for c in re.findall(r"\.\s*(\w+)\s*\(", head_ops)):
                    return "the stylesheet text goes through a call that is not ToString, Replace, Substring or Trim", texts
                for c in re.finditer(r"\.\s*(\w+)\s*\(([^()]*)\)", head_ops):
                    if c.group(1) not in TEXT_OPS:
                        return f"the stylesheet text goes through {c.group(1)}()", texts
                    if c.group(1) == "Substring" and not re.fullmatch(r"\s*0\s*,.+", c.group(2), re.S):
                        return "Substring that drops the start of the stylesheet", texts
                    if c.group(1).startswith("Trim") and c.group(2).strip():
                        return "Trim of characters other than whitespace", texts
            text = "".join(lit_value(t) if lit_value(t) is not None else "\0" for t in tail)
            if "\0" in text:
                return "the text added to the StyleSheet is not literal text", texts
            if (head is not None or plus) and text and not SAFE_HEAD.match(text):
                return "the text added after the stylesheet does not start with whitespace, a selector, a block or a comment", texts
            if head is not None:
                # a Replace puts its new text anywhere in the stylesheet, so the pieces it adds (its arguments and the text after) are
                # read joined in every order: "@imp" and "ort url(y.css);" are an @import wherever they land. More than four are audited.
                from itertools import permutations
                pieces = [vals[int(i)] for c in re.finditer(r"\.\s*Replace\s*\(([^()]*)\)", head_ops) for i in re.findall(r"\x01(\d+)\x02", c.group(1))]
                pieces += [text] if text else []
                if len(pieces) > 4:
                    return "more Replace pieces and added text than are read together", texts
                for perm in permutations(pieces):
                    if css_danger("".join(perm)):
                        return "the pieces a Replace and the added text bring, in some order, load or run something", texts
            texts.append(text)
            why = css_danger(text)
            if why:
                return f"the added text, joined, loads or runs something ({why!r})", texts
            continue
        m = re.fullmatch(r"([A-Za-z_]\w*)\s*(\+?)=(?![=>])\s*(.+)", st, re.S)
        if m:
            name, plus, rhs = m.groups()
            if name in consts:
                return f"literal variable {name} is assigned again", texts
            if name in derived:
                if plus or sources(rhs) != derived[name] or lits_of(rhs) is not None:
                    return f"stylesheet variable {name} is assigned something that is not its own text", texts
                for c in re.finditer(r"\.\s*(\w+)\s*\(([^()]*)\)", rhs):
                    if c.group(1) not in TEXT_OPS:
                        return f"the stylesheet text goes through {c.group(1)}()", texts
                    if c.group(1) == "Substring" and not re.fullmatch(r"\s*0\s*,.+", c.group(2), re.S):
                        return "Substring that drops the start of the stylesheet", texts
                    if c.group(1).startswith("Trim") and c.group(2).strip():
                        return "Trim of characters other than whitespace", texts
    # every Replace must name literal text on both sides (replace_pairs gives them to the merge gate's history check)
    if replace_pairs(code) is None:
        return "a Replace argument is not literal text", texts
    return None, texts


def replace_pairs(code):
    """[(find, replacement)] of every .Replace(a, b) call whose two arguments are literal text (or variables holding it); None when an
    argument is anything else."""
    lc, vals = _lit_code(code)
    consts = {}
    for m in re.finditer(r"(?:var|string)\s+([A-Za-z_]\w*)\s*=\s*([^;{}]+)", lc):
        parts = [p.strip() for p in _split_top(m.group(2))]
        if all(re.fullmatch(r"\x01\d+\x02", p) or p in consts for p in parts):
            consts[m.group(1)] = "".join(vals[int(p[1:-1])] if p.startswith("\x01") else consts[p] for p in parts)
    pairs = []
    for m in re.finditer(r"\.\s*Replace\s*\(", lc):
        depth, i = 1, m.end()
        while i < len(lc) and depth:
            depth += {"(": 1, ")": -1}.get(lc[i], 0)
            i += 1
        args = [a.strip() for a in _split_top(lc[m.end():i - 1], ",")]
        if len(args) != 2:
            return None
        got = []
        for a in args:
            if re.fullmatch(r"\x01\d+\x02", a):
                got.append(vals[int(a[1:-1])])
            elif a in consts:
                got.append(consts[a])
            else:
                return None
        pairs.append(tuple(got))
    return pairs


def _danger_counts(text):
    """How often each thing that loads or runs something occurs in CSS text, read the ways css_danger reads it."""
    from collections import Counter
    c = Counter()
    t0 = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    t = _css_unescape(t0).replace("\\", "/")
    for v in (t0, t):
        c.update(m.group(0).lower() for m in CSS_DANGER.finditer(v))
        for m in URL_FUNC.finditer(v):
            j = v.find(")", m.end())
            body = v[m.end():j if j >= 0 else len(v)]
            for x in [a or b for a, b in re.findall(r"\"([^\"]*)\"|'([^']*)'", body)] or [body]:
                x = x.strip()
                if not PLAIN_TARGET.fullmatch(x) or "//" in x:
                    c[("url", x.lower())] += 1
    return c


def replace_danger(code, prior=()):
    """What the Replace calls of a css-only lambda would make out of text this run's applies wrote: the literals of the earlier applies
    (`prior`, their code) and of this one, each literal and each StyleSheet text alone, with every (find, replacement) pair applied. A token that loads or runs something
    that was not there before ("ur|l(https|:/|/x" with "|" removed) is returned; None when nothing new appears. The stylesheet's
    converted text is not the manager's; what an apply put there is in the applies."""
    pairs = replace_pairs(code) or []
    pairs = [(f, r) for f, r in pairs if f]
    if not pairs:
        return None
    # each literal, and the text each StyleSheet assignment adds (its literals joined), as an apply wrote it into the stylesheet
    units = {v for c in list(prior) + [code] for v in _lit_code(c)[1] + stylesheet_texts(c)}
    for u in units:
        after = u
        for f, r in pairs:
            after = after.replace(f, r)
        new = _danger_counts(after) - _danger_counts(u)
        if new:
            return str(next(iter(new)))
    return None


def _cs_lit(s):
    """A regular C# string literal holding `s` exactly."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t") + '"'


def gen_css(theme, marker, css, remove=None, traditional=False):
    """The lambda that appends `css` to a theme's StyleSheet once (a `/* t2r css <marker> */` line marks it, and a second run throws
    instead of adding it again), after removing the exact text `remove` (it throws when that text is not there). It is built to pass
    css_only, and the merge gate's classify_apply must call it css-only: CSS the fast path refuses (a url() with a host, @import, markup...) is refused here too."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", marker or ""):
        bad("--marker must be 1-40 letters, digits, '_', '.' or '-' (it names the CSS block in the stylesheet)")
    if not (theme or "").strip():
        bad("--theme is empty")
    if not css.strip():
        bad("--css-file is empty")
    tag = f"/* t2r css {marker} */"
    lines = ["eSpace => {",
             f" var t = eSpace.{'Themes' if traditional else 'MobileThemes'}.Named({_cs_lit(theme.strip())});",
             " var s0 = t.StyleSheet.ToString();",
             f" if (s0.Contains({_cs_lit(tag)})) {{ throw new Exception({_cs_lit(f'T2R-READ: css {marker} is already in the theme')}); }}"]
    if remove:
        lines += [f" if (!s0.Contains({_cs_lit(remove)})) {{ throw new Exception({_cs_lit('T2R-READ: the text to remove is not in the theme')}); }}",
                  f" s0 = s0.Replace({_cs_lit(remove)}, \"\");"]
    lines += [f" t.StyleSheet = s0 + {_cs_lit(chr(10) + tag + chr(10) + css.rstrip(chr(10)) + chr(10))};", "}"]
    code = "\n".join(lines) + "\n"
    prior = _gate().prior_texts(_run_dir() / "applies")   # what the merge gate will say of it, with this run's earlier applies
    if _gate().classify_apply([code], [], fastpath, _scan, covers, prior)[2] != ["css-only"]:
        why = css_danger(css) or (css_danger(remove) if remove else None) or replace_danger(code, prior)
        bad("this CSS is not CSS the fast path accepts" + (f" (it loads or runs something: {why!r})" if why else
            " (a word of the deny lists in text that is not CSS)") + ": write the apply by hand; the Security audit reads it")
    return code


def _next_style_block(run):
    """T2RStyles, then T2RStyles2, ...: the first name the module does not have. That is no name an apply of this run created (applies/,
    hook-written) and none the module already held: a block an earlier run of the module made is in its unit list (units.json,
    unit-kinds.json) and its dumps, and creating a block with a name the module has throws, so every CSS fix of the run would fail."""
    used = set()
    for f in (run / "applies").glob("*.json") if (run / "applies").is_dir() else []:
        used.update(re.findall(r'CreateBlock\(\s*\\?"(T2RStyles\d*)\\?"', f.read_text(encoding="utf-8", errors="replace")))
    for name, key in (("units.json", "units"), ("unit-kinds.json", None)):
        v = read_json(run / name)
        names = (v.get(key) if key else list(v)) if isinstance(v, dict) else None
        used.update(n for n in names or [] if isinstance(n, str))
    for f in (run / "dumps").glob("reactive*/*/T2RStyles*.txt") if (run / "dumps").is_dir() else []:
        used.add(f.stem)
    for n in range(1, 1000):
        name = "T2RStyles" + ("" if n == 1 else str(n))
        if name not in used:
            return name
    bad("no free T2RStyles name left")


def gen_css_block(layouts, css, block=None):
    """The default route for CSS the run adds (SKILL.md § 5): the lambda that creates a new style-only block holding `css` and places
    it in each layout block of `layouts` ("Flow\\Block" or "Block" in Common). The merge gate's classify_apply must call it a
    css-only style block: CSS it would not take (a url() with a host, @import, markup...) is refused here too."""
    import style_block
    pairs = []
    for l in layouts:
        flow, _, name = l.strip().replace("/", "\\").rpartition("\\")
        pairs.append((flow or "Common", name))
    if block is None:
        block = _next_style_block(_run_dir())
    try:
        code = style_block.build(block, pairs, css)
    except ValueError as e:
        bad(str(e))
    if _gate().classify_apply([code], [], fastpath, _scan, covers, ())[2] != ["css-only style block"]:
        why = css_danger(css)
        bad("this CSS is not CSS the fast path accepts" + (f" (it loads or runs something: {why!r})" if why else
            " (text the scan cannot read as plain CSS)") + ": write the apply by hand; the Security audit reads it")
    return code


# What a style-only apply may change (changed-units' styleOnly, runtime-scope's visual pass): how a widget looks and where it sits, never
# what it says, whether it shows or works, or what it is named (Name, Label, IsDefault, Visible and Enabled change behaviour or checks).
STYLE_ONLY_PROPS = {"Width", "Height", "CustomStyle", "Style", "ExtendedClass", "StyleClasses", "StyleSheet", "MarginLeft", "MarginTop",
                    "HorizontalPosition", "VerticalPosition", "Icon", "IconSize"}
STYLE_ONLY_REASONS = {"css-only", "css-only style block", "layout-only"}


def style_only(code, reasons):
    """True when a fast-path apply changes only looks: its reasons are CSS or canvas positions, or it is an inert widget edit that creates,
    deletes and moves nothing and only assigns STYLE_ONLY_PROPS (or calls SetStyle / SetStyleClasses), whether the gate took it as an
    inert widget edit or by the fast-path whitelist (whose INERT_PROPS also hold Name, Label and IsDefault: those are not style)."""
    rs = set(reasons or [])
    if rs and rs <= STYLE_ONLY_REASONS:
        return True
    if rs not in ({"inert-ui"}, {"fast-path whitelist"}):
        return False
    nostr = _scan(code)[0]
    if re.search(r"\b(?:Create|Delete|Remove|Move|Insert|Add|Copy|Clone)\w*\s*(?:<[^<>()]*>\s*)?\(", nostr):
        return False
    calls = set(re.findall(r"\.\s*(Set\w+)\s*\(", nostr))
    # every write to a property: a plain or compound assignment (`+=`, `??=`, `<<=` ...) and an increment or decrement (`w.Name += "2"` is
    # a rename however it is spelled)
    assigned = set(re.findall(r"\.\s*([A-Za-z_]\w*)\s*(?:\?\?|<<|>>>?|[-+*/%&|^])?=(?!=)", nostr))
    assigned |= set(re.findall(r"\.\s*([A-Za-z_]\w*)\s*(?:\+\+|--)", nostr)) | set(re.findall(r"(?:\+\+|--)\s*\w+\s*\.\s*([A-Za-z_]\w*)", nostr))
    return bool(assigned or calls) and not (calls - {"SetStyle", "SetStyleClasses"}) and assigned <= STYLE_ONLY_PROPS


def changed_units(run_dir=None, since_whole=False, since_pass=False):
    out(changed_units_doc(run_dir, since_whole, since_pass))


def last_pass_apply(run):
    """The number of the newest apply the newest trusted runtime pass saw (runtime-check.json passes[-1].throughApply, which
    check-runtime copies from the runtime-scope taken before the pass), else the newest apply saved before that pass was checked and
    published by then (published_apply), else 0 (no pass yet: every apply is untested)."""
    passes = _read_json_obj(Path(run) / "runtime-check.json").get("passes")
    ps = [x for x in passes if isinstance(x, dict) and isinstance(x.get("at"), (int, float))] if isinstance(passes, list) else []
    if not ps:
        return 0
    last = ps[-1]
    if isinstance(last.get("throughApply"), int) and not isinstance(last.get("throughApply"), bool):
        return last["throughApply"]
    applies = Path(run) / "applies"
    seen = [int(f.stem) for f in applies.glob("*.json") if f.stem.isdigit() and f.stat().st_mtime <= last["at"]] if applies.is_dir() else []
    return min(max(seen, default=0), published_apply(run, last["at"]))


def published_apply(run, before=None):
    """The highest apply the published build holds: applies= of the last publishes.log line that is not ok=false, and with `before`
    (epoch seconds) stamped no later than it; 0 when there is none. A runtime pass tests the published build, so an apply saved after
    the last publish is not in what it saw, even when the scope was taken after that apply. A stamp that cannot be read does not count
    when `before` is given (fails closed: the apply stays untested)."""
    best = 0
    for l in _gate().log_lines(Path(run) / "publishes.log"):
        if re.search(r"\bok=false\b", l, re.I):
            continue
        m = re.search(r"\bapplies=(\d+)", l)
        if not m:
            continue
        if before is not None:
            at = _gate().stamp_time(l.split("\t", 1)[0])
            if at is None or at > before:
                continue
        best = int(m.group(1))
    return best


def newest_apply(run):
    applies = Path(run) / "applies"
    return max((int(f.stem) for f in applies.glob("*.json") if f.stem.isdigit()), default=0) if applies.is_dir() else 0


def changed_units_doc(run_dir=None, since_whole=False, since_pass=False):
    """The merge gate's own answer for the next merge (merge_gate.audit_owed, the function the gate blocks on): which units still need a
    Security audit (changed since the last merge and not covered clean by a return newer than their change), which wide applies still
    need their lambda reviewed (reviewApplies), why an apply could not be scoped, and which units a widget edit touched (uiTouched /
    uiApplies: the only units the UI analyst re-reads after the first loop).

    The window is the applies since the last merge, or with since_whole every apply of the run, across all merges (the units the
    end-of-run check, SKILL.md section 8.5, requires to be empty), or with since_pass the applies the newest runtime pass has not seen
    (runtime-scope's window: after a merge the merge window is empty, though the published build has changes no pass tested). In all,
    units and wide lambdas a later audit already read clean are left out of `units` (`alreadyAudited` lists them); `changedUnits` names
    every unit the window's applies change, audited or not."""
    run = Path(run_dir) if run_dir else _run_dir()
    gate = _gate()
    doc, err = _load_json(run / "units.json", "units.json")
    units = doc.get("units") if isinstance(doc, dict) else None
    if err or not (isinstance(units, list) and units and all(isinstance(u, str) for u in units)):
        bad(err or f"{run / 'units.json'}: expected {{\"units\": [\"Name\", ...]}}")
    nxt, _retry, mlines, _ = gate.next_merge(run, _state_dir(run))
    seen = gate.applies_seen(mlines)
    applies = run / "applies"
    names = [p.stem for p in applies.glob("*.json")] if applies.is_dir() else []
    if not all(n.isdigit() for n in names):
        bad("applies/ holds a file whose name is not a number")
    floor = 0 if since_whole else (last_pass_apply(run) if since_pass else seen)
    window = sorted(int(n) for n in names if int(n) > floor)
    rows, why_wide = [], {}
    ui_units, ui_applies = set(), []
    for k in window:
        doc_k, err = _load_json(applies / f"{k}.json", f"applies/{k}.json")
        if err or not isinstance(doc_k, dict):
            bad(err or f"applies/{k}.json is not a JSON object")
        vals = list(gate.strings(doc_k))
        if UI_EDIT.search(_scan("\n".join(vals))[0]):   # code only: a widget word inside a string or comment does not count
            ui_applies.append(k)
            ui_units |= gate.literal_units(vals, units, _scan)
        kind, hit, reasons = gate.classify_apply(vals, units, fastpath, _scan, covers, gate.prior_texts(applies, k))
        if kind == "wide":   # it names the units its literals name; its lambda is what the audit reads
            why_wide[k] = reasons
            hit = gate.literal_units(vals, units, _scan)
        rows.append({"apply": k, "kind": kind, "units": sorted(hit) if kind != "fastpath" else [], "reasons": reasons,
                     "styleOnly": kind == "fastpath" and style_only("\n".join(vals), reasons)})
    changed, _rejected, _review, open_units, open_review = gate.audit_owed(run, applies, window, units, fastpath, _scan, covers)
    # A unit a clean audit newer than its last change covered, and a wide lambda a later audit reviewed, are already audited.
    covered = sorted(set(changed) - set(open_units))
    touched = set(open_units)
    review = [{"apply": k, "path": str(applies / f"{k}.json"), "reasons": why_wide.get(k, [])} for k in open_review]
    flagged = []
    try:
        import t2r_extra
        flagged = [u for u in t2r_extra.leak_flagged(run) if u in units]
    except Exception:
        flagged = []
    # a unit the leak-check flagged is audited like a changed one, until a clean audit covers it
    last = gate.last_changes(applies, window, units, fastpath, _scan, covers)
    touched |= {u for u in flagged if not gate.clean_after(run, u, last.get(u, 0.0), covers)}
    return {"nextMerge": nxt, "sinceStart": bool(since_whole), "sincePass": bool(since_pass), "window": window,
         "changedUnits": sorted(set(changed)), "alreadyAudited": covered, "leakFlagged": flagged,
         "units": sorted(touched),
         "reviewApplies": review,
         "uiTouched": sorted(ui_units), "uiApplies": ui_applies,
         "why": ("the units the applies name; the lambdas in reviewApplies could not be scoped, so the Security call reads them "
                 "and lists their numbers in reviewedApplies" if review else "only the units named by precise applies"),
         "applies": rows}

def _spill_json(path):
    """The JSON object inside a saved tool result: the file may hold the object itself, a list of {type: text} blocks,
    or an object with a content / result field that holds either."""
    try:
        v = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        bad(f"cannot read {path}: {e}")
    for _ in range(4):
        if isinstance(v, list):
            v = "\n".join(b.get("text", "") for b in v if isinstance(b, dict))
        if isinstance(v, dict) and "content" in v and "exceptionMessage" not in v and "mutatedOmlPath" not in v:
            v = v["content"]
            continue
        if isinstance(v, dict) and "result" in v and "exceptionMessage" not in v and "mutatedOmlPath" not in v:
            v = v["result"]
            continue
        if isinstance(v, str):
            try:
                v = json.loads(v)
                continue
            except ValueError:
                bad(f"{path}: the saved result holds text that is not JSON")
        break
    if not isinstance(v, dict):
        bad(f"{path}: expected the JSON object an applyModelApiCode result carries")
    return v

def apply_summary(path, baseline=None, limit=40):
    """One screen for an applyModelApiCode result that the host saved to a file because it was too large to show: what threw,
    whether a snapshot was saved, and which validation messages are new. The messages that come back with a throw are stale and
    say nothing about the change."""
    d = _spill_json(path)
    field = next((k for k in ("validationMessages", "validationOutput") if isinstance(d.get(k), list)), None)
    msgs = [m for m in d.get(field) or [] if isinstance(m, dict)] if field else []
    errs = [m for m in msgs if str(m.get("type", "")).lower() == "error"]
    res = {"exception": (d.get("exceptionMessage") or "")[:1500], "compilationErrors": d.get("compilationErrors") or [],
           "saved": bool(d.get("mutatedOmlPath")), "mutatedOmlPath": d.get("mutatedOmlPath") or "",
           "validation": {"total": len(msgs), "errors": len(errs),
                          "errorsById": {i: sum(1 for m in errs if m.get("id") == i) for i in sorted({m.get("id") for m in errs})}}}
    if field is None:
        res["validation"] = "not found in this result (no validationMessages or validationOutput list): do not read the apply as validation-clean"
    if d.get("exceptionMessage") and not d.get("mutatedOmlPath"):
        res["note"] = "the lambda threw: nothing was saved, and the validation block above is stale"
    if baseline:
        base, err = _load_json(baseline, "baseline")
        if isinstance(base, dict):  # validation.json as run_log writes it
            base = [m for k in ("errors", "warnings") for m in (base.get(k) or [])]
        if err or not isinstance(base, list):
            bad(err or f"{baseline}: expected a JSON list of validation messages")
        seen = {(m.get("ownerKey"), m.get("id")) for m in base if isinstance(m, dict)}
        new = [m for m in msgs if (m.get("ownerKey"), m.get("id")) not in seen]
        res["newVsBaseline"] = {"count": len(new), "errors": sum(1 for m in new if str(m.get("type", "")).lower() == "error"),
                                "first": [{"id": m.get("id"), "type": m.get("type"), "owner": str(m.get("ownerPath", ""))[:150],
                                           "detail": str(m.get("detail", ""))[:170]} for m in new[:limit] if str(m.get("type", "")).lower() == "error"]}
    out(res, 0 if field and res["saved"] and not res["validation"]["errors"] and not res["compilationErrors"] else 1)

def shard_units(units, size):
    """Balanced shards of `units` for a parallel audit (build-packets). Units that share a prefix (Detail,
    Detail_SaveSrv, Detail_Preparation_1Srv) stay together, so a screen and the actions behind it go to one analyst;
    at most MAX_SHARDS shards."""
    size = max(1, size)
    n = max(1, -(-len(units) // size))
    n = min(n, MAX_SHARDS)
    groups = {}
    for u in units:
        groups.setdefault(re.split(r"[_/]", u, maxsplit=1)[0], []).append(u)
    # A prefix group larger than a shard is cut into pieces of `size`, so one analyst never gets most of the module.
    pieces = [g[i:i + size] for g in groups.values() for i in range(0, len(g), size)]
    bins = [[] for _ in range(n)]
    for g in sorted(pieces, key=lambda g: -len(g)):
        min(bins, key=len).extend(g)
    return [sorted(b) for b in bins if b]


# ------------------------------------------------------------------ CLI
def _since(a):
    if a.since_file:
        p = Path(a.since_file)
        if not p.exists():
            bad(f"--since-file {a.since_file} does not exist, so staleness cannot be checked")
        return p.stat().st_mtime
    return None

def utf8_console():
    """Print UTF-8 whatever the console's code page: called without hook.sh (which sets PYTHONUTF8), a Windows console is cp1252 and
    printing a non-ASCII module text (json.dumps(..., ensure_ascii=False)) would raise UnicodeEncodeError."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if (getattr(stream, "encoding", None) or "").lower().replace("-", "") != "utf8":
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):   # a replaced stream (a test's StringIO) or one already written in binary
            pass


def main(argv=None):
    utf8_console()
    ap = argparse.ArgumentParser(prog="t2r_tools.py")
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("ident"); p.add_argument("name"); p.add_argument("--max", type=int, default=IDENT_MAX)
    p = sp.add_parser("style"); p.add_argument("--widget", required=True); p.add_argument("--style", required=True)
    p.add_argument("--in-form", choices=["yes", "no"], help="whether the button sits inside a Form in the Reactive dump (no: IsDefault is not set)")
    p = sp.add_parser("icon"); p.add_argument("--name", required=True); p.add_argument("--size")
    p = sp.add_parser("cluster"); p.add_argument("file"); p.add_argument("--field", default="message")
    p = sp.add_parser("fastpath"); p.add_argument("file")
    p = sp.add_parser("cache-bust"); p.add_argument("--current", required=True); p.add_argument("--previous")
    p = sp.add_parser("check-runtime"); p.add_argument("--results", required=True); p.add_argument("--tester-return", help="the tester's hook-saved return; omitted, or the return of another pass: the one in returns/ whose resultsPath is --results")
    p.add_argument("--screens", required=True, help="JSON list of screen names (getScreenNames)")
    p.add_argument("--since-file")
    p = sp.add_parser("slice"); p.add_argument("file"); p.add_argument("--names", required=True, help="comma-separated widget/block names")
    p.add_argument("--out", required=True, help="<run>/wm-<name>.md only")
    p = sp.add_parser("reset-run"); p.add_argument("--resume", action="store_true"); p.add_argument("--new-run", action="store_true")
    p.add_argument("--module-key", help="the Reactive module's key (listOpenModules): scopes the run folder and the merge cap to this module")
    p.add_argument("--module-name", help="the Reactive module's name, recorded in module.json")
    p.add_argument("--traditional-name", help="the Traditional module's name: names the module's folder, t2r-runs/<Traditional>_<key8>")
    p.add_argument("--follow-up", action="store_true", help="with --resume: a new segment for a request the user typed after the run stopped")
    p.add_argument("--auto", action="store_true", help="with --resume --follow-up: the next segment at the cap of one that closed a key, with no new prompt")
    p = sp.add_parser("end-run"); p.add_argument("--skip-report-check", help="end the run although report.md is incomplete (the reason is recorded)")
    p.add_argument("--accept-open", help="end the run although merges remain and fixable defects are open (the reason and the keys are recorded)")
    p = sp.add_parser("ledger"); p.add_argument("--append", action="store_true", required=True, help="append the history entry of the merge just done")
    p.add_argument("--key", action="append", default=[], help="an open defect key (repeat)")
    p.add_argument("--keys-file", help="a JSON list of the open defect keys (or one key per line)")
    p = sp.add_parser("add-key"); p.add_argument("key"); p.add_argument("--reason", required=True, help="the user's report, in a few words")
    p = sp.add_parser("needs-user"); p.add_argument("key"); p.add_argument("--reason", required=True, help="the decision or input the key needs")
    p = sp.add_parser("check-bug"); p.add_argument("key"); p.add_argument("--evidence", required=True, help="the failing check's screenshot")
    p.add_argument("--reason", required=True, help="what the screenshot shows the behaviour doing")
    p = sp.add_parser("render-report"); p.add_argument("--run-dir", help="the run folder (default: the current run, t2r-runs/current.json)")
    p = sp.add_parser("final-audit"); p.add_argument("--units", required=True)
    p.add_argument("--run-dir", help="the run folder (default: the current run, t2r-runs/current.json)")
    p = sp.add_parser("check-analyst"); p.add_argument("--packet", required=True); p.add_argument("--return", dest="ret", required=True)
    p = sp.add_parser("compare"); p.add_argument("--a", required=True); p.add_argument("--b", required=True)
    p = sp.add_parser("changed-units"); p.add_argument("--run-dir", help="the run folder (default: the current run, t2r-runs/current.json)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--since-whole", action="store_true", help="every unit no earlier audit read since its last change, across all merges (the units of the end-of-run audit)")
    g.add_argument("--since-pass", action="store_true", help="the applies the newest runtime pass has not seen, across merges (what runtime-scope reads)")
    p = sp.add_parser("apply-summary"); p.add_argument("file", help="the file the host saved the applyModelApiCode result to")
    p.add_argument("--baseline", help="validation.json from the survey: only messages not in it are listed as new")
    p = sp.add_parser("gen-css"); p.add_argument("--theme", help="append to this theme's StyleSheet (needs --marker)")
    p.add_argument("--marker", help="with --theme: names the CSS block; a second apply of it throws")
    p.add_argument("--layout", action="append", metavar="FLOW\\BLOCK", help="the default route: a new style-only block placed in this "
                   "layout block (repeat for every layout the screens use); its stylesheet is a new file, so a publish serves it")
    p.add_argument("--block", help="the style-only block's name (T2RStyles, T2RStyles2, ...; default: the next one the module does not have)")
    p.add_argument("--css-file", required=True); p.add_argument("--remove-file", help="text to remove from the theme first (exactly as it is there)")
    g = p.add_mutually_exclusive_group(); g.add_argument("--reactive", action="store_true", help="eSpace.MobileThemes (the default)")
    g.add_argument("--traditional", action="store_true", help="eSpace.Themes (a Traditional module)")
    p.add_argument("--run-dir"); p.add_argument("--print", action="store_true", help="print the lambda instead of saving it to <run>/gen/ and printing the marker")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import t2r_extra  # cost savers: scan, gen-*, compact, unit-clusters, build-packets, gate-check, status, runtime-scope, check-digest
    t2r_extra.add_parsers(sp)
    import visual_parity  # visual parity with the Traditional app: popup-check, visual-packet, gen-dump-themes, split-themes
    visual_parity.add_parsers(sp)
    import served_check  # served-check: is the last applies' CSS / JavaScript in the build the server serves?
    served_check.add_parsers(sp)
    a = ap.parse_args(argv)
    import next_steps
    next_steps.CURRENT = a.cmd   # every command's output names the step after it (next_steps.NEXT)
    if a.cmd in RUN_CONTROL_CMDS and os.environ.get(RUN_CONTROL_ENV) != "1":
        bad(f"{a.cmd} starts, switches or ends a run, so the user approves it: run it as "
            f"`bash <skill>/scripts/hook.sh run_control {a.cmd} ...`, not through t2r_tools")
    if a.cmd in t2r_extra.EXTRA:
        t2r_extra.run(a)
    if a.cmd in visual_parity.COMMANDS:
        visual_parity.run(a)
    if a.cmd in served_check.COMMANDS:
        served_check.run(a)
    if a.cmd in ("reset-run", "end-run"):  # whatever the outcome, the handoff note says what the run folder says
        import atexit
        atexit.register(lambda: t2r_extra.write_next_session(_run_dir(), a.cmd))
        import run_docs   # and the run's documents (migration/), so a stopped or refused run has them too
        atexit.register(lambda: run_docs.write_docs_quietly(_run_dir()))
    if a.cmd == "ident":
        n = ident(a.name, a.max); out({"identifier": n, "truncated": n != a.name})
    if a.cmd == "style":
        out(style(a.style, a.widget, None if a.in_form is None else a.in_form == "yes"))
    if a.cmd == "icon":
        out(icon(a.name, a.size))
    if a.cmd == "cluster":
        try:
            data = json.loads(Path(a.file).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            bad(f"cannot read {a.file}: {e}")
        if not isinstance(data, list):
            bad("the ledger must be a JSON list of messages")
        out(cluster(data, a.field))
    if a.cmd == "fastpath":
        try:
            code = Path(a.file).read_text(encoding="utf-8")
        except OSError as e:
            bad(str(e))
        r = fastpath(code); out(r, 0 if r["fastPath"] else 1)
    if a.cmd == "cache-bust":
        cache_bust(a.current, a.previous)
    if a.cmd == "slice":
        names = [n.strip() for n in a.names.split(",") if n.strip()]
        if not names:
            bad("--names is empty")
        dst = slice_out_path(a.out)
        src = Path(a.file).read_bytes().decode("utf-8")
        s = slice_rules(src, names)
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".tmp"); tmp.write_text(s, encoding="utf-8"); tmp.replace(dst)
        out({"out": str(dst), "bytes": len(s.encode()), "sourceBytes": len(src.encode()), "names": names})
    if a.cmd == "check-runtime":
        check_runtime(a.results, a.tester_return, _since(a), a.screens)
    if a.cmd == "reset-run":
        reset_run(a.resume, a.new_run, a.module_key, a.module_name, a.follow_up, a.auto, a.traditional_name)
    if a.cmd == "end-run":
        end_run(a.skip_report_check, a.accept_open)
    if a.cmd == "ledger":
        keys = list(a.key)
        if a.keys_file:
            try:
                raw = Path(a.keys_file).read_text(encoding="utf-8")
            except OSError as e:
                bad(f"cannot read {a.keys_file}: {e}")
            try:
                v = json.loads(raw)
            except ValueError:
                v = [l for l in raw.splitlines() if l.strip()]
            if not isinstance(v, list) or not all(isinstance(k, str) for k in v):
                bad("--keys-file must hold a JSON list of key strings (or one key per line)")
            keys += v
        ledger_append(keys)
    if a.cmd == "add-key":
        add_key(a.key, a.reason)
    if a.cmd == "needs-user":
        needs_user(a.key, a.reason)
    if a.cmd == "check-bug":
        check_bug(a.key, a.evidence, a.reason)
    if a.cmd == "final-audit":
        final_audit(a.units, a.run_dir)
    if a.cmd == "render-report":
        import render_report
        res, problems = render_report.render(t2r_extra.run_dir_of(a))
        import run_docs
        run_docs.write_docs_quietly(t2r_extra.run_dir_of(a))
        out({"rendered": False, "problems": problems} if problems else {"rendered": True, **res}, 2 if problems else 0)
    if a.cmd == "check-analyst":
        check_analyst(a.packet, a.ret)
    if a.cmd == "compare":
        compare(a.a, a.b)
    if a.cmd == "changed-units":
        changed_units(a.run_dir, a.since_whole, a.since_pass)
    if a.cmd == "apply-summary":
        apply_summary(a.file, a.baseline)
    if a.cmd == "gen-css":
        def text(p):
            try:
                return Path(p).read_text(encoding="utf-8")
            except OSError as e:
                bad(f"cannot read {p}: {e}")
        if bool(a.layout) == bool(a.theme):
            bad("give --layout <Flow>\\<LayoutBlock> (a new style-only block, the default route) or --theme <Theme> --marker <m>, not both")
        if a.layout:
            if a.remove_file or a.traditional or a.marker:
                bad("--layout makes a new style-only block: --remove-file, --traditional and --marker go with --theme only")
            t2r_extra.emit(gen_css_block(a.layout, text(a.css_file), a.block), a)
        if not a.marker:
            bad("--theme needs --marker")
        t2r_extra.emit(gen_css(a.theme, a.marker, text(a.css_file), text(a.remove_file) if a.remove_file else None, a.traditional), a)


if __name__ == "__main__":
    main()
