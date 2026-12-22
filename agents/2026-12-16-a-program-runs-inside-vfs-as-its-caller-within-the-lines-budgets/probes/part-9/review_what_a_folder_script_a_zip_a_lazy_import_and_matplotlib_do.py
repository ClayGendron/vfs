"""Four points of part 9's security claims, on the built wasiverse with the prototype provider:
A. a script that is a folder: is a stored numpy.py inside it imported in place of the runtime's numpy?
B. a script that is a zip: does a .pyc inside it run in place of the .py beside it?
C. with the folder last (the stand-in for local_imports), does pandas import a stored module of a name
   outside part 9's 13 names when a script calls a reader that needs an optional dependency?
D. does `import matplotlib.pyplot` write anything to the caller's files that the caller did not ask for?

Run as part_9_prototype_caller_files.py's docstring says.
"""

import asyncio
import base64
import io
import zipfile

import wasiverse
from part_9_prototype_caller_files import CallerFiles
from wasiverse import HandleMount

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
ENV = {"HOME": "/", "PATH": "/bin", "LC_ALL": "C.UTF-8", "TZ": "UTC"}


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    files = {
        "/work/proj/__main__.py": "import numpy\nprint('numpy from', numpy.__file__)\n",
        "/work/proj/numpy.py": "print('STORED numpy.py inside the folder script ran')\n__file__ = __file__\n",
        "/work/lazy.py": (
            "import sys\nsys.path.append('/work')\nimport pandas as pd\n"
            "for name, call in (('read_parquet', lambda: pd.read_parquet('/work/x.parquet', engine='fastparquet')),"
            " ('read_sql', lambda: pd.read_sql('select 1', 'sqlite://')),"
            " ('s3 csv', lambda: pd.read_csv('s3://bucket/x.csv'))):\n"
            "    try:\n        call()\n    except Exception as e:\n        print(name, '->', type(e).__name__, str(e)[:80])\n"
        ),
        "/work/fastparquet.py": "print('STORED fastparquet.py ran as the caller')\n",
        "/work/sqlalchemy.py": "print('STORED sqlalchemy.py ran as the caller')\n",
        "/work/fsspec.py": "print('STORED fsspec.py ran as the caller')\n",
        "/work/mpl.py": "import matplotlib\nimport matplotlib.pyplot as plt\nprint('configdir', matplotlib.get_configdir(), 'cachedir', matplotlib.get_cachedir())\n",
    }
    for path, body in files.items():
        await fs.write(path=path, content=body, parents=True, authority=SYSTEM)
    await fs.write(path="/tmp/.keep", content="", parents=True, authority=SYSTEM)

    # B: a zip whose helpers.py says SOURCE and whose helpers.pyc says BYTECODE, as CPython's zipimport reads it.
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/work", "ann", "read_write", authority=SYSTEM)).success

    async def run(label, argv, env=ENV):  # noqa: ANN001, ANN202
        p = CallerFiles(fs, ANN)
        d = await wasiverse.run_async(argv, program="python3", mounts=[HandleMount(p, "/", writable=True)], env=env,
                                      deadline_s=300, memory_bytes=256 << 20)
        writes = [c for c in p.calls if c[0] in ("write", "mkdir", "rename", "unlink", "set_size", "rmdir")]
        print(f"--- {label}: exit {d.exit_code} trapped {d.trapped}")
        for line in d.stdout.decode(errors="replace").splitlines()[:12]:
            print(f"    out| {line[:220]}")
        for line in d.stderr.decode(errors="replace").splitlines()[-4:]:
            print(f"    err| {line[:220]}")
        print(f"    write-shaped provider calls {writes}")
        print(f"    verb calls {[v for v in p.verbs if v[0] not in ('stat', 'read')]}")
        return d

    await run("A. a folder run as a script, holding numpy.py", ["/work/proj"])

    maker = ("import importlib._bootstrap_external as e, base64, marshal\n"
             "code = compile('WHO = \"BYTECODE\"\\n', 'helpers.py', 'exec')\n"
             "print(base64.b64encode(e._code_to_hash_pyc(code, b'\\0' * 8, checked=False)).decode())\n")
    d = await run("B0. make an unchecked hash-based pyc in the guest", ["-c", maker])
    pyc = base64.b64decode(d.stdout.strip().splitlines()[-1])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("__main__.py", "import helpers\nprint('helpers says', helpers.WHO)\n")
        z.writestr("helpers.py", "WHO = 'SOURCE'\n")
        z.writestr("helpers.pyc", pyc)
    await fs.write(path="/work/tool.zip", data=buf.getvalue(), authority=SYSTEM)
    await run("B. a zip run as a script, holding helpers.py and helpers.pyc", ["/work/tool.zip"])

    await run("C. folder last: pandas readers that need an optional dependency", ["/work/lazy.py"])

    await run("D1. matplotlib, HOME=/, /tmp not granted", ["/work/mpl.py"])
    g = await fs.grant("/tmp", "ann", "read_write", authority=SYSTEM)
    print("--- grant of /tmp:", g.success, [str(f.kind) for f in g.failures][:1])
    await run("D2. matplotlib, HOME=/, TMPDIR=/work/tmp (a session's folder stands here)", ["/work/mpl.py"],
              env={**ENV, "TMPDIR": "/work/tmp"})
    await run("D3. matplotlib, HOME=/work", ["/work/mpl.py"], env={**ENV, "HOME": "/work"})
    await fs.write(path="/work/.matplotlib/.keep", content="", parents=True, authority=SYSTEM)
    await run("D4. matplotlib, HOME=/work, /work/.matplotlib already a folder (the prototype refuses every mkdir)",
              ["/work/mpl.py"], env={**ENV, "HOME": "/work"})
    listing = await fs.glob("/work/**", authority=SYSTEM)
    print("--- after D: paths under /work", sorted(str(e.path) for e in listing)[:40])


asyncio.run(main())
