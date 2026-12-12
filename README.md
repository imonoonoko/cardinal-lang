# Cardinal

**A language for AI-run worlds — where nothing the AI says becomes true until it's verified.**

> The AI runs the world. The language checks the AI.

English | [日本語](README.ja.md)

> **Status banner — read this first.** Cardinal is a **research prototype
> (v0.x)**. The principles below are **design goals**. What the current
> implementation actually enforces is listed, claim by claim, in the
> [claims ledger](#claims-ledger--what-is-actually-enforced) — and the gaps
> are listed in [Status](#status). (One of several projects named
> "Cardinal": this one is the language for AI-run worlds.)

<sub>Original catchphrase (Japanese, decided 2026-12-06):
「AIが運営し続ける世界のための言語。」 / 「マスターは、いつもAI。ただし、そのAIにも例外はない。」
The English above is a deliberate free rendering chosen for fidelity to the
philosophy (the AI authors and operates; the language verifies) rather than a
literal translation. A literal rendering would be: "A language for worlds an
AI keeps running." Alternatives and nuances are compared in the project's
translation notes.</sub>

Cardinal is a small, experimental programming language for worlds that an AI
keeps running — games, simulations, virtual spaces, and communities where an
AI acts as the ever-present game master.

The problem Cardinal addresses is simple: a fluent AI can *narrate* anything
into existence. If an NPC says a legendary sword was forged, the sword exists —
unless the world itself checks. Cardinal puts that check inside the language,
not in the operator's goodwill:

- **Saying is not being.** Every claim starts as a `Proposal`, never a fact.
  Only a `promote` that passes an evidence gate turns it into a `Fact`.
- **The ledger is the world.** Resources are linear: forging consumes real
  stock, checked before and during execution. A story that disagrees with
  the ledger loses.
- **The AI is an author, not the runtime.** LLM calls (`narrate`, `invent`)
  exist only at authoring time. At runtime the world is a deterministic
  machine — it keeps running, unchanged in its rules, while the AI sleeps.
- **No exceptions for the master.** Parameters live in declarations only.
  The AI that runs the world is bound by the same declared law as everyone
  else.
- **Mistakes are quarantined, never deleted.** Rejected proposals are kept
  with their provenance, and can be revived (`revive`) when evidence arrives.
  The language has no delete operation for them.

These are the design principles. How much of them the current implementation
actually enforces is stated honestly under [Status](#status) below.

Full philosophy: [docs/PHILOSOPHY.md](docs/PHILOSOPHY.md)
Language specification (draft, Japanese): [docs/SPEC.md](docs/SPEC.md)

Cardinal's ledger is a plain in-world account book of materials and
currency. **Not a blockchain** — no chain, no tokens, no consensus.

## Why a language, not a library?

The first objection is fair: can't a Python library with good types do
this? A library can *check* a claim when someone remembers to call it.
Cardinal's gate is in the grammar and the type system instead: a `Proposal`
cannot become a `Fact` by any other route than `promote`, an LLM effect
cannot be *written* in runtime code, and an unbacked `forge` does not pass
type checking. The guarantees live where they cannot be skipped — that is
the whole reason for a language. Whether the current implementation fully
delivers on that is, again, what the claims ledger below is for.

## Claims ledger — what is actually enforced

Cardinal's second belief is "the ledger wins". This README applies it to
itself:

| Claim | Status | Basis |
|---|---|---|
| A claim becomes a fact only via `promote` with evidence | **Enforced** (mechanism) | State machine + type checker; scenarios `pip`, `quest`, `stray` |
| Evidence attests to *this* claim's content | **Enforced** | Evidence is registered host-side with an `about` binding to the target proposal (optionally an exact expression match); unbound evidence and the proposer's own testimony are rejected (`unbound-evidence:`, `self-evidence:`). See Status S1 |
| Forging consumes real stock; nothing is created unbacked | **Enforced** | `forge` follows a declared `recipe`; new stock enters only by drawing from a declared, budgeted `source`. See Status S2 |
| No transfer of resources without the source decreasing | **Enforced** | `transfer` moves stock between holders and `discard` is the only sink; declared `worth` conservation is checked statically (`conservation-violation:`). See Status S2 |
| The AI master gets no exceptions | **Enforced** | Declarations set a gate-threshold floor no call site can undercut, and an `amend` patch's layer is computed from its effects — declaring a lighter layer than the effects require is quarantined (`insufficient-layer:`). See Status S3 |
| Author time and runtime are separated; no LLM reachability at runtime | **Enforced** | Type error `author-effect-in-runtime`; `test_author.py` |
| Mistakes are quarantined, never deleted | **Enforced** | No delete transition exists; this is itself tested |
| Every fact carries provenance, readable via `origin of` | **Enforced** for proposals/facts in the interpreter | `test_view_rng_origin.py`, scenario `origin_chain` |
| Deterministic execution (seeded `rng`, event log, replay) | **Enforced** for the core; **Partial** for LLM-generated content | Provider outputs are not yet journaled as replay inputs |
| Type soundness | **Not claimed** | There is a property-based test harness for the type checker; that is not a soundness proof, and we do not call it one |

## What Cardinal does not protect against

Cardinal's verification starts from registries — witnesses, events, backing —
that are **supplied by the host**. If a host registers fabricated witnesses,
the gate will count them. The root of trust therefore currently lives
*outside* the language: Cardinal guarantees that, given a registry, nothing
becomes a fact without passing the gate; it does not guarantee the registry
itself is honest. Actor identity (`by <actor>`) is likewise the author's
declaration, checked against declarations but not authenticated. Treat
these as stated premises of the current design, not as solved problems.
Since v10.0 every registration must record *who registered* it
(`registrar`), the threshold counts distinct registrars rather than
evidence IDs, and a registration whose registrar is the proposer
does not count as independent evidence; the honesty of the
registry itself, and actor authentication, remain premises the host
must uphold (SPEC §4.23, §4.38).

---

## A taste

A claim that cannot back itself up does not become a fact:

```cardinal
propose claim("mithril-blade exists") by pip as c1
promote c1 when evidence >= 1 with backing(c1)
quarantine c1 because "no material backing"
```

Forging requires real stock — this is checked, not narrated:

```cardinal
setup {
    hold goron mithril-ore x1
}
forge consumes mithril-ore x1 produces mithril-blade by goron
```

A quest becomes a fact only when independent evidence reaches the threshold:

```cardinal
propose quest("deliver wheat") by tom as q1
promote q1 when evidence >= 2 with witness(milla), log_ref(#event42)
```

There is no delete. There is quarantine — and revival:

```cardinal
propose entity("wisp") by system as e1
quarantine e1 because "foreign-entity: no provenance in this world"
revive e1 when evidence >= 2 with witness(ren), log_ref(#salvage-log)
```

## Proposal lifecycle

Every proposal moves through the state machine below — and only through
it. The diagram mirrors the normative transition table in SPEC §4.6
(including the `retracted` state added in §4.24); it contains no
transition the table does not allow. A failed verification is recorded
as an error and execution continues; there is no delete transition.

```mermaid
stateDiagram-v2
    [*] --> proposed: propose / invent
    proposed --> promoted: promote — verification passes
    proposed --> quarantined: promote — verification fails
    proposed --> quarantined: quarantine
    quarantined --> promoted: revive — verification passes
    quarantined --> quarantined: revive — verification fails
    quarantined --> quarantined: quarantine (reason appended)
    promoted --> promoted: enact (state unchanged)
    promoted --> promoted: retract — gate fails, fact stays
    promoted --> retracted: retract — gate passes
    retracted --> promoted: revive with new evidence — verification passes
    retracted --> quarantined: revive — verification fails
```

## Quick start

Requirements: Python 3.11+ (standard library only, no dependencies).

```bash
git clone https://github.com/imonoonoko/cardinal-lang.git
cd cardinal-lang

# Run the reference scenarios and check them against their expected outcomes
python3 run_scenarios.py

# Run the interpreter self-tests
python3 selftest.py
```

Run a program of your own from Python:

```python
from cardinal import run

source = open("scenarios/quest.cardl").read()
world = run(source, witnesses=["milla"], events=["event42"])
print(world.facts)                       # {'q1': 'quest("deliver wheat")'}
print(world.proposals["q1"].status)      # 'promoted'
```

Hosts supply the outside world — who witnessed what, which external events
exist, what is backed — through `run(...)` arguments. Nothing inside a
Cardinal program can reach the clock, the environment, or the network.

All bundled scenarios run against a deterministic **mock** generation
provider, so the quick start needs no API key and no network. A real-LLM
provider integration exists in the development tree but is **not bundled**
in this release.

*A note on how this project is built: Cardinal is developed with AI
assistance, and its design has been reviewed by external AI models. We say
so plainly — a language about not trusting AI output on its say-so should
not hide how it was made. Those reviews are working material, not
certification; the tests and scenarios above are the evidence offered.*

## Repository layout

| Path | What it is |
|---|---|
| `cardinal.py` | The reference interpreter: lexer, parser, type checker, runtime |
| `livepatch.py` | Layered live patches (`amend`): trial run, regression gate, quarantine on failure |
| `persistence.py` | World save / restore and replay from the event log |
| `scenarios/*.cardl` | Example programs. Each one is also a conformance test |
| `test_*.py`, `selftest.py` (repository root) | Test suite for the interpreter |
| `run_scenarios.py` | Scenario runner used in the quick start above |
| `docs/SPEC.md` | Language specification (v10.0, Japanese) |
| `docs/PHILOSOPHY.md` | The philosophy the specification answers to (Japanese) |

## Status

**Research prototype — the skeleton of a verification mechanism, not a
finished language.**

An external review (December 2026) tested the core claims against the
implementation and found four significant gaps (S1–S4). All four have
since been closed in the implementation and are covered by tests. In the
interest of not overselling, here is where they stand:

- **Evidence binding (S1, closed).** Evidence is registered host-side with
  an `about` binding to the target proposal (optionally an exact expression
  match). Unbound evidence cannot promote anything, and the proposer's own
  testimony no longer counts. What remains a premise, not a guarantee, is
  the honesty of the registry itself — see "What Cardinal does not protect
  against" above.
- **Conservation (S2, closed).** `forge` follows declared recipes, declared
  `worth` conservation is enforced by the type checker, `transfer` and
  `discard` are the regular ways to move and sink resources, and minting is
  limited to drawing from declared, budgeted sources.
- **The master's exceptions (S3, closed).** Promotion thresholds have a
  declaration-level floor, and an `amend` patch's layer is computed from
  its effects; a patch that declares a lighter layer than its effects
  require is quarantined.
- **Fact retraction and contradiction (S4, closed).** A promoted fact can
  be retracted through the same evidence gate (`retract`), with its history
  preserved, and author-declared `opposes` pairs cannot coexist as facts.
  Detection is declaration-based: since v8.0 a claim can carry a
  structured (typed) value, but detection still covers only declared
  `opposes` pairs, so semantic contradictions are not discovered
  automatically.

What *is* in place and tested: the `propose → promote / quarantine → revive`
state machine, the separation of author time and runtime (LLM effects are a
type error outside `author` blocks), static checks for unbacked forging and
borrowed resources, deterministic seeded randomness, provenance readout
(`origin of`), modules, procedures, execution limits, and a live-patch path
that trial-runs a patch on a copy of the world and quarantines it on failure.

The specification is at v10.0 and still moving. The interpreter is a
Python reference implementation written for inspection and cross-checking,
not for performance. Do not build anything load-bearing on Cardinal yet.

Prior art worth knowing (the ideas are not all new, and we say so):
linear-logic resource systems such as Ceptre, resource types in Move,
justification-based truth maintenance (TMS/ATMS), and proof-carrying code.
Cardinal's bet is the combination: untrusted AI output as a typed value,
promotion as the only gate to facthood, and the ledger and the layer rules
in the same language.

## Background

Cardinal takes its name and its starting question from the Cardinal System
in *Sword Art Online*: a world run continuously by an AI, with no human
operator. Cardinal (this language) deliberately diverges from it in one
place — the master here is not an unreachable absolute. The law is declared,
readable, and verifiable, and it binds the AI master itself. It also
deliberately does *not* adopt unlimited automatic quest generation or
monitoring of players' inner states.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Issues and pull requests are
welcome; the `good first issue` label marks self-contained starting points.

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE)
and [NOTICE](NOTICE).
