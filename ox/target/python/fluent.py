"""
Fluent API to write Python code by hand.

It is a thin layer over the S-expression builder ``S``: each construct calls
``S(head, ...)`` and produces the node that ``S`` produces. Import it
explicitly, since the names (``If``, ``Return``, ...) clash with the node
classes exported by :mod:`ox.target.python`:

>>> from ox.target.python import py
>>> from ox.target.python.fluent import If, Return
>>> code = If(py.x > 0)(Return(py.x)).Else(Return(-py.x))
>>> print(code.source())
if x > 0:
    return x
else:
    return -x
<BLANKLINE>

Statements with blocks are builders. They are immutable: each call or method
returns a new builder and the original is unchanged, so a partial builder can
be reused. A builder is accepted wherever ``S``, ``py`` or another builder
expects a statement or a block. ``builder.node()`` returns the node and
``builder.source()`` its source code. Both raise a :class:`FluentError` if the
builder is incomplete, e.g., ``If(c)`` without its block. Simple statements
(``Return(x)``, ``Break()``, ``Import("math")``) are nodes and expressions
(``Yield(x)``, ``fn("x")[py.x + 1]``, ``cond(c, a, b)``) are wrapped as in
``py``.
"""

from ...ast.wrapper import Wrapper, unwrap_nested
from ...tree import NodeOrLeaf
from .wrapper import S, py

__all__ = [
    # Builders
    "Builder",
    "FluentError",
    "If",
    "For",
    "While",
    "With",
    "Try",
    "TryStar",
    "Match",
    "Case",
    "Def",
    "Class",
    "AsyncFor",
    "AsyncWith",
    "AsyncDef",
    "ImportFrom",
    "fn",
    # Simple statements
    "Let",
    "Do",
    "As",
    "Return",
    "Raise",
    "Assert",
    "Del",
    "Global",
    "Nonlocal",
    "Pass",
    "Break",
    "Continue",
    "AnnAssign",
    "TypeAlias",
    "Import",
    # Expressions
    "Yield",
    "YieldFrom",
    "Await",
    "cond",
]

#: Marks an argument that was not given, since None is a valid value for some.
_NOTHING = object()


class FluentError(TypeError):
    """
    Raised on the misuse of a builder: a missing block, a block given twice, a
    clause out of order, etc.
    """


def _copy_nodes(obj):
    """
    Copy the nodes inside obj, which can be nested in lists, tuples and dicts.

    A node can have a single parent, so builders keep private copies and give
    fresh ones to S each time they build a node.
    """
    if isinstance(obj, NodeOrLeaf):
        return obj.copy()
    if isinstance(obj, (list, tuple)):
        return type(obj)(_copy_nodes(x) for x in obj)
    if isinstance(obj, set):
        return {_copy_nodes(x) for x in obj}
    if isinstance(obj, dict):
        return {_copy_nodes(k): _copy_nodes(v) for k, v in obj.items()}
    return obj


def _snap(obj):
    """
    Snapshot an argument: remove wrappers, build builders and copy nodes.
    """
    return _copy_nodes(unwrap_nested(obj))


def _block(stmts) -> tuple:
    """
    Snapshot the statements of a block given to a builder.
    """
    return tuple(_snap(s) for s in stmts)


def _params(params, defaults) -> tuple:
    """
    Snapshot the parameters of a def or a lambda. Defaults are keyword nodes.
    """
    keywords = (S("keyword", k, _snap(v)) for k, v in defaults.items())
    return (*_block(params), *keywords)


def _opt(*args) -> list:
    """
    Arguments that were given, dropping the trailing ones that are _NOTHING.
    """
    args = list(args)
    while args and args[-1] is _NOTHING:
        args.pop()
    return args


class Builder(Wrapper):
    """
    Base class of the fluent builders.

    A builder keeps its state in private fields that never change after
    creation. It is a wrapper, so S and py accept it where they expect a node.
    Subclasses declare their fields in ``_fields`` and ``__slots__`` and
    implement ``_problem`` and ``_build``.
    """

    __slots__ = ()
    _fields: tuple = ()
    __iter__ = None

    def _set(self, **fields):
        for name, value in fields.items():
            object.__setattr__(self, name, value)

    def _replace(self, **changes):
        """
        A copy of the builder with some fields changed.
        """
        new = object.__new__(type(self))
        for name in self._fields:
            object.__setattr__(new, name, changes.get(name, getattr(self, name)))
        return new

    def __setattr__(self, name, value):
        raise AttributeError(f"{type(self).__name__} builders are immutable")

    def __getattr__(self, name):
        cls = type(self).__name__
        raise AttributeError(f"{cls!r} object has no attribute {name!r}")

    def __call__(self, *args, **kwargs):
        raise FluentError(f"{type(self).__name__} does not accept a block here")

    def __getitem__(self, item):
        raise FluentError(f"{type(self).__name__} cannot be indexed here")

    def _problem(self):
        """
        Return a message that tells what is missing, or None if it is complete.
        """
        return None

    def _build(self):
        raise NotImplementedError

    def node(self):
        """
        Return the node. It raises a FluentError if the builder is incomplete.
        """
        problem = self._problem()
        if problem is not None:
            raise FluentError(problem)
        return self._build()

    def source(self) -> str:
        """
        Return the source code. It raises a FluentError if the builder is
        incomplete.
        """
        return self.node().source()

    # The wrapper machinery (unwrap) reads the node from this attribute.
    @property
    def _Wrapper__ref(self):
        return self.node()

    def __repr__(self):
        cls = type(self).__name__
        problem = self._problem()
        if problem is not None:
            return f"<{cls}: {problem}>"
        return f"<{cls} {self.source()!r}>"


class _Suite(Builder):
    """
    Builder with a single block that is given by calling it.
    """

    __slots__ = ("_args", "_body")
    _fields = ("_args", "_body")
    _head: str
    _label: str

    def __init__(self, *args):
        self._set(_args=tuple(_snap(a) for a in args), _body=None)

    def __call__(self, *stmts):
        if self._body is not None:
            raise FluentError(f"{self._label}: the block was already given")
        return self._replace(_body=_block(stmts))

    def _problem(self):
        if self._body is None:
            return (
                f"{self._label} is missing its block, "
                f"call it with the statements: {self._label}(...)(...)"
            )

    def _build(self):
        return S(self._head, *_copy_nodes(self._args), list(_copy_nodes(self._body)))


class _Loop(_Suite):
    """
    A block with an optional else block: for and while.
    """

    __slots__ = ("_other",)
    _fields = ("_args", "_body", "_other")

    def __init__(self, *args):
        super().__init__(*args)
        self._set(_other=None)

    def Else(self, *stmts):
        """
        Add the block that runs if the loop is not stopped by a break.
        """
        if self._body is None:
            raise FluentError(f"{self._label}: give the block before .Else")
        if self._other is not None:
            raise FluentError(f"{self._label}: .Else was already given")
        return self._replace(_other=_block(stmts))

    def _build(self):
        args = [*_copy_nodes(self._args), list(_copy_nodes(self._body))]
        if self._other is not None:
            args.append(list(_copy_nodes(self._other)))
        return S(self._head, *args)


class For(_Loop):
    """
    For loop.

    >>> print(For("n", py.range(3))(py.print("n")).Else(py.print("done")).source())
    for n in range(3):
        print('n')
    else:
        print('done')
    <BLANKLINE>
    """

    __slots__ = ()
    _head = "for"
    _label = "For"

    def __init__(self, target, iter):
        super().__init__(target, iter)


class AsyncFor(For):
    """
    Async for loop: ``async for target in iter``.
    """

    __slots__ = ()
    _head = "async for"
    _label = "AsyncFor"


class While(_Loop):
    """
    While loop.

    >>> print(While(py.S < 100)(Let("S", "+=", py.n)).source())
    while S < 100:
        S += n
    <BLANKLINE>
    """

    __slots__ = ()
    _head = "while"
    _label = "While"

    def __init__(self, cond):
        super().__init__(cond)


class With(_Suite):
    """
    With block. Each item is a context expression or an :func:`As` node. A str
    after an item is its name: ``With(py.open(path), "fd")`` is
    ``with open(path) as fd``.

    >>> print(With(py.open(py.path), "fd")(py.fd.read()).source())
    with open(path) as fd:
        fd.read()
    <BLANKLINE>
    """

    __slots__ = ()
    _head = "with"
    _label = "With"

    def __init__(self, *items):
        super().__init__(*self._items(items))

    @staticmethod
    def _items(items):
        if not items:
            raise FluentError("With needs at least one item")
        result = []
        for item in items:
            if isinstance(item, str):
                if not result:
                    raise FluentError("With: a name must follow a context item")
                result[-1] = S("as", result[-1], item)
            else:
                result.append(unwrap_nested(item))
        return result

    def _build(self):
        items = list(_copy_nodes(self._args))
        return S(self._head, items, list(_copy_nodes(self._body)))


class AsyncWith(With):
    """
    Async with block: ``async with item: ...``.
    """

    __slots__ = ()
    _head = "async with"
    _label = "AsyncWith"


class If(Builder):
    """
    If statement. ``If(cond)`` is followed by a call with the block, then by any
    number of ``.Elif(cond)(...)`` and at most one ``.Else(...)``.

    >>> code = If(py.x < 0)(Return(-1)).Elif(py.x > 0)(Return(1)).Else(Return(0))
    >>> print(code.source())
    if x < 0:
        return -1
    elif x > 0:
        return 1
    else:
        return 0
    <BLANKLINE>
    """

    __slots__ = ("_branches", "_other")
    _fields = ("_branches", "_other")

    def __init__(self, cond):
        # Each branch is a (condition, block) pair. The block is None until given.
        self._set(_branches=((_snap(cond), None),), _other=None)

    def __call__(self, *stmts):
        *rest, (cond, body) = self._branches
        if body is not None:
            raise FluentError("If: the block was already given")
        return self._replace(_branches=(*rest, (cond, _block(stmts))))

    def Elif(self, cond):
        """
        Add a condition that is tested if the previous ones fail.
        """
        self._check_open(".Elif")
        return self._replace(_branches=(*self._branches, (_snap(cond), None)))

    def Else(self, *stmts):
        """
        Add the block that runs if all conditions fail.
        """
        self._check_open(".Else")
        return self._replace(_other=_block(stmts))

    def _check_open(self, method):
        if self._other is not None:
            raise FluentError(f"If: {method} after .Else")
        if self._branches[-1][1] is None:
            raise FluentError(f"If: give the block before {method}")

    def _problem(self):
        if self._branches[-1][1] is None:
            return "If is missing its block, call it with the statements: If(c)(...)"

    def _build(self):
        other = None if self._other is None else list(_copy_nodes(self._other))
        for cond, body in reversed(self._branches):
            other = S("if", _copy_nodes(cond), list(_copy_nodes(body)), other)
        return other


class Try(Builder):
    """
    Try statement. The body is given to ``Try``. Then comes at least one
    ``.Except(type, name)(...)`` or ``.Finally(...)``, with an optional
    ``.Else(...)`` between them.

    >>> code = Try(py.f()).Except(py.KeyError, "e")(Raise()).Finally(py.done())
    >>> print(code.source())
    try:
        f()
    except KeyError as e:
        raise
    finally:
        done()
    <BLANKLINE>
    """

    __slots__ = ("_body", "_handlers", "_other", "_final")
    _fields = ("_body", "_handlers", "_other", "_final")
    _head = "try"

    def __init__(self, *stmts):
        # Each handler is a (type, name, block) triple. The block is None until given.
        self._set(_body=_block(stmts), _handlers=(), _other=None, _final=None)

    def Except(self, type=None, name=None):
        """
        Add an except clause. Without a type it catches everything.
        """
        self._check_open(".Except", no_else=True)
        if name is not None and type is None:
            raise FluentError("Try: .Except cannot have a name without a type")
        handler = (_snap(type), _snap(name), None)
        return self._replace(_handlers=(*self._handlers, handler))

    def Else(self, *stmts):
        """
        Add the block that runs if the body does not raise.
        """
        self._check_open(".Else", no_else=True)
        if not self._handlers:
            raise FluentError("Try: .Else needs an .Except before it")
        return self._replace(_other=_block(stmts))

    def Finally(self, *stmts):
        """
        Add the block that always runs.
        """
        self._check_open(".Finally")
        return self._replace(_final=_block(stmts))

    def __call__(self, *stmts):
        if not self._handlers or self._handlers[-1][2] is not None:
            raise FluentError(
                "Try: the body goes in Try(...). Call the result of .Except to "
                "give the block of the handler"
            )
        *rest, (type, name, _) = self._handlers
        return self._replace(_handlers=(*rest, (type, name, _block(stmts))))

    def _check_open(self, method, no_else=False):
        if self._final is not None:
            raise FluentError(f"Try: {method} after .Finally")
        if no_else and self._other is not None:
            raise FluentError(f"Try: {method} after .Else")
        if self._handlers and self._handlers[-1][2] is None:
            raise FluentError(f"Try: give the block of .Except before {method}")

    def _problem(self):
        if self._handlers and self._handlers[-1][2] is None:
            return "Try: the last .Except is missing its block: .Except(...)(...)"
        if not self._handlers and self._final is None:
            return "Try needs at least one .Except or a .Finally"

    def _build(self):
        handlers = [
            S("except", _copy_nodes(t), _copy_nodes(n), list(_copy_nodes(b)))
            for t, n, b in self._handlers
        ]
        other = None if self._other is None else list(_copy_nodes(self._other))
        final = None if self._final is None else list(_copy_nodes(self._final))
        return S(self._head, list(_copy_nodes(self._body)), handlers, other, final)


class TryStar(Try):
    """
    Try statement with ``except*`` clauses.
    """

    __slots__ = ()
    _head = "try*"


class Case(_Suite):
    """
    A case of a :class:`Match`: ``Case(pattern, guard=None)(...)``. See ``S``
    for the pattern syntax.

    >>> print(Case(["a", "b"], guard=py.a)(Pass()).node().source())
    case [a, b] if a:
        pass
    <BLANKLINE>
    """

    __slots__ = ("_guard",)
    _fields = ("_args", "_body", "_guard")
    _head = "case"
    _label = "Case"

    def __init__(self, pattern, guard=None):
        super().__init__(pattern)
        self._set(_guard=_snap(guard))

    def _build(self):
        return S(
            self._head,
            *_copy_nodes(self._args),
            list(_copy_nodes(self._body)),
            guard=_copy_nodes(self._guard),
        )


class Match(Builder):
    """
    Match statement: ``Match(subject)(Case(...)(...), ...)``.

    >>> code = Match(py.x)(Case(1)(Return("one")), Case("_")(Return("many")))
    >>> print(code.source())
    match x:
        case 1:
            return 'one'
        case _:
            return 'many'
    <BLANKLINE>
    """

    __slots__ = ("_subject", "_cases")
    _fields = ("_subject", "_cases")

    def __init__(self, subject):
        self._set(_subject=_snap(subject), _cases=None)

    def __call__(self, *cases):
        if self._cases is not None:
            raise FluentError("Match: the cases were already given")
        if not cases:
            raise FluentError("Match needs at least one case")
        return self._replace(_cases=_block(cases))

    def _problem(self):
        if self._cases is None:
            return "Match is missing its cases, call it with them: Match(x)(Case...)"

    def _build(self):
        return S("match", _copy_nodes(self._subject), *_copy_nodes(self._cases))


class _Definition(Builder):
    """
    Function and class definitions: a name, a header in the first call, the
    block in the second call and optional decorators.
    """

    __slots__ = ("_head", "_name", "_header", "_body", "_decorators")
    _fields = __slots__
    _label: str

    def __init__(self, head, name):
        self._set(
            _head=head,
            _name=_snap(name),
            _header=None,
            _body=None,
            _decorators=None,
        )

    def Decorated(self, *decorators):
        """
        Add decorators, written in the order they appear in the source.
        """
        if self._decorators is not None:
            raise FluentError(f"{self._label}: .Decorated was already given")
        return self._replace(_decorators=_block(decorators))

    def _call_header(self, *args, **kwargs):
        raise NotImplementedError

    def __call__(self, *args, **kwargs):
        if self._header is None:
            return self._replace(_header=self._call_header(*args, **kwargs))
        if self._body is not None:
            raise FluentError(f"{self._label}: the block was already given")
        if kwargs:
            raise FluentError(f"{self._label}: the block takes only statements")
        return self._replace(_body=_block(args))

    def _problem(self):
        if self._header is None:
            return f"{self._label} is missing its header and block: {self._usage}"
        if self._body is None:
            return f"{self._label} is missing its block: {self._usage}"

    def _extras(self) -> dict:
        extras = {}
        if self._decorators is not None:
            extras["decorators"] = list(_copy_nodes(self._decorators))
        return extras


class _Function(_Definition):
    __slots__ = ("_annotation",)
    _fields = (*_Definition._fields, "_annotation")
    _usage = "Def['name'](params)(...)"

    def __init__(self, head, name):
        super().__init__(head, name)
        self._set(_annotation=None)

    @property
    def _label(self):
        return "AsyncDef" if self._head == "async def" else "Def"

    def _call_header(self, *params, **defaults):
        return _params(params, defaults)

    def Returns(self, annotation):
        """
        Add the annotation of the return value.
        """
        if self._annotation is not None:
            raise FluentError(f"{self._label}: .Returns was already given")
        return self._replace(_annotation=_snap(annotation))

    def _build(self):
        extras = self._extras()
        if self._annotation is not None:
            extras["annotation"] = _copy_nodes(self._annotation)
        return S(
            self._head,
            _copy_nodes(self._name),
            list(_copy_nodes(self._header)),
            list(_copy_nodes(self._body)),
            **extras,
        )


class _ClassDef(_Definition):
    __slots__ = ()
    _label = "Class"
    _usage = "Class['Name'](bases)(...)"

    def _call_header(self, *bases, **keywords):
        return (_block(bases), {k: _snap(v) for k, v in keywords.items()})

    def _build(self):
        bases, keywords = _copy_nodes(self._header)
        return S(
            "class",
            _copy_nodes(self._name),
            list(bases),
            list(_copy_nodes(self._body)),
            keywords=keywords,
            **self._extras(),
        )


class _Definer:
    """
    Starts a definition with the bracket syntax: ``Def['name']``.
    """

    def __init__(self, builder, head):
        self._builder = builder
        self._head = head

    def __getitem__(self, name):
        return self._builder(self._head, name)


#: ``Def['f'](params)(...)``: params are names, ``x=value`` defaults and the
#: markers "/" and "*". Use ``.Returns(annotation)`` and ``.Decorated(...)``.
Def = _Definer(_Function, "def")

#: ``AsyncDef['f'](params)(...)``: an async function.
AsyncDef = _Definer(_Function, "async def")

#: ``Class['A'](bases, metaclass=M)(...)``: the first call has the bases and
#: class keywords and the second has the block.
Class = _Definer(_ClassDef, "class")


class ImportFrom(Builder):
    """
    Import from a module. The names are given by indexing: a name, or a slice
    ``name:alias``. Use ``level`` for relative imports.

    >>> print(ImportFrom("math")["sin", "sqrt":"root"].source())
    from math import sin, sqrt as root
    >>> print(ImportFrom(level=1)["*"].source())
    from . import *
    """

    __slots__ = ("_module", "_level", "_names")
    _fields = ("_module", "_level", "_names")

    def __init__(self, module=None, level=0):
        if isinstance(module, str) and not module:
            module = None
        self._set(_module=_snap(module), _level=level, _names=None)

    def __getitem__(self, items):
        if self._names is not None:
            raise FluentError("ImportFrom: the names were already given")
        if not isinstance(items, tuple):
            items = (items,)
        names = []
        for item in items:
            if isinstance(item, slice):
                if item.step is not None:
                    raise FluentError("ImportFrom: a slice is name:alias, no step")
                item = (item.start, item.stop)
            ok = isinstance(item, str) or (
                isinstance(item, tuple) and all(isinstance(x, str) for x in item)
            )
            if not ok:
                raise FluentError(f"ImportFrom: invalid name {item!r}")
            names.append(item)
        return self._replace(_names=tuple(names))

    def _problem(self):
        if self._names is None:
            return "ImportFrom is missing the names, index it: ImportFrom('m')['x']"

    def _build(self):
        names = [S("alias", *n) if isinstance(n, tuple) else n for n in self._names]
        return S("import from", _copy_nodes(self._module), *names, level=self._level)


class _Lambda(Builder):
    """
    Lambda that waits for the body, given by indexing: ``fn("x")[py.x + 1]``.
    """

    __slots__ = ("_params",)
    _fields = ("_params",)

    def __init__(self, params, defaults):
        self._set(_params=_params(params, defaults))

    def __getitem__(self, body):
        return py("lambda", list(_copy_nodes(self._params)), _snap(body))

    def _problem(self):
        return "fn is missing its body, index it: fn('x')[expr]"


def fn(*params, **defaults):
    """
    Create a lambda expression: ``fn(params, name=default)[body]``.

    >>> from ox.target.python import unwrap
    >>> unwrap(fn("x", y=1)[py.x + py.y]).source()
    'lambda x, y=1: x + y'
    """
    return _Lambda(params, defaults)


def cond(test, then, other):
    """
    Create a conditional expression: ``then if test else other``.

    >>> from ox.target.python import unwrap
    >>> unwrap(cond(py.x > 0, py.x, 0)).source()
    'x if x > 0 else 0'
    """
    return py("ternary", test, then, other)


def Let(*args, **kwargs):
    """
    Create assignments, as ``S("let", ...)``: ``Let(target, expr)``,
    ``Let(target, "+=", expr)``, ``Let(name=expr, ...)``, ``Let({name: expr})``.
    Many assignments are a block. Use :func:`Do` to sequence statements.

    >>> print(Let(a=1, b=2).source())
    a = 1
    b = 2
    >>> print(Let("a", "+=", py.b).source())
    a += b
    """
    args = tuple(unwrap_nested(a) for a in args)
    kwargs = {k: unwrap_nested(v) for k, v in kwargs.items()}
    return S.let(*args, **kwargs)


def Do(*stmts):
    """
    Sequence statements in a block. Blocks nested in it are merged.
    """
    return S("do", *stmts)


def As(expr, target):
    """
    Pair an expression with the name it is bound to: an item of ``With``.
    """
    return S("as", expr, target)


def Return(value=_NOTHING):
    """
    Return statement.
    """
    return S("return", *_opt(value))


def Raise(exc=_NOTHING, cause=_NOTHING):
    """
    Raise statement. Without arguments it raises the current exception.
    """
    return S("raise", *_opt(exc, cause))


def Assert(test, msg=_NOTHING):
    """
    Assert statement.
    """
    return S("assert", *_opt(test, msg))


def Del(*targets):
    """
    Del statement.
    """
    return S("del", *targets)


def Global(*names):
    """
    Global statement.
    """
    return S("global", *names)


def Nonlocal(*names):
    """
    Nonlocal statement.
    """
    return S("nonlocal", *names)


def Pass():
    """
    Pass statement.
    """
    return S("pass")


def Break():
    """
    Break statement.
    """
    return S("break")


def Continue():
    """
    Continue statement.
    """
    return S("continue")


def AnnAssign(target, annotation, value=_NOTHING):
    """
    Annotated assignment: ``target: annotation = value``.
    """
    return S("annassign", target, annotation, *_opt(value))


def TypeAlias(name, expr):
    """
    Type alias statement: ``type name = expr``.
    """
    return S("type", name, expr)


def Import(module, asname=None):
    """
    Import statement: ``import module`` or ``import module as asname``.
    """
    if asname is None:
        return S("import", module)
    return S("import", (module, asname))


def Yield(value=_NOTHING):
    """
    Yield expression, which is also a statement.
    """
    return py("yield", *_opt(value))


def YieldFrom(value):
    """
    Yield from expression, which is also a statement.
    """
    return py("yield from", value)


def Await(value):
    """
    Await expression.
    """
    return py("await", value)
