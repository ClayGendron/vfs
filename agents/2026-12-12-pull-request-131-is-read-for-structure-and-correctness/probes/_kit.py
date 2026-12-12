"""Shared helpers for the pull request 131 probes: a wire call through VerbCall, and a statement recorder."""

from __future__ import annotations

from typing import Any

from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.mcp.verb_tool import VerbCall
from vfs.results import Outcome

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
SERVICE = Authority.on_behalf_of({Principal("alice")}, actor=Principal("service:mcp", kind="service"))


async def wire(fs: Any, op: str, arguments: dict[str, Any], who: Authority) -> Outcome:
    """Run *op* as the MCP verb tool runs it: parse the JSON arguments, then run under the wire bounds."""
    parsed = VerbCall.parse(op, arguments, authority=who)  # type: ignore[arg-type]
    if isinstance(parsed, Outcome):
        return parsed
    return await parsed.run(fs)


def recorded(storage: Any) -> list[str]:
    """Every statement *storage* issues from here on."""
    statements: list[str] = []

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany) -> None:  # noqa: ANN001, ARG001
        statements.append(statement)

    return statements


def kinds(outcome: Outcome) -> list[str]:
    return [f"{error.kind.value}/{error.severity.value}" for error in outcome.errors]
