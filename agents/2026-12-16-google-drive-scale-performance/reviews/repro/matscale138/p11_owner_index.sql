-- P11: index size of (owner_id) vs (owner_id, path) at 1,000,000 rows with 1,000 owners (Postgres 16, btree dedup on).
DROP TABLE IF EXISTS ix_probe;
CREATE TABLE ix_probe (owner_id varchar(255), path varchar(1024) COLLATE "C");
INSERT INTO ix_probe SELECT 'user:first.last' || (i % 1000) || '@example.com',
  '/org/dept' || (i % 50) || '/team' || (i % 400) || '/project' || (i % 3000) || '/sub' || (i % 7) || '/document_' || i || '.txt'
FROM generate_series(1, 1000000) i;
SELECT avg(length(path)) avg_path, avg(length(owner_id)) avg_owner FROM ix_probe;
CREATE INDEX ix_probe_owner ON ix_probe (owner_id);
CREATE INDEX ix_probe_owner_path ON ix_probe (owner_id, path);
SELECT relname, pg_size_pretty(pg_relation_size(oid)) sz, pg_relation_size(oid) b FROM pg_class WHERE relname IN ('ix_probe','ix_probe_owner','ix_probe_owner_path');
DROP TABLE ix_probe;
