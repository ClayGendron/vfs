"""Whether part 12's decision 22, one custom section `vfs.path` appended to a stored module, changes the compiled cache's
key and nothing the module does, for module shapes a caller chooses.

Run against the wheel built in wasiverse's own environment (no download; modules assembled by `wasmtime.wat2wasm`):

    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache \
      timeout 120 uv run --no-sync python <this file>

`path_section` here is the decision's encoding: id 0, a size, the name `vfs.path`, and the SHA-256 of a salt and a path.
For each shape: the stored body run alone and with the section appended, the exit, trap or exception, stdout, and the
change in `stats()["compiled"]`. Clock readings are not printed.
"""

import hashlib
import os

import wasiverse
from wasmtime import wat2wasm

WASI = "wasi_snapshot_preview1"
SALT = os.urandom(16)


def path_section(path: str) -> bytes:
    name = b"vfs.path"
    body = bytes([len(name)]) + name + hashlib.sha256(SALT + path.encode()).digest()
    return bytes([0, len(body)]) + body


def custom(name: bytes, payload: bytes) -> bytes:
    body = bytes([len(name)]) + name + payload
    return bytes([0, len(body)]) + body


def show(label: str, wasm: bytes) -> None:
    before = wasiverse.stats()["compiled"]
    try:
        done = wasiverse.run_wasm(wasm, ["m"], fuel=10_000_000, memory_bytes=256 << 20)
        end = f"exit {done.exit_code} trapped {done.trapped!r} stdout {done.stdout.hex() if done.stdout else ''!r}"
    except BaseException as exc:  # noqa: BLE001 - the probe records whatever is raised
        end = f"raised {type(exc).__name__}: {str(exc)[:150]!r}"
    print(f"    {label:9} {end}; compiled +{wasiverse.stats()['compiled'] - before}")


def pair(name: str, body: bytes) -> None:
    print(f"--- {name} ({len(body)} bytes)")
    show("stored", body)
    show("appended", body + path_section("/work/m.wasm"))


PRINT_43 = f"""(module
  (import "{WASI}" "fd_write" (func (param i32 i32 i32 i32) (result i32)))
  (memory (export "memory") 1)
  (func (export "_start")
    (i32.store (i32.const 100) (i32.const 0)) (i32.store (i32.const 104) (i32.const 43))
    (drop (call 0 (i32.const 1) (i32.const 100) (i32.const 1) (i32.const 200)))))"""

pair("a plain command", wat2wasm('(module (memory (export "memory") 1) (func (export "_start")))'))
pair("with a name section", wat2wasm('(module $m (memory (export "memory") 1) (func $s (export "_start")))'))
pair(
    "with a vfs.path section of its own",
    wat2wasm('(module (memory (export "memory") 1) (func (export "_start")))') + custom(b"vfs.path", b"x" * 32),
)
pair(
    "with a start section and a data-count section (bulk memory)",
    wat2wasm(
        '(module (memory (export "memory") 1) (data $d "abc") (func $s (memory.init $d (i32.const 0) (i32.const 0) (i32.const 3)))'
        ' (start $s) (func (export "_start")))'
    ),
)
pair("with one trailing byte", wat2wasm('(module (memory (export "memory") 1) (func (export "_start")))') + b"\xff")

# A data section whose declared size runs 43 bytes past the stored end: exactly the length of the appended section.
head = wat2wasm(PRINT_43)
segment = bytes([1, 0, 0x41, 0, 0x0B, 43])  # one active segment at offset 0, 43 bytes long
open_data = bytes([11, len(segment) + 43]) + segment
pair("a data section left open for 43 bytes", head + open_data)
print(f"    the appended section was {path_section('/work/m.wasm').hex()}")
