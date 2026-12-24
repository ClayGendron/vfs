"""How much linear memory and fuel the Python program needs to import numpy or pandas and read a small CSV.

Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && timeout 600 uv run --no-sync python <this file>

For each program text it runs `run_async` with `memory_bytes` from 48 MiB upward and prints the end of
each run, so the smallest bound that runs it is read off the output. It also prints what `on_output`
receives when a stream passes `output_bytes`, and whether `Completed.stdout` still holds the head.
Clock readings are research only.
"""

import asyncio
import os
import pathlib
import shutil

BUILD = pathlib.Path("/home/user/wasi-python/build")
STORE = pathlib.Path("/tmp/claude-0/s/996450330415/scratchpad/p5store-mem")
shutil.rmtree(STORE, ignore_errors=True)
STORE.mkdir(parents=True)
for name in ("MANIFEST", "SHA256SUMS", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"):
    os.link(BUILD / "artifacts" / name, STORE / name)
os.environ["WASIVERSE_ARTIFACTS"] = str(STORE)
os.environ["WASIVERSE_CACHE"] = str(BUILD / "wasiverse-test-cache")

import wasiverse  # noqa: E402
from wasiverse import Mount, Stat  # noqa: E402

MiB = 1 << 20
CSV = b"region,total\n" + b"".join(f"r{i % 7},{i}\n".encode() for i in range(1000))


class Csv:
    async def stat(self, path: str) -> Stat:
        if path == "/":
            return Stat("dir")
        if path == "/d.csv":
            return Stat("file", len(CSV))
        raise FileNotFoundError(2, "no", path)

    async def list(self, path: str) -> list[str]:
        return ["d.csv"]

    async def read(self, path: str) -> bytes:
        return CSV


TEXTS = {
    "print": "print('ok')",
    "numpy": "import numpy as np\nprint(int(np.arange(1000).sum()))",
    "pandas read_csv": "import pandas as pd\ndf = pd.read_csv('/w/d.csv')\nprint(df.groupby('region')['total'].sum().sum())",
}


async def main() -> None:
    for label, text in TEXTS.items():
        for mib in (48, 64, 96, 128, 160, 192, 256, 384):
            try:
                done = await wasiverse.run_async(
                    ["-c", text], program="python3", mounts=[Mount(Csv(), "/w")], memory_bytes=mib * MiB
                )
                end = f"exit {done.exit_code} trapped {done.trapped!r} fuel_used {done.fuel_used} stdout {done.stdout[-40:]!r} stderr {done.stderr[-90:]!r}"
            except BaseException as exc:  # noqa: BLE001 - the probe reports whatever ended the run
                end = f"raised {type(exc).__name__}: {str(exc)[:160]}"
            print(f"{label:16} memory_bytes {mib:4} MiB: {end}")
            if "exit 0" in end:
                break

    chunks: list[tuple[str, int, bool]] = []
    done = await wasiverse.run_async(
        ["-c", "import sys\nsys.stdout.write('x' * (3 * 2**20))\nsys.stdout.flush()\nprint('err', file=sys.stderr)"],
        program="python3",
        output_bytes=MiB,
        on_output=lambda c: chunks.append((c.stream, len(c.data), c.cut)),
    )
    print("on_output chunks (stream, bytes, cut):", chunks)
    print(f"with on_output: stdout {len(done.stdout)} bytes, stderr {done.stderr!r}, truncated {done.truncated}")


asyncio.run(main())
