"""Facts of the tree at 8fb35115 that the spec for the wire adapter's first landing cites.

Run from the worktree: uv run python agents/2026-12-07-the-wire-adapter-projects-an-answers-text-and-a-lines-shown-output-to-one-reply/probes/facts.py
"""

import importlib.util
import inspect
import pathlib
import tomllib

import vfs.ops as ops
import vfs.results as results
from vfs.params import PARAMS
from vfs.paths import Path
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.results import ANSWERS, Outcome, Run
from vfs.results import execution, render
from vfs.results.cut import RENDER_CHARACTER_BUDGET

print("ALL_OPS", len(ops.ALL_OPS), "exec" in ops.ALL_OPS, "run" in ops.ALL_OPS)
print("DEVELOPER_OPS", sorted(ops.DEVELOPER_OPS), "eligible", len(ops.ALL_OPS - ops.DEVELOPER_OPS))
for name in ("KEYED_OPS", "IDEMPOTENT_OPS", "REPLAY", "DESTRUCTIVE_OPS", "AGENT_OPS", "FRONT_METHODS"):
    print(name, "defined" if hasattr(ops, name) else "absent", sorted(getattr(ops, name)) if hasattr(ops, name) else "")
print("Result exported", hasattr(results, "Result"), "| Outcome has to_payload, from_payload:", hasattr(Outcome, "to_payload"), hasattr(Outcome, "from_payload"))
print("ANSWERS cli/exec", ANSWERS["cli"].__name__, ANSWERS["exec"].__name__, "| answer types", sorted({t.__name__ for t in ANSWERS.values()}))
print("RENDER_CHARACTER_BUDGET", RENDER_CHARACTER_BUDGET, "| LINE_HINT", repr(execution.LINE_HINT))
print("Run.to_str", inspect.signature(Run.to_str))
print("render_output", inspect.signature(render.render_output))
print("render_placeholder", hasattr(render, "render_placeholder"), "| ErrorKind.truncated", ErrorKind.truncated.value)
print("read params", [p.name for p in PARAMS["read"]])
print("exec params", [p.name for p in PARAMS["exec"]])
print("write params", [p.name for p in PARAMS["write"]])
print("cli in PARAMS", "cli" in PARAMS)

mcp_dir = pathlib.Path("src/vfs/mcp")
print("src/vfs/mcp", sorted(p.name for p in mcp_dir.iterdir() if p.suffix == ".py"))
project = tomllib.loads(pathlib.Path("pyproject.toml").read_text())
print("extra mcp", project["project"]["optional-dependencies"]["mcp"])
lock = pathlib.Path("uv.lock").read_text()
for package in ("mcp", "mcp-types", "jsonschema", "pydantic"):
    print("uv.lock holds", package, f'name = "{package}"\n' in lock)
for module in ("mcp_types", "mcp", "jsonschema"):
    print("importable in the project environment:", module, importlib.util.find_spec(module) is not None)

# What a Run's payload holds, and what its budgeted text keeps of what it printed.
warning = classified(ErrorKind.not_found, Path("/nope"), severity=Severity.warning)
lines = "".join(f"line {i}\n" for i in range(1, 30_001))
run = Run(ops=("cli",), stdout=lines, stderr="cat: /nope: No such file\n", exit_code=1, statuses=((1,),), errors=[warning])
print("Run payload keys", sorted(run.to_payload()))
whole = run.to_str()
text = run.to_str(budget=RENDER_CHARACTER_BUDGET)
marker_at = text.index("[output truncated:")
print("30,000 lines: whole", len(whole), "budgeted", len(text), "kept prefix of the output", marker_at, "is a prefix:", (run.stdout + run.stderr).startswith(text[:marker_at]))
print("marker line", repr(text[marker_at:].split("\n", 1)[0]))
print("exit status printed in the text:", "exit" in text.replace(lines, ""), "| text of cli('false')-like Run:", repr(Run(ops=("cli",), exit_code=1, statuses=((1,),)).to_str()))

# The bad-field reader of a Run, as the 2026-12-07 short spec measured it.
read_back = Run.from_payload({"ops": ["exec"], "exit_code": "boom", "stdout": "out"})
print("Run.from_payload bad exit_code: success", read_back.success, "exit_code", read_back.exit_code, "stdout", repr(read_back.stdout), "errors", [(str(e.kind), str(e.severity)) for e in read_back.errors])

# The sizes the build changes, and the size lint's entry for the renderer.
for module in ("src/vfs/results/render.py", "src/vfs/results/execution.py", "src/vfs/results/cut.py", "src/vfs/mcp/auth.py"):
    print(module, len(pathlib.Path(module).read_text().splitlines()), "lines")
allowlist = pathlib.Path("tests/lint/allowlist.py").read_text()
print("baseline entry for render.py:", [line.strip() for line in allowlist.splitlines() if "results/render.py" in line])

# How many facts a line keeps, and the extra's bound as pyproject states it today.
from vfs.shell.host import LINE_FACTS  # noqa: E402 - the probe reads one more fact at its end

print("LINE_FACTS", LINE_FACTS)
