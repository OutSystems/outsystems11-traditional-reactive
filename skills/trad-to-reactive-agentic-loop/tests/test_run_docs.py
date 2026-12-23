"""Tests for run_docs.py: the eight documents in <run>/migration/, always written, from the run folder only.

Run from the skill folder:  python -m unittest discover -s tests
"""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of  # noqa: E402  (tests/t2r_layout.py)

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
TOOL = SCRIPTS / "t2r_tools.py"
sys.path.insert(0, str(SCRIPTS))
import run_docs  # noqa: E402

DOCS = ["HANDOFF.md", "decisions.md", "log.md", "parity-report.md", "plan.md", "screens.md", "security-review.md", "summary.md"]


def tool(proj, *args):
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(proj), "T2R_RUN_CONTROL": "1"}
    r = subprocess.run([sys.executable, str(TOOL), *map(str, args)], capture_output=True, text=True, env=env)
    try:
        return r.returncode, json.loads(r.stdout)
    except ValueError:
        return r.returncode, r.stdout


class Docs(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.addCleanup(self._t.cleanup)
        self.proj = Path(self._t.name)
        self.run_ = run_of(self.proj)
        self.run_.mkdir()
        (self.run_ / "module.json").write_text(json.dumps({"key": "k-1", "name": "App_Reactive", "active": True,
                                                           "startedAt": "2026-12-07T10:00:00+00:00"}))

    def log(self, *lines):
        with open(self.run_ / "changelog.md", "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    def doc(self, name):
        return (self.run_ / "migration" / name).read_text(encoding="utf-8")

    def write(self):
        r = run_docs.write_docs(self.run_)
        self.assertEqual(r["errors"], [])
        return r

    # --- always all eight
    def test_a_run_with_nothing_in_it_still_gets_all_eight_with_a_sentence_each(self):
        self.write()
        self.assertEqual(sorted(p.name for p in (self.run_ / "migration").iterdir()), DOCS)
        self.assertIn("Nothing to hand off: no decision in this run needs you.", self.doc("HANDOFF.md"))
        self.assertIn("No judgment call was logged in this run.", self.doc("decisions.md"))
        self.assertIn("No producer plan", self.doc("plan.md"))
        self.assertIn("Not tested: no runtime pass was checked", self.doc("parity-report.md"))
        self.assertIn("No change was made to the module in this run, so there is nothing to sign off.", self.doc("security-review.md"))
        self.assertIn("No screen was listed", self.doc("screens.md"))
        self.assertIn("| Merges |", self.doc("summary.md"))
        self.assertIn("Nothing logged yet", self.doc("log.md"))
        for d in DOCS:
            self.assertTrue(self.doc(d).startswith("# "), d)
            self.assertIn("do not edit", self.doc(d), d)

    def test_a_failing_document_is_still_written_with_the_error_and_the_others_are_complete(self):
        orig = run_docs.BUILDERS["plan.md"]
        run_docs.BUILDERS["plan.md"] = lambda ctx: 1 / 0
        try:
            r = run_docs.write_docs(self.run_)
        finally:
            run_docs.BUILDERS["plan.md"] = orig
        self.assertEqual(len(r["docs"]), 8)
        self.assertIn("could not be generated", self.doc("plan.md"))
        self.assertIn("ZeroDivisionError", r["errors"][0])

    # --- what each one reads
    def test_decisions_lists_every_judgment_call_and_only_real_plan_lines(self):
        self.log("target: as connected", "unattended: data mode own (default)", "contested: Unit_Srv - same in Traditional",
                 "fixed: Unit_Srv - the id", "plan: lesson about mapTo", "needs-user: Report - pick the default sort",
                 "user-accepted: vis:A - “the header can stay grey”")
        self.write()
        d = self.doc("decisions.md")
        for want in ("**Taken for you**: data mode own (default)", "**Finding contested**: Unit_Srv", "**Left to you**: Report",
                     "**Accepted by the user**: vis:A"):
            self.assertIn(want, d)
        self.assertNotIn("lesson about mapTo", d)
        self.assertNotIn("the id", d)
        self.assertIn("**Needs you**: Report - pick the default sort", self.doc("HANDOFF.md"))

    def test_a_changed_module_without_a_passing_final_audit_is_an_unresolved_risk_and_a_handoff(self):
        (self.run_ / "merges.log").write_text("2026-12-07T10:00:00Z\tapplies=1\tmerged=true\n")
        self.write()
        self.assertIn("UNRESOLVED SECURITY RISK", self.doc("security-review.md"))
        self.assertIn("**Security**: no passing end-of-run security check", self.doc("HANDOFF.md"))
        (self.run_ / "final-audit.json").write_text(json.dumps({"output": {"pass": True, "reasons": []}, "exitCode": 0}))
        self.write()
        self.assertIn("pass true, exit code 0", self.doc("security-review.md"))
        self.assertNotIn("**Security**", self.doc("HANDOFF.md"))

    def test_security_review_has_the_fixes_and_the_behaviour_removed(self):
        self.log("security-removed: Login - the password hash no longer reaches the browser - L3 data")
        for n, finds in ((1, [{"unit": "Login", "defect": "hash sent to the client", "severity": "security"},
                              {"unit": "Grid", "defect": "role gate missing", "severity": "security"}]),
                         (2, [{"unit": "Grid", "defect": "role gate missing", "severity": "security"}])):
            (self.run_ / f"security-{n}.json").write_text(json.dumps({"role": "security", "findings": finds}))
        self.write()
        s = self.doc("security-review.md")
        self.assertIn("Login - the password hash no longer reaches the browser", s)
        self.assertIn("Login: hash sent to the client", s.split("## Changes made for security")[1].split("##")[0])
        self.assertIn("Grid: role gate missing", s.split("## Still open")[1])

    def test_screens_say_what_changed_and_what_needs_you_and_group_the_quiet_ones(self):
        (self.run_ / "screens.json").write_text(json.dumps(["Orders", "Home", "About"]))
        (self.run_ / "report.json").write_text(json.dumps({
            "units": [{"kind": "Screen", "name": "Orders", "status": "attention", "summary": "Pagination added",
                       "changes": [{"type": "added", "title": "Pagination", "note": "lost in conversion"}]}],
            "attention": [{"sev": "high", "title": "Export untested", "unit": "Orders", "do": "try the export"}]}))
        self.log("fixed: Home - the menu link")
        self.write()
        s = self.doc("screens.md")
        self.assertIn("## Orders (attention)", s)
        self.assertIn("added: Pagination (lost in conversion)", s)
        self.assertIn("[high] Export untested: try the export", s)
        self.assertIn("## Home", s)
        self.assertIn("fixed: Home", s.replace("- Home - the menu link", "fixed: Home"))
        self.assertIn("## Unchanged screens", s)
        self.assertIn(": About.", s)

    def test_a_check_confirmed_by_screenshot_is_reported_as_working_not_as_work_for_the_user(self):
        (self.run_ / "screens.json").write_text(json.dumps(["Chart"]))
        (self.run_ / "runtime").mkdir()
        (self.run_ / "runtime" / "pass-1.json").write_text(json.dumps({"verdict": "fail", "screens": [
            {"name": "Chart", "passed": ["screen:Chart"], "failed": ["screen:Chart:pie", "screen:Chart:sort"]}]}))
        self.log("check-bug: screen:Chart:pie \u2014 /s/pie.png: the pie shows 3 slices, as in Traditional")
        self.write()
        self.assertIn("**Confirmed by screenshot (the check was wrong)**: screen:Chart:pie", self.doc("decisions.md"))
        self.assertNotIn("screen:Chart:pie", self.doc("HANDOFF.md"))
        s = self.doc("screens.md")
        self.assertIn("Confirmed by screenshot", s)
        needs = s.split("What needs you:")[1]
        self.assertIn("1 behaviour(s) failed in the last pass: screen:Chart:sort", needs)   # the confirmed one is not left to the user
        self.assertNotIn("screen:Chart:pie", needs)
        # a later pass judged it a real defect: the old confirmation no longer hides the failure
        (self.run_ / "runtime-check.json").write_text(json.dumps({"latestVerdicts": {"screen:Chart:pie": "defect"}}))
        self.write()
        s = self.doc("screens.md")
        self.assertNotIn("Confirmed by screenshot", s)
        self.assertIn("screen:Chart:pie", s.split("What needs you:")[1])

    def test_plan_lists_the_order_the_reasons_of_every_run_of_the_plan_and_the_contracts(self):
        line = "plan: convert B, A (requested: A; decided: \"until it is done\")"
        b = run_of(self.proj, "B_Reactive_kb", current=False); b.mkdir()
        (b / "module.json").write_text(json.dumps({"key": "kb", "name": "B_Reactive"}))
        (b / "changelog.md").write_text(f"B_Reactive kb\n{line}\nunattended: cycle broken at B - fewer elements used\nplan-done: B = B_Reactive\n")
        self.log("App_Reactive k-1", f"{line}; done: B", "plan-done: A = App_Reactive", "dependency: B_Reactive.Card added")
        (self.run_ / "missing-refs.json").write_text(json.dumps({"waitingForPlan": [{"producer": "C", "elements": ["Menu"], "standIns": ["Menu_Stub"]}]}))
        self.write()
        p = self.doc("plan.md")
        self.assertIn("1. B: published as B_Reactive (key kb)", p)
        self.assertIn("2. A: published as App_Reactive (key k-1)", p)
        self.assertIn("B_Reactive: cycle broken at B - fewer elements used", p)
        self.assertIn("C: waits for the plan; elements Menu; stand-ins Menu_Stub", p)
        self.assertIn("added: B_Reactive.Card added", p)
        self.assertIn("**Waits for C**", self.doc("HANDOFF.md"))

    def test_parity_report_shows_each_pass_per_screen_for_both_apps(self):
        (self.run_ / "runtime-target.json").write_text(json.dumps({"url": "https://dev.example.com/App_Reactive/",
                                                                     "traditionalUrl": "https://dev.example.com/App/"}))
        out = Path(self._t.name) / "pass-1"; (out / "visual").mkdir(parents=True)
        (out / "visual" / "visual-diff.json").write_text(json.dumps({"screens": [
            {"name": "Orders", "captures": [{"viewport": "1280x800", "state": "idle", "flags": [{"kind": "layout"}, {"kind": "missing"}]},
                                            {"viewport": "390x844", "state": "idle", "error": "timeout"}]}]}))
        res = {"behaviors": [{"name": "login", "pass": True}, {"name": "screen:Orders opens", "pass": True},
                             {"name": "screen:Orders export", "pass": False}, {"name": "screen:Home opens", "skipped": True, "reason": "x"}],
               "consoleErrors": ["e1"]}
        covers = lambda n, s: n.startswith(f"screen:{s}")
        run_docs.save_runtime_pass(self.run_, out / "results.json", res, {"verdict": "fail", "resultsSha256": "s1", "notes": ["a note"]},
                                   ["Orders", "Home"], covers)
        run_docs.save_runtime_pass(self.run_, out / "results.json", res, {"verdict": "fail", "resultsSha256": "s1"}, ["Orders", "Home"], covers)
        self.assertEqual([p.name for p in (self.run_ / "runtime").iterdir()], ["pass-1.json"])   # the same results.json is one pass
        self.write()
        p = self.doc("parity-report.md")
        self.assertIn("Reactive app: https://dev.example.com/App_Reactive/", p)
        self.assertIn("## Pass 1", p)
        self.assertIn("| Orders | 1 | 1 (screen:Orders export) | 0 |", p)
        self.assertIn("| Home | 0 | 0 | 1 |", p)
        self.assertIn("| Orders | 2 | layout 1, missing 1 | 1 |", p)
        self.assertIn("Console errors: 1.", p)
        s = self.doc("screens.md")
        self.assertIn("runtime: 1 behaviour(s) failed in the last pass: screen:Orders export", s)
        self.assertIn("2 visual difference(s)", s)

    def test_log_and_summary_read_the_hook_logs(self):
        rows = [{"t": 100.0, "tool": "Bash", "agent": "manager", "t2r": ["reset-run"]},
                {"t": 200.0, "tool": "mcp__s__applyModelApiCode", "agent": "manager"},
                {"t": 300.0, "tool": "mcp__s__omlMerge", "agent": "manager"},
                {"t": 310.0, "tool": "mcp__s__omlMerge", "agent": "manager"},
                {"t": 400.0, "tool": "Agent", "agent": "manager", "in": {"subagent_type": "t2r-security-analyst"}},
                {"t": 410.0, "tool": "Read", "agent": "t2r-security-analyst"}]
        (self.run_ / "decision-log.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        (self.run_ / "milestones.jsonl").write_text(json.dumps({"t": 315.0, "text": "metrics: To first merge (merged) took 3m"}) + "\n")
        (self.run_ / "ledger.json").write_text(json.dumps({"history": [["a", "b"], ["a"]], "entryTimes": [320.0, 500.0]}))
        (self.run_ / "merges.log").write_text("t\tapplies=1\tmerged=true\nt\tapplies=2\tmerged=false\n")
        (self.run_ / "publishes.log").write_text("t\tapplies=1\tok=true\n")
        self.write()
        log = self.doc("log.md")
        order = [log.index(x) for x in ("reset-run", "omlMerge (x2)", "metrics: To first merge", "ledger after merge 1: 2 open",
                                        "analysts launched: t2r-security-analyst 1", "ledger after merge 2: 1 open")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("applyModelApiCode", log)
        self.assertIn("Open defect keys after each merge: 2 -> 1.", log)
        s = self.doc("summary.md")
        self.assertIn("| Merge calls | 2 (1 merged) |", s)
        self.assertIn("| Publishes | 1 (1 succeeded) |", s)
        self.assertIn("| Open defect keys | a |", s)

    # --- who writes them
    def test_reset_run_end_run_and_write_docs_write_them(self):
        proj = Path(self._t.name) / "p2"; proj.mkdir()
        c, _ = tool(proj, "reset-run", "--module-key", "k-2", "--module-name", "Two")
        self.assertEqual(c, 0)
        run = proj / "t2r-runs" / "Two_k-2" / "run"
        self.assertEqual(sorted(p.name for p in (run / "migration").iterdir()), DOCS)
        (run / "migration" / "HANDOFF.md").unlink()
        c, _ = tool(proj, "end-run")                     # refused (no report): the documents are written all the same
        self.assertEqual(c, 2)
        self.assertTrue((run / "migration" / "HANDOFF.md").is_file())
        (run / "migration" / "log.md").unlink()
        c, body = tool(proj, "write-docs")
        self.assertEqual((c, len(body["docs"])), (0, 8))
        self.assertTrue((run / "migration" / "log.md").is_file())

    def test_render_report_writes_them_and_fills_the_decisions_from_the_change_log(self):
        fix = HERE / "fixtures" / "report"
        for f in fix.iterdir():
            (self.run_ / f.name).write_bytes(f.read_bytes())
        rep = json.loads((self.run_ / "report.json").read_text(encoding="utf-8"))
        rep.pop("decisions", None)
        (self.run_ / "report.json").write_text(json.dumps(rep), encoding="utf-8")
        self.log("unattended: runtime data mode own (default)", "unattended: the order of fixes by dependency")
        c, body = tool(self.proj, "render-report", "--run-dir", self.run_)
        self.assertEqual(c, 0, body)
        md = (self.run_ / "report.md").read_text(encoding="utf-8")
        sec = md.split("## Decisions taken for you")[1]
        self.assertIn("runtime data mode own (default)", sec)
        self.assertIn("the order of fixes by dependency", sec)
        self.assertEqual(sorted(p.name for p in (self.run_ / "migration").iterdir()), DOCS)

    def test_the_file_guard_keeps_the_manager_off_the_documents(self):
        import file_guard
        for p in ("/w/t2r-runs/A_1/run/migration/HANDOFF.md", "/w/t2r-runs/A_1/run/runtime/pass-1.json", "/w/t2r-runs/A_1/run/milestones.jsonl"):
            self.assertEqual(file_guard.protected_path(p), "run", p)
        self.assertIsNotNone(file_guard.bash_reason("echo x > t2r-runs/A_1/run/migration/summary.md"))
        self.assertIsNone(file_guard.bash_reason("cat t2r-runs/A_1/run/migration/summary.md"))


if __name__ == "__main__":
    unittest.main()
