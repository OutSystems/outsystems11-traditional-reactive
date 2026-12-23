"""Tests for crash-proofing and wording of the CLI helpers: next-audit --final's catch-up wording, UTF-8 output on a cp1252
console, applies/ holding a file whose name is not a number, a non-gate command that meets an unreadable apply, popup-check with a
malformed traditional.json, and scan reading a screen that shares its name with a client action.

Run from the skill folder:  python -m unittest discover -s tests -p test_audit_fixes.py
"""
import json, os, subprocess, sys, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SCRIPTS))
from test_run_rules import Project, tool  # noqa: E402
from test_merge_gate import GateCase, APPLY, w  # noqa: E402
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
import t2r_layout  # noqa: E402,F401  (tests/t2r_layout.py: scripts start from their compiled files)

SAVED = {"exceptionMessage": "", "mutatedOmlPath": "C:/tmp/abc-out.oml", "validationMessages": []}


class NextAuditFinalWording(GateCase):
    def setUp(self):
        super().setUp()
        units = ["Header", "Login"]
        self.fresh_state(units=units)
        w(self.run_ / "unit-kinds.json", {u: "screen" for u in units})
        d = self.run_ / "dumps" / "reactive" / "screen"
        d.mkdir(parents=True)
        for u in units:
            (d / f"{u}.txt").write_text(f"### {u}\nflow=F public=False\nROLES anonymous=False roles=R\nWIDGETS\n")
        self.verdict(1, auditedUnits=units, findings=[])
        time.sleep(0.05)

    def test_final_asks_for_the_catch_up_audit_then_final_audit_and_merges_only_within_bounds(self):
        self.post(APPLY, {"eSpaceName": "S", "code": 'eSpace => { eSpace.Screens.Named("Login").Title = "t"; }'}, SAVED)
        time.sleep(0.05)
        c, body, err = tool(self.root, "next-audit", "--run-dir", self.run_, "--final")
        self.assertEqual(c, 0, err)
        self.assertEqual(body["step"], "unaudited")
        msg = body["message"]
        self.assertIn("targeted audit of the listed units", msg)
        self.assertIn("T2R-PHASE: merge", msg)
        self.assertIn("final-audit again", msg)
        self.assertIn("only if the loop is still within its bounds", msg)
        self.assertNotIn("runtime test", msg)


class Utf8Console(Project):
    def test_a_non_ascii_unit_name_prints_on_a_cp1252_console(self):
        d = self.root / "dumps"
        (d / "block").mkdir(parents=True)
        name = "Блок"   # not in cp1252
        (d / "block" / f"{name}.txt").write_text(f"### {name}\nflow=F public=True\nWIDGETS\n  WebBlockInstance J src=JS "
                                                 "args=Javascript=\"$('#' + UnsupportedInReactiveB.RuntimeId).x();\"\n", encoding="utf-8")
        env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0", "CLAUDE_PROJECT_DIR": str(self.root)}
        r = subprocess.run([sys.executable, str(SCRIPTS / "t2r_tools.py"), "selector-check", "--dumps", str(d)],
                           capture_output=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
        self.assertNotIn(b"UnicodeEncodeError", r.stderr)
        body = json.loads(r.stdout.decode("utf-8"))
        self.assertEqual(body["findings"][0]["unit"], name)


class AppliesFolder(Project):
    def test_status_and_replay_plan_skip_a_file_whose_name_is_not_a_number(self):
        (self.run_ / "applies").mkdir()
        (self.run_ / "applies" / "1.json").write_text(json.dumps({"input": {"code": 'eSpace => { eSpace.Scripts.Named("A").Public = true; }'}}))
        (self.run_ / "applies" / "notes.json").write_text("{}")
        (self.run_ / "units.json").write_text("[1, 2]")          # the wrong shape: read as no unit list, never a crash
        (self.run_ / "ledger.json").write_text("{not json")
        c, body, err = tool(self.root, "status", "--run-dir", self.run_)
        self.assertNotIn("Traceback", err)
        self.assertEqual(body["applies"], 1)
        self.assertIsNone(body["ledgerHistoryEntries"])
        import t2r_extra
        self.assertEqual([n for n, _ in t2r_extra.apply_files(self.run_)], [1])
        c, body, err = tool(self.root, "replay-plan", "--run-dir", self.run_)
        self.assertEqual(c, 0, err)
        self.assertEqual([s["applies"] for s in body["steps"]], [[1]])

    def test_last_touch_skips_an_unreadable_apply_instead_of_blocking(self):
        import t2r_extra
        (self.run_ / "applies").mkdir()
        (self.run_ / "units.json").write_text(json.dumps({"units": ["Home"]}))
        (self.run_ / "applies" / "1.json").write_text(json.dumps({"input": {"code": 'eSpace => { eSpace.Screens.Named("Home").Title = "x"; }'}}))
        (self.run_ / "applies" / "2.json").write_text("{broken")
        (self.run_ / "applies" / "3.json").write_text("[1, 2]")
        try:
            touched = t2r_extra.last_touch(self.run_)
        except SystemExit as e:   # merge_gate.load would end the process with "omlMerge blocked: ..."
            self.fail(f"last_touch exited: {e}")
        self.assertIsInstance(touched, dict)


class PopupCheckInput(Project):
    def test_a_malformed_traditional_json_is_a_warning_not_a_crash(self):
        r, t = self.root / "rd", self.root / "td"
        for d in (r / "screen", t / "screen"):
            d.mkdir(parents=True)
        (t / "screen" / "Edit.txt").write_text("### Edit\nWIDGETS\n  WebBlockInstance L src=Layout_Popup args=\n")
        (r / "screen" / "Edit.txt").write_text("### Edit\nWIDGETS\n  MobileBlockInstanceWidget L src=Layout args=\n")
        (self.run_ / "traditional.json").write_text("{not json")
        c, body, err = tool(self.root, "popup-check", "--run-dir", self.run_, "--reactive-dumps", r, "--traditional-dumps", t)
        self.assertIn(c, (0, 1), err)
        self.assertNotIn("Traceback", err)
        self.assertTrue(any("traditional.json" in x for x in body["warnings"]))
        self.assertEqual([p["traditional"] for p in body["popupScreens"]], ["Edit"])   # the dumps still find the popup
        (self.run_ / "traditional.json").write_text(json.dumps({"units": [1]}))      # valid JSON of another shape
        c, body, err = tool(self.root, "popup-check", "--run-dir", self.run_, "--reactive-dumps", r, "--traditional-dumps", t)
        self.assertNotIn("Traceback", err)

    def test_a_reactive_screen_named_like_a_client_action_is_still_its_counterpart(self):
        r, t = self.root / "rd", self.root / "td"
        for d in (r / "screen", r / "client", t / "screen"):
            d.mkdir(parents=True)
        (t / "screen" / "Edit.txt").write_text("### Edit\nWIDGETS\n  WebBlockInstance L src=Layout_Popup args=\n")
        (r / "client" / "Edit.txt").write_text("### Edit\nN0 Start ->1\n")
        (r / "screen" / "Edit.txt").write_text("### Edit\nWIDGETS\n  MobileBlockInstanceWidget L src=LayoutPopup args=\n")
        c, body, err = tool(self.root, "popup-check", "--run-dir", self.run_, "--reactive-dumps", r, "--traditional-dumps", t)
        self.assertEqual(c, 0, err)
        self.assertEqual([(p["reactive"], p["status"]) for p in body["popupScreens"]], [("Edit", "ok")])

    def test_gen_dump_themes_defaults_to_the_project_run_folder(self):
        c, body, err = tool(self.root, "gen-dump-themes", "--module", "S")
        self.assertEqual(c, 0, err)
        self.assertTrue(Path(body["readsDir"]).as_posix().startswith(self.run_.resolve().as_posix()) or "t2r-runs/M_1/run" in body["readsDir"])


class ScanSharedNames(Project):
    def test_scan_reads_a_screen_that_shares_its_name_with_a_client_action(self):
        d = self.root / "dumps"
        for k in ("server", "client", "screen"):
            (d / k).mkdir(parents=True)
        (d / "server" / "S.txt").write_text("### S\nfolder= public=False function=False\nN0 Start ->1\nN1 End\n")
        (d / "client" / "Home.txt").write_text("### Home\nN0 Start ->1\nN1 End\n")
        (d / "screen" / "Home.txt").write_text("### Home\nWIDGETS\n  WebBlockInstance J src=JS args=Javascript=\"$('#x').hide();\"\n")
        c, body, err = tool(self.root, "scan", "--dumps", d)
        self.assertIn(c, (0, 1), err)
        self.assertIn(("missing-script-dependency", "Home"), {(f["class"], f["unit"]) for f in body["findings"]})


class ScanServerOutputs(Project):
    def dumps(self, units):
        d = self.root / "dumps" / "server"
        d.mkdir(parents=True)
        for n, t in units.items():
            (d / f"{n}.txt").write_text(t)
        return d.parent

    def test_a_list_output_with_a_sensitive_column_gets_a_narrow_remedy_and_no_strip_plan(self):
        d = self.dumps({"GetUsers": "### GetUsers\nfolder=ExposedToClientSide public=False function=False\nOUT List:User Record List\n"
                                    "N0 Start ->1\nN1 IF[Role gate] CheckAdminRole() T->2 F->2\nN2 End\n"})
        cat = self.root / "catalog.json"
        cat.write_text(json.dumps({"strip": {"User": {"Password": {"blank": "\"\""}}}}))
        c, body, err = tool(self.root, "scan", "--dumps", d, "--catalog", cat, "--out-dir", self.root / "scan")
        self.assertIn(c, (0, 1), err)
        f = [x for x in body["findings"] if x["class"] == "unstripped-output"]
        self.assertEqual([x["unit"] for x in f], ["GetUsers"])
        self.assertIn("narrow structure", f[0]["evidence"])
        self.assertEqual(body["stripPlan"], [])

    def test_an_exposed_action_that_saves_the_record_the_browser_sends_needs_a_judgement(self):
        d = self.dumps({
            "Edit_SaveSrv": "### Edit_SaveSrv\nfolder=ExposedToClientSide public=False function=False\nIN Rec:Employee, User Record\n"
                            "N0 Start ->1\nN1 CALL_SERVER Save action=Employee_CreateOrUpdate args=Employee=Rec.Employee;Trusted=True ->2\nN2 End\n",
            "Edit_ReadSrv": "### Edit_ReadSrv\nfolder=ExposedToClientSide public=False function=False\nIN Rec:Employee, User Record\n"
                            "N0 Start ->1\nN1 CALL_SERVER Get action=GetEmployee args=Id=Rec.Employee.Id ->2\nN2 End\n",
            "Helper": "### Helper\nfolder= public=False function=False\nIN Rec:Employee Record\n"
                      "N0 Start ->1\nN1 CALL_SERVER Save action=UpdateEmployee args=Source=Rec ->2\nN2 End\n"})
        c, body, err = tool(self.root, "scan", "--dumps", d)
        self.assertIn(c, (0, 1), err)
        hits = [x for x in body["findings"] if x["class"] == "client-record-write"]
        self.assertEqual([x["unit"] for x in hits], ["Edit_SaveSrv"])   # a read, or an action the client cannot call, is no finding
        self.assertTrue(hits[0]["needsJudgement"])

    def test_an_optional_record_a_record_list_and_a_copied_record_are_flagged_too(self):
        d = self.dumps({
            "Opt": "### Opt\nfolder=ExposedToClientSide public=False function=False\nIN Rec:Employee Record (optional)\n"
                   "N0 Start ->1\nN1 CALL_SERVER Save action=UpdateEmployee args=Source=Rec ->2\nN2 End\n",
            "Bulk": "### Bulk\nfolder=ExposedToClientSide public=False function=False\nIN Rows:Employee Record List\n"
                    "N0 Start ->1\nN1 CALL_SERVER Save action=CreateOrUpdateEmployee args=Source=Rows.Current.Employee ->2\nN2 End\n",
            "Copy": "### Copy\nfolder=ExposedToClientSide public=False function=False\nIN Rec:Employee Record\n"
                    "N0 Start ->1\nN1 ASSIGN[] Local = Rec.Employee ->2\nN2 CALL_SERVER Save action=UpdateEmployee args=Source=Local ->3\nN3 End\n"})
        c, body, err = tool(self.root, "scan", "--dumps", d)
        self.assertIn(c, (0, 1), err)
        self.assertEqual(sorted(x["unit"] for x in body["findings"] if x["class"] == "client-record-write"), ["Bulk", "Copy", "Opt"])


if __name__ == "__main__":
    unittest.main()
