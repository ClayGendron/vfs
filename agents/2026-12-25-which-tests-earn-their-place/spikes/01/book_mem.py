"""Two faults of the in-memory store that hang a call, so each test is given 20 seconds."""
import importlib.util, pathlib
s = importlib.util.spec_from_file_location("led", pathlib.Path(__file__).with_name("book_ledger.py"))
led = importlib.util.module_from_spec(s); s.loader.exec_module(led)
MUTANTS = {k: {**led.MUTANTS[k], "scope": ["tests/storage/test_conformance.py", "-k", "Memory", "--timeout=20"], "deadline": 1500} for k in ("MEM-no-turns", "MEM-close-open-gate")}
