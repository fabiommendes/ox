"""
Parse Python source into ox nodes, with ``$name`` template placeholders.

The parser is the Lark grammar ox/grammars/python-template.lark. A tree walker
turns its output into the nodes of ox.target.python, builds each operator chain
with the right precedence and rejects the code that the grammar over-accepts
(invalid targets, order of arguments and parameters, mixed ``except`` and
``except*``, ``as`` outside with items). Failures are SyntaxError exceptions with
the position of the error.

Public functions::

    parse(source, **values)         an expression, a statement or a Block
    parse_expr(source, **values)    an expression
    parse_stmt(source, **values)    one statement
    parse_block(source, **values)   a Block with all the statements

Each ``$name`` placeholder of the source is replaced by the value of the keyword
argument ``name``. A value is a node (copied), a wrapped node (``py.x``) or a
plain value, converted like in the S-expression syntax. Where the code needs a
name (after a dot, the name of a function, a class or a parameter, assignment
targets, imports) a str is a name and not a string literal. A statement that
is only a placeholder accepts a statement or a Block. A missing or unused value
raises TemplateError.

The grammar and its parser are built on the first use.
"""

import keyword
import re
import threading
import unicodedata
from functools import cache

from ... import tree as _tree
from ...algorithms import reduce_op_chain
from ...ast import Tree
from ...ast.wrapper import unwrap
from .expr_ast import (
    Expr,
    Atom,
    Name,
    FString,
    BinOp,
    UnaryOp,
    Compare,
    And,
    Or,
    GetAttr,
    GetItem,
    Slice,
    Call,
    Ternary,
    Lambda,
    Arguments,
    ArgDef,
    Await,
    Yield,
    YieldFrom,
    Walrus,
    Comprehension,
    ListComp,
    SetComp,
    GeneratorExp,
    DictComp,
    Tuple,
    List,
    Set,
    Dict,
    Starred,
    Keyword,
    to_expr,
    to_target,
)
from .operators import (
    UnaryOp as UnaryOpEnum,
    BinaryOp as BinaryOpEnum,
    Inplace as InplaceOpEnum,
)
from .pattern_ast import (
    MatchValue,
    MatchAs,
    MatchOr,
    MatchSequence,
    MatchStar,
    MatchMapping,
    MatchClass,
)
from .stmt_ast import (
    Stmt,
    Block,
    ExprStmt,
    Return,
    Cmd,
    Del,
    Assign,
    AnnAssign,
    Inplace,
    Raise,
    Assert,
    Global,
    Nonlocal,
    Alias,
    Import,
    ImportFrom,
    TypeAlias,
    Function,
    ClassDef,
    If,
    While,
    For,
    With,
    WithItem,
    Try,
    ExceptHandler,
    Match,
    MatchCase,
)
from .type_param_ast import TypeVarDef, TypeVarTupleDef, ParamSpecDef

__all__ = ["parse", "parse_expr", "parse_stmt", "parse_block", "TemplateError"]

FILENAME = "<string>"


class TemplateError(ValueError):
    """
    Invalid template values: a missing or unused value, or a value that cannot
    be used where its placeholder is.
    """


# ==============================================================================
# GRAMMAR AND LEXER
# ==============================================================================

_state = threading.local()
# The postlexer of the grammar keeps the indentation of the text being parsed
_lock = threading.Lock()


def _check_keyword_end(token):
    """
    Lexer callback of the keywords: reject a keyword glued to a name or number.

    The lexer reads ``inb`` as the keyword ``in`` followed by ``b`` where a name
    is not valid.
    """
    source = _state.source
    end = token.end_pos
    if end < len(source) and (source[end].isalnum() or source[end] == "_"):
        word = re.compile(r"\w+").match(source, token.start_pos).group()
        raise _syntax_error(
            f"invalid syntax: unexpected {word!r}",
            token.line,
            token.column,
            token.end_line,
            token.end_column + len(word) - len(token),
        )
    return token


@cache
def _grammar():
    """
    The Lark parser of python-template.lark, built on the first call.
    """
    from pathlib import Path
    from lark import Lark
    from lark.indenter import PythonIndenter, DedentError

    class Indenter(PythonIndenter):
        def handle_NL(self, token):
            try:
                yield from super().handle_NL(token)
            except DedentError:
                msg = "unindent does not match any outer indentation level"
                line, column = token.end_line, token.end_column
                raise _syntax_error(msg, line, column, line, column) from None

    path = Path(__file__).parent.parent.parent / "grammars" / "python-template.lark"
    callbacks = {kw.upper(): _check_keyword_end for kw in keyword.kwlist}
    return Lark(
        path.read_text(encoding="utf8"),
        parser="lalr",
        postlex=Indenter(),
        propagate_positions=True,
        lexer_callbacks=callbacks,
    )


def _syntax_error(msg, line=None, column=None, end_line=None, end_column=None):
    """
    Create a SyntaxError with a position, if there is one. Line and column start
    at 1, like in the exceptions of the Python parser.
    """
    lines = getattr(_state, "lines", ())
    text = None
    if line is not None and 0 < line <= len(lines):
        text = lines[line - 1] + "\n"
    details = (FILENAME, line, column, text, end_line, end_column)
    return SyntaxError(msg, details)


_TOKEN_NAMES = {
    "$END": "end of input",
    "_NEWLINE": "end of line",
    "_INDENT": "indent",
    "_DEDENT": "dedent",
}


def _translate(exc):
    """
    Convert an exception of Lark to SyntaxError.
    """
    from lark.exceptions import UnexpectedCharacters, UnexpectedToken, UnexpectedEOF

    if isinstance(exc, UnexpectedCharacters):
        char = exc.char
        if char == "$":
            msg = "invalid syntax: '$' must be followed by a name"
        else:
            msg = f"invalid syntax: unexpected character {char!r}"
        return _syntax_error(msg, exc.line, exc.column, exc.line, exc.column + 1)
    if isinstance(exc, UnexpectedToken):
        token = exc.token
        kind = _TOKEN_NAMES.get(token.type)
        if kind in ("indent", "dedent"):
            msg = f"unexpected {kind}"
        elif kind is not None:
            msg = f"invalid syntax: unexpected {kind}"
        else:
            msg = f"invalid syntax: unexpected {token.value!r}"
        line = token.line if token.line and token.line > 0 else None
        column = token.column if line else None
        if kind in ("indent", "dedent"):  # the token covers the line break
            line, column = token.end_line, token.end_column
        return _syntax_error(msg, line, column, token.end_line, token.end_column)
    if isinstance(exc, UnexpectedEOF):
        return _syntax_error("invalid syntax: unexpected end of input")
    return _syntax_error(f"invalid syntax: {exc}")


def _prepare(source):
    """
    Normalize the source: universal newlines, a final newline. Reject an
    indented first line.
    """
    if not isinstance(source, str):
        raise TypeError(f"source must be a str, got {type(source).__name__}")
    source = source.removeprefix("\ufeff")
    source = source.replace("\r\n", "\n").replace("\r", "\n")
    if not source.endswith("\n"):
        source += "\n"
    _state.source = source
    _state.lines = source.split("\n")
    for number, line in enumerate(_state.lines, 1):
        stripped = line.strip(" \t\f")
        if stripped and not stripped.startswith("#"):
            if line[0] in " \t":
                column = len(line) - len(line.lstrip(" \t")) + 1
                raise _syntax_error("unexpected indent", number, column, number, column)
            break
    return source


def _parse_tree(source):
    """
    Parse the source into a tree of Lark, with SyntaxError as only exception.
    """
    from lark.exceptions import LarkError

    source = _prepare(source)
    try:
        with _lock:
            return _grammar().parse(source)
    except LarkError as exc:
        raise _translate(exc) from None


def _statement_trees(tree) -> list:
    """
    Trees of the statements of the module.
    """
    if tree.data == "start":
        return list(tree.children)
    return [tree]


# ==============================================================================
# LITERALS
# ==============================================================================

_STRING = re.compile(r"([A-Za-z]*)('''|\"\"\"|'|\")")
_ESCAPE = re.compile(
    r"\\(?:(\n)|([\\'\"abfnrtv])|([0-7]{1,3})|x([0-9a-fA-F]{2})|(x)"
    r"|N\{([^}\n]*)\}|(N)|u([0-9a-fA-F]{4})|(u)|U([0-9a-fA-F]{8})|(U))"
)
_SIMPLE_ESCAPES = {
    "\\": "\\",
    "'": "'",
    '"': '"',
    "a": "\a",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "v": "\v",
}


def _split_string(text):
    """
    Return (prefix in lower case, body) of a string token.
    """
    match = _STRING.match(text)
    prefix, quote = match.groups()
    return prefix.lower(), text[match.end() : len(text) - len(quote)]


def _unescape(body, is_bytes):
    """
    Value of the escape sequences of a non-raw string body.
    """

    def replace(match):
        newline, simple, octal, hexa, bad_hex, name, bad_name, u4, bad_u, u8, bad_U = (
            match.groups()
        )
        if newline is not None:
            return ""
        if simple is not None:
            return _SIMPLE_ESCAPES[simple]
        if octal is not None:
            code = int(octal, 8)
            return chr(code & 0xFF if is_bytes else code)
        if hexa is not None:
            return chr(int(hexa, 16))
        if bad_hex:
            raise ValueError("(value error) invalid \\x escape")
        if is_bytes:  # \N, \u and \U are not escapes in bytes
            return match.group()
        if name is not None:
            try:
                return unicodedata.lookup(name)
            except KeyError:
                raise ValueError(
                    "(unicode error) unknown Unicode character name"
                ) from None
        if u4 is not None or u8 is not None:
            code = int(u4 or u8, 16)
            if code > 0x10FFFF:
                raise ValueError("(unicode error) illegal Unicode character")
            return chr(code)
        raise ValueError("(unicode error) truncated escape")

    return _ESCAPE.sub(replace, body) if "\\" in body else body


def _string_value(text):
    """
    Value (str or bytes) of a string token without f or t prefix.
    """
    prefix, body = _split_string(text)
    is_bytes = "b" in prefix
    if is_bytes and not body.isascii():
        raise ValueError("bytes can only contain ASCII literal characters")
    if "r" not in prefix:
        body = _unescape(body, is_bytes)
    if is_bytes:
        return body.encode("latin-1")
    return body


def _number(kind, text):
    """
    Atom of a number token.
    """
    text = text.replace("_", "")
    if kind == "int":
        return Atom(int(text))
    if kind == "hex":
        return Atom(int(text, 16))
    if kind == "oct":
        return Atom(int(text, 8))
    if kind == "bin":
        return Atom(int(text, 2))
    if kind == "float":
        return Atom(float(text))
    return Atom(complex(0, float(text[:-1])))


# ==============================================================================
# TARGETS
# ==============================================================================


def _describe(node) -> str:
    """
    Name of an expression, for error messages.
    """
    if isinstance(node, Atom):
        return "literal"
    kinds = (
        (FString, "f-string expression"),
        (Call, "function call"),
        ((BinOp, UnaryOp, And, Or, Compare, Ternary), "expression"),
        (Lambda, "lambda"),
        (Walrus, "named expression"),
        (Starred, "starred expression"),
        (GeneratorExp, "generator expression"),
        ((ListComp, SetComp, DictComp), "comprehension"),
        (Dict, "dict literal"),
        (Set, "set display"),
        (Await, "await expression"),
        ((Yield, YieldFrom), "yield expression"),
    )
    for cls, text in kinds:
        if isinstance(node, cls):
            return text
    return type(node).__name__.lower()


def _invalid_target(node, verb, inside=False):
    """
    Description of the part of an assignment target that is not valid, or None.
    """
    if isinstance(node, (Name, GetAttr, GetItem)):
        return None
    if isinstance(node, (Tuple, List)):
        for child in node.children:
            bad = _invalid_target(child, verb, True)
            if bad:
                return bad
        return None
    if isinstance(node, Starred) and not node.kwstar and inside and verb != "delete":
        return _invalid_target(node.expr, verb)
    return _describe(node)


# ==============================================================================
# TREE WALKER
# ==============================================================================


def _relink(node):
    """
    Set the parent of each descendant of a node. Node.copy() leaves the
    children of the copy without it.
    """
    stack = [node]
    while stack:
        parent = stack.pop()
        for child in getattr(parent, "children", ()):
            child._parent = parent
            stack.append(child)
    return node


def _fresh(value):
    """
    A copy of a template value that can be placed in a new tree.
    """
    value = unwrap(value)
    if isinstance(value, _tree.NodeOrLeaf):
        return _relink(value.copy())
    if isinstance(value, list):
        return [_fresh(x) for x in value]
    if isinstance(value, tuple):
        return tuple(_fresh(x) for x in value)
    if isinstance(value, (set, frozenset)):
        return type(value)(_fresh(x) for x in value)
    if isinstance(value, dict):
        return {_fresh(k): _fresh(v) for k, v in value.items()}
    return value


def _identifier(token) -> str:
    """
    The name of a NAME token. Python normalizes names to NFKC.
    """
    text = str(token)
    return text if text.isascii() else unicodedata.normalize("NFKC", text)


def _placeholder_key(token) -> str:
    return str(token)[1:]


class _Builder:
    """
    Convert a tree of Lark to nodes. Each rule of the grammar has a method
    ``t_<rule>``.
    """

    def __init__(self, values):
        self.values = values
        self.stack = []  # meta of the trees being converted, for error positions
        self.in_pattern = False
        self.param_names = set()  # names of the parameters being converted

    # --- errors and dispatch -------------------------------------------------

    def where(self):
        for meta in reversed(self.stack):
            if not meta.empty:
                return meta
        return None

    def error(self, msg, tree=None):
        meta = tree.meta if tree is not None and not tree.meta.empty else self.where()
        if meta is None:
            return _syntax_error(msg)
        return _syntax_error(
            msg, meta.line, meta.column, meta.end_line, meta.end_column
        )

    def fail(self, msg, tree=None):
        raise self.error(msg, tree)

    def visit(self, tree):
        self.stack.append(tree.meta)
        try:
            return getattr(self, "t_" + tree.data)(tree)
        except SyntaxError, TemplateError:
            raise
        except (TypeError, ValueError) as exc:
            raise self.error(str(exc)) from exc
        finally:
            self.stack.pop()

    def expr(self, tree) -> Expr:
        return self.visit(tree)

    def exprs(self, trees) -> list:
        return [self.visit(t) for t in trees]

    def optional(self, tree):
        return None if tree is None else self.visit(tree)

    # --- placeholders --------------------------------------------------------

    def value(self, token):
        """
        A copy of the value of a placeholder token.
        """
        return _fresh(self.values[_placeholder_key(token)])

    def name(self, item, dotted=False) -> str:
        """
        The str of a name: a NAME token, a name or a placeholder.
        """
        if not hasattr(item, "data"):
            return _identifier(item)
        if item.data == "name":
            return _identifier(item.children[0])
        token = item.children[0]
        value = self.value(token)
        if isinstance(value, Name):
            value = value.value
        if not isinstance(value, str):
            raise TemplateError(
                f"{token} needs a name, got {type(value).__name__}: {value!r}"
            )
        for part in value.split(".") if dotted else [value]:
            if not keyword.iskeyword(part) and part.isidentifier():
                continue
            raise TemplateError(f"{token} needs a name, got {value!r}")
        return value

    def target_value(self, tree):
        """
        The value of a placeholder where a target is expected.
        """
        token = tree.children[0]
        try:
            return to_target(self.value(token))
        except (TypeError, ValueError) as exc:
            raise TemplateError(f"invalid value for {token}: {exc}") from exc

    def t_placeholder(self, tree):
        token = tree.children[0]
        value = self.value(token)
        if isinstance(value, Stmt):
            raise TemplateError(f"{token} needs an expression, got a statement")
        try:
            return to_expr(value)
        except (TypeError, ValueError) as exc:
            raise TemplateError(f"invalid value for {token}: {exc}") from exc

    # --- names and literals --------------------------------------------------

    def t_name(self, tree):
        return Name(_identifier(tree.children[0]))

    def t_int(self, tree):
        return _number("int", str(tree.children[0]))

    def t_hex(self, tree):
        return _number("hex", str(tree.children[0]))

    def t_oct(self, tree):
        return _number("oct", str(tree.children[0]))

    def t_bin(self, tree):
        return _number("bin", str(tree.children[0]))

    def t_float(self, tree):
        return _number("float", str(tree.children[0]))

    def t_complex(self, tree):
        return _number("complex", str(tree.children[0]))

    def t_none(self, tree):
        return Atom(None)

    def t_true(self, tree):
        return Atom(True)

    def t_false(self, tree):
        return Atom(False)

    def t_ellipsis(self, tree):
        return Atom(...)

    def t_strings(self, tree):
        texts = [str(t.children[0]) for t in tree.children]
        prefixes = [_split_string(t)[0] for t in texts]
        if self.in_pattern and any(set(p) & {"f", "t"} for p in prefixes):
            self.fail("patterns may only match literals and attribute lookups", tree)
        if any(set(p) & {"f", "t"} for p in prefixes):
            return FString(" ".join(texts))
        values = [_string_value(t) for t in texts]
        if all(isinstance(v, str) for v in values):
            return Atom("".join(values))
        if all(isinstance(v, bytes) for v in values):
            return Atom(b"".join(values))
        self.fail("cannot mix bytes and nonbytes literals", tree)

    # --- operators -----------------------------------------------------------

    def t_or_test(self, tree):
        node, *others = self.exprs(tree.children)
        for other in others:
            node = Or(node, other)
        return node

    def t_and_test(self, tree):
        node, *others = self.exprs(tree.children)
        for other in others:
            node = And(node, other)
        return node

    def t_negate(self, tree):
        return UnaryOp(UnaryOpEnum.NOT_, self.expr(tree.children[0]))

    def t_comparison(self, tree):
        children = tree.children
        operands = self.exprs(children[::2])
        ops = [" ".join(str(t) for t in c.children) for c in children[1::2]]
        return Compare(ops, operands)

    def t_opchain(self, tree):
        chain = [
            str(child) if i % 2 else self.expr(child)
            for i, child in enumerate(tree.children)
        ]
        return reduce_op_chain(
            chain, expr=lambda op, lhs, rhs: BinOp(BinaryOpEnum.from_name(op), lhs, rhs)
        )

    def t_unary(self, tree):
        op, operand = tree.children
        return UnaryOp(UnaryOpEnum.from_name(str(op)), self.expr(operand))

    def t_power(self, tree):
        base, exponent = self.exprs(tree.children)
        return BinOp(BinaryOpEnum.POW, base, exponent)

    def t_await(self, tree):
        return Await(self.expr(tree.children[0]))

    def t_ternary(self, tree):
        then, cond, other = self.exprs(tree.children)
        return Ternary(cond, then, other)

    def t_lambda_expr(self, tree):
        params, body = tree.children
        args = Arguments() if params is None else self.parameters(params)
        return Lambda(args, self.expr(body))

    def t_walrus(self, tree):
        name, value = tree.children
        return Walrus(Name(self.name(name)), self.expr(value))

    def t_yield_expr(self, tree):
        return Yield(self.optional(tree.children[0]))

    def t_yield_from(self, tree):
        return YieldFrom(self.expr(tree.children[0]))

    def t_group(self, tree):
        return self.expr(tree.children[0])

    def t_with_as(self, tree):
        self.fail("invalid syntax: 'as' is only valid in a with item", tree)

    def t_star(self, tree):
        return Starred(self.expr(tree.children[0]))

    t_splat = t_star

    def t_dstar(self, tree):
        return Starred(self.expr(tree.children[0]), kwstar=True)

    t_dsplat = t_dstar

    # --- trailers and displays -----------------------------------------------

    def t_getattr(self, tree):
        base, attr = tree.children
        return GetAttr(self.expr(base), self.name(attr))

    def t_getitem(self, tree):
        base, index = tree.children
        return GetItem(self.expr(base), self.expr(index))

    def t_slice(self, tree):
        return Slice(*[self.optional(c) for c in tree.children])

    def t_funccall(self, tree):
        func, args = tree.children
        items = [] if args is None else self.call_args(args)
        return Call(self.expr(func), Tree("args", items))

    def call_args(self, tree, generator=True) -> list:
        """
        Nodes of the argument list of a call or of a class definition.
        """
        items = []
        keyword_seen = unpack_seen = False
        for child in tree.children:
            data = child.data
            if data == "generator" and not generator:
                self.fail("invalid syntax: generator in a class definition", child)
            if data == "kwarg":
                name, value = child.children
                node = Keyword(self.expr(value), self.name(name))
                keyword_seen = True
            elif data == "dsplat":
                node = self.visit(child)
                unpack_seen = True
            elif data == "splat":
                if unpack_seen:
                    self.fail(
                        "iterable argument unpacking follows keyword argument "
                        "unpacking",
                        child,
                    )
                node = self.visit(child)
            else:
                if unpack_seen:
                    self.fail(
                        "positional argument follows keyword argument unpacking", child
                    )
                if keyword_seen:
                    self.fail("positional argument follows keyword argument", child)
                node = self.visit(child)
            items.append(node)
        return items

    def t_tuple(self, tree):
        return Tuple(self.exprs(tree.children))

    def t_list(self, tree):
        return List(self.exprs(tree.children))

    def t_set(self, tree):
        return Set(self.exprs(tree.children))

    def t_dict(self, tree):
        items = []
        for child in tree.children:
            if child.data == "pair":
                key, value = self.exprs(child.children)
                items.append((key, value))
            else:
                items.append(self.visit(child))
        return Dict.from_items(items)

    def t_comp(self, tree):
        is_async, target, source, *conditions = tree.children
        return Comprehension(
            self.target(target),
            self.expr(source),
            self.exprs(conditions),
            is_async=is_async is not None,
        )

    def comprehension(self, tree, cls):
        element, *comps = tree.children
        return cls(self.expr(element), self.exprs(comps))

    def t_list_comp(self, tree):
        return self.comprehension(tree, ListComp)

    def t_set_comp(self, tree):
        return self.comprehension(tree, SetComp)

    def t_generator(self, tree):
        return self.comprehension(tree, GeneratorExp)

    def t_dict_comp(self, tree):
        key, value, *comps = tree.children
        return DictComp(self.expr(key), self.expr(value), self.exprs(comps))

    # --- parameters ----------------------------------------------------------

    def param(self, name, default=None, annotation=None) -> ArgDef:
        text = self.name(name)
        if text in self.param_names:
            self.fail(f"duplicate parameter name: {text!r}", name)
        self.param_names.add(text)
        return ArgDef(Name(text), self.optional(default), self.optional(annotation))

    def parameters(self, tree) -> Arguments:
        """
        Arguments of a function (parameters) or of a lambda (lambda_params).
        """
        posonly, args, kwonly = [], [], []
        vararg = kwarg = None
        outer_names, self.param_names = self.param_names, set()
        try:
            seen_default = False
            for child in tree.children:
                if not hasattr(child, "data"):  # the slash
                    posonly, args = args, []
                elif child.data in ("kwparams", "lambda_kwparams"):
                    kwarg = self.kwparams(child)
                elif child.data in ("starparams", "lambda_star"):
                    vararg, kwonly, kwarg = self.starparams(child)
                else:
                    param = self.paramvalue(child)
                    if param.default:
                        seen_default = True
                    elif seen_default:
                        self.fail(
                            "parameter without default follows parameter with default",
                            child,
                        )
                    args.append(param)
        finally:
            self.param_names = outer_names
        return Arguments(posonly, args, vararg, kwonly, kwarg)

    def paramvalue(self, tree) -> ArgDef:
        if tree.data == "lambda_param":
            name, default = tree.children
            return self.param(name, default)
        typed, default = tree.children
        name, annotation = typed.children
        return self.param(name, default, annotation)

    def kwparams(self, tree) -> ArgDef:
        (child,) = tree.children
        if tree.data == "lambda_kwparams":
            return self.param(child)
        name, annotation = child.children
        return self.param(name, None, annotation)

    def starparams(self, tree):
        vararg = kwarg = None
        kwonly = []
        for i, child in enumerate(tree.children):
            if child.data in ("kwparams", "lambda_kwparams"):
                kwarg = self.kwparams(child)
            elif child.data in ("paramvalue", "lambda_param"):
                kwonly.append(self.paramvalue(child))
            elif child.data == "vararg":
                name, annotation = child.children
                vararg = self.param(name, None, annotation)
            else:  # the name of a lambda star
                vararg = self.param(child)
        return vararg, kwonly, kwarg

    # --- targets -------------------------------------------------------------

    def target(self, tree, verb="assign to", inside=False):
        """
        Convert an assignment, deletion or binding target.
        """
        data = tree.data
        if data == "group":
            return self.target(tree.children[0], verb, inside)
        if data in ("tuple", "list"):
            self.stack.append(tree.meta)
            try:
                items = [self.target(c, verb, True) for c in tree.children]
            finally:
                self.stack.pop()
            return (Tuple if data == "tuple" else List)(items)
        if data == "star":
            if verb == "delete":
                self.fail("cannot delete starred expression", tree)
            if not inside:
                self.fail("starred assignment target must be in a list or tuple", tree)
            return Starred(self.target(tree.children[0], verb))
        if data == "placeholder":
            node = self.target_value(tree)
        else:
            node = self.visit(tree)
        bad = _invalid_target(node, verb, inside)
        if bad:
            self.fail(f"cannot {verb} {bad}", tree)
        return node

    def single_target(self, tree, message):
        """
        A target that is a name, an attribute or an item.
        """
        node = (
            self.target_value(tree) if tree.data == "placeholder" else self.visit(tree)
        )
        if not isinstance(node, (Name, GetAttr, GetItem)):
            self.fail(message.format(_describe(node)), tree)
        return node

    # --- simple statements ---------------------------------------------------

    def operand(self, tree):
        """
        The value of a tree that stands alone as a statement: a placeholder can
        be a statement.
        """
        if tree.data == "placeholder":
            value = self.value(tree.children[0])
            if isinstance(value, Stmt):
                return value
        return self.expr(tree)

    def t_expr_stmt(self, tree):
        node = self.operand(tree.children[0])
        return node if isinstance(node, Stmt) else ExprStmt(node)

    def t_yield_stmt(self, tree):
        return ExprStmt(self.expr(tree.children[0]))

    def expression_statement(self, tree):
        """
        The expression of a statement that is only an expression, or the statement
        that its placeholder stands for.
        """
        self.stack.append(tree.meta)
        try:
            if tree.data == "yield_stmt":
                return self.expr(tree.children[0])
            return self.operand(tree.children[0])
        finally:
            self.stack.pop()

    def t_assign(self, tree):
        target, value = tree.children
        return Assign([self.target(target)], self.expr(value))

    def t_multi_assign(self, tree):
        *targets, value = tree.children
        return Assign([self.target(t) for t in targets], self.expr(value))

    def t_ann_assign(self, tree):
        target, annotation, value = tree.children
        target = self.single_target(
            target, "only single target (not {}) can be annotated"
        )
        return AnnAssign(target, self.expr(annotation), self.optional(value))

    def t_inplace(self, tree):
        target, op, value = tree.children
        message = "'{}' is an illegal expression for augmented assignment"
        target = self.single_target(target, message)
        return Inplace(InplaceOpEnum.from_name(str(op)), target, self.expr(value))

    def t_del_stmt(self, tree):
        return Del(self.target(tree.children[0], "delete"))

    def t_pass_stmt(self, tree):
        return Cmd.Pass()

    def t_break_stmt(self, tree):
        return Cmd.Break()

    def t_continue_stmt(self, tree):
        return Cmd.Continue()

    def t_return_stmt(self, tree):
        return Return(self.optional(tree.children[0]))

    def t_raise_stmt(self, tree):
        exc, cause = tree.children
        return Raise(self.optional(exc), self.optional(cause))

    def t_assert_stmt(self, tree):
        test, msg = tree.children
        return Assert(self.expr(test), self.optional(msg))

    def t_global_stmt(self, tree):
        return Global([self.name(c) for c in tree.children])

    def t_nonlocal_stmt(self, tree):
        return Nonlocal([self.name(c) for c in tree.children])

    def t_type_alias(self, tree):
        name, params, value = tree.children
        return TypeAlias(self.name(name), self.expr(value), self.type_params(params))

    def type_params(self, tree) -> list:
        return [] if tree is None else [self.visit(c) for c in tree.children]

    def t_type_var(self, tree):
        name, bound, default = tree.children
        return TypeVarDef(self.name(name), self.optional(bound), self.optional(default))

    def t_type_var_tuple(self, tree):
        name, default = tree.children
        return TypeVarTupleDef(self.name(name), self.optional(default))

    def t_param_spec(self, tree):
        name, default = tree.children
        return ParamSpecDef(self.name(name), self.optional(default))

    # --- imports -------------------------------------------------------------

    def dotted(self, tree) -> str:
        return ".".join(self.name(c, dotted=True) for c in tree.children)

    def t_import_names(self, tree):
        aliases = []
        for pair in tree.children:
            name, asname = pair.children
            aliases.append(
                Alias(self.dotted(name), None if asname is None else self.name(asname))
            )
        return Import(aliases)

    def t_import_from(self, tree):
        module, imports = tree.children
        children = module.children
        if len(children) == 1 and not hasattr(children[0], "data"):
            dots, qname = children[0], None
        else:
            dots, qname = children
        level = 0 if dots is None else len(dots)
        module = None if qname is None else self.dotted(qname)
        if imports.data == "star_import":
            aliases = [Alias("*")]
        else:
            aliases = []
            for pair in imports.children:
                name, asname = pair.children
                aliases.append(
                    Alias(
                        self.name(name), None if asname is None else self.name(asname)
                    )
                )
        return ImportFrom(module, aliases, level=level)

    # --- compound statements -------------------------------------------------

    def t_suite(self, tree):
        return Block([self.visit(c) for c in tree.children])

    def block(self, tree):
        return None if tree is None else self.visit(tree)

    def t_if_stmt(self, tree):
        *branches, other = tree.children
        other = self.block(other)
        for i in range(len(branches) - 2, -1, -2):
            cond, body = branches[i], branches[i + 1]
            other = If(self.expr(cond), self.visit(body), other)
        return other

    def t_while_stmt(self, tree):
        cond, body, other = tree.children
        return While(self.expr(cond), self.visit(body), self.block(other))

    def t_for_stmt(self, tree):
        is_async, target, source, body, other = tree.children
        return For(
            self.target(target),
            self.expr(source),
            self.visit(body),
            self.block(other),
            is_async=is_async is not None,
        )

    def t_with_item(self, tree):
        context, target = tree.children
        return WithItem(
            self.expr(context), None if target is None else self.target(target)
        )

    def with_items(self, items):
        """
        The with items. A parenthesized list of items is one item for each
        element, as in Python: ``with (a as b, c):``.
        """
        if len(items) == 1 and items[0].children[1] is None:
            context = items[0].children[0]
            if context.data == "group" and context.children[0].data == "with_as":
                context = context.children[0]
                return [self.with_as_item(context)]
            elems = context.children
            if (
                context.data == "tuple"
                and elems
                and all(c.data != "star" for c in elems)
            ):
                return [
                    self.with_as_item(c)
                    if c.data == "with_as"
                    else WithItem(self.expr(c))
                    for c in elems
                ]
        return [self.visit(item) for item in items]

    def with_as_item(self, tree):
        context, target = tree.children
        return WithItem(self.expr(context), self.target(target))

    def t_with_stmt(self, tree):
        is_async, *items, body = tree.children
        return With(
            self.with_items(items), self.visit(body), is_async=is_async is not None
        )

    def t_try_finally(self, tree):
        body, final = tree.children
        return Try(self.visit(body), [], None, self.visit(final))

    def t_try_stmt(self, tree):
        body, *rest = tree.children
        *clauses, other, final = rest
        kinds = []
        handlers = []
        for clause in clauses:
            star = len(clause.children) > 1 and clause.children[0] is not None
            kinds.append(star)
            if star != kinds[0]:
                self.fail(
                    "cannot have both 'except' and 'except*' on the same 'try'", clause
                )
            handlers.append(self.visit(clause))
        return Try(
            self.visit(body),
            handlers,
            self.block(other),
            self.block(final),
            is_star=kinds[0],
        )

    def t_except_clause(self, tree):
        children = tree.children
        if len(children) == 1:
            return ExceptHandler(None, None, self.visit(children[0]))
        if len(children) == 3:
            _, types, body = children
            return ExceptHandler(self.expr(types), None, self.visit(body))
        _, types, name, body = children
        return ExceptHandler(
            self.expr(types),
            None if name is None else self.name(name),
            self.visit(body),
        )

    def t_decorators(self, tree):
        return [self.expr(d.children[0]) for d in tree.children]

    def t_func_def(self, tree):
        decorators, is_async, name, type_params, params, returns, body = tree.children
        return Function(
            self.name(name),
            Arguments() if params is None else self.parameters(params),
            self.visit(body),
            self.optional(returns),
            None if decorators is None else self.visit(decorators),
            is_async=is_async is not None,
            type_params=self.type_params(type_params),
        )

    def t_class_def(self, tree):
        decorators, name, type_params, args, body = tree.children
        bases = [] if args is None else self.call_args(args, generator=False)
        return ClassDef(
            self.name(name),
            bases,
            self.visit(body),
            None if decorators is None else self.visit(decorators),
            type_params=self.type_params(type_params),
        )

    def t_match_stmt(self, tree):
        subject, *cases = tree.children
        return Match(self.expr(subject), [self.visit(c) for c in cases])

    def t_case_block(self, tree):
        pattern, guard, body = tree.children
        return MatchCase(self.pattern(pattern), self.visit(body), self.optional(guard))

    # --- patterns ------------------------------------------------------------

    def pattern(self, tree):
        self.stack.append(tree.meta)
        try:
            return getattr(self, "p_" + tree.data)(tree)
        except SyntaxError, TemplateError:
            raise
        except (TypeError, ValueError) as exc:
            raise self.error(str(exc)) from exc
        finally:
            self.stack.pop()

    def patterns(self, trees) -> list:
        return [self.pattern(t) for t in trees]

    def literal(self, tree):
        """
        The expression of a literal pattern.
        """
        self.in_pattern = True
        try:
            return self.visit(tree)
        finally:
            self.in_pattern = False

    def p_as_pattern(self, tree):
        pattern, name = tree.children
        name = self.name(name)
        if name == "_":
            self.fail("cannot use '_' as a target", tree)
        return MatchAs(self.pattern(pattern), name)

    def p_or_pattern(self, tree):
        return MatchOr(self.patterns(tree.children))

    def p_capture_pattern(self, tree):
        return MatchAs(None, self.name(tree.children[0]))

    def p_wildcard_pattern(self, tree):
        return MatchAs()

    def dotted_value(self, base, attrs):
        node = self.value_name(base)
        for attr in attrs:
            node = GetAttr(node, self.name(attr))
        return node

    def value_name(self, tree):
        if tree.data == "placeholder":
            token = tree.children[0]
            value = self.value(token)
            if isinstance(value, str):
                return Name(self.name(tree))
            return self.t_placeholder(tree)
        return Name(self.name(tree))

    def p_value_pattern(self, tree):
        base, *attrs = tree.children
        return MatchValue(self.dotted_value(base, attrs))

    def p_group_pattern(self, tree):
        return self.pattern(tree.children[0])

    def p_sequence_pattern(self, tree):
        return MatchSequence(self.patterns(tree.children))

    def p_star_pattern(self, tree):
        return MatchStar(self.name(tree.children[0]))

    def p_star_wildcard_pattern(self, tree):
        return MatchStar()

    def p_mapping_pattern(self, tree):
        keys, patterns, rest = [], [], None
        for body in tree.children:
            for item in body.children:
                if item.data == "mapping_rest":
                    rest = self.name(item.children[0])
                    continue
                key, *attrs, pattern = item.children
                if key.data in ("name", "placeholder"):
                    keys.append(self.dotted_value(key, attrs))
                else:
                    keys.append(self.literal(key))
                patterns.append(self.pattern(pattern))
        return MatchMapping(keys, patterns, rest)

    def p_class_pattern(self, tree):
        base, *attrs, args = tree.children
        patterns, names, kwd_patterns = [], [], []
        for arg in [] if args is None else args.children:
            if arg.data == "keyword_pattern":
                name, pattern = arg.children
                names.append(self.name(name))
                kwd_patterns.append(self.pattern(pattern))
            else:
                patterns.append(self.pattern(arg))
        return MatchClass(self.dotted_value(base, attrs), patterns, names, kwd_patterns)

    def pattern_literal(self, tree):
        return MatchValue(self.literal(tree))

    p_signed_number = p_complex_pattern = p_strings = pattern_literal
    p_none = p_true = p_false = p_int = p_float = p_complex = pattern_literal
    p_hex = p_oct = p_bin = pattern_literal

    def t_signed_number(self, tree):
        *sign, number = tree.children
        node = self.expr(number)
        return UnaryOp(UnaryOpEnum.NEG, node) if sign else node

    def t_complex_pattern(self, tree):
        real, op, imag = tree.children
        return BinOp(
            BinaryOpEnum.from_name(str(op)),
            self.visit(real),
            _number("complex", str(imag)),
        )


# ==============================================================================
# PUBLIC FUNCTIONS
# ==============================================================================


def _build(source, values, convert):
    """
    Parse the source, check the template values and apply convert(builder,
    trees) to the statement trees.
    """
    tree = _parse_tree(source)
    placeholders = {
        _placeholder_key(t)
        for t in tree.scan_values(lambda v: getattr(v, "type", None) == "PLACEHOLDER")
    }
    missing = sorted(placeholders - values.keys())
    if missing:
        names = ", ".join(f"${name}" for name in missing)
        raise TemplateError(f"missing values for placeholders: {names}")
    unused = sorted(values.keys() - placeholders)
    if unused:
        names = ", ".join(unused)
        raise TemplateError(f"values for names that are not placeholders: {names}")
    return convert(_Builder(values), _statement_trees(tree))


def _single(builder, trees, what):
    if len(trees) != 1:
        position = trees[1] if trees else None
        raise builder.error(f"expected {what}", position)
    return trees[0]


def parse(source, /, **values):
    """
    Parse a source string into an expression, a statement or a Block.

    The result is an expression if the source is one expression, a statement if
    it is a single statement and a Block if there are several statements.
    Placeholders ``$name`` take the value of the keyword argument ``name``.

    Examples:
        >>> parse("x + 1")
        BinOp(Op.ADD, Name('x'), Atom(1))
        >>> parse("$x = 1", x="y").source()
        'y = 1'
    """

    def convert(builder, trees):
        if len(trees) == 1 and trees[0].data in ("expr_stmt", "yield_stmt"):
            return builder.expression_statement(trees[0])
        stmts = [builder.visit(t) for t in trees]
        return stmts[0] if len(stmts) == 1 else Block(stmts)

    return _build(source, values, convert)


def parse_expr(source, /, **values):
    """
    Parse a source string with one expression. Return the expression node.

    Examples:
        >>> parse_expr("f(x, *y)").source()
        'f(x, *y)'
    """

    def convert(builder, trees):
        tree = _single(builder, trees, "an expression")
        if tree.data not in ("expr_stmt", "yield_stmt"):
            raise builder.error("expected an expression", tree)
        node = builder.expression_statement(tree)
        if isinstance(node, Stmt):
            raise TemplateError("the value of the placeholder is a statement")
        return node

    return _build(source, values, convert)


def parse_stmt(source, /, **values):
    """
    Parse a source string with one statement. Return the statement node.

    An expression is an ExprStmt node.

    Examples:
        >>> parse_stmt("x = $v", v=1).source()
        'x = 1'
    """

    def convert(builder, trees):
        return builder.visit(_single(builder, trees, "a single statement"))

    return _build(source, values, convert)


def parse_block(source, /, **values):
    """
    Parse a source string with any number of statements. Return a Block.

    Examples:
        >>> parse_block("x = 1\\ny = 2").source()
        'x = 1\\ny = 2'
    """

    def convert(builder, trees):
        return Block([builder.visit(t) for t in trees])

    return _build(source, values, convert)
