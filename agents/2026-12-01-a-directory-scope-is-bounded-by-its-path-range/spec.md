# A directory scope is bounded by its path range

A draft, written on 2026-12-01 from what the build of [a scoped grep finds its root by path](../2026-11-21-a-scoped-grep-finds-its-root-by-path/spec.md) left as it is, and from decision 2 of [the grep planner](../2026-11-21-grep-query-planner/spec.md). The facts were read or run on `dev` at `f115f05a`. It is not reviewed, and nothing is built. It serves no roadmap story.

## The outcome wanted

A `grep` or a `search` scoped to a directory pays for what that directory holds, whatever the directory is called, wherever it sits and whatever else in the tree shares its name. That covers three scopes the path lookup for a literal arm does not reach: a directory at the top level, a directory whose name occurs elsewhere, and a directory whose path holds a pattern character.

## Builds on

- [A scoped grep finds its root by path](../2026-11-21-a-scoped-grep-finds-its-root-by-path/spec.md), built on the branch `a-scoped-grep-finds-its-root-by-path`. It resolves a root's own literal arm by path equality and leaves the root's `root/**` arm on the segment table.
- [The grep planner](../2026-11-21-grep-query-planner/spec.md), a draft, not built. Its decision 2 bounds a root scope by `path > :root || '/' AND path < :root || '0'` together with `path = :root`, exact under bytewise collation because `/` sorts just before `0`. This spec is that decision cut out to land on its own, as the planner's decisions 0 and 1 were.
- [Postgres reads a subtree by its range](../2026-11-21-postgres-reads-a-subtree-by-its-range/spec.md), a draft, not built. It makes the range spelling the rule for a subtree read on Postgres, where a bound prefix `LIKE` scans the table under a generic plan.
- `src/vfs/storage/backends/database/ranges.py`, which already spells a scope as open ranges on `path` for other verbs.

## The problem

Each was run. The first two are from `probes/trace_scoped_grep.py` in the scoped grep's work directory, on SQLite at `adc314bd`. The third is from that spec's review, at `d8832ac8`.

- **A top-level directory builds no allow-list.** A grep of `/src` sends the literal `/src`, which has no directory above it and so no segment term. One arm with no segment term voids the channel (`src/vfs/storage/backends/database/pathterms.py:105-123`, `:188`), and the call runs with no allow-list. The scoped grep spec leaves this as it is, by its decision 2.
- **A directory name that occurs elsewhere admits every directory of that name.** The arm `/src/**` has the one term `src`, and the segment table holds names with no position. With a top-level `/src` of 2 files beside a `src` in each of 20 packages, that arm returns 22 rows.
- **A root whose path holds `*`, `?`, `[`, `]`, `{` or `}` pays for its parent.** `escape_glob` writes each as a one-member class, so neither of the root's arms is literal and both lose the root's own name as a term. A grep of `/app/[slug]`, 2 files beside 41 others under `/app`, builds a 46-id allow-list.
- **The allow-list is held in memory at the size of the scope.** The docstring of `pathterms.py` records about 103 MB and 5.5 s at a 1,000,000-entry scope, and names pushing the bound into the candidate fetch as the direction.

At the reference deployment a directory holds a median of 2 files and the tree holds 10,000,000. A repository of packages, each with a `src` and a `tests`, is the shape in which one name occurs thousands of times.

## Decisions to make

1. **Where the range is applied.** It can resolve to entry ids, as the segment arm does today, which keeps the allow-list's shape and its memory profile and is the smaller change. Or it can be a predicate in the statements that nominate and fetch, which holds no list and is the direction the docstring names. The planner's decisions 3 to 6 build on a bounded probe of the range, which is the second shape.
2. **Which scopes take the range.** The planner's decision 2 takes it when a scope's arms are exactly `**`. A scope with other arms composes each root with each arm, and whether a composed pattern's literal prefix bounds a range is not decided anywhere.
3. **What becomes of a top-level literal.** With the range in place a top-level root no longer needs its literal arm to be bounded by segments. Whether the channel then stops being void for a top-level scope is the choice the scoped grep spec's decision 2 put off, and it needs the run that spec lists as not checked: a large top-level directory with a list and with none.
4. **Roots beneath roots.** The planner reduces roots to their maximal elements first. Whether that reduction lives here or stays with the planner follows from decision 1.
5. **Order against the Postgres range spec.** Both make the range the rule for a subtree. One lands first and the other builds on its spelling.

## Tests

Not decided. Each scope in The problem becomes a counted test through the public `grep` and `search`: a top-level directory, a name that occurs in 20 other directories, and a root with a bracket in its name, each admitting its own entries and its root and no other. A parity test compares each call with the bound and with the bound void, under the budgets, as the scoped grep spec's decision 4 does. The contract in `tests/support/storage_contract.py` carries one case so that the Postgres leg reaches the range.

## Scope

In: the allow-list's `root/**` arms for a root scope, in `pathterms.py` and `scope.py`, and wherever decision 1 puts the predicate. Out: the probe, the four plans and the cost model of the grep planner, and the gram plan's reading of a pattern.

## Not checked

- Postgres. No leg was run and no plan was read.
- What a call with no allow-list costs beside one with a list, on a large top-level directory.
- Whether `glob`, which builds no allow-list, pays for a scope's parent by another path.
- How often a root's path holds a pattern character. `/app/[slug]` is the common spelling of a route directory in several web frameworks, and no corpus was measured.

## One line

A directory scope is found by the range of paths beneath it, so its cost is its own size at the top level, under a repeated name and with any character in its name.
