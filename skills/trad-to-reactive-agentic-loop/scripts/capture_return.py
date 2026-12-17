#!/usr/bin/env python3
"""Saves what the t2r-* subagents return, so the merge gate reads a file a hook wrote and not one the manager typed.

Two hook events call this script (both through `hook.sh capture_return`):
  PostToolUse, matcher Agent   tool_input: subagent_type, prompt; tool_response: status, agentId, content.
      status "completed"      -> the return is in tool_response.content (documented as a list of {"type": "text", "text": ...}
                                 blocks; a plain string is accepted too) and is saved now.
      status "async_launched" -> the DEFAULT for subagents (a subagent runs in the background unless the call runs in the foreground). Nothing to
                                 save yet: a launch record returns/launch-<agentId>.json holds {agentId, subagent_type, phase,
                                 promptSha256} so the SubagentStop event below knows the phase.
  SubagentStop                 input: agent_id, agent_type, last_assistant_message (the subagent's final message), or (Claude
                               Code 2.1.x) agent_transcript_path, whose last SubagentHandback call holds the report.
Both routes save the same files; a second capture for the same agent id is ignored.
  Sweep (sweep(), called by the decision log, file guard, apply guard and merge gate hooks on the manager's tool calls): for every
                               launch record with no saved return, reads the subagent's transcript, which Claude Code writes
                               next to the session's (<session>/subagents/agent-<agentId>.jsonl), and saves its SubagentHandback
                               report once the agent has finished. It is the backstop for the two stop routes below (the
                               agent file's Stop hook, the settings.json SubagentStop hook): a return neither of them saved,
                               because a hook is missing, its matcher omits the agent type or it failed, is saved on the
                               manager's next tool call.

Where the stop event comes from (verified on Claude Code 2.1.316): hooks in a SKILL's frontmatter are scoped to the main
agent. They never see a subagent's tool calls or its SubagentStop, so the SKILL.md SubagentStop entry alone captures nothing,
and every analyst call runs in the background (the harness picks it; the Agent tool has no foreground switch). The stop
event is therefore delivered by two other routes, both calling `hook.sh capture_return --agent-type <name>`:
  - a `Stop` hook in each t2r-* agent file's own frontmatter (Claude Code runs it as that subagent's SubagentStop); the
    payload may name the event "Stop" and omit agent_type / agent_id, so the type comes from --agent-type (the agent file
    is protected by the file guard, so the manager cannot change it) and the id from the transcript name agent-<id>.jsonl;
  - a SubagentStop hook in the user's ~/.claude/settings.json (installed by scripts/install_capture_hooks.py), which fires
    for every subagent of every session and does nothing outside an active run.
A subagent's event may carry its own session id instead of the manager's. It still belongs to the run when its transcript
sits under the run session's folder (<projects>/<session>/subagents/agent-<id>.jsonl).

Only these agent types are handled: t2r-security-analyst, t2r-logic-analyst, t2r-ui-analyst, t2r-ui-fidelity-analyst,
t2r-runtime-tester, t2r-solver, t2r-reviewer. The type must equal the name or end with ":<name>" (a plugin prefix); a look-alike such as
xt2r-security-analyst, or one with a trailing space, is not an analyst.

Phase comes from a line of the prompt: `T2R-PHASE: final`, `T2R-PHASE: precheck` or (no line) merge. What is written:
  returns/<agent-type>-<agent id>.json          every handled agent (the parsed JSON object plus the stamp below)
  security-<N>.json                             Security analyst, merge phase; N = max(non-refused lines of merges.log, lines of
                                                <module>/state/gate-passes.log) + 1; the gate reads the newest one
  security-final.json                           Security analyst, final phase
  (precheck)                                    Security analyst: returns/ only; the gate never counts it
A Security audit can be split over parallel calls: each prompt carries a line `T2R-SHARD: <i>/<n>` (1 <= i <= n <= 12). A shard's
return is saved as security-<N>.shard-<i>of<n>.json (security-final.shard-<i>of<n>.json in the final phase), and when all n shard
files exist, are parsed, role security, and are newer than the last apply (and, in the final phase, the last merge), the hook
writes the one security-<N>.json / security-final.json the gate and `final-audit` read: auditedUnits is the union, findings and
confirmedClean are concatenated, "source" is "shards". A missing, unparsed or stale shard writes nothing, so the gate blocks.
The stamp is "capturedBy": "hook", "capturedAt", "agentType", "toolUseId" (agent id), "phase", "source", and "promptSha256" when
the prompt was seen; the hook's fields are written last so a return cannot pre-set them. Text with no JSON object is saved as
{"capturedBy": "hook", "unparsed": true, "raw": "..."}, which the gate refuses.

What this proves, and what it does not: the text came out of a subagent of that type (the manager cannot call this hook). It
does not prove the analyst read the module: the manager writes the analyst's prompt and packet, and auditedUnits is the
analyst's own claim.

Outside an active run (run_scope.py: no current run, after `run_control end-run`, another session's run) nothing is saved
and the script exits 0.

Exit codes, per the hooks documentation: exit 2 on SubagentStop PREVENTS the subagent from stopping, so on that event this
script never exits 2: a failure prints its message to stderr and exits 0 (nothing is saved, and the missing or unparsed
security-<N>.json is what blocks the merge). On PostToolUse exit 2 cannot block anything (the tool already ran) and only shows
the message to the model, so failures exit 2 there.
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))
import run_paths
import hashlib, json, os, re, sys, time, uuid
from pathlib import Path

ANALYSTS = ("t2r-security-analyst", "t2r-logic-analyst", "t2r-ui-analyst", "t2r-ui-fidelity-analyst", "t2r-runtime-tester",
            "t2r-solver", "t2r-reviewer")
PHASE = re.compile(r"^[ \t]*T2R-PHASE:[ \t]*(final|precheck|merge)[ \t]*$", re.M | re.I)
SHARD = re.compile(r"^[ \t]*T2R-SHARD:[ \t]*(\d+)[ \t]*/[ \t]*(\d+)[ \t]*$", re.M | re.I)
MAX_SHARDS = 12


STOP = False  # True once the event is known to be SubagentStop: exit 2 there would keep the subagent running


def fail(msg):
    print(f"capture_return: {msg}", file=sys.stderr)
    sys.exit(0 if STOP else 2)


def agent_name(t):
    """Exact match: the name itself or a plugin-prefixed form <plugin>:<name>. No stripping, no suffix-only match."""
    if not isinstance(t, str):
        return None
    for a in ANALYSTS:
        if t == a or t.endswith(":" + a):
            return a
    return None


def response_text(resp):
    """The text of a tool_response whatever its shape: string, {content: str|[blocks]}, or a list of blocks."""
    if isinstance(resp, str):
        return resp
    if isinstance(resp, list):
        parts = []
        for b in resp:
            if isinstance(b, str):
                parts.append(b)
            elif isinstance(b, dict) and isinstance(b.get("text"), str) and b.get("type", "text") == "text":
                parts.append(b["text"])
        return "\n".join(parts)
    if isinstance(resp, dict):
        for key in ("content", "result", "text", "output"):
            if key in resp:
                t = response_text(resp[key])
                if t:
                    return t
    return ""


def parse_object(text):
    """The JSON object in text: the whole text, a fenced block, or the largest parseable object (a dict) found in prose."""
    s = text.strip()
    candidates = [s]
    candidates += [m.group(1).strip() for m in re.finditer(r"```(?:json)?\s*(.*?)```", s, re.S | re.I)]
    for c in candidates:
        try:
            v = json.loads(c)
        except ValueError:
            continue
        if isinstance(v, dict):
            return v
    dec = json.JSONDecoder()
    best = None
    for m in re.finditer(r"\{", s):
        try:
            v, end = dec.raw_decode(s, m.start())
        except ValueError:
            continue
        if isinstance(v, dict) and (best is None or end - m.start() > best[1]):
            best = (v, end - m.start())
    return best[0] if best else None


def lines(p):
    return [l for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def merges_counted(run):
    ok = [l for l in lines(run / "merges.log") if not l.rstrip().endswith("merged=false")]
    return max(len(ok), len(lines(run_paths.state_dir(run) / "gate-passes.log")))


def save(path, obj):
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(obj, indent=2), encoding="utf-8")
    tmp.replace(path)


def archive_previous(path):
    """Keep an earlier hook-saved return of the same merge as <name>.prev<k>.json instead of overwriting it: an audit
    must survive the audits that follow it (the gate accepts a unit a hook-saved return newer than its last change covers clean). A rename keeps the file's mtime."""
    if not path.exists():
        return
    k = 1
    while path.with_name(f"{path.stem}.prev{k}.json").exists():
        k += 1
    path.replace(path.with_name(f"{path.stem}.prev{k}.json"))


def safe(s):
    return re.sub(r"[^A-Za-z0-9_-]", "", str(s or ""))


def run_dir(evt, what):
    run = run_paths.current_or_placeholder(run_paths.project_dir(evt))
    if not run.is_dir():
        fail(f"no run folder at {run}; the {what} was not saved")
    return run


AMBIGUOUS = "ambiguous"


def phase_of(prompt):
    """merge, precheck or final; "ambiguous" when the prompt holds two different T2R-PHASE lines (packets go in files, never in the prompt)."""
    found = {m.lower() for m in PHASE.findall(prompt)} if isinstance(prompt, str) else set()
    return AMBIGUOUS if len(found) > 1 else (found.pop() if found else "merge")


def shard_of(prompt):
    """(i, n) from a `T2R-SHARD: i/n` line of the prompt, or None when there is none or it is out of range."""
    found = {(int(a), int(b)) for a, b in SHARD.findall(prompt)} if isinstance(prompt, str) else set()
    if len(found) > 1:
        return AMBIGUOUS
    if not found:
        return None
    i, n = found.pop()
    return (i, n) if 1 <= i <= n <= MAX_SHARDS else None


def aggregate_shards(run, base, n, phase):
    """Write <base>.json from the n shard files, only when every shard is there, parsed, a Security return and fresh."""
    parts = []
    try:   # the newest apply that changed a unit: a fast-path apply (css-only, inert-ui, layout-only) after a shard does not make it stale
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import merge_gate
        edge = merge_gate.last_unit_change(run)
    except Exception:
        edge = (run / "last-apply").stat().st_mtime if (run / "last-apply").exists() else 0.0
    if phase == "final" and (run / "merges.log").exists():
        edge = max(edge, (run / "merges.log").stat().st_mtime)
    for i in range(1, n + 1):
        p = run / f"{base}.shard-{i}of{n}.json"
        try:
            v = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(v, dict) or v.get("capturedBy") != "hook" or v.get("unparsed") or v.get("role") != "security":
            return
        if not isinstance(v.get("findings"), list) or not isinstance(v.get("auditedUnits"), list):
            return
        if not all(isinstance(f, dict) for f in v["findings"]) or not all(isinstance(u, str) for u in v["auditedUnits"]):
            return  # the gate refuses these in an unsharded return; a shard must not launder them by being filtered out
        if p.stat().st_mtime < edge:
            return
        parts.append(v)

    def cat(key):
        return [x for v in parts for x in (v.get(key) if isinstance(v.get(key), list) else [])]

    agg = {"role": "security",
           "auditedUnits": list(dict.fromkeys(cat("auditedUnits"))),
           "reviewedApplies": list(dict.fromkeys(cat("reviewedApplies"))),
           "findings": cat("findings"),
           "summary": " | ".join(f"[shard {k}/{n}] {str(v.get('summary', ''))[:600]}" for k, v in enumerate(parts, 1)),
           "confirmedClean": cat("confirmedClean"), "moduleTextReports": cat("moduleTextReports"), "inheritedDesign": cat("inheritedDesign"), "hardening": cat("hardening"),
           "capturedBy": "hook", "capturedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "agentType": "t2r-security-analyst", "phase": phase, "source": "shards", "shards": n,
           "toolUseIds": [v.get("toolUseId") for v in parts]}
    archive_previous(run / f"{base}.json")
    save(run / f"{base}.json", agg)


def log_inherited(run, ret):
    """Copy a Security return's inheritedDesign entries into the change log as `inherited:` lines, once each, so the § 9 report
    cannot lose them (security-tampering.md rule 0: they are reported to the developer, never fixed)."""
    items = ret.get("inheritedDesign") if isinstance(ret, dict) else None
    if not isinstance(items, list) or not items:
        return
    p = run / "changelog.md"
    try:
        have = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
    except OSError:
        return
    new = []
    for it in items:
        if not isinstance(it, dict):
            continue
        line = (f"inherited: {it.get('unit', '?')} — {str(it.get('what', '')).strip()}"
                f" (Traditional: {str(it.get('traditionalEvidence', '')).strip()}; recommendation: {str(it.get('recommendation', '')).strip()})")
        line = " ".join(line.split())
        if line not in have and line not in new:
            new.append(line)
    if new:
        with open(p, "a", encoding="utf-8") as f:
            f.write(("" if not have or have.endswith("\n") else "\n") + "\n".join(new) + "\n")


def log_hardening(run, ret):
    """Copy a Security return's `hardening` entries into the change log as one `hardening:` line per class (units listed), so the § 9
    report carries them as recommendations. A class and unit already logged by an earlier call is not logged again (hardening.json).
    They are not conversion-worse and are never fixed."""
    items = ret.get("hardening") if isinstance(ret, dict) else None
    if not isinstance(items, list) or not items:
        return
    seen_p = run / "hardening.json"
    try:
        seen = json.loads(seen_p.read_text(encoding="utf-8")) if seen_p.is_file() else {}
    except (OSError, ValueError):
        seen = {}
    seen = seen if isinstance(seen, dict) else {}
    fresh = {}
    for it in items:
        if isinstance(it, dict) and str(it.get("unit", "")).strip():
            cls, unit = str(it.get("class") or "other").strip(), str(it["unit"]).strip()
            if unit not in seen.get(cls, []):
                fresh.setdefault(cls, set()).add(unit)
    if not fresh:
        return
    for cls, us in fresh.items():
        seen[cls] = sorted(set(seen.get(cls, [])) | us)
    seen_p.write_text(json.dumps(seen, indent=1), encoding="utf-8")
    p = run / "changelog.md"
    try:
        have = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
    except OSError:
        return
    lines = [f"hardening: {cls} — {len(us)} unit(s): {', '.join(sorted(us))} (not conversion-worse: not changed, a recommendation for § 9)"
             for cls, us in sorted(fresh.items())]
    with open(p, "a", encoding="utf-8") as f:
        f.write(("" if not have or have.endswith("\n") else "\n") + "\n".join(lines) + "\n")


def duplicate_of(rd, typ, body, prompt_sha):
    """True when a return of this agent type saved in the last five minutes has the same report text and the same prompt (or
    no prompt recorded). Copilot only: under Claude Code one agent keeps one id, and a later audit that returns the same clean
    text must be saved, or the gate would read the older one."""
    for p in rd.glob(f"{typ}-*.json"):
        if time.time() - p.stat().st_mtime > 300:
            continue
        try:
            v = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(v, dict) and v.get("bodySha256") == body and (not prompt_sha or not v.get("promptSha256") or v.get("promptSha256") == prompt_sha):
            return True
    return False


def _body_sha(p):
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return v.get("bodySha256") if isinstance(v, dict) else None


def resolve_review_hashes(run, obj):
    """A reviewer keys each verdict by its solution's `fix` id; the sha256 is filled in here from the review packets of its standard
    (packet-<role>-<tag>.json, one per set of fixes, written by build-packets), so a mistyped or missing hash does not cost a
    re-run: copying 64-character hashes by hand is error-prone. Every packet of the standard is read, the older and the archived
    ones too: a verdict is captured after the reviewer ended, by which time a newer packet may exist, and a hash looked up only in
    the newest one would leave that review without hashes, so its fixes would count as unreviewed. A sha256 that is a solution of
    any packet is kept as it is; an id no packet holds is left for check-analyst to refuse. A verdict or a packet solution whose
    `fix` or `sha256` is not a string (a list, an object) is skipped, never an error that loses the return. The return file is the
    hook's (returns/), so what the apply guard later matches is what was resolved here."""
    role = obj.get("role")
    revs = obj.get("reviews")
    if not isinstance(role, str) or not re.fullmatch(r"review-\w+", role) or not isinstance(revs, list):
        return
    cands = [run / f"packet-{role}.json", *run.glob(f"packet-{role}-*.json"), *(run / "packets").glob(f"packet-{role}.*.json")]
    by_fix = {}
    for c in sorted((c for c in cands if c.is_file()), key=lambda c: c.stat().st_mtime):   # the newest packet wins for an id in several
        try:
            pk = json.loads(c.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for s in (pk.get("solutions") or []) if isinstance(pk, dict) and isinstance(pk.get("solutions"), list) else []:
            if isinstance(s, dict) and isinstance(s.get("fix"), str) and s["fix"] and isinstance(s.get("sha256"), str) and s["sha256"]:
                by_fix[s["fix"]] = s["sha256"]
    if not by_fix:
        return
    known = set(by_fix.values())
    for r in revs:
        if not (isinstance(r, dict) and isinstance(r.get("fix"), str) and (r.get("sha256") is None or isinstance(r.get("sha256"), str))):
            continue   # a fix or sha256 that is a list or an object is no id: check-analyst refuses that verdict
        if r.get("sha256") not in known and r.get("fix") in by_fix:
            if r.get("sha256"):
                r["sha256Given"] = r["sha256"]
            r["sha256"] = by_fix[r["fix"]]
            r["sha256From"] = "fix"


def capture(run, typ, aid, text, phase, prompt_sha, source, shard=None, launched=None):
    rd = run / "returns"
    rd.mkdir(exist_ok=True)
    dest = rd / f"{typ}-{aid}.json"
    body = hashlib.sha256(text.strip().encode("utf-8")).hexdigest() if text.strip() else None
    if dest.exists():
        # The PostToolUse and SubagentStop events can both report the same agent: the same report is saved once. A runtime tester
        # that is resumed (SendMessage) hands back once per pass under one id: a different report is kept as its next round.
        if typ != "t2r-runtime-tester" or not body or phase == AMBIGUOUS:
            return
        same = lambda p: _body_sha(p) == body
        rounds = sorted(rd.glob(f"{typ}-{aid}.r*.json"))
        if same(dest) or any(same(p) for p in rounds):
            return
        dest = rd / f"{typ}-{aid}.r{len(rounds) + 2}.json"
    import runtime
    if body and runtime.is_copilot() and duplicate_of(rd, typ, body, prompt_sha):
        return  # the same report under another id: two routes reported one agent (Copilot gives the tool call and the stop different ids)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    meta = {"capturedBy": "hook", "capturedAt": stamp, "agentType": typ, "toolUseId": aid, "phase": phase, "source": source}
    if body:
        meta["bodySha256"] = body
    if prompt_sha:
        meta["promptSha256"] = prompt_sha
    if isinstance(launched, (int, float)) and 0 < launched <= time.time():
        meta["launchedAt"] = round(float(launched), 3)  # epoch seconds: the state the analyst read (merge_gate.other_returns)
    ambiguous = AMBIGUOUS in (phase, shard)
    if shard and not ambiguous:
        meta["shard"] = f"{shard[0]}/{shard[1]}"
    obj = parse_object(text) if text.strip() and not ambiguous else None
    if typ == "t2r-reviewer" and obj is not None:
        resolve_review_hashes(run, obj)
    out = {**obj, **meta} if obj is not None else {**meta, "unparsed": True, "raw": text[:20000]}
    if ambiguous:
        out["reason"] = "ambiguous marker: the prompt holds two different T2R-PHASE or T2R-SHARD lines"
    save(dest, out)
    if typ == "t2r-security-analyst" and not out.get("unparsed"):
        log_inherited(run, out)
        log_hardening(run, out)
    if typ == "t2r-security-analyst" and phase != "precheck" and not ambiguous:
        base = "security-final" if phase == "final" else f"security-{merges_counted(run) + 1}"
        if shard:
            save(run / f"{base}.shard-{shard[0]}of{shard[1]}.json", out)
            aggregate_shards(run, base, shard[1], phase)
        else:
            archive_previous(run / f"{base}.json")
            save(run / f"{base}.json", out)
    if out.get("unparsed"):
        print(f"capture_return: the {typ} return held no JSON object; saved as unparsed (the merge gate will refuse it). Re-run the agent.", file=sys.stderr)
        sys.exit(0 if STOP else 2)


def from_agent_tool(evt):
    ti = evt.get("tool_input")
    ti = ti if isinstance(ti, dict) else {}
    typ = agent_name(ti.get("subagent_type"))
    if typ is None:
        return
    run = run_dir(evt, f"{typ} return")
    resp = evt.get("tool_response")
    status = resp.get("status") if isinstance(resp, dict) else None
    prompt = ti.get("prompt")
    sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest() if isinstance(prompt, str) else None
    phase = phase_of(prompt)
    shard = shard_of(prompt)
    aid = safe(resp.get("agentId") if isinstance(resp, dict) else "") or safe(evt.get("tool_use_id")) or uuid.uuid4().hex[:12]
    if status == "async_launched":
        (run / "returns").mkdir(exist_ok=True)
        save(run / "returns" / f"launch-{aid}.json", {"agentId": aid, "subagent_type": typ, "phase": phase, "promptSha256": sha,
                                                       "shard": list(shard) if isinstance(shard, tuple) else shard})
        return
    if status not in (None, "completed"):
        return
    dur = resp.get("totalDurationMs") if isinstance(resp, dict) else None
    launched = time.time() - dur / 1000.0 if isinstance(dur, (int, float)) and dur >= 0 else None
    capture(run, typ, aid, response_text(resp), phase, sha, "PostToolUse", shard, launched)


def handback_text(path):
    """(final report, prompt) of a subagent that ends with SubagentHandback: the last such tool_use's input.message in its transcript."""
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, TypeError, ValueError):
        return "", ""
    prompt, last = "", ""
    for l in lines:
        try:
            d = json.loads(l)
        except ValueError:
            continue
        m = d.get("message") if isinstance(d, dict) else None
        if not isinstance(m, dict):
            continue
        c = m.get("content")
        if m.get("role") == "user" and not prompt:
            prompt = c if isinstance(c, str) else " ".join(b.get("text", "") for b in c if isinstance(b, dict))
        if m.get("role") == "assistant" and isinstance(c, list):
            for b in c:
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "SubagentHandback":
                    inp = b.get("input") or {}
                    if isinstance(inp.get("message"), str):
                        last = inp["message"]
    return last, prompt


AGENT_TRANSCRIPT = re.compile(r"^agent-([A-Za-z0-9_-]+)\.jsonl$")


def from_subagent_prompt(evt):
    """Copilot CLI: a subagent's prompt arrives as its own UserPromptSubmit (agent_id, prompt). Record phase and shard as the
    launch record a Claude background launch writes, so the SubagentStop capture finds them."""
    aid = safe(evt.get("agent_id"))
    prompt = evt.get("prompt") if isinstance(evt.get("prompt"), str) else ""
    run = run_dir(evt, "subagent launch record")
    lp = run / "returns" / f"launch-{aid}.json"
    if not aid or lp.exists():
        return
    (run / "returns").mkdir(exist_ok=True)
    shard = shard_of(prompt)
    save(lp, {"agentId": aid, "subagent_type": agent_name(evt.get("agent_type")), "phase": phase_of(prompt),
              "promptSha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest() if prompt else None,
              "shard": list(shard) if isinstance(shard, tuple) else shard, "runtime": "copilot"})


def stop_transcript(evt):
    """The subagent's transcript path: agent_transcript_path, or transcript_path when it names an agent-<id>.jsonl file, or (Copilot
    CLI) the run session's events.jsonl, which only proves which session the subagent belongs to: it holds no SubagentHandback, so
    a stop without last_assistant_message is saved unparsed and the gate refuses it."""
    for key in ("agent_transcript_path", "transcript_path"):
        p = evt.get(key)
        if isinstance(p, str) and p and (key == "agent_transcript_path" or AGENT_TRANSCRIPT.match(Path(p).name)
                                         or (Path(p).name == "events.jsonl" and evt.get("runtime") == "copilot")):
            return p
    return None


def transcript_session_owns(evt, module):
    """True when the subagent transcript lives under the run session's folder: <...>/<session>/subagents/agent-<id>.jsonl."""
    p = stop_transcript(evt)
    s = module.get("session") if isinstance(module, dict) else None
    if not p or not isinstance(s, str) or not s:
        return False
    parts = Path(p).parts
    if len(parts) >= 2 and parts[-1] == "events.jsonl":  # Copilot CLI: <state>/session-state/<session>/events.jsonl, the main session's
        return parts[-2] == s
    return len(parts) >= 3 and parts[-2] == "subagents" and parts[-3] == s and bool(AGENT_TRANSCRIPT.match(parts[-1]))


def launch_info(lp):
    """(phase, prompt sha, shard) from a launch record; merge, None, None when it is missing or unreadable."""
    phase, sha, shard = "merge", None, None
    if lp.exists():
        try:
            rec = json.loads(lp.read_text(encoding="utf-8"))
            phase, sha = rec.get("phase", "merge"), rec.get("promptSha256")
            sh = rec.get("shard")
            if isinstance(sh, list) and len(sh) == 2 and 1 <= int(sh[0]) <= int(sh[1]) <= MAX_SHARDS:
                shard = (int(sh[0]), int(sh[1]))
        except (OSError, ValueError, AttributeError, TypeError):
            pass
    return (phase if phase in ("final", "precheck", "merge") else "merge"), sha, shard


def transcript_dirs(run, evt):
    """The folders that hold this run's subagent transcripts: <session transcript without .jsonl>/subagents, for the event's
    session and every session transcripts.jsonl names."""
    paths = [evt.get("transcript_path")] if isinstance(evt, dict) else []
    for l in lines(run / "transcripts.jsonl"):
        try:
            paths.append(json.loads(l).get("transcript"))
        except (ValueError, AttributeError):
            continue
    out = []
    for p in paths:
        if isinstance(p, str) and p.endswith(".jsonl"):
            d = Path(p[:-len(".jsonl")]) / "subagents"
            if d not in out:
                out.append(d)
    return out


def finished(d, aid, report):
    """True when the subagent is done: its meta file says finished, or (no meta file) it has handed back a report."""
    mp = d / f"agent-{aid}.meta.json"
    try:
        f = json.loads(mp.read_text(encoding="utf-8")).get("finished")
    except (OSError, ValueError, AttributeError):
        f = None
    return f if isinstance(f, bool) else bool(report)


def sweep(run, evt):
    """Save the return of every launched t2r subagent that has finished but has no saved return yet. Never raises, never exits."""
    rd = Path(run) / "returns"
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import runtime
    if not rd.is_dir() or runtime.is_copilot(evt):  # Copilot CLI writes no per-agent transcript: its routes are synchronous
        return []
    dirs, saved = None, []
    # Every hook of the run calls this in a fresh process: a transcript is parsed again only when it (or its meta file) changed since the
    # sweep that found its agent still running, so a long-running analyst costs one parse per change, not one per tool call.
    seen_p, seen = Path(run) / "sweep-seen.json", {}
    try:
        seen = json.loads(seen_p.read_text(encoding="utf-8"))
        seen = seen if isinstance(seen, dict) else {}
    except (OSError, ValueError):
        seen = {}
    seen_changed = False

    def signature(*files):
        try:
            return [v for f in files for s in [f.stat()] for v in (s.st_size, s.st_mtime_ns)]
        except OSError:
            return []   # a missing meta file is a signature too: [] never equals a stored non-empty one
    for lp in sorted(rd.glob("launch-*.json"), key=lambda p: p.stat().st_mtime):  # launch order: a retry lands after its first try
        try:
            rec = json.loads(lp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        typ, aid = agent_name(rec.get("subagent_type")), safe(rec.get("agentId"))
        if not (typ and aid) or (rd / f"{typ}-{aid}.json").exists():
            continue
        dirs = transcript_dirs(Path(run), evt) if dirs is None else dirs
        d = next((x for x in dirs if (x / f"agent-{aid}.jsonl").is_file()), None)
        if d is None:
            continue
        sig = signature(d / f"agent-{aid}.jsonl") + ["meta"] + signature(d / f"agent-{aid}.meta.json")
        if seen.get(aid) == sig:
            continue  # still running, and nothing changed since the last look
        msg, _ = handback_text(d / f"agent-{aid}.jsonl")
        if not finished(d, aid, msg):
            seen[aid], seen_changed = sig, True
            continue  # still running
        phase, sha, shard = launch_info(lp)
        written = lambda: {p: p.stat().st_mtime for p in [rd / f"{typ}-{aid}.json"] + list(Path(run).glob("security-*.json")) if p.exists()}
        before = written()
        try:
            capture(Path(run), typ, aid, msg, phase, sha, "sweep", shard, lp.stat().st_mtime)
        except SystemExit:
            pass  # capture exits after saving an unparsed return; the file is written, which is what the gate needs
        except Exception:
            continue
        # the files get the time the agent finished, not the time of the sweep: the gate compares them with the last apply and
        # picks the newest return per shard, and an audit that ended before an apply must not look newer than it
        done = (d / f"agent-{aid}.jsonl").stat().st_mtime
        for p, t in written().items():
            if before.get(p) != t:
                os.utime(p, (done, done))
        saved.append(f"{typ}-{aid}.json")
        if seen.pop(aid, None) is not None:
            seen_changed = True
    if seen_changed:
        try:
            seen_p.write_text(json.dumps(seen), encoding="utf-8")
        except OSError:
            pass   # the cache only saves work; without it every sweep parses again
    return saved


def in_flight(run, evt=None, stale=90 * 60):
    """[(agent type, agent id, minutes since launch)] of the t2r subagents launched in the background (returns/launch-<id>.json) that have
    no saved return, have not finished (their transcript's meta file) and were launched less than `stale` seconds ago (an agent lost
    that long is not running). Never raises."""
    rd, now, out, dirs = Path(run) / "returns", time.time(), [], None
    try:
        launches = sorted(rd.glob("launch-*.json"), key=lambda p: p.stat().st_mtime) if rd.is_dir() else []
    except OSError:
        return out
    for lp in launches:
        try:
            rec = json.loads(lp.read_text(encoding="utf-8"))
            age = now - lp.stat().st_mtime
        except (OSError, ValueError):
            continue
        typ, aid = agent_name(rec.get("subagent_type")) if isinstance(rec, dict) else None, safe(rec.get("agentId")) if isinstance(rec, dict) else ""
        if not (typ and aid) or age > stale or any(p for p in rd.glob(f"{typ}-{aid}*.json")):
            continue
        dirs = transcript_dirs(Path(run), evt or {}) if dirs is None else dirs
        d = next((x for x in dirs if (x / f"agent-{aid}.jsonl").is_file()), None)
        if d is not None and finished(d, aid, handback_text(d / f"agent-{aid}.jsonl")[0]):
            continue
        out.append((typ, aid, round(age / 60, 1)))
    return out


def from_subagent_stop(evt, forced_type=None):
    typ = agent_name(evt.get("agent_type")) or agent_name(forced_type)
    if typ is None:
        return
    run = run_dir(evt, f"{typ} return")
    aid = safe(evt.get("agent_id"))
    if not aid:
        m = AGENT_TRANSCRIPT.match(Path(stop_transcript(evt) or "").name)
        aid = safe(m.group(1)) if m else ""
    if not aid:
        fail(f"SubagentStop for {typ} carried no agent_id and no agent-<id>.jsonl transcript path")
    lp = run / "returns" / f"launch-{aid}.json"
    phase, sha, shard = launch_info(lp)
    msg = evt.get("last_assistant_message")
    if not (isinstance(msg, str) and msg.strip()):
        # Claude Code 2.1.x sends agent_transcript_path and no last_assistant_message; a subagent's report is its SubagentHandback call.
        msg, prompt = handback_text(stop_transcript(evt))
        if not lp.exists() and prompt:
            phase = phase_of(prompt)
            sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
            shard = shard_of(prompt)
    launched = lp.stat().st_mtime if lp.exists() else None  # the launch record is written when the background agent starts
    capture(run, typ, aid, msg if isinstance(msg, str) else "", phase if phase in ("final", "precheck", "merge") else "merge", sha, "SubagentStop", shard,
            launched)


def trace(evt, forced=None):
    """Diagnostic only: one line per invocation. Never raises, never blocks."""
    try:
        base = run_paths.current_or_placeholder(run_paths.project_dir(evt))
        if base.is_dir():
            with open(base / "capture-trace.log", "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": evt.get("hook_event_name"),
                                    "route": "agent-frontmatter" if forced else "skill-or-settings",
                                    "tool": evt.get("tool_name"), "agent_type": evt.get("agent_type") or forced, "agent_id": evt.get("agent_id"),
                                    "session": evt.get("session_id"), "has_last_msg": bool(evt.get("last_assistant_message")),
                                    "transcript": stop_transcript(evt), "keys": sorted(evt.keys())}) + "\n")
    except Exception:
        pass


def forced_agent_type(argv):
    """The value of `--agent-type <name>` (set only by the hook in a t2r-* agent file's own frontmatter), or None."""
    for i, a in enumerate(argv):
        if a == "--agent-type" and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith("--agent-type="):
            return a.split("=", 1)[1]
    return None


def main():
    global STOP
    forced = forced_agent_type(sys.argv[1:])
    raw = sys.stdin.read()
    # decided before parsing, so even an unparseable stop payload cannot exit 2; --agent-type only comes from an agent's Stop hook
    STOP = forced is not None or "SubagentStop" in raw or '"Stop"' in raw
    import runtime
    try:
        evt = runtime.read_event(raw)
    except ValueError as e:  # Unclassified included: nothing is saved, and the missing return is what blocks
        fail(f"hook input is not JSON ({e})")
    if not isinstance(evt, dict):
        fail("hook input is not a JSON object")
    STOP = (forced is not None or evt.get("hook_event_name") in ("SubagentStop", "Stop")
            or ("agent_id" in evt and "last_assistant_message" in evt and "tool_name" not in evt))
    trace(evt, forced)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from run_scope import run_scope, project_dir, _read_module
    prompt = evt.get("hook_event_name") == "UserPromptSubmit" and bool(evt.get("agent_id"))  # a Copilot subagent's prompt
    if run_scope(evt) is None:
        if not (STOP or prompt):
            return  # no active run (or another session's run): nothing to save
        run = run_paths.current_or_placeholder(project_dir(evt))
        module = _read_module(run) if run.is_dir() else {}
        if not run.is_dir() or module.get("active") is False or not transcript_session_owns(evt, module):
            return  # not this run's subagent
    if prompt and not STOP:
        from_subagent_prompt(evt)
    elif STOP:
        from_subagent_stop(evt, forced)
    elif str(evt.get("tool_name", "")) in ("Agent", "Task"):
        from_agent_tool(evt)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        fail(f"unexpected error {e!r}")
    sys.exit(0)
