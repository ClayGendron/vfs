"""Whether the suite's own set-up and one storage test run with only the short set's packages importable.

A stand-in for the smaller environment: a finder refuses every module of a distribution outside the set.

    PYTHONPATH=. uv run --no-sync python <this file>
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from importlib.metadata import distribution, packages_distributions
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
NODE = "tests/storage/database/test_dialects.py"
NEEDS = """aiosqlite pydantic python-ulid pyyaml sqlalchemy sqlite-vec unidiff wasiverse greenlet
asyncpg pgvector pypdf python-docx python-pptx openpyxl pytest pytest-asyncio pytest-timeout pytest-xdist sybil""".split()


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def allowed() -> set[str]:
    """The names above and, by installed metadata, what each needs with no extra."""
    from packaging.requirements import Requirement  # the probe's own tool, taken before the finder stands

    seen, asked = set(), list(map(norm, NEEDS))
    while asked:
        name = asked.pop()
        if name in seen:
            continue
        seen.add(name)
        for line in distribution(name).requires or ():
            need = Requirement(line)
            if need.marker is None or need.marker.evaluate({"extra": ""}):
                asked.append(norm(need.name))
    return seen | {"vfs-py"}


class Refuser:
    def __init__(self) -> None:
        keep = allowed()
        self.refused = {m for m, owners in packages_distributions().items() if not keep & set(map(norm, owners))}
        self.asked: set[str] = set()

    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in self.refused:
            self.asked.add(name)
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        return None


if __name__ == "__main__":
    if len(sys.argv) == 1:
        done = subprocess.run([sys.executable, __file__, "child"], cwd=REPO, capture_output=True, text=True, timeout=500)
        print(done.stdout[-3000:], done.stderr[-2000:], "exit", done.returncode)
    else:
        refuser = Refuser()
        for name in [n for n in sys.modules if n.split(".")[0] in refuser.refused]:
            del sys.modules[name]
        sys.meta_path.insert(0, refuser)
        print("refused distributions' modules include:", sorted({"mcp", "cryptography", "numba", "ranx", "numpy"} & refuser.refused))
        import tests.support.documents as documents

        print("a .docx of", len(documents.docx_bytes(["a quorum of owls"])) > 0, "bytes is made")
        # The plugins of the wider environment are not in the smaller one, so none loads by itself.
        os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        named = ["-p", "pytest_asyncio.plugin", "-p", "pytest_timeout", "-p", "xdist.plugin"]
        code = pytest.main([NODE, "-n", "0", "-q", "--tb=short", "-p", "no:cacheprovider", *named])
        print("pytest exit", int(code), "; refused and asked for:", sorted(refuser.asked))
