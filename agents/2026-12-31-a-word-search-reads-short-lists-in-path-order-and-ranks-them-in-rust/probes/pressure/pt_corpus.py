"""Writes a corpus of our own as the harness's source tables, so the unchanged `kernel` and `ranges` both run on it.
chunks: list of files, each (path, [ (dl, {term: tf}) ... ]) in path order; one base segment."""
import json, math, sys, psycopg, contest
from collections import defaultdict
TABLES = (contest.HERE.parent / "07-the-whole-design/tables.sql").read_text()
def write(schema, files):
    c = psycopg.connect("postgresql://vfs:vfs@127.0.0.1:15418/vfs", autocommit=True); c.execute(f"drop schema if exists {schema} cascade; drop schema if exists kernel__{schema} cascade; drop schema if exists ranges__{schema} cascade; create schema {schema}; set search_path = {schema}, public"); c.execute(TABLES)
    flat = [k for _, ks in files for k in ks]; n = len(flat); R = 16000; post = defaultdict(list)
    for i, (dl, w) in enumerate(flat):
        for t, tf in w.items(): post[t].append((i + 1, tf, dl))
    c.execute("insert into segments values (0, 0, %s)", ((n - 1) // R,)); no = 1; wb = 0
    with c.cursor().copy("copy ranges from stdin") as o:
        for r in range(0, n, R): p = [x[0] for x in flat[r:r + R]]; o.write(f"{r // R}\t{len(p)}\t{sum(p)}\t[{','.join(map(str, p + [0] * (R - len(p))))}]\n")
    with c.cursor().copy("copy files from stdin") as o:
        for path, ks in files: w = sum(x[0] for x in ks); o.write(f"t\t{path}\t{no}\t{no + len(ks) - 1}\t{wb}\t{w}\n"); no += len(ks); wb += w
    pack = lambda tf, dl: math.ceil(tf / (tf + 0.3 + 0.9 * dl / 256) * 4095) * 4096 + min(tf, 4095)      # as from-index packs it, under its pivot of 256
    with c.cursor().copy("copy heavy from stdin") as o:
        for t, ps in post.items():
            by = defaultdict(list)
            for p in ps: by[(p[0] - 1) // R].append(p)
            for r, v in by.items(): top = max(pack(tf, dl) for _, tf, dl in v); o.write(f"{t}\t{r}\t{len(v)}\t{top}\t{{{','.join(f'{(i - 1) % R + 1}:{pack(tf, dl)}' for i, tf, dl in v)}}}/{R}\n")
    for t in ("segments", "ranges", "heavy", "light", "dead", "files"): c.execute(f"vacuum analyze {t}")
    c.execute("create table corpus_statistics (chunks bigint, words bigint); create table corpus_words (term varchar(64) collate \"C\" primary key, df bigint)")
    c.execute("insert into corpus_statistics values (%s, %s)", (n, sum(x[0] for x in flat)))
    with c.cursor().copy("copy corpus_words from stdin") as o:
        for t, v in post.items(): o.write(f"{t}\t{len(v)}\n")
    for d in ("kernel", "ranges"): print(json.dumps(contest.built(d, schema)), flush=True)
