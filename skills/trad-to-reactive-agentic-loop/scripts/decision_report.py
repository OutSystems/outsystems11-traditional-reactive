#!/usr/bin/env python3
"""Summarise <run>/decision-log.jsonl (written by decision_log.py) as Markdown: the facts of a run, in order.

Usage: decision_report.py [--run-dir <run folder>] [--gap-minutes 8]

It counts and lists; it does not judge. The t2r-run-reporter agent adds the analysis (which decisions were questionable, what was
slow) from this output, the transcript named in the log's first line, and <run>/changelog.md.
"""
import argparse, collections, json, re, sys
from datetime import datetime, timezone
from pathlib import Path


def stamp(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def kind_of(row):
    tool = row.get("tool", "")
    name = tool.rsplit("__", 1)[-1]
    out = row.get("out") or ""
    if name == "applyModelApiCode":
        m = re.search(r'"mutatedOmlPath"\s*:\s*"([^"]*)"', out)
        return "apply", ("saved" if m and m.group(1) else "saved nothing" if m else "result unknown (long)")
    if name == "omlMerge":
        m = re.search(r'"merged"\s*:\s*(true|false)', out)
        return "merge", ("merged" if m and m.group(1) == "true" else "not merged" if m else ("blocked" if row.get("failed") else "unknown"))
    if name == "omlPublish":
        m = re.search(r'"status"\s*:\s*"(\w+)"', out)
        return "publish", (m.group(1) if m else "unknown")
    if tool == "Agent":
        i = row.get("in") if isinstance(row.get("in"), dict) else {}
        return "agent", f"{i.get('subagent_type', '?')}: {i.get('description', '')}"
    if tool == "Bash":
        i = row.get("in") if isinstance(row.get("in"), dict) else {}
        c = i.get("command", "")
        c = c if isinstance(c, str) else c.get("head", "") if isinstance(c, dict) else ""
        if "t2r_tools" in c or "hook.sh" in c:
            return "script", re.sub(r"\s+", " ", c)[:160]
    return None, ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", help="the run folder (default: the current run, t2r-runs/current.json)")
    ap.add_argument("--gap-minutes", type=float, default=8)
    a = ap.parse_args()
    import run_paths
    run = Path(a.run_dir) if a.run_dir else run_paths.current_or_placeholder(run_paths.project_dir())
    log = run / "decision-log.jsonl"
    if not log.is_file():
        print(f"decision_report: no log at {log}", file=sys.stderr)
        return 2
    rows, bad = [], 0
    for l in log.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(l)
            stamp(r["ts"])
            rows.append(r)
        except (ValueError, KeyError, TypeError):
            bad += 1
    if not rows:
        print("decision_report: the log has no readable line", file=sys.stderr)
        return 2
    first, last = stamp(rows[0]["ts"]), stamp(rows[-1]["ts"])
    out = [f"# Decision log summary", "",
           f"- Calls: {len(rows)} ({sum(1 for r in rows if r.get('failed'))} failed), {bad} unreadable line(s)",
           f"- Span: {first:%Y-%m-%d %H:%M} to {last:%Y-%m-%d %H:%M} UTC ({(last - first).total_seconds() / 3600:.2f} h)"]
    tr = next((r.get("transcript") for r in rows if r.get("transcript")), None)
    if tr:
        out.append(f"- Transcript: `{tr}`")
    by_tool = collections.Counter(r.get("tool", "?").rsplit("__", 1)[-1] for r in rows)
    by_agent = collections.Counter(r.get("agent", "manager") for r in rows)
    out += ["", "## Calls by tool", ""] + [f"- {t}: {n}" for t, n in by_tool.most_common(15)]
    out += ["", "## Calls by agent", ""] + [f"- {t}: {n}" for t, n in by_agent.most_common()]

    out += ["", "## Decision points, in order", "", "| Time (UTC) | Who | What | Outcome |", "|---|---|---|---|"]
    for r in rows:
        k, detail = kind_of(r)
        if k:
            out.append(f"| {r['ts'][11:19]} | {r.get('agent', 'manager')} | {k} | {detail.replace('|', '/')} |")
    applies = [kind_of(r)[1] for r in rows if kind_of(r)[0] == "apply"]
    if applies:
        c = collections.Counter(applies)
        out += ["", "Applies: " + ", ".join(f"{n} {k}" for k, n in c.items())]

    fails = [r for r in rows if r.get("failed")]
    if fails:
        out += ["", "## Failed calls", ""] + [f"- {r['ts'][11:19]} {r.get('tool', '?').rsplit('__', 1)[-1]}: {str(r.get('out'))[:200]}" for r in fails[:30]]

    gaps = [(stamp(x["ts"]), (stamp(y["ts"]) - stamp(x["ts"])).total_seconds() / 60, y) for x, y in zip(rows, rows[1:])]
    gaps = [g for g in gaps if g[1] > a.gap_minutes]
    out += ["", f"## Gaps over {a.gap_minutes:g} minutes between calls (the manager waiting, or the user)", ""]
    out += [f"- {t:%H:%M} UTC: {m:.0f} min, then {y.get('tool', '?').rsplit('__', 1)[-1]}" for t, m, y in gaps] or ["- none"]

    cl = run / "changelog.md"
    if cl.is_file():
        lines = [l for l in cl.read_text(encoding="utf-8").splitlines() if l.lstrip().startswith("unattended:")]
        out += ["", "## Decisions the manager recorded (`unattended:` lines of the change log)", ""] + ([f"- {l.strip()}" for l in lines] or ["- none"])
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
