\timing on
CREATE TEMP TABLE tmpl AS SELECT * FROM vfs_entries WHERE path='/w/seed.md';
INSERT INTO vfs_entries (entry_id,parent_id,path,name,kind,version,body_version,content_hash,ext,lines,size_bytes,executable,chunked,encoded,indexable,indexed_epoch,source,owner_id,everyone_level,created_at,updated_at,name_generation)
SELECT gen_random_uuid(), (SELECT entry_id FROM vfs_entries WHERE path='/w' AND deleted_at IS NULL), '/w/f'||lpad(n::text,6,'0')||'.md', 'f'||lpad(n::text,6,'0')||'.md','file',1,1,t.content_hash,'md',1,10,false,true,true,true,t.indexed_epoch,'text',NULL,0,now(),now(),0
FROM generate_series(0,99999) n, tmpl t WHERE n NOT IN (17,50000,99999);
INSERT INTO vfs_entries (entry_id,parent_id,path,name,kind,lines,size_bytes,executable,chunked,encoded,indexable,source,everyone_level,created_at,updated_at,name_generation)
SELECT gen_random_uuid(), (SELECT entry_id FROM vfs_entries WHERE path='/t' AND deleted_at IS NULL), '/t/d'||lpad(n::text,4,'0'), 'd'||lpad(n::text,4,'0'),'directory',0,0,false,true,true,false,'text',0,now(),now(),0
FROM generate_series(0,999) n;
INSERT INTO vfs_entries (entry_id,parent_id,path,name,kind,version,body_version,content_hash,ext,lines,size_bytes,executable,chunked,encoded,indexable,indexed_epoch,source,owner_id,everyone_level,created_at,updated_at,name_generation)
SELECT gen_random_uuid(), d.entry_id, d.path||'/x'||lpad(n::text,3,'0')||'.md', 'x'||lpad(n::text,3,'0')||'.md','file',1,1,t.content_hash,'md',1,10,false,true,true,true,t.indexed_epoch,'text',NULL,0,now(),now(),0
FROM vfs_entries d, generate_series(0,879) n, tmpl t WHERE d.path LIKE '/t/d%' AND d.kind='directory';
ANALYZE vfs_entries;
SELECT count(*) FROM vfs_entries;
