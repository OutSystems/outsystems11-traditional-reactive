#!/usr/bin/env python3
"""Time and token metrics of a run, per stage and in total, computed from files the hooks and Claude Code wrote.

Usage: run_metrics.py [--run-dir <run folder>] [--brief] [--json] [--save] [--end <ISO time>]

Nothing here is counted or estimated by the model. Two sources, both written outside the model's control:
  * <run>/decision-log.jsonl   one line per tool call, stamped by decision_log.py (field `t`, epoch seconds). The stage boundaries are read from it.
  * the transcripts               the JSONL files Claude Code keeps for the session (the path is in the log: the `transcript`
                                  field of its lines and <run>/transcripts.jsonl) and, next to each, the `subagents/` folder
                                  with one file per subagent. Every assistant message carries its `usage`; a message is counted
                                  once however many lines repeat it (they share `message.id`).

Stages. A run is a sequence of milestones, each read from one logged call; the time between two milestones belongs to the stage the
later one closes:
  first merge     the run start .. the first omlMerge that came back merged          ("To first merge")
  fixes, merge N  the end of the previous stage .. the next merged omlMerge           (after the first loop)
  publish         .. an omlPublish
  runtime test    .. the return of a t2r-runtime-tester
  final audit     .. a `t2r_tools final-audit` call
  wrap-up         the last milestone .. the end (this call, --end, or the run's `end-run`)
The run starts at the first line of the decision log, which is the first call made after the run folder exists (§ 1 `reset-run`), and
ends at its successful `run_control end-run`; a `reset-run` logged after it (a resume) opens the run again, and the time in between
belongs to no stage.

Not inside any stage, each reported on its own line so the stages hold only the run's own work:
  idle            a silence of more than IDLE_SECONDS with no logged call and no assistant message (a person who was away, a night)
  another module  the time another module's run was active (a run folder of another module key, t2r-runs/<module>/run,
                  has logged calls then), with the tokens of the shared session transcript in that time
A stage's "contains" lists the work inside it that is not what closed it (applies, the subagents launched, browser scripts), so a
stage named after its last milestone does not hide a runtime test or a round of fixes.

Time is wall clock minus those lines. Tokens are the sum of the four `usage` counters of every assistant message of the manager and of
its subagents inside the stage's window: fresh input, cache write, cache read and output, and their total.

Exit 0 with a report, also when tokens could not be read (the report says why); exit 2 when there is no decision log.
"""
import argparse, json, re, sys
from datetime import datetime, timezone
from pathlib import Path

COLS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
KIND_LABEL = {"first_merge": "To first merge", "fix_merge": "Fixes to later merges", "publish": "Publish", "runtime": "Runtime testing",
              "final": "Final security audit", "wrapup": "Wrap-up and report", "open": "Since the last milestone (open)",
              "idle": "Idle", "other": "Another module's run"}
IDLE_SECONDS = 15 * 60   # a silence longer than this, with no logged call and no assistant message, is idle time


def epoch(s):
    """ISO 8601 text -> epoch seconds, or None."""
    if not isinstance(s, str):
        return None
    try:
        s = s.strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        d = datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.timestamp()
    except ValueError:
        return None


def row_time(r):
    t = r.get("t")
    return float(t) if isinstance(t, (int, float)) else None


def fmt_dur(sec):
    """Seconds as `1h 02m 03s`; None or a value that is not a number reads as 0 (render_report passes metrics.json values as they are)."""
    try:
        sec = float(sec or 0)
    except (TypeError, ValueError):
        sec = 0.0
    sec = int(round(max(0, sec)))
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}h {m:02d}m {s:02d}s" if h else f"{m}m {s:02d}s" if m else f"{s}s"


def fmt_n(n):
    """An integer with a space every three digits; None or a value that is not a number reads as 0."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 0
    return f"{n:,}".replace(",", " ")


# ------------------------------------------------------------------ the decision log
def read_log(run):
    rows, bad = [], 0
    for l in (run / "decision-log.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
        if not l.strip():
            continue
        try:
            r = json.loads(l)
            if not isinstance(r, dict) or row_time(r) is None:
                raise ValueError
            if r.get("agent", "manager") != "manager":
                continue   # a subagent's own call (decision_log.py): the stages, calls and silences are the manager's
            rows.append(r)
        except ValueError:
            bad += 1
    rows.sort(key=row_time)
    return rows, bad


def milestone(r):
    """(kind, detail) when this logged call closes a stage, else None."""
    tool = str(r.get("tool", ""))
    name = tool.rsplit("__", 1)[-1]
    out = str(r.get("out") or "")
    inp = r.get("in") if isinstance(r.get("in"), dict) else {}
    # The decision log keeps the tool result as text, often a JSON string inside a text block, so its quotes can arrive escaped
    # ({\"merged\":true}); the backslashes are optional in both patterns, as in run_log.merged_flag.
    if name == "omlMerge" and not r.get("failed"):
        m = re.search(r'\\*"merged\\*"\s*:\s*(true|false)', out)
        return ("merge", "merged") if m and m.group(1) == "true" else None
    if name == "omlPublish":
        m = re.search(r'\\*"status\\*"\s*:\s*\\*"(\w+)', out)
        return ("publish", (m.group(1) if m else "failed" if r.get("failed") else "unknown"))
    subs = r.get("t2r") if isinstance(r.get("t2r"), list) else []
    if tool == "Bash" and not r.get("failed") and "check-runtime" in subs:
        # the runtime pass is judged by check-runtime (SKILL.md section 8); a tester launched in the background returns no
        # result at its Agent call, so that call cannot close the stage
        return ("runtime", "judged")
    if tool == "Bash" and "final-audit" in subs:
        m = re.search(r'"?(?:pass|passed)"?\s*:\s*(true|false)', out)
        return ("final", ("passed" if m and m.group(1) == "true" else "failed" if m else "ran"))
    if tool == "Bash":
        c = inp.get("command", "")
        c = c if isinstance(c, str) else c.get("head", "") if isinstance(c, dict) else ""
        if re.search(r"t2r_tools\s+final-audit\b", c):
            m = re.search(r'"?(?:pass|passed)"?\s*:\s*(true|false)', out)
            return ("final", ("passed" if m and m.group(1) == "true" else "failed" if m else "ran"))
    return None


def stages(rows, end):
    """(run start, the list of stage dicts: label, kind, start, end (epoch), outcome)."""
    start = row_time(rows[0])
    out, cur = [], start
    merges = publishes = runtimes = 0
    for r in rows:
        mk = milestone(r)
        if not mk:
            continue
        t = row_time(r)
        kind, detail = mk
        if kind == "merge":
            merges += 1
            label, k = ("To first merge", "first_merge") if merges == 1 else (f"Fixes to merge {merges}", "fix_merge")
        elif kind == "publish":
            publishes += 1
            label, k = f"Publish {publishes}", "publish"
        elif kind == "runtime":
            runtimes += 1
            label, k = f"Runtime test {runtimes}", "runtime"
        else:
            label, k = "Final security audit", "final"
        out.append({"label": label, "kind": k, "start": cur, "end": max(t, cur), "outcome": detail})
        cur = max(t, cur)
    if end > cur:
        out.append({"label": "Wrap-up and report", "kind": "wrapup", "start": cur, "end": end, "outcome": "open"})
    return start, out


# ------------------------------------------------------------------ what is not the run's own work
def merge_iv(ivs):
    res = []
    for a, b in sorted(i for i in ivs if i[1] > i[0]):
        if res and a <= res[-1][1]:
            res[-1][1] = max(res[-1][1], b)
        else:
            res.append([a, b])
    return [tuple(i) for i in res]


def minus_iv(ivs, cut):
    """ivs minus every interval of cut (both lists merged and sorted)."""
    res = []
    for a, b in ivs:
        for c, d in cut:
            if d <= a or c >= b:
                continue
            if c > a:
                res.append((a, c))
            a = max(a, d)
            if a >= b:
                break
        if a < b:
            res.append((a, b))
    return res


def overlap(ivs, t0, t1):
    return sum(max(0.0, min(b, t1) - max(a, t0)) for a, b in ivs)


def inside(ivs, t):
    return any(a < t <= b for a, b in ivs)


def is_reset(r):
    return r.get("tool") == "Bash" and "reset-run" in (r.get("t2r") if isinstance(r.get("t2r"), list) else [])


def is_end(r):
    subs = r.get("t2r") if isinstance(r.get("t2r"), list) else []
    return r.get("tool") == "Bash" and "end-run" in subs and bool(re.search(r'\\*"ended\\*"\s*:\s*true', str(r.get("out") or "")))


def run_windows(rows, end):
    """The spans the run was open: from its first row to a successful end-run; a reset-run after it (a resume) opens it again."""
    wins, open_t = [], row_time(rows[0])
    for r in rows:
        t = row_time(r)
        if open_t is None:
            if is_reset(r):
                open_t = t
            continue
        if is_end(r):
            wins.append((open_t, t))
            open_t = None
    if open_t is not None and end > open_t:
        wins.append((open_t, end))
    return wins


def run_key(run):
    try:
        k = json.loads((run / "module.json").read_text(encoding="utf-8")).get("key")
        return k if isinstance(k, str) and k else None
    except (OSError, ValueError, AttributeError):
        return None


def other_module_spans(run):
    """When another module's run was active: the logged spans (silences over IDLE_SECONDS split them) of every run folder of the
    project that belongs to another module key (t2r-runs/<module>/run). Unknown when this run names no key."""
    mine = run_key(run)
    if mine is None:
        return []
    r = run.resolve()
    import run_paths
    proj = run_paths.project_of(r)
    spans = []
    for other in run_paths.all_runs(proj):
        try:
            if other.resolve() == r or not (other / "decision-log.jsonl").is_file() or run_key(other) in (None, mine):
                continue
            ts = [row_time(x) for x in read_log(other)[0]]
        except OSError:
            continue
        a = prev = None
        for t in ts:
            if a is None:
                a = prev = t
            elif t - prev > IDLE_SECONDS:
                spans.append((a, prev)); a = prev = t
            else:
                prev = t
        if a is not None:
            spans.append((a, prev))
    return merge_iv(spans)


def idle_spans(points, wins, other):
    """Silences over IDLE_SECONDS between activity points (logged calls, assistant messages), inside the run's windows."""
    res = []
    for w0, w1 in wins:
        pts = sorted({w0, w1, *(t for t in points if w0 <= t <= w1)})
        res += [(a, b) for a, b in zip(pts, pts[1:]) if b - a > IDLE_SECONDS]
    return minus_iv(merge_iv(res), other)


def contents(rows, t0, t1, kind):
    """The work inside (t0, t1] that is not what closed the stage: applies, subagent launches by type, browser scripts."""
    n_apply, agents, browser = 0, {}, 0
    for r in rows:
        t = row_time(r)
        if not (t0 < t <= t1) or r.get("failed"):
            continue
        tool = str(r.get("tool", ""))
        inp = r.get("in") if isinstance(r.get("in"), dict) else {}
        if tool.endswith("__applyModelApiCode"):
            n_apply += 1
        elif tool == "Agent" and r.get("agent", "manager") == "manager":
            a = str(inp.get("subagent_type") or "subagent").replace("t2r-", "")
            agents[a] = agents.get(a, 0) + 1
        elif tool == "Bash":
            c = inp.get("command", "")
            c = c if isinstance(c, str) else c.get("head", "") if isinstance(c, dict) else ""
            if re.search(r"\b(?:node|npx)\b[^\n]*(?:drive|playwright)|playwright", c):
                browser += 1
    out = [f"{n_apply} appl{'y' if n_apply == 1 else 'ies'}"] if n_apply and kind not in ("first_merge", "fix_merge") else []
    out += [f"{v} {k}" for k, v in sorted(agents.items()) if not (kind == "runtime" and k == "runtime-tester")]
    out += [f"{browser} browser script{'s' if browser > 1 else ''}"] if browser and kind != "runtime" else []
    return out


# ------------------------------------------------------------------ the transcripts
def transcripts_of(run, rows):
    found = []
    for r in rows:
        p = r.get("transcript")
        if p and p not in found:
            found.append(p)
    reg = run / "transcripts.jsonl"
    if reg.is_file():
        for l in reg.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                p = json.loads(l).get("transcript")
            except ValueError:
                continue
            if p and p not in found:
                found.append(p)
    return found


def read_messages(paths):
    """(the assistant messages, once each, over the transcripts and their subagent files; notes about what could not be read)."""
    msgs, notes, files = {}, [], []
    for p in paths:
        p = Path(p)
        if not p.is_file():
            notes.append(f"transcript not found: {p}")
            continue
        files.append((p, "manager"))
        sub = p.with_suffix("") / "subagents"
        if sub.is_dir():
            for f in sorted(sub.glob("*.jsonl")):
                who = "subagent"
                try:
                    who = json.loads(f.with_suffix(".meta.json").read_text(encoding="utf-8")).get("agentType") or who
                except (OSError, ValueError):
                    pass
                files.append((f, who))
    for f, who in files:
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as e:
            notes.append(f"cannot read {f}: {e}")
            continue
        for l in lines:
            if '"usage"' not in l:
                continue
            try:
                d = json.loads(l)
            except ValueError:
                continue
            m = d.get("message") if isinstance(d, dict) and d.get("type") == "assistant" else None
            if not isinstance(m, dict) or not isinstance(m.get("usage"), dict):
                continue
            t = epoch(d.get("timestamp"))
            mid = m.get("id") or d.get("uuid")
            if t is None or not mid:
                continue
            u = m["usage"]
            rec = {"t": t, "model": str(m.get("model") or "unknown"), "who": who if f.parent.name == "subagents" else "manager",
                   **{c: int(u.get(c) or 0) for c in COLS}}
            old = msgs.get(mid)
            if old is None:
                msgs[mid] = rec
            else:  # the lines of one message repeat its usage; the first one stamps it, the largest output count wins
                old["t"] = min(old["t"], t)
                old["output_tokens"] = max(old["output_tokens"], rec["output_tokens"])
    return list(msgs.values()), notes


def blank():
    return {**{c: 0 for c in COLS}, "calls": 0}


def add(a, m):
    for c in COLS:
        a[c] += m[c]
    a["calls"] += 1


def with_total(v):
    return {**v, "all_tokens": sum(v[c] for c in COLS)}


def window_usage(msgs, t0, t1):
    tot, by_who, by_model = blank(), {}, {}
    for m in msgs:
        if not (t0 < m["t"] <= t1):
            continue
        add(tot, m)
        add(by_who.setdefault(m["who"], blank()), m)
        add(by_model.setdefault(m["model"], blank()), m)
    return {**with_total(tot), "byAgent": {k: with_total(v) for k, v in by_who.items()}, "byModel": {k: with_total(v) for k, v in by_model.items()}}


# ------------------------------------------------------------------ the report
def ended_at(rows):
    """The time of the last successful `run_control end-run` when nothing reopened the run after it, else None."""
    t_end = None
    for r in rows:
        if is_end(r):
            t_end = row_time(r)
        elif t_end is not None and is_reset(r):
            t_end = None
    return t_end


def build(run, end):
    rows, bad = read_log(run)
    stop = ended_at(rows)
    if stop is not None:
        end = min(end, stop)
    rows = [r for r in rows if row_time(r) <= end]  # with --end in the past, a replay of the run up to that instant
    if not rows:
        return None
    wins = run_windows(rows, end)
    rows = [r for r in rows if any(a <= row_time(r) <= b for a, b in wins)]
    start, st = stages(rows, end)
    msgs, notes = read_messages(transcripts_of(run, rows))
    tokens_ok = bool(msgs)
    if not tokens_ok:
        notes.append("no token usage could be read, so the token columns are empty" + ("" if notes else ": no transcript path is recorded in the decision log"))
    other = merge_iv([(max(a, start), min(b, end)) for a, b in other_module_spans(run)])
    between = minus_iv([(start, end)], wins)           # after an end-run, before the resume
    idle = merge_iv(idle_spans([row_time(r) for r in rows] + [m["t"] for m in msgs if not inside(other, m["t"])], wins, other) + between)
    idle = minus_iv(idle, other)
    away = merge_iv(other + idle)
    kept = [m for m in msgs if not inside(away, m["t"])]
    if st and st[-1]["kind"] == "wrapup" and stop is None and contents(rows, st[-1]["start"], st[-1]["end"], "wrapup"):
        st[-1].update({"label": KIND_LABEL["open"], "kind": "open"})   # work after the last milestone, not a wrap-up
    for s in st:
        s["seconds"] = s["end"] - s["start"] - overlap(away, s["start"], s["end"])
        s["usage"] = window_usage(kept, s["start"], s["end"]) if tokens_ok else None
        s["contains"] = contents(rows, s["start"], s["end"], s["kind"])
    total = window_usage(msgs, start, end) if tokens_ok else None
    excluded = {}
    for kind, ivs in (("idle", idle), ("other", other)):
        secs = overlap(ivs, start, end)
        if secs > 0:
            ex = [m for m in msgs if inside(ivs, m["t"])]
            excluded[kind] = {"label": KIND_LABEL[kind], "seconds": secs, "spans": len(ivs),
                              "usage": window_usage(ex, start, end) if tokens_ok else None}
    kinds = {}
    for s in st:
        k = kinds.setdefault(s["kind"], {"label": KIND_LABEL[s["kind"]], "seconds": 0.0, "count": 0, "usage": blank()})
        k["seconds"] += s["seconds"]
        k["count"] += 1
        if s["usage"]:
            for c in COLS + ("calls",):
                k["usage"][c] += s["usage"][c]
    for k in kinds.values():
        k["usage"] = with_total(k["usage"]) if tokens_ok else None
    for kind, ex in excluded.items():
        kinds[kind] = {"label": ex["label"], "seconds": ex["seconds"], "count": ex["spans"],
                       "usage": {key: v for key, v in ex["usage"].items() if key not in ("byAgent", "byModel")} if ex["usage"] else None}
    gaps = sorted(((row_time(b) - row_time(a), row_time(b)) for a, b in zip(rows, rows[1:])), reverse=True)[:3]
    return {"start": start, "end": end, "seconds": end - start, "activeSeconds": sum(s["seconds"] for s in st), "calls": len(rows),
            "unreadableLogLines": bad, "stages": st, "excluded": excluded, "byKind": kinds, "total": total, "notes": notes,
            "longestGaps": [{"seconds": g, "endedAt": t} for g, t in gaps]}


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")


def tok_cells(u):
    if not u:
        return ["n/a"] * 5
    return [fmt_n(u["input_tokens"]), fmt_n(u["cache_creation_input_tokens"]), fmt_n(u["cache_read_input_tokens"]), fmt_n(u["output_tokens"]), fmt_n(u["all_tokens"])]


def markdown(rep):
    o = ["## Time and tokens", "",
         f"Computed by `run_metrics` from the decision log and the session transcripts; nothing here was counted by the model. "
         f"Run {iso(rep['start'])} to {iso(rep['end'])}, wall clock, {rep['calls']} logged calls. Tokens are the manager's and every "
         f"subagent's: fresh input, cache write, cache read and output, and their total. Idle time (no logged call and no model "
         f"message for over {IDLE_SECONDS // 60} minutes) and another module's run are on their own lines, in no stage.", ""]
    head = "| Stage | Time | Fresh input | Cache write | Cache read | Output | All tokens |"
    sep = "|---|---|---|---|---|---|---|"
    o += ["### By stage, in order", "", head, sep]
    for s in rep["stages"]:
        also = f"; also {', '.join(s['contains'])}" if s.get("contains") else ""
        o.append("| " + " | ".join([f"{s['label']} ({s['outcome']}{also})", fmt_dur(s["seconds"])] + tok_cells(s["usage"])) + " |")
    for ex in rep.get("excluded", {}).values():
        o.append("| " + " | ".join([f"{ex['label']}, in no stage ({ex['spans']} span{'s' if ex['spans'] > 1 else ''})", fmt_dur(ex["seconds"])]
                                   + tok_cells(ex["usage"])) + " |")
    o += ["", "### By kind of stage, whole run", "", head, sep]
    for k in rep["byKind"].values():
        o.append("| " + " | ".join([k["label"] + (f" (x{k['count']})" if k["count"] > 1 else ""), fmt_dur(k["seconds"])] + tok_cells(k["usage"])) + " |")
    t = rep["total"]
    o.append("| " + " | ".join(["**Total**", f"**{fmt_dur(rep['seconds'])}**"] + (["**%s**" % c for c in tok_cells(t)] if t else ["n/a"] * 5)) + " |")
    if t:
        o += ["", "### Who spent the tokens", "", "| Who | API calls | Fresh input | Cache write | Cache read | Output | All tokens |", "|---|---|---|---|---|---|---|"]
        for who, v in sorted(t["byAgent"].items(), key=lambda x: -x[1]["all_tokens"]):
            o.append(f"| {who} | {v['calls']} | " + " | ".join(tok_cells(v)) + " |")
        o += ["", "| Model | API calls | Fresh input | Cache write | Cache read | Output | All tokens |", "|---|---|---|---|---|---|---|"]
        for mod, v in sorted(t["byModel"].items(), key=lambda x: -x[1]["all_tokens"]):
            o.append(f"| {mod} | {v['calls']} | " + " | ".join(tok_cells(v)) + " |")
    for n in rep["notes"]:
        o.append(f"- Note: {n}")
    if rep["longestGaps"]:
        o += ["", "Longest silences between logged calls (a tool running, a prompt waiting, or a person): " +
              ", ".join(f"{fmt_dur(g['seconds'])} ending {iso(g['endedAt'])[11:19]}Z" for g in rep["longestGaps"]) + "."]
    return "\n".join(o)


def brief(rep):
    done = [s for s in rep["stages"] if s["kind"] not in ("wrapup", "open")]
    if not done:
        return f"metrics: {fmt_dur(rep['seconds'])} so far, no stage finished yet"
    s = done[-1]
    u = s["usage"]
    tok = f"{fmt_n(u['all_tokens'])} tokens (fresh {fmt_n(u['input_tokens'] + u['cache_creation_input_tokens'] + u['output_tokens'])}, output {fmt_n(u['output_tokens'])})" if u else "tokens n/a"
    t = rep["total"]
    run = f"{fmt_dur(rep['seconds'])}, {fmt_n(t['all_tokens'])} tokens" if t else fmt_dur(rep["seconds"])
    return f"metrics: {s['label']} ({s['outcome']}) took {fmt_dur(s['seconds'])}, {tok}. Run so far: {run}."


def saved_markdown(run):
    """The Time and tokens text of the last `--save` (markdown of metrics.json), or None when it never ran or cannot be read."""
    try:
        rep = json.loads((Path(run) / "metrics.json").read_text(encoding="utf-8"))
        return markdown(rep) if isinstance(rep, dict) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", default=None)
    ap.add_argument("--brief", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    import run_paths
    run = Path(a.run_dir) if a.run_dir else run_paths.current_or_placeholder(run_paths.project_dir())
    if not (run / "decision-log.jsonl").is_file():
        print(f"run_metrics: no decision log at {run / 'decision-log.jsonl'}; the hooks of the skill were not active for this run", file=sys.stderr)
        return 2
    end = epoch(a.end) if a.end else datetime.now(timezone.utc).timestamp()
    if end is None:
        print("run_metrics: --end is not an ISO time", file=sys.stderr)
        return 2
    rep = build(run, end)
    if rep is None:
        print("run_metrics: the decision log has no readable line", file=sys.stderr)
        return 2
    if a.save:   # metrics.json only: the report and migration/summary.md render its text (saved_markdown)
        (run / "metrics.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(json.dumps(rep, indent=1) if a.json else brief(rep) if a.brief else markdown(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
