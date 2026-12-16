from pathlib import Path
from lark import Lark, LarkError, Token, UnexpectedInput
from lark.lexer import Lexer
from lark.indenter import Indenter
from collections import deque

OX_PATH = Path(__file__).parent.parent.parent
GRAMMAR_PATH = OX_PATH / "grammars" / "elm.lark"
EXAMPLES_PATH = OX_PATH.parent / "tests" / "examples" / "elm"
VALID_EXAMPLES_PATH = EXAMPLES_PATH / "valid"


class TreeIndenter(Indenter):
    NL_type = "_NL"
    OPEN_PAREN_types = []
    CLOSE_PAREN_types = []
    INDENT_type = "_INDENT"
    DEDENT_type = "_DEDENT"
    tab_len = 4


grammar = Lark(open(GRAMMAR_PATH), parser="lalr", lexer="standard")


def clear_ws(lines: deque[str]):
    while lines and lines[0].isspace():
        lines.popleft()


def pop_section(lines: deque[str]) -> tuple[str, str]:
    clear_ws(lines)
    title = lines.popleft().removeprefix("--|").lstrip()
    section_lines = []
    while lines and not lines[0].startswith("--|"):
        section_lines.append(lines.popleft())
    return title.strip(), "\n".join(section_lines)


lines = deque((VALID_EXAMPLES_PATH / "Examples.elm").read_text().splitlines())
mod_decl = lines.popleft()


def on_error(e: UnexpectedInput):
    from IPython import embed
    from pprint import pprint
    pprint(e.args)
    print(e.get_context(section_src))
    pprint(e.interactive_parser.parser_state.value_stack)
    
    # if e.token.type == "_NL":
    #     return True
    
    # if e.token.type == "$END":
    #     e.interactive_parser.feed_token(Token("_NL", ""))
    #     return True



    # pprint(e.get_context(section_src))
    # # if "_NL" in e.accepts:
    # #     e.interactive_parser.feed_token(Token("_NL", ""))
    # #     e.interactive_parser.feed_token(e.token)
    # #     return True
    embed()
    # # exit()
    # return out


while lines:
    title, section_src = pop_section(lines)
    match title:
        case "stop":
            break
        case "skip":
            continue

    print(title.upper())
    if not section_src.startswith("module"):
        section_src = "\n\n".join([mod_decl, section_src, ""])
    else:
        section_src += "\n"

    try:
        ast = grammar.parse(section_src, on_error=on_error)
        print(ast.pretty())
    except LarkError as e:
        for tk in grammar.lex(section_src):
            print(repr(tk))
        print(section_src)
        ast = grammar.parse_interactive(section_src)
        print(ast.pretty())
        raise

    if not lines:
        src = (EXAMPLES_PATH / "valid" / "Maybe.elm").read_text().lstrip()
        lines.extend(["--| example", src, "--| stop"])

