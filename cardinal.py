"""Cardinal v0. Each run starts a fresh world and returns it on acceptance."""
import hashlib
import json
import operator
import re
import sys
from collections import ChainMap, Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import islice, repeat
from types import MappingProxyType
from typing import NamedTuple
from contextlib import contextmanager, nullcontext
from copy import copy, deepcopy
from dataclasses import dataclass, field, replace

__all__ = (
    "run", "resume", "typecheck", "definition_hashes", "required_capabilities",
    "language_version", "format_diagnostic",
    "World", "Proposal", "Patch", "ADT", "VerifyError",
    "ProgramError", "TypeError", "LimitError", "CapabilityError", "GenerationError",
    "GenerationProvider", "MockProvider",
)

ID = r"[A-Za-z_](?:[A-Za-z0-9_]|-[A-Za-z_])*"
_ECONOMY = ("recipe", "worth", "source")
_LAWS = (*_ECONOMY, "gate")
_DECLARATIONS = ("world", "actor", "rule", "proc", "func", "type", *_LAWS)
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


class CapabilityError(ProgramError):
    """The host did not grant every capability required by the program."""


LANGUAGE_VERSION = (10, 0)
_EFFECT_BY_KIND = {
    "author": "author", "narrate": "author", "invent": "author",
    "forge": "forge", "transfer": "forge", "discard": "forge", "draw": "forge",
    "propose": "propose", "promote": "promote", "revive": "promote",
    "retract": "promote", "quarantine": "promote", "enact": "promote",
}
_EFFECTS = frozenset(_EFFECT_BY_KIND.values()) | {"rng"}
_PROOF_CAPABILITY = {"witness": "witnesses", "log_ref": "events", "backing": "backing"}
_CAPABILITIES = frozenset(_PROOF_CAPABILITY.values()) | {"generation"}


def _validated_names(names, allowed, category, line):
    seen = set()
    for name in names:
        if name not in allowed:
            raise TypeError(f"line {line}: unknown-{category}: {name}")
        if name in seen:
            raise TypeError(f"line {line}: repeated-{category}: {name}")
        seen.add(name)
    return seen

_SCALARS = ("int", "bool", "str")


def language_version():
    return ".".join(map(str, LANGUAGE_VERSION))


DEFAULT_LIMITS = {"steps": 100000, "author": 1000, "evidence": 100000}


def _validate_limit(key, value):
    if key not in DEFAULT_LIMITS:
        raise TypeError(f"invalid-limit: unknown counter {key}")
    if type(value) is not int or value <= 0:
        raise TypeError(f"invalid-limit: {key} requires a positive integer")


def _charge(world, limits, counter, amount=1, *, line=None):
    world.usage[counter] += amount
    if world.usage[counter] > limits[counter]:
        raise LimitError(f"limit-exceeded: {counter} exceeded {limits[counter]}", line=line)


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


def _same_value(left, right):
    if type(left) is not type(right):
        return False
    if isinstance(left, (list, tuple)):
        return len(left) == len(right) and all(_same_value(a, b) for a, b in zip(left, right))
    return left == right


@dataclass(frozen=True, eq=False)
class ADT:
    name: str
    ctor: str
    fields: tuple

    def __eq__(self, other):
        if not isinstance(other, ADT) or (self.name, self.ctor) != (other.name, other.ctor):
            return False
        left, right = dict(self.fields), dict(other.fields)
        return left.keys() == right.keys() and all(_same_value(v, right[k]) for k, v in left.items())

    def get(self, field):
        value = dict(self.fields)[field]
        return list(value) if isinstance(value, tuple) else value


@dataclass
class Proposal:
    expression: str
    actor: str
    line: int
    status: str = "proposed"
    evidence: tuple = ()
    reasons: list = field(default_factory=list)
    value: int | bool | str | ADT | list[int | bool | str | ADT] | None = None
    origin: str = "propose"
    generated: bool = False
    provider: str | None = None
    material_mentions: tuple = ()
    generation_failed: bool = False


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
    definition_changes: tuple = ()


def _rng_draw_counts(rng_log):
    return Counter(entry["seed"] for entry in rng_log)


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
    numbered_instances: tuple = ()
    oppositions: dict = field(default_factory=dict)
    rule_dependencies: dict = field(default_factory=dict)
    rule_definitions: dict = field(default_factory=dict)
    gate: int | None = None
    worth: dict = field(default_factory=dict)
    usage: dict = field(default_factory=lambda: dict.fromkeys(DEFAULT_LIMITS, 0))
    tick_count: int = 0
    rng_draw_counts: Counter = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        self.rng_draw_counts = _rng_draw_counts(self.rng_log)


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


def _validate_claim(claim):
    if type(claim) in (int, bool, str):
        return
    if (not isinstance(claim, dict) or set(claim) - {"ctor", "fields"}
            or type(claim.get("ctor")) is not str or type(claim.get("fields", {})) is not dict):
        raise ValueError("invalid claim binding")
    for key, value in claim.get("fields", {}).items():
        if type(key) is not str:
            raise ValueError("invalid claim field")
        if isinstance(value, dict):
            _validate_claim(value)
        elif isinstance(value, list):
            if any(type(v) not in (str, bool, int) or type(v) is not type(value[0]) for v in value):
                raise ValueError("invalid claim list")
        elif type(value) not in (str, bool, int):
            raise ValueError("invalid claim value")


def _claim_matches(pattern, value):
    if isinstance(pattern, dict):
        if not isinstance(value, ADT) or value.ctor != pattern["ctor"]:
            return False
        fields = dict(value.fields)
        return fields.keys() == pattern.get("fields", {}).keys() and all(k in fields and _claim_matches(v, value.get(k))
                   for k, v in pattern.get("fields", {}).items())
    return _same_value(pattern, value)


def _normalize_binding(binding):
    """A registry binding is None (unbound) or a dict with a required
    ``about`` tuple of target IDs and optional expression, claim and registrar fields."""
    if not isinstance(binding, dict):
        raise ValueError("missing-registrar: expected a registry binding")
    about = binding.get("about")
    if about is None:
        about = ()
    if isinstance(about, str):
        about = (about,)
    # Target IDs are a set for binding; their input order must not reach provenance.
    result = {"about": tuple(sorted(about)), "expression": binding.get("expression")}
    registrar = binding.get("registrar")
    if type(registrar) is not str or not registrar.strip():
        raise ValueError("missing-registrar: supply the authenticated registrar")
    result["registrar"] = registrar
    result["direction"] = binding.get("direction", "supports")
    if result["direction"] not in ("supports", "refutes"):
        raise ValueError("invalid evidence direction")
    if "claim" in binding:
        _validate_claim(binding["claim"])
        result["claim"] = deepcopy(binding["claim"])
    return result


def _normalize_registry(registry):
    """Plain collections register IDs as unbound; a dict maps each ID to
    its binding (see BRIEF_S1.md section 1.1)."""
    result = {}
    if registry is None:
        return result
    if isinstance(registry, dict):
        for key, binding in registry.items():
            result[key] = _normalize_binding(binding)
    else:
        for key in registry:
            raise ValueError("missing-registrar: expected a registry binding")
    return result


def _normalize_backing(backing):
    """backing maps a target name to (source ID, binding). A plain string
    value is an unbound registration; a dict value carries ``source`` plus
    the binding fields."""
    result = {}
    if not backing:
        return result
    for name, value in backing.items():
        if isinstance(value, dict):
            result[name] = (value.get("source", name), _normalize_binding(value))
        else:
            raise ValueError("missing-registrar: expected a backing binding")
    return result


def _binding_error(pid, name, binding, target_expression, value):
    if binding is None or not binding["about"]:
        return VerifyError("unbound-evidence:", pid, f"{name} (no-binding)")
    if pid not in binding["about"]:
        return VerifyError("unbound-evidence:", pid, f"{name} (wrong-subject)")
    expression = binding["expression"]
    if expression is not None and expression != target_expression:
        return VerifyError("unbound-evidence:", pid, f"{name} (expression-mismatch)")
    if "claim" in binding and not _claim_matches(binding["claim"], value):
        return VerifyError("unbound-evidence:", pid, f"{name} (claim-mismatch)")
    return None


class _Environment(dict):
    """Runtime values and structural mentions captured at each let declaration."""
    def __init__(self, values=(), mentions=None):
        super().__init__(values)
        self.mentions = dict(mentions or {})

    def copy(self):
        return _Environment(self, self.mentions)


def _material_mentions(expr, env, columns):
    names = set()
    bindings = getattr(env, "mentions", {})

    def visit(node, shadowed):
        kind, _, value, *args = node
        if kind == "match":
            visit(value, shadowed)
            for pattern, branch in args[0]:
                identifiers = {p[2] for p in _walk_expr(pattern) if p[0] in ("rule", "apply")}
                names.update(identifiers)
                visit(branch, shadowed | identifiers)
            return
        if kind == "rule":
            names.update((value,) if value in shadowed else bindings.get(value, (value,)))
        elif kind == "count" and not _is_query(node, columns):
            for target in (value, args[0]):
                names.add(target if target in shadowed else env.get(target, target))
        elif kind == "call":
            names.add(value)
            if not _is_query(node, columns):
                names.update(re.findall(r"\w+", args[0]))
        elif kind in ("construct", "apply", "listof", "origin", "status"):
            names.add(value)
            if kind == "construct":
                names.update(key for key, _ in args[0])
        elif kind in ("map", "filter", "fold", "field"):
            names.add(args[-1])
        if _is_query(node, columns) and kind != "listof":
            names.add(_call_name(node))
            children = _operands(node)
        else:
            children = _expr_children(node)
        for child in children:
            visit(child, shadowed)

    visit(expr, set())
    return tuple(sorted(names))


def verify(pid, actor, evidence, threshold, world, witnesses, events, backing, *,
           limits=DEFAULT_LIMITS, target_expression=None, target_value=None, require_content=False,
           direction="supports", used=(), records=None):
    if not hasattr(evidence, "__len__"):
        evidence = tuple(evidence)
    _charge(world, limits, "evidence", len(evidence))
    seen = set()
    registrars = set()
    eligible = {}
    for kind, name in evidence:
        resolved = name
        if kind == "material":
            if world.inventory[actor, name] <= 0:
                return VerifyError("missing-evidence:", pid, name), ()
            origin = world.resource_provenance.get((actor, name), {})
            registrars_for_stock = {lot.get("actor", "@setup") for lot in origin.get("lots", [])
                                    if lot["source"] not in ("unknown", "legacy")}
            if len(registrars_for_stock) != 1 or any(
                lot["source"] in ("unknown", "legacy") for lot in origin.get("lots", [])
            ):
                continue
            registrar, = registrars_for_stock
            if target_expression != f'claim("{name} exists")' or target_value != target_expression or direction != "supports":
                continue
            binding = {"registrar": registrar, "about": (pid,), "direction": "supports"}
        else:
            registry = {"backing": backing, "log_ref": events, "witness": witnesses}.get(kind)
            if registry is None:
                return VerifyError("invalid-proof:", pid, kind), ()
            if name not in registry or (kind == "log_ref" and INTERNAL_EVENT.fullmatch(name)):
                return VerifyError("missing-evidence:", pid, name), ()
            binding = registry[name]
            if kind == "backing":
                resolved, binding = binding
            if resolved == actor:
                return VerifyError("self-evidence:", pid, resolved), ()
            error = _binding_error(pid, name, binding, target_expression, target_value)
            if error:
                return error, ()
            registrar = binding["registrar"]
        if registrar == actor:
            return VerifyError("self-evidence:", pid, resolved), ()
        if resolved in seen or resolved in used:
            return VerifyError("duplicate-evidence:", pid, resolved), ()
        seen.add(resolved)
        if binding.get("direction", "supports") != direction or registrar in registrars:
            continue
        if require_content and not binding.get("expression"):
            continue
        if target_value is not None and binding.get("expression") and "claim" not in binding:
            continue
        registrars.add(registrar)
        eligible[resolved] = dict(binding, kind=kind, name=name, value_hash=hashlib.sha256(
            _value_text(target_value).encode()).hexdigest())
    if len(eligible) < threshold:
        return VerifyError("below-threshold:", pid, f"count={len(eligible)} < threshold={threshold}"), ()
    if records is not None:
        records.update(eligible)
    return None, tuple(sorted(eligible))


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
    r'(?P<STRING>"(?:[^"\\]|\\[\s\S])*")|:-|=>|>=|<=|==|!=|[{}()\[\],#+*/%<>-]|.',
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


def _check_digits(digits, source, token):
    host_limit = getattr(sys, "get_int_max_str_digits", lambda: 0)()
    if len(digits) > min(4300, host_limit or 4300):
        raise ProgramError(f"line {token.line}: integer-literal-too-large: too many decimal digits",
                           **_position(source, token))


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
            if kind == "NUM":
                _check_digits(text, source, token)
            if kind == "STRING":
                try:
                    _decode(text).encode("utf-8")
                except UnicodeEncodeError:
                    raise ProgramError(f"line {start_line}: invalid-unicode: surrogate in string",
                                       **_position(source, token)) from None
                except json.JSONDecodeError:
                    raise ProgramError(f"line {start_line}: invalid-string: invalid JSON string",
                                       **_position(source, token)) from None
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
    has_else: bool = False
    repeat_index: str | None = None
    proposal_index: tuple | None = None


class NamedArguments(list):
    """Source order for evaluation, declaration order for rendering."""
    order = ()

    def canonical(self):
        fields = dict(self)
        return [(k, fields[k]) for k in self.order] if self.order else self


_INTRINSICS = frozenset(("len", "rng", "count", "sum", "max", "map", "filter", "fold"))
_POSITIONAL = frozenset(("apply", "call", *_INTRINSICS))


def _positional_call(name, line, args, legacy_string):
    if legacy_string and name != "rng":
        return ("call", line, name, args[0][2])
    if name in ("rng", "len", "sum", "max") and len(args) == 1:
        return (name, line, args[0])
    if name == "count" and len(args) == 2 and all(n[0] == "rule" for n in args):
        return (name, line, args[0][2], args[1][2])
    if name in ("map", "filter", "fold") and len(args) == (3 if name == "fold" else 2) and args[-1][0] == "rule":
        return (name, line, *args[:-1], args[-1][2])
    return ("apply", line, name, args)


class _LocatedExpr(tuple):
    """Keep runtime fault locations outside the semantic AST tuple."""

    @classmethod
    def at(cls, node, token, source):
        expr = cls(node)
        expr.token = token
        expr.source = source
        return expr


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
            try:
                statements.append(self.statement(False))
            except RecursionError as exc:
                raise ProgramError("expression too deeply nested", **_position(self.source, self.current)) from exc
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
            _check_digits(digits, self.source, token)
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
            if op.text in ("/", "%"):
                left = _LocatedExpr.at(left, op, self.source)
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
        while self.current.kind in ("[", "."):
            if self.current.kind == ".":
                if self.tokens[self.index + 1].kind != "IDENT":
                    break
                line = self.current.line
                self.take(".")
                node = ("field", line, node, self.word())
                continue
            token = self.current
            self.take("[")
            node = _LocatedExpr.at(("index", token.line, node, self.expr()), token, self.source)
            self.take("]")
        return node

    def value_type(self):
        token = self.current
        is_list = token.text == "list" and self.tokens[self.index + 1].kind == "["
        if is_list:
            self.word("list")
            self.take("[")
            token = self.current
        if token.text not in _SCALARS and token.kind != "IDENT":
            raise ProgramError(f"line {token.line}: invalid parameter type: {token.text}", **_position(self.source, token))
        annotation = self.word()
        if is_list:
            self.take("]")
            annotation = f"list[{annotation}]"
        return annotation

    def pattern(self):
        token = self.current
        if token.kind == "-":
            self.take("-")
            return ("int", token.line, -int(self.take("NUM")))
        if token.kind == "NUM":
            return ("int", token.line, int(self.take("NUM")))
        if token.kind == "STRING":
            return ("str", token.line, _decode(self.take("STRING")))
        if token.text in ("true", "false"):
            return ("bool", token.line, self.word() == "true")
        name = self.word()
        if self.current.kind != "(":
            return ("rule", token.line, name)
        self.take("(")
        parts = []
        if self.current.kind != ")":
            parts.append(self.pattern())
            while self.current.kind == ",":
                self.take(",")
                parts.append(self.pattern())
        self.take(")")
        return ("apply", token.line, name, tuple(parts))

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
        if name == "listof" and self.current.kind == "IDENT" and self.listof_operand():
            return ("listof", line, self.word())
        if name == "match" and self.current.kind in ("IDENT", "NUM", "STRING", "-", "["):
            # An index or subtraction on the identifier match can also precede
            # a statement block. The first arm arrow distinguishes the two.
            start = self.index
            try:
                subject = self.expr()
                self.take("{")
                pattern = self.pattern()
                self.take("=>")
            except ProgramError:
                self.index = start
            else:
                arms = [(pattern, self.expr())]
                while self.current.kind == ",":
                    self.take(",")
                    pattern = self.pattern()
                    self.take("=>")
                    arms.append((pattern, self.expr()))
                self.take("}")
                return ("match", line, subject, tuple(arms))
        if name in ("origin", "status") and self.current.text == "of":
            self.word("of")
            return _LocatedExpr.at((name, line, self.word()), token, self.source)
        if self.current.kind == "(":
            self.take("(")
            legacy_string = self.current.kind == "STRING" and self.tokens[self.index + 1].kind == ")"
            if self.current.kind == "IDENT" and self.tokens[self.index + 1].kind == ":":
                fields = NamedArguments()
                while True:
                    key = self.word()
                    self.take(":")
                    fields.append((key, self.expr()))
                    if self.current.kind != ",":
                        break
                    self.take(",")
                node = ("construct", line, name, fields)
            elif name == "count" and [t.kind for t in self.tokens[self.index:self.index + 4]] == [
                    "IDENT", ",", "IDENT", ")"]:
                holder = self.word()
                self.take(",")
                node = ("count", line, holder, self.word())
            else:
                exprs = []
                if self.current.kind != ")":
                    exprs.append(self.expr())
                    while self.current.kind == ",":
                        self.take(",")
                        if (name in ("map", "filter", "fold") and self.current.kind == "IDENT"
                                and self.tokens[self.index + 1].kind == ")"):
                            exprs.append(("rule", self.current.line, self.word()))
                        else:
                            exprs.append(self.expr())
                node = _positional_call(name, line, tuple(exprs), legacy_string)
            self.take(")")
            if node[0] == "max":
                node = _LocatedExpr.at(node, token, self.source)
            return node
        if name in ("true", "false"):
            return ("bool", line, name == "true")
        return ("rule", line, name)

    def listof_operand(self):
        # Prefer an existing statement or infix boundary when listof is a bare name.
        following = self.tokens[self.index + 1]
        if following.kind in ("EOF", "}", ")", "]", ",") or following.text == "by":
            return True
        boundaries = {*_DECLARATIONS, *_MODULE_DIRECTIVES, "let", "log", "if", "tick", "repeat",
                      "view", "setup", "hold", "export", "version", "requires", "limits", "on",
                      "emit", "amend", "author", "call", "narrate", "invent", "propose", "promote",
                      "revive", "retract", "quarantine", "enact", "forge", "transfer", "discard",
                      "draw", "opposes", "and", "or", "by", "with", "as", "when", "in", "else"}
        if self.current.text == "by" and self.tokens[self.index + 2].text == "as":
            return False
        return (self.current.text not in boundaries or following.text in boundaries
                or following.kind in ("+", "-", "*", "/", "%", "==", "!=", "<", ">", "<=", ">=", "."))

    def relation_atom(self):
        line = self.current.line
        name = self.word()
        self.take("(")
        args = []
        if self.current.kind != ")":
            while True:
                arg = self.pattern()
                if arg[0] not in ("int", "str", "bool", "rule"):
                    raise ProgramError(f"line {line}: expected variable or literal")
                args.append(arg)
                if self.current.kind != ",":
                    break
                self.take(",")
        self.take(")")
        return ("apply", line, name, tuple(args))

    def derive_block(self):
        self.take("{")
        clauses = []
        while True:
            head = self.relation_atom()
            self.take(":-")
            items = []
            while True:
                negative = self.current.text == "not"
                if negative:
                    self.word("not")
                    item = self.relation_atom()
                else:
                    direct = self.current.kind == "IDENT" and self.tokens[self.index + 1].kind == "("
                    start = self.index
                    item = self.expr()
                    mode = "guard"
                    if direct and item[0] in _POSITIONAL:
                        end = self.index
                        self.index = start
                        try:
                            self.relation_atom()
                            mode = "direct" if self.index == end else "expression-call"
                        except ProgramError:
                            mode = "expression-call"
                        self.index = end
                items.append(("negative" if negative else mode, item))
                if self.current.kind != ",":
                    break
                self.take(",")
            clauses.append((head, tuple(items)))
            if self.current.kind == "}":
                break
        self.take("}")
        return tuple(clauses)

    def names(self):
        names = [self.word()]
        while self.current.kind == ",":
            self.take(",")
            names.append(self.word())
        return tuple(names)

    def statement(self, in_amend):
        first = self.current
        has_else = False
        repeat_index = proposal_index = None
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
        elif kind == "requires":
            args = (self.names(),)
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
        elif kind in ("proc", "func", "call"):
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
                        annotation = self.value_type()
                        items.append((param, annotation))
                    if self.current.kind != ",":
                        break
                    self.take(",")
            self.take(")")
            args = (name, tuple(items))
            if kind == "func":
                self.take(":")
                result = self.value_type()
                self.take("=")
                args += (result, self.expr())
            if kind == "proc":
                author = self.current.text == "author"
                if author:
                    self.word("author")
                clause = ()
                if self.current.text == "effects":
                    self.word("effects")
                    self.take("{")
                    clause = (self.names() if self.current.kind != "}" else (),)
                    self.take("}")
                    if self.current.text == "author":
                        self.word("author")
                        author = True
                self.take("{")
                args += (author, *clause, self.block(first, in_amend))
        elif kind == "type":
            name = self.word()
            self.take("=")
            variants = []
            while True:
                ctor = self.word()
                fields = []
                if self.current.kind == "(":
                    self.take("(")
                    while True:
                        key = self.word()
                        self.take(":")
                        fields.append((key, self.value_type()))
                        if self.current.kind != ",":
                            break
                        self.take(",")
                    self.take(")")
                variants.append((ctor, tuple(fields)))
                if self.current.kind != "|":
                    break
                self.take("|")
            args = (name, tuple(variants))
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
            if self.current.kind == "{":
                args += (self.derive_block(),)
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
            if kind == "repeat" and self.current.text == "as":
                self.word("as")
                repeat_index = self.word()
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
                has_else = True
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
            if self.current.kind == "[":
                self.take("[")
                proposal_index = self.expr()
                self.take("]")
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
                         self.tokens[self.index - 1].end, has_else=has_else,
                         repeat_index=repeat_index, proposal_index=proposal_index)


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
    if kind == "listof":
        return f"listof {value}"
    if kind == "list":
        return "[" + ", ".join(map(render_expr, value)) + "]"
    if kind == "construct":
        fields = ", ".join(f"{k}: {render_expr(v)}" for k, v in args[0].canonical())
        return f"{value}({fields})"
    if kind == "match":
        arms = ", ".join(f"{render_expr(p)} => {render_expr(e)}" for p, e in args[0])
        return f"match {render_expr(value)} {{ {arms} }}"
    if kind == "field":
        return f"{render_expr(value)}.{args[0]}"
    if kind == "index":
        return f"{render_expr(value)}[{render_expr(args[0])}]"
    if kind == "apply":
        return f"{value}({', '.join(map(render_expr, args[0]))})"
    if kind in ("map", "filter", "fold"):
        operands = [render_expr(expr) for expr in (value, *args[:-1])]
        return f"{kind}({', '.join([*operands, args[-1]])})"
    if kind in ("len", "rng", "sum", "max"):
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


_DEFINITION_KINDS = ("proc", "rule", "recipe", "func", "type")


def _definition_block(body, funcs=()):
    return " ".join(("{", *(_definition_statement(stmt, funcs) for stmt in body), "}"))


def _literal_text(literal):
    return json.dumps(_decode(literal), ensure_ascii=False)


def _definition_statement(stmt, funcs=()):
    kind, a = stmt.kind, stmt.args
    if stmt.exported:
        return "export " + _definition_statement(replace(stmt, exported=False), funcs)
    if kind in _DEFINITION_KINDS:
        return _definition_text(stmt, funcs)
    if kind in ("world", "actor"):
        return f"{kind} {a[0]}"
    if kind == "gate":
        return f"gate threshold {a[1]}"
    if kind == "source":
        return f"source {a[0]} budget {a[1]}"
    if kind == "worth":
        return f"worth {a[0]} = {a[1]}"
    if kind == "opposes":
        return f"opposes {render_expr(a[0])}, {render_expr(a[1])}"
    if kind == "hold":
        return f"hold {a[0]} {a[1]} x{a[2]}"
    if kind == "on":
        return f"on {a[0]} {_definition_block(a[1], funcs)}"
    if kind in ("propose", "invent"):
        suffix = f"[{render_expr(stmt.proposal_index)}]" if stmt.proposal_index else ""
        return f"{kind} {render_expr(a[0])} by {a[1]} as {a[2]}{suffix}"
    if kind in ("promote", "revive", "retract"):
        minimum = "" if a[1] is None else " >= " + render_expr(a[1])
        proofs = ", ".join(f"{p}(#{n})" if p == "log_ref" else f"{p}({n})" for p, n in a[2])
        return f"{kind} {a[0]} when evidence{minimum} with {proofs}"
    if kind == "quarantine":
        return f"quarantine {a[0]} because {_literal_text(a[1])}"
    if kind == "forge":
        return f"forge {a[0]} by {a[1]}"
    if kind == "transfer":
        return f"transfer {a[0]} x{a[1]} from {a[2]} to {a[3]}"
    if kind == "discard":
        return f"discard {a[0]} x{a[1]} by {a[2]}"
    if kind == "draw":
        return f"draw {a[0]} x{a[1]} from source by {a[2]}"
    if kind in ("enact", "emit"):
        return f"{kind} {a[0]}"
    if kind in ("log", "narrate"):
        return f"{kind} {_literal_text(a[0])}"
    if kind == "let":
        return f"let {a[0]} = {render_expr(a[1])}"
    if kind == "call":
        return f"call {a[0]}({', '.join(map(render_expr, a[1]))})"
    if kind == "if":
        branch = f"if {render_expr(a[0])} {_definition_block(a[1], funcs)}"
        return branch + (" else " + _definition_block(a[2], funcs) if stmt.has_else else "")
    if kind == "view":
        return f"view {a[0]} {a[1]} as {a[2]} in {_definition_block(a[3], funcs)}"
    if kind in ("tick", "setup", "author"):
        return kind + " " + _definition_block(a[0], funcs)
    if kind == "repeat":
        binding = f" as {stmt.repeat_index}" if stmt.repeat_index else ""
        return f"repeat {render_expr(a[0])}{binding} {_definition_block(a[1], funcs)}"
    raise ProgramError(f"unsupported definition body statement: {kind}")


def _definition_text(stmt, funcs=()):
    name, *args = stmt.args
    if stmt.kind == "type":
        variants = []
        for ctor, fields in args[0]:
            params = ", ".join(f"{key}: {annotation}" for key, annotation in fields)
            variants.append(f"{ctor}({params})" if fields else ctor)
        return f"type {name} = " + " | ".join(variants)
    if stmt.kind == "rule":
        text = f"rule {name} {_literal_text(args[0])}"
        if len(args) == 1:
            return text
        clauses = []
        for head, items in args[1]:
            body = ", ".join(("not " if mode == "negative" else "") +
                             render_expr(_atom_literals(item) if mode == "direct" and item[0] == "apply" and item[2] not in funcs else item)
                             for mode, item in items)
            clauses.append(f"{render_expr(head)} :- {body}")
        return text + " { " + "; ".join(clauses) + " }"
    if stmt.kind == "func":
        params, result, body = args
        signature = ", ".join(f"{param}: {annotation}" for param, annotation in params)
        return f"func {name}({signature}) : {result} = {render_expr(body)}"
    if stmt.kind == "proc":
        params, author, *clause, body = args
        signature = ", ".join(f"{param}: {annotation}" for param, annotation in params)
        annotation = "author " if author else ""
        if clause:
            atoms = ", ".join(sorted(clause[0]))
            annotation += "effects {" + (" " + atoms if atoms else "") + " } "
        return f"proc {name}({signature}) " + annotation + _definition_block(body)
    if stmt.kind == "recipe":
        def resources(side):
            return ", ".join(f"{m} x{n}" for m, n in sorted(args[0][side].items()))
        return f"recipe {name} consumes {resources('consumes')} produces {resources('produces')}"
    raise ProgramError(f"unsupported definition: {stmt.kind}")


def _classify_definitions(statements, known=None):
    hashes = {}
    records = {} if known is None else known.copy()
    funcs = {s.args[0] for s in statements if s.kind == "func"}
    funcs.update(name for kind, name, _ in records.values() if kind == "func")
    for stmt in statements:
        if stmt.kind in _DEFINITION_KINDS:
            key = stmt.kind, stmt.args[0]
            # JSON permits escaped lone surrogates, which have no UTF-8 encoding.
            form = re.sub(r"[\ud800-\udfff]", lambda m: f"\\u{ord(m[0]):04x}", _definition_text(stmt, funcs))
            digest = hashlib.sha256(form.encode("utf-8")).hexdigest()
            record = (*key, form)
            if records.setdefault(digest, record) != record:
                raise ProgramError(f"definition-hash-collision: {digest}")
            hashes[key] = digest
    return hashes, records


_BINARY = {"+": operator.add, "-": operator.sub, "*": operator.mul,
           "<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge,
           "==": operator.eq, "!=": operator.ne}


def _freeze(value):
    return tuple(value) if isinstance(value, list) else value


def _match_pattern(pattern, subject, bindings, ctors):
    kind, _, name, *args = pattern
    if kind == "rule":
        if name == "_":
            return True
        if isinstance(subject, ADT) and ctors.get(name) == (subject.name, ()):
            return name == subject.ctor
        bindings[name] = subject
        return True
    if kind == "apply":
        return (isinstance(subject, ADT) and subject.ctor == name and
                all(_match_pattern(p, subject.get(k), bindings, ctors)
                    for p, (k, _) in zip(args[0], ctors[name][1])))
    return type(subject) is type(name) and subject == name


_WORKER_KINDS = frozenset(("int", "bool", "str", "rule", "count", "origin", "status",
                           "field", "construct", "match", "apply", "list", "len", "index",
                           "un", "bin", "map", "filter", "fold", "sum", "max"))


def _certified(exprs, checker):
    pending = list(exprs)
    visited = set()
    while pending:
        for node in _walk_expr(pending.pop()):
            kind = node[0]
            if kind not in _WORKER_KINDS or _is_query(node, checker.columns):
                return False
            if kind in ("apply", "map", "filter", "fold"):
                name = node[2] if kind == "apply" else node[-1]
                if name not in checker.funcs:
                    return False
                if name not in visited:
                    visited.add(name)
                    pending.append(checker.funcs[name].args[-1])
    return True


class _ProposalView(NamedTuple):
    status: str
    origin: str
    actor: str
    provider: str | None
    line: int
    evidence: tuple


@dataclass(frozen=True)
class _WorkerSnapshot:
    inventory: MappingProxyType
    proposals: MappingProxyType
    resource_provenance: MappingProxyType

    @classmethod
    def capture(cls, world):
        proposals = {k: _ProposalView(p.status, p.origin, p.actor, p.provider, p.line,
                                      tuple(p.evidence)) for k, p in world.proposals.items()}
        provenance = {k: MappingProxyType({field: record[field]
                                            for field in ("source", "actor", "line") if field in record})
                      for k, record in world.resource_provenance.items()}
        return cls(MappingProxyType(world.inventory.copy()), MappingProxyType(proposals),
                   MappingProxyType(provenance))


@dataclass
class _WorkerEvaluation:
    funcs: MappingProxyType
    ctors: MappingProxyType
    remaining: int
    charges: list = field(default_factory=list)
    columns = frozenset()

    def charge(self, line, amount=1):
        self.charges.append((line, amount))
        self.remaining -= amount
        if self.remaining < 0:
            # Commit replays this event through _charge to produce the real diagnostic.
            raise LimitError("worker step budget exhausted", line=line)


class _UnitResult(NamedTuple):
    ordinal: int
    value: object
    charges: tuple
    error: ProgramError | None


def _compute_element(ordinal, expr, snapshot, borrows, env, worker, entry_line):
    try:
        if entry_line is not None:
            worker.charge(entry_line)
        value = evaluate(expr, snapshot, borrows, env, checker=worker)
    except ProgramError as error:
        return _UnitResult(ordinal, None, tuple(worker.charges), error)
    return _UnitResult(ordinal, value, tuple(worker.charges), None)


def _commit_unit(results, world, limits):
    values = []
    pending = {}
    for result in results:
        if result.ordinal < len(values) or result.ordinal in pending:
            raise RuntimeError("duplicate unit result")
        pending[result.ordinal] = result
        while len(values) in pending:
            current = pending.pop(len(values))
            for line, amount in current.charges:
                _charge(world, limits, "steps", amount, line=line)
            if current.error is not None:
                raise current.error
            values.append(current.value)
    if pending:
        raise RuntimeError("missing unit result")
    return values


def _worker_snapshot(checker, world):
    if checker.worker_snapshot is None:
        checker.worker_snapshot = _WorkerSnapshot.capture(world)
    return checker.worker_snapshot


def _run_unit(tasks, world, borrows, checker, entry_line=None):
    snapshot = _worker_snapshot(checker, world)
    borrows = MappingProxyType(dict(borrows or {}))
    funcs = MappingProxyType(checker.funcs.copy())
    ctors = MappingProxyType(checker.ctors.copy())

    def arguments():
        for ordinal, (expr, env) in enumerate(tasks):
            fixed_env = MappingProxyType({k: _freeze(v) for k, v in (env or {}).items()})
            remaining = checker.limits["steps"] - world.usage["steps"]
            worker = _WorkerEvaluation(funcs, ctors, remaining)
            yield ordinal, expr, snapshot, borrows, fixed_env, worker, entry_line

    def results():
        args = arguments()
        if checker.executor is None:
            for task in args:
                yield _compute_element(*task)
            return

        # Bound speculation even when an early ordinal exhausts the step budget.
        while batch := list(islice(args, checker.unit_batch_size)):
            futures = [checker.executor.submit(_compute_element, *task) for task in batch]
            # Surface unexpected worker failures even beyond a language-error prefix.
            completed = [future.result() for future in futures]
            yield from completed

    return _commit_unit(results(), world, checker.limits)


def _unit_enabled(world, checker, condition):
    return checker is not None and not condition and not isinstance(world, _WorkerSnapshot)


def _evaluate_group(exprs, world, borrows, env, condition, checker):
    if exprs and _unit_enabled(world, checker, condition) and _certified(exprs, checker):
        return _run_unit(((expr, env) for expr in exprs), world, borrows, checker)
    return [evaluate(expr, world, borrows, env, condition=condition, checker=checker)
            for expr in exprs]


_RNG_SEED_BOUND = 10 ** 4300


def _words(integer):
    return max(1, (integer.bit_length() + 63) // 64)


def evaluate(node, world, borrows=None, env=None, *, condition=False, checker=None):
    kind, line, value, *args = node

    def child(expr):
        return evaluate(expr, world, borrows, env, condition=condition, checker=checker)

    def charge(amount=1):
        if isinstance(checker, (_WorkerEvaluation, _ClauseEvaluation)):
            checker.charge(line, amount)
        else:
            # Condition limits belong to the enclosing statement (via _diagnostics).
            _charge(world, checker.limits if checker else DEFAULT_LIMITS, "steps", amount,
                    line=None if condition else line)

    def fault(message, **position):
        if isinstance(checker, _WorkerEvaluation) and isinstance(node, _LocatedExpr):
            position = _position(node.source, node.token)
        return ProgramError(f"line {line}: {message}", **position)

    def invoke(name, values):
        _, params, _, body = checker.funcs[name].args
        bindings = {param: arg for (param, _), arg in zip(params, values)}
        return evaluate(body, world, env=bindings, condition=condition, checker=checker)

    if checker and _is_query(node, checker.columns):
        value = _call_name(node)
        values = () if kind == "listof" else tuple(child(e) for e in _operands(node))
        rows = _relations(checker, world, line)[value]
        if kind == "listof":
            if len(checker.columns[value]) > 1:
                return sorted(map(_value_text, rows.values()))
            return [row[0] for row in sorted(rows.values(), key=lambda r: _value_text(r[0]))]
        return _row_key(values) in rows
    if kind == "field":
        return child(value).get(args[0])
    if kind == "construct":
        name, fields = checker.ctors[value]
        values = {k: _freeze(child(e)) for k, e in args[0]}
        return ADT(name, value, tuple((k, values[k]) for k, _ in fields))
    if kind == "match":
        charge()
        subject = child(value)
        for pattern, expr in args[0]:
            bindings = {}
            if _match_pattern(pattern, subject, bindings, checker.ctors):
                return evaluate(expr, world, borrows, ChainMap(bindings, env or {}),
                                condition=condition, checker=checker)
    if kind == "apply":
        values = _evaluate_group(args[0], world, borrows, env, condition, checker)
        charge()
        return invoke(value, values)
    if kind in ("map", "filter", "fold", "sum", "max"):
        items = child(value)
        if kind == "max" and not items:
            raise fault("empty-max: max of empty list", line=line)
        result = child(args[0]) if kind == "fold" else 0
        if kind in ("map", "filter"):
            result = []
        elif kind == "max":
            result = items[0]
        if (items and kind in ("map", "filter") and _unit_enabled(world, checker, condition)
                and _certified((node,), checker)):
            _, params, _, body = checker.funcs[args[0]].args
            tasks = ((body, {params[0][0]: item}) for item in items)
            values = _run_unit(tasks, world, None, checker, entry_line=line)
            return values if kind == "map" else [item for item, keep in zip(items, values) if keep]
        for item in items:
            if kind in ("sum", "max") and type(item) is int:
                charge(max(_words(result), _words(item)))
            else:
                charge()
            if kind == "map":
                result.append(invoke(args[0], (item,)))
            elif kind == "filter":
                if invoke(args[0], (item,)):
                    result.append(item)
            elif kind == "fold":
                result = invoke(args[1], (result, item))
            elif kind == "sum":
                result += item
            else:
                result = max(result, item)
        return result
    if kind == "rule" and borrows and value in borrows:
        return world.inventory[borrows[value]]
    if kind == "rule" and env and value in env:
        bound = env[value]
        return list(bound) if isinstance(checker, _WorkerEvaluation) and isinstance(bound, tuple) else bound
    if kind == "rule" and checker and value in checker.ctors:
        return ADT(checker.ctors[value][0], value, ())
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
            raise fault(f"proposal unavailable: {value}")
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
        return _evaluate_group(value, world, borrows, env, condition, checker)
    if kind in ("len", "index"):
        items = child(value)
        if kind == "len":
            return len(items)
        index = child(args[0])
        if not 0 <= index < len(items):
            raise fault(f"list-index: {index} outside length {len(items)}")
        return items[index]
    if kind == "rng":
        seed = child(value)
        charge(_words(seed))
        if abs(seed) >= _RNG_SEED_BOUND:
            raise fault("integer-too-large: rng seed")
        try:
            key = str(seed)
        except ValueError as exc:
            raise fault("integer-too-large: rng seed") from exc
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
        world.rng_draw_counts[seed] += 1
        draw = world.rng_draw_counts[seed]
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
    if kind == "un":
        left = child(args[0])
        if value != "not" and _words(left) > 1:
            charge(_words(left) - 1)
        return not left if value == "not" else -left
    if value == "and":
        return child(args[0]) and child(args[1])
    if value == "or":
        return child(args[0]) or child(args[1])
    left, right = _evaluate_group(args, world, borrows, env, condition, checker)
    if type(left) is int and type(right) is int:
        a, b = _words(left), _words(right)
        work = a * b if value in ("*", "/", "%") else max(a, b)
        if work > 1:
            charge(work - 1)
    if value in ("/", "%"):
        if right == 0:
            raise fault("division by zero")
        quotient = abs(left) // abs(right)
        if (left < 0) != (right < 0):
            quotient = -quotient
        return quotient if value == "/" else left - quotient * right
    if value == "+" and isinstance(left, str):
        charge(len(left) + len(right))
    if value == "+" and isinstance(left, list):
        for _ in range(len(left) + len(right)):
            charge()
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


def _declaration_candidates(body):
    for stmt in body:
        yield stmt
        if stmt.kind == "if":
            for branch in stmt.args[1:]:
                for child in _declaration_candidates(branch):
                    if child.kind in ("func", "type") or child.kind == "rule" and len(child.args) == 3:
                        yield child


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
    except RecursionError as exc:
        item = statements[0] if statements else next(_tokens(source))
        raise ProgramError("expression too deeply nested", **_position(source, item)) from exc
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
        self.opposition_statements = []
        self.imports = {}
        self.declarations = {}
        self.setups = []
        self.ordered = {}
        self._resolve(None, statements, modules or {})

        seen_names = {}
        for owner, body in self.ordered.items():
            for stmt in _declaration_candidates(body):
                if stmt.kind not in _DECLARATIONS:
                    continue
                name = stmt.args[0]
                key = (stmt.kind, name) if stmt.kind in _LAWS else name
                if len(self.ordered) > 1 and key in seen_names:
                    if stmt.kind == "type":
                        raise TypeError(f"line {stmt.line}: repeated-type: {name}",
                                        **_position(self.sources[owner], stmt))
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
                    if child is not stmt and (child.kind in (*_MODULE_DIRECTIVES, "limits", "requires", "on")
                                              or child.kind == "opposes" and id(child) not in patch_oppositions):
                        raise TypeError(f"line {child.line}: {child.kind} is only allowed at top level",
                                        **_position(source, child))
                if kind == "opposes":
                    self.opposition_statements.append((owner, stmt))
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


# Internal spelling distinguishes the empty literal from a user-defined type named never.
_EMPTY_LIST = "list[<never>]"


def _matches(expected, actual):
    return expected == actual or (actual == _EMPTY_LIST and expected.startswith("list["))


_EDB = {"fact": ("str",), "proposal": ("str", "str", "str"),
        "stock": ("str", "str", "int"), "consumes": ("str", "str", "int"),
        "produces": ("str", "str", "int")}


def _call_name(node):
    return node[0] if node[0] in _INTRINSICS else node[2]


def _is_query(node, columns):
    return node[0] == "listof" or node[0] in _POSITIONAL and _call_name(node) in columns


def _operands(node):
    kind, line = node[:2]
    if kind == "call":
        return (("str", line, node[3]),)
    if kind == "count":
        return tuple(("rule", line, arg) for arg in node[2:])
    if kind in ("map", "filter", "fold"):
        return (*node[2:-1], ("rule", line, node[-1]))
    if kind in _INTRINSICS:
        return node[2:]
    return node[3]


def _atom_literals(atom):
    if atom[0] != "apply":
        return atom
    args = tuple(("int", n[1], -n[3][2]) if n[0] == "un" and n[2] == "-" and n[3][0] == "int"
                 else n for n in atom[3])
    return (*atom[:3], args)


def _columns(checker, name, line):
    if name in checker.ctors:
        checker.require_visible("type", checker.ctors[name][0], line)
        if not checker.columns[name]:
            raise TypeError(f"line {line}: rule-arity: {name}")
    elif name not in _EDB:
        checker.require_visible("rule", name, line)
    if name not in checker.columns:
        raise TypeError(f"line {line}: unknown-relation: {name}")
    return checker.columns[name]


def _guard_calls(node, funcs):
    """Resolve the legacy single-string call syntax in the pure guard language."""
    kind, line, value, *args = node
    if kind == "call" and value in funcs:
        return ("apply", line, value, _operands(node))
    if kind == "apply":
        return (kind, line, value, tuple(_guard_calls(arg, funcs) for arg in args[0]))
    if kind == "list":
        return (kind, line, tuple(_guard_calls(arg, funcs) for arg in value))
    if kind in ("match", "construct"):
        return node
    return (kind, line, *(_guard_calls(arg, funcs) if isinstance(arg, tuple) else arg
                          for arg in node[2:]))


def _compile_rules(checker):
    proposal_inputs = set()
    clauses = []
    dependencies = {name: [] for name in checker.derived}
    # Equate column and variable types across every clause, including recursive SCCs.
    parent, known = {}, {}

    def root(key):
        while key in parent:
            key = parent[key]
        return key

    def constrain(a, b, line):
        a, b = root(a), root(b)
        if a == b:
            return
        if a in known and b in known and known[a] != known[b]:
            raise TypeError(f"line {line}: type-mismatch: {known[a]} and {known[b]}")
        parent[a] = b
        if a in known:
            known[b] = known[a]

    for name, cols in checker.columns.items():
        for i, typ in enumerate(cols):
            if typ is not None:
                known[name, i] = typ

    for name, stmt in checker.derived.items():
        if name in _EDB:
            raise TypeError(f"line {stmt.line}: reserved-relation: {name}")
        owner = checker.namespaces.declarations["rule", name][0] if checker.namespaces else None
        with checker.in_module(owner):
            for head, items in stmt.args[2]:
                if head[2] != name:
                    raise TypeError(f"line {head[1]}: rule-arity: {head[2]}")
                pos, neg, guards = [], [], []
                variables, bound = {}, set()

                def variable(arg):
                    return variables.setdefault(arg[2], ("var", len(clauses), arg[2]))

                def atom(mode, node):
                    target, line = node[2], node[1]
                    cols = _columns(checker, target, line)
                    args = _operands(_atom_literals(node))
                    if len(cols) != len(args):
                        raise TypeError(f"line {line}: rule-arity: {target}")
                    for i, arg in enumerate(args):
                        kind, _, val = arg[:3]
                        if kind == "rule" and val == "_":
                            if mode == "head":
                                raise TypeError(f"line {line}: unsafe-rule: _")
                            continue
                        if kind == "rule":
                            key = variable(arg)
                            if mode == "direct":
                                bound.add(val)
                        elif kind in ("int", "bool", "str"):
                            key = ("literal", kind)
                            known[key] = kind
                        else:
                            raise ProgramError(f"line {line}: relation argument must be a variable or literal")
                        constrain(key, (target, i), line)
                    return target, args

                _, head_args = atom("head", head)
                for mode, node in items:
                    if node[0] in _INTRINSICS and node[0] in checker.columns:
                        node = ("apply", node[1], node[0], _operands(node))
                    if mode == "expression-call" and node[0] in ("apply", "call") and node[2] not in checker.funcs:
                        raise ProgramError(f"line {node[1]}: relation argument must be a variable or literal")
                    if mode == "negative" or (mode == "direct" and node[0] in ("apply", "call")
                                               and node[2] not in checker.funcs):
                        target, args = atom(mode, node)
                        (neg if mode == "negative" else pos).append((target, args))
                        if target == "proposal":
                            proposal_inputs.add(name)
                        if target in dependencies:
                            dependencies[name].append((target, mode == "negative"))
                    else:
                        node = _guard_calls(node, checker.funcs)
                        guards.append(node)
                        for part in _walk_expr(node):
                            if _is_query(part, checker.columns) or part[0] in ("rng", "count", "origin", "status", "listof", "call",
                                           "match", "construct", "field") or (
                                    part[0] == "apply" and part[2] in checker.columns):
                                raise TypeError(f"line {part[1]}: impure-rule: {part[2] if part[0] in ('call','apply') else part[0]}")
                            if part[0] == "rule":
                                variable(part)
                for var in variables:
                    if var not in bound:
                        raise TypeError(f"line {head[1]}: unsafe-rule: {var}")
                clauses.append((name, head_args, pos, neg, guards, variables, owner))

    # Transitive reachability identifies SCCs. A negative edge within one is illegal.
    reach = {name: {name} for name in dependencies}
    for name in dependencies:
        todo = [name]
        while todo:
            for target, _ in dependencies[todo.pop()]:
                if target not in reach[name]:
                    reach[name].add(target)
                    todo.append(target)
    checker.proposal_relations = {"proposal"} | {
        name for name, targets in reach.items() if targets & proposal_inputs
    }
    bad = {name for name, edges in dependencies.items() for target, negative in edges
           if negative and name in reach[target]}
    for name in dependencies:
        if any(name in reach[b] for b in bad & reach[name]):
            raise TypeError(f"line {checker.derived[name].line}: unstratified-rule: {name}")

    levels = dict.fromkeys(dependencies, 0)
    for _ in levels:
        for name, edges in dependencies.items():
            levels[name] = max((levels[target] + negative for target, negative in edges), default=0)
    for name in dependencies:
        checker.columns[name] = tuple(known.get(root((name, i))) for i in range(len(checker.columns[name])))
    strata = {}
    for name, head, pos, neg, guards, variables, owner in clauses:
        with checker.in_module(owner):
            for var, key in variables.items():
                if root(key) not in known:
                    raise TypeError(f"unsafe-rule: {var}")
                checker.bindings[var] = known[root(key)]
            try:
                for guard in guards:
                    if checker.expr_type(guard) != "bool":
                        raise TypeError(f"line {guard[1]}: type-mismatch: expected bool guard")
            finally:
                checker.bindings.clear()
        strata.setdefault(levels[name], []).append((name, head, pos, neg, guards))
    return [strata[level] for level in sorted(strata)]


def _value_text(value):
    if isinstance(value, ADT):
        if not value.fields:
            return value.ctor
        return value.ctor + "(" + ", ".join(k + ": " + _value_text(v) for k, v in value.fields) + ")"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(map(_value_text, value)) + "]"
    return json.dumps(value, ensure_ascii=False)


def _value_key(value):
    if isinstance(value, ADT):
        fields = tuple(sorted((k, _value_key(v)) for k, v in value.fields))
        return (ADT, value.name, value.ctor, fields)
    if isinstance(value, (list, tuple)):
        return (list, tuple(map(_value_key, value)))
    return type(value), value


def _row_key(row):
    return tuple(map(_value_key, row))


def _base_relations(checker, world):
    rows = {name: {} for name in checker.columns}

    def put(name, *row):
        rows[name][_row_key(row)] = row

    for pid, expression in sorted(world.facts.items()):
        put("fact", expression)
        v = world.proposals[pid].value
        if (isinstance(v, ADT) and v.ctor in checker.ctors and checker.ctors[v.ctor][1]
                and _conforms(v, checker.ctors[v.ctor][0], checker)):
            put(v.ctor, *(v.get(k) for k, _ in checker.ctors[v.ctor][1]))
    for pid in sorted(world.proposals):
        p = world.proposals[pid]
        put("proposal", p.expression, p.actor, p.status)
    for (holder, material), count in sorted(world.inventory.items()):
        if count > 0:
            put("stock", holder, material, count)
    for name, recipe in sorted(world.recipes.items()):
        for side in ("consumes", "produces"):
            for material, count in sorted(recipe[side].items()):
                put(side, name, material, count)
    return rows


def _join_row(args, row, env):
    result = env.copy()
    for arg, value in zip(args, row):
        kind, _, term = arg
        if kind == "rule":
            if term == "_":
                continue
            expected = result.setdefault(term, value)
        else:
            expected = term
        if not _same_value(expected, value):
            return None
    return result


@dataclass
class _ClauseEvaluation:
    funcs: dict
    ctors: dict
    remaining: int
    steps: int = 0
    columns = frozenset()

    def charge(self, line=None, amount=1):
        # Every event in this clause is attributed to the querying statement.
        self.steps += amount
        if self.steps > self.remaining:
            raise LimitError("worker step budget exhausted", line=line)


def _atom_lookup(target, args, bound, rows, indexes):
    columns = []
    terms = []
    for column, (kind, _, term) in enumerate(args):
        if kind == "rule" and term not in bound:
            continue
        columns.append(column)
        terms.append((kind, term))
    if not columns:
        items = rows[target].items()
        return lambda env: items

    signature = target, tuple(columns)
    if signature not in indexes:
        project = operator.itemgetter(*columns)
        buckets = {}
        for key, row in rows[target].items():
            buckets.setdefault(project(key), []).append((key, row))
        indexes[signature] = buckets
    buckets = indexes[signature]
    if len(terms) == 1:
        kind, term = terms[0]
        if kind == "rule":
            return lambda env: buckets.get(_value_key(env[term]), ())
        matches = buckets.get(_value_key(term), ())
        return lambda env: matches
    return lambda env: buckets.get(tuple(_value_key(env[term] if kind == "rule" else term)
                                         for kind, term in terms), ())


def _clause_candidates(clause, rows, snapshot, context):
    name, head, pos, neg, guards = clause
    funcs, ctors, remaining, additions, stable_indexes, heads = context
    worker = _ClauseEvaluation(funcs, ctors, remaining)
    candidates = {}
    local_indexes = {}
    bound = set()

    def lookup(target, args):
        indexes = local_indexes if target in heads or stable_indexes is None else stable_indexes
        return _atom_lookup(target, args, bound, rows, indexes)

    positive = []
    for target, args in pos:
        positive.append(lookup(target, args))
        bound.update(term for kind, _, term in args if kind == "rule" and term != "_")
    negative = [(args, lookup(target, args)) for target, args in neg]

    def joins(index, env, fresh):
        if index == len(pos):
            if fresh or additions is None:
                yield env
            return
        target, args = pos[index]
        for key, row in positive[index](env):
            binding = _join_row(args, row, env)
            if binding is not None:
                # Count a row path on its first appearance, including wildcard matches.
                new_prefix = fresh or additions is None or key in additions.get(target, ())
                if new_prefix:
                    worker.charge()
                yield from joins(index + 1, binding, new_prefix)

    error = None
    try:
        for env in joins(0, {}, False):
            if any(any(_join_row(args, row, env) is not None for _, row in matches(env))
                   for args, matches in negative):
                continue
            if not all(evaluate(g, snapshot, env=env, condition=True, checker=worker) for g in guards):
                continue
            row = tuple(env[val] if kind == "rule" else val for kind, _, val in head)
            key = _row_key(row)
            candidates.setdefault(key, row)
    except ProgramError as fault:
        # Earlier successful bindings still contribute to the charged prefix.
        error = fault
    return name, worker.steps, sorted(candidates.items(), key=lambda item: _value_text(item[1])), error


def _observation(checker, world):
    # Materialization replaces derived dictionaries on the outer mapping.
    # Keep the original EDB separately so a new observation pays its own charges.
    if checker.base_rows is None:
        rows = _base_relations(checker, world)
        checker.base_rows = rows.copy()
        return rows
    return checker.base_rows.copy()


def _relations(checker, world, line):
    if checker.snapshot is None:
        checker.snapshot = _observation(checker, world)
        checker.materialized = False
    rows = checker.snapshot
    if checker.materialized:
        return rows
    def charge_prefix(steps):
        remaining = checker.limits["steps"] - world.usage["steps"]
        try:
            _charge(world, checker.limits, "steps", min(steps, remaining + 1))
        except LimitError as error:
            stmt = checker.current_statement
            if stmt is not None:
                for attr, val in _position(checker.source, stmt).items():
                    setattr(error, attr, val)
            raise

    snapshot = None
    compute = checker.executor.map if checker.executor is not None else map
    for clauses in checker.plan:
        # Keep the stratum private until its fixpoint succeeds.
        heads = {clause[0] for clause in clauses}
        layer = {**rows, **{name: rows[name].copy() for name in heads}}
        if snapshot is None and any(clause[-1] for clause in clauses):
            snapshot = _worker_snapshot(checker, world)
        # Only completed predicates are stable across rounds. Parallel clauses own their indexes.
        stable_indexes = {} if checker.executor is None else None
        additions = None
        while True:
            remaining = checker.limits["steps"] - world.usage["steps"]
            context = checker.funcs, checker.ctors, remaining, additions, stable_indexes, heads
            results = compute(_clause_candidates, clauses, repeat(layer), repeat(snapshot),
                              repeat(context))
            pending = {name: {} for name in heads}
            for name, steps, candidates, fault in results:
                charge_prefix(steps)
                for key, row in candidates:
                    if key in layer[name] or key in pending[name]:
                        continue
                    charge_prefix(1)
                    pending[name][key] = row
                if fault is not None:
                    raise fault
            if not any(pending.values()):
                break
            additions = pending
            for name, new_rows in additions.items():
                layer[name].update(new_rows)
        for name in heads:
            rows[name] = layer[name]
    checker.materialized = True
    return rows


class _RuntimeValue(Exception):
    """An author-time expression depends on a value chosen during execution."""


def _world_dependent(node, columns):
    return node[0] in ("rng", "count", "origin", "status", "call", "listof") or _is_query(node, columns)


def _proposal_available(proposals, pid):
    if pid in proposals:
        return True
    # An input-dependent repeat has a known base but unknown cardinality.
    return any((pid[:i],) in proposals and (pid[i] != "0" or i == len(pid) - 1)
               for i in range(len(pid) - 1, 0, -1) if pid[i:].isascii() and pid[i:].isdigit())


class _Checker:
    executor = None
    unit_batch_size = 32

    def __init__(self, statements, source, namespaces=None, limits=None, *, inherited_rules=None):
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
        self.rules = dict(inherited_rules or {})
        self.gate_may_change = False
        self.gate = None
        self.economy = {kind: {} for kind in _ECONOMY}
        self.bindings = ChainMap()
        self.static_values = ChainMap()
        self.index_checks = 0
        self.closed_names = set()
        self.closed_borrows = set()
        self.borrows = {}
        self.active_proposals = {}
        self.snapshots = {}
        self.patch_ids = set()
        self.continuations = []
        self.flow_inputs = {} if _needs_signature_checks(statements) else None
        for stmt in statements:
            if stmt.kind == "actor":
                self.actors.add(stmt.args[0])
            if stmt.kind == "rule":
                name = stmt.args[0]
                if name in self.rules:
                    raise TypeError(f"line {stmt.line}: repeated rule {name}")
                self.rules[name] = stmt.line

        self.handlers = {}
        self.in_amend = False
        self.amend_bindings = None
        self.queue = []
        self.delivering = False
        self.program_env = _Environment()
        self.invent_scopes = {}
        for stmt in statements:
            if stmt.kind == "on":
                name, body = stmt.args
                if name in self.handlers:
                    raise TypeError(f"line {stmt.line}: repeated-handler: {name}")
                self.handlers[name] = body
                for child in _walk_body(body):
                    if child.kind in (*_DECLARATIONS, "setup", "amend"):
                        raise TypeError(f"line {child.line}: {child.kind} is not allowed inside handler")
        self.funcs = {}
        self.procs = {}
        registered_rules = set(inherited_rules or {})
        self.expanding = []
        for stmt in statements:
            name = stmt.args[0] if stmt.kind in ("rule", "func", "proc") else None
            if name in self.funcs:
                raise TypeError(f"line {stmt.line}: repeated {stmt.kind} {name}")
            if stmt.kind == "rule":
                registered_rules.add(name)
            if stmt.kind == "func":
                if name in self.procs or name in registered_rules:
                    raise TypeError(f"line {stmt.line}: repeated func {name}")
                self.funcs[name] = stmt
            if stmt.kind == "proc":
                if name in self.rules or name in self.procs:
                    raise TypeError(f"line {stmt.line}: repeated proc {name}")
                self.procs[name] = stmt
        self._classify_types(statements, inherited_rules)
        self.derived = {s.args[0]: s for s in statements if s.kind == "rule" and len(s.args) == 3}
        self.columns = dict(_EDB)
        self.columns.update({name: tuple(t for _, t in fields) for name, (_, fields) in self.ctors.items()})
        self.columns.update({name: [None] * len(stmt.args[2][0][0][3]) for name, stmt in self.derived.items()})
        self.uses_relations = False
        for stmt in _walk_body(statements):
            try:
                if any(_is_query(node, self.columns) for expr in _statement_expressions(stmt)
                       for node in _walk_expr(expr)):
                    self.uses_relations = True
                    break
            except RecursionError as exc:
                raise ProgramError("expression too deeply nested", **_position(source, stmt)) from exc
        self.base_rows = None
        self.worker_snapshot = None
        self.snapshot = None
        self.materialized = False
        self.current_statement = None
        self.depth = self.tick_depth = 0
        self.prepare_rendering(statements)
        self._classify_procs()
        self._classify_funcs()
        self.plan = _compile_rules(self)

    def _classify_types(self, statements, inherited_rules):
        self.types = {}
        self.ctors = {}
        names = set(inherited_rules or {})
        callable_names = set(inherited_rules or {})
        for stmt in statements:
            if stmt.kind not in ("type", "func", "proc", "actor", "rule", "world", "recipe"):
                continue
            name = stmt.args[0]
            if stmt.kind == "type":
                if name in names or name in _SCALARS:
                    raise TypeError(f"line {stmt.line}: repeated-type: {name}")
                self.types[name] = stmt
                for ctor, fields in stmt.args[1]:
                    if ctor in self.ctors or ctor in callable_names:
                        raise TypeError(f"line {stmt.line}: repeated-constructor: {ctor}")
                    self.ctors[ctor] = name, fields
                    if len(dict(fields)) != len(fields):
                        raise TypeError(f"line {stmt.line}: repeated-field: {ctor}")
            elif name in self.types or stmt.kind in ("proc", "func", "rule") and name in self.ctors:
                raise TypeError(f"line {stmt.line}: repeated {stmt.kind} {name}")
            names.add(name)
            if stmt.kind in ("rule", "proc", "func"):
                callable_names.add(name)
        for stmt in statements:
            if stmt.kind not in ("type", "func", "proc"):
                continue
            owner = self.namespaces.declarations[stmt.kind, stmt.args[0]][0] if self.namespaces else None
            with self.in_module(owner), _diagnostics(self.source, (stmt,)):
                if stmt.kind == "type":
                    annotations = [t for _, fields in stmt.args[1] for _, t in fields]
                else:
                    annotations = [t for _, t in stmt.args[1]]
                    if stmt.kind == "func":
                        annotations.append(stmt.args[2])
                for annotation in annotations:
                    t = annotation[5:-1] if annotation.startswith("list[") else annotation
                    if t not in _SCALARS:
                        if t not in self.types:
                            detail = t if stmt.kind == "type" else f"{t} (invalid parameter type: {t})"
                            raise TypeError(f"line {stmt.line}: unknown-type: {detail}")
                        self.require_visible("type", t, stmt.line)

    def prepare_rendering(self, statements):
        for stmt in _walk_body(statements):
            for expr in _statement_expressions(stmt):
                for node in _walk_expr(expr):
                    if node[0] == "construct" and node[2] in self.ctors:
                        order = tuple(k for k, _ in self.ctors[node[2]][1])
                        if set(order) == dict(node[3]).keys():
                            node[3].order = order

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

    def resolve_func(self, name, line):
        self.require_visible("func", name, line)
        if name not in self.funcs:
            code = "not-a-func" if name in self.procs else "unknown-func"
            raise TypeError(f"line {line}: {code}: {name}")
        return self.funcs[name].args

    def _classify_funcs(self):
        edges = {}
        for name, stmt in self.funcs.items():
            targets = []
            for node in _walk_expr(stmt.args[-1]):
                if node[0] in ("apply", "map", "filter", "fold"):
                    target = node[2] if node[0] == "apply" else node[-1]
                    if target in self.funcs:
                        targets.append(target)
            edges[name] = targets
        visiting, done = set(), set()

        def visit(name):
            if name in visiting:
                raise TypeError(f"line {self.funcs[name].line}: recursive-func: {name}")
            if name not in done:
                visiting.add(name)
                for target in edges[name]:
                    visit(target)
                visiting.remove(name)
                done.add(name)

        for name in edges:
            visit(name)

        for name, stmt in self.funcs.items():
            _, params, result, body = stmt.args
            owner = self.namespaces.declarations["func", name][0] if self.namespaces else None
            with self.in_module(owner), _diagnostics(self.source, (stmt,)):
                self.bindings = ChainMap()
                for param, annotation in params:
                    if param in self.bindings or self.visible_rule(param):
                        raise TypeError(f"line {stmt.line}: repeated-binding: {param}")
                    self.bindings[param] = annotation

                def pure(node):
                    kind, line = node[:2]
                    if _world_dependent(node, self.columns):
                        raise TypeError(f"line {line}: impure-func: {name} uses {kind}")
                    return self._expr_type(node, pure)

                actual = pure(body)
                if not _matches(result, actual):
                    raise TypeError(f"line {stmt.line}: type-mismatch: {name} returns {result}, got {actual}")
        self.bindings = ChainMap()

    def _classify_procs(self):
        edges = {}
        effects = {}
        for name, proc in self.procs.items():
            edges[name] = []
            effects[name] = set()
            for stmt in _walk_body(proc.args[-1]):
                if stmt.kind == "type":
                    raise TypeError(f"line {stmt.line}: type is not allowed inside proc")
                if (stmt.kind == "call" and stmt.args[0] in self.procs
                        and (self.namespaces is None or self.namespaces.hidden_owner(
                            self.proc_owner(name), "proc", stmt.args[0]) is None)):
                    edges[name].append(stmt.args[0])
                if stmt.kind in _EFFECT_BY_KIND:
                    effects[name].add(_EFFECT_BY_KIND[stmt.kind])
                if any(_draws_rng(expr, self.columns) for expr in _statement_expressions(stmt)):
                    effects[name].add("rng")

        visiting, done = set(), set()

        def visit(name):
            if name in visiting:
                raise TypeError(f"line {self.procs[name].line}: recursive-proc: {name}")
            if name in done:
                return
            visiting.add(name)
            for target in edges[name]:
                visit(target)
                effects[name].update(effects[target])
                if self.procs[target].args[2]:
                    effects[name].add("author")
            visiting.remove(name)
            done.add(name)

        for name in self.procs:
            visit(name)
        self.author_effects = {name for name, atoms in effects.items()
                               if "author" in atoms or self.procs[name].args[2]}
        self.forges = {name for name, atoms in effects.items() if "forge" in atoms}
        for name, proc in self.procs.items():
            source = self.namespaces.sources[self.proc_owner(name)] if self.namespaces else self.source
            with _diagnostics(source, (proc,)):
                self._check_effect_declaration(proc, effects[name], edges[name])

    def _check_effect_declaration(self, proc, inferred, targets):
        name = proc.args[0]
        declared = None
        if len(proc.args) == 5:
            if proc.args[2]:
                raise TypeError(f"line {proc.line}: repeated-effect-declaration: {name}")
            declared = _validated_names(proc.args[3], _EFFECTS, "effect", proc.line)
        if name in self.author_effects and (proc.args[2] or (declared and "author" in declared)):
            for stmt in proc.args[-1]:
                if stmt.kind not in ("narrate", "invent", "call"):
                    raise TypeError(f"line {stmt.line}: runtime-effect-in-author: "
                                    f"{stmt.kind} is not allowed in author proc {name}")
                if stmt.kind == "call":
                    if stmt.args[0] in targets and stmt.args[0] not in self.author_effects:
                        raise TypeError(f"line {stmt.line}: runtime-effect-in-author: "
                                        f"proc {stmt.args[0]} is not an author procedure")
        elif name in self.author_effects:
            raise TypeError(f"line {proc.line}: author-effect-in-runtime: "
                            f"proc {name} uses author effects but is not declared author")

        if declared is not None and inferred - declared:
            missing = min(inferred - declared)
            raise TypeError(f"line {proc.line}: undeclared-effect: proc {name} "
                            f"uses {missing} but does not declare it")

    def check_call(self, stmt, inventory, proposals, context):
        name, exprs = stmt.args
        prefix = f"line {stmt.line}: "
        self.require_visible("proc", name, stmt.line)
        if name not in self.procs:
            raise TypeError(prefix + f"unknown-proc: {name}")
        proc = self.procs[name]
        params, body = proc.args[1], proc.args[-1]
        author = name in self.author_effects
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
            if child.kind in ("world", "actor", "rule", "setup", "amend", "proc", "func", "type"):
                raise TypeError(f"line {child.line}: {child.kind} is not allowed inside proc")
        parent, borrows = self.bindings, self.borrows
        self.bindings, self.borrows = ChainMap(bindings), {}
        values = self.static_values
        self.static_values = ChainMap({param: (expr, values) for (param, _), expr in zip(params, exprs)})
        self.expanding.append(name)
        try:
            with self.in_module(self.proc_owner(name)):
                return self.check(body, inventory, proposals, context)
        finally:
            self.static_values = values
            self.expanding.pop()
            self.closed_names.update(bindings)
            self.bindings, self.borrows = parent, borrows

    def actor(self, stmt, name):
        self.require_visible("actor", name, stmt.line)
        if self.actors and name not in self.actors:
            raise TypeError(f"line {stmt.line}: undeclared actor: {name}")

    def pattern_key(self, pattern, target, bindings):
        kind, line, value, *args = pattern
        if kind == "rule":
            if value == "_":
                return None
            if self.ctors.get(value) != (target, ()):
                if value in bindings or self.visible_rule(value) or value in self.borrows or value in self.active_proposals:
                    raise TypeError(f"line {line}: repeated-binding: {value}")
                bindings[value] = target
                return None
        if kind in ("rule", "apply"):
            if value not in self.ctors:
                raise TypeError(f"line {line}: unknown-constructor: {value}")
            name, fields = self.ctors[value]
            self.require_visible("type", name, line)
            if name != target:
                raise TypeError(f"line {line}: type-mismatch: {value} expects {name}")
            parts = args[0] if args else ()
            if len(parts) != len(fields):
                raise TypeError(f"line {line}: constructor-arity: {value}")
            return value, tuple(self.pattern_key(p, t, bindings) for p, (_, t) in zip(parts, fields))
        if kind != target:
            raise TypeError(f"line {line}: type-mismatch: {value} expects {kind}")
        return value, ()

    def signature(self, target):
        if target in self.types:
            return {c: tuple(t for _, t in fields) for c, fields in self.types[target].args[1]}
        return {True: (), False: ()} if target == "bool" else {}

    def useful(self, matrix, row, types):
        """Does row cover a value outside matrix? None is a wildcard column."""
        if not row or not matrix:
            return not matrix
        if any(all(column is None for column in r) for r in matrix):
            return False
        head, *tail = row
        signature = self.signature(types[0])
        present = {r[0][0] for r in matrix if r[0] is not None}
        if head is None and not (signature and signature.keys() <= present):
            default = [r[1:] for r in matrix if r[0] is None]
            return self.useful(default, tail, types[1:])
        heads = signature if head is None else (head[0],)
        for tag in heads:
            columns = signature.get(tag, ())
            wild = (None,) * len(columns)
            specialized = [(wild if r[0] is None else r[0][1]) + r[1:] for r in matrix
                           if r[0] is None or r[0][0] == tag]
            parts = wild if head is None else head[1]
            if self.useful(specialized, (*parts, *tail), (*columns, *types[1:])):
                return True
        return False

    def match_type(self, subject, arms, child_type, line):
        target = child_type(subject)
        matrix = []
        result = None
        for index, (pattern, expr) in enumerate(arms, 1):
            bindings = {}
            row = (self.pattern_key(pattern, target, bindings),)
            if not self.useful(matrix, row, (target,)):
                raise TypeError(f"line {pattern[1]}: redundant-arm: {index}")
            matrix.append(row)
            parent = self.bindings
            self.bindings = parent.new_child(bindings)
            try:
                actual = child_type(expr)
            finally:
                self.bindings = parent
            self.closed_names.update(bindings)
            if result is None or _matches(actual, result):
                result = actual
            elif not _matches(result, actual):
                raise TypeError(f"line {expr[1]}: type-mismatch: expected {result}, got {actual}")
        if self.useful(matrix, (None,), (target,)):
            missing = target
            if target in self.types:
                missing = next(tag for tag, fields in self.signature(target).items()
                               if self.useful(matrix, ((tag, (None,) * len(fields)),), (target,)))
            raise TypeError(f"line {line}: non-exhaustive-match: {missing}")
        return result

    def observes_proposal(self, expression, bindings):
        pending = [(expression, bindings)]
        seen = set()
        while pending:
            expr, scope = pending.pop()
            for node in _walk_expr(expr):
                if node[0] in ("status", "origin"):
                    return True
                if _is_query(node, self.columns) and _call_name(node) in self.proposal_relations:
                    return True
                if node[0] == "rule":
                    binding = scope.get(node[2])
                    if isinstance(binding, tuple) and id(binding) not in seen:
                        seen.add(id(binding))
                        pending.append(binding)
        return False

    def check_effect_guard(self, expr, body):
        if self.observes_proposal(expr, self.static_values) and any(
                child.kind not in ("log", "let", "if", "repeat", "view")
                or (child.kind == "let" and _draws_rng(child.args[1], self.columns))
                for child in _walk_body(body)):
            raise TypeError(f"line {expr[1]}: proposal-condition: state change requires a fact")

    def check_condition(self, node):
        if self._condition_type(node) != "bool":
            raise TypeError(f"line {node[1]}: non-bool-condition: if requires bool")

    def _condition_type(self, node):
        if node[0] == "match":
            raise TypeError(f"line {node[1]}: condition-match: match")
        kind, line, value, *_ = node
        if kind == "call" and value not in self.columns:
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
        if _is_query(node, self.columns):
            value = _call_name(node)
            cols = _columns(self, value, line)
            if kind == "listof":
                return f"list[{cols[0]}]" if len(cols) == 1 else "list[str]"
            operands = _operands(node)
            if len(cols) != len(operands):
                raise TypeError(f"line {line}: rule-arity: {value}")
            for expected, operand in zip(cols, operands):
                if not _matches(expected, child_type(operand)):
                    raise TypeError(mismatch + value)
            return "bool"
        if kind == "construct":
            if value not in self.ctors:
                raise TypeError(f"line {line}: unknown-constructor: {value}")
            name, fields = self.ctors[value]
            self.require_visible("type", name, line)
            supplied = {}
            expected = dict(fields)
            for key, expr in args[0]:
                if key in supplied:
                    raise TypeError(f"line {line}: repeated-field: {key}")
                if key not in expected:
                    raise TypeError(f"line {line}: unknown-field: {key}")
                if not _matches(expected[key], child_type(expr)):
                    raise TypeError(mismatch + key)
                supplied[key] = expr
            for key in expected:
                if key not in supplied:
                    raise TypeError(f"line {line}: missing-field: {key}")
            return name
        if kind == "field":
            target = child_type(value)
            variants = self.types[target].args[1] if target in self.types else ()
            types = {dict(fields).get(args[0]) for _, fields in variants}
            if len(types) != 1 or None in types:
                raise TypeError(f"line {line}: unknown-field: {args[0]}")
            return types.pop()
        if kind == "match":
            return self.match_type(value, args[0], child_type, line)
        if kind == "apply":
            _, params, result, _ = self.resolve_func(value, line)
            if len(params) != len(args[0]):
                raise TypeError(f"line {line}: arity-mismatch: func {value} expects "
                                f"{len(params)} argument(s), got {len(args[0])}")
            for (param, expected), expr in zip(params, args[0]):
                actual = child_type(expr)
                if not _matches(expected, actual):
                    raise TypeError(mismatch + f"{param} expects {expected}, got {actual}")
            return result
        if kind in ("map", "filter", "fold", "sum", "max"):
            items = child_type(value)
            if not items.startswith("list["):
                raise TypeError(mismatch + f"{kind} expects a list, got {items}")
            if kind in ("sum", "max"):
                if not _matches("list[int]", items):
                    raise TypeError(mismatch + f"{kind} expects list[int], got {items}")
                if kind == "max" and value[0] == "list" and not value[2]:
                    raise TypeError(f"line {line}: empty-max: max of empty list")
                return "int"
            _, params, result, _ = self.resolve_func(args[-1], line)
            types = [annotation for _, annotation in params]
            arity = 2 if kind == "fold" else 1
            if (len(types) != arity or types[-1].startswith("list[")
                    or not _matches(f"list[{types[-1]}]", items)):
                raise TypeError(mismatch + f"{kind} expects {arity} parameter(s) ending in the element type")
            if kind == "fold":
                init = child_type(args[0])
                if not _matches(types[0], init) or result != types[0]:
                    raise TypeError(mismatch + "fold expects (accumulator, element) -> accumulator")
                return result
            if kind == "filter":
                if result != "bool":
                    raise TypeError(mismatch + "filter expects a bool predicate")
                return items
            if result.startswith("list["):
                raise TypeError(mismatch + "map expects a scalar result")
            return f"list[{result}]"
        if kind == "status":
            if not _proposal_available(self.active_proposals, value):
                raise TypeError(f"line {line}: unknown-proposal: {value}")
            return "str"
        if kind == "origin":
            if value not in self.borrows and not _proposal_available(self.active_proposals, value):
                raise TypeError(f"line {line}: proposal unavailable: {value}")
            return "str"
        if kind == "list":
            types = {child_type(item) for item in value}
            if len(types) > 1 or types.difference(_SCALARS, self.types):
                raise TypeError(mismatch + "list elements must share a scalar type")
            return f"list[{next(iter(types))}]" if types else _EMPTY_LIST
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
            if value in self.ctors:
                name, fields = self.ctors[value]
                self.require_visible("type", name, line)
                if fields:
                    raise TypeError(f"line {line}: constructor-arity: {value}")
                return name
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
            if left == right or _EMPTY_LIST in (left, right):
                if value == "+":
                    return right if left == _EMPTY_LIST else left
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

    def static_value(self, expr, bindings):
        # Resolve pure let initializers and procedure arguments in their original scope.
        env = {}
        for node in _walk_expr(expr):
            kind, _, value = node[:3]
            if _world_dependent(node, self.columns):
                raise _RuntimeValue
            if kind == "rule" and value in self.borrows:
                raise _RuntimeValue
            if kind == "rule" and value in bindings and value not in env:
                bound = bindings[value]
                if bound is None:
                    raise _RuntimeValue
                env[value] = bound if type(bound) is int else self.static_value(*bound)
        return evaluate(expr, World(), env=env, checker=self, condition=True)

    def nonnegative(self, node, bindings):
        # Lower-bound proof for indices whose exact value depends on the world.
        kind, _, value, *args = node
        if kind == "rule" and value in bindings:
            bound = bindings[value]
            if bound is None:  # repeat counter
                return True
            return bound >= 0 if type(bound) is int else self.nonnegative(*bound)
        if kind in ("rng", "count", "len"):
            return True
        if kind == "bin" and value in ("+", "*"):
            return all(self.nonnegative(child, bindings) for child in args)
        if kind == "apply" and value in self.funcs:
            _, params, _, body = self.funcs[value].args
            return self.nonnegative(body, {p: (arg, bindings) for (p, _), arg in zip(params, args[0])})
        try:
            return self.static_value(node, bindings) >= 0
        except _RuntimeValue:
            return False

    def proposal_name(self, stmt):
        base = stmt.args[2]
        expr = stmt.proposal_index
        if expr is None:
            return base
        if self.expr_type(expr) != "int":
            raise TypeError(f"line {stmt.line}: proposal-index: expected int")
        for node in _walk_expr(expr):
            if _world_dependent(node, self.columns) or (node[0] == "rule" and node[2] in self.borrows):
                raise TypeError(f"line {stmt.line}: proposal-index: expected pure expression")
        try:
            value = self.static_value(expr, self.static_values)
        except _RuntimeValue:
            if self.nonnegative(expr, self.static_values):
                return (base,)
        else:
            if type(value) is int and value >= 0:
                return base + str(value)
        raise TypeError(f"line {stmt.line}: proposal-index: expected nonnegative int")

    def _affine_index(self, expr, name):
        # (slope, offset) if expr is affine in the repeat index `name`
        # over int literals only, else None.
        kind = expr[0]
        if kind == "int":
            return (0, expr[2])
        if kind == "rule":
            return (1, 0) if expr[2] == name else None
        if kind == "un" and expr[2] == "-":
            inner = self._affine_index(expr[3], name)
            return None if inner is None else (-inner[0], -inner[1])
        if kind == "bin" and expr[2] in ("+", "-", "*"):
            left = self._affine_index(expr[3], name)
            right = self._affine_index(expr[4], name)
            if left is None or right is None:
                return None
            if expr[2] == "+":
                return (left[0] + right[0], left[1] + right[1])
            if expr[2] == "-":
                return (left[0] - right[0], left[1] - right[1])
            if left[0] == 0:
                return (right[0] * left[1], right[1] * left[1])
            if right[0] == 0:
                return (left[0] * right[1], left[1] * right[1])
        return None

    def _symbolic_plan(self, body, name, n):
        # Fast path for a body that is a single indexed propose whose
        # index occurs nowhere else: one concrete check (i = 0) plus an
        # injectivity argument covers every iteration. Anything else
        # returns None and the caller uses the expanded check.
        if len(body) != 1:
            return None
        prop = body[0]
        if prop.kind != "propose" or prop.proposal_index is None:
            return None
        for node in _walk_expr(prop.args[0]):
            if node[0] == "rule" and node[2] == name:
                return None
        affine = self._affine_index(prop.proposal_index, name)
        if affine is None:
            return None
        slope, offset = affine
        if slope == 0:
            return None
        lowest = offset if slope > 0 else slope * (n - 1) + offset
        if lowest < 0:
            return None
        return (prop.args[2], slope, offset, prop)

    def check_block(self, statements, inventory, proposals, context, binding=None):
        parent = self.bindings
        values = self.static_values
        self.static_values = values.new_child()
        self.bindings = parent.new_child()
        if binding:
            name, index = binding
            self.bindings[name] = "int"
            self.static_values[name] = index
        try:
            return self.check(statements, inventory, proposals, context)
        finally:
            self.closed_names.update(self.bindings.maps[0])
            self.bindings = parent
            self.static_values = values

    def check_opposition(self, stmt):
        with _diagnostics(self.source, (stmt,)):
            for expr in stmt.args:
                if any(n[0] in ("construct", "field", "match") or n[0] == "rule" and n[2] in self.ctors
                       for n in _walk_expr(expr)):
                    self.expr_type(expr, top=True)

    def check(self, statements, inventory, proposals, context, *, oppositions=()):
        pending = iter(oppositions)
        opposition = next(pending, None)
        self.active_proposals = proposals
        for index, stmt in enumerate(statements):
            while opposition and opposition.start < stmt.start:
                self.check_opposition(opposition)
                opposition = next(pending, None)
            with _diagnostics(self.source, (stmt,)):
                if self.flow_inputs is not None:
                    self.flow_inputs[id(stmt)] = (ChainMap(*(m.copy() for m in self.bindings.maps)),
                                                  self.borrows.copy(), context,
                                                  inventory.copy() if inventory is not None else None,
                                                  proposals.copy())
                inventory = self._check_statement(stmt, index, inventory, proposals, context)
        while opposition:
            self.check_opposition(opposition)
            opposition = next(pending, None)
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
                expr, actor, _ = args
                pid = self.proposal_name(stmt)
                if isinstance(pid, str) and pid in proposals:
                    raise TypeError(prefix + f"repeated proposal {pid}")
                self.expr_type(expr, top=True)
                self.invent_scopes[id(stmt)] = (dict(self.bindings), self.closed_names.copy(),
                                               self.closed_borrows.copy())
                self.actor(stmt, actor)
                proposals[pid] = False
            elif kind == "emit":
                raise TypeError(prefix + "runtime-effect-in-author: emit")
            elif kind != "narrate":
                raise TypeError(prefix + f"author block allows only author effects: {kind}")
        elif kind == "type":
            if self.types.get(args[0]) is not stmt:
                raise TypeError(prefix + "type declaration is only allowed at top level")
        elif kind == "func":
            if self.funcs.get(args[0]) is not stmt:
                raise TypeError(prefix + "func declaration is only allowed at top level")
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
            captured = {node[2]: self.static_values[node[2]] for node in _walk_expr(expr)
                        if node[0] == "rule" and node[2] in self.static_values}
            self.static_values[name] = (expr, captured)
        elif kind == "propose":
            expr, actor, _ = args
            pid = self.proposal_name(stmt)
            if isinstance(pid, str) and pid in proposals:
                raise TypeError(prefix + f"repeated proposal {pid}")
            self.expr_type(expr, top=True)
            self.actor(stmt, actor)
            proposals[pid] = False
        elif kind in ("promote", "revive", "retract", "enact", "quarantine"):
            pid = args[0]
            if not _proposal_available(proposals, pid):
                raise TypeError(prefix + f"proposal unavailable: {pid}")
            if kind in ("promote", "revive", "retract"):
                minimum = args[1]
                if minimum is not None:
                    if self.expr_type(minimum) != "int":
                        raise TypeError(prefix + "type-mismatch: threshold must be int")
                    if (minimum[0] == "int" and self.gate is not None
                            and not self.gate_may_change and minimum[2] < self.gate):
                        raise TypeError(prefix + f"threshold-below-gate: {minimum[2]} < {self.gate}")
                    if self.observes_proposal(minimum, self.static_values):
                        raise TypeError(prefix + "proposal-condition: evidence threshold requires a fact")
                    if minimum[0] == "int" and minimum[2] < 1:
                        digits = next(t.text for t in _tokens(stmt.raw) if t.kind == "NUM")
                        raise TypeError(prefix + f"invalid threshold: {digits}")
                if kind != "retract":
                    proposals[pid] = True
            elif kind == "enact" and not proposals.get(pid):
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
            self.check_effect_guard(condition, (*then_body, *else_body))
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
            self.check_effect_guard(count, body)
            before = None if inventory is None else inventory.copy()
            inside = proposals.copy()
            if stmt.repeat_index:
                name = stmt.repeat_index
                if self.visible_rule(name) or name in self.borrows or name in proposals:
                    raise TypeError(prefix + f"repeated-binding: {name}")
                indexed = any(child.proposal_index or child.kind == "call" for child in _walk_body(body))
                if indexed:
                    try:
                        # Computed negatives fail at runtime and execute no iterations.
                        n = max(0, self.static_value(count, self.static_values))
                    except _RuntimeValue:
                        n = None
                    if n is not None and max(1, n) <= DEFAULT_LIMITS["steps"] - self.index_checks:
                        plan = self._symbolic_plan(body, name, n) if n >= 1 else None
                        if plan is not None:
                            base, slope, offset, prop = plan
                            self.index_checks += max(1, n)
                            inventory = self.check_block(body, inventory, inside, "tick", (name, 0))
                            for i in range(1, n):
                                pid = base + str(slope * i + offset)
                                if pid in inside:
                                    raise TypeError(f"line {prop.line}: repeated proposal {pid}")
                                inside[pid] = False
                            proposals.update(inside)
                            self.active_proposals = proposals
                            return inventory
                        for i in range(max(1, n)):
                            self.index_checks += 1
                            inventory = self.check_block(body, inventory, inside, "tick", (name, i))
                        if n:
                            proposals.update(inside)
                        self.active_proposals = proposals
                        return inventory if n else before
                after = self.check_block(body, inventory, inside, "tick", (name, None))
            else:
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


def _program_capabilities(namespaces):
    inferred = set()
    declaration = None
    for body in namespaces.ordered.values():
        for stmt in _walk_body(body):
            if stmt.kind == "requires":
                if declaration is not None:
                    raise TypeError("repeated-requires: only one requires declaration is allowed",
                                    **_position(namespaces.sources[None], stmt))
                declaration = stmt
            elif stmt.kind in ("author", "invent", "narrate") or (stmt.kind == "proc" and stmt.args[2]):
                inferred.add("generation")
            elif stmt.kind in ("promote", "revive", "retract", "amend"):
                proofs = stmt.args[4] if stmt.kind == "amend" else stmt.args[2]
                inferred.update(_PROOF_CAPABILITY[kind] for kind, _ in proofs if kind in _PROOF_CAPABILITY)
    if declaration is None:
        return inferred, None
    declared = _validated_names(declaration.args[0], _CAPABILITIES, "capability", declaration.line)
    if inferred - declared:
        raise TypeError(f"line {declaration.line}: undeclared-capability: "
                        f"{min(inferred - declared)} is used but not declared in requires")
    return declared, declaration


def _law_source(stmt):
    return " ".join(token.text for token in _tokens(stmt.raw) if token.kind != "EOF")


def _rule_dependencies(rules, checker):
    """Capture the declarations needed to rebuild a derived rule and its guards."""
    declarations = checker.funcs | checker.types
    names = {name: name for name in declarations}
    names.update({ctor: type_name for ctor, (type_name, _) in checker.ctors.items()})
    pending = [definition for _, _, definition in rules.values()]
    result = {}
    while pending:
        for token in _tokens(pending.pop()):
            name = names.get(token.text) if token.kind == "IDENT" else None
            if name is None or name in result:
                continue
            stmt = declarations[name]
            owner, exported = checker.namespaces.declarations[stmt.kind, name]
            definition = _law_source(stmt)
            result[name] = owner, exported, definition
            pending.append(definition)
    return result


def _checked_program(source, modules=None, *, world=None, limits=None):
    statements = Parser(source).parse()
    namespaces = _Modules(source, statements, modules)
    inventory, proposals = Counter(), {}
    if world is not None:
        for owner, body in namespaces.ordered.items():
            for stmt in _walk_body(body):
                if stmt.kind == "setup":
                    raise TypeError("setup-in-resume: setup requires a new world",
                                    **_position(namespaces.sources[owner], stmt))
        inventory = world.inventory.copy()
        proposals = {pid: proposal.status == "promoted" for pid, proposal in world.proposals.items()}
    with _diagnostics(source, statements):
        declarations = [stmt for body in namespaces.ordered.values() for stmt in _declaration_candidates(body)]
        rules = {stmt.args[0]: (owner, stmt.exported, _law_source(stmt))
                 for owner, body in namespaces.ordered.items() for stmt in _declaration_candidates(body) if stmt.kind == "rule"}
        if world is not None:
            for name, record in rules.items():
                if world.rule_definitions.get(name) != record:
                    raise TypeError(f"declaration-in-amend: rule {name} requires L1")
            for name, (owner, exported, definition) in world.rule_definitions.items():
                if name not in rules:
                    declarations.extend(Parser(definition).parse())
                    namespaces.declarations["rule", name] = owner, exported
            for name, record in world.rule_dependencies.items():
                owner, exported, definition = record
                retained, = Parser(definition).parse()
                existing = namespaces.declarations.get((retained.kind, name))
                if existing is None:
                    declarations.append(retained)
                    namespaces.declarations[retained.kind, name] = owner, exported
                elif existing != (owner, exported) or any(
                    _law_source(stmt) != definition for stmt in declarations
                    if stmt.kind == retained.kind and stmt.args[0] == name
                ):
                    raise TypeError(f"declaration-in-amend: rule dependency {name} requires L1")
            rules = world.rule_definitions.copy()
        checker = _Checker(declarations, source, namespaces, limits)
        checker.rule_definitions = rules
        for owner, stmt in namespaces.opposition_statements:
            checker.prepare_rendering((stmt,))
            namespaces.declare_opposition(stmt, namespaces.sources[owner])
        if world is not None:
            for left, rights in namespaces.oppositions.items():
                if not rights.issubset(world.oppositions.get(left, ())):
                    raise TypeError("declaration-in-amend: opposition requires L1")
            namespaces.oppositions = {left: set(rights) for left, rights in world.oppositions.items()}
            checker.gate = world.gate
            checker.economy = {"recipe": world.recipes.copy(), "worth": world.worth.copy(),
                               "source": {m: v["budget"] for m, v in world.sources.items()}}
            seen = set()
            for stmt in declarations:
                if stmt.kind not in _LAWS:
                    continue
                name, value = stmt.args
                previous = checker.gate if stmt.kind == "gate" else checker.economy[stmt.kind].get(name)
                if previous != value:
                    raise TypeError(f"line {stmt.line}: declaration-in-amend: changing {stmt.kind} requires L1")
                if (stmt.kind, name) in seen:
                    raise TypeError(f"line {stmt.line}: duplicate-{stmt.kind}: {name}")
                seen.add((stmt.kind, name))
        checker.capabilities, checker.requires = _program_capabilities(namespaces)
        checker.declare_economy(declarations if world is None else ())
        for owner, body in namespaces.ordered.items():
            executable = [s for s in body if s.kind not in (*_LAWS, "limits", "requires")]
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
        # Classify the resolved declarations before flow checking. If their
        # form is invalid, preserve any more specific existing flow diagnostic.
        classification_error = None
        try:
            checker.definition_hashes, checker.definition_records = _classify_definitions(declarations)
        except (ProgramError, json.JSONDecodeError) as error:
            classification_error = error
        if world is not None:
            checker.patch_ids.update(world.patches)
        for owner, body in namespaces.ordered.items():
            with checker.in_module(owner):
                oppositions = (op for module, op in namespaces.opposition_statements if module == owner)
                inventory = checker.check(body, inventory, proposals, "program", oppositions=oppositions)
        if classification_error is not None:
            raise classification_error
    return statements, checker


def required_capabilities(source, modules=None):
    """Return the resolved program’s declared or inferred capabilities in name order."""
    _, checker = _checked_program(source, modules)
    return tuple(sorted(checker.capabilities))


def _authorize(checker, grants):
    grants = None if grants is None else frozenset(grants)
    checker.grants = grants
    if grants is None:
        return
    granted = set(grants)
    if granted - _CAPABILITIES:
        raise ProgramError(f"unknown-capability: {min(granted - _CAPABILITIES)}")
    missing = checker.capabilities - granted
    if missing:
        position = _position(checker.source, checker.requires) if checker.requires else {}
        raise CapabilityError("missing-capability: " + ", ".join(sorted(missing)), **position)


def definition_hashes(source, modules=None):
    """Return content addresses for the resolved, type-checked program."""
    _, checker = _checked_program(source, modules)
    return checker.definition_hashes


def typecheck(source, modules=None, *, limits=None):
    """Return the parsed main program after resolving imports and checking flow."""
    statements, _ = _checked_program(source, modules, limits=limits)
    return statements


def _call_body(stmt, checker, world, borrows, env):
    name, exprs = stmt.args
    if name not in checker.procs:
        raise ProgramError(f"line {stmt.line}: unknown-proc: {name}")
    proc = checker.procs[name]
    params, body = proc.args[1], proc.args[-1]
    values = _evaluate_group(exprs, world, borrows, env, False, checker)
    return body, _Environment({param: value for (param, _), value in zip(params, values)})


def _validate_generation(generated, seed_value, world, env, checker, child):
    if not isinstance(generated, str):
        raise GenerationError("expected expression text")
    try:
        generated.encode("utf-8")
        parser = Parser(generated)
        candidate = parser.expr()
        parser.take("EOF")
        probe = copy(checker)
        bindings, closed_names, closed_borrows = checker.invent_scopes[id(child)]
        probe.bindings = ChainMap(bindings)
        probe.closed_borrows = closed_borrows
        probe.active_proposals = world.proposals
        probe.closed_names = closed_names.copy()
        probe.expr_type(candidate, top=True)
        candidate_value = evaluate(candidate, world, env=env, checker=probe)
        if not _same_value(candidate_value, seed_value):
            raise GenerationError("generated value differs from seed")
        return _material_mentions(candidate, env, checker.columns)
    except LimitError:
        raise
    except (ValueError, RecursionError) as exc:
        raise GenerationError(str(exc)) from exc


def _indexed_name(stmt, checker, env):
    # Naming is author-side work. Pure function calls in an ID consume no world steps.
    index = evaluate(stmt.proposal_index, World(), env=env, checker=checker, condition=True)
    if type(index) is not int or index < 0:
        raise TypeError(f"line {stmt.line}: proposal-index: expected nonnegative int")
    return stmt.args[2] + str(index)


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
        if child.proposal_index:
            pid = _indexed_name(child, checker, env)
        if pid in world.proposals:
            raise ProgramError(f"line {child.line}: repeated proposal {pid}")
        seed_rendered = render_expr(expr)
        validation_world = copy(world)
        validation_world.usage = world.usage.copy()
        validation_world.rng_state = world.rng_state.copy()
        validation_world.rng_log = world.rng_log.copy()
        validation_world.rng_draw_counts = world.rng_draw_counts.copy()
        seed_value = evaluate(expr, world, env=env, checker=checker)
        proposal = Proposal(seed_rendered, actor, child.line, value=seed_value,
                            origin="author", generated=True, provider=provider.name)
        try:
            _charge(world, checker.limits, "author")
            generated = provider.invent(seed_rendered, actor)
            proposal.material_mentions = _validate_generation(
                generated, seed_value, validation_world, env, checker, child)
            proposal.expression = generated
        except GenerationError as exc:
            error = VerifyError("generation-failed:", pid, str(exc), **_position(checker.source, child))
            proposal.status = "quarantined"
            proposal.generation_failed = True
            proposal.reasons.append(str(error))
            entry["error"] = error
        world.proposals[pid] = proposal
        checker.base_rows = None
        entry["generated"] = pid
    else:
        raise ProgramError(f"line {child.line}: author block allows only author effects: {child.kind}")
    if "error" in entry:
        world.errors.append(entry["error"])
    world.log.append(entry)


def _execute(statements, world, events, witnesses, backing, numbered_instances, checker, provider, borrows=None, env=None, *, author=False):
    if env is None:
        env = _Environment()
    if borrows is None:
        borrows = {}
    for index, stmt in enumerate(statements):
        with _diagnostics(checker.source, (stmt,)):
            if checker.flow_inputs is not None:
                checker.continuations.append((statements, index + 1, env))
            checker.worker_snapshot = None
            if checker.depth == 0:
                checker.snapshot = None
                if checker.uses_relations and stmt.kind in ("call", "if", "view", "repeat", "author"):
                    checker.snapshot = _observation(checker, world)
                    checker.materialized = False
            checker.depth += 1
            previous_statement = checker.current_statement
            checker.current_statement = stmt
            try:
                _execute_statement(stmt, index, world, events, witnesses, backing, numbered_instances,
                                   checker, provider, borrows, env, author)
            finally:
                checker.depth -= 1
                checker.current_statement = previous_statement
                if checker.flow_inputs is not None:
                    checker.continuations.pop()


def _move_lots(world, key, quantity):
    record = world.resource_provenance.get(key, {})
    lots = record.get("lots", [])
    moved = []
    retained = []
    for lot in lots:
        take = min(quantity, lot["quantity"])
        if take:
            moved.append(dict(lot, quantity=take))
            quantity -= take
        if take < lot["quantity"]:
            retained.append(dict(lot, quantity=lot["quantity"] - take))
    if quantity:
        moved.append(dict(source="unknown", quantity=quantity))
    record["lots"] = retained
    return moved


def _record_lots(world, key, record, additions):
    lots = world.resource_provenance.get(key, {}).get("lots", [])
    for lot in additions:
        if lot["quantity"]:
            lots.append(lot)
    world.resource_provenance[key] = dict(record, lots=lots)


def _execute_statement(stmt, index, world, events, witnesses, backing, numbered_instances,
                       checker, provider, borrows, env, author):
    if stmt.kind == "repeat":
        expr, body = stmt.args
        count = evaluate(expr, world, borrows, env, condition=True, checker=checker)
        if type(count) is not int:
            raise TypeError(f"line {stmt.line}: repeat-count: expected int")
        if count < 0:
            raise ProgramError(f"line {stmt.line}: repeat-count: negative count {count}")
        if checker.amend_bindings is not None and expr[0] != "int":
            checker.amend_bindings.append((stmt.raw, count))
        for i in range(count):
            _charge(world, checker.limits, "steps", line=stmt.line)
            local = env.copy()
            if stmt.repeat_index:
                local[stmt.repeat_index] = i
                local.mentions[stmt.repeat_index] = ()
            _execute(body, world, events, witnesses, backing, numbered_instances, checker,
                     provider, borrows, local)
        return
    if stmt.kind in ("limits", "requires", "version", "on"):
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
        local = env.copy()
        if stmt.kind == "view":
            holder, material, name, body = stmt.args
            scope = {**borrows, name: (holder, material)}
            local.mentions.pop(name, None)
        else:
            body, = stmt.args
            if checker.uses_relations and checker.tick_depth == 0:
                checker.snapshot = _observation(checker, world)
                checker.materialized = False
            checker.tick_depth += 1
        _execute(body, world, events, witnesses, backing, numbered_instances, checker, provider, scope, local)
        if stmt.kind == "tick":
            checker.tick_depth -= 1
            if checker.tick_depth == 0:
                checker.snapshot = None
            if not checker.in_amend:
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
            if count:
                checker.base_rows = None
            record = {"source": "hold", "line": child.line}
            _record_lots(world, (actor, material), record, [dict(record, quantity=count)])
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
        result = evaluate(condition, world, borrows, env, condition=True, checker=checker)
        if type(result) is not bool:
            raise ProgramError(f"line {line}: non-bool-condition: if requires bool")
        entry.update(condition=render_expr(condition), branch="then" if result else "else")
        world.log.append(entry)
        _execute(then_body if result else else_body, world, events, witnesses, backing,
                 numbered_instances, checker, provider, borrows, env.copy())
        return
    if stmt.kind == "let":
        name, expr = stmt.args
        mentions = _material_mentions(expr, env, checker.columns)
        env[name] = evaluate(expr, world, borrows, env, checker=checker)
        env.mentions[name] = mentions
    elif stmt.kind == "propose":
        expr, actor, pid = stmt.args
        if stmt.proposal_index:
            pid = _indexed_name(stmt, checker, env)
            if checker.amend_bindings is not None:
                checker.amend_bindings.append((stmt.raw, pid))
        if pid in world.proposals:
            raise ProgramError(f"line {line}: repeated proposal {pid}")
        world.proposals[pid] = Proposal(
            render_expr(expr), actor, line, value=evaluate(expr, world, borrows, env, checker=checker),
            material_mentions=_material_mentions(expr, env, checker.columns))
        checker.base_rows = None
    elif stmt.kind in ("promote", "revive", "retract"):
        action = stmt.kind
        pid, minimum, items = stmt.args
        proposal = world.proposals.get(pid)
        if proposal is None:
            raise ProgramError(f"line {line}: proposal unavailable: {pid}")
        threshold = evaluate(minimum, world, borrows, env, checker=checker) if minimum is not None else (world.gate or 2)
        threshold = max(threshold, world.gate or 2, 5 if pid in numbered_instances else 1)
        entry["threshold"] = threshold
        required_status = {"revive": ("quarantined", "retracted"), "promote": ("proposed",),
                           "retract": ("promoted",)}[action]
        previous_status = proposal.status
        if proposal.generation_failed or proposal.status not in required_status:
            error = VerifyError("invalid-state:", pid, f"{action} not allowed from {proposal.status}")
        else:
            provenance = world.fact_provenance.get(pid, {})
            records = {}
            used = provenance.get("observations", {})
            error, ids = verify(pid, proposal.actor, items, threshold, world,
                                witnesses, events, backing or {}, limits=checker.limits,
                                target_expression=proposal.expression, target_value=proposal.value,
                                direction="refutes" if action == "retract" else "supports",
                                used=used, records=records)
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
                provenance["observations"].update(records)
                provenance.setdefault("retractions", []).append({
                    "line": line, "evidence": list(ids), "prior_evidence": list(proposal.evidence),
                })
                entry["evidence"] = ids
            else:
                proposal.status = "promoted"
                proposal.evidence = ids
                world.facts[pid] = proposal.expression
                world.fact_provenance[pid] = {
                    **provenance, "observations": {**used, **records},
                    "actor": proposal.actor, "line": proposal.line, "origin": proposal.origin,
                    "generated": proposal.generated, "provider": proposal.provider,
                    "evidence": list(ids), "expression": proposal.expression,
                }
                entry["evidence"] = ids
        if proposal.status != previous_status:
            checker.base_rows = None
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
            if proposal.status != "quarantined":
                checker.base_rows = None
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
        if costs != products:
            checker.base_rows = None
        for name, count in costs.items():
            world.inventory[actor, name] -= count
            _move_lots(world, (actor, name), count)
        for name, count in products.items():
            world.inventory[actor, name] += count
            record = {
                "source": "forge", "actor": actor, "line": line, "consumes": dict(costs),
            }
            _record_lots(world, (actor, name), record, [dict(record, quantity=count)])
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
            additions = [dict(record, quantity=count)]
        else:
            if world.inventory[key] < count:
                raise ProgramError(f"line {line}: unbacked-{stmt.kind}: {actor} lacks {material} x{count}")
            world.inventory[key] -= count
            additions = _move_lots(world, key, count)
            if stmt.kind == "transfer":
                key = stmt.args[3], material
                world.inventory[key] += count
            else:
                entry["discarded"] = {"actor": actor, "material": material, "count": count}
        if count and (stmt.kind != "transfer" or actor != stmt.args[3]):
            checker.base_rows = None
        _record_lots(world, key, record, additions if stmt.kind != "discard" else [])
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
                        if checker.uses_relations and not checker.tick_depth:
                            checker.snapshot = _observation(checker, world)
                            checker.materialized = False
                        checker.depth += 1
                        try:
                            _execute(checker.handlers[name], world, events, witnesses, backing,
                                     numbered_instances, checker, provider, env=checker.program_env.copy())
                        finally:
                            checker.depth -= 1
    finally:
        checker.delivering = False


def _decode(literal):
    return json.loads(literal.replace("\r", r"\r").replace("\n", r"\n"))


def _expr_children(expr):
    if expr[0] == "construct":
        return (e for _, e in expr[3])
    if expr[0] == "match":
        return (expr[2], *(e for _, e in expr[3]))
    if expr[0] in ("apply", "list"):
        return expr[-1]
    return (child for child in expr[2:] if isinstance(child, tuple))


def _walk_expr(expr):
    yield expr
    for child in _expr_children(expr):
        yield from _walk_expr(child)


def _statement_expressions(stmt):
    args = stmt.args
    if stmt.kind == "func":
        return args[-1:]
    if stmt.proposal_index:
        return (args[0], stmt.proposal_index)
    if stmt.kind in ("if", "repeat", "propose", "invent"):
        return args[:1]
    if stmt.kind == "let":
        return args[1:]
    if stmt.kind in ("promote", "revive", "retract") and args[1] is not None:
        return args[1:2]
    if stmt.kind == "call":
        return args[1]
    if stmt.kind == "opposes":
        return args
    return ()


def _needs_signature_checks(statements):
    """Keep flow inputs only when an amendment could invalidate typed consumers."""
    return any(stmt.kind == "amend" and any(child.kind in ("type", "func", "proc", "rule")
                                            for child in stmt.args[-1])
               for stmt in _walk_body(statements))


def _draws_rng(expr, columns):
    return "rng" not in columns and any(node[0] == "rng" for node in _walk_expr(expr))


def _required_layer(body, procs, columns):
    required, cause = "L3", "log"
    pending = [body]
    visited = set()
    while pending:
        for stmt in _walk_body(pending.pop()):
            kind = stmt.kind
            if kind in (*_DECLARATIONS, "opposes"):
                return "L1", kind
            if kind == "let" and _draws_rng(stmt.args[1], columns):
                required, cause = "L2", "rng"
            if kind == "call" and any(_draws_rng(expr, columns) for expr in stmt.args[1]):
                required, cause = "L2", "rng"
            if kind == "call" and stmt.args[0] in procs:
                name = stmt.args[0]
                if name not in visited:
                    visited.add(name)
                    pending.append(procs[name].args[-1])
            elif kind not in ("log", "let", "view", "if", "tick", "repeat", "setup", "hold"):
                required, cause = "L2", kind
    return required, cause


def _conforms(value, annotation, checker):
    if annotation.startswith("list["):
        return isinstance(value, list) and all(_conforms(v, annotation[5:-1], checker) for v in value)
    if annotation in _SCALARS:
        return type(value).__name__ == annotation
    if not isinstance(value, ADT) or value.name != annotation:
        return False
    schema = checker.ctors.get(value.ctor)
    return (schema is not None and schema[0] == annotation
            and dict(value.fields).keys() == dict(schema[1]).keys()
            and all(_conforms(value.get(k), t, checker) for k, t in schema[1]))


def _check_type_replacement(checker, candidate):
    """Recheck live consumers against the candidate declaration environment."""
    continuations = [*checker.continuations,
                     *((body, 0, checker.program_env) for body in checker.handlers.values())]
    for body, start, env in continuations:
        remaining = body[start:]
        if not remaining:
            continue
        scopes, borrows, context, inventory, proposals = checker.flow_inputs[id(remaining[0])]
        probe = copy(candidate)
        probe.bindings = ChainMap(*(m.copy() for m in scopes.maps))
        probe.static_values = ChainMap({k: v for k, v in env.items() if type(v) is int})
        probe.borrows = borrows.copy()
        probe.closed_names = checker.closed_names.copy()
        probe.closed_borrows = checker.closed_borrows.copy()
        probe.pending_sources = checker.pending_sources.copy()
        probe.patch_ids = set()
        probe.snapshots = {}
        probe.flow_inputs = None
        for stmt in _walk_body(remaining):
            for expr in _statement_expressions(stmt):
                for kind, line, name, *_ in _walk_expr(expr):
                    if kind == "rule" and name in env and name in scopes:
                        if not _conforms(env[name], scopes[name], probe):
                            raise TypeError(f"line {line}: type-mismatch: live binding {name} expects {scopes[name]}")
        probe.check(remaining, inventory.copy() if inventory is not None else None,
                    proposals.copy(), context)


def _charge_world_copy(world, limits):
    # Charge full groups of 64 visited entries. Charge incrementally before allocation.
    remaining = 64
    def visit(value):
        nonlocal remaining
        remaining -= 1
        if remaining == 0:
            _charge(world, limits, "steps", min(64, limits["steps"] - world.usage["steps"] + 1))
            remaining = 64
        if isinstance(value, dict):
            items = value.values()
        elif isinstance(value, (list, tuple)):
            items = value
        elif hasattr(value, "__dict__"):
            items = vars(value).values()
        else:
            return
        for item in items:
            visit(item)
    visit(world)


def _execute_amend(stmt, world, events, witnesses, backing, numbered_instances, checker, provider, borrows):
    context = events, witnesses, backing, numbered_instances, checker, provider, borrows
    line = stmt.line
    patch = _patch(stmt)
    start_usage = world.usage.copy()
    start_usage["steps"] -= 1  # statement already charged
    errors_before = len(world.errors)
    header, body = stmt.args[-2:]
    if patch.id in world.patches:
        raise ProgramError(f"line {line}: repeated patch {patch.id}")
    required, cause = _required_layer(body, checker.procs, checker.columns)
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
        observations = {}
        funcs = checker.funcs.keys() | {s.args[0] for s in body if s.kind == "func"}
        error, patch.evidence_ids = verify(
            patch.id, patch.actor, patch.evidence, max(2, world.gate or 2) if patch.layer == "L1" else 1,
            world, witnesses, events, backing or {}, limits=checker.limits,
            target_expression=_definition_block(body, funcs), require_content=patch.layer == "L1", records=observations,
        )
        if error:
            error = replace(error, **_position(checker.source, stmt, stmt.start + len(header)))
            world.errors.append(error)
            patch.reasons.append(str(error))
    elif patch.layer == "L1":
        error = VerifyError("missing-evidence:", patch.id, "L1 amendment requires evidence",
                            **_position(checker.source, stmt, stmt.start + len(header)))
        world.errors.append(error)
        patch.reasons.append(str(error))

    trial = None
    if not patch.reasons:
        try:
            patch_namespaces = copy(checker.namespaces)
            patch_namespaces.oppositions = deepcopy(checker.namespaces.oppositions)
            additions = [child for child in body if child.kind in ("actor", "rule", "world", "proc", "func", "type")]
            patch_namespaces.declarations = checker.namespaces.declarations.copy()
            declared = set()
            for child in additions:
                key = child.kind, child.args[0]
                if child.kind == "type" and (key in declared or any(
                    kind in ("world", "actor", "recipe", "proc", "rule", "func") and name == key[1]
                    for kind, name in patch_namespaces.declarations
                )):
                    raise TypeError(f"line {child.line}: repeated-type: {key[1]}")
                if key in declared or (key in patch_namespaces.declarations and child.kind not in ("proc", "rule", "func", "type")):
                    raise TypeError(f"line {child.line}: repeated {child.kind} {child.args[0]}")
                declared.add(key)
                patch_namespaces.declarations[key] = checker.module, child.exported
            retained = [proc for name, proc in checker.procs.items() if ("proc", name) not in declared]
            retained.extend(func for name, func in checker.funcs.items() if ("func", name) not in declared)
            retained.extend(stmt for name, stmt in checker.types.items() if ("type", name) not in declared)
            retained_rules = {name: line for name, line in checker.rules.items() if ("rule", name) not in declared}
            retained.extend(stmt for name, stmt in checker.derived.items() if name in retained_rules)
            for definition in retained:
                if definition.kind == "rule":
                    retained_rules.pop(definition.args[0])
            patch_checker = _Checker((*retained, *additions), checker.source, patch_namespaces,
                                     inherited_rules=retained_rules)
            patch_checker.uses_relations = checker.uses_relations or any(
                _is_query(n, patch_checker.columns) for child in _walk_body(body)
                for expr in _statement_expressions(child) for n in _walk_expr(expr))
            patch_checker.rule_definitions = checker.rule_definitions.copy()
            patch_checker.executor = checker.executor
            patch_checker.unit_batch_size = checker.unit_batch_size
            patch_checker.depth = checker.depth
            patch_checker.tick_depth = checker.tick_depth
            patch_checker.prepare_rendering(body)
            patch_checker.handlers = checker.handlers
            patch_checker.in_amend = True
            # Trial-only resolutions: do not re-evaluate expressions on the final
            # world or change steps, RNG state, or the persistent log.
            patch_checker.amend_bindings = []
            patch_checker.program_env = checker.program_env
            patch_checker.module = checker.module
            patch_checker.actors.update(checker.actors)
            patch_checker.gate = checker.gate
            patch_checker.economy = deepcopy(checker.economy)
            for child in _walk_body(body):
                if child.kind in ("setup", "hold"):
                    raise TypeError(f"line {child.line}: hold-in-amend: {child.kind}")
            for child in body:
                if child.kind == "opposes":
                    patch_checker.prepare_rendering((child,))
                    patch_checker.namespaces.declare_opposition(child, checker.source)
            patch_checker.declare_economy(body, amend=True)
            oppositions = [child for child in body if child.kind == "opposes"]
            body = tuple(child for child in body if child.kind not in (*_DECLARATIONS, "opposes"))
            patch_checker.limits = checker.limits
            with _diagnostics(checker.source, body):
                patch_checker.check(body, world.inventory.copy(),
                                    checker.snapshots[id(stmt)][1].copy(), "amend", oppositions=oppositions)
            changed_types = any(s.kind == "type" and s.args[0] in checker.types
                                and s.args != checker.types[s.args[0]].args for s in additions)
            changed_signatures = any(
                s.kind == "func" and s.args[0] in checker.funcs and s.args[1:3] != checker.funcs[s.args[0]].args[1:3]
                or s.kind == "proc" and s.args[0] in checker.procs and s.args[1] != checker.procs[s.args[0]].args[1]
                for s in additions
            )
            if checker.flow_inputs is not None and (changed_types or changed_signatures or checker.columns != patch_checker.columns):
                _check_type_replacement(checker, patch_checker)
            _charge_world_copy(world, checker.limits)
            trial = deepcopy(world)
        except ProgramError as error:
            patch.reasons.append(str(error))
        else:
            try:
                with _diagnostics(checker.source, body):
                    _install_economy(trial, patch_checker)
                    # Trial and installation start at the same observation boundary.
                    # A tick already in progress retains its captured inputs.
                    if checker.snapshot is not None:
                        patch_checker.snapshot = deepcopy(checker.snapshot)
                        patch_checker.materialized = checker.materialized
                        for relation in patch_checker.columns:
                            patch_checker.snapshot.setdefault(relation, {})
                    elif patch_checker.uses_relations:
                        patch_checker.snapshot = _base_relations(patch_checker, trial)
                    _execute(body, trial, events, witnesses, backing, numbered_instances,
                             patch_checker, provider, borrows)
            except (ProgramError, json.JSONDecodeError) as error:
                patch.reasons.append(str(error))
            trial_errors = trial.errors[errors_before:]
            world.errors.extend(trial_errors)
            patch.reasons.extend(str(error) for error in trial_errors)
            if not patch.reasons:
                if __package__:
                    from . import livepatch
                else:
                    import livepatch
                patch.reasons.extend(livepatch._verify_effects(
                    world, trial, patch, procedures=patch_checker.procs,
                    handlers=patch_checker.handlers, bindings=patch_checker.amend_bindings))
                if not patch.reasons and patch.layer != "L3":
                    try:
                        passed = livepatch._reference_regression(trial, world, checker.grants)
                    except Exception as exc:
                        patch.reasons.extend(["regression-failure", str(exc)])
                    else:
                        if not passed:
                            patch.reasons.append("regression-failure")
    if patch.reasons:
        if trial is not None:
            world.usage.update(trial.usage)
        recorded = {str(error) for error in world.errors[errors_before:]}
        for reason in patch.reasons:
            if reason not in recorded:
                world.errors.append(VerifyError("amend-failed:", patch.id, reason,
                                                **_position(checker.source, stmt)))
        # A trial can reclassify shared function and procedure bodies.
        if checker.types:
            checker.prepare_rendering((*checker.funcs.values(), *checker.procs.values()))
        patch.status = "quarantined"
    else:
        hashes, records = _classify_definitions(stmt.args[-1], checker.definition_records)
        patch.definition_changes = tuple(
            dict(kind=kind, name=name, before=checker.definition_hashes.get((kind, name)), after=digest)
            for (kind, name), digest in hashes.items()
        )
        world.snapshots[patch.id] = {name: deepcopy(getattr(world, name))
                                     for name in ("inventory", "proposals", "facts", "errors", "log",
                                                  "fact_provenance", "resource_provenance", "rng_state", "rng_log",
                                                  "rng_draw_counts", "usage",
                                                  "sources", "worth", "recipes", "gate", "tick_count",
                                                  "oppositions", "rule_definitions", "rule_dependencies", "numbered_instances")}
        checker.definition_hashes.update(hashes)
        checker.definition_records = records
        checker.uses_relations |= patch_checker.uses_relations
        checker.namespaces.declarations = patch_namespaces.declarations
        checker.namespaces.oppositions = patch_namespaces.oppositions
        checker.funcs = patch_checker.funcs
        checker.types, checker.ctors = patch_checker.types, patch_checker.ctors
        if changed_types:
            for statements, start, _ in checker.continuations:
                checker.prepare_rendering(statements[start:])
            for handler in checker.handlers.values():
                checker.prepare_rendering(handler)
        checker.procs = patch_checker.procs
        checker.author_effects = patch_checker.author_effects
        checker.forges = patch_checker.forges
        if checker.columns != patch_checker.columns or changed_types or world.recipes != patch_checker.economy["recipe"]:
            checker.base_rows = None
        checker.columns, checker.derived, checker.plan = patch_checker.columns, patch_checker.derived, patch_checker.plan
        checker.proposal_relations = patch_checker.proposal_relations
        checker.rules = patch_checker.rules
        checker.actors = patch_checker.actors
        checker.gate = patch_checker.gate
        checker.economy = patch_checker.economy
        for child in additions:
            if child.kind == "rule":
                checker.rule_definitions[child.args[0]] = (
                    checker.module, child.exported, _law_source(child))
        _install_economy(world, checker)
        if checker.uses_relations:
            if checker.snapshot is None:
                checker.snapshot = _observation(checker, world)
                checker.materialized = False
            else:
                for relation in checker.columns:
                    checker.snapshot.setdefault(relation, {})
        main_queue = checker.queue
        checker.queue = []
        checker.in_amend = True
        try:
            _execute(body, world, *context)
        finally:
            checker.queue = main_queue
            checker.in_amend = False
        patch.status = "promoted"
    world.patches[patch.id] = patch
    record = {"id": patch.id, "layer": patch.layer, "actor": patch.actor,
              "origin": patch.origin, "status": patch.status, "reasons": list(patch.reasons)}
    if patch.evidence_ids:
        record["observations"] = observations
    if patch.status == "promoted":
        world.patch_log.append(dict(record, definition_changes=patch.definition_changes,
                                    start_usage=start_usage, snapshot_usage=world.snapshots[patch.id]["usage"].copy(),
                                    end_usage=world.usage.copy(), end_errors=len(world.errors),
                                    end_log=len(world.log) + 1))
    else:
        world.patch_log.append(record)
    world.log.append({"line": line, "statement": header, **record})


def _install_economy(world, checker):
    world.oppositions = {k: tuple(sorted(v)) for k, v in checker.namespaces.oppositions.items()}
    world.rule_definitions = checker.rule_definitions.copy()
    world.rule_dependencies = _rule_dependencies(world.rule_definitions, checker)
    world.gate = checker.gate
    world.worth.update(checker.economy["worth"])
    world.recipes.update(checker.economy["recipe"])
    for material, budget in checker.economy["source"].items():
        world.sources.setdefault(material, {"budget": budget, "drawn": 0})


def _execute_program(world, checker, events, witnesses, backing, numbered_instances, provider,
                     parallel, workers):
    world.numbered_instances = tuple(sorted(set(numbered_instances)))
    _install_economy(world, checker)
    if provider is None:
        provider = MockProvider()
    context = (_normalize_registry(events), _normalize_registry(witnesses),
               _normalize_backing(backing), set(world.numbered_instances), checker, provider)
    execution = ThreadPoolExecutor(max_workers=workers) if parallel else nullcontext()
    with execution as executor:
        checker.executor = executor
        if parallel and workers is not None:
            checker.unit_batch_size = workers
        for owner, setup in checker.namespaces.setups:
            with checker.in_module(owner):
                _execute((setup,), world, *context)
        _execute(checker.namespaces.ordered[None], world, *context, env=checker.program_env)
        _deliver(world, *context)
    return world


def _transaction(world, *args):
    staged = World()
    try:
        if world is not None:
            staged = deepcopy(world)
        _execute_program(staged, *args)
    except Exception as cause:
        error = cause if isinstance(cause, ProgramError) else ProgramError(str(cause))
        if world is None:
            world = World()
        world.errors.append(VerifyError("runtime-fault:", "", str(error), error.line, error.column,
                                        error.end_line, error.end_column, error.start, error.end,
                                        error.excerpt))
        error.attempted_usage = staged.usage.copy()
        error.world = world
        if error is cause:
            raise
        raise error from cause
    if world is None:
        return staged
    vars(world).update(vars(staged))
    return world


def _prepare_execution(source, modules, grants, *, world=None, numbered_instances=None, **options):
    try:
        if world is not None and numbered_instances is not None and set(numbered_instances) != set(world.numbered_instances):
            raise TypeError("declaration-in-amend: changing numbered classification requires L1")
        _, checker = _checked_program(source, modules, world=world, **options)
        _authorize(checker, grants)
        return checker
    except ProgramError:
        raise
    except Exception as exc:
        raise ProgramError(str(exc)) from exc


def run(source, *, witnesses=(), events=(), backing=None, numbered_instances=(), provider=None,
        modules=None, limits=None, grants=None, parallel=False, workers=None):
    """backing maps a target to an attested source ID. Numbered IDs require five proofs."""
    checker = _prepare_execution(source, modules, grants, limits=limits)
    return _transaction(None, checker, events, witnesses, backing, numbered_instances, provider,
                            parallel, workers)


def resume(world, source, *, witnesses=(), events=(), backing=None, numbered_instances=None, provider=None,
           modules=None, limits=None, grants=None, parallel=False, workers=None):
    """Type-check and execute a fragment as a continuation of an existing world; mutates and returns world."""
    checker = _prepare_execution(source, modules, grants, world=world, limits=limits,
                                 numbered_instances=numbered_instances)
    numbered_instances = world.numbered_instances
    return _transaction(world, checker, events, witnesses, backing, numbered_instances, provider,
                            parallel, workers)
