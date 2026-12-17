EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT e.path FROM b9.vfs_entries e
WHERE e.parent_id = (SELECT entry_id FROM b9.vfs_entries WHERE path = '/common' AND deleted_at IS NULL) AND e.deleted_at IS NULL
  AND (e.everyone_level >= 1 OR e.owner_id = :'pid'
       OR EXISTS (SELECT 1 FROM b9.proto_closure c JOIN b9.proto_grants g ON g.principal_id = c.ancestor_id
                  WHERE c.member_id = :'pid' AND g.path_prefix = ANY (b9.anc(e.path)))
       OR EXISTS (SELECT 1 FROM b9.proto_closure c CROSS JOIN LATERAL (SELECT 1 FROM b9.proto_grants g WHERE g.principal_id = c.ancestor_id
                  AND g.path_prefix > e.path || '/' AND g.path_prefix < e.path || '0' LIMIT 1) r WHERE c.member_id = :'pid'))
ORDER BY e.name LIMIT 7;
