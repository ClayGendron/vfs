"""Finer levels: every posting's bound is cut to one of seven levels, kept as three bit strings a word and range, and plain
ANDs and ORs of those strings find the few chunks of a range that can still rank. See notes.md for what was tried."""
from pathlib import Path
from contest import Design
HERE = Path(__file__).parent

class Finer(Design):
    def build(self) -> None:
        self.run((HERE / "tables.sql").read_text())
        for statement in (HERE / "build.sql").read_text().split(";;\n"):
            if statement.strip(): self.conn.execute(statement)
        self.run((HERE / "filter.sql").read_text()); self.run((HERE / "search.sql").read_text())
    def search(self, terms, k, lo, hi, corpus):
        return self.conn.execute("select chunk, score from finer_search(%s, %s, %s, %s, %s, %s)", (terms, k, lo or [], hi or [], lo is None, corpus), prepare=True).fetchall()
design = Finer
