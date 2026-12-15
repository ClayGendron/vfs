# What a batch write records today: output

Run on 2026-12-12 at `dev` `e1a5c77f` on SQLite with Python 3.13.18.

```
alice creates 3 files in one call: versions=(3, 'alice', 'live') subjects=(3, 'alice')
bob overwrites the 3 in one call: versions=(6, 'alice,bob', 'snapshot,live') subjects=(6, 'alice,bob')
bob writes the same bodies again: versions=(6, 'alice,bob', 'snapshot,live') subjects=(6, 'alice,bob')
['entry_id', 'version_number', 'payload_kind', 'content_hash', 'lines', 'size_bytes', 'actor', 'provenance', 'source_identity', 'grant_revision', 'created_at', 'source', 'lines_added', 'lines_removed', 'accepted_as_version', 'content', 'version_diff', 'data']
   (1, 'snapshot', 'alice', 'constructed')
   (2, 'live', 'bob', 'constructed')
   (1, 'snapshot', 'alice', 'constructed')
   (2, 'live', 'bob', 'constructed')
distinct created_at per call: [('alice', 1, 3), ('bob', 1, 3)]
grant_revision: [(0,)]
```
