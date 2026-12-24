"""What a Python script's start costs in provider calls and verb calls, with and without numpy and pandas, through a
handle provider over vfs's verbs, on each starting image; and what a folder placed last on the path adds.

Run as part_9_prototype_caller_files.py's docstring says. The built wheel has no `local_imports=`; the stand-in for
it is the script appending its own folder to `sys.path` itself, which puts the folder last as 223 decision 5 does
but keeps the stock finder, not 223 decision 7's source-only one. Clock readings are research only.
"""

import asyncio
import time

import wasiverse
from part_9_prototype_caller_files import CallerFiles
from wasiverse import HandleMount

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
CSV = "region,total\n" + "".join(f"{('east', 'west', 'north')[i % 3]},{i}\n" for i in range(1000))


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    scripts = {
        "/work/s.py": "print(1)\n",
        "/work/np.py": "import numpy as np\nprint(int(np.arange(5).sum()))\n",
        "/work/pd.py": "import pandas as pd\nprint(pd.__version__)\n",
        "/work/report.py": "import pandas as pd\nprint(pd.read_csv('/work/sales.csv').groupby('region')['total'].sum().to_dict())\n",
        "/work/helpers.py": "def clean(x):\n    return x\n",
        "/work/side.py": "import sys\nsys.path.append('/work')\nimport helpers\nprint(helpers.clean(42), helpers.__file__)\n",
        "/work/side_pd.py": "import sys\nsys.path.append('/work')\nimport pandas\nprint('ok')\n",
        "/work/sales.csv": CSV,
    }
    for path, body in scripts.items():
        await fs.write(path=path, content=body, parents=True, authority=SYSTEM)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/work", "ann", "read_write", authority=SYSTEM)).success

    async def run(label, argv, **kw):  # noqa: ANN001, ANN003, ANN202
        p = CallerFiles(fs, ANN)
        t = time.perf_counter()
        d = await wasiverse.run_async(argv, program="python3", mounts=[HandleMount(p, "/", writable=True)],
                                      deadline_s=300, memory_bytes=256 << 20, **kw)
        wall = time.perf_counter() - t
        calls, verbs = p.counts()
        print(f"--- {label}")
        print(f"    exit {d.exit_code} trapped {d.trapped} stdout {d.stdout[:160]!r} stderr {d.stderr[-160:]!r}")
        print(f"    provider calls {len(p.calls)} {dict(calls)}; wasiverse counted {sum(d.files.calls.values())}")
        print(f"    verb calls {len(p.verbs)} {dict(verbs)}; fuel {d.fuel_used}; wall {wall:.2f}s (research)")
        work = [c for c in p.calls if c[1].startswith("/work")]
        other = sorted({c[1] for c in p.calls if not c[1].startswith("/work")})
        print(f"    calls under /work {len(work)}; paths outside /work {len(other)}: {other[:30]}")
        return p

    print("stats before", wasiverse.stats())
    await run("1. python3 /work/s.py (print(1)), default image", ["/work/s.py"])
    await run("1b. the same again (warm)", ["/work/s.py"])
    await run("2. python3 -c 'print(1)'", ["-c", "print(1)"])
    await run("3. python3 /work/np.py (import numpy)", ["/work/np.py"])
    await run("4. python3 /work/pd.py (import pandas)", ["/work/pd.py"])
    await run("5. python3 /work/report.py (read_csv + groupby)", ["/work/report.py"])
    p = await run("6. stand-in: folder appended last, import helpers (stock finder)", ["/work/side.py"])
    print("    calls under /work:", [c for c in p.calls if c[1].startswith("/work")])
    p = await run("7. stand-in: folder appended last, import pandas", ["/work/side_pd.py"])
    misses = sorted({c[1] for c in p.calls if c[1].startswith("/work/") and c[1] != "/work/side_pd.py"})
    print(f"    distinct paths asked under /work besides the script: {len(misses)} {misses[:40]}")
    await run("8. plain image (snapshot=False), import pandas", ["/work/pd.py"], snapshot=False)
    t = time.perf_counter()
    image = wasiverse.make_snapshot("import pandas")
    print(f"--- making an image by `import pandas`: {time.perf_counter() - t:.2f}s (research); "
          f"image_bytes {image.origin.image_bytes}; prelude_fuel {image.origin.prelude_fuel}; kind {image.origin.kind}")
    await run("9. from that image, import pandas", ["/work/pd.py"], snapshot=image)
    await run("10. from that image, read_csv + groupby", ["/work/report.py"], snapshot=image)
    await run("11. from that image, stand-in folder last, import pandas", ["/work/side_pd.py"], snapshot=image)
    print("stats after", wasiverse.stats())


asyncio.run(main())
