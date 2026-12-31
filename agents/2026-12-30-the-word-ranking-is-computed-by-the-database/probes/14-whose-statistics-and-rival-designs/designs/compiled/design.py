"""Word ranking inside the server by a small C extension of vfs's own, `vfs_words`. See `notes.md`, and `ext/` for the source."""
from contest import Design

TABLES = """
create unlogged table vw_segments (segment int primary key, first_chunk int not null, last_chunk int not null, words bigint not null);
create unlogged table vw_posts (term varchar(64) collate "C" not null, first_chunk int not null, last_chunk int not null, df int not null, top real not null, data bytea not null);
alter table vw_posts alter data set storage plain;
create unlogged table vw_paths (segment int not null, last_path text collate "C" not null, data bytea not null);
alter table vw_paths alter data set storage plain;
create unlogged table vw_dead (part int primary key, n int not null, words bigint not null, data bytea not null);
"""
# A segment is written once: the base by the nightly rebuild, and a pass's own by the pass.
SEGMENT = """
insert into vw_segments select s.segment, s.first_range * 16000 + 1, max(r.range_no * 16000 + r.n), sum(r.total_dl) from segments s join ranges r on r.range_no between s.first_range and s.last_range where s.segment = {0} group by s.segment, s.first_range;
select vw_write_posts({0});
select vw_write_paths({0});
"""
KEYS = """
alter table vw_posts add primary key (term, last_chunk) include (first_chunk, df, top);
alter table vw_paths add primary key (segment, last_path);
"""

def literal(paths: list[str]) -> str:
    """An array as text. The driver's own way takes four times as long for ten thousand paths."""
    joined = '","'.join(paths)
    if "\\" in joined or joined.count('"') != 2 * max(len(paths) - 1, 0): joined = '","'.join(p.replace("\\", "\\\\").replace('"', '\\"') for p in paths)
    return f'{{"{joined}"}}' if paths else "{}"

class Compiled(Design):
    server = 20
    def build(self) -> None:
        self.run("create extension if not exists vfs_words schema public")
        self.conn.execute("set enable_seqscan = off")
        self.conn.execute(TABLES)
        for (segment,) in self.run("select segment from segments order by 1"):
            self.conn.execute(SEGMENT.format(segment))
            if segment == 0: self.conn.execute(KEYS)
        self.run("select vw_write_dead(null)")
        for t in ("vw_segments", "vw_posts", "vw_paths", "vw_dead"): self.conn.execute(f"vacuum analyze {t}")

    def search(self, terms, k, lo, hi, corpus):
        return self.conn.execute("select chunk, score from vw_search(%s, %s, %s, %s, %s, %s)", (literal(terms), k, literal(lo or []), literal(hi or []), lo is None, corpus), prepare=True).fetchall()

    def counters(self) -> str: return self.run("select vw_counters()")[0][0]
design = Compiled
