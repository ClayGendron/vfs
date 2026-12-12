-- Companion fixtures for the captured vfs SQL.
CREATE TABLE vfs_entries (
    entry_id integer PRIMARY KEY, path text COLLATE "C" NOT NULL, kind text NOT NULL,
    chunked boolean NOT NULL, deleted_at timestamp, everyone_level smallint NOT NULL, owner_id text,
    content_hash text, created_at timestamp, executable boolean NOT NULL, ext text, mime_type text,
    name text, render_status text, size_bytes int, source text, updated_at timestamp, version bigint
);
INSERT INTO vfs_entries (entry_id,path,kind,chunked,everyone_level,executable,ext,name,size_bytes,source,version)
SELECT entry_id, (CASE WHEN bucket<1 THEN '/v/v/v/v'
                 WHEN bucket<10 THEN '/v/v/v'
                 WHEN bucket<100 THEN '/v/v'
                 WHEN bucket<500 THEN '/v' ELSE '/h' END) || '/' || CAST(entry_id AS text) || '.txt',
       kind, chunked, 0, false, 'txt', CAST(entry_id AS text) || '.txt', 4096, 'text', 1 FROM entries;
CREATE UNIQUE INDEX entry_path ON vfs_entries(path);
CREATE INDEX entry_owner ON vfs_entries(owner_id);
CREATE INDEX entry_level ON vfs_entries(everyone_level, path);
CREATE INDEX entry_kind ON vfs_entries(kind);
CREATE VIEW vfs_chunks AS SELECT * FROM chunks;
ANALYZE vfs_entries;
