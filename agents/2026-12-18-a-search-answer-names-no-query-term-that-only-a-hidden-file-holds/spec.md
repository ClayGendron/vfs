# A search answer names no query term that only a hidden file holds

A draft, written on 2026-12-18 on the branch `perf/arch-3-path-ordered-search` after its repair under the whole-corpus ruling, ruled on 2026-12-19 (only matched terms) and built the same day on that branch; "What was built" says what was and what was not. It is not reviewed. The ruling and its limits are in [the statistics spec](../2026-12-17-the-statistics-a-callers-search-is-scored-under-are-ruled-before-the-chunk-numbering-is-repaired/spec.md).

## The outcome wanted

A ranked `search` by a caller other than the system answers nothing that says whether a file the caller cannot read holds a query term, beyond what the ruling accepts: the score of a visible row, which a caller can only turn into a yes or no by writing a document of its own.

How it is seen: a caller who reads `/pub` alone searches `common zanzibar`, where only a hidden file holds `zanzibar`, and the answer's `legs` are the same as for `common qwertyuiop`, where no file holds the second term.

## What the code does today

- The lexical leg of the database storage writes `legs["lexical"]["terms"]`, the query terms present in the statistics it scored under (`search.py`, the `present` list beside the export).
- Under the ruling every caller is scored under the whole live index's statistics, so `present` holds a term that only a hidden file holds.
- The `legs` field reaches the caller through the file system's answer (`AsyncVirtualFileSystem.search`) and the MCP reply (`mcp/reply.py`, which copies `legs` and `lexical_stats` into the payload when the budget admits them).
- Executed on SQLite through the file system, a caller granted `/pub` alone: `common zanzibar` answers `/pub/a.txt` with `legs.lexical.terms == ["common", "zanzibar"]`; `common qwertyuiop` answers the same row with `["common"]`. `lexical_stats` is `None` in both, as built.
- Before the ruling, on `dev`, each caller was scored under the statistics of the files it may read, so `present` named only terms of readable files.

## The problem

Any caller who can search learns, for any term, whether some file in the store holds it, with no file of its own written: one repeatable yes or no a query. That is more than the ruling accepts, and more than the exported statistics that are now withheld from every caller but the system.

## Decisions

1. **A caller other than the system is sent no `terms` in `legs["lexical"]`.** The system caller and a file system merging its mounts inside the process keep it, as they keep `lexical_stats`. Reason: it is a derivative of the exported statistics, and withholding it the way `lexical_stats` is withheld keeps one rule for both.
2. **The rest of `legs` stays.** `hits` counts rows the caller may read, and the vector and fusion entries name no term. Reason: they say nothing about a hidden file.

## Cost

Nothing per verb call or per write: one dictionary entry left out of an answer.

## Tests

Written first, each seen failing on the branch:

- On both engines, through the storage, the file system and the MCP reply: the probe above answers the same `legs` for both queries for a named caller, an anonymous caller and a caller in a session; the system caller's `legs` name `zanzibar`.
- The kernel's merge of two mounts still names the terms inside the process.

## Scope

In: the `legs` of a ranked search on the database storage. Out: the score channel the ruling accepts; the vector leg.

## Not checked

- Whether another field of an answer (an error record's `data`, a truncation record, a signal's `explain`) names a term only a hidden file holds; only `legs` and `lexical_stats` were traced.
- PostgreSQL: the probe ran on SQLite alone; the code that writes `present` is shared.

## Choices to confirm

- **Withhold `terms`, or name only the terms of the rows returned.** Taken: withhold, the same rule as `lexical_stats` and no work per hit. The other option keeps the field useful to a caller but needs each returned row's term frequencies, which the leg does not keep.

## What was built

Built on 2026-12-19 at `90d01208`, under the ruling of 2026-12-19, which took the other option of the choice above: a caller other than the system is named only the query terms that some row it was sent holds; the system caller keeps every term the index holds.

- `search.py`, `_terms_held`: for a caller with a view, each present term is kept only when the text of a row of the answer holds it, counted by the index's own tokenizer on the chunk text and overlay bodies the answer already carries. No statement is added.
- The test `test_an_answer_names_to_a_partial_caller_only_the_terms_a_row_it_was_sent_holds` in `tests/storage/database/test_search.py`, on SQLite and PostgreSQL 16, was seen failing first: bob, reading `/pub`, and an anonymous caller, reading `/open`, are named `["common"]` for `common zanzibar` and for `common qwertyuiop`, and `["common", "words"]` for `common words`; the system caller is named `["common", "zanzibar"]`.
- The docstring of `Ranking.legs` in `src/vfs/results/ranking.py` says the same.

Not built: the tests through the file system, the MCP reply and a caller in a session, and the test of the kernel's merge of two mounts. Each passes `legs` through unchanged, as read at `90d01208`; none was executed. The fields of decision 1's "Not checked" were not traced.

## One line

Under whole-corpus statistics the lexical leg's list of query terms named terms only hidden files hold; as built, a caller other than the system is named only the terms a row it was sent holds.
