"""What the built `run_wasm` raises for a module whose fault is the caller's and whose text no prefix of decision 17 names,
and whether a custom section appended to a module changes the compiled cache's key and nothing the module does.

Run against the wheel built in wasiverse's own environment (no download; modules assembled by `wasmtime.wat2wasm`):

    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache \
      timeout 120 uv run --no-sync python <this file>

For each module: the exception (type and text) or the `Completed` (exit, trap, stdout), and whether the text begins
with one of the part's three prefixes. Clock readings are not printed; counts come from `wasiverse.stats()`.
"""

import wasiverse
from wasmtime import wat2wasm

WASI = "wasi_snapshot_preview1"
PREFIXES = ("missing required guest export", "disallowed guest import", "Wasmtime error: failed to compile arbitrary wasm: ")

CASES = {
    "a WASI import with the wrong signature": f"""(module
      (import "{WASI}" "fd_write" (func (param i32) (result i32)))
      (memory (export "memory") 1) (func (export "_start")))""",
    "_start exported as a global": """(module (global (export "_start") i32 (i32.const 0)) (memory (export "memory") 1))""",
    "_start exported as a memory": """(module (memory (export "_start") 1))""",
    "_start takes a parameter": """(module (memory (export "memory") 1) (func (export "_start") (param i32)))""",
    "_start returns a value": """(module (memory (export "memory") 1) (func (export "_start") (result i32) (i32.const 3)))""",
    "fd_write with no memory exported": f"""(module
      (import "{WASI}" "fd_write" (func $w (param i32 i32 i32 i32) (result i32)))
      (memory 1) (func (export "_start") (drop (call $w (i32.const 1) (i32.const 0) (i32.const 1) (i32.const 8)))))""",
    "a start section that traps": """(module (memory (export "memory") 1)
      (func $s unreachable) (start $s) (func (export "_start")))""",
    "a data segment past its memory": """(module (memory (export "memory") 1)
      (data (i32.const 65530) "0123456789") (func (export "_start")))""",
    "an element segment past its table": """(module (memory (export "memory") 1) (table 1 funcref)
      (func $f) (elem (i32.const 5) $f) (func (export "_start")))""",
    "an exception tag (a proposal not enabled)": """(module (tag $t) (memory (export "memory") 1) (func (export "_start")))""",
}


def show(name: str, wasm: bytes) -> None:
    print(f"--- {name} ({len(wasm)} bytes)")
    try:
        done = wasiverse.run_wasm(wasm, ["m"], fuel=10_000_000, memory_bytes=256 << 20, deadline_s=10)
    except BaseException as exc:  # noqa: BLE001 - the probe records whatever is raised
        text = str(exc)
        print(f"    raised {type(exc).__name__}: {text[:220]!r}")
        print(f"    a prefix of decision 17 matches: {text.startswith(PREFIXES)}")
        return
    print(f"    exit {done.exit_code} trapped {done.trapped!r} stdout {done.stdout[:60]!r}")


for name, wat in CASES.items():
    try:
        wasm = wat2wasm(wat)
    except Exception as exc:  # noqa: BLE001 - an assembler refusal is itself a result
        print(f"--- {name}: wat2wasm refused: {str(exc)[:160]!r}")
        continue
    show(name, wasm)

print("=== a custom section appended: same behaviour, a new key in the compiled cache")
base = wat2wasm('(module (memory (export "memory") 1) (func (export "_start")))')


def custom_section(name: bytes, payload: bytes) -> bytes:
    body = bytes([len(name)]) + name + payload
    assert len(body) < 128
    return bytes([0, len(body)]) + body


salted_a = base + custom_section(b"vfs.caller", b"a" * 32)
salted_b = base + custom_section(b"vfs.caller", b"b" * 32)
for label, wasm in (("base", base), ("base again", base), ("salted a", salted_a), ("salted a again", salted_a), ("salted b", salted_b)):
    before = wasiverse.stats()["compiled"]
    done = wasiverse.run_wasm(wasm, ["m"], fuel=1_000_000, memory_bytes=256 << 20)
    after = wasiverse.stats()["compiled"]
    print(f"    {label:16} exit {done.exit_code} trapped {done.trapped!r} compiled +{after - before}")
