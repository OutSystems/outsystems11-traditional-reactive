"""Tests for the completeness checks: the scan rules for converter residues
(a stored value copied over the input before a server call, a Submit wrapper that runs Preparation again, a library no script
provides), the gaps error-groups adds for them and for the converter's mock stand-ins, the close-or-explain rule on the Logic return,
the first dumps split-bulk keeps, ui-diff, and the lost-visual items of a later UI packet.

Run from the skill folder:  python -m unittest discover -s tests
Every case runs the real scripts as subprocesses against a throw-away project folder.
"""
import json, unittest
from pathlib import Path

from test_run_rules import SKILL_DIR, Project, tool
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
import t2r_layout  # noqa: E402,F401  (tests/t2r_layout.py: scripts start from their compiled files)

LIST = ("### Item_List\n"
        "SCREEN_ACTION Preparation\n  N0 CALL_CLIENT GetSessionData action=GetSessionData args= ->1\n"
        "  N1 CALL_SERVER Item_List_PreparationSrv action=Item_List_PreparationSrv args=K=ClientSession.Item_List_SearchKeyword ->2\n"
        "SCREEN_ACTION GetSessionData\n  N0 Start ->1\n  N1 ASSIGN[] ClientSession.Item_List_SearchKeyword = Client.Item_List_SearchKeyword ->2\n"
        "SCREEN_ACTION RefreshItemTable\n  N1 Start ->9\n  N9 CALL_CLIENT GetSessionData action=GetSessionData args= ->7\n"
        "  N7 CALL_SERVER Item_List_RefreshItemTableSrv action=Item_List_RefreshItemTableSrv args=K=ClientSession.Item_List_SearchKeyword ->13\n"
        "  N13 CALL_CLIENT SetSessionData action=SetSessionData args= ->10\n"
        "WIDGETS\n  Input SearchInput type=Text var=ClientSession.Item_List_SearchKeyword\n")
# a second list screen, as the converter writes it: the server call is given the whole ClientSession record, not a member of it
COMPANY = ("### Entity_List\n"
           "SCREEN_ACTION GetSessionData\n  N0 Start ->3\n"
           "  N1 ASSIGN[] ClientSession.Entity_List_SearchKeyword = Client.Entity_List_SearchKeyword ->2\n  N2 End\n"
           "  N3 ASSIGN[] ClientSession.Parent_List_Owner = Client.Parent_List_Owner ->1\n"
           "SCREEN_ACTION RefreshEntityTable\n  N12 Start ->7\n  N7 CALL_CLIENT GetSessionData action=GetSessionData args= ->5\n"
           "  N9 CALL_SERVER Entity_List_RefreshEntityTableSrv action=Entity_List_RefreshEntityTableSrv "
           "args=ClientSession=ClientSession;GetItems=GetItems ->13\n"
           "  N1 CALL_CLIENT SetSessionData action=SetSessionData args= ->15\n"
           "WIDGETS\n  Input SearchInput type=Text var=ClientSession.Entity_List_SearchKeyword\n")
EDIT = ("### Item_Edit\n"
        "SCREEN_ACTION ExportItemDataSubmit\n  N0 CALL_CLIENT ExportItemData action=ExportItemData args= ->4\n  N1 Start ->0\n"
        "  N4 CALL_CLIENT Preparation action=Preparation args= ->3\n"
        "SCREEN_ACTION PostbackHandler\n  N0 Start ->1\n  N1 CALL_CLIENT Preparation action=Preparation args= ->2\n"
        "WIDGETS\n  Link Import visible=True onclick=RichWidgets_Popup_Upload args= ext=\n"
        "      WebBlockInstance  src=Icon args=Name=Entities.IconName.upload;Size=\n      Text text=\"Import Data\" class= ext=\n"
        "  Link ChangeLnk2 visible=True onclick=RichWidgets_Popup_Upload args= ext=style=\"color: gray; \"\n")
EDIT_AFTER = ("### Item_Edit\nSCREEN_ACTION ExportItemDataSubmit\n  N0 CALL_CLIENT ExportItemData action=ExportItemData args= ->3\n"
              "WIDGETS\n  Upload\n      Icon icon=paperclip size=FontSize style=\"icon\"\n"
              "      Expression  value=If(UploadedFileName = \"\", \"Select file\", UploadedFileName) style= ext=\n")
PICKER = ("### SimpleBlock\nkind=block\nSCREEN_ACTION InitBlock\n  N0 JAVASCRIPT var el = window.jQuery ? window.jQuery('#x') : null;\n"
          "WIDGETS\n  Container C\n")
SCRIPT = "### Converted_SimpleBlock\n(function ($) { $.fn.simpleWidget = function () {}; })(jQuery);\n"
SERVER = "### Item_List_RefreshItemTableSrv\nfolder=ExposedToClientSide public=False function=False\nN0 Start ->1\n"


def bulk(*sections):
    return json.dumps({"exceptionMessage": "".join(sections)})


class Completeness(Project):
    def setUp(self):
        super().setUp()
        self.d = self.run_ / "dumps" / "reactive"
        for kind, name, text in (("screen", "Item_List", LIST), ("screen", "Item_Edit", EDIT), ("block", "SimpleBlock", PICKER),
                                 ("script", "Converted_SimpleBlock", SCRIPT), ("server", "Item_List_RefreshItemTableSrv", SERVER)):
            (self.d / kind).mkdir(parents=True, exist_ok=True)
            (self.d / kind / f"{name}.txt").write_text(text, encoding="utf-8")
        self.names = ["Item_List", "Item_Edit", "SimpleBlock", "Converted_SimpleBlock", "Item_List_RefreshItemTableSrv",
                      "FormatDate"]
        (self.run_ / "units.json").write_text(json.dumps({"units": self.names}))
        (self.run_ / "unit-kinds.json").write_text(json.dumps({"Item_List": "screen", "Item_Edit": "screen", "SimpleBlock": "block",
                                                               "Converted_SimpleBlock": "script", "FormatDate": "server",
                                                               "Item_List_RefreshItemTableSrv": "server"}))

    def scan(self):
        c, r, err = tool(self.root, "scan", "--dumps", self.d, "--out-dir", self.run_ / "scan")
        self.assertIn(c, (0, 1), err)
        return {(f["class"], f["unit"]): f["evidence"] for f in r["findings"]}

    def test_the_scan_finds_the_three_converter_residues(self):
        f = self.scan()
        self.assertIn("RefreshItemTable calls GetSessionData", f[("session-overwrite", "Item_List")])
        self.assertIn("ExportItemDataSubmit runs Preparation again", f[("submit-rerun-preparation", "Item_Edit")])
        self.assertIn(("missing-script-dependency", "SimpleBlock"), f)
        self.assertIn(("missing-script-dependency", "Converted_SimpleBlock"), f)
        evid = " ".join(f.values())
        self.assertNotIn("Preparation calls GetSessionData", evid)  # loading the stored value at the start is right
        self.assertNotIn("PostbackHandler runs Preparation", evid)  # a block's postback refreshing the data is the Traditional behaviour

    def test_the_scan_finds_the_overwrite_when_the_server_call_gets_the_whole_session_record(self):
        # the rule must not need `ClientSession.` on the server-call line: a call given args=ClientSession=ClientSession is an overwrite too
        (self.d / "screen" / "Entity_List.txt").write_text(COMPANY, encoding="utf-8")
        f = self.scan()
        self.assertIn("RefreshEntityTable calls GetSessionData", f[("session-overwrite", "Entity_List")])

    def test_the_scan_finds_a_list_the_server_changes_and_does_not_hand_back(self):
        # the loop body of a Traditional autocomplete, moved into a server action by the converter
        (self.d / "server" / "Item_Edit_AutoCompleteName_2Srv.txt").write_text(
            "### Item_Edit_AutoCompleteName_2Srv\nfolder=ExposedToClientSide public=False function=False\n"
            "IN Categories:Category Record List\nIN AutoCompleteSuggestionList:Input_AutoComplete_ListEntry Record List\n"
            "IN AutoCompleteSuggestion:Input_AutoComplete_ListEntry Record\nOUT Out_AutoCompleteSuggestion:Input_AutoComplete_ListEntry Record\n"
            "N0 ASSIGN[Output Variables] Out_AutoCompleteSuggestion = AutoCompleteSuggestion ->1\nN1 End\n"
            "N2 ASSIGN[Set Suggestion] AutoCompleteSuggestion.Input_AutoComplete_ListEntry.Label = Categories.Current.Category.Name ->3\n"
            "N3 CALL_SERVER ListAppend action=ListAppend args=Element=AutoCompleteSuggestion;List=AutoCompleteSuggestionList ->0\nN4 Start ->2\n",
            encoding="utf-8")
        # an action that hands its list back, and one that trims the list it built itself, are fine
        (self.d / "server" / "GiveBack.txt").write_text(
            "### GiveBack\nfolder= public=False function=False\nIN Items:Item Record List\nOUT Out_Items:Item Record List\n"
            "N0 CALL_SERVER ListAppend action=ListAppend args=Element=X;List=Items ->1\nN1 ASSIGN[] Out_Items = Items ->2\nN2 End\nN3 Start ->0\n", encoding="utf-8")
        (self.d / "server" / "GetPage.txt").write_text(
            "### GetPage\nfolder= public=False function=False\nIN StartIndex:Integer\nOUT List:User Record List\n"
            "N0 CALL_SERVER ListRemove action=ListRemove args=Position=0;List=GetUsers.List ->1\nN1 End\nN2 Start ->0\n", encoding="utf-8")
        f = self.scan()
        self.assertIn("ListAppend on its input list AutoCompleteSuggestionList", f[("list-mutated-on-server", "Item_Edit_AutoCompleteName_2Srv")])
        self.assertNotIn(("list-mutated-on-server", "GiveBack"), f)
        self.assertNotIn(("list-mutated-on-server", "GetPage"), f)

    @staticmethod
    def list_unit(name, node, folder="ExposedToClientSide", extra_out=""):
        return (f"### {name}\nfolder={folder} public=False function=False\nIN Items:Text List\nOUT Done:Boolean\n{extra_out}"
                f"N0 {node} ->1\nN1 End\nN2 Start ->0\n")

    def test_every_list_edit_is_found_and_a_read_of_the_list_is_not_handing_it_back(self):
        for name, node in (("Append_All", "CALL_SERVER ListAppendAll action=ListAppendAll args=List=Items;ListToAppend=Other"),
                           ("Clear_It", "CALL_SERVER ListClear action=ListClear args=List=Items"),
                           ("Insert_It", "CALL_SERVER ListInsert action=ListInsert args=List=Items;Element=X;Position=0")):
            (self.d / "server" / f"{name}.txt").write_text(self.list_unit(name, node), encoding="utf-8")
        # appends, then only reads the list (a Done flag from its length): the screen still never sees the change
        (self.d / "server" / "Read_Only_After.txt").write_text(
            "### Read_Only_After\nfolder=ExposedToClientSide public=False function=False\nIN Items:Text List\nOUT Done:Boolean\n"
            "N0 CALL_SERVER ListAppend action=ListAppend args=Element=X;List=Items ->1\nN1 ASSIGN[] Done = Items.Length > 0 ->2\nN2 End\nN3 Start ->0\n",
            encoding="utf-8")
        f = self.scan()
        for u in ("Append_All", "Clear_It", "Insert_It", "Read_Only_After"):
            self.assertIn(("list-mutated-on-server", u), f)
        self.assertIn("ListAppendAll on its input list Items", f[("list-mutated-on-server", "Append_All")])

    def test_a_list_changed_by_an_action_only_other_server_actions_call_is_passed_by_reference(self):
        (self.d / "server" / "Inner.txt").write_text(
            self.list_unit("Inner", "CALL_SERVER ListAppend action=ListAppend args=Element=X;List=Items", folder="Folder1"), encoding="utf-8")
        (self.d / "server" / "Outer.txt").write_text(
            "### Outer\nfolder=Folder1 public=False function=False\nOUT Done:Boolean\nN0 CALL_SERVER Inner action=Inner args=Items=Local ->1\nN1 End\nN2 Start ->0\n",
            encoding="utf-8")
        self.assertNotIn(("list-mutated-on-server", "Inner"), self.scan())
        # a screen that calls it directly gets a copy: the finding comes back
        (self.d / "screen" / "Item_List.txt").write_text(LIST + "SCREEN_ACTION Fill\n  N0 CALL_SERVER Inner action=Inner args=Items=Names ->1\n", encoding="utf-8")
        self.assertIn(("list-mutated-on-server", "Inner"), self.scan())

    def test_a_function_used_only_inside_an_expression_is_not_an_unused_unit_and_its_gap_is_fixed(self):
        (self.d / "server" / "FormatDate.txt").write_text(
            "### FormatDate\nfolder= public=False function=True\nOUT Result:Text\nN0 Start ->1\nN1 End\n", encoding="utf-8")
        reminder = {"type": "Warning", "id": "Reminder", "ownerPath": "/FormatDate/TODO: Mock of server function FormatDate",
                    "detail": "TODO: Mock of server function FormatDate from dependency RichWidgets"}
        self.scan()
        _, eg = self.groups(warnings=[reminder])
        self.assertEqual([g["unit"] for g in eg["reportedGaps"] if g["symbol"] == "stand-in"], ["FormatDate"])   # no dump names it: unused
        (self.d / "screen" / "Item_List.txt").write_text(LIST + "  Expression E value=FormatDate(CurrDate()) style= ext=\n", encoding="utf-8")
        self.scan()
        _, eg = self.groups(warnings=[reminder])
        self.assertIn("gap:stand-in:FormatDate", {e["id"] for g in eg["groups"] for e in g["errors"]})
        self.assertEqual([g for g in eg["reportedGaps"] if g["symbol"] == "stand-in"], [])

    def test_the_reported_gaps_are_saved_even_when_nothing_else_is_left_to_group(self):
        for p in ("screen/Item_List", "screen/Item_Edit", "script/Converted_SimpleBlock"):
            (self.d / f"{p}.txt").unlink()
        self.scan()
        (self.run_ / "error-groups.json").write_text(json.dumps({"groups": [{"id": "G1"}], "lastGroupNumber": 1}), encoding="utf-8")
        (self.run_ / "validation.json").write_text(json.dumps({"errors": [], "warnings": []}))
        c, _, err = tool(self.root, "error-groups", "--run-dir", self.run_, "--reactive-dumps", self.d)
        self.assertNotEqual(c, 0)   # nothing to group is still reported
        self.assertIn("nothing to group", err)
        eg = json.loads((self.run_ / "error-groups.json").read_text(encoding="utf-8"))
        self.assertEqual(eg["groups"], [])   # the earlier iteration's group is not left on disk as open work
        self.assertEqual([g["unit"] for g in eg["reportedGaps"]], ["SimpleBlock"])
        self.assertEqual(eg["lastGroupNumber"], 1)

    LOGIN = ("### Login\nLIFECYCLE init=- ready=- render=- destroy=-\nWIDGETS\n  Container Inputs\n"
             "    WebBlockInstance  src=AnimatedLabel args=IsInline=True;ExtendedClass=\n      PlaceholderArgument placeholder=Label\n"
             "    WebBlockInstance  src=AnimatedLabel args=IsInline=True;ExtendedClass=\n"
             "    WebBlockInstance  src=AnimatedLabel2 args=\n")
    FIXED = ("### Login\nLIFECYCLE init=- ready=OnReady render=- destroy=-\nSCREEN_ACTION OnReady\n"
             "  N1 JAVASCRIPT FloatAnimatedLabels :: root.classList.toggle('t2r-empty', !filled);\nWIDGETS\n"
             "    WebBlockInstance  src=AnimatedLabel args=IsInline=True;ExtendedClass=\n")

    def test_an_animated_label_with_no_label_state_script_is_a_gap(self):
        (self.d / "screen" / "Login.txt").write_text(self.LOGIN, encoding="utf-8")
        (self.run_ / "units.json").write_text(json.dumps({"units": self.names + ["Login"]}))
        self.assertIn("2 AnimatedLabel instance(s)", self.scan()[("animated-label", "Login")])   # AnimatedLabel2 is another block
        _, eg = self.groups()
        gap = next(e for g in eg["groups"] for e in g["errors"] if e["id"] == "gap:animated-label:Login:1")
        self.assertIn("Animated label over its value", gap["detail"])
        # facts.json says the migration module has the block: still a gap; only OutSystems UI has it: not one (that block floats)
        facts = {"modules": {"OutSystemsReactiveMigration": {"blocks": ["AnimatedLabel", "Popup_Editor"]}, "OutSystemsUI": {"blocks": ["AnimatedLabel"]}}}
        (self.run_ / "facts.json").write_text(json.dumps(facts), encoding="utf-8")
        _, eg = self.groups()
        self.assertIn("gap:animated-label:Login:1", {e["id"] for g in eg["groups"] for e in g["errors"]})
        facts["modules"]["OutSystemsReactiveMigration"]["blocks"] = ["Popup_Editor"]
        (self.run_ / "facts.json").write_text(json.dumps(facts), encoding="utf-8")
        _, eg = self.groups()
        self.assertNotIn("gap:animated-label:Login:1", {e["id"] for g in eg["groups"] for e in g["errors"]})

    def test_an_animated_label_the_unit_fixed_is_no_finding(self):
        (self.d / "screen" / "Login.txt").write_text(self.FIXED, encoding="utf-8")
        self.assertNotIn(("animated-label", "Login"), self.scan())

    SIGN_IN = ("### SignIn\nWIDGETS\n  Container Inputs\n"
               "    Input UserNameInput type=Text var=UserName prompt= style=\"input\" onchange=- ext=\n"
               "    Input PasswordInput var=Password prompt= style=\"input\" onchange=- ext=\n"
               "  Button  visible=True enabled=True style=\"Button Is_Default\" onclick=LoginSubmit args= ext=\n")

    def test_a_password_input_enter_does_not_submit_is_a_gap(self):
        (self.d / "screen" / "SignIn.txt").write_text(self.SIGN_IN, encoding="utf-8")
        (self.run_ / "units.json").write_text(json.dumps({"units": self.names + ["SignIn"]}))
        self.assertIn("no Form", self.scan()[("enter-submit", "SignIn")])
        _, eg = self.groups()
        gap = next(e for g in eg["groups"] for e in g["errors"] if e["id"] == "gap:enter-submit:SignIn:1")
        self.assertIn("Enter no longer signs in", gap["detail"])

    def test_a_sign_in_inside_a_form_or_with_the_enter_script_is_no_finding(self):
        form = self.SIGN_IN.replace("  Container Inputs\n", "  Form LoginForm style=\"\"\n")
        fixed = self.SIGN_IN.replace("WIDGETS\n", "SCREEN_ACTION OnReady\n  N1 JAVASCRIPT SubmitOnEnter :: el.t2rEnterSubmit = true;\nWIDGETS\n")
        plain = self.SIGN_IN.replace("PasswordInput var=Password", "CodeInput var=Code")
        on_ready = self.SIGN_IN.replace("WIDGETS\n", "LIFECYCLE init=- ready=OnReady render=- destroy=-\nSCREEN_ACTION Preparation\n"
                                        "  N1 ASSIGN x\nSCREEN_ACTION OnReady\n  N1 JAVASCRIPT SubmitOnEnter :: el.t2rEnterSubmit = true;\n"
                                        "WIDGETS\n")
        for text in (form, fixed, plain, on_ready):
            (self.d / "screen" / "SignIn.txt").write_text(text, encoding="utf-8")
            self.assertNotIn(("enter-submit", "SignIn"), self.scan())

    def test_the_enter_script_outside_the_on_ready_is_still_a_gap(self):
        # seen in a published module: in Preparation the script ran before the inputs were drawn, found none and attached nothing
        script = "  N1 JAVASCRIPT SubmitOnEnter :: el.t2rEnterSubmit = true;\n"
        no_ready = self.SIGN_IN.replace("WIDGETS\n", "LIFECYCLE init=Preparation ready=- render=- destroy=-\nSCREEN_ACTION Preparation\n"
                                        + script + "WIDGETS\n")
        other = self.SIGN_IN.replace("WIDGETS\n", "LIFECYCLE init=- ready=OnReady render=- destroy=-\nSCREEN_ACTION Preparation\n" + script
                                     + "SCREEN_ACTION OnReady\n  N1 ASSIGN x\nWIDGETS\n")
        for text in (no_ready, other):
            (self.d / "screen" / "SignIn.txt").write_text(text, encoding="utf-8")
            self.assertIn("not in the OnReady", self.scan()[("enter-submit", "SignIn")])

    def test_a_server_call_with_no_session_value_is_not_an_overwrite(self):
        (self.d / "screen" / "Entity_List.txt").write_text(COMPANY.replace("args=ClientSession=ClientSession;", "args="), encoding="utf-8")
        self.assertNotIn(("session-overwrite", "Entity_List"), self.scan())

    def test_the_javascript_argument_of_a_block_instance_is_read_across_its_lines(self):
        # the JS / jQuery blocks of a pattern library take the script as an argument; only its first dump line names it
        host = ("### JsHost\nWIDGETS\n  Container Main\n    WebBlockInstance OpenModalClick src=JS args=Javascript=\"$(document).ready(\n"
                "function () {\n$('#\"+Btn.Id+\"').click();\n});\"\n")
        (self.d / "block" / "JsHost.txt").write_text(host, encoding="utf-8")
        (self.run_ / "units.json").write_text(json.dumps({"units": self.names + ["JsHost"]}))
        kinds = json.loads((self.run_ / "unit-kinds.json").read_text()); kinds["JsHost"] = "block"
        (self.run_ / "unit-kinds.json").write_text(json.dumps(kinds))
        self.assertIn(("missing-script-dependency", "JsHost"), self.scan())
        # plain text that merely mentions the word is not code
        (self.d / "block" / "JsHost.txt").write_text("### JsHost\nWIDGETS\n  Text text=\"Price ($) and javascript off\"\n", encoding="utf-8")
        self.assertNotIn(("missing-script-dependency", "JsHost"), self.scan())

    def test_a_unit_with_a_javascript_argument_is_not_read_as_code_outside_it(self):
        # the script needs no jQuery; a plain expression of the same unit (another widget, and another argument of the same
        # instance) holds "$ (": text, not a jQuery call
        host = ("### JsHost\nWIDGETS\n  Container Main\n    WebBlockInstance Init src=JS args=Title=\"Amount in $ (\";Javascript=\"document.getElementById('\"\n"
                "+ Btn.Id + \"').focus();\n\"\n    Expression Amount value=\"Amount in $ (\" + Total + \")\" style=\"\" ext=\n")
        (self.d / "block" / "JsHost.txt").write_text(host, encoding="utf-8")
        (self.run_ / "units.json").write_text(json.dumps({"units": self.names + ["JsHost"]}))
        kinds = json.loads((self.run_ / "unit-kinds.json").read_text()); kinds["JsHost"] = "block"
        (self.run_ / "unit-kinds.json").write_text(json.dumps(kinds))
        self.assertNotIn(("missing-script-dependency", "JsHost"), self.scan())
        # the same instance with a jQuery script on its continuation line is still a finding
        (self.d / "block" / "JsHost.txt").write_text(host.replace("document.getElementById('\"\n+ Btn.Id + \"').focus();",
                                                                  "x();\n$('#\" + Btn.Id + \"').focus();"), encoding="utf-8")
        self.assertIn(("missing-script-dependency", "JsHost"), self.scan())

    def test_a_continuation_line_that_starts_with_a_widget_name_does_not_end_the_javascript_argument(self):
        # the script goes on with `MyWidget.Id + "..."` on an indented line: it is not a widget line, so the jQuery after it is read
        host = ("### JsHost\nWIDGETS\n  Container Main\n    WebBlockInstance Init src=JS args=Javascript=\"var x = '\" +\n"
                "    MyWidget.Id + \"'; $('#' + x).hide();\"\n    Expression Amount value=Total style=\"\" ext=\n")
        (self.d / "block" / "JsHost.txt").write_text(host, encoding="utf-8")
        (self.run_ / "units.json").write_text(json.dumps({"units": self.names + ["JsHost"]}))
        kinds = json.loads((self.run_ / "unit-kinds.json").read_text()); kinds["JsHost"] = "block"
        (self.run_ / "unit-kinds.json").write_text(json.dumps(kinds))
        self.assertIn(("missing-script-dependency", "JsHost"), self.scan())
        import sys; sys.path.insert(0, str(SKILL_DIR / "scripts"))
        import t2r_extra
        args = t2r_extra.javascript_arguments(host)
        self.assertEqual(len(args), 1)
        self.assertIn("$('#' + x).hide()", args[0])
        self.assertNotIn("Expression Amount", args[0])   # the next real widget line still ends it
        # a continuation that starts like a widget with a name (`Total + 1`) after an operator is read too
        tail = t2r_extra.javascript_arguments("  WebBlockInstance I src=JS args=Javascript=\"a\" +\n    Total + \"$(x)\"\n  Container C\n")
        self.assertIn("$(x)", tail[0])
        self.assertNotIn("Container C", tail[0])

    def test_a_module_that_ships_the_library_has_no_dependency_finding(self):
        (self.d / "script" / "jquery.txt").write_text("### jquery\n/*! jQuery JavaScript Library v3.7.1 */ window.jQuery = function(){};\n")
        f = self.scan()
        self.assertFalse([k for k in f if k[0] == "missing-script-dependency"])

    def groups(self, errors=(), warnings=()):
        (self.run_ / "validation.json").write_text(json.dumps({"errors": list(errors), "warnings": list(warnings)}))
        c, r, err = tool(self.root, "error-groups", "--run-dir", self.run_, "--reactive-dumps", self.d)
        self.assertEqual(c, 0, err)
        return r, json.loads((self.run_ / "error-groups.json").read_text(encoding="utf-8"))

    def test_gaps_join_the_groups_even_with_no_validation_error(self):
        self.scan()
        reminder = {"type": "Warning", "id": "Reminder", "ownerPath": "/FormatDate/TODO: Mock of server function FormatDate",
                    "detail": "TODO: Mock of server function FormatDate from dependency RichWidgets"}
        r, eg = self.groups(warnings=[reminder])
        self.assertEqual((r["errors"], r["judgementGroups"], r["solvers"]), (0, 0, False))
        ids = {e["id"] for g in eg["groups"] for e in g["errors"]}
        self.assertIn("gap:session-overwrite:Item_List:1", ids)
        self.assertIn("gap:submit-rerun-preparation:Item_Edit:1", ids)
        self.assertIn("gap:stand-in:FormatDate", ids)
        self.assertTrue(all(e.get("gap") for g in eg["groups"] for e in g["errors"]))

    def test_the_converters_intentional_functions_are_no_stand_in_gap(self):
        # these two reminders name functions the converter generates on purpose; there is nothing to implement
        self.scan()
        (self.run_ / "units.json").write_text(json.dumps({"units": self.names + ["GetApplicationName", "GetOwnerEspaceIdentifier"]}))
        reminders = [{"type": "Warning", "id": "Reminder", "ownerPath": f"/{u}/{t}", "detail": t} for u, t in (
            ("FormatDate", "TODO: Mock of server function FormatDate from dependency RichWidgets"),
            ("GetApplicationName", "TODO: Mock of server function GetApplicationName from dependency RichWidgets"),
            ("GetOwnerEspaceIdentifier", "Dummy function to ensure the pattern GetApplicationName('GetOwnerEspaceIdentifier()')."))]
        _, eg = self.groups(warnings=reminders)
        ids = {e["id"] for g in eg["groups"] for e in g["errors"]}
        self.assertIn("gap:stand-in:FormatDate", ids)
        self.assertNotIn("gap:stand-in:GetApplicationName", ids)
        self.assertNotIn("gap:stand-in:GetOwnerEspaceIdentifier", ids)

    def test_a_gap_in_a_unit_nothing_in_the_module_uses_is_reported_not_grouped(self):
        # a jQuery rewrite for a block that no screen of either module instantiates
        self.scan()
        r, eg = self.groups()
        ids = {e["id"] for g in eg["groups"] for e in g["errors"]}
        self.assertNotIn("gap:missing-script-dependency:SimpleBlock:1", ids)   # the block: nothing instantiates it
        self.assertIn("gap:missing-script-dependency:Converted_SimpleBlock:1", ids)   # a script is not one of the unit kinds checked
        self.assertEqual([g["id"] for g in eg["reportedGaps"]], ["gap:missing-script-dependency:SimpleBlock:1"])
        self.assertEqual([g["id"] for g in r["reportedGaps"]], ["gap:missing-script-dependency:SimpleBlock:1"])

    def test_a_public_block_nothing_here_uses_is_reported_too_and_a_used_one_is_not(self):
        (self.d / "block" / "SimpleBlock.txt").write_text(PICKER.replace("kind=block\n", "kind=block\nflow=Widgets public=True\n"), encoding="utf-8")
        self.scan()
        _, eg = self.groups()
        self.assertEqual([g["unit"] for g in eg["reportedGaps"]], ["SimpleBlock"])
        # the same block, now instantiated by a screen: it is used, so its gap is fixed like any other
        (self.d / "screen" / "Item_List.txt").write_text(LIST + "WebBlockInstance Picker src=SimpleBlock args=\n", encoding="utf-8")
        _, eg = self.groups()
        ids = {e["id"] for g in eg["groups"] for e in g["errors"]}
        self.assertIn("gap:missing-script-dependency:SimpleBlock:1", ids)
        self.assertEqual(eg["reportedGaps"], [])

    def test_the_logic_return_must_close_or_explain_each_gap(self):
        self.scan()
        self.groups()
        c, r, err = tool(self.root, "build-packets", "--run-dir", self.run_, "--units", self.run_ / "units.json", "--reactive-dumps", self.d,
                         "--role", "logic", "--module", "M", "--traditional", "T", "--skill-dir", SKILL_DIR)
        self.assertEqual(c, 2)  # FormatDate has no dump
        self.assertIn("no dump", err)
        (self.run_ / "units.json").write_text(json.dumps({"units": [n for n in self.names if n != "FormatDate"]}))
        c, r, err = tool(self.root, "build-packets", "--run-dir", self.run_, "--units", self.run_ / "units.json", "--reactive-dumps", self.d,
                         "--role", "logic", "--module", "M", "--traditional", "T", "--skill-dir", SKILL_DIR)
        self.assertEqual(c, 0, err)
        pk = json.loads(Path(r["packets"][0]).read_text(encoding="utf-8"))
        gaps = [e["id"] for g in pk["errorGroups"] for e in g["errors"]]
        self.assertIn("completeness gaps", pk["note"])
        p, q = self.root / "pk.json", self.root / "ret.json"
        p.write_text(json.dumps(pk))
        q.write_text(json.dumps({"role": "logic-errors", "auditedUnits": [u["name"] for u in pk["units"]], "findings": []}))
        c, out, _ = tool(self.root, "check-analyst", "--packet", p, "--return", q)
        self.assertEqual(c, 2)
        q.write_text(json.dumps({"role": "logic-errors", "auditedUnits": [u["name"] for u in pk["units"]], "findings": [],
                                 "openErrors": [{"id": g, "reason": "r"} for g in gaps]}))
        c, out, _ = tool(self.root, "check-analyst", "--packet", p, "--return", q)
        self.assertEqual(c, 0, out)

    # ---------------------------------------------------------------- first dumps, ui-diff, lost visuals in the UI packet
    def split(self, *sections):
        f = self.root / "bulk.json"
        f.write_text(bulk(*sections), encoding="utf-8")
        c, _, err = tool(self.root, "split-bulk", "--result", f, "--out-dir", self.run_ / "dumps2" / "reactive")
        self.assertEqual(c, 0, err)

    def test_split_bulk_keeps_the_first_dump_and_ui_diff_lists_what_is_lost(self):
        self.split(EDIT.replace("### Item_Edit\n", "### Item_Edit\nkind=screen\n"))
        pre = self.run_ / "dumps2" / "reactive.pre" / "screen" / "Item_Edit.txt"
        self.assertIn("Import Data", pre.read_text(encoding="utf-8"))
        self.split(EDIT_AFTER.replace("### Item_Edit\n", "### Item_Edit\nkind=screen\n"))
        self.assertIn("Import Data", pre.read_text(encoding="utf-8"))  # a later dump does not replace the first one
        c, r, _ = tool(self.root, "ui-diff", "--after", self.run_ / "dumps2" / "reactive")
        self.assertEqual(c, 1)
        lost = {(x["kind"], x["value"]) for x in r["lost"]["Item_Edit"]}
        self.assertEqual(lost, {("icon", "upload"), ("text", "Import Data"), ("style", "color: gray;")})

    def test_ui_diff_lists_the_instances_wirings_defaults_and_declarations_a_unit_lost(self):
        first = ("### Holder\nkind=block\nflow=F public=True\nIN Mode:Entities.Mode default=Entities.Mode.first\n"
                 "VAR IsLoadingScreen:Boolean default=False\nSCREEN_ACTION PostbackHandler\n  N0 Start ->1\n"
                 "WIDGETS\n  Container C\n    MobileBlockInstanceWidget Item1 src=ChildBlock args=IsCurrent=True events=Postback->PostbackHandler\n"
                 "    MobileBlockInstanceWidget Item2 src=ChildBlock args=IsCurrent=False\n")
        later = ("### Holder\nkind=block\nflow=F public=True\nIN Mode:Entities.Mode default=\n"
                 "WIDGETS\n  Container C\n")
        self.split(first)
        self.split(later)
        c, r, _ = tool(self.root, "ui-diff", "--after", self.run_ / "dumps2" / "reactive")
        self.assertEqual(c, 1)
        lost = {(x["kind"], x["value"]): x["count"] for x in r["structure"]["Holder"]}
        self.assertEqual(lost[("block instance", "ChildBlock")], 2)
        self.assertIn(("event wiring", "ChildBlock: Postback->PostbackHandler"), lost)
        self.assertIn(("input default", "Mode = Entities.Mode.first"), lost)
        self.assertIn(("screen action", "PostbackHandler"), lost)
        self.assertIn(("var", "IsLoadingScreen"), lost)
        self.assertTrue([k for k in lost if k[0] == "widgets"])
        self.assertEqual(r["lost"], {})

    def test_ui_diff_is_quiet_when_nothing_was_lost(self):
        same = "### Holder\nkind=block\nIN A:Text default=\"x\"\nWIDGETS\n  Container C\n      Block B src=Icon args=\n"
        self.split(same)
        self.split(same)
        c, r, _ = tool(self.root, "ui-diff", "--after", self.run_ / "dumps2" / "reactive")
        self.assertEqual((c, r["structure"], r["lost"]), (0, {}, {}))

    def test_a_script_argument_put_on_one_line_loses_no_widget(self):
        # the continuation lines of a multi-line Javascript= argument belong to its block instance: they are no widgets
        multi = ("### Holder\nkind=block\nWIDGETS\n  Container C\n    MobileBlockInstanceWidget J src=JS args=Javascript=\"$(function () {\n"
                 "  var x = 1;\n  go(x);\n});\"\n    Container D\n")
        one = ("### Holder\nkind=block\nWIDGETS\n  Container C\n    MobileBlockInstanceWidget J src=JS args=Javascript=\"$(function () { "
               "var x = 1; go(x); });\"\n    Container D\n")
        self.split(multi)
        self.split(one)
        c, r, _ = tool(self.root, "ui-diff", "--after", self.run_ / "dumps2" / "reactive")
        self.assertEqual((c, r["structure"]), (0, {}))

    def test_a_later_ui_packet_must_answer_each_lost_visual(self):
        self.split(EDIT.replace("### Item_Edit\n", "### Item_Edit\nkind=screen\n"))
        self.split(EDIT_AFTER.replace("### Item_Edit\n", "### Item_Edit\nkind=screen\n"))
        (self.run_ / "units.json").write_text(json.dumps({"units": ["Item_Edit"]}))
        (self.run_ / "changed.json").write_text(json.dumps({"everyUnit": False, "units": ["Item_Edit"], "uiTouched": ["Item_Edit"]}))
        c, r, err = tool(self.root, "build-packets", "--run-dir", self.run_, "--units", self.run_ / "units.json",
                         "--reactive-dumps", self.run_ / "dumps2" / "reactive", "--role", "ui", "--changed", self.run_ / "changed.json",
                         "--module", "M", "--traditional", "T", "--skill-dir", SKILL_DIR)
        self.assertEqual(c, 0, err)
        pk = json.loads(Path(r["packets"][0]).read_text(encoding="utf-8"))
        items = [e["id"] for g in pk["errorGroups"] for e in g["errors"]]
        self.assertIn("lost:Item_Edit:text:Import Data", items)
        p, q = self.root / "pk.json", self.root / "ret.json"
        p.write_text(json.dumps(pk))
        q.write_text(json.dumps({"role": "ui-best-practices", "auditedUnits": ["Item_Edit"], "findings": []}))
        self.assertEqual(tool(self.root, "check-analyst", "--packet", p, "--return", q)[0], 2)
        fix = {"unit": "Item_Edit", "group": pk["errorGroups"][0]["id"], "severity": "best-practice", "ruleCite": "ui-widgets.md",
               "closesErrors": items, "kind": "parity", "traditionalEvidence": "Traditional: Icon upload + Import Data", "proposedEdit": {"description": "restore"}}
        q.write_text(json.dumps({"role": "ui-best-practices", "auditedUnits": ["Item_Edit"], "findings": [fix]}))
        c, out, _ = tool(self.root, "check-analyst", "--packet", p, "--return", q)
        self.assertEqual(c, 0, out)


if __name__ == "__main__":
    unittest.main()
