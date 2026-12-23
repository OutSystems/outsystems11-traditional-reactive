#!/usr/bin/env python3
"""Where the runs live. Every script finds a run folder, its merge counter and the project's own files through this module.

<project>/t2r-runs/
  current.json                 {"folder": "<Traditional>_<key8>"}: the run the session works on. `run_control reset-run` writes it; the
                               hooks act on that run only (run_scope.py). Switching to another module's run rewrites this file and
                               moves nothing.
  session-token                the Service Studio MCP session token the manager used (session_token.py)
  project.json                 the project's domain the user typed (`t2r_tools app-url --domain`)
  failed-login.json            the runtime tester's failed sign-ins, one per app per day (drive.js)
  browser-profiles.json        the browser profiles a runtime pass used (drive.js); end-run and a new run delete them
  .gitignore                   keeps the session token, the browser-profile list and every module's state/ out of the customer's
                               repository (ensure_ignore: written when the token or a run is first written)
  <Traditional>_<key8>/        one folder per Reactive module: the name of the Traditional module it was converted from
                               (reset-run --traditional-name; else the Reactive name without its _Reactive suffix) and the first 8
                               characters of the Reactive module's key
    run/                       the run folder: change log, ledger, applies, returns, reports ...
    state/                     the merge counter and the gate's own logs, kept outside run/ so starting the run over does not
                               reset the module's lifetime cap by accident (only `reset-run --new-run`, which the user approves, clears it)
    archive/<UTC>/             earlier runs of the module, started over with `reset-run --new-run`
"""
import json, os, re
from datetime import datetime, timezone
from pathlib import Path

RUNS_DIR = "t2r-runs"
CURRENT = "current.json"
PROJECT_FILE = "project.json"
SESSION_TOKEN = "session-token"
FAILED_LOGIN = "failed-login.json"
BROWSER_PROFILES = "browser-profiles.json"
IGNORE = ("session-token", FAILED_LOGIN, BROWSER_PROFILES, "*/state/", "*.tmp")
RUN = "run"
STATE = "state"
ARCHIVE = "archive"
NO_RUN = "_none"        # the folder _current_or_none names when no run was started: it never exists
FOLDER_RE = re.compile(r"[\w.-]{1,120}")


PROJECT_VARS = ("T2R_PROJECT_DIR", "CLAUDE_PROJECT_DIR", "COPILOT_PROJECT_DIR")   # the skill's own name first, then each runtime's


def runtime_config():
    """The user's settings file (the hosts the runtime tester may drive, appBaseUrl, visual tolerances): ~/.t2r/runtime.json, the same
    whatever agent runs the skill, else ~/.claude/t2r-runtime.json, where it used to be. The first that exists; the new one when
    neither does (the path to name in a message)."""
    new, old = Path.home() / ".t2r" / "runtime.json", Path.home() / ".claude" / "t2r-runtime.json"
    return old if not new.is_file() and old.is_file() else new


def env_project():
    """The project folder an environment variable names: T2R_PROJECT_DIR (any runtime, and what the scripts set for the scripts they
    start), else the agent runtime's own variable. None when none is set."""
    return next((os.environ[k] for k in PROJECT_VARS if os.environ.get(k)), None)


def project_dir(evt=None):
    """The project folder: a project variable (env_project), else the hook event's cwd, else the current folder. A folder inside a
    skill (<project>/.claude/skills/<skill>/..., or ~/.claude/skills/...) is never the project: a command run from the skill's
    reference folder once made <skill>/reference/t2r-runs/ and lost the run. The folder that holds that .claude is used instead."""
    p = env_project()
    if p:
        return Path(p)
    p = Path((evt.get("cwd") if isinstance(evt, dict) else None) or os.getcwd())
    parts = p.parts
    for i in range(len(parts) - 1):
        if parts[i].lower() in (".claude", ".copilot") and parts[i + 1].lower() == "skills":
            return Path(*parts[:i]) if i else p
    return p


def runs_root(project):
    return Path(project) / RUNS_DIR


def _safe(s):
    return re.sub(r"[^\w.-]", "_", str(s or "")).strip("._") or "module"


def traditional_of(reactive_name):
    """The Traditional name a converted module's name stands for: <Traditional>_Reactive, also as Service Studio truncates it
    (_Reactiv, _Reacti). A name without that suffix is returned as it is."""
    n = str(reactive_name or "").strip()
    stripped = re.sub(r"_Reacti(?:ve?)?$", "", n, flags=re.I)
    return stripped or n


def folder_name(name, key):
    """<Traditional>_<key8>: the module's folder under t2r-runs/ (name: the Traditional module's name)."""
    return f"{_safe(name)[:80]}_{_safe(key)[:8]}"


def _read_json(p):
    try:
        v = json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return v if isinstance(v, dict) else {}


def current_folder(project):
    """The module folder current.json names, or None (no file, unreadable, or a name that is not a plain folder name)."""
    f = _read_json(runs_root(project) / CURRENT).get("folder")
    if isinstance(f, str) and FOLDER_RE.fullmatch(f) and f not in (".", ".."):
        return runs_root(project) / f
    return None


def current_run(project):
    """The run folder the session works on (<project>/t2r-runs/<folder>/run), or None when no run was started."""
    f = current_folder(project)
    return f / RUN if f is not None else None


def current_or_placeholder(project):
    """current_run, or a path under t2r-runs/ that never exists, for callers that test .is_dir()."""
    return current_run(project) or runs_root(project) / NO_RUN / RUN


def set_current(project, module_folder):
    root = runs_root(project)
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / (CURRENT + ".tmp")
    tmp.write_text(json.dumps({"folder": Path(module_folder).name}, indent=2), encoding="utf-8")
    tmp.replace(root / CURRENT)


def ensure_ignore(project):
    """Write <project>/t2r-runs/.gitignore, or add the lines it lacks, so a commit or a copy of the project made with git leaves the MCP
    session token and the gate's state behind (the folder also holds the documents meant for the customer). Never raises."""
    try:
        root = runs_root(project)
        root.mkdir(parents=True, exist_ok=True)
        f = root / ".gitignore"
        have = f.read_text(encoding="utf-8").splitlines() if f.is_file() else []
        missing = [l for l in IGNORE if l not in have]
        if not missing:
            return
        head = [] if have else ["# written by the trad-to-reactive skill: the MCP session token and the gate's own state are not for version control"]
        text = "\n".join(have + head + missing) + "\n"
        f.write_text(text, encoding="utf-8")
    except OSError:
        pass


def module_folder(run):
    return Path(run).parent


def state_dir(run):
    """The merge counter of a run: <module folder>/state."""
    return Path(run).parent / STATE


def archive_dir(run):
    return Path(run).parent / ARCHIVE


def project_of(run):
    """The project folder a run folder belongs to: the folder that holds t2r-runs/. A run folder outside that layout (one a test
    or a caller names with --run-dir) belongs to its own parent."""
    run = Path(run)
    for p in run.parents:
        if p.name.lower() == RUNS_DIR:
            return p.parent
    return run.parent


def all_runs(project):
    """Every module's run folder: <project>/t2r-runs/<folder>/run, in name order."""
    root = runs_root(project)
    if not root.is_dir():
        return []
    return sorted(d / RUN for d in root.iterdir() if d.is_dir() and (d / RUN).is_dir())


def all_archives(project):
    root = runs_root(project)
    if not root.is_dir():
        return []
    return sorted(a for d in root.iterdir() if (d / ARCHIVE).is_dir() for a in (d / ARCHIVE).iterdir() if a.is_dir())


def module_key(run):
    k = _read_json(Path(run) / "module.json").get("key")
    return k if isinstance(k, str) and k else None


def _names_key(name, key):
    """Whether a module folder's name was made for `key`: <Traditional>_<key8>, or <Traditional>_<key8>-<n> (folder_name, new_folder)."""
    k8 = _safe(key)[:8].lower()
    return re.fullmatch(r".*_" + re.escape(k8) + r"(?:-\d+)?", name.lower()) is not None


def find_folder(project, key, key_of=module_key):
    """The module folder of `key`, or None. In order: the folder whose run names the key (key_of, module.json by default); one whose
    archived run names it (its run/ was never started again); one whose name was made for the key and whose run/ names no module (a
    run folder deleted by hand: the module's state/, its merge counter, is still there)."""
    root = runs_root(project)
    if not key or not root.is_dir():
        return None
    dirs = sorted((d for d in root.iterdir() if d.is_dir()), key=lambda d: not _names_key(d.name, key))
    for d in dirs:
        if key_of(d / RUN) == key:
            return d
    for d in dirs:
        if (d / ARCHIVE).is_dir() and any(key_of(a) == key for a in (d / ARCHIVE).iterdir() if a.is_dir()):
            return d
    for d in dirs:
        if _names_key(d.name, key) and key_of(d / RUN) is None:
            return d
    return None


def new_folder(project, name, key):
    """A free folder for a module: <Traditional>_<key8>, or <Traditional>_<key8>-<n> when another key shares those 8 characters."""
    base = runs_root(project) / folder_name(name, key)
    dst, n = base, 2
    while dst.exists():
        dst = base.with_name(f"{base.name}-{n}"); n += 1
    return dst


def stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
