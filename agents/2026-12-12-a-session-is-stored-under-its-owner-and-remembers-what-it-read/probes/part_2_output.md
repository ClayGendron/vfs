# Part 2: what the row's statements do on each engine

Run on 2026-12-12 against `dev` at `e1a5c77f`, by [the probe beside this page](part_2_what_the_rows_statements_do_on_each_engine.py), on SQLite 3.53.1 and on Postgres 16.16 at READ COMMITTED. "Waited" means a lock timeout of half a second fired; "did not wait" means the statement returned inside it. The Postgres plans were read on 200,000 session rows and 200,000 subject rows after `ANALYZE`.

- **SQLite: a list of two pairs is sent as:** `SELECT vfs_sessions.session_key FROM vfs_sessions WHERE (vfs_sessions.owner_key, vfs_sessions.id) IN (VALUES (?, ?), (?, ?))`
- **Postgres: a list of two pairs is sent as:** `SELECT vfs_sessions.session_key FROM vfs_sessions WHERE (vfs_sessions.owner_key, vfs_sessions.id) IN ((%(param_1_1_1)s, %(param_1_1_2)s), (%(param_1_2_1)s, %(param_1_2_2)s))`
- **SQLite: the first insert of an owner and an id writes:** 1 row
- **SQLite: a second insert of the same owner and id writes:** 0 rows
- **SQLite: the same id under another owner writes:** 1 row
- **SQLite: the mark returns the key:** [(1,)]
- **SQLite: an insert of the freed name writes:** 1 row
- **SQLite: a second mark of the name returns:** [(4,)]
- **SQLite: markers of one owner standing together, each with a null id:** 2
- **SQLite: keys after the highest row was deleted and one more inserted:** [1, 3, 5]
- **SQLite: rows found by two pairs:** [(5,), (3,)]
- **SQLite: the plan of the read by pairs:** SEARCH vfs_sessions USING COVERING INDEX sqlite_autoindex_vfs_sessions_1 (owner_key=? AND id=?); LIST SUBQUERY 4; SCAN 2-ROW VALUES CLAUSE
- **SQLite: the plan of a page of one owner:** SEARCH vfs_sessions USING INDEX ix_vfs_sessions_owner (owner_key=? AND session_key>?)
- **SQLite: the plan of a page of one subject:** SEARCH j USING COVERING INDEX ix_vfs_session_subjects_principal (principal_id=? AND session_key>?); SEARCH s USING INTEGER PRIMARY KEY (rowid=?)
- **SQLite: the plan of the mark of expired rows:** SEARCH vfs_sessions USING INTEGER PRIMARY KEY (rowid=?); LIST SUBQUERY 1; SEARCH vfs_sessions USING INDEX ix_vfs_sessions_last_used_at (last_used_at<?)
- **Postgres: server:** 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1)
- **Postgres: the first insert of an owner and an id writes:** 1 row
- **Postgres: a second insert of the same owner and id writes:** 0 rows
- **Postgres: the same id under another owner writes:** 1 row
- **Postgres: a rival insert of a name whose first insert is not committed:** waited: the lock timeout fired
- **Postgres: the rival insert once the first committed:** did not wait; rows 0
- **Postgres: a transaction reads the row FOR KEY SHARE and gets:** [(1,)]
- **Postgres: a second FOR KEY SHARE of the row meanwhile:** did not wait; rows 1, returned [(1,)]
- **Postgres: a touch of the row meanwhile:** did not wait; rows 1
- **Postgres: the mark of the row meanwhile:** waited: the lock timeout fired
- **Postgres: the mark once that transaction committed:** did not wait; rows 1, returned [(1,)]
- **Postgres: a FOR KEY SHARE read of a row whose mark is not committed:** waited: the lock timeout fired
- **Postgres: a plain read of that row meanwhile:** did not wait; rows 1, returned [(7,)]
- **Postgres: the FOR KEY SHARE read once the mark committed:** did not wait; rows 0, returned []
- **Postgres: an insert of the freed name writes:** 1 row
- **Postgres: markers of one owner standing together, each with a null id:** 2
- **Postgres: the plan of the read by pairs:** Bitmap Heap Scan on vfs_sessions; BitmapOr; Bitmap Index Scan on ix_vfs_sessions_owner; Bitmap Index Scan on ix_vfs_sessions_owner
- **Postgres: the plan of a page of one owner:** Limit; Index Scan using ix_vfs_sessions_owner on vfs_sessions
- **Postgres: the plan of a page of one subject:** Limit; Nested Loop; Index Only Scan using ix_vfs_session_subjects_principal on vfs_session_subjects j; Index Scan using vfs_sessions_pkey on vfs_sessions s
- **Postgres: the plan of the mark of expired rows:** Update on vfs_sessions; Nested Loop Semi Join; Index Scan using ix_vfs_sessions_last_used_at on vfs_sessions; Subquery Scan on "ANY_subquery"; Limit; Index Scan using ix_vfs_sessions_last_used_at on vfs_sessions vfs_sessions_1
