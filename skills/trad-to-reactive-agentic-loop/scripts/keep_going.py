#!/usr/bin/env python3
"""Stop hook of the main agent (SKILL.md frontmatter `Stop`, through `hook.sh keep_going`): the manager may not end a turn on a plan,
a menu or a question while the run can still fix something (SKILL.md section 0.5).

It blocks the end of the turn ({"decision": "block", "reason": ...} on stdout; the reason goes back to the model) when this session
owns the active run (run_scope.py), the newest ledger entry has a key the run could still fix (t2r_tools.fixable_open, unbounded)
AND a merge is available: one left in the segment under the loop bounds, or the next automatic segment
(merge_gate.auto_segment: at the cap of a segment that closed a key). It lets the turn end when:
  - nothing is fixable (before the first merge the ledger is still empty, so a run with no merge yet, no ledger entry and no "NOT
    started" report counts as having work: the merge gate's reasons are that work), no merge is available, or a progress stop the merge gate refused a merge for is on record
    (<module>/state/stops.log) in this segment: the run stopped on a bound and the report says so;
  - the manager's last two mutation calls (applyModelApiCode, omlMerge, omlPublish) were refused by the same PreToolUse guard
    with nothing successful after (gate_stuck): the run is stopped on a gate block and the report says so;
  - the last message is the run's one question, a line `T2R-QUESTION: ...` (SKILL.md section 1 step 6), the first time it is asked:
    the question ends the turn and the run goes on when the user's answer arrives as the next prompt. A question can only be asked at
    the end of a turn: a message in the middle of one may be shown to the user only as the model's narration, which nobody can answer
    (the question then goes out as a "thought" while the run goes on). The first time it is seen is kept in
    <module>/state/keep-going.json (hook-protected); a later turn that ends on it again is told it was already asked;
  - a t2r-* agent launched in the background is still running (capture_return.in_flight): then the last message must carry a line
    `T2R-WAITING: <agent types>` so the user sees what runs (blocked once without it);
  - the loop guard: after MAX_BLOCKS blocks in a row that the model answered by stopping again (stop_hook_active), the turn ends and
    the release is logged in keep-going.json.
Whenever the turn could end, one more check (sessions_left): once the § 9 report is rendered (report.md newer than the last apply), an
edit session that run_log.py recorded as open (edit-sessions.json) blocks the end until `endOmlEditSession` closes it. It is the run's
last step: a merge or a publish does not end a session, and one left open keeps the module checked out for the next caller. The
run's module is left out while it holds applies no merge took (ending the session would discard them; the report says so).

Never blocks on its own failure: any error, or a block count it cannot save, lets the turn end (exit 0, message on stderr). Never
blocks when the user's newest prompt (a message typed while the agent works counts) is an order to stop, pause, wait or hold, or asks
the agent to wait for the user's answer (is_halt: not one that only mentions the word, as "don't stop to ask me" or "wait for the
tests" do). Outside the run (no run folder, after end-run, another session's run, a
subagent's event) it does nothing.
"""
import json, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAX_BLOCKS = 3
STATE = "keep-going.json"
QUESTION = re.compile(r"^[ \t>*_-]*T2R-QUESTION:", re.M)
WAITING = re.compile(r"^[ \t>*_-]*T2R-WAITING:[ \t]*\S", re.M)
CONTINUED = 600   # seconds: with no stop_hook_active field (Copilot), a stop this soon after a block counts as the model's answer to it


def last_message(evt):
    """The text of the main agent's last assistant message: last_assistant_message, else the transcript's last assistant entry."""
    m = evt.get("last_assistant_message")
    if isinstance(m, str):
        return m
    tp = evt.get("transcript_path")
    if not isinstance(tp, str):
        return ""
    try:
        lines = Path(tp).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    for l in reversed(lines[-400:]):
        try:
            d = json.loads(l)
        except ValueError:
            continue
        msg = d.get("message") if isinstance(d, dict) else None
        if not (isinstance(d, dict) and d.get("type") == "assistant" and isinstance(msg, dict)):
            continue
        c = msg.get("content")
        text = c if isinstance(c, str) else " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text") if isinstance(c, list) else ""
        if text.strip():
            return text
    return ""


def _num(v):
    try:
        return float(v)
    except ValueError:
        return 0.0


def load_state(state):
    try:
        v = json.loads((state / STATE).read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state, v):
    """True when the state was written. The loop guard counts blocks in this file: when it cannot be written, main() never blocks."""
    try:
        state.mkdir(exist_ok=True)
        tmp = state / (STATE + ".tmp")
        tmp.write_text(json.dumps(v, indent=2), encoding="utf-8")
        tmp.replace(state / STATE)
        return json.loads((state / STATE).read_text(encoding="utf-8")) == v
    except (OSError, ValueError):
        return False


# The user asked the run to stop for now: the turn always may end (the user's word beats the loop). Only an order to stop counts: a
# prompt that opens with a stop word, or a short one (HALT_WORDS words at most) that holds one, and in neither case a negated one
# ("don't stop", "no need to wait", "without stopping") or a question about a stop ("why did it stop?"). A long instruction that
# mentions a stop word in passing ("wait for the tests", "if the login fails, stop and report") is not an order to stop now.
# "stop asking me" / "stop waiting" orders the run to go on: not a stop
STOP = r"stop(?!\s+(?:asking|to\s+ask|waiting|pausing|interrupting|bothering|checking\s+in|questioning)\b)"
STOP_WORD = rf"(?:{STOP}|pause|halt|hold\s+(?:on|off|it)|wait(?!\s+(?:for|until|till|on|while)\b))"
LATER = r"(?!\s+(?:when|after|once|if|before|only|as\s+soon)\b)"   # "stop when the tests pass": a condition, not a stop now
HALT_START = re.compile(rf"^\W*(?:(?:please|ok(?:ay)?|now)\W+)?(?:{STOP}|pause|halt|hold\s+(?:on|off|it)|wait(?=\W*$|\s*[.!,;]|\s+a\s+(?:sec|second|moment|minute)))\b{LATER}", re.I)
HALT_ANY = re.compile(rf"\b{STOP_WORD}\b{LATER}", re.I)
HALT_NEGATED = re.compile(r"(?:\b(?:don['’]?t|doesn['’]?t|didn['’]?t|won['’]?t|shouldn['’]?t|mustn['’]?t|can['’]?t|cannot|not|never|no|without)"
                          r"|\bno\s+need\s+to)\s+(?:\w+\s+){0,3}?(?:stop|paus|halt|hold|wait)", re.I)
HALT_QUESTION = re.compile(r"^\W*(?:why|what|how|when|where|who|did|does|is|are|was|were)\b", re.I)
HALT_WORDS = 8
# The user asks the agent to stop and wait for their answer ("…not stopping to ask the question and waiting for my answer"): an order to end the turn, even inside a sentence that also holds a negation. "don't ask me", "without asking me" are not.
WAIT_FOR_ANSWER = re.compile(r"\bwait(?:ing)?\s+for\s+(?:my|an?|the|your)\s+(?:answer|reply|response|input)\b|\bstop(?:ping)?\s+(?:and|to)\s+ask\b"
                             r"|\bactually\s+ask\b|\bask\s+me\s+(?:the|first|before)\b", re.I)
# a negation right before the phrase ("don't stop to ask me", "no need to wait for my answer") turns it into the opposite
ASK_NEGATED_BEFORE = re.compile(r"(?:\b(?:don['’]?t|do\s+not|never|no\s+need\s+to|without)\s+(?:\w+\s+){0,2})$", re.I)


def is_halt(prompt):
    """True when the user's prompt is an order to stop the run now (see STOP_WORD above), or asks the agent to stop and wait for the
    user's answer (WAIT_FOR_ANSWER)."""
    p = str(prompt or "").strip()
    m = WAIT_FOR_ANSWER.search(p)
    if m and not ASK_NEGATED_BEFORE.search(p[:m.start()]):
        return True
    if not p or HALT_NEGATED.search(p):
        return False
    if HALT_START.match(p):
        return True
    return len(p.split()) <= HALT_WORDS and not HALT_QUESTION.match(p) and HALT_ANY.search(p) is not None


def last_prompt(evt):
    """The newest prompt the user typed in this session's transcript ("" when none can be read)."""
    tp = evt.get("transcript_path")
    if not isinstance(tp, str):
        return ""
    try:
        import t2r_extra
        last = ""
        for _, text in t2r_extra._human_prompt_entries(tp):
            last = text
        return last
    except Exception:
        return ""


MUTATIONS = re.compile(r"__(?:applyModelApiCode|omlMerge|omlPublish)$")
HOOK_REFUSAL = re.compile(r"^(?:Error:\s*)?PreToolUse:\S+ hook error: \[.*?\]: (\w+): (.*)", re.S)
WORK_LEFT = "blocked: [work left]"   # merge_gate.WORK_LEFT after "<tool> blocked: "


def gate_stuck(evt, repeats=2):
    """The guard and its reason when the manager's last `repeats` mutation calls (applyModelApiCode, omlMerge, omlPublish) in the
    transcript were all refused by the same PreToolUse guard, with no successful one after: the run is stopped on a gate block,
    which SKILL.md section 0.5 says to stop and report. A merge gate refusal marked `[work left]` (open findings, a missing or stale
    audit, an unanswered needsTraditional question, a leak check or a getDataExposure read to run) is work the manager can still do,
    so it counts as no refusal here; the MAX_BLOCKS loop guard still bounds the turn. None otherwise (also when the transcript
    cannot be read)."""
    tp = evt.get("transcript_path")
    if not isinstance(tp, str):
        return None
    try:
        lines = Path(tp).read_text(encoding="utf-8", errors="replace").splitlines()[-3000:]
    except OSError:
        return None
    names, outcomes = {}, []
    for l in lines:
        try:
            d = json.loads(l)
        except ValueError:
            continue
        msg = d.get("message") if isinstance(d, dict) else None
        c = msg.get("content") if isinstance(msg, dict) else None
        for b in c if isinstance(c, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and MUTATIONS.search(str(b.get("name", ""))):
                names[b.get("id")] = b.get("name")
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in names:
                body = b.get("content")
                if isinstance(body, list):
                    body = " ".join(x.get("text", "") for x in body if isinstance(x, dict))
                body = str(body or "")
                # a merge gate refusal marked as work left (an audit, a finding, a read the manager can still do) is not a stuck gate
                m = HOOK_REFUSAL.match(body) if b.get("is_error") and WORK_LEFT not in body else None
                outcomes.append((m.group(1), " ".join(m.group(2).split())[:160]) if m else None)
    last = outcomes[-repeats:]
    if len(last) < repeats or None in last or len(set(last)) != 1:
        return None
    return last[0]


def first_merge_pending(run, gate, state):
    """True while pass 1 has not reached its merge. The ledger gets its first entry only after that pass, so before it fixable_open sees
    no key even when the merge gate is refusing the merge for open `error` findings: without this check a turn could end there on a
    question to the user. No entry, no merge spent and no "NOT started" report: the run is not over."""
    import t2r_tools
    if t2r_tools.report_not_started(run):
        return False
    hist = gate.ledger_history(run)
    return hist == [] and not gate.merges_spent(run, state)


def unmerged_applies(run):
    """True when the run's module holds a saving apply that no merge took (merges.log: the highest apply number a merge that was not
    refused carried)."""
    applies = run / "applies"
    nums = [int(p.stem) for p in applies.glob("*.json") if p.stem.isdigit()] if applies.is_dir() else []
    merged = 0
    try:
        for l in (run / "merges.log").read_text(encoding="utf-8").splitlines():
            m = re.search(r"\bapplies=(\d+)\b.*\bmerged=(\w+)", l)
            if m and m.group(2) != "false":
                merged = max(merged, int(m.group(1)))
    except OSError:
        pass
    return max(nums, default=0) > merged


def sessions_left(run):
    """The block reason when the § 9 report is rendered and an edit session is still open (run_log.edit-sessions.json); None otherwise.
    A report older than the last apply is not the final one (a review request reopened the loop), so it asks for nothing yet."""
    report = run / "report.md"
    last = run / "last-apply"
    try:
        if not report.is_file() or (last.is_file() and last.stat().st_mtime > report.stat().st_mtime):
            return None
        import run_log
        sessions = run_log.edit_sessions(run)
    except Exception as e:
        print(f"keep_going: the open edit-session check could not run ({type(e).__name__}: {str(e)[:200]})", file=sys.stderr)
        return None
    left = [m for m, s in sessions.items() if s.get("open") and not (s.get("run") and unmerged_applies(run))]
    if not left:
        return None
    return (f"t2r run: the report is rendered and the edit session of {', '.join(left)} is still open. Call `endOmlEditSession` on "
            f"{'each' if len(left) > 1 else 'it'} now (its `eSpaceName`, as you started it): every apply of the run's module is merged, "
            "and the Traditional module was only read, so nothing is discarded (expect `discardedChanges: false`). A merge or a publish "
            "never ends a session; one left open keeps the module checked out. Then the turn may end (SKILL.md section 9).")


def decide(evt, run):
    """(block reason or None, note for the state log or None). The state file is updated by main()."""
    import os
    import run_paths
    if not run_paths.env_project():
        os.environ["T2R_PROJECT_DIR"] = str(run_paths.project_of(run))
    import merge_gate as gate, t2r_tools, capture_return
    state = run_paths.state_dir(run)
    st = load_state(state)
    now = time.time()
    text = last_message(evt)
    try:
        capture_return.sweep(run, evt)   # a finished agent's return is saved before asking whether one still runs
    except Exception:
        pass

    if QUESTION.search(text):
        # The run's one question ends the turn: a message in the middle of a turn may reach the user only as narration, which they
        # cannot answer. It may end the turn until the user has answered (a prompt typed after it was first asked); asking again
        # after an answer is not a second question.
        asked = st.get("questionAt")
        answered = False
        if asked:
            try:
                import t2r_extra
                answered = t2r_extra.prompt_after(run, float(asked)) is not None
            except Exception:
                answered = False
        if not answered:
            if not asked:
                st["questionAt"] = now
                save_state(state, st)
            return None, "the startup question ends the turn; the run goes on with the user's answer"
        return ("t2r run: the run's one question (T2R-QUESTION) was already asked at "
                f"{time.strftime('%Y-%m-%d %H:%M:%SZ', time.gmtime(asked))} and answered; anything else is decided by you (SKILL.md "
                "section 0.5, log it `unattended:`). Go on with the open keys."), None

    keys, _ = t2r_tools.fixable_open(run, bounded=False)
    before_merge_1 = False
    if not keys:
        before_merge_1 = first_merge_pending(run, gate, state)
        if not before_merge_1:
            return None, None
    base, seg_at = gate.segment_base(state)
    stop = gate.loop_stop(run, state)
    auto = gate.auto_segment(run, state) is None
    if stop and not auto:
        return None, None   # a cap, ceiling or progress bound with no automatic segment: the report says so
    if any(p[1:2] == ["progress"] and _num(p[0]) > seg_at for p in (l.split() for l in gate.log_lines(state / gate.STOPS)) if p):
        return None, None   # the gate refused a merge for the progress bound in this segment
    stuck = gate_stuck(evt)
    if stuck:
        return None, f"gate block: {stuck[0]}: {stuck[1]}"   # the same guard refused the last mutations: stop and report
    flying = capture_return.in_flight(run, evt)
    if flying:
        if WAITING.search(text):
            return None, None
        types = ", ".join(sorted({t for t, _, _ in flying}))
        return (f"t2r run: {types} still running in the background. If you end the turn to wait, the last message needs one status line "
                f"`T2R-WAITING: {types}` (what runs and what you do when it returns); never end on a plan or a question."), None
    if before_merge_1:   # a stop with no automatic segment already returned above
        return ("t2r run: the first merge has not happened, so the run is not over. A merge the gate refuses is not a stop: "
                "`t2r_tools gate-check` lists its reasons, and each is yours to resolve (an apply that fixes the unit then "
                "`fixed: <unit> — ...`, or `contested: <unit> — <evidence>`; a finding the converter's output already answers is "
                "contested with that evidence; `needs-user: <unit> — <decision and options>` only for a decision no source, rule or "
                "probe settles). A runtime library the Traditional module had and Reactive lacks is supplied by you (SKILL.md "
                "Completeness). Do not end the turn with a question or a list "
                "of options; merge, publish and go on (SKILL.md section 0.5)."), None
    shown = ", ".join(keys[:6]) + (f" and {len(keys) - 6} more" if len(keys) > 6 else "")
    if stop and auto:
        nxt = ("this segment is at its cap and closed a key: run `run_control reset-run --resume --follow-up --auto --module-key <key>` "
               "(pre-approved) and continue with section 5")
    else:
        spent = gate.merges_spent(run, state)
        left = min(gate.MAX_MERGES - (spent - base), gate.LIFETIME_MERGES - spent)
        nxt = f"{left} merge(s) are left in this segment: continue with section 5 (fix, merge, publish, test) now"
    return (f"t2r run: {len(keys)} fixable key(s) open ({shown}); {nxt}. Do not end the turn with a plan, a menu or a question "
            "(SKILL.md section 0.5). A user-reported defect is a key (`t2r_tools add-key`). The turn may end on a loop-bound stop, "
            "while a t2r agent runs (a line `T2R-WAITING: <agents>`), or on the run's one startup question (`T2R-QUESTION: ...`) "
            "until the user answers it."), None


def main():
    sys.path.insert(0, str(HERE))
    import runtime
    try:
        evt = runtime.read_event(sys.stdin.read())
    except Exception as e:
        print(f"keep_going: hook input not read ({e}); the turn may end", file=sys.stderr)
        return
    if not isinstance(evt, dict) or evt.get("agent_id") or evt.get("agent_type"):
        return   # a subagent's stop is capture_return's business
    from run_scope import run_scope
    scope = run_scope(evt)
    if scope is None:
        return
    run = scope[0]
    import run_paths
    state = run_paths.state_dir(run)
    reason, note = decide(evt, run)
    if reason is None:
        reason = sessions_left(run)   # the run's last step: no edit session left open after the report
    st = load_state(state)
    if note:
        print(f"keep_going: {note}; the turn may end", file=sys.stderr)
    now = time.time()
    active = evt.get("stop_hook_active")
    if not isinstance(active, bool):
        active = now - float(st.get("lastBlockAt") or 0) < CONTINUED
    if reason is not None and is_halt(last_prompt(evt)):
        print("keep_going: the user's last prompt asks to stop or wait; the turn may end", file=sys.stderr)
        reason = None
    if reason is None:
        if st.get("blocks"):
            st["blocks"] = 0
            save_state(state, st)
        return
    blocks = (int(st.get("blocks") or 0) if active else 0)
    if blocks >= MAX_BLOCKS:
        st["blocks"] = 0
        st["released"] = (st.get("released") or [])[-19:] + [{"at": round(now, 3), "after": blocks, "reason": reason[:300]}]
        save_state(state, st)
        print(f"keep_going: released the turn after {blocks} blocks in a row (loop guard)", file=sys.stderr)
        return
    st.update(blocks=blocks + 1, lastBlockAt=round(now, 3))
    if not save_state(state, st):   # without the count the loop guard could never release the turn
        print("keep_going: the block count cannot be saved; the turn may end", file=sys.stderr)
        return
    print(json.dumps({"decision": "block", "reason": reason}))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"keep_going: {e!r}; the turn may end", file=sys.stderr)
    sys.exit(0)
