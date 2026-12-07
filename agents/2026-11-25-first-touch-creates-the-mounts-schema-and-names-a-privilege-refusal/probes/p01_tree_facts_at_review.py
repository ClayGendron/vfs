"""The tree facts the spec states, re-read on the commit under review: line counts, baselines, names and grep hits.

Run from the repository root: uv run python agents/<work dir>/probes/p01_tree_facts_at_review.py
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATABASE = ROOT / "src/vfs/storage/backends/database"


def lines(path: Path) -> int:
    return len(path.read_text().splitlines())


def first_line(path: Path, pattern: str) -> int | None:
    for number, text in enumerate(path.read_text().splitlines(), start=1):
        if re.search(pattern, text):
            return number
    return None


def main() -> None:
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True)
    print("commit", head.stdout.strip())
    for name in ("engine.py", "core.py", "dialects.py", "backend.py"):
        print(f"lines {name}", lines(DATABASE / name))
    print("lines kernel_store/store.py", lines(ROOT / "src/vfs/kernel_store/store.py"))
    print("lines postgres.py", lines(ROOT / "src/vfs/storage/backends/postgres.py"))
    allowlist = (ROOT / "tests/lint/allowlist.py").read_text()
    print("baseline holds engine.py", "database/engine.py" in allowlist)
    print("baseline backend.py", re.findall(r'database/backend.py": (\d+)', allowlist))
    engine = DATABASE / "engine.py"
    core = DATABASE / "core.py"
    dialects = DATABASE / "dialects.py"
    store = ROOT / "src/vfs/kernel_store/store.py"
    probes = {
        "engine.py build_vfs_tables": (engine, r"build_vfs_tables\(schema=schema"),
        "engine.py async def ensure_ready": (engine, r"async def ensure_ready"),
        "engine.py except (SQLAlchemyError, OSError) in ensure_ready": (
            engine,
            r"except \(SQLAlchemyError, OSError\) as exc:",
        ),
        "engine.py classify_failure First touch": (engine, r'context="First touch"'),
        "engine.py install_extensions permission_denied": (engine, r"ErrorKind.permission_denied"),
        "engine.py _install_vector_function": (engine, r"async def _install_vector_function"),
        "engine.py missing vector refusal": (engine, r"detail=function.missing"),
        "engine.py _verify_or_provision": (engine, r"async def _verify_or_provision"),
        "engine.py DDL joining comment": (engine, r"DDL joining the"),
        "engine.py create_all": (engine, r"metadata.create_all"),
        "engine.py return after the provisioning commit": (engine, r"            return outcome"),
        "core.py EngineCore.__init__ engine built": (core, r"create_async_engine\(url"),
        "core.py classify_failure": (core, r"def classify_failure"),
        "core.py last line of classify_failure": (core, r"return classified\(ErrorKind.unavailable, retryable=True"),
        "core.py serialization_point": (core, r"async def serialization_point"),
        "core.py has_table": (core, r"def has_table"),
        "dialects.py PROFILES": (dialects, r"^PROFILES"),
        "dialects.py is_permanent_defect": (dialects, r"def is_permanent_defect"),
        "dialects.py is_insufficient_privilege": (dialects, r"def is_insufficient_privilege"),
        "dialects.py _SQLSTATE_DEFECT_CLASSES": (dialects, r"^_SQLSTATE_DEFECT_CLASSES"),
        "dialects.py values_join docstring": (dialects, r"``values_join`` declares"),
        "dialects.py pgvector comment": (dialects, r"pgvector is a precondition first touch never installs"),
        "store.py _verify_or_make": (store, r"async def _verify_or_make"),
        "store.py _classify": (store, r"def _classify"),
        "store.py never waits comment": (store, r"never waits on the mount"),
    }
    for label, (path, pattern) in probes.items():
        print(f"line {label}", first_line(path, pattern))
    hits = subprocess.run(
        ["git", "grep", "-n", "-E", "CREATE SCHEMA|CreateSchema|has_schema", "--", "src", "tests"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    print("grep CREATE SCHEMA|CreateSchema|has_schema:", hits.stdout.strip() or "none")
    for name in ("failures.py", "schemas.py"):
        print(f"exists {name}", (DATABASE / name).exists())
    kinds = (ROOT / "src/vfs/results/kinds.py").read_text()
    print("ENGINE_ERROR_KEY on the tree", "ENGINE_ERROR_KEY" in kinds)
    vec = (ROOT / "tests/storage/database/test_sqlite_vec.py").read_text().splitlines()
    owner = None
    for text in vec:
        if text.startswith("class "):
            owner = text.split("(")[0].split()[1].rstrip(":")
        if "def test_a_role_that_may_not_install_is_permission_denied_naming_the_fix" in text:
            print("class of the install-refusal test", owner)


if __name__ == "__main__":
    main()
