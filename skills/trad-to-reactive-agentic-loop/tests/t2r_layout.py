"""The run layout for test fixtures (scripts/run_paths.py): a project's run is <project>/t2r-runs/<folder>/run, its merge counter
<project>/t2r-runs/<folder>/state, and <project>/t2r-runs/current.json names the folder the hooks act on.

run_of(project) makes <folder> the current run (it writes current.json and creates the module folder, not run/ itself, so a test can
still check what happens with no run folder) and returns the run folder's path. state_of(project) is that run's state folder."""
import json, os, subprocess, sys
from pathlib import Path

# A test that starts one of the skill's scripts as `[python, <scripts>/<name>.py, ...]` runs it through runpy.run_module, as hook.py
# does in a real run: the compiled file in scripts/__pycache__ is reused instead of compiling the script on every start (t2r_tools.py
# alone took 60 ms of each of the suite's thousands of starts). Same argv, stdin, env, cwd and exit code; the script's folder is first
# on sys.path, as for a script. A copy of a script elsewhere (a test's temp folder) is started as it is.
SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"

# Many tests start node (drive.js) with HOME / USERPROFILE pointed at an empty folder, so the user's own settings never leak in. A Volta
# install finds its home from the user's profile and then fails ("Could not determine LocalAppData directory"): name it once here, from
# the real environment, so every child process inherits it.
if os.name == "nt" and not os.environ.get("VOLTA_HOME") and os.environ.get("LOCALAPPDATA"):
    _volta = Path(os.environ["LOCALAPPDATA"]) / "Volta"
    if _volta.is_dir():
        os.environ["VOLTA_HOME"] = str(_volta)
_LAUNCH = ("import runpy, sys; sys.path[0] = sys.argv[1]; m = sys.argv[2]; sys.argv = sys.argv[:1] + sys.argv[3:]; "
           "runpy.run_module(m, run_name='__main__', alter_sys=True)")


def _cached(args):
    if isinstance(args, (list, tuple)) and len(args) >= 2 and args[0] == sys.executable and str(args[1]).endswith(".py"):
        p = Path(str(args[1]))
        if p.parent.resolve() == SCRIPTS.resolve() and p.is_file():
            return [args[0], "-c", _LAUNCH, str(SCRIPTS), p.stem, *map(str, args[2:])]
    return args


if not getattr(subprocess, "_t2r_cached", False):
    _run, _popen_init = subprocess.run, subprocess.Popen.__init__
    subprocess.run = lambda args, *a, **k: _run(_cached(args), *a, **k)
    subprocess.Popen.__init__ = lambda self, args, *a, **k: _popen_init(self, _cached(args), *a, **k)
    subprocess._t2r_cached = True

# every lambda a generator prints in these tests must pass the restricted sandbox check (scripts/sandbox_check.py): emit() refuses
# one that does not, instead of the warning a run gets
os.environ.setdefault("T2R_SANDBOX_STRICT", "1")

FOLDER = "Test_00000000"


def module_folder(project, folder=FOLDER):
    return Path(project) / "t2r-runs" / folder


def run_of(project, folder=FOLDER, current=True):
    mf = module_folder(project, folder)
    mf.mkdir(parents=True, exist_ok=True)
    if current:
        (Path(project) / "t2r-runs" / "current.json").write_text(json.dumps({"folder": folder}), encoding="utf-8")
    return mf / "run"


def state_of(project, folder=FOLDER):
    return module_folder(project, folder) / "state"


def project_file(project):
    return Path(project) / "t2r-runs" / "project.json"
