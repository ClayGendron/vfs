# Reproduction scripts of the code reviews

Each folder is one lens of [the 2026-12-16 review](../2026-12-16-code-review.md), except `rev140`, which is the one lens of [the 2026-12-17 review of path-ordered search](../2026-12-17-code-review-path-ordered-search.md), `rev137b`, which is the one lens of [the 2026-12-17 review of the repair of the first change](../2026-12-17-code-review-repair-of-the-first-change.md), `rev138b`, which is the one lens of [the 2026-12-17 review of the repair of the stored-grants change](../2026-12-17-code-review-repair-of-the-stored-grants-change.md), and `rev138c`, which is the one lens of [the 2026-12-17 review of grants read through the closure](../2026-12-17-code-review-grants-read-through-the-closure.md). The scripts are kept as they were run. They are evidence and a starting point, not a suite: nothing runs them, and nothing lints them.

They were run from a scratch tree with four checkouts built side by side (`dev`, and the three heads the review names), one virtual environment each, against PostgreSQL 16.16 with pgvector 0.8.1 on port 15416, role `vfs`; `rev138c` also ran against PostgreSQL 17.12, 18.7 and 19.0, the images of `docker/compose.test.yml` on ports 15417 to 15419. The absolute paths and database names inside them belong to that tree and must be changed before a script is run again. A script named in the review is the one closest to the finding; a finding's figure may come from a variant of it run with other arguments.

| Folder | Lens | Head |
|---|---|---|
| `rights137` | rights compile, the visible-set statement, the rights cache | `1bc11eba` |
| `readwrite137` | read and write builders, the write gate, the ULID codec | `1bc11eba` |
| `globgrep137` | glob and grep, bind sizes, row visibility | `1bc11eba` |
| `search137` | ranked search plans and ranking parity | `1bc11eba` |
| `index137` | index build, hashing, the vector write | `1bc11eba` |
| `matsec138` | materialization: staleness, closure, parity | `39e0e731` |
| `matscale138` | materialization: cost, contention, the sweep | `39e0e731` |
| `travsec139` | traversal: differential fuzz, binds, the statement cache | `fc2cb009` |
| `travscale139` | traversal: plans, limits, index cost | `fc2cb009` |
| `remote-pg` | every verb through the latency proxy, poolers, timeouts, locks | all four |
| `lead` | the latency proxy and the sweep statement printer | all four |
| `rev140` | path-ordered search: stale numbers at scale, two-corpus exactness, owner rows, source mutants | `6f672981` |
| `rev137b` | the repair of the first change: vector statement variants, the clause fan's profile, planner-settings scope, two-corpus answers, the index pass's blocks, source mutants (`mutants.diff`) | `4b112b94` |
| `rev138b` | the repair of the stored-grants change: parity across every rights change and verb (`probe_a.py`), the interrupted writer (`probe_b.py`), a group grant over 20 to 500 members (`b8.py`), each verb's plan stored against inline (`b9.py`, with `seed.py`), source mutants (`run_mutants.sh`), the prototype of grants read through the closure (`setup.sql`, `pp.sql`, `pp2.sql`), vector statements joined to stored spans (`vec*.sql`), and two plans as found | `5d77a860` |
| `rev138c` | grants read through the closure: a randomized judge against every verb, against the base and across engines (`world.py`, `compare.py`, `diffhb.py`, `runmany.sh`), the hidden child a stopped walk misjudged (`road_order.py`), plans on four server versions at three table sizes and three states of the statistics (`plans.py`, `matrix.sh`, `matrix2.sh`, `msum.py`), the grants read as the grants and the principals grow (`scale.sh`, `scale2.sh`), reads against a paused rights change (`locks.py`), the two `glob` plans on the two snapshots (`globplan.py`), and source mutants (`mutate.py`, `mutrun.sh`) | `3fc4493e` |
| `rev139b` | the one-hop traversal statement: a randomized judge against the statement and the walk (`diff_judge.py`), the default call at a leaf, an ordinary node and a node of 100,000 edges on PostgreSQL and SQLite (`perf_build.py`, `perf_measure.py`, `perf_sqlite.py`), plans on four server versions with statistics gathered and absent (`plans_all.py`, `plan_sqlite.py`, `plans/`), the bind sweep of the gate (`gate_edge.py`), the adjacency index variants on reads and writes (`idx_trade.py`), the hub gate rows on one snapshot (`hub_gate.py`), statement text against the base past one hop (`stmt_compare.py`), the road leg at many directories (`road_dirs.py`), source mutants (`mutate.py`, `mutants.txt`) | `4e09acba` |

The latency proxy, `lead/latency_proxy.py`, stands between a client and a PostgreSQL server. It delays each direction by a set time and counts connections, round trips and bytes each way; a round trip is a client flight that follows a server flight. `python latency_proxy.py --listen 15500 --upstream 15416 --delay-ms 5 --stats-port 15501` starts it, and `python latency_proxy.py --query 15501 --reset` prints the counters as JSON and clears them.
