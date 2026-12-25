# Output of `part_3_what_a_prototype_answers_and_stores.py`, run on 2026-12-25 at `0b0dbfda`

## A lone surrogate

- the claim as the bundled verifier returns it: `'a\ud800b'`
- `byte_length` raises: UnicodeEncodeError; a `ValueError`: True
- counted with `surrogatepass`: 5
- `Principal` raises ValueError: `a principal name 'a\ud800b' is not one segment of a path, written as a path keeps it`

## A subclass of `str`

- given: prints `system`; kept: type `str`, prints `ada`

## A keyed `revoke` of no grant, on SQLite

- `ada.lovelace`, key `k`: vfs.not_found `Not found: no grant held by ada.lovelace` u-4821
- `ada.king`, key `k`: vfs.not_found `Not found: no grant held by ada.lovelace` u-4821; vfs.replayed `Replayed` None
- `ada.king`, key `k-2`: vfs.not_found `Not found: no grant held by ada.king` u-4821
- the second answer is the first: False; and without its last record: True
- tables whose cells hold a name as plain bytes after it (a kept answer is compressed): {}

## A keyed `revoke` of no grant, on Postgres 16

- `ada.lovelace`, key `k`: vfs.not_found `Not found: no grant held by ada.lovelace` u-4821
- `ada.king`, key `k`: vfs.not_found `Not found: no grant held by ada.lovelace` u-4821; vfs.replayed `Replayed` None
- `ada.king`, key `k-2`: vfs.not_found `Not found: no grant held by ada.king` u-4821
- the second answer is the first: False; and without its last record: True

## What the calls of the no-column test store, on a SQLite file

- the unkeyed `revoke` of no grant answers `Not found: no grant held by ada.lovelace`
- the same as a line: stdout `'status 0\n'`, stderr `'revoke: /p: warning: No such file or directory\n'`, errors ['Not found: no grant held by ada.lovelace']

| Table with a row | Rows | `u-4821` | `svc-77` | `ada.lovelace` | `bea.king` | `helper.bot` | `kept-words` | `no grant held by` |
|---|---|---|---|---|---|---|---|---|
| `vfs_audience_members` | 2 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_audiences` | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_call_subjects` | 13 | 11 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_call_writers` | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_calls` | 12 | 6 | 8 | 0 | 0 | 0 | 1 | 0 |
| `vfs_content` | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_edges` | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_entries` | 7 | 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_fresh` | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_grants` | 3 | 0 | 1 | 0 | 0 | 0 | 0 | 0 |
| `vfs_index_state` | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_kernel_meta` | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_lock` | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_meta` | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_principal_revisions` | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_rights_history` | 4 | 0 | 1 | 0 | 0 | 0 | 0 | 0 |
| `vfs_rights_history_subjects` | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_segments` | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_session_turns` | 2 | 0 | 0 | 0 | 0 | 0 | 1 | 0 |
| `vfs_sessions` | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 0 |
| `vfs_trash_history` | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 0 |
| `vfs_trash_history_entries` | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_trash_history_subjects` | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_version_subjects` | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| `vfs_versions` | 3 | 0 | 3 | 0 | 0 | 0 | 0 | 0 |

- of the tables that name a principal, empty: ['vfs_memberships', 'vfs_call_claims', 'vfs_principal_closure']
