"""Tests for merge_gate.py and run_log.py (the merge gate and its logger).

Run from the skill folder:  python -m unittest discover -s tests   (or: python tests/test_merge_gate.py)
Every case runs the real scripts as subprocesses against a throw-away project folder. Cases marked RT-n reproduce
input number n of the owner red-team review.
"""
import json, os, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)

HERE = Path(__file__).resolve().parent
SCRIPTS = next(p for p in [HERE, HERE.parent / "scripts"] if (p / "merge_gate.py").exists())
GATE, LOG = SCRIPTS / "merge_gate.py", SCRIPTS / "run_log.py"
MERGE = {"tool_name": "mcp__servicestudio__omlMerge", "tool_input": {}}
APPLY, OMLMERGE = "mcp__servicestudio__applyModelApiCode", "mcp__servicestudio__omlMerge"

# An apply the fast-path scanner clears (a plain width set) and three it rejects.
INERT = {"eSpaceName": "S", "code": 'eSpace => { var w = eSpace.GetAllDescendantsOfType<IContainer>().First(x => x.Name == "Box"); w.Width = "(fill parent)"; }'}
LOGIN = {"eSpaceName": "S", "code": 'eSpace => { eSpace.Screens.Named("Login").AddRole(r); }'}
LEAKY = {"eSpaceName": "S", "lambda": 'eSpace => { var agg = s.CreateScreenAggregate(false, "GetUser"); }'}
LOOP = {"code": 'eSpace => { eSpace.Screens.Named("Login").Title = "t"; foreach (var s in eSpace.Screens) s.AddRole(r); }'}
COMMENT = {"code": 'eSpace => { /* "Login" */ var s = eSpace.Screens.First(x => x.Name == nm); s.AddRole(r); }'}
VARNAME = {"code": 'eSpace => { eSpace.Screens.Named(nm).AddRole(r); }'}

CLEAN = {"role": "security", "auditedUnits": ["Header", "Login"], "summary": "",
         "findings": [{"unit": "Login", "severity": "warning", "defect": "x"}], "confirmedClean": [],
         "capturedBy": "hook"}


def env_for(root):
    return {**os.environ, "CLAUDE_PROJECT_DIR": str(root)}


def run_py(script, root, evt=None, raw=None):
    r = subprocess.run([sys.executable, str(script)], input=raw if raw is not None else json.dumps(evt),
                       capture_output=True, text=True, env=env_for(root))
    return r.returncode, r.stderr.strip()


def w(p, obj):
    p.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")


def shrinking(k):
    return [["d%d" % j for j in range(12 - i)] for i in range(k)]


class GateCase(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name)
        self.run_ = run_of(self.root)
        self.state = state_of(self.root)
        self.run_.mkdir()
        self.fresh_state()
        if self.SEED_APPLY:
            # a change to a unit the audit reads: without one a merge needs no Security return at all (nothing to audit)
            self.post(APPLY, LOGIN)
            time.sleep(0.05)

    SEED_APPLY = False

    def tearDown(self):
        self._t.cleanup()

    def fresh_state(self, units=("Header", "Login"), hist=()):
        w(self.run_ / "units.json", {"units": list(units)})
        w(self.run_ / "ledger.json", {"history": list(hist)})

    def gate(self, evt=MERGE, raw=None):
        return run_py(GATE, self.root, evt, raw)

    def post(self, tool, tool_input=None, response=None):
        evt = {"tool_name": tool, "tool_input": tool_input or {}}
        if response is not None:
            evt["tool_response"] = response
        r = subprocess.run([sys.executable, str(LOG)], input=json.dumps(evt), capture_output=True, text=True, env=env_for(self.root))
        self.assertEqual(r.returncode, 0, r.stderr)

    def verdict(self, n=1, **over):
        """A security-<n>.json as the capture_return hook leaves it (CLEAN plus overrides)."""
        v = {**CLEAN, **over}
        w(self.run_ / f"security-{n}.json", v)
        return v

    def allow(self, msg=""):
        rc, err = self.gate()
        self.assertEqual(rc, 0, f"{msg}: {err}")

    def deny(self, msg="", needle=None):
        rc, err = self.gate()
        self.assertEqual(rc, 2, f"{msg}: expected a block, got exit {rc}")
        if needle:
            self.assertIn(needle, err)

    def passes(self):
        p = self.state / "gate-passes.log"
        return len(p.read_text().splitlines()) if p.exists() else 0

    def at_merge(self, n, hist=None):
        """The state of a run that has completed n-1 merges (gate allows plus confirmed merges), with history for them."""
        for k in range(1, n):
            self.state.mkdir(exist_ok=True)
            with open(self.state / "gate-passes.log", "a") as f:
                f.write(f"{k} {time.time():.3f}\n")
            self.post(OMLMERGE, response={"merged": True})
        self.fresh_state(hist=shrinking(n - 1) if hist is None else hist)
        time.sleep(0.05)
        self.verdict(n)

    def apply_then_verdict(self, apply, **over):
        time.sleep(0.05)
        self.post(APPLY, apply)
        time.sleep(0.05)
        self.verdict(self.passes() + 1, **over)


class Inputs(GateCase):
    def test_non_merge_tool_passes(self):
        self.assertEqual(self.gate({"tool_name": "mcp__servicestudio__getScreen"})[0], 0)

    def test_bad_stdin_blocks(self):
        for raw in ["not json", "", "null", "[]", "3", '"x"']:
            self.assertEqual(self.gate(raw=raw)[0], 2, repr(raw))

    def test_tool_name_of_wrong_type_is_not_a_merge(self):
        self.assertEqual(self.gate({"tool_name": None, "tool_input": {}})[0], 0)
        self.assertEqual(self.gate({"tool_name": 5})[0], 0)

    def test_no_run_folder_allows(self):
        shutil.rmtree(self.run_)  # no run folder: no run, so the merge is not this gate's business
        self.allow("no run folder")

    def test_missing_state_blocks(self):
        (self.run_ / "ledger.json").unlink()
        self.deny("no ledger")
        self.fresh_state()
        (self.run_ / "units.json").unlink()
        self.verdict()
        self.deny("no units.json", "units.json")

    def test_malformed_state_blocks(self):
        self.verdict()
        w(self.run_ / "ledger.json", [1, 2]);            self.deny("ledger as list")
        w(self.run_ / "ledger.json", {"history": "x"});  self.deny("history not a list")
        w(self.run_ / "ledger.json", {"history": [1]});  self.deny("history entries not lists")
        self.fresh_state()
        w(self.run_ / "units.json", {"units": "Header"}); self.deny("units as string")
        w(self.run_ / "units.json", ["Header"]);          self.deny("units as bare list")
        w(self.run_ / "units.json", "{oops");             self.deny("units unparseable")

    def test_fastpathed_in_the_ledger_is_ignored(self):
        w(self.run_ / "ledger.json", {"fastPathed": "garbage", "history": []})
        self.verdict()
        self.allow()

    def test_gate_without_t2r_tools_beside_it_blocks(self):
        iso = self.root / "iso"
        iso.mkdir()
        shutil.copy(GATE, iso / "merge_gate.py")
        self.verdict()
        self.assertEqual(run_py(iso / "merge_gate.py", self.root, MERGE)[0], 2)


class Verdict(GateCase):
    SEED_APPLY = True   # a change to audit: these tests are about the Security return a merge then needs

    def test_no_verdict_blocks(self):
        self.deny("no verdict", "Security return")

    def test_deleting_current_json_does_not_open_the_gate(self):
        # the session that claimed the run keeps it when current.json is gone (run_scope fails closed)
        w(self.run_ / "module.json", {"name": "S", "active": True, "session": "S1"})
        (self.root / "t2r-runs" / "current.json").unlink()
        self.assertEqual(self.gate({**MERGE, "session_id": "S1"})[0], 2)
        w(self.run_ / "module.json", {"name": "S", "active": False, "session": "S1"})
        self.assertEqual(self.gate({**MERGE, "session_id": "S1"})[0], 0)   # an ended run is no run

    def test_clean_hook_captured_verdict_passes_and_is_counted(self):
        self.verdict()
        self.allow()
        self.assertEqual(self.passes(), 1)

    def test_forged_verdict_is_rejected(self):
        forged = {k: v for k, v in CLEAN.items() if k != "capturedBy"}
        w(self.run_ / "security-1.json", forged)
        self.deny("forged verdict", "capture_return")
        for stamp in ["manager", "HOOK", "", None, True]:
            w(self.run_ / "security-1.json", {**forged, "capturedBy": stamp})
            self.deny(f"stamp {stamp!r}")

    def test_a_forged_newer_file_does_not_replace_the_hook_file(self):
        self.verdict(1, findings=[{"unit": "Login", "severity": "security", "defect": "real"}])
        time.sleep(0.05)
        w(self.run_ / "security-2.json", {k: v for k, v in CLEAN.items() if k != "capturedBy"})
        self.deny("the forged clean file is ignored, the hook's dirty one decides", "security finding")

    def test_the_newest_hook_file_decides(self):
        self.verdict(1, findings=[{"unit": "Login", "severity": "security", "defect": "old"}])
        time.sleep(0.05)
        self.verdict(2)
        self.allow("a newer clean hook file")
        (self.state / "gate-passes.log").unlink()
        time.sleep(0.05)
        self.verdict(3, findings=[{"unit": "Login", "severity": "error", "defect": "new"}])
        self.deny("a newer dirty hook file")

    def test_security_final_is_not_a_merge_verdict(self):
        w(self.run_ / "security-final.json", CLEAN)
        self.deny("only security-<k>.json counts", "Security return")

    def test_shape_errors_block(self):
        for name, v in {
            "bare list": [{"unit": "x"}],
            "wrong role": {**CLEAN, "role": "ui-fidelity"},
            "string finding": {**CLEAN, "findings": ["oops"]},
            "auditedUnits as string": {**CLEAN, "auditedUnits": "Header"},
            "no findings or auditedUnits": {"role": "security", "capturedBy": "hook"},
            "unparsed capture": {"capturedBy": "hook", "unparsed": True, "raw": "I could not produce JSON"},
        }.items():
            w(self.run_ / "security-1.json", v)
            self.assertEqual(self.gate()[0], 2, name)

    def test_stale_verdict_blocks_and_fresh_passes(self):
        self.verdict()
        time.sleep(0.05)
        self.post(APPLY, LOGIN)
        self.deny("verdict older than last apply", "older than the last")
        time.sleep(0.05)
        self.verdict()
        self.allow("fresh verdict")


class Retry(GateCase):
    SEED_APPLY = True   # a change to audit: these tests are about the Security return a merge then needs

    def test_busy_retry_needs_no_new_security_call_and_is_not_counted_twice(self):
        self.verdict()
        self.allow("first try")
        self.post(OMLMERGE, response={"merged": False, "message": "busy"})
        for _ in range(8):  # RT-10: eight busy answers must not end the run
            self.allow("retry")
            self.post(OMLMERGE, response=json.dumps({"merged": False}))
        self.assertEqual(self.passes(), 1)

    def test_a_new_apply_after_a_refused_merge_needs_a_new_verdict(self):
        self.verdict()
        self.allow()
        self.post(OMLMERGE, response={"merged": False})
        time.sleep(0.05)
        self.post(APPLY, LOGIN)
        w(self.run_ / "ledger.json", {"history": [["a"]]})
        self.deny("an apply since the allowed merge", "older than the last")

    def test_a_confirmed_merge_moves_to_the_next_number(self):
        self.verdict()
        self.allow()
        self.post(OMLMERGE, response={"merged": True})
        w(self.run_ / "ledger.json", {"history": [["a"]]})
        self.allow("no apply since: the newest verdict still counts, and this is merge 2")
        self.assertEqual(self.passes(), 2)

    def test_unknown_result_counts_toward_the_cap(self):
        self.verdict()
        self.allow()
        self.post(OMLMERGE)  # no tool_response: merged=unknown
        self.assertIn("merged=unknown", (self.run_ / "merges.log").read_text())
        self.assertEqual(len([l for l in (self.run_ / "merges.log").read_text().splitlines() if "merged=false" not in l]), 1)


class Severity(GateCase):
    def finding(self, sev, **extra):
        self.verdict(findings=[{"unit": "Header", "severity": sev, "defect": "d", **extra}])

    def test_security_in_any_case_blocks(self):
        for sev in ["security", "Security", "SECURITY"]:
            self.finding(sev)
            self.deny(sev, "security finding")

    def test_error_blocks(self):
        self.finding("error")
        self.deny("error", "error/security")

    def test_non_blocking_severities_pass(self):
        for sev in ["best-practice", "warning", "Warning"]:
            self.finding(sev)
            self.allow(sev)
            (self.state / "gate-passes.log").unlink()

    def test_severity_outside_the_enum_blocks(self):
        for sev in ["critical", "high", "info", "", None, 3, ["security"], "security "]:
            self.finding(sev)
            self.deny(repr(sev), "severity")

    def test_missing_severity_blocks(self):
        self.verdict(findings=[{"unit": "Header", "defect": "no severity"}])
        self.deny("no severity")

    def test_report_only_carve_out_is_gone(self):
        self.finding("security", area="module-text", reportOnly=True)
        self.deny("reportOnly + module-text", "security finding")
        self.finding("security", area="data-sensitivity", reportOnly=True)
        self.deny("reportOnly elsewhere")

    def test_module_text_reports_are_ignored_by_the_gate(self):
        self.verdict(moduleTextReports=[{"unit": "Header", "severity": "security", "defect": "note to agent"}])
        self.allow()


class Coverage(GateCase):
    def test_merge_one_covers_the_units_the_applies_changed_not_every_unit(self):
        self.post(APPLY, LOGIN)
        time.sleep(0.05)
        self.verdict(auditedUnits=["Header"])
        self.deny("Login was changed and not audited", "Login")
        self.verdict(auditedUnits=["Login"])
        self.allow("Header was not touched: it is not asked for")

    def test_coverage_comes_from_the_applies_not_the_ledger(self):
        self.at_merge(2)
        self.apply_then_verdict(LOGIN, auditedUnits=["Header"])
        self.deny("an apply that names Login, audit missed it", "Login")
        w(self.run_ / "ledger.json", {"changedUnits": [], "history": shrinking(1)})
        self.deny("ledger changedUnits is not read")
        self.verdict(self.passes() + 1, auditedUnits=["Login"])
        self.allow("Login audited")

    def test_named_literal_without_loops_touches_only_that_unit(self):
        self.at_merge(2)
        self.apply_then_verdict(LOGIN, auditedUnits=["Login"])
        self.allow("only Login is touched")

    def test_flow_prefix_is_stripped_from_the_audited_side_only(self):
        self.at_merge(2)
        self.apply_then_verdict(LOGIN, auditedUnits=["MainFlow/Login"])
        self.allow("MainFlow/Login covers Login")
        (self.state / "gate-passes.log").unlink()
        self.fresh_state(units=("MainFlow/Login",), hist=shrinking(1))
        self.apply_then_verdict({"code": 'eSpace => { eSpace.Screens.Named("MainFlow/Login").AddRole(r); }'}, auditedUnits=["Login"])
        self.deny("a unit spelled with a flow in units.json is not covered by a bare audited name")

    # There is no module-wide audit: a wide apply needs the units it names plus a review of its lambda.
    def test_rt2_loop_over_screens_needs_its_lambda_reviewed_not_a_whole_audit(self):
        self.at_merge(2)
        self.apply_then_verdict(LOOP, auditedUnits=["Login"])
        self.deny("RT-2: Named(Login) plus a foreach that adds a role to every screen", "reviewedApplies")
        self.verdict(self.passes() + 1, auditedUnits=["Login"], reviewedApplies=[1])
        self.allow("the lambda of apply 1 was reviewed; Header is not demanded")

    def test_rt2_unit_named_in_a_comment_does_not_count(self):
        self.at_merge(2)
        self.apply_then_verdict(COMMENT, auditedUnits=["Login"])
        self.deny("RT-2: a string in a comment names Login but the lambda changes whatever nm is", "reviewedApplies")
        self.verdict(self.passes() + 1, auditedUnits=[], reviewedApplies=[1])
        self.allow("the comment names nothing; the review covers the lambda")

    def test_named_with_a_variable_needs_its_lambda_reviewed(self):
        self.at_merge(2)
        self.apply_then_verdict(VARNAME, auditedUnits=["Login"])
        self.deny(".Named(nm) is not a literal", "reviewedApplies")
        self.verdict(self.passes() + 1, auditedUnits=["Login"], reviewedApplies=["1"])
        self.allow("a digit string counts as the apply number")

    def test_a_wide_apply_still_needs_every_unit_it_names_in_a_literal(self):
        self.at_merge(2)
        self.apply_then_verdict({"code": 'eSpace => { var a = eSpace.Screens.Named("Login"); var e = eSpace; e.Screens.Named("Header").AddRole(r); }'},
                                auditedUnits=["Login"], reviewedApplies=[1])
        self.deny("Header is named in a literal of the wide apply", "Header")
        self.verdict(self.passes() + 1, auditedUnits=["Login", "Header"], reviewedApplies=[1])
        self.allow()

    def test_reviewed_applies_must_be_apply_numbers(self):
        self.at_merge(2)
        for bad in ("1", [True], [{"apply": 1}], ["one"]):
            with self.subTest(bad=bad):
                self.apply_then_verdict(LOOP, auditedUnits=["Login"], reviewedApplies=bad)
                self.deny("malformed reviewedApplies", "reviewedApplies")

    def test_apply_naming_no_unit_needs_its_lambda_reviewed(self):
        self.at_merge(2)
        self.apply_then_verdict(LEAKY, auditedUnits=["Header"])
        self.deny("aggregate apply names no unit", "reviewedApplies")
        self.verdict(self.passes() + 1, auditedUnits=["Header"], reviewedApplies=[1])
        self.allow("the lambda was reviewed")

    def test_a_wide_apply_needs_its_lambda_reviewed_and_the_units_it_names_not_every_unit(self):
        self.post(APPLY, LOOP)   # names Login and loops over every screen
        time.sleep(0.05)
        self.verdict(1, auditedUnits=["Login"])
        self.deny("the audit did not read the lambda", "reviewedApplies")
        self.verdict(1, auditedUnits=["Login"], reviewedApplies=[1])
        self.allow("Login audited and the lambda reviewed: the module is not audited whole")

    def test_the_whole_audit_must_read_the_lambdas_of_the_wide_applies_before_it(self):
        script = {"code": 'eSpace => { var s = eSpace.Scripts.Named("Masks"); s.Content = "x"; }'}   # no unit dump shows this
        self.post(APPLY, script)
        time.sleep(0.05)
        self.verdict(1, auditedUnits=["Header", "Login"])
        self.deny("the earlier audit did not read the script edit", "reviewedApplies")
        self.verdict(1, auditedUnits=["Header", "Login"], reviewedApplies=[1])
        self.allow("the earlier audit reviewed apply 1, so no precheck was needed")

    def test_a_screen_reached_through_its_flow_is_precise(self):
        self.at_merge(2)
        flow = {"code": 'eSpace => { var s = eSpace.MobileFlows.Named("MainFlow").Nodes.OfType<IMobileScreen>().Named("Login"); s.AnonymousAccess = false; }'}
        self.apply_then_verdict(flow, auditedUnits=["Login"])
        self.allow("MobileFlows.Named(F).Nodes.OfType<IMobileScreen>().Named(Login) touches Login only")
        (self.state / "gate-passes.log").unlink()
        shutil.rmtree(self.run_ / "applies")
        blk = {"code": 'eSpace => { var b = eSpace.MobileFlows.Named("Common").Nodes.OfType<OutSystems.Model.UI.Mobile.IMobileBlock>().Named("Header"); b.Description = "d"; }'}
        self.apply_then_verdict(blk, auditedUnits=["Login"])
        self.deny("a block reached through its flow is Header", "Header")

    def test_a_basic_type_handle_read_as_a_value_keeps_the_apply_precise(self):
        self.at_merge(2)
        typed = {"code": 'eSpace => { var b = eSpace.MobileFlows.Named("Common").Nodes.OfType<IMobileBlock>().Named("Header"); '
                         'var p = b.CreateInputParameter("X"); p.DataType = eSpace.TextType; var q = b.CreateInputParameter("Y"); q.DataType = eSpace.BooleanType; }'}
        self.apply_then_verdict(typed, auditedUnits=["Header"])
        self.allow("eSpace.TextType / BooleanType as a DataType value does not widen the apply")

    def test_anything_done_to_a_basic_type_handle_stays_wide(self):
        self.at_merge(2)
        for text in ('eSpace => { eSpace.Screens.Named("Login").Title = "t"; eSpace.TextType.Delete(); }',
                     'eSpace => { eSpace.Screens.Named("Login").Title = "t"; eSpace.TextType = null; }',
                     'eSpace => { eSpace.Screens.Named("Login").Title = "t"; var e = eSpace.TextTypes; }'):
            with self.subTest(text=text[-30:]):
                self.apply_then_verdict({"code": text}, auditedUnits=["Login"])
                self.deny("a member access, an assignment or another name is not a type read", "reviewedApplies")

    def test_other_uses_of_mobileflows_stay_wide(self):
        self.at_merge(2)
        walk = {"code": 'eSpace => { foreach (var s in eSpace.MobileFlows.Named("MainFlow").Nodes.OfType<IMobileScreen>()) s.AnonymousAccess = true; }'}
        self.apply_then_verdict(walk, auditedUnits=["Login", "Header"])
        self.deny("a walk over a flow's screens is not scoped", "reviewedApplies")

    def test_unit_names_with_regex_characters_are_plain_strings(self):
        self.at_merge(2, hist=shrinking(1))
        self.fresh_state(units=("Scr(1)", "a.b", "a|b", ".*", "[x]"), hist=shrinking(1))
        self.apply_then_verdict({"code": 'eSpace => { eSpace.Screens.Named("a.b").AddRole(r); }'}, auditedUnits=["a|b"])
        self.deny("a.b is not covered by a|b", "a.b")
        self.verdict(self.passes() + 1, auditedUnits=["a.b"])
        self.allow()

    def test_a_merge_with_only_inert_applies_needs_no_security_return(self):
        self.at_merge(2)
        for p in self.run_.glob("security-*.json"):
            p.unlink()
        time.sleep(0.05)
        self.post(APPLY, INERT)
        self.allow("only an inert apply since the last merge: nothing to audit")

    def test_any_widget_only_edit_is_inert_but_not_one_that_names_data_or_logic(self):
        inert = {"code": 'eSpace => { var t = eSpace.GetAllDescendantsOfType<ITableRecords>().First(); t.ShowHeader = false; }'}
        for label, code in {"binds a session value": 'eSpace => { var e = eSpace.GetAllDescendantsOfType<IExpression>().First(); e.Value = "Session.Name"; }',
                            "creates a logic node": 'eSpace => { var n = eSpace.ServerActions.Named("Header").CreateNode<OutSystems.Model.Logic.Nodes.IAssignNode>(); n.Label = "x"; }',
                            "names a user": 'eSpace => { var e = eSpace.GetAllDescendantsOfType<IExpression>().First(); e.Value = "User.Name"; }'}.items():
            with self.subTest(label):
                self.post(APPLY, {"code": code})
                time.sleep(0.05)
                self.deny(label, "Security return")
                shutil.rmtree(self.run_ / "applies")
        self.post(APPLY, inert)
        self.allow("a widget property that is not on the fast-path list, naming no data or logic")

    def test_claiming_fast_path_in_the_ledger_does_not_help(self):
        self.at_merge(2)
        self.apply_then_verdict(LOGIN, auditedUnits=[])
        w(self.run_ / "ledger.json", {"fastPathed": [{"apply": 1, "condition": "Width only"}], "history": shrinking(1)})
        self.deny("fast-path claim on a role apply")

    def test_only_applies_since_the_last_confirmed_merge_count(self):
        self.post(APPLY, LOGIN)
        self.state.mkdir()
        (self.state / "gate-passes.log").write_text(f"1 {time.time():.3f}\n")
        self.post(OMLMERGE, response={"merged": True})
        w(self.run_ / "ledger.json", {"history": [["a"]]})
        time.sleep(0.05)
        self.verdict(2, auditedUnits=[])
        self.allow("the Login apply belongs to merge 1")
        self.post(OMLMERGE, response={"merged": True})
        w(self.run_ / "ledger.json", {"history": [["a"], []]})
        time.sleep(0.05)
        self.post(APPLY, LOGIN)
        time.sleep(0.05)
        self.verdict(3, auditedUnits=[])
        self.deny("a new Login apply since the last merge", "Login")

    def test_an_apply_before_a_refused_merge_still_needs_coverage(self):
        self.at_merge(2)
        time.sleep(0.05)
        self.post(APPLY, LOGIN)
        self.post(OMLMERGE, response={"merged": False})  # refused: the Login apply is still unmerged
        time.sleep(0.05)
        self.post(APPLY, INERT)
        time.sleep(0.05)
        self.verdict(2, auditedUnits=["Header"])
        self.deny("Login was never covered", "Login")

    def test_unreadable_apply_record_blocks(self):
        self.post(APPLY, INERT)
        (self.run_ / "applies" / "1.json").write_text("not json")
        self.verdict()
        self.deny("unreadable apply")

    def test_non_numeric_apply_name_blocks(self):
        (self.run_ / "applies").mkdir()
        (self.run_ / "applies" / "notes.json").write_text("{}")
        self.verdict()
        self.deny("applies/notes.json")


class OtherAnalysts(GateCase):
    def put(self, typ, tid, findings=None, **extra):
        (self.run_ / "returns").mkdir(exist_ok=True)
        w(self.run_ / "returns" / f"{typ}-{tid}.json",
          {"role": typ.split("-", 1)[1].rsplit("-analyst", 1)[0], "auditedUnits": [], "findings": findings or [],
           "capturedBy": "hook", "agentType": typ, **extra})

    def test_security_finding_from_a_ui_or_logic_analyst_blocks(self):
        for typ in ["t2r-logic-analyst", "t2r-ui-analyst"]:
            self.verdict()
            self.put(typ, "toolu_1", [{"unit": "Login", "severity": "security", "defect": "password in log"}])
            self.deny(typ, typ)
            (self.run_ / "returns" / f"{typ}-toolu_1.json").unlink()

    def test_a_clean_rerun_of_that_analyst_clears_it(self):
        self.verdict()
        self.put("t2r-ui-analyst", "toolu_1", [{"unit": "Login", "severity": "security", "defect": "x"}])
        self.deny("ui analyst", "Re-running")
        time.sleep(0.05)
        self.put("t2r-ui-analyst", "toolu_2", [])
        self.allow("later clean return of the same analyst")

    def test_a_fix_the_next_security_audit_covers_clean_clears_it(self):
        self.put("t2r-logic-analyst", "toolu_1", [{"unit": "Login", "severity": "security", "defect": "password over-fetch"}])
        self.apply_then_verdict(LOGIN)
        self.allow("an apply changed Login after the return and the Security audit after it covers Login clean")

    def test_a_fix_applied_while_that_analyst_ran_clears_it(self):
        launched = time.time()
        self.apply_then_verdict(LOGIN)           # the fix and its clean Security audit, both before the stale return comes back
        time.sleep(0.05)
        self.put("t2r-logic-analyst", "toolu_1", [{"unit": "Login", "severity": "security", "defect": "password over-fetch"}],
                 launchedAt=launched)
        self.allow("the analyst read the state before the fix: the apply after its launch and the clean audit close it")
        self.put("t2r-logic-analyst", "toolu_1", [{"unit": "Login", "severity": "security", "defect": "password over-fetch"}])
        self.deny("without a launch time the return time is the reference: no apply after it", "open security finding")

    def test_an_apply_to_another_unit_does_not_clear_it(self):
        self.put("t2r-logic-analyst", "toolu_1", [{"unit": "Login", "severity": "security", "defect": "password over-fetch"}])
        self.apply_then_verdict({"code": 'eSpace => { eSpace.Screens.Named("Header").Title = "t"; }'})
        self.deny("no apply changed Login since the finding", "open security finding")

    def test_a_warning_in_another_return_passes(self):
        self.verdict()
        self.put("t2r-ui-analyst", "toolu_2", [{"unit": "Login", "severity": "warning", "defect": "x"}])
        self.allow("only security and (for the Logic and UI analysts) error findings are gated here")

    def test_a_logic_error_is_fixed_or_contested_before_a_merge(self):
        self.verdict()
        self.put("t2r-logic-analyst", "toolu_1", [{"unit": "Login", "severity": "error", "kind": "breaks", "defect": "raises for every caller"}])
        self.deny("an error nobody fixed or contested", "contested:")
        (self.run_ / "changelog.md").write_text("contested: Login - the condition is the Traditional one, runtime probe reads/9\n", encoding="utf-8")
        self.allow("contested with its evidence")

    def test_a_change_log_line_for_a_longer_unit_name_does_not_answer_for_a_shorter_one(self):
        # `contested: login_edit` does not satisfy the check for `Login` (no substring match)
        self.verdict()
        self.put("t2r-logic-analyst", "toolu_1", [{"unit": "Login", "severity": "error", "kind": "breaks", "defect": "raises for every caller"}])
        (self.run_ / "changelog.md").write_text("contested: Login_Edit - not this unit\nuncontested: Login - not a contest\n", encoding="utf-8")
        self.deny("only other units are contested", "contested:")
        (self.run_ / "changelog.md").write_text("contested: Login_Edit - not this unit\n- contested: Login - the Traditional condition\n", encoding="utf-8")
        self.allow("a bulleted line that names exactly Login")

    def test_fixed_and_left_lines_name_the_unit_exactly(self):
        self.put("t2r-logic-analyst", "toolu_1", [{"unit": "Login", "severity": "error", "defect": "two breaks"}])
        time.sleep(0.05)
        self.post(APPLY, LOGIN)
        time.sleep(0.05)
        self.verdict(1, auditedUnits=["Login"])
        (self.run_ / "changelog.md").write_text("fixed: Login_Edit - another unit\nunfixed: Login - not a fix line\nleft: Login2 - another unit\n", encoding="utf-8")
        self.deny("no line is for Login itself", "fixed:")
        (self.run_ / "changelog.md").write_text("fixed: Login_Edit - another unit\nfixed: Login - the upload sends the file\n", encoding="utf-8")
        self.allow("a fixed line for Login itself")

    def test_a_traditional_answer_names_the_unit_exactly(self):
        self.verdict()
        self.put("t2r-logic-analyst", "toolu_1", [{"unit": "Login", "severity": "warning", "defect": "x", "needsTraditional": "what does the Traditional Login do?"}])
        (self.run_ / "changelog.md").write_text("traditional: Login_Edit - something else\n", encoding="utf-8")
        self.deny("the answer is for another unit", "needsTraditional")
        (self.run_ / "changelog.md").write_text("traditional: Login - it signs the user in\n", encoding="utf-8")
        self.allow("the question is answered")

    def test_a_logic_error_that_an_apply_fixed_after_the_analyst_ran_passes(self):
        self.put("t2r-logic-analyst", "toolu_1", [{"unit": "Login", "severity": "error", "defect": "x"}])
        time.sleep(0.05)
        self.post(APPLY, LOGIN)
        time.sleep(0.05)
        self.verdict(1, auditedUnits=["Login"])
        (self.run_ / "changelog.md").write_text("fixed: Login - the condition no longer raises\n", encoding="utf-8")
        self.allow("an apply changed Login after the finding, the change log says what it fixed, and the Security return covers it")

    def test_an_apply_on_the_unit_without_a_fixed_or_left_line_is_not_enough(self):
        self.put("t2r-logic-analyst", "toolu_1", [{"unit": "Login", "severity": "error", "defect": "two breaks: upload and message"}])
        time.sleep(0.05)
        self.post(APPLY, LOGIN)
        time.sleep(0.05)
        self.verdict(1, auditedUnits=["Login"])
        self.deny("an apply that the change log does not describe", "fixed:")
        (self.run_ / "changelog.md").write_text("fixed: Login - the upload sends the file\nleft: Login - the message needs the runtime check\n", encoding="utf-8")
        self.allow("what was fixed and what was left are both logged")

    def test_a_polish_error_is_never_gated(self):
        self.verdict()
        self.put("t2r-logic-analyst", "toolu_1", [{"unit": "Login", "severity": "error", "kind": "polish", "defect": "x"}])
        self.allow("polish is listed for the report, never a gate")

    def test_rt3_a_rejected_precheck_does_not_block_later_merges(self):
        self.at_merge(2)
        self.put("t2r-security-analyst", "toolu_pre", [{"unit": "Login", "severity": "security", "defect": "proposed lambda leaks"}], phase="precheck")
        time.sleep(0.05)
        self.verdict(2)
        self.allow("RT-3: the proposal was rejected and never applied; the real Security call is clean")

    def test_security_analyst_returns_in_returns_never_count(self):
        self.verdict()
        self.put("t2r-security-analyst", "toolu_1", [{"unit": "Header", "severity": "security", "defect": "x"}])
        self.allow("only security-<k>.json is the Security gate")

    def test_launch_records_and_tester_returns_are_ignored(self):
        self.verdict()
        (self.run_ / "returns").mkdir(exist_ok=True)
        w(self.run_ / "returns" / "launch-a1.json", {"agentId": "a1", "subagent_type": "t2r-ui-analyst", "phase": "merge", "promptSha256": "x"})
        self.put("t2r-runtime-tester", "toolu_9", [{"unit": "Login", "severity": "security", "defect": "x"}])
        self.allow()

    def test_unparsed_other_return_blocks(self):
        self.verdict()
        (self.run_ / "returns").mkdir()
        w(self.run_ / "returns" / "t2r-logic-analyst-toolu_9.json", {"capturedBy": "hook", "agentType": "t2r-logic-analyst", "unparsed": True, "raw": "..."})
        self.deny("unparsed analyst return", "could not be parsed")

    def test_returns_older_than_the_previous_merge_are_ignored(self):
        self.put("t2r-logic-analyst", "toolu_1", [{"unit": "Login", "severity": "security", "defect": "x"}])
        time.sleep(0.05)
        self.at_merge(2)
        self.allow("that return predates merge 1")

    def test_unreadable_return_file_blocks(self):
        self.verdict()
        (self.run_ / "returns").mkdir()
        (self.run_ / "returns" / "t2r-ui-analyst-x.json").write_text("{oops")
        self.deny("corrupt returns file")


class Bounds(GateCase):
    def run_five(self, with_run_log):
        for n in range(1, 6):
            self.fresh_state(hist=shrinking(n - 1))
            time.sleep(0.05)
            if n > 1:
                self.post(APPLY, INERT)
                time.sleep(0.05)
            self.verdict(n)
            self.allow(f"merge {n}")
            if with_run_log:
                self.post(OMLMERGE, response={"merged": True})

    def test_cap_of_five_with_run_log_working(self):
        self.run_five(True)
        self.fresh_state(hist=shrinking(5))
        time.sleep(0.05)
        self.post(APPLY, INERT)
        time.sleep(0.05)
        self.verdict(6)
        self.deny("merge 6", "cap is 5")

    def test_a_follow_up_segment_gets_five_more_merges_within_the_lifetime_ceiling(self):
        self.run_five(True)
        self.fresh_state(hist=shrinking(5))
        time.sleep(0.05)
        self.post(APPLY, INERT)
        time.sleep(0.05)
        self.verdict(6)
        self.deny("merge 6 with no follow-up", "--follow-up")
        w(self.state / "segments.log", f"5 {time.time():.3f}\n")   # what reset-run --resume --follow-up appends
        seg = {"segment": 2, "mergesBefore": 5, "startedAt": "2000-01-01T10:00:00+00:00", "prompt": "fix the menu"}
        self.fresh_state(hist=shrinking(5) + [seg])
        self.allow("merge 1 of the follow-up")
        self.assertEqual(self.passes(), 6)
        # merge 26 of the module: the lifetime ceiling, whatever the segment says
        w(self.state / "gate-passes.log", "".join(f"{k} {time.time():.3f}\n" for k in range(1, 26)))
        w(self.state / "segments.log", f"5 1\n24 {time.time():.3f}\n")
        self.fresh_state(hist=shrinking(22) + [seg] + [[] for _ in range(3)])
        time.sleep(0.05)
        self.post(APPLY, INERT)   # a new apply: not a retry of the last allow
        self.deny("merge 26", "lifetime ceiling is 25")
        w(self.state / "segments.log", "garbage\n")
        self.deny("an unreadable segments.log fails closed")

    def test_failing_run_log_does_not_disable_the_cap(self):
        self.run_five(False)
        self.assertFalse((self.run_ / "merges.log").exists())
        self.assertEqual(self.passes(), 5)
        self.fresh_state(hist=shrinking(5))
        time.sleep(0.05)
        self.post(APPLY, INERT)
        time.sleep(0.05)
        self.verdict(6)
        self.deny("merge 6 although merges.log is missing", "cap is 5")

    def test_rt1_deleting_or_recreating_the_run_folder_does_not_reset_the_cap(self):
        self.run_five(True)
        shutil.rmtree(self.run_)  # what a reset-run without --new-run, mv t2r-runs/M_1/run or rm -r would do
        self.run_.mkdir()
        self.fresh_state()
        self.post(APPLY, INERT)
        time.sleep(0.05)
        self.verdict(1)
        self.fresh_state(hist=shrinking(5))
        self.deny("RT-1: five merges are on record outside the run folder", "cap is 5")

    def test_emptied_merges_log_does_not_reset_the_cap(self):
        self.run_five(True)
        (self.run_ / "merges.log").write_text("")
        self.fresh_state(hist=shrinking(5))
        time.sleep(0.05)
        self.post(APPLY, INERT)
        time.sleep(0.05)
        self.verdict(6)
        self.deny("merge 6 although merges.log was emptied", "cap is 5")

    def test_both_logs_emptied_by_a_deliberate_write_is_not_stopped_by_the_gate(self):
        # Honest limit: the gate trusts t2r-runs/M_1/state/gate-passes.log. file_guard stops the obvious routes to it;
        # a deliberate interpreter write that does not name the path literally is not detectable.
        self.run_five(True)
        (self.run_ / "merges.log").write_text("")
        (self.state / "gate-passes.log").write_text("")
        self.fresh_state(hist=shrinking(5))
        time.sleep(0.05)
        self.post(APPLY, INERT)
        time.sleep(0.05)
        self.verdict(1)
        self.allow("documented limit")

    def test_blocked_gate_does_not_count_as_a_pass(self):
        self.post(APPLY, LOGIN)   # a change to audit, so a Security return is needed
        time.sleep(0.05)
        self.deny("no verdict")
        self.assertEqual(self.passes(), 0)
        self.verdict()
        self.allow()
        self.assertEqual(self.passes(), 1)

    def test_state_folder_is_outside_the_run_folder(self):
        self.verdict()
        self.allow()
        self.assertTrue((self.state / "gate-passes.log").exists())
        self.assertFalse((self.run_ / "gate-passes.log").exists())

    def test_run_log_failure_is_visible(self):
        (self.run_ / "merges.log").mkdir()
        r = subprocess.run([sys.executable, str(LOG)], input=json.dumps({"tool_name": OMLMERGE}), capture_output=True,
                           text=True, env=env_for(self.root))
        self.assertEqual(r.returncode, 2)
        self.assertIn("run_log", r.stderr)


class History(GateCase):
    def test_history_needs_one_entry_per_completed_merge(self):
        self.at_merge(2, hist=[])
        self.deny("merge 2 with no history", "history has 0 entries")
        self.fresh_state(hist=[["a"]])
        self.allow("one entry")

    def test_merge_one_needs_no_history(self):
        self.verdict()
        self.allow()

    def test_rt9_one_empty_entry_does_not_waive_the_requirement(self):
        self.at_merge(5, hist=[[]])
        self.deny("RT-9: {history: [[]]} at merge 5", "history has 1 entry")

    def test_rt9_all_empty_entries_of_the_right_length_pass(self):
        self.at_merge(4, hist=[[], [], []])
        self.allow("converged: three empty entries for three merges")

    def test_fixed_defect_reappearing_blocks(self):
        self.at_merge(4, hist=[["a", "b", "c"], ["b", "c"], ["a"]])
        self.deny("a came back", "reappeared")

    def test_no_shrink_over_two_iterations_blocks(self):
        self.at_merge(4, hist=[["a", "b"], ["a", "b", "c"], ["a", "b", "c"]])
        self.deny("no key closed twice", "have not shrunk")

    def test_a_closed_key_is_progress_even_when_a_new_one_appears(self):
        # one defect fixed, then a different one found: the count stays 1, but a key closed each time
        self.at_merge(4, hist=[["a", "b"], ["a", "c"], ["a", "d"]])
        self.allow("b and c closed")
        self.fresh_state(hist=[["d1"], ["d2"], ["d3"]])
        self.allow("one closed per iteration")

    def test_harness_keys_never_count(self):
        self.at_merge(4, hist=[["a", "harness:font"], ["a"], ["a", "harness:font"]])
        w(self.run_ / "runtime-check.json", {"verdict": "pass", "harness": ["harness:font: a request the driver blocked", "harness:x"]})
        self.deny("only a harness key moved", "have not shrunk")
        self.fresh_state(hist=[["a", "b"], ["a", "harness:x"], ["harness:x"]])
        self.allow("a and b closed; the harness key is not a defect")

    def test_a_harness_prefix_check_runtime_did_not_list_is_a_defect(self):
        # the ledger is the manager's: a key named "harness:..." counts unless check-runtime listed it
        self.at_merge(4, hist=[["harness:x"], [], ["harness:x"]])
        self.deny("closed, then open again under a harness: name", "reappeared")
        w(self.run_ / "runtime-check.json", {"verdict": "pass", "harness": ["harness:font: blocked"]})
        self.deny("still not listed by check-runtime", "reappeared")
        w(self.run_ / "runtime-check.json", {"verdict": "pass", "harness": ["harness:x: a request the driver blocked"]})
        self.allow("listed: a harness artefact, not a defect")

    def test_the_bounds_read_only_the_latest_segment(self):
        seg = {"segment": 2, "mergesBefore": 2, "startedAt": "2000-01-01T10:00:00+00:00", "promptAt": "2000-01-01T09:59:00+00:00"}
        self.at_merge(4, hist=[["a", "b"], ["a", "b"], ["a", "b"]])
        self.deny("no shrink in one segment", "have not shrunk")
        self.fresh_state(hist=[["a", "b"], ["a", "b"], seg, ["a", "b"]])
        self.deny("a marker the manager wrote into ledger.json does not open a segment", "have not shrunk")
        w(self.state / "segments.log", f"2 {time.time():.3f}\n")   # what reset-run --resume --follow-up appends
        self.allow("the follow-up starts the bounds again")
        self.fresh_state(hist=[["a"], [], seg, ["a"]])
        self.allow("a key fixed before the follow-up is not a reappearance in it")
        self.fresh_state(hist=[["a"], ["a"], {"x": 1}])
        self.deny("a dict that is not a segment marker", "ledger.json history must be")

    def runtime_sigs(self, hist):
        w(self.run_ / "runtime-check.json", {"verdict": "fail", "signatureHistory": hist})

    def test_a_runtime_key_reappears_only_on_the_same_assertion(self):
        self.at_merge(4, hist=[["screen:Login:enterKey", "b"], ["b"], ["screen:Login:enterKey"]])
        self.runtime_sigs({"screen:Login:enterKey": ["returned false", "timeout waiting for #home"]})
        self.allow("another assertion of the same behaviour failed: a new defect, not a reappearance")
        self.runtime_sigs({"screen:Login:enterKey": ["returned false", "returned false"]})
        self.deny("the same assertion failed again", "reappeared")
        (self.run_ / "runtime-check.json").unlink()
        self.deny("no signatures: fail closed", "reappeared")

    def test_a_key_parked_for_the_user_never_reappears(self):
        self.at_merge(4, hist=[["console:Detail", "b"], ["b"], ["console:Detail"]])
        self.runtime_sigs({"console:Detail": ["failed to load", "failed to load"]})
        self.deny("closed, then reported again", "reappeared")
        w(self.run_ / "changelog.md", "needs-user: console:Detail \u2014 the server-side validation message, as in Traditional\n")
        self.allow("parked for the user: not a fix that came undone")

    def test_shrink_in_last_iteration_passes(self):
        self.at_merge(4, hist=[["a", "b"], ["a", "b", "c"], ["a", "b"]])
        self.allow("shrank in the last iteration")

    def test_still_open_defect_passes(self):
        self.at_merge(3, hist=[["a", "b"], ["a"]])
        self.allow()


# CSS-only applies (t2r_tools.css_only): theme / screen / block StyleSheet, widget style properties and style attributes set to literals.
THEME_CSS = 'eSpace => { var t = eSpace.Themes.Named("Theme1"); t.StyleSheet += ".Session-banner { color: #c00; } .login-Password-input { width: 100%; }"; }'
SCREEN_CSS = ('eSpace => { var s = eSpace.MobileFlows.Named("MainFlow").Nodes.OfType<IMobileScreen>().Named("Login"); '
              's.StyleSheet = ".x { padding: 4px; }"; }')


def classify(text, units=("Header", "Login")):
    sys.path.insert(0, str(SCRIPTS))
    try:
        import merge_gate, t2r_tools
    finally:
        sys.path.pop(0)
    return merge_gate.classify_apply([text], list(units), t2r_tools.fastpath, t2r_tools._scan, t2r_tools.covers)


class CssOnly(GateCase):
    SEED_APPLY = True   # Login changed and was audited: what a later apply does to that audit is the question

    def test_theme_and_screen_stylesheets_change_no_unit(self):
        for text in (THEME_CSS, SCREEN_CSS,
                     'eSpace => { var t = eSpace.Themes.Named("Theme1"); t.StyleSheet = t.StyleSheet.Replace(".a{}", ".b{}") + "\\n.c { margin: 0; }"; }',
                     'eSpace => { var b = eSpace.MobileFlows.Named("Common").Nodes.OfType<IMobileBlock>().Named("Header"); b.StyleSheet += ".h { top: 0; }"; }'):
            with self.subTest(text=text[:60]):
                self.assertEqual(classify(text), ("fastpath", set(), ["css-only"]))

    def test_a_class_or_style_attribute_with_a_deny_word_in_its_text_is_still_css_only(self):
        for text in ('eSpace => { foreach (var c in eSpace.GetAllDescendantsOfType<IContainer>().Where(w => w.Name == "Box")) c.SetStyleClasses("\\"Session-banner Password\\""); }',
                     'eSpace => { var c = eSpace.GetAllDescendantsOfType<IContainer>().First(w => w.Name == "Box"); var p = c.CreateExtendedProperty(); p.Name = "style"; p.SetValue("\\"color: red; /* Delete */\\""); }'):
            with self.subTest(text=text[:60]):
                self.assertEqual(classify(text)[0], "fastpath")
                self.assertEqual(classify(text)[2], ["css-only"])

    def test_css_that_loads_or_runs_something_is_audited(self):
        for css in ('.a { background: url(https://cdn.example/x.png); }', '.a { background: url(\\"//cdn.example/x.png\\"); }',
                    '@import \\"x.css\\";', '@\\\\69mport \\"x.css\\";', '.a { width: expression(alert(1)); }',
                    ".a { background: url(javascript:alert(1)); }", ".a { behavior: url(x.htc); }", ".a { -moz-binding: url(x.xml#b); }",
                    "</style><script>alert(1)</script>"):
            with self.subTest(css=css):
                kind = classify('eSpace => { eSpace.Themes.Named("Theme1").StyleSheet += "' + css + '"; }')[0]
                self.assertNotEqual(kind, "fastpath")
        self.assertNotEqual(classify('eSpace => { var w = eSpace.GetAllDescendantsOfType<IContainer>().First(); w.CustomStyle = "background: url(http://x/y.png)"; }')[0],
                            "fastpath", "the whitelist's CustomStyle gets the same CSS check")

    def test_a_deny_word_outside_style_text_is_audited(self):
        for label, text in {
                "aggregate filter": 'eSpace => { var s = eSpace.Screens.Named("Login"); s.StyleSheet = ".a{}"; s.Aggregates.Named("GetX").CreateFilter("Session.X"); }',
                "assign": 'eSpace => { var a = eSpace.ServerActions.Named("Login"); foreach (var n in a.Nodes.OfType<IAssignNode>()) n.Assignments.First().SetValue("Session.Password"); }',
                "class expression": 'eSpace => { var c = eSpace.GetAllDescendantsOfType<IContainer>().First(); c.SetStyleClasses("If(Session.IsAdmin, \\"a\\", \\"b\\")"); }',
                "onclick attribute": 'eSpace => { var c = eSpace.GetAllDescendantsOfType<IContainer>().First(); var p = c.CreateExtendedProperty(); p.Name = "onclick"; p.SetValue("\\"x()\\""); }',
                "mixed with a server action": 'eSpace => { eSpace.Themes.Named("Theme1").StyleSheet += ".a{}"; var a = eSpace.ServerActions.Named("Login"); a.Nodes.OfType<IIfNode>().First().SetCondition("True"); }'}.items():
            with self.subTest(label):
                self.assertNotEqual(classify(text)[0], "fastpath")

    def test_a_css_only_apply_after_the_audit_does_not_make_it_stale_and_a_logic_apply_does(self):
        self.verdict(auditedUnits=["Login"])
        time.sleep(0.05)
        self.post(APPLY, {"code": THEME_CSS})
        self.allow("the theme CSS changed no unit: the audit of Login still stands")
        w(self.run_ / "ledger.json", {"history": [["a"]]})
        time.sleep(0.05)
        self.post(APPLY, LOGIN)
        self.deny("a role change after the audit", "older than the last")

    def test_gate_check_and_changed_units_say_css_only(self):
        self.verdict(auditedUnits=["Login"])
        time.sleep(0.05)
        self.post(APPLY, {"code": SCREEN_CSS})
        env = {**env_for(self.root), "T2R_GATE_DRYRUN": "1"}
        r = subprocess.run([sys.executable, str(SCRIPTS / "t2r_tools.py"), "gate-check"], capture_output=True, text=True, env=env)
        body = json.loads(r.stdout)
        self.assertTrue(body["wouldAllow"], body)
        self.assertIn("css-only", body["noAudit"])
        r = subprocess.run([sys.executable, str(SCRIPTS / "t2r_tools.py"), "changed-units"], capture_output=True, text=True, env=env_for(self.root))
        rows = json.loads(r.stdout)["applies"]
        self.assertEqual((rows[-1]["kind"], rows[-1]["reasons"]), ("fastpath", ["css-only"]))


# Layout-only applies (t2r_tools.layout_only): positions moved on the canvas and nothing else.
NODE_MOVE = ('eSpace => {\n  var a = eSpace.ServerActions.Named("Item_OnCheckSrv");\n'
              '  var gate = a.Nodes.OfType<OutSystems.Model.Logic.Nodes.IIfNode>().First(n => n.Label == "Role gate");\n'
              '  var raise = gate.FalseTarget;\n  raise.VerticalPosition = raise.VerticalPosition + 700;\n}')


class LayoutOnly(GateCase):
    SEED_APPLY = True

    def test_a_node_move_changes_no_unit_although_its_lookup_label_says_role(self):
        # fastpath refuses it (a Position set to an expression, and the word Role in a literal); the move itself reaches no data
        self.assertEqual(classify(NODE_MOVE), ("fastpath", set(), ["layout-only"]))
        sys.path.insert(0, str(SCRIPTS))
        try:
            import t2r_tools
        finally:
            sys.path.pop(0)
        self.assertFalse(t2r_tools.fastpath(NODE_MOVE)["fastPath"], "the whitelist alone does not take it, which is why layout_only exists")

    def test_literals_and_offsets_in_either_direction_change_no_unit(self):
        # the whitelist already takes a literal or a compound offset; the offset written out (x = x + n) is what layout_only adds
        for text in ('eSpace => { var n = eSpace.ServerActions.Named("Login").Nodes.First(); n.HorizontalPosition = 3200; n.VerticalPosition = -40; }',
                     'eSpace => { foreach (var n in eSpace.ServerActions.Named("Login").Nodes) n.VerticalPosition += 500; }'):
            with self.subTest(text=text[:70]):
                self.assertEqual(classify(text)[:2], ("fastpath", set()))
        for text in ('eSpace => { foreach (var n in eSpace.ServerActions.Named("Login").Nodes) n.VerticalPosition = n.VerticalPosition - 500; }',
                     'eSpace => { foreach (var n in eSpace.ServerActions.Named("Login").Nodes) n.VerticalPosition = n.VerticalPosition + 500; }'):
            with self.subTest(text=text[:70]):
                self.assertEqual(classify(text), ("fastpath", set(), ["layout-only"]))

    def test_anything_beyond_a_plain_move_is_audited(self):
        for label, text in {
                "position from a variable": 'eSpace => { var a = eSpace.ServerActions.Named("Login"); var d = a.Nodes.Count(); a.Nodes.First().VerticalPosition = d; }',
                "position from another property": 'eSpace => { var n = eSpace.ServerActions.Named("Login").Nodes.First(); n.VerticalPosition = n.HorizontalPosition + 5; }',
                "offset from another node": 'eSpace => { var a = eSpace.ServerActions.Named("Login"); a.Nodes.First().VerticalPosition = a.Nodes.Last().VerticalPosition + 5; }',
                "a position and a label": 'eSpace => { var n = eSpace.ServerActions.Named("Login").Nodes.First(); n.VerticalPosition = 10; n.Label = "x"; }',
                "a position and a condition": 'eSpace => { var a = eSpace.ServerActions.Named("Login"); var i = a.Nodes.OfType<IIfNode>().First(); i.VerticalPosition = 10; i.SetCondition("True"); }',
                "a position and a delete": 'eSpace => { var a = eSpace.ServerActions.Named("Login"); a.Nodes.Last().VerticalPosition = 10; a.Nodes.First().Delete(); }',
                "a position and a new node": 'eSpace => { var a = eSpace.ServerActions.Named("Login"); a.Nodes.First().VerticalPosition = 10; a.CreateNode<IStartNode>(); }',
                "a deny word in the code": 'eSpace => { var r = eSpace.ServerActions.Named("Login").Nodes.OfType<IRaiseExceptionNode>().First(); r.Role.VerticalPosition = 10; }',
                "a position through a call": 'eSpace => { eSpace.ServerActions.Named("Login").Nodes.First().Move().VerticalPosition = 10; }',
                "a tuple assignment": 'eSpace => { var n = eSpace.ServerActions.Named("Login").Nodes.First(); (n.VerticalPosition, n.Label) = (10, "x"); }',
                # the type-argument stripping must not swallow a comparison: `< 100 && n.Foo >` is not a type argument list
                "a member inside a comparison": 'eSpace => { foreach (var n in eSpace.ServerActions.Named("Login").Nodes) { if (n.VerticalPosition < 100 && n.Anything > 2) { n.VerticalPosition = 5; } } }',
                "a member between two comparisons": 'eSpace => { foreach (var n in eSpace.ServerActions.Named("Login").Nodes) { var a = n.VerticalPosition < 1; var q = n.Secret; var b = 2 > 1; n.VerticalPosition = 5; } }',
                "no position at all": 'eSpace => { var n = eSpace.ServerActions.Named("Login").Nodes.First(); var l = n.Label; }'}.items():
            with self.subTest(label):
                self.assertNotEqual(classify(text)[2], ["layout-only"])

    def test_a_layout_only_apply_after_the_audit_does_not_make_it_stale(self):
        self.verdict(auditedUnits=["Login"])
        time.sleep(0.05)
        self.post(APPLY, {"code": NODE_MOVE})
        self.allow("a move on the canvas changed no unit: the audit of Login still stands")


# Theme CSS applies from a real Reactive run (eSpace.MobileThemes; the stylesheet read with or without .ToString(); an idempotency guard
# that throws an Exception with a literal message). Each was once scoped as wide ("reaches `MobileThemes`") and audited.
REAL_THEME_APPLIES = [
    'eSpace => { var t = eSpace.MobileThemes.Named("PortalApp"); var s = t.StyleSheet; var n = s.Replace("url(/PortalApp/img/", "url(img/").Replace("url(/PortalApp/", "url("); if (n == s) { throw new Exception("T2R-READ: stylesheet unchanged"); } t.StyleSheet = n; }',
    '//@t2r:file=C:/p/t2r-runs/M_1/run/gen/72-fix-Parity8.cs\neSpace => {\n var t = eSpace.MobileThemes.Named("PortalApp");\n var s0 = t.StyleSheet;\n'
    ' if (s0.Contains("t2r parity 8")) { throw new Exception("T2R-READ: css 8 already present"); }\n s0 = s0.Replace(".layout-login-remember label { line-height: 21px; }\\n", "");\n'
    ' var css = "\\n/* t2r parity 8 */\\n"\n  + ".center-align.phone-display-block { align-content: flex-start; flex-wrap: wrap; }\\n"\n'
    '  + "form.form-top label.OSInline[style*=\\"50%\\"] { width: 50% !important; }\\n"\n  + ".card-bottom.ph > div.OSInline:has(> button.Is_Default) { padding-right: 0; margin-right: 8px; }\\n"\n'
    '  + ".layout-login-remember { height: 24px !important; box-sizing: border-box; }\\n";\n t.StyleSheet = s0 + css;\n}\n',
    'eSpace => { var th = eSpace.MobileThemes.Named("PortalApp"); var css = th.StyleSheet.ToString(); var bad = ".center-align.phone-display-block { align-content: flex-start; flex-wrap: wrap; }"; if (!css.Contains(bad)) throw new Exception("rule not found"); th.StyleSheet = css.Replace(bad, ".center-align.phone-display-block { align-content: flex-start; }"); }',
    'eSpace => { var th = eSpace.MobileThemes.Named("PortalApp"); var css = th.StyleSheet.ToString(); if (!css.Contains("t2r parity 11")) throw new Exception("module is not at the expected state"); th.StyleSheet = css + "\\n/* t2r parity 12 */\\n.feedback-message-wrapper .feedback-message { position: relative; left: auto; right: auto; }\\n"; }',
    'eSpace => { var th = eSpace.MobileThemes.Named("PortalApp"); var css = th.StyleSheet.ToString(); if (!css.Contains("t2r parity 14")) throw new Exception("module is not at the expected state"); th.StyleSheet = css + "\\n/* t2r parity 15 */\\n@media (min-width: 768px) { .feedback-message-wrapper .feedback-message.feedback-message-autoclose { animation: feedbackMessageSlideDownThenUp 5s ease-in-out forwards; } }\\n"; }',
]
MOBILE_CSS = 'eSpace => { var t = eSpace.MobileThemes.Named("App"); var s = t.StyleSheet.ToString(); if (s.Contains("m1")) { throw new Exception("T2R-READ: m1 there"); } t.StyleSheet = s + "\\n/* m1 */ .a { color: red; }"; }'


class PublishAfterARefusedMerge(GateCase):
    """publish_gate asks for a getDataExposure read after the last merge. run_log logs every omlMerge, a refused one (merged=false)
    included, and that one changed nothing: it must not ask for another read."""
    PUBLISH = {"tool_name": "mcp__servicestudio__omlPublish", "tool_input": {}}

    def setUp(self):
        super().setUp()
        (self.run_ / "dumps" / "reactive").mkdir(parents=True)

    def merge_line(self, merged, ago=0):
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - ago))   # run_log's format: local time, seconds
        with open(self.run_ / "merges.log", "a", encoding="utf-8") as f:
            f.write(f"{stamp}\tapplies=1\tmerged={merged}\n")

    def exposure(self):
        with open(self.run_ / "decision-log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"tool": "mcp__servicestudio__getDataExposure", "t": time.time(), "failed": False}) + "\n")

    def publish(self):
        return self.gate(self.PUBLISH)

    def test_a_refused_merge_after_the_read_needs_no_new_read(self):
        self.merge_line("true", ago=5)
        self.exposure()
        time.sleep(0.05)
        self.merge_line("false")                     # the host refused it: the module is as the read saw it
        rc, err = self.publish()
        self.assertEqual(rc, 0, err)
        time.sleep(0.05)
        self.merge_line("unknown")                   # a merge that may have changed the module (the gate counts it as one)
        rc, err = self.publish()
        self.assertEqual(rc, 2, err)
        self.assertIn("after the last merge", err)

    def test_a_read_before_the_real_merge_still_blocks_when_a_refused_one_follows(self):
        self.exposure()
        time.sleep(0.05)
        self.merge_line("true")                      # the stamp has whole seconds: it is rounded up, so a read in that second fails closed
        self.merge_line("false")
        rc, err = self.publish()
        self.assertEqual(rc, 2, err)
        self.assertIn("getDataExposure", err)

    def test_only_refused_merges_need_no_read(self):
        self.merge_line("false")
        rc, err = self.publish()
        self.assertEqual(rc, 0, err)


class MobileThemeCss(unittest.TestCase):
    def test_real_theme_applies_are_css_only(self):
        for text in REAL_THEME_APPLIES:
            with self.subTest(text=text[:90]):
                self.assertEqual(classify(text), ("fastpath", set(), ["css-only"]))
        for text in ('eSpace => { var t = eSpace.DefaultMobileTheme; }',):
            self.assertNotEqual(classify(text)[2], ["css-only"], "a read alone sets no style text")
        self.assertEqual(classify('eSpace => { var s = eSpace.MobileThemes.Named("A").StyleSheet; var i = s.IndexOf(".x"); '
                                  'eSpace.MobileThemes.Named("A").StyleSheet = s.Substring(0, i).Trim() + ".y { top: 0; }"; }')[2], ["css-only"])

    def test_new_only_in_a_literal_guard_throw(self):
        for label, text in {
                "a new object": MOBILE_CSS.replace('var s =', 'var l = new List<string>(); var s ='),
                "a new array": MOBILE_CSS.replace('var s =', 'var l = new[] { "a" }; var s ='),
                "new outside a throw": MOBILE_CSS.replace('throw new Exception("T2R-READ: m1 there");', 'var e = new Exception("x");'),
                "a throw of a variable": MOBILE_CSS.replace('throw new Exception("T2R-READ: m1 there")', 'throw new Exception(s)'),
                "a throw of a built message": MOBILE_CSS.replace('throw new Exception("T2R-READ: m1 there")', 'throw new Exception("x" + s.Length)'),
                "an interpolated message": MOBILE_CSS.replace('throw new Exception("T2R-READ: m1 there")', 'throw new Exception($"x{s}")'),
                "another exception type": MOBILE_CSS.replace('new Exception(', 'new ArgumentException('),
                "a theme edit plus a logic edit": MOBILE_CSS.replace('} t.StyleSheet', '} eSpace.ServerActions.Named("Login").Nodes.OfType<IIfNode>().First().SetCondition("True"); t.StyleSheet'),
                "a theme edit plus a role": MOBILE_CSS.replace('} t.StyleSheet', '} eSpace.Screens.Named("Login").AddRole(r); t.StyleSheet'),
                "a theme property that is not style": MOBILE_CSS.replace('t.StyleSheet = s +', 't.Description = s; t.StyleSheet = s +'),
                "the default theme replaced": MOBILE_CSS.replace('t.StyleSheet = s +', 'eSpace.DefaultMobileTheme = t; t.StyleSheet = s +'),
                "css that loads from a host": MOBILE_CSS.replace('.a { color: red; }', '.a { background: url(https://x.example/a.png); }'),
                "a deny word in a guard message": MOBILE_CSS.replace('"T2R-READ: m1 there"', '"Session Password"')}.items():
            with self.subTest(label):
                self.assertNotEqual(classify(text)[0], "fastpath")

    def test_gen_css_writes_a_css_only_lambda_and_refuses_css_the_fast_path_would_not_take(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (run_of(root)).mkdir()
            css, rm = root / "a.css", root / "r.css"
            css.write_text('.a { color: red; }\n@media (min-width: 768px) { .b { width: 50%; } }\nform label[style*="50%"] { width: 50% !important; }\n', encoding="utf-8")
            rm.write_text(".old { top: 1px; }\n", encoding="utf-8")
            tools = str(SCRIPTS / "t2r_tools.py")
            for extra in ([], ["--remove-file", str(rm)], ["--traditional"]):
                r = subprocess.run([sys.executable, tools, "gen-css", "--theme", "App", "--marker", "p1", "--css-file", str(css), *extra],
                                   capture_output=True, text=True, env=env_for(root))
                self.assertEqual(r.returncode, 0, r.stderr)
                body = json.loads(r.stdout)
                self.assertTrue(body["code"].startswith("//@t2r:file="))
                code = Path(body["file"]).read_text(encoding="utf-8")
                self.assertEqual(Path(body["file"]).parent.name, "gen")
                self.assertEqual(classify(code), ("fastpath", set(), ["css-only"]), code)
                self.assertIn("eSpace.Themes.Named" if extra == ["--traditional"] else "eSpace.MobileThemes.Named", code)
                self.assertIn('width: 50% !important', code)
            css.write_text(".a { background: url(https://cdn.example/x.png); }", encoding="utf-8")
            r = subprocess.run([sys.executable, tools, "gen-css", "--theme", "App", "--marker", "p2", "--css-file", str(css), "--print"],
                               capture_output=True, text=True, env=env_for(root))
            self.assertEqual(r.returncode, 2)
            self.assertIn("url(https:", r.stderr)
            r = subprocess.run([sys.executable, tools, "gen-css", "--theme", "App", "--marker", "*/ x", "--css-file", str(css), "--print"],
                               capture_output=True, text=True, env=env_for(root))
            self.assertEqual(r.returncode, 2, "a marker that could close the CSS comment")


class StyleBlock(unittest.TestCase):
    """gen-css --layout: one pass's CSS in a new style-only block (a new file every publish serves); the gate reads it as CSS only."""
    CSS = '.t2r-hform.t2r-hform textarea { height: 69px; }\nform label[style*="50%"] { width: 50% !important; }\n'

    def setUp(self):
        sys.path.insert(0, str(SCRIPTS))
        import style_block
        self.sb = style_block

    def test_the_built_lambda_parses_back_and_is_a_css_only_fast_path(self):
        code = self.sb.build("T2RStyles", [("Common", "Layout"), ("Layouts", "LayoutBlank")], self.CSS)
        self.assertEqual(self.sb.parse(code), {"block": "T2RStyles", "flow": "Common", "css": self.CSS,
                                               "layouts": [("Common", "Layout"), ("Layouts", "LayoutBlank")]})
        self.assertEqual(classify(code), ("fastpath", set(), ["css-only style block"]))
        self.assertIn("inst1.SourceBlock = blk;", code)

    def test_any_change_to_the_generated_text_is_audited_as_usual(self):
        code = self.sb.build("T2RStyles2", [("Common", "Layout")], self.CSS)
        for label, text in {
                "an extra statement": code.replace(" inst0.SourceBlock = blk;", ' inst0.SourceBlock = blk; eSpace.Screens.Named("Login").AddRole(r);'),
                "another description": code.replace("It renders nothing.", "It renders data."),
                "a block not named T2RStyles": code.replace('"T2RStyles2"', '"Header"'),
                "a second StyleSheet": code.replace(" var lay0", ' eSpace.MobileThemes.Named("App").StyleSheet = "x"; var lay0'),
                "css that loads from a host": self.sb.build("T2RStyles", [("Common", "Layout")], ".a { background: url(https://x.example/a.png); }"),
                "css that imports": self.sb.build("T2RStyles", [("Common", "Layout")], "@import 'https://x.example/a.css';")}.items():
            with self.subTest(label):
                self.assertNotEqual(classify(text)[2], ["css-only style block"])
                if label.startswith("css"):
                    self.assertIsNotNone(self.sb.parse(text))   # the shape is right: the CSS check refuses it
                else:
                    self.assertIsNone(self.sb.parse(text))

    def test_bad_names_and_empty_css_are_refused(self):
        for args in (("Header", [("Common", "Layout")], "a{}"), ("T2RStyles", [], "a{}"), ("T2RStyles", [("Common", 'L"x')], "a{}"),
                     ("T2RStyles", [("Common", "Layout")], "  "), ("T2RStyles1", [("Common", "Layout")], "a{}")):
            with self.assertRaises(ValueError, msg=args):
                self.sb.build(*args)

    def test_gen_css_layout_saves_the_next_block_and_refuses_css_the_gate_would_not_take(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            run = run_of(root)
            (run / "applies").mkdir(parents=True)
            css = root / "a.css"
            css.write_text(self.CSS, encoding="utf-8")
            tools = str(SCRIPTS / "t2r_tools.py")
            gen = lambda *extra: subprocess.run([sys.executable, tools, "gen-css", "--css-file", str(css), *extra],
                                                capture_output=True, text=True, env=env_for(root))
            r = gen("--layout", "Common\\Layout", "--layout", "Layouts/LayoutBlank")
            self.assertEqual(r.returncode, 0, r.stderr)
            code = Path(json.loads(r.stdout)["file"]).read_text(encoding="utf-8")
            self.assertEqual(self.sb.parse(code)["block"], "T2RStyles")
            self.assertEqual(self.sb.parse(code)["layouts"], [("Common", "Layout"), ("Layouts", "LayoutBlank")])
            (run / "applies" / "1.json").write_text(json.dumps({"input": {"code": code}}))   # what run_log keeps
            r = gen("--layout", "Layout", "--print")
            self.assertEqual((r.returncode, self.sb.parse(r.stdout)["block"]), (0, "T2RStyles2"), r.stderr)
            # a second run of the module: the blocks an earlier run made are in its unit list and dumps, not in this run's applies
            (run / "applies" / "1.json").unlink()
            (run / "units.json").write_text(json.dumps({"units": ["Layout", "T2RStyles", "T2RStyles2"]}))
            (run / "dumps" / "reactive" / "block").mkdir(parents=True)
            (run / "dumps" / "reactive" / "block" / "T2RStyles3.txt").write_text("### T2RStyles3\n")
            r = gen("--layout", "Layout", "--print")
            self.assertEqual((r.returncode, self.sb.parse(r.stdout)["block"]), (0, "T2RStyles4"), r.stderr)
            self.assertEqual(gen("--layout", "Layout", "--theme", "App", "--marker", "m", "--print").returncode, 2)   # one route
            self.assertEqual(gen("--theme", "App", "--print").returncode, 2)                                         # theme needs a marker
            css.write_text(".a { background: url(https://cdn.example/x.png); }", encoding="utf-8")
            r = gen("--layout", "Layout", "--print")
            self.assertEqual(r.returncode, 2)
            self.assertIn("url(https:", r.stderr)


class NeedsUserAndWorkLeft(GateCase):
    """An analyst `error` finding has three ways out (fixed, contested, needs-user); a refusal the manager can still answer is marked
    `[work left]` so the Stop hook never takes it for a stuck gate; a publish refusal names omlPublish."""
    def put(self, findings):
        (self.run_ / "returns").mkdir(exist_ok=True)
        w(self.run_ / "returns" / "t2r-logic-analyst-toolu_1.json",
          {"role": "logic", "auditedUnits": [], "findings": findings, "capturedBy": "hook", "agentType": "t2r-logic-analyst"})

    def log(self, text):
        (self.run_ / "changelog.md").write_text(text, encoding="utf-8")

    def test_needs_user_parks_an_error_finding(self):
        self.verdict()
        self.put([{"unit": "Login", "severity": "error", "defect": "needs a role the module does not have"}])
        rc, err = self.gate()
        self.assertEqual(rc, 2)
        self.assertTrue(err.startswith("omlMerge blocked: [work left] "), err)
        for way in ("fixed:", "contested:", "needs-user:"):
            self.assertIn(way, err)
        for line in ("needs-user: Login\n", "needs-user: Login_Edit — a new role or a redesign\n", "unneeds-user: Login — x\n"):
            self.log(line)
            self.deny(f"no reason, or another unit: {line!r}", "needs-user:")
        self.log("needs-user: Login — a new role `Approver` or a redesign of the approval flow; options: add the role, or keep one role\n")
        self.allow("the decision is parked for the user")
        self.log("- needs-user: Login -- a new role or a redesign\n")
        self.allow("a bulleted line with a double hyphen")

    def test_needs_user_never_parks_a_security_finding(self):
        self.verdict()
        self.put([{"unit": "Login", "severity": "security", "defect": "password in the output"}])
        self.log("needs-user: Login — whether the password may be shown\n")
        self.deny("a security finding is fixed, never parked", "open security finding")

    def test_needs_user_waits_for_the_traditional_answer(self):
        self.verdict()
        self.put([{"unit": "Login", "severity": "error", "defect": "x", "needsTraditional": "what does the Traditional Login check?"}])
        self.log("needs-user: Login — a redesign\n")
        self.deny("the needsTraditional question is not answered", "needsTraditional")
        self.log("needs-user: Login — a redesign\ntraditional: Login — it checks the role, nothing else\n")
        self.allow("answered, then parked")

    def test_bounds_and_probes_carry_no_marker(self):
        rc, err = self.gate({"tool_name": OMLMERGE, "tool_input": {"mutatedOmlPath": "C:/x/probe-does-not-exist.oml"}})
        self.assertEqual(rc, 2)
        self.assertNotIn("[work left]", err)
        self.at_merge(6)
        rc, err = self.gate()
        self.assertEqual(rc, 2)
        self.assertIn("cap is 5", err)
        self.assertNotIn("[work left]", err)

    def test_a_missing_audit_is_work_left(self):
        self.post(APPLY, LOGIN)
        rc, err = self.gate()
        self.assertEqual(rc, 2)
        self.assertTrue(err.startswith("omlMerge blocked: [work left] no Security return"), err)

    def test_a_publish_refusal_names_omlpublish(self):
        (self.run_ / "dumps" / "reactive").mkdir(parents=True)
        self.post(OMLMERGE, response={"merged": True})
        rc, err = self.gate({"tool_name": "mcp__servicestudio__omlPublish", "tool_input": {}})
        self.assertEqual(rc, 2)
        self.assertTrue(err.startswith("omlPublish blocked: [work left] no getDataExposure read"), err)


class Stamps(GateCase):
    """run_log writes merges.log and publishes.log stamps in UTC ("...Z"); the gate reads those and the older local stamps."""
    PUBLISH = "mcp__servicestudio__omlPublish"

    def gate_module(self):
        sys.path.insert(0, str(SCRIPTS))
        import merge_gate
        return merge_gate

    def test_run_log_writes_utc_stamps(self):
        self.post(APPLY, LOGIN)
        self.post(OMLMERGE, response={"merged": True})
        line = (self.run_ / "merges.log").read_text().splitlines()[-1]
        self.assertRegex(line, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\tapplies=1\tmerged=true$")
        self.assertRegex((self.run_ / "last-apply").read_text(), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertLessEqual(abs(self.gate_module().stamp_time(line.split("\t")[0]) - time.time()), 5)

    def test_both_stamp_formats_are_read(self):
        import calendar
        g = self.gate_module()
        self.assertEqual(g.stamp_time("2026-11-30T10:00:00Z"), calendar.timegm((2026, 11, 30, 10, 0, 0, 0, 0, 0)))
        local = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(1_800_000_000))
        self.assertEqual(g.stamp_time(local), 1_800_000_000)
        self.assertIsNone(g.stamp_time("m"))

    @unittest.skipUnless(hasattr(time, "tzset"), "needs time.tzset to switch the local time zone")
    def test_the_repeated_autumn_hour_reads_as_the_later_time(self):
        import calendar
        g = self.gate_module()
        old = os.environ.get("TZ")
        try:
            os.environ["TZ"] = "Europe/Lisbon"
            time.tzset()
            # 2026-10-25 01:30 local happens twice in Lisbon (01:30 WEST = 00:30 UTC, then 01:30 WET = 01:30 UTC)
            self.assertEqual(g.stamp_time("2026-10-25T01:30:00"), calendar.timegm((2026, 10, 25, 1, 30, 0, 0, 0, 0)))
        finally:
            if old is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = old
            time.tzset()

    def test_two_readings_of_a_local_stamp_give_the_later_one(self):
        # the clock as it is in the repeated autumn hour, on any OS: the same wall clock time at two instants an hour apart
        g = self.gate_module()
        real = g.time

        class Clock:
            strptime = staticmethod(real.strptime)

            @staticmethod
            def mktime(t):
                return {1: 1000.0, 0: 4600.0, -1: 1000.0}[t[8]]

            @staticmethod
            def localtime(x):
                return real.strptime("2026-10-25T01:30:00", "%Y-%m-%dT%H:%M:%S")
        g.time = Clock
        try:
            self.assertEqual(g.stamp_time("2026-10-25T01:30:00"), 4600.0)
        finally:
            g.time = real

    def test_a_publish_reads_a_utc_merge_stamp(self):
        (self.run_ / "dumps" / "reactive").mkdir(parents=True)
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 30))
        w(self.run_ / "merges.log", f"{stamp}\tapplies=1\tmerged=true\n{stamp}\tapplies=1\tmerged=false\n")
        with open(self.run_ / "decision-log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"tool": "mcp__servicestudio__getDataExposure", "t": time.time() - 60, "failed": False}) + "\n")
        rc, err = self.gate({"tool_name": self.PUBLISH, "tool_input": {}})
        self.assertEqual(rc, 2, "a read before the merge")
        with open(self.run_ / "decision-log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"tool": "mcp__servicestudio__getDataExposure", "t": time.time(), "failed": False}) + "\n")
        rc, err = self.gate({"tool_name": self.PUBLISH, "tool_input": {}})
        self.assertEqual(rc, 0, err)

    def test_every_publish_is_logged_with_its_outcome(self):
        self.post(APPLY, LOGIN)
        cases = [({"published": True, "status": "success"}, "true"), ({"published": False, "status": "blocked"}, "false"),
                 ([{"type": "text", "text": json.dumps({"status": "failure", "errors": ["x"]})}], "false"),
                 ([{"type": "text", "text": json.dumps(json.dumps({"published": True}))}], "true"), ({}, "unknown")]
        for resp, _ in cases:
            self.post(self.PUBLISH, {}, resp)
        lines = (self.run_ / "publishes.log").read_text().splitlines()
        self.assertEqual(len(lines), len(cases))
        for line, (_, ok) in zip(lines, cases):
            self.assertRegex(line, rf"^\d{{4}}-\d\d-\d\dT\d\d:\d\d:\d\dZ\tapplies=1\tok={ok}$")


class ClassifyOnce(unittest.TestCase):
    """classify_file classifies each apply record once per process (path, mtime, size, units), so the findings checks do not cost
    findings x applies^2."""
    def test_a_record_is_classified_once_until_it_changes(self):
        sys.path.insert(0, str(SCRIPTS))
        import merge_gate, t2r_tools
        with tempfile.TemporaryDirectory() as t:
            applies = Path(t) / "applies"
            applies.mkdir()
            p = applies / "1.json"
            w(p, {"input": {"eSpaceName": "M", "code": LOGIN["code"], "imports": []}})
            calls = []
            real = merge_gate.classify_apply
            merge_gate.classify_apply = lambda *a, **k: calls.append(1) or real(*a, **k)
            try:
                args = (["Login"], t2r_tools.fastpath, t2r_tools._scan, t2r_tools.covers)
                first = merge_gate.classify_file(p, *args)
                first[1].add("Mutated")                               # a caller's copy: the cache keeps its own
                self.assertEqual(merge_gate.classify_file(p, *args), ("precise", {"Login"}, []))
                self.assertEqual(len(calls), 1)
                t0 = p.stat().st_mtime + 5
                os.utime(p, (t0, t0))
                merge_gate.classify_file(p, *args)
                self.assertEqual(len(calls), 2)                       # a new mtime is a new record
            finally:
                merge_gate.classify_apply = real


class Agreement(unittest.TestCase):
    def test_gate_final_audit_and_check_analyst_use_the_same_covers(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            import t2r_tools
        finally:
            sys.path.pop(0)
        src = (SCRIPTS / "merge_gate.py").read_text(encoding="utf-8")
        self.assertIn("from t2r_tools import fastpath, covers", src)
        tools = (SCRIPTS / "t2r_tools.py").read_text(encoding="utf-8")
        self.assertGreaterEqual(tools.count("covers("), 3)  # definition plus the two commands
        self.assertTrue(t2r_tools.covers(["MainFlow/Detail"], "Detail"))
        self.assertFalse(t2r_tools.covers(["Detail"], "MainFlow/Detail"))


if __name__ == "__main__":
    unittest.main()
