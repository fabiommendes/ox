=====================
Abstract syntax trees
=====================

Ox has its own classes to represent Python syntax trees, in the package
:mod:`ox.target.python`. A node is an ordinary Python object that can be
compared, copied and inspected, and prints itself as source code. There are
three ways to create nodes. All of them produce the same nodes, and they can be
mixed in the same program.

``S``, the S-expression builder
    ``S(head, *args)`` creates the node selected by ``head``. The docstring of
    ``S`` lists every head and the arguments it takes. It is the base of the
    other two.

``py``, the expression wrapper
    ``py.x + 1`` builds expressions from Python operators, attribute access and
    calls.

``ox.target.python.fluent``, the fluent API
    ``If(c)(...).Else(...)``, ``For``, ``Def``, ``Try`` and the other
    statements, written in a layout close to Python code. It has to be imported
    explicitly because its names are also the names of node classes.

The same ``if`` statement in the three forms:

>>> from ox.target.python import S, py, unwrap
>>> from ox.target.python.fluent import If, Return
>>> with_s = S('if', py.x > 0, [S('return', py.x)], [S('return', -py.x)])
>>> with_py = py('if', py.x > 0, [py('return', py.x)], [py('return', -py.x)])
>>> with_fluent = If(py.x > 0)(Return(py.x)).Else(Return(-py.x))
>>> unwrap(with_py) == with_s == unwrap(with_fluent)
True
>>> print(with_s.source())
if x > 0:
    return x
else:
    return -x
<BLANKLINE>

See the :doc:`tutorial` for a longer example.
