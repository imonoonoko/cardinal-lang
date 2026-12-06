# Contributing to Cardinal

Thanks for your interest. Cardinal is a research prototype, and contributions
are welcome **once public recruitment opens** — this document is published in
advance so the terms are clear before anyone starts. Until the repository is
public and recruitment is announced, please treat this as a draft of the rules.

Japanese version: [CONTRIBUTING.ja.md](CONTRIBUTING.ja.md)

## Before you start: the acceptance criteria you will be working under

Cardinal is opinionated. These are not articles of faith we ask you to
agree with — they are the **acceptance criteria (invariants)** a change
must satisfy to be merged. Criticism of the philosophy itself is welcome
in Discussions, including sharp criticism; what cannot be merged is a
change that silently breaks an invariant below. With that distinction:

Contributing means working inside the philosophy as it currently stands,
not just the codebase. Please read, in this order:

1. The [README](README.md) — including the **Status** section. Read the
   honest gaps (S1–S3) before the principles; both are the project.
2. [docs/PHILOSOPHY.summary.md](docs/PHILOSOPHY.summary.md) (full text:
   `docs/PHILOSOPHY.md`, Japanese). If the specification and the philosophy
   disagree, **the philosophy governs and the specification is fixed**.
3. The [Code of Conduct](CODE_OF_CONDUCT.md).

In particular, every contribution is expected to respect these commitments:

- **Do not oversell.** Never describe a design goal as an implemented
  guarantee. If your change weakens or narrows a claim, update the README /
  docs in the same PR so the text stays true.
- **No silent behaviour.** Failures in Cardinal are loud and recorded:
  verification failures become quarantine entries with reasons, not silent
  passes or swallowed exceptions. Code that hides a failure is against the
  philosophy (belief 5), however convenient it is.
- **No deletion semantics for world facts.** Do not add a way to erase
  proposals, facts, or history without provenance. Quarantine and revive
  exist precisely instead of delete.
- **No runtime LLM reachability.** LLM effects stay at authoring time.
  A change that lets runtime code reach a generation call — directly or
  through a procedure — breaks belief 3 and will be rejected.
- **Determinism is a hard constraint.** No implicit clock, environment, or
  network access in the language runtime. Randomness only via `rng(seed)`.

If you disagree with the philosophy itself, open a discussion issue first.
Philosophy changes are possible, but they are L1-class decisions (see
below), not drive-by edits.

## Ways to contribute

- **Code** — the reference interpreter (`cardinal.py`), live patches
  (`livepatch.py`), persistence (`persistence.py`), tests, scenarios.
- **Tests and counterexamples** — especially programs that the type checker
  accepts but should not, or rejects but should not. A minimal reproducing
  `.cardl` file is the most valuable attachment in this project.
- **Documentation** — clarifying the SPEC, updating the completeness
  checklist, keeping the known-limitations list accurate.
- **Translation** — Japanese is the original language of PHILOSOPHY and
  SPEC; English is the project's public language. Translation PRs must not
  strengthen claims beyond the original (see the translation notes).
- **Design discussion** — the open problems (binding evidence to claim
  content, real conservation, deriving patch layers from effects) are
  listed in the README Status section. Proposals with a small prototype
  and tests are worth more than long position papers.

New to the project? Start from the good-first-issues list
(maintained as labelled issues once the repository is public; a prepared
candidate list ships with the release materials).

**Early-release shape of contributions.** While the semantics are still
moving (the S1–S3 gaps in the README), the project especially welcomes
issues, design discussion, and feedback. Pull requests are centred on
tests, documentation, and translation; semantic changes start as a design
issue first. Maintenance is **best-effort** — this is a small research
project, and response times are not promised.

## Development setup

- Python 3.11+. The reference interpreter uses only the standard library.
  Do not add third-party dependencies to the core without prior discussion
  in an issue.
- No build step. Work directly in the source tree.

## How to run the tests

Run everything before opening a PR, from the repository root (paths below
follow the current source layout and will be adjusted to the published
layout at release):

```bash
python3 run_scenarios.py        # scenario conformance (expected: all PASS)
python3 selftest.py             # interpreter self-tests (expected: PASS)
python3 run_game_on_core.py     # host-core integration example
python3 run_livepatch_demo.py   # live-patch demo
for f in test_*.py; do python3 "$f" || echo "FAILED: $f"; done
```

**Baseline (verified 2026-12-06):** all of the above pass, including
`test_primitives.py`. (An earlier failing baseline around `amend` inside
`view` was triaged and fixed on the language side.) The merge condition is
therefore the strict one: **type checking plus the full regression suite,
all PASS.** A change that makes any previously passing test fail does not
merge as-is — fix it, or open an issue first if you believe the test
itself is wrong.

## Making a change

1. **Open or find an issue first** for anything beyond a typo fix. Say which
   layer your change belongs to:
   - **L0 (core)** — verification gate, ledger/conservation, determinism,
     quarantine mechanics. These cannot be changed by an ordinary PR.
     L0 changes require a design issue, explicit maintainer decision, and
     the full suite green. Expect them to be rare and slow.
   - **L1 (world law / specification)** — SPEC changes, thresholds,
     evidence rules. Require a design discussion and a SPEC text update in
     the same PR.
   - **L2 (behaviour)** — interpreter behaviour, scenarios, examples.
     Normal PR flow.
   - **L3 (surface)** — docs, wording, comments, translations. Light flow;
     a PR alone is enough.
   When in doubt, assume the higher layer.
2. **Keep PRs small and single-purpose.** One concern per PR. A change to
   semantics and a formatting sweep do not belong together.
3. **Tests are part of the change.** New behaviour needs a test or a
   scenario that would fail without the change. A bug fix needs the
   reproducing case first (add it, watch it fail, fix, watch it pass).
4. **Update the words with the code.** If behaviour changes, update SPEC /
   README / known-limitations in the same PR. A PR that makes the docs
   false — in either direction, stronger or weaker — is not complete.
5. **State your test results in the PR description**, using the PR template:
   which suites you ran, and their results against the baseline above.

## Style notes

- Follow the existing code's style: plain, explicit Python; no cleverness
  that the next reader has to decode. This interpreter is written to be
  *inspected* — readability is a feature.
- Error codes are a shared vocabulary with the verification oracle
  (e.g. `missing-evidence:`, `duplicate-evidence:`, `below-threshold:`).
  Do not rename existing codes. New codes need a SPEC note.
- Comments explain *why*, in the terms of the philosophy where relevant
  (e.g. "quarantined, not dropped — belief 5").

## What will get a PR rejected (so it doesn't surprise anyone)

- Silently swallowing a verification failure, or converting one into a pass.
- Adding implicit conversion from `Proposal` to `Fact` by any route.
- Adding nondeterminism (clock, environment, unordered iteration affecting
  results) to the runtime.
- Adding a dependency, a network call, or a file-system side effect to the
  core interpreter without prior agreement.
- Documentation that claims more than the implementation does.

## Questions

Open a discussion issue. For conduct matters, see the Code of Conduct —
reports go through GitHub's private reporting for the repository once it
is public; no personal contact addresses are published for this project.

## License of contributions

Contributions are made under the project's license, the Apache License,
Version 2.0. By submitting a PR, you agree your contribution is provided
under it.
