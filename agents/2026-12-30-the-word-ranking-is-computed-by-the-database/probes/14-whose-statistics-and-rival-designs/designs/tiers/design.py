from pathlib import Path
from contest import Design
HERE = Path(__file__).parent

class Tiers(Design):
    def build(self) -> None:
        self.run((HERE / "tables.sql").read_text())
        for t in ("tier", "lens", "gone", "levels", "strong", "spots"): self.run(f"vacuum analyze {t}")
        self.run((HERE / "rank_tiers.sql").read_text())
    def search(self, terms, k, lo, hi, corpus):
        return self.conn.execute("select chunk, score from rank_tiers(%s, %s, %s, %s, %s, %s)", (terms, k, lo or [], hi or [], lo is None, corpus), prepare=True).fetchall()
design = Tiers
