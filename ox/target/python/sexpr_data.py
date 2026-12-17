"""
Python nodes as plain data.

``to_sexpr(node)`` returns the S-expression that creates a node, made only of
built-in values, and ``from_sexpr(data)`` is its inverse. See the S-expression
data section of the tutorial for the format.

The structure of each node class is declared in its ``Meta`` (``sexpr_signature``
and ``sexpr_options``) and the heads come from the S table of the class, so the
data cannot differ from the heads of ``S``.
"""

from difflib import get_close_matches
from functools import lru_cache

from ...ast import Tree
from ...ast.ast_base import AST, split_kind
from ...ast.wrapper import Wrapper, unwrap
from ...tree import NodeOrLeaf
from .expr_ast import (
    Expr,
    PyAtom,
    Atom,
    Name,
    ArgDef,
    Arguments,
    Comprehension,
    Keyword,
    Starred,
)
from .pattern_ast import Pattern
from .stmt_ast import (
    Stmt,
    Alias,
    Block,
    Cmd,
    ExceptHandler,
    ExprStmt,
    MatchCase,
    WithItem,
)
from .type_param_ast import TypeParam
from .utils import Cmd as CmdEnum
from .wrapper import sexpr_map

__all__ = ["SexprError", "from_sexpr", "to_sexpr"]


class SexprError(ValueError):
    """
    Invalid S-expression data. The message starts with the position of the
    problem in the data, e.g., ``data[2][1]``.
    """

    def __init__(self, path: tuple, message: str):
        self.path = "data" + "".join(f"[{p!r}]" for p in path)
        super().__init__(f"{self.path}: {message}")


def to_sexpr(obj):
    """
    Return a node, a wrapped node (``py.x + 1``) or a fluent builder as plain
    data. The method ``node.to_sexpr()`` does the same for plain nodes, but
    attribute access on a wrapped node builds an expression.
    """
    return unwrap(obj).to_sexpr()


# ==============================================================================
# ENCODING
# ==============================================================================


def encode_kind(node, kind, value):
    """
    Data for a value of the given kind, which a node has in one of its fields.
    """
    match kind:
        case "name" | "module":
            return value.value if isinstance(value, Name) else value
        case "block":
            return [encode_kind(node, "stmt", child) for child in value.children]
        case "stmt":
            return (
                value.expr.to_sexpr()
                if isinstance(value, ExprStmt)
                else value.to_sexpr()
            )
        case "params":
            return _encode_params(value)
        case "param":
            return _encode_param(value) if value else None
        case "alias":
            return value.value if value.asname is None else value.to_sexpr()
        case "withitem":
            if value.target:
                return ("as", value.context.to_sexpr(), value.target.to_sexpr())
            return value.context.to_sexpr()
    return AST._sexpr_encode(node, kind, value)


def _encode_param(param: ArgDef):
    if param.default or param.annotation:
        return param.to_sexpr()
    return param.name


def _encode_params(args: Arguments):
    """
    The list of parameters in source order, or the "arguments" head if the list
    cannot have the annotation of *args or **kwargs.
    """
    if any(p and p.annotation for p in (args.vararg, args.kwarg)):
        return args.to_sexpr()
    items = [_encode_param(p) for p in args.posonly.children]
    if items:
        items.append("/")
    items.extend(_encode_param(p) for p in args.args.children)
    if args.vararg:
        items.append("*" + args.vararg.name)
    elif args.kwonly.children:
        items.append("*")
    items.extend(_encode_param(p) for p in args.kwonly.children)
    if args.kwarg:
        items.append("**" + args.kwarg.name)
    return items


# ==============================================================================
# DECODING
# ==============================================================================


def from_sexpr(data):
    """
    Create a node from plain data. It is the inverse of ``to_sexpr``.

    The data can have nodes and wrapped nodes, which are copied. A tuple is an
    S-expression, a str is a string literal and a list is a block. Invalid data
    raises SexprError, with the position of the problem.
    """
    return _top(data, ())


def _describe(data) -> str:
    if isinstance(data, NodeOrLeaf):
        return f"{type(data).__name__} node"
    return type(data).__name__


def _top(data, path):
    data = unwrap(data)
    if isinstance(data, NodeOrLeaf):
        return data.copy()
    if isinstance(data, tuple):
        return _node(data, path)
    if isinstance(data, list):
        return Block(_decode_list("stmt", data, path))
    return _atom(data, path)


def _atom(data, path):
    if isinstance(data, PyAtom):
        return Atom(data)
    if isinstance(data, (list, dict)):
        raise SexprError(
            path,
            f"expected a value or an S-expression, got {type(data).__name__} "
            "(a list is a block or a list of arguments, a dict has options)",
        )
    raise SexprError(path, f"cannot convert {_describe(data)} to a node")


@lru_cache(None)
def _registry() -> dict:
    """
    Class of each head, from the heads declared by the node classes.
    """
    registry = {}
    for root in (Expr, Stmt):
        for cls in root._meta.subclasses:
            for head in cls._meta.sexpr_heads:
                registry.setdefault(head, cls)
    return registry


def _arity(items) -> str:
    low = sum(1 for _, s in items if s in ("", "+"))
    if any(s in ("*", "+") for _, s in items):
        return f"at least {low}"
    return str(low) if low == len(items) else f"{low} to {len(items)}"


def _node(data: tuple, path):
    """
    Create a node from an S-expression.
    """
    if not data or not isinstance(data[0], str):
        found = _describe(data[0]) if data else "an empty tuple"
        raise SexprError(
            path, f"the head of an S-expression must be a str, got {found}"
        )
    head = data[0]
    cls = _registry().get(head)
    if cls is None:
        msg = f"unknown head {head!r}"
        close = get_close_matches(head, _registry(), n=3)
        if head == "let":
            msg += ", use '=' or an inplace operator"
        elif close:
            msg += f", did you mean {', '.join(map(repr, close))}?"
        raise SexprError((*path, 0), msg)

    args = list(data[1:])
    options = args.pop() if args and isinstance(args[-1], dict) else {}
    try:
        signature, option_kinds = cls._sexpr_signature_for(head, len(args))
    except ValueError as exc:
        raise SexprError(path, str(exc)) from None
    values = _positional(head, signature, args, path)
    if options and not option_kinds:
        raise SexprError((*path, len(data) - 1), f"{head!r} takes no options")
    kwargs = _options(head, option_kinds, options, (*path, len(data) - 1))

    try:
        return sexpr_map[head](*values, **kwargs)
    except (TypeError, ValueError) as exc:
        raise SexprError(path, f"cannot create {head!r}: {exc}") from None


def _positional(head, signature, args, path) -> list:
    items = [split_kind(item) for item in signature]
    n_args = len(args)
    n_var = [s in ("*", "+") for _, s in items]
    low = sum(1 for _, s in items if s in ("", "+"))
    if n_args < low or (not any(n_var) and n_args > len(items)):
        plural = "" if _arity(items) == "1" else "s"
        raise SexprError(
            path, f"{head!r} takes {_arity(items)} argument{plural}, got {n_args}"
        )

    # Optional items come last, a variadic one takes the extra arguments.
    values = []
    pos = 0
    for i, (kind, suffix) in enumerate(items):
        if suffix in ("*", "+"):
            after = len(items) - i - 1
            count = n_args - pos - after
        else:
            count = 1 if pos < n_args else 0
        for _ in range(count):
            values.append(_decode(kind, args[pos], (*path, pos + 1)))
            pos += 1
    return values


def _options(head, kinds, options, path) -> dict:
    kwargs = {}
    for key, value in options.items():
        if not isinstance(key, str):
            raise SexprError(path, f"option names must be str, got {_describe(key)}")
        kind = kinds.get(key, kinds.get("*"))
        if kind is None:
            known = ", ".join(map(repr, kinds)) or "none"
            raise SexprError(
                (*path, key), f"unknown option {key!r} of {head!r} (options: {known})"
            )
        kwargs[key] = _decode(kind, value, (*path, key))
    return kwargs


def _decode(kind: str, data, path):
    if kind.startswith("["):
        return _decode_list(kind[1:-1], data, path)
    return _KINDS[kind](data, path)


def _decode_list(kind: str, data, path) -> list:
    if isinstance(data, Wrapper):
        data = unwrap(data)
    if isinstance(data, Block) and kind == "stmt":
        return [child.copy() for child in data.children]
    if isinstance(data, Tree):
        data = list(data.children)
    if not isinstance(data, list):
        raise SexprError(path, f"expected a list, got {_describe(data)}")
    return [_decode(kind, item, (*path, i)) for i, item in enumerate(data)]


def _of_class(data, path, classes, what):
    """
    Node from an S-expression or a node, that must be of one of the classes.
    """
    data = unwrap(data)
    if isinstance(data, tuple):
        node = _node(data, path)
    elif isinstance(data, NodeOrLeaf):
        node = data.copy()
    else:
        raise SexprError(path, f"expected {what}, got {_describe(data)}")
    if not isinstance(node, classes):
        raise SexprError(path, f"expected {what}, got {_describe(node)}")
    return node


def _expr(data, path):
    data = unwrap(data)
    if isinstance(data, (tuple, NodeOrLeaf)):
        node = _of_class(data, path, Expr, "an expression")
        if isinstance(node, (Pattern, TypeParam)):
            raise SexprError(path, f"expected an expression, got {_describe(node)}")
        return node
    return _atom(data, path)


def _target(data, path):
    if isinstance(data, str):
        return Name(data)
    return _expr(data, path)


def _stmt(data, path):
    data = unwrap(data)
    if isinstance(data, str) and data in (c.value for c in CmdEnum):
        return Cmd(CmdEnum(data))
    if isinstance(data, (tuple, NodeOrLeaf)):
        return _of_class(data, path, (Expr, Stmt), "a statement")
    return _atom(data, path)


def _block(data, path):
    data = unwrap(data)
    if isinstance(data, NodeOrLeaf) and not isinstance(data, Block):
        return [_stmt(data, path)]
    return _decode_list("stmt", data, path)


def _name(data, path):
    data = unwrap(data)
    if isinstance(data, Name):
        return data.value
    if isinstance(data, str):
        return data
    raise SexprError(path, f"expected a name (a str), got {_describe(data)}")


def _module(data, path):
    return None if data is None else _name(data, path)


def _str(data, path):
    if isinstance(data, str):
        return data
    raise SexprError(path, f"expected a str, got {_describe(data)}")


def _int(data, path):
    if isinstance(data, int) and not isinstance(data, bool):
        return data
    raise SexprError(path, f"expected an int, got {_describe(data)}")


def _any(data, path):
    if isinstance(data, PyAtom):
        return data
    raise SexprError(path, f"expected a literal value, got {_describe(data)}")


def _param(data, path):
    data = unwrap(data)
    if isinstance(data, str):
        return data
    return _of_class(data, path, (ArgDef, Name), "a parameter")


def _params(data, path):
    data = unwrap(data)
    if isinstance(data, (tuple, Arguments)):
        return _of_class(data, path, Arguments, "parameters")
    if not isinstance(data, list):
        raise SexprError(path, f"expected a list of parameters, got {_describe(data)}")
    items = []
    for i, item in enumerate(data):
        item = unwrap(item)
        if isinstance(item, str):
            items.append(item)
        else:
            classes = (ArgDef, Name, Keyword)
            items.append(_of_class(item, (*path, i), classes, "a parameter"))
    return items


def _alias(data, path):
    data = unwrap(data)
    if isinstance(data, str):
        return data
    return _of_class(data, path, Alias, "an imported name")


def _withitem(data, path):
    data = unwrap(data)
    if isinstance(data, (tuple, NodeOrLeaf)):
        return _of_class(data, path, (Expr, WithItem), "a with item")
    return _atom(data, path)


def _pair(second):
    def decode(data, path):
        if isinstance(data, list):
            if len(data) != 2:
                raise SexprError(path, f"expected a pair, got {len(data)} items")
            return [_expr(data[0], (*path, 0)), second(data[1], (*path, 1))]
        return None

    return decode


def _dictitem(data, path):
    pair = _pair(_expr)(data, path)
    if pair is not None:
        return pair
    node = _of_class(data, path, Starred, "a [key, value] pair or ('dstar', mapping)")
    if not node.kwstar:
        raise SexprError(path, "expected a [key, value] pair or ('dstar', mapping)")
    return node


def _mapitem(data, path):
    pair = _pair(lambda d, p: _of_class(d, p, Pattern, "a pattern"))(data, path)
    if pair is None:
        raise SexprError(path, f"expected a [key, pattern] pair, got {_describe(data)}")
    return pair


def _op(data, path):
    return _str(data, path)


def _class_kind(cls, what):
    return lambda data, path: _of_class(data, path, cls, what)


_KINDS = {
    "expr": _expr,
    "target": _target,
    "stmt": _stmt,
    "block": _block,
    "name": _name,
    "module": _module,
    "str": _str,
    "int": _int,
    "any": _any,
    "op": _op,
    "param": _param,
    "params": _params,
    "alias": _alias,
    "withitem": _withitem,
    "dictitem": _dictitem,
    "mapitem": _mapitem,
    "pattern": _class_kind(Pattern, "a pattern"),
    "comp": _class_kind(Comprehension, "a comprehension clause"),
    "handler": _class_kind(ExceptHandler, "an except clause"),
    "case": _class_kind(MatchCase, "a case clause"),
    "typeparam": _class_kind(TypeParam, "a type parameter"),
}
