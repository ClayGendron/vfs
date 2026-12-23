-- Chunks with a 16-dimension embedding for a slice of the spike corpus: the files under /org/t00/p00*, every public
-- file, and every home file. One chunk per file; the vector is random and seeded.
SELECT setseed(0.42);
INSERT INTO vfs_chunks (entry_id, chunk_index, line_start, line_end, content_hash, encoded, embedding, content)
SELECT e.entry_id, 0, 1, 10, NULL, false,
    (SELECT array_agg(random() - 0.5) FROM generate_series(1, 16) WHERE e.entry_id IS NOT NULL)::vector(16), 'x'
FROM vfs_entries e
WHERE e.kind = 'file' AND ((e.path > '/org/t00/p00' AND e.path < '/org/t00/p01') OR (e.path > '/pub/' AND e.path < '/pub0') OR (e.path > '/users/' AND e.path < '/users0'));
UPDATE vfs_entries SET chunked = true WHERE entry_id IN (SELECT entry_id FROM vfs_chunks);
VACUUM (ANALYZE) vfs_chunks;
VACUUM (ANALYZE) vfs_entries;
SELECT count(*) FROM vfs_chunks;
