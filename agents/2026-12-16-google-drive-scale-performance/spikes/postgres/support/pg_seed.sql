-- Synthetic corpus for the scale spikes, written into the real vfs tables of schema 42.
-- 1,000,000 org files at depth 5, 2,500 private homes of 40 files, 50,000 public files; one lex doc per file.
-- Grants: 1,000,000 rows of 2,000 unrelated principals; a ladder of direct callers; callers whose grants are split
-- over 1 to 200 groups; a caller whose grants nest within itself and across its group; drive-style sharers.
\set ON_ERROR_STOP on
\timing on
BEGIN;
CREATE TEMP TABLE new_entries (path text COLLATE "C", kind text, owner text, lvl smallint) ON COMMIT DROP;
INSERT INTO new_entries VALUES ('/org','directory',NULL,0), ('/users','directory',NULL,0), ('/pub','directory',NULL,2);
INSERT INTO new_entries SELECT '/org/t' || lpad(t::text,2,'0'), 'directory', NULL, 0 FROM generate_series(0,9) t;
INSERT INTO new_entries SELECT '/org/t' || lpad(t::text,2,'0') || '/p' || lpad(p::text,3,'0'), 'directory', NULL, 0
  FROM generate_series(0,9) t, generate_series(0,99) p;
INSERT INTO new_entries SELECT '/org/t' || lpad(t::text,2,'0') || '/p' || lpad(p::text,3,'0') || '/d' || lpad(d::text,2,'0'), 'directory', NULL, 0
  FROM generate_series(0,9) t, generate_series(0,99) p, generate_series(0,19) d;
INSERT INTO new_entries SELECT '/org/t' || lpad(t::text,2,'0') || '/p' || lpad(p::text,3,'0') || '/d' || lpad(d::text,2,'0') || '/f' || lpad(f::text,2,'0') || '.txt', 'file', NULL, 0
  FROM generate_series(0,9) t, generate_series(0,99) p, generate_series(0,19) d, generate_series(0,49) f;
INSERT INTO new_entries SELECT '/users/u' || lpad(u::text,4,'0'), 'directory', 'u' || lpad(u::text,4,'0'), 0 FROM generate_series(0,2499) u;
INSERT INTO new_entries SELECT '/users/u' || lpad(u::text,4,'0') || '/' || s, 'directory', 'u' || lpad(u::text,4,'0'), 0
  FROM generate_series(0,2499) u, unnest(ARRAY['docs','misc','notes','src']) s;
INSERT INTO new_entries SELECT '/users/u' || lpad(u::text,4,'0') || '/' || s || '/n' || f || '.md', 'file', 'u' || lpad(u::text,4,'0'), 0
  FROM generate_series(0,2499) u, unnest(ARRAY['docs','misc','notes','src']) s, generate_series(0,9) f;
INSERT INTO new_entries SELECT '/pub/k' || lpad(k::text,2,'0'), 'directory', NULL, 2 FROM generate_series(0,49) k;
INSERT INTO new_entries SELECT '/pub/k' || lpad(k::text,2,'0') || '/w' || lpad(f::text,4,'0') || '.md', 'file', NULL, 2
  FROM generate_series(0,49) k, generate_series(0,999) f;
INSERT INTO vfs_entries (entry_id, parent_id, path, name, kind, lines, size_bytes, executable, chunked, encoded, indexable,
                         source, owner_id, everyone_level, name_generation, version, ext)
SELECT md5(n.path)::uuid,
       CASE WHEN strpos(substr(n.path, 2), '/') = 0 THEN (SELECT entry_id FROM vfs_entries WHERE path = '/')
            ELSE md5(regexp_replace(n.path, '/[^/]+$', ''))::uuid END,
       n.path, regexp_replace(n.path, '^.*/', ''), n.kind, 1, 20, false, n.kind = 'file', true, n.kind = 'file',
       'text', n.owner, n.lvl, 0, 1, CASE WHEN n.kind = 'file' THEN regexp_replace(n.path, '^.*\.', '') END
FROM new_entries n ORDER BY n.path;
INSERT INTO vfs_lex_docs (epoch, chunk_id, entry_id, dl)
SELECT 1, e.id, e.entry_id, 10 + (e.id % 90) FROM vfs_entries e WHERE e.kind = 'file';
COMMIT;

-- Grants. Every row is level 'read' unless stated.
BEGIN;
CREATE TEMP TABLE g (principal text, prefix text COLLATE "C", level text DEFAULT 'read') ON COMMIT DROP;
-- An org file by ordinal 0..999999.
CREATE FUNCTION pg_temp.orgfile(i bigint) RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT '/org/t' || lpad((i / 100000)::text,2,'0') || '/p' || lpad((i / 1000 % 100)::text,3,'0') || '/d' || lpad((i / 50 % 20)::text,2,'0')
         || '/f' || lpad((i % 50)::text,2,'0') || '.txt' $$;
-- 2,000 unrelated principals: 497 single files each, and three directories every one of them holds.
INSERT INTO g SELECT 'x' || lpad(x::text,4,'0'), pg_temp.orgfile((x::bigint * 7919 + k::bigint * 2011) % 1000000)
  FROM generate_series(0,1999) x, generate_series(0,496) k;
INSERT INTO g SELECT 'x' || lpad(x::text,4,'0'), p FROM generate_series(0,1999) x, unnest(ARRAY['/org/t00','/org/t00/p000','/org/t00/p000/d00']) p;
-- The ladder: the common directory, then single files spread evenly.
INSERT INTO g SELECT 'c' || n, '/org/t00/p000/d00' FROM unnest(ARRAY[1,10,100,1000,10000]) n;
INSERT INTO g SELECT 'c' || n, pg_temp.orgfile(1000 + k::bigint * (990000 / n)) FROM unnest(ARRAY[10,100,1000,10000]) n, generate_series(0, n - 2) k;
-- Callers whose grants are split across their groups: m<G>_<N> holds N grants over itself and G groups.
INSERT INTO g
SELECT CASE WHEN k % (gs + 1) = 0 THEN 'm' || gs || '_' || n ELSE 'group:m' || gs || '_' || n || ':' || (k % (gs + 1)) END,
       CASE WHEN k = n - 1 THEN '/org/t00/p000/d00' ELSE pg_temp.orgfile(1000 + k::bigint * (990000 / n) + 7) END
FROM (VALUES (1,10),(5,10),(30,10),(200,10),(1,1000),(5,1000),(30,1000),(200,1000),(30,10000),(200,10000)) AS v(gs, n),
     LATERAL generate_series(0, n - 1) k;
-- A caller whose grants nest: within itself, and across its group; levels differ.
INSERT INTO g VALUES ('nest','/org/t01','read'), ('nest','/org/t01/p001','read_write'), ('nest','/org/t01/p001/d01','list'),
  ('group:nest','/org/t01/p002','read'), ('group:nest','/org','list'), ('group:nest','/org/t01/p001/d01/f03.txt','read_write');
INSERT INTO g SELECT 'nest', pg_temp.orgfile(100000 + k * 199) FROM generate_series(0,499) k;
INSERT INTO g SELECT 'group:nest', pg_temp.orgfile(100000 + k * 199) FROM generate_series(0,499) k WHERE k % 2 = 0;
-- Drive-style sharers: u0010, u0011, u0012 hold 50, 250 and 1,000 single files in other users' homes.
INSERT INTO g SELECT v.who, '/users/u' || lpad((100 + k * 2)::text,4,'0') || '/docs/n' || (k % 10) || '.md'
  FROM (VALUES ('u0010',50),('u0011',250),('u0012',1000)) AS v(who, n), LATERAL generate_series(0, v.n - 1) k;
INSERT INTO vfs_grants (principal_id, path_prefix, level, granted_by, granted_at, revision)
SELECT DISTINCT ON (principal, prefix) principal, prefix, level, 'system', now(), 1 FROM g;
INSERT INTO vfs_principal_closure (member_id, ancestor_id)
SELECT 'm' || gs || '_' || n, 'group:m' || gs || '_' || n || ':' || i
FROM (VALUES (1,10),(5,10),(30,10),(200,10),(1,1000),(5,1000),(30,1000),(200,1000),(30,10000),(200,10000)) AS v(gs, n), LATERAL generate_series(1, gs) i;
INSERT INTO vfs_principal_closure VALUES ('nest','group:nest');
-- Unrelated principals sit in groups too, so the closure is not just the callers'.
INSERT INTO vfs_principal_closure SELECT 'x' || lpad(x::text,4,'0'), 'group:x' || (x % 50) FROM generate_series(0,1999) x;
COMMIT;
VACUUM (ANALYZE);
SELECT count(*) AS entries FROM vfs_entries; SELECT count(*) AS grants, count(DISTINCT principal_id) AS principals FROM vfs_grants;
SELECT pg_size_pretty(pg_relation_size('vfs_entries')) AS entries, pg_size_pretty(pg_relation_size('vfs_grants')) AS grants,
       pg_size_pretty(pg_relation_size('uq_vfs_grants_key')) AS grants_key;
