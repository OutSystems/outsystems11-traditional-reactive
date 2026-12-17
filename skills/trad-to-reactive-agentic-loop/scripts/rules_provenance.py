#!/usr/bin/env python3
"""Records which upstream rulebook commit reference/rules/ was last hand-merged against, and detects upstream drift.

  record --source <rulebook checkout>   run right after a hand-merge: writes reference/rules/PROVENANCE.json with the
                                        source commit, its date, and a sha256 of every source file named
  check  --source <rulebook checkout>   exit 0 if no source file changed since, 1 if some did (listed),
                                        2 on any error (missing or malformed PROVENANCE.json, git failure)

Run it as `bash scripts/hook.sh rules_provenance <record|check> --source <checkout>` or `python scripts/rules_provenance.py ...`.
Needs git on PATH.

The rule files here are rewritten for the Model API and carry local security rules, so they are not compared with the
source: the source files are hashed when you record and compared with the source later. Hashes are taken after
normalising CRLF to LF, so a checkout with core.autocrlf does not report false drift. PROVENANCE.json stores the
source's git remote URL (or the folder name), never a local path.
"""
import argparse, datetime, hashlib, json, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROV = HERE.parent / "reference" / "rules" / "PROVENANCE.json"


def die(msg):
    print(json.dumps({"error": msg}), file=sys.stderr); sys.exit(2)


def git(src, *args, check=True):
    try:
        r = subprocess.run(["git", "-C", str(src), *args], capture_output=True, text=True)
    except OSError as e:
        die(f"cannot run git: {e}")
    if r.returncode != 0:
        if not check:
            return ""
        die(f"git {' '.join(args)} failed in {src}: {r.stderr.strip()}")
    return r.stdout.strip()


def digest(p):
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def hashes(src, files):
    out = {}
    for f in files:
        p = Path(src) / f
        if not p.is_file():
            die(f"{p} is missing from the source")
        out[f] = digest(p)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["record", "check"]); ap.add_argument("--source", required=True)
    ap.add_argument("--files", help="comma-separated paths relative to --source (record only; default: every *.md under it)")
    ap.add_argument("--provenance", default=str(PROV))
    a = ap.parse_args(argv)
    src, prov = Path(a.source), Path(a.provenance)
    if a.cmd == "record":
        files = [f.strip() for f in a.files.split(",")] if a.files else sorted(p.relative_to(src).as_posix() for p in src.rglob("*.md"))
        if not files:
            die(f"no files under {src}")
        dirty = git(src, "status", "--porcelain", "--", *files)
        origin = git(src, "config", "--get", "remote.origin.url", check=False) or src.resolve().name
        rec = {"source": origin, "commit": git(src, "rev-parse", "HEAD"), "commitDate": git(src, "log", "-1", "--format=%cI"),
               "uncommittedChanges": bool(dirty), "copiedAt": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
               "files": hashes(src, files)}
        tmp = prov.with_suffix(".tmp"); tmp.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8"); tmp.replace(prov)
        print(json.dumps({**{k: rec[k] for k in ("commit", "commitDate", "uncommittedChanges")}, "files": len(files)}))
        return 0
    try:
        rec = json.loads(prov.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        die(f"cannot read {prov}: {e}")
    if (not isinstance(rec, dict) or "commit" not in rec or not isinstance(rec.get("files"), dict)
            or not all(isinstance(v, str) for v in rec["files"].values())):
        die(f"{prov} is not a PROVENANCE.json (needs commit and a files object of hashes)")
    now = {}
    for f in rec["files"]:
        p = src / f
        now[f] = digest(p) if p.is_file() else None
    changed = sorted(f for f, h in rec["files"].items() if now[f] != h)
    print(json.dumps({"copiedFrom": rec["commit"], "sourceHead": git(src, "rev-parse", "HEAD"), "changedSinceCopy": changed}, indent=2))
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
