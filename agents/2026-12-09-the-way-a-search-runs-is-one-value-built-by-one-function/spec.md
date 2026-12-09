# The way a search runs is one value built by one function

A draft, written on 2026-12-09 and aligned with the design decisions for pull request 127. It was checked against the work branch at `e8942dfc`. It was found by two structural readings of the shell of 0.1.0 ([the first](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-the-structure-of-the-shell-structural-review.md), [the second](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-a-second-reading-of-the-structure-of-the-shell-structural-review.md)) and lands on pull request 127 before merge.

## The outcome wanted

A reader of `src/vfs/shell/served.py` can point to one function that decides how a search of a tree runs (from the index, by a bounded scan, by a bounded walk, or refused) and to one value that carries the decision.

## Builds on

- [A search of a tree is answered from the index or says it is not, and never walks](../2026-12-09-a-search-of-a-tree-is-answered-from-the-index-or-says-it-is-not-and-never-walks/spec.md), built.
- [A line of options is read once, and the host reads what the library read](../2026-12-09-a-line-of-options-is-read-once-and-the-host-reads-what-the-library-read/spec.md), on this same branch: supplies the parsed Rust grep and find structures that the plan builder consumes.
- [A served grep hands its matches to the line a page at a time](../2026-11-22-a-served-grep-hands-its-matches-to-the-line-a-page-at-a-time/spec.md), a draft.

## What the code does today

| Fact | How it is known |
|---|---|
| The spec and `documentation/reference/shell.md` name four ways: index, scan, walk, refused. No type in the code names them. | READ |
| In `served.grep` the decision is spread over `_Walks`, a second call of the verb with `allow_scan`, and bounds applied per flag. `None` means "the library runs it" for three reasons: the line is not recursive, the form is a misuse the library reports, the form is unread. | READ |
| `_over` returns `bool` or a finished `Ran`; a count helper in `programs.py` returns `int`, `None` or `bool`. | READ, the second reading |
| `served.py` imports `SCAN_TIER_BUDGET` through `vfs.storage.backends`, a storage package, to share one number with the `grep` verb. | READ |
| The third review of the search bounds found a line that reached the library with no count, through a `None` whose reason nothing recorded. | EXECUTED |

## The problem

A decision with no noun is checked by enumeration. Each new option is a new place to forget the bound.

## Decisions

1. **One small plan type with a case for each way, built by a pure function from the Rust-parsed form.** The trial call of the verb stays: the verb is what knows whether a pattern has a gram.
2. **A hand-back to the library carries its reason**, so a walk without a count cannot be built by returning `None`.
3. **An outcome is a type of its own, not a `bool` or a finished line.**
4. **The scan bound is a constant of the verb layer, imported from there by the storage and the shell alike.**

## Tests

- Every test of `tests/shell/test_search_bounds.py` passes unchanged.
- A test of the pure function alone: each form of the research memo's table maps to its way.

## Scope

In: `src/vfs/shell/served.py`, `src/vfs/shell/programs.py`, the constant's home. Out: the verb's own limits, in the search spec's "Not built".

## Not checked

- Whether the plan is later moved into Rust.

## One line

Index, scan, walk and refused become one type and one function.
