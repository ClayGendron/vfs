"""What wasiverse's built `run_wasm` answers for each kind of stored module, friendly and hostile.

Run against the wheel built in wasiverse's own environment (no download; the modules are assembled here from
text by `wasmtime.wat2wasm`, which that environment already holds):

    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache \
      timeout 300 uv run --no-sync python <this file>

For each module it prints the exception raised (type and text) or the `Completed`: exit code, trap, both
streams, fuel used, and the provider calls made. `run_wasm_async` is not built, so the sync entry stands in.
Clock readings printed here are research and bind no test.
"""

import time

import wasiverse
from wasiverse import Mount, Stat
from wasmtime import wat2wasm

FILES = {"/work/a.txt": b"alpha\n"}
MIB = 1 << 20
WASI = "wasi_snapshot_preview1"


class Rec:
    def __init__(self):
        self.seen = []

    def stat(self, path):
        self.seen.append(("stat", path))
        if path in FILES:
            return Stat("file", len(FILES[path]))
        if path in ("/", "/work"):
            return Stat("dir")
        raise FileNotFoundError(2, "no such file", path)

    def list(self, path):
        self.seen.append(("list", path))
        return ["a.txt"] if path == "/work" else ["work"]

    def read(self, path):
        self.seen.append(("read", path))
        return FILES[path]


IMPORTS = f"""
 (import "{WASI}" "fd_write" (func $fd_write (param i32 i32 i32 i32) (result i32)))
 (import "{WASI}" "proc_exit" (func $exit (param i32)))
"""
WRITE = """
 (func $w (param $p i32) (param $n i32)
   (i32.store (i32.const 0) (local.get $p)) (i32.store (i32.const 4) (local.get $n))
   (drop (call $fd_write (i32.const 1) (i32.const 0) (i32.const 1) (i32.const 8))))
"""

SHOW_ALL = f"""(module {IMPORTS}
 (import "{WASI}" "args_sizes_get" (func $asg (param i32 i32) (result i32)))
 (import "{WASI}" "args_get" (func $ag (param i32 i32) (result i32)))
 (import "{WASI}" "environ_sizes_get" (func $esg (param i32 i32) (result i32)))
 (import "{WASI}" "environ_get" (func $eg (param i32 i32) (result i32)))
 (import "{WASI}" "fd_prestat_get" (func $pget (param i32 i32) (result i32)))
 (import "{WASI}" "fd_prestat_dir_name" (func $pdn (param i32 i32 i32) (result i32)))
 (import "{WASI}" "path_open" (func $open (param i32 i32 i32 i32 i32 i64 i64 i32 i32) (result i32)))
 (import "{WASI}" "fd_read" (func $fd_read (param i32 i32 i32 i32) (result i32)))
 (memory (export "memory") 1)
 (data (i32.const 100) "work/a.txt") (data (i32.const 120) "|")
 {WRITE}
 (func (export "_start")
   (drop (call $asg (i32.const 200) (i32.const 204))) (drop (call $ag (i32.const 1000) (i32.const 2000)))
   (call $w (i32.const 2000) (i32.load (i32.const 204))) (call $w (i32.const 120) (i32.const 1))
   (drop (call $esg (i32.const 200) (i32.const 204))) (drop (call $eg (i32.const 1000) (i32.const 3000)))
   (call $w (i32.const 3000) (i32.load (i32.const 204))) (call $w (i32.const 120) (i32.const 1))
   (drop (call $pget (i32.const 3) (i32.const 208)))
   (drop (call $pdn (i32.const 3) (i32.const 4000) (i32.load (i32.const 212))))
   (call $w (i32.const 4000) (i32.load (i32.const 212))) (call $w (i32.const 120) (i32.const 1))
   (if (i32.eqz (call $open (i32.const 3) (i32.const 0) (i32.const 100) (i32.const 10) (i32.const 0)
                          (i64.const 2) (i64.const 0) (i32.const 0) (i32.const 216)))
     (then (i32.store (i32.const 220) (i32.const 5000)) (i32.store (i32.const 224) (i32.const 1000))
           (drop (call $fd_read (i32.load (i32.const 216)) (i32.const 220) (i32.const 1) (i32.const 228)))
           (call $w (i32.const 5000) (i32.load (i32.const 228)))))
   (call $exit (i32.const 7))))"""

STDIN_ECHO = f"""(module {IMPORTS}
 (import "{WASI}" "fd_read" (func $fd_read (param i32 i32 i32 i32) (result i32)))
 (memory (export "memory") 1) {WRITE}
 (func (export "_start")
   (i32.store (i32.const 220) (i32.const 5000)) (i32.store (i32.const 224) (i32.const 1000))
   (drop (call $fd_read (i32.const 0) (i32.const 220) (i32.const 1) (i32.const 228)))
   (call $w (i32.const 5000) (i32.load (i32.const 228)))))"""

RETURNS = '(module (func (export "_start")))'
REACTOR = '(module (memory (export "memory") 1) (func (export "_initialize")) (func (export "run") (result i32) (i32.const 0)))'
NO_EXPORTS = "(module (func))"
START_LOOP = '(module (func $l (loop $x (br $x))) (start $l) (func (export "_start")))'
MAIN_LOOP = '(module (func (export "_start") (loop $x (br $x))))'
RECURSE = '(module (func $r (call $r)) (func (export "_start") (call $r)))'
GROW = f"""(module {IMPORTS} (memory (export "memory") 1)
 (func (export "_start") (local $n i32)
   (block $b (loop $l (br_if $b (i32.eq (memory.grow (i32.const 16)) (i32.const -1)))
     (local.set $n (i32.add (local.get $n) (i32.const 1))) (br $l)))
   (call $exit (local.get $n))))"""
UNREACHABLE = '(module (func (export "_start") unreachable))'


def mod(text: str) -> bytes:
    return bytes(wat2wasm(text))


CASES = [
    ("a command shows argv, env, its preopen and a file read by a relative name",
     mod(SHOW_ALL), dict(argv=["m.wasm", "x y", "--help"], env={"K": "v"}, mounts="rec")),
    ("the same, argv empty and env None", mod(SHOW_ALL), dict(argv=[], env=None, mounts="rec")),
    ("the same, env PWD=/work: the relative name still resolves from /", mod(SHOW_ALL), dict(argv=["m"], env={"PWD": "/work"}, mounts="rec")),
    ("the same, no mount at all", mod(SHOW_ALL), dict(argv=["m"])),
    ("stdin handed as bytes", mod(STDIN_ECHO), dict(argv=["m"], stdin=b"from stdin\n")),
    ("_start returns", mod(RETURNS), {}),
    ("_start hits unreachable", mod(UNREACHABLE), {}),
    ("a reactor: _initialize and run, no _start", mod(REACTOR), {}),
    ("no exports", mod(NO_EXPORTS), {}),
    ("imports env.foo", mod('(module (import "env" "foo" (func)) (func (export "_start")))'), {}),
    ("imports a name WASI p1 does not have", mod(f'(module (import "{WASI}" "no_such" (func)) (func (export "_start")))'), {}),
    ("imports the host door, not enabled", mod('(module (import "wasiverse_host" "call" (func (param i32 i32 i32 i32) (result i32))) (func (export "_start")))'), {}),
    ("imports a memory", mod('(module (import "env" "m" (memory 1)) (func (export "_start")))'), {}),
    ("the magic and version, then garbage", b"\x00asm\x01\x00\x00\x00\xff\xff\xff", {}),
    ("the magic and version alone (an empty module)", b"\x00asm\x01\x00\x00\x00", {}),
    ("a component header", b"\x00asm\x0d\x00\x01\x00", {}),
    ("declares 5,000 pages (312.5 MiB) at memory_bytes 256 MiB", mod('(module (memory 5000) (func (export "_start")))'), dict(memory_bytes=256 * MIB)),
    ("declares 65,536 pages (4 GiB) at memory_bytes 256 MiB", mod('(module (memory 65536) (func (export "_start")))'), dict(memory_bytes=256 * MIB)),
    ("declares a table of 200,000 elements", mod('(module (table 200000 funcref) (func (export "_start")))'), {}),
    ("declares a table of 100,000 elements", mod('(module (table 100000 funcref) (func (export "_start")))'), {}),
    ("declares a shared memory (threads)", mod('(module (memory 1 1 shared) (func (export "_start")))'), {}),
    ("declares a 64-bit memory", mod('(module (memory i64 1) (func (export "_start")))'), {}),
    ("declares two memories", mod('(module (memory 1) (memory $b 1) (func (export "_start")))'), {}),
    ("a start section that loops, fuel 100,000,000", mod(START_LOOP), dict(fuel=100_000_000)),
    ("a start section that loops, deadline_s 1, no fuel", mod(START_LOOP), dict(deadline_s=1.0)),
    ("_start loops, fuel 100,000,000", mod(MAIN_LOOP), dict(fuel=100_000_000)),
    ("_start recurses without end", mod(RECURSE), {}),
    ("grows memory 1 MiB a step until refused, memory_bytes 64 MiB; exit is the count", mod(GROW), dict(memory_bytes=64 * MIB)),
]


def run(name, wasm, kw):
    kw = dict(kw)
    rec = None
    if kw.pop("mounts", None) == "rec":
        rec = Rec()
        kw["mounts"] = [Mount(rec, "/")]
    argv = kw.pop("argv", ["m.wasm"])
    print(f"--- {name} ({len(wasm)} bytes)")
    started = time.perf_counter()
    try:
        done = wasiverse.run_wasm(wasm, argv, **kw)
    except Exception as exc:  # noqa: BLE001 - the probe shows every exception
        print(f"    raised {type(exc).__name__}: {str(exc)[:400]!r}")
    else:
        print(f"    exit {done.exit_code} trapped {done.trapped!r} fuel_used {done.fuel_used}")
        print(f"    stdout {done.stdout[:300]!r}")
        print(f"    stderr {done.stderr[:300]!r}")
    print(f"    {time.perf_counter() - started:.2f} s; provider saw {rec.seen if rec else None}")


before = wasiverse.stats()
print("stats before:", before)
for name, wasm, kw in CASES:
    run(name, wasm, kw)
print("--- the same bytes again, the same memory class")
mid = wasiverse.stats()
run("a command shows argv... again", mod(SHOW_ALL), dict(argv=["m"], mounts="rec"))
print("compiled before", mid["compiled"], "after", wasiverse.stats()["compiled"])
print("--- an env key beginning _PYTHON_ for a module")
run("_PYTHON_X in env", mod(RETURNS), dict(env={"_PYTHON_X": "1"}))
print("stats after:", wasiverse.stats())
