#!/usr/bin/env python3
"""served-check: is the change the last applies made in the build the server serves? Loaded by t2r_tools.py.

  served-check --url <module URL> (--expect <file> | --applies <n,m> [--run-dir R]) [--resource <path>]... [--wait <s> [--interval 60]]

Fetches the module's own .css / .js resources (the list from <url>moduleservices/moduleinfo, else the page's <link> / <script> tags,
plus every --resource) and reports each expected string that none of them holds. Expected strings come from --expect (a JSON list,
{"expect": [...]}, or one string per line) or from the applies named by --applies: the literals they set as a StyleSheet or a
JavaScript node's JavaScript. Whitespace is not significant. Hosts: localhost, the host the user gave in the request
(<run>/runtime-target.json, written by `t2r_tools app-url --url`), or the hosts in ~/.t2r/runtime.json; a redirect to another
origin is refused. With --wait it polls every --interval seconds until every string
is served or the time is up (a publish that runs long: go on as soon as the new build is served).
Exit 0 every string served; 1 some missing; 3 no resource could be fetched; 2 bad input or a host that is not allowed.
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))
import run_paths
import json, re, time, urllib.parse   # http.client and urllib.request load in _opener(): t2r_tools imports this module on every call
from pathlib import Path

import t2r_extra as X
import visual_parity as V

COMMANDS = ("served-check",)
LOCALS = {"localhost", "127.0.0.1", "[::1]", "::1"}
MAX_RESOURCES = 300
MAX_BYTES = 8 * 1024 * 1024
ASSET = re.compile(r"""(?:href|src)\s*=\s*["']([^"'#]+?\.(?:css|js)(?:\?[^"'#]*)?)["']""", re.I)
ASSIGN = re.compile(r"\.\s*(?:StyleSheet|JavaScript)\s*\+?=(?!=)\s*")
MIN_PROBE = 12
FETCH_ERRORS = (OSError, ValueError)   # and http.client.HTTPException once _opener() has run


def allowed_hosts(run=None):
    """localhost (any port), the hosts in ~/.t2r/runtime.json, the project's domain (t2r-runs/project.json) and the app URLs of the
    project's current run (<run>/runtime-target.json). Never from --run-dir: a folder the caller names could hold any URL. `run` is
    ignored (kept for callers)."""
    hosts = set(LOCALS)
    try:
        import t2r_tools
        hosts |= t2r_tools._user_hosts()
    except Exception:
        pass
    proj = X.project_dir()
    try:
        t = json.loads((run_paths.current_or_placeholder(proj) / "runtime-target.json").read_text(encoding="utf-8"))
        if isinstance(t, dict) and t.get("source") in ("request", "environment"):
            for k in ("url", "traditionalUrl"):
                h = urllib.parse.urlsplit(str(t.get(k) or "")).hostname
                if h:
                    hosts.add(h.lower())
    except (OSError, ValueError):
        pass
    d = X._project_record(proj / X.PROJECT_FILE).get("domain")
    h = urllib.parse.urlsplit(str(d or "")).hostname
    if h:
        hosts.add(h.lower())
    return hosts


def _opener(origin):
    """An opener that follows redirects within `origin` only. The HTTP modules load here, not when t2r_tools imports this module."""
    global FETCH_ERRORS
    import http.client, urllib.error, urllib.request
    FETCH_ERRORS = (OSError, ValueError, http.client.HTTPException)

    class SameOrigin(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            p = urllib.parse.urlsplit(newurl)
            if f"{p.scheme}://{p.netloc}".lower() != origin:
                raise urllib.error.HTTPError(newurl, code, f"redirect to another origin refused ({p.netloc})", headers, fp)
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    return urllib.request.build_opener(SameOrigin())


def fetch(opener, url, timeout):
    import urllib.request
    req = urllib.request.Request(url, headers={"Cache-Control": "no-cache", "Pragma": "no-cache", "User-Agent": "t2r-served-check"})
    with opener.open(req, timeout=timeout) as r:
        return r.read(MAX_BYTES).decode("utf-8", "replace")


def resources(opener, base, timeout, extra):
    """The module's own .css / .js URLs: moduleinfo's urlVersions (with their version query, so a cache never answers), else the page's
    tags; only paths below the module's own path, on its origin."""
    p = urllib.parse.urlsplit(base)
    origin, path = f"{p.scheme}://{p.netloc}", p.path if p.path.endswith("/") else p.path + "/"
    urls, errors = [], []
    try:
        info = json.loads(fetch(opener, base + "moduleservices/moduleinfo", timeout))
        uv = ((info.get("manifest") or {}).get("urlVersions") or {}) if isinstance(info, dict) else {}
        for k, v in uv.items() if isinstance(uv, dict) else []:
            if isinstance(k, str) and k.lower().startswith(path.lower()) and re.search(r"\.(css|js)$", k, re.I):
                urls.append(origin + k + (v if isinstance(v, str) and v.startswith("?") else ""))
    except FETCH_ERRORS as e:
        errors.append(f"moduleinfo: {e}")
    if not urls:
        try:
            for m in ASSET.findall(fetch(opener, base, timeout)):
                u = urllib.parse.urljoin(base, m)
                q = urllib.parse.urlsplit(u)
                if f"{q.scheme}://{q.netloc}".lower() == origin.lower():
                    urls.append(u)
        except FETCH_ERRORS as e:
            errors.append(f"page: {e}")
    for r in extra or []:
        u = urllib.parse.urljoin(base, r)
        q = urllib.parse.urlsplit(u)
        if f"{q.scheme}://{q.netloc}".lower() != origin.lower():
            X.bad(f"--resource {r} leaves the module's origin")
        urls.append(u)
    return list(dict.fromkeys(urls))[:MAX_RESOURCES], errors


def _strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from _strings(x)


def _statement(code, at):
    """code[at:] up to the ';' that ends the statement (outside string literals)."""
    i, n = at, len(code)
    while i < n:
        m = V.CS_STRING.match(code, i)
        if m:
            i = m.end(); continue
        if code[i] == ";":
            break
        i += 1
    return code[at:i]


def apply_literals(code):
    """The string literals a lambda sets as a StyleSheet or a JavaScript node's JavaScript: written in the assignment, or held by a
    variable the assignment uses (var css = "..."; theme.StyleSheet = s + css;)."""
    lits = []
    for m in ASSIGN.finditer(code):
        expr = _statement(code, m.end())
        lits += [V.cs_literal(x) for x in V.CS_STRING.finditer(expr)]
        for ident in set(re.findall(r"\b([A-Za-z_]\w*)\b", V.CS_STRING.sub(" ", expr))):
            for d in re.finditer(rf"\b(?:var|string)\s+{ident}\s*=\s*|\b{ident}\s*\+=\s*", code):
                s = V.cs_concat(code, d.end())
                if s:
                    lits.append(s)
    return [s for s in dict.fromkeys(lits) if len(s.strip()) >= MIN_PROBE]


def expected(a, run):
    if a.expect:
        raw = X.read(a.expect)
        try:
            v = json.loads(raw)
            v = v.get("expect") if isinstance(v, dict) else v
            items = [x for x in v if isinstance(x, str)] if isinstance(v, list) else []
        except ValueError:
            items = [l for l in raw.splitlines() if l.strip()]
        return [{"expect": x, "from": "--expect"} for x in items if x.strip()]
    out_ = []
    for k in [x.strip() for x in a.applies.split(",") if x.strip()]:
        if not k.isdigit():
            X.bad(f"--applies takes apply numbers: {k!r}")
        doc = X.jload(Path(run) / "applies" / f"{k}.json", f"applies/{k}.json")
        out_ += [{"expect": s, "from": f"apply {k}"} for s in apply_literals("\n".join(_strings(doc)))]
    return out_


def _squash(s):
    return re.sub(r"\s+", "", s)


def probes(s):
    """The lines of an expected string worth looking for (a long CSS or JS literal is checked line by line)."""
    ls = [_squash(l) for l in s.splitlines()]
    ls = [l for l in ls if len(l) >= MIN_PROBE]
    return ls or [_squash(s)]


def check_once(opener, base, want, timeout, extra):
    urls, errors = resources(opener, base, timeout, extra)
    bodies = {}
    for u in urls:
        try:
            bodies[u] = _squash(fetch(opener, u, timeout))
        except FETCH_ERRORS as e:
            if len(errors) < 20:
                errors.append(f"{u}: {e}")
    found, missing = [], []
    for w in want:
        lost = [p for p in probes(w["expect"]) if not any(p in b for b in bodies.values())]
        where = next((u for u, b in bodies.items() if probes(w["expect"])[0] in b), None)
        short = w["expect"].strip()[:160]
        if lost:
            missing.append({"expect": short, "from": w["from"], "missingLines": [l[:120] for l in lost[:3]], "linesMissing": len(lost)})
        else:
            found.append({"expect": short, "from": w["from"], "in": where})
    return {"resources": len(urls), "fetched": len(bodies), "found": found, "missing": missing, "errors": errors[:20]}


def cmd_served_check(a):
    run = Path(a.run_dir) if a.run_dir else run_paths.current_or_placeholder(X.project_dir())
    if bool(a.expect) == bool(a.applies):
        X.bad("give exactly one of --expect <file> or --applies <n,m>")
    p = urllib.parse.urlsplit(a.url)
    if p.scheme not in ("http", "https") or not p.hostname:
        X.bad(f"--url must be the module's http(s) URL: {a.url}")
    host = p.hostname.lower()
    if host not in allowed_hosts(run):
        X.out({"error": f"refusing host {host}: it is not localhost, the URL the user gave in the request (t2r_tools app-url --url) "
                        "or a host in ~/.t2r/runtime.json"}, 2)
    base = a.url if a.url.endswith("/") else a.url + "/"
    want = expected(a, run)
    if not want:
        X.bad("no expected string: the --expect file is empty, or the applies set no StyleSheet / JavaScript literal "
              f"of {MIN_PROBE}+ characters (name the strings in an --expect file)")
    opener = _opener(f"{p.scheme}://{p.netloc}".lower())
    deadline, polls = time.monotonic() + max(0, a.wait or 0), 0
    while True:
        polls += 1
        r = check_once(opener, base, want, a.timeout, a.resource)
        if not r["missing"] or time.monotonic() + a.interval > deadline:
            break
        time.sleep(a.interval)
    code = 3 if not r["fetched"] else (1 if r["missing"] else 0)
    X.out({"url": base, "polls": polls, **r, "served": code == 0,
           "next": {0: "the build holds the change: go on to the runtime pass",
                    1: "the served build lacks these strings: a publish still running (wait with --wait), or an edit that never reached "
                       "the build: do not merge the same edit again (model-api-mechanics.md, \"Edits the published build does not show\")",
                    3: "no resource could be fetched: check the URL (t2r_tools app-url) and the errors"}[code]}, code)


def add_parsers(sp):
    p = sp.add_parser("served-check"); p.add_argument("--url", required=True, help="the module's URL, as t2r_tools app-url prints it")
    p.add_argument("--expect", help="a file of expected strings: a JSON list, {\"expect\": [...]}, or one per line")
    p.add_argument("--applies", help="apply numbers (comma list): the StyleSheet / JavaScript literals they set")
    p.add_argument("--run-dir"); p.add_argument("--resource", action="append", help="one more path below the module URL to fetch")
    p.add_argument("--wait", type=int, default=0, help="poll until every string is served or this many seconds pass")
    p.add_argument("--interval", type=int, default=60); p.add_argument("--timeout", type=int, default=20)


def run(a):
    cmd_served_check(a)
