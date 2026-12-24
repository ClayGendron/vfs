"""What a worker forked after a verb call answers: a shell word, a listing, and a word whose program wasiverse runs.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 60 uv run --no-sync --with wasiverse==0.1.0 python <this file>

The parent serves the words, as a start would, and makes one call; then it forks. It uses the provider and the one
replaced function of `what_a_word_is_handed_and_what_exec_answers`. It asserts nothing. Linux and macOS only.
"""

from __future__ import annotations

import asyncio
import os
import signal
import sys
import tempfile

import vfs.catalogue
import what_a_word_is_handed_and_what_exec_answers as words
from vfs import AsyncVirtualFileSystem
from vfs.storage.backends.database import DatabaseStorage

vfs.catalogue._exec_shipped = words.exec_shipped
folder = tempfile.mkdtemp()
fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/vfs.sqlite"))
fs._catalogue = words.with_programs(fs._catalogue)


async def calls(label: str) -> None:
    for line in ("ls /bin | grep -c .", "echo abc | tr a b", "rev --help | head -1", "echo abc | rev"):
        try:
            run = await asyncio.wait_for(fs.cli(line, authority=words.ANN), 10)
            print(label, "|", line, "|", run.exit_code, repr(run.stdout), repr(run.stderr[:160]))
        except Exception as error:
            print(label, "|", line, "| raised", type(error).__name__, str(error)[:120])


asyncio.run(calls("parent"))
sys.stdout.flush()
if (child := os.fork()) == 0:
    signal.alarm(20)
    asyncio.run(calls("child"))
    sys.stdout.flush()
    os._exit(0)
print("the child ended with status", os.waitpid(child, 0)[1])
