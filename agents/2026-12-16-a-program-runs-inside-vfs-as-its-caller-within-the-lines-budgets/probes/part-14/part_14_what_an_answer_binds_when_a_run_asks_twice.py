"""What an answer covers when a run started again asks more than once, under three binding rules.

Asks: a run is ended at each asked call and started again after each answer (part 14,
decision 1). Under each rule for what an answer covers, does (A) a program whose policy asks
about two reads and then a write finish, and after how many answers; and (B) a program whose
asked write carries a body made from `uuid4` get another body through an earlier answer?
Rules: "stored step only", the job holds one asked step and a second stop replaces it, so the
answer of the first place is lost; "place by path", every answered place is kept and found by
verb, path and count alone; "place by canonical digest", every answered place is kept with a
digest of the verb, path and body, and a call whose digest differs is asked again. A cap of
eight starts ends any run that is still asking. Every answer is an approval. The ask is
simulated in a path provider, since vfs has no ask yet; the run is cancelled at the ask, as
vfs's outer deadline cancels a run. This bare provider is handed an
empty write at the open and the body at the close, two asked writes; part 4's provider commits
at the close alone, so in (B) each rule here needs one answer more than vfs would.

Run from /home/user/wasi-python against the built wheel:
    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache timeout 600 uv run --no-sync python \
      /home/user/vfs/agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-14/part_14_what_an_answer_binds_when_a_run_asks_twice.py
"""

from __future__ import annotations

import asyncio
import hashlib

import wasiverse
from wasiverse import DeterminismConfig, Mount, Stat

MAX_STARTS = 8


def digest(*parts: bytes | str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode() if isinstance(p, str) else p)
        h.update(b"\0")
    return h.hexdigest()[:16]


class Asking:
    """A path provider over a dict whose policy asks about some calls; an unanswered ask holds the call."""

    def __init__(self, files: dict[str, bytes], asked: set[tuple[str, str]], approved: dict, rule: str) -> None:
        self.files, self.asked_calls, self.approved, self.rule = files, asked, approved, rule
        self.counts: dict[tuple[str, str], int] = {}
        self.stop: tuple | None = None
        self.stopped = asyncio.Event()
        self.carried: list[tuple[str, str, bool]] = []

    async def _judge(self, op: str, path: str, body: bytes = b"") -> None:
        if (op, path) not in self.asked_calls:
            return
        k = self.counts.get((op, path), 0)
        self.counts[(op, path)] = k + 1
        place = (op, path, k)
        step = digest(op, path, body)
        answered = self.approved.get(place)
        if answered is not None and (self.rule == "place by path" or answered == step):
            self.carried.append((op, path, answered == step))
            return
        self.stop = (place, step)
        self.stopped.set()
        await asyncio.Event().wait()

    async def stat(self, path):
        if path in self.files:
            return Stat("file", len(self.files[path]))
        if path in ("/", ""):
            return Stat("dir")
        raise FileNotFoundError(2, "absent", path)

    async def list(self, path):
        return sorted(p.lstrip("/") for p in self.files)

    async def read(self, path):
        await self._judge("read", path)
        if path not in self.files:
            raise FileNotFoundError(2, "absent", path)
        return self.files[path]

    async def write(self, path, data):
        await self._judge("write", path, bytes(data))
        self.files[path] = bytes(data)

    async def mkdir(self, path):
        pass

    async def remove(self, path):
        self.files.pop(path, None)

    async def rmdir(self, path):
        pass

    async def rename(self, src, dst):
        self.files[dst] = self.files.pop(src)


async def one_start(code: str, store: Asking, **kw) -> str:
    task = asyncio.ensure_future(
        wasiverse.run_async(["-c", code], mounts=[Mount(store, "/w", writable=True)], deadline_s=120, **kw)
    )
    waiter = asyncio.ensure_future(store.stopped.wait())
    done, _ = await asyncio.wait({task, waiter}, return_when=asyncio.FIRST_COMPLETED)
    waiter.cancel()
    if task not in done:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return "stopped"
    return f"finished, exit {task.result().exit_code}"


async def job(code: str, files: dict[str, bytes], asked: set[tuple[str, str]], rule: str, **kw) -> str:
    approved: dict = {}
    other: int = 0
    for start in range(1, MAX_STARTS + 1):
        store = Asking(files, asked, approved, rule)
        end = await one_start(code, store, **kw)
        other += sum(1 for _, _, same in store.carried if not same)
        if end != "stopped":
            return f"{end} after {start} starts | calls carried out under an answer given for another step: {other}"
        place, step = store.stop
        if rule == "stored step only":
            approved.clear()
        approved[place] = step
    return f"still asking after {MAX_STARTS} starts, ended by the cap"


TWO_READS = """
a = open('/w/a.txt').read()
b = open('/w/b.txt').read()
open('/w/out.txt', 'w').write(a + b)
print('done')
"""

RANDOM_BODY = """
import uuid
open('/w/out.txt', 'w').write('report ' + str(uuid.uuid4()) + '\\n')
print('done')
"""


async def main() -> None:
    rules = ("stored step only", "place by path", "place by canonical digest")
    print("== A. two asked reads, then a write")
    for rule in rules:
        files = {"/a.txt": b"A", "/b.txt": b"B"}
        print(f"{rule}: {await job(TWO_READS, files, {('read', '/a.txt'), ('read', '/b.txt')}, rule)}")
    print("== B. an asked write whose body holds a uuid4")
    for rule in rules:
        files: dict[str, bytes] = {}
        end = await job(RANDOM_BODY, files, {("write", "/out.txt")}, rule)
        print(f"{rule}: {end} | stored body: {files.get('/out.txt')!r}")
    files = {}
    seeded = await job(RANDOM_BODY, files, {("write", "/out.txt")}, "place by canonical digest", determinism=DeterminismConfig(seed=b"\x07" * 32))
    print(f"place by canonical digest, seeded DeterminismConfig: {seeded}")


asyncio.run(main())
