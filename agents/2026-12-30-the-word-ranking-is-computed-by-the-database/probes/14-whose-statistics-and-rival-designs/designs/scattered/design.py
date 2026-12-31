"""What a caller reads is cut out of every range and laid end to end as bits, so a search costs what is readable and not where it stands."""
from pathlib import Path
import re
from contest import Design
HERE = Path(__file__).parent

class Scattered(Design):
    def build(self) -> None:
        for statement in re.split(r";\s*\n", (HERE / "tables.sql").read_text()):
            if statement.strip(): self.run(statement)
        for table in ("words", "lengths", "gone", "folders", "later"): self.run(f"vacuum analyze {table}")
        self.functions()
    def functions(self) -> None: self.run((HERE / "reach.sql").read_text()); self.run((HERE / "scattered.sql").read_text())
    def search(self, terms, k, lo, hi, corpus):
        return self.conn.execute("select chunk, score from search_words(%s, %s, %s, %s, %s, %s)", (terms, k, lo or [], hi or [], lo is None, corpus), prepare=True).fetchall()
design = Scattered
