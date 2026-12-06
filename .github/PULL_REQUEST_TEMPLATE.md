## What this changes

<!-- One or two sentences. One concern per PR. -->

## Layer (see CONTRIBUTING)

- [ ] L0 — core (verification gate / ledger / determinism / quarantine) — requires a prior design issue and explicit maintainer decision
- [ ] L1 — world law / SPEC
- [ ] L2 — behaviour (interpreter, scenarios, examples)
- [ ] L3 — surface (docs, wording, translation)

Related issue: #

## Philosophy check

- [ ] This change does not silently swallow a verification failure
- [ ] This change adds no implicit Proposal → Fact conversion, by any route
- [ ] This change adds no runtime reachability to LLM effects, and no implicit clock / environment / network access
- [ ] This change adds no deletion semantics for proposals, facts, or history
- [ ] Documentation claims still match the implementation — if behaviour changed, SPEC / README / known-limitations are updated in this PR

## Tests

<!-- State what you actually ran and the results, against the baseline in
CONTRIBUTING ("Known baseline"). Do not write "all pass" unless you ran them. -->

- [ ] `python3 run_scenarios.py` → result:
- [ ] `python3 selftest.py` → result:
- [ ] `test_*.py` suite → result (full suite is expected to PASS):
- [ ] New behaviour is covered by a test or scenario that fails without this change
- [ ] Bug fix: the reproducing case was added first and observed failing before the fix

## Notes for reviewers

<!-- Anything non-obvious: design choices, alternatives you rejected, follow-ups. -->
