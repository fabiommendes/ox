from enum import Enum
from keyword import kwlist as PYTHON_KEYWORDS


class Cmd(Enum):
    """
    Loop commands enumeration (either break/continue)
    """

    BREAK = "break"
    CONTINUE = "continue"
    PASS = "pass"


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
