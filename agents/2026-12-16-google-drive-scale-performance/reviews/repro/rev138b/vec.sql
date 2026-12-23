\set q '''[0,0,0,0.57735026,0,0,0.57735026,0,0,-0.57735026,0,0,0,0,0,0]'''
\timing off
-- :pid and :st are passed by psql -v
-- A. plain join of the stored spans
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, SUMMARY ON)
SELECT id, distance FROM (
  SELECT c.id, c.embedding <=> :q::vector AS distance
  FROM b9.vfs_rights_spans s JOIN b9.vfs_entries e ON e.path = s.lo AND e.deleted_at IS NULL
  JOIN b9.vfs_chunks c ON c.entry_id = e.entry_id
  WHERE s.principal_id = :'pid' AND s.stamp = :st AND s.keeps_folders = 0 AND s.level_rank = 2 AND s.kind = 'pt'
    AND c.embedding IS NOT NULL AND e.chunked AND e.kind IN ('chunk','file','version')
  UNION ALL
  SELECT c.id, c.embedding <=> :q::vector
  FROM b9.vfs_rights_spans s JOIN b9.vfs_entries e ON e.path > s.lo AND e.path < s.hi AND e.deleted_at IS NULL
  JOIN b9.vfs_chunks c ON c.entry_id = e.entry_id
  WHERE s.principal_id = :'pid' AND s.stamp = :st AND s.keeps_folders = 0 AND s.level_rank = 2 AND s.kind = 'rng'
    AND c.embedding IS NOT NULL AND e.chunked AND e.kind IN ('chunk','file','version')
) u ORDER BY distance, id LIMIT 100;
-- B. join order pinned: spans drive entries through LATERAL index seeks
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, SUMMARY ON)
WITH sp AS MATERIALIZED (SELECT kind, lo, hi FROM b9.vfs_rights_spans s
   WHERE s.principal_id = :'pid' AND s.stamp = :st AND s.keeps_folders = 0 AND s.level_rank = 2)
SELECT c.id, c.embedding <=> :q::vector AS distance
FROM sp CROSS JOIN LATERAL (
   SELECT e.entry_id FROM b9.vfs_entries e WHERE sp.kind = 'pt' AND e.path = sp.lo AND e.deleted_at IS NULL
          AND e.chunked AND e.kind IN ('chunk','file','version')
   UNION ALL
   SELECT e.entry_id FROM b9.vfs_entries e WHERE sp.kind = 'rng' AND e.path > sp.lo AND e.path < sp.hi AND e.deleted_at IS NULL
          AND e.chunked AND e.kind IN ('chunk','file','version')) e
JOIN b9.vfs_chunks c ON c.entry_id = e.entry_id AND c.embedding IS NOT NULL
ORDER BY distance, c.id LIMIT 100;
