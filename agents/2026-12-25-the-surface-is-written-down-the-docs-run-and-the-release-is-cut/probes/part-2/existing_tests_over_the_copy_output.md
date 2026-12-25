# Existing tests run over the scratch copy that serves the owner

Each was run as `uv run python with_the_owner_served.py <node>`, on SQLite.

| Node | Outcome |
|---|---|
| `tests/models/test_models.py::TestEntryToRow`, `::TestRowMirrors` | 9 passed, 1 failed: `test_projection_covers_every_entry_owned_mirror`, whose entries have no owner |
| `tests/storage/database/test_reads.py::TestReadFamily` | 25 passed |
| `tests/storage/database/test_coherence.py` | 39 passed |
| `tests/storage/database/test_judgement_answers.py` | 3 passed |
| `tests/results/test_rows.py` | 14 passed, 1 failed: `test_each_row_holds_its_own_facts_and_no_other`, which lists the fields of a row |
| `tests/results/test_projection.py` | 23 passed |
| `tests/mcp/test_schemas.py` | 458 passed |
| `tests/mcp/test_reply.py` | stopped by its time limit on a loaded machine, no outcome |
| `tests/mcp/test_wire.py` | 49 passed, 2 failed: two lines of `cli` ended at the line's deadline exit 124; run on the untouched checkout on the same loaded machine, the same two failed |
| `tests/base/test_mount_listing.py` | 121 passed |
| `tests/shell/test_caller_rights.py` | 2 passed |
