"""Shared pieces for the probes of study 09: a raw inotify reader and three observers of one folder.

The raw reader calls the kernel through ctypes and adds no library between the probe and the event
queue. The two library observers wrap `watchfiles` and `watchdog` with their defaults, so that one
action on the disk is seen three ways at once.

    with observe(root) as seen:
        act(root)
    seen.report()

Run through `uv run --no-project --with watchfiles --with watchdog python <probe>.py`.
"""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.util
import os
import select
import shutil
import struct
import tempfile
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import watchfiles
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

SCRATCH = Path(os.environ.get("STUDY09_SCRATCH", "/tmp/claude-0/s/286915972956/scratchpad/study-09/work"))

IN_ACCESS = 0x001
IN_MODIFY = 0x002
IN_ATTRIB = 0x004
IN_CLOSE_WRITE = 0x008
IN_CLOSE_NOWRITE = 0x010
IN_OPEN = 0x020
IN_MOVED_FROM = 0x040
IN_MOVED_TO = 0x080
IN_CREATE = 0x100
IN_DELETE = 0x200
IN_DELETE_SELF = 0x400
IN_MOVE_SELF = 0x800
IN_UNMOUNT = 0x2000
IN_Q_OVERFLOW = 0x4000
IN_IGNORED = 0x8000
IN_ISDIR = 0x40000000

MASK_NAMES = {
    IN_ACCESS: "ACCESS",
    IN_MODIFY: "MODIFY",
    IN_ATTRIB: "ATTRIB",
    IN_CLOSE_WRITE: "CLOSE_WRITE",
    IN_CLOSE_NOWRITE: "CLOSE_NOWRITE",
    IN_OPEN: "OPEN",
    IN_MOVED_FROM: "MOVED_FROM",
    IN_MOVED_TO: "MOVED_TO",
    IN_CREATE: "CREATE",
    IN_DELETE: "DELETE",
    IN_DELETE_SELF: "DELETE_SELF",
    IN_MOVE_SELF: "MOVE_SELF",
    IN_UNMOUNT: "UNMOUNT",
    IN_Q_OVERFLOW: "Q_OVERFLOW",
    IN_IGNORED: "IGNORED",
    IN_ISDIR: "ISDIR",
}

# What changes a file or a name; reads and opens are left out so that observers do not see each other.
CHANGE_MASK = (
    IN_MODIFY
    | IN_ATTRIB
    | IN_CLOSE_WRITE
    | IN_MOVED_FROM
    | IN_MOVED_TO
    | IN_CREATE
    | IN_DELETE
    | IN_DELETE_SELF
    | IN_MOVE_SELF
)

_EVENT_HEADER = struct.Struct("iIII")
_libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)


def mask_names(mask: int) -> str:
    return "|".join(name for bit, name in MASK_NAMES.items() if mask & bit)


@dataclass(frozen=True)
class RawEvent:
    at_ns: int
    path: str
    mask: int
    cookie: int

    def line(self, root: str) -> str:
        shown = self.path.removeprefix(root) or "/"
        cookie = f" cookie={'yes' if self.cookie else 'no'}" if self.mask & (IN_MOVED_FROM | IN_MOVED_TO) else ""
        return f"{mask_names(self.mask)} {shown}{cookie}"


# ---------------------------------------------------------------------------
# The raw inotify reader
# ---------------------------------------------------------------------------


class RawInotify:
    """One inotify instance with a watch on every directory under a root, read on its own thread."""

    def __init__(self, root: str, *, mask: int = CHANGE_MASK, follow_new_directories: bool = True) -> None:
        self.root = root
        self.mask = mask
        self.follow_new_directories = follow_new_directories
        self.events: list[RawEvent] = []
        self.watches: dict[int, str] = {}
        self.add_watch_calls = 0
        self.fd = _libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "inotify_init1")
        self._stop_read, self._stop_write = os.pipe()
        self._thread: threading.Thread | None = None

    def add_watch(self, directory: str) -> int:
        self.add_watch_calls += 1
        wd = _libc.inotify_add_watch(self.fd, os.fsencode(directory), self.mask)
        if wd < 0:
            errno = ctypes.get_errno()
            raise OSError(errno, os.strerror(errno), directory)
        self.watches[wd] = directory
        return wd

    def add_tree(self, directory: str) -> None:
        self.add_watch(directory)
        with os.scandir(directory) as entries:
            children = [entry.path for entry in entries if entry.is_dir(follow_symlinks=False)]
        for child in children:
            self.add_tree(child)

    def start(self) -> None:
        self.add_tree(self.root)
        self._thread = threading.Thread(target=self._read_loop, name="raw-inotify", daemon=True)
        self._thread.start()

    def read_available(self) -> list[RawEvent]:
        """Read whatever the queue holds now, without waiting."""
        found: list[RawEvent] = []
        while True:
            try:
                data = os.read(self.fd, 1 << 16)
            except BlockingIOError:
                return found
            at_ns = time.monotonic_ns()
            offset = 0
            while offset < len(data):
                wd, mask, cookie, length = _EVENT_HEADER.unpack_from(data, offset)
                offset += _EVENT_HEADER.size
                name = data[offset : offset + length].split(b"\0", 1)[0].decode("utf-8", "replace")
                offset += length
                base = self.watches.get(wd, "<overflow>" if mask & IN_Q_OVERFLOW else "<unknown>")
                path = f"{base}/{name}" if name else base
                found.append(RawEvent(at_ns, path, mask, cookie))

    def _read_loop(self) -> None:
        while True:
            readable, _, _ = select.select([self.fd, self._stop_read], [], [])
            if self.fd in readable:
                for event in self.read_available():
                    self.events.append(event)
                    grows = event.mask & IN_ISDIR and event.mask & (IN_CREATE | IN_MOVED_TO)
                    if grows and self.follow_new_directories:
                        with contextlib.suppress(OSError):
                            self.add_tree(event.path)
            if self._stop_read in readable:
                return

    def stop(self) -> None:
        os.write(self._stop_write, b"x")
        if self._thread is not None:
            self._thread.join(timeout=5)
        for event in self.read_available():
            self.events.append(event)
        os.close(self.fd)
        os.close(self._stop_read)
        os.close(self._stop_write)

    def watch_count(self) -> int:
        """The watches the kernel holds for this instance, counted from /proc."""
        with open(f"/proc/self/fdinfo/{self.fd}", encoding="ascii") as handle:
            return sum(1 for line in handle if line.startswith("inotify wd:"))


# ---------------------------------------------------------------------------
# The two library observers
# ---------------------------------------------------------------------------


class WatchfilesObserver:
    """`watchfiles.watch` on a thread, with its defaults unless told otherwise; every batch is kept."""

    def __init__(self, root: str, **options: object) -> None:
        self.root = root
        self.options = {"watch_filter": None, **options}
        self.batches: list[tuple[int, list[tuple[str, str]]]] = []
        self.error: BaseException | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="watchfiles-observer", daemon=True)

    def _run(self) -> None:
        try:
            for changes in watchfiles.watch(self.root, stop_event=self._stop, **self.options):
                at_ns = time.monotonic_ns()
                self.batches.append((at_ns, sorted((change.name, path) for change, path in changes)))
        except BaseException as error:  # noqa: BLE001 - the probe records whatever the library raises
            self.error = error

    def start(self) -> None:
        self._thread.start()
        time.sleep(0.3)

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=10)

    def paths(self, change: str | None = None) -> set[str]:
        return {path for _, batch in self.batches for kind, path in batch if change in (None, kind)}


class WatchdogObserver:
    """`watchdog`'s recommended observer, recursive, with its defaults; every event is kept."""

    def __init__(self, root: str) -> None:
        self.root = root
        self.events: list[tuple[int, str, str, str]] = []
        seen = self.events

        class Keep(FileSystemEventHandler):
            def on_any_event(self, event: object) -> None:
                kind = type(event).__name__.removesuffix("Event")
                source = os.fsdecode(getattr(event, "src_path", ""))
                target = os.fsdecode(getattr(event, "dest_path", "") or "")
                seen.append((time.monotonic_ns(), kind, source, target))

        self._observer = Observer()
        self._observer.schedule(Keep(), root, recursive=True)

    def start(self) -> None:
        self._observer.start()
        time.sleep(0.3)

    def stop(self) -> None:
        self._observer.stop()
        self._observer.join(timeout=10)

    def paths(self) -> set[str]:
        return {path for _, _, source, target in self.events for path in (source, target) if path}


@dataclass
class Seen:
    root: str
    raw: RawInotify
    by_watchfiles: WatchfilesObserver | None
    by_watchdog: WatchdogObserver | None
    started_ns: int = field(default_factory=time.monotonic_ns)

    def report(self, *, limit: int = 40) -> None:
        root = self.root
        print(f"  raw inotify: {len(self.raw.events)} events")
        for event in self.raw.events[:limit]:
            print(f"    {event.line(root)}")
        if len(self.raw.events) > limit:
            print(f"    ... {len(self.raw.events) - limit} more")
        if self.by_watchfiles is not None:
            total = sum(len(batch) for _, batch in self.by_watchfiles.batches)
            print(f"  watchfiles: {len(self.by_watchfiles.batches)} batches, {total} changes")
            shown = 0
            for number, (_, batch) in enumerate(self.by_watchfiles.batches, 1):
                for kind, path in batch:
                    if shown < limit:
                        print(f"    batch {number}: {kind} {path.removeprefix(root) or '/'}")
                    shown += 1
            if shown > limit:
                print(f"    ... {shown - limit} more")
            if self.by_watchfiles.error is not None:
                print(f"    raised {type(self.by_watchfiles.error).__name__}: {self.by_watchfiles.error}")
        if self.by_watchdog is not None:
            print(f"  watchdog: {len(self.by_watchdog.events)} events")
            for _, kind, source, target in self.by_watchdog.events[:limit]:
                arrow = f" -> {target.removeprefix(root)}" if target else ""
                print(f"    {kind} {source.removeprefix(root) or '/'}{arrow}")
            if len(self.by_watchdog.events) > limit:
                print(f"    ... {len(self.by_watchdog.events) - limit} more")


@contextlib.contextmanager
def observe(
    root: str,
    *,
    settle: float = 2.2,
    libraries: bool = True,
    watchfiles_options: dict[str, object] | None = None,
) -> Iterator[Seen]:
    """Watch `root` three ways while the block acts on it, then wait `settle` seconds and stop."""
    raw = RawInotify(root)
    raw.start()
    by_watchfiles = WatchfilesObserver(root, **(watchfiles_options or {})) if libraries else None
    by_watchdog = WatchdogObserver(root) if libraries else None
    for observer in (by_watchfiles, by_watchdog):
        if observer is not None:
            observer.start()
    seen = Seen(root, raw, by_watchfiles, by_watchdog)
    try:
        yield seen
        time.sleep(settle)
    finally:
        for observer in (by_watchfiles, by_watchdog):
            if observer is not None:
                observer.stop()
        raw.stop()


# ---------------------------------------------------------------------------
# Scratch folders and counters
# ---------------------------------------------------------------------------


@contextlib.contextmanager
def scratch_folder(name: str) -> Iterator[str]:
    """A fresh folder under the scratch root, removed afterwards."""
    SCRATCH.mkdir(parents=True, exist_ok=True)
    root = tempfile.mkdtemp(prefix=f"{name}-", dir=SCRATCH)
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


def tally(events: list[RawEvent]) -> str:
    counts = Counter(mask_names(event.mask & ~IN_ISDIR) for event in events)
    return ", ".join(f"{name} {count}" for name, count in sorted(counts.items()))


def scenario(title: str, root: str, act: Callable[[str], None], **options: object) -> Seen:
    """Run one action under the three observers and print what each saw."""
    print(f"\n## {title}")
    with observe(root, **options) as seen:  # type: ignore[arg-type]
        act(root)
    seen.report()
    return seen


def machine() -> str:
    uname = os.uname()
    return f"{uname.sysname} {uname.release} {uname.machine}, {os.cpu_count()} CPUs"
