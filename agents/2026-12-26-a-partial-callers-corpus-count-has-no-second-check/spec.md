# A partial caller's corpus count has no second check

A draft, written on 2026-12-26. It is not reviewed, and nothing is built. It was checked against the branch `claude/fill-test-gaps` at `1e50f5020`, whose `src/` is that of its base. It serves no roadmap story. It records what [a code review of the tests](../2026-12-26-the-contracts-no-test-held/reviews/2026-12-26-code-review.md) found beside its subject. No wrong answer of the shipped code was found.

## The outcome wanted

It is settled, and written where the code is read, whether the two corpus figures behind a partial caller's scores rest on the visible set alone, or are checked a second time as rows are.

## Builds on

- The visible lexicon, built on `dev`: `visible_lexicon`, `_visible_corpus` and `_visible_chunks` in `src/vfs/storage/backends/database/lexical.py`.
- The visible set, built on `dev`: `src/vfs/storage/backends/database/ranges.py`.
- [A partial caller's search counts only the text an entry holds now](../2026-12-23-a-partial-callers-search-counts-only-the-text-an-entry-holds-now/spec.md), a draft that changes the same reads. It is not built, and this one does not wait for it.

## Terms

- A **partial caller** is one whose rights admit some entries of the mount and not others.
- The **visible set** is the SQL statement of the entries a caller may read.
- The **corpus figures** are the number of visible chunks and their mean length, two inputs of a BM25 score.

## The facts

- EXECUTED by the review, on SQLite: the visible set was made to answer every row of the mount and the row predicate made true, over 12 random worlds, before and during a relabel, for five sets of subjects. 1,560 pairs of `ls`, `tree`, `glob`, `grep` and `traverse` answers, and of searches with no hit, were equal. A second probe, over 10 random worlds with a relabel held in each, ran 50 searches over a built index, and they returned the same 281 rows in the same order.
- EXECUTED in the second probe: the scores changed in 14 of the 50 searches.
- READ: `_visible_corpus` counts chunks in SQL, joined to the visible set, and judges no row again where the set is one statement (`lexical.py:564` to `:610`). Where the clauses are read apart it does judge each row, by `view.holds`.
- READ: `_visible_chunks`, which gives each term's document frequency, judges every row by `view.holds` (`lexical.py:630` to `:649`). So the corpus figures alone can move under this fault.
- READ: the rule that every statistic is taken over the visible set stands already, in [the memo on the index-side cuts](../../context/research/2026-11-13-how-the-index-side-cuts-are-bounded-over-the-visible-set.md), and [the memo on search statistics under permissions](../../context/research/2026-09-28-search-statistics-under-permissions-precedent.md) says what a score that depends on hidden rows gives away.
- READ: the shipped set is held to the rights by `tests/storage/database/test_rights.py::test_the_range_join_admits_exactly_what_the_rights_admit`, and the scores by `tests/storage/database/test_search.py`, `test_a_hidden_document_moves_no_number_a_partial_caller_sees`.
- INFERRED: nothing leaks today. A later fault that widened the visible set would show no hidden row, and would let hidden files weigh on a partial caller's scores.

## Choices this leaves

- **Whether a score may depend on rows a caller cannot read, even through a fault elsewhere.** The rule above speaks of the shipped answer. It does not say whether a statistic needs a second check, as a row has.
- **If it needs one, where.** Judging each counted row costs a read of every visible chunk's entry on every search by a partial caller, where one aggregate runs now. A test that plants a widened visible set and compares scores costs nothing at run time and guards no fault it does not name.
- **If it needs none, where that is said.** The docstring of `_visible_corpus` could state that the figures rest on the visible set alone.

## Tests

Not decided. They follow the first choice.

## Not checked

- No Postgres server ran the probe.
- How far a score moved in the 14 searches was not recorded.
- The cost of judging the counted rows was not measured.

## One line

Every row a partial caller is shown is judged twice, and the two corpus figures behind its scores once.
