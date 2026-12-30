"""A caller whose readable set is single files spread over the whole corpus, as files owned outside any granted folder would be.

    single_files.py VERSION SCHEMA COUNT...
"""
import json, random, sys
from pathlib import Path
HERE = Path(__file__).parent; sys.path.insert(0, str(HERE.parent))
from common import ASK, Peak, asked, connect, counts, plan
version, schema = int(sys.argv[1]), sys.argv[2]
conn = connect(version, schema, work_mem="4MB"); conn.execute((HERE.parent / "07-the-whole-design" / "rank_words.sql").read_text()); folders = conn.execute("select count(*) / 10 from files where base").fetchone()[0]; rng = random.Random(7)
sample = [p for p, in conn.execute("select path from files where base and path >= '/d0000003' limit 3").fetchall()]
for count in map(int, sys.argv[3:]):
    files = sorted(f"{sample[0][:2]}{f // 10:07d}{sample[0][9:-1]}{f % 10}" for f in rng.sample(range(folders * 10), count))
    for words in (["fixed"], ["common_a", "common_b", "common_c"]):
        args = asked(words, 1000, files, [f + "\x01" for f in files])
        with Peak(version, conn) as peak: rows = conn.execute(ASK, args).fetchall()
        p = counts(plan(conn, ASK, args)); s = rows[0][2]
        print(json.dumps({"pg": version, "schema": schema, "single_files": count, "readable_chunks": s["n"], "words": len(words), "k": 1000, "ms": p["ms"], "pages": p["pages"], "temp_mb": p["temp_mb"], "backend_peak_mb": peak.mb, "ranges_visited": s["ranges_visited"]}), flush=True)
