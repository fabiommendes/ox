from functools import partial
from operator import attrgetter

from ox.ast import Tree
from ox.ast.utils import intersperse, attr_property
from ox.target.python.operators import Inplace as InplaceOpEnum
from .expr_ast import (
    Expr,
    Name,
    Void,
    Arguments,
    GetAttr,
    Tuple,
    As,
    Keyword,
    to_expr,
    to_target,
    to_expr_or_none,
    to_expr_or_name,
    to_arguments,
    generate_call_args,
    STAR_MARKER,
)
from .pattern_ast import Pattern, to_pattern
from .type_param_ast import to_type_params, type_params_tokens
from .utils import Cmd as CmdEnum, SexprMixin, check_python_name
from ... import ast
from ...ast import Stmt as StmtBase

__all__ = [
    "Stmt",
    "StmtLeaf",
    "StmtNode",
    "to_stmt",
    "to_block",
    "register_stmt",
    "ExprStmt",
    "Return",
    "Cmd",
    "Block",
    "Function",
    "ClassDef",
    "Del",
    "Assign",
    "AnnAssign",
    "Inplace",
    "If",
    "While",
    "For",
    "With",
    "WithItem",
    "Try",
    "ExceptHandler",
    "Match",
    "MatchCase",
    "Raise",
    "Assert",
    "Global",
    "Nonlocal",
    "Alias",
    "Import",
    "ImportFrom",
    "TypeAlias",
]

#: Strings that stand alone as statements in the S-expression syntax.
BARE_COMMANDS = ("break", "continue", "pass")


class Stmt(SexprMixin, StmtBase):
    """
    Base class for Python AST nodes that represent statements.
    """

    class Meta:
        root = True
        abstract = True

    def free_vars(self, exclude=(), include=()):
        """
        Return the names read by the statement that it does not bind itself.

        Scopes are flow-insensitive, as in Python: a name assigned anywhere in a
        function is local to it, even if it is read before the assignment.
        """
        from .scope import free_names

        names = free_names(self)
        names.difference_update(exclude)
        names.update(include)
        return names


class StmtLeaf(ast.StmtLeaf, Stmt):
    """
    Base class for Python Expression leaf nodes.
    """

    class Meta:
        abstract = True


class StmtNode(ast.StmtNode, Stmt):
    """
    Base class for Python Expression leaf nodes.
    """

    class Meta:
        abstract = True


def _str_to_stmt(text):
    if text in BARE_COMMANDS:
        return Cmd(CmdEnum(text))
    return ExprStmt(to_expr(text))


to_stmt = Stmt._meta.coerce
register_stmt = to_stmt.register
register_stmt(object, lambda x: ExprStmt(to_expr(x)))
register_stmt(Expr, lambda x: ExprStmt(x))
register_stmt(str, _str_to_stmt)
register_stmt(tuple, lambda x: Block(x))
register_stmt(list, lambda x: Block(x))


def to_block(x) -> "Block":
    """
    Convert to a block of statements. A block is kept, a list or tuple has the
    statements of the block, None is an empty block and anything else is a block
    with a single statement.
    """
    if isinstance(x, Block):
        return x
    if x is None:
        return Block()
    if isinstance(x, (list, tuple)):
        return Block(x)
    return Block([x])


def to_name(x) -> Name:
    """
    Convert a string or a Name to a Name.
    """
    if isinstance(x, Name):
        return x
    if isinstance(x, str):
        return Name(check_python_name(x))
    raise TypeError(f"expect a name, got {type(x).__name__}")


def to_tree(tag, items, convert=lambda x: x) -> Tree:
    """
    Create a tree from an iterable, converting each item.
    """
    return Tree(tag, [convert(x) for x in items])


def dotted_name(x) -> str:
    """
    Dotted name from a string, a Name or a chain of attribute access.
    """
    if isinstance(x, str):
        return x
    if isinstance(x, Name):
        return x.value
    if isinstance(x, GetAttr):
        return f"{dotted_name(x.expr)}.{x.attr}"
    raise TypeError(f"expect a dotted name, got {type(x).__name__}")


# ==============================================================================
# SIMPLE STATEMENTS
# ==============================================================================
class ExprStmt(StmtNode):
    """
    Statement formed by a single expression.
    """

    expr: Expr

    class Meta:
        sexpr_signature = ("expr",)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"expr": cls}

    def tokens(self, ctx):
        yield ctx.start_line()
        yield from self.expr.tokens(ctx)


class Return(StmtNode):
    """
    A return statement (return [<expr>])
    """

    expr: Expr

    class Meta:
        sexpr_signature = ("expr?",)

    def __init__(self, expr=None, **kwargs):
        super().__init__(to_expr_or_none(expr), **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"return": cls}

    def tokens(self, ctx):
        yield ctx.start_line()
        yield "return"
        if self.expr:
            yield " "
            yield from self.expr.tokens(ctx)


class Cmd(StmtLeaf):
    """
    A command without operands: break, continue or pass.
    """

    value: CmdEnum

    class Meta:
        sexpr_signature = ()

    def _sexpr_head(self):
        return self.value.value

    def _sexpr_args(self):
        return []

    @classmethod
    def Break(cls, **kwargs):
        """
        Create Cmd instance representing a "break" statement.
        """
        return cls(CmdEnum.BREAK, **kwargs)

    @classmethod
    def Continue(cls, **kwargs):
        """
        Create Cmd instance representing a "continue" statement.
        """
        return cls(CmdEnum.CONTINUE, **kwargs)

    @classmethod
    def Pass(cls, **kwargs):
        """
        Create Cmd instance representing a "pass" statement.
        """
        return cls(CmdEnum.PASS, **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {
            "break": cls.Break,
            "continue": cls.Continue,
            "pass": cls.Pass,
            CmdEnum.BREAK: cls.Break,
            CmdEnum.CONTINUE: cls.Continue,
            CmdEnum.PASS: cls.Pass,
        }

    def tokens(self, ctx):
        yield ctx.start_line()
        yield self.value.value


class Del(StmtNode):
    """
    Del statement (e.g., del <value>).
    """

    expr: Expr

    class Meta:
        sexpr_signature = ("target",)

    @classmethod
    def _sexpr_signature_for(cls, head, nargs):
        return ("target", "target*"), {}

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        def del_statement(expr, *args, **kwargs):
            if args:
                expr = Tuple([to_target(x) for x in (expr, *args)])
            return cls(to_target(expr), **kwargs)

        return {"del": del_statement}

    def tokens(self, ctx):
        yield ctx.start_line()
        yield "del "
        if isinstance(self.expr, Tuple):
            yield from self.expr.tokens(ctx, mode="bare")
        else:
            yield from self.expr.tokens(ctx)


class Assign(StmtNode):
    """
    Assignment statement with one or more targets. (e.g., <t1> = <t2> = <value>)
    """

    targets: Tree
    value: Expr

    class Meta:
        sexpr_signature = ("target+", "expr")

    def __init__(self, targets, value, **kwargs):
        if isinstance(targets, Tree):
            targets = [t.copy() for t in targets.children]
        elif not isinstance(targets, list):
            targets = [targets]
        targets = to_tree("targets", targets, to_target)
        if not targets.children:
            raise ValueError("assignment needs at least one target")
        super().__init__(targets, to_expr(value), **kwargs)

    lhs = property(lambda self: self.targets.children[0])
    rhs = property(lambda self: self.value)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        def assign(*args):
            *targets, value = args
            return cls(targets, value)

        return {"=": assign}

    def tokens(self, ctx):
        yield ctx.start_line()
        for target in self.targets.children:
            yield from target.tokens(ctx)
            yield " = "
        yield from self.value.tokens(ctx)


class AnnAssign(StmtNode):
    """
    Annotated assignment (e.g., <target>: <annotation> = <value>). The value is
    Void if the statement only declares the annotation.
    """

    target: Expr
    annotation: Expr
    value: Expr

    class Meta:
        sexpr_signature = ("target", "expr", "expr?")

    def __init__(self, target, annotation, value=None, **kwargs):
        super().__init__(
            to_target(target), to_expr(annotation), to_expr_or_none(value), **kwargs
        )

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"annassign": cls}

    def tokens(self, ctx):
        yield ctx.start_line()
        yield from self.target.tokens(ctx)
        yield ": "
        yield from self.annotation.tokens(ctx)
        if self.value:
            yield " = "
            yield from self.value.tokens(ctx)


class Inplace(StmtNode):
    """
    Complex assignment statement with inplace operator (e.g., x += 1)
    """

    tag: InplaceOpEnum
    lhs: Expr
    rhs: Expr
    op = property(attrgetter("tag"))

    class Meta:
        sexpr_signature = ("target", "expr")

    def _sexpr_head(self):
        return self.tag.value

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        fn = lambda op, x, y: cls(op, to_target(x), to_expr(y))
        sexprs = {op: partial(fn, op) for op in InplaceOpEnum}
        sexprs.update({op.value: partial(fn, op) for op in InplaceOpEnum})
        return sexprs

    def tokens(self, ctx):
        yield ctx.start_line()
        yield from self.lhs.tokens(ctx)
        yield f" {self.tag.value} "
        yield from self.rhs.tokens(ctx)


class Raise(StmtNode):
    """
    Raise statement: raise [<exc> [from <cause>]]. Absent parts are Void.
    """

    exc: Expr
    cause: Expr

    class Meta:
        sexpr_signature = ("expr?", "expr?")

    def __init__(self, exc=None, cause=None, **kwargs):
        exc, cause = to_expr_or_none(exc), to_expr_or_none(cause)
        if cause and not exc:
            raise ValueError("raise cannot have a cause without an exception")
        super().__init__(exc, cause, **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"raise": cls}

    def tokens(self, ctx):
        yield ctx.start_line()
        yield "raise"
        if self.exc:
            yield " "
            yield from self.exc.tokens(ctx)
            if self.cause:
                yield " from "
                yield from self.cause.tokens(ctx)


class Assert(StmtNode):
    """
    Assert statement: assert <test> [, <msg>]
    """

    test: Expr
    msg: Expr

    class Meta:
        sexpr_signature = ("expr", "expr?")

    def __init__(self, test, msg=None, **kwargs):
        super().__init__(to_expr(test), to_expr_or_none(msg), **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"assert": cls}

    def tokens(self, ctx):
        yield ctx.start_line()
        yield "assert "
        yield from self.test.tokens(ctx)
        if self.msg:
            yield ", "
            yield from self.msg.tokens(ctx)


class NamesStmt(StmtNode):
    """
    Base class for statements that list names: global and nonlocal.
    """

    names: Tree

    class Meta:
        abstract = True
        sexpr_signature = ("name+",)

    keyword = ""

    def __init__(self, names, **kwargs):
        names = to_tree("names", names, to_name)
        if not names.children:
            raise ValueError(f"{self.keyword} needs at least one name")
        super().__init__(names, **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        if not cls.keyword:
            return {}
        return {cls.keyword: lambda *names: cls(names)}

    def tokens(self, ctx):
        yield ctx.start_line()
        yield f"{self.keyword} "
        yield from intersperse(", ", [n.tokens(ctx) for n in self.names.children])


class Global(NamesStmt):
    """
    Global statement: global <name>, ...
    """

    names: Tree
    keyword = "global"


class Nonlocal(NamesStmt):
    """
    Nonlocal statement: nonlocal <name>, ...
    """

    names: Tree
    keyword = "nonlocal"


class Alias(StmtLeaf):
    """
    An imported name, with an optional "as" name: <name> [as <asname>].

    The name is dotted in "import a.b.c" and "*" in "from m import *".
    """

    value: str
    asname: str = attr_property("asname", None)

    class Meta:
        sexpr_signature = ("name", "name?")

    def _sexpr_args(self):
        return [self.value] if self.asname is None else [self.value, self.asname]

    def __init__(self, value, asname=None, **kwargs):
        value = dotted_name(value)
        if value != "*":
            for part in value.split("."):
                check_python_name(part)
        if asname is not None:
            asname = check_python_name(asname)
        super().__init__(value, asname=asname, **kwargs)

    name = property(attrgetter("value"))

    def __eq__(self, other):
        if type(self) is type(other):
            return self.value == other.value and self.asname == other.asname
        return NotImplemented

    __hash__ = None

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"alias": cls}

    def tokens(self, ctx):
        yield self.value
        if self.asname:
            yield f" as {self.asname}"


def to_aliases(items) -> list:
    """
    Convert import items to a list of Alias. An item can be an Alias, a name
    (string, Name or attribute chain), a pair (name, asname) or a dictionary
    that maps names to the "as" names.
    """
    aliases = []
    for item in items:
        if isinstance(item, dict):
            aliases.extend(Alias(k, v) for k, v in item.items())
        elif isinstance(item, (tuple, list)):
            aliases.append(Alias(*item))
        elif isinstance(item, Alias):
            aliases.append(item)
        else:
            aliases.append(Alias(item))
    return aliases


class Import(StmtNode):
    """
    Import statement: import <name> [as <asname>], ...
    """

    names: Tree

    class Meta:
        sexpr_signature = ("alias+",)

    def __init__(self, names, **kwargs):
        names = Tree("names", to_aliases(names))
        if not names.children:
            raise ValueError("import needs at least one name")
        super().__init__(names, **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"import": lambda *names: cls(names)}

    def tokens(self, ctx):
        yield ctx.start_line()
        yield "import "
        yield from intersperse(", ", [n.tokens(ctx) for n in self.names.children])


class ImportFrom(StmtNode):
    """
    Import statement (from <module> import <name> [as <asname>], ...)

    The module is a dotted name or None, if the import is relative to the
    current package. The level is the number of leading dots of relative
    imports. A "*" import has a single Alias("*").
    """

    names: Tree
    module: str = attr_property("module", None)
    level: int = attr_property("level", 0)

    class Meta:
        sexpr_fields = ("module", "names")
        sexpr_signature = ("module", "alias+")
        sexpr_options = {"level": "int"}

    def __init__(self, module, names, level=0, **kwargs):
        if module is not None:
            module = dotted_name(module)
            for part in module.split("."):
                check_python_name(part)
        if level < 0 or (not module and not level):
            raise ValueError("import needs a module or a relative level")
        names = Tree("names", to_aliases(names))
        if not names.children:
            raise ValueError("import needs at least one name")
        if len(names.children) > 1 and any(a.value == "*" for a in names.children):
            raise ValueError("'*' import cannot be combined with other names")
        super().__init__(names, module=module, level=level, **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        def import_from(module, *names, level=0):
            return cls(module, names, level=level)

        return {"import from": import_from}

    def tokens(self, ctx):
        yield ctx.start_line()
        yield f"from {'.' * self.level}{self.module or ''} import "
        yield from intersperse(", ", [n.tokens(ctx) for n in self.names.children])


class TypeAlias(StmtNode):
    """
    Type alias statement: type <name>[<type_params>] = <value>.

    The type parameters are a list of TypeVarDef, TypeVarTupleDef and
    ParamSpecDef nodes (a str is a type variable). It is empty by default.
    """

    name: Name
    value: Expr
    type_params: Tree

    class Meta:
        sexpr_signature = ("name", "expr")
        sexpr_options = {"type_params": "[typeparam]"}

    def __init__(self, name, value, type_params=None, **kwargs):
        super().__init__(
            to_name(name), to_expr(value), to_type_params(type_params), **kwargs
        )

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"type": cls}

    def tokens(self, ctx):
        yield ctx.start_line()
        yield "type "
        yield from self.name.tokens(ctx)
        yield from type_params_tokens(self.type_params, ctx)
        yield " = "
        yield from self.value.tokens(ctx)


# ==============================================================================
# BLOCKS AND COMPOUND STATEMENTS
# ==============================================================================
class Block(ast.BlockMixin, Stmt):
    """
    Python block of statements.

    Blocks nested in the list of statements are merged into it. An empty block
    prints as "pass".
    """

    class Meta:
        separators = (":", "")
        sexpr_signature = ("stmt*",)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"do": lambda *args: cls(args)}

    def __init__(self, children=(), **kwargs):
        stmts = []
        for child in children:
            child = to_stmt(child)
            if isinstance(child, Block):
                stmts.extend(c.copy() for c in child.children)
            else:
                stmts.append(child)
        super().__init__(stmts, **kwargs)

    def tokens_empty_block(self, ctx):
        yield ctx.start_line()
        yield "pass"


def decorator_tokens(decorators, ctx):
    for decorator in decorators.children:
        yield ctx.start_line()
        yield "@"
        yield from decorator.tokens(ctx)
        yield "\n"


def _decorators(items) -> Tree:
    return to_tree("decorators", items or (), to_expr_or_name)


class Function(StmtNode):
    """
    A function definition: [async] def <name>(<args>) [-> <annotation>]: <body>

    The arguments are an Arguments node. The constructor also accepts a Tree of
    parameters or a list of parameter specifications (see Arguments.from_spec).
    The annotation of the return is Void if absent. The type parameters
    (PEP 695) are a list of TypeVarDef, TypeVarTupleDef and ParamSpecDef nodes,
    empty by default.
    """

    name: Name
    args: Arguments
    body: Block
    annotation: Expr
    decorators: Tree
    type_params: Tree
    is_async: bool = attr_property("is_async", False)

    class Meta:
        sexpr_signature = ("name", "params", "block")
        sexpr_options = {
            "annotation": "expr",
            "decorators": "[expr]",
            "type_params": "[typeparam]",
        }

    def _sexpr_head(self):
        return "async def" if self.is_async else "def"

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        def function(name, args, body, **kwargs):
            return cls(name, args, body, **kwargs)

        def async_function(name, args, body, **kwargs):
            return cls(name, args, body, is_async=True, **kwargs)

        return {"def": function, "async def": async_function}

    def __init__(
        self,
        name,
        args,
        body=None,
        annotation=None,
        decorators=None,
        is_async=False,
        type_params=None,
        **kwargs,
    ):
        super().__init__(
            to_name(name),
            to_arguments(args),
            to_block(body),
            to_expr_or_none(annotation),
            _decorators(decorators),
            to_type_params(type_params),
            is_async=is_async,
            **kwargs,
        )

    def tokens(self, ctx):
        yield from decorator_tokens(self.decorators, ctx)
        yield ctx.start_line()
        yield "async def " if self.is_async else "def "
        yield from self.name.tokens(ctx)
        yield from type_params_tokens(self.type_params, ctx)
        yield "("
        yield from self.args.tokens(ctx)
        yield ")"
        if self.annotation:
            yield " -> "
            yield from self.annotation.tokens(ctx)
        yield from self.body.tokens_as_block(ctx)


class ClassDef(StmtNode):
    """
    A class definition: class <name>[<type_params>](<bases>): <body>

    Bases are the elements of the argument list: expressions, Starred
    expressions and Keyword arguments (like the metaclass). The type parameters
    (PEP 695) are a list of TypeVarDef, TypeVarTupleDef and ParamSpecDef nodes,
    empty by default.
    """

    name: Name
    bases: Tree
    body: Block
    decorators: Tree
    type_params: Tree

    class Meta:
        sexpr_signature = ("name", "[expr]", "block")
        sexpr_options = {"decorators": "[expr]", "type_params": "[typeparam]"}

    def __init__(
        self, name, bases=(), body=None, decorators=None, type_params=None, **kwargs
    ):
        bases = [
            Name(b) if isinstance(b, str) and not STAR_MARKER.match(b) else b
            for b in bases or ()
        ]
        super().__init__(
            to_name(name),
            Tree("bases", list(generate_call_args(*bases))),
            to_block(body),
            _decorators(decorators),
            to_type_params(type_params),
            **kwargs,
        )

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        def class_(name, bases, body, keywords=None, **kwargs):
            keywords = [Keyword(to_expr(v), k) for k, v in (keywords or {}).items()]
            return cls(name, [*(bases or ()), *keywords], body, **kwargs)

        return {"class": class_}

    def tokens(self, ctx):
        yield from decorator_tokens(self.decorators, ctx)
        yield ctx.start_line()
        yield "class "
        yield from self.name.tokens(ctx)
        yield from type_params_tokens(self.type_params, ctx)
        if self.bases.children:
            yield "("
            yield from intersperse(", ", [b.tokens(ctx) for b in self.bases.children])
            yield ")"
        yield from self.body.tokens_as_block(ctx)


class If(ast.BodyElseMixin, Stmt):
    """
    A if block. The "else" block is a Block. It prints as "elif" when it
    contains exactly one If statement.
    """

    cond: Expr
    body: Block
    other: Block

    class Meta:
        sexpr_signature = ("expr", "block", "block?")

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"if": lambda cond, body=None, other=None: cls(cond, body, other)}

    def __init__(self, cond, body=None, other=None, **kwargs):
        super().__init__(to_expr(cond), to_block(body), to_block(other), **kwargs)

    @property
    def elif_stmt(self):
        """
        The If statement that is the only content of the else block, or None.
        """
        children = self.other.children
        if len(children) == 1 and isinstance(children[0], If):
            return children[0]
        return None

    def tokens(self, ctx, keyword="if"):
        yield ctx.start_line()
        yield f"{keyword} "
        yield from self.cond.tokens(ctx)
        yield from self.body.tokens_as_block(ctx)
        elif_stmt = self.elif_stmt
        if elif_stmt is not None:
            yield from elif_stmt.tokens(ctx, "elif")
        elif self.other.children:
            yield ctx.start_line()
            yield "else"
            yield from self.other.tokens_as_block(ctx)


class While(ast.BodyElseMixin, Stmt):
    """
    While block.
    """

    cond: Expr
    body: Block
    other: Block

    class Meta:
        sexpr_signature = ("expr", "block", "block?")

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"while": lambda cond, body=None, other=None: cls(cond, body, other)}

    def __init__(self, cond, body=None, other=None, **kwargs):
        super().__init__(to_expr(cond), to_block(body), to_block(other), **kwargs)

    def tokens(self, ctx):
        yield ctx.start_line()
        yield "while "
        yield from self.cond.tokens(ctx)
        yield from super().tokens(ctx)


class For(ast.BodyElseMixin, Stmt):
    """
    For block: [async] for <target> in <iter>: <body> [else: <other>]
    """

    target: Expr
    iter: Expr
    body: Block
    other: Block
    is_async: bool = attr_property("is_async", False)

    class Meta:
        sexpr_signature = ("target", "expr", "block", "block?")

    def _sexpr_head(self):
        return "async for" if self.is_async else "for"

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {
            "for": lambda target, iter, body=None, other=None: cls(
                target, iter, body, other
            ),
            "async for": lambda target, iter, body=None, other=None: cls(
                target, iter, body, other, is_async=True
            ),
        }

    def __init__(self, target, iter, body=None, other=None, is_async=False, **kwargs):
        super().__init__(
            to_target(target),
            to_expr(iter),
            to_block(body),
            to_block(other),
            is_async=is_async,
            **kwargs,
        )

    def tokens(self, ctx):
        yield ctx.start_line()
        yield "async for " if self.is_async else "for "
        yield from self.target.tokens(ctx)
        yield " in "
        yield from self.iter.tokens(ctx)
        yield from super().tokens(ctx)


class WithItem(StmtNode):
    """
    A context manager of a with statement: <context> [as <target>]. The target
    is Void if absent.
    """

    context: Expr
    target: Expr

    class Meta:
        sexpr_signature = ("expr", "target?")

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"withitem": cls}

    def __init__(self, context, target=None, **kwargs):
        target = None if target is None else to_target(target)
        super().__init__(to_expr(context), to_expr_or_none(target), **kwargs)

    def tokens(self, ctx):
        # A tuple would be read as a list of context managers
        context = self.context
        if isinstance(context, Tuple):
            yield "("
            yield from context.tokens(ctx)
            yield ")"
        else:
            yield from context.tokens(ctx)
        if self.target:
            yield " as "
            yield from self.target.tokens(ctx)


def to_with_items(items) -> list:
    """
    Convert to a list of WithItem. The argument is an item or a list of items,
    each one a WithItem, an As node or a context expression.
    """
    if not isinstance(items, (list, tuple)):
        items = [items]
    result = []
    for item in items:
        if isinstance(item, WithItem):
            result.append(item)
        elif isinstance(item, As):
            result.append(WithItem(item.expr.copy(), item.alias.copy()))
        else:
            result.append(WithItem(item))
    return result


class With(StmtNode):
    """
    With block: [async] with <item>, ...: <body>
    """

    items: Tree
    body: Block
    is_async: bool = attr_property("is_async", False)

    class Meta:
        sexpr_signature = ("[withitem]", "block")

    def _sexpr_head(self):
        return "async with" if self.is_async else "with"

    def __init__(self, items, body=None, is_async=False, **kwargs):
        items = Tree("items", to_with_items(items))
        if not items.children:
            raise ValueError("with needs at least one item")
        super().__init__(items, to_block(body), is_async=is_async, **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {
            "with": lambda items, body=None: cls(items, body),
            "async with": lambda items, body=None: cls(items, body, is_async=True),
        }

    def tokens(self, ctx):
        yield ctx.start_line()
        yield "async with " if self.is_async else "with "
        yield from intersperse(", ", [i.tokens(ctx) for i in self.items.children])
        yield from self.body.tokens_as_block(ctx)


class ExceptHandler(StmtNode):
    """
    An except clause: except [<type> [as <name>]]: <body>. Absent type and name
    are Void.
    """

    type: Expr
    name: Expr
    body: Block

    class Meta:
        sexpr_signature = ("expr?", "name?", "block")

    def _sexpr_args(self):
        args = []
        if self.type:
            args.append(self.type.to_sexpr())
            if self.name:
                args.append(self.name.value)
        args.append(self._sexpr_encode("block", self.body))
        return args

    @classmethod
    def _sexpr_signature_for(cls, head, nargs):
        # The body is last and the type and the name are omitted if absent
        signature = {1: ("block",), 2: ("expr", "block")}.get(nargs)
        return signature or ("expr", "name", "block"), {}

    def __init__(self, type=None, name=None, body=None, **kwargs):
        name = Void() if name is None else to_name(name)
        type = to_expr_or_none(type)
        if name and not type:
            raise ValueError("except cannot have a name without a type")
        super().__init__(type, name, to_block(body), **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        def handler(*args):
            # The body is a list, last. The type and the name can be omitted.
            if args and isinstance(args[-1], list):
                return cls(*args[:-1], body=args[-1])
            return cls(*args)

        return {"except": handler}

    def tokens(self, ctx, star=False):
        yield ctx.start_line()
        yield "except*" if star else "except"
        if self.type:
            yield " "
            yield from self.type.tokens(ctx)
            if self.name:
                yield " as "
                yield from self.name.tokens(ctx)
        yield from self.body.tokens_as_block(ctx)


class Try(StmtNode):
    """
    Try block: try: <body> <handlers> [else: <other>] [finally: <final>]

    The handlers are ExceptHandler nodes. In a try* block (is_star), they are
    "except*" clauses. It needs at least one handler or a finally block, and a
    try* block needs a handler.
    """

    body: Block
    handlers: Tree
    other: Block
    final: Block
    is_star: bool = attr_property("is_star", False)

    class Meta:
        sexpr_signature = ("block", "[handler]", "block?", "block?")

    def _sexpr_head(self):
        return "try*" if self.is_star else "try"

    def __init__(
        self, body=None, handlers=(), other=None, final=None, is_star=False, **kwargs
    ):
        handlers = Tree("handlers", list(handlers or ()))
        if not all(isinstance(h, ExceptHandler) for h in handlers.children):
            raise TypeError("handlers must be ExceptHandler nodes")
        other, final = to_block(other), to_block(final)
        if not handlers.children and not final.children:
            raise ValueError("try needs at least one handler or a finally block")
        if is_star and not handlers.children:
            raise ValueError("try* needs at least one handler")
        if other.children and not handlers.children:
            raise ValueError("else block needs at least one handler")
        super().__init__(
            to_block(body), handlers, other, final, is_star=is_star, **kwargs
        )

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        def try_(body, handlers=(), other=None, final=None):
            return cls(body, handlers, other, final)

        def try_star(body, handlers=(), other=None, final=None):
            return cls(body, handlers, other, final, is_star=True)

        return {"try": try_, "try*": try_star}

    def tokens(self, ctx):
        yield ctx.start_line()
        yield "try"
        yield from self.body.tokens_as_block(ctx)
        for handler in self.handlers.children:
            yield from handler.tokens(ctx, star=self.is_star)
        for keyword, block in (("else", self.other), ("finally", self.final)):
            if block.children:
                yield ctx.start_line()
                yield keyword
                yield from block.tokens_as_block(ctx)


class MatchCase(StmtNode):
    """
    A case clause: case <pattern> [if <guard>]: <body>. The guard is Void if
    absent.
    """

    pattern: Pattern
    body: Block
    guard: Expr

    class Meta:
        sexpr_signature = ("pattern", "block")
        sexpr_options = {"guard": "expr"}

    def __init__(self, pattern, body=None, guard=None, **kwargs):
        super().__init__(
            to_pattern(pattern), to_block(body), to_expr_or_none(guard), **kwargs
        )

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"case": cls}

    def tokens(self, ctx):
        yield ctx.start_line()
        yield "case "
        yield from self.pattern.tokens(ctx)
        if self.guard:
            yield " if "
            yield from self.guard.tokens(ctx)
        yield from self.body.tokens_as_block(ctx)


class Match(StmtNode):
    """
    Match statement: match <subject>: <cases>
    """

    subject: Expr
    cases: Tree

    class Meta:
        sexpr_signature = ("expr", "case+")

    def __init__(self, subject, cases, **kwargs):
        cases = Tree("cases", list(cases))
        if not cases.children:
            raise ValueError("match needs at least one case")
        if not all(isinstance(c, MatchCase) for c in cases.children):
            raise TypeError("cases must be MatchCase nodes")
        super().__init__(to_expr(subject), cases, **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"match": lambda subject, *cases: cls(subject, cases)}

    def tokens(self, ctx):
        yield ctx.start_line()
        yield "match "
        yield from self.subject.tokens(ctx)
        yield ":\n"
        ctx.indent()
        for case in self.cases.children:
            yield from case.tokens(ctx)
        ctx.dedent()
