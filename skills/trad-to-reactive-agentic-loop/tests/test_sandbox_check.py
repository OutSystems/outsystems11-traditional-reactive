"""scripts/sandbox_check.py: the C# subset Service Studio's restricted code sandbox accepts, and the inliner that turns single-expression
helpers into code it accepts. The rejected snippets are the ones the sandbox refused in a run (restrictionErrors); every generator
template of the skill must pass once its helpers are inlined. No Service Studio is involved."""
import re
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import sandbox_check as sc  # noqa: E402
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
import t2r_layout  # noqa: E402,F401  (tests/t2r_layout.py: scripts start from their compiled files)


def rules(code):
    return sorted({r.split(" (")[0] for _, _, r in sc.violations(code)})


class Rules(unittest.TestCase):
    def test_what_the_sandbox_refused_is_reported(self):
        cases = {
            ' Func<OutSystems.Model.Types.ITypeSignature, string> ty = x => x == null ? "?" : x.ToString();': ["Func<...> variables", "lambda expressions"],
            " for (int i = 0; i < nodes.Count; i++) { id[nodes[i]] = i; }": ["for loops"],
            " while (par != null && !(par is IMobileBlock)) { par = par.Parent; }": ["while loops"],
            " do { k++; } while (k < 3);": ["do loops"],
            ' try { o.Add("x"); } catch (Exception e) { }': ["catch", "try"],
            ' var t = Tuple.Create("Id", 1);': ["static method calls are not allowed unless whitelisted"],
            ' o.Add("X" + fp(nodes));': ["method calls must be on member access expressions"],
            ' string Helper(int a) { return ""; }': ["local function declarations are not allowed"],
            " var an = new { A = 1 };": ["anonymous object creation is not allowed"],
            " var arr = new int[3];": ["array creation with size specifiers is not allowed"],
            " var k = nameof(o);": ["method calls must be on member access expressions"],
            " var e = Enumerable.Empty<int>();": ["static method calls are not allowed unless whitelisted"],
            " var i = w.GetType().GetInterfaces();": ["GetInterfaces is not allowed"],
        }
        for body, want in cases.items():
            got = rules("eSpace => {\n" + body + "\n}")
            for w in want:
                self.assertTrue(any(g.startswith(w) for g in got), f"{body!r}: {w!r} not in {got}")

    def test_what_the_sandbox_allows_is_not_reported(self):
        code = r'''eSpace => {
 var o = new List<string>();
 foreach (var s in eSpace.MobileFlows.SelectMany(f => f.Nodes).OfType<IMobileScreen>()) { if (s.Name == "x") { break; } o.Add(s.Name + " => " + string.Join(",", s.InputParameters.Select(p => p.Name))); }
 var d = new Dictionary<string, int>(); var q = new Queue<int>(); var arr = new[] { 1, 2 }; var names = new string[] { "a" };
 var jobs = new List<(int, List<string>)>(); jobs.Add((o.Count, o.ToList()));
 foreach (var jb in jobs.AsEnumerable().Reverse().ToList()) { o.InsertRange(jb.Item1, jb.Item2); }
 var kind = o.Count switch { 0 => "none", _ => "some" };
 var m = Math.Max(1, 2); var e = string.IsNullOrEmpty("a"); var pad = "".PadLeft(4);
 var w = (IMobileScreen)null; var x = eSpace.Name.Split((char)40)[0]; int id; d.TryGetValue("a", out id);
 // for (int i = 0; ; ) in a comment, and "while (true)" in a string, are not code
 o.Add("for (int i = 0; i < 3; i++) { } try { } Func<int, int> f = y => y;");
 throw new Exception("PROBE:" + string.Join("\n", o) + $"{o.Count}");
}'''
        self.assertEqual(sc.violations(code), [])

    def test_lambdas_the_host_accepted_pass(self):
        # shapes of lambdas the restricted sandbox ran in a real run (hand-ported dumps and narrow)
        code = r'''eSpace => {
 var o = new List<string>();
 foreach (var w in eSpace.MobileFlows.SelectMany(f => f.Nodes.OfType<IMobileBlock>()).SelectMany(b => b.GetAllDescendantsOfType<OutSystems.Model.UI.Mobile.Widgets.IMobileWidget>()).ToList()) {
  int d = 0; var par = w.Parent;
  foreach (var lvl in new[] { 1, 2, 3, 4, 5 }) { if (par == null || par is IMobileBlock) { break; } if (par is OutSystems.Model.UI.Mobile.Widgets.IMobileWidget) { d++; } par = par.Parent; }
  o.Add("".PadLeft(2 + d * 2) + w.GetType().Name);
 }
 var lite = eSpace.GetOrCreateAnonymousStructure(new[] { new Tuple<string, OutSystems.Model.Types.ITypeSignature>("Id", null) });
 throw new Exception(string.Join("\n", o));
}'''
        self.assertEqual(sc.violations(code), [])


class Inliner(unittest.TestCase):
    def test_helpers_are_expanded_and_their_declarations_dropped(self):
        code = '''eSpace => {
 Func<OutSystems.Model.Expressions.IExpression, string> ex = x => x == null ? "null" : x.Text;
 Func<IEnumerable<OutSystems.Model.IArgument>, string> ar = xs => string.Join(";", xs.Select(a => a.Parameter.Name + "=" + ex(a.Value)));
 foreach (var n in eSpace.ServerActions) { o.Add(ar(n.Arguments) + ex(n.Condition)); }
}'''
        out = sc.inline_expression_helpers(code)
        self.assertEqual(sc.violations(out), [])
        self.assertNotIn("Func<", out)
        self.assertIn('((n.Condition) == null ? "null" : (n.Condition).Text)', out)
        self.assertIn("(n.Arguments).Select(", out)

    def test_each_definition_holds_until_the_next_one_of_the_same_name(self):
        code = '''eSpace => {
 Func<int, string> ex = x => "first";
 o.Add(ex(1));
 Func<int, string> ex = x => "second";
 o.Add(ex(2));
}'''
        out = sc.inline_expression_helpers(code)
        self.assertLess(out.index('"first"'), out.index('"second"'))
        self.assertEqual(out.count('"first"'), 1)
        self.assertEqual(out.count('"second"'), 1)

    def test_a_helper_lambda_parameter_cannot_clash_with_the_call_site(self):
        code = '''eSpace => {
 Func<IEnumerable<OutSystems.Model.IArgument>, string> ar = xs => string.Join(";", xs.Select(a => a.Name));
 foreach (var a in eSpace.ServerActions) { o.Add(ar(a.InputParameters)); }
}'''
        out = sc.inline_expression_helpers(code)
        m = re.search(r"\(a\.InputParameters\)\.Select\((\w+) => (\w+)\.Name\)", out)
        self.assertIsNotNone(m, out)
        self.assertNotEqual(m.group(1), "a")
        self.assertEqual(m.group(1), m.group(2))

    def test_block_bodied_and_recursive_helpers_are_left_for_the_check(self):
        code = '''eSpace => {
 Func<int, int> f = x => { return x; };
 Func<int, int> g = null;
 g = x => g(x);
 o.Add(f(1) + g(2));
}'''
        out = sc.inline_expression_helpers(code)
        self.assertEqual(out, code)
        self.assertTrue(sc.violations(out))


class Templates(unittest.TestCase):
    """Every C# template of the scripts passes once its helpers are inlined (placeholders filled with plain values)."""
    def templates(self):
        found = {}
        for f in ("t2r_extra.py", "t2r_tools.py", "t2r_checks.py"):
            text = (SCRIPTS / f).read_text(encoding="utf-8")
            for m in re.finditer(r"^([A-Z_]+) = r?(\"\"\"|''')(.*?)\2", text, re.S | re.M):
                body = m.group(3)
                if "eSpace" in body and ("eSpace =>" in body or "foreach" in body) and "{{" not in body:
                    found[f"{f}:{m.group(1)}"] = body
        for t in ("uidump-reactive.cs", "uidump-traditional.cs"):
            found[t] = (SCRIPTS.parent / "reference" / "templates" / t).read_text(encoding="utf-8")
        return found

    def test_every_template_passes(self):
        found = self.templates()
        self.assertGreater(len(found), 8)
        for name, body in found.items():
            code = re.sub(r"@@[A-Z_:]+@@", '"x"', body)
            if not code.lstrip().startswith("eSpace =>"):
                code = "eSpace => {\n" + code + "\n}"
            v = sc.violations(sc.inline_expression_helpers(code))
            self.assertEqual(v, [], f"{name}: {v[:5]}")


if __name__ == "__main__":
    unittest.main()
