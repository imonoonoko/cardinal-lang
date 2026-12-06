"""Cardinal v0. Each run starts a fresh world and returns it on acceptance."""
import json
import operator
import re
from collections import ChainMap, Counter
from contextlib import contextmanager
from copy import copy, deepcopy
from dataclasses import dataclass, field, replace

ID = r"[A-Za-z_](?:[A-Za-z0-9_]|-[A-Za-z_])*"
_ECONOMY = ("recipe", "worth", "source")
_LAWS = (*_ECONOMY, "gate")
_DECLARATIONS = ("world", "actor", "rule", "proc", *_LAWS)
_MODULE_DIRECTIVES = ("module", "import")
INTERNAL_EVENT = re.compile(r"line[0-9]+")


def format_diagnostic(exc, source=None):
    if exc.line is None or exc.column is None:
        return str(exc)
    line, column = exc.line, exc.column
    end_line = exc.end_line if exc.end_line is not None else line
    end_column = exc.end_column if exc.end_column is not None else column + 1
    excerpt = exc.excerpt
    if excerpt is None:
        excerpt = _source_line(source, line) if source is not None else ""
    width = end_column - column if line == end_line else len(excerpt) - column + 1
    caret = " " * (column - 1) + "^" * max(1, width)
    return (f"line {line}, column {column} (span {line}:{column}-{end_line}:{end_column}): "
            f"{exc}\n{excerpt}\n{caret}")


class ProgramError(ValueError):
    def __init__(self, message, *, line=None, column=None, end_line=None, end_column=None,
                 start=None, end=None, excerpt=None):
        super().__init__(message)
        self.line, self.column = line, column
        self.end_line, self.end_column = end_line, end_column
        self.start, self.end = start, end
        self.excerpt = excerpt

    diagnostic = format_diagnostic


class TypeError(ProgramError):
    """Static error in a Cardinal program."""


class LimitError(ProgramError):
    """A world exceeded its execution budget."""


LANGUAGE_VERSION = (7, 0)
_SCALARS = ("int", "bool", "str")


def language_version():
    return ".".join(map(str, LANGUAGE_VERSION))


DEFAULT_LIMITS = {"steps": 100000, "author": 1000, "evidence": 100000}


def _validate_limit(key, value):
    if key not in DEFAULT_LIMITS:
        raise TypeError(f"invalid-limit: unknown counter {key}")
    if type(value) is not int or value <= 0:
        raise TypeError(f"invalid-limit: {key} requires a positive integer")


def _charge(world, limits, counter, amount=1):
    world.usage[counter] += amount
    if world.usage[counter] > limits[counter]:
        raise LimitError(f"limit-exceeded: {counter} exceeded {limits[counter]}")


class GenerationError(Exception):
    """A generation provider failed to produce output."""


class GenerationProvider:
    name = "abstract"

    def narrate(self, seed):
        raise NotImplementedError

    def invent(self, seed, actor):
        raise NotImplementedError


class MockProvider(GenerationProvider):
    name = "mock"

    def narrate(self, seed):
        return seed

    def invent(self, seed, actor):
        return seed


@dataclass(frozen=True)
class VerifyError:
    code: str
    proposal: str
    detail: str

    line: int | None = field(default=None, compare=False)
    column: int | None = field(default=None, compare=False)
    end_line: int | None = field(default=None, compare=False)
    end_column: int | None = field(default=None, compare=False)
    start: int | None = field(default=None, compare=False)
    end: int | None = field(default=None, compare=False)
    excerpt: str | None = field(default=None, compare=False)

    diagnostic = format_diagnostic

    def __str__(self):
        return f"{self.code} {self.detail}"


@dataclass
class Proposal:
    expression: str
    actor: str
    line: int
    status: str = "proposed"
    evidence: tuple = ()
    reasons: list = field(default_factory=list)
    value: int | bool | str | list[int] | list[bool] | list[str] | None = None
    origin: str = "propose"
    generated: bool = False
    provider: str | None = None


@dataclass
class Patch:
    id: str
    layer: str
    actor: str
    origin: str
    body: tuple
    status: str = "proposed"
    reasons: list = field(default_factory=list)

    evidence: tuple = ()
    evidence_ids: tuple = ()


@dataclass
class World:
    inventory: Counter = field(default_factory=Counter)  # (holder, material)
    proposals: dict = field(default_factory=dict)
    facts: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)
    log: list = field(default_factory=list)
    patches: dict = field(default_factory=dict)
    patch_log: list = field(default_factory=list)
    snapshots: dict = field(default_factory=dict)
    fact_provenance: dict = field(default_factory=dict)
    resource_provenance: dict = field(default_factory=dict)
    rng_state: dict = field(default_factory=dict)
    rng_log: list = field(default_factory=list)
    sources: dict = field(default_factory=dict)
    recipes: dict = field(default_factory=dict)
    gate: int | None = None
    worth: dict = field(default_factory=dict)
    usage: dict = field(default_factory=lambda: dict.fromkeys(DEFAULT_LIMITS, 0))
    tick_count: int = 0




def resources(source):
    result = Counter()
    for item in source.split(","):
        match = re.fullmatch(rf"({ID})(?:\s+x([1-9][0-9]*))?", item.strip())
        if not match:
            raise ProgramError(f"invalid resource: {item}")
        name, count = match.groups()
        result[name] += int(count or 1)
    return result


def proofs(source):
    for item in source.split(","):
        match = re.fullmatch(rf"(backing|material|witness|log_ref)\((#?{ID})\)", item.strip())
        if not match:
            raise ProgramError(f"invalid proof: {item}")
        kind, name = match.groups()
        if name.startswith("#") != (kind == "log_ref"):
            raise ProgramError(f"invalid event reference: {item}")
        yield kind, name.lstrip("#")


def _normalize_binding(binding):
    """A registry binding is None (unbound) or a dict with a required
    ``about`` tuple of target IDs and an optional ``expression`` string."""
    if not isinstance(binding, dict):
        return None
    about = binding.get("about")
    if about is None:
        return {"about": (), "expression": binding.get("expression")}
    if isinstance(about, str):
        about = (about,)
    return {"about": tuple(about), "expression": binding.get("expression")}


def _normalize_registry(registry):
    """Plain collections register IDs as unbound; a dict maps each ID to
    its binding (see SPEC section 4.23)."""
    result = {}
    if registry is None:
        return result
    if isinstance(registry, dict):
        for key, binding in registry.items():
            result[key] = _normalize_binding(binding)
    else:
        for key in registry:
            result[key] = None
    return result


def _normalize_backing(backing):
    """backing maps a target name to (source ID, binding). A plain string
    value is an unbound registration; a dict value carries ``source`` plus
    the binding fields (``about`` / ``expression``)."""
    result = {}
    if not backing:
        return result
    for name, value in backing.items():
        if isinstance(value, dict):
            result[name] = (value.get("source", name), _normalize_binding(value))
        else:
            result[name] = (value, None)
    return result


def _binding_error(pid, name, binding, target_expression):
    if binding is None or not binding["about"]:
        return VerifyError("unbound-evidence:", pid, f"{name} (no-binding)")
    if pid not in binding["about"]:
        return VerifyError("unbound-evidence:", pid, f"{name} (wrong-subject)")
    expression = binding["expression"]
    if expression is not None and expression != target_expression:
        return VerifyError("unbound-evidence:", pid, f"{name} (expression-mismatch)")
    return None


def verify(pid, actor, evidence, threshold, world, witnesses, events, backing, *,
           limits=DEFAULT_LIMITS, target_expression=None):
    if not hasattr(evidence, "__len__"):
        evidence = tuple(evidence)
    _charge(world, limits, "evidence", len(evidence))
    seen = set()
    for kind, name in evidence:
        if kind == "material":
            # material is the proposer's own inventory by definition (F7);
            # it is exempt from binding and self-evidence checks (SPEC section 4.23).
            if world.inventory[actor, name] <= 0:
                return VerifyError("missing-evidence:", pid, name), ()
            resolved = name
        elif kind == "backing":
            if name not in backing:
                return VerifyError("missing-evidence:", pid, name), ()
            resolved, binding = backing[name]
            if resolved == actor:
                return VerifyError("self-evidence:", pid, resolved), ()
            error = _binding_error(pid, name, binding, target_expression)
            if error:
                return error, ()
        elif kind == "witness":
            if name not in witnesses:
                return VerifyError("missing-evidence:", pid, name), ()
            if name == actor:
                return VerifyError("self-evidence:", pid, name), ()
            error = _binding_error(pid, name, witnesses[name], target_expression)
            if error:
                return error, ()
            resolved = name
        else:
            if name not in events or INTERNAL_EVENT.fullmatch(name):
                return VerifyError("missing-evidence:", pid, name), ()
            error = _binding_error(pid, name, events[name], target_expression)
            if error:
                return error, ()
            resolved = name
        if resolved in seen:
            return VerifyError("duplicate-evidence:", pid, resolved), ()
        seen.add(resolved)
    if len(seen) < threshold:
        detail = f"count={len(seen)} < threshold={threshold}"
        return VerifyError("below-threshold:", pid, detail), ()
    return None, tuple(sorted(seen))


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    line: int
    start: int
    end: int
    column: int
    end_column: int


_LEX = re.compile(
    rf'(?P<skip>\s+|//[^\r\n]*)|(?P<IDENT>{ID})|(?P<NUM>[0-9]+)|'
    r'(?P<STRING>"(?:[^"\\]|\\[\s\S])*")|>=|<=|==|!=|[{}()\[\],#+*/%<>-]|.',
)
_NEWLINE = re.compile(r"\r\n?|\n")


def _source_line(source, line):
    return _NEWLINE.split(source)[line - 1]


def _line_column(source, offset):
    lines = _NEWLINE.split(source[:offset])
    return len(lines), len(lines[-1]) + 1


def _position(source, item, end=None):
    end = item.end if end is None else end
    end_line, end_column = _line_column(source, end)
    return dict(line=item.line, column=item.column, end_line=end_line, end_column=end_column,
                start=item.start, end=end, excerpt=_source_line(source, item.line))


def _tokens(source):
    line, line_start = 1, 0
    for match in _LEX.finditer(source):
        text = match[0]
        kind = match.lastgroup or text
        start_line, column = line, match.start() - line_start + 1
        for newline in _NEWLINE.finditer(text):
            line += 1
            line_start = match.start() + newline.end()
        if kind != "skip":
            token = Token(kind, text, start_line, match.start(), match.end(), column,
                          match.end() - line_start + 1)
            if kind == '"':
                raise ProgramError(f"line {line}: unterminated string", **_position(source, token))
            yield token
    column = len(source) - line_start + 1
    yield Token("EOF", "", line, len(source), len(source), column, column)


@dataclass(frozen=True)
class Statement:
    line: int
    raw: str
    kind: str
    args: tuple
    column: int = 1
    start: int = 0
    end: int = 0
    exported: bool = False


class Parser:
    def __init__(self, source):
        self.source = source
        self.tokens = list(_tokens(source))
        self.index = 0

    @property
    def current(self):
        return self.tokens[self.index]

    def take(self, kind, text=None):
        token = self.current
        if token.kind != kind or (text is not None and token.text != text):
            raise ProgramError(f"line {token.line}: expected {text or kind}", **_position(self.source, token))
        self.index += 1
        return token.text

    def word(self, text=None):
        return self.take("IDENT", text)

    def raw(self, first):
        return self.source[first.start:self.tokens[self.index - 1].end]

    def parse(self):
        statements = []
        while self.current.kind != "EOF":
            statements.append(self.statement(False))
        return statements

    def block(self, first, in_amend):
        body = []
        while self.current.kind != "}":
            if self.current.kind == "EOF":
                raise ProgramError(f"line {first.line}: unterminated {first.text}", **_position(self.source, first))
            body.append(self.statement(in_amend))
        self.take("}")
        return tuple(body)

    def count(self, required=False):
        token = self.current
        if required and token.text == "x":
            self.word("x")
            digits = self.take("NUM")
        elif re.fullmatch(r"x[0-9]+", token.text):
            digits = self.word()[1:]
        elif required:
            raise ProgramError(f"line {token.line}: expected count", **_position(self.source, token))
        else:
            return 1
        if digits.startswith("0"):
            raise ProgramError(f"line {token.line}: invalid count: {digits}", **_position(self.source, token))
        return int(digits)

    def resource_list(self):
        result = Counter()
        while True:
            name = self.word()
            result[name] += self.count()
            if self.current.kind != ",":
                return result
            self.take(",")

    def proof_list(self):
        result = []
        while True:
            token = self.current
            kind = self.word()
            if kind not in ("backing", "material", "witness", "log_ref"):
                raise ProgramError(f"line {token.line}: invalid proof: {kind}", **_position(self.source, token))
            self.take("(")
            if kind == "log_ref":
                self.take("#")
            result.append((kind, self.word()))
            self.take(")")
            if self.current.kind != ",":
                return tuple(result)
            self.take(",")

    def binary(self, operand, operators, *, single=False):
        left = operand()
        while self.current.text in operators:
            op = self.current
            self.index += 1
            left = ("bin", op.line, op.text, left, operand())
            if single:
                break
        return left

    def expr(self):
        return self.binary(self.and_expr, ("or",))

    def and_expr(self):
        return self.binary(self.not_expr, ("and",))

    def not_expr(self):
        token = self.current
        if token.text == "not":
            self.word("not")
            return ("un", token.line, "not", self.not_expr())
        return self.binary(self.additive, ("==", "!=", "<", "<=", ">", ">="), single=True)

    def additive(self):
        return self.binary(self.multiplicative, ("+", "-"))

    def multiplicative(self):
        return self.binary(self.unary, ("*", "/", "%"))

    def unary(self):
        token = self.current
        line = token.line
        if token.kind == "-":
            self.take("-")
            return ("un", line, "-", self.unary())
        node = self.atom()
        while self.current.kind == "[":
            line = self.current.line
            self.take("[")
            node = ("index", line, node, self.expr())
            self.take("]")
        return node

    def atom(self):
        token = self.current
        line = token.line
        if token.kind == "[":
            self.take("[")
            items = []
            if self.current.kind != "]":
                items.append(self.expr())
                while self.current.kind == ",":
                    self.take(",")
                    items.append(self.expr())
            self.take("]")
            return ("list", line, tuple(items))
        if token.kind == "(":
            self.take("(")
            node = self.expr()
            self.take(")")
            return node
        if token.kind == "NUM":
            return ("int", line, int(self.take("NUM")))
        if token.kind == "STRING":
            return ("str", line, _decode(self.take("STRING")))
        name = self.word()
        if name in ("origin", "status") and self.current.text == "of":
            self.word("of")
            return (name, line, self.word())
        if self.current.kind == "(":
            self.take("(")
            legacy_string = self.current.kind == "STRING" and self.tokens[self.index + 1].kind == ")"
            if name == "rng" or (name == "len" and not legacy_string):
                node = (name, line, self.expr())
            elif name == "count" and self.current.kind == "IDENT":
                holder = self.word()
                self.take(",")
                node = ("count", line, holder, self.word())
            else:
                node = ("call", line, name, _decode(self.take("STRING")))
            self.take(")")
            return node
        if name in ("true", "false"):
            return ("bool", line, name == "true")
        return ("rule", line, name)

    def statement(self, in_amend):
        first = self.current
        kind = first.text
        self.index += 1
        if kind == "export":
            if self.current.text not in _DECLARATIONS:
                raise ProgramError(f"line {first.line}: export requires a declaration",
                                   **_position(self.source, first))
            declaration = self.statement(in_amend)
            return replace(declaration, line=first.line, raw=self.raw(first),
                           column=first.column, start=first.start, exported=True)
        if kind == "version":
            components = self.tokens[self.index:self.index + 3]
            if [token.kind for token in components] != ["NUM", ".", "NUM"]:
                raise TypeError("invalid-version: expected major.minor", **_position(self.source, first))
            self.index += 3
            if self.current.kind not in ("IDENT", "}", "EOF") or self.current.text in ("and", "or"):
                raise TypeError("invalid-version: expected major.minor", **_position(self.source, first))
            args = tuple(token.text.lstrip("0") or "0" for token in components[::2])
        elif kind == "limits":
            self.take("{")
            items = []
            if self.current.kind != "}":
                while True:
                    key = self.word()
                    self.take(":")
                    start = self.index
                    expr = self.expr()
                    literal = expr[2] if expr[0] == "int" and self.index == start + 1 else None
                    items.append((key, literal))
                    if self.current.kind != ",":
                        break
                    self.take(",")
            self.take("}")
            args = (tuple(items),)
        elif kind == "import":
            name = self.word()
            selected = None
            if self.current.kind == "(":
                self.take("(")
                names = [self.word()]
                while self.current.kind == ",":
                    self.take(",")
                    names.append(self.word())
                self.take(")")
                selected = tuple(names)
            args = (name, selected)
        elif kind in ("world", "actor", "enact", "module"):
            args = (self.word(),)
        elif kind in ("proc", "call"):
            name = self.word()
            self.take("(")
            items = []
            if self.current.kind != ")":
                while True:
                    if kind == "call":
                        items.append(self.expr())
                    else:
                        param = self.word()
                        self.take(":")
                        token = self.current
                        is_list = token.text == "list"
                        if is_list:
                            self.word("list")
                            self.take("[")
                            token = self.current
                        if token.text not in _SCALARS:
                            raise ProgramError(f"line {token.line}: invalid parameter type: {token.text}", **_position(self.source, token))
                        annotation = self.word()
                        if is_list:
                            self.take("]")
                            annotation = f"list[{annotation}]"
                        items.append((param, annotation))
                    if self.current.kind != ",":
                        break
                    self.take(",")
            self.take(")")
            args = (name, tuple(items))
            if kind == "proc":
                author = self.current.text == "author"
                if author:
                    self.word("author")
                self.take("{")
                args += (author, self.block(first, in_amend))
        elif kind == "let":
            name = self.word()
            self.take("=")
            args = (name, self.expr())
        elif kind == "opposes":
            left = self.expr()
            self.take(",")
            args = (left, self.expr())
        elif kind == "rule":
            args = (self.word(), self.take("STRING"))
        elif kind == "view":
            holder, material = self.word(), self.word()
            self.word("as")
            name = self.word()
            self.word("in")
            self.take("{")
            args = (holder, material, name, self.block(first, in_amend))
        elif kind in ("on", "emit"):
            name = self.word()
            if INTERNAL_EVENT.fullmatch(name):
                raise TypeError(f"reserved-event: {name}", **_position(self.source, first))
            args = (name,)
            if kind == "on":
                self.take("{")
                args += (self.block(first, in_amend),)
        elif kind == "repeat" or kind == "tick" and self.current.kind != "{":
            count = self.expr()
            opening = self.current
            self.take("{")
            body = self.block(first, in_amend)
            if kind == "tick":
                end = self.tokens[self.index - 1].end
                body = (Statement(first.line, "tick " + self.source[opening.start:end],
                                  "tick", (body,), first.column, first.start, end),)
            kind, args = "repeat", (count, body)
        elif kind in ("setup", "author", "tick"):
            self.take("{")
            args = (self.block(first, in_amend),)
        elif kind == "if":
            condition = self.expr()
            self.take("{")
            then_body = self.block(first, in_amend)
            else_body = ()
            if self.current.text == "else":
                self.word("else")
                if self.current.text == "if":
                    else_body = (self.statement(in_amend),)
                else:
                    self.take("{")
                    else_body = self.block(first, in_amend)
            args = (condition, then_body, else_body)
        elif kind == "hold":
            args = (self.word(), self.word(), self.count(required=True))
        elif kind in ("propose", "invent"):
            expression = self.expr()
            self.word("by")
            actor = self.word()
            self.word("as")
            args = (expression, actor, self.word())
        elif kind in ("promote", "revive", "retract"):
            pid = self.word()
            self.word("when")
            self.word("evidence")
            minimum = None
            if self.current.kind == ">=":
                self.take(">=")
                minimum = self.expr()
            self.word("with")
            args = (pid, minimum, self.proof_list())
        elif kind == "quarantine":
            pid = self.word()
            self.word("because")
            args = (pid, self.take("STRING"))
        elif kind == "recipe":
            name = self.word()
            self.word("consumes")
            costs = self.resource_list()
            self.word("produces")
            args = (name, {"consumes": dict(costs), "produces": dict(self.resource_list())})
        elif kind in ("worth", "source", "gate"):
            name = self.word("threshold") if kind == "gate" else self.word()
            if kind == "worth":
                self.take("=")
            elif kind == "source":
                self.word("budget")
            token = self.current
            if token.kind != "NUM" or int(token.text) <= 0:
                raise TypeError(f"invalid-{kind}: expected positive integer", **_position(self.source, token))
            args = (name, int(self.take("NUM")))
            if self.current.kind not in ("IDENT", "EOF", "}") or self.current.text in ("and", "or"):
                raise TypeError(f"invalid-{kind}: expected positive integer", **_position(self.source, token))
        elif kind == "forge":
            name = self.word()
            if name == "consumes" and self.current.text != "by":
                raise TypeError("inline-forge: forge requires a declared recipe", **_position(self.source, first))
            self.word("by")
            args = (name, self.word())
        elif kind in ("transfer", "discard", "draw"):
            material, count = self.word(), self.count()
            if kind == "draw":
                self.word("from")
                self.word("source")
            self.word("from" if kind == "transfer" else "by")
            args = (material, count, self.word())
            if kind == "transfer":
                self.word("to")
                args += (self.word(),)
        elif kind in ("log", "narrate"):
            args = (self.take("STRING"),)
        elif kind == "amend":
            if in_amend:
                raise ProgramError(f"line {first.line}: nested amend", **_position(self.source, first))
            pid = self.word()
            self.word("layer")
            layer_token = self.current
            layer = self.word()
            self.word("by")
            actor = self.word()
            self.word("origin")
            origin_token = self.current
            origin = self.word()
            if layer not in ("L0", "L1", "L2", "L3") or origin not in ("user", "ai"):
                token = layer_token if layer not in ("L0", "L1", "L2", "L3") else origin_token
                raise ProgramError(f"line {first.line}: invalid amend header", **_position(self.source, token))
            evidence = ()
            if self.current.text == "with":
                self.word("with")
                evidence = self.proof_list()
            self.take("{")
            header = self.raw(first)
            args = (pid, layer, actor, origin, evidence, header, self.block(first, True))
        else:
            start = max(self.source.rfind("\n", 0, first.start),
                        self.source.rfind("\r", 0, first.start)) + 1
            text = _NEWLINE.split(self.source[start:], maxsplit=1)[0].strip()
            raise ProgramError(f"line {first.line}: unknown statement: {text}", **_position(self.source, first))
        return Statement(first.line, self.raw(first), kind, args, first.column, first.start,
                         self.tokens[self.index - 1].end)


def _patch(statement):
    pid, layer, actor, origin, evidence, _, body = statement.args
    return Patch(pid, layer, actor, origin, tuple(child.raw for child in body), evidence=evidence)


def parse_amend_fragment(source):
    """Read one complete amendment, allowing surrounding whitespace and comments."""
    statements = Parser(source).parse()
    if len(statements) != 1 or statements[0].kind != "amend":
        with _diagnostics(source, statements):
            raise ProgramError("expected exactly one amend block")
    return _patch(statements[0])


def render_expr(node):
    kind, _, value, *args = node
    if kind in ("str", "bool"):
        return json.dumps(value, ensure_ascii=False)
    if kind in ("int", "rule"):
        return str(value)
    if kind == "list":
        return "[" + ", ".join(map(render_expr, value)) + "]"
    if kind == "index":
        return f"{render_expr(value)}[{render_expr(args[0])}]"
    if kind in ("len", "rng"):
        return f"{kind}({render_expr(value)})"
    if kind in ("origin", "status"):
        return f"{kind} of {value}"
    if kind == "call":
        return f"{value}({json.dumps(args[0], ensure_ascii=False)})"
    if kind == "count":
        return f"count({value}, {args[0]})"
    if kind == "un":
        prefix = "not " if value == "not" else "-"
        return f"({prefix}{render_expr(args[0])})"
    return f"({render_expr(args[0])} {value} {render_expr(args[1])})"


_BINARY = {"+": operator.add, "-": operator.sub, "*": operator.mul,
           "<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge,
           "==": operator.eq, "!=": operator.ne}


def evaluate(node, world, borrows=None, env=None, *, condition=False):
    kind, line, value, *args = node
    if kind == "rule" and borrows and value in borrows:
        return world.inventory[borrows[value]]
    if kind == "rule" and env and value in env:
        return env[value]
    if kind in ("origin", "status"):
        if kind == "origin" and borrows and value in borrows:
            holder, material = borrows[value]
            record = world.resource_provenance.get((holder, material))
            if record is None:
                return f"unrecorded origin: {holder} {material}"
            if record["source"] == "hold":
                return f"held by {holder} (declared at line {record['line']})"
            if record["source"] in ("source", "discard", "transfer"):
                action = {"source": "drawn", "discard": "discarded", "transfer": "transferred"}[record["source"]]
                return f"{action} by {record['actor']} at line {record['line']}"
            return f"forged by {record['actor']} at line {record['line']}"
        proposal = world.proposals.get(value)
        if proposal is None:
            raise ProgramError(f"line {line}: proposal unavailable: {value}")
        if kind == "status":
            return proposal.status
        if proposal.origin == "author":
            result = f"generated by {proposal.actor} via provider {proposal.provider} at line {proposal.line}"
        else:
            result = f"proposed by {proposal.actor} at line {proposal.line}"
        result += f"; status: {proposal.status}"
        if proposal.status == "promoted":
            result += f"; evidence: {', '.join(proposal.evidence)}"
        return result
    if kind == "list":
        return [evaluate(item, world, borrows, env, condition=condition) for item in value]
    if kind in ("len", "index"):
        items = evaluate(value, world, borrows, env, condition=condition)
        if kind == "len":
            return len(items)
        index = evaluate(args[0], world, borrows, env, condition=condition)
        if not 0 <= index < len(items):
            raise ProgramError(f"line {line}: list-index: {index} outside length {len(items)}")
        return items[index]
    if kind == "rng":
        seed = evaluate(value, world, borrows, env, condition=condition)
        key = str(seed)
        previous = seed if condition else world.rng_state.get(key, seed)
        state = (previous + 0x9E3779B97F4A7C15) % 2**64
        z = state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) % 2**64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) % 2**64
        z = z ^ (z >> 31)
        result = z & (2**63 - 1)
        if condition:
            return result
        world.rng_state[key] = state
        draw = 1 + sum(1 for entry in world.rng_log if entry["seed"] == seed)
        world.rng_log.append({"seed": seed, "draw": draw, "value": result, "line": line})
        return result
    if kind in ("int", "bool", "str", "rule"):
        return value
    if kind == "call":
        return render_expr(node)
    if kind == "count":
        holder, material = value, args[0]
        if env:
            holder = env.get(holder, holder)
            material = env.get(material, material)
        return world.inventory[holder, material]
    left = evaluate(args[0], world, borrows, env, condition=condition)
    if kind == "un":
        return not left if value == "not" else -left
    if value == "and":
        return left and evaluate(args[1], world, borrows, env, condition=condition)
    if value == "or":
        return left or evaluate(args[1], world, borrows, env, condition=condition)
    right = evaluate(args[1], world, borrows, env, condition=condition)
    if value in ("/", "%"):
        if right == 0:
            raise ProgramError(f"line {line}: division by zero")
        quotient = abs(left) // abs(right)
        if (left < 0) != (right < 0):
            quotient = -quotient
        return quotient if value == "/" else left - quotient * right
    return _BINARY[value](left, right)


def _reject_runtime_author(stmt):
    raise TypeError(f"line {stmt.line}: author-effect-in-runtime: author block is only allowed at top level")


def _scan_amend_body(statements, closed_names, layer):
    # Other amend checks are deferred until the patch reaches its verification gate.
    for stmt in statements:
        if stmt.kind == "let":
            closed_names.add(stmt.args[0])
        elif stmt.kind == "author" and layer in ("L1", "L2"):
            _reject_runtime_author(stmt)
        elif stmt.kind in ("tick", "setup", "view", "repeat"):
            _scan_amend_body(stmt.args[-1], closed_names, layer)
        elif stmt.kind == "if":
            for body in stmt.args[1:]:
                _scan_amend_body(body, closed_names, layer)


def _walk_body(body):
    for stmt in body:
        yield stmt
        if stmt.kind == "if":
            for branch in stmt.args[1:]:
                yield from _walk_body(branch)
        elif stmt.kind in ("setup", "tick", "view", "amend", "author", "proc", "repeat", "on"):
            yield from _walk_body(stmt.args[-1])


@contextmanager
def _diagnostics(source, statements):
    try:
        yield
    except ProgramError as error:
        if error.line is None:
            line_match = re.match(r"line (\d+):", str(error))
            item = None
            if line_match:
                line = int(line_match[1])
                for stmt in _walk_body(statements):
                    if stmt.line == line:
                        item = stmt
                        break
                    if stmt.line < line <= stmt.line + len(_NEWLINE.findall(stmt.raw)):
                        item = stmt
            elif not isinstance(error, LimitError):
                name = str(error).rsplit(": ", 1)[-1]
                item = next((t for t in _tokens(source) if t.kind == "IDENT" and t.text == name), None)
            if item is None:
                item = statements[0] if statements else next(_tokens(source))
            for key, value in _position(source, item).items():
                setattr(error, key, value)
        raise


class _Modules:
    def __init__(self, source, statements, modules):
        self.sources = {None: source}
        self.oppositions = {}
        self.imports = {}
        self.declarations = {}
        self.setups = []
        self.ordered = {}
        self._resolve(None, statements, modules or {})

        seen_names = {}
        for owner, body in self.ordered.items():
            for stmt in body:
                if stmt.kind not in _DECLARATIONS:
                    continue
                name = stmt.args[0]
                key = (stmt.kind, name) if stmt.kind in _LAWS else name
                if len(self.ordered) > 1 and key in seen_names:
                    previous_owner, previous = seen_names[key]
                    duplicate_owner, duplicate = owner, stmt
                    # Rule/proc conflicts use the existing repeated-proc diagnostic.
                    if previous.kind == "proc" and stmt.kind == "rule":
                        duplicate_owner, duplicate = previous_owner, previous
                    raise TypeError(f"line {duplicate.line}: repeated {duplicate.kind} {name}",
                                    **_position(self.sources[duplicate_owner], duplicate))
                seen_names[key] = owner, stmt
                self.declarations[stmt.kind, name] = (owner, stmt.exported)

    def _resolve(self, owner, statements, modules):
        source = self.sources[owner]
        imports = self.imports[owner] = {}
        body = []
        for index, stmt in enumerate(statements):
            kind = stmt.kind
            if kind == "version" and owner is None:
                if index and statements[0].kind == "version":
                    raise TypeError("repeated-version: only one version declaration is allowed",
                                    **_position(source, stmt))
                if index:
                    raise TypeError("invalid-version: version must be the first statement",
                                    **_position(source, stmt))
                major, minor = stmt.args
                runtime_major, runtime_minor = map(str, LANGUAGE_VERSION)
                if (major != runtime_major or
                        (len(minor), minor) > (len(runtime_minor), runtime_minor)):
                    raise TypeError(f"incompatible-version: program requires {major}.{minor}, "
                                    f"runtime is {language_version()}", **_position(source, stmt))
                continue
            if kind == "module":
                if owner is None or index:
                    raise TypeError(f"line {stmt.line}: module-statement: module is only allowed "
                                    "at the start of a module", **_position(source, stmt))
                declared, = stmt.args
                if declared != owner:
                    raise TypeError(f"line {stmt.line}: module-name-mismatch: declared {declared} "
                                    f"but imported as {owner}", **_position(source, stmt))
                continue
            if kind != "import":
                if owner is not None and kind not in (*_DECLARATIONS, "setup", "opposes"):
                    raise TypeError(f"line {stmt.line}: module-statement: {kind} is not allowed "
                                    f"in module {owner}", **_position(source, stmt))
                patch_oppositions = {id(child) for block in _walk_body((stmt,)) if block.kind == "amend"
                                     for child in _walk_body(block.args[-1]) if child.kind == "opposes"}
                for child in _walk_body((stmt,)):
                    if child.kind == "version":
                        raise TypeError("invalid-version: version must be the first statement",
                                        **_position(source, child))
                    if child is not stmt and (child.kind in (*_MODULE_DIRECTIVES, "limits", "on")
                                              or child.kind == "opposes" and id(child) not in patch_oppositions):
                        raise TypeError(f"line {child.line}: {child.kind} is only allowed at top level",
                                        **_position(source, child))
                if kind == "opposes":
                    self.declare_opposition(stmt, source)
                    continue
                body.append(stmt)
                continue

            name, selected = stmt.args
            if name not in modules:
                raise TypeError(f"line {stmt.line}: unknown-module: {name}", **_position(source, stmt))
            if name not in self.ordered:
                if name in self.sources:
                    raise TypeError(f"line {stmt.line}: circular-import: {name}", **_position(source, stmt))
                self.sources[name] = modules[name]
                self._resolve(name, Parser(modules[name]).parse(), modules)
            if selected is not None:
                exports = {decl.args[0] for decl in self.ordered[name] if decl.exported}
                for item in selected:
                    if item not in exports:
                        raise TypeError(f"line {stmt.line}: private-name: {item} is private to module {name}",
                                        **_position(source, stmt))
            if selected is None:
                imports[name] = None
            elif imports.get(name, ()) is not None:
                imports.setdefault(name, set()).update(selected)
        executable = [s for s in body if s.kind not in _LAWS]
        if owner is not None and executable and executable[0].kind == "setup":
            self.setups.append((owner, executable[0]))
        self.ordered[owner] = body

    def declare_opposition(self, stmt, source):
        left, right = map(render_expr, stmt.args)
        if left == right:
            raise TypeError(f"invalid-opposition: {left} opposes itself", **_position(source, stmt))
        if right in self.oppositions.get(left, ()):
            raise TypeError(f"repeated-declaration: {left} opposes {right}", **_position(source, stmt))
        self.oppositions.setdefault(left, set()).add(right)
        self.oppositions.setdefault(right, set()).add(left)

    def hidden_owner(self, context, kind, name):
        declaration = self.declarations.get((kind, name))
        if declaration is None:
            return None
        owner, exported = declaration
        if owner == context:
            return None
        imports = self.imports[context]
        if exported and owner in imports and (imports[owner] is None or name in imports[owner]):
            return None
        return "main" if owner is None else owner

    def require_visible(self, context, kind, name, line):
        owner = self.hidden_owner(context, kind, name)
        if owner is not None:
            raise TypeError(f"line {line}: private-name: {name} is private to module {owner}")


class _Checker:
    def __init__(self, statements, source, namespaces=None, limits=None):
        self.limits = DEFAULT_LIMITS.copy()
        if limits is not None:
            if not isinstance(limits, dict):
                raise TypeError("invalid-limit: expected a dictionary")
            for key, value in limits.items():
                _validate_limit(key, value)
                self.limits[key] = value
        declared = False
        for stmt in statements:
            if stmt.kind == "limits":
                with _diagnostics(source, (stmt,)):
                    if declared:
                        raise TypeError("repeated-limits: only one limits declaration is allowed")
                    declared = True
                    for key, value in stmt.args[0]:
                        _validate_limit(key, value)
                        self.limits[key] = min(self.limits[key], value)
        self.source = source
        self.namespaces = namespaces
        self.module = None
        self.actors = set()
        self.pending_sources = set()
        self.rules = {}
        self.gate_may_change = False
        self.gate = None
        self.economy = {kind: {} for kind in _ECONOMY}
        self.bindings = ChainMap()
        self.closed_names = set()
        self.closed_borrows = set()
        self.borrows = {}
        self.active_proposals = {}
        self.snapshots = {}
        self.patch_ids = set()
        for stmt in statements:
            if stmt.kind == "actor":
                self.actors.add(stmt.args[0])
            if stmt.kind == "rule":
                name = stmt.args[0]
                if name in self.rules:
                    raise TypeError(f"line {stmt.line}: repeated rule {name}")
                self.rules[name] = stmt.line

        self.handlers = {}
        self.queue = []
        self.delivering = False
        self.program_env = {}
        for stmt in statements:
            if stmt.kind == "on":
                name, body = stmt.args
                if name in self.handlers:
                    raise TypeError(f"line {stmt.line}: repeated-handler: {name}")
                self.handlers[name] = body
                for child in _walk_body(body):
                    if child.kind in (*_DECLARATIONS, "setup", "amend"):
                        raise TypeError(f"line {child.line}: {child.kind} is not allowed inside handler")
        self.procs = {}
        self.expanding = []
        for stmt in statements:
            if stmt.kind == "proc":
                name = stmt.args[0]
                if name in self.rules or name in self.procs:
                    raise TypeError(f"line {stmt.line}: repeated proc {name}")
                self.procs[name] = stmt
        self._classify_procs()

    def declare_economy(self, statements, *, amend=False):
        seen = set()
        for stmt in statements:
            if stmt.kind == "gate":
                if "gate" in seen or (self.gate is not None and not amend):
                    raise TypeError(f"line {stmt.line}: duplicate-gate: threshold")
                self.gate = stmt.args[1]
                seen.add("gate")
                continue
            if stmt.kind not in _ECONOMY:
                continue
            name, value = stmt.args
            table = self.economy[stmt.kind]
            key = stmt.kind, name
            if key in seen or (name in table and not (amend and stmt.kind == "recipe")):
                raise TypeError(f"line {stmt.line}: duplicate-{stmt.kind}: {name}")
            seen.add(key)
            table[name] = value
        worth = self.economy["worth"]
        for name, recipe in self.economy["recipe"].items():
            costs, products = recipe["consumes"], recipe["produces"]
            materials = costs.keys() | products.keys()
            if materials.isdisjoint(worth):
                continue
            if materials - worth.keys():
                raise TypeError(f"conservation-violation: incomplete worth declarations for {name}")
            def value(items):
                return sum(worth[m] * count for m, count in items.items())
            if value(products) > value(costs):
                raise TypeError(f"conservation-violation: {name} increases worth")

    @contextmanager
    def in_module(self, owner):
        previous = self.module, self.source
        if self.namespaces is not None:
            self.module, self.source = owner, self.namespaces.sources[owner]
        try:
            yield
        finally:
            self.module, self.source = previous

    def proc_owner(self, name):
        return self.namespaces.declarations["proc", name][0] if self.namespaces else None

    def require_visible(self, kind, name, line):
        if self.namespaces is not None:
            self.namespaces.require_visible(self.module, kind, name, line)

    def visible_rule(self, name):
        return name in self.rules and (self.namespaces is None or
                                       self.namespaces.hidden_owner(self.module, "rule", name) is None)

    def _classify_procs(self):
        edges = {}
        self.author_effects = set()
        self.forges = set()
        for name, proc in self.procs.items():
            edges[name] = []
            for stmt in _walk_body(proc.args[-1]):
                if (stmt.kind == "call" and stmt.args[0] in self.procs
                        and (self.namespaces is None or self.namespaces.hidden_owner(
                            self.proc_owner(name), "proc", stmt.args[0]) is None)):
                    edges[name].append(stmt.args[0])
                if stmt.kind in ("author", "invent", "narrate"):
                    self.author_effects.add(name)
                if stmt.kind in ("forge", "transfer", "discard", "draw"):
                    self.forges.add(name)

        visiting, done = set(), set()

        def visit(name):
            if name in visiting:
                raise TypeError(f"line {self.procs[name].line}: recursive-proc: {name}")
            if name in done:
                return
            visiting.add(name)
            for target in edges[name]:
                visit(target)
                if self.procs[target].args[2] or target in self.author_effects:
                    self.author_effects.add(name)
                if target in self.forges:
                    self.forges.add(name)
            visiting.remove(name)
            done.add(name)

        for name in self.procs:
            visit(name)
        for name, proc in self.procs.items():
            if proc.args[2]:
                for stmt in proc.args[-1]:
                    if stmt.kind not in ("narrate", "invent", "call"):
                        raise TypeError(f"line {stmt.line}: runtime-effect-in-author: "
                                        f"{stmt.kind} is not allowed in author proc {name}")
                    if stmt.kind == "call":
                        target = self.procs.get(stmt.args[0])
                        if target and stmt.args[0] in edges[name] and not target.args[2]:
                            raise TypeError(f"line {stmt.line}: runtime-effect-in-author: "
                                            f"proc {stmt.args[0]} is not an author procedure")
            elif name in self.author_effects:
                raise TypeError(f"line {proc.line}: author-effect-in-runtime: "
                                f"proc {name} uses author effects but is not declared author")

    def check_call(self, stmt, inventory, proposals, context):
        name, exprs = stmt.args
        prefix = f"line {stmt.line}: "
        self.require_visible("proc", name, stmt.line)
        if name not in self.procs:
            raise TypeError(prefix + f"unknown-proc: {name}")
        _, params, author, body = self.procs[name].args
        if author and context != "author":
            raise TypeError(prefix + f"author-effect-in-runtime: proc {name} is an author procedure")
        if not author and context == "author":
            raise TypeError(prefix + f"runtime-effect-in-author: proc {name} is not an author procedure")
        if (context == "view" or self.borrows) and name in self.forges:
            raise TypeError(prefix + f"borrow-violation: forge is not allowed inside view (via proc {name})")
        if len(params) != len(exprs):
            raise TypeError(prefix + f"arity-mismatch: proc {name} expects {len(params)} argument(s), got {len(exprs)}")
        bindings = {}
        for (param, expected), expr in zip(params, exprs):
            actual = self.expr_type(expr)
            if expected != actual:
                raise TypeError(prefix + f"type-mismatch: {param} expects {expected}, got {actual}")
            if self.visible_rule(param) or param in bindings:
                raise TypeError(prefix + f"repeated-binding: {param}")
            bindings[param] = expected
        if name in self.expanding:
            raise TypeError(prefix + f"recursive-proc: {name}")
        for child in _walk_body(body):
            if child.kind in ("world", "actor", "rule", "setup", "amend", "proc"):
                raise TypeError(f"line {child.line}: {child.kind} is not allowed inside proc")
        parent, borrows = self.bindings, self.borrows
        self.bindings, self.borrows = ChainMap(bindings), {}
        self.expanding.append(name)
        try:
            with self.in_module(self.proc_owner(name)):
                return self.check(body, inventory, proposals, context)
        finally:
            self.expanding.pop()
            self.closed_names.update(bindings)
            self.bindings, self.borrows = parent, borrows

    def actor(self, stmt, name):
        self.require_visible("actor", name, stmt.line)
        if self.actors and name not in self.actors:
            raise TypeError(f"line {stmt.line}: undeclared actor: {name}")

    def check_condition(self, node):
        if self._condition_type(node) != "bool":
            raise TypeError(f"line {node[1]}: non-bool-condition: if requires bool")

    def _condition_type(self, node):
        kind, line, value, *_ = node
        if kind == "call":
            raise TypeError(f"line {line}: condition-claim: {value}")
        if (kind == "rule" and value not in self.borrows and value not in self.bindings
                and value not in self.closed_names and (value in self.rules or value in self.closed_borrows)):
            self.require_visible("rule", value, line)
            raise TypeError(f"line {line}: condition-rule: {value}")
        return self._expr_type(node, self._condition_type)

    def expr_type(self, node, top=False):
        return self._expr_type(node, self.expr_type, top)

    def _expr_type(self, node, child_type, top=False):
        kind, line, value, *args = node
        mismatch = f"line {line}: type-mismatch: "
        if kind == "status":
            if value not in self.active_proposals:
                raise TypeError(f"line {line}: unknown-proposal: {value}")
            return "str"
        if kind == "origin":
            if value not in self.borrows and value not in self.active_proposals:
                raise TypeError(f"line {line}: proposal unavailable: {value}")
            return "str"
        if kind == "list":
            types = {child_type(item) for item in value}
            if len(types) > 1 or types.difference(_SCALARS):
                raise TypeError(mismatch + "list elements must share a scalar type")
            return f"list[{next(iter(types), 'never')}]"
        if kind in ("len", "index"):
            target = child_type(value)
            if not target.startswith("list["):
                raise TypeError(mismatch + f"{kind} requires a list, got {target}")
            if kind == "len":
                return "int"
            index = args[0]
            if child_type(index) != "int":
                raise TypeError(mismatch + "list index must be int")
            literal = None
            if index[0] == "int":
                literal = index[2]
            elif index[0] == "un" and index[2] == "-" and index[3][0] == "int":
                literal = -index[3][2]
            if value[0] == "list" and literal is not None and not 0 <= literal < len(value[2]):
                raise TypeError(f"line {line}: list-index: {literal} outside length {len(value[2])}")
            return target[5:-1]
        if kind == "rng":
            if child_type(value) != "int":
                raise TypeError(mismatch + "rng seed must be int")
            return "int"
        if kind == "rule":
            if value in self.borrows:
                return "int"
            if value in self.bindings:
                return self.bindings[value]
            self.require_visible("rule", value, line)
            if value in self.closed_names:
                raise TypeError(f"line {line}: scope-escape: {value}")
            if not top and value not in self.rules:
                code = "borrow-escape" if value in self.closed_borrows else "undefined-name"
                raise TypeError(f"line {line}: {code}: {value}")
            if not top:
                raise TypeError(mismatch + "rule reference is only allowed as a whole proposal target")
            if value not in self.rules:
                raise TypeError(f"line {line}: undeclared rule: {value}")
            return "str"
        if kind in ("int", "str", "bool"):
            return kind
        if kind == "count":
            for name in (value, args[0]):
                if name in self.bindings and (name in self.borrows or self.bindings[name] != "str"):
                    raise TypeError(mismatch + "count names must be str")
                if name not in self.bindings and name in self.closed_names:
                    raise TypeError(f"line {line}: scope-escape: {name}")
            return "int"
        if kind == "call":
            return "str"
        left = child_type(args[0])
        if kind == "un":
            required = "bool" if value == "not" else "int"
            if left != required:
                raise TypeError(mismatch + f"{value} requires {required}, got {left}")
            return required
        right = child_type(args[1])
        if value in ("+", "==", "!=") and left.startswith("list[") and right.startswith("list["):
            if left == right or "list[never]" in (left, right):
                if value == "+":
                    return right if left == "list[never]" else left
                return "bool"
        if left != right:
            raise TypeError(mismatch + f"{value} received {left} and {right}")
        if value in ("==", "!="):
            return "bool"
        if value == "+" and left == "str":
            return "str"
        required = "bool" if value in ("and", "or") else "int"
        if left != required:
            raise TypeError(mismatch + f"{value} requires {required}, got {left}")
        if value in ("/", "%") and args[1][0] == "int" and args[1][2] == 0:
            raise TypeError(f"line {line}: division by zero")
        return "bool" if value in ("<", "<=", ">", ">=") else required

    def check_block(self, statements, inventory, proposals, context):
        parent = self.bindings
        self.bindings = parent.new_child()
        try:
            return self.check(statements, inventory, proposals, context)
        finally:
            self.closed_names.update(self.bindings.maps[0])
            self.bindings = parent

    def check(self, statements, inventory, proposals, context):
        self.active_proposals = proposals
        for index, stmt in enumerate(statements):
            with _diagnostics(self.source, (stmt,)):
                inventory = self._check_statement(stmt, index, inventory, proposals, context)
        return inventory

    def _check_statement(self, stmt, index, inventory, proposals, context):
        kind, args = stmt.kind, stmt.args
        prefix = f"line {stmt.line}: "
        if kind in (*_LAWS, "opposes"):
            raise TypeError(prefix + f"{kind} declaration is only allowed at top level")
        if kind == "call":
            inventory = self.check_call(stmt, inventory, proposals, context)
        elif context == "author":
            if kind == "invent":
                expr, actor, pid = args
                if pid in proposals:
                    raise TypeError(prefix + f"repeated proposal {pid}")
                self.expr_type(expr, top=True)
                self.actor(stmt, actor)
                proposals[pid] = False
            elif kind == "emit":
                raise TypeError(prefix + "runtime-effect-in-author: emit")
            elif kind != "narrate":
                raise TypeError(prefix + f"author block allows only author effects: {kind}")
        elif kind == "proc":
            if context != "program" or len(self.bindings.maps) > 1:
                raise TypeError(prefix + "proc declaration is only allowed at top level")
        elif kind in ("world", "actor", "rule"):
            if context != "program":
                raise TypeError(prefix + f"{kind} declaration is only allowed at top level")
        elif kind == "setup":
            if index or context in ("tick", "view"):
                raise TypeError(prefix + "setup must be first")
            for child in args[0]:
                if child.kind != "hold":
                    raise TypeError(f"line {child.line}: setup accepts only hold declarations")
                actor, name, count = child.args
                if inventory is not None:
                    inventory[actor, name] += count
        elif kind == "hold":
            raise TypeError(prefix + "hold is declaration-only")
        elif kind == "let":
            name, expr = args
            if (name in self.bindings.maps[0] or self.visible_rule(name)
                    or name in self.borrows or name in proposals):
                raise TypeError(prefix + f"repeated-binding: {name}")
            self.bindings[name] = self.expr_type(expr)
        elif kind == "propose":
            expr, actor, pid = args
            if pid in proposals:
                raise TypeError(prefix + f"repeated proposal {pid}")
            self.expr_type(expr, top=True)
            self.actor(stmt, actor)
            proposals[pid] = False
        elif kind in ("promote", "revive", "retract", "enact", "quarantine"):
            pid = args[0]
            if pid not in proposals:
                raise TypeError(prefix + f"proposal unavailable: {pid}")
            if kind in ("promote", "revive", "retract"):
                minimum = args[1]
                if minimum is not None:
                    if self.expr_type(minimum) != "int":
                        raise TypeError(prefix + "type-mismatch: threshold must be int")
                    if (minimum[0] == "int" and self.gate is not None
                            and not self.gate_may_change and minimum[2] < self.gate):
                        raise TypeError(prefix + f"threshold-below-gate: {minimum[2]} < {self.gate}")
                    if minimum[0] == "int" and minimum[2] < 1:
                        digits = next(t.text for t in _tokens(stmt.raw) if t.kind == "NUM")
                        raise TypeError(prefix + f"invalid threshold: {digits}")
                if kind != "retract":
                    proposals[pid] = True
            elif kind == "enact" and not proposals[pid]:
                raise TypeError(prefix + f"implicit-conversion: {pid} is a Proposal, not a Fact (promote it first)")
        elif kind == "forge":
            recipe, actor = args
            self.actor(stmt, actor)
            if self.borrows:
                raise TypeError(prefix + "borrow-violation: forge is not allowed inside view")
            self.require_visible("recipe", recipe, stmt.line)
            if recipe not in self.economy["recipe"]:
                raise TypeError(prefix + f"unknown-recipe: {recipe}")
            law = self.economy["recipe"][recipe]
            costs, products = law["consumes"], law["produces"]
            if inventory is None:
                raise TypeError(prefix + "unbacked-forge: inventory is not statically known after amend")
            for name, count in costs.items():
                if inventory[actor, name] < count:
                    raise TypeError(prefix + f"unbacked-forge: {actor} lacks {name} x{count} (no declared backing)")
                inventory[actor, name] -= count
            for name, count in products.items():
                inventory[actor, name] += count
        elif kind in ("transfer", "discard", "draw"):
            material, count, actor = args[:3]
            self.actor(stmt, actor)
            if self.borrows:
                raise TypeError(prefix + f"borrow-violation: {kind} is not allowed inside view")
            if kind == "draw":
                self.require_visible("source", material, stmt.line)
                if material not in self.economy["source"] and material not in self.pending_sources:
                    raise TypeError(prefix + f"undeclared-source: {material}")
                if inventory is not None:
                    inventory[actor, material] += count
            else:
                if kind == "transfer":
                    receiver = args[3]
                    self.actor(stmt, receiver)
                    if actor == receiver:
                        raise TypeError(prefix + "invalid-transfer: sender equals receiver")
                if inventory is None or inventory[actor, material] < count:
                    raise TypeError(prefix + f"unbacked-{kind}: {actor} lacks {material} x{count}")
                inventory[actor, material] -= count
                if kind == "transfer":
                    inventory[receiver, material] += count
        elif kind in ("narrate", "invent"):
            raise TypeError(prefix + f"author-effect-in-runtime: {kind} is only allowed inside author {{ }}")
        elif kind == "author":
            if context != "program":
                _reject_runtime_author(stmt)
            self.check(args[0], inventory, proposals, "author")
        elif kind == "view":
            holder, material, name, body = args
            shadowed = self.borrows.get(name)
            self.borrows[name] = (holder, material)
            try:
                inventory = self.check_block(body, inventory, proposals, "view")
            finally:
                if shadowed is None:
                    self.closed_borrows.add(name)
                    del self.borrows[name]
                else:
                    self.borrows[name] = shadowed
        elif kind == "if":
            condition, then_body, else_body = args
            self.check_condition(condition)
            then_proposals = proposals.copy()
            else_proposals = proposals.copy()
            then_inventory = self.check_block(then_body, None if inventory is None else inventory.copy(),
                                        then_proposals, context)
            else_inventory = self.check_block(else_body, None if inventory is None else inventory.copy(),
                                        else_proposals, context)
            proposals.update({
                pid: then_proposals.get(pid, True) and else_proposals.get(pid, True)
                for pid in dict.fromkeys((*then_proposals, *else_proposals))
            })
            self.active_proposals = proposals
            inventory = (None if then_inventory is None or else_inventory is None
                         else then_inventory & else_inventory)
        elif kind == "on":
            self.check_block(args[1], None if inventory is None else inventory.copy(),
                             proposals.copy(), "tick")
            self.active_proposals = proposals
        elif kind == "repeat":
            count, body = args
            if self._condition_type(count) != "int":
                raise TypeError(prefix + "repeat-count: expected int")
            if count[0] == "un" and count[2] == "-" and count[3][0] == "int" and count[3][2]:
                raise TypeError(prefix + "repeat-count: negative literal")
            before = None if inventory is None else inventory.copy()
            inside = proposals.copy()
            after = self.check_block(body, inventory, inside, "tick")
            if count[0] != "int" or count[2] > 0:
                proposals.update(inside)
            self.active_proposals = proposals
            if count[0] == "int" and count[2] == 0:
                inventory = before
            elif before is None or after is None:
                inventory = None
            elif count[0] == "int":
                inventory = Counter({key: max(0, before[key] + count[2] * (after[key] - before[key]))
                                     for key in before.keys() | after.keys()})
            else:
                inventory = Counter({key: before[key] for key in before if after[key] >= before[key]})
        elif kind == "tick":
            inventory = self.check_block(args[0], inventory, proposals, "tick")
        elif kind == "amend":
            if self.borrows:
                raise TypeError(prefix + "borrow-violation: amend is not allowed inside view")
            _scan_amend_body(args[-1], self.closed_names, args[1])
            pid, _, actor = args[:3]
            if pid in self.patch_ids:
                raise TypeError(prefix + f"repeated patch {pid}")
            if args[1] == "L1":
                if any(child.kind == "gate" for child in args[-1]):
                    self.gate_may_change = True
                self.pending_sources.update(child.args[0] for child in args[-1] if child.kind == "source")
            self.patch_ids.add(pid)
            self.actor(stmt, actor)
            self.snapshots[id(stmt)] = (None if inventory is None else inventory.copy(),
                                        proposals.copy())
            inventory = None
        return inventory


def _checked_program(source, modules=None, *, world=None, limits=None):
    statements = Parser(source).parse()
    namespaces = _Modules(source, statements, modules)
    inventory, proposals = Counter(), {}
    if world is not None:
        inventory = world.inventory.copy()
        proposals = {pid: proposal.status == "promoted" for pid, proposal in world.proposals.items()}
    with _diagnostics(source, statements):
        declarations = [stmt for body in namespaces.ordered.values() for stmt in body]
        checker = _Checker(declarations, source, namespaces, limits)
        if world is not None:
            checker.gate = world.gate
            for stmt in declarations:
                if stmt.kind == "gate":
                    raise TypeError(f"line {stmt.line}: declaration-in-amend: changing gate requires L1")
            checker.economy = {"recipe": world.recipes.copy(), "worth": world.worth.copy(),
                               "source": {m: v["budget"] for m, v in world.sources.items()}}
        checker.declare_economy(declarations)
        for owner, body in namespaces.ordered.items():
            executable = [s for s in body if s.kind not in (*_LAWS, "limits")]
            # Handler declarations may precede the initial setup.
            first = next((i for i, s in enumerate(executable) if s.kind != "on"), None)
            if first and executable[first].kind == "setup":
                executable.insert(0, executable.pop(first))
            namespaces.ordered[owner] = executable
            for stmt in body:
                if stmt.kind == "proc":
                    for child in _walk_body(stmt.args[-1]):
                        if child.kind in _LAWS:
                            raise TypeError(f"line {child.line}: {child.kind} is only allowed at top level")
        if world is not None:
            checker.patch_ids.update(world.patches)
        for owner, body in namespaces.ordered.items():
            with checker.in_module(owner):
                inventory = checker.check(body, inventory, proposals, "program")
    return statements, checker


def typecheck(source, modules=None, *, limits=None):
    """Return the parsed main program after resolving imports and checking flow."""
    statements, _ = _checked_program(source, modules, limits=limits)
    return statements


def _call_body(stmt, checker, world, borrows, env):
    name, exprs = stmt.args
    if name not in checker.procs:
        raise ProgramError(f"line {stmt.line}: unknown-proc: {name}")
    _, params, _, body = checker.procs[name].args
    return body, {param: evaluate(expr, world, borrows, env)
                  for (param, _), expr in zip(params, exprs)}


def _execute_author(child, world, provider, env, checker):
    entry = {"line": child.line, "statement": child.raw, "provider": provider.name}
    if child.kind == "narrate":
        seed = _decode(child.args[0])
        try:
            _charge(world, checker.limits, "author")
            entry["narration"] = provider.narrate(seed)
            entry["generated"] = True
        except GenerationError as exc:
            entry["error"] = VerifyError("generation-failed:", "narrate", str(exc),
                                         **_position(checker.source, child))
    elif child.kind == "invent":
        expr, actor, pid = child.args
        if pid in world.proposals:
            raise ProgramError(f"line {child.line}: repeated proposal {pid}")
        seed_rendered = render_expr(expr)
        seed_value = evaluate(expr, world, env=env)
        proposal = Proposal(seed_rendered, actor, child.line, value=seed_value,
                            origin="author", generated=True, provider=provider.name)
        try:
            _charge(world, checker.limits, "author")
            proposal.expression = provider.invent(seed_rendered, actor)
        except GenerationError as exc:
            error = VerifyError("generation-failed:", pid, str(exc), **_position(checker.source, child))
            proposal.status = "quarantined"
            proposal.reasons.append(str(error))
            entry["error"] = error
        world.proposals[pid] = proposal
        entry["generated"] = pid
    else:
        raise ProgramError(f"line {child.line}: author block allows only author effects: {child.kind}")
    if "error" in entry:
        world.errors.append(entry["error"])
    world.log.append(entry)


def _execute(statements, world, events, witnesses, backing, numbered_instances, checker, provider, borrows=None, env=None, *, author=False):
    if env is None:
        env = {}
    if borrows is None:
        borrows = {}
    for index, stmt in enumerate(statements):
        with _diagnostics(checker.source, (stmt,)):
            _execute_statement(stmt, index, world, events, witnesses, backing, numbered_instances,
                               checker, provider, borrows, env, author)


def _execute_statement(stmt, index, world, events, witnesses, backing, numbered_instances,
                       checker, provider, borrows, env, author):
    if stmt.kind == "repeat":
        expr, body = stmt.args
        count = evaluate(expr, world, borrows, env, condition=True)
        if type(count) is not int:
            raise TypeError(f"line {stmt.line}: repeat-count: expected int")
        if count < 0:
            raise ProgramError(f"line {stmt.line}: repeat-count: negative count {count}")
        for _ in range(count):
            steps = world.usage["steps"]
            _execute(body, world, events, witnesses, backing, numbered_instances, checker,
                     provider, borrows, env.copy())
            # An empty expansion has no effects and will stay empty.
            if steps == world.usage["steps"]:
                break
        return
    if stmt.kind in ("limits", "version", "on"):
        return
    _charge(world, checker.limits, "steps")
    line = stmt.line
    if stmt.kind == "author":
        _execute(stmt.args[0], world, events, witnesses, backing, numbered_instances,
                 checker, provider, borrows, env, author=True)
        return
    if stmt.kind in (*_DECLARATIONS, *_MODULE_DIRECTIVES):
        return
    if author and stmt.kind != "call":
        _execute_author(stmt, world, provider, env, checker)
        return
    if stmt.kind in ("invent", "narrate"):
        raise ProgramError(f"line {line}: author effect reached executor: {stmt.kind}")
    if stmt.kind in ("tick", "view"):
        scope = borrows
        if stmt.kind == "view":
            holder, material, name, body = stmt.args
            scope = {**borrows, name: (holder, material)}
        else:
            body, = stmt.args
        _execute(body, world, events, witnesses, backing, numbered_instances, checker, provider, scope, env.copy())
        if stmt.kind == "tick":
            world.tick_count += 1
            world.log.append({"line": line, "statement": "tick", "tick_count": world.tick_count})
            _deliver(world, events, witnesses, backing, numbered_instances, checker, provider)
        return
    if stmt.kind == "amend":
        _execute_amend(stmt, world, events, witnesses, backing, numbered_instances, checker, provider, borrows)
        return
    if stmt.kind == "setup":
        if index:
            raise ProgramError(f"line {line}: setup must be first")
        for child in stmt.args[0]:
            if child.kind != "hold":
                raise ProgramError(f"line {child.line}: setup accepts only hold declarations")
            actor, material, count = child.args
            world.inventory[actor, material] += count
            world.resource_provenance[actor, material] = {"source": "hold", "line": child.line}
            world.log.append({"line": child.line, "statement": child.raw})
        return
    entry = {"line": line, "statement": stmt.raw}
    if stmt.kind == "call":
        if author:
            entry["provider"] = provider.name
        body, local = _call_body(stmt, checker, world, borrows, env)
        world.log.append(entry)
        with checker.in_module(checker.proc_owner(stmt.args[0])):
            _execute(body, world, events, witnesses, backing, numbered_instances, checker, provider, {}, local, author=author)
        return
    if stmt.kind == "if":
        condition, then_body, else_body = stmt.args
        result = evaluate(condition, world, borrows, env, condition=True)
        if type(result) is not bool:
            raise ProgramError(f"line {line}: non-bool-condition: if requires bool")
        entry.update(condition=render_expr(condition), branch="then" if result else "else")
        world.log.append(entry)
        _execute(then_body if result else else_body, world, events, witnesses, backing,
                 numbered_instances, checker, provider, borrows, env.copy())
        return
    if stmt.kind == "let":
        name, expr = stmt.args
        env[name] = evaluate(expr, world, borrows, env)
    elif stmt.kind == "propose":
        expr, actor, pid = stmt.args
        if pid in world.proposals:
            raise ProgramError(f"line {line}: repeated proposal {pid}")
        world.proposals[pid] = Proposal(render_expr(expr), actor, line, value=evaluate(expr, world, borrows, env))
    elif stmt.kind in ("promote", "revive", "retract"):
        action = stmt.kind
        pid, minimum, items = stmt.args
        proposal = world.proposals.get(pid)
        if proposal is None:
            raise ProgramError(f"line {line}: proposal unavailable: {pid}")
        threshold = evaluate(minimum, world, borrows, env) if minimum is not None else (world.gate or 2)
        threshold = max(threshold, world.gate or 2, 5 if pid in numbered_instances else 1)
        entry["threshold"] = threshold
        required_status = {"revive": ("quarantined", "retracted"), "promote": ("proposed",),
                           "retract": ("promoted",)}[action]
        if proposal.status not in required_status:
            error = VerifyError("invalid-state:", pid, f"{action} not allowed from {proposal.status}")
        else:
            error, ids = verify(pid, proposal.actor, items, threshold, world,
                                witnesses, events, backing or {}, limits=checker.limits,
                                target_expression=proposal.expression)
            provenance = world.fact_provenance.get(pid, {})
            history = provenance.get("retractions", [])
            if not error and action == "revive" and history:
                used = {item for record in history for key in ("evidence", "prior_evidence")
                        for item in record[key]}
                reused = used.intersection(ids)
                if reused:
                    error = VerifyError("duplicate-evidence:", pid, min(reused))
            if not error and action != "retract":
                opposed = checker.namespaces.oppositions.get(proposal.expression)
                if opposed:
                    conflict = next((other for other, expr in sorted(world.facts.items()) if expr in opposed), None)
                    if conflict is not None:
                        error = VerifyError("contradiction:", pid, conflict)
            if error:
                if action != "retract":
                    proposal.status = "quarantined"
            elif action == "retract":
                del world.facts[pid]
                proposal.status = "retracted"
                provenance.setdefault("retractions", []).append({
                    "line": line, "evidence": list(ids), "prior_evidence": list(proposal.evidence),
                })
                entry["evidence"] = ids
            else:
                proposal.status = "promoted"
                proposal.evidence = ids
                world.facts[pid] = proposal.expression
                world.fact_provenance[pid] = {
                    **provenance,
                    "actor": proposal.actor, "line": proposal.line, "origin": proposal.origin,
                    "generated": proposal.generated, "provider": proposal.provider,
                    "evidence": list(ids), "expression": proposal.expression,
                }
                entry["evidence"] = ids
        if error:
            if minimum is not None and minimum[0] != "int" and error.code != "below-threshold:":
                error = replace(error, detail=f"{error.detail} threshold={threshold}")
            entry["error"] = error
    elif stmt.kind in ("quarantine", "enact"):
        pid = stmt.args[0]
        proposal = world.proposals.get(pid)
        if proposal is None:
            raise ProgramError(f"line {line}: proposal unavailable: {pid}")
        if stmt.kind == "enact":
            if proposal.status == "promoted":
                entry["enacted"] = pid
            else:
                entry["error"] = VerifyError("invalid-state:", pid, f"enact not allowed from {proposal.status}")
        elif proposal.status in ("promoted", "retracted"):
            entry["error"] = VerifyError("invalid-state:", pid, f"quarantine not allowed from {proposal.status}")
        else:
            proposal.status = "quarantined"
            proposal.reasons.append(_decode(stmt.args[1]))
    elif stmt.kind == "hold":
        raise ProgramError(f"line {line}: hold is declaration-only")
    elif stmt.kind == "forge":
        recipe, actor = stmt.args
        law = checker.economy["recipe"][recipe]
        costs, products = law["consumes"], law["produces"]
        entry.update(consumes=dict(costs), produces=dict(products))
        for name, count in costs.items():
            if world.inventory[actor, name] < count:
                raise ProgramError(f"line {line}: {actor} lacks {name} x{count}")
        for name, count in costs.items():
            world.inventory[actor, name] -= count
        for name, count in products.items():
            world.inventory[actor, name] += count
            world.resource_provenance[actor, name] = {
                "source": "forge", "actor": actor, "line": line, "consumes": dict(costs),
            }
    elif stmt.kind in ("draw", "transfer", "discard"):
        material, count, actor = stmt.args[:3]
        key = actor, material
        record = {"actor": actor, "line": line, "source": stmt.kind}
        if stmt.kind == "draw":
            if material not in world.sources:
                raise ProgramError(f"line {line}: undeclared-source: {material}")
            source = world.sources[material]
            if source["drawn"] + count > source["budget"]:
                raise ProgramError(f"line {line}: source-budget-exceeded: {material}")
            source["drawn"] += count
            world.inventory[key] += count
            record.update(source="source", budget=source["budget"])
        else:
            if world.inventory[key] < count:
                raise ProgramError(f"line {line}: unbacked-{stmt.kind}: {actor} lacks {material} x{count}")
            world.inventory[key] -= count
            if stmt.kind == "transfer":
                key = stmt.args[3], material
                world.inventory[key] += count
            else:
                entry["discarded"] = {"actor": actor, "material": material, "count": count}
        world.resource_provenance[key] = record
    elif stmt.kind == "emit":
        entry["event"], = stmt.args
        checker.queue.append(entry["event"])
    elif stmt.kind == "log":
        entry["message"] = _decode(stmt.args[0])
    if "error" in entry:
        entry["error"] = replace(entry["error"], **_position(checker.source, stmt))
        world.errors.append(entry["error"])
        proposal.reasons.append(str(entry["error"]))
    world.log.append(entry)


def _deliver(world, events, witnesses, backing, numbered_instances, checker, provider):
    if checker.delivering:
        return
    checker.delivering = True
    try:
        with checker.in_module(None):
            while checker.queue:
                batch, checker.queue = checker.queue, []
                for name in batch:
                    if name in checker.handlers:
                        _execute(checker.handlers[name], world, events, witnesses, backing,
                                 numbered_instances, checker, provider, env=checker.program_env.copy())
    finally:
        checker.delivering = False


def _decode(literal):
    return json.loads(literal.replace("\r", r"\r").replace("\n", r"\n"))


def _draws_rng(expr):
    if expr[0] == "list":
        return any(_draws_rng(item) for item in expr[2])
    return expr[0] == "rng" or any(_draws_rng(child) for child in expr[2:] if isinstance(child, tuple))


def _required_layer(body, procs):
    required, cause = "L3", "log"
    pending = [body]
    visited = set()
    while pending:
        for stmt in _walk_body(pending.pop()):
            kind = stmt.kind
            if kind in (*_DECLARATIONS, "opposes"):
                return "L1", kind
            if kind == "let" and _draws_rng(stmt.args[1]):
                required, cause = "L2", "rng"
            if kind == "call" and any(_draws_rng(expr) for expr in stmt.args[1]):
                required, cause = "L2", "rng"
            if kind == "call" and stmt.args[0] in procs:
                name = stmt.args[0]
                if name not in visited:
                    visited.add(name)
                    pending.append(procs[name].args[-1])
            elif kind not in ("log", "let", "view", "if", "tick", "repeat", "setup", "hold"):
                required, cause = "L2", kind
    return required, cause


def _execute_amend(stmt, world, events, witnesses, backing, numbered_instances, checker, provider, borrows):
    context = events, witnesses, backing, numbered_instances, checker, provider, borrows
    line = stmt.line
    patch = _patch(stmt)
    header, body = stmt.args[-2:]
    if patch.id in world.patches:
        raise ProgramError(f"line {line}: repeated patch {patch.id}")
    required, cause = _required_layer(body, checker.procs)
    if patch.layer == "L0":
        error = VerifyError("layer-violation:", patch.id, "L0 is not amendable from inside")
        error = replace(error, **_position(checker.source, stmt, stmt.start + len(header)))
        world.errors.append(error)
        patch.reasons.append(str(error))
    elif patch.layer > required:
        code = "declaration-in-amend:" if required == "L1" else "insufficient-layer:"
        error = VerifyError(code, patch.id, f"{cause} requires {required}, declared {patch.layer}",
                            **_position(checker.source, stmt, stmt.start + len(header)))
        world.errors.append(error)
        patch.reasons.append(str(error))
    elif patch.evidence:
        error, patch.evidence_ids = verify(
            patch.id, patch.actor, patch.evidence, max(2, world.gate or 2) if patch.layer == "L1" else 1,
            world, witnesses, events, backing or {}, limits=checker.limits,
        )
        if error:
            error = replace(error, **_position(checker.source, stmt, stmt.start + len(header)))
            patch.reasons.append(str(error))
    elif patch.layer == "L1":
        error = VerifyError("missing-evidence:", patch.id, "L1 amendment requires evidence",
                            **_position(checker.source, stmt, stmt.start + len(header)))
        patch.reasons.append(str(error))

    if not patch.reasons:
        try:
            patch_namespaces = copy(checker.namespaces)
            patch_namespaces.oppositions = deepcopy(checker.namespaces.oppositions)
            additions = [child for child in body if child.kind in ("actor", "rule", "world", "proc")]
            patch_namespaces.declarations = checker.namespaces.declarations.copy()
            for child in additions:
                key = child.kind, child.args[0]
                if key in patch_namespaces.declarations:
                    raise TypeError(f"line {child.line}: repeated {child.kind} {child.args[0]}")
                patch_namespaces.declarations[key] = checker.module, child.exported
            patch_checker = _Checker((*checker.procs.values(), *additions), checker.source, patch_namespaces)
            patch_checker.handlers = checker.handlers
            patch_checker.queue = checker.queue.copy()
            patch_checker.program_env = checker.program_env
            patch_checker.module = checker.module
            for child in additions:
                if child.kind == "proc" and child.args[0] in checker.rules:
                    raise TypeError(f"line {child.line}: repeated proc {child.args[0]}")
            patch_checker.rules.update(checker.rules)
            patch_checker.actors.update(checker.actors)
            patch_checker.gate = checker.gate
            patch_checker.economy = deepcopy(checker.economy)
            for child in _walk_body(body):
                if child.kind in ("setup", "hold"):
                    raise TypeError(f"line {child.line}: hold-in-amend: {child.kind}")
            for child in body:
                if child.kind == "opposes":
                    patch_checker.namespaces.declare_opposition(child, checker.source)
            patch_checker.declare_economy(body, amend=True)
            body = tuple(child for child in body if child.kind not in (*_DECLARATIONS, "opposes"))
            patch_checker.limits = checker.limits
            with _diagnostics(checker.source, body):
                patch_checker.check(body, world.inventory.copy(),
                                    checker.snapshots[id(stmt)][1].copy(), "amend")
            trial = deepcopy(world)
        except TypeError as error:
            patch.reasons.append(str(error))
        else:
            try:
                with _diagnostics(checker.source, body):
                    _install_economy(trial, patch_checker)
                    _execute(body, trial, events, witnesses, backing, numbered_instances,
                             patch_checker, provider, borrows)
            except (ProgramError, json.JSONDecodeError) as error:
                patch.reasons.append(str(error))
            patch.reasons.extend(str(error) for error in trial.errors[len(world.errors):])
    if patch.reasons:
        patch.status = "quarantined"
    else:
        world.snapshots[patch.id] = {name: deepcopy(getattr(world, name))
                                     for name in ("inventory", "proposals", "facts", "errors", "log",
                                                  "fact_provenance", "resource_provenance", "rng_state", "rng_log", "usage",
                                                  "sources", "worth", "recipes", "gate", "tick_count")}
        checker.namespaces.declarations = patch_namespaces.declarations
        checker.namespaces.oppositions = patch_namespaces.oppositions
        checker.procs = patch_checker.procs
        checker.author_effects = patch_checker.author_effects
        checker.forges = patch_checker.forges
        checker.rules = patch_checker.rules
        checker.actors = patch_checker.actors
        checker.gate = patch_checker.gate
        checker.economy = patch_checker.economy
        _install_economy(world, checker)
        _execute(body, world, *context)
        patch.status = "promoted"
    world.patches[patch.id] = patch
    record = {"id": patch.id, "layer": patch.layer, "actor": patch.actor,
              "origin": patch.origin, "status": patch.status, "reasons": list(patch.reasons)}
    world.patch_log.append(record)
    world.log.append({"line": line, "statement": header, **record})


def _install_economy(world, checker):
    world.gate = checker.gate
    world.worth.update(checker.economy["worth"])
    world.recipes.update(checker.economy["recipe"])
    for material, budget in checker.economy["source"].items():
        world.sources.setdefault(material, {"budget": budget, "drawn": 0})


def _execute_program(world, checker, events, witnesses, backing, numbered_instances, provider):
    _install_economy(world, checker)
    if provider is None:
        provider = MockProvider()
    context = (_normalize_registry(events), _normalize_registry(witnesses),
               _normalize_backing(backing), set(numbered_instances), checker, provider)
    for owner, setup in checker.namespaces.setups:
        with checker.in_module(owner):
            _execute((setup,), world, *context)
    _execute(checker.namespaces.ordered[None], world, *context, env=checker.program_env)
    _deliver(world, *context)
    return world


def run(source, *, witnesses=(), events=(), backing=None, numbered_instances=(), provider=None, modules=None, limits=None):
    """backing maps a target to an attested source ID. Numbered IDs require five proofs."""
    _, checker = _checked_program(source, modules, limits=limits)
    return _execute_program(World(), checker, events, witnesses, backing, numbered_instances, provider)


def resume(world, source, *, witnesses=(), events=(), backing=None, numbered_instances=(), provider=None,
           modules=None, limits=None):
    """Type-check and execute a fragment as a continuation of an existing world; mutates and returns world."""
    _, checker = _checked_program(source, modules, world=world, limits=limits)
    return _execute_program(world, checker, events, witnesses, backing, numbered_instances, provider)
