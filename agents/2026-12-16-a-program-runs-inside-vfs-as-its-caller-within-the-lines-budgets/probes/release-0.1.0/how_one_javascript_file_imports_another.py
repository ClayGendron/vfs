"""How a JavaScript program imports the file beside it, and which provider calls each way of naming it makes.

    timeout 60 <python with wasiverse 0.1.0> -I <this file> <store> <cache>

It asserts nothing. Every call the provider received is printed under the run that made it.
"""

from __future__ import annotations

import asyncio
import errno
import sys

from wasiverse import Mount, Stat, Wasiverse

W = Wasiverse(sys.argv[1], cache_dir=sys.argv[2])


class Files:
    """An async provider of a dict of files, mounted at `/`; `/private` is refused."""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files, self.calls = dict(files), []

    def judge(self, call: str, path: str) -> None:
        self.calls.append(f"{call} {path}")
        if path.startswith("/private/"):
            raise PermissionError(errno.EACCES, "Permission denied", path)

    async def stat(self, path: str) -> Stat:
        self.judge("stat", path)
        if path == "/" or any(name.startswith(path + "/") for name in self.files):
            return Stat("dir")
        if path in self.files:
            return Stat("file", size=len(self.files[path]))
        raise FileNotFoundError(path)

    async def list(self, path: str) -> list[tuple[str, str]]:
        self.judge("list", path)
        inside, found = path.rstrip("/") + "/", {}
        for name in self.files:
            if name.startswith(inside):
                head, _, rest = name[len(inside) :].partition("/")
                found[head] = "dir" if rest else "file"
        return sorted(found.items())

    async def read(self, path: str) -> bytes:
        self.judge("read", path)
        if path not in self.files:
            raise FileNotFoundError(path)
        return self.files[path]


async def show(label: str, words: list[str], files: dict[str, str], word: str = "node", **given: object) -> None:
    provider = Files({name: body.encode() for name, body in files.items()})
    given = {"cwd": "/work", **given}
    done = await W.run_async(word, words, mounts=[Mount(provider, "/")], **given)
    err = [line for line in done.stderr.decode().splitlines() if line.strip()][:2]
    print(f"{label}: exit {done.exit_code} {done.stdout.decode()!r} {err}\n    calls {provider.calls}")


async def main() -> None:
    m = "export const X = 42;"
    use = 'import { X } from "./m.mjs"; console.log(X);'
    await show("ES module, run in its folder", ["s.mjs"], {"/work/s.mjs": use, "/work/m.mjs": m})
    await show("ES module, run from /", ["/work/s.mjs"], {"/work/s.mjs": use, "/work/m.mjs": m}, cwd="/")
    await show("one file, no import", ["s.mjs"], {"/work/s.mjs": "console.log(1)"})
    await show("one file at /", ["/s.mjs"], {"/s.mjs": "console.log(1)"}, cwd="/")
    await show("-e at /", ["-e", "console.log(1)"], {"/a": ""}, cwd="/")
    await show("-e in /work", ["-e", "console.log(1)"], {"/work/a": ""})
    await show("-e importing", ["-e", use], {"/work/m.mjs": m})
    await show("standard input importing", [], {"/work/m.mjs": m}, stdin=use.encode())
    cjs = "module.exports = { X: 42, f: __filename, d: __dirname };"
    ask = 'console.log(JSON.stringify(require("./x")));'
    await show("require('./x') finds x.js", ["s.js"], {"/work/s.js": ask, "/work/x.js": cjs})
    await show("require('./x') finds x/index.js", ["s.js"], {"/work/s.js": ask, "/work/x/index.js": cjs})
    await show(
        "import './x' finds x/index.js",
        ["s.mjs"],
        {"/work/s.mjs": 'import { X } from "./x"; console.log(X);', "/work/x/index.js": m},
    )
    await show("x.js and x/index.js", ["s.js"], {"/work/s.js": ask, "/work/x.js": cjs, "/work/x/index.js": "throw 1"})
    await show("x.js and x.ts", ["s.js"], {"/work/s.js": ask, "/work/x.js": cjs, "/work/x.ts": "throw 1"})
    await show("x (no extension) and x.js", ["s.js"], {"/work/s.js": ask, "/work/x.js": "throw 1", "/work/x": cjs})
    data = {"/work/d.json": '{"a": 41}'}
    await show("import of JSON", ["s.mjs"], {"/work/s.mjs": 'import d from "./d.json"; console.log(d.a + 1);', **data})
    await show(
        "import of JSON, with a type",
        ["s.mjs"],
        {"/work/s.mjs": 'import d from "./d.json" with { type: "json" }; console.log(d.a + 1);', **data},
    )
    await show("require of JSON", ["s.js"], {"/work/s.js": 'console.log(require("./d.json").a + 1);', **data})
    await show(
        "JSON that is code", ["s.js"], {"/work/s.js": 'require("./d.json")', "/work/d.json": "console.log('RAN')"}
    )
    await show(
        "TypeScript under bun",
        ["s.ts"],
        {
            "/work/s.ts": 'import { X } from "./m"; const n: number = X; console.log(n);',
            "/work/m.ts": "export const X: number = 42;",
        },
        word="bun",
    )
    await show(
        "await import()",
        ["s.mjs"],
        {"/work/s.mjs": 'const { X } = await import("./m.mjs"); console.log(X);', "/work/m.mjs": m},
    )
    bare = {"/work/lodash.js": "console.log('RAN')", "/work/node_modules/lodash/index.js": "console.log('RAN')"}
    for word in ("node", "bun", "js", "qjs"):
        await show(
            f"a bare name, {word}, import", ["s.mjs"], {"/work/s.mjs": 'import _ from "lodash";', **bare}, word=word
        )
    await show("a bare name, require", ["s.js"], {"/work/s.js": 'require("lodash");', **bare})
    await show(
        "a bare name, caught",
        ["s.js"],
        {"/work/s.js": 'try { require("lodash"); } catch (e) { console.log(e.message, e.code); }', **bare},
    )
    await show(
        "a built-in with a stored twin",
        ["s.js"],
        {
            "/work/s.js": 'console.log(typeof require("fs").readFileSync);',
            "/work/node_modules/fs/index.js": "throw 1",
            "/work/fs.js": "throw 1",
        },
    )
    await show("a built-in the program lacks", ["s.mjs"], {"/work/s.mjs": 'import s from "node:stream";'})
    await show("a refused built-in", ["s.mjs"], {"/work/s.mjs": 'import s from "node:http";'})
    await show("a missing sibling", ["s.mjs"], {"/work/s.mjs": 'import "./gone.mjs";'})
    await show("a missing sibling, require", ["s.js"], {"/work/s.js": 'require("./gone");'})
    await show(
        "a sibling the caller may not read",
        ["s.mjs"],
        {"/work/s.mjs": 'import "../private/m.mjs";', "/private/m.mjs": m},
    )
    await show(
        "an import of a .cjs",
        ["s.mjs"],
        {"/work/s.mjs": 'import x from "./x.cjs"; console.log(x.X);', "/work/x.cjs": cjs},
    )
    await show(
        "a require of a .mjs", ["s.cjs"], {"/work/s.cjs": 'console.log(require("./m.mjs").X);', "/work/m.mjs": m}
    )
    await show(
        "package.json type module",
        ["s.js"],
        {"/work/s.js": 'console.log(typeof require("fs"));', "/work/package.json": '{"type": "module"}'},
    )
    await show(
        "one file imported twice",
        ["s.mjs"],
        {
            "/work/s.mjs": 'import "./a.mjs"; import "./b.mjs"; import { X } from "./m.mjs"; console.log(X);',
            "/work/a.mjs": 'import "./m.mjs";',
            "/work/b.mjs": 'import "./m.mjs";',
            "/work/m.mjs": m,
        },
    )
    await show("a #! line, ES module", ["s.mjs"], {"/work/s.mjs": "#!/usr/bin/env node\nconsole.log(1);"})
    await show(
        "a #! line, CommonJS", ["s.js"], {"/work/s.js": '#!/usr/bin/env node\nconsole.log(typeof require("fs"));'}
    )
    await show("an unknown option", ["--inspect", "s.js"], {"/work/s.js": "console.log(1)"})
    await show("a missing script", ["gone.js"], {"/work/a": ""})
    tests = {
        "/work/a.test.js": 'import { test } from "bun:test"; test("one", () => {});',
        "/work/sub/b.spec.ts": 'require("bun:test").test("two", () => {});',
        "/work/c.js": "throw 1",
    }
    await show("bun test, no file named", ["test"], tests, word="bun")
    await show("bun test, one file named", ["test", "a.test.js"], tests, word="bun")


asyncio.run(main())
