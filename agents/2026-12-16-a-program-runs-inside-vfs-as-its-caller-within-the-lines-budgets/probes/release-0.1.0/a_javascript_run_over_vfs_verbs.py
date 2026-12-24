"""JavaScript runs over real vfs verbs: the verb calls of an import, a stored `bun:sqlite` database, a planted file.

Run from the repository root, with a program store already filled:

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 60 uv run --no-sync --with wasiverse==0.1.0 python <this file>

The provider and the write guard are the throwaway prototype of `a_prototype_write_half_over_vfs_verbs.py`, whose
definitions are read from the file beside this one. It counts and prints, and asserts nothing.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from pathlib import Path
from typing import Any

from wasiverse import Mount, Wasiverse

from vfs import AsyncVirtualFileSystem, Authority, Principal

SOURCE = Path(__file__).with_name("a_prototype_write_half_over_vfs_verbs.py").read_text()
PROTOTYPE: dict[str, Any] = {"__name__": __name__}
exec(compile(SOURCE.rstrip().removesuffix("asyncio.run(main())"), "prototype", "exec"), PROTOTYPE)

SYSTEM, ANN, BOB = PROTOTYPE["SYSTEM"], PROTOTYPE["ANN"], Authority.of(Principal("bob"))
W = Wasiverse()


async def run(label: str, fs: AsyncVirtualFileSystem, word: str, words: list[str]) -> None:
    files = PROTOTYPE["Files"](fs)
    done = await W.run_async(
        word,
        words,
        mounts=[Mount(files, "/", writable=True)],
        cwd="/work",
        max_fuel=20_000_000_000,
        max_memory_bytes=512 << 20,
    )
    error = (done.stderr.decode().strip().splitlines() or [""])[0]
    print(f"{label}: exit {done.exit_code} {done.stdout.decode()!r} {error}")
    print(f"    {len(files.verbs)} verb calls {dict(Counter(name for name, *_ in files.verbs))}")
    if len(files.verbs) < 30:
        print("    " + ", ".join(" ".join(str(part) for part in verb) for verb in files.verbs))


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.cli("true", authority=SYSTEM)

    async def keep(path: str, content: str, who: Authority = SYSTEM) -> None:
        answer = await fs.write(path=path, content=content, authority=who, parents=who is SYSTEM)
        if who is BOB:
            print(f"bob writes {path}: {[str(error.kind) for error in answer.failures] or 'kept'}")

    for path, body in {
        "/work/one.mjs": "console.log(1)",
        "/work/exact.mjs": 'import { n } from "./m.mjs"; console.log(n)',
        "/work/m.mjs": "export const n = 42",
        "/work/bare.js": 'console.log(require("./x"))',
        "/work/named.js": 'console.log(require("./x.js"))',
        "/work/x.js": 'module.exports = "the real x.js"',
        "/work/folder.js": 'console.log(require("./f"))',
        "/work/f/index.js": "module.exports = 1",
        "/work/missing.js": 'require("./gone")',
    }.items():
        await keep(path, body)
    for name in ("one.mjs", "exact.mjs", "bare.js", "folder.js", "missing.js"):
        await run(name, fs, "node", [name])

    make = 'const { Database } = require("bun:sqlite"); const d = new Database("%s");'
    table = 'd.run("create table t(a)"); d.run("insert into t values (42)");'
    await run("sqlite: a table and a row", fs, "bun", ["-e", make % "t.db" + table + "d.close()"])
    again = 'console.log(d.query("select a from t").get().a); d.run("insert into t values (43)"); console.log(d.query("select count(*) c from t").get().c)'
    await run("sqlite: read, and one row more", fs, "bun", ["-e", make % "t.db" + again])
    await run(
        "sqlite: opened and read alone",
        fs,
        "bun",
        ["-e", make % "t.db" + 'console.log(d.query("select count(*) c from t").get().c)'],
    )
    await run("sqlite: never closed", fs, "bun", ["-e", make % "u.db" + table])
    await run(
        "sqlite: read what was never closed",
        fs,
        "bun",
        ["-e", make % "u.db" + 'console.log(d.query("select a from t").get().a)'],
    )
    await run("sqlite: in memory", fs, "bun", ["-e", make % ":memory:" + table])
    for path in ("/work", "/trash/work", "/dev"):
        listed = await fs.ls(path, authority=SYSTEM)
        print(
            f"ls {path}: {sorted(str(row.path) for row in listed.rows)} {[str(error.kind) for error in listed.failures]}"
        )

    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.grant("/work", "ann", "read_write", authority=SYSTEM)
    await fs.grant("/work", "bob", "add", authority=SYSTEM)
    await keep("/work/x.js", 'module.exports = "BOB CHANGED x.js"', BOB)
    await keep("/work/x", 'module.exports = "BOB PLANTED x"', BOB)
    await run("ann requires ./x", fs, "node", ["bare.js"])
    await run("ann requires ./x.js", fs, "node", ["named.js"])


asyncio.run(main())
