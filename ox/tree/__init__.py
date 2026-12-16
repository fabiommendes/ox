"""
Generic tree types: nodes, leaves, S-expressions and tree transformers.

A heavily modified version of the anytree (https://github.com/c0fec0de/anytree)
package by c0fec0de, adapted from the ``sidekick.tree`` module.

anytree is distributed under the Apache License 2.0, see LICENSE-anytree.
"""

from .base import NodeOrLeaf
from .children import Children
from .nodes import Leaf, Node, TreeError
from .sexpr import SExpr, SExprBase
from .transform import Transform, TransformArgs

__all__ = [
    "Children",
    "Leaf",
    "Node",
    "NodeOrLeaf",
    "SExpr",
    "SExprBase",
    "Transform",
    "TransformArgs",
    "TreeError",
]
