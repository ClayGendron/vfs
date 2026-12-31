"""A corpus for searches a sentence long: four words of nearly every text, a few common ones, and most of them rare.

The shares of the first eleven are near those of 92,278 chunks of real files ("the" 73% of chunks, "to" 73, "and" 57, "is" 65, "when" 16, "has" 15, "does" 7). The rest are guesses for a company that writes about payments.

    sentence.py make CHUNKS            the corpus maker of the research, compiled with this list of words
    sentence.py load SERVER CHUNKS     its tables, in the schema `sentence`
"""
import os, re, subprocess, sys, time
from pathlib import Path
PROBES = next(Path(__file__).resolve().parents[3].glob("2026-12-30-the-word*")) / "probes"; sys.path[:0] = [str(PROBES)]
from common import SCRATCH, connect
WORDS = [("the", .73, .7), ("to", .72, .6), ("is", .65, .5), ("and", .57, .6), ("when", .16, .476), ("has", .15, .476), ("does", .07, .42), ("how", .05, .42), ("failed", .035, .42), ("owner", .023, .42), ("service", .02, .476), ("customer", .01, .476), ("account", .01, .476),
         ("retry", .006, .42), ("payment", .005, .476), ("notify", .0045, .42), ("card", .003, .42), ("invoice", .003, .476), ("billing", .002, .476), ("expired", .001, .36), ("refund", .0005, .42), ("chargeback", .0001, .36)]
verb = sys.argv[1]; name = f"sentence_{sys.argv[-1]}"
def once(text, pattern, new): out, n = re.subn(pattern, lambda _: new, text, flags=re.S); assert n == 1, (pattern, n); return out
if verb == "make":
    maker = SCRATCH / "maker_sentence"; (maker / "src").mkdir(parents=True, exist_ok=True); source = (PROBES / "02-the-corpus-maker/src/main.rs").read_text()
    (maker / "src/main.rs").write_text(once(source, r"let spec = \[.*?\];", "let spec = [" + ", ".join(f'("{w}", {p}, {m})' for w, p, m in WORDS) + "];")); (maker / "Cargo.toml").write_text((PROBES / "02-the-corpus-maker/Cargo.toml").read_text())
    subprocess.run(["cargo", "build", "--release", "--quiet", "--offline"], cwd=maker, check=True, timeout=100); out = SCRATCH / "c" / name; out.mkdir(exist_ok=True); t = time.time()
    print(subprocess.run([maker / "target/release/corpus-maker", sys.argv[2], "20", out, "shapes=ranges", f"dl={PROBES / '02-the-corpus-maker/dl_quantiles.txt'}"], check=True, capture_output=True, text=True).stdout.strip()[:900], round(time.time() - t), "s")
else:
    server = int(sys.argv[2]); print(subprocess.run([sys.executable, PROBES / "02-the-corpus-maker/load.py", str(server), name, "msentence", "heavy,ranges"], check=True, capture_output=True, text=True).stdout.strip(), flush=True)
    conn = connect(server); conn.execute("create table msentence.df as select term_id, sum(df)::int df from msentence.heavy group by 1; alter table msentence.df add term text")
    named = ", ".join(f"({i + 1}, '{w}')" for i, (w, _, _) in enumerate(WORDS)); conn.execute(f"update msentence.df d set term = v.t from (values {named}) v (i, t) where v.i = d.term_id")
    conn.execute("drop schema if exists sentence cascade; create schema sentence; set search_path = sentence, public; set maintenance_work_mem = '1GB'; set work_mem = '256MB'"); conn.execute((PROBES / "07-the-whole-design/tables.sql").read_text())
    sql = (PROBES / "11-what-the-whole-design-costs/at_scale.sql").read_text().replace("made.", "msentence."); t = time.time(); conn.execute(once(sql, r"insert into named values .*?;", f"insert into named values {named};"))
    for x in ("ranges", "heavy", "light", "files", "segments", "dead"): conn.execute(f"vacuum analyze {x}")
    conn.execute("drop schema msentence cascade"); print(round(time.time() - t), "s to fill the tables")
