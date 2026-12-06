"""Canonical source formatting using the Cardinal lexer and parser."""
if __package__:
    from .cardinal import Parser, _NEWLINE
else:
    from cardinal import Parser, _NEWLINE


class _FormattingParser(Parser):
    def __init__(self, source):
        super().__init__(source)
        self.literal_brackets = set()
        self.unary_minuses = set()
        self.grouping_parens = set()

    def atom(self):
        if self.current.kind == "[":
            self.literal_brackets.add(self.current.start)
        return super().atom()

    def unary(self):
        if self.current.kind == "-":
            self.unary_minuses.add(self.current.start)
        elif self.current.kind == "(":
            self.grouping_parens.add(self.current.start)
        return super().unary()


def format_source(source: str) -> str:
    """Format a syntactically valid program, discarding comments."""
    parser = _FormattingParser(source)
    parser.parse()
    output = []
    line = 1
    depth = 0
    previous = None
    for token in parser.tokens[:-1]:
        if token.line > line:
            output.append("\n" * (token.line - line))
            line = token.line
            previous = None
        if previous is None:
            indent = depth - (token.kind == "}")
            output.append("    " * indent)
        elif not (
            token.kind in (",", ")", "]", ".", ":")
            or previous.kind in ("(", "[", "#", ".")
            or (token.kind == "[" and token.start not in parser.literal_brackets)
            or previous.start in parser.unary_minuses
            or (token.kind == "(" and previous.kind == "IDENT"
                and token.start not in parser.grouping_parens)
        ):
            output.append(" ")
        output.append(token.text)
        line += len(_NEWLINE.findall(token.text))
        if token.kind == "{":
            depth += 1
        elif token.kind == "}":
            depth -= 1
        previous = token

    last_line = parser.tokens[-1].line - source.endswith(("\n", "\r"))
    output.append("\n" * (last_line - line + 1))
    return "".join(output)
