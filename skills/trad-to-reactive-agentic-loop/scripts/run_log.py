#!/usr/bin/env python3
"""PostToolUse hook: records merges and applies so merge_gate.py doesn't rely on counts the model reports.

  merges.log        one line per omlMerge: "<time>\tapplies=<highest apply number>\tmerged=<true|false|unknown>"
                    (merged comes from the tool result when it carries one; the gate does not count merged=false)
  publishes.log     one line per omlPublish of the run's module: "<time>\tapplies=<highest apply number>\tok=<true|false|unknown>"
                    (ok from the result's `published` flag, else its `status`): what the last good publish holds, for recovery
                    (replay-plan --since-publish)
                    <time> is UTC, "%Y-%m-%dT%H:%M:%SZ" (STAMP): a local time is ambiguous in the hour repeated when the clocks go
                    back. Older lines without the Z are local time; merge_gate.stamp_time reads both.
  applies/<n>.json  the tool_input of the n-th applyModelApiCode call, verbatim except the session token (removed: it is a credential;
                    the gate derives the changed units from these files). A `code` that is a marker (`//@t2r:file=…`, code_ref.py) is
                    recorded as the lambda the marker named, so the gate reads the code that ran
  last-apply        touched after every applyModelApiCode call that saved a snapshot
  reads/<k>.txt     the result of the k-th read-only applyModelApiCode call (a bulk dump, an enumeration, a catalog), on either
                    module, so split-bulk / enum-to-units / catalog-from-scan read it from disk; the path is handed back to the model
  apply-results/<n>.json  the full result of the n-th saving apply (its validation block included)
  checkpoint/latest.oml   a copy of the module as the newest saving apply left it (its mutatedOmlPath), with checkpoint/latest.json
                    ({"apply": n, "source", "savedAt"}): when Service Studio loses an unmerged working copy (a restart, a crash), the
                    module is reopened from this file instead of from the baseline plus a replay (SKILL.md "Recovering lost work").
                    Best effort: a copy that fails is reported, never blocks
  units.json        the units a saving apply creates with a literal name (CreateServerAction("X"), ...) are added, with
                    "createdByApply": {"X": <n>}, so the gate's audit scope includes them without a new enumeration
  edit-sessions.json  {module: {"open", "at", "run"}} from every startOmlEditSession (a failed one that says "already started"
                    counts as open) and endOmlEditSession, on either module: keep_going.py refuses to end the run after the § 9
                    report while one is open (a merge or a publish never ends a session)
  validation.json   every getValidationMessages result on the run's module before the first saving apply, as {"errors": [...],
                    "warnings": [...]}, each message with its `unit` (from units.json when it exists) and `path`: the shape
                    build-packets and apply-summary read, so the manager never writes it by hand. A later read goes to
                    validation-latest.json

What the model sees of an applyModelApiCode result is trimmed (hookSpecificOutput.updatedMCPToolOutput), because every result
repeats the module's whole validation list and a bulk dump can be tens of thousands of characters, and both would stay in the
manager's context for the rest of the run:
  - validationMessages keeps the errors that are new since the previous result of that module (all of them in the first one), plus
    "validationSummary": the error and warning counts, each error already shown as one short line (`openErrors`), and the warnings
    that are new (.validation-seen.json);
  - a read-only result longer than INLINE_MAX characters is replaced by a summary: the reads/<k>.txt path, its size, the sections
    it holds ("### <unit>"), units not found, widget errors; a shorter one is returned whole. Its exceptionStackTrace, which repeats
    the whole message, is cut to a pointer and its first two frames (trimmed_trace).
The full results stay on disk. T2R_FULL_RESULTS=1 (set by the user) turns the trimming off. Claude Code honours the field (a large
bulk dump reaches the model as the summary, the existing validation warnings as a count); a host that ignores it shows the original
result, so nothing breaks either way.

An apply whose result says it saved nothing (a top-level `"mutatedOmlPath": ""` together with an `exceptionMessage` or
`compilationErrors`: a read-only lambda that ends in a throw, a compile error) changed no module state, so it is not recorded and does not touch last-apply: a dump or a
read-back must not invalidate the Security return or count as a change to every unit. The result may be the tool's own answer or
the file the host saved a large answer to (the tool then names it: `mcp-<server>-applyModelApiCode-<digits>.txt`, or, in newer
Claude Code builds, `mcp-<server>-applyModelApiCode-<digits>-<suffix>.txt`). A result
without that field, or with a path in it, or one that cannot be read, is recorded as it is (fail closed).

Only an active run's merges and applies of the run's module are logged (run_scope.py); anything else is not ours.
Exit 0 when the event was handled or is not one of ours. Any failure exits 2 with a message: for a PostToolUse hook that
shows the message to the model instead of failing silently. The merge cap does not depend on this script (the gate keeps
its own state/gate-passes.log), but the changed-unit derivation and the stale-verdict check do, so a failure must be seen.
"""
import json, os, re, sys, time
from pathlib import Path


def fail(msg):
    print(f"run_log: {msg}. The gate derives the units that need a security audit from applies/, and this event may be missing from it: "
          "log `unattended: run_log failed: <the message>` in the change log and go on.", file=sys.stderr)
    sys.exit(2)


def merged_flag(resp):
    """true / false when the tool result carries a "merged" field, else unknown (unknown still counts toward the cap)."""
    try:
        text = resp if isinstance(resp, str) else json.dumps(resp)
    except (TypeError, ValueError):
        return "unknown"
    m = re.search(r'\\*"merged\\*"\s*:\s*(true|false)', text)
    return m.group(1) if m else "unknown"


def published_flag(resp):
    """true / false from an omlPublish result: its `published` field when it carries one, else its `status` ("success" is true;
    "failure", "error", "blocked" and the like are false); unknown when it has neither. The result is the tool's own answer, a list of
    text blocks or a JSON string, so the quotes may arrive escaped, as in merged_flag."""
    try:
        text = resp if isinstance(resp, str) else json.dumps(resp)
    except (TypeError, ValueError):
        return "unknown"
    m = re.search(r'\\*"published\\*"\s*:\s*(true|false)', text)
    if m:
        return m.group(1)
    m = re.search(r'\\*"status\\*"\s*:\s*\\*"(\w+)', text)
    if m:
        return "true" if m.group(1).lower() in ("success", "succeeded", "ok", "published") else "false"
    return "unknown"


STAMP = "%Y-%m-%dT%H:%M:%SZ"   # UTC: merges.log and publishes.log (merge_gate.stamp_time reads it, and the older local stamps)


def stamp():
    return time.strftime(STAMP, time.gmtime())


# A result too large to show is saved by the host to <folder>/mcp-<server>-applyModelApiCode-<digits>.txt and the tool answers with
# "... saved to <that path>". Newer Claude Code builds add a suffix after the digits (`...-1795456769425-ay3573.txt`); a pattern
# without it would record every bulk dump and probe as a saving apply, and their reads would never reach reads/. Only a file with
# that name is read, and only when it is smaller than SPILL_MAX bytes.
SPILL = re.compile(r"saved to\s+[\\\"']*((?:[A-Za-z]:)?[^\s\"']*?mcp-[\w.-]*applyModelApiCode-\d+(?:-[A-Za-z0-9]+)?\.txt)")
SPILL_MAX = 20_000_000
SPILL_READ = re.compile(r"saved to\s+[\\\"']*((?:[A-Za-z]:)?[^\s\"']*?mcp-[\w.-]*getDataExposure-\d+(?:-[A-Za-z0-9]+)?\.txt)")


def result_object(resp):
    """The one JSON object of a tool result that has "mutatedOmlPath" as a top-level key, or None. The result is the tool's own
    answer, a list of text blocks, a {"content": ...} wrapper or a JSON string; text inside a field (a validation message that
    quotes the module) is never searched."""
    v = resp
    for _ in range(5):
        if isinstance(v, list):
            v = "\n".join(b.get("text", "") for b in v if isinstance(b, dict) and isinstance(b.get("text", ""), str))
        if isinstance(v, dict):
            if "mutatedOmlPath" in v:
                return v
            if "content" in v:
                v = v["content"]
                continue
            return None
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except ValueError:
                return None
            continue
        return None
    return None


def says_nothing_saved(obj):
    """Only a top-level empty path that comes with the reason it saved nothing (the lambda threw, or it did not compile)."""
    return isinstance(obj, dict) and obj.get("mutatedOmlPath") == "" and bool(obj.get("exceptionMessage") or obj.get("compilationErrors"))


def saved_nothing(resp):
    """True only when the result (or the file the host saved it to) is an object whose top-level "mutatedOmlPath" is "" and that
    carries an exceptionMessage or compilationErrors. Any other shape (field missing, a path in it, text that only looks like the
    field, a result or file that cannot be read) is "unknown" and the apply is recorded."""
    if says_nothing_saved(result_object(resp)):
        return True
    try:
        text = resp if isinstance(resp, str) else json.dumps(resp)
    except (TypeError, ValueError):
        return False
    m = SPILL.search(text)
    if m:
        try:
            p = Path(re.sub(r"\\+", r"\\", m.group(1)))
            if p.is_file() and p.stat().st_size < SPILL_MAX:
                return says_nothing_saved(result_object(p.read_text(encoding="utf-8", errors="replace")))
        except (OSError, ValueError):
            pass
    return False


def nothing_saved_text(resp):
    """The text of a read-only result to keep on disk: the host's spill file when there is one, else the result object as JSON."""
    try:
        text = resp if isinstance(resp, str) else json.dumps(resp)
    except (TypeError, ValueError):
        return None
    m = SPILL.search(text)
    if m:
        try:
            p = Path(re.sub(r"\\+", r"\\", m.group(1)))
            if p.is_file() and p.stat().st_size < SPILL_MAX:
                return p.read_text(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass
    obj = result_object(resp)
    return json.dumps(obj) if obj is not None else text


INLINE_MAX = 4000   # characters of a read-only result returned to the model as they are
TRACE_MAX = 600     # characters of an exceptionStackTrace returned as it is


def full_object(resp):
    """The result object, from the tool's own answer or from the file the host saved a large answer to."""
    obj = result_object(resp)
    if obj is not None:
        return obj
    try:
        text = resp if isinstance(resp, str) else json.dumps(resp)
    except (TypeError, ValueError):
        return None
    m = SPILL.search(text)
    if m:
        try:
            f = Path(re.sub(r"\\+", r"\\", m.group(1)))
            if f.is_file() and f.stat().st_size < SPILL_MAX:
                return result_object(f.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            pass
    return None


def trimmed_validation(run, module, msgs):
    """New errors in full (every error in the module's first result); errors already shown as one short line each; for the rest a
    count and the warnings not seen in the previous result of this module."""
    if not isinstance(msgs, list):
        return msgs, None
    key = lambda v: f"{v.get('id')}|{v.get('ownerKey')}|{v.get('message')}" if isinstance(v, dict) else str(v)
    errors = [v for v in msgs if isinstance(v, dict) and str(v.get("type", "")).lower() == "error"]
    rest = [v for v in msgs if v not in errors]
    seen_p = run / ".validation-seen.json"
    try:
        seen = json.loads(seen_p.read_text(encoding="utf-8")) if seen_p.is_file() else {}
    except (OSError, ValueError):
        seen = {}
    before = set(seen.get(module or "", [])) if isinstance(seen, dict) else set()
    new = [{k: v.get(k) for k in ("type", "id", "message", "ownerPath")} for v in rest if isinstance(v, dict) and before and key(v) not in before]
    shown = [v for v in errors if not before or key(v) not in before]
    known = [f"{str(v.get('message', ''))[:90]} @ {str(v.get('ownerPath', ''))[-70:]}" for v in errors if before and key(v) in before]
    seen = seen if isinstance(seen, dict) else {}
    seen[module or ""] = sorted({key(v) for v in msgs})
    try:
        seen_p.write_text(json.dumps(seen), encoding="utf-8")
    except OSError:
        pass
    return shown, {"errors": len(errors), "openErrors": known, "otherMessages": len(rest), "newSinceLastResult": new[:20],
                   "note": "errors shown before are listed in openErrors, one line each; warnings that were already there are not "
                           "repeated; getValidationMessages lists them all"}


def trimmed_trace(trace, message, path):
    """The exceptionStackTrace shown to the model. Service Studio 11.55.103 returns it beside exceptionMessage, and it starts with the
    whole message again: a probe's dump came back twice (36 of 37 probe results in one run, 356k of 427k characters of apply results).
    A long one is cut to its first line (or a pointer to the message it repeats) and its first two frames; the result on disk keeps
    it whole."""
    if not isinstance(trace, str) or len(trace) <= TRACE_MAX:
        return trace
    t = trace.replace("\r\n", "\n")
    m = message.replace("\r\n", "\n") if isinstance(message, str) else ""
    frames = [l.strip() for l in t.split("\n") if l.lstrip().startswith("at ")]
    first = "[repeats exceptionMessage]" if m and m in t else t.split("\n", 1)[0][:300]
    return "\n".join([first, *frames[:2], f"[run_log] {len(trace)} characters, {len(frames)} frames; the whole result is saved as {path}"])


def read_summary(text, path):
    names = re.findall(r"^### (.+)$", text, re.M)
    missing = [n[:-len(" NOT FOUND")] for n in names if n.endswith(" NOT FOUND")]
    names = [n for n in names if not n.endswith(" NOT FOUND")]
    head = text[:300].replace("\n", " ")
    return (f"[run_log] {len(text)} characters saved as {path}. Sections ({len(names)}): {', '.join(names[:60])}"
            f"{' ...' if len(names) > 60 else ''}. Not found: {missing or 'none'}. Widget errors: {text.count('!!error')}. "
            f"Unresolved block instances: {text.count('<UNRESOLVED>')}. Starts with: {head}")


def reshape(resp, obj):
    """The trimmed object in the shape the tool answered with (a list of text blocks, a content wrapper, a dict or a string)."""
    text = json.dumps(obj, ensure_ascii=False)
    if isinstance(resp, list):
        return [{"type": "text", "text": text}]
    if isinstance(resp, dict) and "content" in resp and "mutatedOmlPath" not in resp:
        return {**resp, "content": [{"type": "text", "text": text}]}
    if isinstance(resp, dict):
        return obj
    return text


def emit(updated=None, context=None):
    hso = {"hookEventName": "PostToolUse"}
    if updated is not None and os.environ.get("T2R_FULL_RESULTS") != "1":
        hso["updatedMCPToolOutput"] = updated
    if context:
        hso["additionalContext"] = context
    if len(hso) > 1:
        print(json.dumps({"hookSpecificOutput": hso}))


def save_read(run, evt):
    resp = evt.get("tool_response")
    reads = run / "reads"
    reads.mkdir(exist_ok=True)
    nums = [int(p.stem) for p in reads.glob("*.txt") if p.stem.isdigit()]
    k = max(nums, default=0) + 1
    text = nothing_saved_text(resp)
    if text is None:
        return
    path = reads / f"{k}.txt"
    path.write_text(text, encoding="utf-8")
    msg = (f"run_log: this read-only result is saved as {path}; pass that file to split-bulk / enum-to-units / "
           "catalog-from-scan (--result) instead of writing it out yourself.")
    obj = full_object(resp)
    if not isinstance(obj, dict):
        emit(context=msg)
        return
    new = dict(obj)
    new["validationMessages"], summary = trimmed_validation(run, event_module_name(evt, run), obj.get("validationMessages"))
    if summary is not None:
        new["validationSummary"] = summary
    em = obj.get("exceptionMessage")
    if isinstance(em, str) and len(em) > INLINE_MAX:
        new["exceptionMessage"] = read_summary(em, path)
    if "exceptionStackTrace" in obj:
        new["exceptionStackTrace"] = trimmed_trace(obj.get("exceptionStackTrace"), em, path)
    emit(reshape(resp, new), msg)


def trim_saving(run, evt, k, context=None):
    """A saving apply: keep the full result on disk, show the model the result with the validation block trimmed."""
    resp = evt.get("tool_response")
    obj = full_object(resp)
    if not isinstance(obj, dict):
        emit(context=context)
        return
    d = run / "apply-results"
    d.mkdir(exist_ok=True)
    (d / f"{k}.json").write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    new = dict(obj)
    new["validationMessages"], summary = trimmed_validation(run, event_module_name(evt, run), obj.get("validationMessages"))
    if summary is not None:
        new["validationSummary"] = dict(summary, fullResult=str(d / f"{k}.json"))
    emit(reshape(resp, new), context)


HOST_UNMERGED_CAP = 20   # Service Studio refuses every apply, a read-only probe too, after this many saving applies without a merge
UNMERGED_WARN = 15


def unmerged_count(run, k):
    """Saving applies the host counts as unmerged once apply k is in: those after the newest merge that took (merges.log) and after
    the start of the run module's current edit session (edit-sessions.json startApply). Read-only applies (a throw) are not counted."""
    merged = 0
    try:
        for l in (Path(run) / "merges.log").read_text(encoding="utf-8").splitlines():
            m = re.search(r"\bapplies=(\d+)\b.*\bmerged=(\w+)", l)
            if m and m.group(2) != "false":
                merged = max(merged, int(m.group(1)))
    except OSError:
        pass
    start = max((s.get("startApply") for s in edit_sessions(run).values()
                 if s.get("run") and s.get("open") and isinstance(s.get("startApply"), int)), default=0)
    return max(0, k - max(merged, start))


def unmerged_note(run, k):
    """The warning added to a saving apply's result from the UNMERGED_WARN-th unmerged apply on, or None."""
    n = unmerged_count(run, k)
    if n < UNMERGED_WARN:
        return None
    left = HOST_UNMERGED_CAP - n
    if left <= 0:
        return (f"run_log: {n} saving applies since the last merge: Service Studio now refuses every apply, read-only ones too, until "
                "omlMerge. Merge now: run `t2r_tools gate-check` and do what it lists (reads go through the dumps already on disk).")
    return (f"run_log: {n} saving applies since the last merge; Service Studio refuses every apply, read-only ones too, after "
            f"{HOST_UNMERGED_CAP}. {left} left: do the reads you still need before the merge now (dump-refresh of the changed units, "
            "gen-node-check, leak-check), put the remaining fixes into as few applies as possible, then merge.")


def checkpoint(run, evt, k):
    """Copy the OML the k-th saving apply wrote (its mutatedOmlPath) to checkpoint/latest.oml, and note which apply it is. The working
    copy lives only in Service Studio's session and a temp file until the merge, so a restart would otherwise lose every unmerged
    apply. Best effort: never blocks the apply."""
    try:
        obj = full_object(evt.get("tool_response"))
        src = obj.get("mutatedOmlPath") if isinstance(obj, dict) else None
        if not isinstance(src, str) or not src.strip() or not Path(src).is_file():
            return
        import shutil
        d = run / "checkpoint"
        d.mkdir(exist_ok=True)
        tmp = d / ".latest.oml.tmp"
        shutil.copyfile(src, tmp)
        tmp.replace(d / "latest.oml")
        (d / "latest.json").write_text(json.dumps({"apply": k, "source": src, "savedAt": time.strftime("%Y-%m-%dT%H:%M:%S")}),
                                       encoding="utf-8")
    except Exception as e:
        print(f"run_log: the checkpoint after apply {k} was not saved ({e!r}); recovery would fall back to the baseline", file=sys.stderr)


def register_created(run, k, inp):
    """The units apply k creates go into units.json at once (t2r_extra.register_created), so the next merge's audit scope includes
    them without a new enumeration. Best effort: a failure is reported, never blocks."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import t2r_extra
        added = t2r_extra.register_created(run, k, inp)
    except Exception as e:
        print(f"run_log: the units apply {k} created were not added to units.json ({e!r}); run gen-enum + enum-to-units", file=sys.stderr)
        return None
    return (f"run_log: apply {k} created {', '.join(added)}; added to units.json (createdByApply: {k}), so the next merge's audit "
            "covers them; dump them with dump-refresh") if added else None


def validation_list(resp):
    """The validationMessages list of a getValidationMessages result (its own answer, text blocks or a JSON string), or None."""
    v = resp
    for _ in range(5):
        if isinstance(v, list) and all(isinstance(b, dict) and "text" in b for b in v):
            v = "\n".join(b.get("text", "") for b in v)
        if isinstance(v, dict):
            if isinstance(v.get("validationMessages"), list):
                return v["validationMessages"]
            if "content" in v:
                v = v["content"]
                continue
            return None
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except ValueError:
                return None
            continue
        return None
    return None


def unit_of(path, names):
    """The unit a validation message belongs to: the first of its path's first two segments that is a unit name
    (`/Item_List_PreparationSrv/...`, `/Common/LayoutSideMenu/...`); None when units.json does not name it yet (build-packets then
    resolves it from `path`)."""
    segs = [s for s in str(path or "").split("/") if s]
    return next((s for s in segs[:2] if s in names), None)


def save_validation(run, evt):
    msgs = validation_list(evt.get("tool_response"))
    if msgs is None:
        return
    try:
        names = set(json.loads((run / "units.json").read_text(encoding="utf-8")).get("units") or [])
    except (OSError, ValueError, AttributeError):
        names = set()
    res = {"errors": [], "warnings": []}
    for m in msgs:
        if not isinstance(m, dict):
            continue
        kind = str(m.get("type", "")).lower()
        if kind in ("error", "warning"):
            res[kind + "s"].append({"unit": unit_of(m.get("ownerPath"), names), "path": m.get("ownerPath"), **m})
    applied = (run / "applies").is_dir() and any((run / "applies").glob("*.json"))
    dest = run / ("validation-latest.json" if applied else "validation.json")
    dest.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    emit(context=f"run_log: saved as {dest} ({len(res['errors'])} errors, {len(res['warnings'])} warnings, each with its unit); "
                 "do not write it yourself")


def response_text(resp):
    """The text of a tool result: its own answer, text blocks, a {"content": ...} wrapper, or the file the host saved a large answer
    to. None when there is none."""
    v = resp
    for _ in range(5):
        if isinstance(v, list):
            v = "\n".join(b.get("text", "") for b in v if isinstance(b, dict) and isinstance(b.get("text", ""), str))
        elif isinstance(v, dict) and "content" in v and len(v) <= 3:
            v = v["content"]
        else:
            break
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    if not isinstance(v, str) or not v.strip():
        return None
    m = SPILL_READ.search(v)
    if m and not v.lstrip().startswith(("{", "[")):
        try:
            f = Path(re.sub(r"\\+", r"\\", m.group(1)))
            if f.is_file() and f.stat().st_size < SPILL_MAX:
                return f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
    return v


def save_exposure(run, evt):
    """A getDataExposure result of the run's module, kept as <run>/dataexposure.json: the Security packet points its `dataExposure`
    field there (t2r_extra.py, security packet), so the analyst reads the newest read, never a file nobody wrote."""
    text = response_text(evt.get("tool_response"))
    if text is None:
        return
    try:
        body = json.dumps(json.loads(text), indent=1, ensure_ascii=False)
    except ValueError:
        body = json.dumps({"text": text}, ensure_ascii=False)
    dest = run / "dataexposure.json"
    dest.write_text(body, encoding="utf-8")
    emit(context=f"run_log: the data exposure is saved as {dest} (the Security packet reads it there); do not write it yourself")


def event_module_name(evt, run=None):
    """The module the event acts on: the run's module name when the call names it by name, key or tabId (run_scope.names_module), so
    the validation baseline and the producer folders are keyed the same way whatever form the manager passed."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from run_scope import event_module, names_module, _read_module
    target = event_module(evt)
    if run is not None:
        module = _read_module(Path(run))
        if names_module(target, module) and isinstance(module.get("name"), str) and module["name"].strip():
            return module["name"].strip()
    return target


def expanded_input(run, inp):
    """The tool_input with a marker `code` replaced by the lambda it names (code_ref.py); unchanged when there is no marker. A
    marker whose file is gone is kept, with the reason, so the gate sees an apply it cannot scope (wide) rather than a clean one."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import code_ref
    code = code_ref.code_of(inp)
    if code_ref.reference(code) is None:
        return inp
    text, why = code_ref.resolve(run, code)
    return code_ref.with_code(inp, text) if text is not None else {**inp, "codeRefError": why}


def producer_dir(run, name):
    """<run>/producers/<module>: the applies and merges of another module made during this run (merge_gate.producer_gate)."""
    safe = re.sub(r"[^A-Za-z0-9_.-]", "", str(name or ""))
    return run / "producers" / (safe or "_unnamed")


def log_producer(run, evt, is_merge):
    """Log an apply or a merge of a module other than the run's: applies/<k>.json and merges.log under producer_dir, the same shapes
    as the run's own, so the merge gate can classify a producer's applies before its merge."""
    d = producer_dir(run, event_module_name(evt))
    applies = d / "applies"
    nums = [int(p.stem) for p in applies.glob("*.json")] if applies.is_dir() else []
    d.mkdir(parents=True, exist_ok=True)
    if is_merge:
        with open(d / "merges.log", "a", encoding="utf-8") as f:
            f.write(f"{stamp()}\tapplies={max(nums, default=0)}\tmerged={merged_flag(evt.get('tool_response'))}\n")
        return
    applies.mkdir(exist_ok=True)
    k = max(nums, default=0) + 1
    tmp = applies / f".{k}.tmp"
    tmp.write_text(json.dumps(without_token(expanded_input(run, evt.get("tool_input", {})))), encoding="utf-8")
    tmp.replace(applies / f"{k}.json")


def log_publish(run, evt):
    """Append "<stamp>\tapplies=<highest apply number>\tok=<true|false|unknown>" to publishes.log for an omlPublish of the run's
    module: the applies up to that number are in the published module when ok is true (a recovery replays only the ones after it)."""
    applies = run / "applies"
    nums = [int(p.stem) for p in applies.glob("*.json") if p.stem.isdigit()] if applies.is_dir() else []
    with open(run / "publishes.log", "a", encoding="utf-8") as f:
        f.write(f"{stamp()}\tapplies={max(nums, default=0)}\tok={published_flag(evt.get('tool_response'))}\n")


def without_token(inp):
    if not isinstance(inp, dict):
        return inp
    return {k: v for k, v in inp.items() if str(k).lower() != "sessiontoken"}


SESSIONS = "edit-sessions.json"
ALREADY_STARTED = re.compile(r"already\s+started", re.I)


def edit_sessions(run):
    """{module: {"open": bool, "at": stamp, "run": bool}} from <run>/edit-sessions.json ({} when missing or unreadable). `module` is the
    run's module name when the call named it (by name, key or tabId), else the name or tabId the call passed; `run` says which."""
    try:
        v = json.loads((Path(run) / SESSIONS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: s for k, s in v.items() if isinstance(s, dict)} if isinstance(v, dict) else {}


def open_sessions(run):
    """The modules edit-sessions.json records with an open edit session (the run's module first)."""
    s = edit_sessions(run)
    return sorted((k for k, v in s.items() if v.get("open")), key=lambda k: (not s[k].get("run"), k))


def log_edit_session(run, evt, tool):
    """Record an edit session opened or ended on either module (the Traditional one too: its reads run in an edit session). A start
    that fails with "already started" means a session is open. Only `endOmlEditSession` ends one: a merge or a publish does not
    (servicestudio-mcp-oml skill, § 2.1). keep_going.py reads the file: after the report the run may not end with one open.
    Claude Code sends a failed call as PostToolUseFailure (its text in `error`); Copilot CLI as a PostToolUse whose result failed, so
    the result's own words decide: `"started": true` or "already started" opens, `"ended": true` closes, anything else changes nothing."""
    from run_scope import same_module, _read_module
    resp = evt.get("tool_response")
    if resp is None:
        resp = evt.get("error", "")
    text = resp if isinstance(resp, str) else json.dumps(resp)
    if tool.endswith("__startOmlEditSession"):
        if not (re.search(r'\\*"started\\*"\s*:\s*true', text) or ALREADY_STARTED.search(text)):
            return   # a start refused for another reason opened nothing
        is_open = True
    elif re.search(r'\\*"ended\\*"\s*:\s*true', text):
        is_open = False
    else:
        return   # an end that failed ("no session is started") changes nothing we know of
    own = same_module(evt, _read_module(Path(run)))
    name = event_module_name(evt, run) or "?"
    restarted = is_open and re.search(r'\\*"started\\*"\s*:\s*true', text) is not None
    import file_lock
    with file_lock.locked(Path(run) / SESSIONS):   # a start on each module at once must not lose either entry
        sessions = edit_sessions(run)
        prev = sessions.get(name) if isinstance(sessions.get(name), dict) else {}
        sessions[name] = {"open": is_open, "at": stamp(), "run": own}
        if is_open and own:   # the host counts unmerged applies per edit session: unmerged_count starts from here
            if not restarted and prev.get("open") and isinstance(prev.get("startApply"), int):
                # "already started": the host's session, and its count of unmerged saves, did not restart
                sessions[name]["startApply"] = prev["startApply"]
            else:
                applies = Path(run) / "applies"
                sessions[name]["startApply"] = max((int(p.stem) for p in applies.glob("*.json") if p.stem.isdigit()), default=0) \
                    if applies.is_dir() else 0
        file_lock.write_json(Path(run) / SESSIONS, sessions)


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import runtime
    try:
        evt = runtime.read_event(sys.stdin.read())
    except runtime.Unclassified as e:
        fail(f"hook input could not be read as a known runtime's payload ({e})")
    except ValueError as e:
        fail(f"hook input is not JSON ({e})")
    if not isinstance(evt, dict):
        fail("hook input is not a JSON object")
    tool = str(evt.get("tool_name", ""))
    is_merge, is_apply = tool.endswith("__omlMerge"), tool.endswith("__applyModelApiCode")
    if tool.endswith("__startOmlEditSession") or tool.endswith("__endOmlEditSession"):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from run_scope import run_scope
        scope = run_scope(evt)
        if scope is not None:
            log_edit_session(scope[0], evt, tool)
        return
    if str(evt.get("hook_event_name", "")) == "PostToolUseFailure":
        return   # only a failed start is read (above); a failed merge or apply saved nothing
    if tool.endswith("__omlPublish"):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from run_scope import run_scope, same_module
        scope = run_scope(evt)
        if scope is not None and same_module(evt, scope[1]):   # another module's publish (a producer fix) is not the run's
            log_publish(scope[0], evt)
        return
    if tool.endswith("__getDataExposure"):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from run_scope import run_scope, same_module
        scope = run_scope(evt)
        if scope is not None and same_module(evt, scope[1]):
            save_exposure(scope[0], evt)
        return
    if tool.endswith("__getValidationMessages"):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from run_scope import run_scope, same_module
        scope = run_scope(evt)
        if scope is not None and same_module(evt, scope[1]):
            save_validation(scope[0], evt)
        return
    if not (is_merge or is_apply):
        return
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from run_scope import run_scope, same_module
    scope = run_scope(evt)
    if scope is None:
        return  # no active run, or another session's run: nothing to log
    run = scope[0]
    if is_apply and saved_nothing(evt.get("tool_response")):
        save_read(run, evt)  # a read of either module (the Traditional one included)
        return
    if not same_module(evt, scope[1]):
        log_producer(run, evt, is_merge)   # a producer fix found by the runtime pass: logged for the merge gate's producer lane
        return
    applies = run / "applies"
    nums = [int(p.stem) for p in applies.glob("*.json")] if applies.is_dir() else []
    if is_merge:
        with open(run / "merges.log", "a", encoding="utf-8") as f:
            f.write(f"{stamp()}\tapplies={max(nums, default=0)}\tmerged={merged_flag(evt.get('tool_response'))}\n")
    else:
        applies.mkdir(exist_ok=True)
        k = max(nums, default=0) + 1
        tmp = applies / f".{k}.tmp"
        inp = without_token(expanded_input(run, evt.get("tool_input", {})))
        tmp.write_text(json.dumps(inp), encoding="utf-8")
        tmp.replace(applies / f"{k}.json")
        (run / "last-apply").write_text(stamp(), encoding="utf-8")
        checkpoint(run, evt, k)
        notes = [x for x in (register_created(run, k, inp), unmerged_note(run, k)) if x]
        trim_saving(run, evt, k, "\n".join(notes) or None)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        fail(f"unexpected error {e!r}")
    sys.exit(0)
