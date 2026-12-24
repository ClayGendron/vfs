"""A host's credential store for tests of a server that acts as its caller, and a server that lists by caller.

:class:`CountingStore` answers a bearer token made from the caller's actor and
subjects, records every request it is asked with, and can be told to answer
``None``, to raise, or to hold its answer until released. :class:`HeldServer` holds
each open's negotiation until released. :func:`list_by_caller`
makes a :class:`~tests.support.mcp_http.RecordingServer` list one tool named for
the token a request carried, so each caller's own lists can be told apart.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from tests.support.mcp_http import RecordingServer, json_reply, ok
from vfs import Credential, CredentialRequest

if TYPE_CHECKING:
    import httpx2

    from vfs import Authority


def token_for(who: Authority) -> str:
    """The token :class:`CountingStore` answers for *who*: its actor and subjects, by name."""
    subjects = "+".join(sorted(p.sub for p in who.subjects)) or "none"
    return f"tok-{who.actor.sub}-{who.actor.kind}-{subjects}"


@dataclass(eq=False)
class CountingStore:
    """A host's store that answers a token for each caller and records what it was asked."""

    asked: list[CredentialRequest] = field(default_factory=list)
    answered: list[Credential] = field(default_factory=list)
    rejected_with: list[tuple[CredentialRequest, Credential]] = field(default_factory=list)
    none_for: set[str] = field(default_factory=set)
    raises: BaseException | None = None
    answers: Any = None
    hold: asyncio.Event | None = None

    async def get(self, request: CredentialRequest) -> Credential | None:
        self.asked.append(request)
        if self.hold is not None:
            await self.hold.wait()
        if self.raises is not None:
            raise self.raises
        if self.answers is not None:
            return self.answers
        if request.authority.actor.sub in self.none_for:
            return None
        made = Credential.bearer(token_for(request.authority))
        self.answered.append(made)
        return made

    async def rejected(self, request: CredentialRequest, credential: Credential) -> None:
        self.rejected_with.append((request, credential))


@dataclass(eq=False)
class HeldServer(RecordingServer):
    """A recording server that holds each ``initialize`` until :attr:`release` is set."""

    release: asyncio.Event = field(default_factory=asyncio.Event)

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST" and b'"initialize"' in await request.aread():
            await self.release.wait()
        return await super().handle_async_request(request)


def list_by_caller(server: RecordingServer) -> None:
    """Have *server* list one tool, ``t-<actor>``, named for the bearer token each list request carried."""

    def _tools(request: httpx2.Request, body: Any) -> httpx2.Response:
        token = request.headers.get("authorization", "Bearer none").removeprefix("Bearer ")
        actor = token.split("-")[1] if token.startswith("tok-") else "none"
        tools = [{"name": f"t-{actor}", "inputSchema": {"type": "object"}}]
        return json_reply(request, ok(body.get("id"), {"tools": tools}))

    server.override["tools/list"] = _tools


def bearers(server: RecordingServer, rpc: str) -> list[str]:
    """The bearer tokens the requests of JSON-RPC method *rpc* carried, in order."""
    return [seen.headers.get("authorization", "").removeprefix("Bearer ") for seen in server.rpc_seen(rpc)]
