# A search answer names no query term that only a hidden file holds

A draft, written on 2026-12-18 on the branch `perf/arch-3-path-ordered-search` after its repair under the whole-corpus ruling. It is not reviewed, and nothing is built. The ruling and its limits are in [the statistics spec](../2026-12-17-the-statistics-a-callers-search-is-scored-under-are-ruled-before-the-chunk-numbering-is-repaired/spec.md).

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

## One line

Under whole-corpus statistics the lexical leg's list of query terms present names terms only hidden files hold, so it is withheld from every caller but the system, as the statistics are.
