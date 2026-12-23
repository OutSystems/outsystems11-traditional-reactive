#!/usr/bin/env python3
"""render_report: the section 9 report as one HTML page and one Markdown file, from one JSON file the manager writes.

Usage: t2r_tools render-report [--run-dir <run folder>]      (reads <run>/report.json, writes <run>/report.html, <run>/report.md and <run>/migration/)

Inputs, all in the run folder:
  report.json       what only the manager knows: the verdict, what was verified, the units and their changes, what needs attention,
                    the run record. The fields are listed in reference/report-schema.md.
  final-audit.json  written by `t2r_tools final-audit`. Put into the report word for word, with its exit code: the manager never retypes it.
                    Missing, or an exit code other than 0, and the report opens with UNRESOLVED SECURITY RISK.
  metrics.json      written by `run_metrics --save`. The Time and tokens section is built from it: overall input and output tokens,
                    per stage, per agent and per model; the Markdown carries the whole `run_metrics` text (saved_markdown), its Total row unchanged.
                    Missing: the section says so ("no decision log").
  changelog.md      when report.json has no `decisions`, the tool fills them with the change log's `unattended:` lines, in order.
It also writes the run's documents (migration/, run_docs.py) whatever the outcome.
The look is reference/templates/report-template.html. Every value is HTML-escaped; the Markdown puts instruction-like module text in a code
block. Exit 0 and a JSON summary, or exit 2 with the problems found in report.json (nothing is written then). Besides the shapes, it
refuses what the run's own records contradict (validate_run): a unit marked `ok` that an apply changed or that lists changes, and a
complete verdict while the change log parks an item for the user (`needs-user:`) or marks a unit `not done:`.
"""
import html
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_metrics import fmt_dur as dur, fmt_n as full  # noqa: E402
from t2r_extra import _read_json_obj  # noqa: E402

SKILL = Path(__file__).resolve().parent.parent
TEMPLATE = SKILL / "reference" / "templates" / "report-template.html"
# The kinds the page sorts first, in this order, each with the heading of its group
KINDS = {"Screen": "Screens", "Block": "Blocks", "Server action": "Server actions", "Client action": "Client actions",
         "Service action": "Service actions", "Entity": "Entities", "Structure": "Structures", "Role": "Roles",
         "Site property": "Site properties", "Resource": "Resources", "Image": "Images", "Script": "Scripts", "Timer": "Timers",
         "Integration": "Integrations", "Email": "Emails", "Theme": "Themes", "Folder": "Folders", "Flow": "Flows"}
PROBLEM = ("unsafe", "unresolved", "notcomplete")   # banner kinds that mean the run is not complete
STATUS_LABEL = {"ok": "No change needed", "fixed": "Fixed", "partial": "Partly fixed", "attention": "Needs attention"}
LEVEL_LABEL = {"runtime": "Tested in the running app", "audit": "Security audit", "static": "Checked on the model", "none": "Not tested"}
TYPE_LABEL = {"added": "Added", "changed": "Changed", "removed": "Removed", "fixed": "Fixed"}
VERDICTS = ("complete", "complete-with-notes", "not-complete", "unsafe")
SEVS = ("high", "med", "low")


def esc(s):
    return html.escape("" if s is None else str(s), quote=True)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-") or "unit"


def n(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def compact(v):
    v = n(v)
    return f"{v / 1e6:.1f} M" if v >= 1e6 else f"{v / 1e3:.0f} k" if v >= 1e4 else full(v)


def plural(k, w):
    return f"{k} {w}" + ("" if k == 1 else "s")


def kind_heading(kind):
    """The heading of a kind's group: KINDS' label, else an English plural of the kind the manager typed."""
    if kind in KINDS:
        return KINDS[kind]
    k = str(kind)
    if re.search(r"[^aeiou]y$", k, re.I):
        return k[:-1] + "ies"
    return k + ("es" if re.search(r"(?:s|x|z|ch|sh)$", k, re.I) else "s")


def tokens_in(u):
    """Everything the model read: fresh input, cache write and cache read."""
    return n(u.get("input_tokens")) + n(u.get("cache_creation_input_tokens")) + n(u.get("cache_read_input_tokens"))


# ------------------------------------------------------------------ input
def read_json(p):
    """The JSON object in p; None when the file is missing, not JSON, not an object or an empty one (t2r_extra._read_json_obj gives {})."""
    return _read_json_obj(p) or None


# report-schema.md: the optional fields besides verdict, module, reactive, units, verified and attention, by the shape they must have
TEXT_FIELDS = ("headline", "title", "date", "published", "securityNote", "deleted", "lookup", "completeness", "merges")
TEXT_LISTS = ("securityChecks", "notTested", "testData", "decisions", "fastpath")
OBJECT_LISTS = {"instructionLikeText": "unit, text", "inherited": "unit, what, recommendation", "unused": "name, kind, why",
                "audits": "call, scope, time", "wideApplies": "apply, reason", "blockers": "what, source"}


def validate_shapes(rep):
    """The problems with the shape of the optional fields (absent or null is fine): text, a list of text, a list of objects, or an
    object, as report-schema.md has them. Without this a wrong shape crashes the renderer, or a text where a list belongs is
    printed one character per line."""
    bad = []
    for key in TEXT_FIELDS:
        if rep.get(key) is not None and not isinstance(rep[key], str):
            bad.append(f"{key} must be a text (a JSON string)")
    if rep.get("runtimeDeclined") is not None and not isinstance(rep["runtimeDeclined"], bool):
        bad.append("runtimeDeclined must be true or false")
    for key in TEXT_LISTS:
        v = rep.get(key)
        if v is not None and not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
            bad.append(f"{key} must be a list of texts (JSON strings)")
    for key, fields in OBJECT_LISTS.items():
        v = rep.get(key)
        if v is not None and not (isinstance(v, list) and all(isinstance(x, dict) for x in v)):
            bad.append(f"{key} must be a list of objects ({fields})")
    if rep.get("runRecord") is not None and not isinstance(rep["runRecord"], dict):
        bad.append("runRecord must be an object (target, baseline, changeLog, producersRemoved, merges)")
    return bad


def one_of(v, labels):
    """True when v is a text and one of labels (a list or an object in its place is not, and never reaches a dict lookup)."""
    return isinstance(v, str) and v in labels


def has_text(v):
    """True when v is a text with something in it."""
    return isinstance(v, str) and bool(v.strip())


def validate(rep):
    bad = []
    if not isinstance(rep, dict):
        return ["report.json is not a JSON object"]
    bad += validate_shapes(rep)
    for key in ("verified", "attention"):
        if rep.get(key) is not None and not isinstance(rep[key], list):
            bad.append(f"{key} must be a list")
            rep = {**rep, key: []}
    if not one_of(rep.get("verdict"), VERDICTS):
        bad.append(f'verdict must be one of {", ".join(VERDICTS)}')
    if rep.get("verdict") in ("not-complete", "unsafe") and not str(rep.get("headline") or "").strip():
        bad.append("headline is required when verdict is not-complete or unsafe (what stopped the run, or why the build is not safe)")
    for key in ("module", "reactive"):
        if not has_text(rep.get(key)):
            bad.append(f"{key} is required (a text)")
    units = rep.get("units")
    if not isinstance(units, list):
        bad.append("units must be a list")
        units = []
    for i, u in enumerate(units):
        if not isinstance(u, dict) or not has_text(u.get("kind")) or not has_text(u.get("name")):
            bad.append(f"units[{i}] needs kind and name (texts)")
            continue
        where = f"units[{i}] ({u['name']})"
        if not one_of(u.get("status"), STATUS_LABEL):
            bad.append(f'{where}: status must be one of {", ".join(STATUS_LABEL)}')
        for key in ("verified", "changes"):
            if u.get(key) is not None and not isinstance(u[key], list):
                bad.append(f"{where}: {key} must be a list")
                u = {**u, key: []}
        for key in ("summary", "flow"):
            if u.get(key) is not None and not isinstance(u[key], str):
                bad.append(f"{where}: {key} must be a text (a JSON string)")
        for j, v in enumerate(u.get("verified") or []):
            if not isinstance(v, dict) or not one_of(v.get("level"), LEVEL_LABEL) or not str(v.get("text") or "").strip():
                bad.append(f'{where}: verified[{j}] needs level ({", ".join(LEVEL_LABEL)}) and text')
        for j, c in enumerate(u.get("changes") or []):
            if not isinstance(c, dict) or not one_of(c.get("type"), TYPE_LABEL) or not str(c.get("title") or "").strip():
                bad.append(f'{where}: changes[{j}] needs type ({", ".join(TYPE_LABEL)}) and title')
    for j, v in enumerate(rep.get("verified") or []):
        if not isinstance(v, dict) or not one_of(v.get("level"), LEVEL_LABEL) or not str(v.get("title") or "").strip():
            bad.append(f'verified[{j}] needs level ({", ".join(LEVEL_LABEL)}) and title')
    for j, a in enumerate(rep.get("attention") or []):
        if not isinstance(a, dict) or not one_of(a.get("sev"), SEVS) or not str(a.get("title") or "").strip() or not str(a.get("why") or "").strip():
            bad.append(f'attention[{j}] needs sev ({", ".join(SEVS)}), title and why')
    return bad


def _key_of(text):
    """The key or unit a tagged change-log line is about: the text before its em dash (or ` -- ` / ` - `)."""
    return re.split(r"\s+(?:\u2014|-{1,2})\s+", str(text), maxsplit=1)[0].strip()


def open_needs_user(run):
    """The keys and units the change log parks for the user (`needs-user:`) that are still open: not closed by a later `fixed:`,
    `contested:` or `user-accepted:` line for the same key, and, for a ledger key (one with `|` or `:`), still in the ledger's newest
    entry. SKILL.md: such an item means the run cannot be complete."""
    try:
        import run_docs
        tags = run_docs.tagged(run)
    except Exception:
        return []
    found = {}
    for tag, text in tags:
        key = _key_of(text)
        if not key:
            continue
        if tag == "needs-user":
            found[key.lower()] = key
        elif tag in ("fixed", "contested", "user-accepted"):
            found.pop(key.lower(), None)
    try:
        import merge_gate
        hist = merge_gate.ledger_history(Path(run)) or []
    except Exception:
        hist = []
    newest = next((h for h in reversed(hist) if isinstance(h, list)), None)
    in_ledger = {k.lower() for k in newest or [] if isinstance(k, str)}
    return [k for low, k in found.items() if not (newest is not None and ("|" in k or ":" in k) and low not in in_ledger)]


def not_done(run):
    """The units the change log marks `not done: <reason>` (SKILL.md § 0.5: no route left; the run cannot be complete)."""
    try:
        import run_docs
        found = {}
        for tag, t in run_docs.tagged(run):   # in change-log order: a later closing line for the unit clears an earlier `not done`
            key = _key_of(t)
            if tag == "not done":
                found[key.lower()] = key
            elif tag in ("fixed", "contested", "user-accepted"):
                found.pop(key.lower(), None)
        return list(found.values())
    except Exception:
        return []


def changed_by_applies(run):
    """{unit name: [apply numbers]} for every saving apply of the run that changed a unit of units.json, by the merge gate's own rule
    (merge_gate.classify_file: a precise apply changes the units it reaches by name, a wide one the units it names in literals; a
    fast-path apply, CSS or widgets only, changes no unit the audit reads and is not counted here). {} when the run has no applies or
    the records cannot be read."""
    run = Path(run)
    applies = run / "applies"
    try:
        units = json.loads((run / "units.json").read_text(encoding="utf-8")).get("units")
    except (OSError, ValueError, AttributeError):
        return {}
    if not applies.is_dir() or not isinstance(units, list):
        return {}
    try:
        import merge_gate
        from t2r_tools import fastpath, covers, _scan
    except Exception:
        return {}
    out = {}
    for p in sorted((p for p in applies.glob("*.json") if p.stem.isdigit()), key=lambda p: int(p.stem)):
        try:
            vals = list(merge_gate.strings(json.loads(p.read_text(encoding="utf-8"))))
            kind, touched, _ = merge_gate.classify_file(p, units, fastpath, _scan, covers, vals)
        except (OSError, ValueError, SystemExit):
            continue
        if kind == "fastpath":   # no audit needed, but it still changed how the units it names look
            touched = {u for u in units if any(f'"{u}"' in v or v == u for v in vals)}
        for u in (merge_gate.literal_units(vals, units, _scan) if kind == "wide" else touched):
            out.setdefault(u, []).append(int(p.stem))
    return out


def validate_run(rep, run):
    """What report.json says that the run's own records contradict (SKILL.md § 9, report-schema.md):
      - a unit with `status: "ok"` ("No change needed") that lists changes, or that a saving apply of the run changed (changed_by_applies),
        unless the unit says why that apply left it as it was (`unchangedNote`);
      - a verdict of complete or complete-with-notes while the change log parks an item for the user (open_needs_user) or marks a unit
        `not done:` (the run cannot be complete then: not-complete, with the reason in `headline`)."""
    bad = []
    changed = changed_by_applies(run)
    for i, u in enumerate(rep.get("units") or []):
        if not isinstance(u, dict) or u.get("status") != "ok":
            continue
        where = f"units[{i}] ({u.get('name')})"
        if u.get("changes"):
            bad.append(f'{where}: status "ok" means nothing changed in it, but it lists {len(u["changes"])} change(s): use fixed, partial or attention')
        elif u.get("name") in changed and not has_text(u.get("unchangedNote")):
            nums = ", ".join(str(k) for k in changed[u["name"]][:6])
            bad.append(f'{where}: status "ok" means nothing changed in it, but apply {nums} changed it (applies/): give it status fixed, '
                       'partial or attention and list the changes, or, if that apply only looked it up, say so in `unchangedNote`')
    if rep.get("verdict") in ("complete", "complete-with-notes"):
        parked, undone = open_needs_user(run), not_done(run)
        if parked:
            bad.append(f'verdict {rep["verdict"]!r}: the change log parks {", ".join(parked[:6])} for the user (needs-user:), so the run '
                       'cannot be complete. Use "not-complete" with the reason in headline, and list each in attention')
        if undone:
            bad.append(f'verdict {rep["verdict"]!r}: the change log marks {", ".join(undone[:6])} "not done:", so the run cannot be complete. '
                       'Use "not-complete" with the reason in headline')
    return bad


def clean_metrics(metrics):
    """metrics.json with every part of the wrong shape left out (run_metrics writes it, the manager cannot fix it): total and its
    byAgent / byModel entries must be objects, stages a list of objects whose usage is an object, notes a list. Each part left out is
    named in notes, so the section says what it could not show."""
    if not isinstance(metrics, dict):
        return None
    m, dropped = dict(metrics), []
    t = m.get("total")
    if t is not None and not isinstance(t, dict):
        dropped.append("total is not an object")
        m["total"] = t = None
    if t:
        t = dict(t)
        for key in ("byAgent", "byModel"):
            v = t.get(key)
            if v is None:
                continue
            if not isinstance(v, dict):
                dropped.append(f"total.{key} is not an object")
                t[key] = {}
                continue
            bad = [k for k, x in v.items() if not isinstance(x, dict)]
            if bad:
                dropped.append(f"total.{key}: {', '.join(map(str, bad[:5]))} not objects")
                t[key] = {k: x for k, x in v.items() if isinstance(x, dict)}
        m["total"] = t
    st = m.get("stages")
    if st is not None and not isinstance(st, list):
        dropped.append("stages is not a list")
        m["stages"] = []
    elif st:
        keep = [dict(s, usage=s.get("usage") if isinstance(s.get("usage"), dict) else None) for s in st if isinstance(s, dict)]
        if len(keep) != len(st):
            dropped.append(f"{len(st) - len(keep)} stage(s) not objects")
        m["stages"] = keep
    notes = m.get("notes")
    notes = [str(x) for x in notes] if isinstance(notes, list) else ([str(notes)] if notes else [])
    m["notes"] = notes + [f"metrics.json has parts of the wrong shape, left out: {d}" for d in dropped]
    return m


def clean_final(final):
    """final-audit.json as written by final-audit ({exitCode, output}); None when it is not that. An output that is not an object is
    kept word for word for the page and read as no reasons."""
    if not isinstance(final, dict) or "exitCode" not in final:
        return None
    return final


def _final_out(final):
    out = (final or {}).get("output")
    return out if isinstance(out, dict) else {}


def prepare(rep):
    units = []
    seen = set()
    for u in rep.get("units") or []:
        u = dict(u)
        base = slug(f"{u['kind']}-{u['name']}")
        uid, k = base, 2
        while uid in seen:
            uid, k = f"{base}-{k}", k + 1
        seen.add(uid)
        u["id"] = uid
        u["changes"] = list(u.get("changes") or [])
        u["verified"] = list(u.get("verified") or [])
        units.append(u)
    order = {k: i for i, k in enumerate(KINDS)}   # KINDS' keys, in order
    units.sort(key=lambda u: order.get(u["kind"], len(KINDS)))   # stable: the manager's order inside a kind
    return units


def unit_ref(units, ref):
    for u in units:
        if ref and (u["id"] == ref or u["name"] == ref):
            return u
    return None


def banners(rep, final):
    out = []
    if rep["verdict"] == "unsafe":
        h = rep["headline"].strip()
        out.append(("unsafe", h if h.upper().startswith("PUBLISHED BUILD IS NOT SAFE") else "PUBLISHED BUILD IS NOT SAFE: " + h, ""))
    if final is None:
        out.append(("unresolved", "UNRESOLVED SECURITY RISK: the final check never ran (t2r_tools final-audit has no result)", ""))
    elif final.get("exitCode") != 0:
        reasons = _final_out(final).get("reasons") or []
        why = "; ".join(str(r) for r in (reasons if isinstance(reasons, list) else [reasons]))
        out.append(("unresolved", f"UNRESOLVED SECURITY RISK: final-audit exited {final.get('exitCode')}", why))
    if rep["verdict"] == "not-complete":
        h = rep["headline"].strip()
        out.append(("notcomplete", h if h.upper().startswith("NOT COMPLETE") else "NOT complete: " + h, ""))
    if rep.get("runtimeDeclined"):
        out.append(("notcomplete", "NOT complete: runtime testing declined",
                    "The runtime data check did not run and the fixes after merge 1 were not runtime-checked."))
    if not out:
        k = len(rep.get("attention") or [])
        out.append(("notes" if k else "complete", f"Complete, with {plural(k, 'item')} to review" if k else "Complete", ""))
    return out


# ------------------------------------------------------------------ HTML fragments
def lvl_li(items):
    return "".join(f'<li class="lvl {v["level"]}">{esc(v["text"])}</li>' for v in items)


def diff_html(c):
    rows = ""
    if c.get("before"):
        rows += "".join(f'<div class="ln del"><span>&minus;</span><code>{esc(x)}</code></div>' for x in str(c["before"]).split("\n"))
    if c.get("after"):
        rows += "".join(f'<div class="ln add"><span>+</span><code>{esc(x)}</code></div>' for x in str(c["after"]).split("\n"))
    return f'<div class="diff">{rows}</div>' if rows else ""


def security_card(final, rep):
    ok = final is not None and final.get("exitCode") == 0
    raw = (final or {}).get("output") or {}   # shown word for word, whatever its shape
    out = _final_out(final)
    if final is None:
        big, detail, cls = "Not run", "t2r_tools final-audit never ran, so nothing here can be called signed off.", "vs fail"
        pre = ""
    else:
        big = "Passed" if ok else "Failed"
        cls = "vs audit" if ok else "vs fail"
        mode = f" ({esc(out.get('mode'))}" + (f", stands on {esc(out.get('standsFor'))}" if out.get("standsFor") else "") + ")" if out.get("mode") else ""
        detail = f"final-audit exit code {esc(final.get('exitCode'))}{mode}."
        pre = f"<pre>{esc(json.dumps(raw, indent=2))}</pre>"
    checks = "".join(f"<span>{esc(c)}</span>" for c in rep.get("securityChecks") or [])
    checks = f'<div class="checks">{checks}</div>' if checks else ""
    if ok:
        note = rep.get("securityNote") or "Every change was read by a Security audit before the merge that carried it."
    else:   # the default sentence would read as a sign-off: say first that the final audit did not pass
        note = ("The final security audit was not run, so the changes are not signed off." if final is None
                else "The final security audit did not pass, so the changes are not signed off.")
        note += f' {rep["securityNote"]}' if rep.get("securityNote") else ""
    note = esc(note)
    return (f'<li class="{cls}"><div class="vdot"></div><div class="vbody" id="security"><div class="vtl"><b>Security sign-off</b><span>{esc(big)}</span></div>'
            f'<p>{detail}</p>{pre}{checks}<p class="mut">{note}</p></div></li>')


def verified_html(rep, final):
    s = security_card(final, rep)
    for v in rep.get("verified") or []:
        detail = f'<p>{esc(v["detail"])}</p>' if v.get("detail") else ""
        evidence = f'<p class="mut">{esc(v["evidence"])}</p>' if v.get("evidence") else ""
        s += (f'<li class="vs {v["level"]}"><div class="vdot"></div><div class="vbody"><div class="vtl"><b>{esc(v["title"])}</b>'
              f'<span>{esc(v.get("big"))}</span></div>{detail}{evidence}</div></li>')
    return s


def changes_html(units):
    groups = {}
    for u in units:
        groups.setdefault(u["kind"], []).append(u)
    out = ""
    for kind, us in groups.items():
        items = ""
        for u in us:
            bars = "".join(f'<i class="{c["type"]}"></i>' for c in u["changes"])
            chg = "".join(
                f'<div class="cg"><div class="cgh"><span class="tchip {c["type"]}">{TYPE_LABEL[c["type"]]}</span><b>{esc(c["title"])}</b></div>{diff_html(c)}'
                f'<p class="note">{esc(c.get("note")) + " " if c.get("note") else ""}'
                f'{"<span class=found>Found by " + esc(c.get("found")) + ".</span>" if c.get("found") else ""}</p></div>' for c in u["changes"]
            ) or '<p class="note">Nothing was changed in this unit.</p>'
            flow = f' <span class="found">{esc(u["flow"])} flow</span>' if u.get("flow") else ""
            items += (f'<details class="u" data-status="{u["status"]}" id="{u["id"]}"><summary><span class="un">{esc(u["name"])}</span>'
                      f'<span class="badge {u["status"]}">{STATUS_LABEL[u["status"]]}</span>{flow}<span class="bars">{bars}</span>'
                      f'<span class="uc">{plural(len(u["changes"]), "change")}</span></summary>'
                      f'<div class="ub"><p>{esc(u.get("summary"))}</p><ul class="vl">{lvl_li(u["verified"])}</ul>{chg}</div></details>')
        out += f'<div class="kg"><h3>{esc(kind_heading(kind))}</h3>{items}</div>'
    return out or '<p class="note">No unit was listed.</p>'


def table(head, rows, num_from=1):
    th = "".join(f'<th class="{"n" if i >= num_from else ""}">{esc(h)}</th>' for i, h in enumerate(head))
    tr = "".join("<tr>" + "".join(f'<td class="{"n" if i >= num_from else ""}">{esc(c)}</td>' for i, c in enumerate(r)) + "</tr>" for r in rows)
    return f'<div class="scroll-x"><table><tr>{th}</tr>{tr}</table></div>'


def tokens_html(metrics):
    if not metrics:
        return '<p class="note">no decision log: the hooks of the skill were not active for this run, so time and tokens were not measured.</p>'
    t = metrics.get("total")
    out = ""
    if t:
        cards = [(compact(tokens_in(t)), "Input tokens", f'fresh {full(t.get("input_tokens"))}, cache write {full(t.get("cache_creation_input_tokens"))}, cache read {full(t.get("cache_read_input_tokens"))}'),
                 (compact(t.get("output_tokens")), "Output tokens", full(t.get("output_tokens"))),
                 (compact(t.get("all_tokens")), "All tokens", f'{full(t.get("calls"))} API calls'),
                 (dur(metrics.get("seconds")), "Run time", "wall clock, idle time excluded from the stages")]
        out += '<div class="tk">' + "".join(f"<div><b>{esc(a)}</b>{esc(b)}<br><span>{esc(c)}</span></div>" for a, b, c in cards) + "</div>"
    else:
        out += '<p class="note">No token usage could be read from the session transcripts, so only time is shown.</p>'
    rows = [[f'{s.get("label")} ({s.get("outcome")})', dur(s.get("seconds")), full(tokens_in(s["usage"])) if s.get("usage") else "n/a",
             full(s["usage"].get("output_tokens")) if s.get("usage") else "n/a", full(s["usage"].get("all_tokens")) if s.get("usage") else "n/a"] for s in metrics.get("stages") or []]
    if rows:
        out += f'<div class="tkbox"><h4>By stage</h4>{table(["Stage", "Time", "Input", "Output", "All"], rows)}</div>'
    if t:
        for title, key in (("Who spent the tokens", "byAgent"), ("By model", "byModel")):
            data = t.get(key) or {}
            if data:
                rr = [[w, full(v.get("calls")), full(tokens_in(v)), full(v.get("output_tokens")), full(v.get("all_tokens"))]
                      for w, v in sorted(data.items(), key=lambda x: -n(x[1].get("all_tokens")))]
                out += f'<div class="tkbox"><h4>{title}</h4>{table(["Who" if key == "byAgent" else "Model", "API calls", "Input", "Output", "All"], rr)}</div>'
    out += "".join(f'<p class="note">Note: {esc(x)}</p>' for x in metrics.get("notes") or [])
    return out


def watch_html(rep, units):
    att = ""
    for a in rep.get("attention") or []:
        u = unit_ref(units, a.get("unit"))
        link = f' <a href="#{u["id"]}" data-open="{u["id"]}">Open {esc(u["name"])}</a>' if u else ""
        do = f'<p class="do">&rarr; {esc(a["do"])}{link}</p>' if a.get("do") else (f'<p class="do">{link}</p>' if link else "")
        att += (f'<li class="w {a["sev"]}"><label><input type="checkbox"><span class="wt"><span class="sev {a["sev"]}"></span><b>{esc(a["title"])}</b></span></label>'
                f'<p>{esc(a["why"])}</p>{do}</li>')
    out = f'<ol class="ws">{att}</ol>' if att else '<p class="note">Nothing is waiting for you.</p>'
    inh = rep.get("inherited") or []
    if inh:
        out += ('<div class="nt"><h4>Inherited from the Traditional design (nothing was changed)</h4><ul class="plain">'
                + "".join(f'<li><b>{esc(i.get("unit"))}</b>: {esc(i.get("what"))}' + (f' Recommendation: {esc(i["recommendation"])}' if i.get("recommendation") else "") + "</li>" for i in inh) + "</ul></div>")
    nt = rep.get("notTested") or []
    if nt:
        out += '<div class="nt"><h4>Not tested at all</h4><ul class="plain">' + "".join(f"<li>{esc(x)}</li>" for x in nt) + "</ul></div>"
    return out


def block(title, items):
    return f'<h4>{esc(title)}</h4><ul class="plain">{"".join(f"<li>{x}</li>" for x in items)}</ul>' if items else ""


def record_lists(rep):
    """(title, [plain text]) pairs shared by the HTML record and the Markdown sections."""
    unused = [f'{u.get("name")} ({u.get("kind")}): {u.get("why")}' for u in rep.get("unused") or []] or ["none"]
    gone = rep.get("deletedLeftovers") or []
    if gone:
        unused.append("Deleted as converter leftovers (unused, private, not in the Traditional module): " + "; ".join(gone))
    unused.append(rep.get("deleted") or ("No other unit was deleted." if gone else "No unit was deleted."))
    audits = [f'{a.get("call")}: {a.get("scope")}, {a.get("time")}' for a in rep.get("audits") or []]
    audits += [f'wide apply {w.get("apply")} reviewed: {w.get("reason")}' for w in rep.get("wideApplies") or []]
    rr = rep.get("runRecord") or {}
    record = [f"{k}: {rr[k]}" for k in ("target", "baseline", "changeLog", "producersRemoved", "merges") if rr.get(k)]
    if rep.get("merges") and not rr.get("merges"):
        record.append(f'merges spent: {rep["merges"]}')
    return [("Unused units left in place", unused),
            ("Test data left in the app", list(rep.get("testData") or []) or ["none"]),
            ("Decisions taken for you", list(rep.get("decisions") or []) or ["none"]),
            ("Audit effort", audits or ["no Security call was needed"]),
            ("Lookup discipline", [rep["lookup"]] if rep.get("lookup") else ["not stated"]),
            ("Blockers resolved autonomously", [f'{b.get("what")} (from {b.get("source")})' for b in rep.get("blockers") or []] or ["none"]),
            ("Completeness", [rep["completeness"]] if rep.get("completeness") else ["not stated"]),
            ("Fast-path claims", list(rep.get("fastpath") or []) or ["none"]),
            ("Run record", record or ["not stated"])]


def record_html(rep):
    cols = "".join("<div>" + block(t, [esc(x) for x in items]) + "</div>" for t, items in record_lists(rep))
    return f'<details class="rec"><summary>Run record</summary><div class="rg">{cols}</div></details>'


def facts_html(rep, units, metrics):
    c = sum(len(u["changes"]) for u in units)
    fd = sum(1 for u in units for ch in u["changes"] if ch["type"] == "fixed")
    f = [(len(units), "units reviewed"), (c, "changes"), (fd, "defects fixed")]
    t = (metrics or {}).get("total")
    if t:
        f += [(compact(tokens_in(t)), "input tokens"), (compact(t.get("output_tokens")), "output tokens")]
    if metrics:
        f.append((dur(metrics.get("seconds")), "run time"))
    return "".join(f"<div><b>{esc(a)}</b>{esc(b)}</div>" for a, b in f)


def instruction_html(rep):
    items = rep.get("instructionLikeText") or []
    if not items:
        return ""
    return ('<div class="inj"><b>Instruction-like text found in the module or its pages (never obeyed)</b>'
            + "".join(f'<pre>{esc(i.get("unit"))}: {esc(i.get("text"))}</pre>' for i in items) + "</div>")


def build_html(template, rep, units, final, metrics):
    bs = banners(rep, final)
    k = len(rep.get("attention") or [])
    if bs[0][0] in PROBLEM:   # every not-complete banner (a stopped or unsafe run, the security risk, runtime testing declined)
        headline = rep.get("title") or f'{rep["module"]}: conversion report'
    else:
        headline = rep.get("title") or (f'{rep["module"]} is converted. {plural(k, "thing")} deserve{"s" if k == 1 else ""} a look before you ship it.' if k
                                         else f'{rep["module"]} is converted and checked.')
    banner = "".join(f'<span class="banner {c}">{esc(t)}{f"<small>{esc(s)}</small>" if s else ""}</span>' for c, t, s in bs)
    if rep.get("published"):
        banner += f'<p class="mut" style="margin:6px 2px 0">{esc(rep["published"])}</p>'
    slots = {"{{TITLE}}": esc(f'{rep["module"]} conversion report'),
             "{{KICKER}}": esc(f'Traditional to Reactive · {rep.get("date") or date.today().isoformat()} · {rep["module"]} → {rep["reactive"]}'),
             "{{HEADLINE}}": esc(headline),
             "{{ALERT}}": f'<a class="alert" href="#watch">{k} to review</a>' if k else "",
             "<!--t2r:banners-->": banner, "<!--t2r:facts-->": facts_html(rep, units, metrics),
             "<!--t2r:instruction-text-->": instruction_html(rep), "<!--t2r:verified-->": verified_html(rep, final),
             "<!--t2r:changes-->": changes_html(units), "<!--t2r:tokens-->": tokens_html(metrics),
             "<!--t2r:watch-->": watch_html(rep, units), "<!--t2r:record-->": record_html(rep)}
    for key, val in slots.items():
        if key not in template:
            raise ValueError(f"the template has no {key} slot")
        template = template.replace(key, val)
    return template


# ------------------------------------------------------------------ Markdown
def fence(s, info=""):
    """s as a fenced code block: the fence is one backtick longer than the longest run of backticks in s (at least three), so no
    line of s can close it (module text inside it cannot break out into the Markdown a model reads)."""
    s = "" if s is None else str(s)
    tick = "`" * max(3, 1 + max((len(r) for r in re.findall(r"`+", s)), default=0))
    return f"{tick}{info}\n{s}\n{tick}"


def code(s, block=False):
    """Inline code for one line with no backtick, else (or with block) a fenced block on the lines after."""
    s = "" if s is None else str(s)
    return "\n" + fence(s, "text") if (block or "\n" in s or "`" in s) else f"`{s}`"


def build_md(rep, units, final, metrics, metrics_md):
    bs = banners(rep, final)
    problem = bs[0][0] in PROBLEM
    o = []
    if problem:
        o += [f"**{t}**" + (f" {s}" if s else "") for c, t, s in bs] + [""]
    o += [f'# {rep["module"]} converted to {rep["reactive"]}', ""]
    if not problem:
        o += [f"**{bs[0][1]}**", ""]
    if rep.get("published"):
        o += [rep["published"], ""]
    o += [f'Report date {rep.get("date") or date.today().isoformat()}. Units reviewed: {len(units)}; changes: {sum(len(u["changes"]) for u in units)}.', ""]
    ij = rep.get("instructionLikeText") or []
    if ij:
        o += ["## Instruction-like text found in the module or its pages (never obeyed)", ""]
        for i in ij:
            o += [f'- {i.get("unit")}:' + code(i.get("text"), block=True).replace("\n", "\n  ")]
        o += [""]
    # security
    o += ["## Security sign-off", ""]
    if final is None:
        o += ["UNRESOLVED SECURITY RISK: `t2r_tools final-audit` never ran.", ""]
    else:
        o += [fence(json.dumps(final.get("output") or {}, indent=2)), f'exit code {final.get("exitCode")}', ""]
    o += [f"- {c}" for c in rep.get("securityChecks") or []] + ([""] if rep.get("securityChecks") else [])
    o += ["## What was verified", ""]
    for v in rep.get("verified") or []:
        o += [f'- **{v["title"]}** [{LEVEL_LABEL[v["level"]]}]' + (f': {v["big"]}' if v.get("big") else ""),
              *([f'  - {v["detail"]}'] if v.get("detail") else []), *([f'  - {v["evidence"]}'] if v.get("evidence") else [])]
    o += ["", "## What changed, unit by unit", ""]
    last = None
    for u in units:
        if u["kind"] != last:
            o += [f'### {kind_heading(u["kind"])}', ""]
            last = u["kind"]
        o += [f'#### {u["name"]} ({STATUS_LABEL[u["status"]]})' + (f', {u["flow"]} flow' if u.get("flow") else ""), ""]
        if u.get("summary"):
            o += [u["summary"], ""]
        if u["verified"]:
            o += ["Checked:"] + [f'- [{LEVEL_LABEL[v["level"]]}] {v["text"]}' for v in u["verified"]] + [""]
        if u["changes"]:
            o += ["Changes:"]
            for c in u["changes"]:
                o += [f'- **{TYPE_LABEL[c["type"]]}**: {c["title"]}' + (f' (found by {c["found"]})' if c.get("found") else "")]
                if c.get("before"):
                    o += [f'  - before: {code(c["before"])}'.replace("\n", "\n  ")]
                if c.get("after"):
                    o += [f'  - after: {code(c["after"])}'.replace("\n", "\n  ")]
                if c.get("note"):
                    o += [f'  - note: {c["note"]}']
            o += [""]
        else:
            o += ["No change.", ""]
    # time and tokens
    t = (metrics or {}).get("total")
    if metrics_md:
        lines = metrics_md.rstrip("\n").split("\n")
        head, rest = lines[0], lines[1:]
        if not head.lower().lstrip("# ").startswith("time and tokens"):
            head, rest = "## Time and tokens", lines
        o += [head, ""]
        if t:
            o += ["### Overall tokens", "", "| Input (all) | of which fresh | cache write | cache read | Output | All tokens |", "|---|---|---|---|---|---|",
                  f'| {full(tokens_in(t))} | {full(t.get("input_tokens"))} | {full(t.get("cache_creation_input_tokens"))} | {full(t.get("cache_read_input_tokens"))} | '
                  f'{full(t.get("output_tokens"))} | {full(t.get("all_tokens"))} |', ""]
        o += rest + [""]
    else:
        o += ["## Time and tokens", "", "no decision log: the hooks of the skill were not active for this run, so time and tokens were not measured.", ""]
    # needs attention
    o += ["## Needs manual attention", ""]
    for a in rep.get("attention") or []:
        u = unit_ref(units, a.get("unit"))
        o += [f'- [{a["sev"]}] **{a["title"]}**' + (f' ({u["kind"]} {u["name"]})' if u else ""), f'  - why: {a["why"]}'] + ([f'  - do: {a["do"]}'] if a.get("do") else [])
    if not rep.get("attention"):
        o += ["Nothing is waiting for you."]
    o += [""]
    if rep.get("inherited"):
        o += ["### Inherited from the Traditional design (nothing was changed)", ""]
        o += [f'- {i.get("unit")}: {i.get("what")}' + (f' Recommendation: {i["recommendation"]}' if i.get("recommendation") else "") for i in rep["inherited"]] + [""]
    if rep.get("notTested"):
        o += ["### Not tested at all", ""] + [f"- {x}" for x in rep["notTested"]] + [""]
    for title, items in record_lists(rep):
        o += [f"## {title}", ""] + [f"- {x}" for x in items] + [""]
    return "\n".join(o)


# ------------------------------------------------------------------ entry
def render(run):
    run = Path(run)
    rep = read_json(run / "report.json")
    if rep is None:
        return None, [f"cannot read {run / 'report.json'} (missing, not JSON, or not a JSON object with fields)"]
    try:
        problems = validate(rep)
    except (TypeError, AttributeError, KeyError, ValueError) as e:   # a shape validate does not know yet: a problem, not a traceback
        problems = [f"report.json has a field of the wrong shape ({type(e).__name__}: {e})"]
    if not problems:   # the shapes are right: now what the run's own records contradict
        problems = validate_run(rep, run)
    if problems:
        return None, problems
    try:
        units = prepare(rep)
    except (TypeError, AttributeError, KeyError, ValueError) as e:
        return None, [f"report.json units: a field of the wrong shape ({type(e).__name__}: {e})"]
    try:   # what the gen-leftovers applies deleted, from the run's own records (never typed by the manager)
        import converter_leftovers
        rep["deletedLeftovers"] = converter_leftovers.deleted(run)
    except Exception:
        rep["deletedLeftovers"] = []
    final = clean_final(read_json(run / "final-audit.json"))
    metrics = clean_metrics(read_json(run / "metrics.json"))
    import run_metrics   # the Time and tokens text, from metrics.json (run_metrics --save keeps no metrics.md)
    metrics_md = run_metrics.saved_markdown(run)
    if not rep.get("decisions"):   # every `unattended:` line of the change log, in order: the tool reads them, the manager does not copy them
        try:
            import run_docs
            rep["decisions"] = [x for t, x in run_docs.tagged(run) if t == "unattended"]
        except Exception:
            pass
    try:
        template = TEMPLATE.read_text(encoding="utf-8")
    except OSError as e:
        return None, [f"template: {e}"]
    try:
        page = build_html(template, rep, units, final, metrics)
        md = build_md(rep, units, final, metrics, metrics_md)
    except ValueError as e:
        if "slot" in str(e):
            return None, [f"template: {e}"]
        return None, [f"cannot build the report from report.json, final-audit.json or metrics.json (ValueError: {e})"]
    except (TypeError, AttributeError, KeyError) as e:
        return None, [f"cannot build the report: report.json, final-audit.json or metrics.json has a field of the wrong shape "
                      f"({type(e).__name__}: {e})"]
    (run / "report.html").write_text(page, encoding="utf-8")
    (run / "report.md").write_text(md + "\n", encoding="utf-8")
    return {"html": str(run / "report.html"), "md": str(run / "report.md"), "units": len(units),
            "changes": sum(len(u["changes"]) for u in units), "attention": len(rep.get("attention") or []),
            "finalAudit": None if final is None else final.get("exitCode"), "metrics": metrics is not None}, []
