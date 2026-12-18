\set ON_ERROR_STOP 1
TRUNCATE ic.old; TRUNCATE ic.new;
CREATE TEMP TABLE src AS SELECT gen_random_uuid() s, gen_random_uuid() t, CASE WHEN g % 10 = 0 THEN 'fs' ELSE 'imports' END ty FROM generate_series(1,100000) g;
CHECKPOINT;
SELECT pg_current_wal_lsn() AS a0 \gset
INSERT INTO ic.new (source_id, target_id, edge_type, provenance) SELECT s, t, ty, 'agent' FROM src;
SELECT pg_current_wal_lsn() AS a1 \gset
CHECKPOINT;
SELECT pg_current_wal_lsn() AS b0 \gset
INSERT INTO ic.old (source_id, target_id, edge_type, provenance) SELECT s, t, ty, 'agent' FROM src;
SELECT pg_current_wal_lsn() AS b1 \gset
SELECT 'insert 100k WAL bytes, checkpoint before each' what, pg_wal_lsn_diff(:'b1', :'b0') AS old, pg_wal_lsn_diff(:'a1', :'a0') AS new;
-- single-row inserts as a file write does them (one edge per statement), 2,000 rows
CHECKPOINT;
SELECT pg_current_wal_lsn() AS c0 \gset
DO $$ BEGIN FOR i IN 1..2000 LOOP INSERT INTO ic.old (source_id, target_id, edge_type, provenance) VALUES (gen_random_uuid(), gen_random_uuid(), 'imports', 'agent'); END LOOP; END $$;
SELECT pg_current_wal_lsn() AS c1 \gset
CHECKPOINT;
SELECT pg_current_wal_lsn() AS e0 \gset
DO $$ BEGIN FOR i IN 1..2000 LOOP INSERT INTO ic.new (source_id, target_id, edge_type, provenance) VALUES (gen_random_uuid(), gen_random_uuid(), 'imports', 'agent'); END LOOP; END $$;
SELECT pg_current_wal_lsn() AS e1 \gset
SELECT 'single-row insert x2000 WAL bytes' what, pg_wal_lsn_diff(:'c1', :'c0') AS old, pg_wal_lsn_diff(:'e1', :'e0') AS new;
