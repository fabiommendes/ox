import ast as pyast
import math
import re
from typing import Union

from ...tree import Node
from .utils import SexprMixin, STANDALONE_HEADS
from .operators import (
    UnaryOp as UnaryOpEnum,
    BinaryOp as BinaryOpEnum,
    ComparisonOp,
    PRECEDENCE_LAMBDA,
    PRECEDENCE_TERNARY,
    PRECEDENCE_OR,
    PRECEDENCE_AND,
    PRECEDENCE_COMPARE,
    PRECEDENCE_BIT_OR,
    PRECEDENCE_UNARY,
    PRECEDENCE_AWAIT,
    PRECEDENCE_PRIMARY,
    PRECEDENCE_ATOM,
)
from ... import ast
from ...ast import Tree
from ...ast.utils import wrap_tokens, attr_property, intersperse

PyAtom = (type(None), type(...), bool, int, float, complex, str, bytes)
PyAtomT = Union[None, bool, int, float, complex, str, bytes]  # ..., NotImplemented
PyContainerT = Union[list, tuple, set, dict]

__all__ = [
    "Expr",
    "ExprLeaf",
    "ExprNode",
    "Void",
    "to_expr",
    "to_target",
    "register_expr",
    "Atom",
    "Name",
    "FString",
    "And",
    "Or",
    "BinOp",
    "UnaryOp",
    "Compare",
    "GetAttr",
    "GetItem",
    "Slice",
    "Call",
    "Ternary",
    "Lambda",
    "Arguments",
    "ArgDef",
    "Await",
    "Yield",
    "YieldFrom",
    "Walrus",
    "Comprehension",
    "ListComp",
    "SetComp",
    "GeneratorExp",
    "DictComp",
    "Container",
    "Tuple",
    "List",
    "Set",
    "Dict",
    "Starred",
    "Keyword",
    "As",
]


class Expr(SexprMixin, ast.Expr):
    """
    Base class for Python AST nodes that represent expressions.

    The precedence_level of an expression follows the constants of
    ox.target.python.operators: a child with a lower level than its context
    requires is printed inside parenthesis.
    """

    precedence_level = PRECEDENCE_ATOM

    class Meta:
        root = True
        abstract = True

    def attr(self, attr: str) -> "Expr":
        return GetAttr(self, attr)

    def index(self, value) -> "Expr":
        return GetItem(self, to_expr(value))

    def call(*args, **kwargs):
        self, *args = args
        return Call.from_args(self, *args, **kwargs)

    def binary_op(self, op, other: "Expr") -> "Expr":
        op = BinaryOpEnum.from_name(op)
        return BinOp(op, self, to_expr(other))

    def unary_op(self, op) -> "Expr":
        op = UnaryOpEnum.from_name(op)
        return UnaryOp(op, self)

    def comparison_op(self, op, other, *args) -> "Expr":
        return Compare(op, [self, other, *args])

    def free_vars(self, exclude=(), include=()):
        """
        Return the names read by the expression that it does not bind itself.
        """
        from .scope import free_names

        names = free_names(self)
        names.difference_update(exclude)
        names.update(include)
        return names

    def tokens_at_least(self, child, minimum, ctx):
        """
        Yield tokens of child, in parenthesis if its precedence is lower than
        the given minimum.
        """
        yield from wrap_tokens(child.tokens(ctx), child.precedence_level < minimum)


class ExprLeaf(ast.ExprLeaf, Expr):
    """
    Base class for Python Expression leaf nodes.
    """

    class Meta:
        abstract = True


class ExprNode(ast.ExprNode, Expr):
    """
    Base class for Python Expression leaf nodes.
    """

    class Meta:
        abstract = True


class Void(ast.VoidMixin, Expr):
    """
    Empty node.

    Used to represent absence in places that require an optional expression
    node.
    """

    class Meta:
        sexpr_signature = ()

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"void": cls}

    def _sexpr_args(self):
        return []

    def attr(self, attr: str) -> Expr:
        raise TypeError("invalid operation with void node: getattr")

    def index(self, value) -> Expr:
        raise TypeError("invalid operation with void node: getindex")

    def binary_op(self, op, other) -> Expr:
        raise TypeError("invalid operation with void node: binary operator")

    def unary_op(self, op) -> Expr:
        raise TypeError("invalid operation with void node: unary operator")

    def comparison_op(self, op, other, *args) -> Expr:
        raise TypeError("invalid operation with void node: comparison operator")

    def from_static_children(self):
        return Void()


to_expr = Expr._meta.coerce
register_expr = to_expr.register


def to_expr_or_none(x) -> Expr:
    """
    Convert to expression, but None means an absent (Void) expression.
    """
    return Void() if x is None else to_expr(x)


def to_expr_or_name(x):
    """
    Convert to expression, but a string is a name.
    """
    if isinstance(x, str):
        return Name(x)
    return to_expr(x)


def to_target(x) -> Expr:
    """
    Convert to an expression that is the target of an assignment or binding.

    A string is a name, even inside lists and tuples, unlike to_expr(), where a
    string is a string literal.
    """
    if isinstance(x, (list, tuple)):
        return (List if isinstance(x, list) else Tuple)(map(to_target, x))
    return to_expr_or_name(x)


# ==============================================================================
# LEAF NODES
# ==============================================================================


class Atom(ast.AtomMixin, ExprLeaf):
    """
    Atomic data such as numbers, strings, etc.

    Value is always known statically and is represented by the corresponding
    Python value.
    """

    class Meta:
        types = PyAtom
        sexpr_signature = ("any",)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"atom": cls}

    def to_sexpr(self):
        """
        The value itself. A str that is a command when alone has the head.
        """
        value = self.value
        if isinstance(value, str) and value in STANDALONE_HEADS:
            return ("atom", value)
        return value

    def from_static_children(self, value):
        if isinstance(value, PyAtom):
            return Atom(value, **self._attrs)
        raise TypeError

    def _repr_as_child(self):
        return self._repr()

    def _source(self):
        value = self.value
        if value is ...:
            return "..."
        if isinstance(value, float) and not math.isfinite(value):
            if math.isnan(value):
                return "float('nan')"
            return "float('inf')" if value > 0 else "-float('inf')"
        return repr(value)

    @property
    def precedence_level(self):
        # Negative numbers are unary expressions: (-1) ** 2, (-1).real
        return PRECEDENCE_UNARY if self._source().startswith("-") else PRECEDENCE_ATOM

    def tokens(self, ctx):
        yield self._source()


class Name(ast.NameMixin, ExprLeaf):
    """
    A Python name
    """

    class Meta:
        types = (str,)
        sexpr_signature = ("name",)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"name": cls}

    def _sexpr_args(self):
        return [self.value]

    def from_static_children(self, value):
        return to_expr(value)


class FString(ExprLeaf):
    """
    Opaque string literal, kept as source code.

    It represents any string literal that cannot be reduced to a constant: an
    f-string or t-string, possibly concatenated to other string literals. The
    value is the source text, including prefix and quotes. It is not analyzed
    (free_vars does not see names inside replacement fields).
    """

    value: str

    class Meta:
        sexpr_signature = ("str",)

    def _sexpr_args(self):
        return [self.value]

    def __init__(self, value, **kwargs):
        try:
            tree = pyast.parse(value, mode="eval").body
        except SyntaxError as exc:
            raise ValueError(f"invalid string literal: {value!r}") from exc
        valid = (pyast.JoinedStr, pyast.TemplateStr)
        if not isinstance(tree, valid) and not (
            isinstance(tree, pyast.Constant) and isinstance(tree.value, (str, bytes))
        ):
            raise ValueError(f"not a string literal: {value!r}")
        super().__init__(value, **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"fstring": cls}

    def tokens(self, ctx):
        yield self.value


# ==============================================================================
# VARIADIC NODES
# ==============================================================================


class Variadic(ExprNode):
    """
    Base class for nodes that hold a plain list of children.
    """

    class Meta:
        abstract = True

    def __init__(self, children, **kwargs):
        Node.__init__(self, [to_expr(c) for c in children], **kwargs)

    def _simplify_or_copy(self, recur):
        new = object.__new__(type(self))
        new._parent = None
        new._attrs = self._attrs.copy()
        new._children = []
        for child in self._children:
            child = recur(child)
            child._parent = new
            new._children.append(child)
        return new

    def __repr__(self):
        return f"{type(self).__name__}({list(self._children)!r})"


class Compare(Variadic):
    """
    Chains of comparison operators.

    It is necessary to distinguish Compare() from BinOp() since the first accept
    arbitrary chains of comparison operations like (a < b < c).

    The first argument is a comparison operator or a list of n - 1 operators for
    n operands. A single operator is used between all operands.
    """

    __slots__ = ("_tag",)
    precedence_level = PRECEDENCE_COMPARE

    class Meta:
        sexpr_signature = ("expr", "expr", "expr*")

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        def same_operator(op):
            return lambda *operands: cls(op, operands)

        def mixed(*items):
            operands, ops = items[::2], items[1::2]
            return cls(ops, operands)

        symbols = {"compare": mixed}
        for op in ComparisonOp:
            symbols[op] = symbols[op.value] = same_operator(op)
        return symbols

    @property
    def op_list(self):
        if isinstance(self._tag, ComparisonOp):
            return [self._tag] * (len(self._children) - 1)
        return self._tag

    def _sexpr_head(self):
        ops = set(self.op_list)
        return ops.pop().value if len(ops) == 1 else "compare"

    def _sexpr_args(self):
        operands = [child.to_sexpr() for child in self._children]
        if self._sexpr_head() != "compare":
            return operands
        args = [operands[0]]
        for op, operand in zip(self.op_list, operands[1:]):
            args.extend((op.value, operand))
        return args

    @classmethod
    def _sexpr_signature_for(cls, head, nargs):
        if head != "compare":
            return super()._sexpr_signature_for(head, nargs)
        if nargs < 3 or nargs % 2 == 0:
            msg = "'compare' takes operands and operators in turn: expr, op, expr, ..."
            raise ValueError(msg)
        return ("expr", *("op", "expr") * (nargs // 2)), {}

    def __eq__(self, other):
        if type(self) is type(other):
            return (
                self.op_list == other.op_list
                and self._attrs == other._attrs
                and self._children == other._children
            )
        return NotImplemented

    def __init__(self, tag, children, **kwargs):
        children = list(children)
        if len(children) < 2:
            raise ValueError("must have at least 2 children")
        if isinstance(tag, (str, ComparisonOp)):
            tag = ComparisonOp.from_name(tag)
        elif len(tag) != len(children) - 1:
            raise ValueError(
                "list of operators must be one element smaller than list of operands"
            )
        else:
            tag = [ComparisonOp.from_name(op) for op in tag]
        self._tag = tag
        super().__init__(children, **kwargs)

    def _simplify_or_copy(self, recur):
        new = super()._simplify_or_copy(recur)
        new._tag = self._tag if isinstance(self._tag, ComparisonOp) else list(self._tag)
        return new

    def __repr__(self):
        return f"Compare({self._tag!r}, {list(self._children)!r})"

    def tokens(self, ctx):
        # Compare operands are bitwise-or expressions or higher
        parts = (
            self.tokens_at_least(x, PRECEDENCE_BIT_OR, ctx) for x in self._children
        )
        yield from next(parts)  # a comparison always has at least two operands
        for op, item in zip(self.op_list, parts):
            yield f" {op.value} "
            yield from item


# ==============================================================================
# REGULAR NODES
# ==============================================================================


def _fold_constructor(cls):
    """
    S-expr constructor for and/or: any number (>= 2) of operands, folded left.
    """

    def constructor(lhs, rhs, *others):
        node = cls(to_expr(lhs), to_expr(rhs))
        for other in others:
            node = cls(node, to_expr(other))
        return node

    return constructor


class BoolOp(ast.BinaryMixin, ExprNode):
    """
    Base class for the short-circuit operators "and" and "or".

    The nodes are binary. A left-nested chain is printed without parenthesis,
    like Python, which parses it as a single operation with many operands.
    """

    lhs: Expr
    rhs: Expr

    class Meta:
        abstract = True
        sexpr_signature = ("expr", "expr")

    keyword = ""

    @classmethod
    def _sexpr_signature_for(cls, head, nargs):
        return ("expr", "expr", "expr*"), {}

    def tokens(self, ctx):
        # A chain of the same operator has the same meaning with or without
        # parenthesis on the left. On the right, they preserve the structure.
        level = self.precedence_level
        yield from self.tokens_at_least(self.lhs, level, ctx)
        yield f" {self.keyword} "
        yield from self.tokens_at_least(self.rhs, level + 1, ctx)


class And(BoolOp):
    """
    Short-circuit "and" operator.
    """

    lhs: Expr
    rhs: Expr
    keyword = "and"
    precedence_level = PRECEDENCE_AND

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"and": _fold_constructor(cls)}

    def from_static_children(self, lhs, rhs):
        return to_expr(lhs and rhs)


class Or(BoolOp):
    """
    Short-circuit "or" operator.
    """

    lhs: Expr
    rhs: Expr
    keyword = "or"
    precedence_level = PRECEDENCE_OR

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"or": _fold_constructor(cls)}

    def from_static_children(self, lhs, rhs):
        return to_expr(lhs or rhs)


class UnaryOp(ast.UnaryOpMixin, ExprNode):
    """
    Unary operators like +, -, ~ and not.
    """

    tag: UnaryOpEnum
    expr: Expr

    precedence_level = property(lambda self: self.op.precedence_level)

    class Meta:
        sexpr_skip = ("+", "-")
        sexpr_signature = ("expr",)

    def _sexpr_head(self):
        return self.tag.value

    def tokens(self, ctx):
        yield self.op.value
        if self.op is UnaryOpEnum.NOT_:
            yield " "
        yield from self.tokens_at_least(self.expr, self.precedence_level, ctx)

    def from_static_children(self, child):
        return to_expr(self.tag.function(child))


class BinOp(ast.BinaryOpMixin, ExprNode):
    """
    Regular binary operators like for arithmetic and bitwise arithmetic
    operations. It excludes comparisons and short-circuit operators since they
    are treated differently by Python grammar.
    """

    tag: BinaryOpEnum
    lhs: Expr
    rhs: Expr

    class Meta:
        sexpr_unary_op_class = UnaryOp
        sexpr_signature = ("expr", "expr")

    def _sexpr_head(self):
        return self.tag.value

    @classmethod
    def _sexpr_signature_for(cls, head, nargs):
        # "+" and "-" with one operand are unary. The others fold the operands.
        if nargs == 1 and head in ("+", "-"):
            return ("expr",), {}
        return ("expr", "expr", "expr*"), {}

    def from_static_children(self, lhs, rhs):
        return to_expr(self.tag.function(lhs, rhs))

    def tokens(self, ctx):
        level = self.precedence_level
        if self.op.right_associative:
            # Operands of a ** b: a is an await expression or higher and b is a
            # unary expression or higher, so a ** b ** c needs no parenthesis.
            lhs_min, rhs_min = PRECEDENCE_AWAIT, PRECEDENCE_UNARY
        else:
            lhs_min, rhs_min = level, level + 1
        yield from self.tokens_at_least(self.lhs, lhs_min, ctx)
        yield f" {self.op.value} "
        yield from self.tokens_at_least(self.rhs, rhs_min, ctx)


class Starred(ExprNode):
    """
    A starred or kw-starred element.

    Can only be present as function arguments or list, set, tuples and dictionary
    elements.
    """

    expr: Expr
    kwstar: bool = attr_property("kwstar", False)
    precedence_level = PRECEDENCE_LAMBDA

    class Meta:
        sexpr_signature = ("expr",)

    def _sexpr_head(self):
        return "dstar" if self.kwstar else "star"

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {
            "star": lambda expr: cls(to_expr(expr)),
            "dstar": lambda expr: cls(to_expr(expr), kwstar=True),
        }

    def tokens(self, ctx):
        yield ("**" if self.kwstar else "*")
        yield from self.tokens_at_least(self.expr, PRECEDENCE_BIT_OR, ctx)


class As(ExprNode):
    """
    Implements <expr> as <alias>
    """

    expr: Expr
    alias: Expr

    class Meta:
        sexpr_signature = ("expr", "target")

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"as": lambda expr, alias: cls(to_expr(expr), to_target(alias))}

    def tokens(self, ctx):
        yield from self.expr.tokens(ctx)
        yield " as "
        yield from self.alias.tokens(ctx)


class Keyword(ExprNode):
    """
    A keyword argument.

    Can only be present as a child of a function call node or a class bases list.
    """

    expr: Expr
    name: str = attr_property("name")

    class Meta:
        sexpr_fields = ("name", "expr")
        sexpr_signature = ("name", "expr")

    def __init__(self, expr, name, **kwargs):
        super().__init__(expr, name, **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"keyword": lambda name, expr: cls(to_expr(expr), name)}

    def tokens(self, ctx):
        yield self.name
        yield "="
        yield from self.expr.tokens(ctx)


class GetAttr(ast.GetAttrMixin, ExprNode):
    """
    Get attribute expression (<expr>.<attr>).
    """

    expr: Expr
    attr: str
    precedence_level = PRECEDENCE_PRIMARY

    class Meta:
        sexpr_signature = ("expr", "name")

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"attr": lambda expr, attr: cls(to_expr(expr), attr)}

    @classmethod
    def _meta_getattr(cls, expr, attr):
        return cls(to_expr(expr), str(attr))

    def tokens(self, ctx):
        yield from tokens_primary(self.expr, ctx)
        yield "."
        yield self.attr


def is_number(expr) -> bool:
    """
    True if expression is a numeric literal.
    """
    return (
        isinstance(expr, Atom)
        and isinstance(expr.value, (int, float, complex))
        and not isinstance(expr.value, bool)
    )


def tokens_primary(expr, ctx):
    """
    Tokens for the expression to which an attribute, subscript or call applies.
    """
    wrap = expr.precedence_level < PRECEDENCE_PRIMARY or is_number(expr)
    yield from wrap_tokens(expr.tokens(ctx), wrap)


class GetItem(ast.GetItemMixin, ExprNode):
    """
    Get item expression (<expr>[<index>])
    """

    expr: Expr
    index: Expr
    precedence_level = PRECEDENCE_PRIMARY

    class Meta:
        sexpr_signature = ("expr", "expr")

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"index": lambda expr, index: cls(to_expr(expr), to_expr(index))}

    @classmethod
    def _meta_getitem(cls, expr, item):
        return cls(to_expr(expr), to_expr(item))

    def tokens(self, ctx):
        yield from tokens_primary(self.expr, ctx)
        yield "["
        index = self.index
        if isinstance(index, Tuple) and index.children:
            yield from index.tokens(ctx, mode="bare")
        else:
            yield from index.tokens(ctx)
        yield "]"


class Slice(ExprNode):
    """
    Slice expression allowed inside GetItem indexes.

    Missing parts are Void nodes.
    """

    start: Expr
    stop: Expr
    step: Expr

    class Meta:
        sexpr_signature = ("expr?", "expr?", "expr?")

    def __init__(self, start=None, stop=None, step=None, **kwargs):
        super().__init__(
            to_expr_or_none(start),
            to_expr_or_none(stop),
            to_expr_or_none(step),
            **kwargs,
        )

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"slice": cls}

    def tokens(self, ctx):
        yield from self.start.tokens(ctx)
        yield ":"
        yield from self.stop.tokens(ctx)
        if self.step:
            yield ":"
            yield from self.step.tokens(ctx)


register_expr(slice, lambda s: Slice(s.start, s.stop, s.step))


class Call(ExprNode):
    """
    Call expression with argument list.
    """

    expr: Expr
    args: Tree
    precedence_level = PRECEDENCE_PRIMARY

    class Meta:
        sexpr_signature = ("expr", "expr*")

    # noinspection PyMethodParameters
    @classmethod
    def from_args(*args, **kwargs):
        """
        Create element that represents a function call from positional and
        keyword arguments passed to function.

        This is the same as creating a node with empty arguments, then adding
        values using the add_args() method.
        """
        cls, e, *args = args
        e = to_expr(e)
        return cls(e, Tree("args", list(generate_call_args(*args, **kwargs))))

    _meta_fcall = from_args

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"call": cls.from_args}

    def add_args(*args, **kwargs):
        """
        Add argument(s) to argument tree. Return a list with new arguments.

        This function accepts several different signatures:

        call.add_args(expr):
            Add a simple argument. Argument must be a valid Python
            expression.
        call.add_args('*', name_or_str):
        call.add_args('*name'):
            Like before, but adds a star argument.
        call.add_args('**', name_or_str):
        call.add_args('**name'):
            Like before, but adds a double start (keyword expansion) argument.
        call.add_args(name=value):
            Add one or more keyword arguments.

        Those signatures can be combined.
        """
        self, *args = args
        args = list(generate_call_args(*args, **kwargs))
        self.args.children.extend(args)
        return args

    def tokens(self, ctx):
        yield from tokens_primary(self.expr, ctx)
        yield "("
        yield from intersperse(", ", [a.tokens(ctx) for a in self.args.children])
        yield ")"


STAR_MARKER = re.compile(r"\*{1,2}(?:[^\W\d]\w*)?$")


def generate_call_args(*args, **kwargs):
    """
    Yield arguments from a function call signature.

    A string that is "*", "**", "*name" or "**name" marks a starred argument: it
    is followed by the starred expression or contains its name. Any other string
    is a string literal.
    """
    has_keyword = False
    msg = "cannot set positional argument after keyword argument"

    args = iter(args)
    for arg in args:
        if isinstance(arg, str) and STAR_MARKER.match(arg):
            if arg.startswith("**"):
                has_keyword = True
                yield Starred(
                    to_expr(next(args)) if arg == "**" else Name(arg[2:]), kwstar=True
                )
            else:
                if has_keyword:
                    raise ValueError(msg)
                yield Starred(to_expr(next(args)) if arg == "*" else Name(arg[1:]))
        else:
            arg = to_expr(arg)
            if isinstance(arg, Keyword):
                has_keyword = True
            elif has_keyword and not isinstance(arg, Starred):
                raise ValueError(msg)
            yield arg

    for name, value in kwargs.items():
        yield Keyword(to_expr(value), name=name)


class Await(ExprNode):
    """
    "await <expr>" expression.
    """

    expr: Expr
    precedence_level = PRECEDENCE_AWAIT

    class Meta:
        sexpr_signature = ("expr",)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"await": lambda expr: cls(to_expr(expr))}

    def tokens(self, ctx):
        yield "await "
        yield from self.tokens_at_least(self.expr, PRECEDENCE_PRIMARY, ctx)


class Yield(ExprNode):
    """
    "yield <expr>" expression. The expression is Void in a bare "yield".

    It is always printed inside parenthesis, which is valid wherever the
    expression is valid.
    """

    expr: Expr

    class Meta:
        sexpr_signature = ("expr?",)

    def __init__(self, expr=None, **kwargs):
        super().__init__(to_expr_or_none(expr), **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"yield": cls}

    def tokens(self, ctx):
        yield "(yield"
        if self.expr:
            yield " "
            yield from self.expr.tokens(ctx)
        yield ")"


class YieldFrom(ExprNode):
    """
    "yield from <expr>" expression.
    """

    expr: Expr

    class Meta:
        sexpr_signature = ("expr",)

    def __init__(self, expr, **kwargs):
        super().__init__(to_expr(expr), **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"yield from": cls}

    def tokens(self, ctx):
        yield "(yield from "
        yield from self.expr.tokens(ctx)
        yield ")"


class Walrus(ExprNode):
    """
    Assignment expression "(<target> := <value>)".

    It is always printed inside parenthesis, which is valid wherever the
    expression is valid.
    """

    target: Expr
    value: Expr

    class Meta:
        sexpr_signature = ("target", "expr")

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {":=": lambda target, value: cls(to_target(target), to_expr(value))}

    def tokens(self, ctx):
        yield "("
        yield from self.target.tokens(ctx)
        yield " := "
        yield from self.value.tokens(ctx)
        yield ")"


class Ternary(ExprNode):
    """
    Ternary operator (<then> if <cond> else <other>)
    """

    cond: Expr
    then: Expr
    other: Expr
    precedence_level = PRECEDENCE_TERNARY

    class Meta:
        sexpr_signature = ("expr", "expr", "expr")

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {
            "ternary": lambda cond, then, other: cls(
                to_expr(cond), to_expr(then), to_expr(other)
            )
        }

    def tokens(self, ctx):
        yield from self.tokens_at_least(self.then, PRECEDENCE_OR, ctx)
        yield " if "
        yield from self.tokens_at_least(self.cond, PRECEDENCE_OR, ctx)
        yield " else "
        yield from self.other.tokens(ctx)


# ==============================================================================
# FUNCTION ARGUMENTS
# ==============================================================================


class ArgDef(ExprNode):
    """
    Definition of a single parameter: name, optional default and annotation.

    A missing default or annotation is Void. A default of None must be given
    as Atom(None).
    """

    arg: Expr
    default: Expr
    annotation: Expr

    class Meta:
        sexpr_signature = ("name", "expr?")
        sexpr_options = {"annotation": "expr"}

    @property
    def name(self):
        return self.arg.value

    def __init__(self, arg, default=None, annotation=None, **kwargs):
        arg = Name(arg) if isinstance(arg, str) else arg
        if not isinstance(arg, Name):
            raise TypeError(f"parameter name must be a Name, got {type(arg).__name__}")
        super().__init__(
            arg, to_expr_or_none(default), to_expr_or_none(annotation), **kwargs
        )

    @classmethod
    def from_expression(cls, expr: Union[Expr, str]):
        """
        Initialize ArgDef from a name, an ArgDef or a Keyword (name=default).
        """
        if isinstance(expr, str):
            return ArgDef(Name(expr))
        elif isinstance(expr, ArgDef):
            return expr
        elif isinstance(expr, Name):
            return ArgDef(expr)
        elif isinstance(expr, Keyword):
            return ArgDef(Name(expr.name), expr.expr.copy())
        else:
            cls_name = expr.__class__.__name__
            raise TypeError(f"expect parameter, got {cls_name}")

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"arg": cls}

    def tokens(self, ctx):
        yield from self.arg.tokens(ctx)
        if self.annotation:
            yield ": "
            yield from self.annotation.tokens(ctx)
            if self.default:
                yield " = "
                yield from self.default.tokens(ctx)
        elif self.default:
            yield "="
            yield from self.default.tokens(ctx)


class Arguments(ExprNode):
    """
    Parameters of a function or lambda, with the structure of ast.arguments.

    The first two groups are the positional-only parameters (before "/") and the
    regular ones. Then comes the "*args" parameter, the keyword-only parameters
    and the "**kwargs" parameter. Each parameter is an ArgDef with its own
    default and annotation. An absent vararg or kwarg is Void. Keyword-only
    parameters without a vararg are printed after a bare "*".
    """

    posonly: Tree
    args: Tree
    vararg: Expr
    kwonly: Tree
    kwarg: Expr

    class Meta:
        sexpr_signature = ()
        sexpr_options = {
            "posonly": "[param]",
            "args": "[param]",
            "vararg": "param",
            "kwonly": "[param]",
            "kwarg": "param",
        }

    def __init__(
        self, posonly=(), args=(), vararg=None, kwonly=(), kwarg=None, **kwargs
    ):
        groups = [
            Tree("posonly", [ArgDef.from_expression(x) for x in posonly]),
            Tree("args", [ArgDef.from_expression(x) for x in args]),
            Void() if vararg is None else ArgDef.from_expression(vararg),
            Tree("kwonly", [ArgDef.from_expression(x) for x in kwonly]),
            Void() if kwarg is None else ArgDef.from_expression(kwarg),
        ]
        super().__init__(*groups, **kwargs)
        self._validate()

    def _validate(self):
        names = [a.name for a in self.all_params]
        for name in set(names):
            if names.count(name) > 1:
                raise ValueError(f"duplicate parameter name: {name!r}")
        positional = [*self.posonly.children, *self.args.children]
        seen_default = False
        for param in positional:
            if param.default:
                seen_default = True
            elif seen_default:
                raise ValueError(
                    f"parameter without default follows default: {param.name!r}"
                )
        for param in (self.vararg, self.kwarg):
            if param and param.default:
                raise ValueError("*args and **kwargs cannot have defaults")

    @property
    def all_params(self):
        """
        List of all parameters, in the order they are declared.
        """
        params = [*self.posonly.children, *self.args.children]
        if self.vararg:
            params.append(self.vararg)
        params.extend(self.kwonly.children)
        if self.kwarg:
            params.append(self.kwarg)
        return params

    @property
    def has_annotations(self):
        return any(p.annotation for p in self.all_params)

    @classmethod
    def from_spec(cls, *items, **defaults):
        """
        Create from a flat list of parameter specifications, as written in
        Python source order. The items can be:

        "x", Name, ArgDef:
            A parameter, placed in the current group (positional, then
            keyword-only after a star).
        Keyword:
            A parameter with a default.
        "/":
            Parameters declared so far are positional-only.
        "*":
            Following parameters are keyword-only.
        "*name":
            Declare the vararg. Following parameters are keyword-only.
        "**name":
            Declare the kwarg, which must be the last parameter.

        Keyword arguments are parameters with defaults, added at the end of the
        current group.
        """
        posonly, args, kwonly = [], [], []
        vararg = kwarg = None
        star = False
        items = [*items, *(Keyword(to_expr(v), k) for k, v in defaults.items())]

        for item in items:
            if kwarg is not None:
                raise ValueError("**kwargs must be the last parameter")
            if isinstance(item, str) and item.startswith("**"):
                kwarg = ArgDef(item[2:])
            elif isinstance(item, str) and item.startswith("*"):
                if star:
                    raise ValueError("only one '*' is allowed")
                star = True
                if item != "*":
                    vararg = ArgDef(item[1:])
            elif isinstance(item, str) and item == "/":
                if posonly or star or not args:
                    raise ValueError("invalid position of '/'")
                posonly, args = args, []
            else:
                if isinstance(item, Keyword):
                    item = ArgDef(item.name, item.expr.copy())
                (kwonly if star else args).append(ArgDef.from_expression(item))
        if star and vararg is None and not kwonly and kwarg is None:
            raise ValueError("a bare '*' must be followed by a parameter")
        return cls(posonly, args, vararg, kwonly, kwarg)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"arguments": cls}

    def tokens(self, ctx):
        parts = [p.tokens(ctx) for p in self.posonly.children]
        if parts:
            parts.append(iter("/"))
        parts.extend(p.tokens(ctx) for p in self.args.children)
        if self.vararg:
            parts.append(["*", *self.vararg.tokens(ctx)])
        elif self.kwonly.children:
            parts.append(iter("*"))
        parts.extend(p.tokens(ctx) for p in self.kwonly.children)
        if self.kwarg:
            parts.append(["**", *self.kwarg.tokens(ctx)])
        yield from intersperse(", ", parts)


def to_arguments(args) -> Arguments:
    """
    Convert to Arguments from an Arguments, a Tree of parameters or a
    parameter specification list (see Arguments.from_spec).
    """
    if isinstance(args, Arguments):
        return args
    elif isinstance(args, Tree):
        return Arguments(args=[x.copy() for x in args.children])
    elif args is None:
        return Arguments()
    elif isinstance(args, (list, tuple)):
        return Arguments.from_spec(*args)
    raise TypeError(f"cannot convert {type(args).__name__} to function parameters")


class Lambda(ExprNode):
    """
    Lambda function.
    """

    args: Arguments
    expr: Expr
    precedence_level = PRECEDENCE_LAMBDA

    class Meta:
        sexpr_signature = ("params", "expr")

    def __init__(self, args, expr, **kwargs):
        args = to_arguments(args)
        if args.has_annotations:
            raise ValueError("lambda parameters cannot be annotated")
        super().__init__(args, to_expr(expr), **kwargs)

    # noinspection PyMethodParameters
    @classmethod
    def from_args(*args, **kwargs):
        """
        Construct lambda expression from body, *args, **kwargs passed to this
        function.
        """
        cls, expr, *args = args
        return cls(Arguments.from_spec(*args, **kwargs), expr)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"lambda": cls}

    def tokens(self, ctx):
        params = list(self.args.tokens(ctx))
        yield "lambda"
        if params:
            yield " "
            yield from params
        yield ": "
        yield from self.expr.tokens(ctx)


# ==============================================================================
# CONTAINERS AND COMPREHENSIONS
# ==============================================================================


class Container(Variadic):
    """
    Base class for linear container types.
    """

    class Meta:
        abstract = True
        separator = ", "
        brackets = "", ""
        sexpr_signature = ("expr*",)

    is_empty = property(lambda self: len(self._children) == 0)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        symbol = cls.__name__.lower()
        return {symbol: lambda *items: cls(items)} if symbol != "container" else {}

    def tokens(self, ctx):
        left, right = self._meta.brackets
        sep = self._meta.separator
        yield left
        if self._children:
            yield from intersperse(sep, (x.tokens(ctx) for x in self._children))
        yield right


class Tuple(Container):
    """
    Tuple literal.
    """

    class Meta:
        brackets = "()"

    def tokens(self, ctx, mode="std"):
        """
        Tokens of tuple. In mode "bare", parenthesis are omitted, which is valid
        in a subscript or after "del" for non-empty tuples.
        """
        if mode == "bare" and self._children:
            children = [x.tokens(ctx) for x in self._children]
            yield from intersperse(", ", children)
            if len(children) == 1:
                yield ","
        elif len(self._children) == 1:
            yield "("
            yield from self._children[0].tokens(ctx)
            yield ",)"
        else:
            yield from super().tokens(ctx)


class List(Container):
    """
    List literal.
    """

    class Meta:
        brackets = "[]"


class Set(Container):
    """
    Set literal.
    """

    class Meta:
        brackets = "{}"

    def tokens(self, ctx):
        if self.is_empty:
            yield "set()"
        else:
            yield from super().tokens(ctx)


class Dict(Container):
    """
    Dictionary literal.

    Children are alternating keys and values. A "**mapping" entry has a Void
    key.
    """

    class Meta:
        brackets = "{}"
        sexpr_signature = ("dictitem*",)

    def _sexpr_args(self):
        keys, values = self._children[::2], self._children[1::2]
        return [
            [k.to_sexpr(), v.to_sexpr()] if k else ("dstar", v.to_sexpr())
            for k, v in zip(keys, values)
        ]

    @classmethod
    def from_items(cls, pairs, **kwargs):
        """
        Create dictionary from list of pairs. A pair can also be a kw-starred
        expression, which expands a mapping.
        """
        items = []
        for pair in pairs:
            if isinstance(pair, Starred) and pair.kwstar:
                items.append(Void())
                items.append(pair.expr.copy())
            else:
                k, v = pair
                items.append(k)
                items.append(v)
        return cls(items, **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        def dict_(*items):
            pairs = []
            for item in items:
                if isinstance(item, dict):
                    pairs.extend(item.items())
                else:
                    pairs.append(item)
            return cls.from_items(pairs)

        return {"dict": dict_}

    def __init__(self, children, **kwargs):
        children = list(children)
        if len(children) % 2:
            raise ValueError("dictionary needs an even number of children")
        super().__init__(children, **kwargs)

    def tokens(self, ctx):
        children = iter(self._children)
        yield "{"
        for idx, k in enumerate(children):
            if idx:
                yield ", "
            value = next(children)
            if k:
                yield from k.tokens(ctx)
                yield ": "
                yield from value.tokens(ctx)
            else:
                yield "**"
                yield from self.tokens_at_least(value, PRECEDENCE_BIT_OR, ctx)
        yield "}"


def _dict_from_python(d):
    return Dict.from_items(
        [(to_expr(k), to_expr(v)) for k, v in d.items()],
    )


register_expr(list, lambda xs: List(map(to_expr, xs)))
register_expr(set, lambda xs: Set(map(to_expr, xs)))
register_expr(tuple, lambda xs: Tuple(map(to_expr, xs)))
register_expr(dict, _dict_from_python)


class Comprehension(ExprNode):
    """
    A "for" clause of a comprehension, with its conditions:
    "[async] for <target> in <iter> [if <cond> ...]".
    """

    target: Expr
    iter: Expr
    ifs: Tree
    is_async: bool = attr_property("is_async", False)

    class Meta:
        sexpr_signature = ("target", "expr", "expr*")

    def _sexpr_head(self):
        return "async comp" if self.is_async else "comp"

    def __init__(self, target, iter, ifs=(), **kwargs):
        ifs = Tree("ifs", [to_expr(x) for x in ifs])
        super().__init__(to_target(target), to_expr(iter), ifs, **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {
            "comp": lambda target, iter, *ifs: cls(target, iter, ifs),
            "async comp": lambda target, iter, *ifs: cls(
                target, iter, ifs, is_async=True
            ),
        }

    def tokens(self, ctx):
        # The iterable and the conditions are or-tests: no ternary or lambda
        yield "async for " if self.is_async else "for "
        yield from self.target.tokens(ctx)
        yield " in "
        yield from self.tokens_at_least(self.iter, PRECEDENCE_OR, ctx)
        for cond in self.ifs.children:
            yield " if "
            yield from self.tokens_at_least(cond, PRECEDENCE_OR, ctx)


def _generators_tokens(generators, ctx):
    for gen in generators.children:
        yield " "
        yield from gen.tokens(ctx)


def _to_generators(generators) -> Tree:
    generators = list(generators)
    if not generators:
        raise ValueError("comprehension needs at least one 'for' clause")
    if not all(isinstance(g, Comprehension) for g in generators):
        raise TypeError("generators must be Comprehension nodes")
    return Tree("generators", generators)


class ListComp(ExprNode):
    """
    List comprehension: [<elt> <generators>]
    """

    elt: Expr
    generators: Tree
    brackets = "[]"

    class Meta:
        sexpr_signature = ("expr", "comp+")

    def __init__(self, elt, generators, **kwargs):
        super().__init__(to_expr(elt), _to_generators(generators), **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        name = cls.__name__.lower()
        return {name: lambda elt, *generators: cls(elt, generators)}

    def tokens(self, ctx):
        yield self.brackets[0]
        yield from self.elt.tokens(ctx)
        yield from _generators_tokens(self.generators, ctx)
        yield self.brackets[1]


class SetComp(ListComp):
    """
    Set comprehension: {<elt> <generators>}
    """

    elt: Expr
    generators: Tree
    brackets = "{}"


class GeneratorExp(ListComp):
    """
    Generator expression: (<elt> <generators>)
    """

    elt: Expr
    generators: Tree
    brackets = "()"

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"genexp": lambda elt, *generators: cls(elt, generators)}


class DictComp(ExprNode):
    """
    Dictionary comprehension: {<key>: <value> <generators>}
    """

    key: Expr
    value: Expr
    generators: Tree

    class Meta:
        sexpr_signature = ("expr", "expr", "comp+")

    def __init__(self, key, value, generators, **kwargs):
        super().__init__(
            to_expr(key), to_expr(value), _to_generators(generators), **kwargs
        )

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"dictcomp": lambda key, value, *generators: cls(key, value, generators)}

    def tokens(self, ctx):
        yield "{"
        yield from self.key.tokens(ctx)
        yield ": "
        yield from self.value.tokens(ctx)
        yield from _generators_tokens(self.generators, ctx)
        yield "}"
