# Google-Drive-scale performance benchmark report

Measured on 2026-12-16 on branch `perf/google-drive-scale-performance` (commit `b2eb80e`) against `dev` (`2959161`) on a 2-vCPU, 7.8 GiB Linux container running SQLite (WAL, `sqlite-vec`) and PostgreSQL 19 (`pgvector` 0.8).

## Corpus and enterprise permission model

Every benchmark runs serially on an otherwise idle host against a snapshot built from the Linux kernel repository (`torvalds/linux`) arranged under an enterprise hierarchy of 2,500 user home directories (`/users/u0000` through `/users/u2499`), 100 team directories across 10 divisions, and a shared `/public` tree.

Three Google-Drive-like caller profiles test the grant-scaling ladder: `gdrive_50` (3 teams, 40 single-file shares, 10 directory shares), `gdrive_250` (5 teams, 200 file shares, 50 directory shares), and `gdrive_1000` (10 teams, 800 single-file shares, 200 directory shares).

Two corpus scales were measured: `small` (6,000 indexed files, 3,910 grants, 3,000 extra edges, 60 dirty overlay files; baseline recorded at `84a28ee` in [`results/baseline_small.json`](results/baseline_small.json), final recorded at `b2eb80e` in [`results/final_small.json`](results/final_small.json)) and `medium` (22,215 indexed files — 3.70× corpus size, 22,000 target plus overlay — 3,910 grants, 8,129 edges, 200 dirty overlay files; recorded in [`results/final_medium.json`](results/final_medium.json)).

## Hard verification gates

Every optimization landed on `perf/google-drive-scale-performance` passed `--strict-gate` across all 88 `small` workloads (44 SQLite + 44 Postgres): `sql_statements <= baseline`, `control_statements <= baseline`, `bytes_retrieved <= baseline`, and bit-for-bit identical `fingerprint == baseline`, with zero hidden-row leakage and 100% SQLite line coverage across all modified modules.

## Summary scorecard (`small`: baseline `84a28ee` vs final `b2eb80e`, 88/88 PASS)

| Front | Workload | SQLite base → final (speedup) | SQLite SQL `b→c` | Postgres base → final (speedup) | Postgres SQL `b→c` | `medium` / `small` (SQ / PG) |
|---|---|---:|---:|---:|---:|---:|
| rights | `rights_cold_resolve_gdrive_50` | 14.1 → 10.7 ms (1.3×) | 9→8 | 16.5 → 13.7 ms (1.2×) | 9→8 | 1.40× / 0.92× |
| rights | `rights_cold_resolve_gdrive_250` | 26.6 → 13.6 ms (2.0×) | 9→8 | 29.3 → 15.3 ms (1.9×) | 9→8 | 1.38× / 0.96× |
| rights | `rights_cold_resolve_gdrive_1000` | 67.6 → 23.6 ms (2.9×) | 9→8 | 67.9 → 28.0 ms (2.4×) | 9→8 | 0.94× / 0.97× |
| rights | `rights_warm_reval_gdrive_1000` | 6.1 → 4.4 ms (1.4×) | 3→2 | 6.3 → 4.8 ms (1.3×) | 3→2 | 0.96× / 1.01× |
| rights | `rights_cache_thrash_1250_users` | 17,182.9 → 4,945.9 ms (3.5×) | 11,250→2,500 | 16,579.8 → 5,310.5 ms (3.1×) | 11,250→2,500 | 1.08× / 0.96× |
| rights | `rights_ls_users_gdrive_50` | 645.5 → 72.3 ms (8.9×) | 10→6 | 925.9 → 90.7 ms (10.2×) | 10→6 | 1.09× / 1.79× |
| rights | `rights_ls_users_gdrive_250` | 1,998.3 → 79.0 ms (25.3×) | 22→7 | 2,881.6 → 90.4 ms (31.9×) | 22→7 | 1.03× / 1.06× |
| rights | `rights_ls_users_gdrive_1000` | 6,411.8 → 89.0 ms (72.1×) | 68→7 | 8,867.6 → 112.5 ms (78.8×) | 68→7 | 1.13× / 0.93× |
| read | `read_single_system` | 4.3 → 2.7 ms (1.6×) | 1→1 | 4.5 → 3.4 ms (1.3×) | 1→1 | 1.46× / 1.08× |
| read | `read_single_own_gdrive_1000` | 6.5 → 3.5 ms (1.9×) | 3→2 | 6.2 → 4.6 ms (1.3×) | 3→2 | 1.33× / 1.05× |
| read | `read_single_shared_gdrive_1000` | 6.5 → 4.2 ms (1.5×) | 3→2 | 7.0 → 4.6 ms (1.5×) | 3→2 | 1.07× / 1.03× |
| read | `read_batch_50_shared_gdrive_1000` | 18.9 → 12.7 ms (1.5×) | 3→2 | 23.0 → 19.3 ms (1.2×) | 3→2 | 1.11× / 0.94× |
| read | `read_range_4kb_gdrive_1000` | 6.9 → 4.6 ms (1.5×) | 3→2 | 8.6 → 5.5 ms (1.5×) | 3→2 | 0.96× / 1.02× |
| read | `read_hidden_20_gdrive_1000` | 658.9 → 13.3 ms (49.5×) | 68→5 | 884.0 → 16.8 ms (52.7×) | 68→5 | 1.05× / 1.17× |
| write | `write_single_overwrite_gdrive_1000` | 49.2 → 31.0 ms (1.6×) | 16→12 | 59.3 → 20.3 ms (2.9×) | 16→9 | 2.85× / 1.03× |
| write | `write_single_create_gdrive_1000` | 56.8 → 33.5 ms (1.7×) | 18→15 | 51.7 → 25.9 ms (2.0×) | 18→10 | 2.65× / 0.86× |
| write | `write_batch_500_gdrive_1000` | 842.2 → 318.6 ms (2.6×) | 19→16 | 847.8 → 374.3 ms (2.3×) | 19→11 | 2.19× / 0.84× |
| write | `write_batch_1000_system` | 1,329.2 → 551.2 ms (2.4×) | 12→12 | 1,697.9 → 538.9 ms (3.2×) | 12→8 | 1.04× / 1.02× |
| index | `index_refresh_200_files` | 3,256.9 → 1,804.4 ms (1.8×) | 70→70 | 4,220.2 → 3,151.0 ms (1.3×) | 53→45 | 1.07× / 1.29× |
| index | `index_rebuild_full` | 37,729.4 → 17,577.7 ms (2.1×) | 496→361 | 29,286.0 → 15,359.3 ms (1.9×) | 291→76 | 3.33× / 2.23× |
| glob | `glob_users_root_gdrive_50` | 770.9 → 76.8 ms (10.0×) | 9→5 | 1,076.2 → 83.4 ms (12.9×) | 9→5 | 1.06× / 1.02× |
| glob | `glob_users_root_gdrive_250` | 2,203.2 → 76.0 ms (29.0×) | 21→5 | 2,969.6 → 87.3 ms (34.0×) | 21→5 | 1.13× / 1.03× |
| glob | `glob_users_root_gdrive_1000` | 6,506.7 → 86.9 ms (74.8×) | 67→5 | 8,892.3 → 104.1 ms (85.4×) | 67→5 | 1.05× / 0.93× |
| glob | `glob_users_c_files_gdrive_1000` | 45.8 → 31.5 ms (1.5×) | 3→2 | 48.7 → 37.8 ms (1.3×) | 3→2 | 1.57× / 1.37× |
| glob | `glob_all_headers_paged_gdrive_1000` | 18.0 → 12.8 ms (1.4×) | 4→2 | 32.9 → 28.1 ms (1.2×) | 4→2 | 1.03× / 0.63× |
| glob | `glob_team_scoped_gdrive_1000` | 94.5 → 59.4 ms (1.6×) | 3→2 | 100.4 → 68.3 ms (1.5×) | 3→2 | 2.45× / 2.29× |
| grep | `grep_rare_symbol_system` | 50.5 → 43.0 ms (1.2×) | 8→8 | 73.5 → 73.8 ms (1.0×) | 8→8 | 3.88× / 4.38× |
| grep | `grep_rare_symbol_gdrive_50` | 56.0 → 22.0 ms (2.5×) | 10→9 | 72.1 → 32.2 ms (2.2×) | 10→9 | 1.52× / 1.41× |
| grep | `grep_rare_symbol_gdrive_250` | 139.9 → 24.2 ms (5.8×) | 11→9 | 155.4 → 33.6 ms (4.6×) | 11→9 | 1.46× / 1.50× |
| grep | `grep_rare_symbol_gdrive_1000` | 652.9 → 30.4 ms (21.5×) | 13→9 | 469.1 → 43.4 ms (10.8×) | 13→9 | 1.49× / 1.99× |
| grep | `grep_common_token_gdrive_1000` | 745.5 → 89.4 ms (8.3×) | 13→9 | 564.1 → 167.6 ms (3.4×) | 13→9 | 2.24× / 1.81× |
| grep | `grep_scoped_team_gdrive_1000` | 633.5 → 32.2 ms (19.7×) | 15→11 | 582.5 → 35.0 ms (16.6×) | 15→11 | 1.48× / 1.63× |
| search | `search_hybrid_unscoped_system` | 139.2 → 122.0 ms (1.1×) | 13→13 | 117.5 → 107.9 ms (1.1×) | 13→13 | 2.13× / 1.95× |
| search | `search_hybrid_unscoped_gdrive_50` | 295.4 → 109.1 ms (2.7×) | 16→14 | 364.6 → 138.0 ms (2.6×) | 16→15 | 1.81× / 2.07× |
| search | `search_hybrid_unscoped_gdrive_250` | 561.7 → 120.3 ms (4.7×) | 19→14 | 970.0 → 147.7 ms (6.6×) | 19→15 | 1.73× / 1.80× |
| search | `search_hybrid_unscoped_gdrive_1000` | 2,075.9 → 153.8 ms (13.5×) | 27→14 | 2,842.1 → 187.0 ms (15.2×) | 27→15 | 1.69× / 1.82× |
| search | `search_scoped_narrow_gdrive_1000` | 1,837.7 → 90.1 ms (20.4×) | 28→15 | 2,801.9 → 119.0 ms (23.5×) | 28→15 | 2.01× / 2.17× |
| search | `search_scoped_wide_gdrive_1000` | 2,443.8 → 164.8 ms (14.8×) | 28→15 | 3,072.1 → 181.9 ms (16.9×) | 28→16 | 2.02× / 1.95× |
| search | `search_lexical_only_gdrive_1000` | 1,004.5 → 113.6 ms (8.8×) | 18→13 | 970.8 → 144.6 ms (6.7×) | 18→13 | 1.79× / 1.95× |
| traverse | `traverse_outbound_d3_gdrive_50` | 65.2 → 18.1 ms (3.6×) | 11→7 | 105.8 → 21.8 ms (4.9×) | 11→7 | 1.72× / 1.14× |
| traverse | `traverse_outbound_d3_gdrive_250` | 78.3 → 19.2 ms (4.1×) | 11→7 | 1,356.7 → 26.1 ms (52.0×) | 11→7 | 1.25× / 0.99× |
| traverse | `traverse_outbound_d3_gdrive_1000` | 122.4 → 23.4 ms (5.2×) | 11→7 | 5,151.9 → 37.1 ms (139.0×) | 11→7 | 2.25× / 0.88× |
| traverse | `traverse_neighborhood_d2_gdrive_1000` | 135.9 → 27.8 ms (4.9×) | 14→9 | 3,570.8 → 41.4 ms (86.2×) | 14→9 | 1.22× / 0.97× |
| traverse | `traverse_meet_gdrive_1000` | 81.7 → 15.9 ms (5.1×) | 8→5 | 197.6 → 22.1 ms (8.9×) | 8→5 | 1.35× / 0.95× |

## Key scaling observations across the 3.70× corpus jump (`small` → `medium`)

The `gdrive_1000` permission, root-listing, read, write, root-glob, and traverse workloads on Postgres remained flat (`0.84×–1.17×`) when total indexed files increased 3.70× from 6,000 to 22,215 (`gdrive_1000` cold rights `28.0 → 27.0 ms`, `ls /users` `112.5 → 104.9 ms`, `read_hidden_20` `16.8 → 19.7 ms`, `glob /users/*` `104.1 → 97.3 ms`, `traverse_outbound_d3` `37.1 → 32.7 ms`, `write_single_overwrite` `20.3 → 20.9 ms`), while team-scoped globs and greps grew sub-linearly in proportion to visible matches.

On SQLite `medium`, `write_single_overwrite_gdrive_1000` measured `88.5 ms` vs `31.0 ms` on `small`; direct per-statement timing showed every SQL statement remained 0.19–1.65 ms (total SQL ~9 ms), with the difference coming from OS WAL `fsync()` on the larger 450 MB cloned database file.

Three workloads scale with visible-corpus or total-corpus size and expose architectural floors that require schema or index-structure changes rather than query tuning alone:

1. **Rights and 1,000-share visible-set predicates** (`ls /users` ~89–113 ms, `glob /users/*` ~87–104 ms, `rights_cold_resolve_gdrive_1000` ~24–28 ms, `rights_cache_thrash_1250_users` ~5 s): addressed in [`specs/server-side-visible-set-and-grant-materialization.md`](specs/server-side-visible-set-and-grant-materialization.md).
2. **Multi-hop graph traversal** (`traverse_outbound_d3_gdrive_1000` ~23–37 ms across 7 SQL statements): addressed in [`specs/recursive-cte-graph-traversal.md`](specs/recursive-cte-graph-traversal.md).
3. **Rights-filtered hybrid search** (`search_hybrid_unscoped_gdrive_1000` ~154–187 ms on `small`, ~261–340 ms on `medium`): addressed in [`specs/path-ordered-chunk-ordinals-for-search.md`](specs/path-ordered-chunk-ordinals-for-search.md).
4. **Incremental and full indexing** (`index_refresh_200_files` ~3.15 s on Postgres `small` and ~4.05 s on `medium` due to ~2.5–3.4 s pgvector HNSW maintenance; initial `medium` Postgres `rebuild` took 382 s vs SQLite 108 s; `reclaim_epochs` runs full-epoch `DELETE`s): addressed in [`specs/scalable-index-refresh-and-rebuild.md`](specs/scalable-index-refresh-and-rebuild.md).
