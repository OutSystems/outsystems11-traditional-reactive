"""Tests for the static checks a block library needs: selector-check (an element id passed to a script whose
selectors cannot match: the replacement of a block's RuntimeId), script-risks (callbacks that stack handlers when re-run, scripts that
move elements React renders), unplaced-blocks, replay-plan and gen-ref (recovering a lost working copy without pasting code), the
checkpoint run_log keeps, module names by tabId or key, a reviewer's verdicts keyed by fix id, and Claude Code's own spill files.

Run from the skill folder:  python -m unittest discover -s tests
"""
import json, os, subprocess, sys, unittest
from pathlib import Path

from test_run_rules import SKILL_DIR, Project, tool, APPLY, LOG
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
import t2r_layout  # noqa: E402,F401  (tests/t2r_layout.py: scripts start from their compiled files)

SCRIPTS = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS))


def write_dumps(root, units):
    """units: {(kind, name): text} -> <root>/dumps/<kind>/<name>.txt"""
    d = root / "dumps"
    for (kind, name), text in units.items():
        (d / kind).mkdir(parents=True, exist_ok=True)
        (d / kind / f"{name}.txt").write_text(text, encoding="utf-8")
    return d


GALLERY_SCRIPT = ("### Converted_Gallery\nSCRIPT public=False requires=\n"
                  "function Gallery(widgetId, n){\n  $(widgetId + ' .Gallery .GalleryWrapper > div').wrap('<div class=\"GalleryItem\"></div>');\n"
                  "  $(widgetId + ' .GalleryItem').css('width', '10%');\n}\n")
GALLERY_BLOCK = ("### Gallery\nflow=Structure public=True\nWIDGETS\n"
                 "  Container GalleryContainer visible=True style=\"Gallery\" width=(fill parent) align=Default margin=/ ext=\n"
                 "    CustomPlaceholderWidget content=content\n"
                 "      Placeholder Content class=\"GalleryWrapper\" margin=/ ext=\n"
                 "  If  cond=False\n    IfBranch TRUE\n    IfBranch FALSE\n"
                 "      WebBlockInstance X src=UnescapedExpression args=expressionContent=\"<script> Gallery('#\" + GalleryContainer.Id + \"', 5); </script>\"\n")
FLIP_BLOCK = ("### FlipContent\nflow=Content public=True\nWIDGETS\n"
              "  Container CardFlip visible=True style=\"CardFlip\" width=(fill parent) align=Default margin=/ ext=\n"
              "    CustomPlaceholderWidget content=content\n"
              "      Container CardFlip_container visible=True style=\"CardFlip_container\" width=(fill parent) align=Default margin=/ ext=class=\"CardFlip_container \" + \n"
              "If(A = \"\", GetTrigger(T).Label, \"\")\n"
              "  WebBlockInstance J src=JS args=Javascript=\"$('#\" + CardFlip.Id + \" .CardFlip_container.click').on('click', f);\"\n")


class SelectorCheck(Project):
    def test_an_id_whose_element_is_the_target_is_a_finding_and_a_wrapper_is_not(self):
        d = write_dumps(self.root, {("script", "Converted_Gallery"): GALLERY_SCRIPT, ("block", "Gallery"): GALLERY_BLOCK,
                                    ("block", "FlipContent"): FLIP_BLOCK})
        rc, body, err = tool(self.root, "selector-check", "--dumps", d)
        self.assertEqual(rc, 0, err)
        probs = [(f["unit"], f.get("widget"), f.get("class"), f["problem"]) for f in body["findings"]]
        self.assertEqual(probs, [("Gallery", "GalleryContainer", "Gallery", "element-is-the-target")])
        self.assertEqual(body["checked"], 2)   # the Gallery call (through the function's parameter) and the FlipContent selector

    def test_a_wrapper_around_the_target_passes(self):
        wrapped = GALLERY_BLOCK.replace("  Container GalleryContainer visible=True style=\"Gallery\"",
                                        "  Container GalleryRoot visible=True style=\"\" width=(fill parent) align=Default margin=/ ext=\n"
                                        "    Container GalleryContainer visible=True style=\"Gallery\"").replace("GalleryContainer.Id", "GalleryRoot.Id")
        d = write_dumps(self.root, {("script", "Converted_Gallery"): GALLERY_SCRIPT, ("block", "Gallery"): wrapped})
        rc, body, _ = tool(self.root, "selector-check", "--dumps", d)
        self.assertEqual(body["findings"], [])

    def test_a_runtimeid_placeholder_is_listed_once(self):
        d = write_dumps(self.root, {("block", "B"): "### B\nflow=F public=True\nWIDGETS\n  WebBlockInstance J src=JS args=Javascript=\"$('#\" + "
                                                      "UnsupportedInReactiveB.RuntimeId + \"').x(); $('#\" + UnsupportedInReactiveB.RuntimeId + \"').y();\"\n"})
        rc, body, _ = tool(self.root, "selector-check", "--dumps", d)
        self.assertEqual([f["problem"] for f in body["findings"]], ["runtimeid-placeholder"])

    def test_append_to_feeds_a_helper_results_list(self):
        d = write_dumps(self.root, {("script", "Converted_Gallery"): GALLERY_SCRIPT, ("block", "Gallery"): GALLERY_BLOCK})
        out = self.root / "checks.json"
        tool(self.root, "selector-check", "--dumps", d, "--append-to", out)
        tool(self.root, "selector-check", "--dumps", d, "--append-to", out)
        v = json.loads(out.read_text())
        self.assertEqual((len(v), v[0]["check"]), (2, "selector-check"))


class ScriptRisks(Project):
    def test_an_unguarded_rerun_and_a_dom_move_are_risks_a_guarded_one_and_a_plugin_are_not(self):
        d = write_dumps(self.root, {
            ("script", "Converted_Toggle"): "### Converted_Toggle\nSCRIPT public=False requires=\n"
                                            "function initToggle(){ $('.T').on('click', go); }\nosAjaxBackend.BindAfterAjaxRequest(initToggle);\n",
            ("script", "Converted_Safe"): "### Converted_Safe\nSCRIPT public=False requires=\n"
                                          "osAjaxBackend.BindAfterAjaxRequest(function () { $('.S').off('click', go).on('click', go); });\n",
            ("script", "Converted_Crumbs"): "### Converted_Crumbs\nSCRIPT public=False requires=\n$('.B div').prevAll().remove();\n",
            ("script", "Converted_Plugin"): "### Converted_Plugin\nSCRIPT public=False requires=\n!function(e){e.fn.tip=function(){this.append('<i>');this.remove();}}(jQuery);\n",
            ("block", "Balloon"): "### Balloon\nflow=C public=True\nWIDGETS\n  WebBlockInstance J src=JS args=Javascript=\"$content = $('#x').detach();\"\n",
        })
        rc, body, err = tool(self.root, "script-risks", "--dumps", d)
        self.assertEqual(rc, 0, err)
        self.assertEqual([(r["script"], r["callback"]) for r in body["rerunUnsafe"]], [("Converted_Toggle", "initToggle")])
        self.assertEqual(sorted(m["unit"] for m in body["movesRenderedDom"]), ["Balloon", "Converted_Crumbs"])
        # jQuery is used and no script defines it: a dependency to add before the first saving apply
        self.assertIn("Converted_Toggle", [m["unit"] for m in body["missingDependencies"]])

    def test_a_plugin_named_after_the_library_does_not_supply_it(self):
        d = write_dumps(self.root, {
            ("script", "Converted_jQuery_Cookie"): "### Converted_jQuery_Cookie\nSCRIPT public=False requires=\n(function($){ $.cookie = function(){}; })(jQuery);\n",
            ("script", "Converted_Menu"): "### Converted_Menu\nSCRIPT public=False requires=\n$('.menu').show();\n",
        })
        rc, body, err = tool(self.root, "script-risks", "--dumps", d)
        self.assertEqual(rc, 0, err)
        self.assertEqual(sorted(m["unit"] for m in body["missingDependencies"]), ["Converted_Menu", "Converted_jQuery_Cookie"])
        (Path(d) / "script" / "Converted_jquery-3.7.1.min.txt").write_text("### Converted_jquery-3.7.1.min\nSCRIPT public=False requires=\n/* min */\n")
        rc, body, err = tool(self.root, "script-risks", "--dumps", d)
        self.assertEqual(body["missingDependencies"], [])   # a script named as the library itself supplies it

    def test_a_library_added_from_another_module_supplies_it(self):
        write_dumps(self.root / "run", {
            ("script", "Converted_Menu"): "### Converted_Menu\nSCRIPT public=False requires=\n$('.menu').show();\n"})
        rc, body, err = tool(self.root, "script-risks", "--dumps", self.root / "run" / "dumps")
        self.assertEqual([m["unit"] for m in body["missingDependencies"]], ["Converted_Menu"])
        (self.root / "run" / "changelog.md").write_text("dependency: NativeAppBuilder.jQuery added\n", encoding="utf-8")
        rc, body, err = tool(self.root, "script-risks", "--dumps", self.root / "run" / "dumps")
        self.assertEqual(body["missingDependencies"], [])


class UnplacedBlocks(Project):
    def test_blocks_reached_through_another_block_count_as_placed(self):
        d = write_dumps(self.root, {
            ("screen", "Home"): "### Home\nWIDGETS\n  WebBlockInstance L src=Layout args=\n",
            ("block", "Layout"): "### Layout\nflow=L public=True\nWIDGETS\n  WebBlockInstance M src=Menu args=\n",
            ("block", "Menu"): "### Menu\nflow=L public=True\nWIDGETS\n",
            ("block", "Tabs"): "### Tabs\nflow=N public=True\nWIDGETS\n",
            ("block", "Gallery"): "### Gallery\nflow=S public=True\nWIDGETS\n",
            ("block", "Private"): "### Private\nflow=S public=False\nWIDGETS\n",
        })
        rc, body, _ = tool(self.root, "unplaced-blocks", "--dumps", d)
        self.assertEqual((body["publicBlocks"], body["notPlaced"], body["blockLibrary"]), (4, ["Gallery", "Tabs"], False))

    def test_any_block_instance_type_places_a_block(self):
        # Reactive dumps name the instance MobileBlockInstanceWidget (or UIBlockInstanceWidget), not WebBlockInstance
        d = write_dumps(self.root, {
            ("screen", "Home"): "### Home\nWIDGETS\n  MobileBlockInstanceWidget L src=Layout args=Title=\"x\"\n",
            ("block", "Layout"): "### Layout\nflow=L public=True\nWIDGETS\n  UIBlockInstanceWidget M src=Menu args=\n",
            ("block", "Menu"): "### Menu\nflow=L public=True\nWIDGETS\n",
            ("block", "Tabs"): "### Tabs\nflow=N public=True\nWIDGETS\n",
        })
        rc, body, err = tool(self.root, "unplaced-blocks", "--dumps", d)
        self.assertEqual(rc, 0, err)
        self.assertEqual((body["placedByScreens"], body["notPlaced"]), (2, ["Tabs"]))

    def test_a_screen_named_like_a_client_action_still_places_its_blocks(self):
        # the client folder sorts before the screen folder: a name kept once per module would lose the screen
        d = write_dumps(self.root, {
            ("client", "Home"): "### Home\nN0 Start ->1\nN1 End\n",
            ("screen", "Home"): "### Home\nWIDGETS\n  MobileBlockInstanceWidget L src=Layout args=\n",
            ("block", "Layout"): "### Layout\nflow=L public=True\nWIDGETS\n  MobileBlockInstanceWidget M src=Menu args=\n",
            ("block", "Menu"): "### Menu\nflow=L public=True\nWIDGETS\n",
        })
        rc, body, err = tool(self.root, "unplaced-blocks", "--dumps", d)
        self.assertEqual(rc, 0, err)
        self.assertEqual((body["screens"], body["notPlaced"], body["blockLibrary"]), (1, [], False))

    def test_a_block_named_like_a_screen_keeps_its_own_uses(self):
        d = write_dumps(self.root, {
            ("screen", "Home"): "### Home\nWIDGETS\n  MobileBlockInstanceWidget L src=Layout args=\n",
            ("block", "Home"): "### Home\nflow=L public=True\nWIDGETS\n  MobileBlockInstanceWidget M src=Menu args=\n",
            ("block", "Layout"): "### Layout\nflow=L public=True\nWIDGETS\n",
            ("block", "Menu"): "### Menu\nflow=L public=True\nWIDGETS\n",
        })
        rc, body, err = tool(self.root, "unplaced-blocks", "--dumps", d)
        self.assertEqual(rc, 0, err)
        self.assertEqual(body["notPlaced"], ["Home", "Menu"])   # the screen places Layout only; the block Home is placed by nothing


class SharedNames(Project):
    def test_selector_check_and_script_risks_read_a_unit_that_shares_a_name_with_another_kind(self):
        # a script and a block both named Gallery, and a client action named like the screen that holds a DOM move
        d = write_dumps(self.root, {("script", "Gallery"): GALLERY_SCRIPT.replace("Converted_Gallery", "Gallery"),
                                    ("block", "Gallery"): GALLERY_BLOCK,
                                    ("client", "Home"): "### Home\nN0 Start ->1\n",
                                    ("screen", "Home"): "### Home\nWIDGETS\n  WebBlockInstance J src=JS args=Javascript=\"$('#x').detach();\"\n"})
        rc, body, err = tool(self.root, "selector-check", "--dumps", d)
        self.assertEqual(rc, 0, err)
        self.assertEqual([(f["unit"], f["problem"]) for f in body["findings"]], [("Gallery", "element-is-the-target")])
        self.assertEqual(body["scripts"], 1)
        rc, body, err = tool(self.root, "script-risks", "--dumps", d)
        self.assertEqual(rc, 0, err)
        self.assertEqual(sorted((m["unit"], m["kind"]) for m in body["movesRenderedDom"]), [("Gallery", "script"), ("Home", "screen")])

    def test_dump_files_lists_a_name_under_each_kind(self):
        import t2r_extra
        d = write_dumps(self.root, {("client", "Home"): "x", ("screen", "Home"): "y", ("script", "S"): "z"})
        self.assertEqual([(k, n) for k, n, _ in t2r_extra.dump_files(d)], [("client", "Home"), ("screen", "Home"), ("script", "S")])
        self.assertEqual([(k, n) for k, n, _ in t2r_extra.dump_files(d / "screen", ("screen",))], [("screen", "Home")])
        self.assertEqual(t2r_extra.dump_paths(d)["Home"]["kind"], "client")   # the one-per-name view is unchanged


class Recovery(Project):
    def apply(self, n, code, result=None):
        (self.run_ / "applies").mkdir(exist_ok=True)
        (self.run_ / "applies" / f"{n}.json").write_text(json.dumps({"input": {"eSpaceName": "S", "code": code}}))
        if result is not None:
            (self.run_ / "apply-results").mkdir(exist_ok=True)
            (self.run_ / "apply-results" / f"{n}.json").write_text(json.dumps(result))

    def test_replay_plan_keeps_saving_applies_since_the_merge_in_order_as_markers(self):
        ok = {"exceptionMessage": "", "mutatedOmlPath": "C:/x-out.oml"}
        self.apply(1, 'eSpace => { eSpace.Scripts.Named("A").Public = true; }', ok)        # before the merge
        (self.run_ / "merges.log").write_text("2026-11-24T10:00:00\tapplies=1\tmerged=true\n")
        self.apply(2, 'eSpace => { var o = new List<string>(); throw new Exception("PROBE:" + string.Join(",", o)); }')  # a read
        self.apply(3, 'eSpace => { var n = 0; n++; if (n != 1) throw new Exception("guard"); }', ok)                       # a guard, kept
        self.apply(4, 'eSpace => { eSpace.Scripts.Named("B").Public = true; }', {"exceptionMessage": "boom", "mutatedOmlPath": ""})
        self.apply(5, 'eSpace => { eSpace.Scripts.Named("C").Public = true; }')                                              # no result
        rc, body, err = tool(self.root, "replay-plan", "--run-dir", self.run_)
        self.assertEqual(rc, 0, err)
        self.assertEqual([s["applies"] for s in body["steps"]], [[3], [5]])
        self.assertEqual(body["unverified"], [5])
        self.assertEqual(sorted(x["apply"] for x in body["skipped"]), [2, 4])
        f = Path(body["steps"][0]["code"].split("=", 1)[1])
        self.assertTrue(f.is_file() and f.parent.name == "gen")
        rc, body, _ = tool(self.root, "replay-plan", "--run-dir", self.run_, "--batch", "5")
        joined = Path(body["steps"][0]["code"].split("=", 1)[1]).read_text()
        self.assertEqual(body["steps"][0]["applies"], [3, 5])
        self.assertTrue(joined.startswith("eSpace => {") and joined.rstrip().endswith("}") and joined.count("// apply ") == 2)

    def test_replay_plan_starts_from_the_merged_module_after_a_merge(self):
        ok = {"exceptionMessage": "", "mutatedOmlPath": "C:/x-out.oml"}
        self.apply(1, 'eSpace => { eSpace.Scripts.Named("A").Public = true; }', ok)
        self.apply(2, 'eSpace => { eSpace.Scripts.Named("B").Public = true; }', ok)
        rc, body, _ = tool(self.root, "replay-plan", "--run-dir", self.run_)
        self.assertEqual((body["startFrom"], body["lastMergedApply"], [s["applies"] for s in body["steps"]]), ("baseline", 0, [[1], [2]]))
        self.assertIn("baseline/", body["use"])
        (self.run_ / "merges.log").write_text("t\tapplies=1\tmerged=false\n")             # a refused merge is no merge
        self.assertEqual(tool(self.root, "replay-plan", "--run-dir", self.run_)[1]["startFrom"], "baseline")
        (self.run_ / "merges.log").write_text("t\tapplies=1\tmerged=unknown\n")           # as the merge gate counts it: a merge
        rc, body, _ = tool(self.root, "replay-plan", "--run-dir", self.run_)
        self.assertEqual((body["startFrom"], body["lastMergedApply"], [s["applies"] for s in body["steps"]]), ("merged", 1, [[2]]))
        self.assertIn("last merged", body["use"])
        self.assertNotIn("open the baseline", body["use"])
        self.assertIn("--from-baseline", body["use"])
        # the merged module was lost too (a crash before a publish saved it): every saving apply goes onto the baseline
        rc, body, _ = tool(self.root, "replay-plan", "--run-dir", self.run_, "--from-baseline")
        self.assertEqual((body["startFrom"], body["lastMergedApply"], [s["applies"] for s in body["steps"]]), ("baseline", 0, [[1], [2]]))
        self.assertIn("every saving apply", body["use"])

    def test_replay_plan_since_publish_starts_after_the_last_publish_that_did_not_fail(self):
        ok = {"exceptionMessage": "", "mutatedOmlPath": "C:/x-out.oml"}
        for n in (1, 2, 3, 4):
            self.apply(n, 'eSpace => { eSpace.Scripts.Named("A%d").Public = true; }' % n, ok)
        (self.run_ / "merges.log").write_text("t\tapplies=3\tmerged=true\n")
        # never published: every saving apply, as --from-baseline, and the converter's output only if it was never published
        rc, body, err = tool(self.root, "replay-plan", "--run-dir", self.run_, "--since-publish")
        self.assertEqual(rc, 0, err)
        self.assertEqual((body["startFrom"], body["lastPublishedApply"], [s["applies"] for s in body["steps"]]),
                         ("baseline", None, [[1], [2], [3], [4]]))
        self.assertIn("only if it was never published", body["use"])
        self.assertIn("openModule", body["use"])
        # the last line that is not ok=false wins, whatever its stamp looks like
        (self.run_ / "publishes.log").write_text("2026-11-24T10:00:00\tapplies=1\tok=true\n2026-11-24T10:05:00Z\tapplies=2\tok=unknown\n"
                                                 "2026-11-24T10:09:00\tapplies=3\tok=false\n\n")
        rc, body, err = tool(self.root, "replay-plan", "--run-dir", self.run_, "--since-publish")
        self.assertEqual(rc, 0, err)
        self.assertEqual((body["startFrom"], body["lastPublishedApply"], [s["applies"] for s in body["steps"]]), ("published", 2, [[3], [4]]))
        self.assertIn("reopen the module from the environment with the MCP openModule", body["use"])
        self.assertIn("last published version", body["use"])
        self.assertIn("Check validation against the change log", body["use"])
        # the two starting points cannot be asked together
        self.assertNotEqual(tool(self.root, "replay-plan", "--run-dir", self.run_, "--since-publish", "--from-baseline")[0], 0)

    def test_replay_plan_batch_never_joins_an_apply_that_returns(self):
        ok = {"exceptionMessage": "", "mutatedOmlPath": "C:/x-out.oml"}
        self.apply(1, 'eSpace => { eSpace.Scripts.Named("A").Public = true; }', ok)
        self.apply(2, 'eSpace => { var s = eSpace.Scripts.Named("B"); if (s == null) return; s.Public = true; }', ok)
        self.apply(3, 'eSpace => { eSpace.Scripts.Named("C").Description = "return"; // return later\n}', ok)
        self.apply(4, 'eSpace => { eSpace.Scripts.Named("D").Public = true; }', ok)
        rc, body, err = tool(self.root, "replay-plan", "--run-dir", self.run_, "--batch", "5")
        self.assertEqual(rc, 0, err)
        self.assertEqual([s["applies"] for s in body["steps"]], [[1], [2], [3, 4]])   # a word in a string or comment is no return
        import t2r_checks
        self.assertTrue(t2r_checks._has_return("eSpace => { if (x) return; }"))
        self.assertFalse(t2r_checks._has_return('eSpace => { var t = "return"; }'))

    def test_replay_plan_points_at_the_checkpoint(self):
        (self.run_ / "checkpoint").mkdir()
        (self.run_ / "checkpoint" / "latest.json").write_text(json.dumps({"apply": 7}))
        self.apply(1, 'eSpace => { eSpace.Scripts.Named("A").Public = true; }', {"exceptionMessage": "", "mutatedOmlPath": "C:/x.oml"})
        rc, body, _ = tool(self.root, "replay-plan", "--run-dir", self.run_)
        self.assertEqual(body["checkpoint"]["apply"], 7)

    def test_gen_ref_saves_a_lambda_and_refuses_anything_else(self):
        good, bad = self.root / "a.cs", self.root / "b.cs"
        good.write_text('eSpace => { eSpace.Scripts.Named("A").Public = true; }')
        bad.write_text("var x = 1;")
        rc, body, _ = tool(self.root, "gen-ref", "--run-dir", self.run_, "--file", good, "--name", "chunk 1")
        self.assertEqual(rc, 0)
        self.assertTrue(body["code"].startswith("//@t2r:file=") and "ref-chunk-1" in body["code"])
        self.assertNotEqual(tool(self.root, "gen-ref", "--run-dir", self.run_, "--file", bad)[0], 0)

    def test_run_log_keeps_a_checkpoint_of_the_newest_saving_apply(self):
        oml = self.root / "x-out.oml"
        oml.write_bytes(b"OML-BYTES")
        (self.run_ / "module.json").write_text(json.dumps({"key": "0badc0de-1111-4222-8333-444455556666", "name": "S", "active": True}))
        e = {"tool_name": APPLY, "tool_input": {"input": {"eSpaceName": "Window 1+2/0badc0de111142228333444455556666", "code": "eSpace => { }"}},
             "tool_response": {"exceptionMessage": "", "mutatedOmlPath": str(oml), "validationMessages": []}}
        r = subprocess.run([sys.executable, str(LOG)], input=json.dumps(e), capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.run_ / "applies" / "1.json").exists(), "an apply named by its tabId is the run's own")
        self.assertFalse((self.run_ / "producers").exists())
        self.assertEqual((self.run_ / "checkpoint" / "latest.oml").read_bytes(), b"OML-BYTES")
        self.assertEqual(json.loads((self.run_ / "checkpoint" / "latest.json").read_text())["apply"], 1)


class SpilledRead(Project):
    def test_a_read_spilled_to_a_suffixed_file_is_saved_as_a_read_not_an_apply(self):
        (self.run_ / "module.json").write_text(json.dumps({"key": "k", "name": "S", "active": True}))
        d = self.root / "tool-results"
        d.mkdir()
        f = d / "mcp-servicestudio-applyModelApiCode-1795456769425-ay3573.txt"
        f.write_text(json.dumps([{"type": "text", "text": json.dumps({"mutatedOmlPath": "", "exceptionMessage": "### A\n" + "x" * 50})}]),
                     encoding="utf-8")
        e = {"tool_name": APPLY, "tool_input": {"input": {"eSpaceName": "S", "code": 'eSpace => { throw new Exception("dump"); }'}},
             "tool_response": f"Error: result (72,563 characters across 1 line) exceeds maximum allowed tokens. Output has been saved to {f}.\nFormat: Plain text"}
        r = subprocess.run([sys.executable, str(LOG)], input=json.dumps(e), capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.run_ / "applies").exists(), "a read must not count as a change")
        self.assertTrue((self.run_ / "reads" / "1.txt").exists())


class Names(unittest.TestCase):
    def test_a_module_is_named_by_its_name_key_or_tab_id(self):
        import run_scope as r
        m = {"name": "Mod_Reactive", "key": "0badc0de-1111-4222-8333-444455556666"}
        yes = ["mod_reactive", "0badc0de-1111-4222-8333-444455556666", "0badc0de111142228333444455556666",
               "Window 1+2/0badc0de111142228333444455556666"]
        no = ["Other", "Window 1+1/0b6364b6fe67451bbc32be1b74575089", ""]
        self.assertEqual([r.names_module(x, m) for x in yes], [True] * 4)
        self.assertEqual([r.names_module(x, m) for x in no], [False] * 3)

    def test_a_spill_file_name_with_a_suffix_after_the_digits_is_recognised(self):
        import run_log
        for t in (r"Output has been saved to C:\Users\u\.claude\projects\p\s\tool-results\mcp-servicestudio-applyModelApiCode-1795456769425-ay3573.txt.",
                  "Output has been saved to /home/u/.claude/projects/p/s/tool-results/mcp-servicestudio-applyModelApiCode-1795456769425-ay3573.txt",
                  "saved to C:/t/mcp-servicestudio-applyModelApiCode-123.txt"):
            self.assertIsNotNone(run_log.SPILL.search(t), t)
        for t in ("saved to C:/t/tool-results/notes.txt", "saved to C:/t/mcp-servicestudio-getScreen-123-ab.txt"):
            self.assertIsNone(run_log.SPILL.search(t), t)


class ReviewByFixId(Project):
    def test_a_review_keyed_by_fix_gets_the_packets_hash_and_a_wrong_id_does_not(self):
        import capture_return
        (self.run_ / "packet-review-logic.json").write_text(json.dumps({"solutions": [{"fix": "F1", "sha256": "a" * 64}, {"fix": "F2", "sha256": "b" * 64}]}))
        obj = {"role": "review-logic", "reviews": [{"fix": "F1", "verdict": "accept"}, {"fix": "F2", "sha256": "bad", "verdict": "reject"},
                                                   {"fix": "F9", "verdict": "accept"}, {"fix": "F1", "sha256": "b" * 64, "verdict": "accept"}]}
        capture_return.resolve_review_hashes(self.run_, obj)
        r = obj["reviews"]
        self.assertEqual((r[0]["sha256"], r[0]["sha256From"]), ("a" * 64, "fix"))
        self.assertEqual((r[1]["sha256"], r[1]["sha256Given"]), ("b" * 64, "bad"))
        self.assertNotIn("sha256", r[2])
        self.assertEqual(r[3]["sha256"], "b" * 64)   # a hash the packet holds is kept as given

    def test_a_verdict_resolves_against_a_packet_that_a_newer_one_replaced(self):
        # the first reviewer's return is captured after a second packet (other fixes) was built: its fix ids are in an older packet only
        import capture_return
        (self.run_ / "packets").mkdir()
        (self.run_ / "packets" / "packet-review-logic.20260101T000001.json").write_text(
            json.dumps({"solutions": [{"fix": "F1", "sha256": "a" * 64}, {"fix": "F2", "sha256": "b" * 64}]}))
        (self.run_ / "packet-review-logic-0badc0de.json").write_text(json.dumps({"solutions": [{"fix": "F5", "sha256": "c" * 64}]}))
        obj = {"role": "review-logic", "reviews": [{"fix": "F1", "verdict": "accept"}, {"fix": "F2", "verdict": "accept"},
                                                   {"fix": "F5", "verdict": "accept"}, {"fix": "F9", "verdict": "accept"}]}
        capture_return.resolve_review_hashes(self.run_, obj)
        r = obj["reviews"]
        self.assertEqual([x.get("sha256") for x in r], ["a" * 64, "b" * 64, "c" * 64, None])   # an id no packet holds stays unresolved


if __name__ == "__main__":
    unittest.main()
