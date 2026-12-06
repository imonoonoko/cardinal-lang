"""Run Cardinal fragments interactively by replaying accepted input."""
if __package__:
    from . import cardinal
else:
    import cardinal


class ReplSession:
    def __init__(self, *, witnesses=(), events=(), backing=None, numbered_instances=(),
                 provider=None, modules=None, limits=None):
        self.world = None
        self._fragments = []
        # Dict registries carry S1 bindings; keep them intact instead of
        # flattening them to bare ID tuples (which would drop the bindings).
        self._context = dict(witnesses=witnesses if isinstance(witnesses, dict) else tuple(witnesses),
                             events=events if isinstance(events, dict) else tuple(events),
                             backing=backing, numbered_instances=tuple(numbered_instances),
                             provider=provider, modules=modules, limits=limits)

    def feed(self, source: str) -> cardinal.World:
        if not source.strip():
            if self.world is None:
                self.world = cardinal.run("", **self._context)
            return self.world

        world = cardinal.run("\n".join([*self._fragments, source]), **self._context)
        self._fragments.append(source)
        self.world = world
        return world


def split_statements(source: str) -> list[str]:
    """Return the original text of each top-level statement."""
    return [source[stmt.start:stmt.end] for stmt in cardinal.Parser(source).parse()]


def main():
    session = ReplSession()
    pending = ""
    incomplete = None
    while True:
        try:
            line = input("... " if pending else ">>> ")
        except EOFError:
            if incomplete is not None:
                print(incomplete)
            return
        if line.strip() == ":quit":
            return
        pending += line + "\n"
        parser = None
        try:
            parser = cardinal.Parser(pending)
            parser.parse()
        except cardinal.ProgramError as exc:
            if parser is None:
                # The lexer stops at an open string, which may span lines.
                incomplete = exc
                continue
            balance = sum(token.kind == "{" for token in parser.tokens)
            balance -= sum(token.kind == "}" for token in parser.tokens)
            if parser.current.kind == "EOF" and (
                exc.start == parser.current.start or (balance > 0 and ": unterminated " in str(exc))
            ):
                incomplete = exc
                continue
            print(exc)
        except Exception as exc:
            print(exc)
        else:
            try:
                session.feed(pending)
            except Exception as exc:
                print(exc)
        pending = ""
        incomplete = None


if __name__ == "__main__":
    main()
