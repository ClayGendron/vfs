"""A throwaway model of the first landing's projection of a Run, over the tree as it stands and mcp-types 2.3.0.

It is not the adapter: it finds the kept prefix by the marker's place, where the build reads it from the cut.
Run from the worktree, with the package in an overlay that leaves the project unchanged:
    uv run --with mcp-types==2.3.0 python agents/2026-12-07-the-wire-adapter-projects-an-answers-text-and-a-lines-shown-output-to-one-reply/probes/prototype.py
"""

import asyncio
import json

import mcp_types
from mcp_types import methods

from vfs.base import AsyncVirtualFileSystem
from vfs.paths import Path
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.results import Run
from vfs.results.execution import LINE_HINT
from vfs.results.cut import RENDER_CHARACTER_BUDGET

STRUCTURED = ("2025-06-18", "2025-11-25", "2026-07-28")
LEGACY = ("2024-11-05", "2025-03-26")
MAX_ERRORS = 100


def status_line(run: Run) -> str:
    return "" if run.exit_code == 0 else f"[exit status: {run.exit_code}]"


def project(run: Run, revision: str, budget: int = RENDER_CHARACTER_BUDGET) -> mcp_types.CallToolResult:
    status = status_line(run)
    room = max(1, budget - len(status) - 1) if status else budget
    text = run.to_str(budget=room, max_errors=MAX_ERRORS)
    output = run.stdout + run.stderr
    cut = "\n[output truncated:" in "\n" + text and len(text) < len(run.to_str(max_errors=MAX_ERRORS))
    shown = text.index("[output truncated:") if cut else len(output)
    if status:
        text = f"{text}{'' if not text or text.endswith(chr(10)) else chr(10)}{status}"
    structured = None
    if revision in STRUCTURED:
        stdout, stderr = run.stdout[:shown], run.stderr[: max(0, shown - len(run.stdout))]
        structured = run.model_copy(update={"stdout": stdout, "stderr": stderr}).to_payload(max_errors=MAX_ERRORS)
        if cut:
            rest = output[shown:]
            rows = rest.count("\n") + (0 if rest.endswith("\n") else 1)
            hint = LINE_HINT if run.op == "cli" else None
            warning = classified(ErrorKind.truncated, None, severity=Severity.warning, detail=hint,
                                 data={"vfs.elided": {"characters": len(output) - shown, "rows": rows}})
            structured["errors"].append(json.loads(warning.model_dump_json(exclude_none=True)))
    return mcp_types.CallToolResult(content=[mcp_types.TextContent(text=text)], structured_content=structured, is_error=not run.success)


def wire(result: mcp_types.CallToolResult) -> dict:
    return result.model_dump(by_alias=True, mode="json", exclude_none=True)


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/notes/a.md", content="alpha\n", parents=True)
    big = Run(ops=("cli",), stdout="".join(f"line {i}\n" for i in range(1, 30_001)), stderr="cat: /nope: No such file\n",
              exit_code=1, statuses=((0, 1),), errors=[classified(ErrorKind.not_found, Path("/nope"), severity=Severity.warning)])
    cases = {"false": await fs.cli("false"), "grep nomatch": await fs.cli("grep nomatch /notes/a.md"),
             "syntax": await fs.cli("for x in a; do"), "30,000 lines": big}
    for label, run in cases.items():
        for revision in (*LEGACY, *STRUCTURED):
            out = project(run, revision)
            served = methods.serialize_server_result("tools/call", revision, wire(out))
            text = served["content"][0]["text"]
            sc = served.get("structuredContent")
            size = len(json.dumps(sc, separators=(",", ":"), ensure_ascii=False).encode()) if sc else 0
            print(f"{label:13} {revision} isError={served['isError']} text={len(text)}<= {RENDER_CHARACTER_BUDGET}:{len(text) <= RENDER_CHARACTER_BUDGET}"
                  f" structured={'none' if sc is None else sorted(sc)} bytes={size}"
                  + ("" if sc is None else f" exit={sc['exit_code']} success={sc['success']} isError==not success:{served['isError'] == (not sc['success'])}"))
        print("   text tail", repr(project(run, "2025-11-25").content[0].text[-120:]))
    out = project(big, "2025-11-25")
    sc = out.structured_content
    print("30,000 lines: stdout shown", len(sc["stdout"]), "stderr shown", len(sc["stderr"]), "elided", sc["errors"][-1]["data"], "message", repr(sc["errors"][-1]["message"]))
    print("shown stdout is the text's head:", out.content[0].text.startswith(sc["stdout"]))
    marker = out.content[0].text.split("[output truncated: ", 1)[1].split(";", 1)[0]
    print("the marker's counts:", marker)

    many = Run(ops=("cli",), stdout="x\n", errors=[classified(ErrorKind.not_found, Path(f"/f{i:05}"), severity=Severity.warning) for i in range(10_000)])
    out = project(many, "2025-11-25")
    section = out.content[0].text.split("\n\n", 1)[1]
    print("10,000 warnings of one kind: text section lines", section.count("\n") + 1, "structured errors", len(out.structured_content["errors"]),
          "rolled count", out.structured_content["errors"][-1].get("data", {}).get("vfs.rollup", {}).get("count"))

    medium = Run(ops=("cli",), stdout="".join(f"row {i}\n" for i in range(200)), exit_code=1, statuses=((1,),),
                 errors=[classified(ErrorKind.not_found, Path("/nope"), severity=Severity.warning)])
    floor = len(project(medium, "2025-11-25", budget=RENDER_CHARACTER_BUDGET).content[0].text)
    over, prefix_ok = [], True
    for budget in range(200, floor + 30):
        reply = project(medium, "2025-11-25", budget=budget)
        text, sc = reply.content[0].text, reply.structured_content
        if len(text) > budget:
            over.append(budget)
        prefix_ok &= (medium.stdout + medium.stderr).startswith(sc["stdout"] + sc["stderr"]) and text.startswith(sc["stdout"])
    print("200 lines, budgets 200 to", floor + 29, ": over the budget at", len(over), "budgets, from", min(over, default=None), "to", max(over, default=None), "(the marker, the fact and the status line alone are", len(project(medium, "2025-11-25", budget=1).content[0].text), "characters)", "| streams a prefix of the output and of the text at every budget:", prefix_ok)


asyncio.run(main())
