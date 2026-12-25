Captured at `0b0dbfda` on 2026-12-25 by `timeout 120 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-5/who_builds_a_model_with_a_key_it_lacks.py`.

sources that do not parse: 8
model: constructions, of them with **
- Change: 34, 2
- Edge: 195, 1
- EdgeChange: 17, 0
- EdgeRow: 21, 2
- EmbeddingReport: 9, 0
- Entry: 2403, 3
- EntryRow: 119, 6
- Grant: 27, 1
- Grants: 54, 0
- Graph: 46, 0
- GrepHit: 26, 2
- GrepLine: 42, 0
- Maintenance: 52, 0
- Membership: 12, 1
- Node: 42, 4
- Outcome: 67, 0
- Ranking: 55, 2
- RelabelReport: 8, 0
- RenderingReport: 8, 0
- RetentionReport: 3, 0
- Row: 3, 0
- Rows: 623, 4
- Run: 148, 2
- Rungs: 10, 0
- SavedBlock: 2, 0
- SavedStream: 8, 0
- SearchHit: 39, 3
- SearchRegion: 32, 0
- VersionRow: 9, 0
- Versions: 40, 0
total: 4154, with ** 33
model_validate of a literal mapping: 32
constructions under src with **: ['src/vfs/mcp/schemas.py:95 Entry', 'src/vfs/mcp/testing.py:377 EntryRow', 'src/vfs/mcp/testing.py:807 Run', 'src/vfs/mcp/testing.py:835 Rows', 'src/vfs/mcp/testing.py:1109 Rows', 'src/vfs/results/execution.py:549 Run', 'src/vfs/rewind.py:1331 Entry', 'src/vfs/storage/backends/database/serialized.py:337 Change']
constructions that name a keyword the model lacks: 30
- tests/base/test_mount_listing.py:971 Rows(trace_token=)
- tests/base/test_session_guard.py:612 Rows(op=)
- tests/mcp/test_reply.py:254 Rows(extra_buf=)
- tests/mcp/test_reply.py:1382 Outcome(a_small, b_huge, c_small=)
- tests/mcp/test_reply.py:1633 Outcome.model_validate(x_floats:)
- tests/mcp/test_reply.py:1639 Outcome.model_validate(vfs.blocks:)
- tests/mcp/test_reply.py:1645 Outcome.model_validate(vfs.blocks:)
- tests/mcp/test_reply.py:1803 Outcome(proxy, tags, ts=)
- tests/mcp/test_schemas.py:359 Outcome(peer_extra=)
- tests/ranking/metrics.py:36 Run(name=)
- tests/results/test_execution.py:255 Rows(exit_code, fuel_used, grants, stdout=)
- tests/results/test_execution.py:651 Rows.model_validate(note, saved:)
- tests/results/test_graph.py:175 Graph(rows=)
- tests/results/test_outcome.py:106 Outcome(note=)
- tests/results/test_outcome.py:87 Outcome.model_validate(success:)
- tests/results/test_result_laws.py:503 Rows.model_validate(success:)
- tests/results/test_results.py:486 Ranking(extra_blob, extra_nested=)
- tests/results/test_results.py:514 Ranking(extra_bytes=)
- tests/results/test_results.py:533 Outcome(scalar_view=)
- tests/results/test_results.py:558 Rows(observations=)
- tests/storage/database/test_replays.py:781 Rows(bad=)
- tests/storage/database/test_replays.py:793 Rows(bad=)
- tests/storage/database/test_replays.py:797 Rows(bad=)
- tests/storage/database/test_replays.py:798 Rows(bad=)
- tests/storage/database/test_replays.py:799 Rows(bad=)
- tests/storage/database/test_replays.py:827 Rows(bad=)
- tests/storage/database/test_replays.py:657 Ranking(floats=)
- tests/storage/database/test_replays.py:659 Ranking(times=)
- tests/storage/database/test_replays.py:662 Ranking(stamp=)
- tests/storage/database/test_replays.py:670 Ranking(kept=)
