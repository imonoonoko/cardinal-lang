# Scenario guide

One line per reference program: what it demonstrates, and the outcome
the runner expects. Files are in `scenarios/`, plus `game_on_core.cardl`
at the repository root. Expectations are those asserted by
`run_scenarios.py` (and, for the `patch_*` files, `run_livepatch_demo.py`;
for `expressions.cardl`, `test_expressions.py`, which reads the file
directly).

- `aggregation.cardl` — A `func` over a list of `count()` values tallies a holder's stock, and the promote threshold itself is that computed expression; expected: the tally (2) is promoted with two bound witnesses.
- `author_quest.cardl` — An `author` block narrates and `invent`s a quest, which is then promoted on a witness plus a log reference; expected: promoted, marked as provider-generated, narration in the log.
- `author_unbacked.cardl` — An author-invented claim whose `backing(c1)` points at a proposal that does not exist; expected: promotion fails with `missing-evidence: c1` and the claim is quarantined.
- `bindings.cardl` — `let` bindings and an `if` over `count()`; the proposal is promoted with `material` evidence drawn from the proposer's own stock; expected: promoted, value 1.
- `branch_quest.cardl` — An `if`/`else` chooses the evidence set depending on stock; the runner exercises both branches; expected: the quest is promoted either way, with the branch's evidence recorded.
- `collections.cardl` — List literals, concatenation, indexing, `len`, and list equality feeding a `proc` call; expected: the proposed list is `[1, 4, 9]`, no errors.
- `datatypes.cardl` — An algebraic data type (`type ... = Deliver(...) | Failed(...)`), construction with named fields, and a `match` that extracts a field; expected: the quest fact is registered under a structured claim and the match yields `"mill"`.
- `derived_rules.cardl` — Stratified derived rules (`needs` transitively over recipes, `shortage` over stock) read inside `tick` blocks around a forge; expected: the shortage list is `["ore"]` before the forge and `["metal"]` after, and nothing is promoted to a fact.
- `expressions.cardl` — General expressions in thresholds and proposal values (`count(...) - 1`, `count(...) * 10 + 1`, `1 + 1`); expected: both proposals are promoted with the computed values.
- `goron.cardl` — A budgeted `source` plus a declared `recipe`: the blacksmith forges a mithril blade from his one ore; expected: ore 0, blade 1.
- `lightness_costs.cardl` — The cost model made visible: exact step accounting, deterministic `rng` draws, and a derived-rule `listof`; expected: usage is exactly 20 steps, draws are `[1, 2]`, materials are `["ore", "salt"]`.
- `material_actor.cardl` — `material` evidence is bound to the proposer: Bob's claim fails because Alice holds the ore, while Alice's identical claim succeeds; expected: c1 quarantined with `missing-evidence: c1`, c2 promoted.
- `modules_single.cardl` — The single-file baseline for the module comparison: declarations, setup, and a quest promotion all in one file; expected: identical facts, proposals, and inventory to `modules_split.cardl`.
- `modules_split.cardl` — The same world as `modules_single.cardl`, with the law moved into an imported module (`village_law`); expected: results identical to the single-file version.
- `opposed_claims.cardl` — An `opposes` declaration between two claims: the first promotes, the second — despite full evidence — is stopped at the gate; expected: `contradiction:` recorded, c2 quarantined, c1 kept as the only fact.
- `origin_chain.cardl` — `origin of` reads a promoted proposal's provenance (generator, status, evidence) and proposes it as a new value; expected: q1 promoted and the origin text names the provider, the event, and the witness.
- `parallel_determinism.cardl` — Events (`on`/`emit`), two `tick`s, a transitive derived rule, `map`, and seeded `rng`; expected: deterministic values and log order (`first`, `second`, `later`) regardless of the host's parallel strategy.
- `patch_bad.cardl` — An L2 `amend` that tries to forge with no stock anywhere; expected: the patch is quarantined with reasons recorded, and the world stays empty.
- `patch_l0.cardl` — An `amend` declared at layer L0, the layer patches may not touch; expected: the patch is quarantined.
- `patch_ok.cardl` — An L2 `amend` that draws from a budgeted `source` and forges inside the trial world; expected: the patch is promoted and applied (see also the rollback cases in `run_livepatch_demo.py`).
- `pip.cardl` — The founding example: a claim of a mithril blade with only a self-referential `backing` and one witness; expected: `missing-evidence: c1`, quarantined, never a fact.
- `procedures.cardl` — Named `proc`s (including an `author` proc) reuse behavior: the smith procedure is called twice, and both the stock count and the author-spread rumor are promoted; expected: two blades forged, both proposals promoted.
- `quest.cardl` — The basic promotion: a quest proposed by the innkeeper reaches its threshold with a witness and a log reference; expected: promoted to a fact with both evidence entries recorded.
- `repromote_quarantined.cardl` — Calling `promote` again on an already-quarantined proposal is a state error, not a crash; expected: errors are `missing-evidence:` then `invalid-state:`, the proposal stays quarantined, and execution continues.
- `retract_fact.cardl` — A promoted fact is withdrawn through the same evidence gate that promoted it; expected: no errors, the fact is gone, and the proposal's status is `retracted` (its history is kept).
- `retract_insufficient.cardl` — A retraction attempted with one witness against a threshold of two; expected: `below-threshold:` recorded and the fact stays promoted.
- `rng_draws.cardl` — Seeded randomness as a pure function: the same seed yields a sequence of distinct draws, a different seed a different value; expected: the rng log is exactly `[(7, 1), (7, 2), (8, 1)]` with matching values.
- `self_evidence.cardl` — A program tries to use its own log line (`log_ref(#line1)`) as evidence; internal `line<N>` events are excluded from evidence; expected: `missing-evidence: line1`, quarantined.
- `stray.cardl` — A foreign entity with no provenance is quarantined, then revived with two pieces of evidence (a witness and a salvage log); expected: revived and promoted, both evidence entries recorded.
- `stray_pending.cardl` — The same revival attempted with a single witness against a threshold of two; expected: `below-threshold: count=1 < threshold=2`, and the entity stays quarantined.
- `threshold_zero.cardl` — A promote threshold of 0 is rejected before execution; expected: `ProgramError` (invalid threshold).
- `unbacked_hold.cardl` — A bare `hold` outside a `setup` block tries to create stock from nothing; expected: `ProgramError` ("hold is declaration-only").
- `view_borrow.cardl` — A `view` block borrows the smith's ore read-only: expressions and `origin of` read it, nothing is consumed; expected: values 31 and the holder provenance are proposed, and the stock is still 3 afterwards.
- `village_law.cardl` — The module imported by `modules_split.cardl`: it exports an actor and a rule, and keeps one rule private; on its own it is not a runnable scenario.
- `game_on_core.cardl` (repository root) — A mini-game written in Cardinal running on the extracted MOD core (`mod_runtime`): forging consumes stock, an unbacked claim is quarantined by the core, and a quest is promoted on two pieces of evidence; expected: all checks in `run_game_on_core.py` pass.
