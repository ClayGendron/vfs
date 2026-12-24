"""Where the job of part 9's job probe meets part 5's defaults (fuel 20,000,000,000, memory 256 MiB, a 30 s
deadline handed as deadline_s), on wasiverse's default image and on a numpy and pandas package image, at
500,000 and 1,000,000 rows; and what making the package image costs once. Wall times are research only.

Run as part_9_prototype_caller_files.py's docstring says.
The job and its data are copied from part 9's job probe, whose import would run it.
"""

import asyncio
import time

import wasiverse
from part_9_prototype_caller_files import CallerFiles
from wasiverse import HandleMount

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
MIB = 1 << 20
REGIONS = ("east", "west", "north", "south")


def sales(rows: int) -> str:
    return "day,region,product,qty,price\n" + "".join(
        f"2026-{1 + i % 12:02d}-{1 + i % 28:02d},{REGIONS[i % 4]},p{i % 50},{1 + i % 9},{(i % 997) / 10:.2f}\n"
        for i in range(rows))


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


DEFAULTS = {"fuel": 20_000_000_000, "memory_bytes": 256 * MIB, "deadline_s": 30}


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/work/job.py", content=JOB, parents=True, authority=SYSTEM)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/work", "ann", "read_write", authority=SYSTEM)).success
    t = time.monotonic()
    image = wasiverse.make_package_snapshot(("numpy", "pandas"), root=False)
    print(f"image made: {image.origin.image_bytes} bytes, {time.monotonic() - t:.2f}s wall (research)")
    for rows in (500_000, 1_000_000):
        body = sales(rows)
        await fs.write(path="/work/big.csv", content=body, authority=SYSTEM)
        print(f"=== {rows} rows, {len(body.encode())} bytes, under part 5's defaults")
        for name, snap in (("default image", True), ("pandas image", image)):
            p = CallerFiles(fs, ANN)
            t = time.monotonic()
            d = await wasiverse.run_async(["/work/job.py"], program="python3", snapshot=snap,
                                          mounts=[HandleMount(p, "/", writable=True)], **DEFAULTS)
            print(f"    {name}: exit {d.exit_code} trapped {d.trapped} fuel {d.fuel_used} verb calls {len(p.verbs)}"
                  f" wall {time.monotonic() - t:.2f}s (research) stdout {d.stdout.strip()[-40:]!r}"
                  f" stderr {d.stderr.strip()[-120:]!r}")


asyncio.run(main())
