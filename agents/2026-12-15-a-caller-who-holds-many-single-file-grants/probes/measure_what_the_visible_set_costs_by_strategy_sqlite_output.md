# The visible set by strategy, sqlite, many_grants_1m

- live lexical epochs: [1]

## N = 1000

- shipped pieces: 1001 points, 1001 opens, owner pieces 3005; bind bytes 224945

| variant | count ms | chunks join ms | visible rows | chunks, length | bind bytes | agrees |
|---|---|---|---|---|---|---|
| shipped | 187.87 | 557.8 | 1195 | (1050, 30294) | 224945 | - |
| no complement | 2.54 | 3.93 | 1195 | (1050, 30294) | 84215 | True |
| exact files | 1.6 | 2.99 | 1195 | (1050, 30294) | 26767 | True |
| grants join | 2.56 | 368.57 | 1195 | (1050, 30294) | 0 | True |
| share table | 1.78 | 367.24 | 1195 | (1050, 30294) | 43 | True |

- the cold read of the caller's 1001 grant rows (count of the `_grant_rows` shape): 0.22 ms

## N = 10000

- shipped pieces: 10001 points, 10001 opens, owner pieces 30005; bind bytes 2246185

| variant | count ms | chunks join ms | visible rows | chunks, length | bind bytes | agrees |
|---|---|---|---|---|---|---|
| shipped | 231.97 | 624.5 | 10195 | (10050, 300310) | 2246185 | - |
| no complement | 26.28 | 36.63 | 10195 | (10050, 300310) | 841055 | True |
| exact files | 16.25 | 26.9 | 10195 | (10050, 300310) | 267047 | True |
| grants join | 28.08 | 422.91 | 10195 | (10050, 300310) | 0 | True |
| share table | 15.08 | 409.52 | 10195 | (10050, 300310) | 43 | True |

- the cold read of the caller's 10001 grant rows (count of the `_grant_rows` shape): 0.38 ms

## N = 50000

- shipped pieces: 50001 points, 50001 opens, owner pieces 150005; bind bytes 11229681

| variant | count ms | chunks join ms | visible rows | chunks, length | bind bytes | agrees |
|---|---|---|---|---|---|---|
| shipped | 362.82 | 806.76 | 50195 | (50050, 1500454) | 11229681 | - |
| no complement | 102.77 | 137.41 | 50195 | (50050, 1500454) | 4204866 | True |
| exact files | 63.36 | 97.61 | 50195 | (50050, 1500454) | 1334984 | True |
| grants join | 120.2 | 561.86 | 50195 | (50050, 1500454) | 0 | True |
| share table | 57.46 | 498.5 | 50195 | (50050, 1500454) | 43 | True |

- the cold read of the caller's 50001 grant rows (count of the `_grant_rows` shape): 1.17 ms
- fetching ben's 50001 real grant rows from vfs_grants to Python: 82.2 ms

## Plans at N = 50000

### shipped

```
3 | 0 | 0 | MATERIALIZE visible
5 | 3 | 0 | COMPOUND QUERY
6 | 5 | 0 | LEFT-MOST SUBQUERY
9 | 6 | 204 | SEARCH vfs_entries USING INDEX ix_vfs_entries_everyone_path (everyone_level>?)
20 | 5 | 0 | UNION ALL
24 | 20 | 0 | SCAN pts VIRTUAL TABLE INDEX 1:
29 | 20 | 47 | SEARCH vfs_entries USING INDEX sqlite_autoindex_vfs_entries_1 (path=?)
43 | 5 | 0 | UNION ALL
47 | 43 | 0 | SCAN rng VIRTUAL TABLE INDEX 1:
52 | 43 | 164 | SEARCH vfs_entries USING INDEX sqlite_autoindex_vfs_entries_1 (path>? AND path<?)
72 | 5 | 0 | UNION ALL
76 | 72 | 0 | SCAN pts VIRTUAL TABLE INDEX 1:
81 | 72 | 47 | SEARCH vfs_entries USING INDEX sqlite_autoindex_vfs_entries_1 (path=?)
97 | 5 | 0 | UNION ALL
101 | 97 | 0 | SCAN rng VIRTUAL TABLE INDEX 1:
106 | 97 | 164 | SEARCH vfs_entries USING INDEX sqlite_autoindex_vfs_entries_1 (path>? AND path<?)
132 | 0 | 214 | SCAN visible
```

### grants join

```
3 | 0 | 0 | MATERIALIZE visible
5 | 3 | 0 | COMPOUND QUERY
6 | 5 | 0 | LEFT-MOST SUBQUERY
9 | 6 | 204 | SEARCH vfs_entries USING INDEX ix_vfs_entries_everyone_path (everyone_level>?)
20 | 5 | 0 | UNION ALL
22 | 20 | 0 | CO-ROUTINE own
24 | 22 | 0 | COMPOUND QUERY
25 | 24 | 0 | LEFT-MOST SUBQUERY
30 | 25 | 168 | SEARCH g USING INDEX sqlite_autoindex_probe_grants_1 (principal_id=?)
57 | 25 | 47 | SEARCH e USING INDEX sqlite_autoindex_vfs_entries_1 (path=?)
69 | 24 | 0 | UNION USING TEMP B-TREE
74 | 69 | 168 | SEARCH g USING INDEX sqlite_autoindex_probe_grants_1 (principal_id=?)
101 | 69 | 164 | SEARCH e USING INDEX sqlite_autoindex_vfs_entries_1 (path>? AND path<?)
120 | 24 | 0 | UNION USING TEMP B-TREE
123 | 120 | 213 | SEARCH vfs_entries USING INDEX ix_vfs_entries_owner_id (owner_id=?)
142 | 20 | 291 | SCAN own
154 | 0 | 291 | SCAN visible
```
