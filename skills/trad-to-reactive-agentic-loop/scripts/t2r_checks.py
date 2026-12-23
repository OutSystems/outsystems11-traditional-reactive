#!/usr/bin/env python3
"""Static checks over the Reactive dumps and the run folder, for defect classes that compile, pass validation and the Security
audit, and only fail in the browser. Loaded by t2r_extra.py (subcommands of t2r_tools):

  selector-check  every element id a block or screen passes to a script (`'#' + W.Id ...`, inline or as a function argument) whose
                  selectors cannot match: the script looks for `.X` INSIDE the element, and the element is itself the `.X`
                  element. A Traditional block's RuntimeId was a wrapper around all its widgets; a Reactive block has none, so a
                  replacement id that addresses the top container itself breaks every descendant selector (a gallery, for
                  example, then renders nothing). Also lists `UnsupportedInReactive*.RuntimeId` placeholders still in the dumps.
  script-risks    scripts that will misbehave when they run more than once or under React: callbacks registered with
                  osAjaxBackend.BindAfterAjaxRequest that bind handlers with no unbind or guard (re-run, they stack handlers), and
                  scripts that remove or move elements React rendered (.remove(), .detach(), .append() ...). Risks for the report and
                  the runtime test, not errors by themselves. Also missingDependencies: a script library (jQuery) the module's scripts,
                  JavaScript nodes or pattern blocks use and no script of the module defines; Reactive loads none, so it is a
                  dependency to add while no edit session holds unmerged applies (SKILL.md § 2).
  unplaced-blocks the public blocks no screen of the module places (directly or through another block): the runtime test of the
                  module's own screens never renders them. Many of them = a block library, tested in a consumer app.
  replay-plan     after Service Studio lost an unmerged working copy: the saving applies since the last merge, in order, each
                  written to gen/ and given as a marker (no lambda passes through the manager's context); --batch N joins N
                  consecutive applies into one lambda (an apply whose body holds a `return` stays a step of its own). Points to
                  checkpoint/latest.oml first when there is one, else to the module as last merged (startFrom "merged"), and to
                  baseline/ only when nothing was merged (startFrom "baseline"). --since-publish replays the applies after the last
                  publish of publishes.log onto the module reopened from the environment (startFrom "published"; "baseline" when
                  nothing was published); --from-baseline replays every saving apply.
  gen-ref         put a lambda the manager generated with its own script (a chunked resource, a generated rewrite) into gen/ and
                  print its marker, so it is applied by reference instead of being read into the context and typed out again.

Every check reads dump files only (the same files the analysts read); nothing here calls the MCP.
"""
import json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import t2r_extra as X  # noqa: E402  (t2r_extra imports this module only inside a function: no import cycle at load time)


def _out(obj, code=0):
    import next_steps   # the step after this command, when it does not say (next_steps.py)
    print(json.dumps(next_steps.with_next(obj, code), indent=2, ensure_ascii=False))
    sys.exit(code)


def _bad(msg):
    print(json.dumps({"error": msg}), file=sys.stderr)
    sys.exit(2)


def _append(path, items):
    """Add items to a JSON list file (created when missing): the file build-packets --helper-results reads, so the analysts get the
    checks' results in their packet's helperResults. A file that is not a JSON list is refused, never overwritten."""
    if not path:
        return
    p = Path(path)
    cur = []
    if p.is_file():
        try:
            cur = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            _bad(f"{p} is not JSON; give --append-to a new file or a JSON list")
        if not isinstance(cur, list):
            _bad(f"{p} is not a JSON list")
    p.write_text(json.dumps(cur + items, indent=1, ensure_ascii=False), encoding="utf-8")


STAMPS = "static-checks.json"
STAMP_KINDS = ("screen", "block", "client", "script")   # the dumps selector-check and script-risks read


def _current_or_refuse(dumps, check):
    """The run folder when `dumps` are the run's own Reactive dumps, after refusing to run over any screen, block, client-action or
    script dump an apply changed after it was taken (the result would describe the module as it was): dump-refresh first. None for
    other dumps (no stamp, nothing refused)."""
    run = X._run_of_dumps(dumps)
    if run is None:
        return None
    try:
        units = json.loads((run / "units.json").read_text(encoding="utf-8")).get("units") or []
        kp = run / "unit-kinds.json"
        kinds = json.loads(kp.read_text(encoding="utf-8")) if kp.is_file() else {}
    except (OSError, ValueError, AttributeError):
        return run
    paths = X.dump_paths(Path(dumps))
    stale, missing = X.stale_dumps(run, units, kinds, paths)
    old = [u for u in stale if paths.get(u, {}).get("kind") in STAMP_KINDS]
    absent = [u for u in missing if kinds.get(u) in STAMP_KINDS]   # a unit with no dump would be skipped, and the stamp would cover it
    if old or absent:
        _bad(f"{check}: the dumps of {len(old) + len(absent)} unit(s) are out of date or missing ({(old + absent)[:8]}): run "
             f"`t2r_tools dump-refresh --run-dir {run}`, apply its lambda and split-bulk the result, then run this check again (the merge "
             "gate takes only a check run after the last apply)")
    return run


def _stamp(run, check, findings):
    """Record in <run>/static-checks.json (hook-protected) that `check` ran over current dumps, when and with how many findings: the
    merge gate asks for both checks run after the last apply that changed a unit (merge_gate.static_gate)."""
    if run is None:
        return
    p = Path(run) / STAMPS
    import time, file_lock
    with file_lock.locked(p):   # selector-check and script-risks run side by side must not lose each other's stamp
        try:
            cur = json.loads(p.read_text(encoding="utf-8"))
            cur = cur if isinstance(cur, dict) else {}
        except (OSError, ValueError):
            cur = {}
        cur[check] = {"at": round(time.time(), 3), "findings": findings}
        file_lock.write_json(p, cur, indent=1)


def _unit_list(dumps, kinds):
    """[(name, kind, text)] for every dump file of the given kinds (<dumps>/<kind>/<Name>.txt), each kind folder read: a name that is
    both a screen and a block (or a client action) is listed under each kind, never dropped."""
    res = []
    for kind, name, path in X.dump_files(dumps, kinds):
        try:
            res.append((name, kind, Path(path).read_text(encoding="utf-8", errors="replace")))
        except OSError:
            continue
    return sorted(res)


def _units(dumps, kind):
    """{name: (kind, text)} for the dump files of ONE kind (names are unique inside a kind folder)."""
    return {n: (k, t) for n, k, t in _unit_list(dumps, (kind,))}


# ------------------------------------------------------------------ widget tree of a Reactive dump
WIDGET_LINE = re.compile(r"^( {2,})([A-Z][A-Za-z]*)(?: (.*))?$")
FIELD = re.compile(r"\b(style|class)=(.*?)(?= [A-Za-z]+=|$)")
EXT_CLASS = re.compile(r"(?:^|;)\s*class=(.*?)(?=;[\w-]+=|$)")
LITERAL = re.compile(r'"((?:[^"]|"")*)"')


def _classes(text):
    """The class names a widget line sets with literals: style=, class= and an extended property `class`. A dynamic part
    (GetColor(...).Background) contributes nothing; `dynamic` says one was there."""
    vals = [m.group(2) for m in FIELD.finditer(text)]
    ext = text.split(" ext=", 1)[1] if " ext=" in text else ""
    vals += [m.group(1) for m in EXT_CLASS.finditer(ext)]
    names, dynamic = set(), False
    for v in vals:
        lits = LITERAL.findall(v)
        if re.sub(LITERAL, "", v).strip(" +"):
            dynamic = True
        for lit in lits:
            names.update(x for x in lit.replace('""', '"').split() if re.fullmatch(r"-?[A-Za-z_][\w-]*", x))
    return names, dynamic


def widget_tree(text):
    """[{name, type, depth, classes, dynamic, line, parent}] for the WIDGETS section of a dump. A line that is not a widget line (a
    multi-line expression continued) is folded into the widget before it."""
    if "\nWIDGETS" not in "\n" + text:
        return []
    body = text.split("\nWIDGETS", 1)[1] if not text.startswith("WIDGETS") else text[len("WIDGETS"):]
    nodes, stack = [], []
    for raw in body.splitlines()[1:]:
        if raw.startswith("### "):
            break
        m = WIDGET_LINE.match(raw)
        depth = (len(m.group(1)) - 2) // 2 if m else None
        if m and len(m.group(1)) % 2 == 0 and (not nodes or depth <= nodes[-1]["depth"] + 1):
            rest = m.group(3) or ""
            first = rest.split(" ", 1)[0] if rest and not rest.startswith(" ") else ""
            name = first if first and "=" not in first else ""
            while stack and stack[-1]["depth"] >= depth:
                stack.pop()
            n = {"name": name, "type": m.group(2), "depth": depth, "text": rest, "parent": stack[-1]["i"] if stack else None,
                 "i": len(nodes)}
            nodes.append(n)
            stack.append(n)
        elif nodes:
            nodes[-1]["text"] += " " + raw.strip()
    for n in nodes:
        n["classes"], n["dynamic"] = _classes(n["text"])
    return nodes


def _descendants(nodes, i):
    out, d = [], nodes[i]["depth"]
    for n in nodes[i + 1:]:
        if n["depth"] <= d:
            break
        out.append(n)
    return out


# ------------------------------------------------------------------ selectors a script builds from an id
ID_USE = re.compile(r"""#"\s*\+\s*([A-Za-z_]\w*)\.Id\s*\+\s*"([^"]*)""")
INLINE_DESC = re.compile(r"""^\s*(?:>\s*)?\.(-?[A-Za-z_][\w-]*)""")
AFTER_CALL = re.compile(r"""^'\s*\)\s*\.(?:find|children)\(\s*['"]\s*\.(-?[A-Za-z_][\w-]*)""")
CALL_BEFORE = re.compile(r"""([A-Za-z_$][\w$.]*)\s*\(((?:[^()'"]|'[^']*'|"[^"]*")*)'$""")
FUNC_DEF = re.compile(r"""function\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)|([A-Za-z_$][\w$.]*)\s*=\s*function\s*\(([^)]*)\)""")
PLACEHOLDER = re.compile(r"UnsupportedInReactive\w*\.RuntimeId")


def _top_level_commas(s):
    depth, n, q = 0, 0, None
    for ch in s:
        if q:
            if ch == q:
                q = None
            continue
        if ch in "'\"":
            q = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            n += 1
    return n


def script_param_selectors(scripts):
    """{function name: {param index: [class required inside the element]}} from every script: `p + ' .X'`, `p + " > .X"` and
    `$(p).find('.X')` / `.children('.X')`, for each parameter p of a function the script defines."""
    res = {}
    for _, text in scripts.values():
        for m in FUNC_DEF.finditer(text):
            fname = (m.group(1) or m.group(3) or "").split(".")[-1]
            params = [p.strip() for p in (m.group(2) if m.group(1) else m.group(4) or "").split(",") if p.strip()]
            for i, p in enumerate(params):
                if not re.fullmatch(r"[A-Za-z_$][\w$]*", p):
                    continue
                pe = re.escape(p)
                req = [x.group(2) for x in re.finditer(r"(?<![\w$.])" + pe + r"""\s*\+\s*(['"])\s*(?:>\s*)?\.(-?[A-Za-z_][\w-]*)""", text)]
                req += [x.group(1) for x in re.finditer(r"""\$\(\s*""" + pe + r"""\s*\)\s*\.(?:find|children)\(\s*['"]\s*\.(-?[A-Za-z_][\w-]*)""", text)]
                if req:
                    res.setdefault(fname, {}).setdefault(i, [])
                    for c in req:
                        if c not in res[fname][i]:
                            res[fname][i].append(c)
    return res


def selector_check(dumps, append_to=None):
    run = _current_or_refuse(dumps, "selector-check")
    units = _unit_list(dumps, ("block", "screen"))
    scripts = _units(dumps, "script")
    params = script_param_selectors(scripts)
    findings, checked, seen = [], 0, set()
    for unit, kind, text in units:
        for ph in sorted(set(m.group(0) for m in PLACEHOLDER.finditer(text))):
            findings.append({"unit": unit, "problem": "runtimeid-placeholder", "evidence": ph,
                             "fix": "replace it with the id of an element that contains the block's widgets "
                                    "(rules/topics/converted-scripts.md, A block's RuntimeId)"})
        nodes = widget_tree(text)
        by_name = {n["name"]: n for n in nodes if n["name"]}
        for line in text.splitlines():
            for m in ID_USE.finditer(line):
                w, cont = m.group(1), m.group(2)
                if w not in by_name:
                    continue
                need, how = [], ""
                d = INLINE_DESC.match(cont)
                if d:
                    need, how = [d.group(1)], f"'#' + {w}.Id + '{cont.strip()[:40]}'"
                else:
                    a = AFTER_CALL.match(cont)
                    if a:
                        need, how = [a.group(1)], f"$('#' + {w}.Id).find('.{a.group(1)}')"
                    elif cont.startswith("'"):
                        c = CALL_BEFORE.search(line[:m.start()])
                        if c:
                            fname = c.group(1).split(".")[-1]
                            idx = _top_level_commas(c.group(2)) if c.group(2).strip() else 0
                            need = params.get(fname, {}).get(idx, [])
                            how = f"{fname}(..., '#' + {w}.Id, ...) argument {idx + 1}"
                if not need:
                    continue
                checked += 1
                node = by_name[w]
                inside = set().union(*[x["classes"] for x in _descendants(nodes, node["i"])]) if _descendants(nodes, node["i"]) else set()
                for cls in need:
                    if cls in inside or (kind, unit, w, cls) in seen:
                        continue
                    if cls in node["classes"]:
                        seen.add((kind, unit, w, cls))
                        findings.append({"unit": unit, "widget": w, "class": cls, "problem": "element-is-the-target",
                                         "evidence": how,
                                         "fix": f"the script looks for .{cls} INSIDE the element, and {w} is the .{cls} element itself, "
                                                "so the selector matches nothing: pass the id of an element that contains it (wrap the "
                                                "block's top widgets in a new container when there is none)"})
        # the rest (a class no widget sets) may come from a placeholder's content or the script itself: not a finding
    _append(append_to, [dict(f, check="selector-check") for f in findings])
    _stamp(run, "selector-check", len(findings))
    _out({"findings": findings, "checked": checked, "units": len(units), "scripts": len(scripts)})


# ------------------------------------------------------------------ scripts that misbehave when re-run or under React
BIND = re.compile(r"""\.(?:on|bind|one|live|delegate)\(|\.(?:click|change|keyup|keydown|keypress|submit|hover|focusout|focusin|blur|focus|mouseenter|mouseleave|scroll|resize)\(\s*(?:function\b|[A-Za-z_$][\w$]*\s*\))|addEventListener\(""")
GUARD = re.compile(r"""\.(?:off|unbind|die|undelegate)\(|removeEventListener\(|\.data\(\s*['"]|dataset\.|[gs]etAttribute\(\s*['"]data-|hasClass\(\s*['"][\w-]*(?:bound|init|ready|done)""", re.I)
MOVE = re.compile(r"""\.(remove|detach|empty)\(\s*\)|\.(append|prepend|appendTo|prependTo|wrap|wrapAll|wrapInner|unwrap|replaceWith|insertBefore|insertAfter|before|after)\(|\.html\(\s*[^)\s]|innerHTML\s*=|removeChild\(""")
REG = re.compile(r"""BindAfterAjaxRequest\(\s*(?:function\s*\([^)]*\)\s*(\{)|([A-Za-z_$][\w$.]*)\s*\))""")
LIBRARY = X.JQUERY_DEFINES   # a script that defines jQuery itself (the library, not a use of it)
# a jQuery plugin (minified ones too: `a.fn.x=`, `e.fn[t]=`, `$.extend($.fn, ...)`) manages the DOM it creates itself
PLUGIN = re.compile(r"""(?<![\w$])[\w$]+\.fn(?:\.[A-Za-z_$][\w$]*|\[[^\]]+\])\s*=(?!=)|\.extend\(\s*[\w$]+\.fn\b""")


def _body(text, brace):
    """The text between the brace at index `brace` and its match (strings and comments are not skipped: a heuristic)."""
    depth = 0
    for j in range(brace, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[brace + 1:j]
    return text[brace + 1:]


def _named_body(texts, name):
    short = name.split(".")[-1]
    rx = re.compile(r"function\s+" + re.escape(short) + r"\s*\([^)]*\)\s*\{|(?<![\w$])" + re.escape(name) + r"\s*=\s*function\s*\([^)]*\)\s*\{")
    for t in texts:
        m = rx.search(t)
        if m:
            return _body(t, m.end() - 1)
    return None


def _line_of(text, idx):
    return text.count("\n", 0, idx) + 1


def script_risks(dumps, append_to=None):
    run = _current_or_refuse(dumps, "script-risks")
    scripts = _units(dumps, "script")
    units = _unit_list(dumps, ("block", "screen"))
    texts = [t for _, t in scripts.values()]
    rerun, moves = [], []
    for name, (_, text) in sorted(scripts.items()):
        if LIBRARY.search(text):
            continue
        plugin = bool(PLUGIN.search(text))
        for m in REG.finditer(text):
            if m.group(1):
                body, cb = _body(text, m.start(1)), "function () {...}"
            else:
                cb = m.group(2)
                body = _named_body([text] + texts, cb)
                if body is None:
                    continue
            binds = sorted({b.group(0).rstrip("( ") for b in BIND.finditer(body)})
            if binds and not GUARD.search(body):
                rerun.append({"script": name, "callback": cb, "line": _line_of(text, m.start()), "binds": binds[:6],
                              "risk": "re-run without unbinding or a guard: handlers are bound again on every run (a toggle "
                                      "then fires twice); unbind first (.off) or mark what is bound (a data- flag)"})
        if not plugin:
            hits = [(mm.group(0).rstrip("( "), _line_of(text, mm.start())) for mm in MOVE.finditer(text)]
            if hits:
                moves.append({"unit": name, "kind": "script", "calls": sorted({h[0] for h in hits})[:8], "lines": [h[1] for h in hits][:8]})
    for name, kind, text in units:
        # an inline script spans several dump lines; the patterns are JavaScript calls, so the whole dump is scanned
        hits = [(mm.group(0).rstrip("( "), _line_of(text, mm.start())) for mm in MOVE.finditer(text)]
        if hits:
            moves.append({"unit": name, "kind": kind, "calls": sorted({h[0] for h in hits})[:8], "lines": [h[1] for h in hits][:8]})
    deps = X.dependency_findings([(n, (k, t)) for n, k, t in _unit_list(dumps, ("screen", "block", "client", "script"))],
                                 X.supplied_libraries(dumps))
    _append(append_to, [dict(r, check="script-risks", problem="rerun-unsafe", unit=r["script"]) for r in rerun]
            + [dict(m, check="script-risks", problem="moves-rendered-dom") for m in moves]
            + [dict(d, check="script-risks", problem="missing-dependency") for d in deps])
    _stamp(run, "script-risks", len(rerun) + len(moves) + len(deps))
    _out({"rerunUnsafe": rerun, "movesRenderedDom": moves, "missingDependencies": deps,
          "note": "risks, not errors: fix the re-run ones (unbind or guard); list the DOM moves in section 9 and cover their blocks in "
                  "the runtime test (rules/topics/converted-scripts.md, Scripts that must run again)"})


# ------------------------------------------------------------------ public blocks no screen places
def unplaced_blocks(dumps):
    blocks = _units(dumps, "block")
    screens = _units(dumps, "screen")
    # any block instance type (WebBlockInstance, MobileBlockInstanceWidget, ...): the src= of every line, as the other parsers read it.
    # Keyed by kind and name: a screen and a block may share a name, and each keeps its own uses.
    uses = {(k, n): set(X.BLOCK_SRC.findall(t)) for src in (blocks, screens) for n, (k, t) in src.items()}
    reached, todo = set(), [("screen", s) for s in screens]
    while todo:
        u = todo.pop()
        for b in uses.get(u, ()):
            if b in blocks and b not in reached:
                reached.add(b)
                todo.append(("block", b))
    public = sorted(n for n, (_, t) in blocks.items() if re.search(r"^flow=\S* public=True", t, re.M))
    not_placed = [b for b in public if b not in reached]
    _out({"screens": len(screens), "publicBlocks": len(public), "placedByScreens": len(public) - len(not_placed),
          "notPlaced": not_placed, "blockLibrary": bool(public) and len(not_placed) * 2 > len(public),
          "note": "the runtime test of this module's screens never renders the blocks in notPlaced: when blockLibrary is true, "
                  "test them in a consumer app (SKILL.md section 1, the start questions; reference/runtime-testing.md)"})


# ------------------------------------------------------------------ recovering a lost working copy
def _read_only(code):
    """True when the lambda ends in an unconditional throw (a dump, a probe): it saved nothing, so there is nothing to replay."""
    body = code.strip()
    i = body.rfind("throw new Exception(")
    if i < 0 or not re.search(r"throw new Exception\(.*\);\s*\}\s*$", body[i:], re.S):
        return False
    before = body[:i].rstrip()
    if before.endswith(")"):
        return False                       # if (...) throw
    if before.endswith("{"):
        return before[:-1].rstrip().endswith("=>")   # the lambda's own brace, not an if-block's
    return before.endswith((";", "}"))


def _status(run, n):
    r = X.read_json(run / "apply-results" / f"{n}.json")
    if not isinstance(r, dict):
        return "unknown"
    if r.get("exceptionMessage") or not r.get("mutatedOmlPath"):
        return "failed"
    return "ok"


def _log_lines(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def last_publish(run):
    """The highest apply number the last publish of the run holds, from publishes.log (one line per omlPublish:
    "<stamp>\tapplies=<n>\tok=<true|false|unknown>"): the last line that is not ok=false and names its applies. None when there is
    none (nothing of the run was published). The stamp is not read."""
    last = None
    for l in _log_lines(Path(run) / "publishes.log"):
        if not l.strip() or re.search(r"\bok=false\b", l, re.I):
            continue
        m = re.search(r"\bapplies=(\d+)", l)
        if m:
            last = int(m.group(1))
    return last


def _has_return(code):
    """True when a lambda body holds a `return` statement (string literals and line comments left out): joined with other applies as
    sibling blocks, it would skip the applies after it."""
    body = re.sub(r'@"(?:[^"]|"")*"|"(?:[^"\\\n]|\\.)*"|//[^\n]*', "", code)
    return bool(re.search(r"\breturn\b", body))


def replay_plan(run, batch=1, from_baseline=False, since_publish=False):
    run = Path(run)
    applies = run / "applies"
    if not applies.is_dir():
        _bad("no applies/ in the run folder: nothing to replay")
    # a merge is any merges.log line but `merged=false`, as the merge gate counts them (merged=unknown included): the applies up to
    # the last one are in the merged module
    # A merge writes into the module open in Service Studio, which keeps it unsaved until a publish: a crash before one loses the
    # merged applies too, and --from-baseline replays every saving apply onto the baseline. --since-publish starts after the last
    # publish instead (the module reopened from the environment holds it), and like --from-baseline when nothing was published.
    merged, last_merged = False, 0
    for l in _log_lines(run / "merges.log") if not from_baseline else []:
        if not l.strip() or l.rstrip().endswith("merged=false"):
            continue
        merged = True
        m = re.search(r"\bapplies=(\d+)", l)
        if m:
            last_merged = int(m.group(1))
    published = last_publish(run) if since_publish else None
    if since_publish:
        start_from, cutoff = ("published", published) if published is not None else ("baseline", 0)
    else:
        start_from, cutoff = ("merged", last_merged) if merged else ("baseline", 0)
    plan, skipped = [], []
    for n, code in X.apply_codes(run):
        if n <= cutoff:
            continue
        if code is None:
            skipped.append({"apply": n, "why": "unreadable"}); continue
        if not code.strip():
            skipped.append({"apply": n, "why": "no code"}); continue
        if _read_only(code):
            skipped.append({"apply": n, "why": "read-only (ends in a throw)"}); continue
        st = _status(run, n)
        if st == "failed":
            skipped.append({"apply": n, "why": "its result shows an exception or no saved module"}); continue
        plan.append({"apply": n, "status": st, "code": code.strip()})
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import code_ref
    steps, groups, cur, size = [], [], [], max(1, batch or 1)
    for g in plan:
        if size > 1 and _has_return(g["code"]):   # never joined: its `return` would skip the applies after it in the same lambda
            if cur:
                groups.append(cur)
                cur = []
            groups.append([g])
            continue
        cur.append(g)
        if len(cur) >= size:
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    for grp in groups:
        if len(grp) == 1:
            code = grp[0]["code"]
        else:
            bodies = []
            for g in grp:
                c = g["code"]
                if not (re.match(r"^\s*eSpace\s*=>\s*\{", c) and c.endswith("}")):
                    bodies = None
                    break
                bodies.append("{ // apply " + str(g["apply"]) + "\n" + re.sub(r"^\s*eSpace\s*=>\s*\{", "", c, count=1)[:-1].strip() + "\n}")
            if bodies is None:
                for g in grp:
                    f = code_ref.write(run, f"replay-{g['apply']}", g["code"])
                    steps.append({"applies": [g["apply"]], "code": code_ref.MARKER + f.as_posix()})
                continue
            code = "eSpace => {\n" + "\n".join(bodies) + "\n}"
        f = code_ref.write(run, "replay-" + "-".join(str(g["apply"]) for g in grp), code)
        steps.append({"applies": [g["apply"] for g in grp], "code": code_ref.MARKER + f.as_posix()})
    checkpoint = X._read_json_obj(run / "checkpoint" / "latest.json") or None
    if since_publish and published is not None:
        start = (f"Otherwise reopen the module from the environment with the MCP openModule: it holds the last published version "
                 f"(applies 1..{published} are in it), and the steps are the saving applies after it. ")
    elif since_publish:
        start = ("No publish of this run is recorded (publishes.log has no line that is not ok=false): every saving apply is replayed. "
                 "Reopen the module from the environment with the MCP openModule only if it was never published: then it holds the "
                 "converter's output, where the steps start; otherwise open the baseline (baseline/). ")
    elif merged:
        start = (f"Otherwise start from the module as last merged (applies 1..{last_merged} are in it): the module still open in Service "
                 "Studio with its unmerged changes discarded, or the module as published after that merge. Never the baseline (baseline/) "
                 "with these steps: it is the module before the run, so they would lose every merged apply. When the merged module is lost "
                 "too (Service Studio closed or crashed before a publish saved it), run replay-plan --since-publish (from the module as "
                 "last published) or --from-baseline (every saving apply onto the baseline) instead. ")
    else:
        start = "Otherwise open the baseline (baseline/): " + ("every saving apply of the run is replayed onto it. "
                                                               if from_baseline else "nothing was merged, so it is where the steps start. ")
    _out({"lastMergedApply": last_merged, "merged": merged, "startFrom": start_from,
          **({"lastPublishedApply": published} if since_publish else {}),
          "checkpoint": ({"oml": str(run / "checkpoint" / "latest.oml"), **checkpoint} if checkpoint else None),
          "steps": steps, "skipped": skipped,
          "unverified": [g["apply"] for g in plan if g["status"] == "unknown"],
          "use": ("open checkpoint.oml in Service Studio first (it holds the module up to that apply, with the same key); replay only "
                  "the steps after its apply. " if checkpoint else "") + start +
                 "Start the edit session, and pass each step's `code` as the applyModelApiCode "
                 "code argument, in order; stop at the first one that fails and read its result. Check validation against the change "
                 "log: it should end where the change log says it was. A joined step that fails to compile: rerun with --batch 1. "
                 "`unverified` applies have no saved result (a probe whose answer the host spilled to a file can be recorded as an "
                 "apply): check each against the change log before replaying it"})


def gen_ref(run, file, name):
    try:
        code = Path(file).read_text(encoding="utf-8")
    except OSError as e:
        _bad(f"cannot read {file}: {e}")
    c = code.strip()
    if not (re.match(r"^eSpace\s*=>\s*\{", c) and c.endswith("}")):
        _bad("the file must hold one full lambda: `eSpace => { ... }` ending in `}` (no eSpace.Save)")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import code_ref
    f = code_ref.write(Path(run), "ref-" + re.sub(r"[^A-Za-z0-9_-]", "-", name or Path(file).stem), c)
    _out({"code": code_ref.MARKER + f.as_posix(), "chars": len(c), "file": str(f),
          "use": "pass the `code` value as the applyModelApiCode code argument, as it is; the apply guard puts the lambda in its place"})
