"""What vfs answers today, on this branch, for exec of a stored WebAssembly module, and what its first read sees.

Run in the vfs project environment, which has no wasiverse:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

It stores modules built byte by byte (no toolchain), runs exec of each with and without the bit, by a direct
call and typed in a line, records every `read` the stored-file arm makes (its columns and range), and reads the
`mime_type` column the write sniffed. It times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.models import Entry
from vfs.paths import Path

MAGIC = b"\x00asm\x01\x00\x00\x00"


def leb(n: int) -> bytes:
    out = bytearray()
    while True:
        byte = n & 0x7F
        n >>= 7
        if n:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def custom_section(size: int) -> bytes:
    name = b"pad"
    payload = leb(len(name)) + name + b"\x00" * size
    return b"\x00" + leb(len(payload)) + payload


# A valid core module: type ()->(), one function `_start` that returns, exported.
SMALL = MAGIC + bytes.fromhex("010401600000" "03020100" "070a01065f7374617274" "0000" "0a040102000b")
BIG = SMALL + custom_section(1_500_000)
COMPONENT = b"\x00asm\x0d\x00\x01\x00"


def show(run) -> str:
    errs = [(e.kind.value, e.message) for e in run.errors]
    return f"{run.exit_code} errors={errs} stdout={run.stdout.strip()!r} stderr={run.stderr.strip()!r}"


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    alice = Authority.of(Principal("alice"))
    system = Authority.system()
    await fs.write(path="/work/keep", content="x\n", parents=True, authority=system)
    assert (await fs.set_posture("/", "none", authority=system)).success
    assert (await fs.grant("/work", "alice", "read_write", authority=system)).success

    seen: list[tuple[str, tuple[str, ...], object]] = []
    real_read = fs.read

    async def recording_read(path, **kw):
        seen.append((path, tuple(sorted(kw.get("columns") or ())), kw.get("range")))
        return await real_read(path, **kw)

    fs.read = recording_read  # type: ignore[method-assign]

    cases = (("small", SMALL), ("over 1 MiB", BIG), ("component", COMPONENT))
    for name, body in cases:
        for bit in (True, False):
            wrote = await fs.write(path="/work/m.wasm", data=body, executable=bit, authority=alice)
            assert wrote.success, wrote
            seen.clear()
            run = await fs.exec("/work/m.wasm", ["a"], cwd="/work", authority=alice)
            print(f"== {name} ({len(body)} bytes) bit={bit}: exec ->", show(run))
            for path, cols, rng in seen:
                print(f"     read {path} columns={list(cols)} range={rng}")
            if bit:
                line = await fs.cli("cd /work; ./m.wasm a", authority=alice)
                print(f"   {name}: line ./m.wasm ->", line.exit_code, repr(line.stderr.strip()))
                meta = await real_read(
                    "/work/m.wasm", columns=frozenset({"mime_type", "source", "size_bytes", "executable"}), authority=alice
                )
                row = meta.rows[0]
                print(f"   {name}: mime_type={row.mime_type!r} source={row.source!r} size_bytes={row.size_bytes} data={row.data!r} content={row.content!r}")
                empty = await real_read("/work/m.wasm", columns=frozenset({"mime_type"}), range=(0, 0), authority=alice)
                print(f"   {name}: a read of range (0, 0) answers success={empty.success} rows={len(empty.rows)} errors={[e.kind.value for e in empty.errors]}")

    print("== a bytes body that is not a module but declares application/wasm")
    wrote = await fs.write([Entry(path=Path("/work/d.bin"), data=b"echo shell-ran\n", mime_type="application/wasm", executable=True)], authority=alice)
    assert wrote.success, wrote
    meta = await real_read("/work/d.bin", columns=frozenset({"mime_type", "source"}), authority=alice)
    print("   mime_type:", meta.rows[0].mime_type, "| exec ->", show(await fs.exec("/work/d.bin", cwd="/work", authority=alice)))
    print("== a text body holding the eight magic bytes")
    wrote = await fs.write(path="/work/t.wasm", content=MAGIC.decode(), executable=True, authority=alice)
    print("   write:", wrote.success, [(e.kind.value, e.message) for e in wrote.errors])
    if wrote.success:
        meta = await real_read("/work/t.wasm", columns=frozenset({"mime_type", "source"}), authority=alice)
        print("   mime_type:", meta.rows[0].mime_type, "source:", meta.rows[0].source, "| exec ->", show(await fs.exec("/work/t.wasm", cwd="/work", authority=alice)))
    print("== exec_takes_input for a stored path:", await fs.exec_takes_input("/work/m.wasm", authority=alice) if hasattr(fs, "exec_takes_input") else "n/a")
    await fs.close()


asyncio.run(main())
