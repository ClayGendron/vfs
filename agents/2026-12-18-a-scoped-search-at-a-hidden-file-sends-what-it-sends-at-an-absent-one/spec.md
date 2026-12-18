# A scoped search at a hidden file sends what it sends at an absent one

A draft, written on 2026-12-18 against the lane `build/R4` at `9fb20b04`. It is not reviewed, and nothing is built. It records what the restatement of `tests/base/test_tools.py` to the stored entries of `/bin` found.

## The outcome wanted

A caller who holds `none` at a file cannot tell, by any answer or by the count of statements a call sends, whether the file exists. A scoped `search` at a hidden file answers and costs what it answers and costs at a path where nothing is stored.

## What was found

- Before `/bin` was a directory of the root storage, `test_hidden_tool_is_indistinguishable_from_absent_including_counts_failures_and_sessions` held that `search("secret", paths=["/bin/secret"])` by a caller holding `none` there sent as many statements with the tool registered as without. The router answered that search.
- Now the root storage answers it. On `InMemoryStorage`, with a posture of `none` at `/d` and the caller granted `read` at `/d/alpha` alone, `search("secret", paths=["/d/secret"])` answers `vfs.not_found` both where `/d/secret` holds a file and where it holds nothing, with the same words, and sends 12 statements where the file is stored and 11 where it is not. The probe is the lane's `reports/R4/fx2/p2.py`; the same count is seen at `/bin/secret`.
- The test now compares the answers of that search and no longer its statement count; every other probe of the test still compares both.

## The problem

The count of statements is an observable a caller with a timer can read: a path the caller may not see costs one statement more when something is stored there. It is a property of the storage's scoped search at any path, not of `/bin`.

## Decisions

None is taken.

## Scope

In: the storage's scoped `search` at a path the caller holds `none` at, on both engines. Out: every other verb, whose counts the test still compares at `/bin`.

## Not checked

- The Postgres engine's count.
- Which statement is the extra one, and whether a scoped `search` at a hidden directory differs the same way.

## Choices to confirm

1. **Where the answer is made equal.** One side: the storage judges the scope before it runs the search's statements, so a hidden scope sends the statements an absent one sends. The other side: the count is declared outside the non-leakage promise, as a timer's reading of the database is, and the test's comparison of the answers alone is the promise.
