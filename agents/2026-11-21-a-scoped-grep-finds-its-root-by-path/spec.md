# A scoped grep finds its root by path

A draft, written on 2026-11-21 from `agents/2026-11-21-grep-query-planner/research.md` section R1 and round 1 of its review, revised on 2026-12-01 with decisions 2 to 6, and amended that day to answer every finding of [its review](reviews/2026-12-01-spec-review.md), which stands at fit to build, re-read at `9d0453f2`. Every fact about the code was read on `dev` at `f115f05a`. It serves no roadmap story: the ranked backlog of 2026-11-26 lists it as item 11, unplaced. It is built, and [its code review](reviews/2026-12-01-code-review.md) stands at lands. What it leaves as it is has a draft of its own, [a directory scope is bounded by its path range](../2026-12-01-a-directory-scope-is-bounded-by-its-path-range/spec.md).

## The outcome wanted

A `grep` or a `search` scoped to a directory or a file that has a directory above it, and whose path holds no pattern character, pays for what that scope holds, and never for what the scope's parent directory holds. Every call returns the rows it returns today wherever today's call is not cut by a budget. A scoped `search` whose allow-list falls to 5,000 ids or fewer moves to the exact rung, and returns rows the probe budget cuts today.

## Builds on

- `agents/2026-11-21-grep-query-planner/`: its `research.md` R1, and the round-1 review scripts under `reviews/scripts/round-1/`. The grep planner designed there rests on this spec landing first, as its decision 1.
- `agents/2026-11-24-a-deleted-row-gives-up-its-path/spec.md`, reviewed fit to build and not built. Its decision 1 lets several deleted rows share a path beside one live row. Decision 5 below is written to hold before and after it lands.

## Terms

- **Allow-list.** The sorted entry ids a scoped `grep` or `search` may nominate, built by `allow_list_ids` (`src/vfs/storage/backends/database/pathterms.py:155`) before any candidate is fetched. It may hold more rows than the scope admits and never fewer: every survivor is judged again by the compiled glob.
- **Arm.** One brace-free pattern of the admissions channel, after `expand_pattern`.
- **Segment term.** A directory name above a row. The segment table holds one posting for each, and never the row's own name (`src/vfs/storage/backends/database/segments.py:60-66`).
- **Literal arm.** An arm that is anchored, so its canonical form holds a `/`, and none of whose components holds `*`, `?` or `[`. The pattern language has no escape character (`src/vfs/pattern_matching/glob.py:150-160`) and matches case-sensitively (`glob.py:7`), so a literal arm matches the one path that equals its text.
- **Void.** `allow_list_ids` returning `None`: the channel cannot bound nomination, and the call runs with no allow-list.
- **Rung.** One of the two plans a scoped `search` takes (`src/vfs/storage/backends/database/search.py:19-25`). The exact rung scores the allow-list's entries alone. The other scores the whole store, then keeps the top entries that pass the scope, and records a truncation when its probe runs short.

## What the code does today

Read on `dev` at `f115f05a`.

- A path root reaches its storage as two things. `grep("return 0;", paths=("/drivers/atm",))` arrives as `globs=('/drivers/atm',)` beside `scope=ScopeChannel(roots=('/drivers/atm',), arms=('**',))`. The root's own exact path joins the globs because a root may be a file, and only a storage can test content (`src/vfs/base.py:2353-2356`).
- The allow-list's channel is the globs beside the scope's roots composed with its arms (`src/vfs/storage/backends/database/scope.py:181-183`), which for the one arm `**` is one `root/**` arm for each root. Past 200 pairs of root and arm it is the globs beside one `root/**` arm for each root (`scope.py:184`). A composed pattern can itself be a literal arm: the root `/drivers` with the arm `atm/he.c` composes to `/drivers/atm/he.c`.
- An arm's segment terms are its literal components in directory position, the leaf left out (`pathterms.py:215-222`). The arm `/drivers/atm` has the one term `drivers` and the name fact `atm`. The arm `/drivers/atm/**` has the terms `drivers` and `atm`.
- One statement resolves each arm: a self-join on the segment table over its rarest four terms (`pathterms.py:269-289`). The name fact narrows nothing here. It is applied later, in the candidate fetch.
- An arm with no segment term is unbounded, and one unbounded arm voids the channel (`pathterms.py:105-123`, `:188`). A literal at the top level, `/Makefile` or `/src`, has no directory above it and so no segment term.
- `allow_list_ids` is called from `grep` (`src/vfs/storage/backends/database/grep.py:245`) and from `search` (`src/vfs/storage/backends/database/search.py:336`), and from nowhere else. `glob` builds no allow-list.
- The size of the allow-list selects a plan. A `search` takes the exact rung when the list holds at most `SCOPE_ID_BUDGET` ids, 5,000 (`search.py:161`, `:341`, `:641`). A `grep` whose ladder defers takes the first `SCAN_TIER_BUDGET` ids of the list, 25,000, as its candidates, and records a truncation past that (`grep.py:263-270`, `scope.py:78`).
- A delete leaves a row's postings where they are (`src/vfs/storage/backends/database/trash.py:12`), so an allow-list already holds deleted rows, and the fetch keeps the side the call searches. A delete also demotes `encoded` on a content row (`trash.py:486-498`, `:571`), so a deleted file is answered by the scan side whatever the list holds.

## The problem

The first four were shown by scripts that ran on the Linux sandbox at commit `5dfdcc79`, on SQLite. The fifth was run on `dev` at `adc314bd`, and the sixth in the review of 2026-12-01 at `d8832ac8`.

- **A root's own row is admitted by an arm bounded only by its parent's segments.** The arm `/drivers/atm` admits every entry under any directory named `drivers`, because the segment table holds no posting for a row's own name.
- **A 30-file directory builds a 40,262-id allow-list.** `grep("return 0;", paths=("/drivers/atm",))` built the allow-list in 42.7 ms. It then resolved all 40,262 ids in two 18,180-bind statements, at 108 ms, and took 230 ms in all. The same search spelled `globs=("/drivers/atm/**",)` built 38 ids in 3.4 ms and took 13 ms.
- **A file root pays the same way.** `/include/linux/dcache.h` built 3,958 ids, and `/fs/open.c` with `/fs/read_write.c` built 2,462 (`reviews/scripts/round-1/r01_trace_shape.py`, `research.md` R1).
- **The cost follows the parent, not the scope.** It is why `drivers/atm` (30 files), `drivers/clocksource` (100) and `drivers/md` (296) all measured the same grep cost in `agents/2026-11-21-linux-grep-benchmark/`.
- **The same holds at every depth, and is worst where the parent is large.** `probes/trace_scoped_grep.py` builds a tree in which `/drivers` holds 43 entries. A grep of `/drivers/atm`, 3 files, builds a 43-id allow-list. A grep of `/drivers/atm/deep/nested/dir/like/this`, 2 files, builds 7 ids: the subtree of its parent `like`.
- **A small scope under a wide parent is cut by a budget its own size never reaches.** With 5,100 files under `/big` and 2 under `/big/small`, a `search` of `/big/small` builds a 5,103-id list, over `SCOPE_ID_BUDGET`. It leaves the exact rung, and answers no rows with `budget_exhausted.truncated`, "at the scope probe budget". Run, in the review's finding M1. A `grep` has the same shape. With `SCAN_TIER_BUDGET` held at 5, 20 matching files under `/big` and one under `/big/small`, a `grep` of `/big/small` builds a 23-id list and answers no rows with `budget_exhausted.truncated`, "at the candidate budget". Run, in the review's finding L9. The 40,262-id list above is over the budget as it stands, 25,000.

At the reference deployment a verb call is one of about 150,000 a day, and a read must cost in proportion to what it returns. A grep scoped to the directory an agent is working in is the commonest scoped call, and today it costs what the directory's parent holds.

## Decisions

1. **A literal arm that has a segment term resolves by path equality.** Its ids are the rows whose `path` equals the arm's canonical text, read from the entries table, and its segment terms are not used. The arm's compiled terms gain one field, `ArmTerms.literal_path: str | None`: the arm's canonical text when the arm is literal and has a segment term, and `None` otherwise. `segments`, `ext`, `name`, `segment_bounded` and `ChannelTerms.prunable` keep their meaning. Reason: the arm matches exactly the path that equals its text, so the lookup is exact and can never return fewer rows than the arm admits. The seam cannot tell a root's literal from a caller's own literal glob, and does not need to: path equality is exact for both. Every other arm keeps its segment terms.
2. **A literal arm at the top level is left as it is. Decided 2026-12-01.** It has no segment term, it stays unbounded, and a channel that holds one is void, as today. Reason: with this decision every allow-list the change builds is a subset of the one built today, so no call builds a larger allow-list, and a call whose channel is unbounded or past the fan still builds none. The other choice counts a top-level literal as bounded. A grep of a top-level directory would then build an allow-list where it builds none today, and that list is held in memory at the size of the scope (the profile in the docstring of `pathterms.py`, about 100 MB at a 1,000,000-entry scope). Top-level directories are the largest scopes, and no run has measured that change. A top-level scope is served by the path range of the planner's decision 2.
3. **Every literal arm of a channel resolves in one statement. Decided 2026-12-01.** The literal arms' paths are sent as one membership on `path`, cut by the membership budget with `chunked` and spelled with `membership`, as every key list in this backend is. Literal arms take no part in the term count. `allow_list_ids` issues the count, then the lookup, then the joins. It reads the deadline before each chunk of the lookup as it does before each arm, and an expired deadline voids the channel whole. Reason: a statement is a round trip, and on a remote engine the round trip is the cost. A call over 20 named files spends 1 statement on its literals, where one statement for each arm spends 20. The channel fan already bounds the arms, so both choices are bounded.
4. **The parity test's baseline is the same call with the allow-list void, on a corpus held under the budgets. Decided 2026-12-01.** Reason: the allow-list's law is that it changes no answer, so a call with it and the same call without it return the same rows. That baseline can be run in the tree after the change, which a comparison "against today's code" cannot. The law holds under the budgets alone, because the size of the list selects the rung a `search` takes and the cut a deferred `grep` takes. So the parity tests hold their corpus under `SCAN_TIER_BUDGET` candidates and inside the `FUSION_K` window, and a `search` is compared by paths, order and scores.
5. **The lookup carries no term on liveness, and returns every row at the path. Decided 2026-12-01.** Reason: a lookup with no such term cannot drop a row, and the fetch already keeps the side the call searches, as it does for the deleted rows a segment arm returns. Today a path holds one row (`src/vfs/models/rows.py:417`). Once `agents/2026-11-24-a-deleted-row-gives-up-its-path/` is built a path may hold one live row and several deleted ones, and the lookup returns them all. No test and no wording here assumes one row for a path. The other choice names the side the call searches. It returns an exact list, and a wrong side would lose a row with nothing to show it once a deleted row is served from the index; today a deleted content row is served by the scan side (`trash.py:486-498`).
6. **A scoped call that a budget cuts today, and that the smaller list brings under the budget, returns the exact answer. Decided 2026-12-01.** The change of answer is accepted and named: it is the exact answer in place of a cut one, and it is pinned by one test for each verb. Reason: the cut was never a property of the scope. It came from the parent's size reaching a budget sized for the scope, so the answer after the change is the one the call was written to give.

## Cost

- **Statements, per verb call.** A channel with `L` literal arms and `W` other arms issues `ceil(L / membership budget)` lookups and `W` joins, where today it issues at most `L + W` joins. A literal arm one of whose terms posts nothing issues no join today and one lookup after, so a channel that holds such an arm beside an arm of two or more terms issues one statement more. The count statement runs, as today, only when some arm that is not literal has more than one segment term. The channel fan bounds `L + W` before any statement is issued (`pathterms.py:188`).
- **Rows, per verb call.** A literal arm contributes the rows at its path, one today. A segment arm is unchanged.
- **Memory.** The allow-list is still held as a set of ids. It is never larger than today's.
- **After the deletes spec is built.** A path deleted and made again `n` times holds `n` deleted rows, and a lookup of it returns `n + 1` ids from one index seek. `n` falls only when deleted rows are removed for good.
- **A `search` that moves to the exact rung.** It issues the chunk-id fetch for its list, at most 5,000 entries and chunked by the membership budget (`search.py:341-342`), in place of two probes of the whole ranking. The cost follows the scope, and the budget that bounds it is the one that selects the rung.

## Left as it is

- **Top-level scopes** (decision 2).
- **`glob`.** It builds no allow-list, and the change does not reach it.
- **The segment postings of deleted rows.** Removing them at a delete would make a delete of a 10,000-file directory at depth 6 remove about 60,000 postings, and a restore insert them again, where a delete today moves none.
- **A scope whose directory name occurs elsewhere.** The arm `/src/**` admits every row under any directory named `src`. In the probe, with a top-level `/src` of 2 files beside a `src` in each of 20 packages, that arm returns 22 rows. This is the path range of the planner's decision 2.
- **A root whose path holds `*`, `?`, `[`, `]`, `{` or `}`.** `escape_glob` writes each as a one-member class (`glob.py:150-160`), so the root's own arm is not a literal arm and keeps its parent's terms, and its `root/**` arm loses the root's own name as a term. A grep of `/app/[slug]`, 2 files beside 41 others, builds a 46-id allow-list before and after. This is the path range of the planner's decision 2.

## Tests

In `tests/storage/database/test_pathterms.py`, written before the code:

- `TestCompileTerms::test_a_literal_arm_beneath_a_directory_names_its_one_path`: `a/b/f.txt` and `/src/app` each compile to an arm whose `literal_path` is its canonical path.
- `TestCompileTerms::test_a_wildcard_a_class_a_floating_name_or_a_top_level_literal_names_no_path`: `src/**`, `src/*.py`, `a/?/f.txt`, `docs/img[0-9]/x.png`, `src/[*]/x.py`, `Makefile` and `/Makefile` each have no `literal_path`.
- `TestCompileChannel::test_a_top_level_literal_still_voids_the_channel`: `("/Makefile",)` and `("/Makefile", "src/**")` are not prunable.
- `TestSupersetLaw::test_a_literal_arm_matches_its_own_path_and_no_other`: for every literal arm among the battery's globs, the compiled glob admits a corpus path exactly when the path equals the arm's text, a path that differs only in case included.
- `TestSupersetLaw::test_term_nomination_covers_the_authority`, extended: the battery gains literal globs, and the pure mirror nominates a literal arm by path equality.
- `TestAllowListSeam::test_a_literal_arm_admits_only_rows_at_its_path`: `/src/app` and `/src/app/main.py` each give ids whose every path equals the literal, and at least one.
- `TestAllowListSeam::test_a_literal_arm_returns_a_deleted_row_at_its_path`: a file beneath a directory is deleted, and its path as a literal arm gives the one id of the deleted row.
- `TestAllowListSeam::test_a_root_beside_its_subtree_admits_the_scope_and_the_root_alone`: `("/src/app", "/src/app/**")` gives the root and the entries beneath it, counted, and none of the parent's other children.
- `TestAllowListSeam::test_a_literal_that_names_no_row_is_an_honest_empty_set`: `/src/ghost` gives `[]`, and adds nothing to a union.
- `TestAllowListSeam::test_every_literal_arm_resolves_in_one_statement`: four literal arms issue 1 statement; a root beside its subtree issues 3, a count, a lookup and a join, in that order.
- `TestAllowListSeam::test_literal_arms_past_the_membership_budget_chunk_and_merge`: three literal arms under a budget of 2 issue 2 statements and return all three rows.
- `TestAllowListSeam::test_an_expired_deadline_voids_a_literal_channel_whole`: a channel of literal arms under an expired deadline gives `None`.

In `tests/storage/database/test_grep.py` and `tests/storage/database/test_search.py`:

- `test_grep.py::TestScopedNomination::test_a_scoped_call_answers_the_same_with_the_allow_list_void` and `test_search.py::TestScope::test_a_scoped_call_answers_the_same_with_the_allow_list_void`: the verb runs over roots that are a directory, a file, several roots and overlapping roots, with rare, common, anchored, alternated and case-insensitive patterns for `grep`. Each call runs once as built and once with the module's `allow_list_ids` replaced by one that returns `None`. For `grep` the rows, line spans and match text are equal. For `search` the paths, order and scores are equal. The corpus is held under the budgets, as decision 4 says, and the built run is checked to have built an allow-list, so the pin is not vacuous.
- `test_grep.py::TestScopedNomination::test_a_scoped_grep_builds_a_list_of_its_scope_and_its_root`: through the public `grep`, a small directory under a large parent builds an allow-list of the scope's entries plus the root, counted.
- `test_grep.py::TestScopedNomination::test_a_small_scope_under_a_wide_parent_is_not_cut_at_the_candidate_budget`: with `SCAN_TIER_BUDGET` held at 5, as `test_grep.py:549` holds it, 20 matching files under one directory and one matching file in a directory beneath it, a `grep` of the small directory returns its one row and no truncation record.
- `test_search.py::TestScope::test_a_small_scope_under_a_wide_parent_takes_the_exact_rung`: with `SCOPE_ID_BUDGET` and `FUSION_K` each held at 2 by `monkeypatch`, 12 files under one directory that hold the term four times and one file beneath it in a small directory that holds it once among 200 other words, a `search` of the small directory returns that file and no truncation record. Neither value can be 1: the scope's list holds the root beside its file, and a window of 1 that fills records a truncation on the exact rung.

In `tests/support/storage_contract.py`, which the SQLite and Postgres conformance classes both run (`tests/storage/test_conformance.py:103`, `:183`):

- `StorageContract::test_a_literal_glob_beneath_a_directory_finds_its_row`: `grep` and `search` run with a file's own path beneath a directory as the glob, with a directory's path beside its `/**` arm, and with the same file deleted and addressed under `/.vfs/trash`, and each returns the rows named.

The Postgres leg (`uv run pytest -m postgres`) runs that contract test, which is the one test on that leg that reaches the lookup. The landing reads the plan of the membership on `path` on Postgres with `EXPLAIN`, and its code review cites it.

## Scope

In: `src/vfs/storage/backends/database/pathterms.py`, the arm's compiled terms and `allow_list_ids`; the docstrings named under "What the docs must say" in `scope.py` and `search.py`, and nothing else in those two files; and the tests above. Out: bounding a root scope by its path range, top-level scopes, a root whose path holds a pattern character, and the rest of the grep planner (all in `agents/2026-11-21-grep-query-planner/spec.md`).

## What the docs must say

The docstrings that describe the allow-list as segment postings alone are rewritten to name the path lookup: the module docstring, `ArmTerms` and `allow_list_ids` in `pathterms.py`, `SearchChannels` in `scope.py`, and the ladder paragraph of `search.py`. `scripts/docs.sh check` runs before the pull request.

## Not checked

- Postgres. The lookup is a membership on `path`, which a unique index serves today and the key `(path, name_generation)` serves once the deletes spec is built. The review ran the plans on SQLite, on both schemas, and found an index lookup. No Postgres leg was run and no Postgres plan was read; the contract test above runs there, and the landing reads the plan.
- What a call with a void channel costs beside one with an allow-list, on a large top-level directory. Decision 2 rests on that not being measured.
- The timings above were taken at commit `5dfdcc79` and were not taken again. The counts from `probes/trace_scoped_grep.py` were taken on `dev` at `adc314bd`.

## What was checked

- Round 1 of the planner's review prototyped decision 1 as a path-equality lookup for fully literal arms (`reviews/scripts/round-1/r04_plans.py`, mode `d1`). It covered 72 pairs: 8 scopes (1 to 1,033 files, a file root, two file roots, three roots, overlapping roots) by 9 patterns. Every pair returned the same rows as today, line spans and match text included. The allow-list fell from 40,262 ids to 39 for `/drivers/atm`, and from 3,958 to 1 for `dcache.h`.
- `probes/trace_scoped_grep.py`, run on `dev` at `adc314bd` on SQLite, prints the statements one scoped `grep` issues from the shell line down. With the lookup swapped in, the allow-list fell from 43 ids to 4 for `/drivers/atm` and from 7 to 3 for the deep directory, and the line returned the same rows. A grep of the top-level `/src` built no allow-list as the code stands.
- The review of 2026-12-01 ran five probes at `d8832ac8`, each recorded in [the review](reviews/2026-12-01-spec-review.md). 22 literal arms each matched their own text alone. A `search` of 2 files under a 5,100-file parent answered no rows as the code stands and its one row with the lookup swapped in. Across the 481 SQLite conformance tests, 2,360 arms reached the resolver and none was a literal arm with a segment term. A grep of `/app/[slug]` built a 46-id list before and after. A lookup of live rows alone lost no row from a trash-view `grep` or `search`. On the re-read at `9d0453f2`, a `grep` of one file under a 20-file parent, with the candidate budget held at 5, answered no rows as the code stands and its one row with the lookup swapped in.

## One line

A literal path beneath a directory is found by its path, in one statement for every such path in the call, so a scoped `grep` or `search` never pays for its parent directory, and a small scope under a wide parent is no longer cut by a budget.
