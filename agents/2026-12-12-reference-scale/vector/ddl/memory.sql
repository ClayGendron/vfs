-- Direct copy keeps the embeddings and grants fixed across two 10M graph builds.
\timing on
CREATE SCHEMA vecmem;
SET search_path TO vecmem, public;
SET max_parallel_workers_per_gather TO 0;
SET max_parallel_maintenance_workers TO 0;
SET maintenance_work_mem TO '7500MB';
CREATE UNLOGGED TABLE chunks (LIKE vec10m.chunks);
INSERT INTO chunks SELECT * FROM vec10m.chunks ORDER BY id;
CREATE INDEX chunk_owner ON chunks(entry_id);
CREATE VIEW vfs_entries AS SELECT * FROM vec10m.vfs_entries;
CREATE VIEW vfs_chunks AS SELECT * FROM chunks;
ANALYZE chunks;
SELECT count(*),min(id),max(id) FROM chunks;
CREATE INDEX ix_vfs_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops);
SELECT relname, pg_relation_size(oid) AS bytes FROM pg_class
WHERE relnamespace = 'vecmem'::regnamespace ORDER BY relname;
