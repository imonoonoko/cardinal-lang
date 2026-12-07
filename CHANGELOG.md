# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
This project is in the 0.x series: **no compatibility is guaranteed
between 0.x releases**, for the language, the interpreter API, or saved
world formats.

Version correspondence (three different numbers, do not confuse them):

| Thing | Current |
|---|---|
| Release (this changelog) | 0.2.0 |
| Language specification | SPEC v8.0 (the number counts revisions of the design document; it is not a maturity claim) |
| Program-side version declaration | `version 8.0` as accepted by the interpreter's compatibility check |

## [Unreleased]

### Known gaps (tracked, not hidden)

- The root of trust lives outside the language: evidence registries are
  host-supplied, and actor identity is declared, not authenticated.
  Specifying the host boundary is the project's top open item.
- Provider (LLM) outputs are not yet journaled as replay inputs; worlds
  built with an external provider can be serialized but not replayed.
- Contradiction detection is declaration-based (`opposes` pairs).
  Structured (typed) claims exist since 0.2.0, but semantic contradictions
  between claims are still not discovered automatically.

### Resolved before release

- Evidence is bound to the claim it attests (registry-side `about`
  binding; unbound and self-provided evidence is rejected) — formerly S1.
- Conservation constrains forge outputs via declared recipes; `transfer`
  and `discard` exist; minting is limited to budgeted declared sources —
  formerly S2.
- Promotion thresholds have a declaration-level floor, and `amend` layers
  are computed from a patch's effects — formerly S3.
- Facts can be retracted through the evidence gate, with history kept;
  declared `opposes` pairs cannot coexist as facts — formerly S4.
- (An earlier `test_primitives.py` failure around `amend` inside `view`
  was triaged and fixed; the full suite passes as of
  2026-12-06.)

## [0.2.0] — 2026-12-07

The computation-strengthening release: SPEC v8.0, `LANGUAGE_VERSION`
(8, 0). Seven additions (U1–U7), each specified in the SPEC section
noted and covered by its own test file.

### Added

- **Content-addressed definitions** (SPEC §4.27). `proc`, `rule`,
  `recipe` — and, as they arrived, `func` and `type` — are identified
  by the SHA-256 of their canonical AST form; `amend` records the
  before/after hashes of every definition a promoted patch changes.
- **Pure functions and restricted combinators** (§4.28). `func`
  declarations are expression-bodied, value-returning, second-class
  (a function is named, never a value), and statically pure; `map`,
  `filter`, `fold`, `sum`, and `max` take a named function over
  `list[T]`. Recursion is rejected statically.
- **Effect and capability typing** (§4.29). Effects are inferred over
  the call graph from a closed set (`author` / `forge` / `propose` /
  `promote` / `rng`); an optional `effects {...}` clause is a checked
  upper bound. A top-level `requires` declaration bounds the
  capabilities a program may use, and the host's grants are checked
  before execution. There are deliberately no effect handlers: a
  handleable gate would be a hole in it.
- **Algebraic data types and structured claims** (§4.30). `type`
  declarations (sum types with named fields; a record is a
  single-constructor type), construction by named arguments, and
  `match` expressions whose exhaustiveness and redundancy are checked
  statically. A claim whose target has a declared type carries the
  typed value; evidence bindings can match on its structure.
- **Derived-rule layer** (§4.31). A `rule` with a body defines a
  read-only derived relation in a stratified, Datalog-style layer over
  facts, proposals, stock, and recipes. Derived data is never
  persisted, never becomes a fact, and never counts as evidence.
- **Deterministic parallelism** (§4.32). Independent evaluations may
  run in parallel as an execution strategy only; effects commit in a
  fixed declared order, and parallel runs are byte-identical to
  sequential ones. The language itself gains no threads, shared state,
  or async.
- **Lightness and cost model** (§4.33). Hidden costs were removed:
  condition evaluation, each `rng` draw, list concatenation, and
  derived tuples are all charged to the step counter, so the declared
  execution limits see what a program actually does.
- Seven new test files (`test_content_addressing.py`,
  `test_functions.py`, `test_effects.py`, `test_datatypes.py`,
  `test_derived.py`, `test_parallel.py`, `test_lightness.py`) and five
  new scenarios (`aggregation`, `datatypes`, `derived_rules`,
  `parallel_determinism`, `lightness_costs`).

### Changed

- **Breaking: program version compatibility.** `LANGUAGE_VERSION` is
  now (8, 0). Programs declaring an older major version — including
  every 7.x declaration — are rejected with `incompatible-version:`
  before execution. This follows the versioning rule in place since
  0.1.0: breaking changes do not travel through `amend`.

## [0.1.0] — 2026-12-06

### Added

- Reference interpreter (Python, standard library only): lexer,
  recursive-descent parser, AST, static type checker, deterministic runtime.
- Core mechanisms: `propose` / `promote` with evidence gates, `forge` with
  stock checks, `quarantine` / `revive`, `author` blocks with author/runtime
  separation, layered live patches (`amend`), persistence and replay,
  modules, procedures, execution limits, positioned diagnostics.
- 29 reference scenarios that double as conformance tests.
- Public sample naming: the quarantine/revival sample uses generic names
  in this repository (scenario `stray`, entity `wisp`, witness `ren`,
  log `salvage-log`).
- Documentation: README (English / Japanese), philosophy summary,
  specification positioning, CONTRIBUTING, Code of Conduct, Security Policy.
