"""`tiers` for a search of up to twelve words and `ranges` above, in one statement. The statement `tiers` writes grows with the words: past 200 of them
Postgres refuses it, and at 60 it holds 300 MB. `ranges` writes none."""
from contest import load
Tiers, Ranges = load("tiers"), load("ranges")

class Joined(Tiers):
    def build(self) -> None: Tiers.build(self); Ranges.build(self); self.run(CHOOSE)
    def search(self, terms, k, lo, hi, corpus):
        return self.conn.execute("select chunk, score from rank_joined(%s, %s, %s, %s, %s, %s)", (terms, k, lo or [], hi or [], lo is None, corpus), prepare=True).fetchall()
CHOOSE = """
create or replace function rank_joined(p_terms text[], p_k int, p_lo text[], p_hi text[], p_everything boolean, p_corpus boolean, out chunk int, out score bigint) returns setof record language plpgsql stable as $f$
begin
  if cardinality(p_terms) <= 12 then return query select t.chunk, t.score from rank_tiers(p_terms, p_k, p_lo, p_hi, p_everything, p_corpus) t;
  else return query select r.chunk, r.score from rank_words(p_terms, p_k, p_lo, p_hi, p_everything, false, p_corpus) r where r.statistics is null; end if;
end $f$"""
design = Joined
