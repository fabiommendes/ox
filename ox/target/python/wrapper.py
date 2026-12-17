from .expr_ast import Name, Expr, PyAtom, Atom, to_expr, to_target
from .operators import Inplace as InplaceOpEnum
from .parser import parse as _parse
from .stmt_ast import Stmt, Cmd, Block, Assign, Inplace
from .utils import is_python_name, STANDALONE_HEADS
from ...ast.wrapper import Wrapper, unwrap, unwrap_nested, wrap as _wrap

wrap = lambda x: _wrap(x, Py)


class Py(Wrapper, roots=(Expr, Stmt)):
    """
    Wrapper object
    """

    def __repr__(self):
        ref = unwrap(self)
        if isinstance(ref, Atom):
            return f"py({ref.value!r})"
        src = ref.source().strip("\n")
        lines = src.split("\n")
        # Adjacent string literals are one string, so the repr can be evaluated
        parts = [repr(line + "\n") for line in lines[:-1]] + [repr(lines[-1])]
        if len(parts) == 1:
            return f"py[{parts[0]}]"
        return f"py[{parts[0]}\n" + "\n".join(f"   {x}" for x in parts[1:]) + "]"


class PyMagic:
    """
    Base class for the magic py object.
    """

    def __call__(self, *args, **kwargs):
        args = tuple(map(unwrap_nested, args))
        kwargs = {k: unwrap_nested(v) for k, v in kwargs.items()}
        return wrap(S(*args, **kwargs))

    def __getattr__(self, item):
        # inspect.unwrap() would follow this attribute forever
        if item == "__wrapped__":
            raise AttributeError(item)
        return wrap(Name(item))

    def __getitem__(self, item):
        if isinstance(item, str):
            if is_python_name(item):
                return wrap(Name(item))
            else:
                return self(item, parse=True)
        cls = type(item).__name__
        raise TypeError(f"invalid index type: {cls}")


class SMagic:
    """
    Create Python AST nodes using the S-Expression syntax: ``S(head, *args)``.

    The head is a string (or an operator enum, node class or callable) that
    selects the node. Arguments are nodes, wrapped nodes (``py.x``) or plain
    Python values. Argument kinds in the table below:

    * expr: any expression. A plain value is converted to a node: numbers,
      None and strings are literals (a str is a string literal, not a name),
      lists, tuples, sets and dicts are containers of converted values.
    * target: an expression that is assigned or bound. A str is a name, also
      inside tuples and lists.
    * name: a str or a Name node.
    * block: a list (or tuple) of statements, a Block or a single statement.
      Strings "break", "continue" and "pass" are statements. Any other value is
      an expression statement. None is an empty block, which prints as "pass".
      Blocks nested in a block are merged into it.

    Expressions (an operator head accepts several operands and folds them to
    the left, except ** that folds to the right)::

        head                    arguments
        ----------------------  ----------------------------------------------
        + - * / // % ** @       expr, expr, ... (binary). "+" and "-" with one
        << >> & | ^             expr are unary
        ~  not                  expr
        and  or                 expr, expr, ... (two or more)
        == != < <= > >=         expr, expr, ... (a chain: a < b < c)
        is  "is not"            expr, expr, ...
        in  "not in"            expr, expr, ...
        compare                 expr, op, expr, op, expr, ... (mixed chain)
        ternary                 cond, then, other
        lambda                  params, expr
        attr                    expr, attr name (str)
        index                   expr, expr
        slice                   start, stop, step (each one optional)
        call                    func, *args, **kwargs
        keyword                 name, expr (keyword argument)
        star, dstar             expr (*expr and **expr in calls and containers)
        await                   expr
        yield                   [expr]
        "yield from"            expr
        :=                      target name, expr
        tuple list set          expr, ...
        dict                    (key, value) pairs, dicts or dstar entries
        listcomp setcomp        expr, comp, ...
        genexp                  expr, comp, ...
        dictcomp                key, value, comp, ...
        comp                    target, iter, cond, cond, ...
        "async comp"            same as comp
        fstring                 str with the source of a f-string literal
        atom                    plain value, always a literal
        name                    str
        arguments               posonly=[...], args=[...], vararg=param,
                                kwonly=[...], kwarg=param (all optional)
        arg                     name, default=None, annotation=None
        as                      expr, target (with-item or alias pair)
        void                    none (an absent optional expression)

    Parameters of "def" and "lambda" are a list in source order: a str or Name
    is a parameter, "x=v" is given by keyword nodes (S("keyword", "x", v)) or by
    keyword arguments, "/" marks the previous parameters as positional-only,
    "*" or "*args" start the keyword-only parameters and "**kwargs" is last. Use
    "arg" and "arguments" for annotations. The result is an Arguments node,
    which "def" and "lambda" also accept.

    Statements::

        head                    arguments
        ----------------------  ----------------------------------------------
        do                      stmt, ... (a block)
        expr                    expr (an expression statement, which is
                                written as the expr alone in a block)
        pass break continue     none (a str alone is also accepted)
        return                  [expr]
        raise                   [exc, [cause]]
        assert                  test, [msg]
        del                     target, ...
        global nonlocal         name, ...
        =                       target, ..., expr (a = b = expr)
        += -= *= /= //= %=      target, expr
        @= **= <<= >>= &= |= ^=
        annassign               target, annotation, [expr]
        let                     see SMagic.let
        if                      cond, block, [else block]
        while                   cond, block, [else block]
        for  "async for"        target, iter, block, [else block]
        with  "async with"      items, block (item: expr, as(expr, target))
        withitem                expr, [target] (a single with item)
        try  "try*"             block, [handlers], [else block], [finally block]
        except                  [type, [name]], block (the block is a list
                                and it is last)
        def  "async def"        name, params, block, annotation=, decorators=,
                                type_params=[...]
        class                   name, bases, block, keywords={}, decorators=,
                                type_params=[...]
        match                   subject, case, case, ...
        case                    pattern, block, guard=None
        import                  name, ... (name: "a.b", dict, or (name, asname))
        "import from"           module, name, ..., level=0 ("*" is a name)
        alias                   name, [asname]
        type                    name, expr, type_params=[...]

    The type parameters (PEP 695 and 696) of "def", "class" and "type" are a
    list of type parameter nodes. A str is a type variable without bound::

        head                    arguments
        ----------------------  ----------------------------------------------
        typevar                 name, bound=None, default=None (constraints are
                                a tuple)
        typevartuple            name, default=None
        paramspec               name, default=None

    Patterns (a str is a capture, "_" is the wildcard, a list is a sequence
    and any other value or expression is a value pattern)::

        head                    arguments
        ----------------------  ----------------------------------------------
        "pattern value"         expr (literal, signed or complex number, dotted
                                name, None, True or False)
        "pattern as"            [pattern], [name] (wildcard, "as"; a name
                                alone is a capture)
        "pattern or"            pattern, pattern, ...
        "pattern seq"           pattern, ... (printed with brackets)
        "pattern star"          [name] (*name or *_)
        "pattern map"           (key, pattern), ..., rest=None
        "pattern class"         cls, pattern, ..., name=pattern, ...

    S-expressions are also plain data. ``node.to_sexpr()`` returns a tuple
    ``(head, *args)`` that ``from_sexpr`` turns back into the node, and the data
    can be changed as ordinary Python values. The data differs from the call to
    ``S`` in a few places: a tuple is always an S-expression, never a tuple
    display, None is the literal None, a name in an expression is
    ``("name", "x")`` and options such as ``decorators`` or ``level`` are a dict
    in the last element. See ``ox.target.python.sexpr_data`` and the tutorial.

    A str alone, without other arguments, is a statement if it is one of
    "break", "continue", "pass", "return", "raise", "yield" or "do", which are
    the heads that take no arguments. Any other str alone is a string literal.
    Use S("atom", "pass") for a string literal with those values.

    Python source is also a node. With ``parse=True``, the head is the source
    and the keyword arguments are the values of its ``$name`` placeholders::

        S("x + 1", parse=True)              # the expression x + 1
        S("$x = 1", parse=True, x="y")      # y = 1

    The result is an expression, a statement or, for several statements, a
    block. See ox.target.python.parser.
    """

    def __call__(*args, parse=False, **kwargs):
        """
        Create a Python AST node using the S-Expression syntax.

        With ``parse=True``, the head is Python source code and the keyword
        arguments are the values of its ``$name`` placeholders: ``S("$x + 1",
        parse=True, x=2)``.
        """
        self, head, *args = args
        if parse:
            if args:
                raise TypeError("parse=True takes the source as its only argument")
            return _parse(head, **{k: unwrap_nested(v) for k, v in kwargs.items()})

        # Single values
        if not args and not kwargs:
            return self._wrap_simple(head)

        # S-Expr constructors
        args = [unwrap_nested(x) for x in args]
        kwargs = {k: unwrap_nested(v) for k, v in kwargs.items()}
        try:
            constructor = sexpr_map[head]
        except KeyError, TypeError:
            if callable(head):
                return head(*args, **kwargs)
            raise ValueError(f"invalid S-Expr head: {head!r}") from None
        return constructor(*args, **kwargs)

    def _wrap_simple(self, obj):
        if isinstance(obj, str) and obj in STANDALONE_HEADS:
            return sexpr_map[obj]()
        elif isinstance(obj, PyAtom):
            return Atom(obj)
        elif isinstance(obj, (list, tuple, dict, set)):
            return to_expr(unwrap_nested(obj))
        elif isinstance(obj, Wrapper):
            return self(unwrap(obj))
        elif isinstance(obj, (Expr, Stmt)):
            return obj
        raise TypeError(f"cannot convert {type(obj).__name__} to a node")

    @staticmethod
    def let(*args, **kwargs):
        """
        Create assignments. It accepts these forms:

        let(target, expr):
            ``target = expr``
        let(target, op, expr):
            ``target op expr``, where op is "=" or an inplace operator ("+=").
        let(name=expr, ...):
            One assignment for each keyword argument, in a block if there are
            many.
        let({name: expr, ...}):
            Like the keyword form, with a dictionary.
        let():
            A pass statement.
        """
        if len(args) == 2 and not kwargs:
            lhs, rhs = args
            return Assign(lhs, rhs)
        elif len(args) == 3 and not kwargs:
            lhs, op, rhs = args
            if op == "=":
                return S.let(lhs, rhs)
            op = InplaceOpEnum.from_name(op)
            return Inplace(op, to_target(lhs), to_expr(rhs))
        elif len(args) > 1:
            raise TypeError("accept at most 3 positional arguments.")
        elif len(args) == 1:
            kwargs = {**args[0], **kwargs}

        if len(kwargs) == 0:
            return Cmd.Pass()
        elif len(kwargs) == 1:
            k, v = next(iter(kwargs.items()))
            return Assign(Name(k), v)
        else:
            return Block([Assign(Name(k), v) for k, v in kwargs.items()])


expr_meta = Expr._meta
stmt_meta = Stmt._meta
sexpr_map = {
    **expr_meta.sexpr_symbol_map,
    **stmt_meta.sexpr_symbol_map,
    "let": SMagic.let,
    "atom": Atom,
    "name": Name,
}
py = PyMagic()
S = SMagic()
