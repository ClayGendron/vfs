"""The whole path a caller sees, as far as the built wheel can run it without parts 6 and 222 to 223: a script
stored in vfs, run by `python3`, reading a CSV its caller may read with pandas, importing the file beside it,
writing a result its caller may write, refused at a file its caller may not read, running a file another caller
wrote with its own rights, and ended by fuel, memory and a count of verb calls; then the fuel and the least
linear memory a realistic pandas job needs at three sizes, from the default image and from an image that has
imported numpy and pandas.

Run as part_9_prototype_caller_files.py's docstring says. `exec` and a line cannot be run: part 6 is not built,
so `run_async` is called directly with the prototype provider, and the folder is put on the path by the script
itself (the stand-in for `local_imports`). Clock readings are research only.
"""

import asyncio
import time

import wasiverse
from part_9_prototype_caller_files import CallerFiles
from wasiverse import HandleMount

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
MIB = 1 << 20
REGIONS = ("east", "west", "north", "south")


def sales(rows: int) -> str:
    return "day,region,product,qty,price\n" + "".join(
        f"2026-{1 + i % 12:02d}-{1 + i % 28:02d},{REGIONS[i % 4]},p{i % 50},{1 + i % 9},{(i % 997) / 10:.2f}\n"
        for i in range(rows))


REPORT = (
    "import sys\nsys.path.append('/work')\n"
    "import pandas as pd\nfrom helpers import clean\n"
    "df = clean(pd.read_csv('/work/sales.csv'))\n"
    "df['total'] = df['qty'] * df['price']\n"
    "out = df.groupby('region')['total'].sum().round(2)\n"
    "out.to_csv('/work/out.csv')\n"
    "print(out.to_dict())\n"
)
JOB = (
    "import pandas as pd\n"
    "df = pd.read_csv('/work/big.csv', parse_dates=['day'])\n"
    "df['total'] = df['qty'] * df['price']\n"
    "regions = pd.DataFrame({'region': ['east', 'west', 'north', 'south'], 'manager': ['a', 'b', 'c', 'd']})\n"
    "m = df.merge(regions, on='region')\n"
    "g = m.groupby(['manager', m['day'].dt.month])['total'].agg(['sum', 'mean', 'count'])\n"
    "g.to_csv('/work/job_out.csv')\n"
    "print(len(df), len(g))\n"
)


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    files = {
        "/work/sales.csv": sales(1000),
        "/work/helpers.py": "def clean(df):\n    return df.dropna()\n",
        "/work/report.py": REPORT,
        "/work/peek.py": "import pandas as pd\nprint(pd.read_csv('/private/secret.csv'))\n",
        "/work/alice-only.txt": "alice's note\n",
        "/work/job.py": JOB,
        "/private/secret.csv": "a,b\n1,2\n",
        "/shared/s.py": "import sys\nsys.path.append('/shared')\nimport helpers\nhelpers.run()\n",
        "/shared/helpers.py": "def run():\n    try:\n        print('helpers read:', open('/work/alice-only.txt').read().strip())\n"
                              "    except OSError as e:\n        print('helpers refused:', e.errno)\n",
    }
    for path, body in files.items():
        await fs.write(path=path, content=body, parents=True, authority=SYSTEM)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/work", "alice", "read_write", authority=SYSTEM)).success
    assert (await fs.grant("/shared", "alice", "read_write", authority=SYSTEM)).success
    assert (await fs.grant("/shared", "bob", "read_write", authority=SYSTEM)).success

    async def run(label, argv, who=ALICE, verb_budget=None, quiet=False, **kw):  # noqa: ANN001, ANN003, ANN202, PLR0913
        p = CallerFiles(fs, who, verb_budget=verb_budget)
        kw.setdefault("memory_bytes", 256 * MIB)
        kw.setdefault("fuel", 20_000_000_000)
        t = time.perf_counter()
        d = await wasiverse.run_async(argv, program="python3", mounts=[HandleMount(p, "/", writable=True)],
                                      deadline_s=600, **kw)
        wall = time.perf_counter() - t
        if not quiet:
            _, verbs = p.counts()
            print(f"--- {label}")
            print(f"    exit {d.exit_code} trapped {d.trapped} fuel {d.fuel_used} wall {wall:.2f}s (research)")
            print(f"    stdout {d.stdout[-300:]!r}")
            if d.stderr:
                print(f"    stderr {d.stderr[-240:]!r}")
            print(f"    verb calls {len(p.verbs)} {dict(verbs)}; provider calls {len(p.calls)}")
        return d, p

    await run("1. alice: read_csv, import the file beside it, write a result", ["/work/report.py"])
    out = await fs.read(path="/work/out.csv", authority=ALICE)
    print(f"    /work/out.csv as stored: {out.rows[0].content!r}")
    await run("2. alice: read a file she may not read", ["/work/peek.py"])
    await run("3. alice runs /shared/s.py, which imports bob's /shared/helpers.py", ["/shared/s.py"])
    await run("3b. bob runs the same script", ["/shared/s.py"], who=BOB)
    await run("4. fuel of 1,000,000,000", ["/work/report.py"], fuel=1_000_000_000)
    await run("5. memory of 48 MiB", ["/work/report.py"], memory_bytes=48 * MIB)
    await run("6. a count of 8 verb calls", ["/work/report.py"], verb_budget=8)
    image = wasiverse.make_package_snapshot(("numpy", "pandas"), root=False)
    try:
        await run("7a. from the image under 64 MiB", ["/work/report.py"], snapshot=image, memory_bytes=64 * MIB)
    except Exception as exc:  # noqa: BLE001
        print(f"--- 7a. from the image under 64 MiB: raised before the run: {type(exc).__name__}: {exc}")
    for mib in (16, 24, 32, 48):
        d, _ = await run("", ["-c", "print(1)"], quiet=True, memory_bytes=mib * MIB)
        print(f"--- 7b. -c 'print(1)' on the default image under {mib} MiB: exit {d.exit_code} trapped {d.trapped}")
    await run("7. from the image: the same report", ["/work/report.py"], snapshot=image)
    await run("8. from the image: fuel of 1,000,000,000", ["/work/report.py"], snapshot=image, fuel=1_000_000_000)

    for rows in (10_000, 100_000, 300_000):
        body = sales(rows)
        await fs.write(path="/work/big.csv", content=body, authority=SYSTEM)
        print(f"=== a pandas job over {rows} rows, {len(body.encode())} bytes")
        for name, snap in (("default image", True), ("pandas image", image)):
            least = None
            for mib in (64, 96, 128, 192, 256, 384):
                if snap is not True and mib * MIB < image.origin.image_bytes:
                    continue  # wasiverse refuses, before the run, an image larger than memory_bytes (SnapshotMismatch)
                d, p = await run("", ["/work/job.py"], quiet=True, snapshot=snap, memory_bytes=mib * MIB, fuel=200_000_000_000)
                if d.exit_code == 0:
                    least = mib
                    print(f"    {name}: least memory {mib} MiB; fuel {d.fuel_used}; verb calls {len(p.verbs)};"
                          f" provider calls {len(p.calls)}; stdout {d.stdout.strip()!r}")
                    break
            if least is None:
                print(f"    {name}: did not run at 384 MiB: {d.exit_code} {d.trapped} {d.stderr[-160:]!r}")
    print("stats", wasiverse.stats())


asyncio.run(main())
