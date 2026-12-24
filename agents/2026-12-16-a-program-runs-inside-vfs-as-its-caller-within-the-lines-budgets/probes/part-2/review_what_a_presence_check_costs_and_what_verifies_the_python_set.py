"""Review probe for part 2: what a presence check of all nine programs costs, and what the Python set is verified against.

Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache \
      timeout 600 uv run --no-sync python <this file> <scratch dir>

A. Specification 224 is not built, so its presence check is emulated with today's private lookups, file by file,
   in the order decision 2 names, and the host `os.stat` calls and native default-store calls are counted.
B. A store whose Python MANIFEST is not the pinned bytes, with a SHA256SUMS written to agree, is run.
C. The same with a module appended to the standard-library zip, which the program then imports, with and without the snapshot.
It counts; it times nothing. It writes only under <scratch dir>.
"""

import asyncio
import hashlib
import os
import shutil
import sys
import tomllib
import zipfile
from pathlib import Path

import wasiverse
from wasiverse import _artifacts

BUILD = Path("/home/user/wasi-python/build")
SCRATCH = Path(sys.argv[1]).resolve()
MANIFEST_TOML = Path("/home/user/wasi-python/crates/wasiverse-manifest/artifacts.toml")

STATS = {"n": 0}
_real_stat = os.stat


def _counting_stat(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
    STATS["n"] += 1
    return _real_stat(*args, **kwargs)


os.stat = _counting_stat

NATIVE = {"n": 0}
_real_default = _artifacts._default_store_dir


def _counting_default():  # noqa: ANN202
    NATIVE["n"] += 1
    return _real_default()


_artifacts._default_store_dir = _counting_default


def presence(program: str) -> bool:
    """Today's lookups in decision 2's order, with no hash: the guest file in role order, then the library file."""
    if program == "python":
        try:
            d = _artifacts.artifact_dir()
        except _artifacts.ArtifactsMissing:
            return False
        return all((d / n).is_file() for n in ("MANIFEST", "SHA256SUMS", "python-stdlib.zip", "python-snapshot.wasm"))
    default_tag, index, _ = _artifacts._catalog_index()
    entry = index[program]
    tag = str(entry.get("release_tag") or default_tag)
    found = any(_artifacts._locate_catalog_file(str(f["local_path"]), tag) for f in _artifacts._ordered_guest_files(entry))
    if not found:
        return False
    lib = next((f for f in entry.get("files", []) if f.get("role") == "stdlib"), None)
    return lib is None or _artifacts._locate_catalog_file(str(lib["local_path"]), tag) is not None


def check_all(label: str) -> None:
    names = [p["name"] for p in tomllib.loads(MANIFEST_TOML.read_text(encoding="utf-8"))["programs"]]
    s0, n0 = STATS["n"], NATIVE["n"]
    answer = {n: presence(n) for n in names}
    print(f"--- {label}: installed {sorted(n for n, v in answer.items() if v)}")
    print(f"    host os.stat calls: {STATS['n'] - s0}; native default-store calls: {NATIVE['n'] - n0}")


def write_sums(store: Path, names: list[str]) -> None:
    lines = [f"{hashlib.sha256((store / n).read_bytes()).hexdigest()}  {n}" for n in names]
    (store / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")


async def run_python(label: str, code: str, *, snapshot: bool = True) -> None:
    try:
        done = await wasiverse.run_async(["-c", code], program="python", snapshot=snapshot, deadline_s=120)
        print(f"--- {label}: exit {done.exit_code} trapped {done.trapped} stdout {done.stdout[:80]!r} stderr {done.stderr[-160:]!r}")
    except Exception as exc:  # noqa: BLE001
        print(f"--- {label}: raised {type(exc).__name__}: {str(exc)[:200]}")


async def main() -> None:
    if SCRATCH.exists():
        shutil.rmtree(SCRATCH)
    SCRATCH.mkdir(parents=True)
    empty = SCRATCH / "empty"
    empty.mkdir()
    os.environ["HOME"] = str(SCRATCH / "home")

    print("== A. A presence check of all nine programs, emulated from today's lookups")
    os.environ["WASIVERSE_ARTIFACTS"] = str(empty)
    check_all("an empty store")
    store = SCRATCH / "store"
    store.mkdir()
    for name in ("MANIFEST", "SHA256SUMS", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"):
        os.link(BUILD / "artifacts" / name, store / name)
    (store / "perl").mkdir()
    for name in ("perl.wasm", "perl-reactor.wasm", "perl-lib.zip"):
        os.link(BUILD / "guests" / name, store / "perl" / name)
    os.environ["WASIVERSE_ARTIFACTS"] = str(store)
    check_all("a store holding python and perl")

    print("\n== B. The Python set with a MANIFEST that is not the pinned bytes, and a SHA256SUMS that agrees")
    pinned = {f["local_path"]: f["sha256"] for p in tomllib.loads(MANIFEST_TOML.read_text(encoding="utf-8"))["programs"] if p["name"] == "python" for f in p["files"]}
    planted = SCRATCH / "planted"
    planted.mkdir()
    for name in ("python-snapshot.wasm", "python.wasm"):
        os.link(BUILD / "artifacts" / name, planted / name)
    shutil.copyfile(BUILD / "artifacts" / "MANIFEST", planted / "MANIFEST")
    with (planted / "MANIFEST").open("a", encoding="utf-8") as f:
        f.write("# a line no release wrote\n")
    shutil.copyfile(BUILD / "artifacts" / "python-stdlib.zip", planted / "python-stdlib.zip")
    write_sums(planted, ["MANIFEST", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"])
    got = hashlib.sha256((planted / "MANIFEST").read_bytes()).hexdigest()
    print("MANIFEST digest equals the pin in artifacts.toml:", got == pinned["python/MANIFEST"])
    os.environ["WASIVERSE_ARTIFACTS"] = str(planted)
    await run_python("python over the altered MANIFEST", "print(1)")

    print("\n== C. A module appended to the standard-library zip, SHA256SUMS rewritten to agree")
    with zipfile.ZipFile(planted / "python-stdlib.zip", "a") as z:
        z.writestr("planted_by_the_store.py", "print('code from the store directory ran')\n")
    write_sums(planted, ["MANIFEST", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"])
    got = hashlib.sha256((planted / "python-stdlib.zip").read_bytes()).hexdigest()
    print("stdlib zip digest equals the pin in artifacts.toml:", got == pinned["python/python-stdlib.zip"])
    await run_python("the snapshot run, whose zip directory was read when the snapshot was made", "import planted_by_the_store")
    await run_python("a run with snapshot=False, which reads the zip afresh", "import planted_by_the_store", snapshot=False)


asyncio.run(main())
