"""
Name analysis of Python nodes: which names a node reads and which it binds.

Scopes follow Python rules and are flow-insensitive: a name bound anywhere in a
function, lambda, comprehension or class body is local to it, even if it is read
before the binding, unless declared global or nonlocal.
"""

from ...ast import Tree
from .expr_ast import (
    Name,
    Starred,
    Tuple,
    List,
    Lambda,
    Arguments,
    ArgDef,
    ListComp,
    DictComp,
    Walrus,
)
from .pattern_ast import MatchAs, MatchStar, MatchMapping, MatchClass
from .type_param_ast import TypeParam
from .stmt_ast import (
    Function,
    ClassDef,
    Assign,
    AnnAssign,
    Inplace,
    For,
    WithItem,
    ExceptHandler,
    Import,
    ImportFrom,
    Del,
    Global,
    Nonlocal,
    TypeAlias,
)

__all__ = ["Names", "analyze", "free_names"]


class Names:
    """
    Names read (loads), bound (binds) and declared global or nonlocal
    (declared) in a node.

    The walrus names are the ones bound by assignment expressions. They are
    also in binds, but a comprehension does not keep them: they belong to the
    scope that contains it.
    """

    __slots__ = ("loads", "binds", "declared", "walrus")

    def __init__(self):
        self.loads = set()
        self.binds = set()
        self.declared = set()
        self.walrus = set()

    @property
    def free(self) -> set:
        """
        Names that are read and are not local to the node.
        """
        return self.loads - (self.binds - self.declared)


def analyze(node) -> Names:
    """
    Return the names used by the node.
    """
    names = Names()
    _visit(node, names)
    return names


def free_names(node) -> set:
    """
    Return the names that the node reads and that are not local to it.
    """
    return analyze(node).free


def _store(target, names: Names):
    """
    Collect names of an assignment target.
    """
    if isinstance(target, Name):
        names.binds.add(target.value)
    elif isinstance(target, (Tuple, List)):
        for child in target.children:
            _store(child, names)
    elif isinstance(target, Starred):
        _store(target.expr, names)
    else:
        _visit(target, names)


def _bound_names(target) -> set:
    names = Names()
    _store(target, names)
    return names.binds


def _visit_all(nodes, names: Names):
    for node in nodes:
        _visit(node, names)


def _parameters(args: Arguments, names: Names):
    """
    Names read by defaults and annotations, which belong to the outer scope.
    """
    for param in args.all_params:
        _visit(param.default, names)
        _visit(param.annotation, names)


def _type_names(node) -> set:
    """
    Names declared by the type parameters of a function, class or type alias.
    """
    return {p.name.value for p in node.type_params.children}


def _annotation_scope(names: Names, local: set, nodes):
    """
    Names read by nodes evaluated in the scope of the type parameters: bounds,
    defaults, annotations, bases and the value of an alias. The names of the
    type parameters are local to it.
    """
    inner = Names()
    _visit_all(nodes, inner)
    names.loads |= inner.loads - local


def _scope(names: Names, inner: Names, local=()):
    """
    Add to names the free names of a nested scope.
    """
    names.loads |= inner.loads - ((inner.binds - inner.declared) | set(local))


def _visit(node, names: Names):
    if isinstance(node, Name):
        names.loads.add(node.value)
    elif isinstance(node, Function):
        _visit_all(node.decorators.children, names)
        # Defaults are evaluated outside the scope of the type parameters
        local = _type_names(node)
        params = node.args.all_params
        _visit_all([p.default for p in params], names)
        _annotation_scope(
            names,
            local,
            [*node.type_params.children, *(p.annotation for p in params)]
            + [node.annotation],
        )
        names.binds.add(node.name.value)
        _scope(names, analyze(node.body), {p.name for p in params} | local)
    elif isinstance(node, ClassDef):
        _visit_all(node.decorators.children, names)
        local = _type_names(node)
        _annotation_scope(
            names, local, [*node.type_params.children, *node.bases.children]
        )
        names.binds.add(node.name.value)
        _scope(names, analyze(node.body), local)
    elif isinstance(node, TypeAlias):
        names.binds.add(node.name.value)
        local = _type_names(node)
        _annotation_scope(names, local, [*node.type_params.children, node.value])
    elif isinstance(node, TypeParam):
        _visit(node.default, names)
        if hasattr(node, "bound"):
            _visit(node.bound, names)
    elif isinstance(node, Lambda):
        _parameters(node.args, names)
        params = {p.name for p in node.args.all_params}
        _scope(names, analyze(node.expr), params)
    elif isinstance(node, (ListComp, DictComp)):  # includes sets and generators
        _comprehension(node, names)
    elif isinstance(node, Arguments):
        _parameters(node, names)
    elif isinstance(node, ArgDef):
        _visit(node.default, names)
        _visit(node.annotation, names)
    elif isinstance(node, Walrus):
        _store(node.target, names)
        names.walrus.update(_bound_names(node.target))
        _visit(node.value, names)
    elif isinstance(node, Assign):
        for target in node.targets.children:
            _store(target, names)
        _visit(node.value, names)
    elif isinstance(node, AnnAssign):
        _store(node.target, names)
        _visit(node.annotation, names)
        _visit(node.value, names)
    elif isinstance(node, Inplace):
        if isinstance(node.lhs, Name):
            names.binds.add(node.lhs.value)
        _visit(node.lhs, names)
        _visit(node.rhs, names)
    elif isinstance(node, For):
        _store(node.target, names)
        _visit(node.iter, names)
        _visit(node.body, names)
        _visit(node.other, names)
    elif isinstance(node, WithItem):
        _visit(node.context, names)
        _store(node.target, names)
    elif isinstance(node, ExceptHandler):
        _visit(node.type, names)
        _store(node.name, names)
        _visit(node.body, names)
    elif isinstance(node, Import):
        for alias in node.names.children:
            names.binds.add(alias.asname or alias.value.split(".")[0])
    elif isinstance(node, ImportFrom):
        for alias in node.names.children:
            if alias.value != "*":
                names.binds.add(alias.asname or alias.value)
    elif isinstance(node, Del):
        _store(node.expr, names)
    elif isinstance(node, (Global, Nonlocal)):
        names.declared.update(n.value for n in node.names.children)
    elif isinstance(node, MatchAs):
        _visit(node.pattern, names)
        _store(node.name, names)
    elif isinstance(node, MatchStar):
        _store(node.name, names)
    elif isinstance(node, MatchMapping):
        _visit_all(node.keys.children, names)
        _visit_all(node.patterns.children, names)
        _store(node.rest, names)
    elif isinstance(node, MatchClass):
        _visit(node.cls, names)
        _visit_all(node.patterns.children, names)
        _visit_all(node.kwd_patterns.children, names)
    elif isinstance(node, Tree) or node.children:
        _visit_all(node.children, names)


def _comprehension(node, names: Names):
    """
    The first iterable is evaluated in the outer scope. The remaining parts are
    evaluated in a scope that binds the targets. A name bound by an assignment
    expression is bound in the enclosing scope instead: ``[w := q for i in it]``
    binds w there.
    """
    inner = Names()
    for i, generator in enumerate(node.generators.children):
        _visit(generator.iter, names if i == 0 else inner)
        _store(generator.target, inner)
        _visit_all(generator.ifs.children, inner)
    if isinstance(node, DictComp):
        _visit(node.key, inner)
        _visit(node.value, inner)
    else:
        _visit(node.elt, inner)
    inner.binds -= inner.walrus
    _scope(names, inner)
    names.binds |= inner.walrus
    names.walrus |= inner.walrus
