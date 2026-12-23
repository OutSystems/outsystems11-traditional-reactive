#!/usr/bin/env python3
"""The C# subset Service Studio's restricted code sandbox accepts (MCP contract 6 and later), checked before a lambda is sent.

The sidecar validates every applyModelApiCode lambda statement by statement and rejects the whole call on the first construct
outside its subset (`restrictionErrors: (line,col) error: <rule>`), so a generator that emits one costs the manager a round trip and
a hand port. `violations(code)` names each construct it finds; code_ref.write refuses to save a generated lambda that has one, so a
generator that drifts fails in the tests, not in a run. Code that passes also runs on older Service Studio releases.

Rules (servicestudio-mcp-oml skill, reference/lambda-contract.md, "The sidecar's check"):
- no `for`, `while` or `do` loop (foreach only), no `try`/`catch`, `using`, `lock` or `goto`;
- no `Func<...>` / `Action<...>` variable and no lambda except as a method-call argument (a switch-expression arm is not a lambda);
- no local function, and no call that is not on a member access (`f(x)` on a local, `nameof(...)`);
- no static call outside the allow-list (`string.Join`, `string.IsNullOrEmpty`, `Math.Max`; Model API statics such as
  `ExpressionDefinition.Parse` pass);
- no anonymous object (`new { ... }`), no sized array (`new int[3]`), no Type member but Name / FullName.

A text check, not a parser: strings, chars and comments are blanked first (interpolation holes included), so what it reports is
code, and it errs on the side of reporting.
"""
import re
import sys
from pathlib import Path

KEYWORDS = {"if", "foreach", "for", "while", "switch", "catch", "return", "new", "typeof", "sizeof", "default", "throw", "using",
            "lock", "checked", "unchecked", "when", "in", "is", "as", "await", "base", "this", "else", "case", "do", "fixed", "stackalloc"}
STATIC_TYPES = {"string", "String", "Math", "Tuple", "Enumerable", "Guid", "int", "long", "double", "decimal", "bool", "object",
                "Object", "Convert", "DateTime", "TimeSpan", "Regex", "Array", "char", "Char", "Int32", "Int64", "StringComparer",
                "Environment", "File", "Path", "Directory", "Activator", "Type", "Console", "BitConverter", "Encoding", "Uri"}
STATIC_ALLOWED = {("string", "Join"), ("String", "Join"), ("string", "IsNullOrEmpty"), ("String", "IsNullOrEmpty"), ("Math", "Max")}
TYPE_MEMBERS = re.compile(r"\.(GetInterfaces|GetProperties|GetProperty|GetMethods|GetMethod|GetFields|GetField|GetMembers|"
                          r"GetMember|InvokeMember|GetCustomAttributes|CreateGlobalKey)\b")


def blank(code):
    """`code` with the text of strings, chars and comments replaced by spaces (same length, newlines kept)."""
    out, i, n = list(code), 0, len(code)

    def wipe(a, b):
        for k in range(a, b):
            if out[k] not in "\r\n":
                out[k] = " "
    while i < n:
        c = code[i]
        if code.startswith("//", i):
            j = code.find("\n", i)
            j = n if j < 0 else j
            wipe(i, j)
            i = j
        elif code.startswith("/*", i):
            j = code.find("*/", i + 2)
            j = n if j < 0 else j + 2
            wipe(i, j)
            i = j
        elif c == '"' or (c in "@$" and i + 1 < n and code[i + 1] in '"@$'):
            j = i
            verbatim = False
            while j < n and code[j] in "@$":
                verbatim = verbatim or code[j] == "@"
                j += 1
            if j >= n or code[j] != '"':
                i += 1
                continue
            j += 1
            while j < n:
                if verbatim and code[j] == '"' and j + 1 < n and code[j + 1] == '"':
                    j += 2
                elif not verbatim and code[j] == "\\":
                    j += 2
                elif code[j] == '"':
                    j += 1
                    break
                else:
                    j += 1
            wipe(i, j)
            out[i] = '"'
            out[j - 1] = '"'
            i = j
        elif c == "'":
            j = i + 1
            while j < n and code[j] != "'":
                j += 2 if code[j] == "\\" else 1
            wipe(i, min(j + 1, n))
            i = j + 1
        else:
            i += 1
    return "".join(out)


def _pos(code, i):
    line = code.count("\n", 0, i) + 1
    return line, i - (code.rfind("\n", 0, i) + 1) + 1


def _lambda_ok(s, arrow):
    """True when the lambda whose `=>` is at `arrow` is a method-call argument, or the `=>` is a switch-expression arm."""
    j = arrow - 1
    while j >= 0 and s[j].isspace():
        j -= 1
    if j >= 0 and s[j] == ")":            # (a, b) =>
        depth = 0
        while j >= 0:
            if s[j] == ")":
                depth += 1
            elif s[j] == "(":
                depth -= 1
                if depth == 0:
                    break
            j -= 1
        j -= 1
    else:                                  # x =>
        while j >= 0 and (s[j].isalnum() or s[j] == "_"):
            j -= 1
    if not s[:j + 1].strip():
        return True                        # the outer `eSpace => { ... }` the host wraps
    # the innermost open bracket around the lambda's start
    depth = {")": 0, "]": 0, "}": 0}
    k = j
    while k >= 0:
        ch = s[k]
        if ch in ")]}":
            depth[ch] += 1
        elif ch in "([{":
            close = {"(": ")", "[": "]", "{": "}"}[ch]
            if depth[close]:
                depth[close] -= 1
            else:
                before = s[:k].rstrip()
                if ch == "(":
                    m = re.search(r"([A-Za-z_]\w*)\s*(?:<[^<>()]*(?:<[^<>()]*>[^<>()]*)*>)?\s*$", before)
                    return bool(m) and m.group(1) not in KEYWORDS
                if ch == "{":
                    return re.search(r"\bswitch\s*$", before) is not None
                return False
        elif ch == ";":
            return False
        k -= 1
    return False


def violations(code):
    """[(line, col, rule)] for every construct the restricted sandbox rejects (empty when `code` passes)."""
    s = blank(code)
    found = []

    def add(i, rule):
        found.append((*_pos(code, i), rule))
    for m in re.finditer(r"\b(for|while)\s*\(", s):
        prev = s[:m.start()].rstrip()
        if m.group(1) == "while" and prev.endswith("}") and re.search(r"\bdo\s*\{", s[:m.start()]):
            continue   # the tail of a do loop is reported at its `do`
        add(m.start(), f"{m.group(1)} loops are not allowed")
    for m in re.finditer(r"\bdo\s*\{", s):
        add(m.start(), "do loops are not allowed")
    for m in re.finditer(r"\b(try)\s*\{|\b(catch)\b|\b(using)\s*\(|\b(lock)\s*\(|\b(goto)\b", s):
        add(m.start(), f"{next(g for g in m.groups() if g)} is not allowed")
    for m in re.finditer(r"\b(Func|Action|Predicate)\s*<", s):
        add(m.start(), f"{m.group(1)}<...> variables are not allowed (a lambda only as a method-call argument)")
    for m in re.finditer(r"=>", s):
        if not _lambda_ok(s, m.start()):
            add(m.start(), "lambda expressions are only allowed as arguments to method calls")
    for m in re.finditer(r"(?<![\w.])([A-Za-z_]\w*)\s*(?:<[^<>();]*(?:<[^<>();]*>[^<>();]*)*>)?\s*\(", s):
        name = m.group(1)
        if name in KEYWORDS:
            continue
        before = s[:m.start()].rstrip()
        if re.search(r"\bnew\s*$", before):
            continue   # a constructor
        if _is_decl(before, s, m):
            add(m.start(), "local function declarations are not allowed")
        else:
            add(m.start(), f"method calls must be on member access expressions ({name}(...))")
    for m in re.finditer(r"(?<![\w.])([A-Za-z_]\w*)\s*\.\s*([A-Za-z_]\w*)\s*(?:<[^<>()]*>)?\s*\(", s):
        t, meth = m.group(1), m.group(2)
        if t in STATIC_TYPES and (t, meth) not in STATIC_ALLOWED:
            add(m.start(), f"static method calls are not allowed unless whitelisted ({t}.{meth})")
    for m in re.finditer(r"\bnew\s*\{", s):
        add(m.start(), "anonymous object creation is not allowed")
    for m in re.finditer(r"\bnew\s+[A-Za-z_][\w.<>, ]*\[\s*[^\]\s,]", s):
        add(m.start(), "array creation with size specifiers is not allowed")
    for m in TYPE_MEMBERS.finditer(s):
        add(m.start(), f"{m.group(1)} is not allowed")
    return sorted(set(found))


def _is_decl(before, s, m):
    """True when `name(` at m starts a local function declaration: a type right before the name, and a body after the parameters."""
    if not re.search(r"(?:^|[;{}]\s*)(?:static\s+)?[A-Za-z_][\w.]*(?:<[^;(){}]*>)?(?:\[\])?\??\s*$", before):
        return False
    depth, k = 0, m.end() - 1
    while k < len(s):
        if s[k] == "(":
            depth += 1
        elif s[k] == ")":
            depth -= 1
            if depth == 0:
                break
        k += 1
    rest = s[k + 1:].lstrip()
    return rest.startswith("{") or rest.startswith("=>")


def _close(s, i, open_, close):
    """The index of the bracket that closes the one at s[i] (s is blanked text), or -1."""
    depth = 0
    for k in range(i, len(s)):
        if s[k] == open_:
            depth += 1
        elif s[k] == close:
            depth -= 1
            if depth == 0:
                return k
    return -1


def _split_args(s, a, b):
    """The top-level comma-separated spans of s[a:b] (s is blanked text)."""
    spans, depth, start = [], 0, a
    for k in range(a, b):
        ch = s[k]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            spans.append((start, k))
            start = k + 1
    if s[start:b].strip() or spans:
        spans.append((start, b))
    return spans


_FUNC = re.compile(r"(?<![\w.])Func\s*<")
_counter = [0]


def _expr_helper(code, s, m):
    """(start, end, name, params, expr) of the single-expression Func declaration whose `Func<` is at m, or None (a block body, a
    `= null` declaration, anything else)."""
    gt = m.end() - 1
    depth = 0
    for k in range(gt, len(s)):
        if s[k] == "<":
            depth += 1
        elif s[k] == ">":
            depth -= 1
            if depth == 0:
                gt = k
                break
    d = re.compile(r"\s+([A-Za-z_]\w*)\s*=\s*(?:([A-Za-z_]\w*)|\(([^()]*)\))\s*=>\s*").match(s, gt + 1)
    if not d or s[d.end():d.end() + 1] == "{":
        return None
    params = [p.strip().split()[-1] for p in (d.group(3).split(",") if d.group(3) is not None else [d.group(2)]) if p.strip()]
    depth, k = 0, d.end()
    while k < len(s):
        ch = s[k]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == ";" and depth == 0:
            break
        k += 1
    return m.start(), k + 1, d.group(1), params, code[d.end():k].strip()


def _freshen(expr):
    """`expr` with the parameters of its own lambdas renamed to unique names, so pasting it beside other code clashes with nothing."""
    s = blank(expr)
    names = set(re.findall(r"(?<![\w.])([A-Za-z_]\w*)\s*=>", s))
    for grp in re.findall(r"\(([^()]*)\)\s*=>", s):
        names.update(p.strip().split()[-1] for p in grp.split(",") if p.strip())
    for nm in sorted(names, key=len, reverse=True):
        _counter[0] += 1
        new = f"{nm}_l{_counter[0]}"
        s, out, last = blank(expr), [], 0
        for t in re.finditer(rf"(?<![\w.]){re.escape(nm)}(?!\w)", s):
            out.append(expr[last:t.start()] + new)
            last = t.end()
        expr = "".join(out) + expr[last:]
    return expr


def inline_expression_helpers(code):
    """Expand every single-expression helper (`Func<A, R> f = x => <expr>;`) at its call sites and drop its declaration: the
    restricted sandbox allows neither the delegate variable nor a call that is not on a member access. Each declaration applies from
    where it stands to the next declaration of the same name (helpers are processed from the last one back). Block-bodied helpers
    and recursive ones (`= null;` then assigned) are left as they are; violations() still reports them."""
    while True:
        s = blank(code)
        decls = [d for d in (_expr_helper(code, s, m) for m in _FUNC.finditer(s)) if d]
        if not decls:
            return code
        start, end, name, params, expr = decls[-1]
        head, tail = code[:start], code[end:]
        while True:
            ts = blank(tail)
            calls = list(re.finditer(rf"(?<![\w.]){re.escape(name)}\s*\(", ts))
            if not calls:
                break
            c = calls[-1]
            op = c.end() - 1
            cl = _close(ts, op, "(", ")")
            args = [tail[a:b].strip() for a, b in _split_args(ts, op + 1, cl)]
            body = _freshen(expr)
            bs = blank(body)
            pieces, last = [], 0
            for t in re.finditer(r"(?<![\w.])([A-Za-z_]\w*)(?!\w)", bs):
                if t.group(1) in params:
                    i = params.index(t.group(1))
                    pieces.append(body[last:t.start()] + "(" + (args[i] if i < len(args) else "") + ")")
                    last = t.end()
            body = "".join(pieces) + body[last:]
            tail = tail[:c.start()] + "(" + body + ")" + tail[cl + 1:]
        code = head + tail


def describe(code):
    return "; ".join(f"line {l} col {c}: {r}" for l, c, r in violations(code))


if __name__ == "__main__":
    text = Path(sys.argv[1]).read_text(encoding="utf-8") if len(sys.argv) > 1 else sys.stdin.read()
    v = violations(text)
    for l, c, r in v:
        print(f"{l}:{c}: {r}")
    sys.exit(1 if v else 0)
