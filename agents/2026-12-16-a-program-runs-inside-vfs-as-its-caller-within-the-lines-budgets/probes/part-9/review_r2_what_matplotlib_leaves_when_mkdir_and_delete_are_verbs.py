"""Round 2 of part 9's review: what `import matplotlib.pyplot` leaves in the caller's files when the provider's
`mkdir`, `unlink` and `rmdir` are vfs verbs as the caller (the prototype refuses all three), with `HOME=/` refused
and a writable temporary folder, as a session's `TMPDIR` is, or a writable working directory (no `cwd=` before 222,
so the guest's directory is `/`; case W grants the caller `/` with `/.matplotlib` occupied by a file to stand in).

Run as part_9_prototype_caller_files.py's docstring says.
"""

import asyncio

import wasiverse
from part_9_prototype_caller_files import CallerFiles
from wasiverse import Errno, HandleMount

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
PLOT = ("import matplotlib\nimport matplotlib.pyplot as plt\nplt.plot([1, 2])\nplt.savefig('/work/p.png')\n"
        "print('cachedir', matplotlib.get_cachedir())\n")


class Writing(CallerFiles):
    async def _change(self, verb, path, **kw):  # noqa: ANN001, ANN003, ANN202
        self.calls.append((verb, path))
        res = await self._verb(verb, path, **kw)
        return None if res is not None and not res.failures else Errno.EACCES

    async def mkdir(self, path):  # noqa: ANN001, ANN201
        return await self._change("mkdir", path)

    async def unlink(self, path):  # noqa: ANN001, ANN201
        return await self._change("delete", path)

    async def rmdir(self, path):  # noqa: ANN001, ANN201
        return await self._change("delete", path)


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/work/plot.py", content=PLOT, parents=True, authority=SYSTEM)
    await fs.write(path="/work/tmp/.keep", content="", parents=True, authority=SYSTEM)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/work", "ann", "read_write", authority=SYSTEM)).success

    async def run(label, env):  # noqa: ANN001, ANN202
        p = Writing(fs, ANN)
        d = await wasiverse.run_async(["/work/plot.py"], program="python3", env=env,
                                      mounts=[HandleMount(p, "/", writable=True)], deadline_s=300,
                                      memory_bytes=256 << 20)
        print(f"--- {label}: exit {d.exit_code} trapped {d.trapped}")
        for line in (d.stdout + d.stderr).decode(errors="replace").splitlines()[-4:]:
            print(f"    | {line[:200]}")
        print(f"    changing verbs {[v for v in p.verbs if v[0] not in ('stat', 'read', 'ls')]}")
        rows = await fs.glob("/**", authority=SYSTEM)
        print(f"    paths now {sorted(str(r.path) for r in rows if 'keep' not in str(r.path))}")

    env = {"HOME": "/", "PATH": "/bin", "LC_ALL": "C.UTF-8", "TZ": "UTC"}
    await run("T1. HOME=/ refused, TMPDIR=/work/tmp", {**env, "TMPDIR": "/work/tmp"})
    await run("T2. the same again", {**env, "TMPDIR": "/work/tmp"})
    await fs.write(path="/.matplotlib", content="occupied", authority=SYSTEM)
    assert (await fs.grant("/", "ann", "read_write", authority=SYSTEM)).success
    await run("W. HOME=/ unusable, /tmp absent, the working directory / writable", env)


asyncio.run(main())
