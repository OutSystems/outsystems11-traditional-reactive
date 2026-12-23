"""Tests for the solver and reviewer flow: error-groups (errors joined by root cause and by the screens their fix touches), the solver
and reviewer packets, check-analyst on their returns, fix-refs (fixes applied by reference), the apply guard's review rule, and the
gate and capture hook reading solver returns.

Run from the skill folder:  python -m unittest discover -s tests
Every case runs the real scripts as subprocesses against a throw-away project folder. The fixture has the shape of a converted module
whose errors come from Traditional-only APIs: a RichWidgets popup action two Notify handlers call, a Notify flow left on a screen and in
a server action nothing calls, a RichWidgets sort function and a server function in a block's expression.
"""
import json, os, subprocess, sys, time, unittest
from pathlib import Path

from test_run_rules import GUARD, SKILL_DIR, Project, apply_evt, py, tool
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
import t2r_layout  # noqa: E402,F401  (tests/t2r_layout.py: scripts start from their compiled files)

HERE = Path(__file__).resolve().parent
CAPTURE = HERE.parent / "scripts" / "capture_return.py"
GATE = HERE.parent / "scripts" / "merge_gate.py"
MECH = {"tool": "Read", "in": {"file_path": "C:\\s\\reference\\model-api-mechanics.md"}}

DUMPS = {
    ("screen", "Item_Edit"): "### Item_Edit\nROLES anonymous=False roles=Registered\nSCREEN_ACTION OnNotifyImport\n"
                             "  N0 CALL_SERVER Item_Edit_OnNotifyImportSrv action=Item_Edit_OnNotifyImportSrv args= ->1\n"
                             "SCREEN_ACTION OnNotifyChangeImage\n"
                             "  N0 CALL_SERVER Item_Edit_OnNotifyChangeImageSrv action=Item_Edit_OnNotifyChangeImageSrv args= ->1\n"
                             "WIDGETS\n  Link L onclick=RichWidgets_Popup_Upload\n",
    ("screen", "ItemPreview"): "### ItemPreview\nSCREEN_ACTION OnNotifyItemEdit\n  N0 CALL_SERVER NotifyGetMessage action=null args= ->1\n"
                               "WIDGETS\n  Link P onclick=Popup_Item_Edit\n",
    ("screen", "Popup_Item_Edit"): "### Popup_Item_Edit\nWIDGETS\n  Button B\n",
    ("screen", "RichWidgets_Popup_Upload"): "### RichWidgets_Popup_Upload\nWIDGETS\n",
    ("screen", "Kinds_List"): "### Kinds_List\nWIDGETS\n  TableRecords T\n",
    ("block", "Block1"): "### Block1\nWIDGETS\n  Expression E value=GetUser(GetUserId()).Name\n",
    ("server", "Item_Edit_OnNotifyImportSrv"): "### Item_Edit_OnNotifyImportSrv\nfolder= public=False function=False\n"
                                               "N0 CALL_SERVER Popup_Upload_GetFile action=null args=\n",
    ("server", "Item_Edit_OnNotifyChangeImageSrv"): "### Item_Edit_OnNotifyChangeImageSrv\nfolder= public=False function=False\n"
                                                    "N0 CALL_SERVER Deprecated_NotifyGetMessage action=Deprecated_NotifyGetMessage args=\n"
                                                    "N1 CALL_SERVER Popup_Upload_GetFile action=null args=\n",
    ("server", "ItemPreview_OnNotifySrv"): "### ItemPreview_OnNotifySrv\nfolder= public=False function=False\nN0 CALL_SERVER Widget_Click action=null args=\n",
    ("server", "Kinds_List_PreparationSrv"): "### Kinds_List_PreparationSrv\nfolder= public=False function=False\nN0 Start ->1\n",
}


def err(key, path, detail, message="Invalid Expression"):
    return {"ownerKey": key, "ownerPath": path, "path": path, "type": "Error", "message": message, "detail": detail}


ERRORS = [
    err("k1", "/Common/Block1/If/True/Expression/Value", "Unknown function 'GetUser' in expression."),
    err("k2", "/Kinds_List_PreparationSrv/Created by the upgrade/x = List_SortColumn_GetOrderBy(a, b)",
        "Unknown function 'List_SortColumn_GetOrderBy' in expression."),
    err("k3", "/Item_Edit_OnNotifyChangeImageSrv/Popup_Upload_GetFile", "Unknown 'Popup_Upload_GetFile' Action in 'Popup_Upload_GetFile' Run Server Action.",
        "Required Property Value"),
    err("k4", "/Item_Edit_OnNotifyChangeImageSrv/Assign/File.File.Filename = Popup_Upload_GetFile.File.UploadedFile.Filename",
        "Can't identify 'Popup_Upload_GetFile' element in expression."),
    err("k5", "/Item_Edit_OnNotifyChangeImageSrv/Assign/File.FileBinary.Content = Popup_Upload_GetFile.File.UploadedFile.Content",
        "Can't identify 'Popup_Upload_GetFile' element in expression."),
    err("k6", "/Item_Edit_OnNotifyImportSrv/Popup_Upload_GetFile", "Unknown 'Popup_Upload_GetFile' Action in 'Popup_Upload_GetFile' Run Server Action.",
        "Required Property Value"),
    err("k7", "/Item_Edit_OnNotifyImportSrv/ExcelToRecordList1ServerAction/Arg", "Can't identify 'Popup_Upload_GetFile' element in expression."),
    err("k8", "/ItemPreview_OnNotifySrv/Widget_Click", "Unknown 'Widget_Click' Action in 'Widget_Click' Run Server Action.", "Required Property Value"),
    err("k9", "/ItemsFlow/ItemPreview/OnNotifyItemEdit/NotifyGetMessage", "Unknown 'NotifyGetMessage' Action in 'NotifyGetMessage' Run Server Action.",
        "Required Property Value"),
    err("k10", "/ItemsFlow/ItemPreview/OnNotifyItemEdit/Feedback_Message/MessageText", "Can't identify 'NotifyGetMessage' element in expression."),
]
LOGIC_LAMBDA = 'eSpace => { var a = eSpace.ServerActions.Named("Item_Edit_OnNotifyImportSrv"); a.Description = "x"; }'
UI_LAMBDA = 'eSpace => { var s = eSpace.ServerActions.Named("Item_Edit_OnNotifyImportSrv"); s.Widgets.ToList(); }'


class Solvers(Project):
    def setUp(self):
        super().setUp()
        for side in ("reactive", "traditional"):
            for (kind, name), text in DUMPS.items():
                d = self.run_ / "dumps" / side / kind
                d.mkdir(parents=True, exist_ok=True)
                (d / f"{name}.txt").write_text(text, encoding="utf-8")
        names = [n for _, n in DUMPS]
        (self.run_ / "units.json").write_text(json.dumps({"units": names}))
        (self.run_ / "unit-kinds.json").write_text(json.dumps({n: k for k, n in DUMPS}))
        val = {"errors": [{"unit": None, **e} for e in ERRORS], "warnings": []}
        for e in val["errors"]:
            segs = [s for s in e["ownerPath"].split("/") if s]
            e["unit"] = next((s for s in segs[:2] if s in names), None)
        (self.run_ / "validation.json").write_text(json.dumps(val))

    def groups(self, *extra):
        c, r, err_ = tool(self.root, "error-groups", "--run-dir", self.run_, "--reactive-dumps", self.run_ / "dumps" / "reactive", *extra)
        self.assertEqual(c, 0, err_)
        return r, json.loads((self.run_ / "error-groups.json").read_text(encoding="utf-8"))

    def by_units(self, eg):
        return {tuple(g["units"]): g for g in eg["groups"]}

    def build(self, *extra):
        c, r, err_ = tool(self.root, "build-packets", "--run-dir", self.run_, "--units", self.run_ / "units.json", "--reactive-dumps",
                          self.run_ / "dumps" / "reactive", "--traditional-dumps", self.run_ / "dumps" / "traditional", "--module", "M",
                          "--traditional", "T", "--skill-dir", SKILL_DIR, *extra)
        return c, r, err_

    def save_return(self, typ, aid, body, shard=None):
        (self.run_ / "returns").mkdir(exist_ok=True)
        v = {**body, "capturedBy": "hook", "agentType": typ, "toolUseId": aid}
        if shard:
            v["shard"] = shard
        p = self.run_ / "returns" / f"{typ}-{aid}.json"
        p.write_text(json.dumps(v), encoding="utf-8")
        return p

    def solver_return(self, lam, aid="s1"):
        return self.save_return("t2r-solver", aid, {"role": "solve", "auditedUnits": ["Item_Edit", "Item_Edit_OnNotifyImportSrv"], "findings": [
            {"unit": "Item_Edit_OnNotifyImportSrv", "group": "G1", "severity": "error", "ruleCite": "topics/lifecycle-events.md",
             "closesErrors": ["k6", "k7"], "proposedEdit": {"description": "pass the uploaded file in", "modelApiLambda": lam}}]})

    # ---------------------------------------------------------------- grouping
    def test_errors_group_by_root_cause_and_the_screen_their_fix_touches(self):
        r, eg = self.groups()
        g = self.by_units(eg)
        upload = g[("Item_Edit", "Item_Edit_OnNotifyChangeImageSrv", "Item_Edit_OnNotifyImportSrv")]
        self.assertEqual(sorted(e["id"] for e in upload["errors"]), ["k3", "k4", "k5", "k6", "k7"])
        self.assertEqual(upload["symbols"], ["Popup_Upload_GetFile"])
        self.assertFalse(upload["recipe"])
        notify = g[("ItemPreview", "ItemPreview_OnNotifySrv")]  # no caller: tied to its screen by the converter's name prefix
        self.assertEqual(sorted(e["id"] for e in notify["errors"]), ["k10", "k8", "k9"])
        self.assertEqual(notify["patterns"], ["library-widget-api", "notify"])
        self.assertTrue(g[("Kinds_List", "Kinds_List_PreparationSrv")]["recipe"])
        self.assertTrue(g[("Block1",)]["recipe"])
        self.assertEqual(r["groups"], 4)

    def test_same_message_different_cause_stays_apart(self):
        _, eg = self.groups()
        where = {e["id"]: g["id"] for g in eg["groups"] for e in g["errors"]}
        self.assertNotEqual(where["k6"], where["k9"])  # both "Unknown '<x>' Action", different screens and causes

    def test_recipe_groups_share_one_solver_and_the_cap_merges_the_smallest(self):
        r, eg = self.groups()
        rec = sorted(g["id"] for g in eg["groups"] if g["recipe"])
        self.assertIn(rec, [sorted(b) for b in eg["bins"]])
        self.assertEqual(len(eg["bins"]), 3)
        _, eg = self.groups("--max-agents", "2")
        self.assertEqual(len(eg["bins"]), 2)
        self.assertEqual(sorted(len(b) for b in eg["bins"]), [2, 2])

    def test_an_action_many_screens_call_is_its_own_origin(self):
        for i in range(4):
            d = self.run_ / "dumps" / "reactive" / "screen"
            (d / f"S{i}.txt").write_text(f"### S{i}\nSCREEN_ACTION A\n  N0 CALL_SERVER X action=Item_Edit_OnNotifyImportSrv args=\n")
        _, eg = self.groups()
        g = next(g for g in eg["groups"] if any(e["id"] == "k6" for e in g["errors"]))
        self.assertNotIn("S0", g["units"])

    # ---------------------------------------------------------------- packets
    def test_the_logic_packet_leaves_solver_errors_out(self):
        self.groups("--solvers")
        c, r, err_ = self.build("--role", "logic")
        self.assertEqual(c, 0, err_)
        pk = json.loads(Path(r["packets"][0]).read_text(encoding="utf-8"))
        self.assertEqual(pk["validation"], [])
        self.assertIn("solvers", pk["note"])
        self.assertEqual(len(pk["units"]), len(DUMPS))  # still every unit: what raises no error is the Logic analyst's

    def test_one_solver_packet_per_bin_with_its_groups_and_rules(self):
        self.groups("--solvers")
        c, r, err_ = self.build("--role", "solve")
        self.assertEqual(c, 0, err_)
        self.assertEqual(r["prompt"], ["T2R-SHARD: 1/3", "T2R-SHARD: 2/3", "T2R-SHARD: 3/3"])
        pks = [json.loads(Path(p).read_text(encoding="utf-8")) for p in r["packets"]]
        up = next(p for p in pks if any(g["symbols"] == ["Popup_Upload_GetFile"] for g in p["errorGroups"]))
        self.assertEqual(up["role"], "solve")
        self.assertEqual(sorted(u["name"] for u in up["units"]), ["Item_Edit", "Item_Edit_OnNotifyChangeImageSrv", "Item_Edit_OnNotifyImportSrv"])
        self.assertTrue(all("traditionalDumpPath" in u for u in up["units"]))
        self.assertIn("RichWidgets_Popup_Upload", [u["name"] for u in up["contextUnits"]])
        self.assertTrue(any(f.endswith("lifecycle-events.md") for f in up["ruleFiles"]))
        wm = [f for f in up["ruleFiles"] if Path(f).name.startswith("wm-solve")]
        self.assertEqual(len(wm), 1)
        self.assertIn("Popup_Upload", Path(wm[0]).read_text(encoding="utf-8"))
        rec = next(p for p in pks if all(g["recipe"] for g in p["errorGroups"]))
        self.assertTrue(any(f.endswith("defect-categories.md") for f in rec["ruleFiles"]))
        self.assertEqual(len(rec["errorGroups"]), 2)

    def test_a_retry_packet_carries_the_failed_attempt(self):
        self.groups("--solvers")
        (self.root / "fail.json").write_text('{"compilationErrors": ["x"]}')
        c, r, err_ = self.build("--role", "solve", "--group", "G1", "--retry-file", self.root / "fail.json", "--fix-file", self.run_ / "gen" / "1-fix.cs")
        self.assertEqual(c, 0, err_)
        pk = json.loads(Path(r["packets"][0]).read_text(encoding="utf-8"))
        self.assertEqual([g["id"] for g in pk["errorGroups"]], ["G1"])
        self.assertEqual(pk["previousAttempt"]["resultPath"], str(self.root / "fail.json"))
        self.assertEqual(r["prompt"], [])

    def test_a_retry_from_a_solver_question_adds_the_traditional_unit_it_names(self):
        self.groups("--solvers")
        ret = self.save_return("t2r-solver", "q1", {"role": "solve", "findings": [
            {"unit": "Item_Edit", "group": "G1", "needsTraditional": "how does Kinds_List pass the file back?"}]})
        c, r, err_ = self.build("--role", "solve", "--group", "G1", "--retry-file", ret)
        self.assertEqual(c, 0, err_)
        pk = json.loads(Path(r["packets"][0]).read_text(encoding="utf-8"))
        self.assertIn("Kinds_List", [u["name"] for u in pk["contextUnits"]])

    # ---------------------------------------------------------------- check-analyst
    def check(self, packet, ret):
        p, q = self.root / "pk.json", self.root / "ret.json"
        p.write_text(json.dumps(packet)); q.write_text(json.dumps(ret))
        return tool(self.root, "check-analyst", "--packet", p, "--return", q)

    def solve_packet(self):
        self.groups("--solvers")
        c, r, _ = self.build("--role", "solve", "--group", "G1")
        return json.loads(Path(r["packets"][0]).read_text(encoding="utf-8"))

    def test_a_solver_must_close_or_explain_every_error(self):
        pk = self.solve_packet()
        units = [u["name"] for u in pk["units"]]
        f = {"unit": "Item_Edit_OnNotifyImportSrv", "group": "G1", "severity": "error", "ruleCite": "topics/lifecycle-events.md",
             "closesErrors": ["k6", "k7"], "traditionalEvidence": "the Traditional popup returned the file",
             "proposedEdit": {"description": "d", "modelApiLambda": LOGIC_LAMBDA}}
        c, out, _ = self.check(pk, {"role": "solve", "auditedUnits": units, "findings": [f]})
        self.assertEqual(c, 2)
        self.assertTrue(any("neither in a finding's closesErrors" in x for x in out["reasons"]), out)
        ret = {"role": "solve", "auditedUnits": units, "findings": [f, {**f, "closesErrors": ["k3", "k4"]}],
               "openErrors": [{"id": "k5", "reason": "same node as k4; closes with it after the merge"}]}
        c, out, _ = self.check(pk, ret)
        self.assertEqual(c, 0, out)
        c, out, _ = self.check(pk, {**ret, "findings": [f, {**f, "closesErrors": ["k3", "k4", "zz"]}]})
        self.assertEqual(c, 2)
        c, out, _ = self.check(pk, {**ret, "findings": [f, {**f, "proposedEdit": {"description": "only words"}, "closesErrors": ["k3", "k4"]}]})
        self.assertTrue(any("no proposedEdit.modelApiLambda" in x for x in out["reasons"]), out)

    def test_a_reviewer_gives_every_solution_a_verdict(self):
        pk = {"role": "review-logic", "units": [{"name": "Item_Edit"}], "ruleFiles": ["reference/rules/README.md"],
              "solutions": [{"fix": "F1", "sha256": "a" * 64}, {"fix": "F2", "sha256": "b" * 64}]}
        base = {"role": "review-logic", "auditedUnits": ["Item_Edit"]}
        c, out, _ = self.check(pk, {**base, "reviews": [{"sha256": "a" * 64, "verdict": "accept"}]})
        self.assertEqual(c, 2)
        self.assertTrue(any("no verdict for ['F2']" in x for x in out["reasons"]), out)
        c, out, _ = self.check(pk, {**base, "reviews": [{"sha256": "a" * 64, "verdict": "accept"}, {"sha256": "b" * 64, "verdict": "reject"}]})
        self.assertTrue(any("without a reason and a ruleCite" in x for x in out["reasons"]), out)
        c, out, _ = self.check(pk, {**base, "reviews": [{"sha256": "a" * 64, "verdict": "accept"},
                                                        {"sha256": "b" * 64, "verdict": "reject", "reason": "names a missing input", "ruleCite": "agent-roster.md"}]})
        self.assertEqual(c, 0, out)

    # ---------------------------------------------------------------- the analyst flow (default below the threshold)
    def test_below_the_threshold_the_logic_analyst_owns_the_grouped_errors(self):
        r, eg = self.groups()
        self.assertFalse(eg["solvers"])
        self.assertEqual((r["judgementGroups"], r["solverCalls"]), (2, 0))
        c, _, err_ = self.build("--role", "solve")
        self.assertEqual(c, 2)
        self.assertIn("solver flow off", err_)
        c, r, err_ = self.build("--role", "logic")
        self.assertEqual(c, 0, err_)
        pk = json.loads(Path(r["packets"][0]).read_text(encoding="utf-8"))
        self.assertEqual(len(pk["validation"]), 10)
        self.assertEqual(sorted(g["id"] for g in pk["errorGroups"]), ["G1", "G2", "G3", "G4"])
        self.assertIn("closesErrors", pk["note"])

    def test_the_threshold_turns_the_solver_flow_on(self):
        _, eg = self.groups("--solver-threshold", "2")
        self.assertTrue(eg["solvers"])
        _, eg = self.groups("--solvers", "--no-solvers")
        self.assertTrue(eg["solvers"])  # --solvers wins
        _, eg = self.groups("--no-solvers", "--solver-threshold", "1")
        self.assertFalse(eg["solvers"])

    def test_a_logic_return_must_close_or_explain_the_grouped_errors(self):
        self.groups()
        c, r, _ = self.build("--role", "logic")
        pk = json.loads(Path(r["packets"][0]).read_text(encoding="utf-8"))
        units = [u["name"] for u in pk["units"]]
        other = {"unit": "Screen1", "severity": "best-practice", "kind": "polish", "ruleCite": "topics/data-fetching.md",
                 "proposedEdit": {"description": "d"}}  # closes no error: needs no group and no lambda
        fix = {"unit": "Block1", "group": "G3", "severity": "error", "kind": "breaks", "evidence": "validation error k1", "ruleCite": "defect-categories.md",
               "closesErrors": ["k1"], "proposedEdit": {"description": "client username", "modelApiLambda": LOGIC_LAMBDA}}
        ret = {"role": "logic-errors", "auditedUnits": units, "findings": [other, fix]}
        c, out, _ = self.check(pk, ret)
        self.assertEqual(c, 2)
        self.assertTrue(any("neither in a finding's closesErrors" in x for x in out["reasons"]), out)
        ret["openErrors"] = [{"id": k, "reason": "r"} for k in ("k2", "k3", "k4", "k5", "k6", "k7", "k8", "k9", "k10")]
        c, out, _ = self.check(pk, ret)
        self.assertEqual(c, 0, out)

    def test_a_logic_shard_keeps_an_error_group_together(self):
        self.groups()
        c, r, err_ = self.build("--role", "logic", "--size", "3")
        self.assertEqual(c, 0, err_)
        where = {}
        for p in r["packets"]:
            for u in json.loads(Path(p).read_text(encoding="utf-8"))["units"]:
                where[u["name"]] = p
        self.assertEqual(where["Item_Edit"], where["Item_Edit_OnNotifyImportSrv"])
        self.assertEqual(where["ItemPreview"], where["ItemPreview_OnNotifySrv"])

    def test_a_review_takes_only_the_newest_return_of_each_group(self):
        self.groups("--solvers")
        old = 'eSpace => { var a = eSpace.ServerActions.Named("Item_Edit_OnNotifyImportSrv"); a.Description = "old"; }'
        self.solver_return(old, "s1")
        time.sleep(0.05)
        self.solver_return(LOGIC_LAMBDA, "s2")
        c, r, err_ = self.build("--role", "review", "--standard", "logic")
        self.assertEqual(c, 0, err_)
        pk = json.loads(Path(r["packets"][0]).read_text(encoding="utf-8"))
        self.assertEqual([s["lambdaPath"] and Path(s["lambdaPath"]).read_text(encoding="utf-8") for s in pk["solutions"]], [LOGIC_LAMBDA])
        # each set of fixes has its own packet file: a later build for other fixes cannot replace what a running reviewer reads
        self.assertRegex(Path(r["packets"][0]).name, r"^packet-review-logic-[0-9a-f]{8}\.json$")

    # ---------------------------------------------------------------- fix-refs and reviews
    def fix_refs(self, ret):
        c, out, err_ = tool(self.root, "fix-refs", "--run-dir", self.run_, "--return", ret)
        self.assertEqual(c, 0, err_)
        return out

    def test_fix_refs_prints_markers_not_lambdas(self):
        ret = self.solver_return(LOGIC_LAMBDA)
        out = self.fix_refs(ret)
        fx = out["fixes"][0]
        self.assertTrue(fx["code"].startswith("//@t2r:file="))
        self.assertNotIn("Description", json.dumps(out))
        self.assertEqual(fx["needsReview"], ["logic"])
        self.assertFalse(fx["ready"])
        self.assertEqual(Path(fx["code"].split("=", 1)[1]).read_text(encoding="utf-8"), LOGIC_LAMBDA)
        self.assertEqual(self.fix_refs(ret)["fixes"][0]["fix"], fx["fix"])  # the same fix keeps its id and file

    def test_fix_refs_takes_only_hook_saved_returns(self):
        p = self.root / "mine.json"
        p.write_text(json.dumps({"findings": []}))
        c, _, err_ = tool(self.root, "fix-refs", "--run-dir", self.run_, "--return", p)
        self.assertEqual(c, 2)
        self.assertIn("capture hook saved", err_)

    def test_review_packets_hold_the_pending_fixes_of_their_standard(self):
        self.groups()
        self.solver_return(LOGIC_LAMBDA, "s1")
        c, r, err_ = self.build("--role", "review", "--standard", "logic")
        self.assertEqual(c, 0, err_)
        pk = json.loads(Path(r["packets"][0]).read_text(encoding="utf-8"))
        self.assertEqual(pk["role"], "review-logic")
        self.assertEqual(len(pk["solutions"]), 1)
        self.assertIn("Item_Edit", [u["name"] for u in pk["units"]])
        c, _, err_ = self.build("--role", "review", "--standard", "ui")
        self.assertEqual(c, 2)  # the lambda edits no widget
        self.assertIn("edit widgets", err_)

    # ---------------------------------------------------------------- apply guard
    def guard(self, code):
        self.log_rows(MECH)
        return py(GUARD, self.root, apply_evt(code))

    def review(self, std, lam, verdict, aid):
        import hashlib
        h = hashlib.sha256(lam.strip().encode("utf-8")).hexdigest()
        self.save_return("t2r-reviewer", aid, {"role": f"review-{std}", "auditedUnits": ["Item_Edit"],
                                               "reviews": [{"sha256": h, "verdict": verdict, "reason": "r", "ruleCite": "x"}]})

    def test_a_solver_fix_waits_for_its_review(self):
        self.solver_return(LOGIC_LAMBDA)
        marker = self.fix_refs(self.run_ / "returns" / "t2r-solver-s1.json")["fixes"][0]["code"]
        rc, _, err_ = self.guard(marker)
        self.assertEqual(rc, 2)
        self.assertIn("no logic review", err_)
        rc, _, err_ = self.guard(LOGIC_LAMBDA)  # pasted instead of passed by reference: the same fix
        self.assertEqual(rc, 2)
        self.review("logic", LOGIC_LAMBDA, "accept", "r1")
        rc, _, err_ = self.guard(marker)
        self.assertEqual(rc, 0, err_)

    def test_a_widget_fix_needs_the_ui_review_too_and_a_rejection_holds(self):
        self.solver_return(UI_LAMBDA)
        self.review("logic", UI_LAMBDA, "accept", "r1")
        rc, _, err_ = self.guard(UI_LAMBDA)
        self.assertEqual(rc, 2)
        self.assertIn("no ui review", err_)
        time.sleep(0.05)
        self.review("ui", UI_LAMBDA, "reject", "r2")
        rc, _, err_ = self.guard(UI_LAMBDA)
        self.assertEqual(rc, 2)
        self.assertIn("rejected", err_)

    def test_other_lambdas_need_no_review(self):
        self.solver_return(LOGIC_LAMBDA)
        rc, _, err_ = self.guard('eSpace => { eSpace.ServerActions.Named("Other").Description = "y"; }')
        self.assertEqual(rc, 0, err_)

    # ---------------------------------------------------------------- the capture sweep
    def background_agent(self, aid, typ="t2r-solver", report=None, done=True, meta=True):
        """A launch record in returns/ and the subagent transcript Claude Code writes next to the session's."""
        (self.run_ / "returns").mkdir(exist_ok=True)
        (self.run_ / "returns" / f"launch-{aid}.json").write_text(json.dumps(
            {"agentId": aid, "subagent_type": typ, "phase": "merge", "promptSha256": "x", "shard": [1, 2]}))
        sess = self.root / "projects" / "sess1.jsonl"
        d = sess.with_suffix("") / "subagents"
        d.mkdir(parents=True, exist_ok=True)
        sess.write_text("")
        rows = [{"message": {"role": "user", "content": "solve\nT2R-SHARD: 1/2"}}]
        if report is not None:
            rows.append({"message": {"role": "assistant", "content": [{"type": "tool_use", "name": "SubagentHandback", "input": {"message": report}}]}})
        (d / f"agent-{aid}.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        if meta:
            (d / f"agent-{aid}.meta.json").write_text(json.dumps({"agentType": typ, "finished": done}))
        return sess

    def post_tool(self, sess, script=None):
        evt = {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}, "tool_response": "",
               "transcript_path": str(sess), "session_id": "s"}
        return py(script or HERE.parent / "scripts" / "decision_log.py", self.root, evt)

    def test_a_finished_background_return_is_saved_on_the_next_tool_call(self):
        sess = self.background_agent("b1", report=json.dumps({"role": "solve", "findings": []}))
        rc, _, err_ = self.post_tool(sess)
        self.assertEqual(rc, 0, err_)
        v = json.loads((self.run_ / "returns" / "t2r-solver-b1.json").read_text(encoding="utf-8"))
        self.assertEqual((v["capturedBy"], v["source"], v["shard"], v["role"]), ("hook", "sweep", "1/2", "solve"))
        self.assertIn("launchedAt", v)

    def test_the_sweep_waits_for_a_running_agent_and_never_saves_twice(self):
        sess = self.background_agent("b2", report=None, done=False)
        self.post_tool(sess)
        self.assertFalse((self.run_ / "returns" / "t2r-solver-b2.json").exists())
        sess = self.background_agent("b3", report=json.dumps({"role": "solve", "findings": []}))
        self.post_tool(sess)
        p = self.run_ / "returns" / "t2r-solver-b3.json"
        t = p.stat().st_mtime
        time.sleep(0.05)
        self.post_tool(sess)
        self.assertEqual(p.stat().st_mtime, t)

    def test_a_running_agents_transcript_is_parsed_again_only_when_it_changes(self):
        # every hook call of the run sweeps in a fresh process: a long-running analyst must not cost a full parse each time
        sys.path.insert(0, str(HERE.parent / "scripts"))
        import capture_return as cr
        sess = self.background_agent("b7", report=None, done=False)
        evt = {"hook_event_name": "PostToolUse", "tool_name": "Bash", "transcript_path": str(sess), "session_id": "s"}
        calls, real = [], cr.handback_text
        cr.handback_text = lambda p: (calls.append(p), real(p))[1]
        try:
            for _ in range(3):
                self.assertEqual(cr.sweep(self.run_, evt), [])
            self.assertEqual(len(calls), 1)
            self.background_agent("b7", report=json.dumps({"role": "solve", "findings": []}), done=True)   # it finishes: transcript and meta change
            self.assertEqual(cr.sweep(self.run_, evt), ["t2r-solver-b7.json"])
            self.assertEqual(len(calls), 2)
            self.assertEqual(cr.sweep(self.run_, evt), [])
            self.assertEqual(len(calls), 2)   # saved: no launch without a return is left to look at
        finally:
            cr.handback_text = real

    def test_a_comment_or_spacing_edit_of_a_solver_fix_is_still_that_fix(self):
        # the review gate does not key on the exact text: a comment or a changed space does not make a rejected fix a "new" lambda
        self.solver_return(LOGIC_LAMBDA)
        variants = [LOGIC_LAMBDA.replace("{ var a", "{ /* retry */ var a"),
                    LOGIC_LAMBDA.replace("a.Description =", "a.Description   =").replace("; ", ";\n    "),
                    LOGIC_LAMBDA.replace("{ var a", "{ // retry\n var a")]
        for v in variants:
            rc, _, err_ = self.guard(v)
            self.assertEqual((rc, "no logic review" in err_), (2, True), v)
        self.review("logic", LOGIC_LAMBDA, "reject", "r1")
        for v in variants:
            rc, _, err_ = self.guard(v)
            self.assertEqual((rc, "rejected" in err_), (2, True), v)
        time.sleep(0.05)
        self.review("logic", LOGIC_LAMBDA, "accept", "r2")
        for v in variants:
            self.assertEqual(self.guard(v)[0], 0, v)
        self.assertEqual(self.guard(LOGIC_LAMBDA.replace('"x"', '"y"'))[0], 0)   # different code is a different lambda: no solver's fix

    def test_group_ids_never_move_to_other_units_when_the_errors_change(self):
        # solver returns, reviews and --group name a group by its id: an error-groups re-run after the applies does not renumber them
        r, eg = self.groups()
        first = {tuple(g["units"]): g["id"] for g in eg["groups"]}
        self.assertEqual(sorted(first.values()), sorted(f"G{i}" for i in range(1, len(first) + 1)))
        gone = ("Item_Edit", "Item_Edit_OnNotifyChangeImageSrv", "Item_Edit_OnNotifyImportSrv")
        val = json.loads((self.run_ / "validation.json").read_text(encoding="utf-8"))
        val["errors"] = [e for e in val["errors"] if e["ownerKey"] not in ("k3", "k4", "k5", "k6", "k7")]   # the biggest group is fixed
        val["errors"].append({**err("k11", "/Popup_Item_Edit/Widget", "Can't identify 'Foo' element in expression."), "unit": "Popup_Item_Edit"})
        (self.run_ / "validation.json").write_text(json.dumps(val), encoding="utf-8")
        r, eg = self.groups()
        after = {tuple(g["units"]): g["id"] for g in eg["groups"]}
        self.assertNotIn(gone, after)
        for units, gid in after.items():
            if units in first:
                self.assertEqual(gid, first[units], units)
            else:
                self.assertNotIn(gid, first.values(), units)   # a new group never takes an id an earlier one had
        self.assertNotIn(first[gone], after.values())
        self.assertGreater(eg["lastGroupNumber"], len(first))

    def test_a_swept_return_keeps_the_time_the_agent_finished(self):
        sess = self.background_agent("b6", report=json.dumps({"role": "solve", "findings": []}))
        tf = sess.with_suffix("") / "subagents" / "agent-b6.jsonl"
        os.utime(tf, (time.time() - 600, time.time() - 600))
        self.post_tool(sess)
        self.assertAlmostEqual((self.run_ / "returns" / "t2r-solver-b6.json").stat().st_mtime, tf.stat().st_mtime, delta=1)

    def test_the_sweep_runs_before_the_guards_read_returns(self):
        sess = self.background_agent("b4", report=json.dumps({"role": "solve", "findings": []}))
        evt = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}, "transcript_path": str(sess)}
        rc, _, err_ = py(HERE.parent / "scripts" / "file_guard.py", self.root, evt)
        self.assertEqual(rc, 0, err_)
        self.assertTrue((self.run_ / "returns" / "t2r-solver-b4.json").exists())

    def test_a_finished_agent_with_no_report_is_saved_as_unparsed(self):
        sess = self.background_agent("b5", report=None, done=True)
        self.post_tool(sess)
        v = json.loads((self.run_ / "returns" / "t2r-solver-b5.json").read_text(encoding="utf-8"))
        self.assertTrue(v.get("unparsed"))

    def test_the_manager_cannot_write_a_subagent_transcript(self):
        target = "C:/Users/u/.claude/projects/p/sess/subagents/agent-x.jsonl"
        for ti in ({"tool_name": "Write", "tool_input": {"file_path": target, "content": "{}"}},
                   {"tool_name": "Bash", "tool_input": {"command": f"echo x > {target}"}}):
            rc, _, err_ = py(HERE.parent / "scripts" / "file_guard.py", self.root, {"hook_event_name": "PreToolUse", **ti})
            self.assertEqual(rc, 2, ti)
            self.assertIn("transcript", err_)

    # ---------------------------------------------------------------- hooks
    def test_capture_saves_solver_and_reviewer_returns(self):
        for typ, aid in (("t2r-solver", "a1"), ("t2r-reviewer", "a2")):
            evt = {"hook_event_name": "PostToolUse", "tool_name": "Agent", "tool_use_id": "toolu_" + aid,
                   "tool_input": {"subagent_type": typ, "prompt": "solve\nT2R-SHARD: 1/2", "description": "d"},
                   "tool_response": {"status": "completed", "agentId": aid, "content": json.dumps({"role": "solve", "findings": []})}}
            r = subprocess.run([sys.executable, str(CAPTURE)], input=json.dumps(evt), capture_output=True, text=True,
                               env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)})
            self.assertEqual(r.returncode, 0, r.stderr)
            v = json.loads((self.run_ / "returns" / f"{typ}-{aid}.json").read_text(encoding="utf-8"))
            self.assertEqual(v["capturedBy"], "hook")
            self.assertEqual(v["shard"], "1/2")
        self.assertFalse(list(self.run_.glob("security-*.json")))

    def test_the_gate_blocks_on_a_solver_security_finding(self):
        (self.run_ / "ledger.json").write_text(json.dumps({"history": []}))
        self.save_return("t2r-solver", "s9", {"role": "solve", "findings": [
            {"unit": "Block1", "severity": "security", "defect": "ships the user's password", "ruleCite": "data-sensitivity.md"}]})
        time.sleep(0.05)
        (self.run_ / "security-1.json").write_text(json.dumps({"role": "security", "auditedUnits": [n for _, n in DUMPS], "findings": [],
                                                               "capturedBy": "hook"}))
        (self.run_ / "leak-check.json").write_text(json.dumps({"flagged": [], "status": "clean"}))
        with open(self.run_ / "decision-log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"tool": "mcp__servicestudio__getDataExposure", "t": time.time(), "failed": False}) + chr(10))
        rc, _, err_ = py(GATE, self.root, {"tool_name": "mcp__servicestudio__omlMerge",
                                           "tool_input": {"input": {"eSpaceName": "S", "mutatedOmlPath": "C:/o.oml"}}})
        self.assertEqual(rc, 2)
        self.assertIn("t2r-solver", err_)


if __name__ == "__main__":
    unittest.main()
