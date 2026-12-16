from ..tree import SExpr, Node as NodeBase, Leaf as LeafBase, NodeOrLeaf
from .ast_meta import ASTMeta
from .ast_meta_mixin import HasMetaMixin
from .children import ChildrenBase
from .maybe import Maybe, Nothing
from .meta_attr import Meta
from .print_context import PrintContext
from .token import Token
from .utils import wrap_tokens, from_template

#: Marks a slot of an S-expression that has no value.
_ABSENT = object()


def split_kind(item: str) -> tuple[str, str]:
    """
    Split an item of a signature into its kind and its suffix: "" (required),
    "?" (optional), "*" (zero or more) or "+" (one or more).

    >>> split_kind("expr?")
    ('expr', '?')
    >>> split_kind("[handler]")
    ('[handler]', '')
    """
    if item[-1] in "?*+":
        return item[:-1], item[-1]
    return item, ""


class Tree(SExpr):
    """
    Generic AST type not directly associated with a standalone syntactic
    construct. Leaf nodes are tokens.

    Tree nodes can be used as generic SExpr types or as parts of specialized
    ASTs that do not need to specify any custom behavior.
    """

    __slots__ = ()
    _meta: Meta
    _leaf_class = Token

    def static_value(self) -> Maybe:
        """
        A tree is a list of nodes, which has no static value.
        """
        return Nothing

    def simplify(self):
        """
        Return a copy of the tree with all children simplified.
        """
        new = type(self)(self.tag, [child.simplify() for child in self.children])
        new.attrs = dict(self._attrs)
        return new


class AST(HasMetaMixin, NodeOrLeaf, metaclass=ASTMeta):
    """
    Base class for Node and Leaf syntax tree classes.
    """

    __slots__ = ()
    __annotations__ = {}

    # Attributes
    precedence_level: int = 0

    # Queries
    is_stmt: bool = False
    is_expr: bool = False
    has_static_value: bool = False

    class Meta:
        abstract = True
        root = True
        print_context_class = PrintContext

        #: Arguments of the S-expression of the node, in the order of
        #: ``sexpr_fields``. Each item is a kind with an optional suffix, see
        #: split_kind(). It is None in classes without an S-expression.
        sexpr_signature = None

        #: Attributes of the node (of the S-expression, if it differs from the
        #: class fields) that fill the signature, in order. By default, the
        #: children fields followed by the attribute fields.
        sexpr_fields = None

        #: Arguments that S takes by keyword: a dict from name to kind. The
        #: name is the field of the node.
        sexpr_options = {}

    def __init__(self, *args, **kwargs):
        self._init(*args, **kwargs)

    def _init(self, *args, **kwargs):
        msg = "the init method should been created dynamically by metaclass constructor"
        raise RuntimeError(msg)

    #
    # API methods
    #
    def static_value(self) -> Maybe:
        """
        Return the statically defined expression value.

        It returns a Maybe type:
            Nothing -> value cannot be known statically
            Just(value) -> value is known, even if the value is None
        """
        return Nothing

    def source(self, context=None):
        """
        Return source code representation for node.
        """
        if context is None:
            context = self.print_context()
        return "".join(self.tokens(context))

    def child_tokens(self, child, role, context):
        """
        Yield tokens for the given element as a child in the given role.
        """
        wrap = self.wrap_child_tokens(child, role)
        if wrap:
            yield from wrap_tokens(child.tokens(context), wrap)
        else:
            yield from child.tokens(context)

    def wrap_child_tokens(self, child, role):
        """
        Return a pair of parenthesis or other enclosing brackets.

        Must return True, False or a pair of enclosing tokens.
        """
        return False

    def tokens(self, ctx: PrintContext):
        """
        Return an iterator over tokens for the output source code.

        Tokens can be joined together to construct the source code
        representation of element.

        Subclasses should override tokens_for_context instead of this method.
        """
        if self._meta.command:
            data = {
                f: self.child_tokens(getattr(self, f), f, ctx)
                for f in self._meta.children_fields
            }
            yield ctx.start_line()
            yield from from_template(self._meta.command, data)
        else:
            raise NotImplementedError("tokens() method must be implemented in subclass")

    def print_context(self, **kwargs):
        """
        Starts a new print context.
        """
        return self._meta.print_context_class(**kwargs)

    def simplify(self):
        """
        Recursively simplify expression, when possible.
        """
        return self.copy()

    def from_static_children(self, *children):
        """
        Create new AST node from statically known values for children.
        """
        raise TypeError("cannot be created from static children values.")

    #
    # Plain data
    #
    def to_sexpr(self):
        """
        Return the node as plain data: the S-expression that creates it.

        The result is a tuple ``(head, *args)`` with a str head. Arguments are
        built-in values, tuples (S-expressions) and lists. A dict as the last
        element has the options that differ from their defaults. The data
        has no nodes.

        The structure follows ``Meta.sexpr_signature``, ``Meta.sexpr_fields``
        and ``Meta.sexpr_options``. Subclasses with a structure that the
        signature cannot describe override _sexpr_head(), _sexpr_args() or
        _sexpr_options().
        """
        args = self._sexpr_args()
        options = self._sexpr_options()
        if options:
            args.append(options)
        return (self._sexpr_head(), *args)

    @classmethod
    def _sexpr_signature_for(cls, head: str, nargs: int) -> tuple[tuple, dict]:
        """
        Signature and options accepted by an S-expression with the given head
        and number of positional arguments. By default, the ones of the class,
        which are also the ones that to_sexpr() writes. Override it for heads that
        accept more forms than the canonical one.
        """
        return cls._meta.sexpr_signature, cls._meta.sexpr_options

    def _sexpr_head(self) -> str:
        """
        Head of the S-expression. By default, the only head of the class.
        """
        heads = self._meta.sexpr_heads
        if len(heads) != 1:
            name = type(self).__name__
            raise NotImplementedError(f"{name} has {len(heads)} S-expr heads")
        return heads[0]

    def _sexpr_args(self) -> list:
        """
        Positional arguments of the S-expression, from the signature.

        A node without fields has all children as a single sequence. A slot
        marked optional is omitted if it is empty and it is last. An empty
        slot between others is a "void" expression or an empty list.
        """
        meta = self._meta
        signature = meta.sexpr_signature
        if signature is None:
            raise NotImplementedError(f"{type(self).__name__} has no S-expression")
        fields = meta.sexpr_fields
        if fields is None:
            fields = (*meta.children_fields, *meta.attr_fields)
        if fields:
            values = [getattr(self, field) for field in fields]
        else:
            values = [list(self._children)]

        args = []
        for item, value in zip(signature, values):
            kind, suffix = split_kind(item)
            if suffix in ("*", "+"):
                items = getattr(value, "children", value)
                args.extend(self._sexpr_encode(kind, x) for x in items)
                continue
            data = self._sexpr_encode(kind, value)
            if suffix == "?" and _is_empty_slot(kind, value, data):
                data = _ABSENT, kind
            args.append(data)

        while args and isinstance(args[-1], tuple) and args[-1][:1] == (_ABSENT,):
            args.pop()
        for i, data in enumerate(args):
            if isinstance(data, tuple) and data[:1] == (_ABSENT,):
                args[i] = _empty_data(data[1])
        return args

    def _sexpr_options(self) -> dict:
        """
        Options of the S-expression: those that differ from their defaults.
        """
        options = {}
        for name, kind in self._meta.sexpr_options.items():
            value = getattr(self, name)
            data = self._sexpr_encode(kind, value)
            if not _is_empty_slot(kind, value, data):
                options[name] = data
        return options

    def _sexpr_encode(self, kind: str, value):
        """
        Plain data for a value of the given kind. The kinds are defined by each
        target, this method knows only nodes and lists of them.
        """
        if kind.startswith("["):
            items = getattr(value, "children", value)
            return [self._sexpr_encode(kind[1:-1], x) for x in items]
        if isinstance(value, NodeOrLeaf):
            return value.to_sexpr()
        return value


class Node(AST, NodeBase):
    """
    Base class for structured AST types.

    Subclasses of this class have always a fixed number of children that are
    also exposed as attributes.
    """

    __slots__ = ()
    __annotations__ = {}
    _leaf_class = Token
    _children_class = ChildrenBase
    children = property(lambda self: self._children)

    class Meta:
        abstract = True

    def _simplify_or_copy(self, recur):
        """Common implementation for both methods"""

        meta = self._meta
        new = object.__new__(type(self))
        new._parent = None
        new._attrs = self._attrs.copy()
        new._children = new._children_class(new)
        if meta.has_tag_field:
            new._tag = self._tag
        for attr in meta.children_fields:
            setattr(new, attr, recur(getattr(self, attr)))
        for child in new._children:
            child._parent = new
        return new

    def copy(self):
        return self._simplify_or_copy(lambda x: x.copy())

    def simplify(self):
        args = []
        for child in self.children:
            value = child.static_value()
            if value.is_just:
                args.append(value.value)
            else:
                break
        else:
            return self.from_static_children(*args)
        return self._simplify_or_copy(lambda x: x.simplify())


class Leaf(AST, LeafBase):
    """
    Base class for all Leaf nodes.
    """

    __slots__ = ()
    __annotations__ = {}

    class Meta:
        abstract = True


def _is_empty_slot(kind: str, value, data) -> bool:
    """
    True if the value of an optional slot is absent: an empty node (Void), None,
    an empty list or a false attribute such as 0.
    """
    if kind.startswith("[") or kind == "block":
        return data == []
    return not value


def _empty_data(kind: str):
    """
    Data that fills an absent slot in the middle of the arguments.
    """
    if kind.startswith("[") or kind == "block":
        return []
    if kind == "expr":
        return ("void",)
    raise NotImplementedError(f"cannot encode an absent {kind!r} before other items")
