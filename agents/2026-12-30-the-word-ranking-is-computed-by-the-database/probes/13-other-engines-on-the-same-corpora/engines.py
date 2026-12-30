"""How each engine is asked the same question: the word ranking of a query's words, best `k` first, for one kind of caller."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from common import connect
NAMES = {"common_a": "commona", "common_b": "commonb", "common_c": "commonc", "mid": "middle", "scarce": "scarce", "rare": "rareword", "fixed": "fixedword"}
IDS = {w: i + 1 for i, w in enumerate(NAMES)}
# The text a chunk stands for, made from its seven counts and its filler, so a table of 100,000,000 chunks fits on one disk.
TEXT = "doc_text(a, b, c, m, s, r, f, rest)"
DOC_TEXT = "create function doc_text(a int2, b int2, c int2, m int2, s int2, r int2, f int2, rest int2) returns text language sql immutable parallel safe return " + " || ".join(
    [f"repeat('{n} ', {x})" for n, x in zip(NAMES.values(), "abcmsrf")] + [f"repeat('{chr(97 + i)} ', least(200, greatest(0, rest - {200 * i})))" for i in range(11)])
# The same chunk as a tsvector: each word with as many places as its count, which is how the newest VectorChord counts.
PLACES = ",".join(map(str, range(1, 256)))
VECTOR = "doc_vector(a, b, c, m, s, r, f, rest)"
DOC_VECTOR = (f"create function places(word text, n int) returns text language sql immutable parallel safe return case when n > 0 then ' ' || word || ':' || left('{PLACES}', case when n < 10 then 2 * n - 1 when n < 100 then 3 * n - 10 else 4 * n - 109 end) else '' end; "
    "create function doc_vector(a int2, b int2, c int2, m int2, s int2, r int2, f int2, rest int2) returns tsvector language sql immutable parallel safe return ("
    + " || ".join([f"places('{n}', {x})" for n, x in zip(NAMES.values(), "abcmsrf")] + [f"places('{chr(97 + i)}', least(200, greatest(0, rest - {200 * i})))" for i in range(11)]) + ")::tsvector")
INDEX = {
    "newest": f"create index docs_bm25 on docs using bm25 (({VECTOR}) bm25_ops)",
    "textsearch": f"create index docs_bm25 on docs using bm25 (({TEXT})) with (text_config = 'simple')",
    "paradedb": f"create index docs_bm25 on docs using bm25 (chunk, folder, (({TEXT})::pdb.whitespace('alias=body'))) with (key_field = 'chunk')",
    "vectorchord": "create index docs_bm25 on docs using bm25 (body bm25_ops)",
}
# What ParadeDB advises for a filter by tenant: segments that each hold a run of the filter's column.
BY_FOLDER = INDEX["paradedb"].replace("key_field = 'chunk'", "key_field = 'chunk', partition_by = 'folder', target_segment_count = 16")
# The real corpus is held as text itself.
INDEX_OF_TEXT = {"textsearch": "create index docs_bm25 on docs using bm25 (body) with (text_config = 'simple')", "paradedb": "create index docs_bm25 on docs using bm25 (chunk, folder, (body::pdb.whitespace)) with (key_field = 'chunk')", "vectorchord": INDEX["vectorchord"], "newest": "create index docs_bm25 on docs using bm25 (to_tsvector('simple'::regconfig, body) bm25_ops)"}
BODY = {"textsearch": "text", "paradedb": "text", "vectorchord": "bm25vector"}
COLUMNS = ", ".join(f"{x} int2" for x in ("a", "b", "c", "m", "s", "r", "f", "rest"))

def opened(engine: str, schema: str | None = None):
    conn = connect(engine, None, work_mem="4MB")
    conn.execute(f"set search_path = {schema + ', ' if schema else ''}public" + (", bm25_catalog" if engine == "vectorchord" else ""))
    return conn

def query(engine: str, schema: str, words: list[str], k: int, where: str = "", named: bool = False) -> str:
    """One statement. `where` narrows the caller; `named` says the words are already the engine's own spelling.

    VectorChord works a printed score out again for each row, from the index, so only the chunks are asked for there."""
    if engine == "vectorchord":
        ids = sorted(words if named else [str(IDS[w]) for w in words], key=int)
        q = f"to_bm25query('{schema}.docs_bm25', '{{{', '.join(f'{i}:1' for i in ids)}}}'::bm25vector)"
        return f"select chunk, -1 from docs {'where ' + where if where else ''} order by body <&> {q} limit {k}"
    text = " ".join(words if named else [NAMES[w] for w in words])
    if engine == "newest":
        q, body = f"to_bm25query(to_tsvector('simple', '{text}'), '{schema}.docs_bm25')", "to_tsvector('simple'::regconfig, body)" if named else VECTOR
        return f"select chunk, -1 from docs {'where ' + where if where else ''} order by {body} <&> {q} limit {k}"
    if engine == "textsearch":
        q = f"to_bm25query('{text}', '{schema}.docs_bm25')"
        body = "body" if named else TEXT
        return f"select chunk, {body} <@> {q} from docs {'where ' + where if where else ''} order by {body} <@> {q} limit {k}"
    return f"select chunk, -pdb.score(chunk) from docs where {'body' if named else f"({TEXT}::pdb.whitespace('alias=body'))"} ||| '{text}' {'and ' + where if where else ''} order by pdb.score(chunk) desc limit {k}"

def settle(conn, engine: str, k: int, one_core: bool = True, prefilter: bool = True, limit: int = 0) -> None:
    """The settings a search runs under: one core, and a depth each engine can answer."""
    conn.execute(f"set max_parallel_workers_per_gather = {0 if one_core else 4}")
    if engine == "vectorchord": conn.execute(f"set bm25_catalog.bm25_limit = {k}")
    if engine == "newest": conn.execute(f"set bm25.\"limit\" = {limit or k}; set bm25.prefilter = {'on' if prefilter else 'off'}")
