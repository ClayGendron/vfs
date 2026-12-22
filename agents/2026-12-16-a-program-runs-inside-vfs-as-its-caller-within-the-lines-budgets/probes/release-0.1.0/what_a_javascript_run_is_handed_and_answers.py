"""What a JavaScript run is handed, how it ends, and what its file calls become.

    timeout 100 <python with wasiverse 0.1.0> -I <this file> <store> <cache>

It asserts nothing. The `stat` of the working directory that starts each run is left out of `calls`.
"""

from __future__ import annotations

import asyncio
import errno
import sys

import wasiverse
from wasiverse import Mount, Stat, Wasiverse

W = Wasiverse(sys.argv[1], cache_dir=sys.argv[2])
FUEL, MEMORY = 20_000_000_000, 512 << 20


class Files:
    """An async provider of a dict of files, mounted at `/`; a write to `/kept/ENAME` is refused with that errno."""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files, self.calls, self.folders = {"/work/a": b"", **files}, [], set()

    async def stat(self, path: str) -> Stat:
        self.calls.append(f"stat {path}")
        if path == "/" or path in self.folders or any(name.startswith(path + "/") for name in self.files):
            return Stat("dir")
        if path in self.files:
            return Stat("file", size=len(self.files[path]))
        raise FileNotFoundError(path)

    async def list(self, path: str) -> list[tuple[str, str]]:
        self.calls.append(f"list {path}")
        inside, found = path.rstrip("/") + "/", {}
        for name in self.files:
            if name.startswith(inside):
                head, _, rest = name[len(inside) :].partition("/")
                found[head] = "dir" if rest else "file"
        return sorted(found.items())

    async def read(self, path: str) -> bytes:
        self.calls.append(f"read {path}")
        if path not in self.files:
            raise FileNotFoundError(path)
        if path.endswith("/unreadable.test.js"):
            raise PermissionError(errno.EACCES, "refused")
        return self.files[path]

    async def write(self, path: str, data: bytes) -> None:
        self.calls.append(f"write {path} {len(data)}")
        if path.startswith("/kept/"):
            number = getattr(errno, path.rpartition("/")[2])
            raise OSError(number, "refused")
        self.files[path] = bytes(data)

    async def mkdir(self, path: str) -> None:
        self.calls.append(f"mkdir {path}")
        self.folders.add(path)

    async def remove(self, path: str) -> None:
        self.calls.append(f"remove {path}")
        self.files.pop(path)

    async def rmdir(self, path: str) -> None:
        self.calls.append(f"rmdir {path}")

    async def rename(self, old: str, new: str) -> None:
        self.calls.append(f"rename {old} {new}")
        self.files[new] = self.files.pop(old)


async def show(
    label: str, words: list[str], files: dict[str, bytes] | None = None, word: str = "node", **given: object
) -> None:
    provider = Files(files or {})
    given = {"cwd": "/work", "env": {"HOME": "/"}, "max_fuel": FUEL, "max_memory_bytes": MEMORY, **given}
    try:
        done = await W.run_async(word, words, mounts=[Mount(provider, "/", writable=True)], **given)
    except Exception as error:
        print(f"{label}: raised {type(error).__name__}: {error}")
        return
    err = " / ".join(line.strip() for line in done.stderr.decode().splitlines() if line.strip())[:170]
    out = done.stdout.decode()
    out = repr(out) if len(out) < 260 else f"{len(out)} bytes"
    calls = [call for call in provider.calls if call != "stat /work"]
    print(f"{label}: exit {done.exit_code} stopped {done.stopped} out {out} err {err!r}")
    print(
        f"    fuel {(done.fuel_used or 0) / 1e6:.1f} M, peak {done.peak_memory_bytes / (1 << 20):.1f} MiB, calls {calls if len(calls) < 30 else len(calls)}"
    )


async def main() -> None:
    for word in ("node", "bun", "js", "qjs"):
        manual = wasiverse.manual(word)
        await show(
            f"{word} -v, its manual {len(manual)} characters, line 2 {manual.splitlines()[1]!r}", ["-v"], word=word
        )
    argv = b"console.log(JSON.stringify(process.argv), process.cwd(), JSON.stringify(process.env));"
    await show("argv of a script", ["s.js", "a b", "--c"], {"/work/s.js": argv})
    await show("argv of -e", ["-e", argv.decode(), "a b"])
    await show("argv of bun run", ["run", "s.js", "a"], {"/work/s.js": argv}, word="bun")
    await show("-p", ["-p", "6 * 7"])
    await show("node --help reaching the program", ["--help"])
    await show("a runner's word", ["-Xhost-results", "s.js"], {"/work/s.js": argv})
    await show("node -, a word that is a file here", ["-"], stdin=b"console.log(1)")
    for how in (
        'fs.readFileSync(0, "utf8")',
        'fs.readFileSync("/dev/stdin", "utf8")',
        "process.stdin.readAllSync().toString()",
    ):
        await show(
            f"input by {how}", ["-e", f'const fs = require("fs"); console.log(JSON.stringify({how}))'], stdin=b"a\nb\n"
        )
    await show("no input", ["-e", 'console.log(JSON.stringify(require("fs").readFileSync(0, "utf8")))'])
    await show("process.stdin.on", ["-e", 'process.stdin.on("data", () => {})'], stdin=b"a")
    await show("the program is the input", [], stdin=b"console.log(6 * 7)")
    for code in (
        "process.exit(3)",
        "process.exit(300)",
        "process.exitCode = 4",
        "process.exitCode = 4; process.exit()",
        "console.log('before'); throw new Error('boom')",
        "Promise.reject(new Error('later'))",
        "let x = ;",
        "function f() { f(); } f()",
        "try { (function f() { f(); })() } catch (e) { console.log(e.name) }",
    ):
        await show(f"end: {code}", ["-e", code])
    await show(
        "timers and promises",
        ["s.mjs"],
        {
            "/work/s.mjs": b"setTimeout(() => console.log('timer'), 20); Promise.resolve().then(() => console.log('promise')); console.log('first'); await new Promise(r => setTimeout(r, 5)); console.log('awaited');"
        },
    )
    await show(
        "an await nothing settles",
        ["s.mjs"],
        {"/work/s.mjs": b"console.log('a'); await new Promise(() => {}); console.log('never');"},
    )
    await show("a timer of an hour, 1 s allowed", ["-e", "setTimeout(() => {}, 3600000)"], timeout_s=1)
    await show("a loop, 100 M of fuel", ["-e", "for (;;) {}"], max_fuel=100_000_000)
    await show(
        "a caught allocation past the memory",
        ["-e", "try { new Uint8Array(600 * 1024 * 1024) } catch (e) { console.log(e.name, e.message) }"],
    )
    await show("allocations past the memory", ["-e", "const a = []; for (;;) a.push(new Uint8Array(16 << 20))"])
    await show("an allocation of 400 MiB", ["-e", "console.log(new Uint8Array(400 << 20).length)"])
    await show("await in -e", ["-e", "await 1"])
    await show("await in -e with an import", ["-e", 'import "node:fs"; console.log(await 1)'])
    await show("await in a .js that requires", ["s.js"], {"/work/s.js": b'require("fs"); await 1'})
    fs = 'const fs = require("fs"); '
    await show(
        "a read and a write",
        ["-e", fs + 'fs.writeFileSync("out.txt", fs.readFileSync("in.txt", "utf8").toUpperCase())'],
        {"/work/in.txt": b"hello"},
    )
    await show(
        "a write to a file that is there", ["-e", fs + 'fs.writeFileSync("in.txt", "new")'], {"/work/in.txt": b"hello"}
    )
    await show("an append", ["-e", fs + 'fs.appendFileSync("in.txt", "!")'], {"/work/in.txt": b"hello"})
    await show(
        "fs/promises",
        ["s.mjs"],
        {
            "/work/s.mjs": b'import { readFile, writeFile } from "node:fs/promises"; await writeFile("o", await readFile("in.txt"));',
            "/work/in.txt": b"\xff\x00",
        },
    )
    await show(
        "Bun.write and Bun.file",
        ["-e", 'await Bun.write("o.json", JSON.stringify(await Bun.file("d.json").json()))'],
        {"/work/d.json": b'{"a":1}'},
        word="bun",
    )
    await show(
        "the same without await",
        ["-e", 'Bun.file("d.json").json().then(d => Bun.write("o.json", JSON.stringify(d)))'],
        {"/work/d.json": b'{"a":1}'},
        word="bun",
    )
    await show(
        "rename, mkdir, unlink",
        [
            "-e",
            fs + 'fs.mkdirSync("n/m", { recursive: true }); fs.renameSync("in.txt", "b.txt"); fs.unlinkSync("b.txt")',
        ],
        {"/work/in.txt": b"hello"},
    )
    await show(
        "a missing file, caught",
        ["-e", fs + 'try { fs.readFileSync("gone") } catch (e) { console.log(e.code, e.message) }'],
    )
    for name in ("EACCES", "EROFS", "ESTALE", "EDQUOT", "EFBIG", "ENOSPC"):
        path = f"/kept/{name}"
        await show(
            f"a write refused with {name}, caught",
            ["-e", fs + f'try {{ fs.writeFileSync("{path}", "x") }} catch (e) {{ console.log(e.code, e.message) }}'],
            {path: b"1"},
        )
    await show(
        "a write refused, not caught", ["-e", fs + 'fs.writeFileSync("/kept/ESTALE", "x")'], {"/kept/ESTALE": b"1"}
    )
    await show(
        "bun:sqlite on a stored file",
        [
            "-e",
            'import { Database } from "bun:sqlite"; const d = new Database("t.db"); d.exec("create table t(a); insert into t values (42)"); console.log(d.query("select a from t").get().a); d.close();',
        ],
        word="bun",
    )
    await show("a tmpdir", ["-p", 'require("os").tmpdir()'], env={"TMPDIR": "/work/tmp"})
    await show("the door with no tools", ["-e", 'require("wasiverse:host").tools.search({})'])
    lines = b"".join(b'{"id": %d, "total": 12.5}\n' % i for i in range(400_000))
    for size in (0.25, 1, 2, 4, 5):
        body = lines[: int(size * (1 << 20))].rsplit(b"\n", 1)[0]
        await show(
            f"decode {size} MiB of UTF-8",
            ["-e", fs + 'console.log(fs.readFileSync("in.txt", "utf8").length)'],
            {"/work/in.txt": body},
        )
    body = lines[: 1 << 20].rsplit(b"\n", 1)[0]
    await show(
        "decode 1 MiB as latin1",
        ["-e", fs + 'console.log(fs.readFileSync("in.txt", "latin1").length)'],
        {"/work/in.txt": body},
    )
    await show(
        "decode 1 MiB of standard input", ["-e", fs + 'console.log(fs.readFileSync(0, "utf8").length)'], stdin=body
    )
    await show(
        "parse 1 MiB of JSON lines",
        [
            "-e",
            fs
            + 'let n = 0; for (const l of fs.readFileSync("in.txt", "utf8").split("\\n")) n += JSON.parse(l).total; console.log(n)',
        ],
        {"/work/in.txt": body},
    )
    await show(
        "import 1 MiB of JSON",
        ["s.mjs"],
        {
            "/work/s.mjs": b'import d from "./d.json"; console.log(d.length)',
            "/work/d.json": b"[" + body.replace(b"\n", b",") + b"]",
        },
    )
    await show("write 10 MiB of text", ["-e", fs + 'fs.writeFileSync("o", "x".repeat(10 << 20))'])
    await show("print 1 MiB of text", ["-e", 'console.log("x".repeat(1 << 20))'])
    small = 'const b = fs.readFileSync("in.txt"); let s = ""; for (let i = 0; i < b.length; i += 8192) s += String.fromCharCode.apply(null, b.subarray(i, i + 8192)); console.log(s.length)'
    await show("decode 10 MiB of ASCII in pieces of 8 KiB", ["-e", fs + small], {"/work/in.txt": lines[: 10 << 20]})
    await show(
        "hash 10 MiB of bytes",
        [
            "-e",
            fs
            + 'console.log(require("crypto").createHash("sha256").update(fs.readFileSync("in.txt")).digest("hex").length)',
        ],
        {"/work/in.txt": lines[: 10 << 20]},
    )
    types = b"const n: number = 41; console.log(n + 1)"
    for word, name in (("bun", "s.js"), ("bun", "s.mjs"), ("bun", "s.ts"), ("node", "s.ts")):
        await show(f"types in {name} under {word}", [name], {f"/work/{name}": types}, word=word)
    await show(
        "types in an imported m.js under bun",
        ["s.mjs"],
        {"/work/s.mjs": b'import "./m.js"', "/work/m.js": types},
        word="bun",
    )
    await show("types in bun -e", ["-e", types.decode()], word="bun")
    await show("types in bun's input", [], stdin=types, word="bun")
    await show("types in node -e", ["-e", types.decode()])
    await show("import ./x beside x.jsx", ["s.mjs"], {"/work/s.mjs": b'import "./x"', "/work/x.jsx": b"1"})
    await show(
        "import of a .js that sets module.exports",
        ["s.mjs"],
        {"/work/s.mjs": b'import x from "./x.js"', "/work/x.js": b"module.exports = 1"},
    )
    await show(
        "import with no name of a .cjs",
        ["s.mjs"],
        {"/work/s.mjs": b'import "./x.cjs"', "/work/x.cjs": b"exports.a = 1"},
    )
    await show(
        "require of a .js that exports",
        ["s.js"],
        {"/work/s.js": b'require("./x.js")', "/work/x.js": b"export const a = 1"},
    )
    await show("await below a comment naming require(", ["s.js"], {"/work/s.js": b"// no require( here\nawait 1"})
    await show("a throw in an ES module file", ["s.mjs"], {"/work/s.mjs": b"console.log(1);\nthrow new Error('boom')"})
    await show("a throw in a CommonJS file", ["s.cjs"], {"/work/s.cjs": b"console.log(1);\nthrow new Error('boom')"})
    await show(
        "the code of each import error",
        ["-e", 'for (const n of ["./no", "no"]) try { require(n) } catch (e) { console.log(e.code, e.message) }'],
    )
    one = b"const { test, expect } = require('bun:test'); test('one', () => expect(1).toBe(1))"
    spread = {
        "/work/a.test.js": one,
        "/work/node_modules/p/b.test.js": b"console.log('in node_modules')",
        "/work/.h/c.spec.mjs": b"console.log('hidden')",
        "/work/d.test.cjs": b"console.log('cjs')",
    }
    await show("bun test over four folders", ["test"], spread, word="bun")
    await show(
        "bun test, one file of two not readable",
        ["test"],
        {"/work/a.test.js": one, "/work/unreadable.test.js": one},
        word="bun",
    )
    await show("bun test, no test file", ["test"], word="bun")
    await show("a loop after a line, 100 M of fuel", ["-e", "console.log(1); for (;;) {}"], max_fuel=100_000_000)
    await show(
        "decode 4 MiB of two-byte characters",
        ["-e", fs + 'console.log(fs.readFileSync("in.txt", "utf8").length)'],
        {"/work/in.txt": "é".encode() * (2 << 20)},
    )


asyncio.run(main())
