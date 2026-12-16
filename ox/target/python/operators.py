import operator as op

from ... import operators as base

# Precedence levels of Python expressions. Higher values bind tighter.
PRECEDENCE_LAMBDA = 0
PRECEDENCE_TERNARY = 1
PRECEDENCE_OR = 2
PRECEDENCE_AND = 3
PRECEDENCE_NOT = 4
PRECEDENCE_COMPARE = 5
PRECEDENCE_BIT_OR = 6
PRECEDENCE_BIT_XOR = 7
PRECEDENCE_BIT_AND = 8
PRECEDENCE_SHIFT = 9
PRECEDENCE_ADD = 10
PRECEDENCE_MUL = 11
PRECEDENCE_UNARY = 12
PRECEDENCE_POW = 13
PRECEDENCE_AWAIT = 14
PRECEDENCE_PRIMARY = 15  # call, subscript, attribute
PRECEDENCE_ATOM = 16


class BinaryOp(base.BinaryOp):
    """
    Binary operator
    """

    # By inverse order of precedence

    # Short-circuit "and" and "or", the "not" prefix, the comparisons and the
    # ternary "if" have their own nodes. See the PRECEDENCE_* constants.

    # Bitwise
    OR = "|"
    XOR = "^"
    AND = "&"
    RSHIFT = ">>"
    LSHIFT = "<<"

    # Arithmetic
    # (Unary ops have a precedence between exponentiation and multiplication)
    ADD = "+"
    SUB = "-"
    MUL = "*"
    TRUEDIV = "/"
    MATMUL = "@"
    MOD = "%"
    FLOORDIV = "//"
    POW = "**"

    @classmethod
    def precedence_mapping(cls):
        return {
            # Bitwise
            cls.OR: PRECEDENCE_BIT_OR,
            cls.XOR: PRECEDENCE_BIT_XOR,
            cls.AND: PRECEDENCE_BIT_AND,
            cls.RSHIFT: PRECEDENCE_SHIFT,
            cls.LSHIFT: PRECEDENCE_SHIFT,
            # Plus ops
            cls.ADD: PRECEDENCE_ADD,
            cls.SUB: PRECEDENCE_ADD,
            # Mul ops
            cls.MUL: PRECEDENCE_MUL,
            cls.TRUEDIV: PRECEDENCE_MUL,
            cls.MATMUL: PRECEDENCE_MUL,
            cls.MOD: PRECEDENCE_MUL,
            cls.FLOORDIV: PRECEDENCE_MUL,
            # Power
            cls.POW: PRECEDENCE_POW,
        }

    @classmethod
    def function_mapping(cls):
        return {
            # Bitwise
            cls.OR: lambda x, y: x | y,
            cls.XOR: op.xor,
            cls.AND: lambda x, y: x & y,
            cls.RSHIFT: op.rshift,
            cls.LSHIFT: op.lshift,
            # Plus ops
            cls.ADD: op.add,
            cls.SUB: op.sub,
            # Mul ops
            cls.MUL: op.mul,
            cls.TRUEDIV: op.truediv,
            cls.MATMUL: op.matmul,
            cls.MOD: op.mod,
            cls.FLOORDIV: op.floordiv,
            # Power
            cls.POW: op.pow,
        }

    @classmethod
    def right_associative_set(cls):
        return {cls.POW}


class ComparisonOp(base.BinaryOp):
    """
    Comparison operators.
    """

    EQ = "=="
    NE = "!="
    GT = ">"
    GE = ">="
    LT = "<"
    LE = "<="
    IS = "is"
    IS_NOT = "is not"
    IN = "in"
    NOT_IN = "not in"

    @property
    def precedence_level(self):
        return PRECEDENCE_COMPARE

    @classmethod
    def function_mapping(cls):
        return {
            cls.EQ: op.eq,
            cls.NE: op.ne,
            cls.GT: op.gt,
            cls.GE: op.ge,
            cls.LT: op.lt,
            cls.LE: op.le,
            cls.IS: op.is_,
            cls.IS_NOT: op.is_not,
            cls.IN: lambda x, y: x in y,
            cls.NOT_IN: lambda x, y: x not in y,
        }


class UnaryOp(base.Op):
    """
    Unary operators.
    """

    NOT_ = "not"
    POS = "+"
    NEG = "-"
    NOT = "~"

    @property
    def precedence_level(self):
        return PRECEDENCE_NOT if self is UnaryOp.NOT_ else PRECEDENCE_UNARY


class Inplace(base.Op):
    """
    Inplace operators.
    """

    IOR = "|="
    IXOR = "^="
    IAND = "&="
    IRSHIFT = ">>="
    ILSHIFT = "<<="
    IADD = "+="
    ISUB = "-="
    IMUL = "*="
    ITRUEDIV = "/="
    IMATMUL = "@="
    IMOD = "%="
    IFLOORDIV = "//="
    IPOW = "**="
