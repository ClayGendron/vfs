"""What `exec` of a stored WebAssembly module answers today, and what it answers with a prototype that runs one.

Run from the repository root against wasiverse 0.1.0. No program is needed, so the store may be an empty folder:

    WASIVERSE_STORE=<an empty folder> timeout 90 uv run --no-sync --with wasiverse==0.1.0 python <this file>

The prototype replaces `run_stored_script_streams` where `vfs.base` calls it, so every check that `exec` makes before
a stored file is read is vfs's own. The path provider is that of `what_a_word_is_handed_and_what_exec_answers.py`,
read from the file beside this one. Nothing in the tree is changed. It prints what it saw and asserts nothing.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path as HostPath
from typing import Any

sys.path.insert(0, str(HostPath(__file__).parent))

import small_wasm_modules as w
from sqlalchemy import select
from wasiverse import Mount, Wasiverse

import vfs.base
from vfs import AsyncVirtualFileSystem, Authority, Decision, Entry, Principal, policy
from vfs.catalogue import ExecStreams
from vfs.deadline import current_exec_depth, verb_ceilings
from vfs.results import ErrorKind, Run, classified, refused
from vfs.shell.host import run_of
from vfs.steps import ExecStep, ReadStep

SOURCE = HostPath(__file__).with_name("what_a_word_is_handed_and_what_exec_answers.py").read_text()
WORD: dict[str, Any] = {"__name__": "word_probe"}
exec(compile(SOURCE.partition("\nif __name__")[0], "word probe", "exec"), WORD)
SYSTEM, ANN, BOB = Authority.system(), Authority.of(Principal("ann")), Authority.of(Principal("bob"))
WV, BYTES = Wasiverse(), 1 << 20
MAGIC = b"\x00asm\x01\x00\x00\x00"
DEPTHS: list[int] = []
SHOWN = ("verb", "path", "paths", "subject", "outcome", "kind", "args", "arguments", "status")
_today = vfs.base.run_stored_script_streams


async def run_stored(router: Any, path: Any, *, authority: Any, **kw: Any) -> ExecStreams:
    """vfs's own function, but for a file stored as a WebAssembly module, which wasiverse runs."""
    whole = (0, BYTES + 1)
    first = await router.read(
        str(path), columns={"content", "executable", "source", "size_bytes", "mime_type"}, range=whole, authority=authority
    )
    row = first.rows[0] if first.success and first.rows else None
    if row is None or not row.executable or row.source != "bytes" or row.mime_type != "application/wasm":
        return await _today(router, path, authority=authority, **kw)
    if row.size_bytes > BYTES:
        return ExecStreams((), run_of(refused("exec", classified(ErrorKind.budget_exhausted, path))))
    second = await router.read(str(path), columns={"data", "executable", "source"}, range=whole, authority=authority)
    body = second.rows[0].data
    if not body.startswith(MAGIC):
        return ExecStreams((), run_of(refused("exec", classified(ErrorKind.wrong_kind, path, detail="no magic"))))
    DEPTHS.append(current_exec_depth())
    env = {k: v for k, v in (kw["env"] or {"LANG": "C.UTF-8"}).items() if k != "PWD"}
    files = [Mount(WORD["Verbs"](router, authority), "/", writable=True)]
    try:
        done = await WV.run_wasm_async(
            body, [str(path), *kw["args"]], root=False, mounts=files, env=env, cwd=kw["cwd"], stdin=kw["stdin"], max_fuel=10**9
        )
    except (RuntimeError, ValueError) as error:
        detail = f"cannot execute binary file: {error}"
        return ExecStreams((), run_of(refused("exec", classified(ErrorKind.wrong_kind, path, detail=detail))))
    writes = tuple((n, b) for n, b in ((1, done.stdout), (2, done.stderr)) if b)
    text = [b.decode(errors="replace") for b in (done.stdout, done.stderr)]
    code = 137 if done.stopped else done.exit_code
    return ExecStreams(writes, Run(ops=("exec",), stdout=text[0], stderr=text[1], exit_code=code))


def show(label: str, run: Run) -> None:
    errors = [(str(e.kind), str(e.path), e.message[:130]) for e in run.errors]
    print(f"{label}: exit {run.exit_code} success {run.success} {run.stdout[:170]!r} {run.stderr[:90]!r} {errors or ''}")


@policy
async def no_secret_for_bob(step: ExecStep | ReadStep) -> Decision:
    """Deny bob the module by its path, and the file it opens."""
    if step.authority != BOB:
        return Decision.allow()
    print(f"   [policy asked: {type(step).__name__} {getattr(step, 'path', None) or getattr(step, 'paths', None)}]")
    return Decision.deny("not for bob") if "secret" in str(step) else Decision.allow()


async def main() -> None:
    fs = AsyncVirtualFileSystem(policies=[no_secret_for_bob])
    shown = w.shows_what_it_is_handed("work/a.txt")

    async def put(path: str, body: bytes | str, **more: Any) -> None:
        how = {"content": body} if isinstance(body, str) else {"data": body}
        entry = Entry(path=path, **{"executable": True, **how, **more})
        done = await fs.write([entry], parents=True, authority=SYSTEM)
        assert done.success, done.errors

    await put("/work/a.txt", "alpha\n")
    await put("/work/secret.txt", "s\n")
    await put("/work/m.wasm", shown)
    await put("/work/secret.wasm", shown)
    await put("/work/opens-it.wasm", w.shows_what_it_is_handed("work/secret.txt"))
    await put("/work/no-bit.wasm", shown, executable=False)
    await put("/work/declared.wasm", b"\xff not a module", mime_type="application/wasm")
    await put("/work/declared-text.wasm", "echo text", mime_type="application/wasm")
    await put("/work/component.wasm", b"\x00asm\x0d\x00\x01\x00", mime_type="application/wasm")
    await put("/work/component", b"\x00asm\x0d\x00\x01\x00")
    await put("/work/typed-as-text", shown, mime_type="text/plain")
    await put("/work/no-start.wasm", MAGIC)
    await put("/work/big.wasm", w.returns(w.custom("pad", bytes(BYTES))))
    await put("/work/named.sh", "#!/work/m.wasm\n")
    await put("/work/outer.sh", "#!/bin/bash\nprintf x | ./m.wasm from-a-script\n")
    print("== the stored type of each")
    for row in (await fs.ls("/work", columns={"path", "mime_type", "source"}, authority=SYSTEM)).rows:
        print(f"   {row.path} {row.source} {row.mime_type}")

    print("== today")
    for path in ("m.wasm", "no-bit.wasm", "declared.wasm", "declared-text.wasm", "component.wasm", "big.wasm"):
        show(path, await fs.exec(f"/work/{path}", authority=ANN))

    vfs.base.run_stored_script_streams = run_stored
    given = {"cwd": "/work", "stdin": b"in", "env": {"A": "1", "PWD": "/x"}}
    print("== with the prototype, by exec")
    show("m.wasm", await fs.exec("/work/m.wasm", ["a b", "*", "--help"], authority=ANN, **given))
    print("   level of the depth of exec held:", DEPTHS)
    for path in ("no-bit.wasm", "declared.wasm", "declared-text.wasm", "component.wasm", "component", "typed-as-text",
                 "no-start.wasm", "big.wasm", "named.sh"):
        show(path, await fs.exec(f"/work/{path}", authority=ANN))
    show("schema arguments", await fs.exec("/work/m.wasm", arguments={"a": 1}, authority=ANN))
    show("the system actor", await fs.exec("/work/m.wasm", authority=SYSTEM))
    show("a caller with no name", await fs.exec("/work/m.wasm", authority=Authority.anonymous()))
    with verb_ceilings(read_bytes=100):
        show("under the byte ceiling of a wire reply", await fs.exec("/work/m.wasm", authority=ANN))
    print("== judged as its caller")
    show("bob, the module denied", await fs.exec("/work/secret.wasm", authority=BOB))
    show("bob, the file it opens denied", await fs.exec("/work/opens-it.wasm", authority=BOB))
    print("== in a line")
    for line in ("./m.wasm x 'a b' </dev/null", "PATH=/work:$PATH; m.wasm </dev/null", "printf x | ./m.wasm | wc -c", "./outer.sh",
                 "bash m.wasm", "./no-start.wasm; echo after $?", "test -x m.wasm && file m.wasm"):
        show(f"$ {line}", await fs.cli(f"cd /work; {line}", authority=ANN))
    print("== a body that changes")
    before = WV.stats()["compiled"]
    show("the same bytes", await fs.exec("/work/m.wasm", authority=ANN))
    print("   compiled:", WV.stats()["compiled"] - before)
    await put("/work/m.wasm", w.returns())
    show("rewritten", await fs.exec("/work/m.wasm", authority=ANN))
    print("   compiled:", WV.stats()["compiled"] - before)
    await fs.chmod("/work/m.wasm", executable=False, authority=SYSTEM)
    show("the bit taken away", await fs.exec("/work/m.wasm", authority=ANN))
    print("== the call log of one run")
    store = fs._kernel_store
    await store.drain()
    calls = store.tables.calls

    async def rows(tx: Any) -> list[Any]:
        return list((await tx.execute(select(calls).order_by(calls.c.call_id))).mappings().all())

    log = await store.query(rows)
    first = max(i for i, row in enumerate(log) if row["verb"] == "exec" and "opens-it" in str(dict(row)))
    for row in log[first : first + 5]:
        print("  ", {k: str(v)[:70] for k, v in row.items() if v is not None and k in SHOWN})
    await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
