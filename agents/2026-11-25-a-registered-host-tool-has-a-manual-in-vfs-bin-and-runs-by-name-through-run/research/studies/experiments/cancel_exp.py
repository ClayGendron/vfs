"""Three facts about stopping a tool body with asyncio, stdlib only."""
import asyncio, sys, threading, time

log = []

async def swallower():
    for i in range(6):
        try:
            await asyncio.sleep(0.05)
        except asyncio.CancelledError:
            log.append(f"swallower: caught CancelledError at step {i}, keeps going")
    log.append("swallower: returned normally after being cancelled")
    return "late result"

async def blocker():
    time.sleep(0.3)  # blocks the event loop, no await point
    log.append("blocker: finished its blocking sleep")
    return "blocked result"

def thread_body(done):
    time.sleep(0.4)
    done.set()
    log.append("thread_body: still ran to the end after wait_for gave up")

async def main():
    print(sys.version.split()[0])
    # 1. wait_for on a body that swallows cancellation
    t0 = time.monotonic()
    try:
        r = await asyncio.wait_for(swallower(), timeout=0.1)
        print("1. wait_for returned:", r, "after", round(time.monotonic()-t0, 2), "s (no TimeoutError)")
    except TimeoutError:
        print("1. TimeoutError after", round(time.monotonic()-t0, 2), "s")
    # 1b. asyncio.timeout context manager
    t0 = time.monotonic()
    try:
        async with asyncio.timeout(0.1):
            r = await swallower()
        print("1b. asyncio.timeout block returned:", r, "after", round(time.monotonic()-t0, 2), "s")
    except TimeoutError:
        print("1b. TimeoutError after", round(time.monotonic()-t0, 2), "s")
    # 2. body that blocks the loop
    t0 = time.monotonic()
    try:
        r = await asyncio.wait_for(blocker(), timeout=0.05)
        print("2. wait_for returned:", r, "after", round(time.monotonic()-t0, 2), "s")
    except TimeoutError:
        print("2. TimeoutError after", round(time.monotonic()-t0, 2), "s")
    # 3. to_thread body after wait_for times out
    done = threading.Event()
    t0 = time.monotonic()
    try:
        await asyncio.wait_for(asyncio.to_thread(thread_body, done), timeout=0.1)
    except TimeoutError:
        print("3. TimeoutError after", round(time.monotonic()-t0, 2), "s; thread done at that moment:", done.is_set(),
              "; alive threads:", threading.active_count())
    await asyncio.sleep(0.5)
    print("3. 0.5 s later, thread done:", done.is_set())

asyncio.run(main())
for line in log:
    print("log:", line)
