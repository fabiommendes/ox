"""Tests for ox/grammars/python-template.lark.

The grammar is loaded directly with lark; nothing here imports ox. Postlexing
uses lark.indenter.PythonIndenter, which matches the tokens the grammar
declares (_NEWLINE, _INDENT, _DEDENT and the bracket terminals).

The stdlib parser is the oracle: every positive snippet must be accepted by
ast.parse and every negative
snippet must be rejected by both ast.parse and the grammar. Snippets that the
grammar gets wrong on purpose are listed in OVER_ACCEPTED and LIMITATIONS, so
a change in behavior shows up as a test failure.
"""

import ast
import logging
import re
from pathlib import Path
from textwrap import dedent

import pytest
from lark import Lark, Token, Tree
from lark import logger as lark_logger
from lark.exceptions import LarkError
from lark.indenter import PythonIndenter

GRAMMAR_PATH = Path(__file__).parent.parent / "ox" / "grammars" / "python-template.lark"


def build_parser(**kwargs) -> Lark:
    return Lark(
        GRAMMAR_PATH.read_text(),
        parser="lalr",
        postlex=PythonIndenter(),
        **kwargs,
    )


PARSER = build_parser()


def source_of(snippet: str) -> str:
    """Dedent a snippet and make sure it ends with a newline."""
    src = dedent(snippet).lstrip("\n")
    return src if src.endswith("\n") else src + "\n"


def parse(snippet: str) -> Tree:
    return PARSER.parse(source_of(snippet))


def grammar_accepts(snippet: str) -> bool:
    try:
        parse(snippet)
    except LarkError:
        return False
    return True


def ast_accepts(snippet: str) -> bool:
    try:
        ast.parse(source_of(snippet))
    except SyntaxError, ValueError:
        return False
    return True


LEAVES = {"name", "int", "float", "complex", "hex", "bin", "oct", "placeholder"}


def sexp(node) -> str:
    """Compact rendering: `(rule child ...)`; names and numbers show as text."""
    if node is None:
        return "None"
    if isinstance(node, Token):
        return str(node)
    if node.data in LEAVES and len(node.children) == 1:
        return str(node.children[0])
    return "(" + " ".join([str(node.data)] + [sexp(c) for c in node.children]) + ")"


def expr(snippet: str) -> str:
    """Rendering of the expression in a one-line expression statement."""
    tree = parse(snippet)
    assert tree.data == "expr_stmt", tree
    (child,) = tree.children
    return sexp(child)


def stmt(snippet: str) -> str:
    return sexp(parse(snippet))


def cases(table: dict[str, list]) -> list:
    """Flatten {construct: [snippet]} into params."""
    params = []
    for construct, items in table.items():
        for i, item in enumerate(items):
            params.append(pytest.param(item, id=f"{construct}-{i}"))
    return params


# Snippets that are valid Python. Multiline snippets use real indentation.
POSITIVE = {
    "numbers": [
        "0",
        "00",
        "1",
        "1_000",
        "0x_ff",
        "0XFF",
        "0o17",
        "0b1_0",
        "0B11",
        "1.5",
        ".5",
        "1.",
        "1e10",
        "1E-3",
        "1_0.0_1e1_0",
        "3j",
        "1.5J",
        "1_0j",
        "1e5j",
        "0.0",
        "0e0",
    ],
    "strings": [
        "'a'",
        '"a"',
        "''",
        '""',
        '"""a"""',
        "'''a\nb'''",
        'r"\\d"',
        'b"x"',
        "rb'x'",
        'Rb"x"',
        'bR"x"',
        'u"x"',
        'f"{x}"',
        'f"{x!r:>{w}}"',
        'rf"{x}\\d"',
        'Fr"{x}"',
        '"a" "b"',
        '"a" f"b"',
        "'it\\'s'",
        '"a\\\\"',
        '"\\""',
        "'''it's'''",
        '"""a "quoted" b"""',
        "f\"{d['k']}\"",
        "f'''{x[\"k\"]}'''",
        '"é"',
        'x = ("a"\n     "b")',
        't"{x}"',
        'tr"{x}"',
        'rt"{x}"',
    ],
    "atoms": [
        "None",
        "True",
        "False",
        "...",
        "x",
        "_",
        "é = 1",
        "变量 = 1",
        "__x__",
        "x.y.z",
        "x().y[0](1)",
        "(1)",
        "((1))",
        "[]",
        "{}",
        "()",
    ],
    "tuples": [
        "()",
        "(1,)",
        "(1, 2)",
        "(1, 2,)",
        "((1,),)",
        "x = 1,",
        "x = 1, 2",
        "x = (1,)",
        "(*a, b)",
        "(*a,)",
        "a, b = c",
        "a, = c",
        "(a, b), c = d",
        "*a, b = c",
        "a, *b = c",
        "[a, b] = c",
        "x = *a, b",
    ],
    "displays": [
        "[1,]",
        "[*a, 1]",
        "[1, *a, *b]",
        "{1}",
        "{1,}",
        "{*a, 1}",
        "{1: 2}",
        "{1: 2,}",
        "{1: 2, **a}",
        "{**a}",
        "{**a, **b, 'k': 1}",
        "{a: b, c: d}",
        "[x := 1, 2]",
        "{x := 1}",
    ],
    "comprehensions": [
        "[x for x in y]",
        "[x for x in y if a if b]",
        "[x for x in y for z in w if a]",
        "{x for x in y}",
        "{k: v for k, v in z}",
        "{k: v for k in y if k}",
        "(x for x in y)",
        "[x for x, in y]",
        "[x for *a, b in y]",
        "[(x, y) for x in a for y in b]",
        "[lambda: x for x in y]",
        "[x if a else b for x in y]",
        "[x for x in a or b]",
        "[x for x in (a if b else c)]",
        "[x for x in a if x in b]",
        "[x for x in a in b]",
        "[y for x in data if (y := f(x))]",
        "[y := f(x) for x in data]",
        "{**x} | {}",
        "[x for x in a if not b]",
        "sum(x for x in y)",
        "f(x for x in y)",
        "f((x for x in y), 1)",
    ],
    "operators": [
        "a + b - c * d / e // f % g @ h",
        "a << b >> c",
        "a & b | c ^ d",
        "~a",
        "-a",
        "+a",
        "- - a",
        "a - -b",
        "a --b",
        "a+-b",
        "a /b",
        "a<<b",
        "a<b",
        "a<-b",
        "a ** b ** -c",
        "-a ** b",
        "a[-1]",
        "x = -1",
        "x =+ 1",
        "a ++ b",
        "a if b else c",
        "not a",
        "not not a",
        "a and b or c",
        "a or b and not c",
        "a and not b",
        "a == b",
        "a != b",
        "a <= b",
        "a >= b",
        "a < b > c",
        "(a)(b)",
    ],
    "comparisons": [
        "a in b",
        "a not in b",
        "a is b",
        "a is not b",
        "a < b > c == d != e <= f >= g",
        "a if b in c else d",
        "not a in b",
        "x = a in b",
        "for x in a in b: pass",
        "[x for x in a if x in b]",
        "a not in b not in c",
        "a is  not  b",
        "a is not(b)",
        "a is (not b)",
        "a not in b is c",
    ],
    "inplace": [
        "x += 1",
        "x -= 1",
        "x *= 1",
        "x /= 1",
        "x //= 1",
        "x %= 1",
        "x **= 1",
        "x >>= 1",
        "x <<= 1",
        "x &= 1",
        "x ^= 1",
        "x |= 1",
        "x @= 1",
        "x.y += 1",
        "x[0] += 1",
        "x*=2",
        "x **=2",
        "x += y, z",
        "x += *a, b",
        "def f():\n    x += yield",
    ],
    "matmul": ["a @ b", "a @= b", "a @ b @ c", "a @ -b", "x = a @ b"],
    "assignment": [
        "x = y",
        "x = y = z",
        "x = y = z = 1",
        "x.a = 1",
        "x[0] = 1",
        "x[1:2] = 1",
        "def f():\n    x = yield",
        "def f():\n    x = yield y",
        "x = lambda: 1",
        "x = a if b else c",
        "x = not a",
        "x = a, b = c",
    ],
    "annotated_assignment": [
        "x: int",
        "x: int = 1",
        "x.y: int",
        "x[0]: int = 1",
        "(x): int = 1",
        "x: 'str' = 'a'",
        "x: list[int] = []",
        "x: int = *a, b",
        "def f():\n    x: int = yield",
        "x: lambda: 1",
        "x: a if b else c = 1",
    ],
    "simple_statements": [
        "pass",
        "pass; pass",
        "x = 1;",
        "x = 1; y = 2",
        "while 1: break",
        "while 1: continue",
        "del a",
        "del a, b",
        "del (a, b)",
        "del [a, b]",
        "del a.b, c[0]",
        "del a,",
        "assert x",
        "assert x, 'm'",
        "raise",
        "raise A",
        "raise A from B",
        "raise A(1) from None",
        "global a, b",
        "nonlocal a, b",
        "x = 1 + \\\n    2",
        "x = (1 +\n     2)",
        "x = [\n    1,\n    2,\n]",
        "# comment\nx = 1",
        "\n\nx = 1",
        "x = 1  # comment",
        "x = 1\n\n\ny = 2",
        "x = 1\r\ny = 2\r\n",
        "assert (x, 'm')",
        "",
        "# only a comment",
        "\n\n",
    ],
    "return_yield": [
        "def f():\n    return",
        "def f():\n    return x",
        "def f():\n    return x, y",
        "def f():\n    return *a, b",
        "def f():\n    return x,",
        "def f():\n    yield",
        "def f():\n    yield x",
        "def f():\n    yield x, y",
        "def f():\n    yield from x",
        "def f():\n    x = (yield)",
        "def f():\n    f((yield))",
        "def f():\n    yield *a, b",
        "def f():\n    (yield)",
        "def f():\n    x = yield from y",
    ],
    "imports": [
        "import a",
        "import a.b.c as d, e",
        "from a import b",
        "from . import b",
        "from .. import b",
        "from ... import b",
        "from .... import b",
        "from .a import b as c, d",
        "from a import (b, c,)",
        "from a import (b)",
        "from a import *",
        "from a.b import (c as d)",
        "from . a import b",
        "import a as b, c as d",
        "from a import (\n    b,\n    c,\n)",
    ],
    "if_while_for": [
        "if x: pass",
        "if x:\n    pass",
        "if x:\n    pass\nelse:\n    pass",
        "if x:\n    pass\nelif y:\n    pass\nelif z:\n    pass\nelse:\n    pass",
        "if x: pass\nelse: pass",
        "while x: pass",
        "while x:\n    pass\nelse:\n    pass",
        "for x in y: pass",
        "for x, y in z: pass",
        "for (x, y) in z: pass",
        "for x in y, z: pass",
        "for x in *a, b: pass",
        "for x.a in y: pass",
        "for x in y:\n    pass\nelse:\n    pass",
        "for x[0] in y: pass",
        "for *a, b in c: pass",
        "if x:\n    if y:\n        pass\n    else:\n        pass\nz = 1",
        "if x:\n    a = 1\n    b = 2\nc = 3",
        "if x: a = 1; b = 2",
        "if x:\n    y\n# comment at column 0\n    z",
        "if x:  # trailing comment\n    y",
        "if x:\n    y\n\n\n    z",
        "while True:\n    if x:\n        break\n    else:\n        continue",
    ],
    "try_except": [
        "try:\n    pass\nexcept:\n    pass",
        "try:\n    pass\nexcept A:\n    pass",
        "try:\n    pass\nexcept A as e:\n    pass",
        "try:\n    pass\nexcept (A, B) as e:\n    pass",
        "try:\n    pass\nfinally:\n    pass",
        "try:\n    pass\nexcept A:\n    pass\nexcept B:\n    pass\nelse:\n    pass\nfinally:\n    pass",
        "try: pass\nexcept A: pass",
        "try:\n    pass\nexcept A, B:\n    pass",
        "try:\n    pass\nexcept A, B,:\n    pass",
        "try:\n    pass\nexcept A, B:\n    pass\nexcept C:\n    pass",
    ],
    "except_star": [
        "try:\n    pass\nexcept* A:\n    pass",
        "try:\n    pass\nexcept *A as e:\n    pass",
        "try:\n    pass\nexcept* (A, B) as e:\n    pass",
        "try:\n    pass\nexcept* A:\n    pass\nexcept* B:\n    pass\nelse:\n    pass\nfinally:\n    pass",
        "try:\n    pass\nexcept* A, B:\n    pass",
    ],
    "with": [
        "with a: pass",
        "with a as b: pass",
        "with a as b, c as d: pass",
        "with a, b: pass",
        "with a as (b, c): pass",
        "with a as b.c: pass",
        "with a as b[0]: pass",
        "with (a): pass",
        "with (a) as b: pass",
        "with (a, b): pass",
        "with (a, b) as c: pass",
        "with (a as b): pass",
        "with (a as b, c as d): pass",
        "with (a as b, c as d,): pass",
        "with (a, b as c): pass",
        "with (a as b, c): pass",
        "with (open(a) as f, open(b) as g):\n    pass",
        "with (\n    a as b,\n    c as d,\n):\n    pass",
        "with (a if b else c) as d: pass",
        "with (a.b) as c: pass",
        "with (a)(b) as c: pass",
        "with (a).b as c: pass",
        "with a:\n    pass",
    ],
    "async": [
        "async def f(): pass",
        "async def f():\n    await x",
        "async def f():\n    async for x in y:\n        pass",
        "async def f():\n    async for x in y:\n        pass\n    else:\n        pass",
        "async def f():\n    async with a as b, c:\n        pass",
        "async def f():\n    return [x async for x in y]",
        "async def f():\n    return [x for x in y async for z in w]",
        "async def f():\n    return {x: y async for x, y in z}",
        "async def f():\n    return (x async for x in y)",
        "async def f():\n    return {x async for x in y}",
        "async def f():\n    return [await x for x in y]",
        "async def f():\n    return f(x async for x in y)",
        "async def f():\n    await x.y(z)[0]",
        "async def f():\n    return await a ** b",
        "async def f():\n    return -await a",
        "async def f():\n    x = await a + await b",
        "@d\nasync def f(): pass",
        "async def f(): pass\nasync def g(): pass",
        "class A:\n    async def f(self): pass",
        "async def f():\n    async with (a as b, c as d):\n        pass",
    ],
    "star_expressions": [
        "a[*b]",
        "a[*b, c]",
        "a[1, *b]",
        "a[1:2, *b]",
        "[*a, *b]",
        "{*a, *b}",
        "print(*a, *b)",
        "f(**a, **b)",
        "f(*a, b, *c, d=1, **e)",
        "f(*a or b)",
        "f(**a or b)",
        "a, *b = c",
        "for a, *b in c: pass",
        "x = *a,",
        "a[*b] = 1",
        "a[*b,] = 1",
        "*a, = b",
    ],
    "calls": [
        "f()",
        "f(a)",
        "f(a,)",
        "f(a, b)",
        "f(a=1)",
        "f(a, b=1)",
        "f(a, *b, c=1, **d)",
        "f(a=1, *b)",
        "f(**a, b=1)",
        "f(a := 1)",
        "f(x=(y := 1))",
        "f(a)(b)(c)",
        "f(a)[0].b(c)",
        "f(lambda: 1, 2)",
        "f(a if b else c)",
        "f(a for a in b)",
        "f(not a)",
        "f(a, not b)",
        "f(*a)",
        "f(**a)",
        "f(*a, *b)",
        "f(\n    a,\n    b,\n)",
        "f(a = 1)",
        "f(a)(b)",
    ],
    "subscripts": [
        "a[1]",
        "a[1:2]",
        "a[:]",
        "a[::]",
        "a[1:2:3]",
        "a[::2]",
        "a[:, 1]",
        "a[1,]",
        "a[1:2, ::3]",
        "a[...]",
        "a[1][2]",
        "a[b:c, d:e]",
        "a[:-1]",
        "a[x := 1]",
        "a[1:2:]",
        "a[:2]",
        "a[1:]",
        "a[b if c else d]",
        "a[lambda: 1]",
        "a[b:c if d else e]",
        "a[1, 2]",
        "a[1, 2,]",
        "a[()]",
        "a[(1, 2)]",
    ],
    "functions": [
        "def f(): pass",
        "def f(): return 1",
        "def f():\n    pass",
        "def f(a): pass",
        "def f(a, b): pass",
        "def f(a=1): pass",
        "def f(a, b=1): pass",
        "def f(a: int): pass",
        "def f(a: int = 1): pass",
        "def f() -> int: pass",
        "def f(a) -> 'A': pass",
        "def f(*args): pass",
        "def f(**kw): pass",
        "def f(*args, **kw): pass",
        "def f(a, *args, b, **kw): pass",
        "def f(a,): pass",
        "def f(*args,): pass",
        "def f(**kw,): pass",
        "def f(a, b=1, *args, c, d=2, **kw): pass",
        "def f(a: int = 1, /, *args: int, k: str = 'x', **kw: Any) -> None: pass",
        "def f(*args: *Ts): pass",
        "def f(a, b) -> a if b else c: pass",
        "def f(\n    a,\n    b,\n): pass",
        "def match(case, type, _): pass",
        "def f():\n    def g():\n        pass\n    return g",
        "def f(): x = 1; return x",
        "def f(): pass\n\n\ndef g(): pass",
        "def f(): pass\nx = 1",
    ],
    "positional_only": [
        "def f(a, /): pass",
        "def f(a, /, b): pass",
        "def f(a, b=1, /, c=2): pass",
        "def f(a, /, b, *, c): pass",
        "def f(a, /,): pass",
        "def f(a, /, *args): pass",
        "def f(a, /, **kw): pass",
        "def f(a=1, /, b=2): pass",
        "def f(a: int, /, b: int): pass",
        "def f(a, b, /, c, d, *, e, f): pass",
        "lambda a, /: a",
        "lambda a, /, b: a",
    ],
    "keyword_only": [
        "def f(*, a): pass",
        "def f(*, a=1, b): pass",
        "def f(a, *, b): pass",
        "def f(*, a, **kw): pass",
        "def f(*, a,): pass",
        "def f(*, a: int = 1): pass",
        "def f(a, *args, b=1): pass",
        "lambda *, k: 0",
        "lambda x, *, k=1: 0",
    ],
    "lambda": [
        "lambda: 0",
        "lambda x: x",
        "lambda x, y=1: x",
        "lambda *a, **k: 0",
        "lambda x,: 0",
        "lambda: lambda: 0",
        "lambda x: x if x else 0",
        "lambda x: (yield)",
        "x = lambda a, b: a + b",
        "lambda *a: a",
        "lambda **k: k",
        "lambda a, *b, c, **d: 0",
        "(lambda: 1)()",
        "lambda: (x := 1)",
        "f(lambda x: x, y)",
        "lambda: not a",
        "[lambda: 1, lambda: 2]",
    ],
    "class": [
        "class A: pass",
        "class A(): pass",
        "class A(B): pass",
        "class A(B, metaclass=M): pass",
        "class A(*bases, **kw): pass",
        "class A:\n    x = 1\n    def f(self): pass",
        "class A(B, C): pass",
        "class A:\n    pass\n\n\nclass B: pass",
        "class match: pass",
        "class A(B[int]): pass",
        "class A(f(x)): pass",
    ],
    "decorators": [
        "@a\ndef f(): pass",
        "@a.b.c\ndef f(): pass",
        "@a(1)\ndef f(): pass",
        "@a[0]\ndef f(): pass",
        "@a if b else c\ndef f(): pass",
        "@lambda f: f\ndef f(): pass",
        "@(a, b)[0]\ndef f(): pass",
        "@a.b(c).d\ndef f(): pass",
        "@x := f\ndef g(): pass",
        "@(x := f)\ndef g(): pass",
        "@a\n@b\ndef f(): pass",
        "@a\nclass C: pass",
        "@a\nasync def f(): pass",
        "@a\n\n# comment\ndef f(): pass",
        "@a  # comment\ndef f(): pass",
        "@a or b\ndef f(): pass",
        "@a + b\ndef f(): pass",
        "@(yield)\ndef f(): pass",
        "@a\n@b(1)\nclass C(D):\n    pass",
    ],
    "type_params": [
        "def f[T](x: T) -> T: pass",
        "class C[T]: pass",
        "class C[T: int](B, metaclass=M): pass",
        "async def f[T](): pass",
        "def f[*Ts, **P](*args: *Ts, **kw: P.kwargs): pass",
        "def f[T, U: int, V: (int, str)](): pass",
        "def f[T,](): pass",
        "class C[T](B): pass",
        "class C[T, *Ts, **P]: pass",
        "def f[\n    T,\n    U,\n](): pass",
        "@d\ndef f[T](): pass",
        "def f[T = int](): pass",
        "class C[T: int = str]: pass",
        "def f[*Ts = *tuple[int]](): pass",
        "def f[**P = [int]](): pass",
        "class C[T = int, U = str]: pass",
    ],
    "type_alias": [
        "type X = int",
        "type X[T] = list[T]",
        "type X[T: int, *Ts, **P] = int",
        "type X[T: (int, str)] = int",
        "type X = int | str",
        "type X = 'forward'",
        "type X = lambda: 1",
        "type X = a if b else c",
        "type X[T,] = int",
        "type X[T = int] = list[T]",
        "type X[*Ts = *tuple[int]] = int",
        "type X[**P = [int]] = int",
        "type X[T: int = str] = int",
        "if x:\n    type X = int",
        "class C:\n    type X = int",
        "def f():\n    type X = int",
    ],
    "soft_keywords_as_names": [
        "match = 1",
        "case = 1",
        "type = 1",
        "_ = 1",
        "match(x)",
        "match[0] = 1",
        "match.group(1)",
        "case(1)",
        "case[0]",
        "type(x)",
        "type[int]",
        "type.x = 1",
        "print(match, case, type, _)",
        "def match(case, type, _): pass",
        "class type: pass",
        "match: int = 1",
        "match: int",
        "import match",
        "from match import case",
        "x.match",
        "x.case",
        "x.type = 1",
        "match - 1",
        "match * 2",
        "match, case = 1, 2",
        "lambda match: match",
        "[match for match in case]",
        "match == 1",
        "match if case else type",
        "match = case = type = 1",
        "x = match(case)",
        "match += 1",
        "type += 1",
        "case -= 1",
        "match()",
        "match\ncase\ntype",
        "match -x",
        "match *x",
        "match not in y",
        "match is None",
        "match and case",
        "match or type",
        "type, match = 1, 2",
        "type: int = 1",
        "type = type(x)",
        "def f(type=None, match=0, case=1): pass",
        "for match in case: pass",
        "with match as case: pass",
        "del match, case, type",
        "global match",
        "x = match  # comment:",
        "x = {match: case}",
        "x = {1: match}",
        "match[x]: int = 1",
        "type.x: int",
        "matches = 1",
        "matcher(x)",
        "types = 1",
        "match = f(\n    1,\n)",
        "case = f(\n    1,\n)",
        "match = [\n    1,\n]",
        "match, case = (\n    1, 2)",
        "casey = 1",
        "if match: pass",
        "x = notx",
        "isa = 1",
        "inb = 1",
        "iffy = 1",
        "forx = 1",
        "lambdas = 1",
        "asyncio.run(x)",
        "awaiting = 1",
        "None_ = 1",
        "Truex = 1",
        "yields = 1",
        "elsewhere = 1",
        "orb = andb or ora",
        "asx = 1",
        "delta = 1",
        "passed = 1",
        "print(type)\nprint(match)",
        "x = [\n    match,\n    case,\n    type,\n]",
        "match = {\n    1: 2,\n}",
        "type_ = 1",
        "type .x",
        "type = 1",
        "case = {\n    'a':\n    1}",
        "type *= 2",
    ],
    "match": [
        "match x:\n    case 1:\n        pass",
        "match x:\n    case 1: pass\n    case 2: pass",
        "match x:\n    case 1 | 2:\n        pass",
        "match x:\n    case [a, b, *rest]:\n        pass",
        "match x:\n    case (a, b):\n        pass",
        "match x:\n    case {'k': v, **rest}:\n        pass",
        "match x:\n    case Point(x=0, y=0):\n        pass",
        "match x:\n    case Point(1, 2):\n        pass",
        "match x:\n    case Point(1, y=2,):\n        pass",
        "match x:\n    case a.b:\n        pass",
        "match x:\n    case a.b.c(1):\n        pass",
        "match x:\n    case -1:\n        pass",
        "match x:\n    case 1 + 2j:\n        pass",
        "match x:\n    case -1 - 2j:\n        pass",
        "match x:\n    case 'a':\n        pass",
        "match x:\n    case 'a' 'b':\n        pass",
        "match x:\n    case None | True | False:\n        pass",
        "match x:\n    case _:\n        pass",
        "match x:\n    case [_, _]:\n        pass",
        "match x:\n    case [*_]:\n        pass",
        "match x:\n    case y if y > 0:\n        pass",
        "match (a,\n       b):\n    case 1:\n        pass",
        "match x:\n    case (1,\n          2):\n        pass",
        "match {\n    1: 2}:\n    case {1: 2}:\n        pass",
        "match x:\n    case (\n        1,\n        2,\n    ):\n        pass",
        "match x:\n    case {\n        'k': v,\n    }:\n        pass",
        "match x:\n    case Point(x=1,\n          y=2):\n        pass",
        "match x:\n    case [  # comment\n        1,\n    ]:\n        pass",
        "match x:\n    case (1 | 2) as n:\n        pass",
        "match x:\n    case [1, 2] as pair:\n        pass",
        "match x:\n    case a, b:\n        pass",
        "match x:\n    case *a, b:\n        pass",
        "match x:\n    case a,:\n        pass",
        "match x:\n    case []:\n        pass",
        "match x:\n    case ():\n        pass",
        "match x:\n    case {}:\n        pass",
        "match x:\n    case ((a)):\n        pass",
        "match x:\n    case str() | int():\n        pass",
        "match x:\n    case {1: _, 'a': [y]}:\n        pass",
        "match x:\n    case {a.b: 1}:\n        pass",
        "match x:\n    case {'a': 1,}:\n        pass",
        "match x:\n    case {**rest}:\n        pass",
        "match x:\n    case 1.5 | 0x1f | 0b1 | 0o7:\n        pass",
        "match a, b:\n    case 1, 2:\n        pass",
        "match (a, b):\n    case 1:\n        pass",
        "match [a, b]:\n    case 1:\n        pass",
        "match -x:\n    case 1:\n        pass",
        "match *a, b:\n    case 1:\n        pass",
        "match x := f():\n    case 1:\n        pass",
        "match f(x):\n    case 1:\n        pass",
        "match(x):\n    case 1:\n        pass",
        "match x:  # comment\n    case 1:  # comment\n        pass",
        "match x:\n    # comment\n    case 1:\n        pass\n\n    case 2:\n        pass",
        "def f(x):\n    match x:\n        case 1:\n            return 1\n        case _:\n            return 2",
        "match x:\n    case 1:\n        match y:\n            case 2:\n                pass",
        "match x:\n    case 1:\n        case = 2\n        match = 3",
        "match x:\n    case a if (b := a):\n        pass",
        "match {1: 2}:\n    case {1: 2}:\n        pass",
        "match x:\n    case a.b | c.d:\n        pass",
        "match x:\n    case [a, [b, c]]:\n        pass",
        "match x:\n    case Point(x=[a, b]):\n        pass",
        "match x:\n    case 1 if x:\n        pass",
        "match x:\n    case a.b(c=d):\n        pass",
        "match x.y:\n    case 1:\n        pass",
        "match x:\n    case (a | b) | c:\n        pass",
        "match x:\n    case [1, 2, *_,]:\n        pass",
        "match x:\n    case None:\n        pass\n    case _: pass",
        "match x:\n    case -1.5 | 3j:\n        pass",
        "match x:\n    case {'a': 1, **rest,}:\n        pass",
        "match x:\n    case b'x':\n        pass",
    ],
    "unicode_and_misc": [
        "é = 1",
        "x = 'é'",
        "ñandú = 1",
        "x = 1 if 2 else 3",
        "print('hello')",
        "x = a.b.c(d)[e].f",
    ],
}

# Snippets that must be rejected by both Python and the grammar.
NEGATIVE = {
    "numbers": [
        "01",
        "1__0",
        "1_",
        "0x",
        "0b2",
        "0o8",
        "1e",
        "0_7",
        "1.2.3",
        "1.real",
        "0b",
        "0o",
        "1e+",
        "1 2",
        "1j2",
    ],
    "strings": [
        '"abc',
        "'abc\"",
        '"""abc',
        '"a\nb"',
        'ur"x"',
        'bf"x"',
        'fb"x"',
        '"a" b',
        "'a''",
        '"\\"',
        "'''abc''",
        "rr'x'",
        'bb"x"',
        'uf"x"',
    ],
    "reserved_words": [
        "class = 1",
        "x = if",
        "def if(): pass",
        "import = 1",
        "x = None.None.1",
        "for = 1",
        "def f(class): pass",
        "lambda if: 1",
        "x class = 1",
        "return = 1",
        "x = (def)",
        "import import",
        "from import import x",
        "del = 1",
        "x = lambda",
        "x = not",
        "while = 1",
        "True = ",
        "pass = 1",
        "yield = 1",
        "await = 1",
        "async = 1",
        "nonlocal = 1",
        "print(class)",
        "x = [with for with in y]",
    ],
    "soft_keywords": [
        "case 1: pass",
        "match x: pass",
        "match:\n    case 1: pass",
        "match x:\n    pass",
        "match x:\n    case:\n        pass",
        "match x:\n    case 1 | :\n        pass",
        "match x:\n    case 1:\n    pass",
        "type X",
        "type X =",
        "type X[] = int",
        "type = ",
        "type X[T] int",
        "match x:\n    x = 1",
        "match x\n    case 1: pass",
        "match x:\ncase 1: pass",
        "match x:\n    case 1,, 2:\n        pass",
        "match x:\n    case {**rest, 'a': 1}:\n        pass",
        "match x:\n    case Point(x=1, 2):\n        pass",
        "match x:\n    case 1 + 2:\n        pass",
        "match x:\n    case [*a b]:\n        pass",
        "match x:\n    case a b:\n        pass",
        "match x:\n    case (a as):\n        pass",
        "match x:\n    case 1 as:\n        pass",
        "match x:\n    case *a:\n        pass",
        "match x:\n    case {*a}:\n        pass",
        "match x:\n    case 1 if:\n        pass",
        "match x:\n    case a := 1:\n        pass",
        "match x:\n    case -a:\n        pass",
        "match x:\n    case f(x)(y):\n        pass",
        "match x:\n    case 1 2:\n        pass",
        "match x:\n    case a.:\n        pass",
        "match x:\n    case a..b:\n        pass",
        "match x:\n    case lambda: 1:\n        pass",
        "match x:\n    case x.y.:\n        pass",
        "match x:\n    case {1}:\n        pass",
        "match x:\n    case {'a'}:\n        pass",
        "match x:\n    case Point(,):\n        pass",
        "match x:\n    case [,]:\n        pass",
        "match x:\n    case (,):\n        pass",
        "match x:\n    case x if y if z:\n        pass",
    ],
    "walrus": [
        "x := 1",
        "(a.b := 1)",
        "f(a=b := 1)",
        "[x for x in y if z := 1]",
        "x = y := 1",
        "assert x := 1",
        "{a := 1: 2}",
        "def f(x := 1): pass",
        "(a[0] := 1)",
        "((a, b) := 1)",
        "(1 := 2)",
        "lambda x := 1: x",
        "print(x := )",
        "(x := )",
        "(:= 1)",
        "x[a:=1:2]",
    ],
    "parameters": [
        "def f(/): pass",
        "def f(a, /, /): pass",
        "def f(*): pass",
        "def f(*, **kw): pass",
        "def f(**kw, a): pass",
        "def f(*a, *b): pass",
        "def f(**kw, **kw2): pass",
        "def f(*, a, *, b): pass",
        "def f(a b): pass",
        "def f(,): pass",
        "def f(1): pass",
        "def f(a, /, *, /): pass",
        "def f(**kw, /): pass",
        "def f(a, *, /): pass",
        "def f(*args, /): pass",
        "def f(a=): pass",
        "def f(a:): pass",
        "def f(a: int =): pass",
        "def f(a.b): pass",
        "def f((a, b)): pass",
        "def f(*, a, **kw, b): pass",
        "def f(a, , b): pass",
        "def f(a,, b): pass",
        "def f(**): pass",
        "def f(*,): pass",
        "def f(a)): pass",
        "def f(a: int: int): pass",
        "def f(a=1=2): pass",
        "def f(a) -> : pass",
        "def f(a) -> int -> int: pass",
        "def f(*, /, a): pass",
        "def (a): pass",
        "def f: pass",
        "def f(a)",
        "def f(a):",
        "lambda x: int: 0",
        "lambda (x): 0",
        "lambda *: 0",
        "lambda x: = 1",
        "lambda **kw, a: 0",
        "lambda a=: 0",
        "lambda a, *: 0",
        "lambda /: 0",
        "lambda x:",
        "lambda x y: 0",
        "lambda x, , y: 0",
        "lambda 1: 0",
    ],
    "calls": [
        "print(*)",
        "f(**)",
        "f(* a b)",
        "f(a b)",
        "f(,)",
        "f(a,,b)",
        "f(a=)",
        "f(=1)",
        "f(a=1=2)",
        "f(a.b=2)",
        "f(",
        "f(a",
        "f(a))",
        "f(x for x in y, 1)",
        "f(1, x for x in y)",
        "f(x for x in y,)",
        "f(a for)",
        "f(for a in b)",
        "f(**a, **)",
        "f(*a, **)",
        "f(a if b)",
        "f(a else b)",
        "f(not)",
        "f(lambda)",
        "f(a b=1)",
        "f(a, b c)",
        "f(a := )",
        "f(a=b c)",
        "f(yield)",
        "f(*)",
        "f(**a b)",
    ],
    "displays": [
        "[*]",
        "{**}",
        "{*a: 1}",
        "{**a for a in b}",
        "[1 2]",
        "{1 2}",
        "{1: 2 3}",
        "{1:}",
        "{:1}",
        "{1: 2, 3}",
        "{1, 2: 3}",
        "[1,,2]",
        "(1,,2)",
        "{,}",
        "(,)",
        "[,]",
        "{1: 2, **}",
        "{**a: 1}",
        "{*a, **b}",
        "[*a for a in b]",
        "{1: *a}",
        "{1:2, *a}",
        "(1 2)",
        "[",
        "{",
        "(",
        "]",
        "}",
        ")",
        "[1",
        "{1",
        "(1",
        "[1)",
        "(1]",
        "{1)",
        "[1}",
        "(*)",
        "(**a)",
        "(*a) b",
    ],
    "comprehensions": [
        "[x for x in y if a else b]",
        "[x for x in a if b else c]",
        "[for x in y]",
        "[x for x]",
        "[x for in y]",
        "[x for x in]",
        "{x: for x in y}",
        "[x for x in y, z]",
        "(x for x in y, z)",
        "[x, y for x in z]",
        "[*x for x in y]",
        "{**x for x in y}",
        "[x for x in y if lambda: 1]",
        "[x for x in lambda: y]",
        "{x: y for x in z, w}",
        "[x for x in y for]",
        "[x async x in y]",
        "[x for x in y if]",
        "[x for x in y else z]",
        "[x for x in y if a if]",
        "{x: y: z for x in w}",
        "{x for x in y: 1}",
        "[x for x in y] for z in w",
        "(x for x in y if a else b)",
        "[x if y for x in z]",
        "[x for x in not]",
        "[x async for x]",
        "[x for x in y async for]",
        "[x, for x in y]",
        "[x for x in y,]",
        "(x for x in y,)",
        "{x for x in y,}",
        "{x: y for x, y in z,}",
    ],
    "operators": [
        "a not b",
        "a is is b",
        "a < < b",
        "a <> b",
        "a not",
        "in b",
        "a in",
        "a is not",
        "x +=",
        "x + = 1",
        "x ** = 1",
        "a ** ** b",
        "a // // b",
        "a ! b",
        "a $ b",
        "a ? b",
        "x = $",
        "a = = b",
        "a ! = b",
        "a and",
        "or b",
        "not",
        "a or or b",
        "a and and b",
        "a +",
        "a ** ",
        "** a",
        "a // ",
        "~",
        "a ~ b",
        "a ~",
        "a -",
        "a if b",
        "a else b",
        "a if else b",
        "a if b else",
        "a if b else c else d",
        "x = a if b else c if",
        "lambda",
        "a b",
        "a  1",
        "1 a",
        "a 'b'",
        "'a' b",
        "a (",
        "a[",
        "a.",
        "a..b",
        "a.1",
        ".a",
        "a . . b",
        "a.b.",
        "a.(b)",
        "print 'x'",
        'print "x"',
        "exec 'x'",
        "a = = b",
        "a == = b",
        "x = = 1",
        "= 1",
        "x = =",
        "x == ",
        "a <",
        "< a",
        "a >",
        "> a",
        "a <=",
        "a >= ",
        "a !=",
        "a ==",
        "!= a",
        "== a",
        "<= a",
        ">= a",
        "a | ",
        "| a",
        "a & ",
        "& a",
        "a ^ ",
        "^ a",
        "a % ",
        "% a",
        "a @ ",
        "@ a",
        "a >> ",
        ">> a",
        "a << ",
        "<< a",
    ],
    "statements": [
        ";",
        "x = 1;;",
        "pass pass",
        "else: pass",
        "elif x: pass",
        "if x pass",
        "if: pass",
        "while: pass",
        "for x in y pass",
        "for in y: pass",
        "for x: pass",
        "if x:",
        "if x:\npass",
        "try: pass",
        "try: pass\nelse: pass",
        "except A: pass",
        "finally: pass",
        "if x: pass\nelse: pass\nelse: pass",
        "while x: pass\nelse: pass\nelse: pass",
        "for x in y: pass\nelse: pass\nelse: pass",
        "if x:\n    pass\n  pass",
        "x = 1\n    y = 2",
        "if x:\n    pass\n  else:\n    pass",
        "class: pass",
        "class A(: pass",
        "class 1: pass",
        "class A[]: pass",
        "class A(B: pass",
        "class A B: pass",
        "class A:",
        "class A",
        "class",
        "del",
        "del a, , b",
        "assert",
        "assert x,",
        "raise from B",
        "raise A from",
        "global",
        "global a,",
        "global 1",
        "nonlocal",
        "nonlocal a,",
        "nonlocal 1",
        "return =",
        "return 1 2",
        "yield from",
        "x = yield from",
        "pass = 1",
        "break 1",
        "continue 1",
        "pass 1",
        "import",
        "from a import",
        "from import a",
        "import a.",
        "from a import (b",
        "from a import *, b",
        "from a import ()",
        "import a as",
        "from a import b,",
        "import a,",
        "import a as b as c",
        "from a import b as",
        "from a import (b,,c)",
        "from a import (*)",
        "from . import",
        "from .. import ()",
        "from a. import b",
        "from a.b. import c",
        "from .a. import b",
        "import .a",
        "import a..b",
        "import a.b.",
        "from a import b c",
        "from a b import c",
        "import 1",
        "import a.1",
        "from a import 1",
        "from 1 import a",
        "from a import b.c",
        "from a.b import c.d",
        "import (a)",
        "import (a, b)",
        "import a, (b)",
        "x = 1 2",
        "x = (1",
        "x = 1)",
        "def",
        "def f",
        "def f(",
        "if",
        "while",
        "for",
        "with",
        "try",
        "try:",
        "class A(",
        "lambda:",
        "x =",
        "= x",
        "x = = x",
        "if x:\n    pass\nelse",
        "if x:\n    pass\nelse:",
        "if x:\n    pass\nelif:\n    pass",
        "try:\n    pass\nfinally",
        "try:\n    pass\nexcept",
        "try:\n    pass\nexcept:",
        "for x in y:\n    pass\nelse",
        "for x in y:\n    pass\nelse:",
        "while x:\n    pass\nelse",
        "@",
        "@a",
        "@\ndef f(): pass",
        "@a def f(): pass",
        "@a\nx = 1",
        "@a\n@b",
        "@a\nimport b",
        "@a\nif x: pass",
        "@a\n\nx = 1",
        "@a\ndef",
        "@a\nclass",
        "@a\nasync x",
        "@a\nasync",
        "@a\nawait x",
        "@a\n@",
    ],
    "try_except": [
        "try: pass\nexcept A, B as e: pass",
        "try: pass\nexcept*: pass",
        "try: pass\nexcept A as e, B: pass",
        "try: pass\nfinally: pass\nexcept: pass",
        "try: pass\nelse: pass\nexcept: pass",
        "try: pass\nexcept A as: pass",
        "try: pass\nexcept A as 1: pass",
        "try: pass\nexcept A as e.f: pass",
        "try: pass\nexcept A as (e, f): pass",
        "try: pass\nexcept A B: pass",
        "try: pass\nexcept (A, B as e: pass",
        "try: pass\nexcept A,: pass\nexcept* B,,: pass",
        "try: pass\nexcept A: pass\nfinally: pass\nelse: pass",
        "try: pass\nexcept A: pass\nelse: pass\nelse: pass",
        "try: pass\nexcept A: pass\nfinally: pass\nfinally: pass",
        "try: pass\nexcept** A: pass",
        "try: pass\nexcept *: pass",
        "try: pass\nexcept* A, B as e: pass",
        "try: pass\nexcept A, B as e,: pass",
        "try: pass\nexcept , A: pass",
        "try: pass\nexcept A, , B: pass",
        "try: pass\nexcept A, B, ,: pass",
    ],
    "with": [
        "with: pass",
        "with a as: pass",
        "with a,: pass",
        "with a as b as c: pass",
        "with a as b,: pass",
        "with (a as): pass",
        "with (as b): pass",
        "with (a as b c): pass",
        "with (a as b,, c): pass",
        "with a as b +: pass",
        "with a b: pass",
        "with a as b c: pass",
        "with (a, b: pass",
        "with a, b as: pass",
        "with (: pass",
        "with ): pass",
        "with (a as b: pass",
        "with a as b",
        "with a as b:",
        "async with: pass",
    ],
    "async": [
        "async x = 1",
        "async: pass",
        "async lambda: 0",
        "async class C: pass",
        "async if x: pass",
        "async while x: pass",
        "async try: pass",
        "async pass",
        "async async def f(): pass",
        "async def: pass",
        "async for x: pass",
        "async with: pass",
        "async def f(): pass\nasync",
        "await",
        "await =",
        "await await",
        "x = await",
        "[x async for in y]",
        "[x async x for x in y]",
        "[async x for x in y]",
        "[x for x in y async]",
        "(async for x in y)",
        "async def f()",
        "async def f():",
        "async def f(,): pass",
        "async return",
        "async yield",
        "async import a",
        "async from a import b",
        "async global a",
        "async del a",
        "async assert x",
        "async raise",
        "async match x:\n    case 1: pass",
        "async @a\ndef f(): pass",
    ],
    "decorators_and_params": [
        "def f(a=1 b): pass",
        "def f(*a, b c): pass",
        "def f(a: int b): pass",
        "def f(a)) -> int: pass",
        "def f[](): pass",
        "def f[T](): pass[",
        "def f[T: ](): pass",
        "def f[*](): pass",
        "def f[**](): pass",
        "def f[T = ](): pass",
        "def f[1](): pass",
        "def f[T U](): pass",
        "def f[T,,](): pass",
        "class C[](): pass",
        "class C[T: ]: pass",
        "class C[*]: pass",
        "class C[**]: pass",
        "class C[T = ]: pass",
        "class C[1]: pass",
        "class C[T U]: pass",
        "class C[T,,]: pass",
        "type X[] = int",
        "type X[T: ] = int",
        "type X[*] = int",
        "type X[**] = int",
        "type X[T = ] = int",
        "type X[1] = int",
        "type X[T U] = int",
        "type X[T,,] = int",
        "type X[T] = ",
        "type X[T]",
        "type X[T] int",
        "type X[T = int",
        "type 1 = int",
        "type X.Y = int",
        "type X, Y = int",
        "type X = int = str",
        "type X: int = int",
    ],
    "slices": [
        "a[]",
        "a[1:2:3:4]",
        "a[1 2]",
        "a[:::]",
        "a[,]",
        "a[1,,2]",
        "a[1:2 3]",
        "a[:",
        "a[1",
        "a[1:",
        "a[**b]",
        "a[*]",
        "a[1:*b]",
        "a[*b:1]",
        "a[1:2:*b]",
        "a[lambda]",
        "a[for]",
        "a[x for]",
        "a[b else c]",
        "a[b if c]",
        "a[b if c else]",
        "a[not]",
        "a[b +]",
        "a[+]",
        "a[b ** ]",
        "a[:b c]",
        "a[:=1]",
        "a[b:=]",
        "a[b := c := d]",
        "a[()",
        "a[(]",
        "a[[]",
        "a[{]",
        "a[1]]",
        "a[[1]",
        "a[b.]",
        "a[.b]",
        "a[b..c]",
        "a[b c]",
        "a[1](",
        "a[1][",
        "a[1].",
        "a[1] b",
        "a[1] 2",
    ],
    "placeholders": [
        "$",
        "$1",
        "$ x",
        "$x$y",
        "a.$",
        "x = $ y",
        "def $(): pass",
        "$x $y",
        "1$x",
        "$x.1",
        "$.x",
        "$$x",
        "$-x",
        "$x$",
        "x$y",
        "$ ",
        "def f($): pass",
        "f($)",
        "f($ x)",
        "class $: pass",
        "import $",
        "from $ import a",
        "from a import $",
        "for $ in x: pass",
        "lambda $: 0",
        "[$ for x in y]",
        "$x = ",
        "= $x",
        "$x +",
        "+ $x $y",
        "del $",
        "global $",
        "$(",
        "$)",
        "$[",
        "$]",
        "${x}",
        "$ {x}",
        "x = ${y}",
        "$x: ",
        "$x:= 1",
        "$x := ",
        "($x :=)",
        "f($x=)",
        "f(=$x)",
        "f($x=$)",
        "a.$x.",
        "a.$x.$",
        "a.$.b",
        "@$\ndef f(): pass",
        "@$ x\ndef f(): pass",
        "@\n$x\ndef f(): pass",
    ],
}

# Snippets with placeholders. The oracle check replaces each `$x` by `x`.
PLACEHOLDERS = {
    "expressions": [
        "$x",
        "$x + 1",
        "$x = 1",
        "f($x)",
        "$f(1)",
        "a.$x",
        "x = $y",
        "$x[$i]",
        "$x.$y.$z",
        "f($k=1)",
        "($x := 1)",
        "{$k: $v}",
        "[$x, $y]",
        "($x, $y)",
        "$x if $y else $z",
        "not $x",
        "-$x",
        "$x ** $y",
        "$x < $y < $z",
        "$x in $y",
        "$x and $y or $z",
        "lambda $x: $x",
        "lambda $x=$y: $x",
        "[$x for $x in $y]",
        "{$x for $x in $y}",
        "{$k: $v for $k, $v in $d}",
        "($x for $x in $y)",
        "f(*$x, **$y)",
        "f($x for $x in $y)",
        "$x.y($z)",
        "$x: int = 1",
        "x: $T = 1",
        "$x += 1",
        "$x, $y = 1, 2",
        "*$x, $y = z",
        "print($x, sep=$y)",
        "$x if $y else $z",
        "a[$x:$y]",
        "a[$x]",
        "a[$x:$y:$z]",
        "{**$x}",
        "[*$x]",
        "f($x)($y)",
        "$x @ $y",
        "await_ = $x",
        "x = $x",
    ],
    "names": [
        "def $f($a, $b=1): pass",
        "class $C($B): pass",
        "import $m",
        "from $m import $n as $o",
        "import $a.$b as $c",
        "from . import $a",
        "from .$a import $b",
        "for $i in $xs: pass",
        "del $x",
        "global $x",
        "nonlocal $x",
        "with $a as $b: pass",
        "try:\n    pass\nexcept $E as $e:\n    pass",
        "@$d\ndef f(): pass",
        "@$d.$e\ndef f(): pass",
        "def f(*$a, **$b): pass",
        "def f($a, /, $b, *, $c): pass",
        "def f($a: $T = $d): pass",
        "def f() -> $T: pass",
        "class C($B, metaclass=$M): pass",
        "def f[$T](): pass",
        "class C[$T]: pass",
        "type $X = int",
        "type X[$T] = list[$T]",
        "type $X[$T] = $T",
        "async def $f(): pass",
        "lambda $a, *$b, $c, **$d: 0",
        "match $x:\n    case $y:\n        pass",
        "match x:\n    case $y:\n        pass",
        "match x:\n    case [$a, *$b]:\n        pass",
        "match x:\n    case {'k': $v, **$rest}:\n        pass",
        "match x:\n    case $a | $b as $c:\n        pass",
        "match x:\n    case P($a, k=$b):\n        pass",
        "for $a, $b in $c: pass",
        "with ($a as $b, $c as $d): pass",
        "async def f():\n    async for $x in $y:\n        pass",
        "async def f():\n    return [$x async for $x in $y]",
    ],
}

# The grammar accepts these on purpose. Python rejects them in its parser, so
# a later stage (the transformer or compile) must. See the grammar header.
OVER_ACCEPTED = [
    # targets are not checked
    "1 = x",
    "f() += 1",
    "for x + 1 in y: pass",
    "del 1",
    "None = 1",
    "1: int",
    "f(): int = 1",
    "del *a",
    "del (a, *b)",
    "with a as 1: pass",
    "with a as f(): pass",
    # parameter and argument order
    "def f(a=1, b): pass",
    "def f(a=1, /, b): pass",
    "def f(a, /, b=1, c): pass",
    "lambda a=1, b: 0",
    "f(a=1, b)",
    "f(**k, *a)",
    "f(**k, a)",
    # except and except* in the same try
    "try:\n    pass\nexcept A:\n    pass\nexcept* B:\n    pass",
    "try:\n    pass\nexcept* A:\n    pass\nexcept B:\n    pass",
    # `as` inside any parenthesized tuple or group
    "x = (a as b, c)",
    "x = (a as b)",
    "with (a as b) as c: pass",
    "f((a as b))",
    # a keyword glued to the end of an operand is split off
    "a inb",
    "a isb",
    "a notin b",
    "a andb",
    "a orb",
    "x = a ifb else c",
    "def f() -> int int: pass",
    "[x for x in y ifz]",
    "[x forx in y]",
]

# Valid Python that the grammar cannot lex. Documented in the grammar header.
LIMITATIONS = [
    'f"{x["a"]}"',
    "f'{x['a']}'",
    'f"{f"{x}"}"',
    'f"{"a" if b else "c"}"',
]


# --- acceptance ----------------------------------------------------------


@pytest.mark.parametrize("src", cases(POSITIVE))
def test_positive_grammar_accepts(src):
    parse(src)


@pytest.mark.parametrize("src", cases(POSITIVE))
def test_positive_ast_oracle_agrees(src):
    ast.parse(source_of(src))


@pytest.mark.parametrize("src", cases(NEGATIVE))
def test_negative_grammar_rejects(src):
    with pytest.raises(LarkError):
        parse(src)


@pytest.mark.parametrize("src", cases(NEGATIVE))
def test_negative_ast_oracle_agrees(src):
    with pytest.raises((SyntaxError, ValueError)):
        ast.parse(source_of(src))


@pytest.mark.parametrize("src", cases(PLACEHOLDERS))
def test_placeholder_snippets_parse(src):
    tree = parse(src)
    assert "placeholder" in {t.data for t in tree.iter_subtrees()}


@pytest.mark.parametrize("src", cases(PLACEHOLDERS))
def test_placeholder_snippets_are_valid_python_once_replaced(src):
    plain = re.sub(r"\$(\w+)", r"\1", src)
    ast.parse(source_of(plain))


@pytest.mark.parametrize("src", OVER_ACCEPTED)
def test_over_accepted(src):
    assert grammar_accepts(src), "grammar got stricter: update OVER_ACCEPTED"
    assert not ast_accepts(src), "Python accepts it: not over-acceptance"


@pytest.mark.parametrize("src", LIMITATIONS)
def test_known_limitations(src):
    assert ast_accepts(src), "Python rejects it: not a limitation"
    assert not grammar_accepts(src), "grammar got better: update the header"


# --- grammar health ------------------------------------------------------


def test_grammar_has_no_shift_reduce_conflicts():
    """Lark resolves these as shift, silently; none are expected."""
    messages = []

    class Collect(logging.Handler):
        def emit(self, record):
            messages.append(record.getMessage())

    handler = Collect()
    old_level = lark_logger.level
    lark_logger.addHandler(handler)
    lark_logger.setLevel(logging.DEBUG)
    try:
        build_parser(debug=True)
    finally:
        lark_logger.removeHandler(handler)
        lark_logger.setLevel(old_level)
    assert [m for m in messages if "conflict" in m.lower()] == []


def test_source_without_trailing_newline_is_rejected_by_grammar_alone():
    # Callers append "\n"; documented in the grammar header.
    with pytest.raises(LarkError):
        PARSER.parse("x = 1")


# --- tree shape ----------------------------------------------------------


@pytest.mark.parametrize(
    "src, expected",
    [
        ("a", "a"),
        ("not a", "(negate a)"),
        ("not not a", "(negate (negate a))"),
        ("a and b", "(and_test a b)"),
        ("a and b and c", "(and_test a b c)"),
        ("a or b", "(or_test a b)"),
        ("a or b or c", "(or_test a b c)"),
        ("a or b and c", "(or_test a (and_test b c))"),
        ("a and b or c", "(or_test (and_test a b) c)"),
        ("not a and b or c", "(or_test (and_test (negate a) b) c)"),
        ("not a or b", "(or_test (negate a) b)"),
        ("a and not b", "(and_test a (negate b))"),
        ("not a == b", "(negate (comparison a (comp_op ==) b))"),
        ("not a in b", "(negate (comparison a (comp_op in) b))"),
        ("a and b == c", "(and_test a (comparison b (comp_op ==) c))"),
        ("a or not b and c", "(or_test a (and_test (negate b) c))"),
    ],
)
def test_logical_operators_shape(src, expected):
    assert expr(src) == expected


@pytest.mark.parametrize(
    "src, expected",
    [
        ("a < b", "(comparison a (comp_op <) b)"),
        ("a < b <= c", "(comparison a (comp_op <) b (comp_op <=) c)"),
        ("a == b != c", "(comparison a (comp_op ==) b (comp_op !=) c)"),
        ("a > b >= c", "(comparison a (comp_op >) b (comp_op >=) c)"),
        ("a in b", "(comparison a (comp_op in) b)"),
        ("a not in b", "(comparison a (comp_op not in) b)"),
        ("a is b", "(comparison a (comp_op is) b)"),
        ("a is not b", "(comparison a (comp_op is not) b)"),
        ("a is   not   b", "(comparison a (comp_op is not) b)"),
        ("a + b in c", "(comparison (opchain a + b) (comp_op in) c)"),
        ("a in b + c", "(comparison a (comp_op in) (opchain b + c))"),
        ("a | b not in c", "(comparison (opchain a | b) (comp_op not in) c)"),
        ("a + b < c * d", "(comparison (opchain a + b) (comp_op <) (opchain c * d))"),
        ("a < b < c < d", "(comparison a (comp_op <) b (comp_op <) c (comp_op <) d)"),
        ("a << b", "(opchain a << b)"),
        ("a <= b", "(comparison a (comp_op <=) b)"),
        ("a < b << c", "(comparison a (comp_op <) (opchain b << c))"),
        ("a not in b not in c", "(comparison a (comp_op not in) b (comp_op not in) c)"),
    ],
)
def test_comparison_shape(src, expected):
    assert expr(src) == expected


@pytest.mark.parametrize(
    "src, expected",
    [
        ("a + b", "(opchain a + b)"),
        ("a + b * c", "(opchain a + b * c)"),
        ("a + b - c", "(opchain a + b - c)"),
        ("a // b % c @ d / e", "(opchain a // b % c @ d / e)"),
        ("a << b >> c", "(opchain a << b >> c)"),
        ("a & b | c ^ d", "(opchain a & b | c ^ d)"),
        ("(a + b) * c", "(opchain (group (opchain a + b)) * c)"),
        ("a - -b", "(opchain a - (unary - b))"),
        ("a + b ** c", "(opchain a + (power b c))"),
        ("a ** b * c", "(opchain (power a b) * c)"),
    ],
)
def test_arithmetic_shape(src, expected):
    assert expr(src) == expected


@pytest.mark.parametrize(
    "src, expected",
    [
        ("-x ** 2", "(unary - (power x 2))"),
        ("2 ** -1", "(power 2 (unary - 1))"),
        ("-x ** -y", "(unary - (power x (unary - y)))"),
        ("a ** b ** c", "(power a (power b c))"),
        ("~-x", "(unary ~ (unary - x))"),
        ("+x", "(unary + x)"),
        ("-x * y", "(opchain (unary - x) * y)"),
        ("x ** -y ** z", "(power x (unary - (power y z)))"),
        ("-(x ** 2)", "(unary - (group (power x 2)))"),
        ("-x.y ** 2", "(unary - (power (getattr x y) 2))"),
        ("-x[0] ** 2", "(unary - (power (getitem x 0) 2))"),
        ("-f(x) ** 2", "(unary - (power (funccall f (args x)) 2))"),
    ],
)
def test_unary_and_power_shape(src, expected):
    assert expr(src) == expected


def test_await_binds_tighter_than_power():
    assert expr("await a ** b") == "(power (await a) b)"
    assert expr("await a.b(c)") == "(await (funccall (getattr a b) (args c)))"
    assert expr("-await a") == "(unary - (await a))"


@pytest.mark.parametrize(
    "src, expected",
    [
        ("a if b else c", "(ternary a b c)"),
        ("a if b else c if d else e", "(ternary a b (ternary c d e))"),
        ("a or b if c else d", "(ternary (or_test a b) c d)"),
        ("a if b or c else d", "(ternary a (or_test b c) d)"),
        ("a if not b else c", "(ternary a (negate b) c)"),
        ("a if b else lambda: c", "(ternary a b (lambda_expr None c))"),
        ("a + b if c else d", "(ternary (opchain a + b) c d)"),
        ("(a if b else c) if d else e", "(ternary (group (ternary a b c)) d e)"),
        ("a if b in c else d", "(ternary a (comparison b (comp_op in) c) d)"),
    ],
)
def test_ternary_shape(src, expected):
    assert expr(src) == expected


@pytest.mark.parametrize(
    "src, expected",
    [
        ("lambda: 0", "(lambda_expr None 0)"),
        ("lambda x: x", "(lambda_expr (lambda_params (lambda_param x None)) x)"),
        (
            "lambda x, y=1: x",
            "(lambda_expr (lambda_params (lambda_param x None) (lambda_param y 1)) x)",
        ),
        ("lambda: lambda: 0", "(lambda_expr None (lambda_expr None 0))"),
        (
            "lambda x: x if x else 0",
            "(lambda_expr (lambda_params (lambda_param x None)) (ternary x x 0))",
        ),
        (
            "lambda x: x or y",
            "(lambda_expr (lambda_params (lambda_param x None)) (or_test x y))",
        ),
        (
            "lambda *a, **k: 0",
            "(lambda_expr (lambda_params (lambda_star a (lambda_kwparams k))) 0)",
        ),
        (
            "lambda x, /, y: 0",
            "(lambda_expr (lambda_params (lambda_param x None) / (lambda_param y None)) 0)",
        ),
        (
            "lambda *, k: 0",
            "(lambda_expr (lambda_params (lambda_star (lambda_param k None))) 0)",
        ),
        ("f(lambda: 1, 2)", "(funccall f (args (lambda_expr None 1) 2))"),
        ("lambda: a, b", "(tuple (lambda_expr None a) b)"),
    ],
)
def test_lambda_shape(src, expected):
    assert expr(src) == expected


@pytest.mark.parametrize(
    "src, expected",
    [
        ("f()", "(funccall f None)"),
        ("f(a)", "(funccall f (args a))"),
        ("f(a, b)", "(funccall f (args a b))"),
        ("f(a,)", "(funccall f (args a))"),
        ("f(a=1)", "(funccall f (args (kwarg a 1)))"),
        (
            "f(a, *b, c=1, **d)",
            "(funccall f (args a (splat b) (kwarg c 1) (dsplat d)))",
        ),
        ("f(*a, *b)", "(funccall f (args (splat a) (splat b)))"),
        ("f(**a, b=1)", "(funccall f (args (dsplat a) (kwarg b 1)))"),
        ("f(a := 1)", "(funccall f (args (walrus a 1)))"),
        ("f(a=b if c else d)", "(funccall f (args (kwarg a (ternary b c d))))"),
        ("f(a if b else c)", "(funccall f (args (ternary a b c)))"),
        ("f(*a or b)", "(funccall f (args (splat (or_test a b))))"),
        (
            "f(x for x in y)",
            "(funccall f (args (generator x (comp None x y))))",
        ),
        ("f(a)(b)", "(funccall (funccall f (args a)) (args b))"),
        ("f(a).b", "(getattr (funccall f (args a)) b)"),
        ("f(a)[0]", "(getitem (funccall f (args a)) 0)"),
        ("f(not a)", "(funccall f (args (negate a)))"),
        ("f(a, lambda: 1)", "(funccall f (args a (lambda_expr None 1)))"),
    ],
)
def test_call_shape(src, expected):
    assert expr(src) == expected


@pytest.mark.parametrize(
    "src, expected",
    [
        ("a[1]", "(getitem a 1)"),
        ("a[1,]", "(getitem a (tuple 1))"),
        ("a[1, 2]", "(getitem a (tuple 1 2))"),
        ("a[1:2]", "(getitem a (slice 1 2 None))"),
        ("a[:]", "(getitem a (slice None None None))"),
        ("a[::]", "(getitem a (slice None None None))"),
        ("a[::2]", "(getitem a (slice None None 2))"),
        ("a[1:2:3]", "(getitem a (slice 1 2 3))"),
        ("a[:, 1]", "(getitem a (tuple (slice None None None) 1))"),
        ("a[*b]", "(getitem a (splat b))"),
        ("a[*b, c]", "(getitem a (tuple (splat b) c))"),
        ("a[x := 1]", "(getitem a (walrus x 1))"),
        ("a.b", "(getattr a b)"),
        ("a.b.c", "(getattr (getattr a b) c)"),
    ],
)
def test_subscript_and_attribute_shape(src, expected):
    assert expr(src) == expected


@pytest.mark.parametrize(
    "src, expected",
    [
        ("()", "(tuple)"),
        ("(a)", "(group a)"),
        ("(a,)", "(tuple a)"),
        ("(a, b)", "(tuple a b)"),
        ("a, b", "(tuple a b)"),
        ("a,", "(tuple a)"),
        ("(a, b,)", "(tuple a b)"),
        ("(*a, b)", "(tuple (star a) b)"),
        ("[]", "(list)"),
        ("[a]", "(list a)"),
        ("[a, *b]", "(list a (star b))"),
        ("{a}", "(set a)"),
        ("{}", "(dict)"),
        ("{a: b, **c}", "(dict (pair a b) (dstar c))"),
        ("[x for x in y]", "(list_comp x (comp None x y))"),
        ("[x for x in y if a if b]", "(list_comp x (comp None x y a b))"),
        ("[x async for x in y]", "(list_comp x (comp async x y))"),
        ("{x for x in y}", "(set_comp x (comp None x y))"),
        ("{k: v for k, v in z}", "(dict_comp k v (comp None (tuple k v) z))"),
        ("(x for x in y)", "(generator x (comp None x y))"),
        ("[x for x in y for z in w]", "(list_comp x (comp None x y) (comp None z w))"),
    ],
)
def test_display_shape(src, expected):
    assert expr(src) == expected


def test_strings_and_numbers_shape():
    assert expr("'a' 'b'") == "(strings (string 'a') (string 'b'))"
    assert expr('"""a"""') == '(strings (string """a"""))'
    assert expr("1") == "1"
    tree = parse("0x1F")
    assert sexp(tree.children[0]) == "0x1F"
    assert tree.children[0].data == "hex"
    assert parse("1_000.5e-3").children[0].data == "float"
    assert parse("1_0j").children[0].data == "complex"
    assert parse("0b1_0").children[0].data == "bin"
    assert parse("0o17").children[0].data == "oct"


def test_constants_shape():
    assert expr("None") == "(none)"
    assert expr("True") == "(true)"
    assert expr("False") == "(false)"
    assert expr("...") == "(ellipsis)"


@pytest.mark.parametrize(
    "src, expected",
    [
        ("x = 1", "(assign x 1)"),
        ("x = y = 1", "(multi_assign x y 1)"),
        ("a, b = c", "(assign (tuple a b) c)"),
        ("x = 1,", "(assign x (tuple 1))"),
        ("*a, b = c", "(assign (tuple (star a) b) c)"),
        ("x += 1", "(inplace x += 1)"),
        ("x **= 2", "(inplace x **= 2)"),
        ("x @= y", "(inplace x @= y)"),
        ("x //= 2", "(inplace x //= 2)"),
        ("x >>= 2", "(inplace x >>= 2)"),
        ("x: int", "(ann_assign x int None)"),
        ("x: int = 1", "(ann_assign x int 1)"),
        ("x.y: int = 1", "(ann_assign (getattr x y) int 1)"),
        ("pass", "(pass_stmt)"),
        ("break", "(break_stmt)"),
        ("continue", "(continue_stmt)"),
        ("del a, b", "(del_stmt (tuple a b))"),
        ("del a", "(del_stmt a)"),
        ("assert x", "(assert_stmt x None)"),
        ("assert x, y", "(assert_stmt x y)"),
        ("raise", "(raise_stmt None None)"),
        ("raise A from B", "(raise_stmt A B)"),
        ("global a, b", "(global_stmt a b)"),
        ("nonlocal a", "(nonlocal_stmt a)"),
        ("return", "(return_stmt None)"),
        ("return a, b", "(return_stmt (tuple a b))"),
        ("yield", "(yield_stmt (yield_expr None))"),
        ("yield from a", "(yield_stmt (yield_from a))"),
        ("x = yield a", "(assign x (yield_expr a))"),
        ("x = (yield)", "(assign x (group (yield_expr None)))"),
        (
            "import a.b as c, d",
            "(import_names (qname_pair (qname a b) c) (qname_pair (qname d) None))",
        ),
        (
            "from . import a",
            "(import_from (mod_name .) (import_items (name_pair a None)))",
        ),
        (
            "from ..a.b import c as d",
            "(import_from (mod_name .. (qname a b)) (import_items (name_pair c d)))",
        ),
        ("from a import *", "(import_from (mod_name None (qname a)) (star_import))"),
        (
            "from a import (b, c,)",
            "(import_from (mod_name None (qname a)) (import_items (name_pair b None) (name_pair c None)))",
        ),
        ("type X = int", "(type_alias X None int)"),
        (
            "type X[T] = list",
            "(type_alias X (type_params (type_var T None None)) list)",
        ),
    ],
)
def test_simple_statement_shape(src, expected):
    got = stmt(src)
    assert got == expected


def test_statements_without_ast_wrapper_are_flat():
    tree = parse("x = 1; y = 2\nz = 3\n")
    assert tree.data == "start"
    assert [c.data for c in tree.children] == ["assign", "assign", "assign"]


@pytest.mark.parametrize(
    "src, expected",
    [
        (
            "if a:\n    b",
            "(if_stmt a (suite (expr_stmt b)) None)",
        ),
        (
            "if a: b\nelif c: d\nelse: e",
            "(if_stmt a (suite (expr_stmt b)) c (suite (expr_stmt d)) (suite (expr_stmt e)))",
        ),
        ("while a: b", "(while_stmt a (suite (expr_stmt b)) None)"),
        (
            "for x in a, b: c\nelse: d",
            "(for_stmt None x (tuple a b) (suite (expr_stmt c)) (suite (expr_stmt d)))",
        ),
        ("async for x in y: z", "(for_stmt async x y (suite (expr_stmt z)) None)"),
        (
            "with a as b, c: d",
            "(with_stmt None (with_item a b) (with_item c None) (suite (expr_stmt d)))",
        ),
        (
            "async with a: d",
            "(with_stmt async (with_item a None) (suite (expr_stmt d)))",
        ),
        (
            "with (a as b, c as d): e",
            "(with_stmt None (with_item (tuple (with_as a b) (with_as c d)) None) (suite (expr_stmt e)))",
        ),
        (
            "with (a as b): e",
            "(with_stmt None (with_item (group (with_as a b)) None) (suite (expr_stmt e)))",
        ),
        (
            "try: a\nexcept B as c: d\nexcept: e\nelse: f\nfinally: g",
            "(try_stmt (suite (expr_stmt a)) "
            "(except_clause None B c (suite (expr_stmt d))) "
            "(except_clause (suite (expr_stmt e))) "
            "(suite (expr_stmt f)) (suite (expr_stmt g)))",
        ),
        (
            "try: a\nfinally: b",
            "(try_finally (suite (expr_stmt a)) (suite (expr_stmt b)))",
        ),
        (
            "try: a\nexcept* B: c",
            "(try_stmt (suite (expr_stmt a)) (except_clause * B None (suite (expr_stmt c))) None None)",
        ),
        (
            "try: a\nexcept B, C: d",
            "(try_stmt (suite (expr_stmt a)) (except_clause None (tuple B C) (suite (expr_stmt d))) None None)",
        ),
        (
            "class A(B, c=1): d",
            "(class_def None A None (args B (kwarg c 1)) (suite (expr_stmt d)))",
        ),
        ("class A: d", "(class_def None A None None (suite (expr_stmt d)))"),
        (
            "@a\n@b(1)\nclass A: d",
            "(class_def (decorators (decorator a) (decorator (funccall b (args 1)))) A None None "
            "(suite (expr_stmt d)))",
        ),
        (
            "def f(a): b",
            "(func_def None None f None (parameters (paramvalue (typedparam a None) None)) None "
            "(suite (expr_stmt b)))",
        ),
        (
            "async def f() -> a: b",
            "(func_def None async f None None a (suite (expr_stmt b)))",
        ),
        (
            "@a\nasync def f(): b",
            "(func_def (decorators (decorator a)) async f None None None (suite (expr_stmt b)))",
        ),
        (
            "def f[T: int, *Ts, **P](): b",
            "(func_def None None f (type_params (type_var T int None) (type_var_tuple Ts None) "
            "(param_spec P None)) None None (suite (expr_stmt b)))",
        ),
        (
            "def f[T = int, *Ts = *a, **P = [b]](): c",
            "(func_def None None f (type_params (type_var T None int) (type_var_tuple Ts (star a)) "
            "(param_spec P (list b))) None None (suite (expr_stmt c)))",
        ),
    ],
)
def test_compound_statement_shape(src, expected):
    assert stmt(src) == expected


def test_block_and_one_line_suites_have_the_same_shape():
    assert (
        stmt("if a:\n    b\n    c")
        == "(if_stmt a (suite (expr_stmt b) (expr_stmt c)) None)"
    )
    assert stmt("if a: b; c") == "(if_stmt a (suite (expr_stmt b) (expr_stmt c)) None)"


@pytest.mark.parametrize(
    "src, expected",
    [
        (
            "def f(a, b=1, *args, c, d: int = 2, **kw): pass",
            "(parameters (paramvalue (typedparam a None) None) (paramvalue (typedparam b None) 1) "
            "(starparams (vararg args None) (paramvalue (typedparam c None) None) "
            "(paramvalue (typedparam d int) 2) (kwparams (typedparam kw None))))",
        ),
        (
            "def f(a, /, b, *, c): pass",
            "(parameters (paramvalue (typedparam a None) None) / "
            "(paramvalue (typedparam b None) None) "
            "(starparams (paramvalue (typedparam c None) None)))",
        ),
        (
            "def f(*args: *Ts): pass",
            "(parameters (starparams (vararg args (star Ts))))",
        ),
        ("def f(**kw): pass", "(parameters (kwparams (typedparam kw None)))"),
    ],
)
def test_parameter_shape(src, expected):
    params = next(parse(src).find_data("parameters"))
    assert sexp(params) == expected


def test_match_statement_shape():
    assert stmt("match x:\n    case 1: a") == (
        "(match_stmt x (case_block (signed_number 1) None (suite (expr_stmt a))))"
    )
    assert stmt("match x, y:\n    case 1 | 2 if z: a\n    case _: b") == (
        "(match_stmt (tuple x y) "
        "(case_block (or_pattern (signed_number 1) (signed_number 2)) z (suite (expr_stmt a))) "
        "(case_block (wildcard_pattern) None (suite (expr_stmt b))))"
    )


@pytest.mark.parametrize(
    "pattern, expected",
    [
        ("_", "(wildcard_pattern)"),
        ("y", "(capture_pattern y)"),
        ("a.b.c", "(value_pattern a b c)"),
        ("-1", "(signed_number - 1)"),
        ("1 + 2j", "(complex_pattern (signed_number 1) + 2j)"),
        ("None", "(none)"),
        ("'s'", "(strings (string 's'))"),
        ("(a)", "(group_pattern (capture_pattern a))"),
        ("[]", "(sequence_pattern)"),
        ("()", "(sequence_pattern)"),
        ("[a, *b]", "(sequence_pattern (capture_pattern a) (star_pattern b))"),
        ("a, b", "(sequence_pattern (capture_pattern a) (capture_pattern b))"),
        ("*_, a", "(sequence_pattern (star_wildcard_pattern) (capture_pattern a))"),
        ("a | b", "(or_pattern (capture_pattern a) (capture_pattern b))"),
        ("a as b", "(as_pattern (capture_pattern a) b)"),
        (
            "(a | b) as c",
            "(as_pattern (group_pattern (or_pattern (capture_pattern a) (capture_pattern b))) c)",
        ),
        (
            "{'k': v, **r}",
            "(mapping_pattern (mapping_body (mapping_item (strings (string 'k')) "
            "(capture_pattern v)) (mapping_rest r)))",
        ),
        (
            "P(1, k=2)",
            "(class_pattern P (class_args (signed_number 1) "
            "(keyword_pattern k (signed_number 2))))",
        ),
        ("a.P()", "(class_pattern a P None)"),
    ],
)
def test_pattern_shape(pattern, expected):
    tree = parse(f"match x:\n    case {pattern}: pass")
    case_block = tree.children[1]
    assert case_block.data == "case_block"
    assert sexp(case_block.children[0]) == expected


def test_soft_keywords_become_keywords_only_in_context():
    assert parse("match x:\n    case 1: pass").data == "match_stmt"
    assert stmt("match = 1") == "(assign match 1)"
    assert stmt("match(x)") == "(expr_stmt (funccall match (args x)))"
    assert stmt("match[0] = 1") == "(assign (getitem match 0) 1)"
    assert stmt("type = 1") == "(assign type 1)"
    assert stmt("type(x)") == "(expr_stmt (funccall type (args x)))"
    assert parse("type X = int").data == "type_alias"
    assert stmt("case = 1") == "(assign case 1)"
    assert stmt("x = 1\ncase = 2") == "(start (assign x 1) (assign case 2))"
    assert stmt("if x: pass\ncase = 2") == (
        "(start (if_stmt x (suite (pass_stmt)) None) (assign case 2))"
    )
    assert stmt("_ = 1") == "(assign _ 1)"
    tree = parse("match x:\n    case _:\n        _ = 1")
    kinds = {t.data for t in tree.iter_subtrees()}
    assert {"wildcard_pattern", "name", "assign"} <= kinds


# --- placeholders --------------------------------------------------------


def test_placeholder_has_its_own_node():
    tree = parse("$x")
    assert sexp(tree) == "(expr_stmt $x)" or tree.data == "expr_stmt"
    (child,) = tree.children
    assert child.data == "placeholder"
    (token,) = child.children
    assert token.type == "PLACEHOLDER" and token == "$x"


@pytest.mark.parametrize(
    "src, expected",
    [
        ("$x + 1", "(opchain $x + 1)"),
        ("a.$x", "(getattr a $x)"),
        ("$x.y", "(getattr $x y)"),
        ("f($x, k=$y)", "(funccall f (args $x (kwarg k $y)))"),
        ("f($k=1)", "(funccall f (args (kwarg $k 1)))"),
        ("($x := 1)", "(group (walrus $x 1))"),
        ("lambda $x: $x", "(lambda_expr (lambda_params (lambda_param $x None)) $x)"),
    ],
)
def test_placeholder_in_expression_shape(src, expected):
    assert expr(src) == expected


def test_placeholder_where_a_name_is_expected():
    assert stmt("def $f($a): pass").startswith(
        "(func_def None None $f None (parameters"
    )
    assert stmt("class $C: pass") == "(class_def None $C None None (suite (pass_stmt)))"
    assert stmt("import $m") == "(import_names (qname_pair (qname $m) None))"
    assert stmt("$x = 1") == "(assign $x 1)"
    assert stmt("global $x") == "(global_stmt $x)"
    assert stmt("type $X = int") == "(type_alias $X None int)"
    assert stmt("for $i in $xs: pass").startswith("(for_stmt None $i $xs")


def test_dollar_inside_strings_is_not_a_placeholder():
    tree = parse("x = '$y'")
    assert "placeholder" not in {t.data for t in tree.iter_subtrees()}


# --- indentation ---------------------------------------------------------


def test_nested_blocks_dedent_correctly():
    tree = parse(
        """
        class A:
            def f(self):
                if x:
                    return 1
                return 2
            y = 3
        z = 4
        """
    )
    assert [c.data for c in tree.children] == ["class_def", "assign"]


def test_tabs_and_spaces_are_both_indentation():
    assert grammar_accepts("if x:\n\ty\n\tz\nw")


def test_inconsistent_dedent_is_rejected():
    assert not grammar_accepts("if x:\n        y\n    z")
    assert not ast_accepts("if x:\n        y\n    z")


def test_newlines_inside_brackets_do_not_indent():
    assert grammar_accepts("x = [\n        1,\n    2,\n  3,\n]\ny = 1")
    assert grammar_accepts("f(a,\n        b,\n  c)\ny = 1")


def test_backslash_continuation_does_not_indent():
    assert grammar_accepts("x = 1 + \\\n        2\ny = 3")
