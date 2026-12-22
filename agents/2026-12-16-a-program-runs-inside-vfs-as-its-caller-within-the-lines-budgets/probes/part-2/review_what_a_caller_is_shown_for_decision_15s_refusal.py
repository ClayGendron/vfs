"""Review probe for part 2: what a caller is shown for the refusal decision 15 builds, and what `/bin/jq` answers today.

Run in the vfs project environment on this branch:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

It builds the error exactly as decision 15 names it, with `classified`, and renders it as a caller's text would.
It counts nothing that a clock reads.
"""

import asyncio

from vfs import AsyncVirtualFileSystem
from vfs.result_errors import KIND_CONTRACTS, ErrorKind, classified
from vfs.results.execution import exit_status
from vfs.results.render import render_errors

error = classified(
    ErrorKind.unavailable,
    "/bin/jq",
    detail="the host's program store no longer holds this program's files",
    retryable=False,
)
contract = KIND_CONTRACTS[ErrorKind.unavailable]
print("kind:", error.kind, "; exit status:", exit_status(error.kind), "; retryable field:", error.retryable)
print("the kind's retry class:", contract.retry_class, "; its hint:", contract.hint)
print("rendered for the caller:")
print(render_errors([error], ops=("exec",)))


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    run = await fs.exec("/bin/jq", [])
    print("exec /bin/jq today:", [e.kind for e in run.errors], "exit", run.exit_code)


asyncio.run(main())
