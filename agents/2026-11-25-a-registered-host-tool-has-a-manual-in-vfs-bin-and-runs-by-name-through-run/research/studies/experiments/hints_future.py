"""How a handle parameter is found under `from __future__ import annotations`."""

from __future__ import annotations

import functools
import inspect
import sys
import typing
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from decimal import Decimal  # stands for a type imported only for checking


class Session:
    pass


class SubSession(Session):
    pass


def report(label, fn):
    try:
        raw = {n: p.annotation for n, p in inspect.signature(fn).parameters.items()}
    except Exception as e:  # noqa: BLE001
        raw = f"signature failed: {type(e).__name__}: {e}"
    try:
        hints = typing.get_type_hints(fn)
        hints = {k: v for k, v in hints.items() if k != "return"}
    except Exception as e:  # noqa: BLE001
        hints = f"{type(e).__name__}: {e}"
    try:
        ev = {n: p.annotation for n, p in inspect.signature(fn, eval_str=True).parameters.items()}
    except Exception as e:  # noqa: BLE001
        ev = f"{type(e).__name__}: {e}"
    print(f"[{label}]\n  raw={raw}\n  get_type_hints={hints}\n  eval_str={ev}")


async def plain(s: Session, text: str) -> str:
    return text


async def optional(s: Optional[Session], text: str) -> str:
    return text


async def union_none(s: Session | None, text: str) -> str:
    return text


async def subclass(s: SubSession, text: str) -> str:
    return text


async def two(a: Session, b: Session) -> str:
    return ""


async def checking_only(s: Session, amount: Decimal) -> str:
    return ""


def factory():
    class Local:
        pass

    async def inner(s: Session, item: Local) -> str:
        return ""

    return inner


print(sys.version.split()[0])
report("plain", plain)
report("optional", optional)
report("union_none", union_none)
report("subclass", subclass)
report("two", two)
report("type_checking_only", checking_only)
report("local_class", factory())

# Is the raw annotation usable for an `is Session` test?
p = inspect.signature(plain).parameters["s"]
print("raw annotation is Session:", p.annotation is Session, "| raw value:", repr(p.annotation))

# Coroutine detection on shapes an author may hand over.
class AsyncCallable:
    async def __call__(self, text: str) -> str:
        return text


def returns_awaitable(text: str):
    return plain(Session(), text)


def sync_wrapper(fn):
    def wrapped(*a, **k):
        return fn(*a, **k)

    return wrapped


print("iscoroutinefunction partial(async):", inspect.iscoroutinefunction(functools.partial(plain, Session())))
print("iscoroutinefunction async __call__ object:", inspect.iscoroutinefunction(AsyncCallable()))
print("iscoroutinefunction def returning coroutine:", inspect.iscoroutinefunction(returns_awaitable))
print("iscoroutinefunction undecorated sync wrapper of async:", inspect.iscoroutinefunction(sync_wrapper(plain)))
print(
    "iscoroutinefunction functools.wraps sync wrapper of async:",
    inspect.iscoroutinefunction(functools.wraps(plain)(lambda *a, **k: plain(*a, **k))),
)
