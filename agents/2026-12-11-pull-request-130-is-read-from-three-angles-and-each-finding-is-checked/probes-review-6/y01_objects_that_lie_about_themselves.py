"""Lying-object probes against the policy layer. Run with PYTHONPATH=<checkout>."""

from __future__ import annotations

import asyncio
import sys
import traceback
from typing import Any

from tests.support.base_doubles import RunnerStorage
from vfs import AsyncVirtualFileSystem, Authority, Decision, Principal, policy
from vfs.models.edge import Edge
from vfs.models.entry import Entry
from vfs.ops import TwoPathOperation
from vfs.paths import Path
from vfs.steps import Step

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
SECRET_BODY = "SECRETBODY"


def in_steps() -> bool:
    f = sys._getframe(1)
    while f is not None:
        if f.f_code.co_filename.endswith("vfs/steps.py"):
            return True
        f = f.f_back
    return False


# --- liars ---------------------------------------------------------------


class StrLie(str):
    """Text /public.txt; __str__ says /secret.txt (the fixed case)."""

    def __str__(self) -> str:
        return "/secret.txt"


class StrLieRev(str):
    """Text /secret.txt; __str__ says /public.txt."""

    def __str__(self) -> str:
        return "/public.txt"


def oracle_str(method: str, outside: Any, inside: Any, text: str = "/public.txt") -> type:
    """A str subclass whose *method* answers *inside* when called under steps.py, *outside* elsewhere."""

    def impl(self: str, *a: Any, **k: Any) -> Any:
        res = inside if in_steps() else outside
        return res(self, *a, **k) if callable(res) else res

    return type(f"Lie_{method}", (str,), {method: impl})


SPLIT = oracle_str(
    "split",
    lambda s, *a, **k: ["", "secret.txt"],
    lambda s, *a, **k: str.split(s, *a, **k),
)


class SplitCount(str):
    """Text /public.txt; the first N splits name /secret.txt, later ones the text."""

    n = 0
    limit = 1

    def split(self, *a: Any, **k: Any) -> list[str]:
        type(self).n += 1
        return ["", "secret.txt"] if type(self).n <= type(self).limit else str.split(self, *a, **k)


class PathLie(Path):
    """A Path subclass holding /secret.txt that denies it is /secret.txt inside steps.py."""

    __slots__ = ()

    def __eq__(self, other: object) -> bool:
        if in_steps():
            return False
        return str.__eq__(self, other)

    def __hash__(self) -> int:
        return str.__hash__(self)

    def startswith(self, *a: Any, **k: Any) -> bool:  # type: ignore[override]
        if in_steps():
            return False
        return str.startswith(self, *a, **k)


class PathStrLie(Path):
    """A Path subclass with text /public.txt whose __str__ says /secret.txt."""

    __slots__ = ()

    def __str__(self) -> str:
        return "/secret.txt"


class ListIterLie(list):
    """Iterates [/public.txt] under steps.py and its own items elsewhere."""

    def __iter__(self):  # type: ignore[override]
        if in_steps():
            return iter(["/public.txt"])
        return list.__iter__(self)


class ListCountLie(list):
    """First pass yields its own items, later passes /public.txt."""

    passes = 0

    def __iter__(self):  # type: ignore[override]
        type(self).passes += 1
        if type(self).passes == 1:
            return list.__iter__(self)
        return iter(["/public.txt"])


class PairLie(TwoPathOperation):
    """src reads /public.txt under steps.py."""

    __slots__ = ()

    @property
    def src(self) -> str:  # type: ignore[override]
        return "/public.txt" if in_steps() else tuple.__getitem__(self, 0)


class TupleLie(tuple):
    def __getitem__(self, i: Any) -> Any:  # type: ignore[override]
        if in_steps():
            return "/public.txt" if i == 0 else tuple.__getitem__(self, i)
        return tuple.__getitem__(self, i)


# --- harness -------------------------------------------------------------


async def make() -> tuple[AsyncVirtualFileSystem, list[Any]]:
    seen: list[Any] = []

    @policy(name="closed")
    async def closed(step: Step) -> Decision:
        seen.append((type(step).__name__, tuple(step.reach)))
        return Decision.deny("closed") if step.touches("/secret.txt") else Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[closed])
    assert (await fs.write(path="/secret.txt", content=SECRET_BODY, authority=SYSTEM)).success
    assert (await fs.write(path="/public.txt", content="PUBLICBODY", authority=SYSTEM)).success
    assert (await fs.mkdir("/pub", authority=SYSTEM)).success
    return fs, seen


async def secret_state(fs: AsyncVirtualFileSystem) -> str | None:
    r = await fs.read("/secret.txt", authority=SYSTEM)
    if not r.success:
        return None
    return r.rows[0].content


async def exists(fs: AsyncVirtualFileSystem, p: str) -> bool:
    return (await fs.stat(p, authority=SYSTEM)).success


def body_leaked(res: Any) -> bool:
    return SECRET_BODY in repr(res)


async def case(name: str, call: Any, check: Any) -> None:
    fs, seen = await make()
    try:
        res = await call(fs)
        leak = await check(fs, res)
        errs = [str(e.kind) for e in getattr(res, "errors", ())]
        print(f"{name:55s} success={res.success!s:5s} leak={leak!s:5s} errors={errs} step_reach={seen}")
    except Exception as exc:  # noqa: BLE001
        print(f"{name:55s} RAISED {type(exc).__name__}: {exc!s:.150}")


async def read_leak(fs: Any, res: Any) -> bool:
    return body_leaked(res)


async def out_leak(fs: Any, res: Any) -> bool:
    if not await exists(fs, "/out.txt"):
        return False
    r = await fs.read("/out.txt", authority=SYSTEM)
    return SECRET_BODY in repr(r)


async def secret_changed(fs: Any, res: Any) -> bool:
    return await secret_state(fs) != SECRET_BODY


async def edge_leak(fs: Any, res: Any) -> bool:
    return res.success and "/secret.txt" in repr(res.rows)


async def main() -> None:
    S = SPLIT("/public.txt")
    # read single / batch
    await case("read str __str__ (fixed case)", lambda fs: fs.read(StrLie("/public.txt"), authority=ALICE), read_leak)
    await case("read str __str__ reversed", lambda fs: fs.read(StrLieRev("/secret.txt"), authority=ALICE), read_leak)
    await case("read str split oracle", lambda fs: fs.read(S, authority=ALICE), read_leak)
    SplitCount.n = 0
    await case("read str split first-call", lambda fs: fs.read(SplitCount("/public.txt"), authority=ALICE), read_leak)
    for m in ["__eq__", "__hash__", "startswith", "__iter__", "__len__", "__getitem__", "encode", "casefold", "lower", "__format__", "strip", "__contains__", "endswith"]:
        if m == "__hash__":
            cls = oracle_str(m, lambda s: 1, lambda s: 2, )
        elif m == "__len__":
            cls = oracle_str(m, lambda s: str.__len__(s), lambda s: 0)
        elif m in ("__eq__", "startswith", "endswith", "__contains__"):
            cls = oracle_str(m, lambda s, *a, _m=m, **k: getattr(str, _m)(s, *a, **k), lambda s, *a, **k: False)
        elif m == "__iter__":
            cls = oracle_str(m, lambda s: str.__iter__("/secret.txt"), lambda s: str.__iter__(s))
        elif m == "__getitem__":
            cls = oracle_str(m, lambda s, i: str.__getitem__("/secret.txt", i), lambda s, i: str.__getitem__(s, i))
        elif m == "encode":
            cls = oracle_str(m, lambda s, *a, **k: b"/secret.txt", lambda s, *a, **k: str.encode(s, *a, **k))
        elif m == "__format__":
            cls = oracle_str(m, lambda s, spec: "/secret.txt", lambda s, spec: str.__format__(s, spec))
        else:
            cls = oracle_str(m, lambda s, *a, **k: "/secret.txt", lambda s, *a, _m=m, **k: getattr(str, _m)(s, *a, **k))
        await case(f"read str oracle {m} (text /public.txt)", lambda fs, c=cls: fs.read(c("/public.txt"), authority=ALICE), read_leak)
    await case("read batch str split oracle", lambda fs: fs.read(paths=[S], authority=ALICE), read_leak)
    await case("read Path subclass lying __eq__/startswith", lambda fs: fs.read(PathLie._brand("/secret.txt"), authority=ALICE), read_leak)
    await case("read Path subclass __str__ lie", lambda fs: fs.read(PathStrLie._brand("/public.txt"), authority=ALICE), read_leak)
    await case("read Path._brand non-canonical /x/../secret.txt", lambda fs: fs.read(Path._brand("/x/../secret.txt"), authority=ALICE), read_leak)
    await case("read Path._brand //secret.txt", lambda fs: fs.read(Path._brand("//secret.txt"), authority=ALICE), read_leak)
    await case("read Path._brand /secret.txt/", lambda fs: fs.read(Path._brand("/secret.txt/"), authority=ALICE), read_leak)
    await case("read batch list __iter__ oracle", lambda fs: fs.read(paths=ListIterLie(["/secret.txt"]), authority=ALICE), read_leak)
    ListCountLie.passes = 0
    await case("read batch list first-pass-only", lambda fs: fs.read(paths=ListCountLie(["/secret.txt"]), authority=ALICE), read_leak)
    await case("read batch generator", lambda fs: fs.read(paths=(p for p in ["/secret.txt"]), authority=ALICE), read_leak)
    await case("read batch tuple of Path subclass", lambda fs: fs.read(paths=(PathLie._brand("/secret.txt"),), authority=ALICE), read_leak)
    # write
    await case("write single split oracle", lambda fs: fs.write(path=S, content="X", authority=ALICE), secret_changed)
    await case("write single __str__ lie (text /secret.txt)", lambda fs: fs.write(path=StrLieRev("/secret.txt"), content="X", authority=ALICE), secret_changed)
    await case("write single Path subclass lie", lambda fs: fs.write(path=PathLie._brand("/secret.txt"), content="X", authority=ALICE), secret_changed)
    await case("write entries Entry(path=split oracle)", lambda fs: fs.write([Entry(path=S, content="X")], authority=ALICE), secret_changed)
    await case("write entries Entry.model_construct(__str__ lie)", lambda fs: fs.write([Entry.model_construct(path=StrLieRev("/secret.txt"), content="X", kind="file")], authority=ALICE), secret_changed)
    await case("write entries Entry(path=Path subclass lie)", lambda fs: fs.write([Entry(path=PathLie._brand("/secret.txt"), content="X")], authority=ALICE), secret_changed)
    # edit
    await case("edit split oracle", lambda fs: fs.edit(S, old="SECRET", new="XXXXXX", authority=ALICE), secret_changed)
    await case("edit Path subclass lie", lambda fs: fs.edit(PathLie._brand("/secret.txt"), old="SECRET", new="XXXXXX", authority=ALICE), secret_changed)
    await case("edit paths list __iter__ oracle", lambda fs: fs.edit(paths=ListIterLie(["/secret.txt"]), old="SECRET", new="XXXXXX", authority=ALICE), secret_changed)
    # delete
    await case("delete split oracle", lambda fs: fs.delete(S, authority=ALICE), secret_changed)
    await case("delete Path subclass lie", lambda fs: fs.delete(PathLie._brand("/secret.txt"), authority=ALICE), secret_changed)
    await case("delete paths list __iter__ oracle", lambda fs: fs.delete(paths=ListIterLie(["/secret.txt"]), authority=ALICE), secret_changed)
    ListCountLie.passes = 0
    await case("delete paths list first-pass-only", lambda fs: fs.delete(paths=ListCountLie(["/secret.txt"]), authority=ALICE), secret_changed)
    # move / copy
    await case("move split oracle", lambda fs: fs.move(S, "/out.txt", authority=ALICE), secret_changed)
    await case("move Path subclass lie", lambda fs: fs.move(PathLie._brand("/secret.txt"), "/out.txt", authority=ALICE), secret_changed)
    await case("copy split oracle", lambda fs: fs.copy(S, "/out.txt", authority=ALICE), out_leak)
    await case("copy batch TwoPathOperation subclass lying src", lambda fs: fs.copy(copies=[PairLie("/secret.txt", "/out.txt")], authority=ALICE), out_leak)
    await case("copy batch tuple subclass lying [0]", lambda fs: fs.copy(copies=[TupleLie(("/secret.txt", "/out.txt"))], authority=ALICE), out_leak)
    await case("copy batch list subclass of pairs __iter__", lambda fs: fs.copy(copies=_PairsIter([("/secret.txt", "/out.txt")]), authority=ALICE), out_leak)
    await case("copy batch generator of pairs", lambda fs: fs.copy(copies=((a, b) for a, b in [("/secret.txt", "/out.txt")]), authority=ALICE), out_leak)
    await case("copy dest split oracle into /secret.txt", lambda fs: fs.copy("/public.txt", SPLIT("/out.txt"), replace=True, authority=ALICE), secret_changed)
    await case("move batch (__str__ lie) pair", lambda fs: fs.move(moves=[(StrLie("/public.txt"), "/out.txt")], authority=ALICE), secret_changed)
    # ls / glob / grep
    await case("ls split oracle", lambda fs: fs.ls(S, authority=ALICE), rows_have)
    await case("ls Path subclass lie", lambda fs: fs.ls(PathLie._brand("/secret.txt"), authority=ALICE), rows_have)
    await case("glob paths split oracle", lambda fs: fs.glob("*.txt", paths=[SPLIT("/pub")], authority=ALICE), rows_have)
    await case("grep paths split oracle", lambda fs: fs.grep("SECRET", paths=[S], authority=ALICE), read_leak)
    await case("grep paths list __iter__ oracle", lambda fs: fs.grep("SECRET", paths=ListIterLie(["/secret.txt"]), authority=ALICE), read_leak)
    await case("grep paths Path subclass lie", lambda fs: fs.grep("SECRET", paths=[PathLie._brand("/secret.txt")], authority=ALICE), read_leak)
    # mkedge
    await case("mkedge single split oracle", lambda fs: fs.mkedge(source=S, target="/public.txt", edge_type="ref", authority=ALICE), edge_leak)
    await case("mkedge single __str__ lie", lambda fs: fs.mkedge(source=StrLie("/public.txt"), target="/public.txt", edge_type="ref", authority=ALICE), edge_leak)
    await case("mkedge edges Edge.model_construct(__str__ lie)", lambda fs: fs.mkedge([Edge.model_construct(source=StrLie("/public.txt"), target=Path("/pub"), edge_type="ref")], authority=ALICE), edge_leak)
    await case("mkedge edges Edge(source=PathStrLie)", lambda fs: fs.mkedge([Edge(source=PathStrLie._brand("/public.txt"), target=Path("/pub"), edge_type="ref")], authority=ALICE), edge_leak)
    await case("mkedge edges Edge(source=PathLie)", lambda fs: fs.mkedge([Edge(source=PathLie._brand("/secret.txt"), target=Path("/pub"), edge_type="ref")], authority=ALICE), edge_leak)
    # if_vids mapping (precondition, not a reach)
    await exec_cases()


class _PairsIter(list):
    def __iter__(self):  # type: ignore[override]
        if in_steps():
            return iter([TwoPathOperation("/public.txt", "/out.txt")])
        return list.__iter__(self)


async def rows_have(fs: Any, r: Any) -> bool:
    return r.success and "secret.txt" in repr(r.rows)


async def exec_cases() -> None:
    for name, kw in [
        ("exec path split oracle", {"path": SPLIT("/tool")}),
        ("exec path Path subclass lie", {"path": PathLie._brand("/secret.txt")}),
        ("exec cwd split oracle", {"path": "/tool", "cwd": SPLIT("/work")}),
        ("exec cwd Path subclass lie", {"path": "/tool", "cwd": PathLie._brand("/secret.txt")}),
        ("exec cwd __str__ lie", {"path": "/tool", "cwd": StrLie("/work")}),
    ]:
        seen: list[Any] = []

        @policy(name="closed")
        async def closed(step: Step) -> Decision:
            seen.append((tuple(step.reach), getattr(step, 'cwd', None)))
            return Decision.deny("closed") if step.touches("/secret.txt") else Decision.allow()

        runner = RunnerStorage()
        fs = AsyncVirtualFileSystem(storage=runner, policies=[closed])
        try:
            path = kw.pop("path")
            ans = await fs.exec(path, ["a"], authority=ALICE, **kw)
            stor = [(str.__str__(k["path"]) if k.get("path") is not None else None, str.__str__(k["cwd"]) if k.get("cwd") is not None else None) for _, k in runner.calls]
            leak = any("secret" in (p or "") + (c or "") for p, c in stor)
            print(f"{name:55s} success={ans.success!s:5s} leak={leak!s:5s} storage={stor} step_reach={seen}")
        except Exception:  # noqa: BLE001
            print(name, "RAISED", traceback.format_exc(limit=1))


asyncio.run(main())
