"""The run's style-only block (SKILL.md § 5, "CSS the run adds"; reference/model-api-mechanics.md, "Edits the published build does not
show"): a new block with no widgets, whose StyleSheet holds one pass's CSS, placed in the layout block(s) the screens use.

A stylesheet that is new in a publish is a new file, and a new file is always served; an edit to a theme or screen stylesheet that
already exists has been seen to stay unserved over several publishes. So each pass that adds CSS creates its own block
(T2RStyles, T2RStyles2, ...), never edits an earlier one, and no pass depends on the environment rewriting a file.

build() writes the lambda; parse() recognises exactly that text, character for character (it rebuilds the lambda from what it read
and compares), so the merge gate can treat it as CSS only: the only free text in it is the CSS, which the gate checks like any
theme CSS (t2r_tools.css_danger). The block and layout names are identifiers; nothing else in the lambda varies."""
import re

BLOCK_NAME = re.compile(r"T2RStyles(?:[2-9]|[1-9][0-9]{1,2})?")
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,99}")
DESCRIPTION = ("Style-only block added by the Traditional to Reactive run: its stylesheet holds CSS that restores the Traditional look, "
               "in a new file of its own so a publish always serves it. It renders nothing. Placed in the layout blocks the screens use.")
INSTANCE_TYPE = "OutSystems.Model.UI.Mobile.Widgets.IMobileBlockInstanceWidget"


def _lit(s):
    """A regular C# string literal holding `s` exactly (the same escapes as t2r_tools._cs_lit)."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t") + '"'


_UNESC = {"\\\\": "\\", '\\"': '"', "\\r": "\r", "\\n": "\n", "\\t": "\t"}


def _unlit(body):
    """The text of a literal _lit wrote (without its quotes), or None when it holds an escape _lit never writes."""
    out, i = [], 0
    while i < len(body):
        if body[i] == "\\":
            pair = body[i:i + 2]
            if pair not in _UNESC:
                return None
            out.append(_UNESC[pair]); i += 2
        else:
            out.append(body[i]); i += 1
    return "".join(out)


def build(block, layouts, css, flow="Common"):
    """The lambda that creates the style-only block `block` in `flow` (it throws when the block exists, so a second apply adds
    nothing), sets its StyleSheet to `css` and places one instance of it in each layout block of `layouts` ([(flow, name), ...])."""
    if not BLOCK_NAME.fullmatch(block or ""):
        raise ValueError(f"the block name must be T2RStyles, T2RStyles2, ... T2RStyles999: {block!r}")
    if not IDENT.fullmatch(flow or ""):
        raise ValueError(f"not a flow name: {flow!r}")
    if not layouts:
        raise ValueError("name at least one layout block (Flow\\Block) the screens use")
    for lf, ln in layouts:
        if not (IDENT.fullmatch(lf or "") and IDENT.fullmatch(ln or "")):
            raise ValueError(f"not a layout block: {lf!r}\\{ln!r}")
    if not (css or "").strip():
        raise ValueError("the CSS is empty")
    css = css.rstrip("\n") + "\n"
    lines = ["eSpace => {",
             f" var flow = eSpace.MobileFlows.Named({_lit(flow)});",
             f" if (flow.Nodes.OfType<IMobileBlock>().Any(b => b.Name == {_lit(block)})) {{ throw new Exception({_lit('T2R-READ: style block ' + block + ' already exists')}); }}",
             f" var blk = flow.CreateBlock({_lit(block)});",
             f" blk.Description = {_lit(DESCRIPTION)};",
             " foreach (var w in blk.Widgets.ToList()) { w.Delete(); }",
             f" blk.StyleSheet = {_lit(css)};"]
    for i, (lf, ln) in enumerate(layouts):
        lines += [f" var lay{i} = eSpace.MobileFlows.Named({_lit(lf)}).Nodes.OfType<IMobileBlock>().Single(b => b.Name == {_lit(ln)});",
                  f" var inst{i} = lay{i}.CreateWidget<{INSTANCE_TYPE}>();",
                  f" inst{i}.SourceBlock = blk;"]
    lines.append("}")
    return "\n".join(lines) + "\n"


_L = r'"((?:[^"\\\n]|\\.)*)"'
_HEAD = re.compile(r"eSpace => \{\n var flow = eSpace\.MobileFlows\.Named\(" + _L + r"\);\n.*? var blk = flow\.CreateBlock\(" + _L + r"\);\n"
                   r".*?\n blk\.StyleSheet = " + _L + r";\n", re.S)
_LAYOUT = re.compile(r" var lay(\d+) = eSpace\.MobileFlows\.Named\(" + _L + r"\)\.Nodes\.OfType<IMobileBlock>\(\)\.Single\(b => b\.Name == "
                     + _L + r"\);\n")


def parse(code):
    """{"block", "flow", "layouts", "css"} when `code` is exactly a lambda build() writes (trailing blanks aside), else None."""
    if not isinstance(code, str) or len(code) > 200_000:
        return None
    code = code.rstrip(" \t\n") + "\n"   # trailing blanks (a printed copy ends in one more newline) carry nothing
    m = _HEAD.match(code)
    if not m:
        return None
    flow, block, css = (_unlit(g) for g in m.groups())
    layouts = [(_unlit(a), _unlit(b)) for _, a, b in _LAYOUT.findall(code[m.end():])]
    if None in (flow, block, css) or not layouts or any(None in p for p in layouts):
        return None
    try:
        again = build(block, layouts, css, flow)
    except ValueError:
        return None
    return {"block": block, "flow": flow, "layouts": layouts, "css": css} if again == code else None
