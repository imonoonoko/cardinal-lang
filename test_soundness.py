"""N10 grammar-based checks through Cardinal's public checker and interpreter."""
from collections import Counter
from dataclasses import dataclass
import random

import cardinal
import persistence


SEED = 10
TARGETS = tuple(f"p{i}" for i in range(40))
WITNESSES = {"milla": dict(registrar="milla", about=TARGETS)}
EVENTS = {"event42": dict(registrar="archive", about=TARGETS)}
CATEGORIES = (
    "expressions", "let", "conditionals", "view",
    "procedures", "lifecycle", "author", "tick", "collections", "functions", "effects", "datatypes", "derived",
)


@dataclass(frozen=True)
class Case:
    kind: str
    category: str
    source: str
    expected_error: str | None = None


def generate_cases(seed):
    """Build valid grammar forms with bounded, seeded parameters."""
    rng = random.Random(seed)
    cases = []
    for category in CATEGORIES:
        for kind, count in (("well", 40), ("ill", 20)):
            for index in range(count):
                actor = rng.choice(("pip", "tom", "goron"))
                material, product = rng.choice((("ore", "blade"), ("wheat", "bar")))
                n = rng.randint(2, 20)
                value = rng.randint(1, 1000)
                pid, other = f"p{index}", f"q{index}"
                label = f'"{material}{value}"'
                setup = f"setup {{ hold {actor} {material} x{n} }}"
                setup = f"worth {material} = 1 worth {product} = 1 recipe make consumes {material} produces {product}\n{setup}"
                forge = f"forge make by {actor}"
                count_expr = f"count({actor}, {material})"
                propose = f"propose {value} by {actor} as {pid}"
                witness = "witness(milla)"
                event = "log_ref(#event42)"
                promote = f"promote {pid} when evidence >= "
                quarantine = f'quarantine {pid} because {label}'
                op = rng.choice(("/", "%"))
                compare = rng.choice(("<", ">=", "==", "!="))
                expression = (
                    f"(({value} + rng({n})) {op} ({count_expr} + 1))",
                    f"{label} + \" ready\"",
                    f"not ({value} {compare} {n}) or {count_expr} >= 1",
                    f"({value} - {n}) {op} {n}",
                )[index % 4]
                annotation = ("effects { propose }", "effects { propose, rng }", "")[index % 3]
                if kind == "well":
                    templates = {
                        "derived": (f'{setup} worth final = 1 recipe finish consumes {product} produces final '
                                    'rule path "" { path(x,y) :- produces(r,x,_), consumes(r,y,_) '
                                    'path(x,y) :- path(x,z), path(z,y) } '
                                    'rule leaves "" { leaves(y) :- path(_,y), not path(y,_) } '
                                    f'propose listof leaves by {actor} as {pid}'),
                        "effects": f"proc f() {annotation} {{ {propose} }} call f()",
                        "datatypes": (f"type t = A(n:int) | B(n:int) let x = {('A', 'B')[index % 2]}(n:{value}) "
                                      f"propose match x {{ A(k) => k, B(_) => x.n }} by {actor} as {pid}"),
                        "functions": (
                            f"func add(x:int):int=x + {n} "
                            f"propose sum(map([add({value}), {n}], add)) by {actor} as {pid}"
                        ),
                        "collections": (
                            f"let xs = [{value}, {n}] + []\n"
                            f"if len(xs) == 2 and xs[{index % 2}] > 0 {{ "
                            f"propose xs + [{n}] by {actor} as {pid} }}"
                        ),
                        "expressions": f"{setup}\npropose {expression} by {actor} as {pid}",
                        "let": (
                            f"let name = {label}\nlet amount = {value} + {n}\n"
                            f"let ready = amount > {n}\n"
                            f"if ready {{ propose name by {actor} as {pid} }}"
                        ),
                        "conditionals": (
                            f"if {value} {compare} {n} {{ {propose} }} "
                            f"else {{ if {n} > 0 {{ propose {label} by {actor} as {other} }} }}"
                        ),
                        "view": (
                            f"{setup}\nview {actor} {material} as held in {{\n"
                            f"  view {actor} {product} as made in {{\n"
                            f"    propose held + made + {value} by {actor} as {pid}\n"
                            f"    propose origin of held by {actor} as {other}\n"
                            "  }\n}"
                        ),
                        "procedures": (
                            "proc report(amount: int, ready: bool, name: str) {\n"
                            f"  if ready {{ propose amount by {actor} as {pid} }} "
                            f"else {{ propose name by {actor} as {other} }}\n"
                            f"}}\ncall report({value}, {value} {compare} {n}, {label})"
                        ),
                        "lifecycle": (
                            f"{setup}\n{forge}\n{propose}\n"
                            f"{promote}2 with {witness}, material({material})\n"
                            f"enact {pid}\n{quarantine}\n"
                            f"revive {pid} when evidence >= 2 with {witness}, {event}"
                            if index % 2 == 0 else
                            f"{setup}\n{propose}\n"
                            f"{promote}{count_expr} + 1 with {witness}"
                        ),
                        "author": (
                            f"author {{ narrate {label} "
                            f"invent quest({label}) by {actor} as {pid} }}\n"
                            f"{promote}1 with {rng.choice((witness, event))}"
                        ),
                        "tick": (
                            f"{setup}\ntick {{\n  {forge}\n"
                            f"  tick {{ let amount = {value} + {count_expr}\n"
                            f"    propose amount by {actor} as {pid}\n"
                            f"    {promote}1 with {witness}\n  }}\n}}"
                        ),
                    }
                    cases.append(Case(kind, category, templates[category]))
                else:
                    templates = {
                        "derived": (
                            (f'rule d "" {{ d({n}) :- not d({n}) }}', "unstratified-rule:"),
                            (f'rule d "" {{ d(x) :- fact({label}) }}', "unsafe-rule:"),
                            (f'rule d "" {{ d(x) :- missing{index}(x) }}', "unknown-relation:"),
                        )[index % 3],
                        "effects": (
                            (f"proc f() effects {{}} {{ {propose} }}", "undeclared-effect:"),
                            (f"requires events {propose} {promote}2 with {witness}", "undeclared-capability:"),
                        )[index % 2],
                        "datatypes": (
                            (f"type t = A | B let x = match A {{ A => {value} }}", "non-exhaustive-match:"),
                            (f"type t = A(n:int) let x = A(n:{label})", "type-mismatch:"),
                            (f"type t = A(n:int) let x = A(n:{n}).missing", "unknown-field:"),
                        )[index % 3],
                        "functions": (
                            (f"func f(): int = rng({n})", "impure-func:"),
                            (f"func f(x:int):int=f(x + {n})", "recursive-func:"),
                            (f"func f():bool={value}", "type-mismatch:"),
                            (f"func f(x:int):int=x let xs=filter([{value}],f)", "type-mismatch:"),
                        )[index % 4],
                        "collections": (
                            (f"let xs = [{value}, true]", "type-mismatch:"),
                            (f"let xs = [{value}] + [{label}]", "type-mismatch:"),
                            (f"let xs = len({value})", "type-mismatch:"),
                            (f"let xs = {value}[0]", "type-mismatch:"),
                            (f"let xs = [{value}][true]", "type-mismatch:"),
                            (f"let xs = [{value}] < [{n}]", "type-mismatch:"),
                            (f"if [{value}] {{ {propose} }}", "non-bool-condition:"),
                            (f"{propose}\n{promote}[{n}] with {witness}", "type-mismatch:"),
                            (f"proc f(xs: list[str]) {{}} call f([{value}])", "type-mismatch:"),
                        )[index % 9],
                        "expressions": (f"propose {value} + {label} by {actor} as {pid}", "type-mismatch:"),
                        "let": (f"let amount = {value}\nlet amount = {n}", "repeated-binding:"),
                        "conditionals": (f"if {value} {{ {propose} }}", "non-bool-condition:"),
                        "view": (f"{setup}\nview {actor} {material} as held in {{ {forge} }}", "borrow-violation:"),
                        "procedures": (
                            f"proc report(amount: int) {{ {propose} }}\ncall report({label})",
                            "type-mismatch:",
                        ),
                        "lifecycle": (f"{propose}\nenact {pid}", "implicit-conversion:"),
                        "author": (f"author {{ invent not {value} by {actor} as {pid} }}", "type-mismatch:"),
                        "tick": (
                            f"tick {{ let amount = {value} }}\nlet outside = amount",
                            "scope-escape:",
                        ),
                    }
                    source, expected_error = templates[category]
                    cases.append(Case(kind, category, source, expected_error))
    return cases


def _statement_spans(statements):
    for statement in statements:
        yield statement.start, statement.end
        for argument in statement.args:
            if isinstance(argument, tuple) and argument and isinstance(argument[0], cardinal.Statement):
                yield from _statement_spans(argument)


def minimize(source, predicate):
    """Greedily remove individual statements, including those inside blocks."""
    source = source.strip()
    while True:
        for start, end in _statement_spans(cardinal.Parser(source).parse()):
            candidate = (source[:start] + source[end:]).strip()
            try:
                cardinal.Parser(candidate).parse()
            except cardinal.ProgramError:
                continue
            if predicate(candidate):
                source = candidate
                break
        else:
            return source


def _run(source, **strategy):
    return cardinal.run(source, witnesses=WITNESSES, events=EVENTS,
                        provider=cardinal.MockProvider(), **strategy)


def _exception(operation, source):
    try:
        operation(source)
    except Exception as exc:
        return exc
    return None


def _well_failure(source):
    error = _exception(cardinal.typecheck, source)
    if error is not None:
        return f"typecheck raised {type(error).__name__}", str(error)
    error = _exception(_run, source)
    if error is not None:
        return f"run raised {type(error).__name__}", str(error)
    return None


def _ill_failure(source, expected_error):
    error = _exception(cardinal.typecheck, source)
    if error is None:
        return "accepted ill-typed source", f"expected {expected_error!r}"
    if not isinstance(error, cardinal.TypeError) or expected_error not in str(error):
        return f"unexpected {type(error).__name__}", f"expected {expected_error!r}, got {error}"
    return None


def _execution_failure(source):
    try:
        first, second = _run(source), _run(source)
    except Exception:
        return None  # Execution exceptions are checked by well_typed_never_raises.
    fields = ("facts", "proposals", "inventory", "errors", "usage")
    differences = tuple(name for name in fields if getattr(first, name) != getattr(second, name))
    if differences:
        return differences, f"execution differs in {', '.join(differences)}"
    return None


def _parallel_failure(source):
    def observed(world):
        return (persistence.serialize_world(world).encode("utf-8"), world.log,
                list(map(str, world.errors)), world.usage)

    try:
        expected = observed(_run(source, parallel=False))
    except cardinal.ProgramError:
        return None  # Minimization can produce an invalid program.
    for workers in (1, 2, 4):
        try:
            actual = observed(_run(source, parallel=True, workers=workers))
        except Exception as error:
            return type(error).__name__, f"workers={workers}: {error}"
        if actual != expected:
            return "parallel mismatch", f"workers={workers}"
    return None


def parallel_execution(seed, cases):
    _check_cases(seed, cases, "well", lambda case, source: _parallel_failure(source))


def _check_cases(seed, cases, kind, failure):
    counterexamples = []
    for case in cases:
        if case.kind != kind:
            continue
        result = failure(case, case.source)
        if result is None:
            continue

        def same_failure(candidate):
            reduced = failure(case, candidate)
            return reduced is not None and reduced[0] == result[0]

        minimized = minimize(case.source, same_failure)
        reason, detail = result
        counterexamples.append(
            f"seed={seed} category={case.category} kind={kind}: {reason}: {detail}\n"
            f"Source:\n{case.source}\nMinimized source:\n{minimized}"
        )
    assert not counterexamples, "\n\n".join(counterexamples)


def well_typed_never_raises(seed, cases):
    _check_cases(seed, cases, "well", lambda case, source: _well_failure(source))


def ill_typed_rejected_at_author_time(seed, cases):
    _check_cases(seed, cases, "ill", lambda case, source: _ill_failure(source, case.expected_error))


def determinism_of_generation(seed, cases):
    replay = generate_cases(seed)
    assert len(cases) == len(replay), f"seed={seed}: case counts differ"
    for original, regenerated in zip(cases, replay):
        assert original == regenerated, f"seed={seed}: {original!r} != {regenerated!r}"


def determinism_of_execution(seed, cases):
    _check_cases(seed, cases, "well", lambda case, source: _execution_failure(source))


def minimizer_shrinks_synthetic_counterexample():
    source = 'log "before"\ntick { log "inside"\nlet required = 42 }\nlog "after"'
    predicate = lambda candidate: "let required = 42" in candidate
    result = minimize(source, predicate)
    assert result == "tick { \nlet required = 42 }", result


def category_coverage(seed, cases):
    counts = Counter((case.category, case.kind) for case in cases)
    for category in CATEGORIES:
        for kind, minimum in (("well", 40), ("ill", 20)):
            assert counts[category, kind] >= minimum, (seed, category, kind, counts)


if __name__ == "__main__":
    cases = generate_cases(SEED)
    counts = Counter((case.category, case.kind) for case in cases)
    print(f"seed={SEED}", flush=True)
    for category in CATEGORIES:
        print(f"{category}: well={counts[category, 'well']} ill={counts[category, 'ill']}", flush=True)
    totals = Counter(case.kind for case in cases)
    print(f"total: well={totals['well']} ill={totals['ill']} cases={len(cases)}", flush=True)
    for test in (well_typed_never_raises, ill_typed_rejected_at_author_time,
                 determinism_of_generation, determinism_of_execution, parallel_execution, category_coverage):
        test(SEED, cases)
        print(f"PASS {test.__name__}", flush=True)
    minimizer_shrinks_synthetic_counterexample()
    print("PASS minimizer_shrinks_synthetic_counterexample")
