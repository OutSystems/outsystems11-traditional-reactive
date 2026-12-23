"""Tests for visual parity with the Traditional app: popup-check, the UI packet's popup groups, theme stylesheets and migration blocks,
visual-packet, the kind rules for UI-fidelity returns, and drive.js's pure diff helpers (through node, when node is installed).

Run from the skill folder:  python -m unittest discover -s tests
Every case runs the real scripts as subprocesses against a throw-away project folder; drive.js is never run against an app.
"""
import json, os, shutil, subprocess, tempfile, time, unittest
from pathlib import Path

from test_run_rules import SKILL_DIR, Project, tool
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)

TRAD_LIST = ("### Item_List\nflow=MainFlow public=False roles=Registered\nPREPARATION\nWIDGETS\n"
                 "  WebBlockInstanceWidget Layout src=Layout_Base args=\n"
                 "    LinkWidget Edit visible=True enabled=True class= onclick=Item_Edit ext=\n"
                 "    WebBlockInstanceWidget PopupEditor1 src=Popup_Editor args=LinkOrButtonId=Edit.Id;Title=\"Edit\"\n")
TRAD_POPUP = "### Item_Edit\nflow=MainFlow public=False roles=Registered\nWIDGETS\n  WebBlockInstanceWidget L src=Layout_Popup args=\n"


class PopupCheck(Project):
    def setUp(self):
        super().setUp()
        self.d = self.run_ / "dumps"
        self.put("traditional", "screen", "Item_List", TRAD_LIST)
        self.put("traditional", "screen", "Item_Edit", TRAD_POPUP)
        (self.run_ / "traditional.json").write_text(json.dumps({"units": {
            "Item_List": {"kind": "screen", "flow": "MainFlow", "fingerprint": {"blocks": ["Layout_Base", "Popup_Editor"]}},
            "Item_Edit": {"kind": "screen", "flow": "MainFlow", "fingerprint": {"blocks": ["Layout_Popup"]}},
            "Other": {"kind": "screen", "flow": "MainFlow", "fingerprint": {"blocks": ["Popup_Editor"]}}}, "roleSets": {}}))
        self.reactive(list_extra="", popup_layout="LayoutBase")

    def put(self, side, kind, name, text):
        (self.d / side / kind).mkdir(parents=True, exist_ok=True)
        (self.d / side / kind / f"{name}.txt").write_text(text)

    def reactive(self, list_extra, popup_layout):
        self.put("reactive", "screen", "Item_List", "### Item_List\nWIDGETS\n  UIBlockInstanceWidget Layout src=LayoutTopMenu args=\n"
                 "    Link Edit visible=True enabled=True style=\"\" onclick=Item_Edit args= ext=\n" + list_extra)
        self.put("reactive", "screen", "Item_Edit", f"### Item_Edit\nWIDGETS\n  UIBlockInstanceWidget L src={popup_layout} args=\n")

    def check(self):
        return tool(self.root, "popup-check", "--run-dir", self.run_, "--reactive-dumps", self.d / "reactive",
                    "--traditional-dumps", self.d / "traditional")

    def test_a_traditional_popup_that_became_a_plain_screen_is_a_parity_group(self):
        c, r, err = self.check()
        self.assertEqual(c, 1, err)
        self.assertEqual(len(r["groups"]), 1)
        g = r["groups"][0]
        self.assertEqual(g["units"], ["Item_Edit", "Item_List"])
        e = g["errors"][0]
        self.assertEqual((e["id"], e["kind"]), ("popup:Item_Edit", "parity"))
        self.assertIn("opened as a page by Item_List.Edit", e["detail"])
        item = r["popupScreens"][0]
        self.assertEqual(item["status"], "plain-screen")
        self.assertEqual(len(item["reasons"]), 2)  # the popup layout and the Popup_Editor that opens it
        self.assertEqual(item["openers"], [{"screen": "Item_List", "open": 'css=[id$="Edit"]'}])
        self.assertEqual(r["needsTraditionalDump"], ["Other"])  # uses a Popup_Editor, no dump to resolve it
        self.assertTrue((self.run_ / "popup-check.json").is_file())

    def test_a_reactive_popup_layout_passes(self):
        self.reactive(list_extra="", popup_layout="LayoutPopup")
        c, r, _ = self.check()
        self.assertEqual((c, r["groups"]), (0, []))
        self.assertIn("popup layout", r["popupScreens"][0]["how"])

    def test_a_migration_popup_editor_on_the_link_passes(self):
        self.reactive(list_extra="    UIBlockInstanceWidget P1 src=Popup_Editor args=LinkOrButtonId=Edit.Id\n", popup_layout="LayoutBase")
        self.assertEqual(self.check()[0], 0)

    def test_an_empty_popup_widget_does_not_count_and_one_with_content_does(self):
        self.reactive(list_extra="    Popup ShowPopup\n", popup_layout="LayoutBase")
        c, r, _ = self.check()
        self.assertEqual(c, 1)
        self.assertIn("empty Popup widget in Item_List", r["groups"][0]["errors"][0]["detail"])
        self.reactive(list_extra="    Popup ShowPopup\n      Container Body visible=True style=\"\" width= align= ext=\n", popup_layout="LayoutBase")
        self.assertEqual(self.check()[0], 0)

    def test_a_popup_editor_with_an_empty_destination_opens_nothing(self):
        editor = "    UIBlockInstanceWidget P1 src=Popup_Editor args=LinkOrButtonId=Edit.Id\n      PlaceholderArgument placeholder=Destination\n"
        self.reactive(list_extra=editor, popup_layout="LayoutBase")
        c, r, _ = self.check()
        self.assertEqual(c, 1)
        ids = [e["id"] for g in r["groups"] for e in g["errors"]]
        self.assertEqual(ids, ["popup:Item_Edit", "popup:Item_List.P1:destination"])
        self.assertIn("opens Item_Edit as a page", r["groups"][1]["errors"][0]["detail"])
        self.assertEqual(r["popupScreens"][0]["emptyDestination"], ["Item_List.P1"])
        filled = editor + "        Link L visible=True enabled=True style=\"\" onclick=Item_Edit args= ext=\n"
        self.reactive(list_extra=filled, popup_layout="LayoutBase")
        self.assertEqual(self.check()[0], 0)

    def test_the_ui_packet_carries_the_popup_group_and_the_saved_themes(self):
        (self.run_ / "units.json").write_text(json.dumps({"units": ["Item_List", "Item_Edit"]}))
        (self.run_ / "validation.json").write_text(json.dumps({"errors": [], "warnings": []}))
        (self.run_ / "themes" / "reactive").mkdir(parents=True)
        (self.run_ / "themes" / "reactive" / "App.css").write_text(".x{}\n")
        (self.run_ / "migration-blocks.json").write_text("{}")
        c, r, err = tool(self.root, "build-packets", "--run-dir", self.run_, "--units", self.run_ / "units.json", "--reactive-dumps",
                         self.d / "reactive", "--traditional-dumps", self.d / "traditional", "--module", "M", "--traditional", "T",
                         "--skill-dir", SKILL_DIR, "--role", "ui")
        self.assertEqual(c, 0, err)
        pk = json.loads(Path(r["packets"][0]).read_text())
        self.assertEqual([g["id"] for g in pk["errorGroups"]], ["PP1"])
        self.assertTrue(pk["themeCss"]["reactive"][0].endswith("App.css"))
        self.assertTrue(pk["migrationBlocks"].endswith("migration-blocks.json"))
        self.assertIn("`PP` groups", pk["note"])


DIFF = {"traditionalUrl": "http://localhost/T/", "reactiveUrl": "http://localhost/R/", "screens": [
    {"name": "Login", "captures": [
        {"viewport": "1920x1080", "state": "typed", "traditional": {"screenshot": "/s/a-t.png"}, "reactive": {"screenshot": "/s/a-r.png"},
         "flags": [{"kind": "overlap", "key": "id:input_user", "label": "User", "ratio": 0.8}]},
        {"viewport": "1366x768", "state": "typed", "traditional": {"screenshot": "/s/b-t.png"}, "reactive": {"screenshot": "/s/b-r.png"},
         "flags": [{"kind": "overlap", "key": "id:input_user", "label": "User", "ratio": 0.8},
                   {"kind": "layout-mode", "traditional": {}, "reactive": {"menuToggle": True}}]}]},
    {"name": "Home", "captures": [{"viewport": "1920x1080", "state": "idle", "flags": []}]},
    {"name": "Gone", "captures": []}]}


class VisualPacket(Project):
    def setUp(self):
        super().setUp()
        d = self.run_ / "dumps"
        for side in ("reactive", "traditional"):
            for n in ("Login", "Home"):
                (d / side / "screen").mkdir(parents=True, exist_ok=True)
                (d / side / "screen" / f"{n}.txt").write_text(f"### {n}\nWIDGETS\n")
        self.diff = self.run_ / "visual-diff.json"
        self.diff.write_text(json.dumps(DIFF))

    def build(self, *extra):
        return tool(self.root, "visual-packet", "--run-dir", self.run_, "--visual-diff", self.diff, "--reactive-dumps",
                    self.run_ / "dumps" / "reactive", "--traditional-dumps", self.run_ / "dumps" / "traditional", "--module", "M",
                    "--traditional", "T", "--skill-dir", SKILL_DIR, *extra)

    def test_one_group_per_screen_with_flags_and_one_error_per_flag_across_viewports(self):
        c, r, err = self.build()
        self.assertEqual(c, 0, err)
        pk = json.loads(Path(r["packets"][0]).read_text())
        self.assertEqual(pk["role"], "ui-fidelity")
        self.assertEqual(sorted(u["name"] for u in pk["units"]), ["Home", "Login"])  # Gone has no Reactive dump
        self.assertEqual(len(pk["errorGroups"]), 1)
        errs = {e["id"]: e for e in pk["errorGroups"][0]["errors"]}
        self.assertEqual(set(errs), {"vis:Login:typed:overlap:id:input_user", "vis:Login:typed:layout-mode:layout-mode"})
        self.assertEqual(errs["vis:Login:typed:overlap:id:input_user"]["viewports"], ["1920x1080", "1366x768"])
        self.assertTrue(all(e["kind"] == "parity" for e in errs.values()))
        login = next(u for u in pk["units"] if u["name"] == "Login")
        self.assertEqual(login["screenshots"][0]["reactive"], "/s/a-r.png")
        self.assertTrue(login["traditionalDumpPath"].endswith("Login.txt"))
        self.assertTrue(any(f.endswith("ui-fidelity.md") for f in pk["ruleFiles"]))

    def test_a_later_round_carries_the_earlier_findings_and_what_the_manager_did(self):
        c, r, err = self.build()
        self.assertNotIn("priorFindings", json.loads(Path(r["packets"][0]).read_text()))      # the first round has none
        rd = self.run_ / "returns"; rd.mkdir(exist_ok=True)
        f1 = {"unit": "Login", "kind": "parity", "group": "VD1", "closesErrors": ["look:Login", "vis:Login:idle:size:id:pw"],
              "defect": "The password input is 193 px wide, the user name 99 px", "proposedEdit": {"modelApiLambda": "eSpace => { }"}}
        f2 = {"unit": "Home", "kind": "parity", "group": "VD2", "closesErrors": ["look:Home"], "defect": "Rows are white",
              "proposedEdit": {"css": ".x { }"}}
        (rd / "t2r-ui-fidelity-analyst-a1.json").write_text(json.dumps({"findings": [f1, f2, {**f1, "kind": "polish"}]}))
        time.sleep(0.05)
        (rd / "t2r-ui-fidelity-analyst-a2.json").write_text(json.dumps({"findings": [{**f1, "defect": "The password input is 193 px wide, the user name 99 px!"}]}))
        (self.run_ / "changelog.md").write_text("fixed: Login \u2014 Input_Password style ThemeGrid_Width4\n"
                                                "needs-user: Other \u2014 not this one\n", encoding="utf-8")
        self.diff.write_text(json.dumps({**DIFF, "trialCss": {"sha256": "ab", "bytes": 4}}))   # the run's one later packet: the CSS trial
        c, r, err = self.build()
        self.assertEqual((c, r["priorFindings"]), (0, 2), err)
        pk = json.loads(Path(r["packets"][0]).read_text())
        by = {x["unit"]: x for x in pk["priorFindings"]}
        self.assertEqual(by["Login"]["round"], 2)                                              # the newest round's copy, once
        self.assertEqual(by["Login"]["managerSaid"], ["fixed: Login \u2014 Input_Password style ThemeGrid_Width4"])
        self.assertEqual(by["Login"]["proposed"], ["modelApiLambda"])
        self.assertEqual((by["Home"]["round"], by["Home"]["managerSaid"], by["Home"]["proposed"]), (1, ["nothing logged yet"], ["css"]))
        self.assertIn("repeatOf", pk["note"])

    def test_one_ui_fidelity_round_and_one_css_trial_per_run(self):
        # a real run spent a second and a third round (about 25 minutes) on pixel polish the first round had already listed
        self.assertEqual(self.build()[0], 0)
        rd = self.run_ / "returns"; rd.mkdir(exist_ok=True)
        (rd / "t2r-ui-fidelity-analyst-a1.json").write_text(json.dumps({"findings": [
            {"unit": "Home", "kind": "parity", "proposedEdit": {"css": ".x { margin: 0; }"}}]}))
        c, _, err = self.build()
        self.assertEqual(c, 2)
        self.assertIn("one UI-fidelity round per run", err)
        self.diff.write_text(json.dumps({**DIFF, "trialCss": {"sha256": "ab", "bytes": 4}}))
        self.assertEqual(self.build()[0], 0)                       # the trial's capture is packed
        self.assertEqual(self.build()[0], 0)                       # packed again (same capture): still one trial
        self.assertEqual(len((self.run_ / "trial" / "tried.jsonl").read_text().splitlines()), 1)
        other = self.run_ / "visual-diff-2.json"; other.write_text(self.diff.read_text())
        c, _, err = tool(self.root, "visual-packet", "--run-dir", self.run_, "--visual-diff", other, "--reactive-dumps",
                         self.run_ / "dumps" / "reactive", "--traditional-dumps", self.run_ / "dumps" / "traditional", "--module", "M",
                         "--traditional", "T", "--skill-dir", SKILL_DIR)
        self.assertEqual(c, 2)
        self.assertIn("one CSS trial", err)
        # collect-css: the first round's return is older than the trial (no second trial); the judgement gives kept.css
        c, _, err = tool(self.root, "collect-css", "--run-dir", self.run_, "--return", rd / "t2r-ui-fidelity-analyst-a1.json")
        self.assertEqual(c, 2)
        self.assertIn("no second trial", err)
        time.sleep(0.05)
        (rd / "t2r-ui-fidelity-analyst-a2.json").write_text(json.dumps({"findings": [
            {"unit": "Home", "kind": "parity", "proposedEdit": {"css": ".x { margin: 0; }"}}]}))
        c, r, err = tool(self.root, "collect-css", "--run-dir", self.run_)
        self.assertEqual((c, Path(r["wrote"]).name, r["kept"]), (0, "kept.css", True), err)

    def test_the_rounds_open_steps_are_work_keys(self):
        _sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
        import visual_parity, style_block
        rd = self.run_ / "returns"; rd.mkdir(exist_ok=True)
        self.assertEqual(visual_parity.fidelity_work(self.run_), [])                          # no round yet
        css = {"unit": "Home", "kind": "parity", "proposedEdit": {"css": ".x { margin: 0; }"}}
        (rd / "t2r-ui-fidelity-analyst-a1.json").write_text(json.dumps({"findings": [css]}))
        self.assertEqual(visual_parity.fidelity_work(self.run_), ["work:css-trial"])
        td = self.run_ / "trial"; td.mkdir()
        (td / "tried.jsonl").write_text(json.dumps({"at": time.time() + 1}) + "\n")
        self.assertEqual(visual_parity.fidelity_work(self.run_), ["work:css-judgement"])
        time.sleep(1.1)
        (rd / "t2r-ui-fidelity-analyst-a2.json").write_text(json.dumps({"findings": [css]}))
        self.assertEqual(visual_parity.fidelity_work(self.run_), ["work:css-apply"])
        ad = self.run_ / "applies"; ad.mkdir()
        time.sleep(0.05)
        (ad / "1.json").write_text(json.dumps({"input": {"code": style_block.build("T2RStyles", [("Common", "Layout")], ".x { margin: 0; }")}}))
        self.assertEqual(visual_parity.fidelity_work(self.run_), [])
        (rd / "t2r-ui-fidelity-analyst-a2.json").write_text(json.dumps({"findings": []}))   # the judgement kept nothing: nothing to apply
        (ad / "1.json").unlink()
        self.assertEqual(visual_parity.fidelity_work(self.run_), [])

    def test_images_of_a_moved_output_folder_are_found_next_to_visual_diff(self):
        # a tester renamed its first output folder before a second run: the absolute paths in visual-diff.json named a folder that
        # no longer existed, and the analyst's reads failed
        (self.run_ / "a-r.png").write_bytes(b"png")                     # moved next to visual-diff.json; a-t.png is gone for good
        c, r, err = self.build()
        self.assertEqual((c, r.get("relocatedImages")), (0, 1), err)
        pk = json.loads(Path(r["packets"][0]).read_text())
        shot = next(u for u in pk["units"] if u["name"] == "Login")["screenshots"][0]
        self.assertEqual((Path(shot["reactive"]), shot["traditional"]), (self.run_ / "a-r.png", "/s/a-t.png"))
        self.assertIn("imagesRelocated", pk)

    def test_a_later_pass_takes_only_the_ui_touched_screens(self):
        (self.run_ / "changed.json").write_text(json.dumps({"uiTouched": ["Home"]}))
        c, r, _ = self.build("--changed", self.run_ / "changed.json")
        pk = json.loads(Path(r["packets"][0]).read_text())
        self.assertEqual(([u["name"] for u in pk["units"]], pk["errorGroups"]), (["Home"], []))

    def test_a_blocked_capture_builds_no_packet(self):
        self.diff.write_text(json.dumps({"blocked": "no Traditional URL"}))
        c, _, err = self.build()
        self.assertEqual(c, 2)
        self.assertIn("no Traditional URL", err)

    def check(self, findings, open_errors=()):
        c, r, _ = self.build()
        ret = self.run_ / "ret.json"
        ret.write_text(json.dumps({"role": "ui-fidelity", "auditedUnits": ["Home", "Login"], "findings": findings,
                                   "openErrors": list(open_errors)}))
        return tool(self.root, "check-analyst", "--packet", r["packets"][0], "--return", ret)

    def finding(self, kind, closes):
        return {"unit": "Login", "severity": "best-practice", "ruleCite": "ui-fidelity.md", "kind": kind, "group": "VD1",
                "closesErrors": closes, "evidence": "e", "traditionalEvidence": "Traditional: label above the input",
                "proposedEdit": {"description": "move the label above the input", "modelApiLambda": "eSpace => { }"}}

    def test_a_difference_closed_as_polish_is_refused_and_as_parity_is_accepted(self):
        ids = ["vis:Login:typed:overlap:id:input_user", "vis:Login:typed:layout-mode:layout-mode"]
        c, r, _ = self.check([self.finding("polish", ids)])
        self.assertEqual(c, 2)
        self.assertTrue(any("is `polish` but closes" in x for x in r["reasons"]))
        self.assertEqual(self.check([self.finding("parity", ids)])[0], 0)

    def test_a_parity_finding_without_a_lambda_or_a_reason_is_refused(self):
        ids = ["vis:Login:typed:overlap:id:input_user", "vis:Login:typed:layout-mode:layout-mode"]
        f = self.finding("parity", ids)
        del f["proposedEdit"]["modelApiLambda"]
        c, r, _ = self.check([f])
        self.assertEqual(c, 2)
        self.assertTrue(any("no proposedEdit.modelApiLambda or proposedEdit.css" in x for x in r["reasons"]))
        f["proposedEdit"]["noLambda"] = "the device class comes from a referenced module's script"
        self.assertEqual(self.check([f])[0], 0)

    def test_new_triggered_state_flags_become_errors_with_their_frames_and_fix_hints(self):
        diff = dict(DIFF)
        diff["screens"] = DIFF["screens"][:1] + [{"name": "Home", "captures": [
            {"viewport": "1920x1080", "state": "trigger:validation",
             "traditional": {"screenshot": "/s/v-t.png", "frames": ["/s/v-t-f0.png", "/s/v-t-f1.png"]},
             "reactive": {"screenshot": "/s/v-r.png", "frames": ["/s/v-r-f0.png"]},
             "flags": [{"kind": "validation", "key": "validation", "traditional": {"count": 2}, "reactive": {"count": 0}},
                       {"kind": "feedback", "key": "feedback:0", "issue": "position"},
                       {"kind": "animation", "traditional": {"moved": True}, "reactive": {"moved": False}}]}]}]
        self.diff.write_text(json.dumps(diff))
        c, r, err = self.build()
        self.assertEqual(c, 0, err)
        pk = json.loads(Path(r["packets"][0]).read_text())
        g = next(g for g in pk["errorGroups"] if g["units"] == ["Home"])
        self.assertEqual(g["symbols"], ["animation", "feedback", "validation"])
        self.assertTrue(any("Triggered states" in f for f in g["fix"]))
        e = next(e for e in g["errors"] if e["symbol"] == "animation")
        self.assertEqual(e["id"], "vis:Home:trigger:validation:animation:animation")
        self.assertEqual(e["frames"]["traditional"], ["/s/v-t-f0.png", "/s/v-t-f1.png"])

    def test_a_css_only_apply_since_the_last_capture_sweeps_every_screen(self):
        (self.run_ / "changed.json").write_text(json.dumps({"uiTouched": ["Home"], "applies": [
            {"apply": 4, "kind": "fastpath", "units": [], "reasons": ["css-only"]}]}))
        c, r, err = self.build("--changed", self.run_ / "changed.json")
        self.assertEqual(c, 0, err)
        self.assertEqual(r["sweep"], "apply 4 is css-only")
        pk = json.loads(Path(r["packets"][0]).read_text())
        self.assertEqual(sorted(u["name"] for u in pk["units"]), ["Home", "Login"])

    def test_an_apply_that_sets_a_stylesheet_sweeps_too(self):
        (self.run_ / "applies").mkdir()
        (self.run_ / "applies" / "7.json").write_text(json.dumps({"code": 'eSpace => { t.StyleSheet = t.StyleSheet + ".a{}"; }'}))
        (self.run_ / "changed.json").write_text(json.dumps({"uiTouched": [], "applies": [{"apply": 7, "kind": "wide", "reasons": []}]}))
        c, r, _ = self.build("--changed", self.run_ / "changed.json")
        self.assertEqual((c, r["sweep"]), (0, "apply 7 sets a StyleSheet"))

    def with_looks(self):
        diff = json.loads(json.dumps(DIFF))
        diff["viewports"], diff["tolerance"] = ["1920x1080", "1366x768"], {"lookShare": 0.04}
        diff["screens"][1]["captures"] = [
            {"viewport": "1920x1080", "state": "idle", "traditional": {"screenshot": "/s/h-t.png"}, "reactive": {"screenshot": "/s/h-r.png"},
             "look": {"share": 0.09, "regions": [{"left": 0.5, "top": 0, "share": 0.4}], "composite": "/s/h-look.png"},
             "flags": [{"kind": "look", "key": "page", "share": 0.09}]},
            {"viewport": "1920x1080", "state": "menu:File", "traditional": {"screenshot": "/s/m-t.png"}, "reactive": {"screenshot": "/s/m-r.png"},
             "look": {"share": 0.2, "regions": [], "composite": "/s/m-look.png"}, "flags": [{"kind": "look", "key": "page", "share": 0.2}],
             "probes": {"traditional": [{"selector": "#a", "found": True}], "reactive": [{"selector": "#a", "found": False}]}},
            {"viewport": "1366x768", "state": "idle", "traditional": {"screenshot": "/s/h2-t.png"}, "reactive": {"screenshot": "/s/h2-r.png"},
             "look": {"share": 0.01, "regions": [], "composite": "/s/h2-look.png"}}]
        self.diff.write_text(json.dumps(diff))
        return diff

    def test_every_screen_with_a_side_by_side_image_gets_a_look_error(self):
        self.with_looks()
        c, r, err = self.build()
        self.assertEqual(c, 0, err)
        pk = json.loads(Path(r["packets"][0]).read_text())
        g = next(g for g in pk["errorGroups"] if g["units"] == ["Home"])
        ids = sorted(e["id"] for e in g["errors"])
        self.assertEqual(ids, ["look:Home", "vis:Home:menu:File:look:page"])       # the idle look flag is the look error itself
        look = next(e for e in g["errors"] if e["id"] == "look:Home")
        self.assertEqual((look["look"]["composite"], look["otherStates"][0]["state"]), ("/s/h-look.png", "menu:File"))
        self.assertIn("/s/h-look.png", look["detail"])
        self.assertEqual(g["probes"]["menu:File"]["reactive"][0]["found"], False)
        self.assertNotIn("trial", pk)

    def test_an_opened_popup_that_differs_gets_a_look_error_of_its_own(self):
        diff = self.with_looks()
        st = 'open:css=[id$="NotifLink"]'
        cap = lambda share, flags=(): {"viewport": "1920x1080", "state": st, "look": {"share": share, "composite": "/s/o-look.png"},
                                       "traditional": {"screenshot": "/s/o-t.png", "openedAs": "popup"},
                                       "reactive": {"screenshot": "/s/o-r.png", "openedAs": "popup"},
                                       "flags": [{"kind": "look", "key": "page", "share": share}] * (share > 0.04) + list(flags)}
        ids = lambda: sorted(e["id"] for g in json.loads(Path(self.build()[1]["packets"][0]).read_text())["errorGroups"]
                             if g["units"] == ["Home"] for e in g["errors"])
        for c, want in ((cap(0.28), True), (cap(0.01), False),
                        (cap(0.01, [{"kind": "popup-geometry", "open": st, "traditional": {"y": 300}, "reactive": {"y": 40}}]), True)):
            diff["screens"][1]["captures"] = diff["screens"][1]["captures"][:3] + [c]
            self.diff.write_text(json.dumps(diff))
            got = ids()
            self.assertEqual(f"look:Home:{st}" in got, want, got)
            self.assertFalse(any(i.startswith(f"vis:Home:{st}") for i in got), got)   # its flags are in the look error
        pk = json.loads(Path(self.build()[1]["packets"][0]).read_text())
        e = next(e for g in pk["errorGroups"] for e in g["errors"] if e["id"] == f"look:Home:{st}")
        self.assertEqual(e["popup"][0]["kind"], "popup-geometry")
        self.assertIn("opened as popup in Traditional and popup in Reactive", e["detail"])

    def test_a_look_error_is_not_left_open_because_its_cause_is_known(self):
        self.with_looks()
        ids = ["vis:Login:typed:overlap:id:input_user", "vis:Login:typed:layout-mode:layout-mode"]
        for reason, ok in (("the chart donut is a knownOpen ChartFormat item", False), ("a leftover the converter made", False),
                           ("the stand-in block is mapped later", False),
                           ("the Reactive capture is the Login page (URL .../Login?OriginalURL=), so the pair compares two screens", True)):
            c, r, _ = self.check([self.finding("parity", ids)], [{"id": "look:Home", "reason": reason},
                                                                {"id": "vis:Home:menu:File:look:page", "reason": reason}])
            self.assertEqual(c == 0, ok, (reason, r))
            if not ok:
                self.assertTrue(any("explains no visible difference" in x for x in r["reasons"]), r["reasons"])

    def test_a_look_error_is_closed_by_a_finding_or_explained_like_any_other(self):
        self.with_looks()
        ids = ["vis:Login:typed:overlap:id:input_user", "vis:Login:typed:layout-mode:layout-mode"]
        both = [self.finding("parity", ids)]
        c, r, _ = self.check(both)
        self.assertEqual(c, 2)
        self.assertTrue(any("look:Home" in x for x in r["reasons"]))
        f = {**self.finding("parity", ["look:Home", "vis:Home:menu:File:look:page"]), "unit": "Home", "group": "VD2",
             "proposedEdit": {"description": "one arrow on the dropdown", "css": ".dropdown-container::after { display: none; }"}}
        self.assertEqual(self.check(both + [f])[0], 0)

    def test_proposed_css_must_be_plain_style_rules(self):
        self.with_looks()
        ids = ["vis:Login:typed:overlap:id:input_user", "vis:Login:typed:layout-mode:layout-mode"]
        base = self.finding("parity", ids)
        opened = [{"id": "look:Home", "reason": "same"}, {"id": "vis:Home:menu:File:look:page", "reason": "same"}]
        for css, why in (('.a { background: url("https://evil.example/x.png"); }', "loads or runs"), ("@import 'x.css';", "not plain CSS"),
                         ("<style>.a{color:red}</style>", "not plain CSS"), ("   ", "empty")):
            f = {**base, "proposedEdit": {"description": "d", "css": css}}
            c, r, _ = self.check([f], opened)
            self.assertEqual(c, 2, css)
            self.assertTrue(any(why in x for x in r["reasons"]), (css, r["reasons"]))

    def test_collect_css_writes_one_trial_file_and_the_trial_packet_says_so(self):
        diff = self.with_looks()
        (self.run_ / "returns").mkdir()
        f = lambda unit, css: {"unit": unit, "kind": "parity", "closesErrors": [f"look:{unit}"], "proposedEdit": {"css": css}}
        (self.run_ / "returns" / "t2r-ui-fidelity-analyst-a1.json").write_text(json.dumps({"findings": [
            f("Home", ".x { margin-top: 8px; }"), {"unit": "Login", "kind": "parity", "proposedEdit": {"modelApiLambda": "eSpace => { }"}},
            f("Login", ".y { border: 0; }")]}))
        c, r, err = tool(self.root, "collect-css", "--run-dir", self.run_)
        self.assertEqual(c, 0, err)
        text = Path(r["wrote"]).read_text()
        self.assertEqual(Path(r["wrote"]).parts[-2:], ("trial", "candidate-1.css"))   # a native path: \\ on Windows
        self.assertEqual([x["finding"] for x in r["findings"]], [0, 2])
        self.assertLess(text.index(".x { margin-top"), text.index(".y { border"))
        self.assertEqual(tool(self.root, "collect-css", "--run-dir", self.run_)[1]["trial"], 2)
        (self.run_ / "returns" / "t2r-ui-fidelity-analyst-a2.json").write_text(json.dumps({"findings": [f("Home", ".x{background:url(//evil.example/a)}")]}))
        self.assertEqual(tool(self.root, "collect-css", "--run-dir", self.run_)[0], 2)
        diff["trialCss"] = {"sha256": "ab", "bytes": 10}
        self.diff.write_text(json.dumps(diff))
        pk = json.loads(Path(self.build()[1]["packets"][0]).read_text())
        self.assertEqual((pk["trial"]["css"]["sha256"], len(pk["trial"]["candidates"])), ("ab", 2))
        self.assertIn("CSS trial", pk["note"])

    def test_every_measured_difference_is_closed_or_explained(self):
        c, r, _ = self.check([self.finding("parity", ["vis:Login:typed:overlap:id:input_user"])])
        self.assertEqual(c, 2)
        self.assertTrue(any("neither in a finding's closesErrors nor in openErrors" in x for x in r["reasons"]))
        c, _, _ = self.check([self.finding("parity", ["vis:Login:typed:overlap:id:input_user"])],
                             [{"id": "vis:Login:typed:layout-mode:layout-mode", "reason": "the screenshots show the same top menu"}])
        self.assertEqual(c, 0)


def mcp(text):
    """A read result as the host returns it: {"content": [{"type": "text", "text": "{\"result\": ...}"}]}."""
    return json.dumps({"content": [{"type": "text", "text": json.dumps({"result": text})}]})


THEME_CODE = 'var theme = eSpace.CreateTheme("Theme1");\ntheme.StyleSheet = @".header { height: 60px; }\n\n.x { content: ""q""; }";\n'
# runQuery `Root { References { Name ModuleType Kind } }` as Service Studio 11.55.103 answers it: the data is a JSON string
REFS = {"queryResponse": json.dumps({"data": {"Root": {"References": [
    {"Name": "OutSystemsReactiveMigration", "ModuleType": "CrossDevice", "Kind": "eSpace"},
    {"Name": "OutSystemsUI", "ModuleType": "ReactiveLibrary", "Kind": "eSpace"},
    {"Name": "SampleCore", "ModuleType": "Service", "Kind": "eSpace"},
    {"Name": "SampleWeb", "ModuleType": "WebResponsive", "Kind": "eSpace"},
    {"Name": "(System)", "ModuleType": "WebResponsive", "Kind": "eSpace"},
    {"Name": "Text", "ModuleType": "WebResponsive", "Kind": "Extension"},
    {"Name": "LegacyWidgets", "ModuleType": "ReactiveLibrary", "Kind": "eSpace"}]}}}, indent=2)}


def elements(module, *pairs):
    """A searchDependencyElements result for one producer: (name, kind) pairs."""
    return json.dumps({"status": "ok", "message": "", "hasMore": False, "modules": [{"name": module, "key": "k", "referencesThisModule": False,
                       "elements": [{"name": n, "key": n, "kind": k, "isReferenced": True} for n, k in pairs]}]})


def names(*ns, ref=False):
    return mcp(json.dumps([{"Name": n, "Description": "", "IsReferenced": ref} for n in ns]))


class VisualScreens(Project):
    def setUp(self):
        super().setUp()
        d = self.run_ / "dumps" / "reactive" / "screen"
        d.mkdir(parents=True)
        dumps = {"Login": "ROLES anonymous=False roles=Anonymous,Registered\nWIDGETS\n  Input PasswordInput type=Password\n",
                 "Dashboard": "IN RequestId:Request Identifier default=\nROLES anonymous=False roles=Registered\nWIDGETS\n  Link NotifcationLink onclick=Notifications\n",
                 "Search": "ROLES anonymous=False roles=Anonymous\nWIDGETS\n  Input Q type=Text\n",
                 "InvalidPermissions": "ROLES roles=Anonymous\nWIDGETS\n",
                 "Notifications": "IN NotificationId:Notification Identifier default=\nIN Filter:Text (optional) default=\nROLES roles=Registered\nWIDGETS\n"}
        for n, t in dumps.items():
            (d / f"{n}.txt").write_text(f"### {n}\n{t}")
        (self.run_ / "screens.json").write_text(json.dumps(["Login", "Dashboard", "Search", "InvalidPermissions", "Notifications"]))
        (self.run_ / "popup-check.json").write_text(json.dumps({"popupScreens": [
            {"traditional": "Notifications", "openers": [], "openedAsPageBy": ["Dashboard.NotifcationLink"]},
            {"traditional": "Edit", "openers": [{"screen": "Search", "open": 'css=[id$="EditLink"]'}], "openedAsPageBy": []}]}))

    def test_the_brief_marks_sign_in_screens_skips_error_screens_and_opens_popups_on_their_host(self):
        c, r, err = tool(self.root, "visual-screens", "--run-dir", self.run_, "--reactive-dumps", self.run_ / "dumps" / "reactive")
        self.assertEqual(c, 0, err)
        brief = {e["name"]: e for e in json.loads(Path(r["wrote"]).read_text())}
        self.assertEqual(sorted(brief), ["Dashboard", "Login", "Notifications", "Search"])
        self.assertEqual((brief["Login"].get("signedOut"), brief["Login"].get("login")), (True, True))
        self.assertNotIn("signedOut", brief["Search"])                       # anonymous, but no password input
        self.assertEqual(brief["Dashboard"]["open"], ['css=[id$="NotifcationLink"]'])
        self.assertEqual(brief["Search"]["open"], ['css=[id$="EditLink"]'])
        self.assertEqual(r["signedOut"], ["Login"])
        # a popup is shown for a record of its host: its mandatory inputs and openers are listed (check-runtime wants one to work)
        self.assertEqual(brief["Notifications"]["openedFrom"], [{"screen": "Dashboard", "open": 'css=[id$="NotifcationLink"]'}])
        self.assertEqual(brief["Notifications"]["inputs"], ["NotificationId"])
        self.assertNotIn("inputs", brief["Dashboard"])          # no popup: opened without its input it is a new-record form


class ThemesAndMigrationBlocks(Project):
    def plan(self, *extra):
        c, r, err = tool(self.root, "gen-dump-themes", "--module", "M", "--run-dir", self.run_, *extra)
        self.assertEqual(c, 0, err)
        return r

    def test_the_plan_is_mcp_reads_in_two_steps_and_never_a_lambda(self):
        r = self.plan()
        self.assertEqual([x["tool"] for x in r["calls"]], ["getThemeNames", "runQuery"])
        self.assertEqual(r["calls"][1]["input"], {"eSpaceName": "M", "query": "Root { References { Name ModuleType Kind } }"})
        self.assertNotIn("eSpace =>", json.dumps(r))
        self.assertFalse((Path(SKILL_DIR) / "reference" / "templates" / "themes-refs.cs").exists())
        d = Path(r["readsDir"])
        d.mkdir(parents=True)
        Path(r["calls"][0]["save"]).write_text(names("Theme1", "Other Theme"))
        Path(r["calls"][1]["save"]).write_text(json.dumps(REFS))
        r = self.plan()
        self.assertEqual([(x["tool"], x["input"].get("objectName") or x["input"].get("producer")) for x in r["calls"]],
                         [("getTheme", "Theme1"), ("getTheme", "Other Theme"), ("searchDependencyElements", "OutSystemsReactiveMigration"),
                          ("searchDependencyElements", "LegacyWidgets")])   # never OutSystemsUI, a Service, a Traditional module or an extension
        self.assertTrue(all(x["input"]["eSpaceName"] == "M" for x in r["calls"]))   # a reference is never the eSpaceName
        self.assertTrue(r["calls"][1]["save"].endswith("theme-Other_Theme.txt"))
        self.assertIn("split-themes --reads", r["next"])

    def test_the_traditional_plan_uses_the_traditional_read_tools_and_no_blocks(self):
        r = self.plan("--traditional")
        self.assertEqual([x["tool"] for x in r["calls"]], ["getThemeNamesTraditional"])
        Path(r["readsDir"]).mkdir(parents=True)
        Path(r["calls"][0]["save"]).write_text(names("Legacy"))
        self.assertEqual([x["tool"] for x in self.plan("--traditional")["calls"]], ["getThemeTraditional"])

    def test_the_saved_reads_give_the_stylesheets_and_the_migration_modules(self):
        d = self.run_ / "theme-reads" / "reactive"
        (d / "blocks").mkdir(parents=True)
        (d / "theme-names.json").write_text(names("Theme1", "Other"))
        (d / "theme-Theme1.txt").write_text(mcp(THEME_CODE))
        (d / "theme-Other.txt").write_text(json.dumps({"Name": "Other", "StyleSheet": ".y { margin: 0; }"}))
        (d / "theme-Plain.txt").write_text(".z { color: blue; }\n")
        (d / "blocks" / "OutSystemsReactiveMigration.json").write_text(elements(
            "OutSystemsReactiveMigration", ("Popup_Editor", "ReferenceWebBlock"), ("LayoutPopup", "ReferenceWebBlock"),
            ("Popup_Editor_Close", "ReferenceClientAction"), ("Alert", "ReferenceStaticEntity")))
        (d / "blocks" / "AppMigration.json").write_text(json.dumps(["Header"]))
        (d / "blocks" / "LegacyWidgets.json").write_text(names("List_Navigation", "Other"))
        (d / "blocks" / "Plain.json").write_text(names("Card"))
        c, r, err = tool(self.root, "split-themes", "--reads", d, "--run-dir", self.run_)
        self.assertEqual(c, 0, err)
        css = self.run_ / "themes" / "reactive"
        self.assertEqual((css / "Theme1.css").read_text(), '.header { height: 60px; }\n\n.x { content: "q"; }\n')
        self.assertEqual((css / "Other.css").read_text(), ".y { margin: 0; }\n")
        self.assertEqual((css / "Plain.css").read_text(), ".z { color: blue; }\n")
        mb = json.loads((self.run_ / "migration-blocks.json").read_text())
        self.assertEqual(sorted(mb["modules"]), ["AppMigration", "LegacyWidgets", "OutSystemsReactiveMigration"])
        self.assertEqual(mb["mirrors"]["OutSystemsReactiveMigration"], ["LayoutPopup", "Popup_Editor"])

    def test_the_traditional_reads_write_stylesheets_only(self):
        d = self.run_ / "theme-reads" / "traditional"
        d.mkdir(parents=True)
        (d / "theme-Legacy.txt").write_text(mcp('t.StyleSheet = ".a { x: 1; }\\n" + ".b { y: 2; }";'))
        c, r, _ = tool(self.root, "split-themes", "--reads", d, "--run-dir", self.run_, "--traditional")
        self.assertEqual(c, 0)
        self.assertEqual((self.run_ / "themes" / "traditional" / "Legacy.css").read_text(), ".a { x: 1; }\n.b { y: 2; }\n")
        self.assertFalse((self.run_ / "migration-blocks.json").exists())

    def test_reads_with_no_stylesheet_are_refused(self):
        d = self.run_ / "theme-reads" / "reactive"
        d.mkdir(parents=True)
        (d / "theme-X.txt").write_text(mcp("An error occurred invoking 'getTheme': object not found"))
        c, _, err = tool(self.root, "split-themes", "--reads", d, "--run-dir", self.run_)
        self.assertEqual(c, 2)
        self.assertIn("theme-X.txt", err)


NODE = shutil.which("node")
DRIVE = Path(SKILL_DIR) / "scripts" / "drive.js"


@unittest.skipUnless(NODE, "node is not installed")
class DriveHelpers(unittest.TestCase):
    """drive.js's pure helpers, loaded with require() (main() runs only when drive.js is the entry script)."""

    def js(self, body):
        with tempfile.TemporaryDirectory() as home:
            env = {**os.environ, "HOME": home, "USERPROFILE": home, "CLAUDE_PROJECT_DIR": home}
            env.pop("T2R_OUT", None)
            # a script file, not `node -e`: the Volta shim keeps only the first line of a multi-line -e script
            script = Path(home) / "t2r_helper_test.js"
            script.write_text(f"const d = require({json.dumps(str(DRIVE))});\nconsole.log(JSON.stringify(({body})(d)));\n", encoding="utf-8")
            r = subprocess.run([NODE, str(script)], capture_output=True, text=True, env=env, cwd=home)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    @staticmethod
    def el(tag, **kw):
        e = {"tag": tag, "id": "", "name": "", "role": "", "text": "", "visible": True, "rect": {"x": 0, "y": 0, "w": 200, "h": 30},
             "style": {"display": "block", "fontSize": "14px"}}
        e.update(kw)
        return e

    def test_widget_ids_and_names_of_both_apps_give_the_same_key(self):
        r = self.js("d => [d.idKey('wt12_wtMainContent_wtInput_Name'), d.idKey('b3-Input_Name'), d.idKey('wt45'), "
                    "d.nameKey('wt12$wtMainContent$wtInput_Name')]")
        self.assertEqual(r, ["input_name", "input_name", "", "input_name"])

    def test_the_traditional_browser_follows_the_https_redirect_of_its_own_host_only(self):
        r = self.js("""d => { const t = new URL('http://localhost/Module1/'); const ok = u => d.traditionalRouteOk(t, u);
                       return [ok('http://localhost/Module1/Login.aspx'), ok('https://localhost/Module1/Login.aspx'), ok('data:text/plain,hi'),
                               ok('https://evil.example/'), ok('http://localhost.evil.example/'), ok('ftp://localhost/x'), ok('not a url')]; }""")
        self.assertEqual(r, [True, True, True, False, False, False, False])

    def test_a_menu_of_the_shared_header_is_opened_on_the_first_screen_only(self):
        r = self.js("""d => { const seen = new Set(); const o = (l, shared) => d.firstOfShared(seen, l, shared);
                       return [o('File', true), o('File', true), o('Row actions', false), o('Row actions', false), o('Help', true), d.firstOfShared(null, 'File', true)]; }""")
        self.assertEqual(r, [True, False, True, True, True, True])

    def test_a_size_or_font_difference_inside_the_tolerance_is_no_flag(self):
        trad = {"elements": [self.el("input", id="wt1_wtInput_A", rect={"x": 0, "y": 0, "w": 400, "h": 30}),
                             self.el("textarea", id="wt1_wtInput_B", rect={"x": 0, "y": 0, "w": 200, "h": 69}),
                             self.el("label", text="Name", style={"display": "block", "fontSize": "14px"})]}
        def react(aw, bh, font):
            return {"elements": [self.el("input", id="b2-Input_A", rect={"x": 0, "y": 0, "w": aw, "h": 30}),
                                 self.el("textarea", id="b2-Input_B", rect={"x": 0, "y": 0, "w": 200, "h": bh}),
                                 self.el("label", text="Name", style={"display": "block", "fontSize": font})]}
        kinds = lambda r, **o: sorted(f["kind"] for f in self.js(
            f"d => d.diffSnapshots({json.dumps(trad)}, {json.dumps(r)}, {json.dumps(o)})")["flags"])
        self.assertEqual(kinds(react(320, 80, "15px")), [])                        # 80px off 400 (20%), 11px off 69 (16%), 1px font
        self.assertEqual(kinds(react(200, 87, "17px")), ["font-size", "size", "size"])   # 50% narrower, 18px taller, 3px font
        self.assertEqual(kinds(react(200, 87, "17px"), tolerance={"widthPx": 0, "heightPx": 20, "ratio": 0.6, "fontPx": 3}), [])

    def test_the_tolerance_comes_from_the_users_config_and_keeps_defaults_for_bad_values(self):
        r = self.js("d => [d.TOLERANCE_DEFAULT, d.loadTolerance({visualTolerance: {ratio: 0.1, widthPx: -3, fontPx: '9', heightPx: 12}}), "
                    "d.loadTolerance(null), d.loadTolerance({visualTolerance: 'x'})]")
        base = {"widthPx": 16, "heightPx": 8, "ratio": 0.25, "fontPx": 1, "gapPx": 12, "alignPx": 6, "lookShare": 0.04, "popupPx": 40}
        self.assertEqual(r[0], base)
        self.assertEqual(r[1], {**base, "heightPx": 12, "ratio": 0.1})
        self.assertEqual(r[2], r[0]); self.assertEqual(r[3], r[0])

    def test_spacing_and_alignment_between_neighbours_are_flagged_beyond_the_tolerance(self):
        rect = lambda x, y, w=300, h=30: {"x": x, "y": y, "w": w, "h": h}
        trad = {"elements": [self.el("input", id="wt1_wtInput_A", rect=rect(100, 100)),
                             self.el("input", id="wt1_wtInput_B", rect=rect(100, 150)),
                             self.el("button", text="Save", rect=rect(420, 100, 80))]}
        def react(by, bx, sx, sy):
            return {"elements": [self.el("input", id="b2-Input_A", rect=rect(100, 100)),
                                 self.el("input", id="b2-Input_B", rect=rect(bx, by)),
                                 self.el("button", text="Save", rect=rect(sx, sy, 80))]}
        flags = lambda r: sorted((f["kind"], f.get("axis") or f.get("edge")) for f in self.js(
            f"d => d.diffSnapshots({json.dumps(trad)}, {json.dumps(r)})")["flags"] if f["kind"] in ("spacing", "alignment"))
        self.assertEqual(flags(react(160, 104, 430, 102)), [])                    # 10 px more gap, 4 px off the edge, 10 px wider: inside
        self.assertEqual(flags(react(190, 100, 420, 100)), [("spacing", "vertical")])           # the gap 20 -> 60
        self.assertEqual(flags(react(150, 124, 420, 100)), [("alignment", "left")])             # left edges 24 px apart
        self.assertEqual(flags(react(150, 100, 480, 116)), [("alignment", "middle"), ("spacing", "horizontal")])

    def test_the_look_score_counts_the_cells_that_differ_and_where(self):
        r = self.js("""d => { const w = 64, h = 64, a = new Array(w * h).fill(255), b = a.slice(), c = a.slice();
                       for (let y = 0; y < 16; y++) for (let x = 48; x < 64; x++) b[y * w + x] = 0;      // a dark box top right
                       for (let i = 0; i < w * h; i += 7) c[i] = 250;                                       // faint noise
                       return [d.lookScore({a, b: a, w, ha: h, hb: h}).share, d.lookScore({a, b, w, ha: h, hb: h}),
                               d.lookScore({a, b: c, w, ha: h, hb: h}).share, d.lookScore({a, b: a.concat(a), w, ha: h, hb: 2 * h}).share]; }""")
        self.assertEqual(r[0], 0)
        self.assertEqual(r[1]["share"], 0.063)                                    # 4 of 64 cells
        self.assertEqual([(g["left"], g["top"]) for g in r[1]["regions"]][:1], [(0.75, 0)])
        self.assertEqual(r[2], 0)                                                 # under the level: no difference
        self.assertEqual(r[3], 0.5)                                               # a page twice as long: the extra half differs

    def test_signed_out_capture_and_the_reactive_origin_lock(self):
        r = self.js("""d => [d.signedOut({name: 'Login', signedOut: true}), d.signedOut({name: 'Login'}), d.signedOut({signedOut: 'yes'}), d.signedOut(null),
                       d.reactiveRouteOk('https://dev.example', 'https://dev.example/App/Login'), d.reactiveRouteOk('https://dev.example', 'data:image/png;base64,x'),
                       d.reactiveRouteOk('https://dev.example', 'https://dev.example.evil/'), d.reactiveRouteOk('https://dev.example', 'http://dev.example/'),
                       d.reactiveRouteOk('https://dev.example', 'nope')]""")
        self.assertEqual(r, [True, False, False, False, True, True, False, False, False])

    def test_a_multi_line_text_box_shown_as_one_line_is_a_control_flag(self):
        box = lambda x, y, h: {"x": x, "y": y, "w": 600, "h": h}
        trad = {"elements": [self.el("textarea", id="wt12_wtInput_Notes", rect=box(100, 200, 104)),
                             self.el("textarea", id="wt31", rect=box(100, 400, 104)),          # anonymous: no key to match on
                             self.el("textarea", id="wt40", rect=box(100, 700, 104)),
                             self.el("textarea", id="wt12_wtInput_Remarks", rect=box(100, 550, 104)),  # renamed in Reactive
                             self.el("input", id="wt12_wtInput_Name", type="text", rect=box(100, 100, 30))]}
        react = {"elements": [self.el("input", id="b3-Input_Notes", type="text", rect=box(100, 210, 44)),
                              self.el("input", id="b3-Input_Description", type="text", rect=box(110, 430, 44)),   # about the same place
                              self.el("input", id="b3-Input_Other", type="text", rect=box(900, 700, 44)),         # far away: not it
                              self.el("input", id="b3-Input_Comments", type="text", rect=box(100, 560, 44)),
                              self.el("input", id="b3-Input_Name", type="text", rect=box(100, 100, 44))]}
        every = self.js(f"d => d.diffSnapshots({json.dumps(trad)}, {json.dumps(react)})")["flags"]
        flags = [f for f in every if f["kind"] == "control"]
        self.assertEqual([(f["key"], f["reactive"]["tag"]) for f in flags],
                         [("id:input_notes", "input"), ("textarea@100,400", "input"), ("id:input_remarks", "input")])
        # the renamed text box is drawn as another control, not missing
        self.assertNotIn(("missing", "id:input_remarks"), [(f["kind"], f.get("key")) for f in every])
        self.assertIn("Text Area", flags[0]["detail"])
        same = {"elements": [self.el("textarea", id="b3-Input_Notes", rect=box(100, 200, 104))]}
        self.assertEqual([f for f in self.js(f"d => d.diffSnapshots({json.dumps(trad)}, {json.dumps(same)})")["flags"] if f["kind"] == "control"], [])

    def test_fonts_and_stylesheets_load_from_a_font_host_and_nothing_else_does(self):
        r = self.js("""d => {
          const req = (url, type, method = 'GET') => ({url: () => url, resourceType: () => type, method: () => method});
          return [d.assetOk(req('https://fonts.googleapis.com/css?family=Roboto', 'stylesheet')),
                  d.assetOk(req('https://fonts.gstatic.com/s/roboto/v30/x.woff2', 'font')),
                  d.assetOk(req('https://fonts.googleapis.com/css', 'script')),            // a script from a font host
                  d.assetOk(req('https://fonts.gstatic.com/x.woff2', 'font', 'POST')),    // a write
                  d.assetOk(req('http://fonts.gstatic.com/x.woff2', 'font')),             // not https
                  d.assetOk(req('https://fonts.gstatic.com.evil/x.woff2', 'font')),       // another host
                  d.assetOk(req('https://cdn.example/x.css', 'stylesheet')),               // a host the user did not list
                  d.assetOk(req('https://cdn.example/x.css', 'stylesheet'), new Set(['cdn.example'])),
                  d.assetOk(req('https://fonts.gstatic.com/x.png', 'image'))];
        }""")
        self.assertEqual(r, [True, True, False, False, False, False, False, True, False])

    def test_a_popup_opened_otherwise_or_placed_elsewhere_is_flagged(self):
        r = self.js("""d => {
          const tol = d.TOLERANCE_DEFAULT, box = (x, y, w, h) => ({x, y, w, h, vw: 1920, vh: 1080});
          const t = {openedAs: 'popup', dialog: box(660, 300, 600, 400)};
          return [d.popupFlags(t, {openedAs: 'page'}, 'L', tol).map(f => [f.kind, f.reactive]),
                  d.popupFlags({openedAs: 'page'}, {openedAs: 'none'}, 'L', tol).map(f => f.kind),
                  d.popupFlags({openedAs: 'none'}, {openedAs: 'popup'}, 'L', tol).length,
                  d.popupFlags(t, {openedAs: 'popup', dialog: box(660, 20, 600, 120)}, 'L', tol).map(f => f.kind),
                  d.popupFlags(t, {openedAs: 'popup', dialog: box(670, 310, 610, 390)}, 'L', tol).length]; }""")
        self.assertEqual(r, [[["popup-vs-page", "page"]], ["popup-vs-page"], 0, ["popup-geometry"], 0])

    def test_a_capture_that_landed_on_the_sign_in_page_is_known(self):
        r = self.js("""d => [d.landedOnSignIn({states: {idle: {url: 'https://h/App/Login?OriginalURL=%2FApp%2FHome'}}}),
                       d.landedOnSignIn({states: {idle: {url: 'https://h/App/Login.aspx'}}}),
                       d.landedOnSignIn({states: {idle: {url: 'https://h/App/Home'}}}), d.landedOnSignIn({error: 'x'})]""")
        self.assertEqual(r, [True, True, False, False])

    def test_the_look_tolerance_and_the_in_page_helpers_are_exported(self):
        r = self.js("d => [d.TOLERANCE.lookShare, d.PROBE_PROPS.includes('margin-top'), typeof d.probeElement, typeof d.injectCss]")
        self.assertEqual(r, [0.04, True, "function", "function"])

    def test_the_diff_flags_each_kind_of_difference(self):
        trad = {"menuToggleVisible": False, "navLinks": 5, "bodyClass": "desktop", "overlaps": [], "openedAs": "popup", "elements": [
            self.el("input", id="wt1_wtInput_User"),
            self.el("button", text="Save", rect={"x": 0, "y": 0, "w": 80, "h": 30}),
            self.el("label", text="Comments"),
            self.el("a", text="Help")]}
        react = {"menuToggleVisible": True, "navLinks": 0, "bodyClass": "tablet landscape", "openedAs": "page",
                 "overlaps": [{"key": "id:input_user", "label": "User", "ratio": 0.9}], "elements": [
            self.el("input", id="b2-Input_User", rect={"x": 0, "y": 0, "w": 200, "h": 48}, style={"display": "block", "fontSize": "18px"}),
            self.el("button", text="Save", rect={"x": 0, "y": 0, "w": 80, "h": 30}),
            self.el("label", text="Comments", visible=False)]}
        r = self.js(f"d => d.diffSnapshots({json.dumps(trad)}, {json.dumps(react)}, {{open: 'Edit'}})")
        kinds = sorted({f["kind"] for f in r["flags"]})
        self.assertEqual(kinds, ["font-size", "hidden", "layout-mode", "missing", "overlap", "popup-vs-page", "size"])
        self.assertEqual(r["matched"], 3)
        self.assertEqual(next(f for f in r["flags"] if f["kind"] == "missing")["key"], "text:action:help")

    def test_another_desktop_size_class_is_a_layout_mode_flag(self):
        snap = {"menuToggleVisible": False, "navLinks": 3, "elements": []}
        def flagged(t, r):
            out = self.js(f"d => d.diffSnapshots({json.dumps({**snap, 'bodyClass': t})}, {json.dumps({**snap, 'bodyClass': r})})")
            return [f["kind"] for f in out["flags"]]
        # a landscape window 1025-1365 px high is desktop-small in the migration's detection, desktop-hd in Traditional's at 1920x1080
        self.assertEqual(flagged("osx desktop desktop-hd chrome", "desktop landscape is-ltr osx desktop-small chrome"), ["layout-mode"])
        self.assertEqual(flagged("osx desktop chrome", "desktop landscape desktop-small"), ["layout-mode"])
        self.assertEqual(flagged("osx desktop desktop-hd chrome", "is-ltr desktop desktop-hd landscape"), [])
        self.assertEqual(flagged("osx tablet chrome landscape", "tablet landscape is-ltr"), [])
        # a Traditional page with no device classes says nothing about the size
        self.assertEqual(flagged("", "desktop landscape is-ltr desktop-small"), [])

    def test_an_overlap_is_compared_per_field_and_phase(self):
        snap = {"menuToggleVisible": False, "navLinks": 3, "bodyClass": "", "elements": []}
        trad = {**snap, "overlaps": [{"key": "id:email", "phase": "focused", "label": "Email", "ratio": 0.5},
                                     {"key": "id:pass", "phase": "blurred", "label": "Password", "ratio": 0.6}]}
        react = {**snap, "overlaps": [{"key": "id:email", "phase": "focused", "label": "Email", "ratio": 0.4},
                                      {"key": "id:email", "phase": "blurred", "label": "Email", "ratio": 0.4},
                                      {"key": "id:pass", "phase": "blurred", "label": "Password", "ratio": 0.5},
                                      {"key": "id:pass", "label": "Password", "ratio": 0.1}]}
        r = self.js(f"d => d.diffSnapshots({json.dumps(trad)}, {json.dumps(react)})")
        self.assertEqual([(f["key"], f["phase"], f["traditionalRatio"]) for f in r["flags"] if f["kind"] == "overlap"],
                         [("id:email", "blurred", None)])  # Traditional overlaps there too (focused email, blurred password), or Reactive is under 0.2

    def test_matching_screens_flag_nothing(self):
        snap = {"menuToggleVisible": False, "navLinks": 3, "bodyClass": "", "elements": [self.el("input", id="Input_A")]}
        r = self.js(f"d => d.diffSnapshots({json.dumps(snap)}, {json.dumps(snap)})")
        self.assertEqual((r["flags"], r["matched"]), ([], 1))

    def test_a_message_that_slides_in_on_one_side_only_is_an_animation_flag(self):
        def frames(ys, op=(1, 1, 1, 1, 1)):
            return [{"items": [{"key": "feedback:0", "rect": {"x": 10, "y": y}, "opacity": o}]} for y, o in zip(ys, op)]
        r = self.js(f"d => [d.motion({json.dumps(frames([-40, -20, 0, 0, 0]))}), "
                    f"d.animationFlag({json.dumps(frames([-40, -20, 0, 0, 0]))}, {json.dumps(frames([0, 0, 0, 0, 0]))}), "
                    f"d.animationFlag({json.dumps(frames([0, 0, 0, 0, 0], (0, 0.5, 1, 1, 1)))}, {json.dumps(frames([-40, -20, 0, 0, 0]))}), "
                    f"d.animationFlag({json.dumps(frames([0, 0, 0, 0, 0]))}, {json.dumps(frames([0, 0, 0, 0, 0]))}), d.animationFlag([], [])]")
        self.assertEqual(r[0], {"moved": True, "shift": 40, "fade": 0})
        self.assertEqual((r[1]["kind"], r[1]["traditional"]["moved"], r[1]["reactive"]["moved"]), ("animation", True, False))
        self.assertIsNone(r[2])   # both animate (a fade and a slide)
        self.assertEqual((r[3], r[4]), (None, None))

    def test_validation_and_feedback_messages_are_compared_in_a_triggered_state(self):
        msg = lambda kind, text, y=0: {"kind": kind, "text": text, "rect": {"x": 0, "y": y, "w": 300, "h": 40}}
        trad = {"elements": [], "messages": [msg("validation", "Required field"), msg("validation", "Required field"),
                                             msg("feedback", "Invalid username or password", 0)],
                "frames": [{"items": [{"key": "feedback:0", "rect": {"x": 0, "y": -40}, "opacity": 1}]},
                           {"items": [{"key": "feedback:0", "rect": {"x": 0, "y": 0}, "opacity": 1}]}]}
        react = {"elements": [], "messages": [msg("validation", "Required field"), msg("feedback", "Invalid username or password", 300)],
                 "frames": [{"items": [{"key": "feedback:0", "rect": {"x": 0, "y": 300}, "opacity": 1}]},
                            {"items": [{"key": "feedback:0", "rect": {"x": 0, "y": 300}, "opacity": 1}]}]}
        r = self.js(f"d => d.diffSnapshots({json.dumps(trad)}, {json.dumps(react)})")
        got = sorted((f["kind"], f.get("issue")) for f in r["flags"])
        self.assertEqual(got, [("animation", None), ("feedback", "position"), ("validation", None)])
        r = self.js(f"d => d.diffSnapshots({json.dumps(trad)}, {json.dumps({'elements': [], 'messages': []})})")
        self.assertIn(("feedback", "missing"), [(f["kind"], f.get("issue")) for f in r["flags"]])

    def test_the_failed_sign_in_password_is_made_up(self):
        r = self.js("d => [d.wrongPassword('Secret-1'), d.wrongPassword('Secret-1')]")
        self.assertTrue(all(p.startswith("t2r-wrong-") and "Secret" not in p for p in r))
        self.assertNotEqual(r[0], r[1])

    def js_target(self, body, target):
        """Like js(), with a runtime-target.json (what `t2r_tools app-url` saves) in the run folder of the project."""
        with tempfile.TemporaryDirectory() as home:
            (run_of(Path(home))).mkdir()
            (run_of(Path(home)) / "runtime-target.json").write_text(json.dumps(target), encoding="utf-8")
            env = {**os.environ, "HOME": home, "USERPROFILE": home, "CLAUDE_PROJECT_DIR": home}
            env.pop("T2R_OUT", None)
            # a script file, not `node -e`: the Volta shim keeps only the first line of a multi-line -e script
            script = Path(home) / "t2r_helper_test.js"
            script.write_text(f"const d = require({json.dumps(str(DRIVE))});\nconsole.log(JSON.stringify(({body})(d)));\n", encoding="utf-8")
            r = subprocess.run([NODE, str(script)], capture_output=True, text=True, env=env, cwd=home)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_a_saved_traditional_url_is_trusted_by_its_own_source_not_the_reactive_urls(self):
        # `app-url --traditional-url U` alone saves traditionalSource "request" and no top-level source: it must still be trusted
        r = self.js("d => [d.tradUrl([], {}, {traditionalUrl: 'https://trad.example/A/', traditionalSource: 'request'}), "
                    "d.tradUrl([], {}, {traditionalUrl: 'http://localhost/B/', traditionalSource: 'default'}), "
                    "d.tradUrl([], {}, {traditionalUrl: 'https://trad.example/C/'}), "
                    "d.tradUrl([], {}, {source: 'request', traditionalUrl: 'https://trad.example/D/'}), "
                    "d.tradUrl([], {TRAD_URL: 'http://localhost/E/'}, {traditionalUrl: 'https://trad.example/F/', traditionalSource: 'other'})]")
        self.assertEqual(r, ["https://trad.example/A/", "http://localhost/B/", None, None, "http://localhost/E/"])   # D: the Reactive URL's source is not its own

    def test_the_host_of_a_requested_traditional_url_is_allowed_without_a_reactive_url(self):
        hosts = lambda target: self.js_target("d => [...d.ALLOWED_HOSTS]", target)
        self.assertEqual(hosts({"traditionalUrl": "https://trad.example/A/", "traditionalSource": "request"}), ["trad.example"])
        self.assertEqual(hosts({"traditionalUrl": "http://localhost/B/", "traditionalSource": "default"}), [])   # localhost needs no entry
        self.assertEqual(hosts({"traditionalUrl": "https://trad.example/C/"}), [])                                # no source vouches for it
        self.assertEqual(hosts({"source": "request", "traditionalUrl": "https://trad.example/D/"}), [])

    def test_the_traditional_url_comes_from_the_run_target_first_and_screens_stay_on_its_origin(self):
        r = self.js("d => [d.tradUrl([], {TRAD_URL: 'http://localhost/B/'}, {source: 'request', traditionalUrl: 'http://localhost/A/', traditionalSource: 'request'}), "
                    "d.tradUrl([], {TRAD_URL: 'http://localhost/B/'}, null), d.tradUrl(['node', 'x', '--trad-url', 'http://localhost/C/'], {}, null), "
                    "d.screenUrl('http://localhost/A/', 'Home.aspx'), (() => { try { d.screenUrl('http://localhost/A/', 'https://evil.example/x'); return 'allowed'; } "
                    "catch (e) { return 'refused'; } })()]")
        self.assertEqual(r, ["http://localhost/A/", "http://localhost/B/", "http://localhost/C/", "http://localhost/A/Home.aspx", "refused"])


def _playwright():
    """The path of an installed Playwright (local, else global), or None: the in-page tests run only where one is installed."""
    if not NODE:
        return None
    try:
        root = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        root = ""
    r = subprocess.run([NODE, "-e", "console.log(require.resolve('playwright'))"], capture_output=True, text=True,
                       env={**os.environ, "NODE_PATH": root})
    return r.stdout.strip() if r.returncode == 0 else None


PLAYWRIGHT = _playwright()


@unittest.skipUnless(PLAYWRIGHT, "Playwright is not installed")
class DriveInPage(unittest.TestCase):
    """drive.js's in-page helpers in a real headless Chromium, on synthetic pages (data: URLs): never an app."""

    def run_js(self, body):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "t.js"
            script.write_text(f"""const {{ chromium }} = require({json.dumps(PLAYWRIGHT)});
const d = require({json.dumps(str(DRIVE))});
const fs = require("fs"), tmp = {json.dumps(tmp)};
(async () => {{ const b = await chromium.launch(); try {{ console.log(JSON.stringify(await ({body})(b))); }} finally {{ await b.close(); }} }})()
  .catch(e => {{ console.error(e); process.exit(1); }});
""", encoding="utf-8")
            env = {**os.environ, "CLAUDE_PROJECT_DIR": tmp}       # HOME stays: Playwright finds its browsers under it
            env.pop("T2R_OUT", None)
            r = subprocess.run([NODE, str(script)], capture_output=True, text=True, env=env, cwd=tmp, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            return json.loads(r.stdout.strip().splitlines()[-1])

    PAGE = ("<html><head><style>.f select{padding:4px;margin-top:10px} @media (min-width:10px){.f select{margin-top:12px !important}}"
            " .f::after{content:'v'}</style></head><body><div class=f><select id=s style='width:200px'><option>x</option></select></div>"
            "<p id=t>hello</p><script>setTimeout(()=>{const s=document.createElement('style');s.textContent='#t{margin-top:0}';"
            "document.head.appendChild(s)},50)</script></body></html>")

    def test_trial_css_stays_last_and_the_probe_names_the_rules_that_win(self):
        r = self.run_js(f"""async b => {{
          const p = await b.newPage(), url = "data:text/html," + encodeURIComponent({json.dumps(self.PAGE)});
          await p.addInitScript(d.injectCss, "#t{{margin-top:80px}} select{{border:3px solid blue}}");
          await p.goto(url); await p.waitForTimeout(300);
          return [await p.evaluate(() => [document.head.lastElementChild.id, getComputedStyle(document.getElementById("t")).marginTop]),
                  await p.evaluate(d.probeElement, {{ selector: "#s", props: d.PROBE_PROPS }}),
                  await p.evaluate(d.probeElement, {{ selector: ".f", props: ["content"] }}),
                  await p.evaluate(d.probeElement, {{ selector: "#none", props: ["width"] }})]; }}""")
        self.assertEqual(r[0], ["t2r-trial-css", "80px"])       # the app's later style did not win over the trial
        probe = r[1]
        self.assertEqual((probe["computed"]["margin-top"], probe["computed"]["border-top-width"]), ("12px", "3px"))
        self.assertIn({"selector": ".f select", "sheet": "inline", "media": "(min-width: 10px)", "set": {"margin-top": "12px !important"}}, probe["rules"])
        self.assertIn("#t2r-trial-css", [x["sheet"] for x in probe["rules"]])
        self.assertEqual(r[2]["pseudo"]["::after"]["content"], '"v"')
        self.assertEqual(r[3], {"selector": "#none", "found": False})

    def test_the_composite_puts_the_pair_side_by_side_and_scores_the_difference(self):
        r = self.run_js(f"""async b => {{
          const p = await b.newPage(), url = "data:text/html," + encodeURIComponent({json.dumps(self.PAGE)});
          await p.goto(url); await p.screenshot({{ path: tmp + "/a.png", fullPage: true }});
          // a block large enough to fill several of the 4x6 regions, so the region list never depends on text rendering
          await p.addInitScript(d.injectCss, "#t{{margin-top:80px;height:400px;background:#000}} select{{border:3px solid blue}}");
          await p.goto(url); await p.waitForTimeout(300); await p.screenshot({{ path: tmp + "/b.png", fullPage: true }});
          const s = await (await b.newContext()).newPage();
          const diff = await d.compareShots(s, tmp + "/a.png", tmp + "/b.png", tmp + "/look.png");
          const same = await d.compareShots(s, tmp + "/a.png", tmp + "/a.png", tmp + "/same.png");
          return [diff.share > 0, diff.regions.length > 0, same.share, fs.statSync(tmp + "/look.png").size > 1000]; }}""")
        self.assertEqual(r, [True, True, 0, True])

    # Two floating labels: `stuck` is always floated (12px at top 4px) over a 40px input with no padding, as the migration module's
    # AnimatedLabel; `floats` floats on focus above an input whose top padding keeps the value under it, and on blur stays up only when a
    # key left a value, as the Traditional one.
    LABELS = ("<html><head><style>body{margin:20px;font:14px Arial} .w{position:relative;width:300px;margin-bottom:30px}"
              " .w input{display:block;width:100%;box-sizing:border-box;border:0;border-bottom:1px solid #999;font:14px Arial}"
              " .s input{height:40px;padding:0} .s label{position:absolute;left:0;top:4px;font-size:12px;line-height:14px}"
              " .f input{height:46px;padding:16px 0 8px 0} .f label{position:absolute;left:0;top:15px;font-size:14px;line-height:16px}"
              " .f.up label{top:2px;font-size:12px}</style></head><body>"
              "<div class='w s'><label for=a>Email Address</label><input id=a></div>"
              "<div class='w f'><label for=b>Email Address</label><input id=b></div>"
              "<script>var b=document.getElementById('b'),has=false,up=function(on){b.parentNode.classList.toggle('up',on)};"
              "b.addEventListener('keyup',function(){has=!!b.value;up(true)});b.addEventListener('focus',function(){up(true)});"
              "b.addEventListener('blur',function(){up(has)})</script></body></html>")

    def test_a_label_over_the_value_is_measured_text_against_text(self):
        r = self.run_js(f"""async b => {{
          const p = await b.newPage(); await p.goto("data:text/html," + encodeURIComponent({json.dumps(self.LABELS)}));
          const m = async id => (await p.locator("#" + id).evaluate(d.labelOverlap) || {{}}).ratio || 0;
          const out = {{ empty: await m("a") }};
          await p.locator("#b").fill("t2r sample text"); await p.evaluate(() => document.activeElement.blur());
          out.filled = await m("b");                       // fill() sends no key, so this label stays a placeholder over the value
          for (const id of ["a", "b"]) {{ await p.locator("#" + id).click(); await p.locator("#" + id).fill(""); await p.keyboard.type("t2r sample text"); out[id] = await m(id); }}
          await p.evaluate(() => document.activeElement.blur());
          out.aBlurred = await m("a"); out.bBlurred = await m("b");
          return out; }}""")
        self.assertEqual(r["empty"], 0)
        self.assertGreaterEqual(r["filled"], 0.2)
        self.assertGreaterEqual(r["a"], 0.2)              # always floated, over the centred value
        self.assertGreaterEqual(r["aBlurred"], 0.2)
        self.assertLess(r["b"], 0.2)                      # floated above the padded value
        self.assertLess(r["bBlurred"], 0.2)

    # A sign-in page with no Form: Enter never submits. `beacon` makes Enter set off an unrelated POST (a log batch); `enterSubmits`
    # makes Enter post the password and get rejected (the field stays). The button posts the password as JSON and signs in.
    @staticmethod
    def sign_in_page(beacon, enter_submits):
        return ("<html><body><input id=u value=user><input id=p type=password value='p\"w 1'><button id=b>Log in</button><script>"
                "var clicks=0;document.getElementById('b').onclick=function(){clicks++;fetch('/login',{method:'POST',body:JSON.stringify("
                "{Password:document.getElementById('p').value})}).then(function(){document.getElementById('p').remove()})};"
                "document.addEventListener('keydown',function(e){if(e.key!=='Enter')return;"
                + ("fetch('/beacon',{method:'POST',body:'events=1'});" if beacon else "")
                + ("fetch('/login',{method:'POST',body:'p='+encodeURIComponent(document.getElementById('p').value)});" if enter_submits else "")
                + "});</script></body></html>")

    def test_only_the_submit_counts_as_sent_so_an_ignored_enter_still_clicks_the_button(self):
        r = self.run_js(f"""async b => {{
          const out = [];
          for (const page of [{json.dumps(self.sign_in_page(True, False))}, {json.dumps(self.sign_in_page(False, True))}]) {{
            const p = await b.newPage();
            await p.route("https://app.test/**", r => r.fulfill({{ status: 200, contentType: r.request().url().endsWith("/") ? "text/html" : "application/json",
                                                                 body: r.request().url().endsWith("/") ? page : "{{}}" }}));
            await p.goto("https://app.test/"); await p.locator("#p").focus();
            const button = await d.submitCredentials(p, p.locator("#p"));
            out.push([button, await p.evaluate(() => clicks), await p.locator("#p").count()]);
            await p.close();
          }}
          return out; }}""")
        self.assertEqual(r[0], [True, 1, 0])     # the beacon was no submit: the button was clicked and signed in
        self.assertEqual(r[1], [False, 0, 1])    # Enter posted the password and was rejected: no second sign-in with the button

    def test_the_snapshot_says_where_the_largest_dialog_sits(self):
        page = ("<html><body style='margin:0'><div role=dialog style='position:absolute;left:100px;top:50px;width:300px;height:200px'>a</div>"
                "<div class=ui-dialog style='position:absolute;left:10px;top:10px;width:20px;height:20px'>b</div>"
                "<div role=dialog style='display:none;width:900px;height:900px'>c</div></body></html>")
        r = self.run_js(f"""async b => {{
          const p = await b.newPage(); await p.setViewportSize({{ width: 800, height: 600 }});
          await p.goto("data:text/html," + encodeURIComponent({json.dumps(page)}));
          const s = await p.evaluate(d.pageSnapshot, {{ max: 50, msg: d.MSG }});
          await p.goto("data:text/html,<p>x</p>");
          return [s.dialogs, s.dialog, (await p.evaluate(d.pageSnapshot, {{ max: 50, msg: d.MSG }})).dialog]; }}""")
        self.assertEqual(r, [2, {"x": 100, "y": 50, "w": 300, "h": 200, "vw": 800, "vh": 600}, None])


if __name__ == "__main__":
    unittest.main()
