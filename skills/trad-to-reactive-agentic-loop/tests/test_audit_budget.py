"""Tests for the checks that keep the Security audits few and narrow: no apply while an audit runs, no module-wide audit,
a targeted audit that pulls neighbours only for units whose surface changed, a final audit that skips what a later audit already
read, `reset-run --resume` keeping a final audit nothing outdated, check-runtime using the tester return of its own pass, the
runtime pass's sensitive keys reaching final-audit, and a resumed runtime tester's hand-backs all being saved.

Run from the skill folder:  python -m unittest discover -s tests
Every case runs the real scripts (as subprocesses or imported) against a throw-away project folder.
"""
import json, os, sys, tempfile, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SCRIPTS))
from test_run_rules import GUARD, Project, apply_evt, py, tool  # noqa: E402
from test_merge_gate import GateCase, APPLY, w  # noqa: E402
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)

SAVED = {"exceptionMessage": "", "mutatedOmlPath": "C:/tmp/abc-out.oml", "validationMessages": []}

SEC = "t2r-security-analyst"
MECH = {"tool": "Read", "in": {"file_path": "C:\\s\\reference\\model-api-mechanics.md"}}
WRITE = 'eSpace => { eSpace.Screens.Named("Login").Title = "t"; }'
READ = 'eSpace => { var n = eSpace.Screens.Named("Login").Name; throw new Exception(n); }'


def agent_evt(prompt, typ=SEC):
    return {"hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_input": {"subagent_type": typ, "prompt": prompt}}


class AuditRunning(Project):
    def setUp(self):
        super().setUp()
        (self.run_ / "returns").mkdir()
        self.log_rows(MECH)

    def launch(self, aid, phase="merge", typ=SEC, age=0):
        p = self.run_ / "returns" / f"launch-{aid}.json"
        p.write_text(json.dumps({"agentId": aid, "subagent_type": typ, "phase": phase, "promptSha256": "x", "shard": None}))
        if age:
            os.utime(p, (time.time() - age, time.time() - age))

    def apply(self, code):
        return py(GUARD, self.root, apply_evt(code))

    def test_an_apply_waits_for_a_running_audit(self):
        self.launch("a1")
        rc, _, err = self.apply(WRITE)
        self.assertEqual(rc, 2)
        self.assertIn("still running", err)
        self.assertIn("a1", err)

    def test_a_css_only_lambda_is_not_held_back_and_a_mixed_one_is(self):
        self.launch("a1")
        css = 'eSpace => { eSpace.Themes.Named("T").StyleSheet += ".a { color: red; }"; }'
        self.assertEqual(self.apply(css)[0], 0)
        self.assertEqual(self.apply(css[:-1] + ' eSpace.Screens.Named("Login").Title = "t"; }')[0], 2)

    def test_a_read_only_lambda_is_not_held_back(self):
        self.launch("a1")
        self.assertEqual(self.apply(READ)[0], 0)

    def test_the_apply_goes_ahead_once_the_audit_has_returned(self):
        self.launch("a1")
        (self.run_ / "returns" / f"{SEC}-a1.json").write_text("{}")
        self.assertEqual(self.apply(WRITE)[0], 0)

    def test_the_final_audit_holds_applies_back_too(self):
        self.launch("a1", phase="final")
        self.assertEqual(self.apply(WRITE)[0], 2)

    def test_a_precheck_and_other_agent_types_do_not(self):
        self.launch("p1", phase="precheck")
        self.launch("l1", typ="t2r-logic-analyst")
        self.assertEqual(self.apply(WRITE)[0], 0)

    def test_a_launch_with_no_return_after_ninety_minutes_is_lost_not_running(self):
        self.launch("a1", age=91 * 60)
        self.assertEqual(self.apply(WRITE)[0], 0)


class FinalScope(GateCase):
    """changed-units --since-whole: what the end-of-run audit still has to read."""

    def setUp(self):
        super().setUp()
        self.fresh_state(units=("Header", "Login", "Menu"))
        self.verdict(1, auditedUnits=["Header", "Login", "Menu"], findings=[])          # an audit of the module
        for name in ("Login", "Menu"):
            time.sleep(0.05)
            self.post(APPLY, {"eSpaceName": "S", "code": f'eSpace => {{ eSpace.Screens.Named("{name}").AddRole(r); }}'}, SAVED)
        time.sleep(0.05)

    def final(self):
        c, body, err = tool(self.root, "changed-units", "--since-whole")
        self.assertEqual(c, 0, (body, err))
        return body

    def test_every_changed_unit_is_read_when_no_audit_followed_the_changes(self):
        b = self.final()
        self.assertEqual(b["units"], ["Login", "Menu"])
        self.assertEqual(b["alreadyAudited"], [])

    def test_a_unit_a_later_clean_audit_covered_is_not_read_again(self):
        self.verdict(2, auditedUnits=["Login"], findings=[])
        b = self.final()
        self.assertEqual(b["units"], ["Menu"])
        self.assertEqual(b["alreadyAudited"], ["Login"])

    def test_a_later_audit_with_a_blocking_finding_on_the_unit_does_not_count(self):
        self.verdict(2, auditedUnits=["Login", "Menu"], findings=[{"unit": "Login", "severity": "security", "defect": "x"}])
        b = self.final()
        self.assertEqual(b["units"], ["Login"])
        self.assertEqual(b["alreadyAudited"], ["Menu"])

    def test_nothing_is_left_when_later_audits_covered_everything(self):
        self.verdict(2, auditedUnits=["Login", "Menu"], findings=[])
        b = self.final()
        self.assertEqual((b["units"], b["reviewApplies"]), ([], []))


class UnionCoverage(GateCase):
    """The gate takes a changed unit as audited when any hook-saved return newer than its last change covers it clean: no closing audit
    over everything changed since the last merge."""
    HEADER = {"eSpaceName": "S", "code": 'eSpace => { eSpace.Screens.Named("Header").Title = "h"; }'}
    LOGIN_EDIT = {"eSpaceName": "S", "code": 'eSpace => { eSpace.Screens.Named("Login").Title = "t"; }'}

    def prev(self, n, k, **over):
        w(self.run_ / f"security-{n}.prev{k}.json", {**{"role": "security", "capturedBy": "hook", "findings": []}, **over})

    def test_two_small_audits_cover_two_changes_with_no_closing_audit(self):
        self.at_merge(2)
        time.sleep(0.05)
        self.post(APPLY, self.LOGIN_EDIT)
        time.sleep(0.05)
        self.prev(2, 1, auditedUnits=["Login"])                       # the audit of the first fix
        time.sleep(0.05)
        self.post(APPLY, self.HEADER)
        time.sleep(0.05)
        self.verdict(2, auditedUnits=["Header"], findings=[])         # the newest return covers only the second
        self.allow("Login was audited after its last change, Header by the newest return")

    def test_a_unit_changed_after_its_audit_is_not_covered(self):
        self.at_merge(2)
        time.sleep(0.05)
        self.prev(2, 1, auditedUnits=["Login"])
        time.sleep(0.05)
        self.post(APPLY, self.LOGIN_EDIT)                             # changed after the audit that read it
        time.sleep(0.05)
        self.post(APPLY, self.HEADER)
        time.sleep(0.05)
        self.verdict(2, auditedUnits=["Header"], findings=[])
        self.deny("Login changed after the audit that covered it", "Login")

    def test_a_covering_return_with_a_security_finding_on_the_unit_does_not_count(self):
        self.at_merge(2)
        time.sleep(0.05)
        self.post(APPLY, self.LOGIN_EDIT)
        time.sleep(0.05)
        self.prev(2, 1, auditedUnits=["Login"], findings=[{"unit": "Login", "severity": "security", "defect": "x"}])
        time.sleep(0.05)
        self.post(APPLY, self.HEADER)
        time.sleep(0.05)
        self.verdict(2, auditedUnits=["Header"], findings=[])
        self.deny("the only audit of Login found a security problem in it", "Login")


class Neighbours(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import t2r_extra
        cls.x = t2r_extra

    def dump(self, d, name, text):
        p = Path(d) / f"{name}.txt"
        p.write_text(text, encoding="utf-8")
        return {"kind": "server", "path": str(p)}

    HEAD = "### {n}\nfolder= public=False function=False\nIN A:Text\nOUT B:Text\n"

    def test_a_change_to_a_local_variable_or_the_layout_keeps_the_surface(self):
        with tempfile.TemporaryDirectory() as d:
            a = self.dump(d, "A", self.HEAD.format(n="A") + "N0 ASSIGN[] Tmp = 1 ->1\nN1 CALL_SERVER C action=C args=X=A ->2\nN2 End\n")
            # the same header and the same call (node ids, arrows and the order ignored), another value for a local variable
            a2 = self.dump(d, "A2", self.HEAD.format(n="A") + "N9 CALL_SERVER C action=C args=X=A ->5\nN0 ASSIGN[x] Tmp = 99 ->7\nN5 End\nN6 Start ->0\n")
            self.assertEqual(self.x.surface_of(a["path"]), self.x.surface_of(a2["path"]))

    def test_a_change_to_what_a_unit_returns_or_checks_changes_the_surface(self):
        with tempfile.TemporaryDirectory() as d:
            base = self.HEAD.format(n="A") + "N0 ASSIGN[] B = 1 ->1\nN1 IF[] A = \"\" T->2 F->3\nN2 End\n"
            s0 = self.x.surface_of(self.dump(d, "S0", base)["path"])
            for label, text in {"an output is assigned another value": base.replace("B = 1", "B = 2"),
                                "an output is assigned to": base + "N7 ASSIGN[] B.Password = \"\" ->2\n",
                                "an input is assigned to": base + "N7 ASSIGN[] A = \"x\" ->2\n",
                                "a condition changes": base.replace("A = \"\"", "A <> \"\""),
                                "a gate is raised": base + "N8 RAISE NotAllowed msg=\"no\"\n",
                                "an aggregate changes": base + "N9 AGGREGATE G src=User filters=Id = A\n"}.items():
                with self.subTest(label):
                    self.assertNotEqual(s0, self.x.surface_of(self.dump(d, "S1", text)["path"]))

    def test_a_screen_widget_change_keeps_the_surface_but_a_block_use_does_not(self):
        with tempfile.TemporaryDirectory() as d:
            head = "### S\nflow=F public=False\nROLES anonymous=False roles=R\nSCREEN_ACTION Go\n  N0 Start ->1\n  N1 End\nWIDGETS\n"
            s0 = self.x.surface_of(self.dump(d, "W0", head + "Container Box width=10\n")["path"])
            self.assertEqual(s0, self.x.surface_of(self.dump(d, "W1", head + "Container Box width=99\n")["path"]))
            self.assertNotEqual(s0, self.x.surface_of(self.dump(d, "W2", head + "Container Box width=10\nBlock src=Menu\n")["path"]))

    def test_a_new_parameter_role_or_call_argument_changes_it(self):
        with tempfile.TemporaryDirectory() as d:
            base = self.HEAD.format(n="A") + "N1 CALL_SERVER C action=C args=X=A ->2\n"
            s0 = self.x.surface_of(self.dump(d, "S0", base)["path"])
            self.assertNotEqual(s0, self.x.surface_of(self.dump(d, "S1", base.replace("IN A:Text", "IN A:Text\nIN Z:Text"))["path"]))
            self.assertNotEqual(s0, self.x.surface_of(self.dump(d, "S2", base.replace("public=False", "public=True"))["path"]))
            self.assertNotEqual(s0, self.x.surface_of(self.dump(d, "S3", base.replace("args=X=A", "args=X=B"))["path"]))
            self.assertNotEqual(s0, self.x.surface_of(self.dump(d, "S4", base + "N2 CALL_SERVER D action=D args= ->3\n")["path"]))

    def test_one_hop_adds_neighbours_only_of_moved_units(self):
        with tempfile.TemporaryDirectory() as d:
            paths = {"A": self.dump(d, "A", "### A\nN0 CALL_SERVER B action=B args= ->1\n"),
                     "B": self.dump(d, "B", "### B\nN0 End\n"),
                     "C": self.dump(d, "C", "### C\nN0 CALL_SERVER A action=A args= ->1\n"),
                     "D": self.dump(d, "D", "### D\nN0 End\n")}
            units = ["A", "B", "C", "D"]
            self.assertEqual(self.x.one_hop(["A"], units, paths), ["A", "B", "C"])                 # the old behaviour: callers and callees
            self.assertEqual(self.x.one_hop(["A"], units, paths, moved=set()), ["A"])              # the surface did not move
            self.assertEqual(self.x.one_hop(["A"], units, paths, moved={"A"}), ["A", "B", "C"])

    def test_a_unit_never_recorded_counts_as_moved_and_the_record_is_refreshed(self):
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            paths = {"A": self.dump(d, "A", self.HEAD.format(n="A") + "N0 End\n")}
            self.assertEqual(self.x.moved_units(run, ["A"], paths), {"A"})
            self.x.record_surface(run, ["A"], paths)
            self.assertEqual(self.x.moved_units(run, ["A"], paths), set())
            paths["A"] = self.dump(d, "A", self.HEAD.format(n="A") + "IN New:Text\nN0 End\n")
            self.assertEqual(self.x.moved_units(run, ["A"], paths), {"A"})


class RuntimeReturns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import t2r_tools
        cls.t = t2r_tools

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.rd = Path(self._t.name) / "returns"
        self.rd.mkdir()

    def tearDown(self):
        self._t.cleanup()

    def ret(self, name, results, **extra):
        p = self.rd / name
        p.write_text(json.dumps({"capturedBy": "hook", "resultsPath": results, **extra}))
        return str(p)

    def test_the_return_that_names_the_results_is_used_and_another_pass_is_replaced(self):
        r2 = self.ret("t2r-runtime-tester-a1.json", "C:\\tmp\\pass-2\\results.json")
        r4 = self.ret("t2r-runtime-tester-a1.r3.json", "C:/tmp/pass-4/results.json")
        self.assertEqual(self.t.tester_return_for("C:/tmp/pass-4/results.json", r4, self.rd)[0], Path(r4))
        p, note = self.t.tester_return_for("C:/tmp/pass-4/results.json", r2, self.rd)    # the manager passed pass 2's return
        self.assertEqual(p, Path(r4))
        self.assertIn("describes another pass", note)
        self.assertEqual(self.t.tester_return_for("C:\\tmp\\pass-2\\results.json", None, self.rd)[0], Path(r2))

    def test_no_return_names_the_results(self):
        r2 = self.ret("t2r-runtime-tester-a1.json", "C:/tmp/pass-2/results.json")
        self.assertEqual(self.t.tester_return_for("C:/tmp/pass-4/results.json", r2, self.rd), (None, None))

    def test_a_return_that_makes_no_claim_about_its_pass_is_accepted(self):
        p = self.rd / "t2r-runtime-tester-a9.json"
        p.write_text(json.dumps({"capturedBy": "hook", "perBehavior": []}))
        self.assertEqual(self.t.tester_return_for("C:/tmp/pass-4/results.json", str(p), self.rd)[0], p)

    def test_a_sensitive_key_in_the_newest_runtime_check_fails_the_final_audit(self):
        run = Path(self._t.name)
        self.assertEqual(self.t._runtime_leak_reasons(run), [])
        (run / "runtime-check.json").write_text(json.dumps({"at": "t", "sensitiveKeys": []}))
        self.assertEqual(self.t._runtime_leak_reasons(run), [])
        (run / "runtime-check.json").write_text(json.dumps({"at": "t", "sensitiveKeys": [{"key": "Password", "path": ".data.List.EmptyListItem.User.Password"}]}))
        why = self.t._runtime_leak_reasons(run)
        self.assertEqual(len(why), 1)
        self.assertIn("EmptyListItem.User.Password", why[0])


class ResumedTesterHandBacks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import capture_return
        cls.c = capture_return

    def test_each_pass_hand_back_of_one_tester_is_kept_and_a_repeat_is_not(self):
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            cap = lambda text: self.c.capture(run, "t2r-runtime-tester", "a1", text, "merge", "sha", "SubagentStop")
            cap('{"resultsPath": "pass-2/results.json", "perBehavior": []}')
            cap('{"resultsPath": "pass-2/results.json", "perBehavior": []}')            # the same report again: once
            cap('{"resultsPath": "pass-3/results.json", "perBehavior": []}')
            cap('{"resultsPath": "pass-4/results.json", "perBehavior": []}')
            cap('{"resultsPath": "pass-4/results.json", "perBehavior": []}')
            self.assertEqual(sorted(p.name for p in (run / "returns").iterdir()),
                             ["t2r-runtime-tester-a1.json", "t2r-runtime-tester-a1.r2.json", "t2r-runtime-tester-a1.r3.json"])

    def test_other_agents_keep_one_return_per_id(self):
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            self.c.capture(run, SEC, "a1", '{"role": "security", "findings": []}', "precheck", "sha", "SubagentStop")
            self.c.capture(run, SEC, "a1", '{"role": "security", "findings": [1]}', "precheck", "sha", "SubagentStop")
            self.assertEqual(sorted(p.name for p in (run / "returns").iterdir()), [f"{SEC}-a1.json"])


class FileGuardOwnsTheNewFiles(unittest.TestCase):
    def test_the_manager_cannot_write_them(self):
        with tempfile.TemporaryDirectory() as d:
            run = run_of(Path(d))
            run.mkdir()
            for name in ("audited-surface.json", "runtime-check.json", "runtime-scope.json"):
                evt = {"hook_event_name": "PreToolUse", "tool_name": "Write",
                       "tool_input": {"file_path": str(run / name), "content": "{}"}}
                rc, _, err = py(SCRIPTS / "file_guard.py", d, evt)
                self.assertEqual(rc, 2, f"{name}: {err}")


if __name__ == "__main__":
    unittest.main()
