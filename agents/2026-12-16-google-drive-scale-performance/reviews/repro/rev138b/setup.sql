-- Per-principal rows are the grants themselves: one row per (principal, prefix, level), read through the closure.
DROP TABLE IF EXISTS b9.proto_grants; DROP TABLE IF EXISTS b9.proto_closure;
CREATE TABLE b9.proto_grants (principal_id varchar(255) NOT NULL, path_prefix varchar(1024) COLLATE "C" NOT NULL, level_rank smallint NOT NULL,
  PRIMARY KEY (principal_id, path_prefix));
-- caller pX_k holds every 3rd grant directly; the rest are split between two groups it belongs to
INSERT INTO b9.proto_grants
SELECT CASE WHEN rn % 3 = 0 THEN 'p_' || g.principal_id WHEN rn % 3 = 1 THEN 'grp_a_' || g.principal_id ELSE 'grp_b_' || g.principal_id END,
       g.path_prefix, 2
FROM (SELECT principal_id, path_prefix, row_number() OVER (PARTITION BY principal_id ORDER BY path_prefix) rn FROM b9.vfs_grants WHERE principal_id IN ('g1k','g10k')) g;
-- unrelated principals so the table is not just this caller's
INSERT INTO b9.proto_grants SELECT 'other' || (i % 500), '/fill/f' || (i % 8) || '/x' || i || '.txt', 2 FROM generate_series(1, 200000) i ON CONFLICT DO NOTHING;
CREATE TABLE b9.proto_closure (member_id varchar(255), ancestor_id varchar(255), PRIMARY KEY (member_id, ancestor_id));
INSERT INTO b9.proto_closure VALUES ('p_g1k','p_g1k'),('p_g1k','grp_a_g1k'),('p_g1k','grp_b_g1k'),('p_g10k','p_g10k'),('p_g10k','grp_a_g10k'),('p_g10k','grp_b_g10k');
CREATE OR REPLACE FUNCTION b9.anc(p text) RETURNS text[] LANGUAGE sql IMMUTABLE AS $$
  SELECT array_agg(substr(p, 1, i - 1)) || p FROM generate_series(2, length(p)) i WHERE substr(p, i, 1) = '/' $$;
ANALYZE b9.proto_grants; ANALYZE b9.proto_closure;
