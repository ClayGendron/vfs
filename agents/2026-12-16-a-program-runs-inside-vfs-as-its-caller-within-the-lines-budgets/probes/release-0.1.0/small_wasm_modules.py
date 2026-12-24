"""Small WebAssembly modules written byte by byte, for the probes of a stored module beside this file.

It is an encoder of the few sections and instructions those probes need, so no assembler is wanted.
"""

from __future__ import annotations

MAGIC = b"\x00asm\x01\x00\x00\x00"
WASI = "wasi_snapshot_preview1"
I32, I64 = b"\x7f", b"\x7e"


def leb(value: int) -> bytes:
    """An unsigned LEB128."""
    out = bytearray()
    while True:
        low, value = value & 0x7F, value >> 7
        out.append(low | (0x80 if value else 0))
        if not value:
            return bytes(out)


def sleb(value: int) -> bytes:
    """A signed LEB128."""
    out = bytearray()
    while True:
        low, value = value & 0x7F, value >> 7
        done = (value == 0 and not low & 0x40) or (value == -1 and low & 0x40)
        out.append(low | (0 if done else 0x80))
        if done:
            return bytes(out)


def vec(items: list[bytes]) -> bytes:
    return leb(len(items)) + b"".join(items)


def name(text: str) -> bytes:
    raw = text.encode()
    return leb(len(raw)) + raw


def section(number: int, body: bytes) -> bytes:
    return bytes([number]) + leb(len(body)) + body


def custom(title: str, payload: bytes) -> bytes:
    """A custom section, which changes a module's bytes and nothing it does."""
    return section(0, name(title) + payload)


def signature(params: str, results: str) -> bytes:
    """A function type, from letters: ``i`` for i32 and ``l`` for i64."""
    kinds = {"i": I32, "l": I64}
    return b"\x60" + vec([kinds[k] for k in params]) + vec([kinds[k] for k in results])


def const(value: int) -> bytes:
    return b"\x41" + sleb(value)


def call(index: int) -> bytes:
    return b"\x10" + leb(index)


def module(
    functions: list[tuple[str, str, list[int], bytes]],
    *,
    imports: list[tuple[str, str, str, str]] = (),
    raw_imports: list[bytes] = (),
    memory: bytes | None = b"\x00\x01",
    memories: int = 1,
    table: int | None = None,
    start: int | None = None,
    export: str | None = "_start",
    data: list[tuple[int, bytes]] = (),
    tail: bytes = b"",
) -> bytes:
    """A module of *functions*, each ``(params, results, locals, code)`` with ``code`` before its end.

    ``locals`` is one count of i32 locals. The last function is exported as *export*.
    """
    types = [signature(p, r) for _, _, p, r in imports] + [signature(p, r) for p, r, _, _ in functions]
    first = len(imports)
    out = MAGIC + section(1, vec(types))
    if imports or raw_imports:
        entries = [name(m) + name(n) + b"\x00" + leb(i) for i, (m, n, _, _) in enumerate(imports)]
        out += section(2, vec([*entries, *raw_imports]))
    out += section(3, vec([leb(first + i) for i in range(len(functions))]))
    if table is not None:
        out += section(4, vec([b"\x70\x00" + leb(table)]))
    if memory is not None:
        out += section(5, vec([memory] * memories))
    exports = [] if export is None else [name(export) + b"\x00" + leb(first + len(functions) - 1)]
    if memory is not None:
        exports.append(name("memory") + b"\x02\x00")
    out += section(7, vec(exports))
    if start is not None:
        out += section(8, leb(first + start))
    bodies = []
    for _, _, local, code in functions:
        body = vec([leb(n) + I32 for n in local]) + code + b"\x0b"
        bodies.append(leb(len(body)) + body)
    out += section(10, vec(bodies))
    if data:
        out += section(11, vec([b"\x00" + const(at) + b"\x0b" + leb(len(raw)) + raw for at, raw in data]))
    return out + tail


WASI_CALLS = [
    (WASI, "fd_write", "iiii", "i"),
    (WASI, "proc_exit", "i", ""),
    (WASI, "args_sizes_get", "ii", "i"),
    (WASI, "args_get", "ii", "i"),
    (WASI, "environ_sizes_get", "ii", "i"),
    (WASI, "environ_get", "ii", "i"),
    (WASI, "path_open", "iiiiillii", "i"),
    (WASI, "fd_read", "iiii", "i"),
]
WRITE, EXIT, ARG_SIZES, ARGS, ENV_SIZES, ENV, OPEN, READ = range(8)
DROP = b"\x1a"


def load(at: int) -> bytes:
    return const(at) + b"\x28\x02\x00"


def store(at: int, value: bytes) -> bytes:
    return const(at) + value + b"\x36\x02\x00"


def show(at: int, length: bytes, stream: int = 1) -> bytes:
    """Write *length* bytes at *at* to *stream*."""
    return store(0, const(at)) + store(4, length) + const(stream) + const(0) + const(1) + const(8) + call(WRITE) + DROP


def shows_what_it_is_handed(path: str, status: int = 7) -> bytes:
    """Prints its words, its environment, the file *path* under its first folder and its input, then exits."""
    code = const(200) + const(204) + call(ARG_SIZES) + DROP + const(1000) + const(2000) + call(ARGS) + DROP
    code += show(2000, load(204)) + show(120, const(1))
    code += const(200) + const(204) + call(ENV_SIZES) + DROP + const(1000) + const(3000) + call(ENV) + DROP
    code += show(3000, load(204)) + show(120, const(1))
    code += const(3) + const(0) + const(300) + const(len(path)) + const(0) + b"\x42" + sleb(2) + b"\x42" + sleb(0)
    code += const(0) + const(216) + call(OPEN)
    # An open that fails exits with its errno; one that works is read once and shown.
    code += b"\x22\x00\x04\x40\x20\x00" + call(EXIT) + b"\x0b"
    code += store(220, const(5000)) + store(224, const(1000))
    code += load(216) + const(220) + const(1) + const(228) + call(READ) + DROP + show(5000, load(228))
    code += store(228, const(0)) + const(0) + const(220) + const(1) + const(228) + call(READ) + DROP
    code += show(5000, load(228)) + const(status) + call(EXIT)
    return module([("", "", [1], code)], imports=WASI_CALLS, data=[(120, b"|"), (300, path.encode())])


def returns(tail: bytes = b"") -> bytes:
    """A program that does nothing and exits 0."""
    return module([("", "", [], b"")], tail=tail)


def many_small(count: int, tail: bytes = b"") -> bytes:
    """*count* functions that each add a constant to their parameter, and an empty ``_start``."""
    small = [("i", "i", [], b"\x20\x00" + const(i) + b"\x6a") for i in range(count)]
    return module([*small, ("", "", [], b"")], tail=tail)
