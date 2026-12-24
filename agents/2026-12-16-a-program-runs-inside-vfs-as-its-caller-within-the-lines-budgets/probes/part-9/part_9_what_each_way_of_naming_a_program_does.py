"""What `python3` does today with a script path, `-c`, `-m`, standard input and its other flags, through a handle
provider over vfs's verbs: the words it takes, what it reads, its status, what `sys.argv`, `sys.path`,
`sys.flags`, the environment and a traceback show, and whether any host path reaches the program's output.

Run as part_9_prototype_caller_files.py's docstring says. The built wheel has no `cwd=` (222) and no
`local_imports=` (223); what they change is read in their texts, not run here.
"""

import asyncio
import re

import wasiverse
from part_9_prototype_caller_files import CallerFiles
from wasiverse import HandleMount

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
ENV = {"HOME": "/", "PATH": "/bin", "LC_ALL": "C.UTF-8", "TZ": "UTC"}
HOSTISH = re.compile(rb"/home/|/root|/tmp/claude|wasi-python|site-packages|\.venv|/build/")
SHOW = (
    "import sys, os\n"
    "print('argv', sys.argv)\n"
    "print('path', sys.path)\n"
    "print('flags', 'isolated', sys.flags.isolated, 'safe_path', sys.flags.safe_path, 'no_site', sys.flags.no_site,"
    " 'dont_write_bytecode', sys.flags.dont_write_bytecode, 'ignore_environment', sys.flags.ignore_environment)\n"
    "print('exe', sys.executable, 'prefix', sys.prefix, 'cwd', os.getcwd())\n"
    "print('env', sorted(os.environ.items()))\n"
    "print('main_file', globals().get('__file__'))\n"
)


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    files = {
        "/work/show.py": SHOW,
        "/work/boom.py": "import helpers_absent_name\n",
        "/work/bad.py": "def f():\n    return 1 / 0\nf()\n",
        "/work/pdbad.py": "import pandas as pd\npd.read_csv('/work/nothere.csv')\n",
        "/work/mod.py": "print('mod ran', __name__)\n",
        "/work/exit3.py": "import sys\nsys.exit(3)\n",
        "/work/exitmsg.py": "import sys\nsys.exit('a message')\n",
        "/s.py": "print('the top-level s.py ran')\n",
        "/work/s.py": "print('the /work s.py ran')\n",
        "/work/pkgdir/__main__.py": "print('a folder run as a script')\n",
    }
    for path, body in files.items():
        await fs.write(path=path, content=body, parents=True, authority=SYSTEM)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/work", "ann", "read_write", authority=SYSTEM)).success
    assert (await fs.grant("/s.py", "ann", "read", authority=SYSTEM)).success

    async def run(label, argv, stdin=None, env=ENV):  # noqa: ANN001, ANN202
        p = CallerFiles(fs, ANN)
        d = await wasiverse.run_async(argv, program="python3", mounts=[HandleMount(p, "/", writable=True)], env=env,
                                      stdin=stdin, deadline_s=300, memory_bytes=256 << 20)
        writes = [c for c in p.calls if c[0] in ("write", "mkdir", "rename", "unlink", "set_size")]
        host = sorted({m.group(0) for m in HOSTISH.finditer(d.stdout + d.stderr)})
        print(f"--- {label}: argv {argv!r} stdin {stdin!r}")
        print(f"    exit {d.exit_code} trapped {d.trapped}")
        for line in d.stdout.decode(errors="replace").splitlines()[:12]:
            print(f"    out| {line[:400]}")
        for line in d.stderr.decode(errors="replace").splitlines()[-8:]:
            print(f"    err| {line[:300]}")
        print(f"    provider calls {len(p.calls)}; verb calls {len(p.verbs)}; paths read {sorted({v[1] for v in p.verbs if v[0] == 'read'})}")
        print(f"    write-shaped calls {writes}; host-looking text in output {host}")

    await run("A. a script by absolute path", ["/work/show.py", "a", "b c"])
    await run("B. a script by a relative name (no cwd before 222)", ["s.py"])
    await run("C. -c", ["-c", SHOW, "x", "y"])
    await run("D. -m of a module the runtime ships (json.tool) with input", ["-m", "json.tool"], stdin=b'{"a": 1}')
    await run("E. -m of a stored module, no folder on the path", ["-m", "mod"])
    await run("F. no words: the program is read from standard input", [], stdin=b"import sys\nprint('stdin ran', sys.argv)\n")
    await run("G. '-' and words: the program from standard input", ["-", "p", "q"], stdin=b"import sys\nprint(sys.argv)\n")
    await run("H. no words and no input", [])
    await run("I. -i", ["-i", "-c", "print(1)"])
    await run("J. -V", ["-V"])
    await run("K. -u, -I, -E, -s, -B, -X dev before -c", ["-u", "-I", "-E", "-s", "-B", "-X", "dev", "-c", "print('flags ok')"])
    await run("L. -O", ["-O", "-c", "print(1)"])
    await run("M. -W error", ["-W", "error", "-c", "print(1)"])
    await run("N. -h", ["-h"])
    await run("O. an import the runtime lacks, from a stored script", ["/work/boom.py"])
    await run("P. a traceback in a stored script", ["/work/bad.py"])
    await run("Q. a traceback inside pandas", ["/work/pdbad.py"])
    await run("R. a script that is absent", ["/work/absent.py"])
    await run("S. sys.exit(3) and sys.exit('a message')", ["/work/exit3.py"])
    await run("S2.", ["/work/exitmsg.py"])
    await run("T. a folder holding __main__.py, run as a script", ["/work/pkgdir"])
    await run("U. PYTHONPATH, PYTHONSTARTUP and PYTHONSAFEPATH in env", ["-c", "import sys; print(sys.path)"],
              env={**ENV, "PYTHONPATH": "/work", "PYTHONSTARTUP": "/work/mod.py", "PYTHONSAFEPATH": ""})
    await run("V. what a program reaches of the host", ["-c",
              "import os, platform\nprint(platform.platform(), os.uname().nodename)\n"
              "for m in ('socket', 'subprocess', 'ssl', 'ctypes', 'threading'):\n"
              "    try:\n        __import__(m); print(m, 'imports')\n    except Exception as e:\n        print(m, type(e).__name__)\n"
              "import subprocess\ntry:\n    subprocess.run(['ls'])\nexcept Exception as e:\n    print('subprocess.run', type(e).__name__, e)\n"
              "import socket\ntry:\n    socket.create_connection(('example.com', 80), timeout=1)\nexcept Exception as e:\n    print('connect', type(e).__name__, e)\n"
              "try:\n    print(open('/etc/passwd').read()[:20])\nexcept OSError as e:\n    print('/etc/passwd', e.errno)\n"])


asyncio.run(main())
