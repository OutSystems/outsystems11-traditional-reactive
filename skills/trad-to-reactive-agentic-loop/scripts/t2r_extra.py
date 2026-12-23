#!/usr/bin/env python3
"""Cost savers for the trad-to-reactive loop: deterministic scans and generated recipes that keep the Security audit but
shrink what the analysts have to read and what the manager has to write by hand. Loaded by t2r_tools.py (subcommands below).

  gen-dump-all   ONE read-only lambda per module (blocks, screens, server and client actions, scripts; helpers written once);
                 --traditional for the Traditional module; --names / --names-file for a changed-units re-dump
  gen-dump       the compact node-listing lambda for a list of server action names (page by name, never by index); --client for client actions
  gen-dump-ui    the lambda that lists many blocks at once (variables, actions, data actions, widget tree): Reactive blocks, Traditional blocks
                 with --traditional, or Reactive screens with --screens
  gen-dump-scripts  the lambda that lists the named module scripts (public flag, required scripts, JavaScript) for the Security audit
  split-bulk     split a saved bulk-dump result (server actions or blocks) into one text file per unit
  gen-catalog    the lambda that lists sensitive-looking columns of the entities the dumps return; catalog-from-scan turns its text into catalog.json
  scan           deterministic hardening scan of the dumps: unguarded exposed actions, unstripped sensitive outputs, client-supplied
                 scoping, SQL expand-inline, UI patterns; writes gate-plan.json, strip-plan.json and the list of static units
  gen-gate       the lambda that splices the server-side role gate into the planned actions
  gen-strip      the lambda that splices the column-blanking ForEach into the planned actions
  gen-facts      the lambda that lists the entities, blocks and client actions of the module and its references; facts-from-read saves them as facts.json
  names-exist    the names a lambda looks up that facts.json does not have (the apply guard runs it)
  gen-narrow     the lambda that gives an entity a narrow output structure (scoped to what the client reaches, every attribute mapped); a probe first
  gen-layout     the lambda that lays out the named server actions
  needs-login    whether the runtime test needs the test user's credentials (a Traditional screen closed to Anonymous)
  permissions-check  the Service Studio write tools (applyModelApiCode, omlMerge, startOmlEditSession, addDependency) that no Claude Code
                 settings file allows (Claude Code only; under another runtime it checks nothing): with no allow rule the
                 runtime's own review can refuse a lambda in an unwatched run
  app-url        the runtime test's APP_URL: --url as the user typed it in the request (verified against the run's transcripts),
                 else the one saved earlier in the run, else <the project's domain (--domain, t2r-runs/project.json)>/<module>/, else
                 <appBaseUrl from ~/.t2r/runtime.json, default http://localhost>/<module>/
  missing-refs   the producer modules and elements the fixes need but the module does not reference (mock stand-ins, unknown actions);
                 stand-ins for a module the plan converts later wait under `waitingForPlan`, not in the question to the user
  plan-status    the modules of a producer plan that were published holding stand-ins for a module converted after them, and so must be
                 taken back once that module is published (reference/convert-producers-first.md, "Going back")
  write-docs     the run's eight documents in <run>/migration/ (plan, decisions, screens, security-review, HANDOFF, parity-report, summary,
                 log), generated from the run folder (run_docs.py)
  gen-leftovers  the converter's unused leftovers a run may delete (mock / copy client actions, GetAll<Entity> functions the Traditional
                 module lacks), from the newest validation of the working copy: the probe lambda, then --apply (converter_leftovers.py)
  gen-enum       the read-only lambda that lists every screen and block (with its flow), server and client action and script in one call;
                 --traditional: the Traditional survey (units, screen role sets, fingerprints) in one call
  enum-to-units  turn the saved gen-enum result into units.json and screens.json (SKILL.md section 3); --traditional: into traditional.json
  baseline       find the module snapshot (<hash>-in.oml) the first read wrote, copy it to baseline/ and verify the copy (SKILL.md section 1)
  compact        shrink a Model API dump of a screen or block (drops default-value and layout-only lines)
  unit-clusters  group structurally identical server actions (audit one representative, verify the rest by hash)
  build-packets  write the Security shard packets (clusters, static units, catalog, known classes) from a paths file;
                 --role logic / ui: the first-loop Logic and UI packets; --role solve / review: the solver and reviewer packets
  error-groups   group the validation errors by root cause and the screens their fix touches, one solver per group or bin
  fix-refs       every lambda of a hook-saved return as a gen/ file and its marker, with the reviews a solver's fix still needs
  ui-diff        the texts, labels, icons and inline styles a screen or block had in the run's first dump and has lost since, and the block
                 instances, event wirings, input defaults, actions / variables and widgets it has lost (`structure`)
  open-findings  the analyst findings of severity error the merge gate would block on (its own selector and closing rule), each with what
                 it still needs; one with a lambda is flagged hasLambda (fix-refs converts it)
  gate-check     read-only dry run of the merge gate: what would it say now
  status         one-screen state of the run (phase, applies, merges, audits, open findings)
  runtime-scope  the screens a set of changed units can reach (the runtime tester's scope after the first full pass)
  check-digest   verify (or --update) the provenance header of reference/rules/security-digest.md
  selector-check, script-risks, unplaced-blocks, replay-plan, gen-ref   static checks over the dumps and recovery helpers:
                 see t2r_checks.py
  gen-producer-usage  the read-only lambda of the producer check (SKILL.md § 1 step 2a): per Traditional reference, the uses of its UI
                 (screens, web blocks, themes, images) and of its server side, and whether it is a producer to convert
  startup-question  the run's one question to the user (SKILL.md § 1 step 6), written from missing-refs, permissions-check, the test
                 accounts and app-url: the manager posts its `message` as it is, or nothing when `ask` is false
"""
import argparse, hashlib, json, os, re, subprocess, sys, time
from pathlib import Path

EXTRA = ("gen-producer-usage", "startup-question", "runtime-mode", "leak-check", "conflicts", "dump-refresh", "next-audit", "resume-brief", "needs-login", "permissions-check", "open-findings", "app-url","gen-node-check", "gen-dump-all", "gen-dump", "gen-dump-ui", "gen-dump-scripts", "split-bulk", "gen-catalog", "catalog-from-scan", "scan", "gen-gate", "gen-strip", "gen-narrow", "gen-facts", "facts-from-read", "names-exist", "gen-layout", "compact",
         "unit-clusters", "build-packets", "gate-check", "status", "runtime-scope", "check-digest", "gen-enum", "enum-to-units", "baseline",
         "error-groups", "fix-refs", "ui-diff", "missing-refs", "plan-status", "write-docs", "gen-leftovers", "selector-check", "script-risks", "unplaced-blocks", "replay-plan", "gen-ref")


def out(obj, code=0):
    import next_steps   # the step after this command, when it does not say (next_steps.py)
    print(json.dumps(next_steps.with_next(obj, code), indent=2, ensure_ascii=False))
    sys.exit(code)


def bad(msg):
    print(json.dumps({"error": msg}), file=sys.stderr)
    sys.exit(2)


def read(p):
    try:
        return Path(p).read_text(encoding="utf-8")
    except OSError as e:
        bad(f"cannot read {p}: {e}")


def jload(p, what="file"):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        bad(f"cannot read {what} {p}: {e}")


def cs(s):
    """A C# string literal."""
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def names_from(a):
    if getattr(a, "names_file", None):
        v = jload(a.names_file, "names file")
        v = v.get("names", v) if isinstance(v, dict) else v
        if not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
            bad(f"{a.names_file}: expected a JSON list of names")
        return v
    if getattr(a, "names", None):
        return [x.strip() for x in a.names.split(",") if x.strip()]
    return []


def project_dir():
    """A project variable (run_paths.env_project: T2R_PROJECT_DIR, else the runtime's own), else the current folder; from inside t2r-runs/ (a run folder), the
    folder that holds t2r-runs/ (a command run there still finds the run)."""
    import run_paths
    p = Path(run_paths.env_project() or ".").resolve()
    return run_paths.project_of(p / "_") if run_paths.RUNS_DIR in (c.lower() for c in p.parts) else p


def run_dir_of(a):
    """The run folder of a command: its --run-dir when given, else the current run, <project>/t2r-runs/<module>/run (run_paths.py)."""
    import run_paths
    r = getattr(a, "run_dir", None)
    return Path(r) if r else run_paths.current_or_placeholder(project_dir())


def read_json(p, default=None):
    """The JSON value in file p (any type), or `default` when the file is missing, unreadable or not JSON."""
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _read_json_obj(p):
    """The JSON object in file p; {} when it is missing, unreadable, not JSON or not an object."""
    v = read_json(p)
    return v if isinstance(v, dict) else {}


def apply_files(run):
    """[(n, path)] for every applies/<n>.json of the run, in numeric order. A file whose name is not a number (a note, a copy) is
    not an apply and is skipped, never parsed as one."""
    d = Path(run) / "applies"
    try:
        files = [p for p in d.glob("*.json") if p.stem.isdigit()] if d.is_dir() else []
    except OSError:
        return []
    return [(int(p.stem), p) for p in sorted(files, key=lambda p: int(p.stem))]


def apply_codes(run):
    """[(n, code)] for every applies/<n>.json the run logged, in numeric order: the lambda of each apply (`input.code`, or `code` at
    the top of the record). code is "" when the record holds none and None when it cannot be read."""
    res = []
    for n, p in apply_files(run):
        rec = read_json(p, _UNREADABLE)
        if rec is _UNREADABLE:
            res.append((n, None))
            continue
        inp = rec.get("input", rec) if isinstance(rec, dict) else None
        code = inp.get("code") if isinstance(inp, dict) else None
        res.append((n, code if isinstance(code, str) else ""))
    return res


_UNREADABLE = object()   # read_json's default when "missing or not JSON" must differ from a file that holds null


# A block instance in a widget dump, whatever its widget type (WebBlockInstance, WebBlockInstanceWidget, MobileBlockInstanceWidget,
# UIBlockInstanceWidget ...): `<Type> <Name> src=<Block> args=<Param>=<expression>;... [events=...]`.
BLOCK_SRC = re.compile(r"\bsrc=(\w+)")              # the source block a line names (an aggregate's sources line says src= too)
BLOCK_INSTANCE = re.compile(r"\bsrc=(\S+) args=")   # a block instance: its src= followed by its arguments
BLOCK_INSTANCE_LINE = re.compile(r"^(\s*)\S+ (\S+) src=(\S+) args=(.*?)(?: events=.*)?$")   # indent, widget name, block, arguments


def emit(code, a):
    """A generated lambda. In a run folder: saved as <run>/gen/<n>-<command>.cs, and what is printed is the one-line marker to pass
    as applyModelApiCode `code` (the apply guard puts the lambda in its place, code_ref.py), so the lambda is never printed into the
    manager's context nor typed again. --print prints the lambda itself (no run folder, or a host that ignores the hook's
    updatedInput); --json prints it as a JSON string."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import sandbox_check
    code = sandbox_check.inline_expression_helpers(code)   # the restricted sandbox takes no delegate variable (sandbox_check.py)
    left = sandbox_check.describe(code)
    if left and os.environ.get("T2R_SANDBOX_STRICT") == "1":
        bad(f"{a.cmd} built a lambda the restricted sandbox rejects: {left[:600]}")
    if left:
        print(f"t2r_tools: {a.cmd} built a lambda the restricted sandbox may reject ({left[:400]}); send it, and report it as a skill "
              "bug if the host refuses it", file=sys.stderr)
    if getattr(a, "json", False):
        print(json.dumps(code))
        sys.exit(0)
    run = run_dir_of(a)
    if getattr(a, "print", False) or not run.is_dir():
        print(code)
        sys.exit(0)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import code_ref
    f = code_ref.write(run, a.cmd + ("-traditional" if getattr(a, "traditional", False) else ""), code)
    out({"code": code_ref.MARKER + f.as_posix(), "chars": len(code), "file": str(f), **({"sandboxWarning": left[:400]} if left else {}),
         "use": "pass the `code` value as the applyModelApiCode code argument, as it is; the apply guard puts the lambda in its place. "
                "A compile error that quotes the marker means the host ignored the hook: run the command again with --print and paste"})


# ------------------------------------------------------------------ C# templates
BULK = r'''eSpace => {
 var names = new[] { @@NAMES@@ };
 var o = new List<string>();
 Func<OutSystems.Model.Types.ITypeSignature, string> ty = x => x == null ? "?" : x.ToString().Split('(')[0].Trim();
 Func<OutSystems.Model.Expressions.IExpression, string> ex = x => x == null ? "null" : x.Text;
 Func<IEnumerable<OutSystems.Model.IArgument>, string> ar = xs => string.Join(";", xs.Select(a => (a == null || a.Parameter == null ? "?" : a.Parameter.Name) + "=" + (a == null ? "null" : ex(a.Value))));
 foreach (var nm in names) {
  var s = eSpace.ServerActions.FirstOrDefault(x => x.Name == nm);
  if (s == null) { o.Add("### " + nm + " NOT FOUND"); continue; }
  o.Add("### " + nm);
  o.Add("folder=" + (s.Folder == null ? "" : s.Folder.Name) + " public=" + s.Public + " function=" + s.Function);
  foreach (var p in s.InputParameters) { o.Add("IN " + p.Name + ":" + ty(p.DataType) + (p.IsMandatory ? "" : " (optional)")); }
  foreach (var p in s.OutputParameters) { o.Add("OUT " + p.Name + ":" + ty(p.DataType)); }
  var nodes = s.Nodes.ToList();
  var id = new Dictionary<OutSystems.Model.Logic.Nodes.IActionNode, int>();
  foreach (var nd0 in nodes) { id[nd0] = id.Count; }
  Func<OutSystems.Model.Logic.Nodes.IActionNode, string> tg = t => t == null ? "-" : (id.ContainsKey(t) ? id[t].ToString() : "?");
  foreach (var n in nodes) {
   var i = id[n];
   var an = n as OutSystems.Model.Logic.Nodes.IAssignNode;
   var inn = n as OutSystems.Model.Logic.Nodes.IIfNode;
   var sw = n as OutSystems.Model.Logic.Nodes.ISwitchNode;
   var fe = n as OutSystems.Model.Logic.Nodes.IForEachNode;
   var ag = n as OutSystems.Model.Logic.Nodes.IAggregateNode;
   var sq = n as OutSystems.Model.Logic.Nodes.ISQLNode;
   var es = n as OutSystems.Model.Logic.Nodes.IExecuteServerActionNode;
   var ec = n as OutSystems.Model.Logic.Nodes.IExecuteClientActionNode;
   var re = n as OutSystems.Model.Logic.Nodes.IRaiseExceptionNode;
   var js = n as OutSystems.Model.Logic.Nodes.IJavaScriptNode;
   var cm = n as OutSystems.Model.Logic.Nodes.ICommentNode;
   var eh = n as OutSystems.Model.Logic.Nodes.IExceptionHandlerNode;
   var st = n as OutSystems.Model.Logic.Nodes.IStartNode;
   var line = "N" + i + " ";
   if (an != null) { line += "ASSIGN[" + an.Label + "] " + string.Join("; ", an.Assignments.Select(a => ex(a.Variable) + " = " + ex(a.Value))) + " ->" + tg(an.Target); }
   else if (inn != null) { line += "IF[" + inn.Label + "] " + ex(inn.Condition) + " T->" + tg(inn.TrueTarget) + " F->" + tg(inn.FalseTarget); }
   else if (sw != null) { line += "SWITCH " + string.Join("; ", sw.Conditions.Select(c => ex(c.Value) + " ->" + tg(c.Target))) + " other->" + tg(sw.OtherwiseTarget); }
   else if (fe != null) { line += "FOREACH " + ex(fe.RecordList) + " ->" + tg(fe.Target) + " cycle->" + tg(fe.CycleTarget); }
   else if (ag != null) {
    line += "AGGREGATE " + ag.Name + " max=" + ex(ag.MaxRecords);
    var d = ag.AsDatabaseAggregate;
    if (d != null) { line += " src=" + string.Join(",", d.Sources.Select(x => x.Name)) + " filters=" + string.Join(" && ", d.Filters.Select(f => ex(f.Condition))) + " joins=" + string.Join(" && ", d.Joins.Select(j => ex(j.Condition))) + " sorts=" + string.Join(",", d.Sorts.Select(x => ex(x.Attribute))) + " calc=" + string.Join(",", d.CalculatedAttributes.Select(x => x.Name)) + " groups=" + string.Join(",", d.GroupByAttributes.Select(x => x.Name)); }
    line += " ->" + tg(ag.Target);
   }
   else if (sq != null) { line += "SQL " + sq.Name + " args=" + ar(sq.Arguments) + " STMT=" + (sq.Statement == null ? "" : sq.Statement.Replace("\n", " ")) + " ->" + tg(sq.Target); }
   else if (es != null) { line += "CALL_SERVER " + es.Name + " action=" + (es.Action == null ? "null" : es.Action.Name) + " args=" + ar(es.Arguments) + " ->" + tg(es.Target); }
   else if (ec != null) { line += "CALL_CLIENT " + ec.Name + " action=" + (ec.Action == null ? "null" : ec.Action.Name) + " args=" + ar(ec.Arguments) + " ->" + tg(ec.Target); }
   else if (re != null) { line += "RAISE " + (re.Exception == null ? "null" : re.Exception.ToString().Split((char)40)[0].Trim()) + " msg=" + ex(re.ExceptionMessage); }
   else if (js != null) { line += "JAVASCRIPT " + js.Name + " :: " + js.JavaScript + " ->" + tg(js.Target); }
   else if (cm != null) { line += "COMMENT " + cm.Text; }
   else if (eh != null) { line += "EXCEPTION_HANDLER " + (eh.Exception == null ? "all" : eh.Exception.ToString().Split((char)40)[0].Trim()) + " ->" + tg(eh.Target); }
   else if (st != null) { line += "Start ->" + tg(st.Target); }
   else { line += n.GetType().Name; }
   o.Add(line);
  }
 }
 throw new Exception(o.Count == 0 ? "T2R-READ: nothing found" : string.Join("\n", o));
}'''

LAYOUT = r'''
 foreach (var lnm in new[] { @@NAMES@@ }) {
  var la = eSpace.ServerActions.First(x => x.Name == lnm);
  var start = la.Nodes.OfType<OutSystems.Model.Logic.Nodes.IStartNode>().First();
  var depth = new Dictionary<OutSystems.Model.Logic.Nodes.IActionNode, int>();
  var col = new Dictionary<OutSystems.Model.Logic.Nodes.IActionNode, int>();
  var qu = new Queue<OutSystems.Model.Logic.Nodes.IActionNode>();
  depth[start] = 0; col[start] = 0; qu.Enqueue(start);
  var steps = la.Nodes.ToList();   // each node is queued once: as many dequeues as nodes at most
  foreach (var step in steps) {
   if (qu.Count == 0) { break; }
   var c = qu.Dequeue();
   int k = 0;
   foreach (var cn in c.Connectors) {
    var t = cn.Target;
    if (t == null || depth.ContainsKey(t)) { continue; }
    depth[t] = depth[c] + 1; col[t] = col[c] + k; k++; qu.Enqueue(t);
   }
  }
  var used = new HashSet<string>();
  foreach (var kv in depth.OrderBy(z => z.Value)) {
   int cc = col[kv.Key];
   foreach (var step in steps) { if (!used.Contains(kv.Value + ":" + cc)) { break; } cc++; }
   used.Add(kv.Value + ":" + cc);
   kv.Key.HorizontalPosition = 3200 + cc * 1828;
   kv.Key.VerticalPosition = 800 + kv.Value * 1371;
  }
 }
'''

GATE = r'''eSpace => {
 var plan = new[] { @@PLAN@@ };
 var ex = eSpace.UserExceptions.FirstOrDefault(e => e.Name == @@EXC@@) ?? eSpace.CreateUserException(@@EXC@@);
 var conds = new Dictionary<string, string> { @@CONDS@@ };
 var noop = new HashSet<string> { @@NOOP@@ };
 foreach (var pl in plan) {
  var a = eSpace.ServerActions.FirstOrDefault(x => x.Name == pl[0]);
  if (a == null) { throw new Exception("missing " + pl[0]); }
  if (a.Nodes.OfType<OutSystems.Model.Logic.Nodes.IIfNode>().Any(i => i.Label == "Role gate")) { continue; }
  var start = a.Nodes.OfType<OutSystems.Model.Logic.Nodes.IStartNode>().First();
  var old = start.Target;
  if (old == null) { throw new Exception("start has no target in " + pl[0]); }
@@ROOM@@
  var gate = a.CreateNode<OutSystems.Model.Logic.Nodes.IIfNode>();
  gate.HorizontalPosition = rx; gate.VerticalPosition = ry;
  start.Target = gate;
  gate.Label = "Role gate";
  gate.SetCondition(conds[pl[1]]);
  OutSystems.Model.Logic.Nodes.IActionNode deny;
  if (noop.Contains(pl[1])) {
   deny = a.Nodes.OfType<OutSystems.Model.Logic.Nodes.IEndNode>().First();
  } else {
   var raise = a.CreateNode<OutSystems.Model.Logic.Nodes.IRaiseExceptionNode>();
   raise.HorizontalPosition = rx + 1828; raise.VerticalPosition = ry;
   raise.Exception = ex;
   raise.SetExceptionMessage(@@MSG@@);
   deny = raise;
  }
  gate.TrueTarget = old;
  gate.FalseTarget = deny;
  if (start.Target != gate || gate.TrueTarget != old || gate.FalseTarget != deny) { throw new Exception("splice failed in " + pl[0]); }
 }
@@LAYOUT@@
}'''

STRIP = r'''eSpace => {
 var plan = new[] { @@PLAN@@ };
 foreach (var pl in plan) {
  var a = eSpace.ServerActions.FirstOrDefault(x => x.Name == pl[0]);
  if (a == null) { throw new Exception("missing " + pl[0]); }
  var label = "Strip " + pl[2];
  if (a.Nodes.OfType<OutSystems.Model.Logic.Nodes.IForEachNode>().Any(f => f.Label == label)) { continue; }
  var outs = a.Nodes.OfType<OutSystems.Model.Logic.Nodes.IAssignNode>().Where(n => n.Assignments.Any(s => s.Variable.Text == pl[1])).ToList();
  if (outs.Count != 1) { throw new Exception("output assign count " + outs.Count + " in " + pl[0]); }
  var outA = outs[0];
  var next = outA.Target;
@@ROOM_STRIP@@
  var fe = a.CreateNode<OutSystems.Model.Logic.Nodes.IForEachNode>();
  fe.HorizontalPosition = rx; fe.VerticalPosition = ry;
  outA.Target = fe;
  fe.Label = label;
  fe.SetRecordList(pl[2]);
  var blank = a.CreateNode<OutSystems.Model.Logic.Nodes.IAssignNode>();
  blank.HorizontalPosition = rx + 1828; blank.VerticalPosition = ry;
  blank.Label = "Blank sensitive columns";
  foreach (var f in pl[3].Split(';')) { var kv = f.Split('|'); blank.CreateAssignment(pl[2] + ".Current." + kv[0], kv[1]); }
  fe.CycleTarget = blank;
  blank.Target = fe;
  fe.Target = next;
  if (outA.Target != fe || fe.CycleTarget != blank || blank.Target != fe || fe.Target != next) { throw new Exception("splice failed in " + pl[0]); }
 }
@@LAYOUT@@
}'''

CATALOG = r'''eSpace => {
 var want = new HashSet<string>(new[] { @@NAMES@@ });
 var kws = new[] { @@KWS@@ };
 var o = new List<string>();
 foreach (var r in eSpace.References) {
  foreach (var en in r.Entities.OfType<OutSystems.Model.Data.IServerEntitySignature>()) {
   if (!want.Contains(en.Name)) { continue; }
   var hits = en.Attributes.Where(a => kws.Any(k => a.Name.ToLower().Contains(k))).Select(a => a.Name + ":" + a.DataType.ToString().Split((char)40)[0]).ToList();
   if (hits.Count > 0) { o.Add(r.Name + "/" + en.Name + " -> " + string.Join(", ", hits)); }
  }
 }
 throw new Exception(o.Count == 0 ? "T2R-READ: nothing found" : string.Join(((char)10).ToString(), o));
}'''

KEYWORDS = ["password", "secret", "token", "key", "hash", "hmac", "credential", "pwd", "cert", "private", "salt", "session",
            "auth", "content", "xml", "json", "binary", "blob", "payload", "email", "phone", "response", "query"]
L3_RX = re.compile(r"(?i)password|secret|token|api_?key|apihash|hash|hmac|credential|pwd|privatekey|private_key|salt|provider_key|jsonbinary|_xml$|^content$")


def _room(act, prev, nxt, sfx=""):
    """C# that makes room for one node between `prev` and `nxt` in an existing flow, keeping the developer's layout (the
    servicestudio-mcp-oml skill, "Inserting into an existing flow"): the row height is the flow's own spacing between the two (the
    1371 grid when they are closer than 600 or `nxt` is not below `prev`); every node at or below the insertion row moves down one
    row, in all columns; the new node takes the freed slot, at (rx<sfx>, ry<sfx>). Nothing else in the flow moves."""
    s = sfx
    return (f"  int row{s} = 1371; int rx{s} = {prev}.HorizontalPosition; int ry{s} = {prev}.VerticalPosition + row{s};\n"
            f"  if ({nxt} != null && {nxt}.VerticalPosition - {prev}.VerticalPosition >= 600) {{ row{s} = {nxt}.VerticalPosition - {prev}.VerticalPosition; "
            f"rx{s} = {nxt}.HorizontalPosition; ry{s} = {nxt}.VerticalPosition; }}\n"
            f"  foreach (var q{s} in {act}.Nodes.Where(z => z.VerticalPosition >= ry{s}).ToList()) {{ q{s}.VerticalPosition += row{s}; }}\n")


def _layout(names):
    return LAYOUT.replace("@@NAMES@@", ", ".join(cs(n) for n in names)) if names else ""


# ------------------------------------------------------------------ dump parsing
def parse_dump(text):
    """One unit of the compact server-action listing (### name, folder line, IN/OUT lines, N<i> node lines)."""
    lines = text.split("\n")
    name = lines[0][4:].strip() if lines and lines[0].startswith("### ") else ""
    d = {"name": name, "folder": "", "public": False, "ins": [], "outs": [], "nodes": {}, "order": []}
    cur = None
    for ln in lines[1:]:
        if ln.startswith("folder="):
            m = re.match(r"folder=(\S*)", ln)
            d["folder"] = m.group(1) if m else ""
            d["public"] = re.search(r"\bpublic=True\b", ln) is not None
        elif ln.startswith("IN "):
            n, _, t = ln[3:].partition(":")
            d["ins"].append((n.strip(), t.strip()))
        elif ln.startswith("OUT "):
            n, _, t = ln[4:].partition(":")
            d["outs"].append((n.strip(), t.strip()))
        else:
            m = re.match(r"N(\d+) (.*)$", ln)
            if m:
                cur = int(m.group(1))
                d["nodes"][cur] = m.group(2)
                d["order"].append(cur)
            elif cur is not None and ln.strip():
                d["nodes"][cur] += "\n" + ln  # a node whose text spans lines (a long condition or SQL)
    return d


def load_server_dumps(path):
    """{name: parsed dump} from a folder with server/*.txt, bulk/bulk-*.txt (every '### ' section) or both."""
    root = Path(path)
    res = {}
    files = list(root.glob("server/*.txt")) + list(root.glob("bulk/*.txt")) + (list(root.glob("*.txt")) if not (root / "server").is_dir() else [])
    for f in sorted(files):
        txt = f.read_text(encoding="utf-8")
        for part in re.split(r"^### ", txt, flags=re.M)[1:]:
            d = parse_dump("### " + part)
            if d["name"]:
                res[d["name"]] = d
    return res


def entities_of(type_text):
    t = re.sub(r" Record( List)?$", "", type_text or "")
    return [e.strip() for e in t.split(",") if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", e.strip())]


# ------------------------------------------------------------------ catalog
def cmd_gen_catalog(a):
    names = names_from(a)
    if not names and a.dumps:
        ents = set()
        for d in load_server_dumps(a.dumps).values():
            for _, t in d["outs"]:
                ents.update(e for e in entities_of(t) if e[:1].isupper() and not e.startswith("Search_"))
        names = sorted(ents)
    if not names:
        bad("give --names, --names-file or --dumps (the entities the dumps return are looked up)")
    emit(CATALOG.replace("@@NAMES@@", ", ".join(cs(n) for n in names)).replace("@@KWS@@", ", ".join(cs(k) for k in KEYWORDS)), a)


def cmd_catalog_from_scan(a):
    text = _enum_text(a.scan_output)   # a reads/<k>.txt the hook saved: the exceptionMessage, a list of text blocks or a JSON string
    strip, review = {}, {}
    for ln in text.split("\n"):
        m = re.match(r"\s*([^/]+)/(\S+) -> (.*)$", ln)
        if not m:
            continue
        ent = m.group(2)
        for item in m.group(3).split(","):
            attr, _, typ = item.strip().partition(":")
            typ = typ.strip()
            if not attr:
                continue
            blank = '""' if typ in ("Text", "Email", "Phone Number") else ("NullBinary()" if typ == "Binary Data" else None)
            if L3_RX.search(attr) and blank:
                strip.setdefault(ent, {})[attr] = {"type": typ, "blank": blank}
            else:
                review.setdefault(ent, {})[attr] = typ
    narrow = {}
    for spec in getattr(a, "narrow", None) or []:   # --narrow User=Id:Identifier,Name:Text : the attributes the callers use, with their types
        ent, eq, attrs = spec.partition("=")
        pairs = [x.strip().partition(":") for x in attrs.split(",") if x.strip()]
        if not (ent.strip() and eq and pairs and all(n.strip() and t.strip() for n, _, t in pairs)):
            bad(f"--narrow {spec!r}: expected Entity=Attr:Type,Attr:Type (types: {', '.join(sorted(NARROW_TYPES))})")
        unknown = sorted({t.strip() for _, _, t in pairs} - set(NARROW_TYPES))
        if unknown:
            bad(f"--narrow {spec!r}: unsupported type {unknown} (supported: {', '.join(sorted(NARROW_TYPES))})")
        narrow[ent.strip()] = {n.strip(): t.strip() for n, _, t in pairs}
    kept_narrow = False
    if not narrow:
        # A run of this command without --narrow must not drop the narrow section a run with it wrote: gen-narrow and leak-check's
        # unmapped-narrow check depend on it. Pass --narrow again (or edit the file) to change it.
        prior = _read_json_obj(a.out).get("narrow")
        if isinstance(prior, dict) and prior:
            narrow, kept_narrow = prior, True
    cat = {"strip": strip, "review": review,
           "note": "strip: columns that the producers blank (edit by hand: remove a column the product needs, add a missing one); review: sensitive-looking columns that were not selected"}
    if narrow:
        cat["narrow"] = narrow
        cat["note"] += "; narrow: per entity, the attributes (with types) a narrow output structure keeps: gen-narrow builds it, leak-check checks every one is mapped"
    Path(a.out).write_text(json.dumps(cat, indent=2), encoding="utf-8")
    out({"out": a.out, "stripEntities": {k: sorted(v) for k, v in strip.items()}, "reviewEntities": {k: sorted(v) for k, v in review.items()},
         "narrow": {k: sorted(v) for k, v in narrow.items()}, "narrowKeptFromThePreviousFile": kept_narrow})


# ------------------------------------------------------------------ gen-dump / gen-layout
def cmd_gen_dump(a):
    names = names_from(a)
    if not names:
        bad("give --names or --names-file")
    code = BULK.replace("@@NAMES@@", ", ".join(cs(n) for n in names))
    # a kind line after each header, as gen-dump-all writes it, so split-bulk files the section under <out-dir>/<kind>/
    code = _swap(code, [('  o.Add("### " + nm);', '  o.Add("### " + nm);\n  o.Add("kind=%s");' % ("client" if a.client else "server"))], "server dump")
    if a.client:  # IClientAction has the same IAction members (Folder, Public, Function, parameters, Nodes); not yet compiled live
        code = code.replace("eSpace.ServerActions.FirstOrDefault(", "eSpace.ClientActions.FirstOrDefault(")
    emit(code, a)


# Screens share the block template: IMobileScreen has the same InputParameters, LocalVariables, ScreenActions, DataActions,
# ScreenAggregates and widget tree, no Events and no OnParametersChanged, and adds Roles / AnonymousAccess. Not yet compiled live:
# when it fails, the screen falls back to the t2r-unit-dumper (T2R-DUMPER-FALLBACK) and the error goes in the change log.
SCREEN_SWAPS = [
    ("pr is IMobileBlock", "pr is IMobileScreen"),
    ("IMobileBlock blk = null", "IMobileScreen blk = null"),
    ("fl.Nodes.OfType<IMobileBlock>()", "fl.Nodes.OfType<IMobileScreen>()"),
    ('foreach (var x in blk.Events) { o.Add("EVENT " + x.Name); }',
     'o.Add("ROLES anonymous=" + blk.AnonymousAccess + " roles=" + string.Join(",", blk.Roles.Select(r => r.Name)));'),
    ('" params=" + dest(blk.OnParametersChanged.Destination) + ', ""),
]


# Traditional screens share the Traditional block template (compiled and run on a large module, 5 screens per call, with no
# widget errors): IWebScreen has the same Preparation, ScreenActions, parameters, variables and widget tree, plus Roles.
TRAD_SCREEN_SWAPS = [
    ("pr is IWebBlock", "pr is IWebScreen"),
    ("IWebBlock blk = null", "IWebScreen blk = null"),
    ("fl.Nodes.OfType<IWebBlock>()", "fl.Nodes.OfType<IWebScreen>()"),
    ('o.Add("flow=" + flowName + " public=" + blk.Public);',
     'o.Add("flow=" + flowName + " public=" + blk.Public + " roles=" + string.Join(",", blk.Roles.Select(r => r.Name)));'),
]


def screen_template(code, swaps=None):
    for old, new in (swaps or SCREEN_SWAPS):
        if old not in code:
            bad(f"the Reactive block template changed: {old!r} is not in it, so the screen variant cannot be built")
        code = code.replace(old, new)
    return code


SCRIPTS_LAMBDA = r'''eSpace => {
 var names = new[] { @@NAMES@@ };
 var o = new List<string>();
 foreach (var nm in names) {
  var s = eSpace.Scripts.FirstOrDefault(x => x.Name == nm);
  if (s == null) { o.Add("### " + nm + " NOT FOUND"); continue; }
  o.Add("### " + nm);
  o.Add("SCRIPT public=" + s.Public + " requires=" + string.Join(",", s.RequiredScripts.Select(r => r.Name)));
  o.Add(s.JavaScript ?? "");
 }
 throw new Exception(o.Count == 0 ? "T2R-READ: nothing found" : string.Join("\n", o));
}'''


def cmd_gen_dump_scripts(a):
    names = names_from(a)
    if not names:
        bad("give --names or --names-file (script names, as enum-to-units prints them)")
    code = SCRIPTS_LAMBDA.replace("@@NAMES@@", ", ".join(cs(n) for n in names))
    emit(_swap(code, [('  o.Add("### " + nm);', '  o.Add("### " + nm);\n  o.Add("kind=script");')], "script dump"), a)


def cmd_gen_dump_ui(a):
    names = names_from(a)
    if not names:
        bad("give --names or --names-file (block names; the lambda finds the flow itself)")
    tpl = Path(__file__).resolve().parent.parent / "reference" / "templates" / ("uidump-traditional.cs" if a.traditional else "uidump-reactive.cs")
    code = read(tpl).replace("@@TARGETS@@", ", ".join(cs(n) for n in names))
    if a.screens:
        code = screen_template(code, TRAD_SCREEN_SWAPS if a.traditional else SCREEN_SWAPS)
    code = _swap(code, [('  o.Add("### " + blk.Name);', '  o.Add("### " + blk.Name);\n  o.Add("kind=%s");' % ("screen" if a.screens else "block"))], "UI dump")
    emit(code, a)


MANIFEST = ".dumps-manifest.json"


def record_dump(path):
    """Note the sha256 of a dump file a tool wrote in <its folder>/.dumps-manifest.json, so build-packets can tell a dump the
    tools wrote from one edited by hand afterwards (an edited dump is what the analyst would audit instead of the module)."""
    path = Path(path)
    mf = path.parent / MANIFEST
    m = _read_json_obj(mf)   # a manifest that is not an object is started again, never indexed into
    m[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    mf.write_text(json.dumps(m, indent=1), encoding="utf-8")


def dump_state(path):
    """"ok" (a tool wrote it and it is unchanged), "changed" (a tool wrote it and it was edited since) or "unverified" (no tool
    recorded it: a dumper agent's file, or one written by hand)."""
    path = Path(path)
    m = read_json(path.parent / MANIFEST)
    if m is None:
        return "unverified"
    want = m.get(path.name) if isinstance(m, dict) else None
    if not want:
        return "unverified"
    try:
        return "ok" if hashlib.sha256(path.read_bytes()).hexdigest() == want else "changed"
    except OSError:
        return "unverified"


# ------------------------------------------------------------------ gen-dump-all: one read-only call per module
# The per-kind generators (gen-dump, gen-dump --client, gen-dump-ui [--screens] [--traditional], gen-dump-scripts) each repeat the
# same helpers (about 70 % of a 12 K-character lambda), and the manager types every lambda into its tool call. gen-dump-all builds
# ONE lambda per module from the same templates, with the helpers written once: blocks, screens, server actions, client actions
# and scripts. Each section is "### <unit>" then "kind=<kind>"; split-bulk writes it to <out-dir>/<kind>/<unit>.txt without the
# kind line, so every file reads exactly like a per-kind dump. The Reactive variant also prints a data action's and a screen
# aggregate's OnAfterFetch, an HTML element's tag and properties, an image's width and margins, an input's type and a table's
# OnSort (members checked against the Model API interfaces). If either variant does not compile on a module,
# quote the error and use the per-kind generators.
EXTRA_REACTIVE = [
    ('" fetch=" + a.Fetch + " out="', '" fetch=" + a.Fetch + " afterFetch=" + dest(a.OnAfterFetch.Destination) + " out="'),
    ('o.Add("SCREEN_AGGREGATE " + a.Name + " fetch=" + a.Fetch);', 'o.Add("SCREEN_AGGREGATE " + a.Name + " fetch=" + a.Fetch + " afterFetch=" + dest(a.OnAfterFetch.Destination));'),
    ('   var sc = w as ServiceStudio.Plugin.NRWidgets.ISwitch;', '   var sc = w as ServiceStudio.Plugin.NRWidgets.ISwitch;\n   var ah = w as ServiceStudio.Plugin.NRWidgets.IAdvancedHtml;'),
    ('   else if (sc != null) { line += " var=" + ex(sc.Variable); }',
     '   else if (sc != null) { line += " var=" + ex(sc.Variable); }\n   else if (ah != null) { line += " " + ah.Name + " tag=" + ah.Tag + " ext=" + xp(ah.ExtendedProperties); }'),
    ('" url=" + ex(im.Url); }', '" url=" + ex(im.Url) + " width=" + im.Width + " margin=" + im.MarginLeft + "/" + im.MarginTop; }'),
    ('else if (inp != null) { line += " " + inp.Name + " var=" + ex(inp.Variable)', 'else if (inp != null) { line += " " + inp.Name + " type=" + inp.InputType + " var=" + ex(inp.Variable)'),
    ('else if (tb != null) { line += " " + tb.Name + " source=" + ex(tb.Source)', 'else if (tb != null) { line += " " + tb.Name + " onsort=" + dest(tb.OnSort.Destination) + " source=" + ex(tb.Source)'),
]


def _swap(text, pairs, what):
    for old, new in pairs:
        if old not in text:
            bad(f"the {what} template changed: {old[:60]!r} is not in it, so gen-dump-all cannot be built")
        text = text.replace(old, new)
    return text


def _arr(names):
    return "new string[] { " + ", ".join(cs(n) for n in names) + " }"


# The flow's OnException handler (where a Security Exception or any other exception goes: NoPermission, InternalError, a redirect to
# Login) belongs to no unit, and a manager once spent four read lambdas finding it. The full Reactive dump prints each flow that has
# one as "### <Flow>" with kind=flow (split-bulk: <out-dir>/flow/<Flow>.txt). The node filter is a flow's
# GetAllDescendantsOfType<IActionNode>() whose Parent is the FlowExceptionHandler.
FLOW_HANDLERS = r'''
 foreach (var fl in eSpace.MobileFlows) {
  var fh = fl.GetAllDescendantsOfType<OutSystems.Model.Logic.Nodes.IActionNode>().Where(x => x.Parent != null && x.Parent.ToString().Contains("FlowExceptionHandler")).ToList();
  if (fh.Count == 0) { continue; }
  o.Add("### " + fl.Name);
  o.Add("kind=flow");
  o.Add("ON_EXCEPTION");
  jobs.Add((o.Count, fh));
 }
'''


PRINTER_MARK = " // @@NODES-PRINTER@@"


def combined_lambda(traditional, groups, flows=False):
    """One lambda for every unit of a module: the block loop and the screen loop of the UI template, the server (and client) action
    printer of BULK inline, the scripts, the flow handlers, then the template's shared node printer (it fills in the node lines of
    every screen and block action at the place each was listed). No helper but single-expression ones, which emit() inlines: the
    restricted sandbox allows neither delegate variables nor calls to them."""
    tpl = read(Path(__file__).resolve().parent.parent / "reference" / "templates" / ("uidump-traditional.cs" if traditional else "uidump-reactive.cs"))
    start = " foreach (var tspec in targets) {"
    head, loop = tpl[:tpl.index(start)], tpl[tpl.index(start):tpl.index(PRINTER_MARK)]
    printer = tpl[tpl.index(PRINTER_MARK):tpl.rindex(" throw new Exception")]
    if not traditional:
        loop = _swap(loop, EXTRA_REACTIVE, "Reactive UI dump")
    head = _swap(head, [(" var targets = new[] { @@TARGETS@@ };", " var blockTargets = %s;\n var screenTargets = %s;" % (_arr(groups["block"]), _arr(groups["screen"])))], "UI dump")
    bulk_body_start = "  foreach (var p in s.InputParameters)"
    act_body = BULK[BULK.index(bulk_body_start):BULK.rindex("\n }\n throw")]
    act_body = re.sub(r"\bex\(", "exn(", re.sub(r"\bar\(", "arn(", act_body))
    head += (' Func<OutSystems.Model.Expressions.IExpression, string> exn = x => x == null ? "null" : x.Text;\n'
             ' Func<IEnumerable<OutSystems.Model.IArgument>, string> arn = xs => string.Join(";", xs.Select(a => (a == null || a.Parameter == null ? "?" : a.Parameter.Name) + "=" + (a == null ? "null" : exn(a.Value))));\n')
    kind_line = lambda k: ('  o.Add("### " + blk.Name);', '  o.Add("### " + blk.Name);\n  o.Add("kind=%s");' % k)
    blocks = _swap(loop, [("in targets)", "in blockTargets)"), kind_line("block")], "UI dump")
    screens = _swap(loop, [("in targets)", "in screenTargets)"), kind_line("screen")] + (TRAD_SCREEN_SWAPS if traditional else SCREEN_SWAPS), "UI dump")

    def actions(var, coll, kind):
        return (" var %s = %s;\n foreach (var nm in %s) {\n  var s = eSpace.%s.FirstOrDefault(x => x.Name == nm);\n"
                '  if (s == null) { o.Add("### " + nm + " NOT FOUND"); continue; }\n  o.Add("### " + nm);\n  o.Add("kind=%s");\n'
                '  o.Add("folder=" + (s.Folder == null ? "" : s.Folder.Name) + " public=" + s.Public + " function=" + s.Function);\n%s\n }\n'
                % (var, _arr(groups[kind]), var, coll, kind, act_body))
    parts = [head, blocks, screens, actions("serverNames", "ServerActions", "server")]
    if not traditional:
        parts.append(actions("clientNames", "ClientActions", "client"))
    scr = SCRIPTS_LAMBDA[SCRIPTS_LAMBDA.index(" foreach (var nm in names) {"):SCRIPTS_LAMBDA.rindex(" throw new Exception")]
    scr = _swap(scr, [('  o.Add("### " + nm);', '  o.Add("### " + nm);\n  o.Add("kind=script");'), ("in names)", "in scriptNames)")], "script dump")
    parts.append(" var scriptNames = %s;\n" % _arr(groups["script"]) + scr)
    if flows and not traditional:
        parts.append(FLOW_HANDLERS)
    parts.append(printer)
    return "".join(parts) + ' throw new Exception(o.Count == 0 ? "T2R-READ: nothing found" : string.Join("\\n", o));\n}'


def cmd_gen_dump_all(a):
    run = Path(a.run_dir)
    if a.traditional:
        units = (jload(str(run / "traditional.json"), "traditional.json").get("units") or {})
        kinds = {n: u.get("kind") for n, u in units.items() if isinstance(u, dict)}
    else:
        kinds = jload(str(run / "unit-kinds.json"), "unit-kinds.json")
    only = set(names_from(a)) if (a.names or a.names_file) else None
    groups = {k: [] for k in ("block", "screen", "server", "client", "script")}
    for n, k in sorted(kinds.items()):
        if k in groups and (only is None or n in only):
            groups[k].append(n)
    if not any(groups.values()):
        bad("no unit to dump (check --names / --names-file against unit-kinds.json or traditional.json)")
    emit(combined_lambda(a.traditional, groups, flows=only is None), a)


def cmd_split_bulk(a):
    """Split the text a bulk-dump lambda threw ('### <unit>' sections) into <out-dir>/<unit>.txt."""
    text = read(a.result)
    try:  # a host-saved file wraps the text in {"exceptionMessage": "..."}
        j = json.loads(text)
        if isinstance(j, dict) and isinstance(j.get("exceptionMessage"), str):
            text = j["exceptionMessage"]
    except ValueError:
        pass
    parts = re.split(r"^### ", text, flags=re.M)[1:]
    if not parts:
        bad("no '### <unit>' section in the result: the lambda did not run to its end (read the result text for the compile or runtime error)")
    od = Path(a.out_dir)
    od.mkdir(parents=True, exist_ok=True)
    names, missing = [], []
    kinds = {}
    for p in parts:
        name = p.split("\n", 1)[0].strip()
        if name.endswith(" NOT FOUND"):
            missing.append(name[:-len(" NOT FOUND")])
            continue
        body = p.split("\n", 1)[1] if "\n" in p else ""
        m = re.match(r"kind=(\w+)\n?", body)
        dest = od
        if m:  # a kind line: one folder per kind (none added when --out-dir already is that kind's folder), the line itself dropped
            dest = od if od.name == m.group(1) else od / m.group(1)
            dest.mkdir(exist_ok=True)
            body = body[m.end():]
            kinds[m.group(1)] = kinds.get(m.group(1), 0) + 1
        (dest / (name + ".txt")).write_text("### " + name + "\n" + body.rstrip("\n") + "\n", encoding="utf-8")
        record_dump(dest / (name + ".txt"))
        first = pre_root(od) / dest.name / (name + ".txt") if dest.name in UNIT_KINDS else None
        if first is not None and not first.exists():  # the run's first dump of the unit, for ui-diff and later reviews
            first.parent.mkdir(parents=True, exist_ok=True)
            first.write_text("### " + name + "\n" + body.rstrip("\n") + "\n", encoding="utf-8")
        names.append(name)
    removed = forget_deleted(od, missing)
    out({"units": len(names), "outDir": str(od), "byKind": kinds, "notFound": missing, "widgetErrors": text.count("!!error"),
         "unresolvedBlockInstances": text.count("<UNRESOLVED>"), "chars": len(text),
         **({"removedFromUnits": removed, "note": "these units are gone from the module (an apply deleted them): removed from units.json "
             "and unit-kinds.json, their old dumps deleted, so dump-refresh, the gate and the packets no longer ask for them"} if removed else {})})


def _run_of_dumps(od):
    """The run folder whose Reactive dumps `od` is (<run>/dumps/reactive or one of its kind folders), else None. The Traditional dumps
    and any other folder give None: their units are not units.json's."""
    od = Path(od).resolve()
    for p in [od] + list(od.parents)[:2]:
        if p.name == "reactive" and p.parent.name == "dumps" and (p.parent.parent / "units.json").is_file():
            return p.parent.parent
    return None


def forget_deleted(od, missing):
    """A unit the module no longer has (a dump read answered `<unit> NOT FOUND`: an apply deleted it, a replaced stand-in or a converter
    leftover) leaves units.json and unit-kinds.json, and its dump files go, so it is never again a stale or missing dump (dump-refresh)
    or a unit to audit. Only for the run's own Reactive dumps; the names removed are kept under units.json "removedByRun". Returns
    the names removed."""
    run = _run_of_dumps(od) if missing else None
    if run is None:
        return []
    uj = run / "units.json"
    try:
        data = json.loads(uj.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    units = data.get("units") if isinstance(data, dict) else None
    if not isinstance(units, list):
        return []
    gone = [n for n in missing if n in units]
    if not gone:
        return []
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    data["units"] = [u for u in units if u not in gone]
    rem = data.get("removedByRun") if isinstance(data.get("removedByRun"), dict) else {}
    data["removedByRun"] = {**rem, **{n: stamp for n in gone}}
    _write_atomic(uj, json.dumps(data, indent=1))
    kp = run / "unit-kinds.json"
    try:
        kinds = json.loads(kp.read_text(encoding="utf-8"))
        if isinstance(kinds, dict) and any(n in kinds for n in gone):
            _write_atomic(kp, json.dumps({k: v for k, v in kinds.items() if k not in gone}, indent=1))
    except (OSError, ValueError):
        pass
    root = run / "dumps" / "reactive"
    for n in gone:
        for k in UNIT_KINDS:
            (root / k / f"{n}.txt").unlink(missing_ok=True)
    return gone


# Overlapping nodes: one read-only call over every action of the module (or the units named), listing each pair of nodes closer than
# about half a grid step in both directions, which Service Studio draws on top of each other. Comments are left out.
NODE_CHECK = r'''eSpace => {
 var only = new HashSet<string>(new string[] { @@NAMES@@ });
 var o = new List<string>();
 var groups = new List<(string, List<OutSystems.Model.Logic.Nodes.IActionNode>)>();
 foreach (var s in eSpace.ServerActions) { if (only.Count == 0 || only.Contains(s.Name)) { groups.Add((s.Name, s.Nodes.ToList())); } }
 foreach (var c in eSpace.ClientActions) { if (only.Count == 0 || only.Contains(c.Name)) { groups.Add((c.Name, c.Nodes.ToList())); } }
 foreach (var fl in eSpace.MobileFlows) {
  foreach (var sc in fl.Nodes.OfType<IMobileScreen>()) { if (only.Count == 0 || only.Contains(sc.Name)) { foreach (var sa in sc.ScreenActions) { groups.Add((sc.Name + "/" + sa.Name, sa.Nodes.ToList())); } } }
  foreach (var bl in fl.Nodes.OfType<IMobileBlock>()) { if (only.Count == 0 || only.Contains(bl.Name)) { foreach (var ba in bl.ScreenActions) { groups.Add((bl.Name + "/" + ba.Name, ba.Nodes.ToList())); } } }
 }
 foreach (var g in groups) {
  var nodes = g.Item2.Where(z => !(z is OutSystems.Model.Logic.Nodes.ICommentNode)).ToList();
  int i = 0;
  foreach (var p in nodes) {
   i++;
   foreach (var q in nodes.Skip(i)) {
    int dx = Math.Max(p.HorizontalPosition - q.HorizontalPosition, q.HorizontalPosition - p.HorizontalPosition);
    int dy = Math.Max(p.VerticalPosition - q.VerticalPosition, q.VerticalPosition - p.VerticalPosition);
    if (dx < 700 && dy < 500) {
     o.Add(g.Item1 + ": " + p.GetType().Name + " @" + p.HorizontalPosition + "," + p.VerticalPosition + " and " + q.GetType().Name + " @" + q.HorizontalPosition + "," + q.VerticalPosition);
    }
   }
  }
 }
 throw new Exception("NODE-CHECK " + o.Count + " overlapping pair(s)" + (o.Count == 0 ? "" : "\n" + string.Join("\n", o)));
}'''


def cmd_gen_leftovers(a):
    """The converter leftovers to delete (converter_leftovers.py), written to leftovers.json, and the lambda: the probe by default,
    the saving apply with --apply. Exit 1 when there is nothing to delete (no lambda)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import code_ref, converter_leftovers as L
    run = run_dir_of(a)
    if not run.is_dir():
        bad(f"no run folder at {run}")
    c = L.candidates(run)
    if c.get("error"):
        bad(c["error"])
    (run / "leftovers.json").write_text(json.dumps(c, indent=1, ensure_ascii=False), encoding="utf-8")
    res = {k: c[k] for k in ("source", "digest", "client", "server", "kept", "stillReferencedStandIns")}
    if c["stillReferencedStandIns"]:
        res["stillReferencedNote"] = ("converter mocks something still calls: each is a caller the repointing missed (an extended property, an "
                                      "argument, a condition) unless the change log says why it stays (a producer the user must add). "
                                      "getReferrers after the merge lists them.")
    if not c["client"] and not c["server"]:
        res["lambda"] = None
        out(res, 1)
    mode = "apply" if a.apply else "probe"
    if mode == "apply" and not L.probe_seen(run, c["digest"]):
        bad(f"run the probe first (gen-leftovers without --apply) and read its result: no probe of digest {c['digest']} since the last apply")
    code = L.lambda_text(c["client"], c["server"], mode)
    f = code_ref.write(run, f"gen-leftovers-{mode}", code)
    res.update({"mode": mode, "code": code_ref.MARKER + f.as_posix(), "file": str(f),
                "use": ("pass `code` as the applyModelApiCode code argument. The probe deletes in memory and throws the list: check its result "
                        "has no new validation error, then run gen-leftovers --apply." if mode == "probe" else
                        "pass `code` as the applyModelApiCode code argument; list every deleted unit in section 9 (render-report adds them).")})
    out(res)


def cmd_gen_node_check(a):
    emit(NODE_CHECK.replace("@@NAMES@@", ", ".join(cs(n) for n in names_from(a))), a)


def cmd_gen_layout(a):
    names = names_from(a)
    if not names:
        bad("give --names or --names-file")
    emit("eSpace => {" + _layout(names) + "}", a)


# ------------------------------------------------------------------ gen-enum / enum-to-units / baseline (cheaper survey)
# One read-only call instead of getScreenNames + getWebBlockNames + getActionNames + getScriptNames. Every construct here was compiled
# on the Reactive host in earlier runs (MobileFlows -> OfType<IMobileScreen|IMobileBlock>, ServerActions, ClientActions, Scripts). It
# ends in a throw, so it saves nothing and run_log.py does not log it.
ENUM_LAMBDA = r'''eSpace => {
 var o = new List<string>();
 foreach (var fl in eSpace.MobileFlows) {
  foreach (var s in fl.Nodes.OfType<IMobileScreen>()) o.Add("SCREEN|" + fl.Name + "|" + s.Name);
  foreach (var b in fl.Nodes.OfType<IMobileBlock>()) o.Add("BLOCK|" + fl.Name + "|" + b.Name);
 }
 foreach (var a in eSpace.ServerActions) o.Add("SERVER||" + a.Name);
 foreach (var a in eSpace.ClientActions) o.Add("CLIENT||" + a.Name);
 foreach (var s in eSpace.Scripts) o.Add("SCRIPT||" + s.Name);
 throw new Exception("### ENUM\n" + string.Join("\n", o));
}'''


# The Traditional survey in one read-only call (tens of seconds on a module of a few hundred units). It replaces
# getScreenNamesTraditional + getWebBlockNamesTraditional + getActionNames, which cost a slow call each and list the blocks of every
# referenced module too. Per unit: kind, flow, the screen's role set (screens that share a set share one ROLESET line: a screen can
# list a hundred roles) and a fingerprint (parameters, variables, screen
# actions, widgets, nodes, aggregates, SQL and JS nodes, server actions called, blocks used) that tells which units need a full
# Traditional read. Only the module's own flows are walked.
TRAD_SURVEY_LAMBDA = r'''eSpace => {
 var o = new List<string>();
 var sets = new Dictionary<string, int>();
 var roleLines = new List<string>();
 Func<IEnumerable<OutSystems.Model.Logic.Nodes.IActionNode>, string> fp = ns => "n=" + ns.Count() + " agg=" + ns.OfType<OutSystems.Model.Logic.Nodes.IAggregateNode>().Count() + " sql=" + ns.OfType<OutSystems.Model.Logic.Nodes.ISQLNode>().Count() + " js=" + ns.OfType<OutSystems.Model.Logic.Nodes.IJavaScriptNode>().Count() + " calls=" + string.Join(",", ns.OfType<OutSystems.Model.Logic.Nodes.IExecuteServerActionNode>().Select(n => n.Action == null ? "<null>" : n.Action.Name).Distinct().OrderBy(x => x));
 foreach (var fl in eSpace.WebFlows) {
  foreach (var s in fl.Nodes.OfType<IWebScreen>()) {
   var rs = string.Join(",", s.Roles.Select(r => r.Name).OrderBy(x => x));
   int id;
   if (!sets.TryGetValue(rs, out id)) { id = sets.Count; sets[rs] = id; roleLines.Add("ROLESET|R" + id + "|" + rs); }
   var nodes = (s.Preparation == null ? s.ScreenActions.SelectMany(a => a.Nodes) : s.Preparation.Nodes.Concat(s.ScreenActions.SelectMany(a => a.Nodes))).ToList();
   var ws = s.GetAllDescendantsOfType<OutSystems.Model.UI.Web.Widgets.IWebWidget>().ToList();
   var bis = ws.OfType<OutSystems.Model.UI.Web.Widgets.IWebBlockInstanceWidget>().Select(b => b.SourceBlock == null ? "<unresolved>" : b.SourceBlock.Name).Distinct().OrderBy(x => x);
   o.Add("SCREEN|" + fl.Name + "|" + s.Name + "|R" + id + "|in=" + s.InputParameters.Count() + " var=" + s.LocalVariables.Count() + " act=" + s.ScreenActions.Count() + " w=" + ws.Count + " " + fp(nodes) + " blocks=" + string.Join(",", bis));
  }
  foreach (var b in fl.Nodes.OfType<IWebBlock>()) {
   var nodes = (b.Preparation == null ? b.ScreenActions.SelectMany(a => a.Nodes) : b.Preparation.Nodes.Concat(b.ScreenActions.SelectMany(a => a.Nodes))).ToList();
   var ws = b.GetAllDescendantsOfType<OutSystems.Model.UI.Web.Widgets.IWebWidget>().ToList();
   var bis = ws.OfType<OutSystems.Model.UI.Web.Widgets.IWebBlockInstanceWidget>().Select(x => x.SourceBlock == null ? "<unresolved>" : x.SourceBlock.Name).Distinct().OrderBy(x => x);
   o.Add("BLOCK|" + fl.Name + "|" + b.Name + "||in=" + b.InputParameters.Count() + " var=" + b.LocalVariables.Count() + " act=" + b.ScreenActions.Count() + " w=" + ws.Count + " " + fp(nodes) + " blocks=" + string.Join(",", bis));
  }
 }
 foreach (var a in eSpace.ServerActions) o.Add("SERVER||" + a.Name + "||in=" + a.InputParameters.Count() + " out=" + a.OutputParameters.Count() + " " + fp(a.Nodes));
 foreach (var s in eSpace.Scripts) o.Add("SCRIPT||" + s.Name + "||");
 throw new Exception("### TRADSURVEY\n" + string.Join("\n", o) + "\n" + string.Join("\n", roleLines));
}'''


TEST_ACCOUNT_VAR = re.compile(r"^T2R_TEST_USER_(\w+)$")


def test_accounts(env=None):
    """Which test accounts the environment holds (SKILL.md section 0), by name only, never a value: "default" when T2R_TEST_USER and
    T2R_TEST_PASSWORD are both set, and the roles <ROLE> with both T2R_TEST_USER_<ROLE> and T2R_TEST_PASSWORD_<ROLE> set."""
    env = os.environ if env is None else env
    roles = sorted(m.group(1) for k in env if (m := TEST_ACCOUNT_VAR.match(k)) and env.get(k) and env.get(f"T2R_TEST_PASSWORD_{m.group(1)}"))
    return {"default": bool(env.get("T2R_TEST_USER") and env.get("T2R_TEST_PASSWORD")), "roles": roles}


def cmd_needs_login(a):
    """Whether the app asks for a sign-in: true when a Traditional screen is not open to Anonymous (traditional.json role sets).
    An empty role set counts as needing a sign-in. Without traditional.json the answer is "unknown". credentialsGiven: a test account
    is in the environment (test_accounts: T2R_TEST_USER / T2R_TEST_PASSWORD or a per-role pair), named, never printed."""
    tj = Path(a.run_dir) / "traditional.json"
    if not tj.is_file():
        out({"needsLogin": "unknown", "reason": "no traditional.json (run gen-enum --traditional + enum-to-units --traditional)"})
    d = jload(str(tj), "traditional.json")
    sets = d.get("roleSets") or {}
    acc = test_accounts()
    closed = sorted(n for n, u in (d.get("units") or {}).items()
                    if u.get("kind") == "screen" and "Anonymous" not in sets.get(u.get("roles"), []))
    given = acc["default"] or bool(acc["roles"])
    out({"needsLogin": bool(closed), "screensNeedingLogin": closed[:20], "count": len(closed),
         "credentialsGiven": given, "testAccountsInEnvironment": acc,
         **({} if given else {"note": "credentialsGiven covers the environment only: an account the user typed in this session is "
                                      "given too (the T2R_TEST_USER=... T2R_TEST_PASSWORD=... prefix of the drive.js command, SKILL.md § 1 step 6)"})})


# The platform modules Service Studio's conversion never asks to convert
PLATFORM_PRODUCERS = ("(System)", "Users", "OutSystemsChartsWeb", "RichWidgets", "OutSystemsUIWeb", "ECT_Provider", "EPA_Taskbox",
                      "PerformanceProbe")
PRODUCER_USAGE = r'''eSpace => {
 var platform = new HashSet<string>(new string[] { @@PLATFORM@@ });
 var o = new List<string>();
 var blockUses = eSpace.GetAllDescendantsOfType<OutSystems.Model.UI.Web.Widgets.IWebBlockInstanceWidget>().Select(w => (object)w.SourceBlock).Where(b => b != null).ToList();
 var dests = new List<object>();
 // every widget event (a link's ILinkOnClick, a button's IOnClick, ...) derives from IBuiltinEvent: a link alone is not an IOnClick
 foreach (var e in eSpace.GetAllDescendantsOfType<OutSystems.Model.UI.Web.Events.IBuiltinEvent>()) if (e.Destination != null) dests.Add(e.Destination);
 foreach (var n in eSpace.GetAllDescendantsOfType<OutSystems.Model.Logic.Nodes.IDestinationNode>()) if (n.Destination != null) dests.Add(n.Destination);
 var themes = new List<object>();
 if (eSpace.DefaultWebTheme != null) themes.Add(eSpace.DefaultWebTheme);
 foreach (var f in eSpace.WebFlows) if (f.Theme != null) themes.Add(f.Theme);
 var calls = eSpace.GetAllDescendantsOfType<OutSystems.Model.Logic.Nodes.IExecuteServerActionNode>().Select(n => (object)n.Action).Where(a => a != null).ToList();
 foreach (var r in eSpace.References) {
  var type = r.ModuleType.ToString();
  if (r.Kind != OutSystems.Model.Enumerations.ReferenceKind.eSpace || type != "WebResponsive") { o.Add(r.Name + " | not a producer to check (" + r.Kind + ", " + type + ")"); continue; }
  if (platform.Contains(r.Name)) { o.Add(r.Name + " | platform module: never converted"); continue; }
  var rb = new HashSet<object>(r.WebFlows.SelectMany(f => f.Nodes).OfType<IWebBlockSignature>());
  var rs = new HashSet<object>(r.WebFlows.SelectMany(f => f.Nodes).OfType<IWebScreenSignature>());
  var rt = new HashSet<object>(r.WebThemes);
  var ra = new HashSet<object>(r.ServerActions);
  int blocks = blockUses.Count(b => rb.Contains(b)), screens = dests.Count(d => rs.Contains(d)), th = themes.Count(t => rt.Contains(t)), images = r.Images.Count();
  int ui = blocks + screens + th + images;
  var verdict = ui > 0 ? "UI used: a producer to convert first (step 2a goes on with it)" : "no UI used: server-side producer, stays Traditional (never converted, never asked)";
  o.Add(r.Name + " | " + verdict + " | ui=" + ui + " (blocks " + blocks + ", screens " + screens + ", themes " + th + ", images " + images + ") | server: action calls " + calls.Count(a => ra.Contains(a)) + ", entities " + r.Entities.Count() + ", structures " + r.Structures.Count());
 }
 throw new Exception("### PRODUCERUSAGE " + eSpace.Name + "\n" + string.Join("\n", o));
}'''


def cmd_gen_producer_usage(a):
    """gen-producer-usage: the read-only lambda of the producer check (SKILL.md § 1 step 2a, reference/convert-producers-first.md). Run on
    the Traditional module (in an edit session that only reads), it prints one line per reference: a Traditional (`WebResponsive`, non
    extension) module that is not a platform module (PLATFORM_PRODUCERS) is a producer to convert first only when the module uses its UI:
    instances of its web blocks, links, buttons and other widget events and destination nodes that go to its screens, its theme as the module's or a flow's, or its images
    (every image of the reference counts: an image the module imports is taken as used). One whose server actions, entities, static
    entities or structures are all the module takes stays Traditional: a Reactive module references those directly. This is Service
    Studio's own rule. Step 2a runs before the run folder exists, so the lambda
    is printed (or saved to gen/ when a run folder exists) and its result is read as it comes back."""
    emit(PRODUCER_USAGE.replace("@@PLATFORM@@", ", ".join(json.dumps(n) for n in PLATFORM_PRODUCERS)), a)


STARTUP_QUESTION = "startup-question.json"


def _captured_json(fn):
    """The JSON object a command prints with out(), without exiting; {} when it printed none (or failed: bad() exits 2 and is re-raised
    by _capture, which we turn into {})."""
    try:
        return json.loads(_capture(fn) or "{}")
    except (SystemExit, ValueError):
        return {}


def cmd_startup_question(a):
    """startup-question: the run's one question to the user (SKILL.md § 1 step 6), written by the tool so the manager only posts it.
    It asks, in one message whose first line is `T2R-QUESTION:`, for what only the user can give and the run will need:
      - a test account, unless one is in the environment (T2R_TEST_USER / T2R_TEST_PASSWORD or a per-role pair), --account-given says
        the user typed one in this session, or traditional.json shows no screen needs a sign-in (unknown before the enumeration: asked);
      - the references missing-refs.json `ask` lists (missing-refs must have run: it reads validation.json);
      - the Service Studio write tools no settings file allows (permissions-check);
      - the domain, only when app-url finds none (askDomain).
    It writes <run>/startup-question.json (hook-protected): the apply guard holds every analyst, solver, reviewer and tester launch until
    that file exists and, when it asks something, until a main-agent message carried the T2R-QUESTION line. The question is the final
    message of a turn (a message in the middle of one may reach the user only as narration), and the run goes on with the answer.
    `ask: false` (nothing to ask) needs no message. Re-run it when missing-refs changes."""
    run = run_dir_of(a)
    if not run.is_dir():
        bad(f"no run folder at {run}: run reset-run first")
    refs_p = run / "missing-refs.json"
    if not refs_p.is_file():
        bad("no missing-refs.json: run `t2r_tools missing-refs --run-dir <run>` first (after the validation read), then startup-question")
    refs = _read_json_obj(refs_p)
    import run_scope
    module = run_scope._read_module(run)
    mod = (getattr(a, "module", None) or module.get("name") or "").strip()
    tmod = (getattr(a, "traditional_module", None) or module.get("traditional") or "").strip()
    items = []
    acc = test_accounts()
    login = "unknown"
    tj = run / "traditional.json"
    if tj.is_file():
        d = _read_json_obj(tj)
        sets = d.get("roleSets") or {}
        login = any(u.get("kind") == "screen" and "Anonymous" not in sets.get(u.get("roles"), [])
                    for u in (d.get("units") or {}).values() if isinstance(u, dict))
    account_needed = not (acc["default"] or acc["roles"] or getattr(a, "account_given", False) or login is False)
    if account_needed:
        items.append({"what": "account",
                      "text": "A test account for the runtime test: a low-privilege user that exists only for testing, never your own or "
                              "an admin account (the tester creates, edits and deletes records with it). Type it here as user and "
                              "password; it is used only for the test and never written to a file. Without one, sign in by hand in the "
                              "test's browser window when it opens."})
    ask_refs = refs.get("ask") if not refs.get("resolvedAt") else None
    if ask_refs:
        items.append({"what": "references", "text": str(ask_refs)})
    perms = _captured_json(lambda: cmd_permissions_check(argparse.Namespace(home=None, project_dir=None)))
    used, asked_before = _permission_evidence(run)
    # a tool that already ran in a run of this project needs no question (it was allowed then), and neither does one an earlier
    # startup question of the project named (the user answered it): only a deny or ask rule is still worth naming
    tools = [t for t in perms.get("missing", []) if t not in used and t not in asked_before] + perms.get("denied", []) + perms.get("asked", [])
    if tools:
        items.append({"what": "permissions",
                      "text": "Allow these tools in /permissions (or in settings.json), so the unattended run does not stop at a prompt: "
                              + ", ".join(tools) + (". A deny or ask rule names some of them: remove that rule." if perms.get("denied") or perms.get("asked") else ".")})
    url = {}
    if mod:
        url = _captured_json(lambda: cmd_app_url(argparse.Namespace(module=mod, traditional_module=tmod or None, url=None, domain=None,
                                                                    traditional_url=None, run_dir=str(run))))
    if not mod or url.get("askDomain", not url):
        items.append({"what": "domain",
                      "text": "The environment's domain the app is published on, as https://<host> (a Reactive app does not run on localhost)."})
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    note = None
    if [i["what"] for i in items] == ["permissions"]:
        # permissions alone never end the turn: a prompt for one of them waits for the user anyway, so the run goes on and names them
        note = items.pop()["text"]
    rec = {"at": stamp, "ask": bool(items), "items": [i["what"] for i in items], **({"permissionsNote": note} if note else {}),
           "accountGiven": bool(getattr(a, "account_given", False)), "needsLogin": login}
    if items:
        lines = [f"T2R-QUESTION: the run needs {len(items)} thing{'s' if len(items) > 1 else ''} only you can give. It waits for your "
                 "reply (one reply for all of them), then carries on by itself."]
        lines += [f"{i}. {x['text']}" for i, x in enumerate(items, 1)]
        lines.append("Defaults the run takes unless you object in the same reply: the user info keeps the Reactive template's behaviour "
                     "(name, Login / Logout, no My Info screen), and visual differences within the tolerance are not fixed.")
        rec["message"] = "\n".join(lines)
    _write_atomic(run / STARTUP_QUESTION, json.dumps(rec, indent=1))
    if items:
        out({**rec, "next": "post `message` exactly as it is as your FINAL message (its first line starts with T2R-QUESTION:) and end the "
                            "turn: a message in the middle of a turn may reach the user only as narration, which they cannot answer. The "
                            "run goes on when the answer arrives as the next prompt: a domain in it goes to `app-url --domain <as typed>`, "
                            "an account to the tester's T2R_TEST_USER=… T2R_TEST_PASSWORD=… prefix"})
    out({**rec, "next": "nothing to ask: no question and no end of turn; go on with the survey (enumeration and bulk dumps)"
                        + ("; say `permissionsNote` in one line as you go on (never as the final message of a turn)" if note else "")})


def _permission_evidence(run, days=7):
    """(write tools that ran in a run of this project in the last `days` days, the tools an earlier startup question of the project
    named). Both come from hook-written files (decision-log.jsonl, startup-question.json) of every run folder under t2r-runs/."""
    used, asked = set(), set()
    root = Path(run).parent.parent
    cutoff = time.time() - days * 86400
    for d in root.glob("*/run") if root.is_dir() else []:
        log = d / "decision-log.jsonl"
        try:
            if log.is_file() and log.stat().st_mtime >= cutoff:
                for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
                    if '"PostToolUse"' in line and "mcp__" in line:
                        m = re.search(r'"tool":\s*"(mcp__[^"]+)"', line)
                        if m and '"event": "PostToolUse"' in line:
                            used.add("mcp__servicestudio__" + m.group(1).rsplit("__", 1)[-1])
        except OSError:
            pass
        if d == Path(run):
            continue
        q = _read_json_obj(d / STARTUP_QUESTION)
        if "permissions" in (q.get("items") or []) and isinstance(q.get("message"), str):
            asked.update(re.findall(r"mcp__servicestudio__\w+", q["message"]))
    return used, asked


# addDependency is pre-approved by SKILL.md for the turn that starts the skill; § 2 runs again in later turns and rounds, where only a
# settings allow rule keeps an unwatched run from waiting at a prompt
WRITE_TOOLS = ("applyModelApiCode", "omlMerge", "startOmlEditSession", "addDependency")


def _permissions_of(path):
    """The `permissions` object of one Claude Code settings file, or None when the file is missing or not JSON."""
    d = read_json(path)
    if d is None:
        return None
    p = d.get("permissions") if isinstance(d, dict) else None
    return p if isinstance(p, dict) else {}


def _rule_names(perms, kind):
    return {r.strip() for _, p in perms for r in (p.get(kind) or []) if isinstance(r, str)}


def cmd_permissions_check(a):
    """Which of the Service Studio write tools (WRITE_TOOLS) no Claude Code settings file allows. The files read are the user's
    (<home>/.claude/settings.json and settings.local.json) and the project's (<project>/.claude/ of the same two names). A rule names a
    tool by its own name (`mcp__servicestudio__<tool>`) or by the server's (`mcp__servicestudio`, `mcp__servicestudio__*`). A deny or
    an ask rule wins over every allow rule and over `defaultMode: bypassPermissions` (Claude Code's order): a denied tool is in
    `denied` and a tool an ask rule names is in `asked`; neither is in `allowed`, and adding an allow rule does not help (the user
    removes that rule). Any other tool is allowed by an allow rule or by bypassPermissions, else it is in `missing`. Never fails:
    `ask` is true when any tool is missing, denied or asked, and § 1 step 6 names them in the startup question. Those files and rules
    are Claude Code's: under any other agent runtime nothing is checked (`ask` false, `runtime` names why), and that runtime's own
    permissions are the user's to set (README, Install)."""
    import runtime
    if not runtime.is_claude():
        out({"checked": [], "allowed": [], "missing": [], "denied": [], "asked": [], "ask": False, "runtime": runtime.name(),
             "note": "not Claude Code: its settings files are not this runtime's permissions, so nothing is checked; the user allows "
                     "the Service Studio write tools in the runtime's own permissions"})
    home = Path(a.home) if a.home else Path.home()
    project = Path(a.project_dir) if a.project_dir else project_dir()
    seen, perms = set(), []
    for base in (home, project):
        for name in ("settings.json", "settings.local.json"):
            f = base / ".claude" / name
            key = str(f.resolve()).lower()
            p = _permissions_of(f) if key not in seen else None
            seen.add(key)
            if p is not None:
                perms.append((str(f), p))
    names = lambda t: {f"mcp__servicestudio__{t}", "mcp__servicestudio", "mcp__servicestudio__*"}
    allow, deny, asks = (_rule_names(perms, k) for k in ("allow", "deny", "ask"))
    bypass = any(p.get("defaultMode") == "bypassPermissions" for _, p in perms)
    denied = [f"mcp__servicestudio__{t}" for t in WRITE_TOOLS if names(t) & deny]
    asked = [f"mcp__servicestudio__{t}" for t in WRITE_TOOLS if not names(t) & deny and names(t) & asks]
    allowed = [t for t in WRITE_TOOLS if not names(t) & (deny | asks) and (bypass or names(t) & allow)]
    missing = [f"mcp__servicestudio__{t}" for t in WRITE_TOOLS
               if t not in allowed and f"mcp__servicestudio__{t}" not in denied + asked]
    res = {"checked": [f for f, _ in perms], "allowed": allowed, "missing": missing, "denied": denied, "asked": asked,
           "ask": bool(missing or denied or asked)}
    if denied or asked:
        res["note"] = ("denied: a deny rule names the tool (or the whole server), so Claude Code refuses every call; asked: an ask rule "
                       "names it, so every call waits for the user. An allow rule does not override either: the user removes that rule "
                       "in /permissions")
    out(res)


BASE_URL = re.compile(r"^https?://[^/\s?#]+(?:/[^\s?#]*)?$", re.I)


URL_IN_TEXT = re.compile(r"https?://[^\s<>\"'`)\]]+", re.I)
LOCALS = ("localhost", "127.0.0.1", "[::1]")
NO_LOCAL = ("a Reactive app does not run on localhost (its client runtime answers \"Accessing through http://localhost is not "
            "supported. Please access the application using the hostname instead.\"): ask the user for the server's host name "
            "(in the startup question, section 1 step 6). A Traditional URL on localhost is fine")


def _host(url):
    m = re.match(r"^https?://([^/:?#]+|\[[^\]]+\])", url, re.I)
    return m.group(1).lower() if m else None


def _norm_url(u):
    return u.strip().rstrip(".,;:!").rstrip("/").lower()


def _human_prompts(transcript):
    """The text of every prompt the user TYPED in a main-session transcript (see _human_prompt_entries)."""
    for _, text in _human_prompt_entries(transcript):
        yield text


def _epoch(stamp):
    """An ISO 8601 transcript timestamp ("2026-11-03T10:00:00.123Z") as epoch seconds; None when it is not one."""
    if not isinstance(stamp, str):
        return None
    try:
        from datetime import datetime, timezone
        d = datetime.fromisoformat(stamp.strip().replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return None


def _entry_text(d, copilot):
    """("human", text) for a prompt the user TYPED, ("assistant", text) for the main agent's own message (Claude Code or Copilot CLI),
    else None (see _human_prompt_entries for what counts as typed)."""
    if not isinstance(d, dict):
        return None
    if copilot:
        # Copilot CLI: "user.message" for a prompt, "assistant.message" for the agent's reply; a subagent's event carries an agentId (or
        # a parentToolCallId on the reply), and an injected prompt a data.source
        data = d.get("data") if isinstance(d.get("data"), dict) else {}
        kind = {"user.message": "human", "assistant.message": "assistant"}.get(d.get("type"))
        if not kind or d.get("agentId") or data.get("agentId") or (kind == "human" and data.get("source")) or \
                (kind == "assistant" and data.get("parentToolCallId")):
            return None
        text = next((data[k] for k in ("content", "text", "message") if isinstance(data.get(k), str)), None)
        return (kind, text) if text and text.strip() else None
    if d.get("type") == "assistant" and isinstance(d.get("message"), dict) and not d.get("isSidechain"):
        c = d["message"].get("content")
        # one text block per line: a marker line that starts a block still starts a line
        text = c if isinstance(c, str) else "\n".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text") if isinstance(c, list) else ""
        return ("assistant", text) if text.strip() else None
    att = d.get("attachment") if d.get("type") == "attachment" and isinstance(d.get("attachment"), dict) else None
    if att is not None:
        # a message the user typed while the agent was working: Claude Code delivers it mid-turn as a queued_command attachment
        o = att.get("origin")
        if att.get("type") == "queued_command" and isinstance(o, dict) and o.get("kind") == "human" and isinstance(att.get("prompt"), str) \
                and att["prompt"].strip() and not d.get("isSidechain"):
            return "human", att["prompt"]
        return None
    if d.get("type") != "user" or d.get("isMeta"):
        return None
    origin = d.get("origin")
    if not (isinstance(origin, dict) and origin.get("kind") == "human"):
        return None
    c = (d.get("message") or {}).get("content")
    if isinstance(c, str):
        return "human", c
    if isinstance(c, list) and not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
        return "human", " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    return None


def _transcript_entries(transcript):
    """(kind, epoch time or None, text) in order, kind "human" or "assistant" (_entry_text)."""
    try:
        lines = Path(transcript).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    copilot = Path(transcript).name == "events.jsonl"
    for l in lines:
        try:
            d = json.loads(l)
        except ValueError:
            continue
        e = _entry_text(d, copilot)
        if e:
            data = d.get("data") if isinstance(d.get("data"), dict) else {}
            yield e[0], _epoch(d.get("timestamp") or data.get("timestamp")), e[1]


def _human_prompt_entries(transcript):
    """(epoch time or None, text) of every prompt the user TYPED in a main-session transcript. Claude Code: type "user", origin.kind
    "human", not isMeta, and no tool_result block; subagent hand-backs (origin "peer"), tool results, skill text and reminders are
    excluded. Copilot CLI (session-state/<session>/events.jsonl): a "user.message" event with no agentId and no data.source; a
    subagent's prompt and injected messages carry one of them (from probes, not yet a live run)."""
    for kind, at, text in _transcript_entries(transcript):
        if kind == "human":
            yield at, text


def _question_replies(transcript):
    """The first prompt the user typed after a main-agent message that asked the run's question (a line `T2R-QUESTION: ...`). The run
    does not stop to wait for the answer, so the manager's later messages come in between: they do not cancel the question."""
    asked = False
    for kind, _, text in _transcript_entries(transcript):
        if kind == "assistant":
            if re.search(r"^[ \t>*_-]*T2R-QUESTION:", text, re.M):
                asked = True
        elif asked:
            yield text
            asked = False


def _run_transcripts(run):
    """Main-session transcripts of this run, from the hook-written <run>/transcripts.jsonl, kept under ~/.claude/projects (Claude
    Code) or ~/.copilot/session-state (Copilot CLI)."""
    roots = [(Path.home() / ".claude" / "projects").resolve(), (Path.home() / ".copilot" / "session-state").resolve()]
    seen = []
    try:
        lines = (run / "transcripts.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return seen
    for l in lines:
        try:
            p = Path(json.loads(l).get("transcript") or "").resolve()
        except (ValueError, AttributeError, OSError):
            continue
        if p.suffix == ".jsonl" and any(r in p.parents for r in roots) and p.is_file() and p not in seen:
            seen.append(p)
    return seen


def prompt_after(run, since):
    """The newest prompt the user typed in one of the run's sessions after `since` (epoch seconds), as {"at", "text",
    "transcript"}; None when there is none. A prompt with no readable timestamp proves nothing and is skipped."""
    best = None
    for t in _run_transcripts(run):
        for at, text in _human_prompt_entries(t):
            if at is not None and at > since and text.strip() and (best is None or at > best["at"]):
                best = {"at": at, "text": text, "transcript": str(t)}
    return best


# A playbook placeholder such as `<Traditional app URL>` or `https://<domain>/<Module>/` is not a URL the user gave: it is cut out
# of the prompt before URLs are looked for (a real URL in angle brackets, `<https://host/>`, is kept).
PLACEHOLDER = re.compile(r"<(?!https?://)[^<>\n]{1,80}>|\{\{[^{}\n]{1,80}\}\}", re.I)
PLACEHOLDER_ARG = re.compile(r"[<>{}]")


def _without_placeholders(text):
    return PLACEHOLDER.sub(" ", text)


def _request_url(run, url):
    """The URL exactly as the user typed it in one of the run's sessions, or None."""
    want = _norm_url(url)
    for t in _run_transcripts(run):
        for text in _human_prompts(t):
            for u in URL_IN_TEXT.findall(_without_placeholders(text)):
                if _norm_url(u) == want:
                    return {"transcript": str(t), "typed": u.rstrip(".,;:!")}
    return None


PROJECT_FILE = "t2r-runs/project.json"  # <project>/t2r-runs/project.json: the environment's domain, one per project (every module, every run)


def _origin(url):
    """scheme://host[:port] of a URL, lower case."""
    m = re.match(r"^(https?)://([^/\s?#]+)", url.strip(), re.I)
    return f"{m.group(1).lower()}://{m.group(2).lower()}" if m else None


def _typed_domain(run, domain):
    """The domain as the user typed it in one of the run's sessions: a URL typed with its scheme and that host (the same scheme too,
    when --domain names one), a prompt that is the host name alone, or the host name in the reply to the run's T2R-QUESTION.
    {"domain": scheme://host, "typed", "transcript"}; refuses (exit 2) otherwise."""
    d = domain.strip().rstrip("/")
    if PLACEHOLDER_ARG.search(d):
        out({"error": f"--domain is a placeholder, not a domain: {domain}"}, 2)
    scheme = re.match(r"^https?://", d, re.I)
    full = d if scheme else "https://" + d
    if not BASE_URL.match(full) or "/" in full.split("://", 1)[1]:
        out({"error": f"--domain must look like https://host (no path): {domain}"}, 2)
    want, host = _origin(full), _host(full)
    bare = re.compile(r"(?<![\w.@/:-])" + re.escape(full.split("://", 1)[1]) + r"(?![\w-]|\.\w)", re.I)
    # Accepted: a URL typed with its scheme and this host; a prompt that is the host alone; the host in the reply to the run's
    # T2R-QUESTION. A host name met in passing (a file name, a service the user mentions) is not the app's domain.
    for t in _run_transcripts(run):
        for text in _human_prompts(t):
            text = _without_placeholders(text)
            for u in URL_IN_TEXT.findall(text):
                o = _origin(u)
                if o and (o == want if scheme else _host(u) == host):
                    return {"domain": o, "typed": u.rstrip(".,;:!"), "transcript": str(t)}
            if text.strip().strip(".,;:!\"'`").lower() == full.split("://", 1)[1].lower():
                return {"domain": want, "typed": full.split("://", 1)[1], "transcript": str(t)}
        for text in _question_replies(t):
            if bare.search(_without_placeholders(text)):
                return {"domain": want, "typed": full.split("://", 1)[1], "transcript": str(t)}
    out({"error": "the --domain is not in any prompt the user typed in this run's sessions (subagent, tool and page text do not "
                  "count); use it exactly as the user typed it, or ask the user for it in the startup question",
         "transcriptsChecked": [str(t) for t in _run_transcripts(run)]}, 2)


# The Service Studio MCP's searchApps tool, as Claude Code names it (directly registered, or through a plugin). Its result's top-level
# "environment" is the host Service Studio is connected to: the one the run publishes to.
SEARCH_APPS_TOOL = re.compile(r"^mcp__(?:plugin_[A-Za-z0-9_.-]+_)?servicestudio__searchApps$")
ENV_HOST = re.compile(r"^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*(?::\d{1,5})?$")


def _result_text(block):
    c = block.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _connected_environment(run):
    """The host Service Studio is connected to, from the newest searchApps result in the run's main-session transcripts:
    {"host", "at", "transcript"}, or None. The harness writes a tool result into the transcript, so the manager cannot make one up;
    only the top-level "environment" of the JSON result is read (an app or module name inside it is a string value and cannot stand in
    for it), and only a result whose tool_use the main agent made with that tool. Copilot CLI transcripts are not read (their tool
    events were never probed): there the domain is asked as before."""
    best = None
    for t in _run_transcripts(run):
        if t.name == "events.jsonl":
            continue
        try:
            lines = t.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        calls = set()
        for l in lines:
            try:
                d = json.loads(l)
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get("isSidechain"):
                continue
            c = (d.get("message") or {}).get("content") if isinstance(d.get("message"), dict) else None
            for b in c if isinstance(c, list) else []:
                if not isinstance(b, dict):
                    continue
                if d.get("type") == "assistant" and b.get("type") == "tool_use" and SEARCH_APPS_TOOL.match(str(b.get("name", ""))):
                    calls.add(b.get("id"))
                elif d.get("type") == "user" and b.get("type") == "tool_result" and b.get("tool_use_id") in calls and not b.get("is_error"):
                    try:
                        v = json.loads(_result_text(b))
                    except ValueError:
                        continue
                    env = v.get("environment") if isinstance(v, dict) else None
                    host = env.strip().lower() if isinstance(env, str) else ""
                    if ENV_HOST.match(host):
                        at = _epoch(d.get("timestamp")) or 0.0
                        if best is None or at >= best["at"]:
                            best = {"host": host, "at": at, "transcript": str(t)}
    return best


def _project_record(project):
    """t2r-runs/project.json as {"domain", ...} ({} when missing, unreadable or without a valid domain). A record an earlier version
    filled from the connected environment ("origin") is no domain the user typed: {} too, so it never stands before the user's appBaseUrl."""
    v = _read_json_obj(project)
    return v if isinstance(v.get("domain"), str) and _origin(v["domain"]) and not v.get("origin") else {}


def _save_project(project, rec):
    try:
        project.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    except OSError:
        pass


def _app_url_for(base, module):
    """<base>/<module>/, unless the user's URL already ends in the module."""
    base = base.rstrip("/")
    return base + "/" if base.lower().rsplit("/", 1)[-1] == module.lower() else f"{base}/{module}/"


def _typed_or_refuse(run, url, flag):
    if PLACEHOLDER_ARG.search(url):
        out({"error": f"{flag} is a placeholder, not a URL the user gave: {url}"}, 2)
    if not BASE_URL.match(url.strip()):
        out({"error": f"{flag} must look like https://host[/path]: {url}"}, 2)
    hit = _request_url(run, url)
    if hit is None:
        out({"error": f"the {flag} URL is not in any prompt the user typed in this run's sessions (subagent, tool and page text do not "
                      "count); use the URL exactly as the user typed it, or ask the user to give it in a message",
             "transcriptsChecked": [str(t) for t in _run_transcripts(run)]}, 2)
    return hit


def _traditional_of(rec):
    """The Traditional app URL saved in runtime-target.json ({} when none): drive.js reads "traditionalUrl" for the paired capture."""
    t = rec.get("traditionalUrl") if isinstance(rec, dict) else None
    return {"traditionalUrl": t, "traditionalHost": _host(t)} if isinstance(t, str) and BASE_URL.match(t) else {}


def _config_base():
    """appBaseUrl of the user's settings file (run_paths.runtime_config: ~/.t2r/runtime.json) without its trailing slash, or None when
    the file or the key is missing. A file that is not JSON, or an appBaseUrl that is not a URL, is an error the user fixes (exit 2)."""
    import run_paths
    RUNTIME_CONFIG = run_paths.runtime_config()
    if not RUNTIME_CONFIG.is_file():
        return None
    try:
        c = json.loads(RUNTIME_CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        out({"error": f"{RUNTIME_CONFIG} is not valid JSON ({e}); the user fixes it"}, 2)
    b = c.get("appBaseUrl") if isinstance(c, dict) else None
    if b is None:
        return None
    if not isinstance(b, str) or not BASE_URL.match(b.strip()):
        out({"error": f"appBaseUrl in {RUNTIME_CONFIG} must look like https://host[/path]; the user fixes it"}, 2)
    return b.strip().rstrip("/")


def cmd_app_url(a):
    """The app URL the runtime tester drives, in this order:
      --url <URL>   the URL the user gave in the request. Accepted only when it appears, as typed, in a prompt the user typed in one
                    of this run's sessions (hook-written transcripts.jsonl). Then it is saved to <run>/runtime-target.json (the
                    file guard keeps the manager from writing it) and drive.js allows its host.
      --domain <https://host>   the environment's domain, typed by the user (as a URL with that host or the bare host name). It is
                    saved for the whole project in <project>/t2r-runs/project.json (outside the run folder: every later run, of this
                    module or another, reuses it; the file guard keeps the manager from writing it).
      runtime-target.json   a URL accepted earlier in this run (reset-run carries the file into the module's next run).
      t2r-runs/project.json   the project's domain: <domain>/<module>/ and <domain>/<--traditional-module>/, saved to runtime-target.json.
      ~/.t2r/runtime.json   appBaseUrl, written once by the user.
      the connected environment   with none of the above, the environment Service Studio is connected to (the "environment" of the
                    newest searchApps result in the run's transcripts, _connected_environment): the run publishes there. It is
                    worked out again on every call and kept for this run only, in runtime-target.json with "source": "environment"
                    (drive.js allows its host): never in t2r-runs/project.json, so it is never taken for a domain the user typed and
                    never stands before the user's appBaseUrl.
      http://localhost   the default.
    A Reactive URL or domain on localhost is refused (NO_LOCAL): --url / --domain exit 2, and a saved or default one sets askDomain.
    The result is <base>/<module>/ (or the user's URL as is when it already ends in the module).
    --traditional-url <URL> (with or without --url, checked the same way, both may come from one prompt) saves the Traditional app's
    URL as "traditionalUrl" in the same file (<URL>/<--traditional-module>/ when that is given, else the URL as typed).
    "askDomain" is true when no domain is known (the default source): § 1 step 6 asks for it."""
    module = a.module.strip().strip("/")
    tmod = (getattr(a, "traditional_module", None) or "").strip().strip("/")
    if not module or "/" in module or "/" in tmod:
        out({"error": "--module and --traditional-module take the module name only"}, 2)
    run = run_dir_of(a)
    target = run / "runtime-target.json"
    import run_paths
    project = run_paths.project_of(run) / PROJECT_FILE
    saved = _read_json_obj(target)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    proj = _project_record(project)
    if not proj and saved.get("derivedFrom") == str(project):
        saved = {}   # derived from a project record that no longer counts (one an earlier version filled from the environment)
    fresh = bool(getattr(a, "domain", None))
    for opt, val in (("--url", a.url), ("--domain", getattr(a, "domain", None))):
        v = (val or "").strip()
        if v and (_host(v if "://" in v else f"http://{v}") or "") == "localhost":
            out({"error": f"{opt} {val}: {NO_LOCAL}"}, 2)
    if fresh:
        dhit = _typed_domain(run, a.domain)
        proj = {"domain": dhit["domain"], "typed": dhit["typed"], "transcript": dhit["transcript"], "savedAt": stamp}
        if project.parent.parent.is_dir():
            _save_project(project, proj)
    local_dom = lambda: _host(str(proj.get("domain") or "")) == "localhost"   # a project domain saved before the refusal
    known = lambda: {"domain": proj.get("domain"), "projectFile": str(project), "askDomain": local_dom(),
                     **({"localRefused": NO_LOCAL} if local_dom() else {})}
    trad_url = getattr(a, "traditional_url", None)
    if a.url or trad_url:
        hit = _typed_or_refuse(run, a.url, "--url") if a.url else None
        thit = _typed_or_refuse(run, trad_url, "--traditional-url") if trad_url else None
        rec = dict(saved)
        if hit:
            url = _app_url_for(hit["typed"], module)
            rec.update({"url": url, "host": _host(url), "source": "request", "typed": hit["typed"], "transcript": hit["transcript"], "savedAt": stamp})
            if not proj and project.parent.parent.is_dir():  # the first URL the user typed in the project gives its domain
                proj = {"domain": _origin(hit["typed"]), "typed": hit["typed"], "transcript": hit["transcript"], "savedAt": stamp}
                _save_project(project, proj)
        if thit:
            turl = _app_url_for(thit["typed"], tmod) if tmod else thit["typed"]
            rec.update({"traditionalUrl": turl, "traditionalTyped": thit["typed"], "traditionalTranscript": thit["transcript"], "traditionalSavedAt": stamp, "traditionalSource": "request"})
        elif tmod and proj and not _traditional_of(rec):  # the Traditional app lives on the same domain
            rec.update({"traditionalUrl": _app_url_for(proj["domain"], tmod), "traditionalModule": tmod, "traditionalTyped": proj["domain"],
                        "derivedFrom": str(project), "traditionalSavedAt": stamp, "traditionalSource": "request"})
        if run.is_dir():
            target.write_text(json.dumps(rec, indent=2), encoding="utf-8")
        if hit:
            out({**rec, "local": rec["host"] in LOCALS, **_traditional_of(rec), **known()})
        saved = rec
    typed = isinstance(saved.get("typed"), str) and BASE_URL.match(saved["typed"])
    if proj and (fresh or not typed or (tmod and not _traditional_of(saved))):
        # runtime-target.json derived from the project's domain: the same "request" source drive.js trusts, since the domain itself
        # was typed by the user (its transcript is kept in t2r-runs/project.json)
        dom = proj["domain"]
        rec = dict(saved)
        if fresh or not typed:
            url = _app_url_for(dom, module)
            rec.update({"url": url, "host": _host(url), "source": "request", "typed": dom, "transcript": proj.get("transcript"),
                        "derivedFrom": str(project), "savedAt": stamp})
        if tmod and (fresh or not _traditional_of(saved)):
            turl = _app_url_for(dom, tmod)
            rec.update({"traditionalUrl": turl, "traditionalModule": tmod, "traditionalTyped": dom, "derivedFrom": str(project),
                        "traditionalSavedAt": stamp, "traditionalSource": "request"})
        if run.is_dir():
            target.write_text(json.dumps(rec, indent=2), encoding="utf-8")
        url = rec.get("url") or _app_url_for(rec["typed"], module)
        out({"url": url, "host": _host(url), "local": _host(url) in LOCALS, "source": f"project domain ({project})" if not typed or fresh
             else f"request (saved in {target})", **_traditional_of(rec), **known()})
    if typed:
        url = _app_url_for(saved["typed"], module)
        local = _host(url) == "localhost"
        out({"url": url, "host": _host(url), "local": local, "source": f"request (saved in {target})", **_traditional_of(saved),
             "domain": proj.get("domain") or _origin(saved["typed"]), "projectFile": str(project), "askDomain": local,
             **({"localRefused": NO_LOCAL} if local else {})})
    config_base = _config_base()
    env = None if config_base else _connected_environment(run)
    if env and (_host("https://" + env["host"]) or "") == "localhost":
        env = None   # a Reactive app does not run on localhost (NO_LOCAL): the default below asks for the host name
    if env:
        # no URL or domain typed and no appBaseUrl: the environment Service Studio is connected to (the run publishes there)
        dom = "https://" + env["host"]
        rec = {k: v for k, v in saved.items() if k.startswith("traditional")}   # a Traditional URL the user typed stays
        rec.update({"url": _app_url_for(dom, module), "host": env["host"], "source": "environment", "environment": env["host"],
                    "transcript": env["transcript"], "savedAt": stamp})
        if tmod and not _traditional_of(saved):
            rec.update({"traditionalUrl": _app_url_for(dom, tmod), "traditionalModule": tmod, "traditionalSource": "environment",
                        "traditionalSavedAt": stamp})
        if run.is_dir():
            target.write_text(json.dumps(rec, indent=2), encoding="utf-8")
        out({"url": rec["url"], "host": env["host"], "local": False, "source": "environment (searchApps)", **_traditional_of(rec),
             "domain": dom, "domainFrom": "environment (searchApps)", "projectFile": str(project), "askDomain": False})
    if saved.get("source") == "environment" and run.is_dir():
        # an environment target of an earlier call or run, now superseded (an appBaseUrl, or no searchApps result): drive.js must
        # not allow its host any longer
        kept = {k: v for k, v in saved.items() if k.startswith("traditional") and saved.get("traditionalSource") != "environment"}
        if kept:
            target.write_text(json.dumps(kept, indent=2), encoding="utf-8")
        else:
            target.unlink(missing_ok=True)
        saved = kept
    trad = _traditional_of(saved)
    import run_paths
    base, source = "http://localhost", f"default: no URL in the request and no {run_paths.runtime_config()}"
    if config_base:
        base, source = config_base, str(run_paths.runtime_config())
    if tmod and not trad and not source.startswith("default"):
        trad = {"traditionalUrl": f"{base}/{tmod}/", "traditionalHost": _host(base)}  # TRAD_URL for drive.js (the user's config host)
    host = _host(base)
    out({"url": f"{base}/{module}/", "host": host, "local": host in LOCALS, "source": source, **trad,
         "domain": None if source.startswith("default") else _origin(base), "projectFile": str(project),
         "askDomain": source.startswith("default") or host == "localhost", **({"localRefused": NO_LOCAL} if host == "localhost" else {})})


def cmd_gen_enum(a):
    emit(TRAD_SURVEY_LAMBDA if a.traditional else ENUM_LAMBDA, a)


FP_NUM = re.compile(r"\b(in|out|var|act|w|n|agg|sql|js)=(\d+)")


def _fingerprint(text):
    """`in=0 var=2 ... calls=A,B blocks=X,Y` -> {"in": 0, ..., "calls": [...], "blocks": [...]}."""
    fp = {k: int(v) for k, v in FP_NUM.findall(text)}
    for key in ("calls", "blocks"):
        m = re.search(rf"\b{key}=(\S*)", text)
        fp[key] = [x for x in (m.group(1).split(",") if m else []) if x]
    return fp


def cmd_traditional_survey(a):
    """enum-to-units --traditional: the TRADSURVEY result -> <run>/traditional.json (units.json is the Reactive module's and
    is not touched). {"units": {name: {"kind", "flow", "roles": "R<n>" (screens), "fingerprint": {...}}}, "roleSets": {"R<n>": [...]},
    "flagged": {name: [reasons]}}. A unit is flagged for a full Traditional read when its fingerprint shows logic a conversion can
    lose: a call to an action that no longer exists (<null>), SQL or JS nodes, an unresolved block instance."""
    text = _enum_text(a.result)
    if "### TRADSURVEY" not in text:
        bad("no '### TRADSURVEY' section in the result: the gen-enum --traditional lambda did not run to its end (read the result for "
            "the compile error, then fall back to getScreenNamesTraditional / getWebBlockNamesTraditional / getActionNames)")
    units, sets, flagged = {}, {}, {}
    for line in text.split("### TRADSURVEY", 1)[1].splitlines():
        parts = line.strip().split("|")
        if len(parts) >= 3 and parts[0] == "ROLESET":
            sets[parts[1]] = [r for r in "|".join(parts[2:]).split(",") if r]
            continue
        if len(parts) != 5 or parts[0] not in ("SCREEN", "BLOCK", "SERVER", "SCRIPT") or not parts[2].strip():
            continue
        kind, flow, name, roles, fps = parts[0].lower(), parts[1], parts[2].strip(), parts[3], parts[4]
        u = {"kind": kind, "flow": flow}
        if roles:
            u["roles"] = roles
        if fps.strip():
            u["fingerprint"] = fp = _fingerprint(fps)
            why = [w for w, hit in (("calls an action that no longer exists", "<null>" in fp["calls"]),
                                    ("has SQL nodes", fp.get("sql", 0) > 0), ("has JavaScript nodes", fp.get("js", 0) > 0),
                                    ("has an unresolved block instance", "<unresolved>" in fp["blocks"])) if hit]
            if why:
                flagged[name] = why
        units[name] = u
    if not units:
        bad("the Traditional survey lists no screen, block or action")
    run = Path(a.run_dir)
    run.mkdir(parents=True, exist_ok=True)
    (run / "traditional.json").write_text(json.dumps({"units": units, "roleSets": sets, "flagged": flagged}, indent=1), encoding="utf-8")
    count = lambda k: sum(1 for u in units.values() if u["kind"] == k)
    out({"screens": count("screen"), "blocks": count("block"), "serverActions": count("server"), "scripts": count("script"),
         "roleSets": len(sets), "flagged": len(flagged), "wrote": str(run / "traditional.json")})


def _enum_text(p):
    text = read(p)
    for _ in range(3):  # a host-saved result: {"exceptionMessage": ...}, a list of text blocks, or a JSON string
        try:
            j = json.loads(text)
        except ValueError:
            break
        if isinstance(j, dict) and isinstance(j.get("exceptionMessage"), str):
            text = j["exceptionMessage"]
        elif isinstance(j, list):
            text = "\n".join(b.get("text", "") for b in j if isinstance(b, dict))
        elif isinstance(j, str):
            text = j
        else:
            break
    return text


def cmd_enum_to_units(a):
    if getattr(a, "traditional", False):
        return cmd_traditional_survey(a)
    text = _enum_text(a.result)
    if "### ENUM" not in text:
        bad("no '### ENUM' section in the result: the gen-enum lambda did not run to its end (read the result for the compile error, "
            "then fall back to getScreenNames / getWebBlockNames / getActionNames)")
    rows = {"SCREEN": [], "BLOCK": [], "SERVER": [], "CLIENT": [], "SCRIPT": []}
    flows = {}
    for line in text.split("### ENUM", 1)[1].splitlines():
        parts = line.strip().split("|")
        if len(parts) != 3 or parts[0] not in rows or not parts[2].strip():
            continue
        kind, flow, name = parts[0], parts[1].strip(), parts[2].strip()
        rows[kind].append(name)
        if flow:
            flows[name] = flow
    # scripts are units too: an audit reads their JavaScript (gen-dump-scripts), and an apply that names one is scoped to it
    units = list(dict.fromkeys(rows["SCREEN"] + rows["BLOCK"] + rows["SERVER"] + rows["CLIENT"] + rows["SCRIPT"]))
    if not units:
        bad("the enumeration lists no screen, block or action")
    run = Path(a.run_dir)
    run.mkdir(parents=True, exist_ok=True)
    doc = {"units": units}
    # the units applies created (register_created) keep their apply number: the audit that read them still covers them
    by = _read_json_obj(run / "units.json").get("createdByApply") or {}
    if isinstance(by, dict) and any(n in units for n in by):
        doc["createdByApply"] = {n: v for n, v in by.items() if n in units}
    (run / "units.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    rows = {k: list(dict.fromkeys(v)) for k, v in rows.items()}
    kinds = {n: k.lower() for k in ("SCRIPT", "CLIENT", "SERVER", "BLOCK", "SCREEN") for n in rows[k]}
    (run / "unit-kinds.json").write_text(json.dumps(kinds, indent=1), encoding="utf-8")
    (run / "screens.json").write_text(json.dumps(rows["SCREEN"], indent=1), encoding="utf-8")
    out({"units": len(units), "screens": len(rows["SCREEN"]), "blocks": len(rows["BLOCK"]), "serverActions": len(rows["SERVER"]),
         "clientActions": len(rows["CLIENT"]), "scripts": rows["SCRIPT"], "flows": flows,
         "wrote": [str(run / "units.json"), str(run / "screens.json"), str(run / "unit-kinds.json")]})


def snapshot_dirs(env=None):
    """The host's ServiceStudio.MCPServer folders: under %LOCALAPPDATA%\\Temp, %TEMP%, %TMP% (Windows), $TMPDIR (macOS: a per-user
    /var/folders/.../T), Python's tempfile.gettempdir() and /tmp, in that order, each once."""
    import tempfile
    env = os.environ if env is None else env
    roots = [env.get("LOCALAPPDATA") and Path(env["LOCALAPPDATA"]) / "Temp"] + [env.get(k) and Path(env[k]) for k in ("TEMP", "TMP", "TMPDIR")]
    roots += [Path(tempfile.gettempdir())] + ([Path("/tmp")] if os.name != "nt" else [])
    return list(dict.fromkeys(r / "ServiceStudio.MCPServer" for r in roots if r))


def snapshot_module(p):
    """The module name a <hash>-in.oml snapshot holds: its header is `OML<length>` then `|`-separated fields, the seventh being the
    module name (`11.0…|13.1…|155|<key>|<key>|True|ModuleA_Reactive|Converted from …`). The hash is a fresh id per read,
    so the name, not the file name, says whose snapshot it is. None when the header cannot be read."""
    try:
        with open(p, "rb") as f:
            head = f.read(4096)
    except OSError:
        return None
    if not head.startswith(b"OML"):
        return None
    fields = head.split(b"|")
    name = fields[6].decode("utf-8", "replace").strip() if len(fields) > 6 else ""
    return name if re.fullmatch(r"[\w .-]{1,200}", name) else None


def cmd_baseline(a):
    """The first read of a module makes the host write its snapshot <hash>-in.oml; copy the newest one OF THE NAMED MODULE (--module,
    read from the snapshot's header: a Traditional read writes one too, often later) to baseline/ and verify the copy. Not found:
    exit 3 with the folders searched and the fallback (SKILL.md § 1 step 5), never a reason to stop the run."""
    dirs = [Path(a.from_dir)] if a.from_dir else snapshot_dirs()
    now = time.time()
    found = sorted(((p.stat().st_mtime, p) for d in dirs if d.is_dir() for p in d.glob("*-in.oml") if now - p.stat().st_mtime <= a.max_age_min * 60),
                   reverse=True)
    named = [(t, p, snapshot_module(p)) for t, p in found]
    mine = [x for x in named if not a.module or (x[2] or "").lower() == a.module.lower()]
    if not mine:
        out({"found": False, "module": a.module, "searched": [str(d) for d in dirs],
             "recentSnapshots": [{"file": str(p), "module": m} for _, p, m in named[:10]],
             "fallback": "no snapshot of this module: log `unattended: baseline snapshot not found` with the folders searched and go on; "
                         "the run's first dumps (gen-dump-all, § 3: dumps/reactive.pre) are the pre-run record and the environment's "
                         "last published version is the restore point (§ 9 says so). If a read tool result names a folder, run "
                         "this again with --from <it>. Never search by hand and never guess where Service Studio runs"}, 3)
    src = mine[0][1]
    dst_dir = Path(a.run_dir) / "baseline"
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / ((a.module + "-baseline.oml") if a.module else src.name)
    import shutil
    shutil.copy2(src, dst)
    h = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    same = h(src) == h(dst)
    out({"found": True, "snapshot": str(src), "snapshotModule": mine[0][2], "copy": str(dst), "equal": same,
         "otherRecentSnapshots": [{"file": str(p), "module": m} for _, p, m in named if p != src][:5]}, 0 if same else 1)


# ------------------------------------------------------------------ scan
def blanks_attr(joined, ent, attr):
    return re.search(r"\.%s\.%s = " % (re.escape(ent), re.escape(attr)), joined) is not None


_NODE_HEAD = re.compile(r"[A-Z][A-Z_]+(?=[\[\s])")   # a node kind (IF, CALL_SERVER, SQL, ...): its text is no assignment


def _assignments(nodes, outn):
    """The right-hand sides of every assignment of `outn` in `nodes` (the dump's node texts, one per line; an ASSIGN node holds several
    assignments separated by `; `). A condition that compares the name (`If List = ...`) is no assignment and is left out."""
    res = []
    for line in nodes.split("\n"):
        body = line.strip()
        am = re.match(r"ASSIGN\[[^\]]*\]\s*", body)
        if am:
            body = body[am.end():]
        elif _NODE_HEAD.match(body):
            continue
        body = re.sub(r"\s*(?:[TF]?->\d+|cycle->\d+)\s*$", "", body)
        for seg in re.split(r";\s+(?=[\w.]+ = )", body):
            lhs, eq, rhs = seg.partition(" = ")
            if eq and lhs.strip() == outn:
                res.append(rhs)
    return res


def narrow_maps(nodes, outn):
    """One entry per assignment of the output `outn`: what it maps, read from its `<outn> = <source> mapTo { ... }` text in the dump
    ({entity: the set of attributes mapped, or None when the whole entity is mapped}), or None when that assignment has no mapTo (the
    whole record flows). `mapTo { Owner: Owner, User.Id: User.Id, User.Name: User.Name }` is {Owner: None, User: {Id, Name}}.
    The left side of each entry names the target, whose entity is a narrow structure when it has an attribute path. [] when the output
    is never assigned."""
    maps = []
    for rhs in _assignments(nodes, outn):
        m = re.search(r"\bmapTo \{([^}]*)\}", rhs)
        if not m:
            maps.append(None)
            continue
        res = {}
        for item in m.group(1).split(","):
            ent, dot, attr = item.split(":", 1)[0].strip().partition(".")
            if not ent:
                continue
            if not dot:
                res[ent] = None
            elif res.get(ent, set()) is not None:
                res.setdefault(ent, set()).add(attr.strip())
        maps.append(res)
    return maps


def narrow_map(nodes, outn):
    """What the output carries across ALL its assignments (an output can be assigned on several branches, and the one that sends the
    whole record decides): {entity: the set of attributes any assignment maps, or None when one maps the whole entity}; None when any
    assignment has no mapTo, or the output is never assigned with one (the whole record flows)."""
    maps = narrow_maps(nodes, outn)
    if not maps or any(m is None for m in maps):
        return None
    res = {}
    for m in maps:
        for ent, attrs in m.items():
            if attrs is None or res.get(ent, set()) is None:
                res[ent] = None
            else:
                res.setdefault(ent, set()).update(attrs)
    return res


def scan_server(dumps, catalog, trad_inputs=None):
    strip_cat = catalog.get("strip", {})
    findings, gate_plan, strip_plan, static = [], [], [], []

    def blanked(d):
        nodes = "\n".join(d["nodes"][i] for i in d["order"])
        for _, typ in d["outs"]:
            for e in entities_of(typ):
                if e in strip_cat and any(not blanks_attr(nodes, e, at) for at in strip_cat[e]):
                    return False
        return True
    covered = {n for n, d in dumps.items() if blanked(d)}

    def via_callee(d):
        """The output List is assigned from a call node whose action is itself blanked (the producer strips, the wrapper only forwards)."""
        nodes = "\n".join(d["nodes"][i] for i in d["order"])
        for m in re.finditer(r"\bList = (\w+)\.List", nodes):
            call = re.search(r"CALL_SERVER %s action=(\w+)" % re.escape(m.group(1)), nodes)
            if call and call.group(1) in covered:
                return True
        return False
    grew = True
    while grew:  # a wrapper of a wrapper
        grew = False
        for n_, d_ in dumps.items():
            if n_ not in covered and via_callee(d_):
                covered.add(n_)
                grew = True
    logout = set()

    def reach(name, seen=None):
        """The node texts of an action and of every server action it calls that has a dump (a wrapper and its producer)."""
        seen = set() if seen is None else seen
        if name in seen or name not in dumps:
            return []
        seen.add(name)
        own = [dumps[name]["nodes"][i] for i in dumps[name]["order"]]
        return own + [t for c in re.findall(r"CALL_SERVER \S+ action=(\w+)", "\n".join(own)) for t in reach(c, seen)]
    for name, d in sorted(dumps.items()):
        nodes = "\n".join(d["nodes"][i] for i in d["order"])
        if any(re.match(r"CALL_SERVER \S+ action=(?:User_Logout|Logout)\b", t) for t in reach(name)):
            logout.add(name)
        exposed = d["folder"] == "ExposedToClientSide"
        if exposed and not re.search(r"IF\[Role gate\]|\bCheck\w*Role\(", nodes):
            findings.append({"class": "exposed-no-gate", "unit": name, "evidence": "folder ExposedToClientSide, no If labelled Role gate and no Check…Role( call"})
            gate_plan.append(name)
        if exposed and not re.search(r"\bCheck\w*Role\(", nodes):
            # security-tampering.md rules 0 and 2: an identifier the client sends decides which record is read or written. When the
            # Traditional screen the action came from took the same identifier from the client (a screen input parameter), under the
            # same roles, the access is the Traditional app's own design: inherited, reported to the developer, never fixed with a new
            # role or other screen roles. Otherwise the conversion widened it, and the Traditional scoping comes back.
            used = [pn for pn, typ in d["ins"] if "Identifier" in typ and re.search(r"\b%s\b" % re.escape(pn), nodes)]
            if used and not re.search(r"\bGetUserId\(\)", nodes.replace("GetUserId() <> NullIdentifier()", "")):
                screen = name.split("_", 1)[0] if "_" in name else None
                tin = trad_inputs.get(screen) if (trad_inputs is not None and screen) else None
                if tin is not None and all(p in tin for p in used):
                    findings.append({"class": "id-input-inherited", "unit": name,
                                     "evidence": f"IN {', '.join(used)} selects the record, and the Traditional {screen} takes the same identifier "
                                                 "from the client under the same roles: the Traditional app's own design. Report it in § 9 "
                                                 "(Inherited from the Traditional design); do not add a role or change the screens' roles"})
                else:
                    findings.append({"class": "id-input-unscoped", "unit": name,
                                     "evidence": f"IN {', '.join(used)} (client-supplied identifier) selects the record, and "
                                                 + (f"the Traditional {screen} does not take it from the client" if tin is not None else
                                                    "there is no Traditional dump to compare with")
                                                 + ": scope the read as the Traditional unit did (a GetUserId() filter, or the value derived on "
                                                   "the server); never a new role"})
        for outn, typ in d["outs"]:
            ents = entities_of(typ)
            hit = {e: strip_cat[e] for e in ents if e in strip_cat}
            if not hit:
                continue
            missing = {e: [at for at in attrs if not blanks_attr(nodes, e, at)] for e, attrs in hit.items()}
            missing = {e: v for e, v in missing.items() if v}
            nar = narrow_map(nodes, outn)
            if nar:   # an entity the output maps by attributes is a narrow structure: it is clean when none of them is a sensitive one
                missing = {e: v for e, v in missing.items() if not (isinstance(nar.get(e), set) and nar[e].isdisjoint(v))}
            if not missing or name in covered:
                continue
            if outn == "List":   # a list never takes blanked columns (its EmptyListItem cannot be assigned): a narrow structure
                findings.append({"class": "unstripped-output", "unit": name,
                                 "evidence": f"OUT List returns {', '.join(missing)} with {sum(len(v) for v in missing.values())} sensitive "
                                             "column(s): give the output a narrow structure (gen-narrow), never blanked columns"})
            elif typ.endswith("Record") or typ.endswith("Record List"):
                findings.append({"class": "unstripped-output-manual", "unit": name,
                                 "evidence": f"OUT {outn} ({typ}) carries {', '.join(missing)}; its list expression must be given by hand to gen-strip"})
        if exposed:
            for pn, typ in d["ins"]:
                typ = re.sub(r"\s*\((?:optional|mandatory)\)\s*$", "", typ, flags=re.I)
                if not re.search(r" Record(?: List)?$", typ) or not entities_of(typ):
                    continue
                held = {pn}   # the input and the variables it is copied into (a record or its entity part, a list or its Current)
                for _ in range(3):
                    for v, src in re.findall(r"(?:^|;\s*|\]\s*)(\w+)\s*=\s*(\w+)(?:\.\w+)*(?=\s*(?:;|->|$))", nodes, re.M):
                        if src in held:
                            held.add(v)
                for m in re.finditer(r"CALL_SERVER \S+ action=(\w*(?:Create|Update|Save|Upsert|Store)\w*) args=([^\n]*)", nodes):
                    if any(re.search(r"=%s(?:\.\w+)*(?:;|\s|$)" % re.escape(h), m.group(2)) for h in held):
                        findings.append({"class": "client-record-write", "unit": name, "needsJudgement": True,
                                         "evidence": f"IN {pn} ({typ}), a record the browser sends, is written by {m.group(1)}: every attribute is "
                                                     "saved as sent, also those the screen does not edit (a Traditional page kept them on the "
                                                     "server). Judge it: read the record on the server by its Id and copy only the attributes "
                                                     "the screen edits; a new record takes its server-set attributes on the server"})
                        break
        for pn, typ in d["ins"]:
            if "Record List" in typ and "Ecosystem" in entities_of(typ):
                m = re.search(r"\b%s\.Current\.Ecosystem\.Tenant_Id" % re.escape(pn), nodes)
                if m:
                    findings.append({"class": "client-scope", "unit": name, "evidence": f"IN {pn} (client record list) decides the tenant: {m.group(0)}"})
        for i in d["order"]:
            t = d["nodes"][i]
            if t.startswith("SQL "):
                stmt = t.split("STMT=", 1)[-1]
                for m in re.finditer(r"ORDER BY\s+@(\w+)|os@(\w+)", stmt):
                    par = m.group(1) or m.group(2)
                    am = re.search(r"\b%s=([^;]*)" % re.escape(par), t.split("STMT=", 1)[0])
                    expr = (am.group(1) if am else "").strip()
                    in_names = [n_ for n_, _ in d["ins"]]
                    if expr.startswith("If(") and '"' in expr and not any(re.search(r",\s*%s\s*\)*\s*$" % re.escape(n_), expr) for n_ in in_names):
                        continue  # an If chain of literals: an allow-list mapping (the analyst still reads it)
                    base_par = re.match(r"(\w+)\.\w+$", expr)
                    if base_par and re.search(r"(?m)(?:^|[ ;])%s\.\w+ = " % re.escape(base_par.group(1)), nodes):
                        continue  # a field of an input structure that the action reassigns itself (rebuilt server-side)
                    findings.append({"class": "sql-inline", "unit": name, "evidence": f"SQL parameter {par} is expanded inline from {expr[:80] or '?'}"})
        simple = (not d["ins"] and not any(n.startswith(("SQL ", "JAVASCRIPT", "CALL_CLIENT")) for n in d["nodes"].values())
                  and all(re.match(r"CALL_SERVER \S+ action=ListRemove", n) for n in d["nodes"].values() if n.startswith("CALL_SERVER"))
                  and not any(e in strip_cat for _, t in d["outs"] for e in entities_of(t))
                  and not exposed)
        if simple:
            static.append(name)
    return findings, sorted(set(gate_plan)), strip_plan, static, logout


BUILTIN_ROLES = ("Anonymous", "Registered")


def trad_screen_roles(trad, s):
    """The role names of Traditional screen `s` (traditional.json), or None when it is no screen there."""
    u, sets = (trad.get("units") or {}).get(s), (trad.get("roleSets") or {})
    return sets.get(u.get("roles"), []) if isinstance(u, dict) and u.get("kind", "screen") == "screen" and u.get("roles") in sets else None


def client_callers(paths):
    """{server action: {"screens": {screen: (anonymous, [roles]) or None}, "other": [unit, ...]}}: the units whose Reactive dump calls
    the action directly (CALL_SERVER ... action=), screens with their ROLES line, every other caller (a block, a client action) apart."""
    res = {}
    for u, v in paths.items():
        if not isinstance(v, dict) or v.get("kind") not in ("screen", "block", "client"):
            continue
        try:
            t = Path(v["path"]).read_text(encoding="utf-8")
        except (OSError, KeyError, TypeError):
            continue
        roles = None
        if v["kind"] == "screen":
            m = re.search(r"^ROLES anonymous=(\w+) roles=(.*)$", t, re.M)
            roles = (m.group(1) == "True", [r.strip() for r in m.group(2).split(",") if r.strip()]) if m else None
        for x in set(re.findall(r"\bCALL_SERVER\b[^\n]*? action=(\w+)", t)):
            e = res.setdefault(x, {"screens": {}, "other": []})
            if v["kind"] == "screen":
                e["screens"][u] = roles
            else:
                e["other"].append(u)
    return res


def screen_guarded(gate_plan, dumps, callers, trad):
    """{action: why} for the gate-plan actions the platform already guards. Every server call a Reactive screen's own actions make goes
    through that screen's endpoint, which checks the screen's roles before the action starts (a signed-out call gets the platform's
    NotRegisteredException), so a gate inside the action adds nothing when: the action is not Public, every direct client caller is a
    screen (a block or a client action has no roles of its own), and each of those screens is closed to Anonymous and holds no role
    its Traditional screen did not have (no weaker than the Traditional access). Anything unknown (no ROLES line, no Traditional
    screen, no caller found) keeps the gate."""
    res = {}
    for n in gate_plan:
        c = callers.get(n)
        if dumps.get(n, {}).get("public") or not c or c["other"] or not c["screens"]:
            continue
        ok = True
        for s, rr in c["screens"].items():
            t = trad_screen_roles(trad, s)
            if rr is None or t is None or rr[0] or not rr[1] or "Anonymous" in rr[1] or any(r not in t for r in rr[1]):
                ok = False
                break
        if ok:
            roles = "; ".join(sorted({",".join(v[1]) for v in c["screens"].values()}))
            res[n] = (f"called only from {', '.join(sorted(c['screens']))}, whose roles ({roles}) the platform checks on every server "
                      "call the screen makes: no gate of its own")
    return res


def gate_conds(gate_plan, role_cond, trad, hosts=None, logout=()):
    """The gate plan's conditions: the Traditional roles, copied (security-tampering.md rule 0). --role-cond, when given, is used for
    every entry. Otherwise each action takes the roles of the Traditional screen its name starts with (converter wrappers are
    <Screen>_<Action>Srv), or, when that prefix is no screen (a block's action <Block>_<Action>Srv, a shared helper), of the screens
    that reach it (`hosts`: through their blocks, client actions and server callers in the Reactive dumps; the weakest requirement
    wins). The screen's custom roles become Check<Role>Role() calls; a screen open to Anonymous gets no gate; a Registered-only screen
    gets a sign-in check. A sign-in gate on a logout action ends the action instead of raising (an expired session must still log out
    cleanly). An action no Traditional screen accounts for gets cond null: gen-gate refuses it until you find the screen that calls it
    and copy its roles. No condition ever names a role the Traditional module does not have."""
    if role_cond:
        return {"G": {"cond": role_cond, "deny": "raise"}}, [[n, "G"] for n in gate_plan], []
    hosts = hosts or {}
    conds, entries, skipped = {}, [], []

    def screen_roles(s):
        return trad_screen_roles(trad, s)
    for n in gate_plan:
        roles = screen_roles(n.split("_", 1)[0]) if "_" in n else None
        via = None
        if roles is None and hosts.get(n):
            known = {s: screen_roles(s) for s in hosts[n]}
            known = {s: r for s, r in known.items() if r is not None}
            if known:
                anon = sorted(s for s, r in known.items() if "Anonymous" in r)
                signin = [s for s, r in known.items() if not [x for x in r if x not in BUILTIN_ROLES]]
                via = ", ".join((anon or sorted(known))[:5])
                roles = (["Anonymous"] if anon else ["Registered"] if signin
                         else sorted({x for r in known.values() for x in r if x not in BUILTIN_ROLES}))
        if roles is not None and "Anonymous" in roles:
            skipped.append({"action": n, "reason": ("its Traditional screen is open to Anonymous" if via is None else
                                                     f"it runs on screens open to Anonymous ({via})")
                                                    + ": no role gate; make sure it returns nothing sensitive"})
            continue
        custom = [r for r in (roles or []) if r not in BUILTIN_ROLES]
        if custom:
            cond = " or ".join(f"Check{r}Role()" for r in custom)
        elif roles:
            cond = "GetUserId() <> NullIdentifier()"
        else:
            cond = None
        deny = "end" if (cond == "GetUserId() <> NullIdentifier()" and n in logout) else "raise"
        key = next((k for k, v in conds.items() if v["cond"] == cond and v["deny"] == deny), None)
        if key is None:
            key = "NEEDS_ROLE" if cond is None else f"G{len(conds) + 1}"
            conds[key] = {"cond": cond, "deny": deny,
                          **({"why": "a logout: a caller whose session expired ends the action instead of getting an exception"}
                             if deny == "end" else {}),
                          **({"why": "no Traditional screen accounts for this action (none matches its name or reaches it). Find the "
                                     "Traditional screen that calls it and copy its roles: Check<Role>Role() for a custom role, "
                                     "GetUserId() <> NullIdentifier() for Registered. Never create a role or change a screen's roles"}
                             if cond is None else {})}
        entries.append([n, key])
    return conds, entries, skipped


UI_PATTERNS = [
    # a lambda that sets AnonymousAccess, or a dump's ROLES line with anonymous=True or the Anonymous role (case-sensitive: the line
    # itself starts "ROLES anonymous=", which is not a finding)
    ("anonymous-screen", re.compile(r"AnonymousAccess\s*=\s*true|\banonymous=True\b|\broles=[^\n]*\bAnonymous\b"), "screen reachable without a role"),
    ("escape-content-off", re.compile(r"EscapeContent\s*=\s*(false|[^;\n]*\bNo\b)", re.I), "Expression with EscapeContent off"),
    ("sensitive-client-variable", re.compile(r'CreateClientVariable\("([^"]*(?:Password|Token|Secret|ApiKey|Email|Phone|Hash)[^"]*)"', re.I), "ClientVariable with a sensitive-looking name"),
    ("js-built-from-values", re.compile(r'(?:\.JavaScript\s*=|SetArgumentValue\(javascript,)\s*"[^\n]*"\s*\+', re.I), "JavaScript built by concatenation"),
    ("js-eval", re.compile(r"\b(?:eval\s*\(|new Function\s*\(|setTimeout\s*\(\s*['\"]|innerHTML\s*=)"), "eval-like call in JavaScript"),
]


# RichWidgets blocks the converter leaves in place although the Reactive widget beside them already does their job (widget-mapping.md,
# "RichWidgets Blocks"; ui-widgets.md). Left in, they duplicate the sort indicator and handling, or attach a second date picker.
# The migration module's AnimatedLabel (OutSystemsReactiveMigration) keeps its root class `active` whatever the input holds, so its label
# sits floated over the value in every state, where the Traditional one is a placeholder while the input is empty and floats above the value
# once it has one (conversion-residuals.md, "Animated label over its value"). The fix that recipe gives marks each label's root with the
# class ANIMATED_LABEL_FIX from a script in the OnReady of the unit that holds the instances, so a unit whose dump names that class is fixed.
ANIMATED_LABEL = re.compile(r"\bsrc=AnimatedLabel\b")
ANIMATED_LABEL_FIX = "t2r-empty"
# A sign-in form that Enter no longer submits: a Traditional page is one HTML form whose default button Enter clicks; a Reactive Input
# outside a Form widget does nothing on Enter (seen on the sign-in screen of every converted app). An Input named or bound to a
# password, no Form in the unit and no script carrying ENTER_SUBMIT_FIX (conversion-residuals.md, "Enter no longer signs in").
PASSWORD_INPUT = re.compile(r"^\s*Input\b[^\n]*(?:\btype=Password\b|\bInput \w*Password\w*|\bvar=[\w.]*Password\b)", re.M | re.I)
FORM_WIDGET = re.compile(r"^\s*Form\b", re.M)
ENTER_SUBMIT_FIX = "t2rEnter"
# The script fixes Enter only from the unit's OnReady (the action the dump's LIFECYCLE line names ready=): from Preparation it runs before
# the inputs are drawn, finds none and attaches nothing. A dump with no LIFECYCLE line is taken as fixed.
LIFECYCLE_READY = re.compile(r"^LIFECYCLE\b[^\n]*\bready=(\S+)", re.M)
DUMP_SECTION = re.compile(r"^[A-Z][A-Z_]*\b", re.M)


def _dump_action(text, name):
    """The lines of SCREEN_ACTION <name> in a unit dump, up to the next section."""
    m = re.search(rf"^SCREEN_ACTION {re.escape(name)}\b[^\n]*\n", text, re.M)
    if not m:
        return ""
    end = DUMP_SECTION.search(text, m.end())
    return text[m.start():end.start() if end else len(text)]


def enter_fix_state(text):
    """'none' (no script carrying ENTER_SUBMIT_FIX), 'misplaced' (not in the unit's OnReady) or 'ok'."""
    if ENTER_SUBMIT_FIX not in text:
        return "none"
    life = LIFECYCLE_READY.search(text)
    if not life:
        return "ok"
    ready = life.group(1)
    return "ok" if ready != "-" and ENTER_SUBMIT_FIX in _dump_action(text, ready) else "misplaced"

LEFTOVER_BLOCKS = {
    "List_SortColumn": "the HeaderCell's SortAttribute and the table's OnSort sort the table (widget-mapping.md, List_SortColumn): remove the block",
    "Input_Calendar": "a Date / DateTime Input has its own picker (ui-widgets.md, DateTime Fields): remove the block",
    "Feedback_AjaxWait": "Reactive shows loading itself (widget-mapping.md, Feedback_AjaxWait): remove the block",
}


# Converter residues that compile clean and break behaviour, verified at runtime on a converted module. A finding names
# the unit; error-groups gives it to the Logic analyst with the errors, to close or explain (defect-categories.md, Completeness gaps).
LIFECYCLE_ACTIONS = {"Preparation", "OnInitialize", "OnReady", "OnRender", "OnParametersChanged", "OnDestroy", "PostbackHandler"}


def screen_actions(text):
    """{action name: its node lines} of the SCREEN_ACTION sections of a screen or block dump."""
    res = {}
    for m in re.finditer(r"^SCREEN_ACTION (\w+)[^\n]*\n((?:[ \t]+[^\n]*\n?)*)", text, re.M):
        res[m.group(1)] = m.group(2)
    return res


def residue_findings(unit, text):
    findings = []
    acts = screen_actions(text)
    # a loader copies the stored value over the variable an input is bound to: ClientSession.X = Client.X
    loaders = {n: sorted(set(re.findall(r"\bClientSession\.(\w+)\s*=\s*Client\.\1\b", body))) for n, body in acts.items()}
    loaders = {n: v for n, v in loaders.items() if v}
    for n, body in sorted(acts.items()):
        if n in LIFECYCLE_ACTIONS or n in loaders:
            continue
        for ld, vs in sorted(loaders.items()):
            # the server call carries the stored value as a member (`K=ClientSession.X`) or as the whole record (`ClientSession=ClientSession`,
            # the shape of a list screen's search): both read what the loader just copied over the typed value
            if re.search(r"\bCALL_CLIENT \S+ action=" + re.escape(ld) + r"\b", body) and re.search(r"\bCALL_SERVER\b[^\n]*\bClientSession\b", body):
                findings.append({"class": "session-overwrite", "unit": unit,
                                 "evidence": f"{n} calls {ld} (ClientSession.{vs[0]} = Client.{vs[0]}) before its server call: the value the user typed is "
                                             "replaced by the stored one (a search then sends no keyword). Remove the call when the "
                                             "action stores the value afterwards (SetSessionData); otherwise call the storing action instead"})
        if re.search(r"\bCALL_CLIENT Preparation action=Preparation\b", body) and re.search(r"\bCALL_(?:CLIENT|SERVER) (?!Preparation\b)\S+ action=", body):
            findings.append({"class": "submit-rerun-preparation", "unit": unit,
                             "evidence": f"{n} runs Preparation again after its action: the screen reloads its data and discards what the user "
                                         "typed but did not save (an export then loses an unsaved edit). Keep it only where the "
                                         "Traditional action re-rendered the page with fresh data"})
    return findings


LIST_MUTATION = re.compile(r"CALL_SERVER \w+ action=(ListAppendAll|ListAppend|ListRemove|ListInsert|ListClear)\b[^\n]*?\bList=([A-Za-z_]\w*)")
LIST_READS = {"Length", "Empty", "Count", "Current", "CurrentRowNumber"}   # members of a list that read it, never hand it back


def list_mutation_findings(dumps, client_calls=None):
    """`dumps`: {name: parsed server dump}. A server action that appends to, inserts into, removes from or clears a list it was GIVEN and
    never hands that list back works on a copy FOR A CLIENT CALLER: the change does not reach the screen (for example the loop body of
    a Traditional autocomplete that the converter moved into a server action). Between server actions a list is passed by reference and
    the caller sees the change, so an action only other server actions call is not flagged. An action counts as called by a client when it
    sits in ExposedToClientSide, when a screen, block or client-action dump calls it (`client_calls`, from client_called), or when no
    server action in `dumps` calls it. "Handed back" means an assignment of the list itself (or a plain field of it) to an output: a
    read (`Items.Length > 0`) is not. Its own aggregate lists, which it builds and returns, are not inputs and are not flagged."""
    findings = []
    server_called = {m.group(1) for d in dumps.values() for t in d["nodes"].values() for m in re.finditer(r"CALL_SERVER \S+ action=(\w+)", t)}
    for name, d in sorted(dumps.items()):
        given = {n for n, t in d["ins"] if "List" in t}
        if not given:
            continue
        # a client caller: the folder made for them, a call in a screen, block or client-action dump, or no server action calling it
        # (an entry point). Only server actions calling it, from the same module: the list is passed by reference, so no finding.
        reachable = d["folder"] == "ExposedToClientSide" or name in (client_calls or ()) or name not in server_called
        if not reachable:
            continue
        outs = {n for n, _ in d["outs"]}
        handed = set()
        for node in d["nodes"].values():
            am = re.match(r"ASSIGN\[[^\]]*\]\s*(.*?)\s*(?:[TF]?->\d+|cycle->\d+)?\s*$", node, re.S)
            for seg in re.split(r";\s+(?=[\w.]+ = )", am.group(1)) if am else []:
                lhs, eq, rhs = seg.partition(" = ")
                rhs = rhs.strip()
                if not eq or lhs.strip().split(".")[0] not in outs:
                    continue
                for g in given:
                    field = re.fullmatch(r"%s\.(\w+)" % re.escape(g), rhs)   # the list itself or a plain field of it, not an expression
                    if rhs == g or (field and field.group(1) not in LIST_READS):
                        handed.add(g)
        for node in d["nodes"].values():
            m = LIST_MUTATION.match(node)
            if not m or m.group(2) not in given or m.group(2) in handed:
                continue
            lst = m.group(2)
            findings.append({"class": "list-mutated-on-server", "unit": name,
                             "evidence": f"{m.group(1)} on its input list {lst}, which no output gives back: the server changes a copy and the "
                                         "screen never sees it. Do it on the client: the screen action that holds the list calls the "
                                         f"client {m.group(1)} (build the list inline there), and the server action stops taking the list"})
    return findings


# A script library a converted script or JavaScript node uses, and whether the module provides it. Reactive loads no jQuery:
# window.jQuery is undefined there, so a script that needs it throws "jQuery is not defined".
JQUERY_DEFINES = re.compile(r"jQuery JavaScript Library|window\.jQuery\s*=|\bjQuery\s*=\s*(?:function|window)|\bdefine\(\s*['\"]jquery['\"]", re.I)
LIBRARIES = [("jQuery", re.compile(r"\bjQuery\b|(?<![\w.$])\$\s*\(|\$\.(?:fn|ajax|each|extend)\b"), JQUERY_DEFINES)]
# a script named as the library itself (jquery, jQuery-3.6.0.min, Converted_jquery_min), not a plugin of it (jQuery_Cookie)
LIBRARY_NAME = r"^(?:Converted_)?{lib}(?:[-_.]?v?\d[\w.-]*)?(?:[-_.]min)?(?:\.js)?$"
JS_ARGUMENT = re.compile(r"\bjavascript\s*=", re.I)
# A widget line as the UI dumps write it (reference/templates/uidump-*.cs): an even indentation of 2+ spaces, the widget type, then
# the end of the line, or a space and either `key=` or the widget's name (possibly empty) followed by ` key=` or the end of the line.
# A continuation line of a multi-line expression (`    MyWidget.Id + "..."`, `    Total + 1`) is none of these.
WIDGET_HEAD = re.compile(r"( {2,})([A-Z][A-Za-z]*)(?:$| (?:\w+=|\w* \w+=|\w* *$|!!error))")


def is_widget_line(line, max_indent=None):
    """True when `line` is a widget line of a dump (WIDGET_HEAD), indented at most `max_indent` spaces when given."""
    m = WIDGET_HEAD.match(line)
    return bool(m) and len(m.group(1)) % 2 == 0 and (max_indent is None or len(m.group(1)) <= max_indent)


_CONTINUES = ("+", "-", "*", "/", "(", ",", "=", "<", ">", "&", "|")


def javascript_arguments(text):
    """The text of every `Javascript=` argument in a dump (the script a JS or jQuery block of a pattern library takes): its expression
    from after the `=` to its end, across the continuation lines it spans. Quoted pieces (`""` inside one is a quote) and what joins
    them are read; the expression ends at a `;` that starts the next argument, at ` events=`, or at a line break outside quotes that
    is followed by a blank line, the next section, or a real widget line no deeper than a child of the widget that holds the argument
    (is_widget_line): a continuation line that merely starts with a capitalised name (`    MyWidget.Id + "..."`) does not end it."""
    res = []
    for m in JS_ARGUMENT.finditer(text):
        i = j = m.end()
        q, n = False, len(text)
        own = text[text.rfind("\n", 0, m.start()) + 1:m.start()]
        base = len(own) - len(own.lstrip(" "))
        limit = base + 2 if base >= 2 else None   # the holder's children are one level (2 spaces) deeper
        while j < n:
            c = text[j]
            if c == '"':
                q = not q
            elif not q:
                if c == ";" and re.match(r"\s*\w+\s*=", text[j + 1:j + 120]):
                    break
                if text.startswith(" events=", j):
                    break
                if c == "\n":
                    nxt = text[j + 1:].split("\n", 1)[0]
                    prev = text[text.rfind("\n", 0, j) + 1:j].rstrip()
                    # a line that ends in an operator is continued by the next one, whatever that one looks like
                    joined = prev.endswith(_CONTINUES) or re.search(r"\b(?:and|or|not)$", prev, re.I)
                    if not nxt.strip() or nxt.startswith("### ") or (not joined and is_widget_line(nxt, limit)):
                        break
            j += 1
        res.append(text[i:j])
    return res


def supplied_libraries(dumps):
    """The LIBRARIES a referenced module supplies: a `dependency: <producer>.<element> added` line in the run's change log (the run of
    <run>/dumps/reactive, or <run>/dumps) whose element is named as the library itself."""
    try:
        here = Path(dumps).resolve()
        log = next((d / "changelog.md" for d in (here.parent, here.parent.parent) if (d / "changelog.md").is_file()), None)
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines() if log else []
    except OSError:
        return set()
    found = set()
    for line in lines:
        m = re.match(r"\s*[-*]?\s*dependency:\s*(\S+)\s+added\b", line, re.I)
        if m:
            el = m.group(1).rstrip(".,;:").split(".", 1)[-1]
            found |= {lib for lib, _, _ in LIBRARIES if re.match(LIBRARY_NAME.format(lib=lib), el, re.I)}
    return found


def dependency_findings(texts, supplied=()):
    """texts: {unit: (kind, dump text)} for every screen, block, client action and script. A unit that uses a library no script of the
    module defines is a finding (the platform provides none of them). `texts` may also be a list of (unit, (kind, text)) pairs, so a
    name used by two kinds is checked under each."""
    findings = []
    items = sorted(texts.items() if isinstance(texts, dict) else texts)
    for lib, uses, defines in LIBRARIES:
        if lib in supplied:
            continue
        provided = [u for u, (k, t) in items if k == "script" and (defines.search(t) or re.match(LIBRARY_NAME.format(lib=lib), u, re.I))]
        if provided:
            continue
        for u, (k, t) in items:
            # A script unit is code throughout. In a screen or block, code is a JavaScript node, an inline script, or the `Javascript`
            # argument of a block instance (the JS and jQuery blocks of the pattern libraries). That argument spans several dump lines
            # and only the first carries its name, so its whole text is read (javascript_arguments), and nothing else of its line:
            # another argument or a plain expression (`"Amount in $ ("`) is text, not code.
            if k == "script":
                code = t
            else:
                code = "\n".join(javascript_arguments(t) + [l for l in t.splitlines() if not JS_ARGUMENT.search(l) and (
                    "javascript" in l.lower() or "<script" in l.lower() or "expressionContent" in l)])
            if uses.search(code):
                findings.append({"class": "missing-script-dependency", "unit": u,
                                 "evidence": f"uses {lib}, which no script of the module defines and the Reactive runtime does not load: supply "
                                             "it from the Traditional module or the platform install, required before its consumers"})
    return findings


def scan_ui(paths, trad_dumps=None):
    """Pattern findings over the Reactive screen, block and client-action dumps. With the Traditional dumps folder: a table or list
    whose Traditional empty-message text appears nowhere in the Reactive unit (dropped by the converter)."""
    findings = []
    for unit, p in sorted(paths.items()):
        try:
            text = Path(p).read_text(encoding="utf-8")
        except OSError:
            continue
        for cls, rx, what in UI_PATTERNS:
            m = rx.search(text)
            if m:
                findings.append({"class": cls, "unit": unit, "evidence": f"{what}: {m.group(0)[:100]}"})
        for m in re.finditer(r"^\s*Form (\S*) style=\"([^\"\n]*\bcard\b[^\"\n]*)\"", text, re.M):
            findings.append({"class": "form-card-style", "unit": unit,
                             "evidence": f"Form {m.group(1) or '?'} has Style \"{m.group(2)}\": the OutSystems UI default draws a bordered card "
                                         "box; unless the Traditional screen showed a card here, set the Style to empty"})
        findings += residue_findings(unit, text)
        for blk in sorted(set(BLOCK_SRC.findall(text)) & set(LEFTOVER_BLOCKS)):
            findings.append({"class": "leftover-block", "unit": unit, "evidence": f"{text.count('src=' + blk)} {blk} instance(s): {LEFTOVER_BLOCKS[blk]}"})
        if ANIMATED_LABEL.search(text) and ANIMATED_LABEL_FIX not in text:
            findings.append({"class": "animated-label", "unit": unit,
                             "evidence": f"{len(ANIMATED_LABEL.findall(text))} AnimatedLabel instance(s) and no script setting {ANIMATED_LABEL_FIX}"})
        enter_fix = enter_fix_state(text) if PASSWORD_INPUT.search(text) and not FORM_WIDGET.search(text) else "ok"
        if enter_fix == "none":
            findings.append({"class": "enter-submit", "unit": unit,
                             "evidence": "a password Input with no Form around it and no script carrying " + ENTER_SUBMIT_FIX + ": Enter does not submit"})
        elif enter_fix == "misplaced":
            findings.append({"class": "enter-submit", "unit": unit,
                             "evidence": "the script carrying " + ENTER_SUBMIT_FIX + " is not in the OnReady of the unit: it runs before the inputs "
                                         "are drawn and attaches nothing, so Enter still does not submit; move it to the OnReady"})
        if trad_dumps:
            tp = next(iter(sorted(Path(trad_dumps).glob(f"*/{unit}.txt"))), None)
            try:
                ttext = tp.read_text(encoding="utf-8") if tp else ""
            except OSError:
                ttext = ""
            for lit in sorted(set(re.findall(r'\bempty="((?:[^"]|"")+)"', ttext))):
                if lit not in text:
                    findings.append({"class": "lost-empty-text", "unit": unit,
                                     "evidence": f"Traditional empty message \"{lit[:80]}\" is not in the Reactive unit: show it when the list is empty "
                                                 "(an If on <list>.Empty with that Text after the table)"})
    return findings


def ui_hosts(paths):
    """{action: [screens]}: the screens whose dump reaches the action, through the blocks they use (src=), the client actions they
    call and the server actions those call (action=), transitively. Read from the Reactive dumps of the paths file."""
    text = {}
    for u, v in paths.items():
        try:
            text[u] = Path(v["path"]).read_text(encoding="utf-8")
        except (OSError, KeyError, TypeError):
            continue
    edges = {u: set(re.findall(r"\baction=(\w+)", t)) | set(BLOCK_SRC.findall(t)) for u, t in text.items()}
    res = {}
    for s in [u for u, v in paths.items() if isinstance(v, dict) and v.get("kind") == "screen"]:
        seen, todo = set(), [s]
        while todo:
            u = todo.pop()
            for x in edges.get(u, ()):
                if x not in seen:
                    seen.add(x)
                    todo.append(x)
        for x in seen:
            res.setdefault(x, []).append(s)
    return {k: sorted(v) for k, v in res.items()}


def cmd_scan(a):
    catalog = jload(a.catalog, "catalog") if a.catalog else {"strip": {}}
    dumps = load_server_dumps(a.dumps)
    if not dumps:
        bad(f"no server dumps under {a.dumps} (expected server/*.txt or bulk/*.txt with '### name' sections)")
    trad_inputs = None
    if getattr(a, "traditional_dumps", None):  # {Traditional unit: its input parameter names}, for the inherited-design check
        trad_inputs = {}
        for f in Path(a.traditional_dumps).glob("*/*.txt"):
            try:
                head = f.read_text(encoding="utf-8").split("\n")
            except OSError:
                continue
            trad_inputs[f.stem] = {m.group(1) for ln in head for m in [re.match(r"IN (\w+):", ln)] if m}
    findings, gate_plan, strip_plan, static, logout = scan_server(dumps, catalog, trad_inputs)
    paths = jload(a.paths, "paths file") if a.paths else dump_paths(a.dumps)  # split-bulk's <kind>/<unit>.txt folders need no paths file
    calls = client_called(paths) if paths else (set(), {}, [])
    findings += list_mutation_findings(dumps, calls[0] if any(calls[1].values()) else None)
    ui, hosts, guarded = [], {}, {}
    trad = jload(a.traditional_json, "traditional.json") if getattr(a, "traditional_json", None) else {}
    if paths:
        # every kind folder is read on its own: a screen and a client action (or a block and a script) sharing a name are both scanned
        entries = ([(n, v.get("kind"), v.get("path")) for n, v in paths.items() if isinstance(v, dict)] if a.paths
                   else [(n, k, p) for k, n, p in dump_files(a.dumps)])
        for kind in ("screen", "block", "client"):
            ui += scan_ui({n: p for n, k, p in entries if k == kind and p}, getattr(a, "traditional_dumps", None))
        ui.sort(key=lambda f: f["unit"])
        texts = []
        for n, k, p in entries:
            if k in ("screen", "block", "client", "script") and p:
                try:
                    texts.append((n, (k, Path(p).read_text(encoding="utf-8"))))
                except OSError:
                    pass
        ui += dependency_findings(texts, supplied_libraries(a.dumps) if getattr(a, "dumps", None) else ())
        hosts = ui_hosts(paths)
        if not a.role_cond:  # security-digest.md, exposed surface item 1: a screen's roles guard the server calls it makes
            guarded = screen_guarded(gate_plan, dumps, client_callers(paths), trad)
            gate_plan = [n for n in gate_plan if n not in guarded]
            findings = [f for f in findings if not (f["class"] == "exposed-no-gate" and f["unit"] in guarded)]
    res = {"serverUnits": len(dumps), "findings": findings + ui,
           "byClass": {c: sum(1 for f in findings + ui if f["class"] == c) for c in sorted({f["class"] for f in findings + ui})},
           "gatePlan": gate_plan, "stripPlan": strip_plan, "static": static}
    conds, entries, skipped = gate_conds(gate_plan, a.role_cond, trad, hosts, logout)
    res["gateConds"] = conds
    res["gateSkipped"] = skipped
    res["screenGuarded"] = [{"action": n, "why": w} for n, w in sorted(guarded.items())]
    if a.out_dir:
        od = Path(a.out_dir)
        od.mkdir(parents=True, exist_ok=True)
        (od / "scan.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
        (od / "gate-plan.json").write_text(json.dumps({"conds": conds, "entries": entries, "skipped": skipped,
                                                       "screenGuarded": res["screenGuarded"]}, indent=2), encoding="utf-8")
        (od / "strip-plan.json").write_text(json.dumps(strip_plan, indent=2), encoding="utf-8")
        (od / "static-units.json").write_text(json.dumps(static, indent=2), encoding="utf-8")
    out(res, 0 if not findings else 1)


# ------------------------------------------------------------------ gen-gate / gen-strip
def _body(code):
    """The statements of a generated `eSpace => { ... }` lambda, so two of them can run as blocks of one."""
    return code[code.index("{") + 1:code.rindex("}")]


def cmd_gen_gate(a):
    if getattr(a, "strip_plan", None) and not jload(a.strip_plan, "strip plan"):
        a = argparse_copy(a, strip_plan=None)   # the scan no longer plans strips of a list (a narrow structure instead): nothing to splice
    if getattr(a, "strip_plan", None):  # gates and strips as one apply: each lambda's body in its own block (no name clash)
        gate = _capture(lambda: cmd_gen_gate(argparse_copy(a, strip_plan=None, print=True, json=False)))
        strip = _capture(lambda: cmd_gen_strip(argparse_copy(a, plan=a.strip_plan, print=True, json=False, names=None, names_file=None, helpers_only=False)))
        emit("eSpace => {\n {" + _body(gate) + " }\n {" + _body(strip) + " }\n}", a)
    plan = jload(a.plan, "gate plan")
    conds, entries = plan.get("conds"), plan.get("entries")
    if not (isinstance(conds, dict) and isinstance(entries, list) and entries):
        bad(f"{a.plan}: expected {{conds: {{key: {{cond, deny}}}}, entries: [[name, key], ...]}} with at least one entry")
    for n, k in entries:
        if k not in conds:
            bad(f"entry {n!r} uses the undefined condition key {k!r}")
    unset = [n for n, k in entries if not (isinstance(conds[k].get("cond"), str) and conds[k]["cond"].strip())]
    if unset:
        bad(f"no role condition chosen for {unset[:10]} (gate-plan.json cond is null): {conds.get('NEEDS_ROLE', {}).get('why', 'set cond')}")
    if a.scoped:
        if len(entries) > 20:
            bad("--scoped is for short lists (20 or fewer): a longer one is better audited whole in the first loop")
        body = []
        for n, k in entries:
            body.append(_gate_scoped(n, conds[k], a.exception, a.message))
        code = ("eSpace => {\n var ex = eSpace.UserExceptions.FirstOrDefault(e => e.Name == %s) ?? eSpace.CreateUserException(%s);\n" % (cs(a.exception), cs(a.exception))
                + "\n".join(body) + "\n}")
        emit(code, a)
    keys = sorted(conds)
    code = (GATE.replace("@@PLAN@@", ", ".join("new[] { %s, %s }" % (cs(n), cs(k)) for n, k in entries))
            .replace("@@EXC@@", cs(a.exception)).replace("@@MSG@@", cs(os_text(a.message)))
            .replace("@@CONDS@@", ", ".join("{ %s, %s }" % (cs(k), cs(conds[k]["cond"])) for k in keys))
            .replace("@@NOOP@@", ", ".join(cs(k) for k in keys if conds[k].get("deny") == "end"))
            .replace("@@ROOM@@", _room("a", "start", "old").rstrip("\n"))
            .replace("@@LAYOUT@@", ""))
    emit(code, a)


def argparse_copy(a, **over):
    import argparse
    return argparse.Namespace(**{**vars(a), **over})


def _capture(fn):
    """What a generator prints (its --print output), without exiting."""
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            fn()
        except SystemExit as e:
            if e.code not in (0, None):
                raise
    return buf.getvalue().strip()


def os_text(msg):
    """An OutSystems text literal: the exception message is an expression, so the text needs its own quotes."""
    m = str(msg)
    return m if len(m) >= 2 and m[0] == m[-1] == '"' else '"' + m.replace('"', "'") + '"'


def _gate_scoped(name, c, exc, msg):
    v = re.sub(r"\W", "_", name)
    deny = ("var d_%s = a_%s.Nodes.OfType<OutSystems.Model.Logic.Nodes.IEndNode>().First();" % (v, v) if c.get("deny") == "end" else
            "var d_%s = a_%s.CreateNode<OutSystems.Model.Logic.Nodes.IRaiseExceptionNode>(); d_%s.HorizontalPosition = rx_%s + 1828; d_%s.VerticalPosition = ry_%s; d_%s.Exception = ex; d_%s.SetExceptionMessage(%s);" % (v, v, v, v, v, v, v, v, cs(os_text(msg))))
    return (" var a_%s = eSpace.ServerActions.Named(%s);\n var s_%s = a_%s.Nodes.OfType<OutSystems.Model.Logic.Nodes.IStartNode>().First();\n var o_%s = s_%s.Target;\n"
            % (v, cs(name), v, v, v, v) + _room("a_" + v, "s_" + v, "o_" + v, "_" + v) +
            " var g_%s = a_%s.CreateNode<OutSystems.Model.Logic.Nodes.IIfNode>(); g_%s.HorizontalPosition = rx_%s; g_%s.VerticalPosition = ry_%s; s_%s.Target = g_%s;\n"
            " g_%s.Label = \"Role gate\"; g_%s.SetCondition(%s);\n %s\n"
            " g_%s.TrueTarget = o_%s; g_%s.FalseTarget = d_%s;\n if (s_%s.Target != g_%s || g_%s.TrueTarget != o_%s || g_%s.FalseTarget != d_%s) { throw new Exception(%s); }"
            % (v, v, v, v, v, v, v, v, v, v, cs(c["cond"]), deny, v, v, v, v, v, v, v, v, v, v, cs("splice failed in " + name)))


def cmd_gen_strip(a):
    plan = jload(a.plan, "strip plan")
    if not (isinstance(plan, list) and plan):
        bad(f"{a.plan}: expected a non-empty list of {{action, outVar, list, fields: [[path, value], ...]}}")
    only = set(names_from(a))
    ent = []
    for p in plan:
        if only and p["action"] not in only:
            continue
        if a.helpers_only and p.get("exposed"):
            continue
        ent.append(p)
    if not ent:
        bad("the plan has no entry after filtering")
    code = (STRIP.replace("@@PLAN@@", ", ".join("new[] { %s, %s, %s, %s }" % (cs(p["action"]), cs(p.get("outVar", "List")), cs(p.get("list", "List")),
                                                                              cs(";".join(f"{path}|{val}" for path, val in p["fields"]))) for p in ent))
            .replace("@@ROOM_STRIP@@", _room("a", "outA", "next").rstrip("\n"))
            .replace("@@LAYOUT@@", ""))
    emit(code, a)


# ------------------------------------------------------------------ gen-narrow
# The attribute types a narrow structure can hold (catalog.json `narrow`, catalog-from-scan --narrow). {ent} is the entity's C# variable.
# The declared type is checked here only; the structure's attribute takes the type the entity's own attribute has (an Identifier is the
# entity's own `Id` or a foreign key to ANOTHER entity, whose identifier type differs).
NARROW_TYPES = {"Identifier": "{ent}.IdentifierType", "Text": "eSpace.TextType", "Integer": "eSpace.IntegerType",
                "Long Integer": "eSpace.LongIntegerType", "Boolean": "eSpace.BooleanType"}
ASSIGN_NODE = re.compile(r"ASSIGN\[([^\]]*)\]\s*(.*?)\s*(?:->\d+)?\s*$", re.S)


CLIENT_KINDS = ("screen", "block", "client")


def client_called(paths):
    """(the names every screen, block and client action dump calls through `action=`, those units by kind, the client units whose dump
    cannot be read). One place for "what the client calls", so leak-check and gen-narrow cannot disagree."""
    called, unreadable = set(), []
    client = {k: sorted(n for n, p in paths.items() if isinstance(p, dict) and p.get("kind") == k) for k in CLIENT_KINDS}
    for k in client:
        for n in client[k]:
            try:
                called |= set(re.findall(r"\baction=(\w+)", Path(paths[n]["path"]).read_text(encoding="utf-8")))
            except (OSError, KeyError, TypeError):
                unreadable.append(n)
    return called, client, unreadable


def narrow_scope(dumps, paths):
    """(client-called server actions, the server actions a client call reaches, the screens, blocks and client actions): the units a
    narrow structure has to be consistent across. A server action no client call reaches, directly or through another server action,
    keeps the whole entity: it cannot send it anywhere."""
    called, client, _ = client_called(paths)
    called = {u for u in called if u in dumps}
    reached, todo = set(), sorted(called)
    while todo:
        u = todo.pop()
        if u in reached:
            continue
        reached.add(u)
        nodes = "\n".join(dumps[u]["nodes"].values())
        todo += [x for x in re.findall(r"CALL_SERVER \S+ action=(\w+)", nodes) if x in dumps]
    return called, reached, client


def narrow_edits(dumps, scope, narrow):
    """The output assignments that need an explicit mapTo: in a server action of the scope, an assignment of an output whose type carries a
    narrowed entity, from an aggregate or SQL result (or from an action outside the scope) the whole entity comes out of, with no mapTo
    that gives every attribute of the narrow structure. Returns (edits, manual): an edit is (unit, node label, index of the assignment in
    the node, its count, the expression); manual lists the units whose node has no label to find it by, or a label that is not unique."""
    edits, manual = [], []
    for u in sorted(scope):
        d = dumps[u]
        outs = {n: t for n, t in d["outs"] if any(e in narrow for e in entities_of(t))}
        if not outs:
            continue
        sources = {}
        for text in d["nodes"].values():
            m = re.match(r"(AGGREGATE|SQL) (\w+)\b", text)
            if m:
                sources[m.group(2)] = "query"
            m = re.match(r"CALL_SERVER (\w+) action=(\w+)", text)
            if m:
                sources[m.group(1)] = "outside" if m.group(2) not in scope else "inside"
        labels = [m.group(1) for m in (ASSIGN_NODE.match(t) for t in d["nodes"].values()) if m]
        for text in d["nodes"].values():
            m = ASSIGN_NODE.match(text)
            if not m:
                continue
            label, body = m.group(1), m.group(2)
            segs = re.split(r";\s+(?=[\w.]+ = )", body)
            for i, seg in enumerate(segs):
                lhs, _, rhs = seg.partition(" = ")
                lhs = lhs.strip()
                if lhs not in outs:
                    continue
                src = rhs.split(" mapTo ")[0].strip()
                # `Q.List`, `Q.Count` (the query's outputs), `Q.List.Current` (a row) and `Q.List.Current.<Entity>` (the entity of a row)
                sm = re.fullmatch(r"(\w+)\.\w+(\.Current(\.\w+)?)?", src)
                if not sm or sources.get(sm.group(1)) not in ("query", "outside"):
                    continue
                if sm.group(3):
                    # One entity record taken out of a row: the target of its mapTo is the narrow structure itself, not a row that holds
                    # it, so the entries of a list's mapTo do not apply. Said, never skipped and never guessed.
                    manual.append({"unit": u, "assignment": seg[:80], "why": f"{lhs} takes one {sm.group(3)[1:]} record out of a query row and "
                                   "the retype changed its type: give it a mapTo of the narrow structure's attributes by hand"})
                    continue
                want = {e: set(narrow[e]) for e in entities_of(outs[lhs]) if e in narrow}
                have = narrow_map(f"ASSIGN[x] {lhs} = {rhs}", lhs)
                if have is not None and all(have.get(e, ...) is None or (isinstance(have.get(e), set) and have[e] >= want[e]) for e in want):
                    continue   # already maps every attribute the narrow structure has
                entries = []
                for e in entities_of(outs[lhs]):
                    entries += [f"{e}.{at}: {e}.{at}" for at in narrow[e]] if e in narrow else [f"{e}: {e}"]
                if not label.strip() or labels.count(label) != 1:
                    manual.append({"unit": u, "assignment": seg[:80], "why": "its assign node has no label, or the label is not unique: map it by hand"})
                    continue
                edits.append((u, label, i, len(segs), f"{src} mapTo {{ {', '.join(entries)} }}"))
    return edits, manual


def client_narrow_review(client, paths, reached):
    """The assignments in a screen, block or client action that take a query's list or row (`Q.List`, `Q.List.Current`) into a variable
    with no mapTo. The retype changes the type of every variable, input and output of these units, but the lambda writes a mapTo only on
    a server action's output assignments: where the variable now holds a narrow structure, such an assignment keeps the whole entity
    flowing into it and the platform's own mapping may leave the attributes empty (no validation error). A query result of a server
    action the retype reaches already has the narrow type and is left out. Returns [{"unit", "assignment"}]; the manager looks at each
    one against the unit (the dumps carry no variable types) and maps it by hand when the variable holds a narrowed entity."""
    res = []
    for kind in client:
        for n in client[kind]:
            try:
                text = Path(paths[n]["path"]).read_text(encoding="utf-8")
            except (OSError, KeyError, TypeError):
                continue
            calls = dict(re.findall(r"CALL_SERVER (\w+) action=(\w+)", text))   # the call's result name -> the action it runs
            for line in text.splitlines():
                m = re.match(r"\s*N\d+ ASSIGN\[[^\]]*\]\s*(.*?)\s*(?:[TF]?->\d+|cycle->\d+)?\s*$", line)
                if not m:
                    continue
                for seg in re.split(r";\s+(?=[\w.]+ = )", m.group(1)):
                    lhs, eq, rhs = seg.partition(" = ")
                    sm = re.fullmatch(r"(\w+)\.List(?:\.Current(?:\.\w+)?)?", rhs.strip()) if eq and "mapTo" not in rhs else None
                    if sm and calls.get(sm.group(1)) not in reached:
                        res.append({"unit": n, "assignment": seg.strip()[:80]})
    return res


TYPE_SIG = "OutSystems.Model.Types.ITypeSignature"
PASSES = "new[] { " + ", ".join(str(i) for i in range(1, 17)) + " }"   # a bounded foreach stands in for a while loop (restricted sandbox)


def cmd_gen_narrow(a):
    """gen-narrow: the lambda that gives the entities of catalog.json `narrow` a narrow structure, scoped to what the client can reach (the
    server actions it calls and what they call, and the screens, blocks and client actions), with an explicit mapTo of every attribute on
    each output assigned from a query. By default the lambda is a probe: it makes the change in memory and throws the counts, saving
    nothing. Run it, then run the command again with --expect <objects> --expect-maps <assignments> to apply it (it throws unless the
    counts are the same, as a retype that reaches more than planned must not be saved)."""
    run = Path(a.run_dir)
    cat = jload(str(run / "catalog.json"), "catalog")
    narrow = cat.get("narrow")
    if not (isinstance(narrow, dict) and narrow and all(isinstance(v, dict) and v and all(t in NARROW_TYPES for t in v.values()) for v in narrow.values())):
        bad("catalog.json has no usable `narrow` section: run catalog-from-scan again with --narrow Entity=Attr:Type,... (the attributes the callers "
            f"use; types: {', '.join(sorted(NARROW_TYPES))})")
    root = Path(a.reactive_dumps) if a.reactive_dumps else run / "dumps" / "reactive"
    dumps = load_server_dumps(str(root))
    if not dumps:
        bad(f"no server dumps under {root}")
    paths = dump_paths(root)
    called, reached, client = narrow_scope(dumps, paths)
    if not any(client.values()):
        bad(f"no screen, block or client action dumps under {root}: the units a client call reaches cannot be told (run dump-refresh and split-bulk)")
    edits, manual = narrow_edits(dumps, reached, narrow)
    review = client_narrow_review(client, paths, reached)
    ents = sorted(narrow)
    decl = []
    for i, e in enumerate(ents):
        # one checked lookup per attribute and `new Tuple<...>` (the restricted sandbox takes no helper delegate and no Tuple.Create)
        looks = "".join(f" var at{i}_{j} = ent{i}.Attributes.FirstOrDefault(x => x.Name == {cs(n)});\n"
                        f" if (at{i}_{j} == null) {{ throw new Exception({cs(f'entity {e} has no attribute {n}')}); }}\n" for j, n in enumerate(narrow[e]))
        attrs = ", ".join("new Tuple<string, %s>(%s, at%d_%d.DataType)" % (TYPE_SIG, cs(n), i, j) for j, n in enumerate(narrow[e]))
        decl.append(f" OutSystems.Model.Data.IServerEntitySignature ent{i} = eSpace.References.SelectMany(r => r.Entities.OfType<OutSystems.Model.Data.IServerEntitySignature>()).FirstOrDefault(x => x.Name == {cs(e)});\n"
                    f" if (ent{i} == null) {{ ent{i} = eSpace.Entities.OfType<OutSystems.Model.Data.IServerEntitySignature>().FirstOrDefault(x => x.Name == {cs(e)}); }}\n"
                    f" if (ent{i} == null) {{ throw new Exception(\"entity {e} not found in the module or its references\"); }}\n"
                    + looks +
                    f" lite[{cs(e)}] = eSpace.GetOrCreateAnonymousStructure(new[] {{ {attrs} }});")

    def hs(xs):
        return "new HashSet<string> { " + ", ".join(cs(x) for x in sorted(xs)) + " }"
    maps = "\n".join(f" var mn{k} = eSpace.ServerActions.Named({cs(u)}).Nodes.OfType<OutSystems.Model.Logic.Nodes.IAssignNode>().Single(x => x.Label == {cs(l)});\n"
                     f" if (mn{k}.Assignments.Count() != {n}) {{ throw new Exception({cs(u + '/' + l + ' has ')} + mn{k}.Assignments.Count() + {cs(f' assignments, the dump had {n}')}); }}\n"
                     f" mn{k}.Assignments.ElementAt({i}).SetValue({cs(x)});\n m++;" for k, (u, l, i, n, x) in enumerate(edits))
    final = ("if (n != %d || m != %d) { throw new Exception(\"retyped \" + n + \" object(s) (expected %d) and mapped \" + m + \" assignment(s) (expected %d): "
             "not saved\"); }" % (a.expect, a.expect_maps, a.expect, a.expect_maps)) if a.expect is not None and a.expect_maps is not None else (
            "throw new Exception(\"PROBE: would retype \" + n + \" object(s) and map \" + m + \" output assignment(s); nothing saved. Apply it with "
            "--expect \" + n + \" --expect-maps \" + m);")
    code = f'''eSpace => {{
 var lite = new Dictionary<string, OutSystems.Model.Types.ITypeSignature>();
{chr(10).join(decl)}
 var srv = {hs(reached)};
 var scr = {hs(client["screen"])};
 var blk = {hs(client["block"])};
 var cli = {hs(client["client"])};
 var vars = new List<OutSystems.Model.ILocalVariable>();
 var ins = new List<OutSystems.Model.IInputParameter>();
 var outs = new List<OutSystems.Model.IOutputParameter>();
 foreach (var u in eSpace.ServerActions.Where(x => srv.Contains(x.Name)).ToList()) {{ vars.AddRange(u.GetAllDescendantsOfType<OutSystems.Model.ILocalVariable>()); ins.AddRange(u.GetAllDescendantsOfType<OutSystems.Model.IInputParameter>()); outs.AddRange(u.GetAllDescendantsOfType<OutSystems.Model.IOutputParameter>()); }}
 foreach (var u in eSpace.MobileFlows.SelectMany(f => f.Nodes.OfType<OutSystems.Model.UI.Mobile.IMobileScreen>()).Where(x => scr.Contains(x.Name)).ToList()) {{ vars.AddRange(u.GetAllDescendantsOfType<OutSystems.Model.ILocalVariable>()); ins.AddRange(u.GetAllDescendantsOfType<OutSystems.Model.IInputParameter>()); outs.AddRange(u.GetAllDescendantsOfType<OutSystems.Model.IOutputParameter>()); }}
 foreach (var u in eSpace.MobileFlows.SelectMany(f => f.Nodes.OfType<OutSystems.Model.UI.Mobile.IMobileBlock>()).Where(x => blk.Contains(x.Name)).ToList()) {{ vars.AddRange(u.GetAllDescendantsOfType<OutSystems.Model.ILocalVariable>()); ins.AddRange(u.GetAllDescendantsOfType<OutSystems.Model.IInputParameter>()); outs.AddRange(u.GetAllDescendantsOfType<OutSystems.Model.IOutputParameter>()); }}
 foreach (var u in eSpace.ClientActions.Where(x => cli.Contains(x.Name)).ToList()) {{ vars.AddRange(u.GetAllDescendantsOfType<OutSystems.Model.ILocalVariable>()); ins.AddRange(u.GetAllDescendantsOfType<OutSystems.Model.IInputParameter>()); outs.AddRange(u.GetAllDescendantsOfType<OutSystems.Model.IOutputParameter>()); }}
 // every type the variables and parameters use, with the types inside them (a list's element, a structure's attributes)
 var order = new List<OutSystems.Model.Types.ITypeSignature>();
 foreach (var v in vars) {{ if (v.DataType != null && !order.Contains(v.DataType)) {{ order.Add(v.DataType); }} }}
 foreach (var v in ins) {{ if (v.DataType != null && !order.Contains(v.DataType)) {{ order.Add(v.DataType); }} }}
 foreach (var v in outs) {{ if (v.DataType != null && !order.Contains(v.DataType)) {{ order.Add(v.DataType); }} }}
 var kids = new Dictionary<OutSystems.Model.Types.ITypeSignature, List<OutSystems.Model.Types.ITypeSignature>>();
 foreach (var pass in {PASSES}) {{
  foreach (var t in order.ToList()) {{
   if (kids.ContainsKey(t)) {{ continue; }}
   var ks = new List<OutSystems.Model.Types.ITypeSignature>();
   var l = t as OutSystems.Model.Types.IListType;
   if (l != null && l.ElementType != null) {{ ks.Add(l.ElementType); }}
   var an = t as OutSystems.Model.Types.IAnonymousStructure;
   if (an != null) {{ foreach (var at in an.Attributes) {{ if (at.DataType != null) {{ ks.Add(at.DataType); }} }} }}
   kids[t] = ks;
   foreach (var k in ks) {{ if (!order.Contains(k)) {{ order.Add(k); }} }}
  }}
 }}
 // has: the type holds a narrowed entity (an entity of lite, or a list or structure that holds one); dep: how deeply it nests
 var has = new Dictionary<OutSystems.Model.Types.ITypeSignature, bool>();
 var dep = new Dictionary<OutSystems.Model.Types.ITypeSignature, int>();
 foreach (var t in order) {{ var en = t as OutSystems.Model.Data.IServerEntitySignature; has[t] = en != null && lite.ContainsKey(en.Name); dep[t] = 0; }}
 foreach (var pass in {PASSES}) {{
  foreach (var t in order) {{
   if (!kids.ContainsKey(t)) {{ throw new Exception("a type nests deeper than this lambda walks: not saved"); }}
   foreach (var k in kids[t]) {{ if (has[k]) {{ has[t] = true; }} if (dep[k] + 1 > dep[t]) {{ dep[t] = dep[k] + 1; }} }}
  }}
 }}
 // the narrowed type of each, the types inside it first
 var memo = new Dictionary<OutSystems.Model.Types.ITypeSignature, OutSystems.Model.Types.ITypeSignature>();
 foreach (var t in order.OrderBy(x => dep[x]).ToList()) {{
  if (!has[t]) {{ memo[t] = t; continue; }}
  var l = t as OutSystems.Model.Types.IListType;
  if (l != null) {{ memo[t] = eSpace.GetOrCreateListType(memo[l.ElementType]); continue; }}
  var en = t as OutSystems.Model.Data.IServerEntitySignature;
  if (en != null) {{ memo[t] = lite[en.Name]; continue; }}
  var an = t as OutSystems.Model.Types.IAnonymousStructure;
  memo[t] = eSpace.GetOrCreateAnonymousStructure(an.Attributes.Select(x => new Tuple<string, OutSystems.Model.Types.ITypeSignature>(x.Name, x.DataType == null ? x.DataType : memo[x.DataType])).ToArray());
 }}
 int n = 0;
 foreach (var v in vars) {{ if (v.DataType != null && has[v.DataType]) {{ v.DataType = memo[v.DataType]; n++; }} }}
 foreach (var v in ins) {{ if (v.DataType != null && has[v.DataType]) {{ v.DataType = memo[v.DataType]; n++; }} }}
 foreach (var v in outs) {{ if (v.DataType != null && has[v.DataType]) {{ v.DataType = memo[v.DataType]; n++; }} }}
 int m = 0;
{maps}
 {final}
}}'''
    plan = {"entities": narrow, "clientCalled": sorted(called), "serverScope": sorted(reached), "screens": client["screen"], "blocks": client["block"],
            "clientActions": client["client"], "mapTo": [{"unit": u, "label": l, "index": i, "of": n, "expression": x} for u, l, i, n, x in edits], "manual": manual,
            "clientReview": review}
    (run / "scan").mkdir(exist_ok=True)
    (run / "scan" / "narrow-plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
    if manual:
        print(f"gen-narrow: {len(manual)} assignment(s) need a hand-written mapTo (listed in scan/narrow-plan.json): {sorted({x['unit'] for x in manual})[:8]}", file=sys.stderr)
    if review:
        print(f"gen-narrow: {len(review)} assignment(s) in screens, blocks or client actions take a query's list into a variable the retype changes, "
              f"and the lambda writes no mapTo there (scan/narrow-plan.json `clientReview`): check each and map it by hand where the variable "
              f"holds a narrowed entity: {sorted({x['unit'] for x in review})[:8]}", file=sys.stderr)
    emit(code, a)


# ------------------------------------------------------------------ model facts / names-exist
# What the module and its references hold, read once (gen-facts, facts-from-read) and kept in <run>/facts.json: the one source an
# analyst, a solver or the apply guard can check a name against. Without it "an edit names only what exists" had nothing to be checked
# against: the packets held unit dumps, not the data model, and the migration-block read was skipped (an attribute path such as
# `Owner.Id` that does not exist, an `OutSystemsUI` block that does not exist).
FACTS = r"""eSpace => {
 var o = new List<string>();
 Func<OutSystems.Model.Types.ITypeSignature, string> ty = x => x == null ? "?" : x.ToString().Split((char)40)[0].Trim();
 foreach (var r in eSpace.References) {
  foreach (var en in r.Entities.OfType<OutSystems.Model.Data.IServerEntitySignature>()) { o.Add("ENT " + r.Name + " " + en.Name + " " + string.Join(", ", en.Attributes.Select(a => a.Name + ":" + ty(a.DataType)))); }
  foreach (var b in r.GetAllDescendantsOfType<OutSystems.Model.UI.Mobile.IMobileBlockSignature>()) { o.Add("BLK " + r.Name + " " + b.Name); }
  foreach (var c in r.GetAllDescendantsOfType<OutSystems.Model.Logic.IClientActionSignature>()) { o.Add("CACT " + r.Name + " " + c.Name); }
 }
 foreach (var en in eSpace.Entities.OfType<OutSystems.Model.Data.IServerEntitySignature>()) { o.Add("ENT (local) " + en.Name + " " + string.Join(", ", en.Attributes.Select(a => a.Name + ":" + ty(a.DataType)))); }
 throw new Exception(o.Count == 0 ? "T2R-READ: nothing found" : string.Join(((char)10).ToString(), o));
}"""


def cmd_gen_facts(a):
    emit(FACTS, a)


def parse_facts(text):
    """{modules: {module: {entities: {name: {attr: type}}, blocks: [..], clientActions: [..]}}} from the lines gen-facts' lambda throws."""
    mods = {}
    for ln in text.split("\n"):
        m = re.match(r"(ENT|BLK|CACT) (\S+) (\S+)(?: (.*))?$", ln.strip())
        if not m:
            continue
        kind, mod, name, rest = m.groups()
        d = mods.setdefault(mod, {"entities": {}, "blocks": [], "clientActions": []})
        if kind == "ENT":
            d["entities"][name] = {x.partition(":")[0].strip(): x.partition(":")[2].strip() for x in (rest or "").split(", ") if ":" in x}
        else:
            d["blocks" if kind == "BLK" else "clientActions"].append(name)
    return {"modules": mods}


def cmd_facts_from_read(a):
    text = _enum_text(a.result)   # a reads/<n>.txt the hook saved: the exceptionMessage, a list of text blocks or a JSON string
    facts = parse_facts(text)
    if not facts["modules"]:
        bad(f"{a.result} holds no ENT / BLK / CACT line: run the gen-facts lambda and give this command the reads/<n>.txt the hook saved")
    Path(a.out).write_text(json.dumps(facts, indent=1), encoding="utf-8")
    out({"out": a.out, "modules": {m: {"entities": len(d["entities"]), "blocks": len(d["blocks"]), "clientActions": len(d["clientActions"])}
                                    for m, d in sorted(facts["modules"].items())}})


NAMES_OK = re.compile(r"//\s*t2r:names-ok\b")


# The collections (and the signature types) whose names facts.json holds: a reference's blocks, client actions and entities.
FACT_COLLECTIONS = "Blocks|WebBlocks|MobileBlocks|ClientActions|Entities"
FACT_TYPES = "MobileBlock|ClientAction|ServerEntity|Entity"


def names_exist(code, facts):
    """The names a lambda looks up that its module does not have, checked against facts.json: a unit or entity named through
    `eSpace.References.Named("M")` (a `Name == "X"` or `Named("X")` on a chain that starts at that variable) must exist in M, and an
    `Entity.Attribute` the lambda writes in an expression string (`Current.Entity.Attribute`, or `Entity.Attribute` at the start of a
    term) must name an attribute the entity has. Returns the problems as sentences, [] when there are none. A lambda carrying the comment
    `// t2r:names-ok <reason>` is not checked (the reason is in the decision log with the lambda)."""
    if NAMES_OK.search(code):
        return []
    mods = (facts or {}).get("modules") or {}
    problems = []
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import t2r_tools
    kept = t2r_tools._scan(code, keep_strings=True)[0]
    for m in re.finditer(r"\b(\w+)\s*=\s*eSpace\s*\.\s*References\s*\.\s*Named\s*\(\s*\"([^\"]+)\"\s*\)", kept):
        var, mod = m.group(1), m.group(2)
        if mod not in mods:
            continue
        have = set(mods[mod]["blocks"]) | set(mods[mod]["clientActions"]) | set(mods[mod]["entities"])
        for stmt in kept[m.end():].split(";"):
            if not re.search(rf"\b{re.escape(var)}\b", stmt):
                continue
            # Only a lookup in a collection facts.json lists is checked: a server action, theme, structure, script, role or an
            # attribute of an entity is none of them (they are not in facts.json), so a name looked up there is never "missing".
            looked = [mm.group(2) for mm in re.finditer(r"\.\s*(%s)\s*\.\s*Named\s*\(\s*\"([^\"]+)\"\s*\)" % FACT_COLLECTIONS, stmt)]
            looked += [mm.group(2) for mm in re.finditer(
                r"\.\s*(%s)\s*\.\s*(?:First|FirstOrDefault|Single|SingleOrDefault|Where|Any)\s*\(\s*\w+\s*=>\s*\w+\s*\.\s*Name\s*==\s*\"([^\"]+)\""
                % FACT_COLLECTIONS, stmt)]
            looked += [mm.group(2) for mm in re.finditer(
                r"GetAllDescendantsOfType\s*<\s*\w*(%s)\w*\s*>\s*\(\s*\)\s*\.\s*(?:First|FirstOrDefault|Single|SingleOrDefault|Where|Any)\s*\(\s*\w+\s*=>"
                r"\s*\w+\s*\.\s*Name\s*==\s*\"([^\"]+)\"" % FACT_TYPES, stmt)]
            for x in looked:
                if x not in have:
                    problems.append(f"{mod} has no unit or entity named {x!r}"
                                    + (f" (its blocks: {', '.join(sorted(mods[mod]['blocks'])[:12])})" if mods[mod]["blocks"] else ""))
    ents = {}
    for d in mods.values():
        for n, attrs in d["entities"].items():
            ents.setdefault(n, set()).update(attrs)
    for lit in re.findall(r'"((?:[^"\\\n]|\\.)*)"', kept):
        text = lit.replace('\\"', '"')
        # `<aggregate>.List.Current.<Entity>.<Attribute>` (a row of a query), and `<Entity>.<Attribute>` at the start of a term (a filter)
        pairs = [m.group(1, 2) for m in re.finditer(r"\bCurrent\s*\.\s*([A-Za-z_]\w*)\s*\.\s*([A-Za-z_]\w*)\b", text)]
        for mm in re.finditer(r"(?<![\w.])([A-Za-z_]\w*)\s*\.\s*([A-Za-z_]\w*)\b", text):
            before = text[:mm.start()]
            if re.search(r"Entities\s*\.\s*$", before) or not re.search(r"(?:^|[\s(,=<>!+\-*/&|])$", before):
                continue
            pairs.append(mm.group(1, 2))
        for ent, attr in pairs:
            if ent in ents and ents[ent] and attr not in ents[ent]:
                problems.append(f"entity {ent} has no attribute {attr!r} (it has: {', '.join(sorted(ents[ent]))})")
    return sorted(dict.fromkeys(problems))


def cmd_names_exist(a):
    facts = jload(a.facts, "facts file")
    code = read(a.lambda_file) if a.lambda_file else a.code
    if not code:
        bad("give --lambda <file> or --code <text>")
    problems = names_exist(code, facts)
    out({"problems": problems, "ok": not problems}, 0 if not problems else 1)


# ------------------------------------------------------------------ compact
DROP_PROP =re.compile(r"^\s*\w+(?:\.\w+)*\.(?:Align|AlignItems|AlignSelf|Animate|ColumnGap|ColumnSpan|CustomStyle|FlexBasis|FlexDirection|Flexible|FlexWrap|"
                       r"Gap|GridColumns|GridRows|JustifyContent|RowGap|RowSpan|WidgetGridType|Width|Height|MinWidth|MaxWidth|Icon|IconSize|IconType|"
                       r"VisibleWasExpression|DesignMode|AnimationEffect|Transition|BuiltInValidations|HorizontalPosition|VerticalPosition)\s*=")
DROP_CALL = re.compile(r"^\s*\w+(?:\.\w+)*\.(?:SetStyle|SetStyleClasses|SetPrompt|SetConfirmationMessage|SetStartIndex|SetMaximumIterations|SetMaxRecords)\(")


def compact_text(text):
    out_lines, dropped = [], 0
    prev_blank = False
    for ln in text.split("\n"):
        s = ln.rstrip()
        if "// default value" in s or DROP_PROP.match(s) or (DROP_CALL.match(s) and ("null" in s or '"form-control' in s or "Style" in s)):
            dropped += 1
            continue
        if not s.strip():
            if prev_blank:
                continue
            prev_blank = True
        else:
            prev_blank = False
        out_lines.append(s)
    return "\n".join(out_lines), dropped


def cmd_compact(a):
    text = read(a.file)
    try:  # a host-saved file may wrap the code in JSON
        j = json.loads(text)
        if isinstance(j, dict) and isinstance(j.get("result"), str):
            text = j["result"]
    except ValueError:
        pass
    res, dropped = compact_text(text)
    dst = Path(a.out) if a.out else Path(a.file).with_suffix(".compact.txt")
    dst.write_text(res, encoding="utf-8")
    record_dump(dst)
    out({"out": str(dst), "bytesBefore": len(text.encode()), "bytesAfter": len(res.encode()), "ratio": round(len(text) / max(1, len(res)), 1), "linesDropped": dropped})


# ------------------------------------------------------------------ unit clusters
def _norm_args(t):
    """Sort the arguments of args=... (the host prints them in an arbitrary order)."""
    def fix(m):
        body = m.group(2)
        parts = re.split(r";(?=\w+=)", body)
        return m.group(1) + ";".join(sorted(parts))
    return re.sub(r"(args=)(.*?)(?= STMT=| ->(?:\d+|-|\?)(?:\s|$)|$)", fix, t)


def canonical(d):
    """A structure hash of one server action that does not depend on node numbers, argument order or the numbers that end names
    (GetXServerAction7): types, node text and edges, refined three rounds so that equal graphs hash equal."""
    me = d["name"]

    def base(s):
        s = _norm_args(s.replace(me, "@SELF"))
        return re.sub(r"\b([A-Za-z_]*[A-Za-z_])\d+\b", r"\1#", s)
    ids = list(d["order"])
    text = {i: base(d["nodes"][i]) for i in ids}
    sig = {i: hashlib.sha256(re.sub(r"->(?:\d+|-|\?)", "->", text[i]).encode()).hexdigest()[:12] for i in ids}
    for _ in range(3):
        nxt = {}
        for i in ids:
            t = re.sub(r"->(\d+)", lambda m: "->" + sig.get(int(m.group(1)), "?"), text[i])
            nxt[i] = hashlib.sha256(t.encode()).hexdigest()[:12]
        sig = nxt
    lines = sorted(base(f"IN {n}:{t}") for n, t in d["ins"]) + sorted(base(f"OUT {n}:{t}") for n, t in d["outs"]) + sorted(sig.values())
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()[:16]


def clusters_of(dumps):
    """Groups of structurally identical server actions. A dump with no nodes (a screen, block, script or client dump read by
    mistake, or an empty file) is never clustered: every such dump hashes to the same empty value, which once grouped 21
    different units as "the same"."""
    by = {}
    for n, d in dumps.items():
        if not d.get("order"):
            continue
        by.setdefault(canonical(d), []).append(n)
    res = []
    for h, members in by.items():
        if len(members) > 1:
            members.sort()
            res.append({"hash": h, "representative": members[0], "same": members[1:]})
    return sorted(res, key=lambda c: c["representative"])


def cmd_unit_clusters(a):
    dumps = load_server_dumps(a.dumps)
    cl = clusters_of(dumps)
    saved = sum(len(c["same"]) for c in cl)
    res = {"serverUnits": len(dumps), "clusters": cl, "unitsSaved": saved}
    if a.out:
        Path(a.out).write_text(json.dumps(cl, indent=2), encoding="utf-8")
    out(res)


# ------------------------------------------------------------------ build-packets
def known_open(run):
    """The open items a Security packet lists as knownOpen: the latest ledger history entry, plus the advisory (warning /
    best-practice) findings of the Logic, UI and solver returns as `unit|ruleCite`. Some may be fixed already; the list
    only tells the analyst they are known, so it does not report them again."""
    keys = []
    hist = _read_json_obj(run / "ledger.json").get("history") or []
    if isinstance(hist, list):
        last = next((h for h in reversed(hist) if isinstance(h, list)), [])   # skip a follow-up's {"segment": ...} marker
        keys += [k for k in last if isinstance(k, str)]
    for pat in ("t2r-logic-analyst-*.json", "t2r-ui-analyst-*.json", "t2r-solver-*.json"):
        files = sorted((run / "returns").glob(pat), key=lambda f: f.stat().st_mtime) if (run / "returns").is_dir() else []
        for fp in files:  # every return of the role: a sharded analyst leaves one per shard
            ret = _read_json_obj(fp)
            findings = ret.get("findings") or []
            for f in findings if isinstance(findings, list) else []:
                if isinstance(f, dict) and str(f.get("severity", "")).lower() in ("warning", "best-practice"):
                    keys.append(f"{f.get('unit', '?')}|{f.get('ruleCite', '?')}")
    return list(dict.fromkeys(keys))


def known_hardening(run):
    """{class: [units]} of the hardening entries the hook already copied into the change log (hardening.json, which only grows). A
    Security packet lists it so the analyst reports only a new (unit, class), not the same entries again in every round: repeated,
    they cost thousands of characters a round, in its output and in the manager's context."""
    v = _read_json_obj(run / "hardening.json")
    return {str(k): [u for u in us if isinstance(u, str)] for k, us in v.items() if isinstance(us, list)}


def archive_packet(run, p):
    """Keep the packet a previous Security call read: move it to packets/<name>.<time>.json before it is overwritten."""
    if not p.exists():
        return
    d = run / "packets"
    d.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S", time.localtime(p.stat().st_mtime))
    p.replace(d / f"{p.stem}.{stamp}.json")


def trad_roles(trad, names):
    """{screen: [roles]} of the packet's screens in the Traditional module (traditional.json), for the roles-parity check."""
    tu, sets = (trad.get("units") or {}), (trad.get("roleSets") or {})
    return {n: sets.get(tu[n]["roles"], []) for n in names if isinstance(tu.get(n), dict) and tu[n].get("roles") in sets}


def last_touch(run):
    """{unit: mtime of the newest apply that changed it} (precise applies: their units; wide ones: the units they name)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import merge_gate as g
    from t2r_tools import fastpath, covers, _scan
    units = read_json(run / "units.json")
    if not isinstance(units, dict):
        return {}
    units = units.get("units") or []
    res = {}
    for _, f in apply_files(run):
        # read here, not with merge_gate.load: that one ends the process as a merge block, and this is not the merge gate
        rec = read_json(f)
        if not isinstance(rec, dict):
            continue
        vals = list(g.strings(rec))
        kind, hit, _ = g.classify_apply(vals, units, fastpath, _scan, covers, g.prior_of(f))
        if kind == "fastpath":
            continue
        for u in (hit if kind == "precise" else g.literal_units(vals, units, _scan)):
            res[u] = max(res.get(u, 0), f.stat().st_mtime)
    return res


UNIT_KINDS = ("server", "client", "screen", "block", "script")


# top-level units only (what units.json lists and the dumps cover): CreateScreenAction / CreateNode<IAssignNode> are parts of a unit.
# The receiver does not matter (eSpace., a flow, a folder), so the folder variants match too.
CREATE_KINDS = [("server", r"CreateServerAction"), ("client", r"CreateClientAction"), ("script", r"CreateScript"),
                ("screen", r"Create(?:Web|Mobile)?Screen|CreateNode\s*<\s*(?:[\w.]+\.)?I(?:Mobile|Web)Screen\s*>"),
                ("block", r"Create(?:Web|Mobile)?Block|CreateNode\s*<\s*(?:[\w.]+\.)?I(?:Mobile|Web)Block\s*>")]
CREATE = [re.compile(r"\b(?:%s)\s*\(\s*@?\"([^\"\\\n]+)\"" % rx) for _, rx in CREATE_KINDS]
# `var a = <...>.CreateServerAction(); a.Name = "X";` (the name set on the next statements)
CREATE_VAR = [re.compile(r"\b(?:var|[\w.<>]+)\s+([A-Za-z_]\w*)\s*=\s*[^;=]*?\b(?:%s)\s*\(\s*\)" % rx) for _, rx in CREATE_KINDS]


def created_units(text):
    """{name: kind} of the top-level units a lambda creates with a literal name: CreateServerAction("X"), a folder's
    CreateClientAction("Y"), CreateNode<IMobileScreen>("Z"), or `var a = ...CreateServerAction(); a.Name = "X";`. Best effort (a
    text scan); the enumeration (gen-enum, enum-to-units) is the full answer."""
    res = {}
    for (kind, _), rx, vx in zip(CREATE_KINDS, CREATE, CREATE_VAR):
        for name in rx.findall(text):
            res.setdefault(name, kind)
        for m in vx.finditer(text):
            n = re.search(r"\b%s\s*\.\s*Name\s*=\s*@?\"([^\"\\\n]+)\"" % re.escape(m.group(1)), text[m.end():])
            if n:
                res.setdefault(n.group(1), kind)
    return res


def _all_strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _all_strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from _all_strings(x)


def created_names(run):
    """Names the run's applies create (created_units): best effort, to say when the unit list needs a fresh enumeration before a
    re-dump."""
    names = set()
    for _, f in apply_files(run):
        rec = read_json(f)
        if rec is not None:
            names |= set(created_units("\n".join(_all_strings(rec))))
    return names


def register_created(run, k, inp):
    """run_log.py, after saving apply k: add the units it creates (created_units) to units.json with "createdByApply": {name: k}, and
    to unit-kinds.json / screens.json when they exist, so the gate's audit scope and dump-refresh include them at once, without a
    new enumeration. Returns the names added ([] when units.json does not exist yet: the enumeration will list them)."""
    p = run / "units.json"
    doc = read_json(p)
    if not (isinstance(doc, dict) and isinstance(doc.get("units"), list)):
        return []
    made = created_units("\n".join(_all_strings(inp)))
    new = {n: kind for n, kind in made.items() if n not in doc["units"]}
    if not new:
        return []
    doc["units"] += list(new)
    by = doc.get("createdByApply") if isinstance(doc.get("createdByApply"), dict) else {}
    doc["createdByApply"] = {**by, **{n: k for n in new}}
    _write_atomic(p, json.dumps(doc, indent=1))
    kp = run / "unit-kinds.json"
    kinds = read_json(kp)
    try:
        if isinstance(kinds, dict):
            _write_atomic(kp, json.dumps({**kinds, **new}, indent=1))
    except (OSError, ValueError):
        pass
    sp = run / "screens.json"
    screens = [n for n, kind in new.items() if kind == "screen"]
    cur = read_json(sp) if screens else None
    try:
        if isinstance(cur, list):
            _write_atomic(sp, json.dumps(cur + [n for n in screens if n not in cur], indent=1))
    except (OSError, ValueError):
        pass
    return list(new)


def _write_atomic(p, text):
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(p)


def stale_dumps(run, units, kinds, paths, scope=None):
    """(stale, missing): units (of `scope` when given) whose dump is older than the last apply that changed them, and units with no
    dump whose kind is known."""
    touched = last_touch(run)
    pool = [u for u in units if scope is None or u in scope]
    stale = [u for u in pool if u in paths and u in touched and Path(paths[u]["path"]).stat().st_mtime < touched[u]]
    missing = [u for u in pool if u not in paths and u in kinds]
    return stale, missing


def refresh_lambda(a, run, names):
    """The marker of a gen-dump-all lambda for exactly `names`."""
    nf = run / "names-refresh.json"
    nf.write_text(json.dumps(sorted(names)), encoding="utf-8")
    got = _capture(lambda: cmd_gen_dump_all(argparse_copy(a, run_dir=str(run), names=None, names_file=str(nf), traditional=False, json=False, **{"print": False})))
    try:
        return json.loads(got)
    except ValueError:
        bad(f"gen-dump-all printed no marker: {got[:200]}")


MODES = ("own", "readonly", "none")


def data_mode(run):
    """What the user allowed the runtime test to do, from <run>/tester-data.json (written by `runtime-mode` only):
    own (the default: create, edit and delete only the records the tester created, named t2r_test_...), readonly (change no data at
    all: the tester only reads and navigates) or none (no runtime testing). It fails closed: a file that cannot be read or holds
    another value reads as readonly. A run with no file keeps a readonly (or none) the user asked for in another module's run of the
    project (the skill went back to a producer), as readonly; drive.js reads the mode the same way."""
    f = Path(run) / "tester-data.json"
    if f.exists():
        m = _read_json_obj(f).get("mode")
        return m if isinstance(m, str) and m in MODES else "readonly"
    import run_paths
    here = Path(run).resolve()
    for other in run_paths.all_runs(run_paths.project_of(run)):
        if other.resolve() != here and _read_json_obj(other / "tester-data.json").get("mode") in ("readonly", "none"):
            return "readonly"
    return "own"


def cmd_runtime_mode(a):
    """runtime-mode --mode readonly|none|own --quote <the user's words>: record a data mode the user asked for in their own words, in
    <run>/tester-data.json (hook-protected). The quote must be in a prompt the user typed in this run. Nothing asks for a mode: without
    a file the run is own (the tester creates, edits and deletes only the t2r_test_ records it made; drive.js refuses any other change)."""
    run = Path(a.run_dir)
    if not run.is_dir():
        bad(f"no run folder {run}")
    q = (a.quote or "").strip()
    if len(q) < 6:
        bad("--quote <the user's words> is required: a mode is recorded only when the user asked for it")
    want = re.sub(r"\s+", " ", q).lower()
    found = any(want in re.sub(r"\s+", " ", text).lower() for t in _run_transcripts(run) for text in _human_prompts(t))
    if not found:
        bad("the quote is not in any prompt the user typed in this run's sessions (subagent, tool and page text do not count)")
    rec = {"mode": a.mode, "proof": "the user's own prompt: " + q[:120], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    (run / "tester-data.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
    out({**rec, "next": {"own": "the tester creates, edits and deletes only the t2r_test_ records it created; drive.js refuses any other change",
                          "readonly": "the tester changes no data at all: it reads and navigates; drive.js refuses every create, edit and delete",
                          "none": "no runtime pass: publish, then the final audit; § 9 opens with the declined runtime test"}[a.mode]})


def leak_flagged(run):
    """The units the newest leak-check flagged (a server action whose output carries an entity with a sensitive attribute), or []."""
    flagged = _read_json_obj(Path(run) / "leak-check.json").get("flagged") or []
    return [f["unit"] for f in flagged if isinstance(f, dict) and isinstance(f.get("unit"), str)] if isinstance(flagged, list) else []


def cmd_leak_check(a):
    """leak-check: the leak sweep over every server action, a script (no analyst reads the units): the scan with the catalog that
    gen-catalog --dumps built from the entities the actions return and the sensitive-looking attributes they hold. It writes
    leak-check.json (hook-protected): the units whose output still carries one, with the remedy. The merge gate asks for a result newer
    than the last apply, a getDataExposure read after it, and a clean Security audit of every flagged unit. A list cannot be blanked on
    its EmptyListItem, so its remedy is a narrow structure."""
    run = Path(a.run_dir)
    root = Path(a.reactive_dumps) if a.reactive_dumps else run / "dumps" / "reactive"
    cat_p = run / "catalog.json"
    if not cat_p.is_file():
        bad("no catalog.json: run gen-catalog --dumps <dumps>/reactive, apply its lambda, then catalog-from-scan --scan-output <that reads file> "
            "--out <run>/catalog.json, and leak-check again")
    dumps = load_server_dumps(str(root))
    if not dumps:
        bad(f"no server dumps under {root}")
    units = (jload(str(run / "units.json"), "units.json").get("units") or []) if (run / "units.json").is_file() else []
    kinds = jload(str(run / "unit-kinds.json"), "unit-kinds.json") if (run / "unit-kinds.json").is_file() else {}
    paths = dump_paths(root)
    stale, missing = stale_dumps(run, units, kinds, paths)
    # A screen, block or client-action dump decides which server actions the client reaches (below), so a stale or missing one hides a
    # call just as a stale server dump hides a column: every kind of dump has to be current.
    old = [u for u in stale if paths.get(u, {}).get("kind") in ("server",) + CLIENT_KINDS] + [u for u in missing if kinds.get(u) in ("server",) + CLIENT_KINDS]
    if old:
        bad(f"the dumps of {len(old)} unit(s) are out of date or missing ({old[:8]}): run dump-refresh and split its result, then leak-check again")
    catalog = jload(str(cat_p), "catalog")
    findings = scan_server(dumps, catalog, None)[0]
    flagged = []
    for f in findings:
        if str(f.get("class", "")).startswith("unstripped-output"):
            ev = str(f.get("evidence", ""))
            flagged.append({"unit": f.get("unit"), "evidence": ev,
                            "remedy": "a narrow output structure (a list's EmptyListItem cannot be blanked)" if "List" in ev else
                                      "blank the attribute before the return, or a narrow output structure"})
    flagged += unmapped_narrow(dumps, catalog.get("narrow") or {})
    # Only an output the client can reach leaves the server: a server action some screen, block or client action calls. The others are
    # reported (serverOnly) and do not hold the gate: narrow at the boundary, not in every producer. A module with no client dumps is
    # judged whole. Two things never make a unit server-only: a client dump that cannot be read (what it calls is unknown),
    # and a Public server action (a module that consumes it can call it from its own client; nothing here sees those modules).
    called, client, unreadable = client_called(paths)
    if unreadable:
        bad(f"the dump of {len(unreadable)} screen, block or client action(s) cannot be read ({unreadable[:8]}): what they call is unknown, so no "
            "server action can be called server-only. Run dump-refresh and split its result, then leak-check again")
    have_client = any(client.values())
    server_only = [f for f in flagged if have_client and f["unit"] not in called and not (dumps.get(f["unit"]) or {}).get("public")]
    flagged = [f for f in flagged if f not in server_only]
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import merge_gate
    exposure = merge_gate.exposure_checked(run, merge_gate.last_unit_change(run))
    res = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "serverUnits": len(dumps), "flagged": flagged, "serverOnly": server_only,
           "status": "flagged" if flagged else "clean", "exposureReadAfterLastApply": exposure}
    (run / "leak-check.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    res["next"] = (("fix each flagged unit at the boundary (gen-narrow for a list: a narrow structure with every attribute mapped; a single record may be "
                     "blanked), dump-refresh, run leak-check again; the Security audit covers every flagged unit") if flagged else
                   "clean: no server action the client can reach returns a sensitive attribute") + (
                    f"; {len(server_only)} server-only unit(s) carry the entity but no client call reaches them (reported, not gating)" if server_only else "") + (
                    "" if exposure else "; read getDataExposure (includeSources:false; includeServerSide:true for merge 1 or when a server action "
                                        "changed, SKILL.md section 7) after the last apply: the gate asks for it")
    out(res)


def unmapped_narrow(dumps, narrow):
    """Outputs whose type carries an entity the catalog narrows, assigned with a mapTo that gives the entity fewer attributes than the narrow
    structure has (or none): the type was changed and the data was not carried (after the retype, `mapTo { Owner, Item,
    Category }` has no User, and labels and dropdowns would come back empty). An output assigned with no mapTo still flows the whole
    record: the unstripped-output rule judges that one."""
    flagged = []
    for name, d in sorted(dumps.items()):
        nodes = "\n".join(d["nodes"][i] for i in d["order"])
        for outn, typ in d["outs"]:
            seen = set()
            for nar in narrow_maps(nodes, outn):   # each assignment of the output is judged on its own
                if nar is None:
                    continue
                for e in entities_of(typ):
                    if e not in narrow or nar.get(e, ...) is None:
                        continue
                    want = set(narrow[e])
                    got = nar.get(e, set())
                    if want - got and (e, tuple(sorted(got))) not in seen:
                        seen.add((e, tuple(sorted(got))))
                        flagged.append({"unit": name, "evidence": f"OUT {outn} carries {e} but its mapTo maps {sorted(got) or 'nothing'} of it: "
                                                                  f"the narrow structure needs {sorted(want - got)} too (empty values at run time)",
                                        "remedy": f"map every attribute of the narrow structure: {e}.<attribute>: {e}.<attribute> for {sorted(want)}",
                                        "class": "unmapped-narrow"})
    return flagged


def cmd_conflicts(a):
    """conflicts: the units that more than one proposal in the run's returns would edit, and that no apply has touched since: where two
    analysts (or an analyst and a solver) say different things about one unit. One reconciled edit goes to the reviewer; a role helper
    edited from two different readings once broke the login of every screen."""
    run = Path(a.run_dir)
    rd = run / "returns"
    touched = last_touch(run)
    props = {}
    for p in sorted(rd.glob("t2r-*.json")) if rd.is_dir() else []:
        v = read_json(p)
        if not isinstance(v, dict) or v.get("capturedBy") != "hook" or v.get("role") in (None, "runtime-tester") or str(v.get("role", "")).startswith("review-"):
            continue
        for i, f in enumerate(v.get("findings") or []):
            pe = f.get("proposedEdit") if isinstance(f, dict) else None
            text = (str(pe.get("description") or "") + str(pe.get("modelApiLambda") or "")).strip() if isinstance(pe, dict) else ""
            u = f.get("unit") if isinstance(f, dict) else None
            if not (text and isinstance(u, str)) or touched.get(u, 0) > p.stat().st_mtime:
                continue   # no edit proposed, or an apply changed the unit after this proposal
            props.setdefault(u, []).append({"from": p.name, "finding": i, "role": v.get("role"), "kind": f.get("kind"), "severity": f.get("severity"),
                                             "edit": str((pe or {}).get("description") or "")[:240], "sha": hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]})
    rows = {u: ps for u, ps in props.items() if len({x["sha"] for x in ps}) >= 2 and (not a.unit or u == a.unit)}
    out({"conflicts": rows, "units": sorted(rows),
         "next": "for each unit write ONE edit that reconciles these proposals (what each wants, which parts are needed), log `reconciled: <unit> — …`, "
                 "and send it to the reviewer when it edits a gate or a unit other units call" if rows else "no unit has two different pending proposals"})


def cmd_dump_refresh(a):
    """dump-refresh: the dumps that are out of date, as one read-only lambda for just those units. Replaces the enumeration probe and
    the full gen-dump-all of every iteration: a unit's dump is out of date when an apply changed it after the dump was taken, or
    it has none. A unit an apply created is not in units.json yet: it is named under newUnits and the enumeration comes first."""
    run = Path(a.run_dir)
    dumps = Path(a.reactive_dumps) if a.reactive_dumps else run / "dumps" / "reactive"
    units = jload(str(run / "units.json"), "units.json").get("units") or []
    kinds = jload(str(run / "unit-kinds.json"), "unit-kinds.json") if (run / "unit-kinds.json").is_file() else {}
    stale, missing = stale_dumps(run, units, kinds, dump_paths(dumps))
    new = sorted(created_names(run) - set(units))
    res = {"stale": stale, "missing": missing, "newUnits": new}
    if new:
        res["enumerateFirst"] = ("applies created units units.json does not list: run gen-enum, apply it, enum-to-units, then dump-refresh again "
                                "(a name found by a pattern may be a false hit: check it against the enumeration)")
    names = sorted(set(stale) | set(missing))
    if not names:
        out({**res, "nothingToDump": True, "message": "every dump is current: no read is needed"})
    m = refresh_lambda(a, run, names)
    out({**res, "units": len(names), **m, "then": f"t2r_tools split-bulk --result <the reads file the hook names> --out-dir {dumps}"})


def cmd_next_audit(a):
    """next-audit: the choreography of a targeted Security audit (the one before a merge) as one command that says what comes next.
    With --final it is the end-of-run check: it only writes units-final.json (changed-units --since-whole) and says whether
    anything is left that no audit read; it never builds packets, because every audit runs before a merge. changed-units, the units the packet will hold (neighbours only where the surface moved), their stale dumps, and the
    packet build: step dump (run the lambda, split-bulk, then this command again), step launch (the packets and prompt lines), or
    step none (nothing to audit). --module, --traditional and --skill-dir are required unless --final (they name the packets)."""
    if not a.final:
        miss = [f for f, v in (("--module", a.module), ("--traditional", a.traditional), ("--skill-dir", a.skill_dir)) if not v]
        if miss:
            bad(f"next-audit needs {', '.join(miss)} (only next-audit --final runs without them)")
    run = Path(a.run_dir)
    dumps = Path(a.reactive_dumps) if a.reactive_dumps else run / "dumps" / "reactive"
    tools = Path(__file__).resolve().parent / "t2r_tools.py"
    import run_paths
    env = dict(os.environ, T2R_PROJECT_DIR=str(run_paths.project_of(run)))
    r = subprocess.run([sys.executable, str(tools), "changed-units", "--run-dir", str(run)] + (["--since-whole"] if a.final else []),
                       capture_output=True, text=True, env=env)
    if r.returncode != 0:
        bad("changed-units failed: " + (r.stderr or r.stdout)[:600])
    try:
        ch = json.loads(r.stdout)
    except ValueError:
        ch = None
    if not isinstance(ch, dict):
        bad("changed-units printed no JSON object: " + (r.stdout or r.stderr)[:600])
    cf = run / ("units-final.json" if a.final else "changed-next.json")
    cf.write_text(json.dumps({"units": ch.get("units") or [], "reviewApplies": ch.get("reviewApplies") or []}, indent=1), encoding="utf-8")
    seed = [u for u in ch.get("units") or [] if isinstance(u, str)]
    if not seed and not ch.get("reviewApplies"):
        out({"step": "none", "changedUnits": cf.as_posix(), "alreadyAudited": ch.get("alreadyAudited") or [],
             "message": "nothing changed that no audit has read" + (": run t2r_tools final-audit with this units file (it stands on the merged module's own audit)" if a.final else "")})
    if a.final:
        out({"step": "unaudited", "changedUnits": cf.as_posix(), "units": seed, "reviewApplies": ch.get("reviewApplies") or [],
             "message": "these changed and no audit has read them: run the targeted audit of the listed units (next-audit without "
                        "--final, T2R-PHASE: merge), then t2r_tools final-audit again (it fails while any is left). Merge and publish "
                        "only if the loop is still within its bounds: after a bound or a gate block stopped the run, this catch-up audit "
                        "is the only step (SKILL.md section 8.5)"})
    units = jload(str(run / "units.json"), "units.json").get("units") or []
    kinds = jload(str(run / "unit-kinds.json"), "unit-kinds.json") if (run / "unit-kinds.json").is_file() else {}
    paths = dump_paths(dumps)
    mine = {u: paths[u] for u in units if u in paths}
    scope = one_hop(seed, units, mine, None if a.neighbours == "all" else moved_units(run, [u for u in seed if u in mine], mine))
    stale, missing = stale_dumps(run, units, kinds, paths, set(scope))
    names = sorted(set(stale) | set(missing))
    if names:
        m = refresh_lambda(a, run, names)
        out({"step": "dump", "auditUnits": len(scope), "units": len(names), **m,
             "then": f"t2r_tools split-bulk --result <the reads file the hook names> --out-dir {dumps}, then t2r_tools next-audit again"})
    cmd = [sys.executable, str(tools), "build-packets", "--run-dir", str(run), "--units", str(run / "units.json"), "--reactive-dumps", str(dumps),
           "--role", "security", "--scope", "delta", "--changed", str(cf), "--module", a.module, "--traditional", a.traditional,
           "--skill-dir", a.skill_dir, "--neighbours", a.neighbours]
    if (run / "catalog.json").is_file():
        cmd += ["--catalog", str(run / "catalog.json")]
    b = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if b.returncode != 0:
        bad("build-packets failed: " + (b.stderr or b.stdout)[:800])
    try:
        pk = json.loads(b.stdout)
    except ValueError:
        pk = None
    if not isinstance(pk, dict):
        bad("build-packets printed no JSON object: " + (b.stdout or b.stderr)[:800])
    out({"step": "launch", "changedUnits": cf.as_posix(), "auditUnits": len(scope), "alreadyAudited": ch.get("alreadyAudited") or [],
         "packets": pk.get("packets"), "promptLinesPerShard": pk.get("prompt") or [],
         "note": "one t2r-security-analyst call per packet (all in one message), each prompt naming its packet file and its T2R-SHARD line"})


TOOLS_TO_LOAD = ["createSessionToken", "listOpenModules", "startOmlEditSession", "endOmlEditSession", "applyModelApiCode", "omlMerge", "omlPublish",
                 "refreshReferences", "searchDependencyElements", "addDependency", "runQuery", "getDataExposure", "getValidationMessages", "openModule", "closeModule", "searchApps", "convertToReactive"]


def _tail(p, n, pat=None, width=260):
    try:
        ls = [l.rstrip() for l in p.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip() and (pat is None or l.startswith(pat))]
    except OSError:
        return []
    return [l[:width] for l in ls[-n:]]


def _json_of(r):
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"error": (r.stderr or r.stdout or "no output")[:200]}


def _segment_base(run):
    """The merges spent before the current follow-up segment (merge_gate.segment_base) and the module's lifetime ceiling."""
    try:
        import merge_gate
        return {"spentBeforeThisSegment": merge_gate.segment_base(run.parent / "state")[0], "lifetimeCeiling": merge_gate.LIFETIME_MERGES}
    except Exception:
        return {"spentBeforeThisSegment": None}


def _kept_token(run):
    """The session token the hooks kept for this run (session_token.py), or None."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import session_token, run_paths
    return session_token.current(run_paths.project_of(run))


def cmd_resume_brief(a):
    """resume-brief: where the run stands, from the run folder, for a manager whose context was compacted. Read-only; prints the kept
    Service Studio session token (the manager has to pass it itself: auto mode refuses a call the token hook has to rewrite) and no
    other credential."""
    run = run_dir_of(a)
    if not run.is_dir():
        bad(f"no run folder at {run}")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import t2r_tools
    tools = Path(__file__).resolve().parent / "t2r_tools.py"
    import run_paths
    env = dict(os.environ, T2R_PROJECT_DIR=str(run_paths.project_of(run)))
    sub = lambda *args: _json_of(subprocess.run([sys.executable, str(tools), *args], capture_output=True, text=True, env=env))
    mod = jload(str(run / "module.json"), "module.json") if (run / "module.json").is_file() else {}
    la = run / "last-apply"
    napplies = len(apply_files(run))
    try:
        hist = jload(str(run / "ledger.json"), "ledger.json").get("history") or []
    except SystemExit:
        hist = []
    flying = []
    rd = run / "returns"
    for lp in sorted(rd.glob("launch-*.json")) if rd.is_dir() else []:
        rec = read_json(lp)
        if not isinstance(rec, dict):
            continue
        typ, aid = rec.get("subagent_type"), re.sub(r"[^A-Za-z0-9_-]", "", str(rec.get("agentId") or ""))
        if aid and not [p for p in rd.glob(f"*{aid}*.json") if not p.name.startswith("launch-")]:
            flying.append({"agent": typ, "phase": rec.get("phase"), "shard": rec.get("shard"), "minutesAgo": round((time.time() - lp.stat().st_mtime) / 60, 1)})
    rc = {}
    if (run / "runtime-check.json").is_file():
        v = read_json(run / "runtime-check.json")
        sk = v.get("sensitiveKeys") if isinstance(v, dict) else None
        rc = ({"verdict": v.get("verdict"), "at": v.get("at"), "sensitiveKeysWithValue": len(sk) if isinstance(sk, (list, dict)) else 0}
              if isinstance(v, dict) else {"error": "runtime-check.json unreadable"})
    gate = sub("gate-check")
    plan = sub("plan-status")
    changed = sub("changed-units", "--run-dir", str(run))
    asked = None   # the startup question (SKILL.md § 1): a main-agent message with a line `T2R-QUESTION: ...` in this run's sessions
    for t in _run_transcripts(run):
        for kind, at, text in _transcript_entries(t):
            if kind == "assistant" and re.search(r"^[ \t>*_-]*T2R-QUESTION:", text, re.M):
                asked = at or asked or 0.0
    try:
        hlist = [h for h in hist if isinstance(h, list)]
        spent_keys = t2r_tools.exhausted_keys(run, hlist, hlist[-1]) if hlist else {}
    except Exception:
        spent_keys = {}
    scratch = [l for l in _tail(run / "changelog.md", 40) if "scratch" in l.lower()][-2:]
    out({"module": {k: mod.get(k) for k in ("name", "key", "active")},
         "merges": {"spent": t2r_tools.merges_spent(run), "cap": t2r_tools.MAX_MERGES, "lastMergeLine": (_tail(run / "merges.log", 1) or [None])[0],
                    **_segment_base(run)},
         "applies": {"saved": napplies, "lastApplyAgeMinutes": round((time.time() - la.stat().st_mtime) / 60, 1) if la.exists() else None},
         "openDefects": next((h for h in reversed(hist) if isinstance(h, list)), []),
         "pastAttemptBudget": spent_keys,
         "startupQuestion": ({"asked": True} if asked is not None else
                             {"asked": False, "nothingToAsk": True} if _read_json_obj(run / STARTUP_QUESTION).get("ask") is False else
                             {"asked": False, "next": "not sent yet: run `t2r_tools startup-question` and post its `message` (first line "
                                                      "T2R-QUESTION:) as it is as your final message, then end the turn (SKILL.md § 1, step 6)"}),
         "agentsWithNoReturnYet": flying,
         "mergeGate": {k: gate.get(k) for k in ("wouldAllow", "reason")},
         "unitsNeedingAudit": {"units": changed.get("units"), "reviewApplies": [r.get("apply") for r in changed.get("reviewApplies") or []],
                                },
         "lastRuntimeCheck": rc, "testAccountsInEnvironment": test_accounts(), "runtimeScratchFolder": scratch,
         "openPlanLines": _tail(run / "changelog.md", 8, ("plan:", "plan-done:", "plan-backfill:")),
         "planBackfillDue": [{"module": b.get("module"), "producers": [p.get("traditional") for p in b.get("producers") or []], "mergesLeft": b.get("mergesLeft")}
                             for b in plan.get("backfill") or []] if isinstance(plan, dict) else [],
         "lastChangelogLines": [l for l in _tail(run / "changelog.md", 40) if not l.startswith(("metrics:", "inherited:"))][-6:],
         "sessionToken": _kept_token(run),
         "sessionTokenUse": "pass it as the top-level sessionToken argument of every Service Studio call; never send PLACEHOLDER or leave it out "
                            "(the hook that refills one is refused in auto mode); never write it to a file, the change log or a message",
         "loadTools": "ToolSearch select:" + ",".join("mcp__servicestudio__" + t for t in TOOLS_TO_LOAD),
         "loadToolsUse": "where the agent runtime defers MCP tools, load these before the first Service Studio call (the line is in Claude "
                         "Code's ToolSearch form; another runtime loads the same tools its own way, or already has them)",
         "next": "read the last changelog lines and the open plan lines, run gate-check/next-audit as the state says; reread a reference file only for the step you are on"})


def _dumps_root(root):
    root = Path(root).resolve() if root else None
    if root is not None and root.name in UNIT_KINDS:  # given one kind's folder (scan --dumps <dumps>/server): read its siblings too
        root = root.parent
    return root


def dump_paths(root):
    """{unit: {"kind", "path"}} for every <root>/<kind>/<unit>.txt that split-bulk wrote (a paths file the manager need not write).
    One entry per name: a name dumped under two kinds keeps the first kind folder in sorted order (use dump_files to keep both)."""
    res = {}
    root = _dumps_root(root)
    for f in sorted(root.glob("*/*.txt")) if root else []:
        if f.parent.name in UNIT_KINDS:
            res.setdefault(f.stem, {"kind": f.parent.name, "path": str(f)})
    return res


def dump_files(root, kinds=None):
    """[(kind, unit, path)] for every <root>/<kind>/<unit>.txt of the given kinds (every kind when None), sorted by kind and name. A
    name that exists under two kinds (a screen and a client action both called Home) is listed under each."""
    root = _dumps_root(root)
    res = []
    for kind in sorted(kinds if kinds is not None else UNIT_KINDS):
        if kind not in UNIT_KINDS or root is None:
            continue
        for f in sorted((root / kind).glob("*.txt")):
            res.append((kind, f.stem, str(f)))
    return res


_NODE = re.compile(r"\s*N\d+\s")
_ARROW = re.compile(r"\s*(?:[TF]?->\d+|cycle->\d+)")


def surface_of(path):
    """A short hash of what a unit passes to the units around it, read from its dump: its header (flow, exposure, roles, parameters,
    variables, lifecycle: every line before the first node or screen action) and every node of its logic except Start, End, comments
    and the plain assignments to a local variable: calls with their arguments, conditions and gates, aggregates and SQL, raises,
    loops, JavaScript, destinations, and every assignment to an output or an input (a column blanked before it is returned is
    one). Node ids, arrows and the order of the nodes are left out. In a widget tree only block uses and calls count. A change in
    what the unit does for its callers and callees changes it; a rename of a local variable or a re-layout does not. None when the
    dump cannot be read."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return None
    head, kept, in_head, widgets, ports = [], [], True, False, set()
    for l in text.splitlines():
        m = re.match(r"(?:IN|OUT)\s+(\w+)", l)
        if in_head and m:
            ports.add(m.group(1))
        if in_head and (_NODE.match(l) or l.startswith(("SCREEN_ACTION", "WIDGETS"))):
            in_head = False
        if in_head:
            head.append(l.rstrip())
            continue
        if l.startswith("WIDGETS"):
            widgets = True
            continue
        if widgets:
            if re.search(r"\bCALL_\w+|\baction=|\bsrc=", l):
                kept.append(l.strip())
            continue
        if l.startswith("SCREEN_ACTION"):
            kept.append(l.strip())
            continue
        nm = re.match(r"\s*N\d+\s+(\w+)(.*)", l)
        if not nm:
            continue
        kind, rest = nm.group(1), _ARROW.sub("", nm.group(2)).strip()
        if kind in ("Start", "End", "COMMENT", "Comment"):
            continue
        if kind == "ASSIGN":
            body = rest[rest.index("]") + 1:] if "]" in rest else rest
            mine = [s.strip() for s in body.split(";") if s.strip() and re.split(r"[.\[\s=]", s.strip(), maxsplit=1)[0] in ports]
            if mine:
                kept.append("ASSIGN " + ";".join(mine))
            continue
        kept.append(kind + " " + rest)
    return hashlib.sha256(("\n".join(head) + "\n--\n" + "\n".join(sorted(kept))).encode("utf-8")).hexdigest()[:16]


def moved_units(run, seed, paths):
    """The seed units whose surface differs from the one recorded when a Security packet last held them (audited-surface.json), or
    that were never recorded: only their neighbours are pulled into a targeted audit (one_hop)."""
    rec = jload(str(run / "audited-surface.json"), "audited-surface.json") if (run / "audited-surface.json").is_file() else {}
    rec = rec if isinstance(rec, dict) else {}
    return {u for u in seed if u not in paths or rec.get(u) is None or rec.get(u) != surface_of(paths[u]["path"])}


def record_surface(run, names, paths):
    """Remember each audited unit's surface, for the next targeted packet."""
    p = run / "audited-surface.json"
    rec = jload(str(p), "audited-surface.json") if p.is_file() else {}
    rec = rec if isinstance(rec, dict) else {}
    for u in names:
        s = surface_of(paths[u]["path"]) if u in paths else None
        if s:
            rec[u] = s
    p.write_text(json.dumps(rec, indent=1, sort_keys=True), encoding="utf-8")


def one_hop(seed, units, paths, moved=None):
    """The seed units plus what they call or instantiate (action= / src= in their dumps) and the units whose dumps call or
    instantiate them: a targeted audit's scope, read from the dumps instead of a getReferrers call per unit. With `moved` (the seed
    units whose surface changed, moved_units) only those bring their neighbours: a unit whose own logic changed and whose parameters,
    exposure, roles and calls did not changes nothing for the units around it."""
    names = set(units)
    refs = {}
    for u in units:
        try:
            t = Path(paths[u]["path"]).read_text(encoding="utf-8")
        except (OSError, KeyError, TypeError):
            t = ""
        refs[u] = (set(re.findall(r"\baction=(\w+)", t)) | set(BLOCK_SRC.findall(t))) & names
    seed = [u for u in seed if u in names]
    reach = set(seed) if moved is None else set(seed) & set(moved)
    out_ = set(seed) | {x for u in reach for x in refs.get(u, ())} | {v for v, r in refs.items() if r & reach}
    return [u for u in units if u in out_]


LOGIC_RULES = ["topics/data-fetching.md", "topics/actions-logic.md", "topics/state-variables.md", "topics/login-auth.md",
               "topics/lifecycle-events.md", "topics/conversion-residuals.md", "data-sensitivity.md"]
UI_RULES = ["topics/ui-widgets.md", "topics/block-conversion.md", "topics/pagination.md", "topics/link-button-destinations.md"]


def logic_view(src, dst):
    """The dump without its widget tree (the lines from WIDGETS on): what the Logic analyst reads of a screen or block with no
    validation error. The widgets are the UI analyst's."""
    text = Path(src).read_text(encoding="utf-8")
    m = re.search(r"^WIDGETS\b.*$", text, re.M)
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    Path(dst).write_text(text[:m.start()] + "WIDGETS (left out: the UI analyst reads them; the full dump is fullReactiveDumpPath)\n"
                         if m else text, encoding="utf-8")
    record_dump(dst)
    return str(dst)


def unreferenced_units(paths, include_public=False):
    """Server actions, client actions and blocks no other dump calls, instantiates or names, and that are not public: nothing in
    the module reaches them, so editing them changes nothing a user sees. A call (`action=`), an instance (`src=`) and any other mention
    of the name in another unit's dump count as a reach: a function used only inside an expression (`IsAdmin()`) is reached though it
    has no `action=` line. What no dump shows still reaches a unit (a timer, a REST or SOAP method, a platform event, another module
    for a public one), so such a unit stays listed, never hidden from an error or a security finding. With include_public, a public unit
    counts too: nothing in THIS module reaches it, although a module that consumes it might (the completeness gaps use this: they are
    reported, not fixed)."""
    refs = set()
    texts = {}
    mentions = {}   # a word -> the units whose dump holds it
    for u, p in paths.items():
        try:
            t = Path(p["path"]).read_text(encoding="utf-8")
        except (OSError, KeyError, TypeError):
            continue
        texts[u] = t
        refs |= set(re.findall(r"\baction=(\w+)", t)) | set(BLOCK_SRC.findall(t))
        for w in set(re.findall(r"\w+", t)):
            mentions.setdefault(w, set()).add(u)
    return sorted(u for u, t in texts.items() if paths[u].get("kind") in ("server", "client", "block") and u not in refs
                  and not (mentions.get(u, set()) - {u})
                  and (include_public or "public=True" not in t[:400]))


def closest_traditional(u, tpaths):
    """The Traditional unit a Reactive unit comes from: the same name, else the longest Traditional unit whose name starts it
    (Item_Edit_SaveSrv comes from the screen Item_Edit). (name, path entry) or (None, None)."""
    if u in tpaths:
        return u, tpaths[u]
    best = max((t for t in tpaths if u.startswith(t + "_")), key=len, default=None)
    return (best, tpaths[best]) if best else (None, None)


def role_packets(a, run, units, paths):
    """The first-loop Logic (logic-errors) and UI (ui-best-practices) packets, so the manager does not build them by hand."""
    tpaths = dump_paths(a.traditional_dumps) if a.traditional_dumps else {}
    val = jload(str(run / "validation.json"), "validation.json") if (run / "validation.json").is_file() else {}
    names = set(units)

    def unit_for(m):  # the run_log shape carries `unit`; a hand-written or raw message only its path
        if m.get("unit") in names:
            return m["unit"]
        segs = [s for s in str(m.get("path") or m.get("ownerPath") or "").split("/") if s]
        return next((s for s in segs[:2] if s in names), None)
    if isinstance(val, list):  # a raw getValidationMessages list
        val = {"errors": [m for m in val if isinstance(m, dict) and str(m.get("type", "")).lower() == "error"],
               "warnings": [m for m in val if isinstance(m, dict) and str(m.get("type", "")).lower() == "warning"]}
    owned = solver_owned(run) if a.role == "logic" else set()  # errors error-groups.json gives to the solvers
    if owned and isinstance(val, dict):
        val = {**val, "errors": [m for m in (val.get("errors") or []) if isinstance(m, dict) and error_id(m) not in owned]}
    msgs = [{**m, "unit": unit_for(m)} for k in ("errors", "warnings") for m in (val.get(k) or []) if isinstance(m, dict)] if isinstance(val, dict) else []
    err_units = {unit_for(m) for m in (val.get("errors") or []) if isinstance(m, dict)} if isinstance(val, dict) else set()
    if (val.get("errors") if isinstance(val, dict) else None) and not any(m["unit"] for m in msgs):
        bad("validation.json has errors but none of them names a unit of --units, so every packet would go out with an empty "
            "validation slice. The run_log hook writes it from getValidationMessages: read validation again instead of writing the file")
    helpers = jload(a.helper_results, "helper results") if a.helper_results else []
    sk = Path(a.skill_dir)
    extra = [r for r in a.rule_files.split(",") if r]
    if a.role == "ui":
        role, picked, base = "ui-best-practices", [u for u in units if paths[u]["kind"] in ("screen", "block")], UI_RULES + ["../ui-fidelity.md"]
        if getattr(a, "changed", None):  # a later UI pass: only the units a widget edit touched, so the analyst's coverage matches
            touched = set(jload(a.changed, "changed-units output").get("uiTouched") or [])
            picked = [u for u in picked if u in touched]
            if not picked:
                bad("the changed-units output lists no uiTouched screen or block: no UI pass is needed")
    else:
        role, picked, base = "logic-errors", list(units), list(LOGIC_RULES)
        if any(paths[u]["kind"] == "script" for u in units) or any(
                "JAVASCRIPT " in Path(paths[u]["path"]).read_text(encoding="utf-8") for u in units if Path(paths[u]["path"]).is_file()):
            base.append("topics/converted-scripts.md")
    rules = [str(sk / "reference/rules/README.md")] + [str(sk / "reference/rules" / r) for r in base] + [
        r if Path(r).is_absolute() else str(sk / "reference/rules" / r) for r in extra]
    views = 0
    unref = set(unreferenced_units(paths))

    def entry(u):
        nonlocal views
        e = {"name": u, "kind": paths[u]["kind"], "reactiveDumpPath": paths[u]["path"]}
        if u in tpaths:
            e["traditionalDumpPath"] = tpaths[u]["path"]
        if role == "logic-errors" and paths[u]["kind"] in ("screen", "block") and u not in err_units:
            e["fullReactiveDumpPath"] = paths[u]["path"]
            e["reactiveDumpPath"] = logic_view(paths[u]["path"], run / "views" / "reactive" / f"{u}.txt")
            if u in tpaths:
                e["fullTraditionalDumpPath"] = tpaths[u]["path"]
                e["traditionalDumpPath"] = logic_view(tpaths[u]["path"], run / "views" / "traditional" / f"{u}.txt")
            views += 1
        return e
    size = a.size or (40 if role == "logic-errors" else 10 ** 6)
    eg = error_groups_file(run) if role == "logic-errors" and not owned else {}
    if role == "ui-best-practices":  # what the fixes took away from what the user saw, against the run's first dump
        import visual_parity  # and the Traditional popups that became plain screens (popup-check)
        eg = {"groups": lost_visual_groups(a, picked) + visual_parity.popup_groups(a, run, picked)}
    gof = {u: g["id"] for g in eg.get("groups") or [] for u in g.get("units") or []}
    groups = {}
    for u in picked:  # an error group's units stay in one shard, so its errors can be closed there
        groups.setdefault(gof.get(u) or re.split(r"[_/]", u, maxsplit=1)[0], []).append(u)
    n = max(1, -(-len(picked) // size))
    bins = [[] for _ in range(n)]
    for g in sorted([g[i:i + size] for g in groups.values() for i in range(0, len(g), size)], key=lambda g: -len(g)):
        min(bins, key=len).extend(g)
    plan = [sorted(b) for b in bins if b]
    note = a.note or ("Screens and blocks with no validation error come as logic views: their reactiveDumpPath leaves the widget tree "
                      "out (the UI analyst reads it); open fullReactiveDumpPath only when a finding depends on a widget. "
                      + (f"The {len(owned)} validation errors that error-groups.json gives to the solvers are left out of `validation`: "
                         "do not propose fixes for them; look for what raises no error. " if owned else "")
                      if role == "logic-errors" else
                      "Behaviour and visible changes against the Traditional screen: widget mapping, bindings, events, destinations, "
                      "pagination and sort wiring, Form and default-button behaviour, Traditional-only blocks left beside their Reactive "
                      "replacement, and visible changes: for every widget, how it should look given the Traditional widget it replaces "
                      "(widgets added or gone, style classes added, dropped or changed, Reactive default classes the Traditional screen "
                      "did not have, such as a Form's `form card`), texts and labels that differ. Exact rendered sizes wait for the "
                      "runtime comparison. ")
    written = []
    waiting = waiting_stand_ins(run)
    for i, names in enumerate(plan, 1):
        pk = {"role": role, "moduleName": a.module, "traditionalModule": a.traditional, "units": [entry(u) for u in names],
              "ruleFiles": rules, "validation": [m for m in msgs if m.get("unit") in names], "helperResults": helpers,
              "knownOpen": known_open(run), "reviewApplies": [], "note": note, "triage": True,
              "unreferencedUnits": sorted(unref & set(names))}
        if waiting:
            pk["waitingStandIns"] = waiting
            pk["note"] += ("`waitingStandIns` lists stand-ins and calls this run cannot bind (missing-refs: a reference the user adds, no "
                           "Reactive equivalent, or a module the producer plan converts later): do not report them as `error` or propose a "
                           "fix for them; anything else in those units is reported as usual. ")
        if role == "ui-best-practices":
            pk.update(visual_parity.ui_extras(run))  # theme stylesheets and migration-module blocks, when the run saved them
        mine = [{k: g[k] for k in ("id", "units", "symbols", "patterns", "recipe", "fix", "errors")}
                for g in eg.get("groups") or [] if set(g.get("units") or []) & set(names)]
        if mine:
            pk["errorGroups"] = mine
            pk["note"] += (("`errorGroups` lists what the run's fixes removed from what the user saw (ui-diff: texts, labels, icons, inline "
                            "styles of the first dump that are gone): restore each one in the widget that replaced it, with the finding's "
                            "`group` and the item ids in `closesErrors`, or list it in `openErrors` with the reason it goes (a mock or "
                            "leftover removed on purpose). `PP` groups (popup-check) are Traditional popups whose Reactive screen opens as a "
                            "page: `parity`, fixed as a popup again (topics/widget-mapping.md, Popup_Editor Conversion Pattern). ") if role == "ui-best-practices" else
                           ("`errorGroups` joins the validation errors, and the completeness gaps the scan found (items with `gap`), by "
                            "root cause: fix each group with one design, put the ids of the items each edit removes in its "
                            "`closesErrors` (with the finding's `group`), and list any item you cannot close in `openErrors` with the reason. "))
        p = run / (f"packet-{role}-{i}of{len(plan)}.json" if len(plan) > 1 else f"packet-{role}.json")
        archive_packet(run, p)
        p.write_text(json.dumps(pk, indent=1), encoding="utf-8")
        written.append(str(p))
    out({"role": role, "packets": written, "units": len(picked), "logicViews": views, "shards": len(plan),
         "prompt": [f"T2R-SHARD: {i}/{len(plan)}" for i in range(1, len(plan) + 1)] if len(plan) > 1 else []})


def sec_entry(u, kmap, paths, tpaths):
    """A Security packet unit: its Reactive dump and, when --traditional-dumps is given, the Traditional unit it comes from, so the
    analyst can compare what the conversion changed (traditionalDumpOf names it when the name differs)."""
    e = {"name": u, "kind": kmap[paths[u]["kind"]], "reactiveDumpPath": paths[u]["path"]}
    t, tp = closest_traditional(u, tpaths)
    if tp:
        e["traditionalDumpPath"] = tp["path"]
        if t != u:
            e["traditionalDumpOf"] = t
    return e


def cmd_build_packets(a):
    run = Path(a.run_dir)
    units = jload(a.units, "units file")["units"]
    if not (a.paths or a.reactive_dumps):
        bad("give --reactive-dumps <folder split-bulk wrote> (or a --paths file)")
    paths = jload(a.paths, "paths file") if a.paths else dump_paths(a.reactive_dumps)
    if a.role in ("solve", "review"):
        if a.role == "review" and not a.standard:
            bad("--role review needs --standard logic or --standard ui")
        return (solve_packets if a.role == "solve" else review_packets)(a, run, paths)
    catalog = jload(a.catalog, "catalog") if a.catalog else {"strip": {}}
    known = jload(a.known, "known-classes file") if a.known else []
    if a.dumps:
        load_server_dumps(a.dumps)   # refuses an unreadable dumps file before any packet is written
    if a.scope == "delta" and getattr(a, "changed", None) and a.role == "security":
        ch = jload(a.changed, "changed-units output")
        # the changed units and their neighbours, not every unit of --units
        seed = [u for u in ch.get("units") or [] if isinstance(u, str)]
        mine = {u: paths[u] for u in units if u in paths}
        moved = None if getattr(a, "neighbours", "moved") == "all" else moved_units(run, [u for u in seed if u in mine], mine)
        every = list(units)
        units = one_hop(seed, units, mine, moved)
        flagged = set(leak_flagged(run))   # the units the leak-check flagged are read too, changed or not
        units = [u for u in every if u in set(units) | flagged]
        if not units and not [r for r in (ch.get("reviewApplies") or []) if isinstance(r, dict)]:
            bad("the changed-units output names no unit of --units: nothing to audit (a fast-path or read-only iteration needs no packet)")
        # a wide apply that names no unit still needs its lambda read (the gate asks for it): a packet with no units, only reviewApplies
    unknown = [u for u in units if u not in paths]
    if unknown:
        bad(f"no dump for {len(unknown)} unit(s): {unknown[:10]} (dump them with gen-dump-all, then split-bulk into --reactive-dumps)")
    changed = [u for u in units if dump_state(paths[u]["path"]) == "changed"]
    if changed:
        bad(f"dumps edited after split-bulk / compact wrote them: {changed[:10]}. The analyst must read the module, not an edited "
            "copy: dump those units again with the generators")
    unverified = [u for u in units if dump_state(paths[u]["path"]) == "unverified"]
    if True:  # whole and delta packets alike: a dump taken before an apply changed its unit is stale (so only changed units need re-dumping)
        touched = last_touch(run)
        stale = [u for u in units if u in touched and Path(paths[u]["path"]).is_file() and Path(paths[u]["path"]).stat().st_mtime < touched[u]]
        if stale:
            bad(f"dumps older than the last apply that changed the unit: {stale[:10]}. Dump those units again (gen-dump-all --names-file "
                "<changed-units list>); the dumps of units no apply changed stay valid")
    if a.role in ("logic", "ui"):
        role_packets(a, run, units, paths)
    trad = jload(str(run / "traditional.json"), "traditional.json") if (run / "traditional.json").is_file() else {}
    tpaths = dump_paths(a.traditional_dumps) if getattr(a, "traditional_dumps", None) else {}
    unref = set(unreferenced_units(paths))
    gp = run / "scan" / "gate-plan.json"
    guarded = {g["action"]: g["why"] for g in (jload(str(gp), "gate plan").get("screenGuarded") or [])
               if isinstance(g, dict) and g.get("action")} if gp.is_file() else {}
    static = set(jload(a.static, "static units") if a.static else [])
    sj = run / "scan" / "scan.json"
    judge = [f for f in ((jload(str(sj), "scan output").get("findings") or []) if sj.is_file() else [])
             if isinstance(f, dict) and f.get("needsJudgement")]   # scan findings a script cannot settle (client-record-write)
    cl = [c for c in (jload(a.clusters, "clusters") if a.clusters else []) if c["representative"] in units]
    clone = {s for c in cl for s in c["same"]}
    sk = Path(a.skill_dir)
    # the README must be listed so that check-analyst accepts the packet; the digest settles most cases, the full files are opened on demand
    rules = [str(sk / "reference/rules/README.md"), str(sk / "reference/rules/security-digest.md")] + [str(sk / "reference/rules" / r) for r in a.rule_files.split(",") if r]
    reps = [u for u in units if u not in clone and u not in static]
    kmap = {"screen": "screen", "block": "block", "server": "serverAction", "client": "clientAction", "script": "script"}
    import t2r_tools   # units that share a prefix stay together, at most MAX_SHARDS shards
    plan = t2r_tools.shard_units(reps, a.size or 60)
    review = []
    if getattr(a, "changed", None):
        ch = jload(a.changed, "changed-units output")
        review = [r for r in (ch.get("reviewApplies") or []) if isinstance(r, dict) and isinstance(r.get("apply"), int)]
    if not plan and review:
        plan = [[]]   # review only: the lambdas of reviewApplies, no unit to read
    note = a.note or ("Security audit shard %d of %d. Read `reference/rules/security-digest.md` first; open a full rule file only for a case it does not settle. "
                      "Units under `equivalents[].same` are structurally identical to their representative (hash verified by the manager): audit the representative and list the `same` units in auditedUnits too. "
                      "Units under `scannedStatic` are lookups the manager's script verified; list them in auditedUnits without reading them. "
                      "`knownClasses` are defect classes already found and fixed in this module: do not repeat them unless the fix is missing or wrong. "
                      "`screenGuarded` lists exposed server actions that only screens call, whose roles the platform checks on every server call the screen makes: no gate inside them is needed or missing (security-digest.md, exposed surface item 1). "
                      "`scanJudge` lists what the scan flagged and only a reading settles (client-record-write: a record the browser sends, "
                      "written as sent): compare with the Traditional unit and report a `security` finding when the conversion opened it. "
                      "Do not write lambdas: describe each fix.")
    if review:
        note += (" `reviewApplies` lists applies the gate could not scope to named units: read each lambda file (`path`), audit every unit it "
                 "changes (add any it changes to your reading), and list each apply number in `reviewedApplies`.")
    written = []
    for i, names in enumerate(plan, 1):
        eq = [c for c in cl if c["representative"] in names]
        pk = {"moduleName": a.module, "traditionalModule": a.traditional, "role": "security", "scope": a.scope, "knownOpen": known_open(run),
              "knownHardening": known_hardening(run), "knownClasses": known, "catalog": {"sensitiveColumns": {e: sorted(v) for e, v in catalog.get("strip", {}).items()}},
              "ruleFiles": rules,
              "units": [sec_entry(u, kmap, paths, tpaths) for u in names],
              "triage": True, "unreferencedUnits": sorted(unref & set(names)),
              "equivalents": eq,
              "scannedStatic": sorted(static & set(units)) if i == 1 else [],
              "reviewApplies": review if i == 1 else [],
              "traditionalRoles": trad_roles(trad, names),
              "screenGuarded": [{"action": u, "why": guarded[u]} for u in names if u in guarded],
              "scanJudge": [{k: f.get(k) for k in ("class", "unit", "evidence")} for f in judge if f.get("unit") in names],
              "unverifiedDumps": [u for u in names if u in unverified],
              "validation": [], "helperResults": [], "dataExposure": str(run / "dataexposure.json") if (run / "dataexposure.json").is_file() else None,
              "note": note % (i, len(plan)) if "%d" in note else note}
        p = run / ("packet-security-%dof%d.json" % (i, len(plan)) if len(plan) > 1 else "packet-security.json")
        archive_packet(run, p)
        p.write_text(json.dumps(pk, indent=1), encoding="utf-8")
        written.append(str(p))
    record_surface(run, [u for b in plan for u in b] + sorted(clone) + sorted(static & set(units)), paths)
    out({"shards": len(plan), "sizes": [len(b) for b in plan], "packets": written, "unitsAudited": len(reps), "unverifiedDumps": unverified,
         "viaClusters": len(clone), "viaStaticScan": len(static & set(units)), "prompt": [f"T2R-SHARD: {i}/{len(plan)}" for i in range(1, len(plan) + 1)] if len(plan) > 1 else []})


# ------------------------------------------------------------------ gate-check / status
def newest_analyst_returns(run, types):
    """{(agent type, shard): (mtime, path, return)}: the returns the merge gate reads before the next merge (merge_gate.newest_gated,
    the one selector; the agent type is read as merge_gate.return_type reads it), of the agent types in `types`. Unreadable and
    unparsed returns are left out."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import merge_gate as gate
    run = Path(run)
    try:
        prev = gate.prev_merge_time(run)
    except Exception:
        prev = 0.0
    newest = gate.newest_gated(run, prev, strict=False)[0]
    return {k: v for k, v in newest.items() if k[0] in types and v[2].get("unparsed") is not True}


def open_findings(run, unparsed=None):
    """The Logic and UI analyst `error` findings the merge gate will block the next merge on: merge_gate.error_findings, the gate's own
    selector, with the gate's previous-merge time (merge_gate.prev_merge_time), state open or unsaid, one item per unit and defect.
    A finding with a lambda is listed too (hasLambda: it goes through fix-refs); `needs` says what closes it. A finding that is
    compile-clean and wrong at run time (a lost row context, a wrong filter, a missing guard) is on no other list, so it is found
    only here. `unparsed`, a list when given, receives the returns the gate would refuse unread ({"return", "type", "why"}): an
    unparsed newest analyst return, or a returns/ file that cannot be read."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import contextlib, io
    import merge_gate as gate, t2r_tools
    run = Path(run)
    units = _read_json_obj(run / "units.json").get("units")
    units = [u for u in units if isinstance(u, str)] if isinstance(units, list) else []
    with contextlib.redirect_stderr(io.StringIO()):   # the gate's load() prints before it exits; strict=False turns that into "no apply"
        try:
            prev = gate.prev_merge_time(run)
        except Exception:
            prev = 0.0
        newest, unreadable = gate.newest_gated(run, prev, strict=False)
        found = gate.error_findings(run, prev, units, t2r_tools.fastpath, t2r_tools._scan, t2r_tools.covers, newest=newest, strict=False)
    if unparsed is not None:
        unparsed.extend({"return": p.name, "type": typ, "why": "unparsed: re-run that analyst"}
                        for (typ, _), (t, p, v) in sorted(newest.items(), key=lambda kv: (kv[0][0], kv[0][1] or "")) if v.get("unparsed") is True)
        unparsed.extend({"return": n, "type": None, "why": "cannot be read as a JSON object"} for n in sorted(unreadable))
    seen, res = set(), []
    for e in found:
        key = (e["unit"], str(e["defect"] or "")[:80])
        if e["state"] == "closed" or key in seen:
            continue
        seen.add(key)
        res.append({"unit": e["unit"], "area": e["area"], "defect": str(e["defect"] or "")[:200], "return": e["return"].name,
                    "needs": ("a `fixed:` or `left:` line saying what the apply did" if e["state"] == "unsaid" else
                              "an apply that changes the unit (or `contested:` with the evidence, or `needs-user:` for a decision only the user can make)"),
                    "hasLambda": e["hasLambda"], **({"needsTraditional": e["needsTraditional"]} if e["needsTraditional"] else {})})
    return res


def cmd_open_findings(a):
    run = run_dir_of(a)
    if not run.is_dir():
        bad(f"no run folder at {run}")
    unparsed = []
    found = open_findings(run, unparsed)
    out({"count": len(found), "open": found, "unparsedReturns": unparsed,
         "next": ("each one goes into the next batch of applies (write the lambda from its description and the Traditional dump of the unit; "
                  "one with hasLambda goes through fix-refs), then a `fixed:` (or `left:`) line saying what the apply did; one that is not a "
                  "defect gets a `contested:` line with the evidence; one only the user can decide (a new role, a redesign: no source, rule "
                  "or probe settles it) gets `needs-user: <unit> — <the decision and the options>`, which the report lists. `needs` says "
                  "what each one still lacks" if found else "nothing waits")
                 + ("; re-run the analyst of each return in unparsedReturns: the gate refuses a merge while one is there" if unparsed else "")})


def cmd_gate_check(a):
    here = Path(__file__).resolve().parent
    proj = Path(a.project_dir) if a.project_dir else project_dir()
    env = dict(os.environ, T2R_PROJECT_DIR=str(proj), T2R_GATE_DRYRUN="1")
    r = subprocess.run([sys.executable, str(here / "merge_gate.py")], input=json.dumps({"tool_name": "mcp__x__omlMerge"}), capture_output=True, text=True, env=env)
    msg = (r.stderr or "").strip()
    out({"wouldAllow": r.returncode == 0, "reason": msg.replace("omlMerge blocked: ", "") or None if r.returncode else None,
         "noAudit": msg or None if r.returncode == 0 else None,   # the applies that change no unit, and why (css-only, inert-ui, layout-only, ...)
         "openAnalystFindings": (lambda r: len(open_findings(r)) if r is not None and r.is_dir() else 0)(__import__("run_paths").current_run(proj)),   # `open-findings` lists them (the gate's rules)
         "note": "dry run: nothing was counted against the cap of five"}, 0 if r.returncode == 0 else 1)


def _sec_summary(p):
    v = read_json(p)
    if not isinstance(v, dict):   # a return that is not an object is no summary
        return None
    f = v.get("findings") if isinstance(v.get("findings"), list) else []
    sev = {}
    for x in f:
        s = str(x.get("severity", "?")) if isinstance(x, dict) else "?"
        sev[s] = sev.get(s, 0) + 1
    return {"file": p.name, "ageMinutes": round((time.time() - p.stat().st_mtime) / 60, 1), "auditedUnits": len(v.get("auditedUnits") or []),
            "findings": sev, "capturedByHook": v.get("capturedBy") == "hook", "source": v.get("source") or v.get("agentType")}


def cmd_status(a):
    run = run_dir_of(a)
    if not run.is_dir():
        bad(f"no run folder at {run}")
    out(status_data(run))


def _next_command(mod, open_keys):
    """What the next session runs, from the run state alone (never from a note in the project)."""
    key = f" --module-key {mod['key']}" if mod.get("key") else ""
    if mod.get("active") is not False:
        return f"run_control reset-run --resume{key}", "the run is still active: resume it"
    if open_keys:
        return (f"run_control reset-run --resume --follow-up{key}",
                "the run ended with open ledger keys: when the user asks for more in this session, fix them in a follow-up")
    return (f"run_control reset-run --resume --follow-up{key}",
            "the run ended with no open ledger key: continue only when the user asks for more (a follow-up)")


def status_data(run):
    """The run state `status` prints and next-session.md is generated from."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    lines = lambda p: [l for l in p.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()] if p.exists() else []
    units = _read_json_obj(run / "units.json").get("units")
    units = units if isinstance(units, list) else None
    applies = [n for n, _ in apply_files(run)]   # a file whose name is not a number is no apply (and no crash)
    ledger = read_json(run / "ledger.json")
    history = ledger.get("history", []) if isinstance(ledger, dict) else None
    sec = sorted(run.glob("security-*.json"), key=lambda p: p.stat().st_mtime)
    la = run / "last-apply"
    newest = next((p for p in reversed(sec) if re.fullmatch(r"security-\d+\.json", p.name)), None)
    rets = {}
    if (run / "returns").is_dir():
        for p in (run / "returns").glob("t2r-*.json"):
            typ = re.match(r"(t2r-[a-z-]+?)-[0-9a-f]{8,}", p.name)
            typ = typ.group(1) if typ else p.stem
            rets[typ] = rets.get(typ, 0) + 1
    chlog = lines(run / "changelog.md")
    try:   # a Security return is stale only after an apply that changed a unit: a fast-path apply (CSS-only, inert widget edit) does not
        import merge_gate
        stale_after = merge_gate.last_unit_change(run)
    except Exception:
        stale_after = la.stat().st_mtime if la.exists() else 0.0
    res = {"units": len(units) if units else None, "applies": len(applies), "lastApplyAgeMinutes": round((time.time() - la.stat().st_mtime) / 60, 1) if la.exists() else None,
           "merges": [l.split("\t")[-1] for l in lines(run / "merges.log")], "gatePasses": len(lines(run.parent / "state" / "gate-passes.log")),
           "newestSecurityReturn": _sec_summary(newest) if newest else None,
           "securityReturnIsStale": bool(newest and newest.stat().st_mtime < stale_after),
           "securityReturns": [s.name for s in sec], "analystReturns": rets,
           "ledgerHistoryEntries": len(history) if isinstance(history, list) else None,
           "lastChangelogLines": [l[:200] for l in chlog[-5:]]}
    import t2r_tools
    mod = {k: v for k, v in t2r_tools._read_module(run).items() if k in ("name", "key", "active", "startedAt")}
    hist = history if isinstance(history, list) else []
    try:   # merges left in the current segment (the run, or the follow-up the user asked for), never past the module's lifetime ceiling
        import merge_gate as gate
        state = run.parent / "state"
        n, retry = gate.next_merge(run, state)[:2]
        spent = n if retry else n - 1
        left = max(min(gate.MAX_MERGES - (spent - gate.segment_base(state)[0]), gate.LIFETIME_MERGES - spent), 0)
    except Exception:   # no readable gate state: count what the logs show, against one segment
        spent = max(len(res["merges"]), res["gatePasses"])
        left = max(t2r_tools.MAX_MERGES - spent, 0)
    # the open keys are the last list of the ledger's history: a follow-up's {"segment": ...} marker is not one
    last = next((h for h in reversed(hist) if isinstance(h, list)), [])
    open_keys = [str(k) for k in last]
    cmd, why = _next_command(mod, open_keys)
    res.update({"module": mod, "runState": "active" if mod.get("active") is not False else "ended", "mergesSpent": spent,
                "mergesLeft": left, "openLedgerKeys": open_keys, "nextCommand": cmd, "next": why})
    return res


def write_next_session(run, by):
    """<run>/next-session.md, generated from status_data after end-run / reset-run, so a handoff note always says what the run
    folder says. Never fails the command that wrote it."""
    try:
        if not run.is_dir():
            return
        st = status_data(run)
        mod = st["module"]
        name = mod.get("name") or "(not named)"
        body = [f"# Next session: {name}", "",
                f"Generated by `{'run_control' if by in ('reset-run', 'end-run') else 't2r_tools'} {by}` at {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} from the run folder; "
                "do not edit. The run state is what `t2r_tools status` prints now, not this note or any other note in the project.", "",
                f"- Module: {name} (key {mod.get('key') or 'not recorded'})",
                f"- Run: {st['runState']}",
                f"- Merges: {st['mergesSpent']} spent, {st['mergesLeft']} left",
                f"- Open ledger keys: {', '.join(st['openLedgerKeys']) or 'none'}",
                f"- Applies saved: {st['applies']}",
                f"- Next: {st['next']}" + (f": `{st['nextCommand']}`" if st["nextCommand"] else "")]
        (run / "next-session.md").write_text("\n".join(body) + "\n", encoding="utf-8")
    except Exception as e:  # a handoff note never costs the command
        print(f"next-session.md not written ({e!r})", file=sys.stderr)


# ------------------------------------------------------------------ runtime-scope
STYLE_SHEET_REASONS = {"css-only", "css-only style block"}   # CSS reaches every screen that loads it


def pass_mode(rows):
    """"visual" when every apply of the window is style-only (changed-units marks each row styleOnly), else "behaviour". A visual pass
    runs the paired capture and only opens the screens: a style change reaches no data, logic or role, and the next behaviour pass
    (a checkpoint, and always before the wrap-up: final-audit) runs the full checks."""
    rows = [r for r in rows or [] if isinstance(r, dict)]
    return "visual" if rows and all(r.get("styleOnly") is True for r in rows) else "behaviour"


def _scope_out(obj, through=None):
    """Prints the scope and saves it as <run>/runtime-scope.json (hook-protected): the apply guard lets a runtime tester go only
    with a T2R-PASS line that a scope taken after the last apply allows (apply_guard.check_tester). throughApply (the newest apply the
    scope saw that the published build holds) goes with it: check-runtime copies it into the pass, so the next scope starts after it."""
    try:
        run = run_dir_of(argparse.Namespace())
        if run.is_dir():
            (run / "runtime-scope.json").write_text(json.dumps({"mode": obj.get("mode"), "screens": obj.get("screens"), "at": time.time(),
                                                                **({"throughApply": through} if isinstance(through, int) else {})}),
                                                    encoding="utf-8")
    except OSError as e:
        print(f"runtime-scope.json not written ({e!r})", file=sys.stderr)
    out(obj)


def scope_changes(a):
    """(changes, throughApply, note): what the pass after this scope has to cover. With a run folder (units.json and applies/), the
    applies the newest runtime pass has not seen (changed-units --since-pass), across merges: the scope is taken after the merge and
    publish, when the merge window is already empty. Without one, the --changed file (the saved output of changed-units, or
    {"units": [...]})."""
    run = run_dir_of(argparse.Namespace())
    if (run / "units.json").is_file() and (run / "applies").is_dir():
        import t2r_tools
        doc = t2r_tools.changed_units_doc(run, since_pass=True)
        note = (f"applies {doc['window'][0]}-{doc['window'][-1]} since the last runtime pass" if doc["window"] else
                "no apply since the last runtime pass")
        if a.changed:
            note += " (read from the run folder; --changed is not needed)"
        # the pass tests the published build: an apply saved after the last publish stays in the next window
        return doc, min(t2r_tools.newest_apply(run), t2r_tools.published_apply(run)), note
    if not a.changed:
        bad(f"{run} has no units.json and applies/: give --changed (the saved output of changed-units)")
    return jload(a.changed, "changed units file"), None, None


def cmd_runtime_scope(a):
    """runtime-scope: the screens the next runtime pass has to open, and whether it is a visual or a behaviour pass. Every input
    defaults to the run folder (units.json, screens.json, dumps/reactive; --paths to the dump files split-bulk wrote), so a plain
    `t2r_tools runtime-scope` is the normal call. --paths, when given, is a JSON object {unit: {"kind": screen|block|client|server,
    "path": <dump file>}}, the shape dump_paths builds."""
    run = run_dir_of(argparse.Namespace())
    dumps = a.dumps or str(run / "dumps" / "reactive")
    for label, val, default in (("--units", a.units, run / "units.json"), ("--screens", a.screens, run / "screens.json")):
        if not val and not default.is_file():
            bad(f"{label}: no {default.name} in {run} (enum-to-units writes it); give {label}")
    units = set(jload(a.units or str(run / "units.json"), "units file")["units"])
    screens = jload(a.screens or str(run / "screens.json"), "screens file")
    ch, through, window_note = scope_changes(a)
    changed = set(ch.get("changedUnits") or []) | set(ch.get("units") or []) | set(ch.get("alreadyAudited") or [])
    rows = ch.get("applies") if isinstance(ch.get("applies"), list) else []
    tail = f" ({window_note})" if window_note else ""
    if pass_mode(rows) == "visual":
        sheet = any(STYLE_SHEET_REASONS & set(r.get("reasons") or []) for r in rows)
        changed = set(ch.get("uiTouched") or [])
        if sheet:
            _scope_out({"screens": list(screens), "of": len(screens), "mode": "visual",
                 "note": "every apply is style-only and one changes CSS every screen can load: a visual pass (T2R_PASS_MODE=visual) on every screen" + tail},
                       through)
    elif not changed:
        _scope_out({"screens": [], "mode": "behaviour", "note": "no changed units: nothing to retest" + tail}, through)
    mode = pass_mode(rows)
    refs = {}
    for name, d in load_server_dumps(dumps).items():
        refs[name] = {m.group(1) for n in d["nodes"].values() for m in re.finditer(r"action=(\w+)", n)}
    paths = jload(a.paths, "paths file") if a.paths else dump_paths(dumps)
    # What makes a screen reach a unit: a block it places, an action it calls, a screen it opens. Not quoted text (a label "Projects"
    # is no reference), and not a screen a block links to: every screen that places the menu would otherwise reach every screen the
    # menu opens. One run re-tested five screens for a change to one, because of a label and the menu's links.
    screen_set = set(screens)
    for name, v in paths.items():
        if v.get("kind") in ("screen", "block", "client") and v.get("path") and Path(v["path"]).is_file():
            text = Path(v["path"]).read_text(encoding="utf-8")
            bare = re.sub(r'"(?:[^"]|"")*"', '""', text)
            targets = units - screen_set if v.get("kind") == "block" else units
            refs[name] = ({m.group(1) for m in re.finditer(r'\.Named\("([^"]+)"\)', text)} & targets
                          | {u for u in targets if re.search(r"\b%s\b" % re.escape(u), bare) and u != name and len(u) > 3})
    reach = {}

    def reaches(u, seen=()):
        if u in reach:
            return reach[u]
        if u in seen:
            return False
        r = u in changed or any(reaches(v, seen + (u,)) for v in refs.get(u, ()) if v in units)
        reach[u] = r
        return r
    hit = [s for s in screens if reaches(s)]
    _scope_out({"screens": hit, "of": len(screens), "mode": mode,
         "note": "screens that are, or reach through blocks and actions, a changed unit; pass this list as --screens to check-runtime"
                 + ("; every apply is style-only: a visual pass (T2R_PASS_MODE=visual)" if mode == "visual" else "") + tail}, through)


# ------------------------------------------------------------------ check-digest
def cmd_check_digest(a):
    sk = Path(a.skill_dir) if a.skill_dir else Path(__file__).resolve().parent.parent
    dig = sk / "reference/rules/security-digest.md"
    srcs = ["data-sensitivity.md", "topics/security-tampering.md", "topics/roles-permissions.md", "topics/login-auth.md"]
    shas = {s: hashlib.sha256((sk / "reference/rules" / s).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:12] for s in srcs if (sk / "reference/rules" / s).is_file()}
    header = "<!-- sources: " + ", ".join(f"{k} {v}" for k, v in sorted(shas.items())) + " -->"
    text = dig.read_text(encoding="utf-8")
    first = text.split("\n", 1)[0]
    if a.update:
        dig.write_text(header + "\n" + text.split("\n", 1)[1], encoding="utf-8")
        out({"updated": True, "header": header})
    ok = first.strip() == header
    out({"ok": ok, "expected": header, "found": first.strip(),
         "note": None if ok else "a source rule file changed since the digest was written: review the digest against it, then run check-digest --update"}, 0 if ok else 1)


# ------------------------------------------------------------------ ui-diff
# What the user saw on a screen or block, from its dump: texts, labels, icons and inline styles. A fix that replaces a widget must keep
# them (SKILL.md section 4); ui-diff lists what the first dump of the run had and the latest one has lost.
VISUAL = [("text", re.compile(r'\btext="((?:[^"]|"")*)"')), ("label", re.compile(r'\blabel="((?:[^"]|"")*)"')),
          ("icon", re.compile(r"\bIconName\.(\w+)")), ("icon", re.compile(r"^\s*Icon icon=(\w+)", re.M)),
          ("style", re.compile(r'\bext=style="([^"]+)"')), ("title", re.compile(r'\bTitle="((?:[^"]|"")*)"'))]


def visual_tokens(text):
    from collections import Counter
    w = text[text.index("WIDGETS"):] if "WIDGETS" in text else ""
    return Counter((k, v.strip()) for k, rx in VISUAL for v in rx.findall(w) if v.strip())


def pre_root(root):
    """The folder where split-bulk keeps the first dump of every unit: <dumps root>.pre (dumps/reactive -> dumps/reactive.pre)."""
    r = Path(root).resolve()
    if r.name in UNIT_KINDS:
        r = r.parent
    return r.parent / (r.name + ".pre")


def lost_visuals(before, after, units=None):
    """{unit: [{"kind", "value", "count"}]} of the visual tokens a screen or block had in `before` and lacks in `after`."""
    b, a = dump_paths(before), dump_paths(after)
    res = {}
    for u in sorted(set(b) & set(a)):
        if b[u]["kind"] not in ("screen", "block") or (units is not None and u not in units):
            continue
        tb, ta = (visual_tokens(Path(x[u]["path"]).read_text(encoding="utf-8")) for x in (b, a))
        lost = tb - ta
        if lost:
            res[u] = [{"kind": k, "value": v, "count": n} for (k, v), n in sorted(lost.items())]
    return res


def lost_visual_groups(a, units):
    """One errorGroups entry per screen or block that lost visual tokens since the run's first dump (none before any apply)."""
    if not getattr(a, "reactive_dumps", None) or not pre_root(a.reactive_dumps).is_dir():
        return []
    lv = lost_visuals(pre_root(a.reactive_dumps), a.reactive_dumps, set(units))
    return [{"id": f"LV{i}", "units": [u], "symbols": ["lost-visual"], "patterns": ["lost-visual"], "recipe": False,
             "fix": ["SKILL.md section 4: a widget a fix adds or replaces looks like what the Traditional screen showed"],
             "errors": [{"id": f"lost:{u}:{t['kind']}:{t['value']}", "unit": u, "symbol": "lost-visual", "gap": True,
                         "detail": f"{t['kind']} {t['value']!r} (x{t['count']}) was on {u} in the run's first dump and is gone"} for t in toks]}
            for i, (u, toks) in enumerate(sorted(lv.items()), 1)]


IN_DEFAULT = re.compile(r"^IN (\w+):\S+(?: \(optional\))? default=(.+)$", re.M)
DECLARED = re.compile(r"^(SCREEN_ACTION|DATA_ACTION|SCREEN_AGGREGATE|VAR) (\w+)", re.M)


def structure_tokens(text):
    """What a unit is made of, from its dump: block instances by source block, their event wiring, the default of every input, and the
    names of its actions, data actions, aggregates and variables. Returns (Counter, number of widgets). The widgets are the nodes of
    t2r_checks.widget_tree, which folds the continuation lines of a multi-line expression or script argument into their widget, so a
    script reformatted onto fewer lines loses no widget."""
    from collections import Counter
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import t2r_checks
    head = text.partition("\nWIDGETS")[0]
    c = Counter()
    for n, d in IN_DEFAULT.findall(head):
        c[("input default", f"{n} = {d.strip()}")] += 1
    for k, n in DECLARED.findall(head):
        c[(k.lower().replace("_", " "), n)] += 1
    nodes = t2r_checks.widget_tree(text)
    for node in nodes:
        x = node["text"]
        m = BLOCK_INSTANCE.search(x)
        if m:
            c[("block instance", m.group(1))] += 1
            for ev in (x.rpartition(" events=")[2].split(";") if " events=" in x else []):
                if ev.strip():
                    c[("event wiring", f"{m.group(1)}: {ev.strip()}")] += 1
    return c, len(nodes)


def lost_structure(before, after, units=None):
    """{unit: [{"kind", "value", "count"}]} of the block instances, event wirings, input defaults, declared actions / variables and widgets a
    screen or block had in `before` and lacks in `after` (a changed default shows as the old one lost; a fallen widget count is one item)."""
    b, a = dump_paths(before), dump_paths(after)
    res = {}
    for u in sorted(set(b) & set(a)):
        if b[u]["kind"] not in ("screen", "block") or (units is not None and u not in units):
            continue
        (cb, nb), (ca, na) = (structure_tokens(Path(x[u]["path"]).read_text(encoding="utf-8")) for x in (b, a))
        items = [{"kind": k, "value": v, "count": n} for (k, v), n in sorted((cb - ca).items())]
        if na < nb:
            items.append({"kind": "widgets", "value": f"{nb} widgets in the first dump, {na} now", "count": nb - na})
        if items:
            res[u] = items
    return res


def cmd_ui_diff(a):
    before = a.before or str(pre_root(a.after))
    if not Path(before).is_dir():
        bad(f"no first dumps at {before}: split-bulk keeps them there on its first run (pass --before)")
    units = set(names_from(a)) if (a.names or a.names_file) else None
    res, st = lost_visuals(before, a.after, units), lost_structure(before, a.after, units)
    out({"before": before, "after": a.after, "units": len(set(res) | set(st)), "lost": res, "structure": st}, 0 if not (res or st) else 1)


# ------------------------------------------------------------------ error-groups, solve / review packets, fix-refs
# The errors a conversion leaves, by the API the Reactive module cannot reach (defect-categories.md). A recipe is a fixed sequence of
# steps; the rest need judgement. Each entry: (pattern, the unknown name it matches, recipe, where the fix is described, the rule
# files a solver reads for it, whether the solver also gets the widget-mapping rows that name it).
ERROR_PATTERNS = [
    ("table-sort", re.compile(r"^List_SortColumn"), True, "defect-categories.md #7", ["topics/pagination.md", "topics/state-variables.md"], False),
    ("pagination", re.compile(r"^StartIndex$"), True, "defect-categories.md #11", ["topics/pagination.md"], False),
    ("traditional-function", re.compile(r"^(?:GetUser|GetPersonalAreaName)$"), True, "defect-categories.md #14",
     ["topics/login-auth.md", "topics/state-variables.md"], False),
    ("notify", re.compile(r"^(?:Deprecated_)?Notify(?:GetMessage|Widget)?$"), False, "defect-categories.md #10",
     ["topics/lifecycle-events.md", "topics/block-conversion.md"], True),
    ("library-widget-api", re.compile(r"^(?:Popup_|Widget_)"), False, "topics/widget-mapping.md, reference-module popup destinations",
     ["topics/lifecycle-events.md", "topics/block-conversion.md"], True),
    # completeness gaps (scan findings and the converter's mock stand-ins): no validation error, but a behaviour lost
    ("session-overwrite", re.compile(r"^session-overwrite$"), True, "defect-categories.md, Completeness gaps: stored value overwrites the input",
     ["topics/state-variables.md"], False),
    ("submit-rerun-preparation", re.compile(r"^submit-rerun-preparation$"), False, "defect-categories.md, Completeness gaps: Preparation re-run",
     ["topics/lifecycle-events.md"], False),
    ("missing-script-dependency", re.compile(r"^missing-script-dependency$"), False, "defect-categories.md, Completeness gaps: missing library",
     ["topics/converted-scripts.md"], False),
    ("list-mutated-on-server", re.compile(r"^list-mutated-on-server$"), True, "defect-categories.md, Completeness gaps: list changed on the server",
     ["topics/conversion-residuals.md"], False),
    ("animated-label", re.compile(r"^animated-label$"), True, "defect-categories.md, Completeness gaps: animated label over its value",
     ["topics/conversion-residuals.md"], False),
    ("enter-submit", re.compile(r"^enter-submit$"), True, "defect-categories.md, Completeness gaps: Enter no longer signs in",
     ["topics/conversion-residuals.md"], False),
    ("stand-in", re.compile(r"^stand-in$"), False, "defect-categories.md, Completeness gaps: unconnected stand-in",
     ["topics/conversion-residuals.md"], False),
    ("lost-use", re.compile(r"^lost-use$"), False, "defect-categories.md, Completeness gaps: dropped use (an unused converter stand-in the Traditional module used)",
     ["topics/conversion-residuals.md", "topics/widget-mapping.md"], False),
    ("lost-wiring", re.compile(r"^lost-wiring$"), False, "defect-categories.md, Completeness gaps: lost trigger (an unused converter <Owner>_<Action>Srv)",
     ["topics/lifecycle-events.md", "topics/block-conversion.md"], False),
]
GAP_CLASSES = ("session-overwrite", "submit-rerun-preparation", "missing-script-dependency", "list-mutated-on-server", "animated-label",
               "enter-submit")
STAND_IN = re.compile(r"\bMock\b|\bDummy function\b|\bimplement me\b|\bstand-in\b", re.I)
# Functions the converter writes on purpose (CreatePageNameAndOwnerEspaceIdentifier): GetApplicationName returns the application name and
# GetOwnerEspaceIdentifier is the argument placeholder GetApplicationName(GetOwnerEspaceIdentifier()) needs. Their reminders say "Mock" or
# "Dummy function" but there is nothing to implement, so they are no stand-in gap (a rewording of the comments is not a gap).
INTENTIONAL_FUNCTIONS = ("GetApplicationName", "GetOwnerEspaceIdentifier")
QUOTED = re.compile(r"(?<!\w)'([^']+)'")  # (?<!\w): the apostrophe of "Can't" opens no name
REF = re.compile(r"\b(?:action=|src=|onclick=|onchange=|DESTINATION )(\w+)")
MAX_CALLERS = 3  # an action more screens call than this is fixed in the action: its callers do not join one group


def error_id(m):
    """The error's ownerKey, or a hash of its path and text when the message has none (a hand-made list)."""
    k = m.get("ownerKey")
    if isinstance(k, str) and k:
        return k
    return "e" + hashlib.sha1(f"{m.get('ownerPath') or m.get('path')}|{m.get('detail')}|{m.get('message')}".encode("utf-8")).hexdigest()[:10]


def error_symbol(m):
    """The name the error cannot resolve: the first quoted name of its detail (or message), up to its first member access."""
    for field in ("detail", "message"):
        q = QUOTED.search(str(m.get(field) or ""))
        if q:
            return re.split(r"[.\[(]", q.group(1))[0].strip()
    return ""


def error_pattern(sym):
    for name, rx, recipe, ref, rules, wm in ERROR_PATTERNS:
        if rx.search(sym or ""):
            return {"pattern": name, "recipe": recipe, "fix": ref, "rules": rules, "widgetMapping": wm}
    return {"pattern": "other", "recipe": False, "fix": None, "rules": list(LOGIC_RULES), "widgetMapping": False}


def validation_errors(path, names):
    """The error messages of a run_log validation file (or a raw getValidationMessages list), each with its unit, id and symbol."""
    val = jload(path, "validation file")
    if isinstance(val, list):
        errs = [m for m in val if isinstance(m, dict) and str(m.get("type", "")).lower() == "error"]
    else:
        errs = [m for m in (val.get("errors") or []) if isinstance(m, dict)] if isinstance(val, dict) else []
    res = []
    for m in errs:
        u = m.get("unit") if m.get("unit") in names else None
        if u is None:
            segs = [s for s in str(m.get("path") or m.get("ownerPath") or "").split("/") if s]
            u = next((s for s in segs[:2] if s in names), None)
        res.append({**m, "unit": u, "id": error_id(m), "symbol": error_symbol(m)})
    return res


def dump_refs(paths):
    """{unit: the units its dump calls, instantiates or navigates to}."""
    names, refs = set(paths), {}
    for u, v in paths.items():
        try:
            t = Path(v["path"]).read_text(encoding="utf-8")
        except (OSError, KeyError, TypeError):
            t = ""
        refs[u] = (set(REF.findall(t)) & names) - {u}
    return refs


def origins(u, kinds, refs):
    """The screens and blocks whose fix the error in unit u is part of: u itself for a screen or block; for an action, the screens and
    blocks that reach it through calls (up to MAX_CALLERS of them), else the longest screen or block name the converter prefixed it
    with (<Screen>_<Action>Srv, <Screen>_PreparationSrv), else the action itself."""
    if kinds.get(u) in ("screen", "block"):
        return {u}
    seen, todo, found = {u}, [u], set()
    while todo:
        x = todo.pop()
        for c, r in refs.items():
            if x in r and c not in seen:
                seen.add(c)
                if kinds.get(c) in ("screen", "block"):
                    found.add(c)
                else:
                    todo.append(c)
    if 0 < len(found) <= MAX_CALLERS:
        return found
    if found:
        return {u}
    pre = [s for s, k in kinds.items() if k in ("screen", "block") and u.startswith(s + "_")]
    return {max(pre, key=len)} if pre else {u}


def group_number(gid):
    m = re.fullmatch(r"G(\d+)", gid) if isinstance(gid, str) else None
    return int(m.group(1)) if m else 0


def error_groups(errs, kinds, refs, max_agents, prior=None):
    """Errors joined by root cause: an error joins the screens and blocks its fix belongs to (origins), and errors that share one
    of them are one group, so no two solvers change the same unit. Every group is one solver's work; the recipe groups share a solver,
    and above max_agents the smallest judgement groups share one too.

    Ids are stable across runs of `error-groups` (`prior` is the earlier error-groups.json): a group with the unit set of an earlier
    group keeps that group's id, any other group gets a number no earlier group had. Solver returns, reviews and `--group` name a
    group by its id, so an id never moves to another group's units when the errors change."""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    placed = [e for e in errs if e["unit"]]
    orig = [origins(e["unit"], kinds, refs) for e in placed]
    for i, os_ in enumerate(orig):
        for o in os_:
            parent[find(("e", i))] = find(("o", o))
    comp = {}
    for i in range(len(placed)):
        comp.setdefault(find(("e", i)), []).append(i)
    groups = []
    for members in comp.values():
        es = [placed[i] for i in members]
        units = sorted({e["unit"] for e in es} | {o for i in members for o in orig[i]})
        pats = {e["symbol"]: error_pattern(e["symbol"]) for e in es}
        groups.append({"units": units, "symbols": sorted(s for s in pats if s),
                       "recipe": all(p["recipe"] for p in pats.values()),
                       "patterns": sorted({p["pattern"] for p in pats.values()}),
                       "fix": sorted({p["fix"] for p in pats.values() if p["fix"]}),
                       "rules": list(dict.fromkeys(r for p in pats.values() for r in p["rules"])),
                       "widgetMappingNames": sorted({s for s, p in pats.items() if p["widgetMapping"] and s}),
                       "errors": [{k: e.get(k) for k in ("id", "unit", "symbol", "ownerPath", "path", "message", "detail", "gap") if e.get(k) is not None}
                                  for e in es]})
    groups.sort(key=lambda g: (-len(g["errors"]), g["units"][0]))
    prior = prior if isinstance(prior, dict) else {}
    before = {tuple(g["units"]): g["id"] for g in prior.get("groups") or []
              if isinstance(g, dict) and isinstance(g.get("units"), list) and group_number(g.get("id"))}
    last = max([prior.get("lastGroupNumber") if isinstance(prior.get("lastGroupNumber"), int) else 0] + [group_number(i) for i in before.values()])
    taken = set()
    for g in groups:
        old = before.get(tuple(g["units"]))
        if old and old not in taken:
            g["id"] = old
            taken.add(old)
    for g in groups:
        if "id" not in g:
            last += 1
            g["id"] = f"G{last}"
    judge = [[g["id"]] for g in groups if not g["recipe"]]
    rec = [g["id"] for g in groups if g["recipe"]]
    size = {g["id"]: len(g["units"]) for g in groups}
    cap = max(1, max_agents - (1 if rec else 0))
    while len(judge) > cap:
        judge.sort(key=lambda b: sum(size[x] for x in b))
        judge[0:2] = [judge[0] + judge[1]]
    return groups, judge + ([rec] if rec else []), [e for e in errs if not e["unit"]]


def migration_animated_label(run):
    """False when facts.json lists the module's references and no migration module among them (OutSystemsReactiveMigration, or a name
    ending in Migration) has an AnimatedLabel block: the instances are then another module's (OutSystems UI's floats as it should).
    True otherwise, a missing or unreadable facts.json included: the converter places the migration module's block."""
    try:
        mods = json.loads((Path(run) / "facts.json").read_text(encoding="utf-8")).get("modules")
    except (OSError, ValueError, AttributeError):
        return True
    if not isinstance(mods, dict) or not mods:
        return True
    return any(isinstance(v, dict) and "AnimatedLabel" in (v.get("blocks") or [])
               for k, v in mods.items() if k == "OutSystemsReactiveMigration" or k.endswith("Migration"))


ANIMATED_LABEL_GAP = ("{n}; its block, the migration module's AnimatedLabel, keeps its root class `active` whatever the input holds, so the "
                      "label sits floated over the value in every state, where the Traditional label is a placeholder while the input is empty "
                      "and floats above the value once it has one. Apply conversion-residuals.md, \"Animated label over its value\", in this "
                      "unit (its OnReady), then check it running. Close it without a change only when the instances are another module's "
                      "AnimatedLabel (say which, from the model): the runtime capture's `overlap` flags decide.")


ENTER_SUBMIT_GAP = ("{n}. The Traditional page was one form, so Enter in the user name or password clicked its default button; the Reactive "
                    "inputs sit in no Form, so Enter does nothing and the user has to click Log In. Apply conversion-residuals.md, \"Enter no "
                    "longer signs in\", in this unit, then check Enter running (the runtime pass signs in with Enter first). Close it without "
                    "a change only when the Traditional screen did not submit on Enter either (say how you know, from its dump).")


def completeness_gaps(run, src, names, scan_file=None, unused=(), reported=None):
    """The completeness gaps that join the error groups: the scan's residue and dependency findings (scan/scan.json) and the
    converter's mock stand-ins (its Reminder comments in the validation warnings). Each is an item the Logic analyst closes or explains.

    Two kinds of finding are not gaps. The converter's intentional functions (INTENTIONAL_FUNCTIONS) are no stand-in. A gap in a unit in
    `unused` (nothing in the module calls or instantiates it) is not worth a fix: it goes to `reported` instead, for the report's
    "Unused units left in place" (a public unit's line says its consumers outside the module are unknown). Compile errors in such a unit
    still join the groups, they are not gaps."""
    gaps = []
    sp = Path(scan_file) if scan_file else run / "scan" / "scan.json"
    if sp.is_file():
        seen = {}
        for f in jload(str(sp), "scan output").get("findings") or []:
            if isinstance(f, dict) and f.get("class") in GAP_CLASSES and f.get("unit") in names:
                detail = f.get("evidence", "")
                if f["class"] == "animated-label":
                    if not migration_animated_label(run):
                        continue
                    detail = ANIMATED_LABEL_GAP.format(n=detail)
                if f["class"] == "enter-submit":
                    detail = ENTER_SUBMIT_GAP.format(n=detail)
                k = f"gap:{f['class']}:{f['unit']}"
                seen[k] = seen.get(k, 0) + 1
                gaps.append({"id": f"{k}:{seen[k]}", "unit": f["unit"], "symbol": f["class"], "detail": detail, "gap": True})
    val = jload(str(src), "validation file")
    warns = (val.get("warnings") or []) if isinstance(val, dict) else [m for m in val if isinstance(m, dict) and str(m.get("type", "")).lower() == "warning"]
    for m in warns:
        if isinstance(m, dict) and m.get("id") == "Reminder" and STAND_IN.search(str(m.get("detail") or "")):
            segs = [s for s in str(m.get("path") or m.get("ownerPath") or "").split("/") if s]
            u = m.get("unit") if m.get("unit") in names else next((s for s in segs[:2] if s in names), None)
            if u and u not in INTENTIONAL_FUNCTIONS and not any(g["unit"] == u and g["symbol"] == "stand-in" for g in gaps):
                gaps.append({"id": f"gap:stand-in:{u}", "unit": u, "symbol": "stand-in", "detail": str(m.get("detail"))[:200], "gap": True})
    keep = []
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import converter_leftovers
    for g in gaps:
        uses = converter_leftovers.traditional_uses(run, g["unit"]) if g["unit"] in unused and g["symbol"] == "stand-in" else []
        if uses:
            keep.append({"id": f"gap:lost-use:{g['unit']}", "unit": g["unit"], "symbol": "lost-use", "gap": True,
                         "detail": (f"nothing in the Reactive module calls the stand-in {g['unit']}, but the Traditional module uses {g['unit']} in "
                                    f"{', '.join(uses)}: the conversion dropped that use (a widget argument, a call, an output read). Read where "
                                    f"those Traditional units use it, and give the Reactive widget or action the same effect (topics/widget-mapping.md "
                                    f"for the widget's Reactive way: a chart's format goes in its Reactive configuration, not a server function). "
                                    f"Do not delete {g['unit']} as a leftover; once the use is restored it may go. Its reminder: {g['detail'][:120]}")})
            continue
        if g["unit"] in unused:
            if reported is not None:
                reported.append({**{k: g[k] for k in ("id", "unit", "symbol", "detail")},
                                 "note": "no dump of the module reaches this unit; a timer, a REST or SOAP method, a platform event or (for a public unit) "
                                         "another module can still use it: say so in the report and leave it in place"})
        else:
            keep.append(g)
    tmod = "<the Traditional module>"
    for w in converter_leftovers.lost_wiring(run, warns, names):
        u = w["owner"] if w["owner"] in names else w["srv"]
        if w["action"]:
            detail = (f"{w['srv']} is the server half of the Traditional {w['kind']} action {w['owner']}/{w['action']}, and nothing calls it: the "
                      f"trigger that ran it in Traditional (an On Notify, a container or link On Click) was not carried over. Find it in the Traditional "
                      f"dump of {w['owner']} (events=Notify->{w['action']}, onclick={w['action']}); when the dump shows none, the manager's "
                      f"getReferrers({tmod}, \"{w['owner']}/{w['action']}\", screenAction) decides. Then read what that trigger reaches in Reactive "
                      f"now (the instance's handler, usually the generic PostbackHandler, and the owner's Preparation). When that re-run reloads the same "
                      f"data from the same state, {w['srv']} is superseded: keep it, list it under \"Unused units left in place\" with the handler that "
                      f"replaced it, and the gap is closed. When it does not (the state is not re-read, or the reload reads a stand-in), restore it: a "
                      f"client action {w['action']} in {w['owner']} that calls {w['srv']} and assigns its outputs (as Preparation does with its "
                      f"PreparationSrv), wired to that trigger. No caller in Traditional either: the action was dead there too; say so and leave "
                      f"{w['srv']} in place.")
        else:
            detail = (f"{w['srv']} is a converter server half (<Owner>_<Action>Srv) nothing calls; its Traditional action was not found in "
                      "dumps/traditional: find the owner and action, then treat it as a lost trigger (defect-categories.md, Completeness gaps).")
        keep.append({"id": f"gap:lost-wiring:{w['srv']}", "unit": u, "symbol": "lost-wiring", "detail": detail, "gap": True})
    return keep


def cmd_error_groups(a):
    run = Path(a.run_dir)
    latest = run / "validation-latest.json"
    src = Path(a.validation) if a.validation else (latest if latest.is_file() else run / "validation.json")
    names = jload(str(run / "units.json"), "units.json").get("units") or []
    kinds = jload(str(run / "unit-kinds.json"), "unit-kinds.json") if (run / "unit-kinds.json").is_file() else {}
    paths = dump_paths(a.reactive_dumps) if a.reactive_dumps else {}
    kinds = {**{u: v["kind"] for u, v in paths.items()}, **kinds}
    errs = validation_errors(str(src), set(names))
    reported = []
    gaps = completeness_gaps(run, src, set(names), a.scan, unused=set(unreferenced_units(paths, include_public=True)), reported=reported)
    errs += gaps
    waiting = awaiting_reference(run)  # their fix is a reference the user adds (missing-refs): no solver or analyst round for them
    held = [e for e in errs if e["id"] in waiting]
    errs = [e for e in errs if e["id"] not in waiting]
    prior = _read_json_obj(run / "error-groups.json")   # the earlier grouping keeps its ids; an unreadable file is as good as none
    if not errs:
        # Nothing left to fix, but the file still says so: the earlier iteration's groups are done (they must not stay on disk as open
        # work) and the gaps reported as unused units are saved for the report.
        (run / "error-groups.json").write_text(json.dumps(
            {"source": str(src), "groups": [], "bins": [], "unplaced": [], "solvers": False, "judgementGroups": 0, "solverThreshold": a.solver_threshold,
             "awaitingReference": [e["id"] for e in held],
             "lastGroupNumber": prior.get("lastGroupNumber") if isinstance(prior.get("lastGroupNumber"), int) else 0, "reportedGaps": reported},
            indent=1, ensure_ascii=False), encoding="utf-8")
        bad(f"{src} holds no error and the scan no completeness gap: nothing to group"
            + (f" ({len(reported)} gap(s) in units nothing in the module uses are reported, not fixed: "
               f"{', '.join(sorted({g['unit'] for g in reported}))}; list them under \"Unused units left in place\")" if reported else "")
            + (f" ({len(held)} wait for a reference the user adds or have no Reactive equivalent: missing-refs.json)" if held else ""))
    groups, bins, unplaced = error_groups(errs, kinds, dump_refs(paths), a.max_agents, prior)
    judge = sum(1 for g in groups if not g["recipe"] and any(not e.get("gap") for e in g["errors"]))  # error groups only
    # the solver flow pays for itself only when many errors need judgement: on a module whose errors the Logic analyst fixes in a
    # few applies it added calls, tokens and transitional errors. Below the threshold the Logic
    # analyst owns the errors and gets the groups in its packet.
    solvers = bool(a.solvers) or (not a.no_solvers and judge >= a.solver_threshold)
    last = max([prior.get("lastGroupNumber") if isinstance(prior.get("lastGroupNumber"), int) else 0] + [group_number(g["id"]) for g in groups])
    res = {"source": str(src), "groups": groups, "bins": bins, "unplaced": unplaced, "solvers": solvers,
           "judgementGroups": judge, "solverThreshold": a.solver_threshold, "awaitingReference": [e["id"] for e in held], "lastGroupNumber": last,
           "reportedGaps": reported}
    (run / "error-groups.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    out({"wrote": str(run / "error-groups.json"), "errors": len([e for e in errs if not e.get("gap")]), "gaps": len([e for e in errs if e.get("gap")]),
         "awaitingReference": len(held), "groups": len(groups),
         "judgementGroups": judge, "reportedGaps": reported,
         "solvers": solvers, "solverCalls": len(bins) if solvers else 0, "bins": bins if solvers else [],
         "next": ("solver flow: build-packets --role solve" if solvers else
                  f"analyst flow ({judge} judgement group(s), fewer than {a.solver_threshold}): the Logic packet carries the groups"),
         "summary": [{"id": g["id"], "errors": len(g["errors"]), "units": g["units"], "symbols": g["symbols"], "patterns": g["patterns"],
                      "recipe": g["recipe"]} for g in groups],
         "unplaced": [{"id": e["id"], "path": e.get("ownerPath") or e.get("path"), "detail": e.get("detail")} for e in unplaced]})


# ------------------------------------------------------------------ missing-refs
MOCK_BLOCK = re.compile(r"Mock replacement of '(\w+) ([^']+)'")   # the converter's stand-in for a producer's block: 'OutSystemsUIWeb Structure\Columns3'
UNKNOWN_ACTION = re.compile(r"Unknown '(\w+)' Action\b")
# the Reactive producer to name to the user for a Traditional-only one § 2 found no equivalent for (topics/widget-mapping.md:
# "OutSystemsUIWeb Blocks → OutSystemsUI Reactive"; RichWidgets has none of its own: its blocks come from a migration reference module,
# "Migration reference modules"). Where to look first is reference/dependency-mappings.md, not this table.
REACTIVE_PRODUCER = {"outsystemsuiweb": "OutSystemsUI", "richwidgets": None}
MIGRATION_MODULE = "a migration reference module (OutSystemsReactiveMigration)"


def missing_refs_file(run):
    return _read_json_obj(run / "missing-refs.json")


DEP_NOT_FOUND = re.compile(r"^[-*\s]*dependency:\s*(.+?)\s+not found\b", re.I)   # SKILL.md § 2: `dependency: <element> not found (searched …)`


def not_found_elements(run):
    """The Traditional elements § 2 searched the Reactive libraries for and logged as `dependency: <element> not found`, lower-cased and
    reduced to the element's own name: the change log is the record, so a stand-in whose element is here has no reference to add."""
    p = run / "changelog.md"
    if not p.is_file():
        return set()
    found = set()
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        m = DEP_NOT_FOUND.match(line)
        if m:
            found.add(re.split(r"[.\\\s]+", m.group(1).strip())[-1].lower())
    return found


DEP_ADDED = re.compile(r"^\s*[-*]?\s*dependency:\s*(\S+?)\s+added\b", re.I)


def added_elements(run):
    """The elements § 2 added with addDependency and logged as `dependency: <producer>.<element> added`, lower-cased and reduced to the
    element's own name. A stand-in for one of them is not a reference for the user to add: the module has it, and rewiring the
    stand-in (SKILL.md § 2) is the manager's work. Without this, a stand-in left in place for a while read as a missing reference and
    went into the startup question."""
    p = run / "changelog.md"
    if not p.is_file():
        return set()
    return {re.split(r"[.\\]+", m.group(1).strip())[-1].lower()
            for m in map(DEP_ADDED.match, p.read_text(encoding="utf-8", errors="replace").splitlines()) if m}


# The producer plan the manager writes into each run's change log (reference/convert-producers-first.md, "Converting the producer first"):
#   plan: convert C, B, A (requested: A; decided: …); done: C, B       the order, and the modules published before this run began
#   plan-done: B = B_Reactive                                          written by B's own run when it published
#   plan-backfill: B                                                   written by a run that is taking B's Reactive module as a dependency
PLAN_LINE = re.compile(r"^[-*\s]*plan:\s*convert\s+(.+?)\s*\(requested\b", re.I)
PLAN_DONE_PART = re.compile(r"\bdone:\s*([^;()\n]*)", re.I)
PLAN_DONE = re.compile(r"^[-*\s]*plan-done:\s*(\S+)\s*=\s*(\S+)", re.I)
PLAN_BACKFILL = re.compile(r"^[-*\s]*plan-backfill:\s*(\S+)", re.I)


def _plan_names(text):
    """Module names from a comma list as the manager writes it (backticks and angle brackets around a name are not part of it)."""
    return [n for n in (re.sub(r"[`<>]", "", p).strip() for p in re.split(r"[,\s]+and\s+|,", text or "")) if n]


def _changelog_lines(run):
    p = Path(run) / "changelog.md"
    return p.read_text(encoding="utf-8", errors="replace").splitlines() if p.is_file() else []


def plan_of(run):
    """(plan, done, backfilled) of a run's change log: the modules of its producer plan in conversion order, those published before the
    run began (its plan line's `done:`), and those whose Reactive module it already takes as a dependency (`plan-backfill:` lines).
    The last `plan:` line counts: a plan extended during the run is written again, whole, below the first. All three are empty for a run
    that has no plan."""
    plan, done, back = [], [], []
    for line in _changelog_lines(run):
        m = PLAN_LINE.match(line)
        if m:
            plan = _plan_names(m.group(1))
            d = PLAN_DONE_PART.search(line, m.end())
            done = _plan_names(d.group(1)) if d else []
            continue
        b = PLAN_BACKFILL.match(line)
        if b:
            back.append(re.sub(r"[`<>,]", "", b.group(1)))
    return plan, done, back


def modules_waiting_for_plan(run):
    """The lower-cased Traditional names of the modules a producer plan converts after this run's module and that this run has not
    taken as dependencies yet: a stand-in for one of them cannot be bound now, its Reactive module does not exist."""
    plan, done, back = plan_of(run)
    skip = {n.lower() for n in done + back}
    return {n.lower() for n in plan} - skip


def awaiting_reference(run):
    """The ids of the errors and gaps whose fix waits for a reference the user adds (missing-refs.json), none once it is resolved, and
    always the parked ones: a stand-in with no Reactive equivalent, which no reference the user adds can fix."""
    v = missing_refs_file(run)
    parked = {x for x in v.get("parked") or [] if isinstance(x, str)}
    return parked if v.get("resolvedAt") else parked | {x for x in v.get("awaiting") or [] if isinstance(x, str)}


def cmd_missing_refs(a):
    """The producer modules and elements the fixes need but the Reactive module does not reference, from the validation file: the
    converter's mock stand-ins of a producer's blocks (its `Mock replacement of '<Producer> <Folder>\\<Block>'` reminders, the
    ToBeFixed flow) and the actions the module calls that nothing defines (`Unknown '<X>' Action`, X neither a Reactive nor an own
    Traditional unit). SKILL.md § 2 has already added and rewired what it could (addDependency, reference/dependency-mappings.md); what is
    left and only the user adds in Manage Dependencies (the tool blocked, an element not tried) goes in
    the one startup question (SKILL.md § 1 step 6) and their errors wait (missing-refs.json `awaiting`: error-groups leaves them out,
    so no solver or analyst round is spent on them). --resolved: the user added them (and § 2 refreshed): the errors go back.
    A stand-in whose element § 2 logged as `dependency: <element> not found` in the change log has no reference to add: it is listed
    under `noEquivalent`, not in `ask`, and its errors are `parked`, which stay out of error-groups for good (--resolved keeps them).
    A producer the module already references is named as such in `ask` (the user adds elements from it, not the module).
    An action nothing defines is reported under `notFoundByName`, not as missing: a name lookup of the validation file cannot tell a
    producer the module lacks from an element a reference it has holds (a role action sits under the reference's roles, not among its
    server actions). Only the names given to --confirmed-missing (kept in the file for later runs), after the manager's probe of the
    references found no reference holding them, become `unknownProducer`, wait and join `ask`.
    A producer plan (reference/convert-producers-first.md) adds `waitingForPlan`: stand-ins and confirmed-missing actions of a module
    the plan converts after this one (its Reactive module does not exist yet). They are not asked, their errors are parked, and
    plan-status lists the module to take back once the plan has published that one. A block stand-in is recognised by its producer's
    name; an action by --from-plan <module> given with the --confirmed-missing names that module holds (kept in the file)."""
    run = Path(a.run_dir)
    if a.from_plan and not a.confirmed_missing:
        bad("--from-plan names the plan module that holds the --confirmed-missing names: give both")
    if a.from_plan and a.from_plan.lower() not in {n.lower() for n in plan_of(run)[0]}:
        bad(f"--from-plan {a.from_plan}: the producer plan in this run's change log does not list that module")
    if a.resolved:
        v = missing_refs_file(run)
        v["resolvedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        (run / "missing-refs.json").write_text(json.dumps(v, indent=1, ensure_ascii=False), encoding="utf-8")
        out({"resolved": True, "errorsBack": len(v.get("awaiting") or []), "next": "error-groups again: the errors join the groups"})
    latest = run / "validation-latest.json"
    src = Path(a.validation) if a.validation else (latest if latest.is_file() else run / "validation.json")
    names = set((jload(str(run / "units.json"), "units.json").get("units") or []) if (run / "units.json").is_file() else [])
    trad = (jload(str(run / "traditional.json"), "traditional.json").get("units") or {}) if (run / "traditional.json").is_file() else {}
    val = jload(str(src), "validation file")
    msgs = (list(val.get("errors") or []) + list(val.get("warnings") or [])) if isinstance(val, dict) else [m for m in val if isinstance(m, dict)]
    given = [n.strip() for n in (a.confirmed_missing or "").split(",") if n.strip()]
    confirmed = set(given) | set(missing_refs_file(run).get("confirmedMissing") or [])
    from_plan = {k: v for k, v in (missing_refs_file(run).get("confirmedFromPlan") or {}).items() if isinstance(v, str)}
    if a.from_plan:
        from_plan.update({n: a.from_plan for n in given})
    refs, stand_ins, noeq, parked_ins, plan_wait = {}, {}, {}, {}, {}
    rewire = {}   # stand-ins whose element § 2 added: the manager rewires them, nothing to ask
    not_found = not_found_elements(run)
    added = added_elements(run)
    later = modules_waiting_for_plan(run)
    for m in msgs:
        if not isinstance(m, dict):
            continue
        hit = MOCK_BLOCK.search(f"{m.get('detail') or ''} {m.get('path') or ''}")
        if not hit:
            continue
        tp, element = hit.group(1), hit.group(2).replace("/", "\\")
        segs = [s for s in str(m.get("path") or m.get("ownerPath") or "").split("/") if s]
        unit = m.get("unit") or (segs[1] if len(segs) > 1 and segs[0] == "ToBeFixed" else None)
        rp = REACTIVE_PRODUCER.get(tp.lower(), f"the Reactive version of {tp}") or MIGRATION_MODULE
        name = element.rsplit("\\", 1)[-1]
        if tp.lower() in later:
            # a module the plan converts after this one: its Reactive module does not exist yet, so there is nothing to ask the user to add.
            # The stand-in stays and its errors wait until the plan has published it and this run is taken back (plan-status).
            w = plan_wait.setdefault(tp.lower(), {"producer": tp, "elements": [], "standIns": []})
            if name not in w["elements"]:
                w["elements"].append(name)
            if unit and unit not in w["standIns"]:
                w["standIns"].append(unit)
                parked_ins[unit] = tp
            continue
        if name.lower() in added:
            # § 2 added this element: the module has it, and rewiring the stand-in to it is the manager's work (SKILL.md § 2)
            r = rewire.setdefault(rp, {"producer": rp, "traditionalProducer": tp, "elements": [], "standIns": []})
            if name not in r["elements"]:
                r["elements"].append(name)
            if unit and unit not in r["standIns"]:
                r["standIns"].append(unit)
            continue
        # § 2 searched for this element and found nothing: there is no reference for the user to add, and none will fix its errors
        searched = name.lower() in not_found
        r = (noeq if searched else refs).setdefault(rp, {"producer": rp, "traditionalProducer": tp, "elements": [], "standIns": []})
        if name not in r["elements"]:
            r["elements"].append(name)
        if unit and unit not in r["standIns"]:
            r["standIns"].append(unit)
            (parked_ins if searched else stand_ins)[unit] = rp
    errs = validation_errors(str(src), names)
    unknown = {}
    for e in errs:
        hit = UNKNOWN_ACTION.search(str(e.get("detail") or e.get("message") or ""))
        if hit and hit.group(1) not in names and hit.group(1) not in trad:
            unknown.setdefault(hit.group(1), set()).add(e.get("unit") or "?")
    unsure = {k: v for k, v in unknown.items() if k not in confirmed}
    unknown = {k: v for k, v in unknown.items() if k in confirmed}
    plan_actions = set()
    for k in list(unknown):
        owner = from_plan.get(k)
        if owner and owner.lower() in later:
            # an action of a module the plan converts later: wait for the plan, not for the user
            w = plan_wait.setdefault(owner.lower(), {"producer": owner, "elements": [], "standIns": []})
            w.setdefault("callers", [])
            if k not in w["elements"]:
                w["elements"].append(k)
            w["callers"] = sorted(set(w["callers"]) | unknown.pop(k))
            plan_actions.add(k)
    awaiting, parked = [], []
    for e in errs:
        segs = [s for s in str(e.get("path") or e.get("ownerPath") or "").split("/") if s]
        on = lambda units, segs=segs, e=e: (len(segs) >= 2 and segs[-2].startswith("ToBeFixed\\") and segs[-2].split("\\", 1)[1] in units
                                            or (e.get("unit") in units and segs[:1] == ["ToBeFixed"]))
        if e.get("symbol") in unknown or on(stand_ins):
            awaiting.append(e["id"])
        elif e.get("symbol") in plan_actions or on(parked_ins):
            parked.append(e["id"])
    awaiting += [f"gap:stand-in:{u}" for u in stand_ins]
    parked += [f"gap:stand-in:{u}" for u in parked_ins]
    unknown_l = [{"element": k, "kind": "action", "calledFrom": sorted(v)} for k, v in sorted(unknown.items())]
    unsure_l = [{"element": k, "kind": "action", "calledFrom": sorted(v)} for k, v in sorted(unsure.items())]
    present = sorted((_read_json_obj(run / "facts.json").get("modules") or {}))
    module = (_read_json_obj(run / "module.json").get("name") or "the Reactive module")
    have = {p.lower() for p in present}
    parts = [f"{r['producer']}{' (already referenced: add these elements from it)' if r['producer'].lower() in have else ''}: "
             f"{', '.join(r['elements'])}" for r in refs.values()]
    if unknown_l:
        parts.append("the producer the Traditional module takes " + ", ".join(u["element"] for u in unknown_l)
                     + " from (its Manage Dependencies names it), or its Reactive version")
    ask = (f"References to add in Service Studio (Manage Dependencies on {module}, then tell me): " + "; ".join(parts)) if parts else None
    res = {"source": str(src), "refs": list(refs.values()), "addedNotRewired": list(rewire.values()),
           "noEquivalent": list(noeq.values()), "waitingForPlan": list(plan_wait.values()),
           "unknownProducer": unknown_l,
           "notFoundByName": unsure_l, "referencesPresent": present, "confirmedMissing": sorted(confirmed),
           "confirmedFromPlan": dict(sorted(from_plan.items())), "awaiting": awaiting,
           "parked": parked, "ownTraditionalChecked": bool(trad), "ask": ask}
    (run / "missing-refs.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    nxt = []
    if unsure_l:
        nxt.append("notFoundByName: probe what the references the module has hold (referencesPresent; SKILL.md § 1 step 6, \"An action nothing "
                   "defines\"), fix the names one holds in the fix rounds, and only for the names none holds run missing-refs --confirmed-missing "
                   "<names>.")
    if rewire:
        nxt.append("addedNotRewired: § 2 added these elements but their stand-ins are still in place: rewire each stand-in to its element "
                   "now, in one apply, before the survey goes on (SKILL.md § 2, reference/dependency-mappings.md); they are not asked.")
    if ask:
        nxt.append("run `t2r_tools startup-question`: it puts `ask` in the one startup question (§ 1 step 6); error-groups leaves the "
                   "awaiting errors out; when the user has added them: § 2 refresh, then missing-refs --resolved")
    if noeq:
        nxt.append("noEquivalent: § 2 searched for these and found nothing, so they are not in the question and their errors stay out of the "
                   "fix rounds (--resolved keeps them out); § 9 lists them as \"no Reactive equivalent found\"")
    if plan_wait:
        nxt.append("waitingForPlan: " + ", ".join(w["producer"] for w in plan_wait.values()) + " are converted after this module by the producer plan: not in the question, "
                   "their errors stay out of the fix rounds, § 9 lists them; when the plan has published them, plan-status lists this module "
                   "to take back (reference/convert-producers-first.md, \"Going back\")")
    out({**res, "awaitingCount": len(awaiting), "parkedCount": len(parked), "wrote": str(run / "missing-refs.json"),
         "next": " ".join(nxt) or "no reference is missing: run `t2r_tools startup-question` next (the test account, allow rules and "
                                  "domain may still need asking)"})


def waiting_stand_ins(run):
    """What missing-refs.json says this run cannot bind, for the Logic and UI packets: each stand-in (`unit` is the stand-in block) and
    each call of an action nothing defines (`unit` is the caller), with the element, its producer and why it waits. The references the
    user was asked for drop out once --resolved says they were added."""
    v = missing_refs_file(run)
    res, seen = [], set()
    groups = [("refs", "a reference the user adds"), ("unknownProducer", "a reference the user adds"),
              ("noEquivalent", "no Reactive equivalent found"), ("waitingForPlan", "a module the producer plan converts after this one")]
    for key, why in groups:
        if key in ("refs", "unknownProducer") and v.get("resolvedAt"):
            continue
        for r in v.get(key) or []:
            if not isinstance(r, dict):
                continue
            elements = r.get("elements") or ([r["element"]] if r.get("element") else [])
            for u in (r.get("standIns") or []) + (r.get("callers") or []) + (r.get("calledFrom") or []):
                if isinstance(u, str) and (u, key) not in seen:
                    seen.add((u, key))
                    res.append({"unit": u, "elements": elements, "producer": r.get("producer"), "waitsFor": why})
    return res


def _count_log(p):
    try:
        return len([l for l in Path(p).read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()])
    except OSError:
        return 0


def _merges_left(run, state):
    """Merges the run's current segment still allows (merge_gate: MAX_MERGES per segment, LIFETIME_MERGES in all), from the files
    of a run that may be parked: its merges.log and its state folder's gate-passes.log and segments.log."""
    import merge_gate as gate
    spent = max(_count_log(Path(run) / "merges.log"), _count_log(Path(state) / "gate-passes.log"))
    try:
        base = gate.segment_base(Path(state))[0]
    except Exception:
        base = 0
    return spent, max(0, min(gate.MAX_MERGES - (spent - base), gate.LIFETIME_MERGES - spent))


def cmd_plan_status(a):
    """Which modules of a producer plan must be taken back, read from the run folders of the project (t2r-runs/<module>/run, the
    current one and the others): a module published while it held stand-ins for a module the plan converts after it (`missing-refs`
    `waitingForPlan`, the cycle case, where A uses B and B uses A) can only bind them once that module's Reactive version is published.
    `published` lists every module the plan has published (`plan-done:` lines) with its Reactive name and key: § 2 of a later module
    binds its stand-ins for one of them by that key. `backfill` lists the modules whose stand-ins are ready to bind now, in the order the
    plan converted them, each with the Reactive module and key to add as a dependency, the elements it needs, and the merges its run has
    left (the work needs one, and a follow-up cannot open without a prompt the user typed); `waiting` lists the stand-ins whose module the
    plan has not published yet. Reads only."""
    project = Path(a.project_dir).resolve() if getattr(a, "project_dir", None) else project_dir()
    out(plan_status_data(project))


def plan_status_data(project):
    """What `plan-status` prints, for a project folder (cmd_plan_status; run_docs.py's plan.md)."""
    import run_paths
    cur = run_paths.current_run(project)
    same = lambda x, y: x is not None and os.path.normcase(str(x)) == os.path.normcase(str(y))
    # each module's run folder (an archived run under archive/ is an older run of the module and is not read)
    runs = [(r, run_paths.state_dir(r), same(cur, r)) for r in run_paths.all_runs(project)]
    plan, published = [], {}
    for run, _state, _active in runs:
        p, _done, _back = plan_of(run)
        if len(p) > len(plan):
            plan = p
        mod = _read_json_obj(run / "module.json")
        for line in _changelog_lines(run):
            m = PLAN_DONE.match(line)
            if m:   # B's own run says it published: its Traditional name, its Reactive name and (from module.json) its key
                published[re.sub(r"[`<>,]", "", m.group(1)).lower()] = {"traditional": re.sub(r"[`<>,]", "", m.group(1)),
                                                                        "reactive": re.sub(r"[`<>,]", "", m.group(2)), "key": mod.get("key")}
    backfill, waiting = [], []
    for run, state, active in runs:
        wanted = [w for w in missing_refs_file(run).get("waitingForPlan") or [] if isinstance(w, dict) and w.get("producer")]
        if not wanted:
            continue
        _plan, _done, taken = plan_of(run)
        taken = {n.lower() for n in taken}
        mod = _read_json_obj(run / "module.json")
        ready = []
        for w in wanted:
            name = str(w["producer"]).lower()
            if name in taken:
                continue   # this run already began binding it
            if name in published:
                ready.append({**published[name], "elements": w.get("elements") or [], "standIns": w.get("standIns") or [],
                              **({"callers": w["callers"]} if w.get("callers") else {})})
            else:
                waiting.append({"module": mod.get("name"), "producer": w["producer"], "standIns": w.get("standIns") or []})
        if ready:
            spent, left = _merges_left(run, state)
            own = next((t for t, v in published.items() if v.get("key") and v["key"] == mod.get("key")), None)
            backfill.append({"module": mod.get("name"), "key": mod.get("key"), "traditional": published.get(own, {}).get("traditional"),
                             "runDir": str(run), "active": active, "mergesSpent": spent, "mergesLeft": left, "producers": ready})
    order = {n.lower(): i for i, n in enumerate(plan)}
    backfill.sort(key=lambda b: order.get(str(b.get("traditional") or "").lower(), len(order)))
    if backfill:
        nxt = ("go back to each module in `backfill`, in the order the plan converted them: reference/convert-producers-first.md, "
               "\"Going back\"; one with mergesLeft 0 is not taken back (a follow-up needs the user's own request): list it in § 9")
    elif waiting:
        nxt = "the plan has not published " + ", ".join(sorted({w["producer"] for w in waiting})) + " yet: nothing to take back now"
    else:
        nxt = "nothing to take back"
    return {"plan": plan, "published": sorted(published.values(), key=lambda v: v["traditional"].lower()), "backfill": backfill,
            "waiting": waiting, "next": nxt}


def cmd_write_docs(a):
    """write-docs: the run's eight documents in <run>/migration/ (run_docs.py), from the run folder. Pre-approved; render-report,
    reset-run and end-run run it too."""
    import run_docs
    run = run_dir_of(a)
    if not run.is_dir():
        bad(f"no run folder at {run}")
    r = run_docs.write_docs(run)
    out({"docs": r["docs"], **({"errors": r["errors"]} if r["errors"] else {})}, 1 if r["errors"] else 0)


def error_groups_file(run):
    p = run / "error-groups.json"
    return jload(str(p), "error-groups.json") if p.is_file() else {}


def solver_owned(run):
    """The ids of the errors error-groups.json gives to solvers: none when the file is absent or the solver flow is off."""
    v = error_groups_file(run)
    if not v.get("solvers"):
        return set()
    return {e["id"] for g in v.get("groups") or [] for e in g.get("errors") or [] if isinstance(e, dict) and e.get("id")}


def wm_prefixes(sym):
    """The name and its shorter prefixes of two or more parts (Popup_Upload_GetFile -> Popup_Upload_GetFile, Popup_Upload): the
    widget-mapping rows name the block or widget, not the action the error names."""
    parts = sym.split("_")
    return ["_".join(parts[:k]) for k in range(len(parts), 1, -1)] or [sym]


def context_units(seed, paths, tpaths, limit=12):
    """Units next to the seed in either module's dumps (called, instantiated, navigated to, or calling the seed), read on demand."""
    seed, near = set(seed), set()
    for side in (paths, tpaths):
        refs = dump_refs(side)
        near |= {x for u in seed for x in refs.get(u, ())} | {v for v, r in refs.items() if r & seed}
    return sorted(near - seed)[:limit]


def unit_entry(u, paths, tpaths):
    e = {"name": u}
    if u in paths:
        e.update(kind=paths[u]["kind"], reactiveDumpPath=paths[u]["path"])
    if u in tpaths:
        e["traditionalDumpPath"] = tpaths[u]["path"]
    return e


def check_fresh(run, units, paths):
    """Refuse a packet whose dumps were edited after the tools wrote them, or are older than the last apply that changed their unit."""
    changed = [u for u in units if u in paths and dump_state(paths[u]["path"]) == "changed"]
    if changed:
        bad(f"dumps edited after split-bulk / compact wrote them: {changed[:10]}. Dump those units again with the generators")
    touched = last_touch(run)
    stale = [u for u in units if u in touched and u in paths and Path(paths[u]["path"]).stat().st_mtime < touched[u]]
    if stale:
        bad(f"dumps older than the last apply that changed the unit: {stale[:10]}. Dump those units again (gen-dump-all --names-file)")


def asked_units(a, units, tpaths):
    """On a retry from a solver return: the units its needsTraditional questions name that have a Traditional dump, so the solver
    reads the answer itself (the manager does not)."""
    v = read_json(a.retry_file) if getattr(a, "retry_file", None) else {}
    if v is None:
        return []
    fs = v.get("findings") if isinstance(v, dict) else None
    fs = fs if isinstance(fs, list) else None
    asked = {f.get("unit") for f in fs or [] if isinstance(f, dict) and isinstance(f.get("unit"), str)
             and isinstance(f.get("needsTraditional"), str) and f["needsTraditional"].strip()}
    asked |= {w for f in fs or [] if isinstance(f, dict) for w in re.findall(r"\w+", str(f.get("needsTraditional") or "")) if w in tpaths}
    return sorted(u for u in asked if u in tpaths and u not in units)


def solve_packets(a, run, paths):
    gp = run / "error-groups.json"
    if not gp.is_file():
        bad("no error-groups.json: run `t2r_tools error-groups` first")
    eg = jload(str(gp), "error-groups.json")
    if not eg.get("solvers"):
        bad(f"error-groups.json has the solver flow off ({eg.get('judgementGroups')} judgement group(s), threshold "
            f"{eg.get('solverThreshold')}): the Logic analyst owns these errors. Run error-groups --solvers to force the solver flow")
    by_id = {g["id"]: g for g in eg.get("groups") or []}
    if a.group and a.group not in by_id:
        bad(f"no group {a.group} in error-groups.json (groups: {sorted(by_id)})")
    bins = [[a.group]] if a.group else eg.get("bins") or []
    if not bins:
        bad("error-groups.json has no group for a solver")
    tpaths = dump_paths(a.traditional_dumps) if a.traditional_dumps else {}
    sk = Path(a.skill_dir)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from t2r_tools import slice_rules
    written = []
    for i, b in enumerate(bins, 1):
        gs = [by_id[x] for x in b]
        units = sorted({u for g in gs for u in g["units"]})
        missing = [u for u in units if u not in paths]
        if missing:
            bad(f"no Reactive dump for {missing[:10]}: dump them (gen-dump-all --names-file, then split-bulk) before the solver packet")
        check_fresh(run, units, paths)
        rules = list(dict.fromkeys(["data-sensitivity.md"] + [r for g in gs for r in g["rules"]]))
        if any(paths[u]["kind"] == "script" or "JAVASCRIPT " in Path(paths[u]["path"]).read_text(encoding="utf-8") for u in units):
            rules.append("topics/converted-scripts.md")
        files = [str(sk / "reference/rules/README.md")] + [str(sk / "reference/rules" / r) for r in rules]
        wm = sorted({p for g in gs for s in g["widgetMappingNames"] for p in wm_prefixes(s)})
        tag = a.group or (f"{i}of{len(bins)}" if len(bins) > 1 else "")
        if wm:
            wp = run / f"wm-solve{('-' + tag) if tag else ''}.md"
            wp.write_text(slice_rules((sk / "reference/rules/topics/widget-mapping.md").read_text(encoding="utf-8"), wm), encoding="utf-8")
            files.append(str(wp))
        files.append(str(sk / "reference/defect-categories.md"))
        pk = {"role": "solve", "moduleName": a.module, "traditionalModule": a.traditional,
              "units": [unit_entry(u, paths, tpaths) for u in units],
              "contextUnits": [unit_entry(u, paths, tpaths) for u in context_units(units, paths, tpaths) + asked_units(a, units, tpaths)],
              "errorGroups": [{k: g[k] for k in ("id", "units", "symbols", "patterns", "recipe", "fix", "errors")} for g in gs],
              "ruleFiles": files, "validation": [e for g in gs for e in g["errors"]], "helperResults": [],
              "knownOpen": known_open(run), "reviewApplies": [],
              "note": ("Fix the root cause of each error group: the errors of a group come from one thing the Reactive module cannot "
                       "reach, so one design covers them all, including the parts of that cause that raise no error (a node that still "
                       "calls the Traditional mechanism, a caller that still passes its data). A group whose `recipe` is true follows the "
                       "recipe its `fix` names in defect-categories.md step by step. `contextUnits` are neighbours to read when the fix "
                       "touches them; list one in auditedUnits only when you read it.")}
        if a.group and (a.retry_file or a.fix_file):
            pk["previousAttempt"] = {"lambdaPath": a.fix_file, "resultPath": a.retry_file,
                                     "note": "Your previous fix for this group failed to apply or was rejected by a reviewer: read both "
                                             "files, keep what worked, and return a corrected lambda for each finding."}
        p = run / (f"packet-solve-{tag}.json" if tag else "packet-solve.json")
        archive_packet(run, p)
        p.write_text(json.dumps(pk, indent=1, ensure_ascii=False), encoding="utf-8")
        written.append(str(p))
    n = len(written)
    out({"role": "solve", "packets": written, "groups": bins,
         "prompt": [f"T2R-SHARD: {i}/{n}" for i in range(1, n + 1)] if n > 1 else []})


def fix_index(run):
    return _read_json_obj(run / "fixes.json")


def fix_file(run, idx, digest, info):
    """The gen/ file holding this fix's lambda (written the first time), recorded in fixes.json under the lambda's hash."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import code_ref
    e = idx.get(digest)
    if e and Path(e["path"]).is_file():
        return e
    f = code_ref.write(run, f"fix-{info.get('unit') or 'unit'}", info["lambda"])
    e = {"id": f"F{len(idx) + 1}", "path": f.as_posix(),
         **{k: info.get(k) for k in ("unit", "group", "return", "finding", "closesErrors", "description")}}
    idx[digest] = e
    (run / "fixes.json").write_text(json.dumps(idx, indent=1, ensure_ascii=False), encoding="utf-8")
    return e


def cmd_fix_refs(a):
    """Every lambda of a hook-saved return as a gen/ file and its marker, so the manager applies it by reference without holding it."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import code_ref, fixes
    run = Path(a.run_dir)
    p = Path(a.ret)
    if p.resolve().parent != (run / "returns").resolve():
        bad(f"--return must be a file the capture hook saved in {run / 'returns'}")
    v = jload(str(p), "return")
    if not (isinstance(v, dict) and v.get("capturedBy") == "hook") or v.get("unparsed"):
        bad(f"{p.name} is not a parsed return the capture hook saved")
    solver = fixes.agent_type(v, p).startswith(fixes.SOLVER)
    idx = fix_index(run)
    res = []
    for i, f in enumerate(v.get("findings") or []):
        pe = f.get("proposedEdit") if isinstance(f, dict) else None
        lam = pe.get("modelApiLambda") if isinstance(pe, dict) else None
        if not fixes.norm(lam):
            continue
        digest = fixes.sha(lam)
        info = {"lambda": lam, "unit": f.get("unit"), "group": f.get("group"), "return": p.name, "finding": i,
                "closesErrors": f.get("closesErrors") or [], "description": str(pe.get("description") or "")[:300]}
        e = fix_file(run, idx, digest, info)
        need = list(fixes.standards_for(lam)) if solver else []
        got = fixes.verdicts(run, digest) if solver else {}
        res.append({"fix": e["id"], "unit": f.get("unit"), "group": f.get("group"), "description": info["description"],
                    "code": code_ref.MARKER + e["path"], "sha256": digest, "needsReview": need,
                    "reviews": {k: r[0] for k, r in got.items()},
                    "ready": all(got.get(s, ("",))[0] == "accept" for s in need)})
    if not res:
        bad(f"{p.name} holds no modelApiLambda")
    out({"return": p.name, "fixes": res,
         "use": "pass a fix's `code` as the applyModelApiCode code argument, as it is. A solver's fix applies only when `ready` "
                "(its reviews accept it); the apply guard refuses it otherwise"})


def review_packets(a, run, paths):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import fixes
    std = a.standard
    idx = fix_index(run)
    sf = fixes.solver_fixes(run)
    if a.fixes:
        want = {x.strip() for x in a.fixes.split(",") if x.strip()}
        sf = {d: i for d, i in sf.items() if d in want or (idx.get(d) or {}).get("id") in want}
    newest = {}  # group -> the newest solver return that answers it: an older attempt is superseded, never reviewed
    for _, p, v in fixes.hook_returns(run, fixes.SOLVER):
        for f in v.get("findings") or []:
            if isinstance(f, dict) and f.get("group"):
                newest[f["group"]] = p.name
    sf = {d: i for d, i in sf.items() if a.fixes or newest.get(i["group"], i["return"]) == i["return"]}
    todo = {d: i for d, i in sf.items() if std in fixes.standards_for(i["lambda"]) and (a.fixes or std not in fixes.verdicts(run, d))}
    if not todo:
        bad(f"no solver fix waits for a {std} review" + (" (the ui review covers only fixes that edit widgets)" if std == "ui" else ""))
    eg = jload(str(run / "error-groups.json"), "error-groups.json") if (run / "error-groups.json").is_file() else {}
    by_id = {g["id"]: g for g in eg.get("groups") or []}
    sols, units = [], set()
    for d, i in todo.items():
        e = fix_file(run, idx, d, i)
        sols.append({"fix": e["id"], "sha256": d, "unit": i["unit"], "group": i["group"], "description": i["description"],
                     "lambdaPath": e["path"], "closesErrors": i["closesErrors"]})
        units |= {u for u in [i["unit"]] + list((by_id.get(i["group"]) or {}).get("units") or []) if u in paths}
    if not units:
        bad("none of the fixes names a unit with a Reactive dump: dump the units they change first")
    check_fresh(run, units, paths)
    tpaths = dump_paths(a.traditional_dumps) if a.traditional_dumps else {}
    sk = Path(a.skill_dir)
    base = ["data-sensitivity.md"] + list(LOGIC_RULES) if std == "logic" else UI_RULES + ["topics/widget-mapping.md"]
    files = [str(sk / "reference/rules/README.md")] + [str(sk / "reference/rules" / r) for r in dict.fromkeys(base)]
    pk = {"role": f"review-{std}", "moduleName": a.module, "traditionalModule": a.traditional,
          "units": [unit_entry(u, paths, tpaths) for u in sorted(units)], "solutions": sols,
          "errorGroups": [by_id[g] for g in sorted({s["group"] for s in sols if s["group"] in by_id})],
          "ruleFiles": files, "validation": [], "helperResults": [], "knownOpen": [], "reviewApplies": [],
          "note": (f"Review each solution against the {std} rules before it is applied: read its lambda file, the dumps of the units it "
                   "changes and their Traditional dumps. Accept it only when it fixes the errors it claims to close, keeps what the "
                   "Traditional unit did, names only what exists and breaks no rule in your ruleFiles; otherwise reject it with the "
                   "reason and the rule. Echo each solution's sha256.")}
    # one file per set of fixes: a second review packet built while the first reviewer still runs must not replace what it reads
    tag = hashlib.sha256(",".join(sorted(s["sha256"] for s in sols)).encode("utf-8")).hexdigest()[:8]
    p = run / f"packet-review-{std}-{tag}.json"
    archive_packet(run, p)
    p.write_text(json.dumps(pk, indent=1, ensure_ascii=False), encoding="utf-8")
    out({"role": f"review-{std}", "packets": [str(p)], "solutions": [s["fix"] for s in sols], "prompt": []})


# ------------------------------------------------------------------ wiring
def add_parsers(sp):
    def P(name, **kw):
        p = sp.add_parser(name, **kw)
        if name.startswith("gen-"):
            p.add_argument("--print", action="store_true", help="print the lambda instead of saving it to <run>/gen/ and printing the marker")
        return p
    p = P("gen-dump"); p.add_argument("--names"); p.add_argument("--names-file"); p.add_argument("--json", action="store_true", help="print the code as a JSON string")
    p.add_argument("--client", action="store_true", help="client actions instead of server actions")
    p = P("gen-dump-ui"); p.add_argument("--names"); p.add_argument("--names-file"); p.add_argument("--traditional", action="store_true", help="the Traditional (web) block lambda"); p.add_argument("--json", action="store_true")
    p.add_argument("--screens", action="store_true", help="screens instead of blocks (Reactive, or Traditional with --traditional)")
    p = P("gen-dump-scripts"); p.add_argument("--names"); p.add_argument("--names-file"); p.add_argument("--json", action="store_true")
    p = P("split-bulk"); p.add_argument("--result", required=True); p.add_argument("--out-dir", required=True)
    p = P("gen-catalog"); p.add_argument("--names"); p.add_argument("--names-file"); p.add_argument("--dumps"); p.add_argument("--json", action="store_true")
    p = P("catalog-from-scan"); p.add_argument("--scan-output", required=True); p.add_argument("--out", required=True)
    p.add_argument("--narrow", action="append", metavar="ENTITY=ATTR:TYPE,...", help="the attributes (with their types) a narrow output structure keeps, e.g. User=Id:Identifier,Name:Text; repeat per entity")
    p = P("scan"); p.add_argument("--dumps", required=True); p.add_argument("--catalog"); p.add_argument("--paths"); p.add_argument("--out-dir")
    p.add_argument("--role-cond", help="one role condition for every gate (default: each action takes its Traditional screen's roles)")
    p.add_argument("--traditional-json", help="<run>/traditional.json, for the per-action role conditions")
    p.add_argument("--traditional-dumps", help="the Traditional dumps folder (<kind>/<unit>.txt), for the lost-empty-text check")
    p = P("gen-gate"); p.add_argument("--plan", required=True); p.add_argument("--exception", default="NotAuthorized"); p.add_argument("--message", default="Not authorized.")
    p.add_argument("--scoped", action="store_true"); p.add_argument("--json", action="store_true")
    p.add_argument("--strip-plan", help="scan/strip-plan.json: the strips go in the same lambda, so hardening is one apply")
    p = P("gen-facts"); p.add_argument("--json", action="store_true")
    p = P("facts-from-read"); p.add_argument("--result", required=True); p.add_argument("--out", required=True)
    p = P("names-exist"); p.add_argument("--facts", required=True); p.add_argument("--lambda", dest="lambda_file"); p.add_argument("--code")
    p = P("gen-narrow"); p.add_argument("--run-dir", required=True); p.add_argument("--reactive-dumps", help="the Reactive dumps folder (default: <run>/dumps/reactive)")
    p.add_argument("--expect", type=int, help="objects the probe said it would retype: the lambda throws, and saves nothing, unless it retypes exactly this many")
    p.add_argument("--expect-maps", type=int, help="output assignments the probe said it would map: the lambda throws unless it maps exactly this many")
    p.add_argument("--json", action="store_true")
    p = P("gen-strip"); p.add_argument("--plan", required=True); p.add_argument("--names"); p.add_argument("--names-file"); p.add_argument("--helpers-only", action="store_true"); p.add_argument("--json", action="store_true")
    p = P("gen-layout"); p.add_argument("--names"); p.add_argument("--names-file"); p.add_argument("--json", action="store_true")
    p = P("gen-leftovers"); p.add_argument("--run-dir", help="the run folder (default: the current run, t2r-runs/current.json)")
    p.add_argument("--apply", action="store_true", help="the saving lambda (only after the probe of the same names ran since the last apply)")
    p = P("gen-node-check"); p.add_argument("--names", help="only these units (default: every action of the module)"); p.add_argument("--names-file"); p.add_argument("--json", action="store_true")
    p = P("compact"); p.add_argument("file"); p.add_argument("--out")
    p = P("unit-clusters"); p.add_argument("--dumps", required=True); p.add_argument("--out")
    p = P("build-packets"); p.add_argument("--run-dir", required=True); p.add_argument("--units", required=True); p.add_argument("--paths")
    p.add_argument("--reactive-dumps", help="the Reactive dumps folder split-bulk wrote (<kind>/<unit>.txt): the paths, without a paths file")
    p.add_argument("--traditional-dumps", help="the Traditional dumps folder, for each unit's traditionalDumpPath (Logic, UI and Security packets)")
    p.add_argument("--role", default="security", choices=["security", "logic", "ui", "solve", "review"],
                   help="logic / ui: the first-loop Logic and UI packets; solve: one solver packet per error-groups bin; review: the reviewer packet")
    p.add_argument("--group", help="solve: one group of error-groups.json only (a retry)")
    p.add_argument("--retry-file", help="solve --group: the failed apply's result (apply-summary output) or the reviewer return that rejected the fix")
    p.add_argument("--fix-file", help="solve --group: the gen/ file of the fix that failed or was rejected")
    p.add_argument("--standard", choices=["logic", "ui"], help="review: the rules the reviewer applies")
    p.add_argument("--fixes", help="review: only these fixes (F ids from fix-refs, or sha256 values), comma separated")
    p.add_argument("--helper-results", help="a JSON list for the Logic / UI packet's helperResults (style, icon, ident results)")
    p.add_argument("--dumps"); p.add_argument("--catalog"); p.add_argument("--known"); p.add_argument("--static"); p.add_argument("--clusters")
    p.add_argument("--module", required=True); p.add_argument("--traditional", required=True); p.add_argument("--scope", default="whole", choices=["whole", "delta"])
    p.add_argument("--size", type=int, help="units per shard (Security 60, Logic 40)"); p.add_argument("--skill-dir", required=True); p.add_argument("--note")
    p.add_argument("--rule-files", default="", help="extra full rule files (relative to reference/rules, comma separated) listed after the digest")
    p.add_argument("--neighbours", choices=["moved", "all"], default="moved", help="delta Security packet: add the callers and callees only of changed units whose surface changed (moved, the default), or of every changed unit (all)")
    p.add_argument("--changed", help="the saved output of changed-units: its reviewApplies (wide applies whose lambda the analyst must read) go into every packet")
    p = P("runtime-mode"); p.add_argument("--run-dir", required=True); p.add_argument("--mode", required=True, choices=list(MODES))
    p.add_argument("--quote", required=True, help="the user's own words that asked for this mode")
    p = P("leak-check"); p.add_argument("--run-dir", required=True); p.add_argument("--reactive-dumps", help="the Reactive dumps folder (default: <run>/dumps/reactive)")
    p = P("conflicts"); p.add_argument("--run-dir", required=True); p.add_argument("--unit")
    p = P("dump-refresh"); p.add_argument("--run-dir", required=True); p.add_argument("--reactive-dumps", help="the Reactive dumps folder (default: <run>/dumps/reactive)")
    p = P("next-audit"); p.add_argument("--run-dir", required=True); p.add_argument("--reactive-dumps")
    p.add_argument("--module", help="required unless --final"); p.add_argument("--traditional", help="required unless --final")
    p.add_argument("--skill-dir", help="required unless --final")
    p.add_argument("--final", action="store_true", help="the end-of-run check: changed-units --since-whole into units-final.json, no packets and no analyst")
    p.add_argument("--neighbours", choices=["moved", "all"], default="moved")
    p = P("resume-brief"); p.add_argument("--run-dir")
    p = P("error-groups"); p.add_argument("--run-dir", required=True); p.add_argument("--reactive-dumps", help="the Reactive dumps folder, for the callers")
    p.add_argument("--validation", help="the validation file (default: validation-latest.json when there is one, else validation.json)")
    p.add_argument("--max-agents", type=int, default=6, help="at most this many solvers (the smallest groups share one above it)")
    p.add_argument("--solver-threshold", type=int, default=3, help="judgement groups from which the solver flow runs (default 3)")
    p.add_argument("--solvers", action="store_true", help="run the solver flow whatever the threshold says")
    p.add_argument("--no-solvers", action="store_true", help="never run the solver flow: the Logic analyst owns the errors")
    p.add_argument("--scan", help="the scan output whose completeness findings join the groups (default: <run>/scan/scan.json)")
    p = P("missing-refs"); p.add_argument("--run-dir", required=True)
    p.add_argument("--confirmed-missing", help="comma-separated action names the manager's probe found in none of the module's references: they wait for a reference")
    p.add_argument("--validation", help="the validation file (default: validation-latest.json when there is one, else validation.json)")
    p.add_argument("--resolved", action="store_true", help="the user added the references and § 2 refreshed them: their errors go back to error-groups")
    p.add_argument("--from-plan", help="with --confirmed-missing: the module of the producer plan, converted after this one, that holds those names "
                                       "(the Traditional module takes them from it): they wait for the plan, not for the user")
    p = P("plan-status"); p.add_argument("--project-dir", help="the project folder (default: T2R_PROJECT_DIR, else the runtime's project variable)")
    p = P("write-docs"); p.add_argument("--run-dir", help="the run folder (default: the current run, t2r-runs/current.json)")
    p = P("ui-diff"); p.add_argument("--after", required=True, help="the dumps folder split-bulk keeps current (<dumps>/reactive)")
    p.add_argument("--before", help="the first dumps of the run (default: <after>.pre, which split-bulk writes)")
    p.add_argument("--names"); p.add_argument("--names-file")
    p = P("fix-refs"); p.add_argument("--run-dir", required=True); p.add_argument("--return", dest="ret", required=True)
    p = P("gate-check"); p.add_argument("--project-dir")
    p = P("status"); p.add_argument("--run-dir")
    p = P("runtime-scope"); p.add_argument("--units", help="default: <run>/units.json"); p.add_argument("--screens", help="default: <run>/screens.json")
    p.add_argument("--changed", help="only without a run folder: the saved output of changed-units. With one, the scope reads the applies "
                   "since the last runtime pass itself (changed-units --since-pass)")
    p.add_argument("--dumps", help="the Reactive dumps folder (default: <run>/dumps/reactive)")
    p.add_argument("--paths", help='a JSON object {unit: {"kind", "path"}} of dump files (default: the files split-bulk wrote under --dumps)')
    p = P("check-digest"); p.add_argument("--skill-dir"); p.add_argument("--update", action="store_true")
    p = P("needs-login"); p.add_argument("--run-dir", required=True)
    p = P("open-findings"); p.add_argument("--run-dir")
    p = P("permissions-check"); p.add_argument("--project-dir"); p.add_argument("--home", help="the folder whose .claude/ holds the user settings (default: the user's home)")
    p = P("app-url"); p.add_argument("--module", required=True); p.add_argument("--run-dir")
    p.add_argument("--traditional-url", help="the Traditional app's URL as the user typed it (saved as traditionalUrl)")
    p.add_argument("--traditional-module", help="the Traditional module's name, appended to --traditional-url like --module to --url")
    p.add_argument("--url", help="the app URL exactly as the user typed it in the request (verified against the run's transcripts)")
    p.add_argument("--domain", help="the environment's domain (https://host) as the user typed it: saved for the project in t2r-runs/project.json")
    p = P("gen-dump-all"); p.add_argument("--run-dir", required=True); p.add_argument("--traditional", action="store_true")
    p.add_argument("--names"); p.add_argument("--names-file", help="only these units (a changed-units re-dump)"); p.add_argument("--json", action="store_true")
    p = P("gen-enum"); p.add_argument("--json", action="store_true")
    p.add_argument("--traditional", action="store_true", help="the Traditional survey: units, screen role sets and fingerprints in one call")
    p = P("enum-to-units"); p.add_argument("--result", required=True); p.add_argument("--run-dir", required=True)
    p.add_argument("--traditional", action="store_true", help="parse a gen-enum --traditional result into traditional.json")
    p = P("gen-producer-usage"); p.add_argument("--run-dir")
    p = P("startup-question"); p.add_argument("--run-dir")
    p.add_argument("--module", help="the Reactive module's name (default: the run's module.json)")
    p.add_argument("--traditional-module", help="the Traditional module's name (default: the run's module.json)")
    p.add_argument("--account-given", action="store_true", help="the user typed a test account in this session: it is not asked again")
    for name in ("selector-check", "script-risks", "unplaced-blocks"):
        p = P(name); p.add_argument("--dumps", help="the Reactive dumps folder (default: <run>/dumps/reactive)")
        if name != "unplaced-blocks":
            p.add_argument("--append-to", help="also add the results to this JSON list file (for build-packets --helper-results)")
    p = P("replay-plan"); p.add_argument("--run-dir"); p.add_argument("--batch", type=int, default=1, help="join N consecutive applies into one lambda")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--from-baseline", action="store_true", help="replay every saving apply of the run (the merged module was lost too)")
    g.add_argument("--since-publish", action="store_true",
                   help="replay the saving applies after the last publish (publishes.log): the module reopened from the environment holds the rest")
    p = P("gen-ref"); p.add_argument("--run-dir"); p.add_argument("--file", required=True); p.add_argument("--name")
    p = P("baseline"); p.add_argument("--run-dir", required=True); p.add_argument("--module"); p.add_argument("--from", dest="from_dir")
    p.add_argument("--max-age-min", type=int, default=15)


def _checks(a):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import t2r_checks as C
    run_dir = run_dir_of(a)
    dumps = getattr(a, "dumps", None) or str(run_dir_of(a) / "dumps" / "reactive")
    if a.cmd in ("selector-check", "script-risks", "unplaced-blocks") and not Path(dumps).is_dir():
        bad(f"no dumps folder at {dumps}: give --dumps")
    {"selector-check": lambda: C.selector_check(dumps, a.append_to), "script-risks": lambda: C.script_risks(dumps, a.append_to),
     "unplaced-blocks": lambda: C.unplaced_blocks(dumps), "replay-plan": lambda: C.replay_plan(run_dir, a.batch, a.from_baseline, a.since_publish),
     "gen-ref": lambda: C.gen_ref(run_dir, a.file, a.name)}[a.cmd]()


def run(a):
    if a.cmd in ("selector-check", "script-risks", "unplaced-blocks", "replay-plan", "gen-ref"):
        return _checks(a)
    {"gen-producer-usage": cmd_gen_producer_usage, "startup-question": cmd_startup_question, "needs-login": cmd_needs_login, "permissions-check": cmd_permissions_check, "open-findings": cmd_open_findings, "app-url": cmd_app_url, "gen-dump-all": cmd_gen_dump_all, "gen-dump": cmd_gen_dump, "gen-dump-ui": cmd_gen_dump_ui, "gen-dump-scripts": cmd_gen_dump_scripts, "split-bulk": cmd_split_bulk, "gen-catalog": cmd_gen_catalog, "catalog-from-scan": cmd_catalog_from_scan, "scan": cmd_scan, "gen-gate": cmd_gen_gate,
     "gen-strip": cmd_gen_strip, "gen-narrow": cmd_gen_narrow, "gen-facts": cmd_gen_facts, "facts-from-read": cmd_facts_from_read, "names-exist": cmd_names_exist, "gen-layout": cmd_gen_layout, "gen-node-check": cmd_gen_node_check, "compact": cmd_compact, "unit-clusters": cmd_unit_clusters, "build-packets": cmd_build_packets,
     "gate-check": cmd_gate_check, "status": cmd_status, "runtime-scope": cmd_runtime_scope, "check-digest": cmd_check_digest,
     "gen-enum": cmd_gen_enum, "enum-to-units": cmd_enum_to_units, "baseline": cmd_baseline, "error-groups": cmd_error_groups, "missing-refs": cmd_missing_refs, "plan-status": cmd_plan_status, "write-docs": cmd_write_docs, "gen-leftovers": cmd_gen_leftovers,
     "fix-refs": cmd_fix_refs, "ui-diff": cmd_ui_diff, "dump-refresh": cmd_dump_refresh, "next-audit": cmd_next_audit,
     "resume-brief": cmd_resume_brief, "conflicts": cmd_conflicts, "leak-check": cmd_leak_check, "runtime-mode": cmd_runtime_mode}[a.cmd](a)
