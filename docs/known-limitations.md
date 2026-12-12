# Known limitations

The honest list, as of language v10.0 / release 0.6.0. The claims ledger in
the README says what is enforced; this file says what is not, and what is
deliberately not attempted.

## Open by design decision still to make

- **The host boundary is specified, but the registry's honesty is still
  a premise.** Verification starts from registries — witnesses, events,
  backing — supplied by the host. Since v10.0 a registration must record
  its registrar, the threshold counts distinct registrars, and a
  registration whose registrar is the proposer does not
  count as independent evidence, and the host contract (registration
  only through authenticated paths, registrar recorded truthfully,
  registration kept separate from the authoring side) is written down
  in SPEC §4.38. What no version of this can guarantee is that the
  registry itself is honest, or that a declared actor (`by <actor>`)
  is who it claims to be: authentication strengthens "who said it",
  never "whether it is true".

## Open, with the shape of the answer known

- **Contradiction detection is declaration-based.** Since v8.0 a claim
  whose target has a declared `type` carries a structured (typed) value,
  and evidence bindings can match on that structure. Detection itself
  still covers only author-declared `opposes` pairs, checked at the
  promotion gate. Two claims that contradict each other in meaning but
  were never declared as opposing can coexist as facts.
- **LLM output is not journaled as a replay input.** A world built with an
  external generation provider can be serialized and restored, but not
  replayed from its log; replay covers deterministic providers.
- **The completeness audit is included in this release**
  (`docs/completeness.md`), re-scored against SPEC v9.2 on 2026-12-10:
  42 implemented, 10 composite, 2 deliberately absent, 0 not started.
  Some items cite verification that lives in the development tree; the
  audit's method section says which.

## Limits of the current implementation

- **Type soundness is tested, not proven.** A deterministic property-based
  harness generates hundreds of well-typed and ill-typed programs per run
  and has found no counterexample so far; that is evidence, not a proof,
  and the project does not call it one.
- **Lexer corner (v8.0).** A hyphen joins an identifier only when followed
  by a letter or underscore, so `n-1` reads as subtraction — but a name
  minus a name still needs spaces (`x-val - y-val`), and identifiers
  containing a hyphen followed by a digit (such as `phase-2`) cannot be
  written. See SPEC §2.1.
- **The reference interpreter is Python.** It is written for inspection
  and cross-checking, not performance.

## Deliberately absent

- **No concurrency in the language.** Determinism and a single writer
  are load-bearing for replay and for the evidence model, so programs
  have no threads, no shared mutable state, and no async. Since v8.0
  the interpreter may evaluate independent subexpressions in parallel
  as an execution strategy, but effects commit in a fixed declared
  order and results are byte-identical to sequential evaluation.
- **No loops or recursion in the language.** Repetition is expressed as
  bounded `repeat` counts and as world time (`tick`), so every program
  terminates and stays inside its declared execution limits.
