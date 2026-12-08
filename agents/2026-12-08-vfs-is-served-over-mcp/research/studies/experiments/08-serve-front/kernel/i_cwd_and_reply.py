"""What fs.cli does with each shape of cwd today, and what a line's reply looks like on dev."""
import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.mcp.adapter import to_call_tool_result

ADA = Authority.on_behalf_of({Principal("ada")}, actor=Principal("local_mcp", kind="service"))


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/notes/a.md", content="needle\n", parents=True, authority=Authority.system())
    for cwd in ["/", "/notes", "notes", "/nope", "", "/notes/", "/notes/../notes", "/a\x00b", "/notes/a.md", "x" * 5000]:
        run = await fs.cli("pwd; ls", cwd=cwd, authority=ADA)
        print(repr(cwd[:20]), "->", run.success, run.exit_code, repr(run.stdout[:40]), repr(run.stderr[:80]), [e.kind for e in run.errors])
    for line in ["", "true", "false", "echo hi >&2; exit 3", "exit 124"]:
        run = await fs.cli(line, authority=ADA)
        reply = to_call_tool_result(run, revision="2025-11-25")
        print(repr(line), "->", reply.is_error, repr(reply.content[0].text), reply.structured_content is not None)
    run = await fs.cli("true", authority=Authority.system())
    print("system:", run.success, run.exit_code, [(e.kind, e.message) for e in run.errors])
    run = await fs.cli("true", limits={"fuel": 10**12}, authority=ADA)
    print("raised:", run.success, run.exit_code, [(e.kind, e.message) for e in run.errors])
    reply = to_call_tool_result(run, revision="2025-11-25")
    print(repr(reply.content[0].text))
    await fs.close()


asyncio.run(main())
