# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
This project is in the 0.x series: **no compatibility is guaranteed
between 0.x releases**, for the language, the interpreter API, or saved
world formats.

Version correspondence (three different numbers, do not confuse them):

| Thing | Current |
|---|---|
| Release (this changelog) | 0.6.0 |
| Language specification | SPEC v10.0 (the number counts revisions of the design document; it is not a maturity claim) |
| Program-side version declaration | `version 10.0` as accepted by the interpreter's compatibility check |

## [Unreleased]

### Synced from the development tree (2026-12-21)

- SPEC v10.0 P1 addendum (2026-12-15): evidence `about` ordering
  normalization, per-segment recorded `grants` on replay (empty list vs
  absent distinguished), `listof` nested-row persistence, amend effect
  verification, and evidence-binding regression checks. The stale
  "replay grants are None" sentence is corrected.
- Previously unbundled tests and tools are now included:
  test_api_surface, test_docs_freshness, test_error_semantics,
  test_intentional_limits, test_library_manifest, test_no_assert,
  test_no_automigration, test_no_debugger, test_no_io,
  test_no_let_annotation, bench_lightness, gen_docs (+ generated
  REFERENCE_INDEX.md), library_manifest. Host-specific helpers
  (crosscheck against the private sim, the local Gemini connector
  provider) remain unbundled.
- v10.0 certification remains withheld; this sync does not change that.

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

## [0.6.0] — 2026-12-12

The evidence-independence release: SPEC v10.0, `LANGUAGE_VERSION`
(10, 0). An external adversarial review of v9.3 found that the gate
counted evidence *IDs* where it should have counted independent
*registrars*, and that several resource and persistence paths could be
walked around. This release closes those routes. It is a breaking
release: registries, claims, and recipes from v9.x programs must be
migrated before the version declaration is raised.

### Changed (breaking)

- **Registrar is mandatory** (SPEC §4.1): every witness / log_ref /
  backing registration must declare a non-empty `registrar`; a
  registration without one is a registration error, not silently
  counted. The promotion threshold now counts distinct registrars —
  one registrar issuing many IDs still counts once.
- **Direction and reuse**: registrations declare `direction`
  (`supports` by default, or `refutes`); promote/revive count
  support, retract counts refutation. A source already counted for a
  state change of a proposal cannot be reused for another.
- **Claims bind evaluated values**: a registered `claim` must match
  the evaluated value including its type (integer / boolean / string
  are distinct; ADT variants and all fields match recursively).
  `material(x)` now counts only for the exact claim `claim("x exists")`
  by a proposer holding x, and cannot approve an amend body.
- **World format v2**: the world's laws (gate, worth, recipes,
  sources, oppositions, rules and their dependencies) are persisted
  and included in `world_hash`; `resume` inherits them and accepts
  only identical re-declarations. Format v1 worlds are rejected
  explicitly, because v1 cannot restore the laws — rebuild from the
  original declarations instead (SPEC §4.40).
- **All materials declare `worth`**: every recipe must declare
  `worth` for every consumed and produced material, and produced
  worth may not exceed consumed worth (`conservation-violation:`).
  Resource provenance is kept as lots, so transfers and processing
  preserve where each unit came from.
- **Atomicity and accounting**: a faulting segment rolls the whole
  world back; amend goes through the same evidence gate as other
  state changes; failed trials still charge their usage. Repeat
  iterations, string/list growth, and big-integer arithmetic are
  charged to `steps`, so empty loops and doubling tricks hit the
  declared limits instead of running free.

### Verification

- 304 unit tests in this repository pass, including the new
  `test_p0_review.py` and `test_transaction_review.py` regression
  suites for the review findings; scenario conformance
  (`run_scenarios.py`) and `selftest.py` pass.

## [0.5.0] — 2026-12-10

The host-boundary release: SPEC v9.3, `LANGUAGE_VERSION` (9, 3). The
project's top open item — who may register evidence — gets its first
specified answer, without changing the meaning of any existing
registry or program.

### Added

- **Registrar records** (SPEC §4.1): a bound evidence registration may
  declare a `registrar` — who registered it. The field is optional,
  is preserved through save/restore and replay, and existing
  registries without it behave exactly as before.
- **Registrar self-evidence rule** (SPEC §4.23): a registration whose
  declared registrar is the proposer (or the patch actor, for amend)
  no longer counts as independent evidence, closing the alias route
  around the self-evidence rule. Registrations without a declared
  registrar are judged as before.
- **Host contract** (SPEC §4.38): registration only through
  authenticated paths, truthful registrar recording, and separation
  of the registration path from the authoring side are now written
  down as host responsibilities. What this does not guarantee is
  stated just as plainly: the registry's honesty and actor identity
  remain host premises — authentication strengthens "who said it",
  never "whether it is true".

## [0.4.0] — 2026-12-10

The reach release: SPEC v9.2, `LANGUAGE_VERSION` (9, 2). The language
grows bulk operations and the public documents are brought back in line
with the implementation.

### Added

- **`listof` works over any relation** (SPEC v9.1, §4.26): derived and
  base relations, any arity. Multi-column results are canonical row
  strings in codepoint order; single-column results are unchanged.
- **Indexed repetition** (SPEC v9.2, §4.25): `repeat N as i { ... }`
  binds the index, and proposal IDs may embed pure index expressions
  (`q[i]`, `q[batch*40+j]`), with the same IDs the expanded form would
  produce.
- New public tests for both features, for the repeat-count error phase,
  and for the symbolic ID-uniqueness check below.

### Changed

- **Faster checking and evaluation, semantics unchanged.** The `rng`
  evaluator no longer rescans the draw log per draw (draw numbering,
  values, and world hashes are identical); derivation candidate
  generation shares indexes across the clauses of a stratum (results,
  order, and step accounting identical); and a symbolic fast path
  checks single-propose indexed repeats in O(1) bodies instead of
  O(N) expansions (a 3000-iteration typecheck drops from ~71 ms to
  ~1 ms; acceptance and first errors are unchanged, pinned by a
  differential corpus).
- **Documents refreshed.** `docs/SPEC.md` is the full current
  specification (the §4.34–§4.42 sections missing from 0.3.0 are now
  included); the completeness audit is included and re-scored against
  v9.2 (42 implemented, 10 composite, 2 deliberately absent, 0 not
  started — the editor-support item is now implemented via the VS Code
  extension); `README.ja.md` gains the proposal lifecycle section;
  stale status notes in the PHILOSOPHY summaries, the positioning
  excerpt, and `known-limitations.md` are corrected.

## [0.3.0] — 2026-12-08

The seam-hardening release: SPEC v9.0, `LANGUAGE_VERSION` (9, 0). An
adversarial multi-model review of 0.2.0 found the evidence gate and the
economy sound taken one at a time, but found holes where mechanisms
meet — `amend`, save/restore, and `resume`. This release closes them.
Every fix is covered by the new `test_review_r1.py` and the updated
suites.

### Fixed

- **Amend evidence is content-bound, and self-material no longer
  counts at L1** (R1-a, R1-d). An L1 amendment's threshold can now be
  met only by independent registry evidence whose registered
  `expression` matches the patch body; ID-only registrations are
  quarantined, and the author's own material is never counted toward
  an L1 threshold.
- **Material evidence must be referenced** (R1-b). Material counts
  toward a promotion threshold only when the proposal's expression —
  after `let` expansion — actually mentions the material, as an
  identifier, a `count` target, or a word inside the claim text.
  Proposals restored from old saves, which carry no recorded mention,
  get no material credit. The PHILOSOPHY wording was aligned to match.
- **`invent` output is evaluation-checked** (R1-c). Generated text is
  parsed and evaluated as a single expression in the seed's
  environment and adopted only when its type and value agree with the
  seed's evaluated value. A mismatch or failure is recorded as a
  generation failure, and a failed proposal can never be promoted,
  not even via `revive`.
- **`setup` is rejected inside `resume`** (R1-e). A continuation
  segment — directly or through an imported module — that contains
  `setup` is rejected before execution with `setup-in-resume:`, so
  restoring a world can no longer re-mint the initial stock.
- **Replay determinism after save/restore** (R1-f). Derived-rule base
  relations are registered in a canonical order (facts and proposals
  by ID, inventory by owner and material, recipes by name and side),
  so the first guard error, quarantine reasons, and the world hash
  agree before and after a save/restore/replay round trip.
- **Post-amend residual type checking** (R1-g). When an amendment
  changes a function or procedure signature, a type definition, or a
  relation's column types, the trial re-checks the following
  statements and event handlers under the amended declarations; an
  inconsistency quarantines the patch with a recorded reason instead
  of leaking a host exception at run time.
- **Event delivery is isolated during amend trials** (R1-h). A patch
  trial at any layer can no longer advance event delivery or tick
  progression in ways later statements observe.
- **Integer operations are charged by word count** (R1-i). Each
  integer operand costs by its 64-bit word length, so a repeated-
  squaring chain reaches the step limit instead of running for an
  unbounded wall-clock time. One-word integers keep their previous
  unit cost.
- **Diagnostics instead of host exceptions** (R1-k). Oversized integer
  literals, strings containing lone surrogates, and unknown evidence
  kinds are now reported as language diagnostics rather than escaping
  as host `ValueError` / `UnicodeEncodeError`.

### Added

- The replay API — `run_with_replay`, `resume_with_replay`,
  `replay_world` — accepts a `modules=` dictionary (R1-j), so worlds
  whose segments import modules can be replayed.
- `test_review_r1.py`: regression cases for all of the above.

### Changed

- **Breaking: program version compatibility.** `LANGUAGE_VERSION` is
  now (9, 0). Programs declaring an older major version — including
  every 8.x declaration — are rejected with `incompatible-version:`
  before execution, under the same versioning rule as previous
  releases.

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
