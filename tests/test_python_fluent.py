import ast
from textwrap import dedent

import pytest

from ox.target.python import S, py, unwrap
from ox.target.python.fluent import (
    AnnAssign,
    As,
    Assert,
    AsyncDef,
    AsyncFor,
    AsyncWith,
    Await,
    Break,
    Builder,
    Case,
    Class,
    Continue,
    Def,
    Del,
    Do,
    FluentError,
    For,
    Global,
    If,
    Import,
    ImportFrom,
    Let,
    Match,
    Nonlocal,
    Pass,
    Raise,
    Return,
    Try,
    TryStar,
    TypeAlias,
    While,
    With,
    Yield,
    YieldFrom,
    cond,
    fn,
)

c, d, f, g, h = py.c, py.d, py.f, py.g, py.h
x, y, n = py.x, py.y, py.n


def node(obj):
    """Node of a builder, a wrapped expression or a node."""
    return unwrap(obj)


def same_ast(source, expected):
    """True if both sources have the same ast.dump."""
    return ast.dump(ast.parse(source)) == ast.dump(ast.parse(dedent(expected)))


# Each row: id, fluent form, S-expression form, expected Python source.
# The forms are functions so each test builds fresh objects.
EQUIVALENCES = [
    # If
    (
        "while",
        lambda: While(0)(Pass()),
        lambda: S("while", 0, [S("pass")]),
        "while 0:\n    pass",
    ),
    (
        "if",
        lambda: If(0)(Pass()),
        lambda: S("if", 0, [S("pass")]),
        "if 0:\n    pass",
    ),
    (
        "if-else",
        lambda: If(0)(Pass()).Else(Pass()),
        lambda: S("if", 0, [S("pass")], [S("pass")]),
        "if 0:\n    pass\nelse:\n    pass",
    ),
    (
        "if-else-calls",
        lambda: If(0)(f(), g()).Else(h()),
        lambda: S("if", 0, [f(), g()], [h()]),
        "if 0:\n    f()\n    g()\nelse:\n    h()",
    ),
    (
        "if-elif",
        lambda: If(0)(10).Elif(1)(11),
        lambda: S("if", 0, [10], S("if", 1, [11])),
        "if 0:\n    10\nelif 1:\n    11",
    ),
    (
        "if-elif-elif-elif",
        lambda: If(0)(10).Elif(1)(11).Elif(2)(12).Elif(3)(13),
        lambda: S("if", 0, [10], S("if", 1, [11], S("if", 2, [12], S("if", 3, [13])))),
        "if 0:\n    10\nelif 1:\n    11\nelif 2:\n    12\nelif 3:\n    13",
    ),
    (
        "if-elif-else",
        lambda: If(0)(Pass()).Elif(1)(Pass()).Else(Pass()),
        lambda: S("if", 0, [S("pass")], S("if", 1, [S("pass")], [S("pass")])),
        "if 0:\n    pass\nelif 1:\n    pass\nelse:\n    pass",
    ),
    (
        "if-elif-elif-else",
        lambda: If(0)(1).Elif(1)(2).Elif(2)(3).Elif(3)(4).Else(5),
        lambda: S("if", 0, [1], S("if", 1, [2], S("if", 2, [3], S("if", 3, [4], [5])))),
        "if 0:\n    1\nelif 1:\n    2\nelif 2:\n    3\nelif 3:\n    4\nelse:\n    5",
    ),
    (
        "if-empty-call",
        lambda: If(c)(),
        lambda: S("if", c, []),
        "if c:\n    pass",
    ),
    (
        "if-collatz",
        lambda: If(x % 2 == 0)(Return(x // 2)).Else(Return(3 * x + 1)),
        lambda: S(
            "if",
            py("==", x % 2, 0),
            [S("return", x // 2)],
            [S("return", 3 * x + 1)],
        ),
        "if x % 2 == 0:\n    return x // 2\nelse:\n    return 3 * x + 1",
    ),
    (
        "if-nested-lists",
        lambda: If(c)([f(), g()], [h()]),
        lambda: S("if", c, [[f(), g()], [h()]]),
        "if c:\n    f()\n    g()\n    h()",
    ),
    # Loops
    (
        "for",
        lambda: For(n, py.range(10))(Let("S", "+=", n)),
        lambda: S("for", n, py.range(10), [S("let", "S", "+=", n)]),
        "for n in range(10):\n    S += n",
    ),
    (
        "for-else",
        lambda: For("n", py.range(10))(Let("S", "+=", n)).Else(py.print("done")),
        lambda: S(
            "for", "n", py.range(10), [S("let", "S", "+=", n)], [py.print("done")]
        ),
        "for n in range(10):\n    S += n\nelse:\n    print('done')",
    ),
    (
        "for-tuple-target",
        lambda: For(("a", "b"), py.pairs)(f(py.a)),
        lambda: S("for", ("a", "b"), py.pairs, [f(py.a)]),
        "for a, b in pairs:\n    f(a)",
    ),
    (
        "while-cond",
        lambda: While(py.S < 100)(Let("S", "+=", n)),
        lambda: S("while", py.S < 100, [S("let", "S", "+=", n)]),
        "while S < 100:\n    S += n",
    ),
    (
        "while-else",
        lambda: While(c)(Break()).Else(Continue()),
        lambda: S("while", c, ["break"], ["continue"]),
        "while c:\n    break\nelse:\n    continue",
    ),
    (
        "async-for",
        lambda: AsyncFor(x, y)(Pass()).Else(Pass()),
        lambda: S("async for", x, y, [S("pass")], [S("pass")]),
        "async for x in y:\n    pass\nelse:\n    pass",
    ),
    # With
    (
        "with-alias",
        lambda: With(py.open(py.path), "fd")(py.fd.write("hello world!")),
        lambda: S(
            "with", [S("as", py.open(py.path), "fd")], [py.fd.write("hello world!")]
        ),
        "with open(path) as fd:\n    fd.write('hello world!')",
    ),
    (
        "with-no-alias",
        lambda: With(py.lock)(Pass()),
        lambda: S("with", [py.lock], [S("pass")]),
        "with lock:\n    pass",
    ),
    (
        "with-many",
        lambda: With(py.a, "x", py.b, As(py.c, ("p", "q")), py.d)(Pass()),
        lambda: S(
            "with",
            [S("as", py.a, "x"), py.b, S("as", py.c, ("p", "q")), py.d],
            [S("pass")],
        ),
        "with a as x, b, c as (p, q), d:\n    pass",
    ),
    (
        "async-with",
        lambda: AsyncWith(py.lock, "l")(Pass()),
        lambda: S("async with", [S("as", py.lock, "l")], [S("pass")]),
        "async with lock as l:\n    pass",
    ),
    # Def and Class
    (
        "def",
        lambda: Def["fn"](x)(Return(x)),
        lambda: S("def", "fn", [x], [S("return", x)]),
        "def fn(x):\n    return x",
    ),
    (
        "def-no-params",
        lambda: Def["fn"]()(Pass()),
        lambda: S("def", "fn", [], [S("pass")]),
        "def fn():\n    pass",
    ),
    (
        "def-defaults-and-markers",
        lambda: Def["fn"]("a", "/", "b", "*", "k", z=1)(Pass()),
        lambda: S(
            "def", "fn", ["a", "/", "b", "*", "k", S("keyword", "z", 1)], [S("pass")]
        ),
        "def fn(a, /, b, *, k, z=1):\n    pass",
    ),
    (
        "def-varargs",
        lambda: Def["fn"]("*args", "**kwargs")(Pass()),
        lambda: S("def", "fn", ["*args", "**kwargs"], [S("pass")]),
        "def fn(*args, **kwargs):\n    pass",
    ),
    (
        "def-annotation-decorators",
        lambda: Def["fn"](x).Returns(py.int).Decorated(py.cache, py.deco(1))(Return(x)),
        lambda: S(
            "def",
            "fn",
            [x],
            [S("return", x)],
            annotation=py.int,
            decorators=[py.cache, py.deco(1)],
        ),
        "@cache\n@deco(1)\ndef fn(x) -> int:\n    return x",
    ),
    (
        "async-def",
        lambda: AsyncDef["fn"](x)(Return(Await(x))),
        lambda: S("async def", "fn", [x], [S("return", S("await", x))]),
        "async def fn(x):\n    return await x",
    ),
    (
        "class-init",
        lambda: Class["Point"]()(
            Def["__init__"](py.self, py.x, py.y)(
                Let(py.self.x, py.x),
                Let(py.self.y, py.y),
            )
        ),
        lambda: S(
            "class",
            "Point",
            [],
            [
                S(
                    "def",
                    "__init__",
                    [py.self, py.x, py.y],
                    [S("let", py.self.x, py.x), S("let", py.self.y, py.y)],
                )
            ],
        ),
        """
        class Point:
            def __init__(self, x, y):
                self.x = x
                self.y = y
        """,
    ),
    (
        "class-bases-keywords-decorators",
        lambda: Class["A"](py.B, py.C, metaclass=py.M).Decorated(py.deco)(Pass()),
        lambda: S(
            "class",
            "A",
            [py.B, py.C],
            [S("pass")],
            keywords={"metaclass": py.M},
            decorators=[py.deco],
        ),
        "@deco\nclass A(B, C, metaclass=M):\n    pass",
    ),
    # Try
    (
        "try-except",
        lambda: Try(f()).Except(py.E)(g()),
        lambda: S("try", [f()], [S("except", py.E, None, [g()])]),
        "try:\n    f()\nexcept E:\n    g()",
    ),
    (
        "try-except-as-else-finally",
        lambda: (
            Try(f())
            .Except(py.E, "e")(g())
            .Except(py.F)(h())
            .Except()(Raise())
            .Else(c)
            .Finally(d)
        ),
        lambda: S(
            "try",
            [f()],
            [
                S("except", py.E, "e", [g()]),
                S("except", py.F, None, [h()]),
                S("except", None, None, [S("raise")]),
            ],
            [c],
            [d],
        ),
        """
        try:
            f()
        except E as e:
            g()
        except F:
            h()
        except:
            raise
        else:
            c
        finally:
            d
        """,
    ),
    (
        "try-finally",
        lambda: Try(f()).Finally(g()),
        lambda: S("try", [f()], [], None, [g()]),
        "try:\n    f()\nfinally:\n    g()",
    ),
    (
        "try-star",
        lambda: TryStar(f()).Except(py.E, "e")(g()),
        lambda: S("try*", [f()], [S("except", py.E, "e", [g()])]),
        "try:\n    f()\nexcept* E as e:\n    g()",
    ),
    # Match
    (
        "match",
        lambda: Match(x)(
            Case(1)(Return("one")),
            Case(["a", "b"], guard=py.a > 0)(Return("a")),
            Case("_")(Pass()),
        ),
        lambda: S(
            "match",
            x,
            S("case", 1, [S("return", "one")]),
            S("case", ["a", "b"], [S("return", "a")], guard=py.a > 0),
            S("case", "_", [S("pass")]),
        ),
        """
        match x:
            case 1:
                return 'one'
            case [a, b] if a > 0:
                return 'a'
            case _:
                pass
        """,
    ),
    # Imports
    (
        "import",
        lambda: Import("math"),
        lambda: S("import", "math"),
        "import math",
    ),
    (
        "import-as",
        lambda: Import("numpy", "np"),
        lambda: S("import", ("numpy", "np")),
        "import numpy as np",
    ),
    (
        "import-dotted",
        lambda: Import("os.path"),
        lambda: S("import", "os.path"),
        "import os.path",
    ),
    (
        "import-from",
        lambda: ImportFrom("math")["sin", "sqrt":"fn"],
        lambda: S("import from", "math", "sin", S("alias", "sqrt", "fn")),
        "from math import sin, sqrt as fn",
    ),
    (
        "import-from-one",
        lambda: ImportFrom("math")["pi"],
        lambda: S("import from", "math", "pi"),
        "from math import pi",
    ),
    (
        "import-from-alias-only",
        lambda: ImportFrom("math")["sqrt":"root"],
        lambda: S("import from", "math", S("alias", "sqrt", "root")),
        "from math import sqrt as root",
    ),
    (
        "import-from-star",
        lambda: ImportFrom("os.path")["*"],
        lambda: S("import from", "os.path", "*"),
        "from os.path import *",
    ),
    (
        "import-from-relative",
        lambda: ImportFrom(level=2)["a"],
        lambda: S("import from", None, "a", level=2),
        "from .. import a",
    ),
    (
        "import-from-relative-module",
        lambda: ImportFrom("pkg", level=1)["a"],
        lambda: S("import from", "pkg", "a", level=1),
        "from .pkg import a",
    ),
    # Let and sequencing
    (
        "let-kwargs",
        lambda: Let(a=1, b=x + 1),
        lambda: S("let", a=1, b=x + 1),
        "a = 1\nb = x + 1",
    ),
    (
        "let-one",
        lambda: Let(a=1),
        lambda: S("let", a=1),
        "a = 1",
    ),
    (
        "let-dict",
        lambda: Let({"a": 1, "b": 2}),
        lambda: S("let", {"a": 1, "b": 2}),
        "a = 1\nb = 2",
    ),
    (
        "let-target",
        lambda: Let(py.p.q, 2),
        lambda: S("let", py.p.q, 2),
        "p.q = 2",
    ),
    (
        "let-str-target",
        lambda: Let("a", x),
        lambda: S("let", "a", x),
        "a = x",
    ),
    (
        "let-inplace",
        lambda: Let("S", "+=", n),
        lambda: S("let", "S", "+=", n),
        "S += n",
    ),
    (
        "let-assign-op",
        lambda: Let("S", "=", n),
        lambda: S("let", "S", "=", n),
        "S = n",
    ),
    (
        "let-empty",
        lambda: Let(),
        lambda: S.let(),
        "pass",
    ),
    (
        "do",
        lambda: Do(Let(a=1), f(), Do(g(), h())),
        lambda: S("do", S("let", a=1), f(), S("do", g(), h())),
        "a = 1\nf()\ng()\nh()",
    ),
    (
        "annassign",
        lambda: AnnAssign("a", py.int, 3),
        lambda: S("annassign", "a", py.int, 3),
        "a: int = 3",
    ),
    (
        "annassign-no-value",
        lambda: AnnAssign("a", py.int),
        lambda: S("annassign", "a", py.int),
        "a: int",
    ),
    # Simple statements
    ("return", lambda: Return(x), lambda: S("return", x), "return x"),
    ("return-bare", lambda: Return(), lambda: S("return"), "return"),
    ("yield", lambda: Yield(x), lambda: S("yield", x), "yield x"),
    ("yield-bare", lambda: Yield(), lambda: S("yield"), "yield"),
    (
        "yield-from",
        lambda: YieldFrom(x),
        lambda: S("yield from", x),
        "yield from x",
    ),
    ("await", lambda: Await(x), lambda: S("await", x), "await x"),
    ("raise", lambda: Raise(), lambda: S("raise"), "raise"),
    ("raise-exc", lambda: Raise(py.E), lambda: S("raise", py.E), "raise E"),
    (
        "raise-cause",
        lambda: Raise(py.E, py.F),
        lambda: S("raise", py.E, py.F),
        "raise E from F",
    ),
    ("assert", lambda: Assert(x), lambda: S("assert", x), "assert x"),
    (
        "assert-msg",
        lambda: Assert(x, "bad"),
        lambda: S("assert", x, "bad"),
        "assert x, 'bad'",
    ),
    ("del", lambda: Del(x, y), lambda: S("del", x, y), "del x, y"),
    ("global", lambda: Global("a", "b"), lambda: S("global", "a", "b"), "global a, b"),
    ("nonlocal", lambda: Nonlocal("a"), lambda: S("nonlocal", "a"), "nonlocal a"),
    ("pass", lambda: Pass(), lambda: S("pass"), "pass"),
    ("break", lambda: Break(), lambda: S("break"), "break"),
    ("continue", lambda: Continue(), lambda: S("continue"), "continue"),
    (
        "type-alias",
        lambda: TypeAlias("X", py.int),
        lambda: S("type", "X", py.int),
        "type X = int",
    ),
    # Expressions
    (
        "lambda",
        lambda: fn("x", y=1)[x + y],
        lambda: S("lambda", ["x", S("keyword", "y", 1)], x + y),
        "lambda x, y=1: x + y",
    ),
    (
        "lambda-names",
        lambda: fn(py.x, py.y)[x * y],
        lambda: S("lambda", [py.x, py.y], x * y),
        "lambda x, y: x * y",
    ),
    (
        "lambda-no-params",
        lambda: fn()[1],
        lambda: S("lambda", [], 1),
        "lambda: 1",
    ),
    (
        "cond",
        lambda: cond(x > 0, x, 0),
        lambda: S("ternary", x > 0, x, 0),
        "x if x > 0 else 0",
    ),
]


@pytest.mark.parametrize(
    "fluent, sexpr, expected",
    [pytest.param(*row[1:], id=row[0]) for row in EQUIVALENCES],
)
class TestEquivalence:
    def test_same_node_as_s_expression(self, fluent, sexpr, expected):
        assert node(fluent()) == node(sexpr())

    def test_source_matches_snippet(self, fluent, sexpr, expected):
        assert same_ast(node(fluent()).source(), expected)

    def test_s_expression_source_matches_snippet(self, fluent, sexpr, expected):
        assert same_ast(node(sexpr()).source(), expected)


def test_table_has_unique_ids():
    ids = [row[0] for row in EQUIVALENCES]
    assert len(ids) == len(set(ids))


class TestSameCommandsInBothApis:
    def test_program_in_both_forms(self):
        fluent = Do(
            ImportFrom("math")["sqrt"],
            Def["norm"](x, y)(Return(py.sqrt(x**2 + y**2))),
            For("i", py.range(3))(
                If(py.i % 2 == 0)(py.print(py.norm(py.i, 1))).Else(Continue())
            ),
        )
        sexpr = S(
            "do",
            S("import from", "math", "sqrt"),
            S("def", "norm", [x, y], [S("return", py.sqrt(x**2 + y**2))]),
            S(
                "for",
                "i",
                py.range(3),
                [
                    S(
                        "if",
                        py("==", py.i % 2, 0),
                        [py.print(py.norm(py.i, 1))],
                        [S("continue")],
                    )
                ],
            ),
        )
        assert node(fluent) == node(sexpr)


class TestBuildersAreAccepted:
    def test_in_s_blocks(self):
        built = S("def", "fn", [], [If(c)(Pass()), For(x, y)(Pass())])
        assert built == node(Def["fn"]()(If(c)(Pass()), For(x, y)(Pass())))

    def test_as_s_single_statement(self):
        assert (
            S("if", c, If(d)(Pass())).source() == S("if", c, [If(d)(Pass())]).source()
        )
        assert S(If(c)(Pass())) == node(If(c)(Pass()))

    def test_as_s_arguments_in_nested_lists(self):
        src = S("while", c, [[If(d)(Pass())]]).source()
        assert same_ast(src, "while c:\n    if d:\n        pass")

    def test_in_py(self):
        built = py("do", If(c)(Pass()), While(d)(Pass()))
        assert node(built) == node(Do(If(c)(Pass()), While(d)(Pass())))

    def test_py_head_alone(self):
        assert node(py(If(c)(Pass()))) == node(If(c)(Pass()))

    def test_inside_another_builder(self):
        inner = If(d)(Pass())
        outer = For(x, y)(inner).Else(While(c)(inner))
        expected = S(
            "for",
            x,
            y,
            [S("if", d, [S("pass")])],
            [S("while", c, [S("if", d, [S("pass")])])],
        )
        assert node(outer) == node(expected)

    def test_with_items_and_match_cases_and_try_handlers(self):
        case = Case(1)(Pass())
        assert node(Match(x)(case)) == node(S("match", x, S("case", 1, [S("pass")])))
        assert node(With(py.a)(Try(f()).Finally(g())))

    def test_if_in_lambda_body_is_an_error(self):
        with pytest.raises(FluentError):
            fn("x")[If(c)]

    def test_wrapped_expressions_are_expressions(self):
        expr = cond(c, 1, 2) + 1
        assert unwrap(expr).source() == "(1 if c else 2) + 1"
        assert unwrap(fn("x")[x](1)).source() == "(lambda x: x)(1)"
        assert unwrap(Yield(x) + 1).source() == "(yield x) + 1"

    def test_nested_expression_builders(self):
        built = Let(a=cond(c, fn("x")[x], None))
        assert built.source() == "a = (lambda x: x) if c else None"


class TestNodeAndSource:
    def test_node_is_the_node_s_makes(self):
        built = If(c)(Pass())
        assert built.node() == S("if", c, [S("pass")])
        assert built.node() is not built.node()

    def test_source(self):
        assert If(c)(Pass()).source() == "if c:\n    pass\n"

    def test_unwrap(self):
        assert unwrap(If(c)(Pass())) == S("if", c, [S("pass")])

    def test_node_has_no_parent_and_can_be_reused(self):
        built = If(c)(Return(1))
        a = built.node()
        b = built.node()
        assert a.parent is None and b.parent is None
        S("do", a)
        S("do", b)

    def test_repr(self):
        assert repr(If(c)(Pass())) == "<If 'if c:\\n    pass\\n'>"
        assert repr(If(c)) == (
            "<If: If is missing its block, call it with the statements: If(c)(...)>"
        )

    def test_builders_are_wrappers_without_operators(self):
        assert isinstance(If(c), Builder)
        with pytest.raises(AttributeError):
            If(c).missing
        assert not hasattr(If(c), "missing")
        with pytest.raises(TypeError):
            list(If(c)(Pass()))

    def test_builders_are_immutable(self):
        built = If(c)(Pass())
        with pytest.raises(AttributeError):
            built.other = 1
        with pytest.raises(AttributeError):
            built._other = ()


class TestReuse:
    def test_partial_if_builder(self):
        base = If(c)(f())
        with_b = base.Else(g())
        with_d = base.Else(h())
        assert base.source() == "if c:\n    f()\n"
        assert with_b.source() == "if c:\n    f()\nelse:\n    g()\n"
        assert with_d.source() == "if c:\n    f()\nelse:\n    h()\n"

    def test_elif_branches_from_one_base(self):
        base = If(c)(f())
        a = base.Elif(d)(g())
        b = base.Elif(x)(h())
        assert a.source() == "if c:\n    f()\nelif d:\n    g()\n"
        assert b.source() == "if c:\n    f()\nelif x:\n    h()\n"
        assert base.source() == "if c:\n    f()\n"

    def test_pending_builder_can_get_two_blocks(self):
        pending = If(c)
        assert pending(f()).source() == "if c:\n    f()\n"
        assert pending(g()).source() == "if c:\n    g()\n"

    def test_loop_else(self):
        base = For(x, y)(f())
        assert base.Else(g()).source() != base.Else(h()).source()
        assert base.source() == "for x in y:\n    f()\n"

    def test_try_clauses(self):
        base = Try(f()).Except(py.E)(g())
        a = base.Finally(h())
        b = base.Else(h())
        assert a.source().endswith("finally:\n    h()\n")
        assert b.source().endswith("else:\n    h()\n")
        assert base.source() == "try:\n    f()\nexcept E:\n    g()\n"

    def test_def_and_class(self):
        base = Def["f"](x)
        assert base(Return(x)).source() == "def f(x):\n    return x\n"
        assert base(Return(y)).source() == "def f(x):\n    return y\n"
        decorated = base(Pass()).Decorated(py.deco)
        assert base(Pass()).source() == "def f(x):\n    pass\n"
        assert decorated.source() == "@deco\ndef f(x):\n    pass\n"

    def test_same_builder_in_two_blocks(self):
        shared = If(c)(Return(1))
        first = While(d)(shared)
        second = For(x, y)(shared)
        assert first.source().count("return 1") == 1
        assert second.source().count("return 1") == 1

    def test_same_raw_node_in_two_builders(self):
        ret = Return(1)
        first = If(c)(ret)
        second = If(d)(ret)
        assert first.source() == "if c:\n    return 1\n"
        assert second.source() == "if d:\n    return 1\n"

    def test_later_changes_to_arguments_do_not_leak(self):
        stmts = [f()]
        built = If(c)(stmts)
        stmts.append(g())
        assert built.source() == "if c:\n    f()\n"


class TestMisuse:
    @pytest.mark.parametrize(
        "make",
        [
            pytest.param(lambda: If(c), id="if"),
            pytest.param(lambda: If(c)(f()).Elif(d), id="elif"),
            pytest.param(lambda: For(x, y), id="for"),
            pytest.param(lambda: While(c), id="while"),
            pytest.param(lambda: AsyncFor(x, y), id="async-for"),
            pytest.param(lambda: With(c), id="with"),
            pytest.param(lambda: AsyncWith(c), id="async-with"),
            pytest.param(lambda: Def["f"], id="def-bare"),
            pytest.param(lambda: Def["f"](x), id="def-header"),
            pytest.param(lambda: AsyncDef["f"](x), id="async-def-header"),
            pytest.param(lambda: Class["A"], id="class-bare"),
            pytest.param(lambda: Class["A"](), id="class-header"),
            pytest.param(lambda: Try(f()), id="try-bare"),
            pytest.param(lambda: Try(f()).Except(py.E), id="try-except-no-block"),
            pytest.param(lambda: Match(x), id="match"),
            pytest.param(lambda: Case(1), id="case"),
            pytest.param(lambda: ImportFrom("math"), id="import-from"),
            pytest.param(lambda: fn("x"), id="fn"),
        ],
    )
    def test_incomplete_builder_does_not_become_an_empty_block(self, make):
        builder = make()
        with pytest.raises(FluentError, match="missing|needs"):
            builder.node()
        with pytest.raises(FluentError):
            builder.source()
        with pytest.raises(FluentError):
            unwrap(builder)
        with pytest.raises(FluentError):
            S("do", builder)
        with pytest.raises(FluentError):
            py("do", [builder])
        with pytest.raises(FluentError):
            If(c)(builder)

    def test_repr_of_incomplete_builder_does_not_raise(self):
        assert repr(For(x, y)).startswith("<For: ")

    def test_elif_after_else(self):
        with pytest.raises(FluentError, match=r"\.Elif after \.Else"):
            If(c)(f()).Else(g()).Elif(d)

    def test_second_else(self):
        with pytest.raises(FluentError, match=r"\.Else after \.Else"):
            If(c)(f()).Else(g()).Else(h())

    def test_else_without_block(self):
        with pytest.raises(FluentError, match="give the block before"):
            If(c).Else(f())
        with pytest.raises(FluentError, match="give the block before"):
            If(c).Elif(d)

    def test_elif_before_block_of_previous_elif(self):
        with pytest.raises(FluentError, match="give the block before"):
            If(c)(f()).Elif(d).Elif(x)

    def test_block_given_twice(self):
        with pytest.raises(FluentError, match="already given"):
            If(c)(f())(g())
        with pytest.raises(FluentError, match="already given"):
            If(c)(f()).Elif(d)(f())(g())
        with pytest.raises(FluentError, match="already given"):
            For(x, y)(f())(g())
        with pytest.raises(FluentError, match="already given"):
            While(c)(f())(g())
        with pytest.raises(FluentError, match="already given"):
            With(c)(f())(g())
        with pytest.raises(FluentError, match="already given"):
            Def["f"]()(f())(g())
        with pytest.raises(FluentError, match="already given"):
            Class["A"]()(f())(g())
        with pytest.raises(FluentError, match="already given"):
            Case(1)(f())(g())
        with pytest.raises(FluentError, match="already given"):
            Match(x)(Case(1)(f()))(Case(2)(f()))
        with pytest.raises(FluentError, match="already given"):
            ImportFrom("m")["a"]["b"]

    def test_loop_else_errors(self):
        with pytest.raises(FluentError, match="give the block before"):
            For(x, y).Else(f())
        with pytest.raises(FluentError, match="already given"):
            While(c)(f()).Else(g()).Else(h())
        with pytest.raises(AttributeError):
            While(c)(f()).Elif(d)

    def test_try_order(self):
        base = Try(f()).Except(py.E)(g())
        with pytest.raises(FluentError, match=r"\.Except after \.Finally"):
            base.Finally(h()).Except(py.F)
        with pytest.raises(FluentError, match=r"\.Else after \.Finally"):
            base.Finally(h()).Else(h())
        with pytest.raises(FluentError, match=r"\.Finally after \.Finally"):
            base.Finally(h()).Finally(h())
        with pytest.raises(FluentError, match=r"\.Except after \.Else"):
            base.Else(h()).Except(py.F)
        with pytest.raises(FluentError, match=r"\.Else after \.Else"):
            base.Else(h()).Else(h())

    def test_try_else_needs_a_handler(self):
        with pytest.raises(FluentError, match="needs an .Except"):
            Try(f()).Else(g())

    def test_try_block_goes_after_except(self):
        with pytest.raises(FluentError):
            Try(f())(g())
        with pytest.raises(FluentError):
            Try(f()).Except(py.E)(g())(h())
        with pytest.raises(FluentError, match="give the block"):
            Try(f()).Except(py.E).Finally(g())

    def test_except_name_needs_type(self):
        with pytest.raises(FluentError, match="without a type"):
            Try(f()).Except(None, "e")

    def test_with_needs_items(self):
        with pytest.raises(FluentError, match="at least one item"):
            With()
        with pytest.raises(FluentError, match="must follow"):
            With("fd")

    def test_match_needs_cases(self):
        with pytest.raises(FluentError, match="at least one case"):
            Match(x)()

    def test_definition_errors(self):
        with pytest.raises(FluentError, match="already given"):
            Def["f"]()(Pass()).Decorated(c).Decorated(d)
        with pytest.raises(FluentError, match="already given"):
            Def["f"]().Returns(c).Returns(d)
        with pytest.raises(FluentError, match="only statements"):
            Def["f"]()(Pass(), a=1)

    def test_import_from_invalid_names(self):
        with pytest.raises(FluentError, match="invalid name"):
            ImportFrom("m")[1]
        with pytest.raises(FluentError, match="no step"):
            ImportFrom("m")["a":"b":"c"]

    def test_complete_builder_rejects_calls_it_does_not_take(self):
        with pytest.raises(FluentError):
            Match(x)(Case(1)(Pass()))(1)
        with pytest.raises(FluentError, match="cannot be indexed"):
            Case(1)(Pass())["x"]

    def test_s_errors_are_not_hidden(self):
        with pytest.raises(ValueError, match="at least one handler"):
            TryStar(f()).Finally(g()).node()
