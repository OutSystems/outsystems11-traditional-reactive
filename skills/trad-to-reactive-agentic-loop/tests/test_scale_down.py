"""Tests for the scaled-down security audit and the rules that keep the LLM from making unnecessary or blind changes: the non-blocking
`hardening` class, the evidence a `security` or a `breaks` finding must carry, Traditional dumps and the unreferenced units in the
packets, the apply guard's rules (no blind behaviour change after a merge, a reconciled edit of a shared unit), and `conflicts`.

Run from the skill folder:  python -m unittest discover -s tests
"""
import json, sys, tempfile, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SCRIPTS))
from test_run_rules import GUARD, Project, apply_evt, py, tool  # noqa: E402
from test_merge_gate import GateCase  # noqa: E402
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
import t2r_layout  # noqa: E402,F401  (tests/t2r_layout.py: scripts start from their compiled files)

README = str(SKILL / "reference" / "rules" / "README.md")
MECH = {"tool": "Read", "in": {"file_path": "C:\\s\\reference\\model-api-mechanics.md"}}


class Triage(unittest.TestCase):
    def check(self, role, findings, **extra):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            pk = {"role": role, "triage": True, "units": [{"name": "U"}], "ruleFiles": [README], "reviewApplies": []}
            ret = {"role": role, "auditedUnits": ["U"], "findings": findings, **extra}
            (d / "p.json").write_text(json.dumps(pk))
            (d / "r.json").write_text(json.dumps(ret))
            c, body, err = tool(d, "check-analyst", "--packet", d / "p.json", "--return", d / "r.json")
            return c, " ".join((body or {}).get("reasons", [])) if isinstance(body, dict) else str(body)

    def sec(self, **f):
        return {"unit": "U", "severity": "security", "ruleCite": "topics/security-tampering.md", "defect": "d", **f}

    def test_a_security_finding_needs_evidence_the_conversion_or_an_apply_made_it_worse(self):
        c, why = self.check("security", [self.sec()])
        self.assertEqual(c, 2)
        self.assertIn("hardening", why)
        self.assertEqual(self.check("security", [self.sec(traditionalEvidence="Traditional Item_Edit kept the User row on the server")])[0], 0)
        self.assertEqual(self.check("security", [self.sec(introducedByApply=12)])[0], 0)
        self.assertEqual(self.check("security", [self.sec(ruleCite="data-sensitivity.md#attribute-level-minimization")])[0], 0)   # a leak needs no comparison

    def test_hardening_is_a_list_of_unit_and_class(self):
        self.assertEqual(self.check("security", [], hardening=[{"unit": "U", "class": "client-supplied-id", "note": "n"}])[0], 0)
        self.assertEqual(self.check("security", [], hardening=[{"unit": "U"}])[0], 2)
        self.assertEqual(self.check("security", [], hardening="x")[0], 2)

    def test_a_hardening_severity_is_accepted_and_never_blocks(self):
        self.assertEqual(self.check("security", [self.sec(severity="hardening")])[0], 0)

    def lg(self, **f):
        return {"unit": "U", "severity": "error", "ruleCite": "topics/actions-logic.md", "defect": "d", **f}

    def test_a_logic_finding_says_what_kind_it_is_and_cites_its_evidence(self):
        self.assertIn("no kind", self.check("logic-errors", [self.lg()])[1])
        self.assertIn("no evidence", self.check("logic-errors", [self.lg(kind="breaks")])[1])
        self.assertEqual(self.check("logic-errors", [self.lg(kind="breaks", evidence="validation message m1")])[0], 0)
        self.assertIn("Traditional evidence", self.check("logic-errors", [self.lg(kind="parity")])[1])
        self.assertEqual(self.check("logic-errors", [self.lg(kind="parity", traditionalEvidence="Traditional did X")])[0], 0)
        self.assertIn("polish", self.check("logic-errors", [self.lg(kind="polish")])[1])      # polish is never an error
        self.assertEqual(self.check("ui-best-practices", [self.lg(kind="polish", severity="best-practice")])[0], 0)

    def test_a_parity_finding_whose_evidence_is_not_a_plain_string_is_judged_not_a_crash(self):
        # Evidence that is not a plain string (a bool, a list, a dict, a number) must be judged, never raise TypeError from an `in` test on it.
        for ev in ("the Reactive screen differs", ["differs"], {"what": "differs"}, 7):
            c, why = self.check("ui-fidelity", [self.lg(kind="parity", evidence=ev)])
            self.assertEqual(c, 2, (ev, why))
            self.assertIn("Traditional evidence", why)
        # a parity finding also says how it is fixed (a lambda, or why none can)
        no_lambda = {"description": "make the field as wide as the Traditional one", "noLambda": "no lambda can change the Traditional screen"}
        self.assertEqual(self.check("ui-fidelity", [self.lg(kind="parity", proposedEdit=no_lambda, evidence="the Traditional screen shows a wider field")])[0], 0)
        self.assertEqual(self.check("ui-fidelity", [self.lg(kind="parity", proposedEdit=no_lambda, evidence=["Traditional dump: width 60"])])[0], 0)

    def test_a_packet_without_the_triage_flag_is_checked_as_before(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "p.json").write_text(json.dumps({"role": "security", "units": [{"name": "U"}], "ruleFiles": [README], "reviewApplies": []}))
            (d / "r.json").write_text(json.dumps({"role": "security", "auditedUnits": ["U"], "findings": [self.sec()]}))
            self.assertEqual(tool(d, "check-analyst", "--packet", d / "p.json", "--return", d / "r.json")[0], 0)


class HardeningLog(unittest.TestCase):
    def test_one_changelog_line_per_class_with_the_units(self):
        import capture_return
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            ret = {"hardening": [{"unit": "A", "class": "client-supplied-id"}, {"unit": "B", "class": "client-supplied-id"},
                                 {"unit": "C", "class": "defence-in-depth"}, {"note": "no unit"}]}
            capture_return.log_hardening(run, ret)
            capture_return.log_hardening(run, ret)   # the same return again adds nothing
            lines = (run / "changelog.md").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertTrue(lines[0].startswith("hardening: client-supplied-id — 2 unit(s): A, B"))
            self.assertTrue(lines[1].startswith("hardening: defence-in-depth — 1 unit(s): C"))


class Packets(Project):
    def test_security_packets_carry_the_traditional_unit_and_the_unreferenced_ones(self):
        dumps, trad = self.root / "dumps" / "reactive", self.root / "dumps" / "traditional"
        for rel, text in {
            "reactive/screen/Item_Edit.txt": "### Item_Edit\nflow=F public=False\nROLES anonymous=False roles=R\nSCREEN_ACTION Save\n  N0 CALL_SERVER S action=Item_Edit_SaveSrv args= ->1\nWIDGETS\n",
            "reactive/server/Item_Edit_SaveSrv.txt": "### Item_Edit_SaveSrv\nfolder=ExposedToClientSide public=False function=False\nN0 End\n",
            "reactive/server/Orphan.txt": "### Orphan\nfolder= public=False function=False\nN0 End\n",
            "traditional/screen/Item_Edit.txt": "### Item_Edit\nflow=F public=False\n",
        }.items():
            (self.root / "dumps" / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / "dumps" / rel).write_text(text, encoding="utf-8")
        (self.run_ / "units.json").write_text(json.dumps({"units": ["Item_Edit", "Item_Edit_SaveSrv", "Orphan"]}))
        c, r, err = tool(self.root, "build-packets", "--run-dir", self.run_, "--units", self.run_ / "units.json", "--reactive-dumps", dumps,
                         "--traditional-dumps", trad, "--role", "security", "--module", "M", "--traditional", "T", "--skill-dir", SKILL)
        self.assertEqual(c, 0, err)
        pk = json.loads(Path(r["packets"][0]).read_text(encoding="utf-8"))
        by = {u["name"]: u for u in pk["units"]}
        self.assertTrue(by["Item_Edit"]["traditionalDumpPath"].endswith("Item_Edit.txt"))
        self.assertTrue(by["Item_Edit_SaveSrv"]["traditionalDumpPath"].endswith("Item_Edit.txt"))   # the screen it comes from
        self.assertEqual(by["Item_Edit_SaveSrv"]["traditionalDumpOf"], "Item_Edit")
        self.assertNotIn("traditionalDumpPath", by["Orphan"])
        self.assertTrue(pk["triage"])
        self.assertEqual(pk["unreferencedUnits"], ["Orphan"])


class Guard(Project):
    def setUp(self):
        super().setUp()
        (self.run_ / "returns").mkdir()
        (self.run_ / "units.json").write_text(json.dumps({"units": ["Chk", "C1", "C2", "C3", "Solo"]}))
        with open(self.run_ / "decision-log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"agent": "manager", "t": time.time(), "ts": "x", **MECH}) + "\n")

    def apply(self, code):
        return py(GUARD, self.root, apply_evt(code))

    COND = 'eSpace => { eSpace.ServerActions.Named("Solo").Nodes.OfType<OutSystems.Model.Logic.Nodes.IIfNode>().First().SetCondition("x = 1"); }'

    def merged(self, n=1):
        (self.run_ / "merges.log").write_text("2026-01-01T00:00:00\tapplies=3\tmerged=true\n" * n, encoding="utf-8")
        time.sleep(0.05)

    def test_a_behaviour_change_is_allowed_before_the_first_merge_and_for_a_read(self):
        self.assertEqual(self.apply(self.COND)[0], 0)
        self.merged()
        self.assertEqual(self.apply('eSpace => { var n = eSpace.ServerActions.Named("Solo").Name; throw new Exception(n); }')[0], 0)

    def test_after_a_merge_a_behaviour_change_waits_for_a_checked_runtime_pass(self):
        self.merged()
        rc, _, err = self.apply(self.COND)
        self.assertEqual(rc, 2)
        self.assertIn("blind", err)
        (self.run_ / "runtime-check.json").write_text(json.dumps({"verdict": "fail", "sensitiveKeys": []}))   # written after the merge
        self.assertEqual(self.apply(self.COND)[0], 0)

    def test_an_untrusted_runtime_pass_is_not_evidence_that_lifts_the_block(self):
        # check-runtime saves runtime-check.json for every verdict, an `untrusted` one included
        self.merged()
        (self.run_ / "runtime-check.json").write_text(json.dumps({"verdict": "untrusted", "sensitiveKeys": []}))
        rc, _, err = self.apply(self.COND)
        self.assertEqual(rc, 2)
        self.assertIn("untrusted", err)
        (self.run_ / "runtime-check.json").write_text(json.dumps({"verdict": "pass", "sensitiveKeys": []}))
        self.assertEqual(self.apply(self.COND)[0], 0)
        (self.run_ / "runtime-check.json").write_text("not json")
        self.assertEqual(self.apply(self.COND)[0], 2)   # unreadable: no evidence

    def blocked(self, kind, at=None):
        (self.run_ / "runtime").mkdir(exist_ok=True)
        (self.run_ / "runtime" / "pass-1.json").write_text(json.dumps(
            {"verdict": "blocked", "kind": kind, "reason": "x", **({"resultsAt": at} if at is not None else {})}))

    def test_a_pass_blocked_at_the_modules_own_sign_in_lets_a_behaviour_change_through(self):
        # the module itself is what blocks the test (the same account signs in to the Traditional app, or the module's own login screen
        # has nothing to sign in with): waiting for a pass would deadlock
        self.merged()
        for kind in ("login-module", "login-page"):
            self.blocked(kind)
            self.assertEqual(self.apply(self.COND)[0], 0, kind)

    def test_a_pass_blocked_by_the_setup_lifts_nothing(self):
        self.merged()
        # `login` included: a wrong test password, a sign-in marker that never appeared or a driver error looks the same as a broken sign-in
        for kind in ("credentials", "environment", "permissions", "login", "role-errors", "unspecified", None):
            self.blocked(kind)
            self.assertEqual(self.apply(self.COND)[0], 2, kind)

    def test_a_blocked_pass_of_results_from_before_the_merge_does_not_count(self):
        self.blocked("login-module")
        time.sleep(0.05)
        self.merged()
        self.assertEqual(self.apply(self.COND)[0], 2)
        self.blocked("login-module", at=time.time() - 3600)     # an old results file checked again: the pass file is new, its results are not
        self.assertEqual(self.apply(self.COND)[0], 2)

    def test_a_fix_of_an_open_security_finding_does_not_wait_for_a_runtime_pass(self):
        self.merged()
        (self.run_ / "security-1.json").write_text(json.dumps({"findings": [{"unit": "Solo", "severity": "security"}]}))
        (self.run_ / "security-2.json").write_text(json.dumps({"findings": [{"unit": "Other", "severity": "security"}]}))
        self.assertEqual(self.apply(self.COND)[0], 2)   # only the newest return counts: Solo is no longer open there
        (self.run_ / "security-3.json").write_text(json.dumps({"findings": [{"unit": "Solo", "severity": "error"}]}))
        self.assertEqual(self.apply(self.COND)[0], 2)   # not a security finding
        (self.run_ / "security-4.json").write_text(json.dumps({"findings": [{"unit": "Solo", "severity": "Security"}]}))
        self.assertEqual(self.apply(self.COND)[0], 0)

    def test_a_security_unit_named_only_in_a_comment_a_string_or_a_call_target_is_no_fix_of_it(self):
        self.merged()
        (self.run_ / "security-1.json").write_text(json.dumps({"findings": [{"unit": "Other", "severity": "security"}]}))
        for extra in ('/* see "Other" */', 'var s = "Other";',
                      'n.Action = eSpace.ServerActions.Named("Other");'):
            code = self.COND[:-1] + " " + extra + " }"
            self.assertEqual(self.apply(code)[0], 2, extra)
        fix = 'eSpace => { eSpace.ServerActions.Named("Other").Nodes.OfType<OutSystems.Model.Logic.Nodes.IIfNode>().First().SetCondition("y = 1"); }'
        self.assertEqual(self.apply(fix)[0], 0)

    SEC_FIX = 'eSpace.ServerActions.Named("Sec").Nodes.OfType<OutSystems.Model.Logic.Nodes.IIfNode>().First().SetCondition("y = 1");'

    def sec(self):
        self.merged()
        (self.run_ / "units.json").write_text(json.dumps({"units": ["Chk", "C1", "C2", "C3", "Solo", "Sec", "Helper"]}))
        (self.run_ / "security-1.json").write_text(json.dumps({"findings": [{"unit": "Sec", "severity": "security"}]}))

    def test_a_lambda_that_only_compares_with_or_points_at_a_security_unit_does_not_fix_it(self):
        # a call to Sec deleted from Solo, found by comparing the callee's name: Solo is what changes, Sec is untouched
        self.sec()
        for code in ('eSpace => { foreach (var n in eSpace.ServerActions.Named("Solo").Nodes.OfType<OutSystems.Model.Logic.Nodes.IExecuteServerActionNode>()'
                     '.Where(n => n.Action.Name == "Sec").ToList()) n.Delete(); }',
                     'eSpace => { var a = eSpace.ServerActions.Named("Sec"); '
                     'eSpace.ServerActions.Named("Solo").Nodes.OfType<OutSystems.Model.Logic.Nodes.IExecuteServerActionNode>().First().Action = a; }'):
            self.assertEqual(self.apply(code)[0], 2, code)

    def test_the_security_exemption_covers_a_lambda_only_when_it_edits_nothing_but_security_units(self):
        self.sec()
        self.assertEqual(self.apply("eSpace => { " + self.SEC_FIX + " }")[0], 0)
        self.assertEqual(self.apply("eSpace => { " + self.SEC_FIX + " " + self.BODY + " }")[0], 2)    # Solo changes unchecked too
        # pointing a call of the fixed unit at a helper is part of the fix: the helper is not edited
        point = ('var h = eSpace.ServerActions.Named("Helper"); '
                 'eSpace.ServerActions.Named("Sec").Nodes.OfType<OutSystems.Model.Logic.Nodes.IExecuteServerActionNode>().First().Action = h;')
        self.assertEqual(self.apply("eSpace => { " + self.SEC_FIX + " " + point + " }")[0], 0)
        # a lambda the merge gate cannot scope to named units (a walk over every action) is never exempt
        walk = ('eSpace => { foreach (var a in eSpace.ServerActions) a.Nodes.OfType<OutSystems.Model.Logic.Nodes.IIfNode>().ToList()'
                '.ForEach(n => n.SetCondition("y = 1")); }')
        self.assertEqual(self.apply(walk)[0], 2)

    BODY = 'eSpace.ServerActions.Named("Solo").Nodes.OfType<OutSystems.Model.Logic.Nodes.IIfNode>().First().SetCondition("x = 1");'

    def test_a_throw_that_does_not_end_the_lambda_is_not_a_read(self):
        # the word `throw` alone does not make a lambda read-only, so the blind-change, shared-edit and running-audit checks still run
        self.merged()
        mutating = [
            'eSpace => { var a = eSpace.ServerActions.Named("Solo") ?? throw new Exception("m"); ' + self.BODY + ' }',
            'eSpace => { ' + self.BODY + ' if (false) { throw new Exception("m"); } }',        # a generator's read-back guard
            'eSpace => { ' + self.BODY + ' if (false) throw new Exception("m"); }',
            'eSpace => { ' + self.BODY + ' // throw new Exception("not a read")\n }',
            'eSpace => { ' + self.BODY + ' var s = "throw"; }',
        ]
        for code in mutating:
            rc, _, err = self.apply(code)
            self.assertEqual(rc, 2, code)
            self.assertIn("blind", err, code)
        for read in ('eSpace => { var n = eSpace.ServerActions.Named("Solo").Name; throw new Exception(n); }',
                     'eSpace => { var o = new List<string>(); foreach (var a in eSpace.ServerActions) { o.Add(a.Name); } throw new Exception(string.Join("\\n", o)); }'):
            self.assertEqual(self.apply(read)[0], 0, read)

    def test_a_throw_does_not_exempt_an_edit_of_a_shared_unit_from_the_reconcile_line(self):
        self.callers(3)
        code = self.EDIT_CHK[:-2] + ' if (false) { throw new Exception("m"); } }'
        rc, _, err = self.apply(code)
        self.assertEqual(rc, 2)
        self.assertIn("reconciled: Chk", err)

    def test_the_reconcile_line_must_name_the_unit_not_a_longer_name_that_starts_with_it(self):
        self.callers(3)
        with open(self.run_ / "changelog.md", "a", encoding="utf-8") as f:
            f.write("reconciled: Chk_Other — a different unit\nunreconciled: Chk — not a reconcile line\n")
        rc, _, err = self.apply(self.EDIT_CHK)
        self.assertEqual(rc, 2)
        self.assertIn("reconciled: Chk", err)
        with open(self.run_ / "changelog.md", "a", encoding="utf-8") as f:
            f.write("reconciled: Chk — the proposals differed; kept the Security one\n")
        self.assertEqual(self.apply(self.EDIT_CHK)[0], 0)

    def test_a_failed_publish_lets_a_mechanical_fix_through(self):
        self.merged()
        with open(self.run_ / "decision-log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"agent": "manager", "t": time.time(), "ts": "x", "tool": "mcp__servicestudio__omlPublish", "out": '{"published": false, "status": "error"}'}) + "\n")
        self.assertEqual(self.apply(self.COND)[0], 0)

    # The row as the decision log writes it: the MCP content list as text, the tool's JSON escaped inside it, cut short
    LOGGED_FAIL = ('[{"type": "text", "text": "{\\"published\\":false,\\"status\\":\\"failure\\",\\"reason\\":\\"The publish failed.\\",'
                   '\\"messages\\":[\\"Invalid Advanced Query: Cannot use the query \\\\u0027Count\\\\u0027 output p...(1214 characters)')

    def publish(self, out, failed=False):
        with open(self.run_ / "decision-log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"agent": "manager", "t": time.time(), "ts": "x", "event": "PostToolUse", "failed": failed,
                                "tool": "mcp__servicestudio__omlPublish", "out": out}) + "\n")

    def test_a_failed_publish_logged_escaped_and_truncated_lets_a_mechanical_fix_through(self):
        self.merged()
        self.publish(self.LOGGED_FAIL)
        self.assertEqual(self.apply(self.COND)[0], 0)

    def test_a_successful_publish_after_the_failure_closes_the_exception(self):
        self.merged()
        self.publish(self.LOGGED_FAIL)
        self.publish(self.LOGGED_FAIL.replace('published\\":false', 'published\\":true').replace("failure", "success"))
        self.assertEqual(self.apply(self.COND)[0], 2)

    def test_publish_flag_reads_every_logged_shape(self):
        sys.path.insert(0, str(Path(GUARD).parent))
        import apply_guard
        self.assertIs(apply_guard.publish_flag(self.LOGGED_FAIL), False)
        self.assertIs(apply_guard.publish_flag('{"published": true}'), True)
        self.assertIsNone(apply_guard.publish_flag('[{"type": "text", "text": "{\\"status\\":\\"blo'))
        self.assertIsNone(apply_guard.publish_flag(None))

    def test_a_non_behavioural_change_is_never_blind(self):
        self.merged()
        self.assertEqual(self.apply('eSpace => { eSpace.ServerActions.Named("Solo").Description = "d"; }')[0], 0)

    def callers(self, n=3):
        d = self.run_ / "dumps" / "reactive" / "client"
        d.mkdir(parents=True)
        (d / "Chk.txt").write_text("### Chk\nfolder= public=False function=True\nN0 End\n")
        for i in range(1, n + 1):
            (d / f"C{i}.txt").write_text(f"### C{i}\nfolder= public=False function=False\nN0 CALL_CLIENT X action=Chk args= ->1\n")

    EDIT_CHK = 'eSpace => { var a = eSpace.ClientActions.Named("Chk"); a.Nodes.OfType<OutSystems.Model.Logic.Nodes.IIfNode>().First().SetCondition("UserId <> \\"\\""); }'
    POINT = 'eSpace => { var n = eSpace.ServerActions.Named("Solo").Nodes.OfType<OutSystems.Model.Logic.Nodes.IExecuteClientActionNode>().First(); n.Action = eSpace.ClientActions.Named("Chk"); }'

    def test_a_unit_other_units_call_is_edited_only_after_the_proposals_are_reconciled(self):
        self.callers(3)
        rc, _, err = self.apply(self.EDIT_CHK)
        self.assertEqual(rc, 2)
        self.assertIn("reconciled: Chk", err)
        with open(self.run_ / "changelog.md", "a", encoding="utf-8") as f:
            f.write("reconciled: Chk — the Logic and Security proposals differed on the blank test; kept the Security one\n")
        self.assertEqual(self.apply(self.EDIT_CHK)[0], 0)

    def test_pointing_a_call_at_a_shared_unit_or_editing_a_unit_few_call_is_not_an_edit_of_it(self):
        self.callers(3)
        self.assertEqual(self.apply(self.POINT)[0], 0)
        import shutil
        shutil.rmtree(self.run_ / "dumps")
        self.callers(2)
        self.assertEqual(self.apply(self.EDIT_CHK)[0], 0)


class Conflicts(Project):
    def test_two_different_pending_proposals_for_one_unit_are_listed(self):
        rd = self.run_ / "returns"
        rd.mkdir()

        def ret(name, role, unit, edit):
            (rd / name).write_text(json.dumps({"capturedBy": "hook", "role": role, "findings": [
                {"unit": unit, "severity": "error", "proposedEdit": {"description": edit}}]}))
        ret("t2r-logic-analyst-a1.json", "logic-errors", "Chk", "change or to and")
        ret("t2r-security-analyst-a2.json", "security", "Chk", "change to and with the blank test")
        ret("t2r-ui-analyst-a3.json", "ui-best-practices", "Other", "one proposal only")
        (self.run_ / "units.json").write_text(json.dumps({"units": ["Chk", "Other"]}))
        c, body, err = tool(self.root, "conflicts", "--run-dir", self.run_)
        self.assertEqual(c, 0, err)
        self.assertEqual(body["units"], ["Chk"])
        self.assertEqual(len(body["conflicts"]["Chk"]), 2)

    def test_the_same_proposal_twice_is_no_conflict(self):
        rd = self.run_ / "returns"
        rd.mkdir()
        for n in ("a1", "a2"):
            (rd / f"t2r-logic-analyst-{n}.json").write_text(json.dumps({"capturedBy": "hook", "role": "logic-errors", "findings": [
                {"unit": "Chk", "severity": "error", "proposedEdit": {"description": "same edit"}}]}))
        (self.run_ / "units.json").write_text(json.dumps({"units": ["Chk"]}))
        self.assertEqual(tool(self.root, "conflicts", "--run-dir", self.run_)[1]["units"], [])


class HardeningNeverBlocksTheGate(GateCase):
    SEED_APPLY = True

    def test_a_hardening_severity_in_the_return_passes_the_gate(self):
        self.verdict(1, auditedUnits=["Login"], findings=[{"unit": "Login", "severity": "hardening", "defect": "d"}])
        self.allow("hardening is reported, not blocking")


if __name__ == "__main__":
    unittest.main()
