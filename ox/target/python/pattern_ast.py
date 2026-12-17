from ...ast import Tree
from ...ast.wrapper import unwrap
from .expr_ast import ExprNode, Expr, Name, Void, to_expr, to_expr_or_name
from .utils import check_python_name

__all__ = [
    "Pattern",
    "to_pattern",
    "MatchValue",
    "MatchAs",
    "MatchOr",
    "MatchSequence",
    "MatchStar",
    "MatchMapping",
    "MatchClass",
]


class Pattern(ExprNode):
    """
    Base class for the patterns of a case clause of a match statement.

    Patterns share the S-expression heads of expressions, but they are not
    expressions: they only appear in MatchCase nodes and inside other patterns.
    """

    class Meta:
        abstract = True


def to_pattern(x) -> Pattern:
    """
    Convert to a pattern. A string is a capture pattern ("_" is the wildcard),
    a list or tuple is a sequence pattern and any other value or expression is a
    value pattern. Strings are never string literals here: use an Atom.
    """
    x = unwrap(x)
    if isinstance(x, Pattern):
        return x
    if isinstance(x, str):
        return MatchAs(None, x)
    if isinstance(x, (list, tuple)):
        return MatchSequence(x)
    return MatchValue(x)


def _name_or_void(name) -> Expr:
    if isinstance(name, Name):
        name = name.value
    if name is None or name == "_":
        return Void()
    return Name(check_python_name(name))


def _patterns(tag, items) -> Tree:
    return Tree(tag, [to_pattern(p) for p in items])


class MatchValue(Pattern):
    """
    Value pattern: a literal (including None, True and False), a signed or
    complex number, or a dotted name. The expression is printed as is.
    """

    value: Expr

    class Meta:
        sexpr_signature = ("expr",)

    def __init__(self, value, **kwargs):
        super().__init__(to_expr(value), **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"pattern value": cls}

    def tokens(self, ctx):
        yield from self.value.tokens(ctx)


class MatchAs(Pattern):
    """
    Capture, wildcard or "as" pattern.

    The name is Void in the wildcard "_". The pattern is Void in a capture, and
    otherwise it is the pattern bound to the name: <pattern> as <name>.
    """

    pattern: Expr
    name: Expr

    class Meta:
        sexpr_signature = ("pattern?", "name?")

    def _sexpr_args(self):
        args = [self.pattern.to_sexpr()] if self.pattern else []
        if self.name:
            args.append(self.name.value)
        return args

    @classmethod
    def _sexpr_signature_for(cls, head, nargs):
        # A capture is only the name
        return {0: (), 1: ("name",)}.get(nargs, ("pattern", "name")), {}

    def __init__(self, pattern=None, name=None, **kwargs):
        name = _name_or_void(name)
        pattern = Void() if pattern is None else to_pattern(pattern)
        if pattern and not name:
            raise ValueError("an 'as' pattern needs a name")
        super().__init__(pattern, name, **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        def match_as(*args):
            # A single name is a capture
            if len(args) == 1:
                return cls(None, args[0])
            return cls(*args)

        return {"pattern as": match_as}

    def tokens(self, ctx):
        if self.pattern:
            yield from self.pattern.tokens(ctx)
            yield " as "
        if self.name:
            yield from self.name.tokens(ctx)
        elif not self.pattern:
            yield "_"


def _closed_tokens(pattern, ctx):
    """
    Tokens of a pattern that is an operand of an or-pattern.
    """
    wrap = isinstance(pattern, MatchOr) or (
        isinstance(pattern, MatchAs) and bool(pattern.pattern)
    )
    if wrap:
        yield "("
    yield from pattern.tokens(ctx)
    if wrap:
        yield ")"


class MatchOr(Pattern):
    """
    Alternatives: <pattern> | <pattern> | ...
    """

    patterns: Tree

    class Meta:
        sexpr_signature = ("pattern+",)

    @classmethod
    def _sexpr_signature_for(cls, head, nargs):
        return ("pattern", "pattern", "pattern*"), {}

    def __init__(self, patterns, **kwargs):
        patterns = _patterns("patterns", patterns)
        if len(patterns.children) < 2:
            raise ValueError("an or-pattern needs at least two patterns")
        super().__init__(patterns, **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"pattern or": lambda *patterns: cls(patterns)}

    def tokens(self, ctx):
        for i, pattern in enumerate(self.patterns.children):
            if i:
                yield " | "
            yield from _closed_tokens(pattern, ctx)


class MatchSequence(Pattern):
    """
    Sequence pattern: [<pattern>, ...]. It is printed with brackets, which has
    the same meaning as the unbracketed form.
    """

    patterns: Tree

    class Meta:
        sexpr_signature = ("pattern*",)

    def __init__(self, patterns, **kwargs):
        super().__init__(_patterns("patterns", patterns), **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"pattern seq": lambda *patterns: cls(patterns)}

    def tokens(self, ctx):
        yield "["
        for i, pattern in enumerate(self.patterns.children):
            if i:
                yield ", "
            yield from pattern.tokens(ctx)
        yield "]"


class MatchStar(Pattern):
    """
    Star pattern in sequence patterns: *<name>. The name is Void for "*_".
    """

    name: Expr

    class Meta:
        sexpr_signature = ("name?",)

    def __init__(self, name=None, **kwargs):
        super().__init__(_name_or_void(name), **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        return {"pattern star": cls}

    def tokens(self, ctx):
        yield "*"
        if self.name:
            yield from self.name.tokens(ctx)
        else:
            yield "_"


class MatchMapping(Pattern):
    """
    Mapping pattern: {<key>: <pattern>, ..., **<rest>}. Keys are literal or
    dotted name expressions. The rest is Void if absent.
    """

    keys: Tree
    patterns: Tree
    rest: Expr

    class Meta:
        sexpr_signature = ("mapitem*",)
        sexpr_options = {"rest": "name"}

    def _sexpr_args(self):
        pairs = zip(self.keys.children, self.patterns.children)
        return [[key.to_sexpr(), pattern.to_sexpr()] for key, pattern in pairs]

    def __init__(self, keys, patterns, rest=None, **kwargs):
        keys = Tree("keys", [to_expr(k) for k in keys])
        patterns = _patterns("patterns", patterns)
        if len(keys.children) != len(patterns.children):
            raise ValueError("mapping pattern needs one pattern for each key")
        rest = Void() if rest is None else _name_or_void(rest)
        super().__init__(keys, patterns, rest, **kwargs)

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        def mapping(*items, rest=None):
            keys = [k for k, _ in items]
            return cls(keys, [p for _, p in items], rest)

        return {"pattern map": mapping}

    def tokens(self, ctx):
        entries = []
        for key, pattern in zip(self.keys.children, self.patterns.children):
            entries.append([*key.tokens(ctx), ": ", *pattern.tokens(ctx)])
        if self.rest:
            entries.append(["**", *self.rest.tokens(ctx)])
        yield "{"
        for i, entry in enumerate(entries):
            if i:
                yield ", "
            yield from entry
        yield "}"


class MatchClass(Pattern):
    """
    Class pattern: <cls>(<pattern>, ..., <name>=<pattern>, ...). The class is
    a name or a dotted name expression.
    """

    cls: Expr
    patterns: Tree
    kwd_attrs: Tree
    kwd_patterns: Tree

    class Meta:
        sexpr_signature = ("expr", "pattern*")
        # The options are the keyword patterns, with any name
        sexpr_options = {"*": "pattern"}

    def _sexpr_args(self):
        return [self.cls.to_sexpr(), *(p.to_sexpr() for p in self.patterns.children)]

    def _sexpr_options(self):
        names = [attr.value for attr in self.kwd_attrs.children]
        return {k: p.to_sexpr() for k, p in zip(names, self.kwd_patterns.children)}

    def __init__(self, cls, patterns=(), kwd_attrs=(), kwd_patterns=(), **kwargs):
        kwd_attrs = Tree("kwd_attrs", [_name_or_void(a) for a in kwd_attrs])
        kwd_patterns = _patterns("kwd_patterns", kwd_patterns)
        if len(kwd_attrs.children) != len(kwd_patterns.children):
            raise ValueError("class pattern needs one pattern for each keyword")
        if any(not a for a in kwd_attrs.children):
            raise ValueError("invalid keyword name in class pattern")
        super().__init__(
            to_expr_or_name(cls),
            _patterns("patterns", patterns),
            kwd_attrs,
            kwd_patterns,
            **kwargs,
        )

    @classmethod
    def _meta_sexpr_symbol_map(cls) -> dict:
        def class_pattern(cls_, *patterns, **keywords):
            return cls(cls_, patterns, list(keywords), list(keywords.values()))

        return {"pattern class": class_pattern}

    def tokens(self, ctx):
        args = [p.tokens(ctx) for p in self.patterns.children]
        for attr, pattern in zip(self.kwd_attrs.children, self.kwd_patterns.children):
            args.append([*attr.tokens(ctx), "=", *pattern.tokens(ctx)])
        yield from self.cls.tokens(ctx)
        yield "("
        for i, arg in enumerate(args):
            if i:
                yield ", "
            yield from arg
        yield ")"
