===========
Ox Tutorial
===========

This tutorial shows how to create a simple programming language from the ground
up. Creating a new programming language is obviously an enormous task, so we will
implement a simple functional language gradually, each time showcasing a new feature
of Ox that may be also helpful for other projects.

The programming language in question was conceived in a Compilers course as an
educational experiment and is called Cremilda. The original version was very minimalist,
but we decided to extend it for the purpose of this tutorial. Although the main
goal of Cremilda is to exercise Ox and be the ideal subject for this tutorial, it is
actually an usable programming language that can be installed from pip and used in your
Python projects alongside with Python code. It is even possible to import Cremilda modules
from Python.

Cremilda is a dynamic functional language that borrows some of Python semantics
(like the data types, operators, etc) and behaves very differently from Python
in other areas (e.g., no exceptions). This force us to implement some non-trivial
translations. The snippets bellow show Cremilda's syntax in some common
programming examples:

.. code-block:: text

    # Factorial function
    fat(n) =
        if n < 2 then 1 else n * fat(n);

    # Size of Collatz sequence for number
    collatz(n) =
        if n == 1 then
            1
        else if n % 2 == 0 then
            1 + collatz(div(n, 2))
        else
            1 + collatz(3 * n + 1)

In this first part, we will implement support for function declaration, conditionals,
booleans, floats and integers. Cremilda itself does not have loops (but you can loop
with recursion) and few extra complications will be covered later in more advanced parts
of the tutorial. Some parts of the implementation and minor variations are left
as an exercise to the reader :-)


Lexing rules
============

Let us start with a very basic grammar: we need to identify integers, floats, names,
booleans, and a few control symbols and operators. We only need to create
explicit regular expressions in our lexer for the first 3, since operators
and control keywords (like if, then, else) will be inserted in the grammar as
literals.

.. code-block:: python

    import ox

    lex = ox.lexer(
        INT={r'\d+': int},
        FLOAT={r'\d+\.\d+': float},
        NAME=r'(?!\d)[\w]+',
        CTRL=r'[-+*\/%=><!();]+',
        COMMENTS=r'#[^\n]*',
        WP=r'\s+',
        ignore={'COMMENTS', 'WP'},
    )


We have now a simple (but incomplete lexer) that can tokenize simple Cremilda
programs

>>> tokens = lex('even(x) = if x % 2 == 0 then 1 else 0;')
>>> list(tokens)  # doctest: +ELLIPSIS
[Token('NAME', 'even'), Token('CTRL', '('), ..., Token('INT', 0), Token('CTRL', ';')]

This minimal lexer will work for now.


Parsing
=======

The next step is to build the parser rules.

.. code-block:: python

    from lark import Lark

    grammar = Lark(r"""
    start : def+

    def  : NAME "(" args ")" "=" expr ";" -> fndef
         | NAME "=" expr ";"              -> vdef

    args : NAME ("," NAME)*

    ?expr : "if" logical "then" logical "else" expr  -> cond
          | logical

    ?logical : logical /or/ logical_and  -> binop
             | logical_and

    ?logical_and : logical_and /and/ cmp  -> binop
                 | cmp

    ?cmp  : math (CMP math)+  -> comparison
          | math

    ?math : math /[+-]/ term -> binop
          | term

    ?term : term /[*\/%]/ atom -> binop
          | atom

    ?atom : INT     -> int
          | FLOAT   -> float
          | NAME    -> name
          | "true"  -> true
          | "false" -> false
          | "nil"   -> nil
          | "(" expr ")"

    INT    : /\d+/
    FLOAT  : /\d+\.\d+/
    NAME.0 : /(?!\d)[\w]+/
    CMP    : /==|!=|>|<|>=|<=/
    %ignore /#[^\n]*/
    %ignore /\s+/
    """, parser='lalr')


>>> src = 'even(x) = if x % 2 == 0 then true else false;'
>>> print(grammar.parse(src).pretty())          # doctest: +NORMALIZE_WHITESPACE
start
  fndef
    even
    args    x
    cond
      comparison
        binop
          name x
          %
          int 2
        ==
        int 0
      true
      false

The next step is a transformer

.. code-block:: python

    from lark import Transformer, v_args
    fn = staticmethod

    @v_args(inline=True)
    class CremildaT(Transformer):
        int = int
        float = float
        name = str
        true = fn(lambda: True)
        false = fn(lambda: False)
        start = fn(lambda *args: ('mod', dict(args)))
        fndef = fn(lambda name, args, body: (name.value, ('lambda', args, body)))
        vdef = fn(lambda name, body: (name.value, body))
        args = fn(lambda *args: [x.value for x in args])
        binop = fn(lambda lhs, op, rhs: (op.value, lhs, rhs))
        atom = fn(lambda x: x.value)
        cond = fn(lambda cond, then, other: ('if', cond, then, other))

        def comparison(self, first, op, *args):
            if len(args) == 1:
                return (op.value, first, args[0])
            raise NotImplementedError


>>> ast = grammar.parse(src)
>>> CremildaT().transform(ast)
('mod', {'even': ('lambda', ['x'], ('if', ('==', ('%', 'x', 2), 0), True, False))})


Interpreter
===========


.. code-block:: python

    from collections import ChainMap
    import operator as op
    
    def eval(expr, ns):
        if isinstance(expr, str):
            return ns[expr]
        elif not isinstance(expr, tuple):
            return expr
    
        head, *args = expr
        if head == 'mod':
            data, = args
            v = None
            for k, v in data.items():
                ns[k] = data[k] = eval(v, ns)
            return data
    
        elif head == 'if':
            cond, then, other = args
            if eval(cond, ns):
                return eval(then, ns)
            else:
                return eval(other, ns)
    
        elif head == 'lambda':
            names, body = args
    
            def fn(*values):
                args = dict(zip(names, values))
                local_ns = ChainMap(args, ns)
                return eval(body, local_ns)
    
            return fn
    
        else:
            fn = ns[head]
            return fn(*(eval(x, ns) for x in args))
    
    ns = {'%': op.mod, '==': op.eq} # ...


>>> mod = eval(CremildaT().transform(ast), ns)
>>> even = mod['even']
>>> even(2)
True


Compiler
========

Building Python code
--------------------

Python has builtin utilities to parse and validate Python code. In the worst case
scenario, one could manually build strings of code and validate them with
the builtin :func:`compile` function. This is cumbersome and brittle.

A better approach would be to manually build syntax trees using the builtin
:mod:`ast` module and dump Python code from the end result. Unfortunately, the
ast module is poorly documented and inconvenient to use. It exists mostly to
expose some internals of the Python interpreter to advanced developers who might
want to understand or interfere with the process of translating a string of
Python source code into actual bytecode that can be executed by the interpreter.

Ox implements its own independent module to represent syntax trees. Ox syntax
trees are ordinary Python objects. Each node has a type, children and
attributes. Nodes can be compared with ``==``, copied and inspected, and they
know how to print themselves as Python source code, including the parentheses
that the precedence rules require.

The ``S`` function creates nodes from S-expressions: a head that selects the node
and a list of arguments. Plain values become literals and ``py.x`` is a name
(more on ``py`` below):

>>> from ox.target.python import S, py, unwrap
>>> add = S('+', py.x, 1)
>>> add
BinOp(Op.ADD, Name('x'), Atom(1))
>>> add.source()
'x + 1'
>>> add == S('+', S('name', 'x'), S('atom', 1))
True
>>> S('*', S('+', py.x, 1), 2).source()
'(x + 1) * 2'

Statements are nodes too. Their arguments are blocks, which are lists of
statements:

>>> inc = S('def', 'inc', ['x'], [S('return', py.x + 1)])
>>> print(inc.source())
def inc(x):
    return x + 1
<BLANKLINE>

The full list of heads and their arguments is in the docstring of ``S``.


Builder objects
---------------

Calling ``S`` for every operator is verbose. The ``py`` object builds expressions
from the Python operators, attribute access and calls. Its results are wrapped
nodes, which can be used as the arguments of ``S`` and of other wrapped nodes.
Use ``unwrap`` to get the node:

>>> py.x + 1
py['x + 1']
>>> unwrap(py.x + 1)
BinOp(Op.ADD, Name('x'), Atom(1))
>>> py.f(py.x, 2 * py.y)
py['f(x, 2 * y)']
>>> py('return', py.x + 1)
py['return x + 1']


Parsing and templates
---------------------

``py[source]`` parses Python source code. The result is an expression, a
statement or, for several statements, a block:

>>> py['x + 1']
py['x + 1']
>>> unwrap(py['x + 1']) == unwrap(py.x + 1)
True
>>> py['y = x + 1']
py['y = x + 1']

A ``$name`` in the source is a placeholder. Use ``parse=True`` to give its value
as a keyword argument, which can be a node, a wrapped node or a plain value:

>>> py('$x = $y + 1', parse=True, x='z', y=py.w)
py['z = w + 1']

Where the code needs a name (after a dot, the name of a function or of a
parameter, an assignment target, an import) a string is a name. Anywhere else
it is a string literal. Missing and unused values raise ``TemplateError`` and
invalid code raises ``SyntaxError`` with its line and column:

>>> py['1 = x']
Traceback (most recent call last):
    ...
SyntaxError: cannot assign to literal

The function ``parse`` does the same, but returns the node without the wrapper.
Use ``parse_expr``, ``parse_stmt`` and ``parse_block`` to require a specific kind
of result. All of them are in ``ox.target.python``.


Nodes as plain data
-------------------

``to_sexpr`` turns a node into plain Python data, the S-expression that creates
it. It accepts nodes, wrapped nodes and builders. (``py.x.to_sexpr`` is
attribute access, so a wrapped node needs the function. A plain node also has
the method ``node.to_sexpr()``.)

>>> from ox.target.python import to_sexpr, from_sexpr
>>> to_sexpr(py['return x + 1'])
('return', ('+', ('name', 'x'), 1))

The format is small:

* A tuple is always an S-expression: ``(head, *args)``, with a str head from
  the table of ``S``. A tuple is never a tuple display, which is
  ``('tuple', 1, 2)``.
* A list is a block of statements or a list of arguments, such as the
  parameters of a function.
* A name in an expression is ``('name', 'x')``. A bare str is a string literal,
  and a plain name only where ``S`` takes a name: attribute, function and
  parameter names, imports.
* Numbers, None, True, False, bytes, complex and ``...`` are themselves.
* Options that ``S`` takes by keyword (``annotation``, ``decorators``,
  ``type_params``, ``guard``, ``level``...) are a dict in the last element, only
  if they differ from the default.

Equal nodes have equal data, and the data has no nodes. The body of a function
is a list:

>>> func = py['''def f(a, b=1):
...     if a > b:
...         return a
...     return b''']
>>> to_sexpr(func)
('def', 'f', ['a', ('arg', 'b', 1)], [('if', ('>', ('name', 'a'), ('name', 'b')), [('return', ('name', 'a'))]), ('return', ('name', 'b'))])

Since it is ordinary data, a short recursive function can rewrite it. This one
folds constant arithmetic:

>>> def fold(data):
...     if isinstance(data, list):
...         return [fold(x) for x in data]
...     if not isinstance(data, tuple):
...         return data
...     head, *args = map(fold, data)
...     if head in ('+', '*') and all(type(a) is int for a in args):
...         return args[0] + args[1] if head == '+' else args[0] * args[1]
...     return (head, *args)
>>> folded = fold(to_sexpr(py['y = x * (2 + 3)']))
>>> folded
('=', ('name', 'y'), ('*', ('name', 'x'), 5))

``from_sexpr`` is the way back. It returns a node:

>>> print(from_sexpr(folded).source())
y = x * 5

The data given to ``from_sexpr`` can also have nodes and wrapped nodes. It
raises ``SexprError`` with the position of the problem:

>>> from_sexpr(('return', py.x + 1, py.y))
Traceback (most recent call last):
    ...
ox.target.python.sexpr_data.SexprError: data: 'return' takes 0 to 1 arguments, got 2
>>> from_sexpr(('if', py.c, [('retrn', 1)]))
Traceback (most recent call last):
    ...
ox.target.python.sexpr_data.SexprError: data[2][0][0]: unknown head 'retrn', did you mean 'return'?


The fluent API
--------------

Nested ``S`` calls get hard to read for programs with many statements. The
module :mod:`ox.target.python.fluent` has a second way to write the same
commands, closer to the layout of Python code. It is a thin layer over ``S``:
each construct creates exactly the node that the equivalent ``S`` call
creates. It is not imported by ``ox.target.python`` because its names (``If``,
``Return``, ...) are also the names of node classes.

Here is the same function in both forms:

.. code-block:: python

    from ox.target.python.fluent import Def, If, Let, Return, While

    n = py.n

    with_s = S('def', 'collatz', ['n'], [
        S('let', steps=0),
        S('while', n != 1, [
            S('if', n % 2 == 0,
                [S('let', 'n', n // 2)],
                [S('let', 'n', 3 * n + 1)]),
            S('let', 'steps', '+=', 1),
        ]),
        S('return', py.steps),
    ])

    with_fluent = Def['collatz']('n')(
        Let(steps=0),
        While(n != 1)(
            If(n % 2 == 0)(
                Let('n', n // 2),
            ).Else(
                Let('n', 3 * n + 1),
            ),
            Let('steps', '+=', 1),
        ),
        Return(py.steps),
    )

>>> unwrap(with_fluent) == with_s
True
>>> print(with_s.source())
def collatz(n):
    steps = 0
    while n != 1:
        if n % 2 == 0:
            n = n // 2
        else:
            n = 3 * n + 1
        steps += 1
    return steps
<BLANKLINE>

Statements that have blocks (``If``, ``For``, ``While``, ``With``, ``Try``,
``Match``, ``Def``, ``Class`` and their async variants) are builder objects.
``If(c)`` waits for its block, which is given by calling it. Then ``.Elif(c)(...)``
and ``.Else(...)`` add the other branches. ``For`` and ``While`` also accept
``.Else``. A builder can be passed to ``S`` and ``py`` wherever they expect a
statement. ``.node()`` returns its node and ``.source()`` its source code.

Builders never change. Each call or method returns a new builder, so a
partial one can be reused:

>>> from ox.target.python.fluent import FluentError
>>> base = If(py.c)(py.f())
>>> print(base.Else(py.g()).source())
if c:
    f()
else:
    g()
<BLANKLINE>
>>> print(base.source())
if c:
    f()
<BLANKLINE>

Misuse is an error, instead of silently making an empty block:

>>> If(py.c).source()
Traceback (most recent call last):
    ...
ox.target.python.fluent.FluentError: If is missing its block, call it with the statements: If(c)(...)
>>> base.Else(py.g()).Elif(py.d)
Traceback (most recent call last):
    ...
ox.target.python.fluent.FluentError: If: .Elif after .Else

Simple statements (``Return``, ``Break``, ``Import``, ``Raise``, ...) are
plain nodes, and ``Let`` assigns names. ``fn("x")[py.x + 1]`` is a lambda
and ``cond(test, a, b)`` is the conditional expression ``a if test else b``.


Compiling Cremilda
------------------

Now we can write the compiler. The parser returned tuples, so each head becomes
a call to ``S``:

>>> mod = CremildaT().transform(ast)
>>> even_ast = mod[1]['even']
>>> even_ast
('lambda', ['x'], ('if', ('==', ('%', 'x', 2), 0), True, False))

.. code-block:: python

    OPERATORS = {'+', '-', '*', '/', '%', '==', '!=', '<', '>', '<=', '>=',
                 'and', 'or'}

    def to_python(expr):
        if isinstance(expr, str):
            return S('name', expr)
        elif not isinstance(expr, tuple):
            return S('atom', expr)

        head, *args = expr

        if head == 'mod':
            data, = args
            return S('let', {k: to_python(v) for k, v in data.items()})

        elif head == 'if':
            return S('ternary', *map(to_python, args))

        elif head == 'lambda':
            names, body = args
            return S('lambda', names, to_python(body))

        elif head in OPERATORS:
            return S(head, *map(to_python, args))

        else:
            return S('call', S('name', head), *map(to_python, args))

>>> to_python(even_ast).source()
'lambda x: True if x % 2 == 0 else False'

The result is Python code. Let us execute it and call the function:

>>> namespace = {}
>>> exec(to_python(mod).source(), namespace)
>>> namespace['even'](3), namespace['even'](4)
(False, True)
