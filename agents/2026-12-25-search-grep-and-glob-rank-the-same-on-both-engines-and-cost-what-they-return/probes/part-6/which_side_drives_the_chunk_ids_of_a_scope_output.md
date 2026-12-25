Run on 2026-12-25, `src/` as at `0b0dbfda`, by [`which_side_drives_the_chunk_ids_of_a_scope.py`](which_side_drives_the_chunk_ids_of_a_scope.py).

# Which side drives the chunk ids of a scope
- 3000 files, as on dev: 400 rows, 60320 hundred steps; SEARCH d USING COVERING INDEX ix_vfs_lex_docs_entry (epoch=?); SEARCH e USING COVERING INDEX ix_vfs_entries_entry_id (entry_id=? AND rowid=?)
- 3000 files, driven by the ids: 400 rows, 231 hundred steps; SCAN e USING COVERING INDEX ix_vfs_entries_entry_id; SEARCH d USING COVERING INDEX ix_vfs_lex_docs_entry (epoch=? AND entry_id=?)
- 6000 files, as on dev: 400 rows, 64 hundred steps; SEARCH e USING INTEGER PRIMARY KEY (rowid=?); SEARCH d USING COVERING INDEX ix_vfs_lex_docs_entry (epoch=? AND entry_id=?)
- 6000 files, driven by the ids: 400 rows, 64 hundred steps; SEARCH e USING INTEGER PRIMARY KEY (rowid=?); SEARCH d USING COVERING INDEX ix_vfs_lex_docs_entry (epoch=? AND entry_id=?)
- 12000 files, as on dev: 400 rows, 64 hundred steps; SEARCH e USING INTEGER PRIMARY KEY (rowid=?); SEARCH d USING COVERING INDEX ix_vfs_lex_docs_entry (epoch=? AND entry_id=?)
- 12000 files, driven by the ids: 400 rows, 64 hundred steps; SEARCH e USING INTEGER PRIMARY KEY (rowid=?); SEARCH d USING COVERING INDEX ix_vfs_lex_docs_entry (epoch=? AND entry_id=?)
