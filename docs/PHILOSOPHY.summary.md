# Cardinal Philosophy — Summary

*This is a summary translation. The full, authoritative text is the Japanese
original, `PHILOSOPHY.md`. If the two disagree, the Japanese original governs.*

## The claim, in one sentence

**Cardinal is not a language for making an AI an omnipotent game master.
It is a language for making an AI a *trustworthy* one.**

## Why it is needed

An AI speaks fluently, and fluency can impersonate backing. Give an AI the
game master's seat and this happens:

- An NPC says a legendary sword was forged — and a sword with no materials
  and no maker now exists in the world.
- The GM narrates that a town is prospering — and wealth that is in no
  ledger now exists.
- Yesterday's statement contradicts today's, and the world is quietly
  rewritten while nobody notices.

A human GM doing this would be spotted as railroading by convenience. With
an AI, the fluency makes it harder to spot. So the brake cannot be the GM's
self-restraint; it has to be a mechanism on the world's side. Cardinal embeds
that mechanism in the language itself, not in operating rules.

## The seven beliefs

1. **Speech does not precede fact.** Anyone's words — a player's, an NPC's,
   even the GM AI's own — start as nothing more than a *proposal*. Only what
   passes verification becomes a fact of the world. The GM is no exception.
   *To narrate is not to make exist.*
2. **The world is made of ledgers, not words.** Consistency is judged by
   conservation of materials and currency, not by narrative coherence. If a
   sword exists, its materials decreased somewhere. If money moved, some
   wallet got lighter by that amount. When story and ledger disagree,
   **the ledger wins**.
3. **Generation happens in an instant; execution is mechanical.** The AI is
   an author, not the runtime clock. Decisions to create or change the world
   are made only at the moment of *promotion*; the rest of the time the
   world runs as a deterministic machine. It does not break while the AI
   sleeps.
4. **The GM is bound by the rules too.** Balance numbers and promotion
   conditions, once declared, are the law of the world. The GM's power is to
   author *inside* the law, not to stand outside it. Rewriting a declaration
   afterwards to make things fit is not permitted — not even to the GM.
5. **Mistakes are quarantined, never deleted.** Wrong proposals, rejected
   claims, and broken data are not erased. They are quarantined with their
   provenance and kept, so the world holds a record of its own mistakes,
   can re-verify them later, and can revive them if warranted.
   *Forgetting is not consistency.*
6. **Every fact has a provenance.** Every fact in the world carries who said
   it, on what evidence, and when it became a fact. A value without
   provenance may look like a fact, but it is not one.
7. **The world's continuation outranks the story.** The consistency of the
   world must not be broken for a single dramatic scene. What Cardinal
   protects is not the excitement of one moment but the same world still
   existing tomorrow. Excitement is made inside consistency.

## What Cardinal rejects

- **Existence by fluency** — "it was narrated convincingly, therefore it exists."
- **GM exception rights** — "the GM said so, therefore the rules bend."
- **Invisible rewrites** — changes to the world that leave no history.
- **Creation from nothing** — items, currency, or settings appearing with no
  materials and no cost.
- **Total delegation to the AI** — handing the running of the world itself
  over to the AI's mood. What is delegated is authorship only.

## Layers (decided 2026-12-05)

The language and software built on it are layered, and rewritability differs
by layer. User-directed, real-time rewriting by an AI is a goal of Cardinal —
conducted only through the propose → verify → promote procedure, with history.

- **L0 — Core.** The verification gate, ledger and resource conservation,
  determinism, and the quarantine mechanism itself. Not rewritable from
  inside the language. "No exceptions, even for the GM" lives here.
- **L1 — World law.** Rules, budgets, thresholds. Amendment requires the
  heaviest promotion procedure: evidence plus a full scenario regression pass.
- **L2 — Behaviour.** NPC behaviour, quests, events. The main field where an
  AI authors and a user can direct real-time replacement. Promoted on
  verification and regression; failures are quarantined.
- **L3 — Surface.** Text, parameters, presentation. The lightest procedure.

Iron rule: an upper layer cannot rewrite the guarantees of a lower layer.
A patch that touches a lower layer's invariants is quarantined. Every change
carries its provenance (user direction or AI proposal) in history, and can be
rolled back.

## Position (decided 2026-12-06)

- Cardinal presents itself as a recreation of SAO's Cardinal System in this
  sense: **the master is always an AI**. But "master" here means *resident
  inside the law*, not an absolute standing above the world. The AI holds
  the GM's seat permanently and runs the world unmanned — and that AI is
  itself bound by the declared law, without exceptions.
- An unbound master would break the world's consistency through
  contradictions, creation from nothing, and quiet rewrites, and would not
  last. Being always the master is only sustainable *because* the master is
  bound. Both the novelty and the practicality are on the side of the
  constraint.
- Not adopted, deliberately: unlimited automatic quest generation, and
  monitoring or imprinting of players' mental and emotional states. The
  "recreation" is of autonomy and permanence, not a copy of every function.
- Scope is not limited to games. Cardinal is a language for worlds an AI
  keeps running in general — simulations, virtual spaces, communities —
  with games as one application.

## An honest note

These beliefs state what the language is *for*. The current implementation
enforces them only partially — see the Status section of the README. The
four gaps an external review found there (S1–S4: evidence binding,
conservation, thresholds and patch layers, fact retraction) have since
been closed; what remains a premise rather than a guarantee is the
honesty of the host-supplied evidence registry itself. Where specification and philosophy disagree, philosophy
governs and the specification is fixed; where implementation and philosophy
disagree, that is recorded as a gap, not redefined away.
