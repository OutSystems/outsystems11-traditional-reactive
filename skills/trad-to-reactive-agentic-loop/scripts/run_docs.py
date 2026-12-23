#!/usr/bin/env python3
"""The run's documents, <run>/migration/: eight Markdown files generated from the run folder, never typed by the manager.

  plan.md             the order modules are converted in, why, and what each producer must supply (producer contracts)
  decisions.md        every judgment call the run logged, with its reason
  screens.md          per screen: what changed and what needs the user
  security-review.md  what the run changed for security, and the behaviour it removed for security
  HANDOFF.md          the decisions only the customer can take
  parity-report.md    the runtime results per pass, for the Reactive app and against the Traditional app
  summary.md          counts and limits: merges, applies, publishes, errors, findings, time and tokens
  log.md              progress: the run's events in time order

write_docs(run) writes all eight every time, with a sentence saying so when a part has nothing in it. It runs from `render-report`,
from every `run_control reset-run` and `end-run` (also refused ones and stopped runs) and from `t2r_tools write-docs`. It reads, in the
run folder: module.json, changelog.md (the tagged lines SKILL.md defines), report.json when the manager wrote it, ledger.json,
merges.log, publishes.log, the state/ counters, validation*.json, missing-refs.json, security-<N>.json, final-audit.json,
runtime-check.json, runtime/pass-<k>.json (save_runtime_pass, from check-runtime), metrics.json, milestones.jsonl and
decision-log.jsonl; for the plan also the other modules' run folders under t2r-runs/. It never fails the command that calls it.

save_runtime_pass(run, ...) keeps a compact copy of one runtime pass (per screen: the behaviours that passed, failed or were skipped;
and, when the pass captured the Traditional app beside it, the visual differences per screen) in <run>/runtime/pass-<k>.json: the
pass's own results.json and visual-diff.json live in the scratch folder, which the run deletes at the end.
"""
import json, re, sys, time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_paths  # noqa: E402

DOCS = ("plan.md", "decisions.md", "screens.md", "security-review.md", "HANDOFF.md", "parity-report.md", "summary.md", "log.md")
TAG = re.compile(r"^[-*\s]*([a-z][a-z -]{1,24}?):\s*(.*)$", re.I)
JUDGMENT = ("unattended", "contested", "user-accepted", "user-reported", "reconciled", "needs-user", "check-bug")


# ------------------------------------------------------------------ reading
def _json(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _obj(p):
    v = _json(p)
    return v if isinstance(v, dict) else {}


def _lines(p):
    try:
        return [l for l in Path(p).read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    except OSError:
        return []


def _jsonl(p):
    out = []
    for l in _lines(p):
        try:
            v = json.loads(l)
        except ValueError:
            continue
        if isinstance(v, dict):
            out.append(v)
    return out


def tagged(run):
    """[(tag, text)] for every tagged change-log line, in order (tag lower-case)."""
    out = []
    for l in _lines(Path(run) / "changelog.md"):
        m = TAG.match(l)
        if m:
            out.append((m.group(1).strip().lower(), m.group(2).strip()))
    return out


def _iso(t):
    try:
        return datetime.fromtimestamp(float(t), timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
    except (TypeError, ValueError, OSError):
        return str(t)


def _dur(s):
    s = int(s or 0)
    h, m = divmod(s // 60, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m {s % 60:02d}s"


def _num(n):
    return f"{n:,}".replace(",", " ") if isinstance(n, int) else str(n)


def _names(text, names):
    """The names of `names` that `text` mentions as a whole word."""
    return [n for n in names if re.search(r"(?<![\w])" + re.escape(n) + r"(?![\w])", text)]


class Ctx:
    """What every document reads, loaded once."""

    def __init__(self, run):
        self.run = Path(run)
        self.module = _obj(self.run / "module.json")
        self.name = self.module.get("name") or "(module not named)"
        self.report = _obj(self.run / "report.json")
        self.tags = tagged(self.run)
        self.state = run_paths.state_dir(self.run)
        scr = _json(self.run / "screens.json")
        self.screens = [s for s in scr if isinstance(s, str)] if isinstance(scr, list) else []
        for u in self.report.get("units") or []:
            if isinstance(u, dict) and u.get("kind") == "Screen" and isinstance(u.get("name"), str) and u["name"] not in self.screens:
                self.screens.append(u["name"])
        self.passes = sorted((self.run / "runtime").glob("pass-*.json"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
        self.passes = [v for v in (_obj(p) for p in self.passes) if v]
        for s in (self.passes[-1].get("screens") or []) if self.passes else []:   # a screen the runtime pass covered is a screen too
            if isinstance(s, dict) and isinstance(s.get("name"), str) and s["name"] not in self.screens:
                self.screens.append(s["name"])
        # the run changed the module: an apply that saved a snapshot, or a merge (a run with neither has nothing to sign off)
        self.changed = any((self.run / "applies").glob("*.json")) if (self.run / "applies").is_dir() else False
        self.changed = self.changed or bool(_lines(self.run / "merges.log"))

    def lines_of(self, *tags):
        return [(t, x) for t, x in self.tags if t in tags]


def _status(run):
    try:
        import t2r_extra
        return t2r_extra.status_data(run)
    except Exception:
        return {}


def header(ctx, title, purpose):
    return [f"# {title}: {ctx.name}", "",
            f"_{purpose} Generated from the run folder at {time.strftime('%Y-%m-%d %H:%M:%SZ', time.gmtime())}; do not edit (the next "
            "`reset-run`, `end-run` or `render-report` writes it again)._", ""]


def bullets(items, empty):
    items = [i for i in items if i]
    return [f"- {i}" for i in items] if items else [empty]


# ------------------------------------------------------------------ plan.md
def doc_plan(ctx):
    out = header(ctx, "Plan", "The order the modules are converted in, the reasons, and what each producer must supply.")
    try:
        import t2r_extra
        plan, done, back = t2r_extra.plan_of(ctx.run)
        plan_lines = [x for t, x in ctx.tags if t == "plan"]
        status = t2r_extra.plan_status_data(run_paths.project_of(ctx.run)) if plan else {}
    except Exception:
        plan, done, back, plan_lines, status = [], [], [], [], {}
    out += ["## Order", ""]
    if plan:
        pub = {p.get("traditional", "").lower(): p for p in status.get("published") or []}
        for i, m in enumerate(plan, 1):
            p = pub.get(m.lower())
            st = (f"published as {p['reactive']} (key {p.get('key') or 'not recorded'})" if p else
                  "converted in this run" if m.lower() in {d.lower() for d in done} else "not converted yet")
            out.append(f"{i}. {m}: {st}")
        last = plan_lines[-1] if plan_lines else ""
        req = re.search(r"\(requested:\s*([^;)]*)", last)
        dec = re.search(r"decided:\s*([^;)]*)", last)
        out += ["", f"Requested by the user: {req.group(1).strip() if req else 'not recorded'}. Decided: "
                    f"{dec.group(1).strip() if dec else 'not recorded'}."]
        if back:
            out.append(f"This module was taken back after its producers were published, to bind: {', '.join(back)}.")
    else:
        out.append(f"No producer plan: this run converted {ctx.module.get('name') or 'the module'} on its own (SKILL.md § 1 step 2a did not "
                   "convert a producer first).")
    out += ["", "## Reasons", ""]
    why = []
    folders = [ctx.run]
    if plan:   # the order was decided in the first module's run: read every run (and archived run) of the same plan
        proj = run_paths.project_of(ctx.run)
        same = {m.lower() for m in plan}
        folders = [r for r in run_paths.all_archives(proj) + run_paths.all_runs(proj)   # earlier runs first
                   if {m.lower() for m in t2r_extra.plan_of(r)[0]} == same] or [ctx.run]
    for r in folders:
        name = _obj(Path(r) / "module.json").get("name") or Path(r).parent.name
        for t, x in tagged(r):
            line = (f"{name}: " if plan else "") + x
            if t == "unattended" and re.search(r"producer|plan|cycle|order|convert", x, re.I) and line not in why:
                why.append(line)
    out += bullets(why, "No reason was logged for the order (a module converted on its own needs none).")
    out += ["", "## Producer contracts", "",
            "What this module takes from each producer, and where each stands: bound to the producer's Reactive module, waiting for a "
            "module the plan converts later, or held by a stand-in.", ""]
    refs = _obj(ctx.run / "missing-refs.json")
    rows = []
    for w in refs.get("waitingForPlan") or []:
        if isinstance(w, dict):
            rows.append(f"{w.get('producer')}: waits for the plan; elements {', '.join(map(str, w.get('elements') or [])) or 'none listed'}"
                        + (f"; stand-ins {', '.join(map(str, w.get('standIns') or []))}" if w.get("standIns") else "")
                        + (f"; callers {', '.join(map(str, w.get('callers') or []))}" if w.get("callers") else ""))
    for key, what in (("refs", "a reference to add would supply"), ("noEquivalent", "no Reactive equivalent found")):
        for r in refs.get(key) or []:
            if isinstance(r, dict):
                rows.append(f"{r.get('producer')}: {what}: {', '.join(map(str, r.get('elements') or [])) or 'none listed'}"
                            + (f"; stand-ins {', '.join(map(str, r.get('standIns') or []))}" if r.get("standIns") else ""))
    for u in refs.get("unknownProducer") or []:
        if isinstance(u, dict):
            rows.append(f"producer not found for the {u.get('kind', 'action')} {u.get('element')}, called from {', '.join(u.get('calledFrom') or [])}")
    if refs.get("confirmedMissing"):
        rows.append(f"confirmed missing in the producer: {', '.join(map(str, refs['confirmedMissing'][:30]))}")
    rows += [f"added: {x}" for t, x in ctx.tags if t == "dependency"]
    added = [e for e in _jsonl(ctx.run / "decision-log.jsonl") if str(e.get("tool", "")).endswith("addDependency") and not e.get("failed")]
    if added:
        rows.append(f"{len(added)} addDependency call(s) in the decision log, the last at {e_ts(added[-1])}")
    out += bullets(rows, "No producer element was recorded: the module needed nothing from another module, or `missing-refs` never ran.")
    for w in status.get("waiting") or []:
        if w.get("module") == ctx.module.get("name"):
            out.append(f"- still waiting for {w.get('producer')}: {', '.join(w.get('standIns') or [])}")
    return out


def e_ts(e):
    return e.get("ts") or _iso(e.get("t"))


# ------------------------------------------------------------------ decisions.md
def doc_decisions(ctx):
    out = header(ctx, "Decisions", "Every judgment call the run logged, in order, with its reason.")
    labels = {"unattended": "Taken for you", "contested": "Finding contested", "user-accepted": "Accepted by the user",
              "user-reported": "Reported by the user", "reconciled": "Reconciled", "needs-user": "Left to you",
              "check-bug": "Confirmed by screenshot (the check was wrong)"}
    rows = [f"**{labels[t]}**: {x}" for t, x in ctx.tags if t in JUDGMENT]
    rows += [f"**Plan**: {x}" for t, x in ctx.tags if t == "plan" and re.match(r"convert\s.+\(requested\b", x, re.I)][-1:]
    rows += [f"**Fast path claimed**: {x}" for x in ctx.report.get("fastpath") or [] if isinstance(x, str)]
    if ctx.module.get("openAccepted"):
        oa = ctx.module["openAccepted"]
        rows.append(f"**Ended with open keys**: {', '.join(oa.get('keys') or [])} ({oa.get('reason')})")
    if ctx.module.get("reportCheckSkipped"):
        rows.append(f"**Report check skipped at end-run**: {ctx.module['reportCheckSkipped'].get('reason')}")
    return out + bullets(rows, "No judgment call was logged in this run.")


# ------------------------------------------------------------------ screens.md
def _runtime_by_screen(ctx):
    """{screen: (passed, failed, skipped, visual flags)} from the newest runtime pass."""
    if not ctx.passes:
        return {}
    last = ctx.passes[-1]
    res = {s.get("name"): [len(s.get("passed") or []), list(s.get("failed") or []), len(s.get("skipped") or []), None]
           for s in last.get("screens") or [] if isinstance(s, dict)}
    for v in (last.get("visual") or {}).get("screens") or []:
        if isinstance(v, dict):
            res.setdefault(v.get("name"), [0, [], 0, None])[3] = v.get("flags")
    return res


def doc_screens(ctx):
    out = header(ctx, "Screens", "Per screen: what changed, and what needs you.")
    if not ctx.screens:
        return out + ["No screen was listed for this run (screens.json is missing or empty)."]
    units = {u.get("name"): u for u in ctx.report.get("units") or [] if isinstance(u, dict) and u.get("kind") == "Screen"}
    attention = [a for a in ctx.report.get("attention") or [] if isinstance(a, dict)]
    rt = _runtime_by_screen(ctx)
    try:   # a check-bug a later pass judged a defect is no longer confirmed: it shows as a failure again (merge_gate, the same rule)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import merge_gate
        reopened = merge_gate.reopened_check_bugs(ctx.run)
    except Exception:
        reopened = set()
    lines_by = {}
    for t, x in ctx.tags:
        if t in ("fixed", "left", "needs-user", "rewired", "gap", "security-removed", "contested", "user-reported", "parity", "check-bug"):
            for n in _names(x, ctx.screens):
                lines_by.setdefault(n, []).append((t, x))
    quiet = []
    for s in ctx.screens:
        u = units.get(s, {})
        if not (u.get("changes") or u.get("summary") or lines_by.get(s) or rt.get(s)
                or any(a.get("unit") == s for a in attention)) and u.get("status") in (None, "ok"):
            quiet.append(s)
            continue
        out += [f"## {s}" + (f" ({u.get('status')})" if u.get("status") else ""), ""]
        if u.get("summary"):
            out += [u["summary"], ""]
        changed = [f"{c.get('type', 'changed')}: {c.get('title')}" + (f" ({c.get('note')})" if c.get("note") else "")
                   for c in u.get("changes") or [] if isinstance(c, dict)]
        changed += [x for t, x in lines_by.get(s, []) if t in ("fixed", "rewired", "security-removed")]
        out += ["What changed:", *bullets(changed, "- nothing recorded for this screen"), ""]
        needs = [f"[{a.get('sev', '?')}] {a.get('title')}: {a.get('do') or a.get('why') or ''}".rstrip(": ")
                 for a in attention if a.get("unit") == s]
        needs += [x for t, x in lines_by.get(s, []) if t in ("left", "needs-user", "gap")]
        confirmed = [x for t, x in lines_by.get(s, []) if t == "check-bug"
                     and re.split(r"\s+(?:\u2014|-{1,2})\s+", x, maxsplit=1)[0].strip().lower() not in reopened]
        if confirmed:
            out += ["Confirmed by screenshot (the check asserted the wrong thing; the behaviour works):", *bullets(confirmed, ""), ""]
        r = rt.get(s)
        if r:
            ok = {re.split(r"\s+(?:\u2014|-{1,2})\s+", x, maxsplit=1)[0].strip().lower() for x in confirmed}
            failed = [n for n in r[1] if str(n).lower() not in ok]
            if failed:
                needs.append(f"runtime: {len(failed)} behaviour(s) failed in the last pass: {', '.join(failed[:6])}")
            if r[3]:
                needs.append(f"looks different from the Traditional screen: {r[3]} visual difference(s) in the last pass (parity-report.md)")
            out.append(f"Runtime, last pass: {r[0]} passed, {len(r[1])} failed, {r[2]} skipped.")
        elif ctx.passes:
            out.append("Runtime, last pass: no behaviour covered this screen.")
        else:
            out.append("Runtime: not tested.")
        out += ["", "What needs you:", *bullets(needs, "- nothing"), ""]
    if quiet:
        out += ["## Unchanged screens", "", "Nothing changed on these screens, nothing about them needs you, and "
                + ("the last runtime pass did not cover them" if ctx.passes else "no runtime pass ran") + ": " + ", ".join(quiet) + "."]
    return out


# ------------------------------------------------------------------ security-review.md
def _security_returns(run):
    rets = []
    for p in Path(run).glob("security-*.json"):
        m = re.fullmatch(r"security-(\d+)\.json", p.name)
        if m:
            rets.append((int(m.group(1)), _obj(p)))
    return [r for _, r in sorted(rets, key=lambda x: x[0])]


def doc_security(ctx):
    out = header(ctx, "Security review", "What the run changed for security, and the behaviour it removed for security.")
    fa = _obj(ctx.run / "final-audit.json")
    o = fa.get("output") if isinstance(fa.get("output"), dict) else {}
    if fa:
        out += ["## Sign-off", "", f"`final-audit`: pass {str(bool(o.get('pass'))).lower()}, exit code {fa.get('exitCode')}"
                + (f" ({o.get('mode')})" if o.get("mode") else "") + "."]
        out += [f"- {r}" for r in o.get("reasons") or []]
    elif ctx.changed:
        out += ["## Sign-off", "", "**UNRESOLVED SECURITY RISK**: `t2r_tools final-audit` never ran for this run, so no end-of-run check "
                "covers its changes."]
    else:
        out += ["## Sign-off", "", "No change was made to the module in this run, so there is nothing to sign off."]
    rets = _security_returns(ctx.run)
    key = lambda f: (str(f.get("unit")), str(f.get("defect"))[:80])
    sec = lambda r: [f for f in r.get("findings") or [] if isinstance(f, dict) and f.get("severity") == "security"]
    latest = {key(f) for f in sec(rets[-1])} if rets else set()
    seen, fixed = set(), []
    for r in rets:
        for f in sec(r):
            k = key(f)
            if k not in seen and k not in latest:
                fixed.append(f"{f.get('unit')}: {f.get('defect')}" + (f" (fix: {(f.get('proposedEdit') or {}).get('description')})"
                                                                     if (f.get("proposedEdit") or {}).get("description") else ""))
            seen.add(k)
    changes = [f"{u.get('name')}: {c.get('type')} {c.get('title')}" + (f" ({c.get('note')})" if c.get("note") else "")
               for u in ctx.report.get("units") or [] if isinstance(u, dict)
               for c in u.get("changes") or [] if isinstance(c, dict) and "security" in str(c.get("found", "")).lower()]
    out += ["", "## Changes made for security", ""]
    out += bullets(changes + fixed, "No change was made for a security reason.")
    out += ["", "## Behaviour removed for security", "",
            "What the Traditional module did that the Reactive module no longer does, because doing it in the browser would expose data or "
            "trust the client.", ""]
    removed = [x for t, x in ctx.tags if t == "security-removed"]
    removed += [f"{u.get('name')}: {c.get('title')}" + (f" ({c.get('note')})" if c.get("note") else "")
                for u in ctx.report.get("units") or [] if isinstance(u, dict)
                for c in u.get("changes") or [] if isinstance(c, dict) and c.get("type") == "removed" and "security" in str(c.get("found", "")).lower()]
    out += bullets(removed, "No behaviour was removed for security.")
    out += ["", "## Still open", ""]
    out += bullets([f"{f.get('unit')}: {f.get('defect')}" for f in (sec(rets[-1]) if rets else [])],
                   "No open security finding in the newest Security return." if rets else "No Security audit ran in this run.")
    out += ["", "## Inherited from the Traditional design (nothing was changed)", ""]
    inh = [f"{i.get('unit')}: {i.get('what')}" + (f" (recommendation: {i.get('recommendation')})" if i.get("recommendation") else "")
           for i in ctx.report.get("inherited") or [] if isinstance(i, dict)] or [x for t, x in ctx.tags if t in ("hardening", "inherited")]
    out += bullets(inh, "None recorded.")
    rc = _obj(ctx.run / "runtime-check.json")
    keys = rc.get("sensitiveKeys") or []
    out += ["", "## Data the running app sent to the browser", ""]
    out.append(f"Sensitive keys seen in the last checked runtime pass: {', '.join(str(k.get('key', k)) if isinstance(k, dict) else str(k) for k in keys)}."
               if keys else ("No sensitive key reached the browser in the last checked runtime pass." if rc else "Not checked: no runtime pass was checked."))
    return out


# ------------------------------------------------------------------ HANDOFF.md
def doc_handoff(ctx):
    out = header(ctx, "Handoff", "The decisions only you can take. Everything else the run did or decided is in decisions.md.")
    items = []
    if ctx.changed and not (_obj(ctx.run / "final-audit.json").get("output") or {}).get("pass"):
        items.append("**Security**: no passing end-of-run security check covers this build (security-review.md). Decide whether to publish it.")
    items += [f"**Needs you**: {x}" for t, x in ctx.tags if t == "needs-user"]
    items += [f"**Missing asset**: {x}" for t, x in ctx.tags if t == "missing asset"]
    for a in ctx.report.get("attention") or []:
        if isinstance(a, dict):
            items.append(f"**[{a.get('sev', '?')}] {a.get('title')}**" + (f" ({a.get('unit')})" if a.get("unit") else "")
                         + (f": {a.get('do')}" if a.get("do") else "") + (f" Why: {a.get('why')}" if a.get("why") else ""))
    for i in ctx.report.get("inherited") or []:
        if isinstance(i, dict):
            items.append(f"**Hardening you may choose**: {i.get('unit')}: {i.get('what')}"
                         + (f" ({i.get('recommendation')})" if i.get("recommendation") else ""))
    for u in ctx.report.get("unused") or []:
        if isinstance(u, dict):
            items.append(f"**Unused unit kept**: {u.get('kind')} {u.get('name')} ({u.get('why')}). Only you can approve deleting it.")
    items += [f"**Test data left in the app**: {x}" for x in ctx.report.get("testData") or [] if isinstance(x, str)]
    oa = ctx.module.get("openAccepted")
    if isinstance(oa, dict) and oa.get("keys"):
        items.append(f"**Open defects at the end**: {', '.join(oa['keys'])} ({oa.get('reason')}). A follow-up request can fix them.")
    refs = _obj(ctx.run / "missing-refs.json")
    for r in refs.get("refs") or []:   # the references the run could not add: their stand-ins stay in ToBeFixed until they are added
        if isinstance(r, dict):
            items.append(f"**Reference to add**: {r.get('producer')} ({', '.join(map(str, r.get('elements') or []))}), in Manage Dependencies. "
                         f"Until it is added, {', '.join(map(str, r.get('standIns') or [])) or 'the stand-ins'} stay in the ToBeFixed flow; "
                         "a follow-up request then binds them.")
    for r in refs.get("noEquivalent") or []:
        if isinstance(r, dict):
            items.append(f"**No Reactive equivalent found**: {r.get('producer')} ({', '.join(map(str, r.get('elements') or []))}): "
                         f"{', '.join(map(str, r.get('standIns') or [])) or 'the stand-ins'} stay in the ToBeFixed flow. Install or build a "
                         "Reactive version (a Forge component, a connector, your own block), or decide they can go.")
    for u in refs.get("unknownProducer") or []:
        if isinstance(u, dict):
            items.append(f"**Unknown producer**: the {u.get('kind', 'action')} {u.get('element')} (called from "
                         f"{', '.join(u.get('calledFrom') or [])}) comes from a module the run could not find. Add its reference or say "
                         "what replaces it.")
    if refs.get("confirmedMissing"):
        items.append(f"**Missing in the producer**: {', '.join(map(str, refs['confirmedMissing'][:30]))} do not exist in the referenced "
                     "modules; the calls stay as they are until you say what replaces them.")
    items += [f"**Reference not added (permission)**: {x}" for t, x in ctx.tags if t == "dependency" and "not added" in x]
    for w in refs.get("waitingForPlan") or []:
        if isinstance(w, dict):
            items.append(f"**Waits for {w.get('producer')}**: stand-ins {', '.join(map(str, w.get('standIns') or [])) or '(actions)'} are bound "
                         "once that module is converted; if the plan did not take this module back (plan.md), ask for a follow-up on it.")
    if ctx.report.get("verdict") in ("not-complete", "unsafe") and ctx.report.get("headline"):
        items.insert(0, f"**The run did not finish**: {ctx.report['headline']}")
    return out + bullets(items, "Nothing to hand off: no decision in this run needs you.")


# ------------------------------------------------------------------ parity-report.md
def doc_parity(ctx):
    out = header(ctx, "Parity report", "The runtime results of every checked pass: the Reactive app, and the Reactive app against the Traditional one.")
    tgt = _obj(ctx.run / "runtime-target.json")
    mode = _obj(ctx.run / "tester-data.json").get("mode")
    out += [f"- Reactive app: {tgt.get('url') or 'not recorded'}", f"- Traditional app: {tgt.get('traditionalUrl') or 'not recorded'}",
            f"- Data mode: {mode or 'not recorded'}", ""]
    if not ctx.passes:
        why = ("the user declined runtime testing" if mode == "none" or ctx.report.get("runtimeDeclined") else
               "no runtime pass was checked with `t2r_tools check-runtime`")
        return out + [f"Not tested: {why}."]
    for i, p in enumerate(ctx.passes, 1):
        out += [f"## Pass {i} ({p.get('at', '')}): {p.get('verdict')}", ""]
        if p.get("reason"):
            out += [f"Blocked: {p['reason']}", ""]
        out += ["### Reactive app", "", "| Screen | Passed | Failed | Skipped |", "|---|---|---|---|"]
        for s in p.get("screens") or []:
            if isinstance(s, dict):
                out.append(f"| {s.get('name')} | {len(s.get('passed') or [])} | {len(s.get('failed') or [])}"
                           + (f" ({', '.join(s.get('failed')[:4])})" if s.get("failed") else "") + f" | {len(s.get('skipped') or [])} |")
        o = p.get("other") or {}
        if o.get("passed") or o.get("failed"):
            out.append(f"| (no screen) | {len(o.get('passed') or [])} | {len(o.get('failed') or [])} | |")
        out += ["", f"Console errors: {p.get('consoleErrors', 0)}. Sensitive keys: {', '.join(p.get('sensitiveKeys') or []) or 'none'}.", ""]
        v = p.get("visual")
        out += ["### Against the Traditional app", ""]
        if not v:
            out += ["Not compared in this pass (no paired Traditional capture).", ""]
        elif v.get("blocked"):
            out += [f"Not compared: {v['blocked']}", ""]
        else:
            out += ["| Screen | Differences | By kind | Capture errors |", "|---|---|---|---|"]
            for s in v.get("screens") or []:
                kinds = ", ".join(f"{k} {n}" for k, n in sorted((s.get("byKind") or {}).items()))
                out.append(f"| {s.get('name')} | {s.get('flags', 0)} | {kinds or '-'} | {s.get('errors', 0)} |")
            out.append("")
        for n in p.get("notes") or []:
            out.append(f"- {n}")
        out.append("")
    return out


# ------------------------------------------------------------------ summary.md
def doc_summary(ctx):
    out = header(ctx, "Summary", "Counts and limits, as the run folder records them now.")
    st = _status(ctx.run)
    rows = [("Module", f"{ctx.name} (key {ctx.module.get('key') or 'not recorded'})"),
            ("Run", f"{st.get('runState', 'unknown')}, started {ctx.module.get('startedAt') or '?'}"
             + (f", ended {ctx.module['endedAt']}" if ctx.module.get("endedAt") else "")),
            ("Verdict", ctx.report.get("verdict") or "no report yet")]
    try:
        import merge_gate as gate
        segs = len(_lines(ctx.state / gate.SEGMENTS))
        rows += [("Merges", f"{st.get('mergesSpent', '?')} spent, {st.get('mergesLeft', '?')} left in this segment "
                  f"(cap {gate.MAX_MERGES} per segment, {gate.LIFETIME_MERGES} per module; {segs} follow-up segment(s))")]
        stops = _lines(ctx.state / "stops.log")
        if stops:
            rows.append(("Gate stops", f"{len(stops)} (the merge gate refused a merge for a loop bound)"))
    except Exception:
        rows.append(("Merges", f"{st.get('mergesSpent', '?')} spent, {st.get('mergesLeft', '?')} left"))
    merges = _lines(ctx.run / "merges.log")
    pubs = _lines(ctx.run / "publishes.log")
    rows += [("Applies saved", str(st.get("applies", 0))),
             ("Merge calls", f"{len(merges)} ({sum('merged=true' in m for m in merges)} merged)"),
             ("Publishes", f"{len(pubs)} ({sum('ok=true' in p for p in pubs)} succeeded)")]
    for label, (n0, inherited, new) in _validation_counts(ctx.run).items():
        rows.append((label, f"{n0} at the start (the converter's output)" + (
            f"; at the last read {inherited + new}: {inherited} inherited (there at the start), {new} new" if inherited is not None else "")))
    rows += [("Open defect keys", ", ".join(st.get("openLedgerKeys") or []) or "none"),
             ("Analyst returns", ", ".join(f"{k} {n}" for k, n in sorted((st.get("analystReturns") or {}).items())) or "none"),
             ("Security audits", str(len(_security_returns(ctx.run)))),
             ("Runtime passes checked", f"{len(ctx.passes)}" + (f", last: {ctx.passes[-1].get('verdict')}" if ctx.passes else "")),
             ("Judgment calls", str(len([1 for t, _ in ctx.tags if t in JUDGMENT])))]
    m = _obj(ctx.run / "metrics.json")
    tot = m.get("total") if isinstance(m.get("total"), dict) else {}
    if m:
        rows.append(("Time and tokens", f"{_dur(m.get('seconds'))} wall clock, {_num(tot.get('all_tokens'))} tokens "
                     f"({_num(tot.get('output_tokens'))} output) at the last `run_metrics --save`"))
    else:
        rows.append(("Time and tokens", "not measured yet (`run_metrics --save` has not run)"))
    out += ["| | |", "|---|---|", *[f"| {k} | {v} |" for k, v in rows], ""]
    if st.get("next"):
        out += [f"Next: {st['next']}" + (f": `{st['nextCommand']}`" if st.get("nextCommand") else "")]
    return out


def _messages(v):
    """The validation messages of a saved validation (a list, {"errors", "warnings"} or {"validationMessages"})."""
    if isinstance(v, dict):
        v = v["validationMessages"] if isinstance(v.get("validationMessages"), list) else list(v.get("errors") or []) + list(v.get("warnings") or [])
    return [m for m in v if isinstance(m, dict)] if isinstance(v, list) else None


def _validation_counts(run):
    """{"Errors" / "Warnings": (at the start, inherited at the last read, new at the last read)}. A message is inherited when the same
    message (id, owner, detail) was in the converter's output (validation.json); the last read is the newest validation of the working
    copy (converter_leftovers.newest_validation). (n, None, None) when nothing newer than the start was read."""
    start = _messages(_json(Path(run) / "validation.json"))
    if start is None:
        return {}
    try:
        import converter_leftovers
        path, last = converter_leftovers.newest_validation(run)
        last = _messages(last) if path is not None and Path(path).name != "validation.json" else None
    except Exception:
        last = None
    key = lambda m: (m.get("id"), m.get("ownerPath") or m.get("path"), m.get("detail") or m.get("message"))
    out = {}
    for label, kind in (("Errors", "error"), ("Warnings", "warning")):
        of = lambda ms: [m for m in ms if str(m.get("type", m.get("severity", ""))).lower() == kind]
        s = of(start)
        if last is None:
            out[label] = (len(s), None, None)
        else:
            base = {key(m) for m in s}
            l = of(last)
            inh = sum(1 for m in l if key(m) in base)
            out[label] = (len(s), inh, len(l) - inh)
    return out


# ------------------------------------------------------------------ log.md
MILESTONE_TOOLS = ("convertToReactive", "refreshReferences", "addDependency", "omlMerge", "omlPublish", "omlReset", "openModule")


def doc_log(ctx):
    out = header(ctx, "Log", "The run's progress in time order: what happened, from the hook-written logs.")
    ev = []
    for e in _jsonl(ctx.run / "decision-log.jsonl"):
        tool, t = str(e.get("tool", "")), e.get("t")
        if e.get("agent") not in (None, "manager"):
            continue
        short = tool.rsplit("__", 1)[-1]
        if short in MILESTONE_TOOLS:
            ev.append((t, f"{short}{' (failed)' if e.get('failed') else ''}"))
        elif tool in ("Agent", "Task"):
            sub = (e.get("in") or {}).get("subagent_type") if isinstance(e.get("in"), dict) else None
            ev.append((t, f"analyst launched: {sub or '?'}"))
        elif tool == "Bash" and e.get("t2r"):
            subs = [s for s in e["t2r"] if s in ("reset-run", "end-run", "check-runtime", "final-audit", "render-report", "missing-refs",
                                                  "error-groups", "gate-check", "ledger", "add-key", "plan-status")]
            if subs:
                ev.append((t, " / ".join(subs)))
    for m in _jsonl(ctx.run / "milestones.jsonl"):
        ev.append((m.get("t"), m.get("text")))
    hist = _obj(ctx.run / "ledger.json")
    entries = [h for h in hist.get("history") or [] if isinstance(h, list)]
    times = hist.get("entryTimes") if isinstance(hist.get("entryTimes"), list) else []
    for i, h in enumerate(entries):
        if i < len(times) and times[i]:
            ev.append((times[i], f"ledger after merge {i + 1}: {len(h)} open defect key(s)"))
    ev = [(t, x) for t, x in ev if isinstance(t, (int, float)) and x]
    ev.sort(key=lambda x: x[0])
    rows, last, burst = [], None, None
    for t, x in ev:
        if x.startswith("analyst launched: "):   # analysts launched together (within 2 minutes): one line, counted per kind
            kind = x.split(": ", 1)[1]
            if burst and t - burst[0] <= 120:
                burst[3][kind] = burst[3].get(kind, 0) + 1
                burst[1] = "analysts launched: " + ", ".join(f"{k} {n}" for k, n in burst[3].items())
                continue
            burst = [t, f"analysts launched: {kind} 1", 1, {kind: 1}]
            rows.append(burst)
            last = burst
            continue
        burst = None
        if last and last[1] == x:   # the same event many times in a row is one line with a count
            last[2] += 1
            continue
        last = [t, x, 1]
        rows.append(last)
    if not rows:
        return out + ["Nothing logged yet: the hooks have recorded no event for this run."]
    out += ["| Time (UTC) | Event |", "|---|---|"]
    out += [f"| {_iso(r[0])} | {r[1]}{f' (x{r[2]})' if r[2] > 1 else ''} |" for r in rows]
    entries_open = [len(h) for h in entries]
    if entries_open:
        out += ["", f"Open defect keys after each merge: {' -> '.join(map(str, entries_open))}."]
    return out


BUILDERS = {"plan.md": doc_plan, "decisions.md": doc_decisions, "screens.md": doc_screens, "security-review.md": doc_security,
            "HANDOFF.md": doc_handoff, "parity-report.md": doc_parity, "summary.md": doc_summary, "log.md": doc_log}


def write_docs(run):
    """Write the eight documents to <run>/migration/. Returns {"docs": [paths], "errors": [...]}; a document whose builder fails is still
    written, with the error, so the set is always complete."""
    run = Path(run)
    res = {"docs": [], "errors": []}
    if not run.is_dir():
        return res
    d = run / "migration"
    d.mkdir(exist_ok=True)
    try:
        ctx = Ctx(run)
    except Exception as e:
        ctx, res["errors"] = None, [f"run folder unreadable: {e!r}"]
    for name in DOCS:
        try:
            body = BUILDERS[name](ctx) if ctx else None
        except Exception as e:   # one document never costs the others
            body = None
            res["errors"].append(f"{name}: {e!r}")
        if body is None:
            title = name[:-3].replace("-", " ").capitalize()
            body = [f"# {title}", "", "_This document could not be generated from the run folder: "
                    + (res["errors"][-1] if res["errors"] else "unknown error") + "._"]
        (d / name).write_text("\n".join(body).rstrip() + "\n", encoding="utf-8")
        res["docs"].append(str(d / name))
    return res


def write_docs_quietly(run):
    """write_docs for the commands that call it on their way out: never raises, reports a problem on stderr only."""
    try:
        r = write_docs(run)
        if r["errors"]:
            print(f"migration/: {'; '.join(r['errors'])}", file=sys.stderr)
    except Exception as e:
        print(f"migration/ not written ({e!r})", file=sys.stderr)


# ------------------------------------------------------------------ runtime passes
def save_runtime_pass(run, results_p, res, verdict, screens, covers):
    """Keep one checked runtime pass in <run>/runtime/pass-<k>.json (the same results.json checked again replaces its own file)."""
    try:
        run = Path(run)
        rdir = run / "runtime"
        rdir.mkdir(exist_ok=True)
        sha = verdict.get("resultsSha256")
        k = next((int(re.sub(r"\D", "", p.stem)) for p in rdir.glob("pass-*.json") if sha and _obj(p).get("resultsSha256") == sha), None)
        try:
            results_at = round(Path(results_p).stat().st_mtime, 3)
        except OSError:
            results_at = None
        if k is None:
            k = 1 + max((int(re.sub(r"\D", "", p.stem) or 0) for p in rdir.glob("pass-*.json")), default=0)
        beh = [b for b in (res.get("behaviors") or [] if isinstance(res, dict) else []) if isinstance(b, dict) and isinstance(b.get("name"), str)]
        rows, used = [], set()
        for s in screens or []:
            mine = [b for b in beh if covers(b["name"], s)]
            used |= {id(b) for b in mine}
            rows.append({"name": s, "passed": [b["name"] for b in mine if b.get("pass") is True],
                         "failed": [b["name"] for b in mine if b.get("pass") is False],
                         "skipped": [b["name"] for b in mine if b.get("skipped") is True]})
        rest = [b for b in beh if id(b) not in used]
        rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "resultsPath": str(results_p), "resultsSha256": sha,
               "verdict": verdict.get("verdict"), "resultsAt": results_at, "screens": rows,
               "other": {"passed": [b["name"] for b in rest if b.get("pass") is True], "failed": [b["name"] for b in rest if b.get("pass") is False]},
               "consoleErrors": len(res.get("consoleErrors") or []) if isinstance(res, dict) else 0,
               "sensitiveKeys": [str(x.get("key", x)) if isinstance(x, dict) else str(x) for x in verdict.get("sensitiveKeys") or []][:20],
               "notes": [str(n)[:300] for n in verdict.get("notes") or []][:6]}
        if verdict.get("reason"):
            rec["reason"] = str(verdict["reason"])[:300]
        if verdict.get("kind"):
            rec["kind"] = str(verdict["kind"])[:40]
        vd = _obj(Path(results_p).parent / "visual" / "visual-diff.json")
        if vd:
            vs = []
            for s in vd.get("screens") or []:
                if not isinstance(s, dict):
                    continue
                flags = [f for c in s.get("captures") or [] if isinstance(c, dict) for f in c.get("flags") or [] if isinstance(f, dict)]
                by = {}
                for f in flags:
                    by[str(f.get("kind"))] = by.get(str(f.get("kind")), 0) + 1
                vs.append({"name": s.get("name"), "flags": len(flags), "byKind": by,
                           "errors": sum(1 for c in s.get("captures") or [] if isinstance(c, dict) and c.get("error"))})
            rec["visual"] = {"screens": vs, **({"blocked": str(vd["blocked"])[:300]} if vd.get("blocked") else {})}
        (rdir / f"pass-{k}.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
    except Exception as e:   # the verdict is what matters; a lost copy only thins parity-report.md
        print(f"runtime/pass not saved ({e!r})", file=sys.stderr)
