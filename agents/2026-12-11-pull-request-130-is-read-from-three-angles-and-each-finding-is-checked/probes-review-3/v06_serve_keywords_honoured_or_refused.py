"""G3 and H2: each keyword of `serve()` beside each transport form is honoured or refused, none dropped.

The transport is resolved by `vfs.mcp.serve._resolve_transport`, the one call `serve()` makes with every keyword it
takes (READ, `serve`). For each keyword and each of the four forms ("stdio", "http", a StdioTransport value, an
HttpTransport value), a value that differs from the default must either land in the resolved transport or raise
ValueError naming the keyword. A last block passes a keyword equal to its default beside a value that states
something else: the docstring says such a keyword "states nothing"; the line prints what the caller gets.

Run from the pull request worktree: uv run --no-sync python <this file>
"""

import asyncio
import inspect

from vfs.authority import Authority, Principal
from vfs.mcp import HttpTransport, StdioTransport, serve
from vfs.mcp.adapter import WireBudgets
from vfs.mcp.serve import _resolve_transport

bad = 0
AUTH = Authority.of(Principal("svc", kind="service"))


class Verifier:
    async def verify_token(self, token: str):
        return {"sub": "x"}


VERIFIER = Verifier()
STATED = {
    "authority": AUTH,
    "token_verifier": VERIFIER,
    "host": "0.0.0.0",
    "port": 8123,
    "tools": {"read"},
    "allow_open": True,
    "allow_anonymous": True,
    "actor_for_client": lambda cid: "svc-" + cid,
    "budgets": WireBudgets(text=1_000),
}


def report(tag: str, ok: bool, detail: str) -> None:
    global bad
    bad += 0 if ok else 1
    print(f"{'HOLDS ' if ok else 'BROKEN'}: {tag}: {detail[:200]}")


def forms():
    yield "'stdio'", "stdio", {"authority": AUTH}
    yield "'http'", "http", {"token_verifier": VERIFIER}
    yield "StdioTransport", StdioTransport(authority=AUTH), {}
    yield "HttpTransport", HttpTransport(token_verifier=VERIFIER), {}


async def main() -> None:
    names = [p for p in inspect.signature(serve).parameters if p not in ("fs", "transport")]
    report("every keyword of serve() has a stated value here", set(names) == set(STATED), str(sorted(set(names) ^ set(STATED))))
    for label, transport, required in forms():
        for name in names:
            keywords = {**required, name: STATED[name]}
            try:
                got = _resolve_transport(transport=transport, **keywords)
            except ValueError as exc:
                report(f"{label} + {name}", name in str(exc), f"refused: {exc}")
                continue
            honoured = getattr(got, name, object()) == STATED[name]
            report(f"{label} + {name}", honoured, f"honoured={honoured} -> {type(got).__name__}")
    value = HttpTransport(token_verifier=VERIFIER, port=9000)
    got = _resolve_transport(transport=value, port=8000)
    print(f"NOTE  : HttpTransport(port=9000) beside port=8000 serves on port {got.port}; the keyword at its default is read as unset")
    got = _resolve_transport(transport="stdio", authority=AUTH, port=8000, host="127.0.0.1")
    print(f"NOTE  : 'stdio' with port=8000 and host='127.0.0.1' (the defaults) resolves to {type(got).__name__} without an error")
    print(f"total: {bad} broken")


asyncio.run(main())
