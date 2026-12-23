"""Tests for served-check: the CSS / JavaScript the last applies set is looked for in the module's served resources.

Run from the skill folder:  python -m unittest discover -s tests
A throw-away http.server on 127.0.0.1 serves a synthetic module folder; no real app is contacted.
"""
import functools, http.server, json, os, threading, unittest
from unittest import mock
from pathlib import Path

from test_run_rules import Project, tool
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
import t2r_layout  # noqa: E402,F401  (tests/t2r_layout.py: scripts start from their compiled files)

MVC = "define('M.MainFlow.Home.mvc$controller.OnReady.JavaScript1JS', [], function () {\n" \
      "return function ($parameters) {\n    var fix = function () { document.body.classList.add('desktop'); };\n    fix();\n};\n});\n"
CSS = ".feedback-message-wrapper .feedback-message {\n  top: 20px;\n  animation: slide-in 0.3s;\n}\n"


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class ServedCheck(Project):
    def setUp(self):
        super().setUp()
        self.www = self.root / "www"
        (self.www / "M" / "scripts").mkdir(parents=True)
        (self.www / "M" / "css").mkdir()
        (self.www / "M" / "moduleservices").mkdir()
        (self.www / "M" / "scripts" / "M.MainFlow.Home.mvc.js").write_text(MVC)
        (self.www / "M" / "css" / "M.Theme.css").write_text(CSS)
        (self.www / "M" / "moduleservices" / "moduleinfo").write_text(json.dumps({"manifest": {"urlVersions": {
            "/M/scripts/M.MainFlow.Home.mvc.js": "?v1", "/M/css/M.Theme.css": "?v2", "/Other/scripts/Other.js": "?v3"}}}))
        h = functools.partial(_Quiet, directory=str(self.www))
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/M/"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def check(self, *args):
        return tool(self.root, "served-check", "--url", self.url, "--run-dir", self.run_, *args)

    def expect(self, items):
        f = self.root / "expect.json"
        f.write_text(json.dumps(items))
        return f

    def test_every_expected_string_served_passes_whatever_the_whitespace(self):
        c, r, err = self.check("--expect", self.expect([".feedback-message-wrapper .feedback-message{top:20px;", "var fix = function () {"]))
        self.assertEqual(c, 0, err)
        self.assertEqual((r["resources"], r["fetched"], r["missing"]), (2, 2, []))   # the other module's script is not fetched
        self.assertTrue(r["found"][1]["in"].endswith("M.MainFlow.Home.mvc.js?v1"))

    def test_a_string_the_build_lacks_is_reported_missing(self):
        c, r, _ = self.check("--expect", self.expect(["document.body.classList.add('tablet')", "top: 20px"]))
        self.assertEqual(c, 1)
        self.assertEqual([m["expect"] for m in r["missing"]], ["document.body.classList.add('tablet')"])
        self.assertIn("do not merge the same edit again", r["next"])

    def test_the_literals_of_the_applies_are_the_expected_strings(self):
        (self.run_ / "applies").mkdir()
        code = ('eSpace => { var css = ".feedback-message-wrapper .feedback-message {\\n  top: 20px;\\n}"; theme.StyleSheet = s + css; '
                'node.JavaScript = "var fix = function () { document.body.classList.add(\'phone\'); };"; var n = "Home"; }')
        (self.run_ / "applies" / "3.json").write_text(json.dumps({"code": code}))
        c, r, err = self.check("--applies", "3")
        self.assertEqual(c, 1, err)
        self.assertEqual(len(r["found"]), 1)
        self.assertEqual(r["found"][0]["from"], "apply 3")
        self.assertIn("phone", r["missing"][0]["expect"])   # the JavaScript node edit never reached the build

    def test_without_moduleinfo_the_page_tags_are_read(self):
        (self.www / "M" / "moduleservices" / "moduleinfo").unlink()
        (self.www / "M" / "index.html").write_text('<link href="css/M.Theme.css?x" rel="stylesheet"><script src="https://cdn.example/x.js"></script>')
        c, r, err = self.check("--expect", self.expect(["animation: slide-in 0.3s"]))
        self.assertEqual((c, r["resources"]), (0, 1), err)

    def test_a_host_the_user_did_not_give_is_refused(self):
        self.url = "http://not-allowed.invalid/M/"
        c, r, _ = self.check("--expect", self.expect(["x" * 20]))
        self.assertEqual(c, 2)
        self.assertIn("refusing host not-allowed.invalid", r["error"])


if __name__ == "__main__":
    unittest.main()
