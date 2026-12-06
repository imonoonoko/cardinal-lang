---
name: Bug report
about: Something the interpreter or the documentation gets wrong
title: "[bug] "
labels: bug
---

## Summary

<!-- What is wrong, in one or two sentences. -->

## Minimal reproducing program

<!-- The single most helpful thing you can attach. A minimal .cardl program
(or Python snippet using run(...)) that shows the problem. -->

```cardinal

```

Host setup, if any (witnesses / events / backing passed to `run(...)`):

```python

```

## Expected

<!-- What should happen — and which part of SPEC / PHILOSOPHY says so
(section number if you can; "§4.1" style). -->

## Actual

<!-- What happens instead. Paste the exact error code / output.
Error codes look like: missing-evidence: / below-threshold: / duplicate-evidence: -->

## Which kind of bug is this?

- [ ] Type checker accepts a program it should reject
- [ ] Type checker rejects a program it should accept
- [ ] Runtime result differs from SPEC
- [ ] Runtime result is nondeterministic (same input, different outcome)
- [ ] Documentation / README claims something the implementation does not do
- [ ] Other:

## Environment

- Python version:
- How you ran it (command):
