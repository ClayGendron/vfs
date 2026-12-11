"""Probe for S1: does a policy typed for ReadStep judge an MCP ``resources/read`` the way it judges a ``read`` tool call?

Drives the Streamable HTTP application that ``vfs.mcp.serve(transport="http")`` runs (built by the same private
builder ``serve`` calls), through the MCP python-sdk client, so each request passes the bearer middleware, the
per-request authority and the registered ``on_read_resource`` / ``on_call_tool`` handlers. Run from the PR worktree:
``uv run --no-sync python <this file>``. Prints one line per case.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import sys
from typing import Any

sys.path.insert(0, os.getcwd())  # the worktree root, so tests.support resolves

import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem, Decision, InMemoryStorage, ReadStep, StatStep, policy
from vfs.authority import Authority
from vfs.mcp.adapter import DEFAULT_BUDGETS
from vfs.mcp.serve import _build_http_app, _MutationTracker

SYSTEM = Authority.system()
asked: list[str] = []


@policy
async def deny_reads(step: ReadStep) -> Decision:
    asked.append(type(step).__name__)
    return Decision.deny("bodies are not read here")


@policy
async def raising_reads(step: ReadStep) -> Decision:
    asked.append(type(step).__name__)
    raise RuntimeError("policy backend down")


@policy
async def deny_stats(step: StatStep) -> Decision:
    asked.append(type(step).__name__)
    return Decision.deny("no stat")


@contextlib.asynccontextmanager
async def session(app: Any, endpoint: str, token: str | None) -> Any:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with (
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://127.0.0.1:8000", headers=headers) as hc,
        streamable_http_client(f"http://127.0.0.1:8000{endpoint}", http_client=hc) as (r, w),
        ClientSession(r, w) as sess,
    ):
        await sess.initialize()
        yield sess


async def tool_read(app: Any, token: str | None, path: str) -> str:
    asked.clear()
    async with session(app, "/mcp/verbs", token) as sess:
        res = await sess.call_tool("read", {"path": path})
    sc = res.structured_content or {}
    kinds = [e.get("kind") for e in sc.get("errors", [])]
    return f"tool read: is_error={res.is_error} kinds={kinds} asked={list(asked)}"


async def resource_read(app: Any, token: str | None, path: str, endpoint: str = "/mcp/verbs") -> str:
    asked.clear()
    async with session(app, endpoint, token) as sess:
        try:
            res = await sess.read_resource(f"vfs://{path}")
            body = [getattr(c, "text", None) for c in res.contents]
            return f"resources/read on {endpoint}: BODY RETURNED {body} asked={list(asked)}"
        except MCPError as exc:
            return f"resources/read on {endpoint}: refused ({exc.code}, {exc.message!r}) asked={list(asked)}"


async def case(label: str, policies: list[Any], *, who: str | None, grant: bool, anon_posture: str) -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=policies)
    try:
        assert (await fs.set_posture("/", anon_posture, authority=SYSTEM)).success
        assert (await fs.write(path="/a.txt", content="secret body", authority=SYSTEM)).success
        if grant and who:
            assert (await fs.grant("/", who, "read", authority=SYSTEM)).success
        app = _build_http_app(
            fs, selection=None, token_verifier=verifier(), host="127.0.0.1", allow_anonymous=True,
            actor_for_client=None, budgets=DEFAULT_BUDGETS, tracker=_MutationTracker(),
        )
        token = sign(lawful_claims(sub=who)) if who else None
        async with app.inner.router.lifespan_context(app.inner):
            t = await tool_read(app, token, "/a.txt")
            r1 = await resource_read(app, token, "/a.txt", "/mcp/verbs")
            r2 = await resource_read(app, token, "/a.txt", "/mcp")
        print(f"[{label}] {t} | {r1} | {r2}")
    finally:
        await fs.close()


async def main() -> None:
    await case("1 alice granted read, Deny policy on ReadStep", [deny_reads], who="alice", grant=True, anon_posture="none")
    await case("2 alice granted read, policy on ReadStep raises", [raising_reads], who="alice", grant=True, anon_posture="none")
    await case("3 anonymous, posture read, Deny policy on ReadStep", [deny_reads], who=None, grant=False, anon_posture="read")
    await case("4 anonymous, posture read, raising policy on ReadStep", [raising_reads], who=None, grant=False, anon_posture="read")
    await case("5 bob without read rights, Deny policy on ReadStep", [deny_reads], who="bob", grant=False, anon_posture="none")
    await case("6 bob without read rights, no policy", [], who="bob", grant=False, anon_posture="none")
    await case("7 alice granted read, Deny policy on StatStep only", [deny_stats], who="alice", grant=True, anon_posture="none")
    await case("8 alice granted read, no policy (control)", [], who="alice", grant=True, anon_posture="none")


asyncio.run(main())
