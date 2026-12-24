"""Which Node and Bun names wasiverse's JavaScript program has, which it refuses, and what one start costs.

    timeout 60 <python with wasiverse 0.1.0> -I <this file> <store> <cache>

It asserts nothing. The clock readings at the end are research and bind no test.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time

from wasiverse import Wasiverse

W = Wasiverse(sys.argv[1], cache_dir=sys.argv[2])
MODULES = """assert assert/strict async_hooks buffer child_process cluster console constants crypto dgram diagnostics_channel
dns events fs fs/promises http http2 https inspector module net os path path/posix perf_hooks process punycode querystring
readline readline/promises repl stream stream/promises string_decoder sys test timers timers/promises tls tty url util
util/types v8 vm wasi worker_threads zlib bun bun:sqlite bun:test bun:ffi bun:jsc wasiverse:host""".split()
GLOBALS = """AbortController Blob Buffer Bun Event EventTarget FormData Headers Intl MessageChannel Request Response TextDecoder
TextEncoder URL URLSearchParams WebAssembly WebSocket atob btoa clearImmediate clearInterval clearTimeout console crypto fetch
global globalThis navigator performance process queueMicrotask require setImmediate setInterval setTimeout structuredClone
crypto.subtle""".split()
METHODS = {
    "process": "argv env cwd chdir exit exitCode on nextTick hrtime memoryUsage stdin stdout stderr uptime pid kill",
    "console": "log info debug dir warn error table time timeEnd group assert trace count",
    "Buffer.prototype": "readUInt32LE writeUInt32LE readInt32BE equals copy slice toString",
    "require('fs')": "readFileSync writeFileSync appendFileSync existsSync statSync lstatSync readdirSync mkdirSync unlinkSync "
    "rmdirSync renameSync copyFileSync rmSync readSync openSync closeSync accessSync mkdtempSync symlinkSync chmodSync "
    "utimesSync readFile writeFile createReadStream createWriteStream watch promises",
    "require('fs').promises": "readFile writeFile appendFile stat lstat readdir mkdir unlink rmdir rename rm copyFile access open",
    "require('crypto')": "createHash createHmac randomBytes randomUUID timingSafeEqual randomInt pbkdf2Sync scryptSync createCipheriv",
    "require('zlib')": "gzipSync gunzipSync deflateSync inflateSync brotliCompressSync gzip",
    "require('util')": "inspect format promisify isDeepStrictEqual parseArgs types styleText",
    "Bun": "file write Glob TOML YAML semver hash CryptoHasher gzipSync inspect deepEquals spawn spawnSync serve $ argv env "
    "sleep stdin stdout password sql which main",
}
HASHES = "md5 sha1 sha256 sha384 sha512".split()


async def ask(code: str, word: str = "node") -> str:
    done = await W.run_async(word, ["-e", code])
    return (done.stdout.decode() or done.stderr.decode().splitlines()[0]).strip()


def split(answers: dict[str, bool]) -> str:
    have = " ".join(name for name, there in answers.items() if there)
    return f"has: {have}\n    lacks: {' '.join(name for name, there in answers.items() if not there)}"


async def main() -> None:
    code = f"""const out = {{}}; for (const m of {json.dumps(MODULES)}) {{
        try {{ require(m); out[m] = "has"; }} catch (e) {{ out[m] = e.message.includes("sandbox") ? "refuses" : "cannot find"; }}
    }} console.log(JSON.stringify(out));"""
    found = json.loads(await ask(code))
    for answer in ("has", "refuses", "cannot find"):
        print(f"modules it {answer}: {' '.join(name for name in MODULES if found[name] == answer)}")
    for word in ("node", "bun"):
        there = json.loads(
            await ask(
                f"const o = {{}}; for (const n of {json.dumps(GLOBALS)}) {{ let v = globalThis; for (const p of n.split('.')) v = v?.[p]; o[n] = v !== undefined; }} console.log(JSON.stringify(o))",
                word,
            )
        )
        print(f"globals of {word}, {split(there)}")
    for holder, names in METHODS.items():
        there = json.loads(
            await ask(
                f"const h = {holder}; const o = {{}}; for (const n of {json.dumps(names.split())}) o[n] = h[n] !== undefined; console.log(JSON.stringify(o))"
            )
        )
        print(f"{holder}, {split(there)}")
    print(
        "hashes:",
        await ask(
            f"const o = {{}}; for (const a of {json.dumps(HASHES)}) {{ try {{ require('crypto').createHash(a); o[a] = true; }} catch (e) {{ o[a] = e.message; }} }} console.log(JSON.stringify(o))"
        ),
    )
    for code in (
        "setInterval(() => {}, 1)",
        "fetch('http://x').catch(e => console.log(e.message))",
        "Bun.spawn(['ls'])",
        "Bun.serve({})",
        "console.log('%s is %d', 'a', 1)",
        "console.log({a: [1, 'b'], m: new Map([[1, 2]])})",
        "const n: number = 1",
        "console.log(process.platform, process.version)",
        "console.log(process.hrtime())",
        "console.log(new Intl.NumberFormat('en').format(1e6))",
        "console.log((1234567.5).toLocaleString())",
    ):
        print(f"node -e {code}\n    {await ask(code)}")
    print("bun -e const n: number = 1; console.log(n)\n   ", await ask("const n: number = 1; console.log(n)", "bun"))
    print(
        "import.meta:",
        await ask(
            'import "node:fs"; console.log(JSON.stringify([typeof import.meta.url, typeof import.meta.dirname, typeof __dirname, typeof require]))'
        ),
    )
    gaps, stop = [], asyncio.Event()

    async def tick() -> None:
        last = time.perf_counter()
        while not stop.is_set():
            await asyncio.sleep(0.001)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now

    ticking = asyncio.create_task(tick())
    began = time.perf_counter()
    for _ in range(20):
        await ask("console.log(1)")
    one = (time.perf_counter() - began) / 20
    began = time.perf_counter()
    await asyncio.gather(*(ask("console.log(1)") for _ in range(8)))
    eight = time.perf_counter() - began
    stop.set()
    await ticking
    print(
        f"one start {one * 1000:.0f} ms, eight at once {eight * 1000:.0f} ms, longest gap of the loop {max(gaps) * 1000:.0f} ms"
    )


asyncio.run(main())
