# Which index each branch of a page seeks, and the rows it visits

The output of [which_index_each_branch_seeks.py](which_index_each_branch_seeks.py), run on 2026-12-25 at `0b0dbfda`. Postgres is 16.16 and SQLite is 3.55.0. On Postgres the work is entry rows visited, a bitmap's counted once. On SQLite it is steps, to the nearest 20. A call is a page of 11 rows unless it says whole. The word `young` is a store analyzed when it held its folders alone, `before` one analyzed before its deletes, and `after` one analyzed last.

## Postgres, the keys the part decides

| holds | statistics | key | caller | call | rows | visited, small store | visited, large store | indexes read, large store |
|---|---|---|---|---|---|---|---|---|
| one folder | never | expression | system | tree / | 11 | 11 | 11 | live_path |
| one folder | never | expression | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | never | expression | ann | tree / | 11 | 45 | 45 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | never | expression | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path |
| one folder | never | expression | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | never | expression | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path |
| one folder | never | expression | ann | tree /, a hole at /hole | 11 | 146 | 2046 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | never | expression | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | never | expression | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | never | expression | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | never | expression | ann | tree / max_depth=2 | 11 | 118 | 2018 | live_depth_path |
| one folder | never | expression | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | never | expression | system | tree /open, whole | 4001 | 201 | 4001 | live_path |
| one folder | never | expression | ann | tree /own, whole | 2000 | 100 | 2000 | live_everyone_path live_owner_path |
| one folder | never | expression | ann | tree /, whole | 10024 | 524 | 10048 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | young | expression | system | tree / | 11 | 11 | 11 | live_path |
| one folder | young | expression | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | young | expression | ann | tree / | 11 | 45 | 45 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | young | expression | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path |
| one folder | young | expression | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | young | expression | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path |
| one folder | young | expression | ann | tree /, a hole at /hole | 11 | 146 | 2046 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | young | expression | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | young | expression | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | young | expression | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | young | expression | ann | tree / max_depth=2 | 11 | 118 | 2018 | live_depth_path |
| one folder | young | expression | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | young | expression | system | tree /open, whole | 4001 | 1028 | 20028 | Seq Scan |
| one folder | young | expression | ann | tree /own, whole | 2000 | 6168 | 120168 | Seq Scan |
| one folder | young | expression | ann | tree /, whole | 10024 | 6269 | 242337 | Seq Scan live_path uq_vfs_entries_path_generation |
| one folder | before | expression | system | tree / | 11 | 11 | 11 | live_path |
| one folder | before | expression | system | tree /open max_depth=1 | 11 | 102 | 12 | live_depth_path |
| one folder | before | expression | ann | tree / | 11 | 45 | 45 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | before | expression | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path |
| one folder | before | expression | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | before | expression | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path |
| one folder | before | expression | ann | tree /, a hole at /hole | 11 | 146 | 2046 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | before | expression | ann | tree /open max_depth=1 | 11 | 102 | 12 | live_depth_path |
| one folder | before | expression | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | before | expression | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | before | expression | ann | tree / max_depth=2 | 11 | 528 | 2018 | live_depth_path |
| one folder | before | expression | ann | tree /own max_depth=1 | 11 | 101 | 12 | live_depth_path |
| one folder | before | expression | system | tree /open, whole | 4001 | 1028 | 4001 | Bitmap Heap Scan live_path |
| one folder | before | expression | ann | tree /own, whole | 2000 | 100 | 2000 | Bitmap Heap Scan live_everyone_path live_owner_path |
| one folder | before | expression | ann | tree /, whole | 10024 | 524 | 10048 | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | after | expression | system | tree / | 11 | 11 | 11 | live_path |
| one folder | after | expression | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | after | expression | ann | tree / | 11 | 45 | 45 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | after | expression | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path |
| one folder | after | expression | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | after | expression | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path |
| one folder | after | expression | ann | tree /, a hole at /hole | 11 | 146 | 2046 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | after | expression | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | after | expression | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | after | expression | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | after | expression | ann | tree / max_depth=2 | 11 | 118 | 2018 | live_depth_path |
| one folder | after | expression | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | after | expression | system | tree /open, whole | 4001 | 201 | 4001 | Bitmap Heap Scan live_path |
| one folder | after | expression | ann | tree /own, whole | 2000 | 100 | 2000 | Bitmap Heap Scan live_everyone_path live_owner_path |
| one folder | after | expression | ann | tree /, whole | 10024 | 524 | 10048 | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | never | expression | system | tree / | 11 | 11 | 11 | live_path |
| five files | never | expression | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| five files | never | expression | ann | tree / | 11 | 38 | 38 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | never | expression | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path |
| five files | never | expression | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | never | expression | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path |
| five files | never | expression | ann | tree /, a hole at /hole | 11 | 139 | 2039 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | never | expression | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| five files | never | expression | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | never | expression | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | never | expression | ann | tree / max_depth=2 | 11 | 123 | 2023 | live_depth_path |
| five files | never | expression | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| five files | never | expression | system | tree /open, whole | 4001 | 201 | 4001 | live_path |
| five files | never | expression | ann | tree /own, whole | 2000 | 100 | 2000 | live_everyone_path live_owner_path |
| five files | never | expression | ann | tree /, whole | 8028 | 428 | 8028 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | young | expression | system | tree / | 11 | 11 | 11 | live_path |
| five files | young | expression | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| five files | young | expression | ann | tree / | 11 | 38 | 38 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | young | expression | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path |
| five files | young | expression | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | young | expression | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path |
| five files | young | expression | ann | tree /, a hole at /hole | 11 | 139 | 2039 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | young | expression | ann | tree /open max_depth=1 | 11 | 102 | 12 | live_depth_path |
| five files | young | expression | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | young | expression | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | young | expression | ann | tree / max_depth=2 | 11 | 433 | 2023 | live_depth_path |
| five files | young | expression | ann | tree /own max_depth=1 | 11 | 101 | 12 | live_depth_path |
| five files | young | expression | system | tree /open, whole | 4001 | 401 | 8001 | Bitmap Heap Scan uq_vfs_entries_path_generation |
| five files | young | expression | ann | tree /own, whole | 2000 | 5688 | 2000 | Bitmap Heap Scan live_everyone_path live_owner_path |
| five files | young | expression | ann | tree /, whole | 8028 | 5693 | 8028 | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | before | expression | system | tree / | 11 | 11 | 11 | live_path |
| five files | before | expression | system | tree /open max_depth=1 | 11 | 102 | 12 | live_depth_path |
| five files | before | expression | ann | tree / | 11 | 38 | 38 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | before | expression | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path |
| five files | before | expression | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | before | expression | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path |
| five files | before | expression | ann | tree /, a hole at /hole | 11 | 139 | 2039 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | before | expression | ann | tree /open max_depth=1 | 11 | 102 | 12 | live_depth_path |
| five files | before | expression | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | before | expression | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | before | expression | ann | tree / max_depth=2 | 11 | 433 | 2023 | live_depth_path |
| five files | before | expression | ann | tree /own max_depth=1 | 11 | 101 | 12 | live_depth_path |
| five files | before | expression | system | tree /open, whole | 4001 | 948 | 18288 | Seq Scan |
| five files | before | expression | ann | tree /own, whole | 2000 | 100 | 2000 | Bitmap Heap Scan live_everyone_path live_owner_path |
| five files | before | expression | ann | tree /, whole | 8028 | 428 | 8028 | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | after | expression | system | tree / | 11 | 11 | 11 | live_path |
| five files | after | expression | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| five files | after | expression | ann | tree / | 11 | 38 | 38 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | after | expression | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path |
| five files | after | expression | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | after | expression | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path |
| five files | after | expression | ann | tree /, a hole at /hole | 11 | 139 | 2039 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | after | expression | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| five files | after | expression | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | after | expression | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | after | expression | ann | tree / max_depth=2 | 11 | 123 | 2023 | live_depth_path |
| five files | after | expression | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| five files | after | expression | system | tree /open, whole | 4001 | 201 | 4001 | Bitmap Heap Scan live_path |
| five files | after | expression | ann | tree /own, whole | 2000 | 100 | 2000 | Bitmap Heap Scan live_everyone_path live_owner_path |
| five files | after | expression | ann | tree /, whole | 8028 | 428 | 8028 | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| forty folders | never | expression | system | tree / | 11 | 11 | 11 | live_path |
| forty folders | never | expression | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | never | expression | ann | tree / | 11 | 193 | 513 | live_everyone_path live_owner_path live_path |
| forty folders | never | expression | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path live_path |
| forty folders | never | expression | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | never | expression | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path live_path |
| forty folders | never | expression | ann | tree /, a hole at /hole | 11 | 294 | 2514 | live_everyone_path live_owner_path live_path |
| forty folders | never | expression | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | never | expression | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | never | expression | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | never | expression | ann | tree / max_depth=2 | 11 | 118 | 2018 | live_depth_path |
| forty folders | never | expression | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | never | expression | system | tree /open, whole | 4001 | 201 | 4001 | live_path |
| forty folders | never | expression | ann | tree /own, whole | 2000 | 100 | 2000 | live_everyone_path live_owner_path live_path |
| forty folders | never | expression | ann | tree /, whole | 10063 | 583 | 10166 | live_everyone_path live_owner_path live_path |
| forty folders | young | expression | system | tree / | 11 | 11 | 11 | live_path |
| forty folders | young | expression | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | young | expression | ann | tree / | 11 | 193 | 513 | live_everyone_path live_owner_path live_path |
| forty folders | young | expression | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path live_path |
| forty folders | young | expression | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | young | expression | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path live_path |
| forty folders | young | expression | ann | tree /, a hole at /hole | 11 | 294 | 2514 | live_everyone_path live_owner_path live_path |
| forty folders | young | expression | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | young | expression | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | young | expression | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | young | expression | ann | tree / max_depth=2 | 11 | 118 | 2018 | live_depth_path |
| forty folders | young | expression | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | young | expression | system | tree /open, whole | 4001 | 201 | 4001 | live_path |
| forty folders | young | expression | ann | tree /own, whole | 2000 | 100 | 2000 | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| forty folders | young | expression | ann | tree /, whole | 10063 | 583 | 10166 | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| forty folders | before | expression | system | tree / | 11 | 11 | 11 | live_path |
| forty folders | before | expression | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | before | expression | ann | tree / | 11 | 193 | 513 | live_everyone_path live_owner_path live_path |
| forty folders | before | expression | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path live_path |
| forty folders | before | expression | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | before | expression | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path live_path |
| forty folders | before | expression | ann | tree /, a hole at /hole | 11 | 294 | 2514 | live_everyone_path live_owner_path live_path |
| forty folders | before | expression | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | before | expression | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | before | expression | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | before | expression | ann | tree / max_depth=2 | 11 | 118 | 2018 | live_depth_path |
| forty folders | before | expression | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | before | expression | system | tree /open, whole | 4001 | 1048 | 4001 | Bitmap Heap Scan live_path |
| forty folders | before | expression | ann | tree /own, whole | 2000 | 100 | 2000 | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| forty folders | before | expression | ann | tree /, whole | 10063 | 583 | 10166 | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| forty folders | after | expression | system | tree / | 11 | 11 | 11 | live_path |
| forty folders | after | expression | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | after | expression | ann | tree / | 11 | 193 | 513 | live_everyone_path live_owner_path live_path |
| forty folders | after | expression | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path live_path |
| forty folders | after | expression | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | after | expression | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path live_path |
| forty folders | after | expression | ann | tree /, a hole at /hole | 11 | 294 | 2514 | live_everyone_path live_owner_path live_path |
| forty folders | after | expression | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | after | expression | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | after | expression | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | after | expression | ann | tree / max_depth=2 | 11 | 118 | 2018 | live_depth_path |
| forty folders | after | expression | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | after | expression | system | tree /open, whole | 4001 | 201 | 4001 | Bitmap Heap Scan live_path |
| forty folders | after | expression | ann | tree /own, whole | 2000 | 100 | 2000 | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| forty folders | after | expression | ann | tree /, whole | 10063 | 583 | 10166 | Bitmap Heap Scan live_everyone_path live_owner_path live_path |

## Postgres, the trial with the generation in the middle of the key

| holds | statistics | key | caller | call | rows | visited, small store | visited, large store | indexes read, large store |
|---|---|---|---|---|---|---|---|---|
| one folder | never | generation | system | tree / | 11 | 11 | 11 | live_path |
| one folder | never | generation | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | never | generation | ann | tree / | 11 | 45 | 45 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | never | generation | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path |
| one folder | never | generation | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | never | generation | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path |
| one folder | never | generation | ann | tree /, a hole at /hole | 11 | 146 | 2046 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | never | generation | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | never | generation | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | never | generation | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | never | generation | ann | tree / max_depth=2 | 11 | 118 | 2018 | live_depth_path |
| one folder | never | generation | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | never | generation | system | tree /open, whole | 4001 | 201 | 4001 | live_path |
| one folder | never | generation | ann | tree /own, whole | 2000 | 100 | 2000 | live_everyone_path live_owner_path |
| one folder | never | generation | ann | tree /, whole | 10024 | 524 | 10048 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | young | generation | system | tree / | 11 | 11 | 11 | live_path |
| one folder | young | generation | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | young | generation | ann | tree / | 11 | 234 | 4034 | everyone_path live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | young | generation | ann | tree /open | 11 | 211 | 4011 | everyone_path live_everyone_path live_owner_path |
| one folder | young | generation | ann | tree /own | 11 | 211 | 4011 | everyone_path live_everyone_path live_owner_path |
| one folder | young | generation | ann | tree / after /open/f00090.txt | 11 | 220 | 4022 | everyone_path live_everyone_path live_owner_path |
| one folder | young | generation | ann | tree /, a hole at /hole | 11 | 335 | 6035 | everyone_path live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | young | generation | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | young | generation | ann | tree /own, a hole at /hole | 11 | 211 | 4011 | everyone_path live_everyone_path live_owner_path |
| one folder | young | generation | ann | tree /z | 11 | 211 | 4011 | everyone_path live_everyone_path live_owner_path |
| one folder | young | generation | ann | tree / max_depth=2 | 11 | 118 | 2018 | live_depth_path |
| one folder | young | generation | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | young | generation | system | tree /open, whole | 4001 | 1028 | 20028 | Seq Scan |
| one folder | young | generation | ann | tree /own, whole | 2000 | 300 | 6000 | everyone_path live_everyone_path live_owner_path |
| one folder | young | generation | ann | tree /, whole | 10024 | 624 | 16048 | everyone_path live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | before | generation | system | tree / | 11 | 11 | 11 | live_path |
| one folder | before | generation | system | tree /open max_depth=1 | 11 | 102 | 12 | live_depth_path |
| one folder | before | generation | ann | tree / | 11 | 45 | 45 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | before | generation | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path |
| one folder | before | generation | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | before | generation | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path |
| one folder | before | generation | ann | tree /, a hole at /hole | 11 | 146 | 2046 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | before | generation | ann | tree /open max_depth=1 | 11 | 102 | 12 | live_depth_path |
| one folder | before | generation | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | before | generation | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | before | generation | ann | tree / max_depth=2 | 11 | 528 | 2018 | live_depth_path |
| one folder | before | generation | ann | tree /own max_depth=1 | 11 | 101 | 12 | live_depth_path |
| one folder | before | generation | system | tree /open, whole | 4001 | 1028 | 4001 | Bitmap Heap Scan live_path |
| one folder | before | generation | ann | tree /own, whole | 2000 | 300 | 6000 | Bitmap Heap Scan everyone_path live_everyone_path live_owner_path |
| one folder | before | generation | ann | tree /, whole | 10024 | 624 | 16048 | Bitmap Heap Scan everyone_path live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | after | generation | system | tree / | 11 | 11 | 11 | live_path |
| one folder | after | generation | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | after | generation | ann | tree / | 11 | 45 | 45 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | after | generation | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path |
| one folder | after | generation | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | after | generation | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path |
| one folder | after | generation | ann | tree /, a hole at /hole | 11 | 146 | 2046 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| one folder | after | generation | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | after | generation | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | after | generation | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path |
| one folder | after | generation | ann | tree / max_depth=2 | 11 | 118 | 2018 | live_depth_path |
| one folder | after | generation | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| one folder | after | generation | system | tree /open, whole | 4001 | 201 | 4001 | Bitmap Heap Scan live_path |
| one folder | after | generation | ann | tree /own, whole | 2000 | 100 | 2000 | Bitmap Heap Scan live_everyone_path live_owner_path |
| one folder | after | generation | ann | tree /, whole | 10024 | 524 | 10048 | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | never | generation | system | tree / | 11 | 11 | 11 | live_path |
| five files | never | generation | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| five files | never | generation | ann | tree / | 11 | 38 | 38 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | never | generation | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path |
| five files | never | generation | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | never | generation | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path |
| five files | never | generation | ann | tree /, a hole at /hole | 11 | 139 | 2039 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | never | generation | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| five files | never | generation | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | never | generation | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | never | generation | ann | tree / max_depth=2 | 11 | 123 | 2023 | live_depth_path |
| five files | never | generation | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| five files | never | generation | system | tree /open, whole | 4001 | 201 | 4001 | live_path |
| five files | never | generation | ann | tree /own, whole | 2000 | 100 | 2000 | live_everyone_path live_owner_path |
| five files | never | generation | ann | tree /, whole | 8028 | 428 | 8028 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | young | generation | system | tree / | 11 | 11 | 11 | live_path |
| five files | young | generation | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| five files | young | generation | ann | tree / | 11 | 227 | 4027 | everyone_path live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | young | generation | ann | tree /open | 11 | 211 | 4011 | everyone_path live_everyone_path live_owner_path |
| five files | young | generation | ann | tree /own | 11 | 211 | 4011 | everyone_path live_everyone_path live_owner_path |
| five files | young | generation | ann | tree / after /open/f00090.txt | 11 | 220 | 4022 | everyone_path live_everyone_path live_owner_path |
| five files | young | generation | ann | tree /, a hole at /hole | 11 | 328 | 6028 | everyone_path live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | young | generation | ann | tree /open max_depth=1 | 11 | 102 | 12 | live_depth_path |
| five files | young | generation | ann | tree /own, a hole at /hole | 11 | 211 | 4011 | everyone_path live_everyone_path live_owner_path |
| five files | young | generation | ann | tree /z | 11 | 211 | 4011 | everyone_path live_everyone_path live_owner_path |
| five files | young | generation | ann | tree / max_depth=2 | 11 | 433 | 2023 | live_depth_path |
| five files | young | generation | ann | tree /own max_depth=1 | 11 | 101 | 12 | live_depth_path |
| five files | young | generation | system | tree /open, whole | 4001 | 401 | 8001 | Bitmap Heap Scan uq_vfs_entries_path_generation |
| five files | young | generation | ann | tree /own, whole | 2000 | 300 | 6000 | everyone_path live_everyone_path live_owner_path |
| five files | young | generation | ann | tree /, whole | 8028 | 528 | 10028 | everyone_path live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | before | generation | system | tree / | 11 | 11 | 11 | live_path |
| five files | before | generation | system | tree /open max_depth=1 | 11 | 102 | 12 | live_depth_path |
| five files | before | generation | ann | tree / | 11 | 38 | 38 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | before | generation | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path |
| five files | before | generation | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | before | generation | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path |
| five files | before | generation | ann | tree /, a hole at /hole | 11 | 139 | 2039 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | before | generation | ann | tree /open max_depth=1 | 11 | 102 | 12 | live_depth_path |
| five files | before | generation | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | before | generation | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | before | generation | ann | tree / max_depth=2 | 11 | 433 | 2023 | live_depth_path |
| five files | before | generation | ann | tree /own max_depth=1 | 11 | 101 | 12 | live_depth_path |
| five files | before | generation | system | tree /open, whole | 4001 | 948 | 18288 | Seq Scan |
| five files | before | generation | ann | tree /own, whole | 2000 | 300 | 6000 | Bitmap Heap Scan everyone_path live_everyone_path live_owner_path |
| five files | before | generation | ann | tree /, whole | 8028 | 528 | 10028 | Bitmap Heap Scan everyone_path live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | after | generation | system | tree / | 11 | 11 | 11 | live_path |
| five files | after | generation | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| five files | after | generation | ann | tree / | 11 | 38 | 38 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | after | generation | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path |
| five files | after | generation | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | after | generation | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path |
| five files | after | generation | ann | tree /, a hole at /hole | 11 | 139 | 2039 | live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| five files | after | generation | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| five files | after | generation | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | after | generation | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path |
| five files | after | generation | ann | tree / max_depth=2 | 11 | 123 | 2023 | live_depth_path |
| five files | after | generation | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| five files | after | generation | system | tree /open, whole | 4001 | 201 | 4001 | Bitmap Heap Scan live_path |
| five files | after | generation | ann | tree /own, whole | 2000 | 100 | 2000 | Bitmap Heap Scan live_everyone_path live_owner_path |
| five files | after | generation | ann | tree /, whole | 8028 | 428 | 8028 | Bitmap Heap Scan live_everyone_path live_owner_path live_path uq_vfs_entries_path_generation |
| forty folders | never | generation | system | tree / | 11 | 11 | 11 | live_path |
| forty folders | never | generation | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | never | generation | ann | tree / | 11 | 193 | 513 | live_everyone_path live_owner_path live_path |
| forty folders | never | generation | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path live_path |
| forty folders | never | generation | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | never | generation | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path live_path |
| forty folders | never | generation | ann | tree /, a hole at /hole | 11 | 294 | 2514 | live_everyone_path live_owner_path live_path |
| forty folders | never | generation | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | never | generation | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | never | generation | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | never | generation | ann | tree / max_depth=2 | 11 | 118 | 2018 | live_depth_path |
| forty folders | never | generation | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | never | generation | system | tree /open, whole | 4001 | 201 | 4001 | live_path |
| forty folders | never | generation | ann | tree /own, whole | 2000 | 100 | 2000 | live_everyone_path live_owner_path live_path |
| forty folders | never | generation | ann | tree /, whole | 10063 | 583 | 10166 | live_everyone_path live_owner_path live_path |
| forty folders | young | generation | system | tree / | 11 | 11 | 11 | live_path |
| forty folders | young | generation | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | young | generation | ann | tree / | 11 | 382 | 4502 | everyone_path live_everyone_path live_owner_path live_path |
| forty folders | young | generation | ann | tree /open | 11 | 211 | 4011 | everyone_path live_everyone_path live_owner_path live_path |
| forty folders | young | generation | ann | tree /own | 11 | 211 | 4011 | everyone_path live_everyone_path live_owner_path live_path |
| forty folders | young | generation | ann | tree / after /open/f00090.txt | 11 | 220 | 4022 | everyone_path live_everyone_path live_owner_path live_path |
| forty folders | young | generation | ann | tree /, a hole at /hole | 11 | 483 | 2514 | live_everyone_path live_owner_path live_path |
| forty folders | young | generation | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | young | generation | ann | tree /own, a hole at /hole | 11 | 211 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | young | generation | ann | tree /z | 11 | 211 | 4011 | everyone_path live_everyone_path live_owner_path live_path |
| forty folders | young | generation | ann | tree / max_depth=2 | 11 | 118 | 2018 | live_depth_path |
| forty folders | young | generation | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | young | generation | system | tree /open, whole | 4001 | 201 | 4001 | live_path |
| forty folders | young | generation | ann | tree /own, whole | 2000 | 300 | 6000 | everyone_path live_everyone_path live_owner_path live_path |
| forty folders | young | generation | ann | tree /, whole | 10063 | 683 | 16166 | everyone_path live_everyone_path live_owner_path live_path |
| forty folders | before | generation | system | tree / | 11 | 11 | 11 | live_path |
| forty folders | before | generation | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | before | generation | ann | tree / | 11 | 193 | 513 | live_everyone_path live_owner_path live_path |
| forty folders | before | generation | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path live_path |
| forty folders | before | generation | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | before | generation | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path live_path |
| forty folders | before | generation | ann | tree /, a hole at /hole | 11 | 294 | 2514 | live_everyone_path live_owner_path live_path |
| forty folders | before | generation | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | before | generation | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | before | generation | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | before | generation | ann | tree / max_depth=2 | 11 | 118 | 2018 | live_depth_path |
| forty folders | before | generation | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | before | generation | system | tree /open, whole | 4001 | 1048 | 4001 | Bitmap Heap Scan live_path |
| forty folders | before | generation | ann | tree /own, whole | 2000 | 300 | 6000 | Bitmap Heap Scan everyone_path live_everyone_path live_owner_path live_path |
| forty folders | before | generation | ann | tree /, whole | 10063 | 683 | 16166 | Bitmap Heap Scan everyone_path live_everyone_path live_owner_path live_path |
| forty folders | after | generation | system | tree / | 11 | 11 | 11 | live_path |
| forty folders | after | generation | system | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | after | generation | ann | tree / | 11 | 193 | 513 | live_everyone_path live_owner_path live_path |
| forty folders | after | generation | ann | tree /open | 11 | 22 | 22 | live_everyone_path live_owner_path live_path |
| forty folders | after | generation | ann | tree /own | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | after | generation | ann | tree / after /open/f00090.txt | 11 | 20 | 22 | live_everyone_path live_owner_path live_path |
| forty folders | after | generation | ann | tree /, a hole at /hole | 11 | 294 | 2514 | live_everyone_path live_owner_path live_path |
| forty folders | after | generation | ann | tree /open max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | after | generation | ann | tree /own, a hole at /hole | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | after | generation | ann | tree /z | 11 | 11 | 11 | live_everyone_path live_owner_path live_path |
| forty folders | after | generation | ann | tree / max_depth=2 | 11 | 118 | 2018 | live_depth_path |
| forty folders | after | generation | ann | tree /own max_depth=1 | 11 | 12 | 12 | live_depth_path |
| forty folders | after | generation | system | tree /open, whole | 4001 | 201 | 4001 | Bitmap Heap Scan live_path |
| forty folders | after | generation | ann | tree /own, whole | 2000 | 100 | 2000 | Bitmap Heap Scan live_everyone_path live_owner_path live_path |
| forty folders | after | generation | ann | tree /, whole | 10063 | 583 | 10166 | Bitmap Heap Scan live_everyone_path live_owner_path live_path |

## SQLite, the keys the part decides

| holds | statistics | key | caller | call | rows | visited, small store | visited, large store | indexes read, large store |
|---|---|---|---|---|---|---|---|---|
| one folder | never | expression | system | tree / | 11 | 660 | 660 |  |
| one folder | never | expression | system | tree /open max_depth=1 | 11 | 720 | 720 |  |
| one folder | never | expression | ann | tree / | 11 | 2340 | 2340 |  |
| one folder | never | expression | ann | tree /open | 11 | 1320 | 1320 |  |
| one folder | never | expression | ann | tree /own | 11 | 960 | 960 |  |
| one folder | never | expression | ann | tree / after /open/f00090.txt | 11 | 1180 | 1260 |  |
| one folder | never | expression | ann | tree /, a hole at /hole | 11 | 7480 | 89180 |  |
| one folder | never | expression | ann | tree /open max_depth=1 | 11 | 440 | 440 |  |
| one folder | never | expression | ann | tree /own, a hole at /hole | 11 | 1100 | 1100 |  |
| one folder | never | expression | ann | tree /z | 11 | 840 | 840 |  |
| one folder | never | expression | ann | tree / max_depth=2 | 11 | 2640 | 40640 |  |
| one folder | never | expression | ann | tree /own max_depth=1 | 11 | 420 | 420 |  |
| one folder | never | expression | system | tree /open, whole | 4001 | 5620 | 104420 |  |
| one folder | never | expression | ann | tree /own, whole | 2000 | 5320 | 100320 |  |
| one folder | never | expression | ann | tree /, whole | 10024 | 32460 | 610920 |  |
| one folder | after | expression | system | tree / | 11 | 1060 | 1060 |  |
| one folder | after | expression | system | tree /open max_depth=1 | 11 | 1100 | 1100 |  |
| one folder | after | expression | ann | tree / | 11 | 2500 | 2500 |  |
| one folder | after | expression | ann | tree /open | 11 | 1480 | 1480 |  |
| one folder | after | expression | ann | tree /own | 11 | 1120 | 1120 |  |
| one folder | after | expression | ann | tree / after /open/f00090.txt | 11 | 1260 | 1340 |  |
| one folder | after | expression | ann | tree /, a hole at /hole | 11 | 7720 | 89420 |  |
| one folder | after | expression | ann | tree /open max_depth=1 | 11 | 480 | 480 |  |
| one folder | after | expression | ann | tree /own, a hole at /hole | 11 | 1300 | 1300 |  |
| one folder | after | expression | ann | tree /z | 11 | 920 | 920 |  |
| one folder | after | expression | ann | tree / max_depth=2 | 11 | 2700 | 40700 |  |
| one folder | after | expression | ann | tree /own max_depth=1 | 11 | 420 | 420 |  |
| one folder | after | expression | system | tree /open, whole | 4001 | 5660 | 104460 |  |
| one folder | after | expression | ann | tree /own, whole | 2000 | 5400 | 100400 |  |
| one folder | after | expression | ann | tree /, whole | 10024 | 32540 | 611080 |  |
| five files | never | expression | system | tree / | 11 | 680 | 680 |  |
| five files | never | expression | system | tree /open max_depth=1 | 11 | 740 | 740 |  |
| five files | never | expression | ann | tree / | 11 | 2600 | 2600 |  |
| five files | never | expression | ann | tree /open | 11 | 1320 | 1320 |  |
| five files | never | expression | ann | tree /own | 11 | 960 | 960 |  |
| five files | never | expression | ann | tree / after /open/f00090.txt | 11 | 1180 | 1260 |  |
| five files | never | expression | ann | tree /, a hole at /hole | 11 | 7800 | 89500 |  |
| five files | never | expression | ann | tree /open max_depth=1 | 11 | 620 | 620 |  |
| five files | never | expression | ann | tree /own, a hole at /hole | 11 | 1100 | 1100 |  |
| five files | never | expression | ann | tree /z | 11 | 840 | 840 |  |
| five files | never | expression | ann | tree / max_depth=2 | 11 | 3920 | 57120 |  |
| five files | never | expression | ann | tree /own max_depth=1 | 11 | 600 | 600 |  |
| five files | never | expression | system | tree /open, whole | 4001 | 5680 | 104460 |  |
| five files | never | expression | ann | tree /own, whole | 2000 | 5320 | 100320 |  |
| five files | never | expression | ann | tree /, whole | 8028 | 30840 | 562840 |  |
| five files | after | expression | system | tree / | 11 | 1140 | 1140 |  |
| five files | after | expression | system | tree /open max_depth=1 | 11 | 1180 | 1180 |  |
| five files | after | expression | ann | tree / | 11 | 2760 | 2760 |  |
| five files | after | expression | ann | tree /open | 11 | 1480 | 1480 |  |
| five files | after | expression | ann | tree /own | 11 | 1120 | 1120 |  |
| five files | after | expression | ann | tree / after /open/f00090.txt | 11 | 1260 | 1340 |  |
| five files | after | expression | ann | tree /, a hole at /hole | 11 | 8000 | 89700 |  |
| five files | after | expression | ann | tree /open max_depth=1 | 11 | 660 | 660 |  |
| five files | after | expression | ann | tree /own, a hole at /hole | 11 | 1300 | 1300 |  |
| five files | after | expression | ann | tree /z | 11 | 920 | 920 |  |
| five files | after | expression | ann | tree / max_depth=2 | 11 | 3980 | 57180 |  |
| five files | after | expression | ann | tree /own max_depth=1 | 11 | 600 | 600 |  |
| five files | after | expression | system | tree /open, whole | 4001 | 5700 | 104500 |  |
| five files | after | expression | ann | tree /own, whole | 2000 | 5400 | 100400 |  |
| five files | after | expression | ann | tree /, whole | 8028 | 30920 | 562920 |  |
| forty folders | never | expression | system | tree / | 11 | 660 | 660 |  |
| forty folders | never | expression | system | tree /open max_depth=1 | 11 | 700 | 700 |  |
| forty folders | never | expression | ann | tree / | 11 | 8020 | 20020 |  |
| forty folders | never | expression | ann | tree /open | 11 | 1480 | 1320 |  |
| forty folders | never | expression | ann | tree /own | 11 | 1120 | 960 |  |
| forty folders | never | expression | ann | tree / after /open/f00090.txt | 11 | 1260 | 1260 |  |
| forty folders | never | expression | ann | tree /, a hole at /hole | 11 | 13240 | 106900 |  |
| forty folders | never | expression | ann | tree /open max_depth=1 | 11 | 400 | 400 |  |
| forty folders | never | expression | ann | tree /own, a hole at /hole | 11 | 1300 | 1100 |  |
| forty folders | never | expression | ann | tree /z | 11 | 920 | 840 |  |
| forty folders | never | expression | ann | tree / max_depth=2 | 11 | 7800 | 129400 |  |
| forty folders | never | expression | ann | tree /own max_depth=1 | 11 | 380 | 380 |  |
| forty folders | never | expression | system | tree /open, whole | 4001 | 5600 | 104420 |  |
| forty folders | never | expression | ann | tree /own, whole | 2000 | 5400 | 100320 |  |
| forty folders | never | expression | ann | tree /, whole | 10063 | 40980 | 718460 |  |
| forty folders | after | expression | system | tree / | 11 | 1080 | 1060 |  |
| forty folders | after | expression | system | tree /open max_depth=1 | 11 | 1100 | 1100 |  |
| forty folders | after | expression | ann | tree / | 11 | 8020 | 20180 |  |
| forty folders | after | expression | ann | tree /open | 11 | 1480 | 1480 |  |
| forty folders | after | expression | ann | tree /own | 11 | 1120 | 1120 |  |
| forty folders | after | expression | ann | tree / after /open/f00090.txt | 11 | 1260 | 1340 |  |
| forty folders | after | expression | ann | tree /, a hole at /hole | 11 | 13240 | 107100 |  |
| forty folders | after | expression | ann | tree /open max_depth=1 | 11 | 440 | 440 |  |
| forty folders | after | expression | ann | tree /own, a hole at /hole | 11 | 1300 | 1300 |  |
| forty folders | after | expression | ann | tree /z | 11 | 920 | 920 |  |
| forty folders | after | expression | ann | tree / max_depth=2 | 11 | 7860 | 129460 |  |
| forty folders | after | expression | ann | tree /own max_depth=1 | 11 | 380 | 380 |  |
| forty folders | after | expression | system | tree /open, whole | 4001 | 5660 | 104460 |  |
| forty folders | after | expression | ann | tree /own, whole | 2000 | 5400 | 100400 |  |
| forty folders | after | expression | ann | tree /, whole | 10063 | 40980 | 718620 |  |
