# The line ratchet refuses only growth

A draft, written on 2026-12-04, checked against `dev` at `bd9bc4d1`. It is not reviewed, and nothing is built. It was cut out of [the dev-check spec](../2026-11-21-dev-is-checked-after-every-merge/spec.md) by [that spec's review](../2026-11-21-dev-is-checked-after-every-merge/reviews/2026-12-04-spec-review.md), finding M1.

## The outcome wanted

Two pull requests that each shrink the same module over the line ceiling both merge into `dev` and leave it green. A module never grows past its entry in `MODULE_LINE_BASELINE`.

## Builds on

- [The dev-check spec](../2026-11-21-dev-is-checked-after-every-merge/spec.md), built on its branch: a red `dev` from the strict rule is seen within one run on `dev` until this lands.

## What the code does today

- `size_faults` at `tests/lint/test_code_shape.py:238` refuses a listed module whose count is below its entry, with the fault text ending "lower the entry" (`tests/lint/test_code_shape.py:256`).
- The test at `tests/lint/test_code_shape.py:521` asserts that fault for a count of 1199 against an entry of 1200.

## The problem

On 2026-11-21 two of the three red tests on `dev` were this rule: several branches each shrank `base.py`, `backend.py` and `engine.py`, and once all had merged the files were below their entries. Pull requests 23 and 24 each said that whichever landed second "needs a one-line rebase". With ten branches open, this is the most likely red after a batch of merges.

## Decisions

1. **A listed module at or below its entry passes, and over its entry fails.** The ratchet's purpose is that a large module does not grow; a module that shrank has met it. The entry is lowered by whichever change wants the room back, or by the follow-up that fixes a red `dev`.
2. **A listed module at or under the ceiling still fails with "remove the entry",** and an entry naming no module still fails, as today. Those faults are not caused by two branches shrinking one file.

## Tests

- `tests/lint/test_code_shape.py`, the test at line 521: the 1199 case changes to expect no fault, and is seen failing against today's rule before `size_faults` changes.

## Scope

In: `size_faults`, its docstring and its test in `tests/lint/test_code_shape.py`. Out: the workflows, the ceiling, and `tests/lint/test_context_shape.py`, whose own "lower the entry" fault at line 366 is a separate allow-list.

## Not checked

- Whether `test_context_shape.py`'s allow-list met the same race on 2026-11-21.

## Choices to confirm

1. **Refuse only growth, or keep the strict rule.** Taken: refuse only growth, since it is a one-line comparison to reverse. The other side keeps a stale entry impossible at the cost of a red `dev` each time two branches shrink one file.

## One line

The line ratchet fails a module that grew past its entry and passes one that shrank.
