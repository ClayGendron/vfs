-- P1: grep candidate filter for one caller in two groups: the files under /common it may read
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT e.path FROM b9.vfs_entries e
WHERE e.path > '/common/' AND e.path < '/common0' AND e.deleted_at IS NULL AND e.kind = 'file'
  AND (e.everyone_level >= 2 OR e.owner_id = :'pid' OR EXISTS (
       SELECT 1 FROM b9.proto_closure c JOIN b9.proto_grants g ON g.principal_id = c.ancestor_id
       WHERE c.member_id = :'pid' AND g.level_rank >= 2 AND g.path_prefix = ANY (b9.anc(e.path))));
-- P2: one ls page of /common: admitted children, and hidden children a grant lies beneath (the road)
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT e.path FROM b9.vfs_entries e
WHERE e.parent_id = (SELECT entry_id FROM b9.vfs_entries WHERE path = '/common' AND deleted_at IS NULL) AND e.deleted_at IS NULL
  AND (e.everyone_level >= 1 OR e.owner_id = :'pid' OR EXISTS (
       SELECT 1 FROM b9.proto_closure c JOIN b9.proto_grants g ON g.principal_id = c.ancestor_id
       WHERE c.member_id = :'pid' AND (g.path_prefix = ANY (b9.anc(e.path)) OR (g.path_prefix > e.path || '/' AND g.path_prefix < e.path || '0'))))
ORDER BY e.name LIMIT 7;
-- P3: the visible-corpus aggregate for lexical search: driven from the closure's grants, each entry once
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
WITH vis AS (
  SELECT e.entry_id FROM b9.proto_closure c JOIN b9.proto_grants g ON g.principal_id = c.ancestor_id
  CROSS JOIN LATERAL (SELECT e.entry_id FROM b9.vfs_entries e WHERE e.deleted_at IS NULL AND e.everyone_level < 2
                      AND (e.path = g.path_prefix OR (e.path > g.path_prefix || '/' AND e.path < g.path_prefix || '0'))) e
  WHERE c.member_id = :'pid' AND g.level_rank >= 2
  UNION SELECT e.entry_id FROM b9.vfs_entries e WHERE e.everyone_level >= 2 AND e.deleted_at IS NULL)
SELECT count(*), coalesce(sum(d.dl), 0) FROM vis JOIN b9.vfs_lex_docs d ON d.entry_id = vis.entry_id;
