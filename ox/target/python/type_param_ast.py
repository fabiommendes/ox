from ...ast import Tree
from ...ast.utils import intersperse
from .expr_ast import ExprNode, Expr, Name, to_expr_or_none
from .utils import check_python_name

__all__ = [
    "TypeParam",
    "TypeVarDef",
    "TypeVarTupleDef",
    "ParamSpecDef",
    "to_type_params",
]


def _name(name) -> Name:
    if isinstance(name, Name):
        return name
    return Name(check_python_name(name))


class TypeParam(ExprNode):
    """
    Base class for the type parameters of PEP 695 and PEP 696, declared in
    square brackets after the name of a function, class or type alias.
    """

    class Meta:
        abstract = True

    prefix = ""

    def tokens(self, ctx):
        yield self.prefix
        yield from self.name.tokens(ctx)
        if self.default:
            yield " = "
            yield from self.default.tokens(ctx)


class TypeVarDef(TypeParam):
    """
    Type variable: <name> [: <bound or constraints>] [= <default>].

    Constraints are a Tuple node. An absent bound or default is Void.
    """

    name: Name
    bound: Expr
    default: Expr

    class Meta:
        sexpr_signature = ("name", "expr?")
        sexpr_options = {"default": "expr"}

    def __init__(self, name, bound=None, default=None, **kwargs):
        super().__init__(
            _name(name), to_expr_or_none(bound), to_expr_or_none(default), **kwargs
        )

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"typevar": cls}

    def tokens(self, ctx):
        yield from self.name.tokens(ctx)
        if self.bound:
            yield ": "
            yield from self.bound.tokens(ctx)
        if self.default:
            yield " = "
            yield from self.default.tokens(ctx)


class TypeVarTupleDef(TypeParam):
    """
    Type variable tuple: *<name> [= <default>]. The default is a Starred node,
    a Tuple of types or any other expression.
    """

    name: Name
    default: Expr
    prefix = "*"

    class Meta:
        sexpr_signature = ("name",)
        sexpr_options = {"default": "expr"}

    def __init__(self, name, default=None, **kwargs):
        super().__init__(_name(name), to_expr_or_none(default), **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"typevartuple": cls}


class ParamSpecDef(TypeParam):
    """
    Parameter specification: **<name> [= <default>].
    """

    name: Name
    default: Expr
    prefix = "**"

    class Meta:
        sexpr_signature = ("name",)
        sexpr_options = {"default": "expr"}

    def __init__(self, name, default=None, **kwargs):
        super().__init__(_name(name), to_expr_or_none(default), **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"paramspec": cls}


def to_type_params(items) -> Tree:
    """
    Convert to a Tree of type parameters. Each item is a type parameter node or
    a str, which is a type variable without bound. None is an empty list.
    """
    params = []
    for item in items or ():
        if isinstance(item, str):
            item = TypeVarDef(item)
        elif not isinstance(item, TypeParam):
            cls_name = type(item).__name__
            raise TypeError(f"expect a type parameter, got {cls_name}")
        params.append(item)
    return Tree("type_params", params)


def type_params_tokens(params: Tree, ctx):
    """
    Tokens of the bracketed list of type parameters. Nothing if it is empty.
    """
    if params.children:
        yield "["
        yield from intersperse(", ", [p.tokens(ctx) for p in params.children])
        yield "]"
