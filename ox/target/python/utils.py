from enum import Enum
from keyword import kwlist as PYTHON_KEYWORDS


class Cmd(Enum):
    """
    Loop commands enumeration (either break/continue)
    """

    BREAK = "break"
    CONTINUE = "continue"
    PASS = "pass"


#: Strings that are a statement when they are alone in the S-expression syntax.
#: A string literal with one of these values is written ('atom', value).
STANDALONE_HEADS = frozenset(
    (*(c.value for c in Cmd), "return", "raise", "yield", "do")
)


class SexprMixin:
    """
    Encoding of the kinds of S-expression data of the Python target. The kinds
    are in ox.target.python.sexpr_data.
    """

    __slots__ = ()

    def _sexpr_encode(self, kind, value):
        from .sexpr_data import encode_kind

        return encode_kind(self, kind, value)


def is_python_name(name: str) -> bool:
    """
    Return True if string represents a valid Python name.
    """
    return name not in PYTHON_KEYWORDS and name.isidentifier()


def check_python_name(name: str) -> str:
    """
    Raise TypeError if name is not a string and ValueError if it is not a valid
    Python name. Return the name if valid.
    """
    if not isinstance(name, str):
        cls_name = type(name).__name__
        raise TypeError(f"name must be a string, got {cls_name}")
    elif name in PYTHON_KEYWORDS or not name.isidentifier():
        raise ValueError(f"not a valid python name: {name!r}")
    return name
