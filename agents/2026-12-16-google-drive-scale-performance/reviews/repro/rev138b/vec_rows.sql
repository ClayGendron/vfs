\set q '''[0,0,0,0.57735026,0,0,0.57735026,0,0,-0.57735026,0,0,0,0,0,0]'''
\t on
\a on
-- A rows
SELECT md5(string_agg(id::text, ',' ORDER BY distance, id)) FROM (SELECT id, distance FROM (
  SELECT c.id, c.embedding <=> :q::vector AS distance FROM b9.vfs_rights_spans s JOIN b9.vfs_entries e ON e.path = s.lo AND e.deleted_at IS NULL
  JOIN b9.vfs_chunks c ON c.entry_id = e.entry_id
  WHERE s.principal_id = :'pid' AND s.stamp = :st AND s.keeps_folders = 0 AND s.level_rank = 2 AND s.kind = 'pt' AND c.embedding IS NOT NULL AND e.chunked AND e.kind IN ('chunk','file','version')
  UNION ALL
  SELECT c.id, c.embedding <=> :q::vector FROM b9.vfs_rights_spans s JOIN b9.vfs_entries e ON e.path > s.lo AND e.path < s.hi AND e.deleted_at IS NULL
  JOIN b9.vfs_chunks c ON c.entry_id = e.entry_id
  WHERE s.principal_id = :'pid' AND s.stamp = :st AND s.keeps_folders = 0 AND s.level_rank = 2 AND s.kind = 'rng' AND c.embedding IS NOT NULL AND e.chunked AND e.kind IN ('chunk','file','version')
) u ORDER BY distance, id LIMIT 100) z;
-- truth: every chunk of a visible entry, judged by EXISTS
SELECT md5(string_agg(id::text, ',' ORDER BY distance, id)) FROM (SELECT c.id, c.embedding <=> :q::vector AS distance
  FROM b9.vfs_chunks c JOIN b9.vfs_entries e ON e.entry_id = c.entry_id
  WHERE c.embedding IS NOT NULL AND e.chunked AND e.kind IN ('chunk','file','version') AND e.deleted_at IS NULL AND (
    EXISTS (SELECT 1 FROM b9.vfs_rights_spans s WHERE s.principal_id = :'pid' AND s.stamp = :st AND s.keeps_folders = 0 AND s.level_rank = 2 AND s.kind = 'pt' AND s.lo = e.path)
    OR EXISTS (SELECT 1 FROM b9.vfs_rights_spans s WHERE s.principal_id = :'pid' AND s.stamp = :st AND s.keeps_folders = 0 AND s.level_rank = 2 AND s.kind = 'rng' AND e.path > s.lo AND e.path < s.hi))
  ORDER BY distance, c.id LIMIT 100) z;
