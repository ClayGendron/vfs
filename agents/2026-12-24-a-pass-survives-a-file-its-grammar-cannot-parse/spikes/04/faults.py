"""The pool's own behaviour, asserted by counts and with an injected clock. ``faults.py LIBRARY``; each case prints its name."""

from __future__ import annotations

import asyncio
import ctypes
import os
import signal
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "01")]

import pool as module  # noqa: E402
from hostile import python_stairs  # noqa: E402
from pool import Fault, GrammarPool, request, spans  # noqa: E402

LIBRARY = sys.argv[1]
SOURCE = (HERE / "pool.py").read_bytes()
ORDINARY = request("c", 2048, "python", SOURCE)
KILLS = request("c", 2048, "yaml", b"- " * 1100)
HELLO = "import sys,struct;o=sys.stdout.buffer;i=sys.stdin.buffer;o.write(struct.pack('<II',4,25));o.flush();"
# Stand-ins for a worker: one that never answers, one of another version, one that is no worker at all.
NEVER = [sys.executable, "-c", HELLO + "i.read()"]
OTHER = [sys.executable, "-c", "import sys,struct;sys.stdout.buffer.write(struct.pack('<II',4,24))"]
SILENT = [sys.executable, "-c", "pass"]
LIES = [sys.executable, "-c", HELLO + "i.read(4);o.write(struct.pack('<IB5I',21,0,9,3,1,1,0));o.flush();i.read()"]


def alive(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


def gone(pid: int) -> bool:
    for _ in range(200):
        if not alive(pid):
            return True
        time.sleep(0.01)
    return False


def pids(pool: GrammarPool) -> list[int]:
    return [lane.child.pid for lane in pool._lanes if lane.child]


def a_culprit_is_named_and_the_formulas_hold() -> None:
    with GrammarPool(LIBRARY, width=1) as pool:
        batch = [ORDINARY, KILLS, ORDINARY, KILLS, KILLS, ORDINARY]
        out = pool.ask(batch)
        assert [isinstance(a, Fault) for a in out] == [False, True, False, True, True, False]
        assert out[0] == out[2] == out[5]
        assert pool.counts["round_trips"] == len(batch)
        assert pool.counts["started"] == 1 + 3
        assert pool.counts["bytes_out"] == sum(map(len, batch))


def many_lanes_one_in_eight_hostile() -> None:
    with GrammarPool(LIBRARY, width=4) as pool:
        batch = [KILLS if n % 8 == 3 else ORDINARY for n in range(256)]
        out = pool.ask(batch)
        assert [n for n, a in enumerate(out) if isinstance(a, Fault)] == list(range(3, 256, 8))
        assert pool.counts["round_trips"] == 256 and pool.counts["died"] == 32
        assert 32 <= pool.counts["started"] <= 4 + 32, pool.counts


def a_deadline_ends_a_worker_that_never_answers() -> None:
    now = [0.0]

    def clock() -> float:
        now[0] += 10.0  # each reading is ten seconds on: the third is past a deadline of fifteen
        return now[0]

    with GrammarPool(LIBRARY, width=1, command=NEVER, clock=clock, deadline=15.0) as pool:
        out = pool.ask([ORDINARY])
        assert out == [Fault("deadline", -signal.SIGKILL)], out
        assert pool.counts["started"] == 1 and pool.counts["deadline"] == 1


def a_clock_that_stands_ends_nothing() -> None:
    with GrammarPool(LIBRARY, width=2, clock=lambda: 0.0, deadline=1e-9) as pool:
        assert not any(isinstance(a, Fault) for a in pool.ask([ORDINARY] * 8))
        assert pool.counts["deadline"] == 0


def no_worker_means_no_rows() -> None:
    for command in (OTHER, SILENT, ["/nonexistent/python3"]):
        with GrammarPool(LIBRARY, width=2, command=command) as pool:
            assert pool.ask([ORDINARY] * 3) == [Fault("no-worker")] * 3
            assert pool.refused and pool.counts["round_trips"] == 0, pool.refused


def a_host_that_is_no_python_starts_nothing() -> None:
    kept = sys.executable, sys.exec_prefix
    try:
        sys.executable, sys.exec_prefix = "/usr/bin/uwsgi", "/nonexistent"
        assert module.interpreter() is None
        sys.exec_prefix = kept[1]
        assert module.interpreter() is not None
        sys.frozen = True
        assert module.interpreter() is None
    finally:
        sys.executable, sys.exec_prefix = kept
        del sys.frozen


def a_reply_is_not_believed() -> None:
    with GrammarPool(LIBRARY, width=1, command=LIES) as pool:
        assert spans(pool.ask([ORDINARY])[0], 100) is None


def a_worker_ends_with_its_host() -> None:
    """The host is killed in the middle of a stalled parse; the worker is gone too, though a forked child lives on."""
    code = f"""
import os, sys, threading, time
sys.path[:0] = [{str(HERE)!r}]
from pool import GrammarPool, request
pool = GrammarPool({LIBRARY!r}, width=1, limits=(8<<20, 512<<20, 0))
stall = request("c", 2048, "lua", b"It's not the ledger. " * 100_000)
threading.Thread(target=pool.ask, args=([stall],), daemon=True).start()
while not pool.counts["round_trips"]: time.sleep(0.01)
time.sleep(0.3)
child = os.fork()
if child == 0:
    time.sleep(30); os._exit(0)
print(pool._lanes[0].child.pid, child, flush=True)
time.sleep(30)
"""
    host = subprocess.Popen([sys.executable, "-W", "ignore", "-c", code], stdout=subprocess.PIPE, text=True)
    worker, forked = map(int, host.stdout.readline().split())
    assert alive(worker) and alive(forked)
    host.kill()
    host.wait()
    assert gone(worker) and alive(forked)
    os.kill(forked, signal.SIGKILL)
    host.stdout.close()


def a_signal_to_the_group_ends_no_worker() -> None:
    with GrammarPool(LIBRARY, width=1) as pool:
        first = pool.ask([ORDINARY])
        for name in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            os.kill(pids(pool)[0], name)
        assert pool.ask([ORDINARY]) == first and pool.counts["started"] == 1


def a_dead_worker_raises_no_sigpipe() -> None:
    """With SIGPIPE at its default, as in a host that embeds Python, a write to a dead worker is an error and no death."""
    held = signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    try:
        with GrammarPool(LIBRARY, width=1) as pool:
            pool.ask([ORDINARY])
            os.kill(pids(pool)[0], signal.SIGKILL)
            pool._lanes[0].child.wait()
            assert pool.ask([ORDINARY, ORDINARY])[0].why == "died"
    finally:
        signal.signal(signal.SIGPIPE, held)


def it_serves_under_any_loop() -> None:
    async def under(pool: GrammarPool) -> list[object]:
        return await asyncio.to_thread(pool.ask, [ORDINARY])

    with GrammarPool(LIBRARY, width=1) as pool, asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        assert not isinstance(runner.run(under(pool))[0], Fault)


def closing_leaves_no_process_and_no_thread() -> None:
    before = threading.active_count()
    pool = GrammarPool(LIBRARY, width=4)
    pool.ask([ORDINARY] * 16)
    children = pids(pool)
    pool.close()
    assert children and not any(map(alive, children)) and threading.active_count() == before


def closing_under_a_running_ask_ends_it() -> None:
    pool = GrammarPool(LIBRARY, width=1, command=NEVER)
    out: list[object] = []
    thread = threading.Thread(target=lambda: out.extend(pool.ask([ORDINARY] * 3)))
    thread.start()
    while not pool.counts["round_trips"]:
        time.sleep(0.001)
    pool.close()
    thread.join(10)
    assert len(out) == 3 and pool.counts["started"] == 1


if __name__ == "__main__":
    for name, case in list(globals().items()):
        if callable(case) and getattr(case, "__module__", "") == "__main__" and case.__annotations__.get("return") == "None" \
                and not case.__code__.co_argcount:
            case()
            print("ok", name, flush=True)
