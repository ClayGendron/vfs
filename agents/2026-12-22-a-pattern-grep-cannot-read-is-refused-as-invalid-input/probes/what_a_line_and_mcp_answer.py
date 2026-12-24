"""Where the shell's own grep stops at nested groups, and what a line and an MCP client get."""

from __future__ import annotations

import asyncio
import logging

from tests.mcp.test_wire import SYSTEM, _mcp_session
from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority
from vfs.mcp import HttpTransport, http_app
from vfs.shell.patterns import verb_regex

NOBODY = Authority.anonymous()


class Keep(logging.Handler):
    said: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno >= logging.WARNING:
            Keep.said.append(f"{record.levelname} {record.name}: {record.getMessage()[:160]}")


def nested(depth: int, extended: bool = True) -> str:
    one, other = ("(", ")") if extended else ("\\(", "\\)")
    return one * depth + "needle" + other * depth


async def line(fs: AsyncVirtualFileSystem, text: str) -> str:
    try:
        run = await fs.cli(text, authority=NOBODY)
    except Exception as exc:
        return f"RAISES {type(exc).__name__}"
    errors = [error.message[:60] for error in run.errors]
    return f"status {run.exit_code}, stdout {run.stdout!r}, stderr {run.stderr[-60:]!r}, errors {errors}"


async def main() -> None:
    logging.getLogger().addHandler(Keep())
    for dialect in ("extended", "basic"):
        for depth in range(1, 400):
            try:
                verb_regex(nested(depth, dialect == "extended"), dialect)
            except RecursionError:
                print(f"verb_regex, {dialect}: RecursionError from depth {depth}, called near the top of the stack")
                break
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/d/f.txt", content="a needle\n", parents=True, authority=SYSTEM)
    await fs.set_posture("/", "read", authority=SYSTEM)
    await fs.grant("/", "alice", "read_write", authority=SYSTEM)
    await fs.set_posture("/bin", "read", authority=SYSTEM)
    for form in ("grep -rE '{}' /d", "grep -r '{}' /d", "grep -E '{}' /d/f.txt"):
        last = None
        for depth in range(1, 256):
            now = await line(fs, form.format(nested(depth, "E" in form)))
            if now != last:
                print(f"{form.format('N groups')}: from depth {depth}: {now}")
                last = now
    print("a line of three words:", await line(fs, f"echo before; grep -rE '{nested(300)}' /d; echo after"))
    for tools in ("verbs", "cli"):
        await over_mcp(fs, tools)
    await fs.close()


async def over_mcp(fs: AsyncVirtualFileSystem, tools: str) -> None:
    app = await http_app(fs, HttpTransport(token_verifier=verifier(), tools=tools))
    async with app.lifespan(), _mcp_session(app, token=sign(lawful_claims(sub="alice"))) as sess:
        names = [tool.name for tool in (await sess.list_tools()).tools]
        print(f"MCP tools={tools}: grep is a tool: {any(n.endswith("grep") for n in names)}; {len(names)} tools, first {names[:4]}")
        for tool, sent in (
            ("grep", {"pattern": nested(300)}),
            ("grep", {"pattern": nested(500)}),
            ("cli", {"line": f"grep -rE '{nested(300)}' /d"}),
        ):
            if tool not in names:
                continue
            Keep.said.clear()
            try:
                reply = await sess.call_tool(tool, sent)
                text = "".join(getattr(part, "text", "") for part in reply.content)
                print(f"MCP {tool}: is_error={reply.is_error} text={text[:60]!r} ... {text[-90:]!r}; logged {Keep.said}")
            except Exception as exc:
                print(f"MCP {tool}: {type(exc).__name__}: {str(exc)[:200]}; logged {Keep.said}")


asyncio.run(main())
