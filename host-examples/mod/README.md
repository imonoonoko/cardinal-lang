# Host example: embeddable core

`cardinal_core.py` is a small, dependency-free extraction of the Cardinal
verification core (proposal registry, evidence gate, resource ledger) that a
host application — a game mod, for example — can embed and drive through its
own loop. `demo_space.py` shows a complete embedding in a tiny station
scenario and runs standalone:

    python3 demo_space.py   # run from this directory (host-examples/mod)

`SPEC.md` in this folder describes the core's contract.

The equivalence cross-check that validates this core against the reference
simulator's judgement (`test_core.py` in the development tree) is not shipped
here, because it runs against the project's internal simulation harness,
which is not part of this repository.
