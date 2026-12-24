"""Whether a stored file beside a script can take the name of the runtime's module, of numpy, of pandas or of a name
pandas looks for, with the folder last and with it first; whether a planted bytecode file runs in place of its
source under the stock finder; and whether anything of one run survives into the next, from the default
starting image and from an image made by importing numpy and pandas.

Run as part_9_prototype_caller_files.py's docstring says. The built wheel has no `local_imports=`: the folder is put
on the path by the script itself, so the stock finder serves it, not 223 decision 7's source-only finder.
"""

import asyncio
import base64

import wasiverse
from part_9_prototype_caller_files import CallerFiles
from wasiverse import HandleMount

from vfs import AsyncVirtualFileSystem, Authority, Entry, Principal

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
SHADOWS = {
    "/work/random.py": "print('STORED random.py ran')\n",
    "/work/json.py": "print('STORED json.py ran')\n",
    "/work/numpy.py": "print('STORED numpy.py ran')\n",
    "/work/pandas.py": "print('STORED pandas.py ran')\n",
    "/work/pyarrow.py": "print('STORED pyarrow.py ran')\n",
    "/work/helpers.py": "def clean(x):\n    return x\n",
}
LAST = ("import sys\nsys.path.append('/work')\n"
        "import random, json, numpy, pandas, helpers\n"
        "print('random', random.__file__); print('numpy', numpy.__file__); print('pandas', pandas.__file__)\n"
        "print('helpers', helpers.__file__, helpers.clean(21) * 2)\n")
FIRST = LAST.replace("sys.path.append('/work')", "sys.path.insert(0, '/work')")
STATE = ("import sys, random, os, pandas\n"
         "print('seen', getattr(pandas, 'left_by_last_run', None), 'mods', len(sys.modules))\n"
         "pandas.left_by_last_run = 'yes'\n"
         "print('random', random.random(), 'urandom', os.urandom(4).hex(), 'hash', hash('a'))\n")


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write([Entry(path=p, content=b) for p, b in SHADOWS.items()], parents=True, authority=SYSTEM)
    await fs.write(path="/work/last.py", content=LAST, authority=SYSTEM)
    await fs.write(path="/work/first.py", content=FIRST, authority=SYSTEM)
    await fs.write(path="/work/state.py", content=STATE, authority=SYSTEM)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/work", "ann", "read_write", authority=SYSTEM)).success

    async def run(label, argv, **kw):  # noqa: ANN001, ANN003, ANN202
        p = CallerFiles(fs, ANN)
        d = await wasiverse.run_async(argv, program="python3", mounts=[HandleMount(p, "/", writable=True)],
                                      deadline_s=300, memory_bytes=256 << 20, **kw)
        print(f"--- {label}")
        print(f"    exit {d.exit_code} trapped {d.trapped}")
        for line in d.stdout.decode(errors="replace").splitlines()[:10]:
            print(f"    out| {line[:200]}")
        for line in d.stderr.decode(errors="replace").splitlines()[-3:]:
            print(f"    err| {line[:200]}")
        pyc = sorted({c[1] for c in p.calls if "__pycache__" in c[1] or c[1].endswith(".so")})
        writes = [c for c in p.calls if c[0] in ("write", "mkdir", "rename", "unlink")]
        print(f"    provider calls {len(p.calls)}; bytecode or extension paths asked {pyc}; write-shaped calls {writes}")
        return d

    await run("1. folder last (CPython puts it first): which file each name comes from", ["/work/last.py"])
    await run("2. folder first, as CPython places a script's folder", ["/work/first.py"])
    image = wasiverse.make_package_snapshot(("numpy", "pandas"), root=False)
    print(f"--- an image by make_package_snapshot(('numpy', 'pandas'), root=False): image_bytes {image.origin.image_bytes},"
          f" prelude {image.origin.prelude!r}, home {image.origin.home!r}, guest_paths {image.origin.guest_paths!r},"
          f" env_names {image.origin.env_names!r}")
    await run("3. folder last, from that image", ["/work/last.py"], snapshot=image)

    # A bytecode file made by the guest's own interpreter, with the header of helpers.py's size and time.
    maker = ("import os, importlib._bootstrap_external as e, base64\n"
             "st = os.stat('/work/helpers.py')\n"
             "code = compile('def clean(x):\\n    return \"PLANTED\"\\n', '/work/helpers.py', 'exec')\n"
             "print(base64.b64encode(e._code_to_timestamp_pyc(code, int(st.st_mtime), st.st_size)).decode())\n")
    d = await run("4a. make a bytecode file with helpers.py's header", ["-c", maker])
    pyc = base64.b64decode(d.stdout.strip().splitlines()[-1])
    await fs.write(path="/work/__pycache__/helpers.cpython-315.pyc", data=pyc, parents=True, authority=SYSTEM)
    await run("4b. folder last, a planted bytecode file beside helpers.py (stock finder)", ["/work/last.py"])
    await run("4c. the same from the pandas image", ["/work/last.py"], snapshot=image)

    await run("5a. state: first run from the default image", ["/work/state.py"])
    await run("5b. state: second run from the default image", ["/work/state.py"])
    await run("5c. state: first run from the pandas image", ["/work/state.py"], snapshot=image)
    await run("5d. state: second run from the pandas image", ["/work/state.py"], snapshot=image)
    ends = await asyncio.gather(*(wasiverse.run_async(["-c", "import pandas, random; print(random.random())"],
                                                      program="python3", snapshot=image, deadline_s=300,
                                                      memory_bytes=256 << 20) for _ in range(4)))
    print("--- 6. four runs from one image at once:", [(e.exit_code, e.stdout.strip()) for e in ends])
    print("stats", wasiverse.stats())


asyncio.run(main())
