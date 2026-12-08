"""Whether a pytest-xdist worker can drive a descriptor reader and a signal handler in process."""

import asyncio
import os
import signal
import threading


class Lines:
    def __init__(self, descriptor: int = 0) -> None:
        self._descriptor = descriptor
        self._loop = asyncio.get_running_loop()
        self._queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=1)
        threading.Thread(target=self._pump, daemon=True, name="vfs-mcp-stdin").start()

    def _pump(self) -> None:
        held = b""
        try:
            while chunk := os.read(self._descriptor, 65536):
                held += chunk
                *lines, held = held.split(b"\n")
                for raw in lines:
                    asyncio.run_coroutine_threadsafe(self._queue.put(raw.decode()), self._loop).result()
            asyncio.run_coroutine_threadsafe(self._queue.put(None), self._loop).result()
        except RuntimeError:
            return

    async def next(self) -> str | None:
        return await self._queue.get()


def test_the_worker_runs_tests_on_its_main_thread_and_descriptor_0_is_the_null_device() -> None:
    print("main thread:", threading.current_thread() is threading.main_thread(), "| worker:", os.environ.get("PYTEST_XDIST_WORKER"))
    print("fd 0 reads:", os.read(0, 10))
    assert threading.current_thread() is threading.main_thread()
    assert os.environ.get("PYTEST_XDIST_WORKER")


def test_a_reader_over_a_pipe_hands_on_lines_and_ends_at_end_of_input() -> None:
    async def main() -> list[str | None]:
        read_end, write_end = os.pipe()
        lines = Lines(read_end)
        os.write(write_end, b"one\ntwo\nthr")
        got = [await lines.next(), await lines.next()]
        os.write(write_end, b"ee\n")
        got.append(await lines.next())
        os.close(write_end)
        got.append(await lines.next())
        os.close(read_end)
        return got

    assert asyncio.run(main()) == ["one", "two", "three", None]


def test_a_handler_installed_in_process_sees_a_raised_signal_and_is_put_back() -> None:
    seen: list[int] = []
    for number in (signal.SIGTERM, signal.SIGINT):
        before = signal.getsignal(number)
        signal.signal(number, lambda got, frame: seen.append(got))
        signal.raise_signal(number)
        signal.signal(number, before)
        assert signal.getsignal(number) is before
    assert seen == [signal.SIGTERM, signal.SIGINT]
