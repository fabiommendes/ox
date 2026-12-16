"""
Tests for ox/target/python/sexpr_data.py: nodes as plain data.

Every snippet of the parser and grammar tests must survive the round trip
node -> data -> node, the data must have only plain values and every node class
must be covered.
"""

import pytest

from ox.ast import Tree
from ox.target.python import (
    S,
    py,
    unwrap,
    parse,
    from_sexpr,
    to_sexpr,
    SexprError,
    Atom,
    Expr,
    Stmt,
    Name,
    Block,
    Void,
)
from ox.target.python.fluent import If, Return
from test_python_grammar import POSITIVE, cases, source_of

PLAIN = (type(None), type(...), bool, int, float, complex, str, bytes)


def check_plain(data, where="data"):
    """The data has only tuples, lists, dicts with str keys and plain values."""
    if isinstance(data, tuple):
        assert data and isinstance(data[0], str), where
        for i, item in enumerate(data[1:], 1):
            if isinstance(item, dict) and i == len(data) - 1:
                check_plain(item, where)
            else:
                check_plain(item, f"{where}[{i}]")
    elif isinstance(data, list):
        for i, item in enumerate(data):
            check_plain(item, f"{where}[{i}]")
    elif isinstance(data, dict):
        for key, value in data.items():
            assert isinstance(key, str), where
            check_plain(value, f"{where}[{key!r}]")
    else:
        assert type(data) in PLAIN, f"{where}: {type(data).__name__}"


def walk(node):
    """All nodes of a tree, including the ones in Tree children."""
    yield node
    for child in node.children:
        if isinstance(child, Tree):
            for sub in child.children:
                yield from walk(sub)
        else:
            yield from walk(child)


def check_round_trip(node):
    data = node.to_sexpr()
    check_plain(data)
    new = from_sexpr(data)
    assert new == node, data
    assert new is not node and new.parent is None
    assert new.source() == node.source()
    assert new.to_sexpr() == data
    return data


# ------------------------------------------------------------------------------
# Round trip
# ------------------------------------------------------------------------------


@pytest.mark.parametrize("src", cases(POSITIVE))
def test_round_trip_of_the_grammar_snippets(src):
    check_round_trip(parse(source_of(src)))


def test_the_data_of_a_wrapped_node_and_of_a_builder():
    assert to_sexpr(py.x + 1) == ("+", ("name", "x"), 1)
    builder = If(py.c)(Return(1))
    assert to_sexpr(builder) == ("if", ("name", "c"), [("return", 1)])
    assert to_sexpr(unwrap(py.x)) == ("name", "x")


def test_the_method_is_on_nodes_and_not_on_wrappers():
    assert unwrap(py.x + 1).to_sexpr() == ("+", ("name", "x"), 1)
    assert isinstance(py.x.to_sexpr, type(py.x))  # attribute access


# ------------------------------------------------------------------------------
# Every class
# ------------------------------------------------------------------------------

#: One snippet that has a node of the class. Classes that no source creates have
#: an expression that builds them.
EXAMPLES = {
    "Atom": "1",
    "Name": "x",
    "FString": "f'{x}'",
    "Void": "return",
    "Compare": "a < b",
    "And": "a and b",
    "Or": "a or b",
    "UnaryOp": "-a",
    "BinOp": "a + b",
    "Starred": "f(*a, **b)",
    "As": "S('as', py.x, py.y)",
    "Keyword": "f(a=1)",
    "GetAttr": "a.b",
    "GetItem": "a[0]",
    "Slice": "a[1:2]",
    "Call": "f()",
    "Await": "await x",
    "Yield": "(yield x)",
    "YieldFrom": "(yield from x)",
    "Walrus": "(x := 1)",
    "Ternary": "a if b else c",
    "ArgDef": "def f(a): pass",
    "Arguments": "lambda: 0",
    "Lambda": "lambda: 0",
    "Tuple": "(1, 2)",
    "List": "[1]",
    "Set": "{1}",
    "Dict": "{1: 2}",
    "Comprehension": "[x for x in y]",
    "ListComp": "[x for x in y]",
    "SetComp": "{x for x in y}",
    "GeneratorExp": "(x for x in y)",
    "DictComp": "{x: y for x in z}",
    "ExprStmt": "x\ny",
    "Return": "return 1",
    "Cmd": "pass",
    "Del": "del x",
    "Assign": "x = 1",
    "AnnAssign": "x: int = 1",
    "Inplace": "x += 1",
    "Raise": "raise E",
    "Assert": "assert x",
    "Global": "global x",
    "Nonlocal": "nonlocal x",
    "Alias": "import a",
    "Import": "import a",
    "ImportFrom": "from a import b",
    "TypeAlias": "type X = int",
    "Block": "x\ny",
    "Function": "def f(): pass",
    "ClassDef": "class C: pass",
    "If": "if x: pass",
    "While": "while x: pass",
    "For": "for x in y: pass",
    "WithItem": "with a as b: pass",
    "With": "with a: pass",
    "ExceptHandler": "try: pass\nexcept E: pass",
    "Try": "try: pass\nfinally: pass",
    "MatchCase": "match x:\n case 1: pass",
    "Match": "match x:\n case 1: pass",
    "MatchValue": "match x:\n case 1: pass",
    "MatchAs": "match x:\n case y: pass",
    "MatchOr": "match x:\n case 1 | 2: pass",
    "MatchSequence": "match x:\n case [1]: pass",
    "MatchStar": "match x:\n case [*a]: pass",
    "MatchMapping": "match x:\n case {1: a}: pass",
    "MatchClass": "match x:\n case C(a, b=1): pass",
    "TypeVarDef": "def f[T](): pass",
    "TypeVarTupleDef": "def f[*T](): pass",
    "ParamSpecDef": "def f[**T](): pass",
}


def concrete_classes():
    return {c.__name__: c for root in (Expr, Stmt) for c in root._meta.subclasses}


def test_every_node_class_has_an_example():
    assert set(concrete_classes()) == set(EXAMPLES)


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_every_class_round_trips_with_its_own_data(name):
    source = EXAMPLES[name]
    node = S(*[source], parse=True) if not source.startswith("S(") else eval(source)
    node = unwrap(node)
    found = [n for n in walk(node) if type(n) is concrete_classes()[name]]
    assert found, f"no {name} in {source!r}"
    for item in found:
        check_round_trip(item.copy())
    check_round_trip(node)


# ------------------------------------------------------------------------------
# Exact data
# ------------------------------------------------------------------------------

X = ("name", "x")
DATA = [
    # expressions
    ("x + 1", ("+", X, 1)),
    ("-x", ("-", X)),
    ("not x", ("not", X)),
    ("a + b + c", ("+", ("+", ("name", "a"), ("name", "b")), ("name", "c"))),
    ("a ** b ** c", ("**", ("name", "a"), ("**", ("name", "b"), ("name", "c")))),
    ("a and b and c", ("and", ("and", ("name", "a"), ("name", "b")), ("name", "c"))),
    ("a < b < c", ("<", ("name", "a"), ("name", "b"), ("name", "c"))),
    ("a < b == c", ("compare", ("name", "a"), "<", ("name", "b"), "==", ("name", "c"))),
    ("a is not b", ("is not", ("name", "a"), ("name", "b"))),
    ("'text'", "text"),
    ("None", None),
    ("1.5", 1.5),
    ("2j", 2j),
    ("b'x'", b"x"),
    ("...", ...),
    ("True", True),
    ("'pass'", ("atom", "pass")),
    ("f'{x}'", ("fstring", "f'{x}'")),
    ("x.y", ("attr", X, "y")),
    ("x[0]", ("index", X, 0)),
    ("x[1:2]", ("index", X, ("slice", 1, 2))),
    ("x[:n]", ("index", X, ("slice", ("void",), ("name", "n")))),
    ("x[::2]", ("index", X, ("slice", ("void",), ("void",), 2))),
    (
        "f(x, *a, k=1, **b)",
        (
            "call",
            ("name", "f"),
            X,
            ("star", ("name", "a")),
            ("keyword", "k", 1),
            ("dstar", ("name", "b")),
        ),
    ),
    ("a if c else b", ("ternary", ("name", "c"), ("name", "a"), ("name", "b"))),
    ("(x := 1)", (":=", X, 1)),
    ("await x", ("await", X)),
    ("(yield)", ("yield",)),
    ("(yield x)", ("yield", X)),
    ("(yield from x)", ("yield from", X)),
    ("(1, x)", ("tuple", 1, X)),
    ("[]", ("list",)),
    ("{1}", ("set", 1)),
    ("{1: 2, **x}", ("dict", [1, 2], ("dstar", X))),
    ("lambda: 0", ("lambda", [], 0)),
    (
        "lambda a, /, b=1, *c, d, **e: 0",
        ("lambda", ["a", "/", ("arg", "b", 1), "*c", "d", "**e"], 0),
    ),
    ("[x for x in y if x]", ("listcomp", X, ("comp", X, ("name", "y"), X))),
    ("{x for x in y}", ("setcomp", X, ("comp", X, ("name", "y")))),
    (
        "{k: v async for k, v in y}",
        (
            "dictcomp",
            ("name", "k"),
            ("name", "v"),
            ("async comp", ("tuple", ("name", "k"), ("name", "v")), ("name", "y")),
        ),
    ),
    ("(x for x in y)", ("genexp", X, ("comp", X, ("name", "y")))),
    # statements
    ("return x + 1", ("return", ("+", X, 1))),
    ("return", ("return",)),
    ("return None", ("return", None)),
    ("pass", ("pass",)),
    ("raise E from e", ("raise", ("name", "E"), ("name", "e"))),
    ("assert x, 'm'", ("assert", X, "m")),
    ("del x", ("del", X)),
    ("global a, b", ("global", "a", "b")),
    ("nonlocal a", ("nonlocal", "a")),
    ("a = b = 1", ("=", ("name", "a"), ("name", "b"), 1)),
    ("x += 1", ("+=", X, 1)),
    ("x: int", ("annassign", X, ("name", "int"))),
    ("x: int = 1", ("annassign", X, ("name", "int"), 1)),
    ("import os, a.b as c", ("import", "os", ("alias", "a.b", "c"))),
    ("from a import b as c, d", ("import from", "a", ("alias", "b", "c"), "d")),
    ("from ..a import *", ("import from", "a", "*", {"level": 2})),
    ("from . import a", ("import from", None, "a", {"level": 1})),
    (
        "type X[T] = list[T]",
        (
            "type",
            "X",
            ("index", ("name", "list"), ("name", "T")),
            {"type_params": [("typevar", "T")]},
        ),
    ),
    ("if x:\n    pass\nelse:\n    y", ("if", X, [("pass",)], [("name", "y")])),
    ("if x:\n    'doc'", ("if", X, ["doc"])),
    ("while x:\n    break\nelse:\n    pass", ("while", X, [("break",)], [("pass",)])),
    ("async for x in y:\n    pass", ("async for", X, ("name", "y"), [("pass",)])),
    (
        "with a, b as c:\n    pass",
        ("with", [("name", "a"), ("as", ("name", "b"), ("name", "c"))], [("pass",)]),
    ),
    (
        "try:\n    a\nexcept:\n    b\nexcept E:\n    c\nexcept E as e:\n    d\n"
        "else:\n    e\nfinally:\n    f",
        (
            "try",
            [("name", "a")],
            [
                ("except", [("name", "b")]),
                ("except", ("name", "E"), [("name", "c")]),
                ("except", ("name", "E"), "e", [("name", "d")]),
            ],
            [("name", "e")],
            [("name", "f")],
        ),
    ),
    (
        "try:\n    a\nexcept* E:\n    b",
        ("try*", [("name", "a")], [("except", ("name", "E"), [("name", "b")])]),
    ),
    ("try:\n    a\nfinally:\n    b", ("try", [("name", "a")], [], [], [("name", "b")])),
    (
        "def f(a, b=1, *, c: int, **k) -> int:\n    return a",
        (
            "def",
            "f",
            [
                "a",
                ("arg", "b", 1),
                "*",
                ("arg", "c", {"annotation": ("name", "int")}),
                "**k",
            ],
            [("return", ("name", "a"))],
            {"annotation": ("name", "int")},
        ),
    ),
    (
        "def f(*a: int): pass",
        (
            "def",
            "f",
            ("arguments", {"vararg": ("arg", "a", {"annotation": ("name", "int")})}),
            [("pass",)],
        ),
    ),
    (
        "@d\n@m.n(1)\nasync def f[T](): pass",
        (
            "async def",
            "f",
            [],
            [("pass",)],
            {
                "decorators": [
                    ("name", "d"),
                    ("call", ("attr", ("name", "m"), "n"), 1),
                ],
                "type_params": [("typevar", "T")],
            },
        ),
    ),
    (
        "@d\nclass C[T](A, k=1, *b):\n    x",
        (
            "class",
            "C",
            [("name", "A"), ("keyword", "k", 1), ("star", ("name", "b"))],
            [("name", "x")],
            {"decorators": [("name", "d")], "type_params": [("typevar", "T")]},
        ),
    ),
    (
        "match x:\n    case 1 if y:\n        pass\n    case _:\n        pass",
        (
            "match",
            X,
            ("case", ("pattern value", 1), [("pass",)], {"guard": ("name", "y")}),
            ("case", ("pattern as",), [("pass",)]),
        ),
    ),
    (
        "match x:\n case a: pass\n case [1, *r, *_]: pass\n case 1 | b as c: pass",
        (
            "match",
            X,
            ("case", ("pattern as", "a"), [("pass",)]),
            (
                "case",
                (
                    "pattern seq",
                    ("pattern value", 1),
                    ("pattern star", "r"),
                    ("pattern star",),
                ),
                [("pass",)],
            ),
            (
                "case",
                (
                    "pattern as",
                    ("pattern or", ("pattern value", 1), ("pattern as", "b")),
                    "c",
                ),
                [("pass",)],
            ),
        ),
    ),
    (
        "match x:\n case {1: a, **r}: pass\n case C.D(a, k=b): pass",
        (
            "match",
            X,
            (
                "case",
                ("pattern map", [1, ("pattern as", "a")], {"rest": "r"}),
                [("pass",)],
            ),
            (
                "case",
                (
                    "pattern class",
                    ("attr", ("name", "C"), "D"),
                    ("pattern as", "a"),
                    {"k": ("pattern as", "b")},
                ),
                [("pass",)],
            ),
        ),
    ),
    (
        "def f[T: int = str, *U = *V, **P = [int]](): pass",
        (
            "def",
            "f",
            [],
            [("pass",)],
            {
                "type_params": [
                    ("typevar", "T", ("name", "int"), {"default": ("name", "str")}),
                    ("typevartuple", "U", {"default": ("star", ("name", "V"))}),
                    ("paramspec", "P", {"default": ("list", ("name", "int"))}),
                ]
            },
        ),
    ),
]


@pytest.mark.parametrize("src, data", DATA, ids=[d[0][:30] for d in DATA])
def test_exact_data(src, data):
    node = parse(src + "\n")
    assert node.to_sexpr() == data
    assert from_sexpr(data) == node


def test_a_block_and_the_standalone_forms():
    node = parse("x\ny = 1\n'doc'\n'pass'")
    assert node.to_sexpr() == (
        "do",
        X,
        ("=", ("name", "y"), 1),
        "doc",
        ("atom", "pass"),
    )
    assert Block().to_sexpr() == ("do",)
    assert from_sexpr(("do",)) == Block()
    expr_stmt = node.children[0]
    assert expr_stmt.to_sexpr() == ("expr", X)
    with_item = S("with", [S("as", py.a, py.b)], [1]).items.children[0]
    assert with_item.to_sexpr() == ("withitem", ("name", "a"), ("name", "b"))
    assert from_sexpr(with_item.to_sexpr()) == with_item
    assert Block([]).to_sexpr() == ("do",)
    args = unwrap(S("lambda", ["a", "*b"], 0)).args
    assert args.to_sexpr() == ("arguments", {"args": ["a"], "vararg": "b"})
    assert from_sexpr(args.to_sexpr()) == args
    assert Void().to_sexpr() == ("void",)


def test_equal_nodes_have_equal_data():
    # A comparison chain written by hand has a single operator instead of a list
    assert S("<", py.a, py.b, py.c) == S("compare", py.a, "<", py.b, "<", py.c)
    one = unwrap(S("<", py.a, py.b, py.c)).to_sexpr()
    two = unwrap(S("compare", py.a, "<", py.b, "<", py.c)).to_sexpr()
    assert one == two == ("<", ("name", "a"), ("name", "b"), ("name", "c"))


def test_the_string_literals_that_are_heads():
    for text in ["pass", "break", "continue", "return", "raise", "yield", "do"]:
        node = Atom(text)
        assert node.to_sexpr() == ("atom", text)
        assert from_sexpr(node.to_sexpr()) == node
    assert from_sexpr("pass") == Atom("pass")
    assert from_sexpr([("atom", "pass"), "pass"]).children[0].expr == Atom("pass")
    assert from_sexpr(["pass"]) == S("do", "pass")


def test_a_tuple_in_the_data_is_never_a_tuple_display():
    assert from_sexpr(("tuple", 1, 2)) == parse("(1, 2)")
    with pytest.raises(SexprError):
        from_sexpr(("return", (1, 2)))


# ------------------------------------------------------------------------------
# Input forms
# ------------------------------------------------------------------------------


def test_data_with_nodes_and_wrapped_nodes():
    node = from_sexpr(("+", py.x, ("*", unwrap(py.y), 2)))
    assert node == parse("x + y * 2")
    source = unwrap(py.x)
    from_sexpr(("return", source))
    assert source.parent is None
    assert from_sexpr(py["x + 1"]) == parse("x + 1")
    assert from_sexpr(("if", py.c, [py.f(), unwrap(py["y = 1"])])) == parse(
        "if c:\n    f()\n    y = 1\n"
    )
    builder = If(py.c)(Return(1))
    assert from_sexpr(("do", builder)).source() == "if c:\n    return 1\n"


def test_s_spellings_are_accepted():
    assert from_sexpr(("=", "x", 1)) == parse("x = 1")  # a str target is a name
    assert from_sexpr(("-", 1, 2, 3)) == parse("1 - 2 - 3")
    assert from_sexpr(("and", 1, 2, 3)) == parse("1 and 2 and 3")
    assert from_sexpr(("del", "a", "b")) == parse("del a, b")
    assert from_sexpr(("def", "f", [Name("a")], ["pass"])) == parse("def f(a): pass")
    assert from_sexpr(("def", "f", ("arguments", {"args": ["a"]}), ["pass"])) == parse(
        "def f(a): pass"
    )


def test_a_top_level_list_is_a_block():
    assert from_sexpr([("pass",), X]) == parse("pass\nx")


# ------------------------------------------------------------------------------
# Errors
# ------------------------------------------------------------------------------

ERRORS = [
    (("foo", 1), "data[0]: unknown head 'foo'"),
    (("retrn",), "did you mean 'return'"),
    (("let", "x", 1), "use '='"),
    ((), "must be a str, got an empty tuple"),
    ((1, 2), "data: the head of an S-expression must be a str, got int"),
    (("return", ("foo",)), "data[1][0]: unknown head 'foo'"),
    (("if", X), "data: 'if' takes 2 to 3 arguments, got 1"),
    (("return", 1, 2), "data: 'return' takes 0 to 1 arguments, got 2"),
    (("attr", X), "data: 'attr' takes 2 arguments, got 1"),
    (("pass", 1), "data: 'pass' takes 0 arguments, got 1"),
    (("return", [1]), "data[1]: expected a value or an S-expression, got list"),
    (("tuple", {"a": 1}, 1), "data[1]: expected a value or an S-expression, got dict"),
    (("return", ("return",)), "data[1]: expected an expression, got Return node"),
    (("if", X, ("pass",)), "data[2]: expected a list, got tuple"),
    (("if", X, [("name", 1)]), "data[2][0][1]: expected a name (a str), got int"),
    (("if", X, [("return", [1])]), "data[2][0][1]: expected a value"),
    (("return", {1}), "data[1]: cannot convert set"),
    (("return", None, {"x": 1}), "data[2]: 'return' takes no options"),
    (("def", "f", [], [], {"foo": 1}), "data[4]['foo']: unknown option 'foo'"),
    (("import from", "a", "b", {"level": "1"}), "data[3]['level']: expected an int"),
    (("def", "f", ["a", "a"], []), "data: cannot create 'def': duplicate parameter"),
    (("compare", 1, "<"), "data: 'compare' takes operands and operators in turn"),
    (("compare", 1, "<>", 2), "data: cannot create 'compare': invalid operator"),
    (("dict", [1]), "data[1]: expected a pair, got 1 items"),
    (("dict", ("star", 1)), "data[1]: expected a [key, value] pair"),
    (("try", [], [("pass",)]), "data[2][0]: expected an except clause, got Cmd node"),
    (
        ("def", "f", ["a"], [], {"decorators": 1}),
        "data[4]['decorators']: expected a list",
    ),
    (("pattern as", ("name", "x"), "y"), "data[1]: expected a pattern, got Name node"),
    ({"a": 1}, "got dict"),
    (object(), "cannot convert object"),
]


@pytest.mark.parametrize(
    "data, message", ERRORS, ids=[str(i) for i in range(len(ERRORS))]
)
def test_errors_say_where(data, message):
    with pytest.raises(SexprError) as info:
        from_sexpr(data)
    if message:
        assert message in str(info.value)
    assert isinstance(info.value, ValueError)
    assert str(info.value).startswith(info.value.path)


# ------------------------------------------------------------------------------
# Manipulation
# ------------------------------------------------------------------------------

FOLD = {"+": int.__add__, "-": int.__sub__, "*": int.__mul__}


def fold(data):
    """Constant folding on data."""
    if isinstance(data, tuple):
        head, *args = data
        args = [fold(a) for a in args]
        if head in FOLD and len(args) == 2 and all(type(a) is int for a in args):
            return FOLD[head](*args)
        return (head, *args)
    if isinstance(data, list):
        return [fold(x) for x in data]
    return data


def rename(data, old, new):
    """Rename a variable. Names are ('name', x) in expressions."""
    if data == ("name", old):
        return ("name", new)
    if isinstance(data, tuple):
        return tuple(rename(x, old, new) for x in data)
    if isinstance(data, list):
        return [rename(x, old, new) for x in data]
    return data


def test_constant_folding_on_data():
    node = parse("y = x * (2 + 3 * 4) - (10 - 4)\n")
    folded = from_sexpr(fold(node.to_sexpr()))
    assert folded == parse("y = x * 14 - 6\n")


def test_renaming_a_variable_on_data():
    node = parse("if x > 0:\n    x = x - 1\n    print(x)\n")
    renamed = from_sexpr(rename(node.to_sexpr(), "x", "n"))
    assert renamed.source() == "if n > 0:\n    n = n - 1\n    print(n)\n"
    assert node.source().startswith("if x > 0")
