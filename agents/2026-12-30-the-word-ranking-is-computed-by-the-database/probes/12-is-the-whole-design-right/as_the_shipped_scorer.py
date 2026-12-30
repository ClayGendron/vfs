"""Whether the final function gives the chunks, order and scores of the shipped Rust scorer on the made corpora.

    as_the_shipped_scorer.py VERSION SCHEMA REFERENCE_VERSION REFERENCE_SCHEMA

The scorer reads every block of today's index over the same corpus. It is asked twice: with the logarithm as vfs takes it
today, and with the logarithm rounded to 2^-20 as the design takes it.
"""
import json, math, sys
from pathlib import Path
HERE = Path(__file__).parent; DESIGN = HERE.parent / "07-the-whole-design"; REPO = HERE.parents[3]; sys.path[:0] = [str(DESIGN), str(HERE.parent), str(REPO)]
from common import ASK, asked, connect
from vfs.models.lexical import ScoreBlock, score_blocks
version, schema, there, source = int(sys.argv[1]), sys.argv[2], int(sys.argv[3]), sys.argv[4]
conn = connect(version, schema, work_mem="4MB"); conn.execute((DESIGN / "rank_words.sql").read_text()); today = connect(there, source)
UNIT, STEP = 4294967296, 1048576
QUERIES = (["fixed"], ["common_a"], ["fixed", "common_a", "common_b"], ["scarce", "common_a", "common_b"], ["mid", "common_a", "common_b"], ["common_a", "common_b", "common_c"])
tallies = {how: {"asked": 0, "same_chunks_in_order": 0, "furthest_score": 0.0} for how in ("logarithm as today", "logarithm rounded")}
for words in QUERIES:
    blocks = [ScoreBlock(words.index(t), 1e9, bytes(a), bytes(b), bytes(c)) for t, a, b, c in today.execute("select term, doc_ids, tfs, dls from blocks where term = any(%s) order by term, block_no", (words,), binary=True)]
    answer = conn.execute(ASK, asked(words, 1000)).fetchall(); seen = answer[0][2]
    logs = [math.log(1 + (seen["n"] - d + 0.5) / (d + 0.5)) for d in seen["dfs"]]
    for how, idfs in (("logarithm as today", logs), ("logarithm rounded", [math.floor(x * STEP + 0.5) / STEP for x in logs])):
        want = score_blocks(blocks, idfs, seen["total_dl"] / seen["n"], 1000); tally = tallies[how]
        for k in (10, 1000):
            got = [(c, s / UNIT) for c, s, _ in (answer[1:] if k == 1000 else conn.execute(ASK, asked(words, k)).fetchall()[1:])]
            tally["asked"] += 1; tally["same_chunks_in_order"] += [c for c, _ in got] == [c for c, _ in want[:k]]; tally["furthest_score"] = max(tally["furthest_score"], *(abs(a[1] - b[1]) for a, b in zip(got, want)))
for how, tally in tallies.items(): print(json.dumps({"pg": version, "schema": schema, "scorer": how, **tally, "furthest_score": float(f"{tally['furthest_score']:.2g}")}), flush=True)
