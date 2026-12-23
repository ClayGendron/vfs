\timing on
\set c '''c10000'''
SELECT count(*) FROM vfs_grants g WHERE g.principal_id = :c;
SELECT count(*) FROM vfs_grants g WHERE g.principal_id = :c;
-- constructors only
SELECT count(vfs_path_range(g.path_prefix, g.path_prefix, '[]')), count(vfs_path_range(g.path_prefix || '/', g.path_prefix || '0')) FROM vfs_grants g WHERE g.principal_id = :c;
-- points only aggregate (index order)
SELECT pg_column_size(range_agg(vfs_path_range(g.path_prefix, g.path_prefix, '[]'))) FROM vfs_grants g WHERE g.principal_id = :c;
-- subtrees only aggregate
SELECT pg_column_size(range_agg(vfs_path_range(g.path_prefix || '/', g.path_prefix || '0'))) FROM vfs_grants g WHERE g.principal_id = :c;
-- both through VALUES
SELECT pg_column_size(range_agg(v.r)) FROM vfs_grants g CROSS JOIN LATERAL (VALUES (vfs_path_range(g.path_prefix, g.path_prefix, '[]')), (vfs_path_range(g.path_prefix || '/', g.path_prefix || '0'))) v(r) WHERE g.principal_id = :c;
-- both, pre-sorted by text
SELECT pg_column_size(range_agg(vfs_path_range(lo, hi, b) ORDER BY lo)) FROM (SELECT g.path_prefix::text AS lo, g.path_prefix::text AS hi, '[]' AS b FROM vfs_grants g WHERE g.principal_id = :c UNION ALL SELECT g.path_prefix || '/', g.path_prefix || '0', '[)' FROM vfs_grants g WHERE g.principal_id = :c) s;
-- array of text then multirange? jsonb for reference
SELECT pg_column_size(jsonb_object_agg(g.path_prefix, 1)) FROM vfs_grants g WHERE g.principal_id = :c;
SELECT pg_column_size(array_agg(g.path_prefix::text)) FROM vfs_grants g WHERE g.principal_id = :c;
