"""
Tests for the Python target built with S-expressions.

Most tests build a node with S() or py(), print its source and compare the
Python AST of the source with the AST of the expected snippet. It checks the
syntax, the precedence and the parenthesization of the output.
"""

import ast
import textwrap

import pytest

from ox.ast import Tree
from ox.target.python import (
    S,
    py,
    unwrap,
    to_expr,
    Atom,
    Name,
    Block,
    Compare,
    Starred,
    Dict,
    ArgDef,
    Arguments,
    Expr,
    Stmt,
    Void,
    GetItem,
    Function,
    stmt_ast,
    expr_ast,
)
from ox.target.python.utils import check_python_name
from ox.ast.utils import attr_property


def dump(source: str) -> str:
    return ast.dump(ast.parse(textwrap.dedent(source)))


def source_of(node) -> str:
    return unwrap(node).source()


def check(node, expected: str):
    """
    The source of the node and the expected snippet have the same Python AST.
    """
    source = source_of(node)
    assert dump(source) == dump(expected), f"got:\n{source}"


# ==============================================================================
# KNOWN BUGS
# ==============================================================================
class TestWrapperOperators:
    def test_bitwise_operators(self):
        x, y = py.x, py.y
        check(x & y, "x & y")
        check(x | y, "x | y")
        check(x ^ y, "x ^ y")
        check(1 & x, "1 & x")
        check(1 | x, "1 | x")
        check(1 ^ x, "1 ^ x")
        check(x << y, "x << y")
        check(x >> y, "x >> y")

    def test_arithmetic_operators(self):
        x, y = py.x, py.y
        check(x + y * 2, "x + y * 2")
        check((x + y) * 2, "(x + y) * 2")
        check(x - (y - 1), "x - (y - 1)")
        check(x @ y, "x @ y")
        check(2**x, "2 ** x")
        check(x // y % 3, "x // y % 3")

    def test_unary_operators(self):
        x = py.x
        check(-x, "-x")
        check(+x, "+x")
        check(~x, "~x")
        check(-(x + 1), "-(x + 1)")

    @pytest.mark.parametrize(
        "op, snippet",
        [
            ("==", "x == 1"),
            ("!=", "x != 1"),
            ("<", "x < 1"),
            ("<=", "x <= 1"),
            (">", "x > 1"),
            (">=", "x >= 1"),
        ],
    )
    def test_comparison_operators_build_expressions(self, op, snippet):
        x = py.x
        node = {
            "==": lambda: x == 1,
            "!=": lambda: x != 1,
            "<": lambda: x < 1,
            "<=": lambda: x <= 1,
            ">": lambda: x > 1,
            ">=": lambda: x >= 1,
        }[op]()
        check(node, snippet)
        assert isinstance(unwrap(node), Compare)

    def test_comparison_with_literals_and_reflected_operands(self):
        check(py.__name__ == "__main__", "__name__ == '__main__'")
        check(1 < py.x, "x > 1")
        check(py.x == py.y, "x == y")

    def test_wrapper_truth_value_is_an_error(self):
        # == builds an expression, so it cannot be used as a test
        with pytest.raises(TypeError):
            bool(py.x == 1)
        with pytest.raises(TypeError):
            assert py.x == py.x

    def test_wrapper_is_hashable_by_identity(self):
        x, y = py.x, py.x
        assert len({x, y}) == 2
        assert {x: 1}[x] == 1

    def test_node_equality_is_structural(self):
        assert unwrap(py.x == 1) == unwrap(py.x == 1)
        assert unwrap(py.x == 1) != unwrap(py.x == 2)
        assert unwrap(py.x < 1) != unwrap(py.x > 1)
        assert unwrap(py.x + 1) == unwrap(py.x + 1)
        assert unwrap(py.x) == Name("x")

    def test_calls_and_subscripts_with_plain_values(self):
        check(py.f(1, "a", k=None), "f(1, 'a', k=None)")
        check(py.d["key"], "d['key']")
        check(py.d[0], "d[0]")
        check(py.d[1:2], "d[1:2]")
        check(py.d[::2], "d[::2]")
        check(py.d[1:2, 3], "d[1:2, 3]")
        check(py.d[py.i], "d[i]")
        check(py.f(py.x)(py.y).z, "f(x)(y).z")

    def test_repr_can_be_evaluated(self):
        assert repr(py.x + 1) == "py['x + 1']"
        fn = py("def", py.func, [py.x], [py("return", py.x)])
        assert repr(fn) == "py['def func(x):\\n'\n   '    return x']"
        text = repr(fn)[len("py[") : -1]
        assert ast.literal_eval(f"({text})") == "def func(x):\n    return x"


class TestSExprHeads:
    def test_comparison_heads(self):
        for op in ["==", "!=", "<", "<=", ">", ">=", "is", "is not", "in", "not in"]:
            check(S(op, py.a, py.b), f"a {op} b")

    def test_comparison_chains(self):
        check(S("<", py.a, py.b, py.c), "a < b < c")
        check(S("is not", py.a, py.b, py.c), "a is not b is not c")
        check(S("compare", py.a, "<", py.b, "in", py.c, "!=", py.d), "a < b in c != d")

    def test_compare_node(self):
        node = S("<", 1, py.x, 3)
        assert isinstance(node, Compare)
        assert len(node.children) == 3
        assert node == Compare("<", [Atom(1), Name("x"), Atom(3)])
        assert node != Compare(">", [Atom(1), Name("x"), Atom(3)])
        assert node.copy() == node
        assert node.copy().source() == "1 < x < 3"
        with pytest.raises(ValueError):
            Compare("<", [Atom(1)])
        with pytest.raises(ValueError):
            Compare(["<", ">"], [Atom(1), Atom(2)])

    def test_single_or_chain_operators(self):
        check(S("and", py.a, py.b, py.c), "a and b and c")
        check(S("or", py.a, py.b, py.c), "a or b or c")
        check(S("and", S("or", py.a, py.b), py.c), "(a or b) and c")
        check(S("or", py.a, S("and", py.b, py.c)), "a or b and c")
        # Nesting on the right keeps the structure
        check(S("and", py.a, S("and", py.b, py.c)), "a and (b and c)")

    def test_let(self):
        check(S.let(py.x, 1), "x = 1")
        check(S.let("x", 1), "x = 1")
        check(S.let(py.x, "+=", 1), "x += 1")
        check(S.let(py.x, "=", 1), "x = 1")
        check(S.let(x=1), "x = 1")
        check(S.let(x=1, y=2), "x = 1\ny = 2")
        check(S.let({"x": 1}), "x = 1")
        check(S.let(), "pass")
        check(S("let", py.x, "-=", 2), "x -= 2")
        check(S("let", x=1), "x = 1")
        with pytest.raises(TypeError):
            S.let(1, 2, 3, 4)

    def test_commands(self):
        check(py("break"), "break")
        check(py("continue"), "continue")
        check(py("pass"), "pass")
        check(S("pass"), "pass")
        assert isinstance(unwrap(py("pass")), stmt_ast.Cmd)
        assert unwrap(py("pass")).source() == "pass"

    def test_lone_strings_are_string_atoms(self):
        assert unwrap(py("hello")) == Atom("hello")
        assert unwrap(py(42)) == Atom(42)
        assert unwrap(S("atom", "pass")) == Atom("pass")
        check(py.x + "pass", "x + 'pass'")

    def test_lone_heads_without_arguments(self):
        check(S("return"), "return")
        check(S("raise"), "raise")
        check(S("do"), "pass")
        check(S("yield"), "(yield)")

    def test_unknown_head_is_an_error(self):
        with pytest.raises(ValueError):
            S("no such head", 1)
        with pytest.raises(ValueError):
            S([], 1)

    def test_head_tables_do_not_overlap(self):
        assert not set(Expr._meta.sexpr_symbol_map) & set(Stmt._meta.sexpr_symbol_map)

    def test_dict_registration(self):
        node = to_expr({1: 2, "a": py.x})
        assert isinstance(node, Dict)
        check(node, "{1: 2, 'a': x}")
        check(py({1: 2}), "{1: 2}")
        check(S("dict", {1: 2}, (3, 4)), "{1: 2, 3: 4}")
        check(S("dict", (1, 2), S("dstar", py.d)), "{1: 2, **d}")
        assert Dict.from_items([(Atom(1), Atom(2))]) == Dict([Atom(1), Atom(2)])

    def test_containers(self):
        check(py([1, 2]), "[1, 2]")
        check(py((1, 2)), "(1, 2)")
        check(py({1, 2}), "{1, 2}")
        check(py([]), "[]")
        check(py(()), "()")
        check(S("tuple", 1), "(1,)")
        check(S("list", 1, py.x), "[1, x]")
        check(py(set()), "set()")
        check(S("list", S("star", py.a), 1), "[*a, 1]")
        assert to_expr([1, 2]) == expr_ast.List([Atom(1), Atom(2)])
        assert to_expr((1, 2)) == expr_ast.Tuple([Atom(1), Atom(2)])
        assert to_expr({1, 2}) == expr_ast.Set([Atom(1), Atom(2)])
        assert to_expr({1: 2}) == Dict([Atom(1), Atom(2)])


class TestNodeFixes:
    def test_starred_defaults_and_attribute(self):
        star = Starred(Name("x"))
        assert star.kwstar is False
        assert star.source() == "*x"
        dstar = Starred(Name("x"), kwstar=True)
        assert dstar.kwstar is True
        assert dstar.source() == "**x"
        dstar.kwstar = False
        assert dstar.kwstar is False
        assert dstar.copy().kwstar is False
        assert Starred(Name("x"), kwstar=True) == dstar.copy().__class__(
            Name("x"), kwstar=True
        )
        assert Starred(Name("x")) != Starred(Name("x"), kwstar=True)

    def test_attr_property_setter_and_defaults(self):
        class Holder:
            attrs = {}
            value = attr_property("value", 5)

        holder = Holder()
        assert holder.value == 5
        holder.value = 6
        assert holder.attrs == {"value": 6}

    def test_required_attributes(self):
        with pytest.raises(TypeError):
            expr_ast.GetAttr(Name("x"))

    def test_expr_index_and_comparison_op(self):
        name = lambda: Name("x")
        assert name().index(1) == GetItem(Name("x"), Atom(1))
        assert name().index(1).source() == "x[1]"
        assert name().comparison_op("<", Atom(2)).source() == "x < 2"
        assert name().comparison_op("<", Atom(2), Atom(3)).source() == "x < 2 < 3"
        assert name().call(1, y=2).source() == "x(1, y=2)"
        assert name().method("m", 1).source() == "x.m(1)"

    def test_arg_def_prints_default_once(self):
        assert ArgDef("x").source() == "x"
        assert ArgDef("x", default=Atom(1)).source() == "x=1"
        assert ArgDef("x", annotation=Name("int")).source() == "x: int"
        arg = ArgDef("x", default=Atom(1), annotation=Name("int"))
        assert arg.source() == "x: int = 1"

    def test_check_python_name(self):
        assert check_python_name("x") == "x"
        with pytest.raises(TypeError):
            check_python_name(1)
        with pytest.raises(ValueError):
            check_python_name("class")
        with pytest.raises(ValueError):
            check_python_name("a b")

    def test_block_separators_default(self):
        from ox.ast import ast_mixins

        assert ast_mixins.BlockMixin._meta.separators == ("", "")

    def test_all_exports(self):
        for name in [
            "ExprStmt",
            "Cmd",
            "ClassDef",
            "Assign",
            "AnnAssign",
            "Inplace",
            "If",
            "While",
            "For",
            "With",
            "Try",
            "Match",
            "Raise",
            "Assert",
            "Global",
            "Nonlocal",
            "Import",
            "ImportFrom",
            "TypeAlias",
        ]:
            assert name in stmt_ast.__all__, name
            assert hasattr(stmt_ast, name)

    def test_unary_operator_with_string_name(self):
        assert expr_ast.UnaryOp("-", Name("x")).source() == "-x"
        assert S("**", 2, 3, 2).source() == "2 ** 3 ** 2"
        assert S("-", 3).source() == "-3"
        assert S("+", 1, 2, 3).source() == "1 + 2 + 3"


class TestElif:
    def test_elif_from_list_and_block(self):
        node = S("if", py.a, [py.x], [S("if", py.b, [py.y], [py.z])])
        assert node.source() == "if a:\n    x\nelif b:\n    y\nelse:\n    z\n"
        node = S("if", py.a, [py.x], S("do", S("if", py.b, [py.y])))
        assert node.source() == "if a:\n    x\nelif b:\n    y\n"
        node = S("if", py.a, [py.x], S("if", py.b, [py.y]))
        assert node.source() == "if a:\n    x\nelif b:\n    y\n"

    def test_else_with_more_than_one_statement_is_not_elif(self):
        node = S("if", py.a, [py.x], [S("if", py.b, [py.y]), py.z])
        assert node.source() == ("if a:\n    x\nelse:\n    if b:\n        y\n    z\n")

    def test_long_chain(self):
        node = S(
            "if",
            py.a,
            [1],
            [S("if", py.b, [2], [S("if", py.c, [3], [4])])],
        )
        check(node, "if a:\n 1\nelif b:\n 2\nelif c:\n 3\nelse:\n 4")
        assert "elif c" in node.source()
        assert node.elif_stmt.elif_stmt is not None

    def test_nested_if_in_body_is_not_elif(self):
        node = S("if", py.a, [S("if", py.b, [1])])
        assert node.source() == "if a:\n    if b:\n        1\n"


class TestFunctionArguments:
    def test_structure(self):
        args = Arguments.from_spec(
            "a", "/", "b", S("keyword", "c", 1), "*r", "d", "**k"
        )
        assert [p.name for p in args.posonly.children] == ["a"]
        assert [p.name for p in args.args.children] == ["b", "c"]
        assert args.vararg.name == "r"
        assert [p.name for p in args.kwonly.children] == ["d"]
        assert args.kwarg.name == "k"
        assert args.args.children[1].default == Atom(1)
        assert args.source() == "a, /, b, c=1, *r, d, **k"

    def test_empty_groups_are_void(self):
        args = Arguments()
        assert isinstance(args.vararg, Void)
        assert isinstance(args.kwarg, Void)
        assert not args.posonly.children
        assert args.source() == ""

    def test_bare_star(self):
        args = Arguments.from_spec("a", "*", "b")
        assert args.source() == "a, *, b"

    def test_keyword_arguments_are_defaults(self):
        assert Arguments.from_spec("a", b=1).source() == "a, b=1"
        assert Arguments.from_spec("a", "*", b=1).source() == "a, *, b=1"

    def test_explicit_groups_with_annotations(self):
        args = S(
            "arguments",
            posonly=["a"],
            args=[S("arg", "b", default=Atom(1), annotation=py.int)],
            vararg=S("arg", "r", annotation=py.str),
            kwonly=[S("arg", "c", annotation=py.int)],
            kwarg=S("arg", "k"),
        )
        assert args.source() == "a, /, b: int = 1, *r: str, c: int, **k"
        fn = S("def", "f", args, ["pass"])
        check(fn, "def f(a, /, b: int = 1, *r: str, c: int, **k): pass")

    @pytest.mark.parametrize(
        "spec",
        [
            ["a=1", "b"],
            ["/"],
            ["a", "/", "/"],
            ["a", "*", "*r"],
            ["*"],
            ["**k", "a"],
            ["a", "a"],
        ],
    )
    def test_invalid_specs(self, spec):
        if spec == ["a=1", "b"]:
            with pytest.raises(ValueError):
                Arguments(args=[ArgDef("a", Atom(1)), ArgDef("b")])
        else:
            with pytest.raises(ValueError):
                Arguments.from_spec(*spec)

    def test_default_none_is_atom(self):
        arg = ArgDef("x", Atom(None))
        assert arg.source() == "x=None"
        assert ArgDef("x", None).source() == "x"

    def test_lambda_cannot_have_annotations(self):
        args = S("arguments", args=[S("arg", "x", annotation=py.int)])
        with pytest.raises(ValueError):
            S("lambda", args, 1)

    def test_def_accepts_legacy_tree(self):
        fn = Function(Name("f"), Tree("args", [Name("x")]), Block([]))
        assert fn.source() == "def f(x):\n    pass\n"


# ==============================================================================
# CONSTRUCTS
# ==============================================================================
x, y, z = py.x, py.y, py.z

EXPRESSIONS = [
    ("ternary", lambda: S("ternary", x, y, z), "y if x else z"),
    ("lambda", lambda: S("lambda", ["a", "b"], py.a + py.b), "lambda a, b: a + b"),
    ("lambda empty", lambda: S("lambda", [], 1), "lambda: 1"),
    (
        "lambda defaults",
        lambda: S("lambda", ["a", S("keyword", "b", 2), "*r", "**k"], py.a),
        "lambda a, b=2, *r, **k: a",
    ),
    (
        "lambda kwonly",
        lambda: S("lambda", ["a", "/", "*", S("keyword", "b", 1)], py.a),
        "lambda a, /, *, b=1: a",
    ),
    (
        "lambda from_args",
        lambda: expr_ast.Lambda.from_args(py.a + 1, "a"),
        "lambda a: a + 1",
    ),
    ("await", lambda: S("await", x), "await x"),
    ("await call", lambda: S("await", py.f(1)), "await f(1)"),
    ("await power", lambda: S("**", S("await", x), 2), "(await x) ** 2"),
    ("yield", lambda: S("yield", x), "(yield x)"),
    ("yield bare", lambda: S("yield"), "(yield)"),
    ("yield from", lambda: S("yield from", x), "(yield from x)"),
    ("walrus", lambda: S(":=", "n", 1), "(n := 1)"),
    ("walrus in call", lambda: py.f(S(":=", "n", 1)), "f((n := 1))"),
    ("attr", lambda: S("attr", x, "name"), "x.name"),
    ("index", lambda: S("index", x, 1), "x[1]"),
    ("index tuple", lambda: S("index", x, (1, 2)), "x[1, 2]"),
    ("index tuple one", lambda: S("index", x, (1,)), "x[1,]"),
    ("index empty tuple", lambda: S("index", x, ()), "x[()]"),
    ("slice", lambda: S("index", x, S("slice", 1, 2)), "x[1:2]"),
    ("slice step", lambda: S("index", x, S("slice", 1, 2, 3)), "x[1:2:3]"),
    ("slice open", lambda: S("index", x, S("slice", None)), "x[:]"),
    ("slice start", lambda: S("index", x, S("slice", 1)), "x[1:]"),
    ("slice stop", lambda: S("index", x, S("slice", None, 2)), "x[:2]"),
    ("slice step only", lambda: S("index", x, S("slice", None, None, 2)), "x[::2]"),
    (
        "slice none literal",
        lambda: S("index", x, S("slice", Atom(None), 2)),
        "x[None:2]",
    ),
    (
        "slices in tuple",
        lambda: S("index", x, (S("slice", 1, 2), S("slice", None, None, 3))),
        "x[1:2, ::3]",
    ),
    ("starred index", lambda: S("index", x, (S("star", y),)), "x[*y,]"),
    ("call", lambda: S("call", x, 1, 2), "x(1, 2)"),
    ("call kwargs", lambda: S("call", x, 1, k=2), "x(1, k=2)"),
    (
        "call stars",
        lambda: S(
            "call", x, "*", py.a, S("star", py.b), S("keyword", "k", 1), "**", py.c
        ),
        "x(*a, *b, k=1, **c)",
    ),
    ("call star names", lambda: S("call", x, "*a", "**k"), "x(*a, **k)"),
    ("call string args", lambda: S("call", x, "abc", "*"), None),
    (
        "call genexp",
        lambda: S("call", x, S("genexp", py.i, S("comp", "i", y))),
        "x((i for i in y))",
    ),
    ("fstring", lambda: S("fstring", "f'a{x}b'"), "f'a{x}b'"),
    ("fstring concat", lambda: S("fstring", "'a' f'{x}'"), "'a' f'{x}'"),
    ("fstring in expr", lambda: S("+", S("fstring", 'f"{x}"'), "s"), 'f"{x}" + "s"'),
    (
        "listcomp",
        lambda: S("listcomp", py.i * 2, S("comp", "i", x)),
        "[i * 2 for i in x]",
    ),
    (
        "listcomp ifs",
        lambda: S("listcomp", py.i, S("comp", "i", x, py.i > 1, py.i < 9)),
        "[i for i in x if i > 1 if i < 9]",
    ),
    (
        "listcomp two fors",
        lambda: S("listcomp", py.j, S("comp", "i", x), S("comp", "j", py.i, py.j)),
        "[j for i in x for j in i if j]",
    ),
    (
        "listcomp tuple target",
        lambda: S("listcomp", py.a, S("comp", ("a", "b"), x)),
        "[a for a, b in x]",
    ),
    ("setcomp", lambda: S("setcomp", py.i, S("comp", "i", x)), "{i for i in x}"),
    ("genexp", lambda: S("genexp", py.i, S("comp", "i", x)), "(i for i in x)"),
    (
        "dictcomp",
        lambda: S("dictcomp", py.k, py.v, S("comp", ("k", "v"), py.d.items())),
        "{k: v for k, v in d.items()}",
    ),
    (
        "async comp",
        lambda: S("listcomp", py.i, S("async comp", "i", x)),
        "[i async for i in x]",
    ),
    (
        "comp ternary iter",
        lambda: S("listcomp", py.i, S("comp", "i", S("ternary", x, y, z))),
        "[i for i in (y if x else z)]",
    ),
    (
        "comp lambda cond",
        lambda: S("listcomp", py.i, S("comp", "i", x, S("lambda", [], True))),
        "[i for i in x if (lambda: True)]",
    ),
    ("dict items", lambda: S("dict", (py.a, 1), ("k", 2)), "{a: 1, 'k': 2}"),
    ("empty dict", lambda: S("dict", {}), "{}"),
    ("set", lambda: S("set", 1, 2), "{1, 2}"),
    ("nested tuple", lambda: S("tuple", (1, 2), 3), "((1, 2), 3)"),
    ("numbers", lambda: S("tuple", 1.5, 2j, -3, 1e100), "(1.5, 2j, -3, 1e+100)"),
    ("strings", lambda: S("tuple", "a'b", b"x", ...), "('a\\'b', b'x', ...)"),
    ("none true false", lambda: S("tuple", None, True, False), "(None, True, False)"),
    ("inf", lambda: py(float("inf")) + 1, "float('inf') + 1"),
    ("negative atom power", lambda: S("**", -1, 2), "(-1) ** 2"),
    ("negative atom attr", lambda: py(-1).real, "(-1).real"),
    ("int attr", lambda: py(1).real, "(1).real"),
    ("int call", lambda: py(1)(2), "(1)(2)"),
    ("int index", lambda: py(1)[2], "(1)[2]"),
    ("star in tuple", lambda: S("tuple", S("star", y), 1), "(*y, 1)"),
]
EXPRESSIONS = [c for c in EXPRESSIONS if c[2] is not None]


@pytest.mark.parametrize(
    "name, build, expected", EXPRESSIONS, ids=[c[0] for c in EXPRESSIONS]
)
def test_expressions(name, build, expected):
    node = unwrap(build())
    source = node.source()
    wrapped = f"async def _():\n    _ = {source}"
    assert dump(wrapped) == dump(f"async def _():\n    _ = {expected}"), source
    copy = node.copy()
    assert copy == node
    assert copy.source() == source


def test_string_arguments_are_literals():
    node = S("call", x, "abc", "*", y)
    assert node.source() == "x('abc', *y)"


STATEMENTS = [
    ("expr stmt", lambda: S("do", py.f()), "f()"),
    ("assign", lambda: S("=", "x", 1), "x = 1"),
    ("assign multi", lambda: S("=", "a", "b", py.c, 1), "a = b = c = 1"),
    ("assign tuple", lambda: S("=", ("a", "b"), (1, 2)), "a, b = 1, 2"),
    (
        "assign starred",
        lambda: S("=", ("a", S("star", py.rest)), py.xs),
        "a, *rest = xs",
    ),
    ("assign attr", lambda: S("=", py.a.b, 1), "a.b = 1"),
    ("assign index", lambda: S("=", py.a[0], 1), "a[0] = 1"),
    ("assign yield", lambda: S("=", "a", S("yield", 1)), "a = (yield 1)"),
    ("annassign", lambda: S("annassign", "x", py.int), "x: int"),
    ("annassign value", lambda: S("annassign", "x", py.int, 1), "x: int = 1"),
    ("annassign attr", lambda: S("annassign", py.a.b, py.int, 1), "a.b: int = 1"),
    ("inplace", lambda: S("+=", "x", 1), "x += 1"),
    ("inplace pow", lambda: S("**=", "x", 2), "x **= 2"),
    ("inplace matmul", lambda: S("@=", "x", py.y), "x @= y"),
    ("return", lambda: S("def", "f", [], [S("return", 1)]), "def f():\n    return 1"),
    ("return bare", lambda: S("def", "f", [], [S("return")]), "def f():\n    return"),
    (
        "return tuple",
        lambda: S("def", "f", [], [S("return", (1, 2))]),
        "def f():\n    return 1, 2",
    ),
    ("raise", lambda: S("raise", py.E("x")), "raise E('x')"),
    ("raise from", lambda: S("raise", py.E, py.C), "raise E from C"),
    ("raise bare", lambda: S("raise"), "raise"),
    ("assert", lambda: S("assert", py.x), "assert x"),
    ("assert msg", lambda: S("assert", py.x, "bad"), "assert x, 'bad'"),
    ("del", lambda: S("del", py.x), "del x"),
    ("del many", lambda: S("del", py.x, py.y[0], py.z.a), "del x, y[0], z.a"),
    ("del str", lambda: S("del", "x"), "del x"),
    ("global", lambda: S("global", "a", "b"), "global a, b"),
    (
        "nonlocal",
        lambda: S("def", "f", [], [S("nonlocal", "a")]),
        "def f():\n    nonlocal a",
    ),
    ("import", lambda: S("import", "os"), "import os"),
    (
        "import many",
        lambda: S("import", "os.path", {"sys": "s"}),
        "import os.path, sys as s",
    ),
    ("import pair", lambda: S("import", ("numpy", "np")), "import numpy as np"),
    ("import expr", lambda: S("import", py.os.path), "import os.path"),
    ("from import", lambda: S("import from", "a.b", "c"), "from a.b import c"),
    (
        "from import alias",
        lambda: S("import from", py.getch, {"getche": "getchar"}),
        "from getch import getche as getchar",
    ),
    (
        "from import many",
        lambda: S("import from", "m", "a", ("b", "c"), "d"),
        "from m import a, b as c, d",
    ),
    ("from import star", lambda: S("import from", "m", "*"), "from m import *"),
    ("from relative", lambda: S("import from", "m", "a", level=2), "from ..m import a"),
    ("from dot", lambda: S("import from", None, "a", level=1), "from . import a"),
    ("type alias", lambda: S("type", "T", py.list[py.int]), "type T = list[int]"),
    ("pass", lambda: py("pass"), "pass"),
    (
        "if",
        lambda: S("if", py.a, [S("=", "x", 1)]),
        "if a:\n    x = 1",
    ),
    (
        "if else",
        lambda: S("if", py.a, [1], [2]),
        "if a:\n    1\nelse:\n    2",
    ),
    (
        "if elif else",
        lambda: S("if", py.a, [1], S("if", py.b, [2], [3])),
        "if a:\n    1\nelif b:\n    2\nelse:\n    3",
    ),
    ("if empty", lambda: S("if", py.a, []), "if a:\n    pass"),
    ("if else empty", lambda: S("if", py.a, [], []), "if a:\n    pass"),
    ("if none body", lambda: S("if", py.a), "if a:\n    pass"),
    ("if single stmt", lambda: S("if", py.a, S("=", "x", 1)), "if a:\n    x = 1"),
    (
        "if walrus",
        lambda: S("if", S(":=", "n", py.f()), ["pass"]),
        "if (n := f()):\n    pass",
    ),
    ("while", lambda: S("while", py.a, [S("+=", "x", 1)]), "while a:\n    x += 1"),
    (
        "while else",
        lambda: S("while", py.a, ["break"], [py.f()]),
        "while a:\n    break\nelse:\n    f()",
    ),
    ("while empty", lambda: S("while", True), "while True:\n    pass"),
    (
        "for",
        lambda: S("for", "i", py.range(3), [py.f(py.i)]),
        "for i in range(3):\n    f(i)",
    ),
    (
        "for tuple target",
        lambda: S("for", ("a", "b"), py.d.items(), ["continue"]),
        "for a, b in d.items():\n    continue",
    ),
    (
        "for else",
        lambda: S("for", "i", py.xs, ["break"], [py.g()]),
        "for i in xs:\n    break\nelse:\n    g()",
    ),
    ("for empty", lambda: S("for", "i", py.xs), "for i in xs:\n    pass"),
    (
        "for tuple iter",
        lambda: S("for", "i", (1, 2), []),
        "for i in (1, 2):\n    pass",
    ),
    (
        "async for",
        lambda: S("async def", "f", [], [S("async for", "i", py.xs, [py.g()])]),
        "async def f():\n    async for i in xs:\n        g()",
    ),
    ("with", lambda: S("with", py.a, [py.f()]), "with a:\n    f()"),
    (
        "with as",
        lambda: S("with", S("as", py.a, "b"), [py.f()]),
        "with a as b:\n    f()",
    ),
    (
        "with many",
        lambda: S("with", [S("as", py.a, "b"), py.c, S("as", py.d, ("e", "f"))], [1]),
        "with a as b, c, d as (e, f):\n    1",
    ),
    (
        "with tuple context",
        lambda: S("with", S("tuple", py.a, py.b), [1]),
        "with ((a, b)):\n    1",
    ),
    ("with empty", lambda: S("with", py.a), "with a:\n    pass"),
    (
        "async with",
        lambda: S("async def", "f", [], [S("async with", S("as", py.a, "b"), [1])]),
        "async def f():\n    async with a as b:\n        1",
    ),
    (
        "try except",
        lambda: S("try", [py.f()], [S("except", py.E, None, [py.g()])]),
        "try:\n    f()\nexcept E:\n    g()",
    ),
    (
        "try except as",
        lambda: S("try", [py.f()], [S("except", py.E, "e", [1])]),
        "try:\n    f()\nexcept E as e:\n    1",
    ),
    (
        "try except tuple",
        lambda: S("try", [1], [S("except", (py.A, py.B), "e", [2])]),
        "try:\n    1\nexcept (A, B) as e:\n    2",
    ),
    (
        "try bare except",
        lambda: S("try", [1], [S("except", None, None, [2])]),
        "try:\n    1\nexcept:\n    2",
    ),
    (
        "try full",
        lambda: S(
            "try",
            [1],
            [S("except", py.A, None, [2]), S("except", py.B, "b", [3])],
            [4],
            [5],
        ),
        "try:\n 1\nexcept A:\n 2\nexcept B as b:\n 3\nelse:\n 4\nfinally:\n 5",
    ),
    (
        "try finally",
        lambda: S("try", [1], [], None, [2]),
        "try:\n    1\nfinally:\n    2",
    ),
    (
        "try empty",
        lambda: S("try", [], [S("except", py.A, None, [])]),
        "try:\n    pass\nexcept A:\n    pass",
    ),
    (
        "try star",
        lambda: S("try*", [1], [S("except", py.A, "e", [2])]),
        "try:\n    1\nexcept* A as e:\n    2",
    ),
    (
        "def",
        lambda: S("def", "f", ["a", "b"], [S("return", py.a + py.b)]),
        "def f(a, b):\n    return a + b",
    ),
    (
        "def full",
        lambda: S(
            "def",
            py.f,
            ["a", "/", "b", S("keyword", "c", 1), "*r", "d", "**k"],
            [1],
            annotation=py.int,
            decorators=[py.d1, py.d2(1)],
        ),
        "@d1\n@d2(1)\ndef f(a, /, b, c=1, *r, d, **k) -> int:\n    1",
    ),
    (
        "def empty",
        lambda: S("def", "f", [], []),
        "def f():\n    pass",
    ),
    (
        "def kwargs only",
        lambda: S("def", "f", ["**k"], [1]),
        "def f(**k):\n    1",
    ),
    (
        "def bare star",
        lambda: S("def", "f", ["*", "a"], [1]),
        "def f(*, a):\n    1",
    ),
    (
        "async def",
        lambda: S(
            "async def", "f", ["a"], [S("await", py.g(py.a))], decorators=[py.deco]
        ),
        "@deco\nasync def f(a):\n    await g(a)",
    ),
    (
        "nested def",
        lambda: S(
            "def", "f", [], [S("def", "g", [], [S("return", 1)]), S("return", py.g)]
        ),
        "def f():\n    def g():\n        return 1\n    return g",
    ),
    (
        "generator def",
        lambda: S("def", "f", [], [S("yield", 1), S("yield from", py.g())]),
        "def f():\n    (yield 1)\n    (yield from g())",
    ),
    (
        "class",
        lambda: S("class", "C", [], [S("def", "m", ["self"], [])]),
        "class C:\n    def m(self):\n        pass",
    ),
    (
        "class bases",
        lambda: S("class", "C", [py.A, py.B], [1], keywords={"metaclass": py.M}),
        "class C(A, B, metaclass=M):\n    1",
    ),
    (
        "class stars",
        lambda: S("class", "C", ["*", py.bases, "**", py.kw], [1]),
        "class C(*bases, **kw):\n    1",
    ),
    (
        "class str bases",
        lambda: S("class", "C", ["A", S("keyword", "k", 1)], [1]),
        "class C(A, k=1):\n    1",
    ),
    (
        "class decorated",
        lambda: S("class", "C", [], [], decorators=[py.dataclass(frozen=True)]),
        "@dataclass(frozen=True)\nclass C:\n    pass",
    ),
    (
        "decorator expression",
        lambda: S("def", "f", [], [], decorators=[py.a.b[0](1)]),
        "@a.b[0](1)\ndef f():\n    pass",
    ),
    (
        "match",
        lambda: S(
            "match",
            py.x,
            S("case", 1, [py.a()]),
            S("case", "_", [py.b()]),
        ),
        "match x:\n    case 1:\n        a()\n    case _:\n        b()",
    ),
    (
        "match literals",
        lambda: S(
            "match",
            py.x,
            S("case", Atom("s"), [1]),
            S("case", None, [2]),
            S("case", True, [3]),
            S("case", -1, [4]),
            S("case", py.mod.CONST, [5]),
            S("case", S("pattern value", py.a.b.c), [6]),
            S("case", S("+", -1, 2j), [7]),
        ),
        "match x:\n case 's': 1\n case None: 2\n case True: 3\n case -1: 4\n"
        " case mod.CONST: 5\n case a.b.c: 6\n case -1 + 2j: 7",
    ),
    (
        "match capture guard",
        lambda: S("match", py.x, S("case", "y", [1], guard=py.y > 0)),
        "match x:\n    case y if y > 0:\n        1",
    ),
    (
        "match as or",
        lambda: S(
            "match",
            py.x,
            S("case", S("pattern or", 1, 2), [1]),
            S("case", S("pattern as", S("pattern or", 1, 2), "n"), [2]),
            S("case", S("pattern or", S("pattern as", 1, "a"), 2), [3]),
        ),
        "match x:\n case 1 | 2: 1\n case (1 | 2) as n: 2\n case (1 as a) | 2: 3",
    ),
    (
        "match sequence",
        lambda: S(
            "match",
            py.x,
            S("case", [1, "a", S("pattern star", "rest")], [1]),
            S("case", ["a", S("pattern star", None)], [2]),
            S("case", [], [3]),
            S("case", S("pattern seq", ["a"], "b"), [4]),
        ),
        "match x:\n case [1, a, *rest]: 1\n case [a, *_]: 2\n case []: 3\n"
        " case [[a], b]: 4",
    ),
    (
        "match mapping",
        lambda: S(
            "match",
            py.x,
            S("case", S("pattern map", (Atom("k"), "v"), (1, 2), rest="r"), [1]),
            S("case", S("pattern map", rest=None), [2]),
            S("case", S("pattern map", (py.a.b, "v")), [3]),
        ),
        "match x:\n case {'k': v, 1: 2, **r}: 1\n case {}: 2\n case {a.b: v}: 3",
    ),
    (
        "match class",
        lambda: S(
            "match",
            py.x,
            S("case", S("pattern class", py.Point, "a", 1, y="b"), [1]),
            S("case", S("pattern class", py.m.C), [2]),
            S("case", S("pattern class", py.P, k=S("pattern or", 1, 2)), [3]),
        ),
        "match x:\n case Point(a, 1, y=b): 1\n case m.C(): 2\n case P(k=1 | 2): 3",
    ),
    (
        "match tuple subject",
        lambda: S("match", (py.a, py.b), S("case", ["x", "y"], [1])),
        "match (a, b):\n    case [x, y]:\n        1",
    ),
    (
        "match empty case",
        lambda: S("match", py.x, S("case", "_", [])),
        "match x:\n    case _:\n        pass",
    ),
    (
        "do nested merge",
        lambda: S("do", S("do", S("=", "a", 1), S("=", "b", 2)), S("=", "c", 3)),
        "a = 1\nb = 2\nc = 3",
    ),
    (
        "block of plain values",
        lambda: S("if", py.a, [1, "pass", py.f(), None]),
        "if a:\n    1\n    pass\n    f()\n    None",
    ),
]


@pytest.mark.parametrize(
    "name, build, expected", STATEMENTS, ids=[c[0] for c in STATEMENTS]
)
def test_statements(name, build, expected):
    node = unwrap(build())
    source = node.source()
    assert dump(source) == dump(expected), source
    copy = node.copy()
    assert copy == node
    assert copy.source() == source


class TestBlocks:
    def test_empty_block_prints_pass(self):
        assert S("do").source() == "pass"
        assert Block([]).source() == "pass"
        node = S("def", "f", [], [])
        assert node.source() == "def f():\n    pass\n"

    def test_nested_blocks_have_no_blank_lines(self):
        node = S(
            "def",
            "f",
            [],
            [
                S("if", py.a, [S("for", "i", py.xs, [py.f()])], [py.g()]),
                S("while", py.b, [S("if", py.c, ["break"])]),
                S("return", 1),
            ],
        )
        assert node.source() == (
            "def f():\n"
            "    if a:\n"
            "        for i in xs:\n"
            "            f()\n"
            "    else:\n"
            "        g()\n"
            "    while b:\n"
            "        if c:\n"
            "            break\n"
            "    return 1\n"
        )

    def test_commands_are_indented(self):
        node = S("while", py.a, [S("if", py.b, ["break"]), "continue"])
        assert node.source() == "while a:\n    if b:\n        break\n    continue\n"

    def test_compound_statement_ends_with_a_single_line_break(self):
        node = S("if", py.a, [S("if", py.b, [1])])
        assert node.source().endswith("1\n")
        assert not node.source().endswith("\n\n")

    def test_block_flattens_nested_blocks(self):
        block = Block([Block([Atom(1), Atom(2)]), Atom(3), Block([])])
        assert [c.source() for c in block.children] == ["1", "2", "3"]

    def test_blocks_accept_plain_values(self):
        check(S("do", 1, "x", py.f(), [2, 3]), "1\n'x'\nf()\n2\n3")


def _binary(op):
    return (
        f"binary {op}",
        2,
        lambda a, b: S(op, a, b),
        lambda a, b: f"{a} {op} {b}",
    )


def _compare(op):
    return (
        f"compare {op}",
        2,
        lambda a, b: S(op, a, b),
        lambda a, b: f"{a} {op} {b}",
    )


def _unary(op):
    return (f"unary {op}", 1, lambda a: S(op, a), lambda a: f"{op} {a}")


KINDS = [
    *[_binary(op) for op in "+ - * / // % ** @ << >> & | ^".split()],
    *[
        _compare(op)
        for op in ["==", "!=", "<", "<=", ">", ">=", "is", "is not", "in", "not in"]
    ],
    *[_unary(op) for op in ["-", "+", "~", "not"]],
    ("and", 2, lambda a, b: S("and", a, b), lambda a, b: f"{a} and {b}"),
    ("or", 2, lambda a, b: S("or", a, b), lambda a, b: f"{a} or {b}"),
    (
        "and3",
        3,
        lambda a, b, c: S("and", a, b, c),
        lambda a, b, c: f"{a} and {b} and {c}",
    ),
    (
        "chain3",
        3,
        lambda a, b, c: S("<", a, b, c),
        lambda a, b, c: f"{a} < {b} < {c}",
    ),
    (
        "mixed chain",
        3,
        lambda a, b, c: S("compare", a, "in", b, "is not", c),
        lambda a, b, c: f"{a} in {b} is not {c}",
    ),
    (
        "ternary",
        3,
        lambda a, b, c: S("ternary", a, b, c),
        lambda a, b, c: f"{b} if {a} else {c}",
    ),
    ("lambda", 1, lambda a: S("lambda", [], a), lambda a: f"lambda: {a}"),
    (
        "lambda default",
        2,
        lambda a, b: S("lambda", [S("keyword", "p", a)], b),
        lambda a, b: f"lambda p={a}: {b}",
    ),
    ("await", 1, lambda a: S("await", a), lambda a: f"await {a}"),
    ("walrus", 1, lambda a: S(":=", "w", a), lambda a: f"(w := {a})"),
    ("yield", 1, lambda a: S("yield", a), lambda a: f"(yield {a})"),
    ("yield from", 1, lambda a: S("yield from", a), lambda a: f"(yield from {a})"),
    ("attr", 1, lambda a: S("attr", a, "m"), lambda a: f"{a}.m"),
    ("index", 2, lambda a, b: S("index", a, b), lambda a, b: f"{a}[{b}]"),
    (
        "slice",
        3,
        lambda a, b, c: S("index", a, S("slice", b, c)),
        lambda a, b, c: f"{a}[{b}:{c}]",
    ),
    ("call", 2, lambda a, b: S("call", a, b), lambda a, b: f"{a}({b})"),
    (
        "keyword",
        1,
        lambda a: S("call", py.f, S("keyword", "k", a)),
        lambda a: f"f(k={a})",
    ),
    ("star", 1, lambda a: S("call", py.f, S("star", a)), lambda a: f"f(*{a})"),
    ("dstar", 1, lambda a: S("call", py.f, S("dstar", a)), lambda a: f"f(**{a})"),
    ("tuple", 2, lambda a, b: S("tuple", a, b), lambda a, b: f"({a}, {b})"),
    ("list", 1, lambda a: S("list", a), lambda a: f"[{a}]"),
    ("dict", 2, lambda a, b: S("dict", (a, b)), lambda a, b: f"{{{a}: {b}}}"),
    ("dict star", 1, lambda a: S("dict", S("dstar", a)), lambda a: f"{{**{a}}}"),
    (
        "listcomp",
        3,
        lambda a, b, c: S("listcomp", a, S("comp", "i", b, c)),
        lambda a, b, c: f"[{a} for i in {b} if {c}]",
    ),
    (
        "dictcomp",
        2,
        lambda a, b: S("dictcomp", a, b, S("comp", "i", py.xs)),
        lambda a, b: f"{{{a}: {b} for i in xs}}",
    ),
]

LEAVES = [
    ("name", lambda: Name("n"), "n"),
    ("positive", lambda: Atom(1), "1"),
    ("negative", lambda: Atom(-1), "-1"),
    ("string", lambda: Atom("s"), "'s'"),
]


FLAT_CHAINS = {"and": {"and", "and3"}, "and3": {"and", "and3"}, "or": {"or"}}


def _wrap_source(source):
    return f"async def _():\n    _ = {source}"


@pytest.mark.parametrize("kind", KINDS, ids=[k[0] for k in KINDS])
def test_precedence_of_nested_operators(kind):
    """
    Each kind of expression with each kind (and leaf) nested at all positions.

    The expected source parenthesizes all operands, so it only depends on the
    structure of the tree.
    """
    _, arity, build, text = kind
    inners = [*KINDS, *LEAVES]
    failures = []
    for pos in range(arity):
        for inner in inners:
            if len(inner) == 4:
                _, inner_arity, inner_build, inner_text = inner
                args = [Name(f"n{i}") for i in range(inner_arity)]
                node = inner_build(*args)
                inner_src = inner_text(*(f"n{i}" for i in range(inner_arity)))
            else:
                node = inner[1]()
                inner_src = inner[2]
            operands = [Name(f"o{i}") for i in range(arity)]
            operands[pos] = unwrap(node)
            sources = [f"o{i}" for i in range(arity)]
            sources[pos] = f"({inner_src})"
            tree = unwrap(build(*operands))
            expected = text(*sources)
            if pos == 0 and kind[0] in FLAT_CHAINS and inner[0] in FLAT_CHAINS[kind[0]]:
                # a left-nested chain of the same operator is printed flat
                sources[0] = inner_src
                expected = text(*sources)
            if dump(_wrap_source(tree.source())) != dump(_wrap_source(expected)):
                failures.append((inner[0], pos, tree.source(), expected))
    assert not failures, "\n".join(map(str, failures))


class TestPrecedenceExamples:
    def test_associativity(self):
        check(S("-", S("-", 1, 2), 3), "1 - 2 - 3")
        check(S("-", 1, S("-", 2, 3)), "1 - (2 - 3)")
        check(S("**", S("**", 2, 3), 4), "(2 ** 3) ** 4")
        check(S("**", 2, S("**", 3, 4)), "2 ** 3 ** 4")
        check(S("/", 1, S("*", 2, 3)), "1 / (2 * 3)")
        check(S("*", S("/", 1, 2), 3), "1 / 2 * 3")

    def test_unary_and_power(self):
        check(S("-", S("**", py.x, 2)), "-x ** 2")
        check(S("**", S("-", py.x), 2), "(-x) ** 2")
        check(S("**", 2, S("-", py.x)), "2 ** -x")
        check(S("not", S("not", py.x)), "not not x")
        check(S("-", S("-", py.x)), "- -x")
        check(S("not", py.a == py.b), "not a == b")
        check(S("and", S("not", py.a), py.b), "not a and b")

    def test_pythonic_examples(self):
        x = py.x
        check((x + 1) * 2, "(x + 1) * 2")
        check(2 * (x + 1), "2 * (x + 1)")
        check(2 * (-x), "2 * -x")
        check((x + 1) + 2, "x + 1 + 2")
        check(py.f(x), "f(x)")
        check(py.f(42), "f(42)")
        check(py.f(x, opt="bar"), "f(x, opt='bar')")
        check(py.f(opt="bar"), "f(opt='bar')")
        check(py.f(), "f()")
        check((x + py.y).method(), "(x + y).method()")


class TestFreeVars:
    def test_expressions(self):
        assert unwrap(py.x + py.y * 2).free_vars() == {"x", "y"}
        assert unwrap(py.f(py.x, k=py.y)).free_vars() == {"f", "x", "y"}
        assert unwrap(py.x.attr[py.i]).free_vars() == {"x", "i"}
        assert unwrap(S("ternary", py.a, py.b, py.c)).free_vars() == {"a", "b", "c"}
        assert unwrap(py.x + py.y).free_vars(exclude={"x"}) == {"y"}
        assert unwrap(py.x).free_vars(include={"z"}) == {"x", "z"}
        assert unwrap(S("fstring", "f'{x}'")).free_vars() == set()

    def test_lambda(self):
        node = S("lambda", ["a", "b"], py.a + py.b + py.c)
        assert node.free_vars() == {"c"}
        node = S("lambda", ["a", S("keyword", "b", py.d)], py.a + py.e)
        assert node.free_vars() == {"d", "e"}
        node = S("lambda", ["*r", "**k"], py.r + py.k + py.o)
        assert node.free_vars() == {"o"}
        node = S("lambda", ["a"], S("lambda", ["b"], py.a + py.b + py.c))
        assert node.free_vars() == {"c"}

    def test_comprehensions(self):
        node = S("listcomp", py.i + py.k, S("comp", "i", py.xs, py.i > py.m))
        assert node.free_vars() == {"k", "xs", "m"}
        node = S("dictcomp", py.a, py.b, S("comp", ("a", "b"), py.d.items()))
        assert node.free_vars() == {"d"}
        # The first iterable belongs to the outer scope
        node = S("listcomp", py.i, S("comp", "i", py.i))
        assert node.free_vars() == {"i"}
        # The next ones see the previous targets
        node = S("genexp", py.j, S("comp", "i", py.xs), S("comp", "j", py.i))
        assert node.free_vars() == {"xs"}
        node = S("setcomp", py.i, S("comp", "i", py.xs), S("comp", "j", py.ys))
        assert node.free_vars() == {"xs", "ys"}

    def test_function(self):
        node = S(
            "def",
            "f",
            ["a", S("keyword", "b", py.default)],
            [
                S("=", "local", py.a + py.g),
                S("return", py.local + py.b + py.h),
            ],
            annotation=py.Ret,
            decorators=[py.deco],
        )
        assert node.free_vars() == {"default", "g", "h", "Ret", "deco"}

    def test_function_binds_its_name_in_the_enclosing_block(self):
        block = S("do", S("def", "f", [], [S("return", 1)]), py.f())
        assert block.free_vars() == set()

    def test_function_parameter_annotations(self):
        args = S(
            "arguments", args=[S("arg", "a", annotation=py.A)], kwarg=S("arg", "k")
        )
        node = S("def", "f", args, [S("return", py.a)])
        assert node.free_vars() == {"A"}

    def test_global_and_nonlocal(self):
        node = S("def", "f", [], [S("global", "g"), S("=", "g", 1), py.g])
        assert node.free_vars() == {"g"}
        inner = S("def", "inner", [], [S("nonlocal", "n"), S("+=", "n", 1)])
        node = S("def", "outer", [], [S("=", "n", 0), inner])
        assert node.free_vars() == set()

    def test_nested_functions(self):
        node = S(
            "def",
            "f",
            ["a"],
            [
                S("def", "g", ["b"], [S("return", py.a + py.b + py.c)]),
                S("return", py.g),
            ],
        )
        assert node.free_vars() == {"c"}

    def test_class(self):
        node = S(
            "class",
            "C",
            [py.Base],
            [
                S("=", "x", py.y),
                S("def", "m", ["self"], [S("return", py.self.x + py.z)]),
            ],
            decorators=[py.deco],
        )
        assert node.free_vars() == {"Base", "y", "z", "deco"}

    def test_statements_bind_names(self):
        block = S(
            "do",
            S("=", "a", py.b),
            S("for", "i", py.xs, [S("+=", "s", py.i)]),
            S("with", S("as", py.open(py.p), "fh"), [py.fh.read()]),
            S("try", [py.risky()], [S("except", py.Err, "e", [py.e])]),
            S("import", "os", {"sys": "s"}),
            S("import from", "m", "name", ("n2", "alias")),
            S("annassign", "ann", py.T),
            S("match", py.subject, S("case", S("pattern as", py.Q, "cap"), [py.cap])),
            py.os.path + py.s + py.name + py.alias + py.ann,
        )
        assert block.free_vars() == {
            "b",
            "xs",
            "open",
            "p",
            "risky",
            "Err",
            "T",
            "subject",
            "Q",
        }

    def test_walrus_binds_target(self):
        assert unwrap(S("+", S(":=", "n", py.f()), 1)).free_vars() == {"f"}


class TestSimplify:
    def test_nodes_with_children_trees(self):
        assert unwrap(py.f(py(40) + 2)).simplify().source() == "f(42)"
        node = S("listcomp", py.i + S("+", 1, 2), S("comp", "i", py.x))
        assert node.simplify().source() == "[i + 3 for i in x]"
        node = S("call", py.f, S("keyword", "k", S("+", 1, 2)))
        assert node.simplify().source() == "f(k=3)"
