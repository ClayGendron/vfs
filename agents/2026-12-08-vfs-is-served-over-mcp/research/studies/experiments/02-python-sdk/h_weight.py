"""Experiment (h): what `mcp==2.3.0` installs, how large each distribution is, and what a stdio-only import loads."""

from __future__ import annotations

import importlib.metadata as metadata
import subprocess
import sys
import time

BASELINE = {"pyjwt", "cryptography", "cffi", "pycparser", "mcp-types", "pydantic", "pydantic-core", "annotated-types", "typing-extensions", "typing-inspection"}
PROBE = """
import sys, time
t = time.perf_counter()
import mcp.server.lowlevel.server, mcp.server.stdio
dt = time.perf_counter() - t
tops = sorted({m.split('.')[0] for m in sys.modules})
watch = ['starlette', 'sse_starlette', 'uvicorn', 'httpx2', 'httpcore2', 'h11', 'opentelemetry', 'jwt', 'cryptography', 'jsonschema', 'python_multipart', 'multipart', 'click', 'truststore', 'anyio', 'pydantic']
print(round(dt, 2), [m for m in watch if m in tops], len(sys.modules))
"""


def size_kb(dist: metadata.Distribution) -> int:
    total = 0
    for file in dist.files or []:
        path = file.locate()
        if path.is_file() and "__pycache__" not in path.parts:
            total += path.stat().st_size
    return total // 1024


def main() -> None:
    rows = sorted(((size_kb(d), d.metadata["Name"].lower().replace("_", "-"), d.version) for d in metadata.distributions()), reverse=True)
    added = 0
    for kb, name, version in rows:
        mark = "already in vfs-py[mcp]" if name in BASELINE else "added by mcp"
        if mark == "added by mcp":
            added += kb
        print(f"{kb:7} KiB  {name}=={version}  ({mark})")
    print(f"added by `mcp` beyond today's extra: {added} KiB on disk, sources only, in {sum(1 for _, n, _ in rows if n not in BASELINE)} distributions")
    print("direct requirements of mcp:", sorted(metadata.requires("mcp") or []))
    for attempt in ("first", "second"):
        started = time.perf_counter()
        out = subprocess.run([sys.executable, "-c", PROBE], capture_output=True, text=True, check=True).stdout.strip()
        print(f"{attempt} import of the low-level server and stdio: seconds, watched modules loaded, module count -> {out} (process {time.perf_counter() - started:.2f}s)")


if __name__ == "__main__":
    main()
