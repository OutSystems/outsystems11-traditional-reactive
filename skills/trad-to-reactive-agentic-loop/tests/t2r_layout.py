"""The run layout for test fixtures (scripts/run_paths.py): a project's run is <project>/t2r-runs/<folder>/run, its merge counter
<project>/t2r-runs/<folder>/state, and <project>/t2r-runs/current.json names the folder the hooks act on.

run_of(project) makes <folder> the current run (it writes current.json and creates the module folder, not run/ itself, so a test can
still check what happens with no run folder) and returns the run folder's path. state_of(project) is that run's state folder."""
import json
from pathlib import Path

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
