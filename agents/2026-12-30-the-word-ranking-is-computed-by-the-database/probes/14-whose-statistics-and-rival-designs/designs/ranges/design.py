"""The memo's recommended shape, and the design to beat. Its function counts what the caller may read; one added flag takes the whole corpus's counts."""
from pathlib import Path
from contest import Design
SOURCE = (Path(__file__).parents[3] / "07-the-whole-design/rank_words.sql").read_text()

def changed(text: str, *pairs: tuple[str, str]) -> str:
    for old, new in pairs:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    return text

FUNCTION = changed(SOURCE,
    ("drop function if exists rank_words(text[], int, text[], text[]);\n", ""),
    ("p_counters boolean default false,\n", "p_counters boolean default false, p_corpus boolean default false,\n"),
    ("  select array_agg(coalesce(k.df, 0) order by q.o) into v_dfs", "  if p_corpus then\n  select chunks, words into v_n, v_total from corpus_statistics;\n  v_dfs := array(select coalesce(c.df, 0) from unnest(p_terms) with ordinality q(term, o) left join corpus_words c on c.term = q.term order by q.o);\n  else\n  select array_agg(coalesce(k.df, 0) order by q.o) into v_dfs"),
    ("  v_avg := v_total / nullif(v_n, 0);", "  end if;\n  v_avg := v_total / nullif(v_n, 0);"))

class Ranges(Design):
    def build(self) -> None: self.run(FUNCTION)
    def search(self, terms, k, lo, hi, corpus):
        rows = self.conn.execute("select chunk, score from rank_words(%s, %s, %s, %s, %s, false, %s)", (terms, k, lo or [], hi or [], lo is None, corpus), prepare=True).fetchall()
        return rows[1:]
design = Ranges
