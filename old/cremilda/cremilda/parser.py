from pathlib import Path

from lark import Lark, InlineTransformer

from ox.algorithms import PYTHON_PRECEDENCE_RULES, PYTHON_RIGHT_ASSOCIATIVE, reduce_op_chain
from ox.backend.python import e, fn
from ox.backend import python as py
from ox.types import Symbol, S

dirname = Path(__file__).parent
sexpr = lambda head: staticmethod(lambda *args: S(head, *args))
atom = lambda fn: staticmethod(lambda x: e(fn(x)))


class Name(Symbol):
    regex = r'[a-z][a-z0-9_]*'


class Op(Symbol):
    regex = r'[.=:][-+*\/<>?@&$^~%=:]+|[-+*\/<>?@&$^~%][-+*\/<>?@&$^~%=:]*'


class CremildaSExprT(InlineTransformer):
    # Builtin valus
    int = int
    float = float
    str = str

    # Simple S-expressions
    opchain = sexpr('opchain')
    fundef = lambda _, name, *args: {name.value: S('fundef', name.value, *args)}

    # Complex functions
    name = lambda _, name: Symbol(name.value)
    args = lambda _, *args: [*args]


class CremildaCompiler(InlineTransformer):
    # Builtin values
    int = atom(int)
    float = atom(float)
    str = atom(str)
    name = lambda _, x: py.Name(x.value)
    args = lambda _, *args: list(map(str, args))

    def binop(self, op, lhs, rhs):
        try:
            fname = self.op_map[op]
        except KeyError:
            raise ValueError(f'operator {op} is not defined')
        return e[fname](lhs, rhs)

    def opchain(self, *args):
        return reduce_op_chain(args, self.op_prededence, self.right_ops, self.binop)

    def fundef(self, name, args, body):
        fname = e[name.value]
        return {fname: fn(*args)[body]}

    def module(self, data):
        for k, v in data.items():
            print(k, '=', v.source())
        return data

    def __init__(self):
        self.op_map = {
            '+': '__add',
            '-': '__sub',
            '*': '__mul',
        }
        self.op_prededence = PYTHON_PRECEDENCE_RULES.copy()
        self.right_ops = PYTHON_RIGHT_ASSOCIATIVE.copy()


lark = Lark(open(dirname / 'grammar.lark'), parser='lalr', transformer=CremildaCompiler())

ast = lark.parse('foo(x) = x + 42 - 3;')
