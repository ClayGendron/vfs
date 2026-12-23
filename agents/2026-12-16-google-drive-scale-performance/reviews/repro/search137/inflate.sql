\timing on
CREATE TEMP TABLE src AS SELECT * FROM vfs_entries WHERE kind='file' AND path NOT LIKE '/pub/%';
CREATE TEMP TABLE m AS SELECT s.entry_id AS old, gen_random_uuid() AS new, k,
  CASE WHEN s.path LIKE '/wide/%' THEN '/wide/c' || k || substr(s.path, 6) ELSE '/c' || k || s.path END AS npath
  FROM src s, generate_series(1, :K) k;
INSERT INTO vfs_entries (entry_id, parent_id, path, name, kind, version, body_version, content_hash, mime_type, ext, lines, size_bytes,
  executable, chunked, encoded, indexable, indexed_epoch, chunk_source_hash, chunk_generation, source, owner_id, everyone_level,
  created_at, updated_at, name_generation)
SELECT m.new, NULL, m.npath, s.name, s.kind, s.version, s.body_version, s.content_hash, s.mime_type, s.ext, s.lines, s.size_bytes,
  s.executable, s.chunked, s.encoded, s.indexable, s.indexed_epoch, s.chunk_source_hash, s.chunk_generation, s.source, s.owner_id,
  s.everyone_level, s.created_at, s.updated_at, 0
FROM m JOIN src s ON s.entry_id = m.old;
INSERT INTO vfs_lex_docs (epoch, chunk_id, entry_id, dl)
SELECT d.epoch, d.chunk_id + 10000000::bigint * m.k, m.new, d.dl FROM vfs_lex_docs d JOIN m ON m.old = d.entry_id;
ANALYZE;
SELECT count(*) FROM vfs_entries; SELECT count(*) FROM vfs_lex_docs;
SELECT count(*) FILTER (WHERE path LIKE '/wide/%') AS wide FROM vfs_entries;
