from dataclasses import dataclass
from typing import ClassVar, final

__all__ = ["Just", "Nothing", "Maybe"]


@final
@dataclass(frozen=True, slots=True)
class Just[T]:
    """
    A value that is known, even when that value is None.
    """

    value: T
    is_just: ClassVar[bool] = True


@final
class _Nothing:
    """
    Type of the Nothing singleton: a value that cannot be known.
    """

    __slots__ = ()
    is_just: ClassVar[bool] = False

    def __repr__(self):
        return "Nothing"

    def __bool__(self):
        return False


Nothing = _Nothing()
type Maybe[T] = Just[T] | _Nothing
