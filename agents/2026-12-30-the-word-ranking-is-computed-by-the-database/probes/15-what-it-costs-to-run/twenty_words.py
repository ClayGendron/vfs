"""A corpus with twenty common words, each in 2 to 12 chunks of a hundred, in place of the maker's seven.

    twenty_words.py make CHUNKS            the maker of probe 02, compiled again with another list of words
    twenty_words.py load SERVER CHUNKS     its tables, in the schema `w20`
"""
import os, re, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent; PROBES = HERE.parent; sys.path[:0] = [str(PROBES)]
from common import SCRATCH, connect
WORDS = [(f"w{i:02d}", round(0.12 - 0.10 * i / 19, 4)) for i in range(20)]; verb = sys.argv[1]; name = f"w20_{sys.argv[-1]}"
def once(text: str, pattern: str, new: str) -> str: out, n = re.subn(pattern, lambda _: new, text, flags=re.S); assert n == 1, (pattern, n); return out
if verb == "make":
    maker = SCRATCH / "maker20"; (maker / "src").mkdir(parents=True, exist_ok=True); source = (PROBES / "02-the-corpus-maker/src/main.rs").read_text()
    (maker / "src/main.rs").write_text(once(source, r"let spec = \[.*?\];", "let spec = [" + ", ".join(f'("{w}", {p}, 0.476)' for w, p in WORDS) + "];")); (maker / "Cargo.toml").write_text((PROBES / "02-the-corpus-maker/Cargo.toml").read_text())
    subprocess.run(["cargo", "build", "--release", "--quiet", "--offline"], cwd=maker, check=True, timeout=100); out = SCRATCH / "c" / name; out.mkdir(exist_ok=True); t = time.time()
    print(subprocess.run([maker / "target/release/corpus-maker", sys.argv[2], "20", out, "shapes=blocks,ranges", f"dl={PROBES / '02-the-corpus-maker/dl_quantiles.txt'}"], check=True, capture_output=True, text=True).stdout.strip()[:300], round(time.time() - t), "s")
else:
    server = int(sys.argv[2]); subprocess.run([sys.executable, PROBES / "02-the-corpus-maker/load.py", str(server), name, "mw20", "heavy,ranges,df"], check=True)
    conn = connect(server); conn.execute("drop schema if exists w20 cascade; create schema w20; set search_path = w20, public; set maintenance_work_mem = '1GB'; set work_mem = '256MB'"); conn.execute((PROBES / "07-the-whole-design/tables.sql").read_text())
    sql = (PROBES / "11-what-the-whole-design-costs/at_scale.sql").read_text().replace("made.", "mw20."); conn.execute(once(sql, r"insert into named values .*?;", "insert into named values " + ", ".join(f"({i + 1}, '{w}')" for i, (w, _) in enumerate(WORDS)) + ";"))
    for t in ("ranges", "heavy", "light", "files", "segments", "dead"): conn.execute(f"vacuum analyze {t}")
    conn.execute("drop schema mw20 cascade")
