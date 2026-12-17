#!/usr/bin/env python3
"""A generated lambda passed by reference instead of pasted.

The gen-* commands of t2r_tools write each lambda to <run>/gen/<n>-<command>.cs and print one line, the marker
`//@t2r:file=<that path>`, for the applyModelApiCode `code` argument. The apply guard (PreToolUse) puts the file's text in its
place through `updatedInput` before the call runs, so the manager never prints a 20 K-character lambda into its context and never
types it again. run_log (PostToolUse) records the expanded lambda in applies/<n>.json, whatever input the host hands it, so the
merge gate classifies the code that ran, never the marker.

Verified live (Claude Code with the Service Studio MCP, 2026-10-30): a call whose code was only the marker ran the file's lambda, with
no permissionDecision in the hook's answer, so the user's permission settings still decide.

Only a .cs file directly inside the run's gen/ folder can be named. A host that ignores `updatedInput` sends the marker itself:
the host then fails to compile it (a comment is not a lambda), nothing is saved, and the manager pastes the lambda instead
(`--print`).
"""
import json, re
from pathlib import Path

MARKER = "//@t2r:file="
_RX = re.compile(r"^\s*//@t2r:file=(?P<path>[^\r\n]+?)\s*$")


def gen_dir(run):
    return Path(run) / "gen"


def write(run, name, code):
    """Save a generated lambda as gen/<n>-<name>.cs and return its path."""
    d = gen_dir(run)
    d.mkdir(parents=True, exist_ok=True)
    nums = [int(p.name.split("-", 1)[0]) for p in d.glob("*.cs") if p.name.split("-", 1)[0].isdigit()]
    p = d / f"{max(nums, default=0) + 1}-{re.sub(r'[^A-Za-z0-9_-]', '-', name)}.cs"
    p.write_text(code, encoding="utf-8")
    return p


def reference(code):
    """The path a marker names, or None when `code` is not a marker."""
    m = _RX.match(code) if isinstance(code, str) else None
    return m.group("path").strip() if m else None


def resolve(run, code):
    """(code, None) when `code` is not a marker; (the file's text, None) for a marker that names a gen/ file; (None, why) otherwise."""
    ref = reference(code)
    if ref is None:
        return code, None
    base = gen_dir(run)
    p = Path(ref) if Path(ref).is_absolute() else base / ref
    try:
        rp, rb = p.resolve(), base.resolve()
    except OSError as e:
        return None, f"the marker's path {ref!r} cannot be resolved ({e})"
    if rp.parent != rb or rp.suffix != ".cs":
        return None, f"the marker names {ref!r}; it may only name a .cs file that t2r_tools wrote in {base}"
    try:
        text = rp.read_text(encoding="utf-8")
    except OSError as e:
        return None, f"cannot read {rp} ({e})"
    if reference(text) is not None or not text.strip():
        return None, f"{rp} holds no lambda"
    return text, None


def code_of(inp):
    """The `code` argument of an applyModelApiCode tool_input (flat, or nested under `input` as an object or a JSON string)."""
    if not isinstance(inp, dict):
        return None
    v = inp.get("input", inp)
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return None
    return v.get("code") if isinstance(v, dict) else None


def with_code(inp, code):
    """A copy of the tool_input with `code` replaced, in the same shape it came in."""
    if "input" in inp and isinstance(inp["input"], dict):
        return {**inp, "input": {**inp["input"], "code": code}}
    if "input" in inp and isinstance(inp["input"], str):
        try:
            v = json.loads(inp["input"])
        except ValueError:
            v = None
        if isinstance(v, dict):
            return {**inp, "input": json.dumps({**v, "code": code})}
    return {**inp, "code": code}
