"""How the built wasiverse finds, verifies and caches a program's files, and what a run does when they are absent or gone.

Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache \
      timeout 900 uv run --no-sync python <this file> <scratch dir>

The probe makes its own stores under <scratch dir> from hard links of the built files, sets
WASIVERSE_ARTIFACTS and HOME itself, and never writes into a file of the build. It counts; it times nothing.
"""

import asyncio
import os
import shutil
import socket
import sys
import tomllib
from pathlib import Path

import wasiverse
from wasiverse import Mount, Stat, _artifacts

BUILD = Path("/home/user/wasi-python/build")
MANIFEST_TOML = Path("/home/user/wasi-python/crates/wasiverse-manifest/artifacts.toml")
SCRATCH = Path(sys.argv[1]).resolve()

# ---------------------------------------------------------------------------
# Counters: bytes hashed, network connections, provider calls
# ---------------------------------------------------------------------------

HASHED = {"calls": 0, "bytes": 0}
_real_hash = _artifacts._hash_stream


def _counting_hash(f):  # noqa: ANN001, ANN202
    start = f.tell()
    out = _real_hash(f)
    HASHED["calls"] += 1
    HASHED["bytes"] += f.tell() - start
    return out


_artifacts._hash_stream = _counting_hash

CONNECTS = {"n": 0}
_real_connect = socket.socket.connect


def _counting_connect(self, address):  # noqa: ANN001, ANN202
    CONNECTS["n"] += 1
    return _real_connect(self, address)


socket.socket.connect = _counting_connect

STATS = {"n": 0}
_real_stat = os.stat


def _counting_stat(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
    STATS["n"] += 1
    return _real_stat(*args, **kwargs)


os.stat = _counting_stat


class Rec:
    """A read-only path provider over one small file that counts its calls."""

    def __init__(self) -> None:
        self.calls = 0

    def stat(self, path: str) -> Stat:
        self.calls += 1
        if path == "/d.txt":
            return Stat("file", 4)
        if path == "/":
            return Stat("dir")
        raise FileNotFoundError(path)

    def list(self, path: str) -> list[str]:
        self.calls += 1
        return ["d.txt"]

    def read(self, path: str) -> bytes:
        self.calls += 1
        return b"abc\n"


def link(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.link(src, dst)


async def attempt(label: str, program: str, argv: list[str]) -> None:
    rec = Rec()
    before = dict(wasiverse.stats())
    h0, c0, s0 = dict(HASHED), CONNECTS["n"], STATS["n"]
    try:
        done = await wasiverse.run_async(argv, program=program, mounts=[Mount(rec, "/w")], deadline_s=60)
        outcome = f"exit {done.exit_code} trapped {done.trapped} stdout {done.stdout[:40]!r}"
    except Exception as exc:  # noqa: BLE001
        outcome = f"raised {type(exc).__name__} (RuntimeError subclass: {isinstance(exc, RuntimeError)}): {exc}"
    after = dict(wasiverse.stats())
    print(f"--- {label}")
    print("   ", outcome)
    print(
        f"    hashed: {HASHED['calls'] - h0['calls']} files, {HASHED['bytes'] - h0['bytes']:,} bytes;"
        f" connects: {CONNECTS['n'] - c0}; host os.stat calls from Python: {STATS['n'] - s0}; provider calls: {rec.calls};"
        f" loaded +{after['loaded'] - before['loaded']}, compiled +{after['compiled'] - before['compiled']}"
    )


async def main() -> None:
    if SCRATCH.exists():
        shutil.rmtree(SCRATCH)
    empty_home = SCRATCH / "home-empty"
    empty_store = SCRATCH / "store-empty"
    store = SCRATCH / "store"
    for d in (empty_home, empty_store, store):
        d.mkdir(parents=True)

    print("== A. Import alone")
    print("wasiverse._native imported after `import wasiverse`:", "wasiverse._native" in sys.modules)
    print("public names about a store or the catalogue:", sorted(n for n in wasiverse.__all__ if n in {"artifact_dir", "artifacts", "download", "catalog", "manual", "Program"}))

    print("\n== B. Where the store and the compiled cache are looked for")
    saved = {k: os.environ.get(k) for k in ("WASIVERSE_ARTIFACTS", "HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME")}
    os.environ.pop("WASIVERSE_ARTIFACTS", None)
    os.environ.pop("XDG_DATA_HOME", None)
    os.environ["HOME"] = "/home/someone"
    print("default store, no variable set:", _artifacts._default_store_dir())
    os.environ["XDG_DATA_HOME"] = "/srv/data"
    print("default store, XDG_DATA_HOME=/srv/data:", _artifacts._default_store_dir())
    os.environ["WASIVERSE_ARTIFACTS"] = "/srv/store"
    print("default store, WASIVERSE_ARTIFACTS=/srv/store:", _artifacts._default_store_dir())
    print("search roots for a catalogue program then:", _artifacts._program_search_roots())
    print("resolve_cache_dir(None) with WASIVERSE_CACHE set:", _artifacts.resolve_cache_dir(None))
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    print("checkout build dirs searched (None when installed as a wheel):", _artifacts._REPO_ROOT)

    print("\n== C. A store that holds nothing: every run raises before any file call")
    os.environ["WASIVERSE_ARTIFACTS"] = str(empty_store)
    os.environ["HOME"] = str(empty_home)
    await attempt("perl over an empty store", "perl", ["-e", "print 1"])
    await attempt("python over an empty store", "python", ["-c", "print(1)"])
    await attempt("utils (rev) over an empty store", "rev", ["/w/d.txt"])

    print("\n== D. A store with Python and Perl at their pinned bytes, and jq at other bytes")
    for name in ("MANIFEST", "SHA256SUMS", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"):
        link(BUILD / "artifacts" / name, store / name)
    for name in ("perl.wasm", "perl-reactor.wasm", "perl-lib.zip"):
        link(BUILD / "guests" / name, store / "perl" / name)
    link(BUILD / "guests" / "jq.wasm", store / "jq" / "jq.wasm")
    os.environ["WASIVERSE_ARTIFACTS"] = str(store)
    for i in (1, 2, 3):
        await attempt(f"perl run {i}", "perl", ["-e", "print 1"])
    for i in (1, 2):
        await attempt(f"python run {i}", "python", ["-c", "print(1)"])
    await attempt("jq whose bytes are not the pinned ones", "jq", ["-n", "1"])

    print("\n== E. Perl's files removed after it ran in this process")
    for name in ("perl.wasm", "perl-reactor.wasm"):
        (store / "perl" / name).unlink()
    await attempt("perl after its binaries were removed", "perl", ["-e", "print 1"])
    (store / "perl" / "perl-reactor.wasm").write_bytes(b"\0asm\1\0\0\0")
    await attempt("perl after its reactor was replaced by other bytes", "perl", ["-e", "print 1"])

    print("\n== F. What each program's files weigh, from artifacts.toml")
    doc = tomllib.loads(MANIFEST_TOML.read_text(encoding="utf-8"))
    tot_run = tot_dl = 0
    for prog in doc["programs"]:
        files = prog["files"]
        if prog["name"] == "python":
            run_roles = {"snapshot", "stdlib", "manifest", "checksums"}
        else:
            run_roles = None
        guest = [f for f in files if f["role"] in ("snapshot", "reactor", "plain")]
        if run_roles is not None:
            run_bytes = sum(f["size_bytes"] for f in files if f["role"] in run_roles)
        else:
            order = ("reactor", "plain") if prog["exec_model"] == "reactor" else ("plain", "reactor")
            first = next(f for r in order for f in guest if f["role"] == r)
            run_bytes = first["size_bytes"] + sum(f["size_bytes"] for f in files if f["role"] == "stdlib")
        dl = sum(f.get("compressed_size_bytes", f["size_bytes"]) for f in files)
        on_disk = sum(f["size_bytes"] for f in files)
        tot_run += run_bytes
        tot_dl += dl
        print(f"{prog['name']:8} words {1 + len(prog['aliases']):2}  a default run needs {run_bytes:>11,} bytes;"
              f" all its files {on_disk:>11,} on disk, {dl:>11,} to download")
    print(f"{'all nine':8}           a default run of each needs {tot_run:,} bytes; download of all {tot_dl:,}")


asyncio.run(main())
