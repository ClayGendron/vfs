"""What the tests of a program's files share: a router that records, a charge that counts, and a small world.

:class:`Provider` is a ``CallerFiles`` beside the router and the charge it was handed:

    made = Provider(fs, ANN)
    handle = await made.opened("/work/a.txt")
    assert (made.router.verbs, made.charge.count) == ({"read": 1}, 1)
"""

from __future__ import annotations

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


class Recorded:
    """A router that keeps each verb it is asked for and passes it on, the answer changed where a test says how."""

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

    async def _ask(self, verb: str, path: str, asked: dict[str, Any]) -> Any:
        self.asked.append((verb, path, asked))
        answer = await getattr(self._router, verb)(path, **asked)
        return answer if self._alter is None else self._alter(verb, path, answer)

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
    ) -> None:
        self.router = Recorded(fs, alter)
        self.charge = Charge()
        router: Any = self.router
        self.files = CallerFiles(router, who, charge=self.charge, windows=windows)

    async def open(self, path: str, *, folder_only: bool = False) -> Any:
        """What the provider answers an open for reading."""
        return await self.files.open(
            path,
            folder_only=folder_only,
            follow_symlinks=True,
            create=False,
            exclusive=False,
            truncate=False,
            access="ro",
            append=False,
        )

    async def opened(self, path: str, *, folder_only: bool = False) -> int:
        """The handle of an open that is answered."""
        answer = await self.open(path, folder_only=folder_only)
        assert isinstance(answer, tuple), answer
        return answer[0]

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


async def granted(fs: AsyncVirtualFileSystem, **rights: str) -> None:
    """The root closed to every caller, and ``ann`` given each right at the path spelled ``work_a`` for ``/work/a``."""
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    for path, right in rights.items():
        granted: Any = right
        assert (await fs.grant(f"/{path.replace('_', '/')}", "ann", granted, authority=SYSTEM)).success
