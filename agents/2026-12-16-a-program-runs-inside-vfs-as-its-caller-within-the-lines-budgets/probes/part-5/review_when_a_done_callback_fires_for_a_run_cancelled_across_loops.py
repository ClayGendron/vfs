"""When a done callback fires for a run cancelled across two loops, against when the run's task ends.

Plain asyncio, no wasiverse and no vfs: a coroutine runs on a second thread's own loop, is awaited on the
first loop through `asyncio.wrap_future(asyncio.run_coroutine_threadsafe(...))`, and is cancelled there.
Once cancelled, the coroutine waits on a threading event before it ends, as a run waits for its file call
or its first load to settle. The probe records, in order, when each candidate place for "give the place
back" runs: a done callback on the concurrent future, a done callback on the wrapped future, a done callback
added to the task on the second loop, and a `finally` inside the coroutine.

    cd /home/user/vfs && timeout 30 uv run --no-sync python <this file>
"""

import asyncio
import threading

events: list[str] = []
settle = threading.Event()


async def run() -> None:
    asyncio.current_task().add_done_callback(lambda _t: events.append("task on the second loop: done callback"))
    try:
        await asyncio.sleep(3600)
    except asyncio.CancelledError:
        events.append("run: cancel received, now settling")
        await asyncio.get_running_loop().run_in_executor(None, settle.wait)
        raise
    finally:
        events.append("run: finally")


async def main() -> None:
    loop2 = asyncio.new_event_loop()
    thread = threading.Thread(target=loop2.run_forever, name="vfs-programs-0", daemon=True)
    thread.start()
    cf = asyncio.run_coroutine_threadsafe(run(), loop2)
    cf.add_done_callback(lambda _f: events.append("concurrent future: done callback"))
    wrapped = asyncio.wrap_future(cf)
    wrapped.add_done_callback(lambda _f: events.append("wrapped future: done callback"))
    await asyncio.sleep(0.1)
    wrapped.cancel()
    await asyncio.sleep(0.2)
    events.append("--- the caller has been answered; the run has not settled")
    settle.set()
    await asyncio.sleep(0.2)
    for e in events:
        print(e)
    loop2.call_soon_threadsafe(loop2.stop)
    thread.join(5)


asyncio.run(main())
