# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
This project is in the 0.x series: **no compatibility is guaranteed
between 0.x releases**, for the language, the interpreter API, or saved
world formats.

Version correspondence (three different numbers, do not confuse them):

| Thing | Current |
|---|---|
| Release (this changelog) | 0.1.0 (first public pre-release) |
| Language specification | SPEC v7.0 (the number counts revisions of the design document; it is not a maturity claim) |
| Program-side version declaration | `version 7.0` as accepted by the interpreter's compatibility check |

## [Unreleased]

### Known gaps (tracked, not hidden)

- The root of trust lives outside the language: evidence registries are
  host-supplied, and actor identity is declared, not authenticated.
  Specifying the host boundary is the project's top open item.
- Provider (LLM) outputs are not yet journaled as replay inputs; worlds
  built with an external provider can be serialized but not replayed.
- Contradiction detection is declaration-based (`opposes` pairs); claims
  are strings, not structured predicates, so semantic contradictions are
  not discovered automatically.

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
