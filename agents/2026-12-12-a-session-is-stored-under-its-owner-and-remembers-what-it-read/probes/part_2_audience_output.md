# Part 2: what the statements for an audience and a session do on each engine

Run on 2026-12-13 against `dev` at `63e83d8d`, by [the probe beside this page](part_2_what_the_audience_and_session_statements_do_on_each_engine.py), on SQLite 3.53.1 and on Postgres 16.16 at READ COMMITTED. "Waited" means a lock timeout of half a second fired; "did not wait" means the statement returned inside it. The Postgres plans were read on 200,000 audiences of two members and 400,000 session rows after `ANALYZE`. [The earlier probe](part_2_what_the_rows_statements_do_on_each_engine.py) and [its output](part_2_output.md) ran the mark, the markers and the `FOR KEY SHARE` read when the owner column was named `owner_key`; those statements are unchanged but for the column.

- **SQLite: an insert of an audience that returns its key gives:** [(2,)]
- **SQLite: the first insert of a session of audience:1 writes:** 1 row
- **SQLite: a second insert of the same owner id and id writes:** 0 rows
- **SQLite: the same id under the principal ann writes:** 1 row
- **SQLite: found by the people ann and bob and the id:** [(1, 'audience:1', 1)]
- **SQLite: found by the people ann, bob and cy and the id:** []
- **SQLite: the plan of the read by people and id:** SEARCH a USING COVERING INDEX ix_vfs_audiences_digest (member_digest=?); SEARCH s USING INDEX ix_vfs_sessions_audience (audience_key=? AND id=?)
- **SQLite: the plan of the read by one principal and id:** SEARCH vfs_sessions USING COVERING INDEX sqlite_autoindex_vfs_sessions_1 (owner_id=? AND id=?)
- **SQLite: the plan of the oldest audience of a set:** SEARCH vfs_audiences USING COVERING INDEX ix_vfs_audiences_digest (member_digest=?)
- **SQLite: the plan of the check for one id in two audiences of one set:** SEARCH other USING INDEX ix_vfs_sessions_audience (audience_key=?); LIST SUBQUERY 1; SEARCH vfs_audiences USING COVERING INDEX ix_vfs_audiences_digest (member_digest=?); SEARCH mine USING COVERING INDEX ix_vfs_sessions_audience (audience_key=? AND id=?)
- **SQLite: the plan of the check against the one member's own sessions:** SEARCH mine USING COVERING INDEX ix_vfs_sessions_audience (audience_key=?); SEARCH other USING COVERING INDEX sqlite_autoindex_vfs_sessions_1 (owner_id=? AND id=?)
- **SQLite: the plan of a page of a person's own sessions:** SEARCH vfs_sessions USING INDEX ix_vfs_sessions_owner (owner_id=? AND session_key>?)
- **SQLite: the plan of a page of the sessions of a person's audiences:** SEARCH m USING COVERING INDEX ix_vfs_audience_members_principal (principal_id=?); SEARCH s USING INDEX ix_vfs_sessions_audience (audience_key=?); USE TEMP B-TREE FOR ORDER BY
- **SQLite: the plan of the read for any session of an audience:** SEARCH vfs_sessions USING COVERING INDEX ix_vfs_sessions_audience (audience_key=?)
- **SQLite: the check against ann's own sessions when audience:1 would shrink to ann:** [('thread-42',)]
- **Postgres: server:** 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1)
- **Postgres: two first calls of one set with no serialization point, each read:** [] and [], and left 2 audiences
- **Postgres: an insert of an audience that returns its key gives:** [(3,)]
- **Postgres: a second transaction that asks for the same set's point while the first holds it:** waited
- **Postgres: a transaction that asks for another set's point meanwhile:** did not wait
- **Postgres: a plain read of the audiences meanwhile:** did not wait, and read []
- **Postgres: after the first commits, the second takes the point and reads the oldest audience of the set:** [(3,)]
- **Postgres: the plan of the read by people and id:** ->  Nested Loop; ->  Index Only Scan using ix_vfs_audiences_digest on vfs_audiences a; ->  Index Scan using ix_vfs_sessions_audience on vfs_sessions s
- **Postgres: the plan of the read by one principal and id:** Index Scan using uq_vfs_sessions_owner_id on vfs_sessions
- **Postgres: the plan of the oldest audience of a set:** ->  Index Only Scan using ix_vfs_audiences_digest on vfs_audiences
- **Postgres: the plan of the check for one id in two audiences of one set:** ->  Nested Loop; ->  Nested Loop; ->  Index Only Scan using ix_vfs_audiences_digest on vfs_audiences; ->  Index Scan using ix_vfs_sessions_audience on vfs_sessions other; ->  Index Only Scan using ix_vfs_sessions_audience on vfs_sessions mine
- **Postgres: the plan of the check against the one member's own sessions:** ->  Nested Loop; ->  Index Only Scan using ix_vfs_sessions_audience on vfs_sessions mine; ->  Index Only Scan using uq_vfs_sessions_owner_id on vfs_sessions other
- **Postgres: the plan of a page of a person's own sessions:** ->  Index Scan using ix_vfs_sessions_owner on vfs_sessions
- **Postgres: the plan of a page of the sessions of a person's audiences:** ->  Nested Loop; ->  Index Only Scan using ix_vfs_audience_members_principal on vfs_audience_members m; ->  Index Scan using ix_vfs_sessions_audience on vfs_sessions s
- **Postgres: the plan of the read for any session of an audience:** ->  Index Only Scan using ix_vfs_sessions_audience on vfs_sessions
- **Postgres: sessions of the audiences of the person u7, which the page of that leg sorts:** 200
