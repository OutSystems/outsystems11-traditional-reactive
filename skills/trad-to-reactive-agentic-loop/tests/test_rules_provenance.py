"""Tests for scripts/rules_provenance.py. Run: python -m unittest discover -s tests (from the skill folder). Needs git."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
import t2r_layout  # noqa: E402,F401  (tests/t2r_layout.py: scripts start from their compiled files)

HERE = Path(__file__).resolve().parent
TOOL = next(p for p in [HERE / "rules_provenance.py", HERE.parent / "scripts" / "rules_provenance.py"] if p.exists())


# Ignore the user's git config: a global commit.gpgsign, hooks path or editor would hang or alter the temp repos.
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}


def sh(*a, cwd=None):
    return subprocess.run(list(map(str, a)), cwd=cwd, capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=60)


class Provenance(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); root = Path(self.t.name)
        self.src = root / "rulebook"; (self.src / "topics").mkdir(parents=True)
        (self.src / "data-sensitivity.md").write_text("rule A\n"); (self.src / "topics" / "pagination.md").write_text("rule B\n")
        for c in (["init", "-q"], ["-c", "user.email=t@t", "-c", "user.name=t", "add", "."], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "v1"]):
            sh("git", *c, cwd=self.src)
        self.prov = root / "PROVENANCE.json"

    def tearDown(self):
        self.t.cleanup()

    def run_tool(self, *a):
        return sh(sys.executable, TOOL, *a, "--source", self.src, "--provenance", self.prov)

    def test_record_then_check_clean(self):
        r = self.run_tool("record"); self.assertEqual(r.returncode, 0, r.stderr)
        rec = json.loads(self.prov.read_text())
        self.assertEqual(len(rec["commit"]), 40)
        self.assertEqual(sorted(rec["files"]), ["data-sensitivity.md", "topics/pagination.md"])
        self.assertFalse(rec["uncommittedChanges"])
        self.assertEqual(self.run_tool("check").returncode, 0)

    def test_record_stores_no_local_path(self):
        self.run_tool("record")
        rec = json.loads(self.prov.read_text())
        self.assertEqual(rec["source"], "rulebook")  # no remote configured: the folder name, not the full path
        self.assertNotIn(self.t.name, self.prov.read_text())

    def test_upstream_change_is_detected(self):
        self.run_tool("record")
        (self.src / "topics" / "pagination.md").write_text("rule B, revised\n")
        r = self.run_tool("check")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(json.loads(r.stdout)["changedSinceCopy"], ["topics/pagination.md"])

    def test_crlf_checkout_is_not_drift(self):
        self.run_tool("record")
        (self.src / "data-sensitivity.md").write_bytes(b"rule A\r\n")
        self.assertEqual(self.run_tool("check").returncode, 0)

    def test_deleted_upstream_file_is_detected(self):
        self.run_tool("record"); (self.src / "data-sensitivity.md").unlink()
        self.assertEqual(self.run_tool("check").returncode, 1)

    def test_uncommitted_source_is_flagged(self):
        (self.src / "data-sensitivity.md").write_text("edited, not committed\n")
        self.run_tool("record")
        self.assertTrue(json.loads(self.prov.read_text())["uncommittedChanges"])

    def test_not_a_git_checkout_fails_loud(self):
        r = sh(sys.executable, TOOL, "record", "--source", Path(self.t.name), "--provenance", self.prov, "--files", "rulebook/data-sensitivity.md")
        self.assertEqual(r.returncode, 2)

    def test_check_without_record_fails_loud(self):
        self.assertEqual(self.run_tool("check").returncode, 2)

    def test_malformed_provenance_exits_2_not_1(self):
        # exit 1 means "upstream drifted"; a corrupt file must never read as drift
        for bad in ("{}", "[]", "not json", '{"commit": "x", "files": []}', '{"commit": "x", "files": {"a.md": 5}}'):
            self.prov.write_text(bad)
            r = self.run_tool("check")
            self.assertEqual(r.returncode, 2, f"{bad!r} -> {r.returncode}")
            self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=1)
