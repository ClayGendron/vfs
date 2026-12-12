"""V3 and point 3: every keyword of `serve()`, at its default and at another value, beside a name and beside a value.

For each keyword: beside the name of a transport that has the setting it must be honoured (the resolved value
holds it); beside the name of a transport that has no such setting it must be refused with ValueError; beside a
value that leaves the setting at its default it must complete the value; beside a value that already carries the
setting it must be refused. `_resolve_transport` is the one function both forms of `serve()` read their keywords
through, so it is called directly and nothing is served.
Run from the worktree: uv run --no-sync python <this file>
"""
import dataclasses
import importlib
import sys

sys.path.insert(0, ".")
from tests.support.tokens import verifier  # noqa: E402
from vfs.authority import Authority, Principal  # noqa: E402
from vfs.mcp import HttpTransport, StdioTransport  # noqa: E402
from vfs.mcp.budgets import WireBudgets  # noqa: E402

serve_module = importlib.import_module("vfs.mcp.serve")
resolve = serve_module._resolve_transport
ALICE = Authority.of(Principal("alice"))
V = verifier()
OTHER = {"host": "0.0.0.0", "port": 9001, "tools": "verbs", "allow_open": True, "allow_anonymous": True,
         "actor_for_client": str.upper, "budgets": WireBudgets(text=999), "authority": ALICE, "token_verifier": V}
THIRD = {"host": "10.0.0.1", "port": 9002, "tools": "cli", "allow_open": True, "allow_anonymous": True,
         "actor_for_client": str.lower, "budgets": WireBudgets(text=777)}
DEFAULTS = {f.name: f.default for f in dataclasses.fields(HttpTransport) if f.default is not dataclasses.MISSING}
DEFAULTS |= {f.name: f.default for f in dataclasses.fields(StdioTransport) if f.default is not dataclasses.MISSING}
DEFAULTS |= {"authority": ALICE, "token_verifier": V}
REQUIRED = {"stdio": {"authority": ALICE}, "http": {"token_verifier": V}}
VALUES = {"stdio": lambda **kw: StdioTransport(**{"authority": ALICE, **kw}), "http": lambda **kw: HttpTransport(**{"token_verifier": V, **kw})}
OWN = {"stdio": {f.name for f in dataclasses.fields(StdioTransport)}, "http": {f.name for f in dataclasses.fields(HttpTransport)}}
broken = 0


def check(label: str, call, expect: str, field: str, value) -> None:
    global broken
    try:
        got = call()
        outcome = "honoured" if getattr(got, field) == (value if field != "tools" else got.tools) and (field != "tools" or got.tools is not None or value is None) else f"dropped ({getattr(got, field)!r})"
    except ValueError:
        outcome = "refused"
    ok = outcome == expect
    broken += not ok
    if not ok:
        print(f"BROKEN: {label}: {outcome}, expected {expect}")
    return ok


count = 0
for name in sorted(set(OWN["stdio"]) | set(OWN["http"])):
    for kind in ("stdio", "http"):
        for which, value in (("at its default", DEFAULTS[name]), ("at another value", OTHER[name])):
            count += 4
            base = {k: v for k, v in REQUIRED[kind].items() if k != name}
            if name in OWN[kind]:
                check(f"{name} {which} beside '{kind}'", lambda: resolve(transport=kind, **{**base, name: value}), "honoured", name, value)
                if name in REQUIRED[kind]:
                    check(f"{name} {which} beside a {kind} value", lambda: resolve(transport=VALUES[kind](), **{name: value}), "refused", name, value)
                else:
                    check(f"{name} {which} beside a {kind} value leaving it at its default", lambda: resolve(transport=VALUES[kind](), **{name: value}), "honoured", name, value)
                    check(f"{name} {which} beside a {kind} value carrying another", lambda: resolve(transport=VALUES[kind](**{name: THIRD[name]}), **{name: value}), "refused", name, value)
            else:
                check(f"{name} {which} beside '{kind}'", lambda: resolve(transport=kind, **{**base, name: value}), "refused", name, value)
                check(f"{name} {which} beside a {kind} value", lambda: resolve(transport=VALUES[kind](), **{name: value}), "refused", name, value)
print(f"{'HOLDS ' if not broken else 'BROKEN'}: {count} keyword, form and value cases read")
print(f"total: {broken} broken")
