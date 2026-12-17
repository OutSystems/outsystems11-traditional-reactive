#!/usr/bin/env python3
"""The solvers' fixes and the reviewers' verdicts on them, read only from returns the capture hook saved.

A solver (t2r-solver) returns findings whose proposedEdit.modelApiLambda is a full lambda. `t2r_tools fix-refs` copies each one to
gen/ and prints its marker, so the manager applies a fix by reference and never holds its text. A reviewer (t2r-reviewer) returns a
verdict per fix, keyed by the lambda's sha256. The apply guard refuses an apply whose lambda is a solver's fix until the newest
review of that fix by each standard it needs (logic always; ui too when the lambda edits widgets) accepts it.

The hash is taken over the text with CRLF turned into LF and the ends trimmed, so the copy in gen/ (written and read back on Windows)
and the return's text agree. Nothing here reads a file the manager writes: returns/ is the hook's.
"""
import hashlib, json, re
from pathlib import Path

SOLVER, REVIEWER = "t2r-solver", "t2r-reviewer"
STANDARDS = ("logic", "ui")
VERDICTS = ("accept", "reject")


def norm(code):
    return code.replace("\r\n", "\n").strip() if isinstance(code, str) else ""


def sha(code):
    return hashlib.sha256(norm(code).encode("utf-8")).hexdigest()


def canon(code):
    """The lambda with its comments dropped and every run of whitespace collapsed: two texts that differ only in a comment or in spacing
    are the same fix. (A renamed local or reordered statement is a different lambda; the reviewer sees that one.)"""
    try:
        import t2r_tools
        text = t2r_tools._scan(norm(code), keep_strings=True)[0]
    except Exception:
        text = norm(code)
    return re.sub(r"\s+", " ", text).strip()


def solver_match(run, code):
    """(sha256, fix) of the solver fix `code` is: the same text, or the same text up to comments and whitespace (canon). (None, None)
    when it is no solver fix. The reviewers' verdicts are keyed by the solver's own sha256, so an edit of a comment or of spacing
    cannot shake off a rejection or a missing review."""
    fixes = solver_fixes(run)
    digest = sha(code)
    if digest in fixes:
        return digest, fixes[digest]
    c = canon(code)
    if c:
        for d, f in fixes.items():
            if canon(f["lambda"]) == c:
                return d, f
    return None, None


def agent_type(v, p):
    t = v.get("agentType") if isinstance(v.get("agentType"), str) else p.stem
    return t.rsplit(":", 1)[-1]


def hook_returns(run, typ):
    """[(mtime, path, return)] of the parsed, hook-saved returns of agent type `typ`, oldest first."""
    rd = Path(run) / "returns"
    res = []
    for p in rd.glob(f"{typ}-*.json") if rd.is_dir() else []:
        try:
            v = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(v, dict) and v.get("capturedBy") == "hook" and not v.get("unparsed") and agent_type(v, p).startswith(typ):
            res.append((p.stat().st_mtime, p, v))
    return sorted(res, key=lambda r: r[0])


def solver_fixes(run):
    """{sha256: {"return", "finding", "unit", "group", "closesErrors", "description", "lambda"}} of every lambda a solver returned."""
    res = {}
    for _, p, v in hook_returns(run, SOLVER):
        for i, f in enumerate(v.get("findings") or []):
            pe = f.get("proposedEdit") if isinstance(f, dict) else None
            lam = pe.get("modelApiLambda") if isinstance(pe, dict) else None
            if not norm(lam):
                continue
            res[sha(lam)] = {"return": p.name, "finding": i, "unit": f.get("unit"), "group": f.get("group"),
                             "closesErrors": f.get("closesErrors") or [], "description": str(pe.get("description") or "")[:300],
                             "lambda": lam}
    return res


def touches_ui(code):
    """True when the lambda creates, deletes or rewires widgets, their events, bindings or styles (t2r_tools.UI_EDIT, code only)."""
    import t2r_tools
    return bool(t2r_tools.UI_EDIT.search(t2r_tools._scan(norm(code))[0]))


def standards_for(code):
    return ("logic", "ui") if touches_ui(code) else ("logic",)


def verdicts(run, digest):
    """{standard: (verdict, reason, return name)} from the newest reviewer return of each standard that reviewed this lambda."""
    res = {}
    for _, p, v in hook_returns(run, REVIEWER):
        m = re.fullmatch(r"review-(\w+)", str(v.get("role", "")))
        if not m or m.group(1) not in STANDARDS:
            continue
        for r in v.get("reviews") or []:
            if isinstance(r, dict) and r.get("sha256") == digest and r.get("verdict") in VERDICTS:
                res[m.group(1)] = (r["verdict"], str(r.get("reason") or ""), p.name)
    return res


def review_gap(run, code):
    """None when `code` is no solver fix, or every standard it needs accepted it; otherwise why the apply must wait."""
    digest, fx = solver_match(run, code)
    if fx is None:
        return None
    got = verdicts(run, digest)
    for std in standards_for(code):
        if std not in got:
            return (f"this lambda is a solver's fix ({fx['unit']}, returns/{fx['return']} finding {fx['finding']}) with no {std} review yet. "
                    f"Run `t2r_tools build-packets --role review --standard {std} ...` and dispatch t2r-reviewer on it first")
        if got[std][0] != "accept":
            return (f"the {std} reviewer rejected this fix ({fx['unit']}; returns/{got[std][2]}): {got[std][1][:300]}. Send it back to the "
                    "solver (`build-packets --role solve --group <id> --retry-file <that review>`), never apply it as it is")
    return None
