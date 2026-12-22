"""What the tests of a program's files share: a router that records, a charge that counts, and a small world.

:class:`Provider` is a ``CallerFiles`` beside the router and the charge it was handed:

    made = Provider(fs, ANN)
    handle = await made.opened("/work/a.txt")
    assert (made.router.verbs, made.charge.count) == ({"read": 1}, 1)

    handle = await made.writing("/work/a.txt", "w")
    assert await made.files.write(handle, b"mine", offset=0) == 4
    assert await made.closed(handle) is None
"""

from __future__ import annotations

import inspect
from collections import Counter
from typing import TYPE_CHECKING, Any, Final

from vfs import Authority, Principal
from vfs.programs.caller_files import CallerFiles

if TYPE_CHECKING:
    from collections.abc import Callable

    from wasiverse import Errno

    from vfs import AsyncVirtualFileSystem
    from vfs.models import EntryRow

SYSTEM: Final = Authority.system()
ANN: Final = Authority.of(Principal("ann"))
CAROL: Final = Authority.of(Principal("carol"))
NOBODY: Final = Authority.anonymous()
CHUNK: Final = 65_536
"""The bytes Python asks for in one read of a file."""
HOLD_BYTES: Final = 64 << 20
"""What a provider's unsaved bodies may hold, where a test says nothing of it."""
MODES: Final[dict[str, dict[str, Any]]] = {
    "w": {"create": True, "truncate": True, "access": "wo"},
    "a": {"create": True, "append": True, "access": "wo"},
    "x": {"create": True, "exclusive": True, "access": "wo"},
    "r+": {"access": "rw"},
}
"""What a program sends for each of Python's modes to write."""


class Recorded:
    """A router that keeps each verb it is asked for and passes it on, the answer changed where a test says how.

    *alter* is handed the verb, its path and its answer, and gives the answer the provider gets, or waits for it.
    """

    def __init__(self, router: Any, alter: Callable[[str, str, Any], Any] | None = None) -> None:
        self._router = router
        self._alter = alter
        self.asked: list[tuple[str, str, dict[str, Any]]] = []

    async def read(self, path: Any = None, paths: Any = None, **asked: Any) -> Any:
        return await self._ask("read", path, asked)

    async def stat(self, path: Any = None, paths: Any = None, **asked: Any) -> Any:
        return await self._ask("stat", path, asked)

    async def ls(self, path: Any, /, **asked: Any) -> Any:
        return await self._ask("ls", path, asked)

    async def write(self, *, path: Any, **asked: Any) -> Any:
        return await self._ask("write", path, asked)

    async def mkdir(self, path: Any, /, **asked: Any) -> Any:
        return await self._ask("mkdir", path, asked)

    async def delete(self, path: Any, /, **asked: Any) -> Any:
        return await self._ask("delete", path, asked)

    async def move(self, src: Any, dest: Any, /, **asked: Any) -> Any:
        return await self._ask("move", src, {"dest": dest, **asked})

    async def copy(self, src: Any, dest: Any, /, **asked: Any) -> Any:
        return await self._ask("copy", src, {"dest": dest, **asked})

    async def _ask(self, verb: str, path: str, asked: dict[str, Any]) -> Any:
        self.asked.append((verb, path, asked))
        sent = dict(asked)
        paths = [path, sent.pop("dest")] if "dest" in sent else [path]
        call = getattr(self._router, verb)
        answer = await (call(path=path, **sent) if verb == "write" else call(*paths, **sent))
        if self._alter is None:
            return answer
        altered = self._alter(verb, path, answer)
        return await altered if inspect.isawaitable(altered) else altered

    def of(self, verb: str) -> list[dict[str, Any]]:
        """The arguments of each call of *verb*, in order, without the authority."""
        return [
            {key: value for key, value in asked.items() if key != "authority"}
            for name, _, asked in self.asked
            if name == verb
        ]

    @property
    def verbs(self) -> dict[str, int]:
        """How many calls of each verb were asked for."""
        return dict(Counter(verb for verb, _, _ in self.asked))

    @property
    def ranges(self) -> list[tuple[int, int]]:
        """The range of each ``read``, in order."""
        return [asked["range"] for verb, _, asked in self.asked if verb == "read"]


class Charge:
    """A charge that counts its calls, and refuses each with ``spent`` once a test sets it."""

    def __init__(self) -> None:
        self.count = 0
        self.spent: Errno | None = None

    def __call__(self) -> Errno | None:
        self.count += 1
        return self.spent


class Provider:
    """The provider under test beside the router and the charge it was handed."""

    def __init__(
        self,
        fs: Any,
        who: Authority = SYSTEM,
        *,
        alter: Callable[[str, str, Any], Any] | None = None,
        windows: Any = None,
        hold_bytes: int = HOLD_BYTES,
    ) -> None:
        self.router = Recorded(fs, alter)
        self.charge = Charge()
        router: Any = self.router
        self.files = CallerFiles(router, who, charge=self.charge, hold_bytes=hold_bytes, windows=windows)

    async def open(self, path: str, mode: str = "r", *, folder_only: bool = False, **flags: Any) -> Any:
        """What the provider answers an open in one of Python's modes, for reading where none is named."""
        plain = {"create": False, "exclusive": False, "truncate": False, "access": "ro", "append": False}
        asked: Any = {**plain, **MODES.get(mode, {}), **flags}
        return await self.files.open(path, folder_only=folder_only, follow_symlinks=True, **asked)

    async def opened(self, path: str, *, folder_only: bool = False) -> int:
        """The handle of an open that is answered."""
        answer = await self.open(path, folder_only=folder_only)
        assert isinstance(answer, tuple), answer
        return answer[0]

    async def writing(self, path: str, mode: str = "w", **flags: Any) -> int:
        """The handle of an open to write that is answered."""
        answer = await self.open(path, mode, **flags)
        assert isinstance(answer, tuple), answer
        return answer[0]

    async def closed(self, handle: int, *, commit: bool = True) -> Any:
        """What a close answers, once a save it returns has ended."""
        answer = self.files.close(handle, commit=commit)
        return await answer if inspect.isawaitable(answer) else answer

    async def save(self, path: str, data: bytes, mode: str = "w") -> Any:
        """What a program is told that opens *path*, writes *data* and closes it: the first errno, or ``None``."""
        answer = await self.open(path, mode)
        if not isinstance(answer, tuple):
            return answer
        wrote = await self.files.write(answer[0], data, offset=None if mode == "a" else 0, append=mode == "a")
        closed = await self.closed(answer[0])
        return closed if wrote == len(data) else wrote

    async def whole(self, handle: int, size: int, step: int = CHUNK) -> bytes:
        """The *size* bytes of an open file, read forward *step* bytes a call, each short read asked again."""
        body = bytearray()
        while len(body) < size:
            piece = await self.files.read_at(handle, len(body), step)
            assert isinstance(piece, bytes) and piece, piece
            body += piece
        return bytes(body)

    async def pages(self, path: str, most: int = 256) -> list[list[tuple[str, str]]]:
        """Each page of a folder's listing."""
        handle, cursor, pages = await self.opened(path, folder_only=True), None, []
        while True:
            answer = await self.files.readdir_page(handle, cursor, most)
            assert isinstance(answer, tuple), answer
            names, cursor = answer
            pages.append(names)
            if cursor is None:
                return pages


async def put(fs: AsyncVirtualFileSystem, path: str, body: str | bytes = "x\n") -> EntryRow:
    """*body* stored at *path*, and the row that ``stat`` then gives."""
    named: Any = {"data": body} if isinstance(body, bytes) else {"content": body}
    written = await fs.write(path=path, **named, parents=True, authority=SYSTEM)
    assert written.success, written.errors
    return (await fs.stat(path, authority=SYSTEM)).one()


async def body_of(fs: AsyncVirtualFileSystem, path: str) -> str | bytes | None:
    """The body stored at *path*, text or bytes, or ``None`` where nothing is."""
    read = await fs.read(path, columns=["content", "data", "source"], authority=SYSTEM)
    if not read.success:
        return None
    return read.one().data if read.one().source == "bytes" else read.one().content


async def granted(fs: AsyncVirtualFileSystem, **rights: str) -> None:
    """The root closed to every caller, and ``ann`` given each right at the path spelled ``work_a`` for ``/work/a``."""
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    for path, right in rights.items():
        granted: Any = right
        assert (await fs.grant(f"/{path.replace('_', '/')}", "ann", granted, authority=SYSTEM)).success
