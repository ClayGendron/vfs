"""What stored code a fork of the every-package image can import, and the file calls each way of starting costs.

    timeout 100 <python with wasiverse 0.1.0> -I <this file> <store> <cache> <image file>

It asserts nothing. `calls` lists the provider calls of a run, or their count where there are many.
"""

from __future__ import annotations

import asyncio
import io
import py_compile
import sys
import tempfile
import zipfile
from pathlib import Path

from wasiverse import Mount, Snapshot, Stat, Wasiverse

W = Wasiverse(sys.argv[1], cache_dir=sys.argv[2])
IMAGE = Snapshot.load(sys.argv[3])


class Files:
    """An async provider of a dict of files, mounted at `/`, that keeps the name of each call."""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files, self.calls = dict(files), []

    async def stat(self, path: str) -> Stat:
        self.calls.append(f"stat {path}")
        if path == "/" or any(name.startswith(path + "/") for name in self.files):
            return Stat("dir")
        if path in self.files:
            return Stat("file", size=len(self.files[path]))
        raise FileNotFoundError(path)

    async def list(self, path: str) -> list[tuple[str, str]]:
        self.calls.append(f"list {path}")
        inside, found = path.rstrip("/") + "/", {}
        for name in self.files:
            if name.startswith(inside):
                head, _, rest = name[len(inside) :].partition("/")
                found[head] = "dir" if rest else "file"
        return sorted(found.items())

    async def read(self, path: str) -> bytes:
        self.calls.append(f"read {path}")
        if path not in self.files:
            raise FileNotFoundError(path)
        return self.files[path]

    async def write(self, path: str, data: bytes) -> None:
        self.calls.append(f"write {path} {len(data)}")
        self.files[path] = bytes(data)

    async def change(self, *paths: str) -> None:
        self.calls.append(f"change {paths}")
        self.files.pop(paths[0], None)

    mkdir = remove = rmdir = rename = change


async def show(label: str, words: list[str], files: dict[str, bytes], many: bool = False, **given: object) -> None:
    given = {"cwd": "/work", "snapshot": IMAGE, **given}
    provider = Files(files)
    mounts = [Mount(provider, "/", writable=True)]
    done = await W.run_async("python3", words, mounts=mounts, local_imports=True, max_memory_bytes=512 << 20, **given)
    last = (done.stderr.decode().strip().splitlines() or [""])[-1][:150]
    calls = len(provider.calls) if many else provider.calls
    print(f"{label}: exit {done.exit_code} {done.stdout.decode().strip()!r} {last}\n    calls {calls}")


def zipped(files: dict[str, bytes]) -> bytes:
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return body.getvalue()


async def main() -> None:
    one = b"print(1)"
    await show("a script at /", ["/s.py"], {"/s.py": one}, cwd="/")
    await show("a script in /work", ["s.py"], {"/work/s.py": one})
    await show("-c at /", ["-c", "print(1)"], {"/a": b""}, cwd="/")
    await show("-c in /work", ["-c", "print(1)"], {"/work/a": b""})
    await show("import pandas", ["-c", "import pandas"], {"/work/a": b""})
    await show("a sibling", ["s.py"], {"/work/s.py": b"import helpers; print(helpers.X)", "/work/helpers.py": b"X = 1"})
    await show(
        "two names nobody has",
        ["s.py"],
        {"/work/s.py": b"for n in ('nope1', 'nope2'):\n  try: __import__(n)\n  except ImportError: print(n)"},
    )
    shadows = {
        f"/work/{n}.py": b"print('STORED CODE RAN')" for n in ("random", "json", "numpy", "pandas", "matplotlib")
    }
    source = b"import random, json, numpy, pandas, matplotlib; print({m.__file__.split('/')[-3] for m in (random, json, numpy, pandas, matplotlib)})"
    await show(
        "stored random, json, numpy, pandas and matplotlib", ["s.py"], {**shadows, "/work/s.py": source}, many=True
    )
    late = b"import pandas as pd\ntry: pd.read_csv('s3://b/x.csv')\nexcept Exception as e: print(type(e).__name__)"
    await show(
        "a stored fsspec.py asked for later",
        ["s.py"],
        {"/work/s.py": late, "/work/fsspec.py": b"print('STORED fsspec RAN')"},
        many=True,
    )
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "helpers.py").write_text("X = 'planted'")
        planted = Path(py_compile.compile(str(Path(folder, "helpers.py")), str(Path(folder, "h.pyc")))).read_bytes()
    files = {"/work/s.py": b"import helpers; print(helpers.X)", "/work/helpers.py": b"X = 'source'"}
    for name in ("/work/__pycache__/helpers.cpython-315.pyc", "/work/helpers.pyc"):
        await show(f"a planted {name}", ["s.py"], {**files, name: planted}, many=True)
    project = {
        "/work/proj/__main__.py": b"import numpy; print(numpy.X)",
        "/work/proj/numpy.py": b"X = 'the stored numpy'",
    }
    await show("a folder as the script", ["proj"], project, many=True)
    archive = zipped({"__main__.py": b"import numpy; print(numpy.X)", "numpy.py": b"X = 'the stored numpy'"})
    await show("a zip as the script", ["tool.zip"], {"/work/tool.zip": archive}, many=True)
    paths = {"PYTHONPATH": "/work/lib", "PYTHONSTARTUP": "/work/start.py", "HOME": "/work"}
    await show(
        "variables that name code",
        ["s.py"],
        {"/work/s.py": b"import sys; print(sys.path)", "/work/start.py": b"print('RAN')"},
        env=paths,
    )
    plot = b"import matplotlib.pyplot as p; p.plot([1, 2]); p.savefig('p.png'); print('drawn')"
    await show("a plot", ["s.py"], {"/work/s.py": plot}, env={"HOME": "/"})
    await show("hash of a string", ["-c", "print(hash('a'))"], {"/work/a": b""}, many=True)
    rows = b"region,total\n" + b"east,1200\nwest,950\n" * 500_000
    job = b"import pandas as pd; print(pd.read_csv('d.csv').groupby('region').total.sum().to_dict())"
    await show("1,000,000 rows", ["s.py"], {"/work/s.py": job, "/work/d.csv": rows}, many=True, max_fuel=20_000_000_000)


asyncio.run(main())
