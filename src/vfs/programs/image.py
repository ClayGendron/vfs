"""The one image every run of Python starts from: loaded from the host's file, or made in memory, once a process.

An image is a ``Snapshot`` of the ``python`` program taken after every bundled package was imported, so a run that
starts from it finds pandas already loaded. Its host makes the file once, as the application is built, and names it
to the file system:

    save_python_image("/srv/app/python.image")
    image = await python_image("/srv/app/python.image")

**The first run of Python loads it, and nothing before does.** It takes a second and 237 MiB, which a process that
runs no Python never pays, and a server that forks its workers forks no copy of.

**One load serves every run that waits for it**, whichever file system or event loop it is on. The load runs on a
thread of its own, so it takes no worker from grep or from a line, and a run whose deadline passes stops waiting
while the load goes on.

**With no file, or one that is refused, the image is made in memory**, which takes about ten seconds, and the host's
log says so. Wasiverse refuses a file its user does not own or others may write: whoever writes an image writes code
that runs as every caller of Python.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from concurrent.futures import Future
from pathlib import Path as FsPath
from typing import TYPE_CHECKING, Final

from wasiverse import NotDownloaded, Snapshot, SnapshotMismatch

from vfs.programs.store import shared_wasiverse

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)

IMAGE_THREAD: Final = "vfs-python-image"
"""The name of the thread that loads or makes the image and then ends."""

_ADVICE: Final = "make its file with 'vfs python-image <path>', as the user the application runs as"


# ---------------------------------------------------------------------------
# The file
# ---------------------------------------------------------------------------


def image_path(given: object) -> str | None:
    """*given*, a path of the host or ``None``, made absolute now, since the working directory may change.

    Raises ``TypeError`` for a value that is no path, and ``ValueError`` for an empty one. Nothing is read.
    """
    if given is None:
        return None
    path = os.fspath(given) if isinstance(given, os.PathLike) else given
    if not isinstance(path, str):
        msg = f"python_image must be a path or None, not {type(given).__name__}"
        raise TypeError(msg)
    if not path:
        msg = "python_image must be a path or None, not an empty string"
        raise ValueError(msg)
    # Never resolved: wasiverse refuses a symbolic link, and following one here would hide it.
    return str(FsPath(path).absolute())


def save_python_image(path: str) -> None:
    """Make the image and save it at *path*, over any file there; the file is its user's alone to read.

    Raises ``NotDownloaded`` where the program is not on this machine, ``SnapshotFailed`` where it could not be made,
    and ``OSError`` where it cannot be saved, a folder that others may write among the reasons.
    """
    _made().save(path)


# ---------------------------------------------------------------------------
# The one image of the process
# ---------------------------------------------------------------------------

# Each file's load, whose result is ``None`` where the file was refused, and beneath ``None`` the making in memory.
_images: dict[str | None, Future[Snapshot | None]] = {}
_lock = threading.Lock()


async def python_image(path: str | None) -> Snapshot:
    """The image in the file at *path*, or one made in memory where there is none or it is refused.

    The first call of a process starts the load, and every other call waits for the same one. A cancelled wait
    leaves the load running. A load that fails, or that cannot start, raises in each call then waiting and is
    forgotten, so the next call tries again.
    """
    image = None if path is None else await asyncio.wrap_future(_shared(path, lambda: _loaded(path)))
    if image is None:
        image = await asyncio.wrap_future(_shared(None, lambda: _made_in_memory(named=path is not None)))
        assert image is not None
    return image


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _shared(key: str | None, work: Callable[[], Snapshot | None]) -> Future[Snapshot | None]:
    """The one future of *key*, whose *work* starts now on a thread of its own where none has.

    Raises ``RuntimeError`` where the machine can start no thread; nothing is then kept, and the log says so.
    """
    with _lock:
        future = _images.get(key)
        if future is None:
            future = Future()
            # Running from the start, so a waiter's cancel never reaches the work or another waiter.
            future.set_running_or_notify_cancel()
            try:
                threading.Thread(target=_settle, args=(key, future, work), name=IMAGE_THREAD, daemon=True).start()
            except RuntimeError as exc:
                logger.warning("the image of Python could not be made: %s: %s", type(exc).__name__, exc)
                raise
            # Kept once its thread runs: a future that nothing settles would hold every later run.
            _images[key] = future
        return future


def _settle(key: str | None, future: Future[Snapshot | None], work: Callable[[], Snapshot | None]) -> None:
    """Run *work* and hand its end to every waiter of *future*; a failure is logged once and not kept."""
    try:
        image = work()
    except BaseException as exc:
        if not isinstance(exc, NotDownloaded):
            logger.warning("the image of Python could not be made: %s: %s", type(exc).__name__, exc)
        with _lock:
            _images.pop(key, None)
        future.set_exception(exc)
    else:
        future.set_result(image)


def _loaded(path: str) -> Snapshot | None:
    """The image of Python saved at *path*, or ``None`` where the file is refused.

    Wasiverse refuses it at the load or as another release's, and vfs refuses one made from another program.
    """
    try:
        image = Snapshot.load(path)
        image.check()
        # The check compares an image with the program that made it, whichever that was.
        if image.origin.program != "python":
            msg = f"it was made from {image.origin.program!r} and not from 'python'"
            raise SnapshotMismatch(msg)
    except (ValueError, OSError) as exc:
        logger.warning("the image of Python was not loaded, so one is made in memory: %s; %s", exc, _ADVICE)
        return None
    return image


def _made_in_memory(*, named: bool) -> Snapshot:
    """An image made for this process alone. Where no file was *named*, the log is told what that costs."""
    image = _made()
    if not named:
        logger.warning("no image of Python is named, so one was made in memory, as each process will; %s", _ADVICE)
    return image


def _made() -> Snapshot:
    """An image with every bundled package imported. ``root`` is a private folder matplotlib keeps its fonts in."""
    return shared_wasiverse().make_snapshot("python", packages=True, root=True)


def _forget_images() -> None:  # pragma: no cover - runs only in a forked child; pinned by a subprocess test
    """Drop the loads a forked child inherited, whose threads are not in it, and a lock held at the fork."""
    global _images, _lock
    _images = {}
    _lock = threading.Lock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_forget_images)
