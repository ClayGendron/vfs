"""The golden corpus on every engine: the statement against the referee, the shipped kernel, and the recorded top ten files.

    golden.py build             index the corpus through vfs, and write the new shape
    golden.py VERSION|sqlite    ask all 40 queries at k 10 and 1,000, before statistics exist and after
"""
import asyncio, json, subprocess, sys
from pathlib import Path
HERE = Path(__file__).parent; DESIGN = HERE.parent / "07-the-whole-design"; REPO = HERE.parents[3]
sys.path[:0] = [str(HERE), str(DESIGN), str(HERE.parent), str(REPO)]
import common
from common import ASK, SCRATCH, asked as arguments, connect
from tests.ranking.corpora import VFS_NATIVE, vfs_native
from vfs.models.lexical import tokenize
OUT = SCRATCH / "w/golden"

async def build() -> None:
    from tests.ranking.driver import load_corpus
    from vfs.storage.backends.database import DatabaseStorage
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.db"): old.unlink()
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{OUT}/golden.db"); await load_corpus(storage, vfs_native()); await storage.close()
    print(subprocess.run([str(SCRATCH / "cargo2/release/from-index"), str(OUT / "golden.db"), str(OUT)], capture_output=True, text=True, check=True).stdout, end="")

if sys.argv[1] == "build": asyncio.run(build()); sys.exit()
from load import load
from referee import Referee, same_as_the_kernel
ref, corpus = Referee(OUT / "shape.db"), vfs_native()
pinned = json.loads((VFS_NATIVE / "top10.json").read_text())
everyone = ref.visible(None); file_of = {n: p for p, a, b in ref.files for n in range(a, b + 1)}
half = sorted({p for p, _, _ in ref.files})[::2]; some = ref.visible([(p, p + "\x01") for p in half])
asked = [(q, list(dict.fromkeys(tokenize(text))), k, who) for q, text in corpus.queries.items() for k in (10, 1000) for who in ("whole", "every second file")]
lo, hi = half, [p + "\x01" for p in half]
def ask_postgres(conn):
    for _, terms, k, who in asked:
        rows = conn.execute(ASK, arguments(terms, k, *((None, None) if who == "whole" else (lo, hi)))).fetchall()
        yield {x: rows[0][2][x] for x in ("n", "total_dl", "dfs")}, [(c, s) for c, s, _ in rows[1:]]
def ask_sqlite():
    lines = "\n".join(json.dumps({"terms": t, "k": k, "lo": None if who == "whole" else lo, "hi": None if who == "whole" else hi, "everything": who == "whole"}) for _, t, k, who in asked)
    for line in subprocess.run([str(SCRATCH / "cargo2/release/a-range-at-a-time"), str(OUT / "shape.db")], input=lines, capture_output=True, text=True, check=True, timeout=100).stdout.splitlines():
        a = json.loads(line); yield a["statistics"], [tuple(x) for x in a["rows"]]
def check(label, answers) -> None:
    tally = dict.fromkeys(("asked", "statistics", "rows_and_scores", "ids_as_the_kernel", "scores_as_the_kernel", "top_ten_files_as_recorded"), 0)
    for (q, terms, k, who), (stats, got) in zip(asked, answers, strict=True):
        want, top, kernel = ref.answer(terms, k, everyone if who == "whole" else some); ids, scores = same_as_the_kernel(got, kernel)
        tally["asked"] += 1; tally["statistics"] += stats == want; tally["rows_and_scores"] += got == top; tally["ids_as_the_kernel"] += ids; tally["scores_as_the_kernel"] += scores
        if k == 1000 and who == "whole":
            best: dict[str, float] = {}
            for c, s in got: best[file_of[c]] = max(best.get(file_of[c], 0.0), round(s / 2**32, 9))
            tally["top_ten_files_as_recorded"] += [p for p, _ in sorted(best.items(), key=lambda x: (-x[1], x[0]))[:10]] == pinned[q]
    print(json.dumps({"engine": label, "chunks": len(everyone), "of 40": tally.pop("top_ten_files_as_recorded"), **tally}), flush=True)
if sys.argv[1] == "sqlite": check("sqlite", ask_sqlite())
else:
    version = int(sys.argv[1]); common.PORTS.setdefault(version, 15400 + version)
    connect(version).execute("create extension if not exists vector")
    load(version, OUT, "golden"); conn = connect(version, "golden"); server = conn.execute("show server_version").fetchone()[0].split()[0]
    vector = conn.execute("select extversion from pg_extension where extname = 'vector'").fetchone()[0]
    conn.execute("delete from pg_statistic where starelid in (select oid from pg_class where relnamespace = 'golden'::regnamespace)")
    check(f"postgres {server}, pgvector {vector}, no statistics", ask_postgres(conn)); conn.execute("analyze"); check(f"postgres {server}, after ANALYZE", ask_postgres(conn))
