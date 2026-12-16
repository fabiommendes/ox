"""Tests for ox/target/python/parser.py: Python source to ox nodes.

The stdlib parser is the oracle. For every snippet of tests/test_python_grammar.py
that Python accepts, printing the nodes and parsing the output with ast must give
the tree of the original source. Every snippet that Python rejects must raise
SyntaxError here too.
"""

import ast
import re
import subprocess
import sys
import warnings

import pytest

from ox.target.python import (
    S,
    py,
    unwrap,
    Atom,
    Name,
    Block,
    BinOp,
    ExprStmt,
    Function,
    ClassDef,
    TypeAlias,
    TypeVarDef,
    TypeVarTupleDef,
    ParamSpecDef,
    Assign,
    FString,
    If,
    Stmt,
)
from ox.target.python.parser import (
    TemplateError,
    parse,
    parse_block,
    parse_expr,
    parse_stmt,
)
from test_python_grammar import (
    LIMITATIONS,
    NEGATIVE,
    OVER_ACCEPTED,
    PLACEHOLDERS,
    POSITIVE,
    cases,
    source_of,
)


def dump(source: str) -> str:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return ast.dump(ast.parse(source))


def normalized_dump(source: str) -> str:
    """Dump without the details that the nodes do not keep."""

    class Normalize(ast.NodeTransformer):
        def visit_Constant(self, node):
            node.kind = None
            return node

        def visit_AnnAssign(self, node):
            self.generic_visit(node)
            node.simple = 1
            return node

        def visit_Delete(self, node):
            self.generic_visit(node)
            if len(node.targets) == 1 and isinstance(node.targets[0], ast.Tuple):
                node.targets = node.targets[0].elts
            return node

        def visit_BoolOp(self, node):
            self.generic_visit(node)
            values = []
            for value in node.values:
                if isinstance(value, ast.BoolOp) and type(value.op) is type(node.op):
                    values.extend(value.values)
                else:
                    values.append(value)
            node.values = values
            return node

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return ast.dump(Normalize().visit(ast.parse(source)))


# Valid snippets whose tree differs in a detail that the nodes cannot keep:
# the u prefix of a string, the parentheses of a target or of a nested `and`.
KNOWN_DIFFERENCES = {
    'u"x"',
    "(x): int = 1",
    "del (a, b)",
}


def text(node) -> str:
    """Source of a node without the final line break of compound statements."""
    return node.source().rstrip("\n")


def check_round_trip(source: str, node) -> None:
    """The source printed by node is Python with the same tree as source."""
    printed = node.source()
    if not ast.parse(source).body:  # an empty block is printed as pass
        assert isinstance(node, Block) and not node.children
        return
    if dump(printed) != dump(source):
        assert normalized_dump(printed) == normalized_dump(source), printed
        return
    # Printing is stable
    assert parse(printed).source() == printed


# ------------------------------------------------------------------------------
# Round trip and rejection against the stdlib oracle
# ------------------------------------------------------------------------------


@pytest.mark.parametrize("src", cases(POSITIVE))
def test_round_trip(src):
    source = source_of(src)
    check_round_trip(source, parse(source))
    check_round_trip(source, parse_block(source))


@pytest.mark.parametrize("src", sorted(KNOWN_DIFFERENCES))
def test_known_differences_are_real(src):
    """A snippet leaves this list when the nodes learn to keep the detail."""
    source = source_of(src)
    assert dump(parse(source).source()) != dump(source)
    assert normalized_dump(parse(source).source()) == normalized_dump(source)


@pytest.mark.parametrize("src", cases(NEGATIVE))
def test_invalid_python_is_rejected(src):
    with pytest.raises(SyntaxError):
        parse_block(source_of(src))


@pytest.mark.parametrize("src", OVER_ACCEPTED)
def test_what_the_grammar_over_accepts_is_rejected(src):
    with pytest.raises(SyntaxError):
        parse_block(source_of(src))


@pytest.mark.parametrize("src", LIMITATIONS)
def test_grammar_limitations_raise_syntax_error(src):
    # Valid Python, but the lexer of the grammar cannot read it.
    ast.parse(source_of(src))
    with pytest.raises(SyntaxError):
        parse_block(source_of(src))


def test_rejection_does_not_depend_on_ast_or_compile(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("the parser must not call the stdlib compiler")

    monkeypatch.setattr(ast, "parse", forbidden)
    monkeypatch.setattr("builtins.compile", forbidden)
    for src in ["1 = x", "f(a=1, b)", "x = (a as b)", "def f(a=1, b): pass"]:
        with pytest.raises(SyntaxError):
            parse_block(src + "\n")


# ------------------------------------------------------------------------------
# Results of each entry point
# ------------------------------------------------------------------------------


class TestEntryPoints:
    def test_parse_returns_expression_statement_or_block(self):
        assert isinstance(parse("x + 1"), BinOp)
        assert isinstance(parse("x = 1"), Assign)
        block = parse("x = 1\ny = 2")
        assert isinstance(block, Block) and len(block.children) == 2
        assert isinstance(parse("x = 1; y = 2"), Block)

    def test_parse_expr(self):
        assert parse_expr("a.b(c)[0]").source() == "a.b(c)[0]"
        assert isinstance(parse_expr("x"), Name)
        assert parse_expr("x,").source() == "(x,)"
        assert parse_expr("yield x").source() == "(yield x)"

    @pytest.mark.parametrize("src", ["x = 1", "x; y", "pass", "x\ny", "", "# c"])
    def test_parse_expr_rejects_other_sources(self, src):
        with pytest.raises(SyntaxError):
            parse_expr(src)

    def test_parse_stmt(self):
        assert isinstance(parse_stmt("x"), ExprStmt)
        assert isinstance(parse_stmt("if a:\n    b"), If)
        with pytest.raises(SyntaxError, match="single statement") as info:
            parse_stmt("x\ny")
        assert info.value.lineno == 2

    def test_parse_block_always_returns_a_block(self):
        assert isinstance(parse_block("x"), Block)
        assert len(parse_block("x\ny\nz").children) == 3
        assert not parse_block("").children
        assert not parse_block("# only a comment\n\n").children

    def test_source_may_lack_a_final_newline_and_use_crlf(self):
        assert parse_block("x = 1").source() == "x = 1"
        assert text(parse_block("x = 1\r\nif y:\r\n    z\r\n")) == "x = 1\nif y:\n    z"
        assert parse_block("\ufeffx = 1").source() == "x = 1"

    def test_source_must_be_a_str(self):
        with pytest.raises(TypeError, match="str"):
            parse(b"x")

    def test_comments_and_blank_lines_are_ignored(self):
        src = "# head\n\nx = 1  # trailing\n\n# tail\n"
        assert parse(src).source() == "x = 1"

    def test_doc_examples(self):
        assert parse("$x = 1", x="y").source() == "y = 1"
        assert parse_expr("f(x, *y)").source() == "f(x, *y)"
        assert parse_block("x = 1\ny = 2").source() == "x = 1\ny = 2"


# ------------------------------------------------------------------------------
# Operator precedence
# ------------------------------------------------------------------------------

BINARY = ["|", "^", "&", "<<", ">>", "+", "-", "*", "/", "//", "%", "@"]


def operator_chains():
    for a in BINARY:
        for b in BINARY:
            yield f"x {a} y {b} z"
            for c in BINARY:
                yield f"x {a} y {b} z {c} w"


@pytest.mark.parametrize("src", ["x ** y ** z", "-x ** -y", "a ** b * c ** d"])
def test_power_is_right_associative(src):
    assert dump(parse(src).source()) == dump(src)


def test_every_chain_of_binary_operators_has_the_python_precedence():
    wrong = []
    for src in operator_chains():
        if dump(parse_expr(src).source()) != dump(src):
            wrong.append(src)
    assert wrong == []


@pytest.mark.parametrize(
    "src",
    [
        "a + b * c - d / e",
        "a | b ^ c & d << e + f * g ** h",
        "a * b + c * d | e & f ^ g | h",
        "not a == b and c or d",
        "a < b == c is d is not e in f not in g",
        "-a ** b + ~c * +d",
        "a - b - c - d - e",
        "a ** b ** c ** d",
        "(a + b) * (c + d) ** (e - f)",
        "a if b else c if d else e",
        "a or b and c or d and e",
        "await_ + 1 << 2 | 3",
    ],
)
def test_mixed_expression_precedence(src):
    assert dump(parse_expr(src).source()) == dump(src)


def test_long_chains():
    # Printing is recursive: chains of more than about 300 operands overflow it
    terms = " + ".join(f"x{i}" for i in range(250))
    assert dump(parse_expr(terms).source()) == dump(terms)
    terms = " or ".join(f"x{i}" for i in range(250))
    assert parse_expr(terms).source() == terms


# ------------------------------------------------------------------------------
# Literals
# ------------------------------------------------------------------------------

LITERALS = [
    r"'a\nb'", r"'\\'", r"'\''", r'"\""', r"'\a\b\f\n\r\t\v'", r"'\101\60\7'",
    r"'\x41\xe9'", r"'\u00e9\U0001f600'", r"'\N{GREEK SMALL LETTER ALPHA}'",
    r"'\d\w\s'", r"'\
x'", "'''a\nb'''", r"r'\d\n'", r"R'\\'", r"b'a\x00\xff\n'", r"b'\101\400'",
    r"rb'\x'", r"br'\d'", "b'ab' b'cd'", "'a' 'b' \"c\"", "('a'\n 'b')",
    "u'x'", "''", "b''", "'é' 'ñ'", r"b'\N{x}'", r"b'\u1234'", "'\\\n'",
    "0", "00", "1_000", "0xFF", "0Xff_ff", "0o17", "0b1_01", "1.5", ".5", "5.",
    "1e10", "1E-3", "1_0.0_1e1_0", "3j", "1.5J", "1e5j", "10_0j", "0e0", "123456789012345678901234567890",
    "...", "None", "True", "False",
]  # fmt: skip


@pytest.mark.parametrize("src", LITERALS)
def test_literals_have_the_value_of_python(src):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        expected = ast.literal_eval(src)
    node = parse_expr(src)
    assert isinstance(node, Atom)
    assert node.value == expected and type(node.value) is type(expected)


@pytest.mark.parametrize(
    "src",
    [r"'\x1'", r"'\xg0'", r"'\u12'", r"'\U0001'", r"'\N{NO SUCH NAME}'", "'a' b'c'"],
)
def test_invalid_literals(src):
    with pytest.raises(SyntaxError):
        parse_expr(src)


def test_non_ascii_bytes_are_rejected():
    with pytest.raises(SyntaxError, match="ASCII"):
        parse_expr("b'é'")


@pytest.mark.parametrize(
    "src", ["f'{x}'", "f'a' 'b'", "'a' f'{b}'", "rf'{x}\\d'", "t'{x}'"]
)
def test_f_strings_are_kept_as_source(src):
    node = parse_expr(src)
    assert isinstance(node, FString)
    assert dump(node.source()) == dump(src)


def test_invalid_f_string_has_a_position():
    with pytest.raises(SyntaxError) as info:
        parse_block("x = 1\ny = f'{'\n")
    assert info.value.lineno == 2


def test_t_and_f_strings_cannot_be_joined():
    with pytest.raises(SyntaxError):
        parse_expr("f'a' t'b'")


# ------------------------------------------------------------------------------
# Syntax errors
# ------------------------------------------------------------------------------

ERRORS = [
    # (source, message, line, column)
    ("x = (1", "end of input", 1, 6),
    ("x = 1\ny = 2 +", "end of line", 2, 8),
    ("x = $", "'$'", 1, 5),
    ("x = 1 ? 2", "unexpected character '?'", 1, 7),
    ("for x in y pass", "unexpected 'pass'", 1, 12),
    ("a inb", "unexpected 'inb'", 1, 3),
    ("x = 1\n  y = 2", "unexpected indent", 2, 3),
    ("  x = 1", "unexpected indent", 1, 3),
    ("if x:\n    pass\n  pass", "unindent does not match", 3, 3),
    ("1 = x", "cannot assign to literal", 1, 1),
    ("x = 1\nf() = 2", "cannot assign to function call", 2, 1),
    ("a, f() = 2", "cannot assign to function call", 1, 4),
    ("x = y + 1 = 2", "cannot assign to expression", 1, 5),
    ("for x + 1 in y: pass", "cannot assign to expression", 1, 5),
    ("[x for 1 in y]", "cannot assign to literal", 1, 8),
    ("del 1", "cannot delete literal", 1, 5),
    ("del *a", "cannot delete starred", 1, 5),
    ("*a = b", "starred assignment target", 1, 1),
    ("f() += 1", "illegal expression for augmented assignment", 1, 1),
    ("(a, b) += 1", "'tuple' is an illegal expression", 1, 2),
    ("(a, b): int", "only single target", 1, 2),
    ("f(a=1, b)", "positional argument follows keyword argument", 1, 8),
    ("f(**k, a)", "positional argument follows keyword argument unpacking", 1, 8),
    ("f(**k, *a)", "iterable argument unpacking follows keyword", 1, 8),
    ("class A(x for x in y): pass", "generator", 1, 9),
    ("def f(a=1, b): pass", "without default follows", 1, 12),
    ("def f(a, a): pass", "duplicate parameter name: 'a'", 1, 10),
    ("lambda a=1, b: 0", "without default follows", 1, 13),
    (
        "try:\n    pass\nexcept A:\n    pass\nexcept* B:\n    pass",
        "both 'except'",
        5,
        1,
    ),
    ("x = (a as b)", "'as' is only valid in a with item", 1, 6),
    ("with (a as b) as c: pass", "'as' is only valid", 1, 7),
    ("with a as 1: pass", "cannot assign to literal", 1, 11),
    ("with a as (b as c): pass", "'as' is only valid", 1, 12),
    ("match x:\n    case f'a':\n        pass", "literals", 2, 10),
    ("match x:\n    case a as _:\n        pass", "'_' as a target", 2, 10),
    ("b = b'a' 'b'", "bytes", 1, 5),
]


@pytest.mark.parametrize("src, message, line, column", ERRORS)
def test_syntax_error_message_and_position(src, message, line, column):
    with pytest.raises(SyntaxError) as info:
        parse_block(src)
    error = info.value
    assert message in error.msg
    assert error.lineno == line
    if column is not None:
        assert error.offset == column
    assert error.end_lineno is not None
    assert error.text == src.split("\n")[line - 1] + "\n"
    assert error.filename == "<string>"


def test_syntax_error_inside_a_block_has_the_position_of_the_line():
    src = "def f():\n    x = 1\n    1 = y\n"
    with pytest.raises(SyntaxError) as info:
        parse(src)
    assert (info.value.lineno, info.value.offset) == (3, 5)
    assert "line 3" in str(info.value)


def test_error_in_one_parse_does_not_leak_to_the_next():
    with pytest.raises(SyntaxError):
        parse("x = (")
    assert parse("x = 1").source() == "x = 1"


# ------------------------------------------------------------------------------
# Templates
# ------------------------------------------------------------------------------


@pytest.mark.parametrize("src", cases(PLACEHOLDERS))
def test_templates_with_node_values_match_the_plain_source(src):
    names = set(re.findall(r"\$(\w+)", src))
    values = {name: Name(name) for name in names}
    plain = re.sub(r"\$(\w+)", r"\1", src)
    source = source_of(src)
    assert dump(parse_block(source, **values).source()) == dump(source_of(plain))


@pytest.mark.parametrize("src", cases({"names": PLACEHOLDERS["names"]}))
def test_templates_with_str_values_in_name_positions(src):
    # The same name is not an expression elsewhere: only check what the
    # statement binds or reads as a name.
    names = set(re.findall(r"\$(\w+)", src))
    values = {name: name for name in names}
    plain = re.sub(r"\$(\w+)", r"\1", src)
    if "$" in re.sub(r"\$(\w+)", "", src):  # pragma: no cover
        pytest.skip("unexpected placeholder syntax")
    try:
        node = parse_block(source_of(src), **values)
    except TemplateError:
        pytest.fail("a str must be accepted wherever a name is")
    # A str used as an expression is a literal, so compare only when the
    # placeholders are all in name positions
    printed = node.source()
    if "'" not in printed:
        assert dump(printed) == dump(source_of(plain))


class TestTemplateValues:
    def test_node_wrapped_node_and_plain_values(self):
        assert parse_expr("$x + 1", x=2).source() == "2 + 1"
        assert parse_expr("$x + 1", x=Name("a")).source() == "a + 1"
        assert parse_expr("$x * 2", x=py.a + py.b).source() == "(a + b) * 2"
        assert parse_expr("$x", x=None).source() == "None"
        assert parse_expr("f($x)", x=[1, (2, 3), {4: 5}, {6}]).source() == (
            "f([1, (2, 3), {4: 5}, {6}])"
        )
        assert parse_expr("$x", x=b"ab").source() == "b'ab'"
        assert parse_expr("$x", x=1.5).source() == "1.5"

    def test_str_is_a_string_literal_in_an_expression(self):
        node = parse_expr("$x", x="hi")
        assert isinstance(node, Atom) and node.value == "hi"
        assert parse_expr("f($x)", x="a.b").source() == "f('a.b')"

    def test_str_is_a_name_where_a_name_is_needed(self):
        assert parse_expr("a.$x", x="b").source() == "a.b"
        assert parse_expr("f($k=1)", k="key").source() == "f(key=1)"
        assert parse_block("$x = 1", x="a").source() == "a = 1"
        assert parse_block("$a, $b = 1, 2", a="p", b="q").source() == "(p, q) = (1, 2)"
        assert parse_block("[$a, *$b] = c", a="p", b="q").source() == "[p, *q] = c"
        assert text(parse_block("for $i in $xs: pass", i="k", xs=py.v)) == (
            "for k in v:\n    pass"
        )
        assert parse_block("$x: int = 1", x="a").source() == "a: int = 1"
        assert parse_block("$x += 1", x="a").source() == "a += 1"
        assert parse_block("del $x", x="a").source() == "del a"
        assert text(parse_block("with a as $b: pass", b="c")) == (
            "with a as c:\n    pass"
        )
        assert parse_expr("($x := 1)", x="a").source() == "(a := 1)"
        assert parse_expr("[1 for $i in x]", i="k").source() == "[1 for k in x]"
        assert text(parse_block(
            "def $f($a, /, $b=1, *$c, $d, **$e) -> int: pass",
            f="g", a="p", b="q", c="r", d="s", e="t",
        )) == "def g(p, /, q=1, *r, s, **t) -> int:\n    pass"  # fmt: skip
        assert text(parse_block("class $C($B): pass", C="K", B=py.base)) == (
            "class K(base):\n    pass"
        )
        assert parse_block("global $x, $y", x="a", y="b").source() == "global a, b"
        assert parse_block("import $m", m="os.path").source() == "import os.path"
        assert parse_block(
            "from $m import $n as $o", m="a.b", n="c", o="d"
        ).source() == ("from a.b import c as d")
        assert text(parse_block("try:\n    pass\nexcept $E as $e:\n    pass", E=py.Err, e="x")) == (
            "try:\n    pass\nexcept Err as x:\n    pass"
        )  # fmt: skip
        assert parse_block("type $X[$T] = $T", X="A", T="U").source() == (
            "type A[U] = 'U'"
        )

    def test_name_nodes_work_in_name_positions(self):
        assert parse_expr("a.$x", x=Name("b")).source() == "a.b"
        assert text(parse_block("def $f(): pass", f=py.g)) == "def g():\n    pass"

    def test_names_in_patterns(self):
        src = "match v:\n    case [$a, *$b] | $m.c | P($k=$d):\n        pass"
        out = parse_block(src, a="p", b="q", m="mod", k="kw", d="r").source()
        assert dump(out) == dump(
            "match v:\n    case [p, *q] | mod.c | P(kw=r):\n        pass"
        )
        node = parse_block("match v:\n    case $m.c:\n        pass", m=py.obj.sub)
        assert "obj.sub.c" in node.source()

    def test_a_placeholder_can_be_a_statement_or_a_block(self):
        body = parse_block("a = 1\nb = 2")
        node = parse_block("if c:\n    $body\nelse:\n    pass", body=body)
        assert text(node) == "if c:\n    a = 1\n    b = 2\nelse:\n    pass"
        assert text(parse_block("$s\nx = 1", s=py["return 1"])) == "return 1\nx = 1"
        assert isinstance(parse_stmt("$s", s=parse_stmt("pass")), Stmt)
        assert parse("$s", s=py("pass")).source() == "pass"
        assert parse("$s", s=py["x = 1; y = 2"]).source() == "x = 1\ny = 2"

    def test_a_list_in_a_statement_is_an_expression(self):
        assert parse_block("$x", x=[1, 2]).source() == "[1, 2]"

    def test_a_statement_is_not_an_expression(self):
        with pytest.raises(TemplateError, match="expression"):
            parse_expr("f($x)", x=parse_stmt("pass"))
        with pytest.raises(TemplateError, match="statement"):
            parse_expr("$x", x=parse_stmt("pass"))

    def test_values_are_copied(self):
        node = Name("z")
        tree = parse_expr("$a + $a * f($a)", a=node)
        assert node.parent is None
        names = [tree.lhs, tree.rhs.lhs, tree.rhs.rhs.args.children[0]]
        assert len({id(n) for n in names}) == 3
        assert all(n.value == "z" and n.parent is not None for n in names)

    def test_wrapped_and_nested_values_are_copied(self):
        wrapped = py.a + py.b
        tree = parse_expr("[$x, $x, $y]", x=wrapped, y=[wrapped, wrapped])
        assert tree.source() == "[a + b, a + b, [a + b, a + b]]"
        assert unwrap(wrapped).parent is None
        inner = tree.children[2].children
        assert inner[0] is not inner[1]

    def test_a_node_with_a_parent_can_be_a_value(self):
        parent = parse_expr("f(x)")
        arg = parent.args.children[0]
        assert parse_expr("$a + $a", a=arg).source() == "x + x"
        assert arg.parent is not None and parent.source() == "f(x)"

    def test_target_values_are_validated(self):
        with pytest.raises(SyntaxError, match="cannot assign to literal"):
            parse_block("$x = 1", x=Atom(3))
        with pytest.raises(SyntaxError, match="cannot assign to function call"):
            parse_block("for $x in y: pass", x=py.f(1))
        assert parse_block("$x = 1", x=py.a.b).source() == "a.b = 1"
        assert parse_block("$x = 1", x=["a", "b"]).source() == "[a, b] = 1"
        assert parse_block("$x = 1", x=("a", "b")).source() == "(a, b) = 1"

    def test_values_in_other_positions_are_checked_as_code(self):
        with pytest.raises(SyntaxError, match="positional argument follows"):
            parse_expr("f(a=1, $x)", x=2)
        assert parse_expr("f(a=1, k=$x)", x=py.k).source() == "f(a=1, k=k)"


class TestTemplateErrors:
    def test_missing_values_are_all_listed(self):
        with pytest.raises(TemplateError, match=r"missing .*\$a, \$b"):
            parse_expr("$b + $a + $c", c=1)

    def test_unused_values_are_all_listed(self):
        with pytest.raises(TemplateError, match="not placeholders: x, y"):
            parse_expr("$a", a=1, x=2, y=3)

    def test_source_without_placeholders_takes_no_values(self):
        with pytest.raises(TemplateError, match="x"):
            parse_expr("a + 1", x=1)

    def test_placeholder_inside_a_string_is_text(self):
        assert parse_expr("'$x'").value == "$x"
        assert parse_expr("'$x' + $y", y=1).source() == "'$x' + 1"

    @pytest.mark.parametrize(
        "src, value",
        [
            ("a.$x", 3),
            ("a.$x", "1b"),
            ("a.$x", "if"),
            ("a.$x", "b.c"),
            ("a.$x", py.f(1)),
            ("def $x(): pass", 1),
            ("def $x(): pass", "a b"),
            ("class $x: pass", None),
            ("import $x", "1.a"),
            ("import $x", 1),
            ("f($x=1)", 1),
            ("match v:\n    case $x:\n        pass", 1),
            ("global $x", "a-b"),
        ],
    )
    def test_value_that_is_not_a_name(self, src, value):
        with pytest.raises(TemplateError, match=r"\$x needs a name"):
            parse_block(src, x=value)

    def test_value_that_is_not_an_expression(self):
        with pytest.raises(TemplateError, match=r"\$x"):
            parse_expr("$x", x=object())

    def test_template_error_is_a_value_error(self):
        assert issubclass(TemplateError, ValueError)

    def test_syntax_errors_come_before_template_errors(self):
        with pytest.raises(SyntaxError):
            parse_block("$x = = 1", y=1)

    def test_source_cannot_be_a_keyword_argument(self):
        assert parse_expr("$source + $self", source=1, self=2).source() == "1 + 2"


# ------------------------------------------------------------------------------
# The py object
# ------------------------------------------------------------------------------


class TestPy:
    def test_names_keep_working(self):
        assert unwrap(py["x"]) == Name("x")
        assert repr(py["x"]) == "py['x']"
        assert isinstance(unwrap(py["None"]), Atom)

    def test_expression_statement_and_block(self):
        assert repr(py["x + 1"]) == "py['x + 1']"
        assert isinstance(unwrap(py["x + 1"]), BinOp)
        assert isinstance(unwrap(py["return x"]), type(unwrap(py("return", py.x))))
        block = unwrap(py["x = 1\ny = 2"])
        assert isinstance(block, Block) and len(block.children) == 2

    @pytest.mark.parametrize(
        "src",
        [
            "1.0 + 1.0",
            "x + y + 1",
            "x is y",
            "return x",
            "def func(x):\n    return 2 * x + 1",
            "a.b(c)[d]",
            "x = 1\ny = 2",
            "if a:\n    b\nelse:\n    c",
            "class A(B, metaclass=M):\n    x: int = 1",
            "try:\n    a\nexcept E as e:\n    b\nfinally:\n    c",
            "[x for x in y if x]",
            "lambda a, *b, c=1, **d: a",
            "match x:\n    case [1, *r] if r:\n        pass",
        ],
    )
    def test_repr_round_trips(self, src):
        node = py[src]
        again = eval(repr(node), {"py": py})
        assert unwrap(again).source() == unwrap(node).source()
        assert dump(unwrap(node).source()) == dump(src)

    def test_wrapped_nodes_combine_with_parsed_ones(self):
        node = py["x + 1"] * py["y"]
        assert repr(node) == "py['(x + 1) * y']"
        assert repr(py["f"](py["a, b"])) == "py['f((a, b))']"

    def test_parse_method_with_values(self):
        node = py.parse("$x = $y + 1", x="z", y=py.w)
        assert repr(node) == "py['z = w + 1']"
        assert repr(py.parse("a.$b", b="c")) == "py['a.c']"

    def test_getitem_without_placeholders_takes_no_values(self):
        with pytest.raises(TemplateError, match="missing"):
            py["$x + 1"]

    def test_parse_hook_of_the_s_expression(self):
        assert S("$x + 1", parse=True, x=2).source() == "2 + 1"
        assert unwrap(py("x + 1", parse=True)).source() == "x + 1"
        assert repr(py("$x + 1", parse=True, x=py.a)) == "py['a + 1']"
        with pytest.raises(TypeError):
            S("x", 1, parse=True)

    def test_py_parse_shadows_the_name_parse(self):
        assert repr(py["parse"]) == "py['parse']"
        assert repr(py("name", "parse")) == "py['parse']"

    def test_invalid_source_raises_syntax_error(self):
        with pytest.raises(SyntaxError):
            py["x +"]

    def test_wrong_index_type(self):
        with pytest.raises(TypeError):
            py[1]


# ------------------------------------------------------------------------------
# Copies
# ------------------------------------------------------------------------------

ALL_SNIPPETS = [src for items in POSITIVE.values() for src in items]


@pytest.mark.parametrize("src", cases(POSITIVE))
def test_copy_has_the_same_source_and_is_independent(src):
    node = parse(source_of(src))
    twin = node.copy()
    assert twin is not node
    assert twin.parent is None
    assert twin.source() == node.source()
    assert twin == node


def test_copy_keeps_type_parameters_and_attributes():
    node = parse(
        "async def f[T: int, *Ts, **P](a, /, b: T = 1, *c, d, **e) -> T:\n    return a"
    )
    twin = node.copy()
    assert twin.is_async and twin.type_params is not node.type_params
    assert twin.source() == node.source()
    node.name.value  # still readable after the copy
    star = parse("try:\n    pass\nexcept* A as e:\n    pass")
    assert star.copy().is_star


def assert_consistent_parents(tree):
    stack = [tree]
    while stack:
        node = stack.pop()
        for child in node.children:
            assert child.parent is node
            stack.append(child)


def test_nodes_of_a_parsed_tree_have_consistent_parents():
    assert_consistent_parents(parse("def f(a, b=1):\n    return [x for x in a if b]\n"))
    assert_consistent_parents(parse_expr("a + b * f(c)"))
    assert_consistent_parents(parse_block("x = 1\nif x:\n    y = [$a, $a]", a=py.x * 2))


@pytest.mark.xfail(
    strict=True, reason="Node.copy() in ox/ast/ast_base.py does not set the parents"
)
def test_copy_sets_the_parent_of_the_children():
    assert_consistent_parents(parse("a + b * f(c)").copy())


# ------------------------------------------------------------------------------
# Type parameters
# ------------------------------------------------------------------------------

TYPE_PARAMETER_SOURCES = [
    "def f[T](x: T) -> T: pass",
    "def f[T: int, U: (int, str), *Ts, **P](x): pass",
    "def f[T = int, *Ts = *tuple[int], **P = [int]](): pass",
    "class A[T]: pass",
    "class A[T: int = str, *Ts, **P](B[T], metaclass=M): pass",
    "type X = int",
    "type X[T] = list[T]",
    "type X[T: int, *Ts, **P = [int]] = Callable[P, T]",
    "async def f[T](): pass",
    "@d\ndef f[T](): pass",
    "type = 1\ntype X[T,] = T",
]


@pytest.mark.parametrize("src", TYPE_PARAMETER_SOURCES)
def test_type_parameters_round_trip(src):
    source = source_of(src)
    assert dump(parse(source).source()) == dump(source)


class TestTypeParameterNodes:
    def test_node_types(self):
        node = parse("def f[T: int = str, *Ts, **P](): pass")
        a, b, c = node.type_params.children
        assert isinstance(a, TypeVarDef) and a.name.value == "T"
        assert a.bound.source() == "int" and a.default.source() == "str"
        assert isinstance(b, TypeVarTupleDef) and not b.default
        assert isinstance(c, ParamSpecDef)

    def test_no_type_parameters_by_default(self):
        for node in (
            Function("f", [], ["pass"]),
            ClassDef("A", [], ["pass"]),
            TypeAlias("X", Name("int")),
        ):
            assert not node.type_params.children
            assert "[" not in node.source().split("\n")[0].split("(")[0]

    def test_constructors(self):
        fn = Function(
            "f", [], ["pass"], type_params=["T", TypeVarDef("U", Name("int"))]
        )
        assert text(fn) == "def f[T, U: int]():\n    pass"
        cls = ClassDef("A", [Name("B")], ["pass"], type_params=["T"])
        assert text(cls) == "class A[T](B):\n    pass"
        alias = TypeAlias("X", Name("T"), ["T"])
        assert text(alias) == "type X[T] = T"

    def test_existing_positional_order_is_kept(self):
        fn = Function("f", ["x"], ["pass"], Name("int"), [Name("deco")])
        assert text(fn) == "@deco\ndef f(x) -> int:\n    pass"
        cls = ClassDef("A", [], ["pass"], [Name("deco")])
        assert text(cls) == "@deco\nclass A:\n    pass"

    def test_s_heads(self):
        fn = S(
            "def",
            "f",
            ["x"],
            ["pass"],
            type_params=["T", S("typevar", "U", Name("int"))],
        )
        assert text(fn) == "def f[T, U: int](x):\n    pass"
        fn = S("async def", "f", [], None, type_params=[S("paramspec", "P")])
        assert text(fn) == "async def f[**P]():\n    pass"
        cls = S(
            "class",
            "A",
            [],
            None,
            type_params=[S("typevartuple", "Ts")],
            keywords={"m": Name("M")},
        )
        assert text(cls) == "class A[*Ts](m=M):\n    pass"
        alias = S("type", "X", S("index", Name("list"), Name("T")), type_params=["T"])
        assert text(alias) == "type X[T] = list[T]"
        assert S("typevar", "T", Name("int"), Name("str")).source() == "T: int = str"
        assert S("typevartuple", "Ts", S("star", Name("x"))).source() == "*Ts = *x"
        assert S("paramspec", "P", S("list", Name("int"))).source() == "**P = [int]"

    def test_wrapped_type_parameters(self):
        fn = py("def", "f", [], None, type_params=[py("typevar", "T"), "U"])
        assert repr(fn) == "py['def f[T, U]():\\n'\n   '    pass']"

    @pytest.mark.parametrize("bad", [1, Name("T"), Atom(1)])
    def test_invalid_type_parameter(self, bad):
        with pytest.raises(TypeError, match="type parameter"):
            Function("f", [], None, type_params=[bad])

    def test_invalid_names(self):
        with pytest.raises(ValueError):
            TypeVarDef("class")
        with pytest.raises(ValueError):
            S("typevar", "not a name")

    def test_printed_template(self):
        node = parse("def f[$T: $B](): pass", T="U", B=Name("int"))
        assert text(node) == "def f[U: int]():\n    pass"

    def test_free_vars_of_type_parameters(self):
        assert parse("def f[T: U](a: T = d, *, b: V) -> W[T]:\n    return T + z").free_vars() == {
            "U", "V", "W", "d", "z",
        }  # fmt: skip
        assert parse("class A[T](B[T], C):\n    x = T + y").free_vars() == {
            "B",
            "C",
            "y",
        }
        assert parse("type X[T] = list[T] | Y | X").free_vars() == {"list", "Y"}
        assert parse("def f[T = D](): pass").free_vars() == {"D"}
        assert parse("def f[*Ts = *E](): pass").free_vars() == {"E"}


# ------------------------------------------------------------------------------
# Scope: walrus in a comprehension
# ------------------------------------------------------------------------------


class TestWalrusInComprehension:
    def test_name_binds_in_the_enclosing_scope(self):
        assert parse_block("[w := q for i in it]\nw").free_vars() == {"q", "it"}

    def test_the_target_is_not_free_in_the_comprehension_itself(self):
        assert parse("[w := q for i in it]").free_vars() == {"q", "it"}
        assert parse("[(w := i) + w for i in it]").free_vars() == {"it"}

    def test_the_loop_variable_still_binds_in_the_comprehension(self):
        assert parse_block("[i for i in it]\ni").free_vars() == {"it", "i"}
        assert parse_block("[(w := i) for i in it]\ni").free_vars() == {"it", "i"}

    def test_nested_comprehensions(self):
        src = "[[w := q for j in i] for i in it]\nw"
        assert parse_block(src).free_vars() == {"q", "it"}

    def test_generator_set_and_dict_comprehensions(self):
        assert parse_block("(w := q for i in it)\nw").free_vars() == {"q", "it"}
        assert parse_block("{w := q for i in it}\nw").free_vars() == {"q", "it"}
        assert parse_block("{k: (w := q) for k in it}\nw").free_vars() == {"q", "it"}

    def test_inside_a_function(self):
        src = "def f():\n    [w := q for i in it]\n    return w"
        assert parse(src).free_vars() == {"q", "it"}

    def test_global_declaration_wins(self):
        src = "def f():\n    global w\n    [w := q for i in it]\n    return w"
        assert parse(src).free_vars() == {"q", "it", "w"}

    def test_lambda_has_its_own_scope(self):
        assert parse_block("(lambda: (w := q))\nw").free_vars() == {"q", "w"}

    def test_conditions_and_tuple_targets(self):
        assert parse_block("[x for x in it if (w := x)]\nw").free_vars() == {"it"}
        assert parse_block("[x for x in it if (w := x) and w]").free_vars() == {"it"}


# ------------------------------------------------------------------------------
# Loading
# ------------------------------------------------------------------------------


def test_the_grammar_is_built_on_demand_and_cached():
    code = (
        "import ox.target.python as p\n"
        "from ox.target.python import parser\n"
        "assert parser._grammar.cache_info().currsize == 0\n"
        "p.py['x + 1']\n"
        "assert parser._grammar.cache_info().currsize == 1\n"
        "g = parser._grammar()\n"
        "p.py['y']; p.py['y = 1']\n"
        "assert parser._grammar() is g and parser._grammar.cache_info().misses == 1\n"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_python_names_do_not_build_the_grammar():
    code = (
        "from ox.target.python import py, parser\n"
        "py['x']; py.y\n"
        "assert parser._grammar.cache_info().currsize == 0\n"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_parse_is_reentrant_for_nested_calls():
    tree = parse("def f(a=lambda x=lambda y: y: x, b=1): pass")
    assert dump(tree.source()) == dump("def f(a=lambda x=lambda y: y: x, b=1): pass")


def test_names_are_normalized_like_python():
    assert parse_block("ﬁ = 1").source() == "fi = 1"
    assert dump(parse_block("ﬁ.ﬂ = 1").source()) == dump("ﬁ.ﬂ = 1")
    assert parse_expr("a.$x", x="ﬁ").source() == "a.ﬁ"


def test_parsing_from_many_threads():
    import threading

    errors = []

    def work():
        try:
            for _ in range(30):
                src = "def f(x):\n    if x:\n        return [i for i in x]\n"
                assert text(parse_block(src)) == src.rstrip("\n")
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
