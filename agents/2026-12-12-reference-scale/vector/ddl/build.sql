-- Run in an empty scratch database with pgvector installed.
-- psql -X -v ON_ERROR_STOP=1 -v workers=1 -v mem=2000MB -v scale=10000000 -v dims=8 -v sandbox=vec10m -f build.sql
\timing on
CREATE SCHEMA :"sandbox";
SET search_path TO :"sandbox", public;
SET maintenance_work_mem TO :'mem';
SET max_parallel_maintenance_workers TO :workers;
SELECT setseed(0.314159265);
CREATE UNLOGGED TABLE entries(
    entry_id integer PRIMARY KEY,
    bucket int NOT NULL,
    chunked boolean NOT NULL DEFAULT true,
    deleted_at timestamp,
    kind text NOT NULL DEFAULT 'file'
);
INSERT INTO entries (entry_id, bucket)
SELECT i, i % 1000 FROM generate_series(0, :scale / 10 - 1) AS i;
CREATE INDEX entry_rights ON entries (bucket, entry_id);
CREATE UNLOGGED TABLE chunks(
    id integer NOT NULL,
    entry_id integer NOT NULL,
    embedding vector(:dims) NOT NULL
);
-- Ten independent vectors per entry. Reference the outer row to regenerate every array.
INSERT INTO chunks
SELECT i, i/10, l2_normalize(ARRAY(
    SELECT (random()*2 - 1)::real
    FROM generate_series(1,:dims + (i % 1))
)::vector)
FROM generate_series(0,:scale - 1) AS i;
CREATE INDEX chunk_owner ON chunks(entry_id);
ANALYZE entries;
ANALYZE chunks;
SELECT count(*) FROM chunks;
SELECT count(DISTINCT embedding::text) FROM chunks WHERE id<10000;
CREATE INDEX ix_vfs_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops);
SELECT relname, pg_relation_size(oid) AS bytes FROM pg_class
WHERE relnamespace = :'sandbox'::regnamespace ORDER BY relname;
