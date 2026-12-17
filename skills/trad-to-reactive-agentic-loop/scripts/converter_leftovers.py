#!/usr/bin/env python3
"""The converter's own leftovers that a run may delete, and the converter's server halves nothing calls (lost wiring).

Deletable leftovers (SKILL.md "Never delete a unit", the first exception; manager-procedures.md "Converter leftovers"):
  - a client action the converter made as a mock of a server function (its `TODO: Mock of server function ...` comment), or a client
    copy of a server action of the same name, once nothing calls it;
  - a `GetAll<Entity>` server action (the converter's one-aggregate function for a static entity) that nothing calls and that the
    Traditional module does not have.
Every one is private, and "nothing calls it" is the `UnusedUserAction` warning of the newest validation of the working copy (the
apply results carry it; getReferrers reads the live module and misses unmerged applies). A server action that exists in the
Traditional module is never a candidate, used or not.

The delete is a generated lambda (gen-leftovers), in two forms with the same names: the probe (it deletes in memory, then throws the
list, so nothing is saved and the result's validation shows what the delete would break) and the apply. The lambda checks each unit
again before deleting it (private, the mock comment or the same-named server action, the GetAll shape), so a name that slipped into
the list is kept, not deleted. The apply guard lets the apply through only after a probe of the same names ran since the last
saving apply; the merge gate counts the apply as changing no unit (deleting unused private actions cannot expose anything).

Dropped use: a converter mock nothing calls whose name the Traditional module uses (a widget argument such as a chart's
`ChartFormat=ChartFormat_Init(...)`, a call, an output read) is no leftover: the conversion dropped that use, and the Reactive widget lost
what the function gave it (seen in a real run: the charts lost their format, and the mock was deleted as unused). candidates() keeps it,
and error-groups lists it as a `lost-use` gap (traditional_uses).

Lost wiring: an unused server action named `<Owner>_<Action>Srv` (cut at 50 characters) is the server half of a Traditional screen
action the converter split. Nothing calling it means the trigger that ran it in Traditional (an On Notify, a container On Click) was
not carried over, unless the Traditional action had no caller either. lost_wiring() maps each one to its Traditional owner and action.
"""
import hashlib, json, re
from pathlib import Path

GETALL = re.compile(r"^GetAll[A-Z]\w*$")
MOCK_TEXT = "TODO: Mock of server function"
SRV = re.compile(r"^(\w+)Srv$")
SRV_MAX = 50   # the converter cuts <Owner>_<Action>Srv at this length

TPL = r'''eSpace => {
 // T2R-LEFTOVERS @@MODE@@ @@DIGEST@@
 var clientNames = new string[] { @@CLIENT@@ };
 var serverNames = new string[] { @@SERVER@@ };
 var done = new List<string>();
 var kept = new List<string>();
 foreach (var nm in clientNames) {
  var c = eSpace.ClientActions.FirstOrDefault(x => x.Name == nm);
  if (c == null) { kept.Add(nm + " (client action): not found"); continue; }
  if (c.Public) { kept.Add(nm + " (client action): public"); continue; }
  var mock = c.Nodes.OfType<OutSystems.Model.Logic.Nodes.ICommentNode>().Any(n => n.Text != null && n.Text.StartsWith("TODO: Mock of server function"));
  var copy = eSpace.ServerActions.Any(x => x.Name == nm);
  if (!mock && !copy) { kept.Add(nm + " (client action): neither a converter mock nor a copy of a server action"); continue; }
  c.Delete();
  done.Add(nm + " (client action, " + (mock ? "converter mock" : "client copy of the server action") + ")");
 }
 foreach (var nm in serverNames) {
  var s = eSpace.ServerActions.FirstOrDefault(x => x.Name == nm);
  if (s == null) { kept.Add(nm + " (server action): not found"); continue; }
  var aggs = s.Nodes.OfType<OutSystems.Model.Logic.Nodes.IAggregateNode>().Count();
  var calls = s.Nodes.Count(n => n is OutSystems.Model.Logic.Nodes.ISQLNode || n is OutSystems.Model.Logic.Nodes.IExecuteServerActionNode);
  if (s.Public || !s.Function || aggs != 1 || calls != 0 || !nm.StartsWith("GetAll")) { kept.Add(nm + " (server action): not the converter's private GetAll<Entity> function"); continue; }
  s.Delete();
  done.Add(nm + " (server action, converter GetAll<Entity>)");
 }
@@END@@
}'''
END_PROBE = ' throw new Exception("T2R-LEFTOVERS-PROBE @@DIGEST@@\\nwould delete:\\n" + string.Join("\\n", done) + "\\nkept:\\n" + string.Join("\\n", kept));'
END_APPLY = ' if (done.Count == 0) { throw new Exception("T2R-LEFTOVERS: nothing to delete\\n" + string.Join("\\n", kept)); }'
HEADER = re.compile(r"^eSpace => \{\n // T2R-LEFTOVERS (probe|apply) ([0-9a-f]{12})\n")
ARRAY = re.compile(r'var (client|server)Names = new string\[\] \{ ((?:"[A-Za-z_]\w*"(?:, )?)*) \};')
PROBE_LINE = re.compile(r"T2R-LEFTOVERS-PROBE ([0-9a-f]{12})")


def digest(client, server):
    return hashlib.sha256(json.dumps([sorted(client), sorted(server)]).encode("utf-8")).hexdigest()[:12]


def lambda_text(client, server, mode):
    d = digest(client, server)
    arr = lambda xs: ", ".join('"' + x + '"' for x in xs)
    end = (END_PROBE if mode == "probe" else END_APPLY).replace("@@DIGEST@@", d)
    return (TPL.replace("@@MODE@@", mode).replace("@@DIGEST@@", d).replace("@@CLIENT@@", arr(client))
            .replace("@@SERVER@@", arr(server)).replace("@@END@@", end))


def parse(code):
    """{"mode", "digest", "client", "server"} when `code` is exactly a gen-leftovers lambda (rebuilt from its own names and compared
    character for character), else None. Line endings are normalised first."""
    if not isinstance(code, str):
        return None
    text = code.replace("\r\n", "\n").strip()
    m = HEADER.match(text)
    if not m:
        return None
    arrays = {k: re.findall(r'"([A-Za-z_]\w*)"', v) for k, v in ARRAY.findall(text)}
    if set(arrays) != {"client", "server"}:
        return None
    client, server = arrays["client"], arrays["server"]
    if digest(client, server) != m.group(2) or lambda_text(client, server, m.group(1)) != text:
        return None
    return {"mode": m.group(1), "digest": m.group(2), "client": client, "server": server}


def _extra():
    # imported when first needed, not at load time: the merge gate and the apply guard import this module for parse() alone
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import t2r_extra
    return t2r_extra


def _load(p):
    """The JSON value in file p, or None when it is missing, unreadable or not JSON (t2r_extra.read_json)."""
    return _extra().read_json(p)


def newest_validation(run):
    """(path, messages) of the newest validation of the working copy: the newest saving apply's result, or validation-latest.json
    when a getValidationMessages read came after it, else validation.json (the converter's output). (None, None) when there is none."""
    run = Path(run)
    found = []
    ar = run / "apply-results"
    nums = [int(p.stem) for p in ar.glob("*.json") if p.stem.isdigit()] if ar.is_dir() else []
    if nums:
        found.append(ar / f"{max(nums)}.json")
    for name in ("validation-latest.json", "validation.json"):
        if (run / name).is_file():
            found.append(run / name)
    best = None
    for p in found:
        if p.name == "validation.json" and len(found) > 1:
            continue   # the converter's output: only when nothing newer exists
        if best is None or p.stat().st_mtime > best.stat().st_mtime:
            best = p
    best = best or (found[0] if found else None)
    if best is None:
        return None, None
    v = _load(best)
    if isinstance(v, dict) and isinstance(v.get("validationMessages"), list):
        return best, v["validationMessages"]
    if isinstance(v, dict):
        return best, list(v.get("errors") or []) + list(v.get("warnings") or [])
    return best, v if isinstance(v, list) else []


def _owner_name(m):
    segs = [s for s in str(m.get("ownerPath") or m.get("path") or "").split("/") if s]
    return segs[0] if len(segs) == 1 else None


def traditional_server_names(run):
    t = _load(Path(run) / "traditional.json")
    units = t.get("units") if isinstance(t, dict) else None
    if not isinstance(units, dict):
        return None
    return {n for n, u in units.items() if isinstance(u, dict) and u.get("kind") == "server"}


def traditional_uses(run, name, limit=5):
    """The Traditional units whose dump (dumps/traditional, else dumps/traditional.pre) uses `name`: a call `name(`, an action node
    `action=name`, or an output `name.X`. Its own dump does not count. [] when there is no Traditional dump."""
    run = Path(run)
    root = run / "dumps" / "traditional"
    if not root.is_dir():
        root = run / "dumps" / "traditional.pre"
    rx = re.compile(rf"(?<![\w.]){re.escape(name)}\s*\(|\baction={re.escape(name)}\b|(?<![\w.]){re.escape(name)}\.[A-Za-z_]")
    hits = []
    for f in sorted(root.glob("*/*.txt")) if root.is_dir() else []:
        if f.stem == name:
            continue
        try:
            if rx.search(f.read_text(encoding="utf-8", errors="replace")):
                hits.append(f.stem)
        except OSError:
            continue
        if len(hits) >= limit:
            break
    return hits


def created_by_run(run):
    u = _load(Path(run) / "units.json")
    c = u.get("createdByApply") if isinstance(u, dict) else None
    return set(c) if isinstance(c, dict) else set()


def candidates(run):
    """What gen-leftovers would delete and what it keeps, from the newest validation of the working copy."""
    src, msgs = newest_validation(run)
    if msgs is None:
        return {"error": "no validation of the module yet (validation.json, validation-latest.json or apply-results/)"}
    trad = traditional_server_names(run)
    if trad is None:
        return {"error": "traditional.json has no units: the Traditional server actions cannot be ruled out (enum-to-units --traditional)"}
    mine = created_by_run(run)
    unused = {"IClientAction": set(), "IServerAction": set()}
    for m in msgs:
        if isinstance(m, dict) and m.get("id") == "UnusedUserAction" and m.get("ownerType") in unused:
            n = _owner_name(m)
            if n:
                unused[m["ownerType"]].add(n)
    client, server, kept = [], [], []
    for n in sorted(unused["IClientAction"]):
        uses = [] if n in mine else traditional_uses(run, n)
        if n in mine:
            kept.append({"name": n, "kind": "client action", "why": "created by this run"})
        elif uses:
            kept.append({"name": n, "kind": "client action", "why": f"the Traditional module uses it ({', '.join(uses)}): the conversion dropped "
                                                                    "that use (lost-use gap), not a leftover"})
        else:
            client.append(n)
    for n in sorted(unused["IServerAction"]):
        if n in trad:
            kept.append({"name": n, "kind": "server action", "why": "the Traditional module has it"})
        elif n in mine:
            kept.append({"name": n, "kind": "server action", "why": "created by this run"})
        elif SRV.match(n):
            kept.append({"name": n, "kind": "server action", "why": "the converter's server half of a screen action: lost wiring (lost-wiring gap), not a leftover"})
        elif GETALL.match(n):
            server.append(n)
        else:
            kept.append({"name": n, "kind": "server action", "why": "not a GetAll<Entity> function"})
    still = []
    for m in msgs:
        if isinstance(m, dict) and m.get("id") == "Reminder" and str(m.get("detail") or "").startswith(MOCK_TEXT):
            segs = [s for s in str(m.get("ownerPath") or m.get("path") or "").split("/") if s]
            if segs and segs[0] not in unused["IClientAction"] and segs[0] not in still:
                still.append(segs[0])
    return {"source": str(src), "digest": digest(client, server), "client": client, "server": server, "kept": kept,
            "stillReferencedStandIns": still}


def probe_seen(run, dg):
    """True when a read-only result in reads/ is the probe of these names (its first line names the digest) and no saving apply
    came after it."""
    run = Path(run)
    last = run / "last-apply"
    since = last.stat().st_mtime if last.is_file() else 0
    for p in (run / "reads").glob("*.txt") if (run / "reads").is_dir() else []:
        try:
            head = p.read_text(encoding="utf-8", errors="replace")[:200]
        except OSError:
            continue
        m = PROBE_LINE.search(head)
        if m and m.group(1) == dg and p.stat().st_mtime >= since:
            return True
    return False


def deleted(run):
    """The leftovers each saving gen-leftovers apply deleted, as its probe listed them: ["<name> (<kind>, <what>)", ...]."""
    run = Path(run)
    probes = {}
    for p in sorted((run / "reads").glob("*.txt")) if (run / "reads").is_dir() else []:
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = PROBE_LINE.search(t[:200])
        if m:
            body = t.split("would delete:\n", 1)[1].split("\nkept:", 1)[0] if "would delete:\n" in t else ""
            probes[m.group(1)] = [l for l in body.splitlines() if l.strip()]
    out = []
    for n, code in _extra().apply_codes(run):
        info = parse(code)
        if not info or info["mode"] != "apply":
            continue
        res = _load(run / "apply-results" / f"{n}.json")
        if isinstance(res, dict) and str(res.get("exceptionMessage") or "").strip():
            continue
        for line in probes.get(info["digest"], [f"{n} (client action)" for n in info["client"]] + [f"{n} (server action)" for n in info["server"]]):
            if line not in out:
                out.append(line)
    return out


SCREEN_ACTION = re.compile(r"^SCREEN_ACTION (\w+)", re.M)


def lost_wiring(run, msgs, names=None):
    """[{srv, owner, action, kind}] for every unused `<Owner>_<Action>Srv` server action, its Traditional owner and action found in
    dumps/traditional (block and screen dumps: SCREEN_ACTION lines, and PREPARATION for <Owner>_PreparationSrv). An owner it cannot
    place keeps owner/action None."""
    run = Path(run)
    pairs = []
    for kind in ("block", "screen"):
        d = run / "dumps" / "traditional" / kind
        for f in d.glob("*.txt") if d.is_dir() else []:
            try:
                t = f.read_text(encoding="utf-8")
            except OSError:
                continue
            acts = SCREEN_ACTION.findall(t) + (["Preparation"] if "\nPREPARATION" in t else [])
            pairs += [(f.stem, a, kind) for a in acts]
    res = []
    for m in msgs or []:
        if not (isinstance(m, dict) and m.get("id") == "UnusedUserAction" and m.get("ownerType") == "IServerAction"):
            continue
        n = _owner_name(m)
        mm = SRV.match(n or "")
        if not mm or "_" not in mm.group(1):
            continue
        stem = mm.group(1)
        hits = [(o, a, k) for o, a, k in pairs if f"{o}_{a}" == stem or (len(n) >= SRV_MAX and f"{o}_{a}".startswith(stem))]
        o, a, k = hits[0] if len(hits) == 1 else (None, None, None)
        if o is None:   # the longest unit name the stem starts with (Item_Edit, not Item, owns Item_Edit_SaveSrv)
            o = max((x for x in (names or ()) if stem.startswith(x + "_")), key=lambda x: (len(x), x), default=None)
        res.append({"srv": n, "owner": o, "action": a, "kind": k})
    return res
