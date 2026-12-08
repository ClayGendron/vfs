"""What `import vfs` loads today, and what the serving modules add, each in a fresh interpreter.

Clock readings are facts about this machine, not budgets; the module counts are the pins.
"""

import subprocess
import sys

WATCHED = ("vfs.mcp", "mcp", "mcp_types", "starlette", "uvicorn", "anyio", "jwt", "cryptography", "httpx2", "jsonschema", "opentelemetry", "sse_starlette", "click", "h11")
CASES = {
    "import vfs": "import vfs",
    "import vfs.mcp (auth alone, as on dev)": "import vfs.mcp",
    "import vfs.mcp.adapter": "import vfs.mcp.adapter",
    "the serving stack": (
        "import vfs.mcp.adapter, mcp.server.lowlevel.server, mcp.server.stdio, "
        "mcp.server.streamable_http_manager, starlette.applications, starlette.routing, uvicorn"
    ),
}
PROBE = """
import sys, time
start = time.perf_counter()
{statement}
seconds = time.perf_counter() - start
watched = [name for name in {watched!r} if name in sys.modules]
print(f"{{seconds:.2f}}s modules={{len(sys.modules)}} loaded={{watched}}")
"""

for label, statement in CASES.items():
    for attempt in (1, 2):
        out = subprocess.run(
            [sys.executable, "-c", PROBE.format(statement=statement, watched=WATCHED)],
            capture_output=True, text=True, timeout=120, check=False,
        )
        print(f"{label:42} run {attempt}: {out.stdout.strip() or out.stderr.strip()[-300:]}")
