#!/usr/bin/env python3
"""Visual parity with the Traditional app: what the UI analysts get beyond the widget dumps. Loaded by t2r_tools.py.

  popup-check       Traditional screens that are popups (a popup layout block, or the destination of a Popup_Editor) whose Reactive
                    counterpart is a plain screen: a `parity` error group per screen for the UI packet (build-packets --role ui adds it)
  visual-packet     the UI-fidelity packet (role ui-fidelity) from drive.js's visual-diff.json: one error group per screen, with a
                    `look:<Screen>` error (the side-by-side image to view) and one error per flag, the screenshot paths, both dumps,
                    the theme stylesheets and the migration blocks
  visual-screens    the screens brief of the paired capture (T2R_VISUAL_SCREENS) from the screen list, the Reactive dumps and
                    popup-check.json: the popups' openers, sign-in screens captured signed out, error and permission screens left out
  collect-css       the CSS the newest UI-fidelity return proposes (proposedEdit.css) -> one trial file for drive.js (T2R_TRY_CSS)
  gen-dump-themes   the MCP reads (getThemeNames -> getTheme per theme; runQuery of the module's references -> searchDependencyElements
                    per referenced Reactive module) that save the theme stylesheets and the referenced modules' public blocks under
                    <run>/theme-reads/<side>/ (no lambda: the sandbox refuses the reflection a theme read would need)
  split-themes      those saved reads -> <run>/themes/<reactive|traditional>/<Theme>.css and (Reactive) migration-blocks.json
"""
import json, re, time
from pathlib import Path

import t2r_extra as X

COMMANDS = ("popup-check", "visual-packet", "visual-screens", "collect-css", "gen-dump-themes", "split-themes")
POPUP_LAYOUT = re.compile(r"^layout_?popup$", re.I)
POPUP_EDITOR = re.compile(r"^popup_?editor", re.I)
BLOCK = X.BLOCK_INSTANCE_LINE   # indent, widget name, source block, arguments of a block instance line
NAV = re.compile(r"^\s*\S+ (\S+) .*?\bonclick=(.*?)(?= args=| ext=|$)")
POPUP_WIDGET = re.compile(r"^(\s*)(\S*Popup\S*)(?: |$)")
WIDGET_REF = re.compile(r"\b([A-Za-z_]\w*)\.Id\b")
# Traditional RichWidgets names whose look-alike in a referenced module marks it as a migration helper module (any module whose
# name ends in "Migration" is one too): its blocks are the preferred replacements for those widgets.
RICHWIDGETS = {"popup_editor", "layoutpopup", "layout_popup", "popup_infoballoon", "list_navigation", "list_counter",
               "list_sortcolumn", "feedback_message", "feedback_ajaxwait", "input_calendar", "input_autocomplete", "dropdownmenu",
               "icon", "tabs", "tab", "popup_editor_close", "popup_editor_notify", "layout_chicago", "layout_london"}


def widgets(text):
    """The widget lines of a dump (after its WIDGETS line; the whole text when it has none)."""
    lines = text.splitlines()
    i = next((k for k, l in enumerate(lines) if l.strip() == "WIDGETS"), -1)
    return lines[i + 1:]


DESTINATION = re.compile(r"^(\s*)PlaceholderArgument placeholder=Destination\s*$")


def _empty_destination(ws, k, ind):
    """True when the block instance on line k (indent `ind`) has a Destination placeholder with nothing in it: a Reactive Popup_Editor
    opens what its Destination holds (the link to the popup screen), so an empty one opens nothing and the link opens the screen as a
    page (otherwise popup-check says "ok" for that popup because another editor of the screen is wired)."""
    for j in range(k + 1, len(ws)):
        l = ws[j]
        if l.strip() and len(l) - len(l.lstrip()) <= ind:
            return False
        m = DESTINATION.match(l)
        if m:
            nxt = next((x for x in ws[j + 1:] if x.strip()), "")
            return len(nxt) - len(nxt.lstrip()) <= len(m.group(1))
    return False


def parse_ui(text, screens):
    """{"blocks": [(name, src, args, indent)], "nav": {widget: destination screen or None}, "popups": [(type, non-empty)],
    "emptyDest": {index in blocks of a Popup_Editor-like instance whose Destination placeholder is empty}}."""
    ws = widgets(text)
    blocks, nav, popups, empty = [], {}, [], set()
    for k, l in enumerate(ws):
        m = BLOCK.match(l)
        if m:
            if POPUP_EDITOR.match(m.group(3)) and _empty_destination(ws, k, len(m.group(1))):
                empty.add(len(blocks))
            blocks.append((m.group(2), m.group(3), m.group(4), len(m.group(1))))
        m = NAV.match(l)
        if m:
            toks = re.findall(r"[A-Za-z_]\w*", m.group(2))
            nav[m.group(1)] = next((t for t in reversed(toks) if t in screens), None)
        m = POPUP_WIDGET.match(l)
        src = BLOCK.match(l)
        if (m and not src) or (src and re.fullmatch(r"popup", src.group(3), re.I)):
            ind = len((m or src).group(1))
            nxt = ws[k + 1] if k + 1 < len(ws) else ""
            popups.append(((m.group(2) if m and not src else src.group(3)), len(nxt) - len(nxt.lstrip()) > ind and bool(nxt.strip())))
    return {"blocks": blocks, "nav": nav, "popups": popups, "emptyDest": empty}


def _ui_paths(root):
    """{name: {"kind", "path"}} of the screen and block dumps under root, each kind folder read on its own: a client action, server
    action or script that shares a screen's name never hides the screen (a block that shares it does: the screen is kept)."""
    res = {}
    for kind in ("block", "screen"):   # the screen last, so it is the one kept
        for k, n, p in X.dump_files(root, (kind,)) if root else []:
            res[n] = {"kind": k, "path": p}
    return res


def _screen_dumps(paths):
    res = {}
    for u, p in paths.items():
        if p.get("kind") in ("screen", "block"):
            try:
                res[u] = Path(p["path"]).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
    return res


def popup_check(run, reactive_dumps, traditional_dumps):
    """Each Traditional popup screen and whether its Reactive counterpart still opens as a popup. A Traditional screen is a popup when
    it uses a popup layout block (traditional.json fingerprint or its dump) or a Popup_Editor in another unit points at a link or button
    that navigates to it. The Reactive side is a popup when its screen uses a popup layout block, when a Popup_Editor-like block in a
    Reactive unit points at a link to it, or when a Reactive caller holds a Popup widget with content (the body lifted into it)."""
    run = Path(run)
    tj = run / "traditional.json"
    trad = X.read_json(tj) if tj.is_file() else {}
    warnings = []
    if not isinstance(trad, dict):
        warnings.append(f"{tj} cannot be read as a JSON object (not JSON, or another shape): the popup layouts it records are not "
                        "used, only the Traditional dumps; write it again with enum-to-units --traditional")
        trad = {}
    tunits = trad.get("units") if isinstance(trad.get("units"), dict) else {}
    tpaths = _ui_paths(traditional_dumps)
    rpaths = _ui_paths(reactive_dumps)
    tscreens = {n for n, u in tunits.items() if isinstance(u, dict) and u.get("kind") == "screen"} | {u for u, p in tpaths.items() if p["kind"] == "screen"}
    rscreens = {u for u, p in rpaths.items() if p["kind"] == "screen"}
    popups, needs_dump, unresolved = {}, [], []
    for n, u in tunits.items():
        if not isinstance(u, dict):
            continue
        fp = u.get("fingerprint") if isinstance(u.get("fingerprint"), dict) else {}
        blocks = [b for b in fp.get("blocks") or [] if isinstance(b, str)] if isinstance(fp.get("blocks"), list) else []
        if u.get("kind") == "screen" and any(POPUP_LAYOUT.match(b) for b in blocks):
            popups.setdefault(n, {"reasons": [], "callers": []})["reasons"].append(f"uses the {next(b for b in blocks if POPUP_LAYOUT.match(b))} layout")
        if any(POPUP_EDITOR.match(b) for b in blocks) and n not in tpaths:
            needs_dump.append(n)
    for unit, text in _screen_dumps(tpaths).items():
        ui = parse_ui(text, tscreens)
        if tpaths[unit]["kind"] == "screen" and any(POPUP_LAYOUT.match(src) for _, src, _, _ in ui["blocks"]):
            e = popups.setdefault(unit, {"reasons": [], "callers": []})
            if not any("layout" in r for r in e["reasons"]):
                e["reasons"].append("uses a popup layout block")
        for name, src, args, _ in ui["blocks"]:
            if not POPUP_EDITOR.match(src):
                continue
            links = [(w, ui["nav"].get(w)) for w in WIDGET_REF.findall(args) if ui["nav"].get(w)]
            if not links:
                unresolved.append({"unit": unit, "block": name, "src": src, "args": args[:200]})
            for w, d in links:
                e = popups.setdefault(d, {"reasons": [], "callers": []})
                e["reasons"].append(f"opened by {src} {name} in {unit}")
                e["callers"].append(unit)
                # what the paired capture clicks: a widget id ends in the widget's name in both apps
                e.setdefault("openers", []).append({"screen": unit, "open": f'css=[id$="{w}"]'})
    rdumps = _screen_dumps(rpaths)
    rparsed = {u: parse_ui(t, rscreens | set(popups)) for u, t in rdumps.items()}
    items, groups = [], []
    for t in sorted(popups):
        e = popups[t]
        r = t if t in rscreens else None
        layouts = [src for _, src, _, _ in rparsed[r]["blocks"]] if r else []
        how = None
        if r and any(POPUP_LAYOUT.match(s) for s in layouts):
            how = "the Reactive screen uses a popup layout block"
        editors = [(u, name) for u, p in rparsed.items() for i, (name, src, args, _) in enumerate(p["blocks"])
                   if POPUP_EDITOR.match(src) and i not in p["emptyDest"] and t in {p["nav"].get(w) for w in WIDGET_REF.findall(args)}]
        if not how and editors:
            how = f"a {editors[0][1]} block in {editors[0][0]} opens it"
        rcallers = sorted({c for c in e["callers"] if c in rparsed})
        lifted = [c for c in rcallers if any(full for _, full in rparsed[c]["popups"])]
        if not how and lifted:
            how = f"its body sits in a Popup widget in {lifted[0]}"
        as_page = sorted(f"{u}.{w}" for u, p in rparsed.items() for w, d in p["nav"].items() if d == t)
        item = {"traditional": t, "reasons": e["reasons"], "reactive": r, "reactiveBlocks": layouts[:8], "openedAsPageBy": as_page[:10], "openers": e.get("openers", []),
                "status": "ok" if how else ("plain-screen" if r else "no-reactive-screen"), "how": how}
        items.append(item)
        if how:
            continue
        units = ([r] if r else []) + [c for c in rcallers if c != r]
        detail = (f"Traditional {t} is a popup ({'; '.join(e['reasons'])}); Reactive "
                  + (f"{t} is a plain screen (blocks: {', '.join(layouts[:5]) or 'none'})" if r else f"has no screen {t} and no caller holds a Popup with its content")
                  + (f", opened as a page by {', '.join(as_page[:5])}" if as_page else "")
                  + (f"; empty Popup widget in {', '.join(c for c in rcallers if rparsed[c]['popups'])}" if any(rparsed[c]["popups"] for c in rcallers) else ""))
        groups.append({"id": f"PP{len(groups) + 1}", "units": units, "symbols": ["popup-vs-page"], "patterns": ["popup-vs-page"], "recipe": False,
                       "fix": ["topics/widget-mapping.md, Popup_Editor Conversion Pattern; Migration reference modules (prefer their Popup_Editor / LayoutPopup)"],
                       "errors": [{"id": f"popup:{t}", "unit": units[0] if units else t, "symbol": "popup-vs-page", "kind": "parity", "detail": detail}]})
    for u in sorted(rparsed):
        p = rparsed[u]
        for i in sorted(p["emptyDest"]):
            name, src, args, _ = p["blocks"][i]
            dests = sorted({p["nav"].get(w) for w in WIDGET_REF.findall(args) if p["nav"].get(w)})
            label = name or src
            detail = (f"{src} {label} in {u} has an empty Destination placeholder: it opens nothing, so "
                      + (f"its link ({', '.join(f'{w}.Id' for w in WIDGET_REF.findall(args))}) opens {', '.join(dests)} as a page"
                         if dests else "the link it serves opens its screen as a page")
                      + ". Put the link to the popup screen (with the screen's inputs) in Destination, as the working Popup_Editor instances do")
            groups.append({"id": f"PP{len(groups) + 1}", "units": [u], "symbols": ["popup-destination"], "patterns": ["popup-vs-page"], "recipe": False,
                           "fix": ["topics/widget-mapping.md, Popup_Editor Conversion Pattern; Migration reference modules (prefer their Popup_Editor / LayoutPopup)"],
                           "errors": [{"id": f"popup:{u}.{label}:destination", "unit": u, "symbol": "popup-destination", "kind": "parity", "detail": detail}]})
            for it in items:
                if it["traditional"] in dests:
                    it.setdefault("emptyDestination", []).append(f"{u}.{label}")
    return {"popupScreens": items, "groups": groups, "needsTraditionalDump": sorted(set(needs_dump)), "unresolvedPopupEditors": unresolved[:20],
            **({"warnings": warnings} if warnings else {})}


def popup_groups(a, run, units):
    """The popup-check groups for the UI packet (build-packets --role ui), limited to the packet's units."""
    if not (getattr(a, "reactive_dumps", None) and getattr(a, "traditional_dumps", None)):
        return []
    res = popup_check(run, a.reactive_dumps, a.traditional_dumps)
    return [g for g in res["groups"] if set(g["units"]) & set(units)]


def ui_extras(run):
    """The theme stylesheets and the migration-module blocks the UI and UI-fidelity packets carry, when the run saved them."""
    run = Path(run)
    ex = {}
    css = {side: sorted(str(p) for p in (run / "themes" / side).glob("*.css")) for side in ("reactive", "traditional")}
    if any(css.values()):
        ex["themeCss"] = css
    if (run / "migration-blocks.json").is_file():
        ex["migrationBlocks"] = str(run / "migration-blocks.json")
    return ex


# ------------------------------------------------------------------ visual-packet
MAX_ERRORS = 40
MAX_PRIOR = 40
DECISION_TAGS = ("fixed", "left", "needs-user", "contested", "user-accepted", "parity", "check-bug")


def prior_findings(run):
    """What earlier UI-fidelity rounds of this run reported, and what the change log says the manager did about each: one entry per
    finding, newest round first, the same unit and defect only once. Without it each round diagnosed the same differences again (in one
    run about half of the second and third rounds' findings repeated the first round's, at five to nine minutes a round)."""
    run = Path(run)
    rets = sorted((run / "returns").glob("t2r-ui-fidelity-analyst-*.json"), key=lambda q: q.stat().st_mtime) if (run / "returns").is_dir() else []
    if not rets:
        return []
    try:
        import run_docs
        lines = [(t, x) for t, x in run_docs.tagged(run) if t in DECISION_TAGS]
    except Exception:
        lines = []

    def said(unit, closes):
        names = {str(unit).lower()} | {str(c).lower() for c in closes}
        out = []
        for t, x in lines:
            key = re.split(r"\s+(?:\u2014|-{1,2})\s+", x, maxsplit=1)[0]
            if names & {k.strip().lower() for k in key.split(",")}:
                out.append(f"{t}: {x}"[:220])
        return out[-3:]
    res, seen = [], set()
    for rnd in range(len(rets), 0, -1):
        v = X.read_json(rets[rnd - 1])
        for f in (v.get("findings") if isinstance(v, dict) and isinstance(v.get("findings"), list) else []):
            if not isinstance(f, dict) or f.get("kind") != "parity" or not isinstance(f.get("unit"), str):
                continue
            k = (f["unit"].lower(), re.sub(r"\W+", " ", str(f.get("defect") or "")).strip().lower()[:80])
            if k in seen:
                continue
            seen.add(k)
            pe = f.get("proposedEdit") if isinstance(f.get("proposedEdit"), dict) else {}
            closes = [c for c in f.get("closesErrors") or [] if isinstance(c, str)]
            res.append({"round": rnd, "unit": f["unit"], "defect": str(f.get("defect") or "")[:240], "closesErrors": closes[:6],
                        "proposed": [x for x in ("css", "modelApiLambda") if isinstance(pe.get(x), str) and pe[x].strip()],
                        "managerSaid": said(f["unit"], closes) or ["nothing logged yet"]})
            if len(res) >= MAX_PRIOR:
                return res
    return res


# Where the fix of a flag usually lies, beyond ui-fidelity.md: the triggered states (a failed sign-in, required-field validation, the
# feedback message an action shows) and their animation are styled by theme CSS shared by every screen.
FLAG_FIX = {"feedback": "reference/ui-fidelity.md, Triggered states (a theme CSS change for one message moves every message: keep the others)",
            "validation": "reference/ui-fidelity.md, Triggered states (validation message placement and style)",
            "animation": "reference/ui-fidelity.md, Triggered states (keep the Traditional animation: transition / keyframes of the message)"}
STYLE_SET = re.compile(r"\.\s*StyleSheet\s*\+?=(?!=)")


def _flag_id(f):
    return f.get("key") or f.get("open") or f.get("kind")


def sweep_reason(run, changed):
    """Why the next capture covers every screen, not only uiTouched: an apply since the last capture changed CSS that more than one
    screen can use (a css-only apply, or any apply that sets a theme, screen or block StyleSheet). None when no apply did."""
    for r in changed.get("applies") or []:
        if not isinstance(r, dict):
            continue
        if "css-only" in (r.get("reasons") or []):
            return f"apply {r.get('apply')} is css-only"
        f = Path(run) / "applies" / f"{r.get('apply')}.json"
        try:
            if STYLE_SET.search(f.read_text(encoding="utf-8")):
                return f"apply {r.get('apply')} sets a StyleSheet"
        except OSError:
            pass
    return None


def _look_error(s, caps, lookshare):
    """The `look:<Screen>` error of one screen: its idle capture at the first viewport, viewed side by side (the composite drive.js
    wrote, else the two screenshots). The measurements see boxes, fonts and positions; the analyst viewing the pair sees the rest (a
    second arrow, a border, an icon, a radio's look), so every screen of the packet has one, flagged or not."""
    idle = next((c for c in caps if c.get("state") == "idle" and not c.get("error")), None)
    lk = idle.get("look") if idle and isinstance(idle.get("look"), dict) else {}
    if not idle or not (lk.get("composite") or ((idle.get("traditional") or {}).get("screenshot") and (idle.get("reactive") or {}).get("screenshot"))):
        return None   # nothing to view
    other = [{"state": c.get("state"), "viewport": c.get("viewport"), "share": c["look"].get("share"), "composite": c["look"].get("composite")}
             for c in caps if c is not idle and isinstance(c.get("look"), dict) and isinstance(c["look"].get("share"), (int, float))
             and c["look"]["share"] > lookshare][:6]
    share = lk.get("share")
    detail = (f"view {lk['composite']} (Traditional left, Reactive right" + (f"; {round(share * 100)}% of the page differs" if isinstance(share, (int, float)) else "")
              + ")" if lk.get("composite") else "view the two idle screenshots side by side")
    return {"id": f"look:{s['name']}", "unit": s["name"], "symbol": "look", "kind": "parity", "viewports": [idle.get("viewport")],
            "look": {k: lk[k] for k in ("share", "regions", "composite") if k in lk},
            "screenshots": {"traditional": (idle.get("traditional") or {}).get("screenshot"), "reactive": (idle.get("reactive") or {}).get("screenshot")},
            **({"otherStates": other} if other else {}),
            "detail": detail + ": every visible difference beyond the tolerance (reference/ui-fidelity.md, Tolerance and Never within the "
                      "tolerance) is a finding that closes this error; with none, list it in openErrors with what you compared"}


POPUP_FLAGS = {"popup-vs-page", "popup-geometry"}


def _open_look_errors(s, caps, lookshare):
    """One `look:<Screen>:<state>` error per opened state (a popup or link the capture opened) that differs: more of it than lookShare,
    or a popup flag (opened as a page, or placed or sized otherwise). The screen's own look error covers its idle view only; an opened
    popup is a view of its own (otherwise a popup that differs a lot, or opens at the top of the page, is reviewed by no one)."""
    res = []
    for c in caps:
        st = str(c.get("state") or "")
        if not st.startswith("open:") or c.get("error"):
            continue
        lk = c.get("look") if isinstance(c.get("look"), dict) else {}
        pf = [f for f in c.get("flags") or [] if isinstance(f, dict) and f.get("kind") in POPUP_FLAGS]
        share = lk.get("share")
        if not pf and not (isinstance(share, (int, float)) and share > lookshare):
            continue
        t, r = c.get("traditional") or {}, c.get("reactive") or {}
        how = (f"; opened as {t.get('openedAs') or 'unknown'} in Traditional and {r.get('openedAs') or 'unknown'} in Reactive"
               if t.get("openedAs") or r.get("openedAs") else "")
        view = (f"view {lk['composite']} (Traditional left, Reactive right" + (f"; {round(share * 100)}% differs" if isinstance(share, (int, float)) else "") + ")"
                if lk.get("composite") else "view the two screenshots side by side")
        res.append({"id": f"look:{s['name']}:{st}", "unit": s["name"], "symbol": "look", "kind": "parity", "viewports": [c.get("viewport")],
                    "look": {k: lk[k] for k in ("share", "regions", "composite") if k in lk},
                    "screenshots": {"traditional": t.get("screenshot"), "reactive": r.get("screenshot")},
                    **({"popup": [{k: v for k, v in f.items()} for f in pf]} if pf else {}),
                    "detail": f"the state after clicking {st[5:]}{how}: {view}. The popup's content, place and size are part of the "
                              "screen: every difference beyond the tolerance is a finding that closes this error; with none, list it "
                              "in openErrors with what you compared"})
    return res


def visual_groups(diff, units):
    """One errorGroups entry per screen of `units`: a `look:<Screen>` error, and one error per flag (a flag seen at several viewports is
    one error). The look flag of the idle capture at the first viewport is the look error itself."""
    groups = []
    tol = diff.get("tolerance") if isinstance(diff.get("tolerance"), dict) else {}
    lookshare = tol.get("lookShare") if isinstance(tol.get("lookShare"), (int, float)) else 0.04
    first = (diff.get("viewports") or [None])[0]
    for s in diff.get("screens") or []:
        if not isinstance(s, dict) or s.get("name") not in units:
            continue
        caps = [c for c in s.get("captures") or [] if isinstance(c, dict)]
        errs = {}
        le = _look_error(s, caps, lookshare)
        if le:
            errs[le["id"]] = le
        opened = _open_look_errors(s, caps, lookshare)
        for e in opened:
            errs[e["id"]] = e
        opened_states = {e["id"].split(":", 2)[2] for e in opened}
        for c in caps:
            for f in c.get("flags") or []:
                if not isinstance(f, dict) or not f.get("kind"):
                    continue
                if f["kind"] == "look" and le and c.get("state") == "idle" and c.get("viewport") == first:
                    continue   # the look error of the screen is this capture
                if (f["kind"] == "look" or f["kind"] in POPUP_FLAGS) and c.get("state") in opened_states:
                    continue   # the opened state's own look error carries them
                eid = f"vis:{s['name']}:{c.get('state')}:{f['kind']}:{_flag_id(f)}"
                e = errs.setdefault(eid, {"id": eid, "unit": s["name"], "symbol": f["kind"], "kind": "parity", "viewports": [],
                                          "flag": {k: v for k, v in f.items() if k != "kind"},
                                          "screenshots": {"traditional": (c.get("traditional") or {}).get("screenshot"),
                                                          "reactive": (c.get("reactive") or {}).get("screenshot")}})
                fr = {k: (c.get(k) or {}).get("frames") for k in ("traditional", "reactive") if (c.get(k) or {}).get("frames")}
                if fr:   # the frame sequence after a triggered state: what the animation looks like on each side
                    e["frames"] = fr
                if c.get("viewport") not in e["viewports"]:
                    e["viewports"].append(c.get("viewport"))
        if not errs:
            continue
        lst = list(errs.values())
        for e in lst:
            if e["symbol"] != "look" or not e["id"].startswith("look:"):
                e["detail"] = f"{e['symbol']} at {', '.join(map(str, e['viewports']))} ({e['id'].split(':', 2)[2]})"
        if len(lst) > MAX_ERRORS:
            rest = lst[MAX_ERRORS - 1:]
            lst = lst[:MAX_ERRORS - 1] + [{"id": f"vis:{s['name']}:more", "unit": s["name"], "symbol": "more", "kind": "parity",
                                            "detail": f"{len(rest)} more flags on {s['name']}: read them in visual-diff.json"}]
        syms = sorted({e["symbol"] for e in lst})
        groups.append({"id": f"VD{len(groups) + 1}", "units": [s["name"]], "symbols": syms,
                       "patterns": ["visual-diff"], "recipe": False,
                       "fix": ["reference/ui-fidelity.md; topics/widget-mapping.md, Migration reference modules"] + [FLAG_FIX[k] for k in syms if k in FLAG_FIX],
                       **({"probes": {c.get("state"): c["probes"] for c in caps if isinstance(c.get("probes"), dict)}}
                          if any(isinstance(c.get("probes"), dict) for c in caps) else {}),
                       "errors": lst})
    return groups


CSS_MAX = 20000


def fidelity_reasons(findings, css_danger=None):
    """check-analyst, role ui-fidelity: a parity finding the analyst can fix carries the lambda that fixes it (proposedEdit.modelApiLambda)
    or, for a style fix, the CSS (proposedEdit.css), tried in the page before any apply (collect-css, T2R_TRY_CSS) and applied as one
    style-only block (gen-css --layout); so the manager never writes a UI fix by hand. One it cannot fix says why in proposedEdit.noLambda
    (or asks needsTraditional), or the error goes to openErrors. CSS that loads or runs something (css_danger) is refused here."""
    rs = []
    for i, f in enumerate(findings):
        if not isinstance(f, dict) or f.get("kind") != "parity":
            continue
        pe = f.get("proposedEdit") if isinstance(f.get("proposedEdit"), dict) else {}
        txt = lambda v: isinstance(v, str) and v.strip()
        css = pe.get("css")
        if css is not None:
            if not txt(css):
                rs.append(f"finding {i}: proposedEdit.css is empty or not text")
            elif len(css) > CSS_MAX:
                rs.append(f"finding {i}: proposedEdit.css is over {CSS_MAX} characters: one finding fixes one cause")
            elif "<" in css or not re.search(r"\{[^{}]*:[^{}]*\}", css):
                rs.append(f"finding {i}: proposedEdit.css is not plain CSS rules (selector {{ property: value }}, no markup)")
            elif css_danger and css_danger(css):
                rs.append(f"finding {i}: proposedEdit.css loads or runs something ({css_danger(css)}): style rules only")
        if not (txt(pe.get("modelApiLambda")) or txt(css) or txt(pe.get("noLambda")) or txt(f.get("needsTraditional"))):
            rs.append(f"finding {i} is `parity` with no proposedEdit.modelApiLambda or proposedEdit.css: write the CSS that fixes it (it is "
                      "tried in the page first) or the lambda for a widget change, or say in proposedEdit.noLambda why neither can, or ask needsTraditional")
    return rs


# A visible difference is not explained by an item being known: a converter stand-in, a leftover or a known-open completeness gap is
# a cause to fix (otherwise a difference such as a chart format can stay open as "knownOpen" until the user finds it).
KNOWN_ONLY = re.compile(r"\bknown[ _-]?open\b|\bknown (?:gap|issue)s?\b|\bleftovers?\b|\bstand-?ins?\b|\bmock(?:ed|s)?\b|"
                        r"\bcompleteness[ -]gaps?\b|\bout of (?:this )?scope\b|\bnot (?:in|my) scope\b", re.I)


def fidelity_open_reasons(ret):
    """check-analyst, role ui-fidelity: a `look:` error (a screen or an opened popup viewed side by side) is left open only for a
    capture that is wrong (the screenshots show the wrong page, a loading state, a clipped page), never because the cause is a known
    open item: the reason may not rest on knownOpen, a leftover, a stand-in or the scope."""
    rs = []
    for o in ret.get("openErrors") or [] if isinstance(ret, dict) else []:
        if not isinstance(o, dict) or not str(o.get("id", "")).startswith("look:"):
            continue
        m = KNOWN_ONLY.search(str(o.get("reason") or ""))
        if m:
            rs.append(f"openErrors {o['id']}: the reason rests on {m.group(0)!r}, which explains no visible difference: fix the cause (a "
                      "finding with its CSS or lambda: a stand-in or a dropped chart or widget argument is replaced as the Traditional "
                      "widget behaves), or leave the error open only with what in the screenshots shows the capture is wrong")
    return rs


FIDELITY = "t2r-ui-fidelity-analyst"
WORK_PREFIX = "work:"   # a step of the one UI-fidelity round still to run: fixable_open lists it; needs-user never parks it


def fidelity_returns(run):
    """[(mtime, path, return)] of the UI-fidelity analyst's hook-saved returns, oldest first (unparsed ones left out)."""
    rd = Path(run) / "returns"
    res = []
    for q in rd.glob("*.json") if rd.is_dir() else []:
        if q.name.startswith(".") or q.name.startswith("launch-"):
            continue
        try:
            v = json.loads(q.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        typ = str(v.get("agentType") or q.stem) if isinstance(v, dict) else ""
        if FIDELITY in typ and v.get("unparsed") is not True:
            res.append((q.stat().st_mtime, q, v))
    return sorted(res, key=lambda r: r[0])


def css_findings(ret):
    """The parity findings of a return that propose CSS (proposedEdit.css)."""
    fs = ret.get("findings") if isinstance(ret, dict) and isinstance(ret.get("findings"), list) else []
    return [f for f in fs if isinstance(f, dict) and f.get("kind") == "parity" and isinstance(f.get("proposedEdit"), dict)
            and isinstance(f["proposedEdit"].get("css"), str) and f["proposedEdit"]["css"].strip()]


def tried_times(run):
    """When visual-packet packed each css-trial capture (trial/tried.jsonl)."""
    res = []
    try:
        for line in (Path(run) / "trial" / "tried.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict) and isinstance(r.get("at"), (int, float)):
                res.append(r["at"])
    except OSError:
        pass
    return res


def style_applied_after(run, t):
    """Whether a style-only block (the lambda `gen-css --layout` builds) was applied after time t."""
    import style_block
    ad = Path(run) / "applies"
    for q in ad.glob("*.json") if ad.is_dir() else []:
        if q.stat().st_mtime <= t:
            continue
        try:
            d = json.loads(q.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        code = (d.get("input") or {}).get("code") if isinstance(d, dict) and isinstance(d.get("input"), dict) else None
        if style_block.parse(code):
            return True
    return False


def fidelity_work(run):
    """The steps of the run's one UI-fidelity round that are still to run, as `work:` keys (t2r_tools.fixable_open adds them, so the
    Stop hook and end-run hold the run while one is open; needs-user refuses them, only `end-run --accept-open` with the user's
    approval leaves them). One round per run: the analyst reads the paired capture after the first publish; its widget and layout
    fixes go in (the merge gate holds the next merge on each, work:fidelity-fixes until then); its CSS gets one in-page trial
    (work:css-trial), the analyst judges that trial once (work:css-judgement), and the CSS it keeps goes in as one style-only block
    (work:css-apply). What still differs after that is a `left:` line and § 9 lists it. Parking CSS findings without a trial hands
    the user differences the run could have tried itself."""
    rets = fidelity_returns(run)
    if not rets:
        return []
    keys = []
    first_t, _, first = rets[0]
    if css_findings(first):
        tried = [t for t in tried_times(run) if t > first_t]
        if not tried:
            keys.append(WORK_PREFIX + "css-trial")
        else:
            judged = [r for r in rets if r[0] > max(tried)]
            if not judged:
                keys.append(WORK_PREFIX + "css-judgement")
            elif css_findings(judged[-1][2]) and not style_applied_after(run, judged[-1][0]):
                keys.append(WORK_PREFIX + "css-apply")
    try:
        import t2r_extra
        if any(str(f.get("return", "")).startswith(FIDELITY) for f in t2r_extra.open_findings(run)):
            keys.append(WORK_PREFIX + "fidelity-fixes")
    except Exception:
        pass
    return keys


def collect_css(run, ret_path=None):
    """The proposedEdit.css of every parity finding in the UI-fidelity return (the newest saved one, or `ret_path`), in finding order,
    each under a comment naming the finding: the trial file for T2R_TRY_CSS. Returns (text, [{finding, unit, closes}])."""
    run = Path(run)
    if ret_path:
        p = Path(ret_path)
    else:
        rets = sorted((run / "returns").glob("*ui-fidelity*.json"), key=lambda q: q.stat().st_mtime) if (run / "returns").is_dir() else []
        if not rets:
            X.bad(f"no UI-fidelity return under {run / 'returns'}: pass --return <file>")
        p = rets[-1]
    ret = X.jload(str(p), "the UI-fidelity return")
    findings = ret.get("findings") if isinstance(ret, dict) and isinstance(ret.get("findings"), list) else []
    parts, used = [], []
    for i, f in enumerate(findings):
        pe = f.get("proposedEdit") if isinstance(f, dict) and isinstance(f.get("proposedEdit"), dict) else {}
        css = pe.get("css")
        if f.get("kind") != "parity" or not isinstance(css, str) or not css.strip():
            continue
        unit = re.sub(r"[^\w .:,-]", "", str(f.get("unit", "")))[:60]
        parts.append(f"/* finding {i}: {unit} */\n{css.strip()}\n")
        used.append({"finding": i, "unit": f.get("unit"), "closes": f.get("closesErrors") or []})
    return "\n".join(parts), used, str(p)


def cmd_collect_css(a):
    import t2r_tools
    text, used, src = collect_css(a.run_dir, a.ret)
    if not used:
        X.bad(f"{src} proposes no CSS (no parity finding has proposedEdit.css)")
    d = t2r_tools.css_danger(text)
    if d:
        X.bad(f"the proposed CSS loads or runs something ({d}): check-analyst refuses it; ask the analyst again")
    td = Path(a.run_dir) / "trial"
    td.mkdir(parents=True, exist_ok=True)
    tried = tried_times(a.run_dir)
    if tried:   # one CSS trial per run: after it, only the CSS the analyst's judgement of that trial kept goes in
        if Path(src).stat().st_mtime <= max(tried):
            X.bad(f"the run's one CSS trial was already taken (trial/tried.jsonl) and {Path(src).name} is older than it: collect the "
                  "CSS from the analyst's judgement of the trial (--return <that return>); there is no second trial")
        p = td / "kept.css"
        p.write_text(text, encoding="utf-8")
        X.out({"wrote": str(p), "kept": True, "findings": used, "from": src,
               "next": f"one style-only block: `gen-css --layout <Flow>\\<LayoutBlock> --css-file {p}` with the batch's other fixes, one "
                       "merge and one publish; what still differs is a `left: <unit> — <what still differs> (after the CSS trial)` line"})
        return
    n = len(list(td.glob("candidate-*.css"))) + 1
    p = td / f"candidate-{n}.css"
    p.write_text(text, encoding="utf-8")
    X.out({"wrote": str(p), "trial": n, "findings": used, "from": src,
           "next": f"the runtime tester runs the paired capture with T2R_TRY_CSS={p} on the screens of these findings (the run's one "
                   "CSS trial); then visual-packet on that capture (the packet says it is a trial) and the analyst keeps the CSS that "
                   "closed its errors and drops the rest"})


# ------------------------------------------------------------------ visual-screens
SKIP_SCREEN = re.compile(r"^(?:_?error|internalerror|invalidpermissions|nopermission)$", re.I)
ROLES_LINE = re.compile(r"^ROLES\b.*\broles=([^\n]*)", re.M)
PASSWORD_INPUT = re.compile(r"^\s*Input\b.*\btype=Password\b", re.M | re.I)
REQUIRED_IN = re.compile(r"^IN (\w+):(?![^\n]*\(optional\))", re.M)


def visual_screens(screens, reactive_dumps, popup):
    """The screens brief of the paired capture: one entry per screen of `screens` (names, in order), without error and permission
    screens. A screen an anonymous user can open that holds a password input is a sign-in screen: captured signed out (`signedOut`)
    and the one the failed sign-in runs on (`login`). A popup the Traditional app opens from a host screen is opened on that host:
    `open` gets the opener (css=[id$="<Widget>"], from popup-check's openers, else the widget that opens it as a page), and the popup
    gets `openedFrom` [{screen, open}] and its mandatory inputs in `inputs`: the Traditional app shows it for a record of its host, so
    opened by its URL alone it shows none, and it counts as captured only through an opener that worked or a `reactive` / `traditional`
    path that carries the inputs (capture_problems). A screen that is no popup may be meant to open without them (a new-record form)."""
    rpaths = _ui_paths(reactive_dumps)
    texts = _screen_dumps(rpaths)
    out, by, inputs = [], {}, {}
    for n in screens:
        if not isinstance(n, str) or SKIP_SCREEN.match(n):
            continue
        e = {"name": n}
        t = texts.get(n, "")
        req = REQUIRED_IN.findall(t.split("\nWIDGETS", 1)[0])
        m = ROLES_LINE.search(t)
        roles = {r.strip().lower() for r in m.group(1).split(",")} if m else set()
        if "anonymous" in roles and PASSWORD_INPUT.search(t):
            e["signedOut"] = True
            if not any(x.get("login") for x in out):
                e["login"] = True
        out.append(e)
        by[n] = e
        if req:
            inputs[n] = req
    for p in (popup or {}).get("popupScreens") or []:
        if not isinstance(p, dict):
            continue
        openers = [o for o in p.get("openers") or [] if isinstance(o, dict) and isinstance(o.get("open"), str)]
        if not openers:
            openers = [{"screen": s.split(".", 1)[0], "open": f'css=[id$="{s.split(".", 1)[1]}"]'}
                       for s in p.get("openedAsPageBy") or [] if isinstance(s, str) and "." in s]
        for o in openers[:3]:
            host = by.get(o.get("screen"))
            if host is not None and o["open"] not in host.setdefault("open", []):
                host["open"].append(o["open"])
            pop = by.get(p.get("reactive") or p.get("traditional"))
            if host is not None and pop is not None and {"screen": o["screen"], "open": o["open"]} not in pop.setdefault("openedFrom", []):
                pop["openedFrom"].append({"screen": o["screen"], "open": o["open"]})
                if inputs.get(pop["name"]):
                    pop["inputs"] = inputs[pop["name"]]
    return out


def capture_problems(diff, spec):
    """What the paired capture could not see, as {key: reason}, for check-runtime (a `visual:capture:` key keeps the pass open until a
    capture sees it): an opener whose click failed on either side, a capture that stopped on a screen or on the sign-in page, and a
    popup screen with mandatory inputs (visual-screens `inputs`) seen only by its bare URL: no opener of it worked and no path gave the
    inputs, so both sides would show an empty screen and "match". A capture that is the sign-in page is never
    compared, so it counts as not seen."""
    res = {}
    screens = {s.get("name"): s for s in (diff or {}).get("screens") or [] if isinstance(s, dict)}
    if (diff or {}).get("blocked"):
        res["visual:capture:blocked"] = f"the paired capture stopped: {str(diff['blocked'])[:200]}"
    for n, s in screens.items():
        for c in s.get("captures") or []:
            if not isinstance(c, dict) or not c.get("error"):
                continue
            st = str(c.get("state") or "")
            err = c["error"]
            if st.startswith("open:"):
                res[f"visual:capture:{n}:{st}"] = f"the opener {st[5:]} could not be clicked ({str(err)[:120]}): correct the selector in the screens file, give the data that shows it, or drop it from the screens file when another opener of the same popup worked"
            elif not st:
                res[f"visual:capture:{n}:{c.get('viewport')}"] = f"the screen was not captured ({json.dumps(err)[:160]})"
    worked = {(n, str(c.get("state"))[5:]) for n, s in screens.items() for c in s.get("captures") or []
              if isinstance(c, dict) and str(c.get("state") or "").startswith("open:") and not c.get("error")}
    for e in spec or []:
        if not isinstance(e, dict) or not e.get("inputs") or e.get("name") not in screens:
            continue
        with_inputs = any("?" in str(e.get(k) or "") for k in ("reactive", "traditional"))
        opened = any((o.get("screen"), o.get("open")) in worked for o in e.get("openedFrom") or [] if isinstance(o, dict))
        if not (with_inputs or opened):
            res[f"visual:capture:{e['name']}:inputs"] = (
                f"{e['name']} needs {', '.join(e['inputs'])} and was captured by its bare URL (no opener of it worked, no path gave the inputs): "
                f"the comparison saw an empty screen. Give it \"reactive\" and \"traditional\" paths with the inputs of a record "
                f"(e.g. {e['name']}?{e['inputs'][0]}=<id>) in the screens file, or fix its opener")
    return res


def cmd_visual_screens(a):
    run = Path(a.run_dir)
    src = Path(a.screens) if a.screens else run / "screens.json"
    names = X.jload(str(src), "the screen list")
    if isinstance(names, dict):
        names = names.get("screens")
    if not isinstance(names, list):
        X.bad(f"{src} is not a list of screen names")
    names = [n if isinstance(n, str) else n.get("name") for n in names if isinstance(n, (str, dict))]
    pc = run / "popup-check.json"
    popup = X.read_json(pc) if pc.is_file() else None
    res = visual_screens(names, a.reactive_dumps, popup if isinstance(popup, dict) else None)
    p = run / "visual-screens.json"
    p.write_text(json.dumps(res, indent=1), encoding="utf-8")
    X.out({"wrote": str(p), "screens": len(res), "signedOut": [e["name"] for e in res if e.get("signedOut")],
           "opens": sum(len(e.get("open", [])) for e in res), **({} if pc.is_file() else {"note": "no popup-check.json: no popup is opened"})})


def relocate_images(diff, vd_path):
    """drive.js writes every image of the capture next to visual-diff.json (<T2R_OUT>/visual/) and records absolute paths. A tester that
    moved its output folder (a second run into the same T2R_OUT, after renaming the first) left those paths dead, and the UI-fidelity
    analyst's reads failed. Each image path that does not exist is replaced, in place, by the file of the same name next to
    visual-diff.json when that one exists. Returns how many were replaced."""
    here = Path(vd_path).resolve().parent
    moved = 0

    def fix(v):
        nonlocal moved
        if isinstance(v, dict):
            for k, x in v.items():
                v[k] = fix(x)
        elif isinstance(v, list):
            for i, x in enumerate(v):
                v[i] = fix(x)
        elif isinstance(v, str) and v.lower().endswith(".png"):
            try:
                if not Path(v).is_file():
                    alt = here / Path(v.replace("\\", "/")).name
                    if alt.is_file():
                        moved += 1
                        return str(alt)
            except OSError:
                pass
        return v
    fix(diff)
    return moved


def cmd_visual_packet(a):
    run = Path(a.run_dir)
    diff = X.jload(a.visual_diff, "visual-diff.json")
    if not isinstance(diff, dict) or diff.get("blocked"):
        X.bad(f"visual-diff.json is blocked or empty: {diff.get('blocked') if isinstance(diff, dict) else diff!r}")
    relocated = relocate_images(diff, a.visual_diff)
    trial = isinstance(diff.get("trialCss"), dict)
    if not trial and fidelity_returns(run):
        X.bad("one UI-fidelity round per run: the analyst already read this run's paired capture (returns/). A later capture is "
              "not analysed again: its CSS goes through the run's one CSS trial (collect-css), and what still differs after that "
              "is a `left:` line that § 9 lists")
    prior = prior_findings(run)
    if trial:   # a css-trial capture: the apply guard lets a style block in once one was packed
        td = run / "trial"
        td.mkdir(parents=True, exist_ok=True)
        try:
            seen = [json.loads(l) for l in (td / "tried.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        except (OSError, ValueError):
            seen = []
        same = [r for r in seen if isinstance(r, dict) and r.get("visualDiff") == str(a.visual_diff)]
        if seen and not same:
            X.bad("the run's one CSS trial was already packed (trial/tried.jsonl): there is no second trial. Apply the CSS the "
                  "analyst's judgement kept (collect-css on that return writes trial/kept.css), and log what still differs as `left:`")
        if not same:
            with open(td / "tried.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"at": round(time.time(), 3), "sha256": diff["trialCss"].get("sha256"), "visualDiff": str(a.visual_diff)}) + "\n")
    rpaths = _ui_paths(a.reactive_dumps)
    tpaths = _ui_paths(a.traditional_dumps)
    names = [s.get("name") for s in diff.get("screens") or [] if isinstance(s, dict) and isinstance(s.get("name"), str)]
    picked = [n for n in names if n in rpaths and rpaths[n]["kind"] == "screen"]
    sweep = None
    if a.changed:  # a later pass: only the screens a widget edit touched, every screen after a CSS change many screens can use
        ch = X.jload(a.changed, "changed-units output")
        sweep = sweep_reason(run, ch if isinstance(ch, dict) else {})
        if not sweep:
            touched = set((ch if isinstance(ch, dict) else {}).get("uiTouched") or [])
            picked = [n for n in picked if n in touched]
    if not picked:
        X.bad("no screen of visual-diff.json has a Reactive screen dump (or none is in uiTouched): nothing for the UI-fidelity analyst")
    groups = visual_groups(diff, set(picked))
    shots = {}
    for s in diff.get("screens") or []:
        if isinstance(s, dict) and s.get("name") in picked:
            shots[s["name"]] = [{"viewport": c.get("viewport"), "state": c.get("state"),
                                 "traditional": (c.get("traditional") or {}).get("screenshot"), "reactive": (c.get("reactive") or {}).get("screenshot")}
                                for c in s.get("captures") or [] if isinstance(c, dict)][:24]

    def entry(u):
        e = {"name": u, "kind": "screen", "reactiveDumpPath": rpaths[u]["path"], "screenshots": shots.get(u, [])}
        if u in tpaths:
            e["traditionalDumpPath"] = tpaths[u]["path"]
        return e
    sk = Path(a.skill_dir)
    rules = [str(sk / "reference/rules/README.md"), str(sk / "reference/ui-fidelity.md"), str(sk / "reference/rules/topics/ui-widgets.md")] + [
        r if Path(r).is_absolute() else str(sk / "reference/rules" / r) for r in (a.rule_files or "").split(",") if r]
    pk = {"role": "ui-fidelity", "moduleName": a.module, "traditionalModule": a.traditional, "units": [entry(u) for u in picked],
          "ruleFiles": rules, "validation": [], "helperResults": [], "knownOpen": X.known_open(run), "reviewApplies": [], "triage": True,
          "visualDiff": str(Path(a.visual_diff).resolve()), "errorGroups": groups, **ui_extras(run),
          **({"priorFindings": prior} if prior else {}),
          **({"imagesRelocated": f"{relocated} image path(s) of visual-diff.json named a folder that was moved; the paths here point "
                                 "to the files next to visual-diff.json: use these, not the ones in visual-diff.json"} if relocated else {}),
          **({"trial": {"css": diff["trialCss"], "candidates": sorted(str(q) for q in (run / "trial").glob("candidate-*.css"))}}
             if isinstance(diff.get("trialCss"), dict) else {}),
          "note": ("Each error is a difference the paired capture measured between the Traditional and the Reactive screen (visual-diff.json). "
                   "Every one is `parity`: fix it in the widget, style class or theme CSS that causes it (`group`, `closesErrors`), or list "
                   "it in `openErrors` with the evidence that the capture is wrong (read both screenshots). A layout switch to a menu "
                   "toggle or larger controls at 1366x768 is a difference to fix (topics/widget-mapping.md, Migration reference modules: "
                   "DeviceDetection), never an expected OutSystems UI difference. Every parity finding carries the lambda that fixes it "
                   "(check-analyst fails one without a lambda or a proposedEdit.noLambda reason).")
                  + (" `priorFindings` is what earlier rounds reported and what the manager logged about each (`managerSaid`). Do not "
                     "diagnose those differences again. Still there although `managerSaid` has a `fixed:` line: report it with `repeatOf: "
                     "<round>` and what the fix did not change (a new cause only when the screenshots show one). Any other line, or `nothing "
                     "logged yet` (the fix waits for a CSS trial or the next batch, or the manager parked it): close its errors with the "
                     "earlier finding as it was (same unit, defect and proposedEdit, `repeatOf: <round>`), with no new diagnosis. Spend the "
                     "round on differences that are new or that a fix made worse." if prior else "")
                  + (" This capture is the run's one CSS trial (`trial`): the Reactive pages carried the CSS of your last return. Keep in "
                     "proposedEdit.css, unchanged, the CSS whose errors are gone, and drop the CSS whose errors remain: there is no second "
                     "trial, so a changed rule would go in untried. List what still differs in openErrors, with no new diagnosis."
                     if trial else "")}
    p = run / "packet-ui-fidelity.json"
    X.archive_packet(run, p)
    p.write_text(json.dumps(pk, indent=1), encoding="utf-8")
    X.out({"role": "ui-fidelity", "packets": [str(p)], "units": len(picked), "groups": len(groups),
           "errors": sum(len(g["errors"]) for g in groups), **({"sweep": sweep} if sweep else {}),
           **({"relocatedImages": relocated} if relocated else {}), **({"priorFindings": len(prior)} if prior else {})})


# ------------------------------------------------------------------ themes and migration blocks
# Read with the MCP read tools, never with a lambda: the applyModelApiCode sandbox refuses reflection (GetProperty, GetMethod, Invoke),
# and a theme's stylesheet or a referenced module's blocks are not reachable without it.
UI_LIBRARIES = re.compile(r"^OutSystems(?:UI|Charts|Maps)\b", re.I)   # platform UI libraries: never migration helpers
REFERENCES_QUERY = "Root { References { Name ModuleType Kind } }"
# Model API module types (a reference's ModuleType) that a Reactive module cannot take blocks from: Traditional Web (WebResponsive...)
# and services. Anything else (CrossDevice is Reactive Web, ReactiveLibrary, Mobile...) may hold blocks, so an unknown type is read too.
NO_BLOCK_TYPES = re.compile(r"^(?:WebResponsive|Traditional|Service)", re.I)


def references_of(v):
    """[(name, moduleType, kind)] of a saved runQuery `Root { References { Name ModuleType Kind } }` result: its queryResponse is a
    JSON string ({"data": {"Root": {"References": [...]}}}), possibly inside the host's content wrapper."""
    v = unwrap(v)
    if isinstance(v, dict) and isinstance(v.get("queryResponse"), str):
        try:
            v = json.loads(v["queryResponse"])
        except ValueError:
            return []
    if isinstance(v, dict):
        root = v.get("data", v)
        root = root.get("Root") if isinstance(root, dict) else None
        v = root.get("References") if isinstance(root, dict) else None
    out_ = []
    for x in v if isinstance(v, list) else []:
        if isinstance(x, dict) and isinstance(x.get("Name"), str) and x["Name"].strip():
            out_.append((x["Name"].strip(), str(x.get("ModuleType") or ""), str(x.get("Kind") or "")))
    return out_


def public_blocks(v):
    """Block names of a saved searchDependencyElements result (modules[].elements[] with kind ReferenceWebBlock); any other shape is
    read as a name list (names_of)."""
    u = unwrap(v)
    if isinstance(u, dict) and isinstance(u.get("modules"), list):
        return [e["name"].strip() for m in u["modules"] if isinstance(m, dict) for e in m.get("elements") or []
                if isinstance(e, dict) and e.get("kind") == "ReferenceWebBlock" and isinstance(e.get("name"), str) and e["name"].strip()]
    return [n for n, _ in names_of(v)]


def _safe(name):
    return re.sub(r"[^\w.-]+", "_", str(name)).strip("_") or "Theme"


def reads_dir(run, traditional):
    return Path(run) / "theme-reads" / ("traditional" if traditional else "reactive")


def unwrap(raw):
    """The payload of a saved MCP read result: the file may hold the tool result as the host returned it ({"content": [...]},
    a list of {"type": "text"} blocks, {"result": "<JSON or code>"}) or the payload itself. Returns a parsed JSON value or the text."""
    v = raw
    for _ in range(6):
        if isinstance(v, str):
            t = v.strip()
            if t[:1] in "[{\"":
                try:
                    v = json.loads(t)
                    continue
                except ValueError:
                    return v
            return v
        if isinstance(v, list) and v and all(isinstance(b, dict) and b.get("type") == "text" for b in v):
            v = "\n".join(str(b.get("text", "")) for b in v)
        elif isinstance(v, dict) and len(v) <= 3 and isinstance(v.get("content"), (list, str)):
            v = v["content"]
        elif isinstance(v, dict) and len(v) <= 3 and isinstance(v.get("result"), (list, str, dict)):
            v = v["result"]
        else:
            return v
    return v


def names_of(v):
    """[(name, isReferenced)] of a name-list read (getThemeNames, getWebBlockNames): strings or {"Name", "IsReferenced"} objects."""
    v = unwrap(v)
    if isinstance(v, dict):
        v = next((x for x in v.values() if isinstance(x, list)), [])
    out_ = []
    for x in v if isinstance(v, list) else []:
        if isinstance(x, str) and x.strip():
            out_.append((x.strip(), False))
        elif isinstance(x, dict):
            n = x.get("Name") or x.get("name")
            if isinstance(n, str) and n.strip():
                out_.append((n.strip(), bool(x.get("IsReferenced") or x.get("isReferenced"))))
    return out_


CS_STRING = re.compile(r'@"((?:[^"]|"")*)"|"((?:[^"\\\n]|\\.)*)"', re.S)
CS_ESC = {"n": "\n", "r": "\r", "t": "\t", "0": "\0", "\\": "\\", '"': '"', "'": "'"}


def cs_literal(m):
    """The value of a C# string literal match of CS_STRING (verbatim @"..." or regular "...")."""
    if m.group(1) is not None:
        return m.group(1).replace('""', '"')
    return re.sub(r"\\(u[0-9a-fA-F]{4}|.)", lambda e: chr(int(e.group(1)[1:], 16)) if e.group(1)[0] == "u" and len(e.group(1)) == 5
                  else CS_ESC.get(e.group(1), e.group(1)), m.group(2))


def cs_concat(code, at):
    """The string an expression starting at `at` builds from literals joined with +, e.g. "a" + "b" (stops at the first non-literal)."""
    parts, i = [], at
    while True:
        m = CS_STRING.match(code, i)
        if not m:
            break
        parts.append(cs_literal(m))
        k = re.match(r"\s*\+\s*", code[m.end():])
        if not k:
            break
        i = m.end() + k.end()
    return "".join(parts) if parts else None


STYLE_PROP = re.compile(r"""(?:\.|\b|["'])(?:StyleSheet|Stylesheet|styleSheet|style_sheet|Css|CSS|css)["']?\s*[:=]\s*""")


def theme_css(text):
    """The stylesheet of one getTheme / getThemeTraditional result: a JSON object's StyleSheet field, a StyleSheet = "<literal>" in the
    Model API code the read returns, or the text itself when it already is CSS. None when none of these is found."""
    v = unwrap(text)
    if isinstance(v, dict):
        for k, x in v.items():
            if re.fullmatch(r"(?i)style_?sheet|css", str(k)) and isinstance(x, str):
                return x
        v = json.dumps(v)
    if not isinstance(v, str):
        return None
    for m in STYLE_PROP.finditer(v):
        s = cs_concat(v, m.end())
        if s is not None:
            return s
    t = v.strip()
    if not t or ("{" in t and re.search(r"[.#@:\w\]\)*]\s*\{[^{}]*\}", t) and not re.search(r"\beSpace\b|=>", t)):
        return t
    return None


def cmd_gen_dump_themes(a):
    """The MCP reads that save the module's theme stylesheets (and, Reactive, the public blocks of its referenced migration modules)
    under <run>/theme-reads/<side>/, for split-themes. Two steps: the name lists first; once they are saved, the same command lists
    one getTheme / getThemeTraditional per theme and one searchDependencyElements per referenced Reactive module (the references are
    read with runQuery: listOpenModules lists no references, and a reference is never accepted as eSpaceName)."""
    run = X.run_dir_of(a)
    side = "traditional" if a.traditional else "reactive"
    d = reads_dir(run, a.traditional)
    mod = a.module or "<module name from listOpenModules>"
    calls, pending = [], []
    names_f, refs_f = d / "theme-names.json", run / "theme-reads" / "references.json"
    if names_f.is_file():
        tool = "getThemeTraditional" if a.traditional else "getTheme"
        for n, _ in names_of(X.read(names_f)):
            calls.append({"tool": tool, "input": {"eSpaceName": mod, "objectName": n, "includeJson": "Never"},
                          "save": str(d / f"theme-{_safe(n)}.txt")})
    else:
        calls.append({"tool": "getThemeNamesTraditional" if a.traditional else "getThemeNames", "input": {"eSpaceName": mod},
                      "save": str(names_f)})
        pending.append("theme-names.json")
    if not a.traditional:
        if refs_f.is_file():
            for name, mtype, kind in references_of(X.read(refs_f)):
                if kind.lower() not in ("espace", "") or UI_LIBRARIES.match(name) or NO_BLOCK_TYPES.match(mtype) or name.startswith("("):
                    continue
                calls.append({"tool": "searchDependencyElements", "input": {"eSpaceName": mod, "producer": name},
                              "save": str(d / "blocks" / f"{_safe(name)}.json")})
        else:
            calls.append({"tool": "runQuery", "input": {"eSpaceName": mod, "query": REFERENCES_QUERY}, "save": str(refs_f)})
            pending.append("references.json")
    X.out({"side": side, "readsDir": str(d), "calls": calls,
           "how": ("Make each call (wire name mcp__servicestudio__<tool>, `input` plus the top-level sessionToken) "
                   "and Write its result, unchanged, to `save`; a result the host saved to a file because it was too large: copy that file "
                   "to `save` (cp), never its text through the context. A call that fails: note it and go on."),
           "next": (f"saved {', '.join(pending)}: run gen-dump-themes again (same arguments) for the getTheme"
                    f"{'' if a.traditional else ' and searchDependencyElements'} calls" if pending else
                    f"split-themes --reads {d} --run-dir {run}{' --traditional' if a.traditional else ''}")})


def migration_modules(refblocks):
    """{module: [{"name", "inputs"}]} of the referenced modules that are migration helpers: the name ends in "Migration", or a public
    block mirrors a Traditional RichWidgets name."""
    mods = {}
    for mod, name, inputs in refblocks:
        mods.setdefault(mod, []).append({"name": name, "inputs": inputs})
    keep = {m: bl for m, bl in mods.items()
            if m.lower().endswith("migration") or any(b["name"].lower() in RICHWIDGETS for b in bl)}
    return {m: sorted(bl, key=lambda b: b["name"]) for m, bl in sorted(keep.items())}


def cmd_split_themes(a):
    """The saved reads of gen-dump-themes -> <run>/themes/<side>/<Theme>.css and (Reactive) migration-blocks.json."""
    d = Path(a.reads)
    if not d.is_dir():
        X.bad(f"{d} is not a folder: pass the readsDir gen-dump-themes printed")
    run = Path(a.run_dir)
    side = "traditional" if a.traditional else "reactive"
    od = run / "themes" / side
    themes, unread = [], []
    for f in sorted(d.glob("theme-*.*")):
        if f.name == "theme-names.json":
            continue
        css = theme_css(X.read(f))
        if css is None:
            unread.append(f.name)
            continue
        od.mkdir(parents=True, exist_ok=True)
        o = od / (_safe(re.sub(r"^theme-", "", f.stem)) + ".css")
        o.write_text(css.replace("\r\n", "\n").strip("\n") + "\n", encoding="utf-8")
        themes.append(str(o))
    refs = []
    for f in sorted((d / "blocks").glob("*.*")) if (d / "blocks").is_dir() else []:
        for n in public_blocks(X.read(f)):
            refs.append((f.stem, n, []))
    if not themes and not refs:
        X.bad(f"no theme stylesheet in {d}" + (f" (unreadable: {', '.join(unread[:5])})" if unread else "")
              + ": save the gen-dump-themes reads there first")
    res = {"themes": themes, "referencedBlocks": len(refs), **({"unreadable": unread} if unread else {})}
    if not a.traditional:
        mods = migration_modules(refs)
        mb = run / "migration-blocks.json"
        mb.write_text(json.dumps({"modules": mods, "mirrors": {m: [b["name"] for b in bl if b["name"].lower() in RICHWIDGETS] for m, bl in mods.items()},
                                  "inputs": "not read: getWebBlock <block> on the module gives a block's inputs"}, indent=1), encoding="utf-8")
        res.update({"migrationModules": sorted(mods), "migrationBlocks": str(mb)})
    X.out(res)


def cmd_popup_check(a):
    res = popup_check(a.run_dir, a.reactive_dumps, a.traditional_dumps)
    p = Path(a.run_dir) / "popup-check.json"
    p.write_text(json.dumps(res, indent=1), encoding="utf-8")
    X.out({**res, "wrote": str(p)}, 1 if res["groups"] else 0)


def add_parsers(sp):
    p = sp.add_parser("popup-check"); p.add_argument("--run-dir", required=True); p.add_argument("--reactive-dumps", required=True)
    p.add_argument("--traditional-dumps", required=True)
    p = sp.add_parser("visual-packet"); p.add_argument("--run-dir", required=True); p.add_argument("--visual-diff", required=True)
    p.add_argument("--reactive-dumps", required=True); p.add_argument("--traditional-dumps"); p.add_argument("--module", required=True)
    p.add_argument("--traditional", required=True); p.add_argument("--skill-dir", required=True)
    p.add_argument("--changed", help="the saved changed-units output: only its uiTouched screens (a pass after the first publish)")
    p.add_argument("--rule-files", default="", help="extra rule files (relative to reference/rules), e.g. the widget-mapping slice")
    p = sp.add_parser("visual-screens"); p.add_argument("--run-dir", required=True); p.add_argument("--reactive-dumps", required=True)
    p.add_argument("--screens", help="the screen list (default: <run-dir>/screens.json)")
    p = sp.add_parser("collect-css"); p.add_argument("--run-dir", required=True)
    p.add_argument("--return", dest="ret", help="the UI-fidelity return (default: the newest under <run-dir>/returns)")
    p = sp.add_parser("gen-dump-themes"); p.add_argument("--module", help="the module's name (listOpenModules), for the eSpaceName of each call")
    p.add_argument("--traditional", action="store_true", help="the Traditional module: getThemeNamesTraditional / getThemeTraditional")
    p.add_argument("--run-dir")
    p = sp.add_parser("split-themes"); p.add_argument("--reads", required=True, help="the readsDir gen-dump-themes printed")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--traditional", action="store_true", help="the Traditional module's reads: stylesheets only")


def run(a):
    {"popup-check": cmd_popup_check, "visual-packet": cmd_visual_packet, "visual-screens": cmd_visual_screens, "collect-css": cmd_collect_css,
     "gen-dump-themes": cmd_gen_dump_themes,
     "split-themes": cmd_split_themes}[a.cmd](a)
