"""The listing cursor at the kernel: one page of ``ls``, ``tree`` or ``glob`` across every mount the listing reaches.

A caller pages a listing with ``after=`` and ``limit=``. The key is the
path of the last row of the page before, in the caller's namespace. One
listing can reach several mounts, so the kernel asks each of them for its
own page, from the key as that mount sees it, and merges the pages by the
frontier rule of :mod:`vfs.results.paging`:

    cursor = Cursor.opened("ls", after, limit)
    answer = await listing.listed(cursor.asking(ask), mount, "ls", path=rel)
    page = cursor.page(answer)

A storage that declares the ``listing_cursor`` trait receives ``after``
and ``limit`` and pages by itself. Any other storage is asked for its
whole listing, and the kernel cuts the page from it: a slower answer,
and the same rows. A mount that every row of the page lies before is not
asked at all. Rows the kernel adds itself, such as the row at a mount
point, obey the same key and the same frontier as the rows of a storage.

This module is not public. ``vfs.base`` opens a cursor for each paged call.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from vfs.deadline import WALL_TIME_BUDGET, Deadline
from vfs.models import EntryRow
from vfs.offload import wall_truncation
from vfs.paths import (
    MAX_PATH_LENGTH,
    MAX_SEGMENT_LENGTH,
    ROOT,
    TRASH_ROOT,
    Path,
    address_of,
    byte_length,
    is_face_trash_path,
    is_trash_path,
    local_after,
    local_after_trash,
    rebase_face_overflows,
    rebase_face_path,
    resolve_path,
    trash_path_of,
)
from vfs.results import ErrorKind, Rows, as_answer, classified, refused
from vfs.results.paging import FOREIGN_KEY, paged, resumes
from vfs.storage import SupportsTraits

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from vfs.authority import Authority
    from vfs.mounts import AskStorage, Mount
    from vfs.ops import ListingOp, Op
    from vfs.results import A

    Covering = Callable[[Path, Mount], Path | None]

# ---------------------------------------------------------------------------
# The cursor of one call
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Cursor:
    """The page one call of ``ls``, ``tree`` or ``glob`` asks for, and the keys its storages gave back.

    ``after`` is the key, ``None`` at the first page, and ``limit`` the
    most rows the page holds, ``None`` for every row after the key.
    ``invalid`` says why the caller's key is no path, and is ``None``
    when it is one. ``keys`` gathers the key of each storage asked, in
    the kernel's coordinates, ``None`` for a storage that is finished.
    """

    op: ListingOp
    after: Path | None
    limit: int | None
    invalid: str | None = None
    keys: list[Path | None] = field(default_factory=list)

    @classmethod
    def opened(cls, op: ListingOp, after: str | None, limit: int | None) -> Cursor | None:
        """Return the cursor of a call that names ``after`` or ``limit``, and ``None`` for one that names neither."""
        if after is None:
            return None if limit is None else cls(op, None, limit)
        resolved = resolve_path(after)
        invalid = None if resolved.path is not None else f"after is no path: {resolved.error}"
        return cls(op, resolved.path, limit, invalid)

    def refusal(self, mount: Path | None = None, rel: Path | None = None) -> str | None:
        """Return why the key cannot resume this listing of ``rel`` in the mount at ``mount``, or ``None``.

        The key must be a path. For ``ls`` it must name a child of the
        directory, and for ``tree`` a path strictly beneath its root, both
        in that mount's coordinates and at the stored address, so a key
        under the trash view's head is read as the row it names. The head
        itself lists rows at every depth and takes any key in its mount.
        ``glob`` takes any key, because its rows are in one global order.
        The check is pure, so a foreign key costs no storage call.
        """
        if self.invalid is not None:
            return self.invalid
        if self.after is None or mount is None or rel is None:
            return None
        if self.op == "glob":
            return None
        if is_trash_path(str(rel)):
            if not is_face_trash_path(self.after):
                return FOREIGN_KEY
            local = local_after_trash(self.after, mount)
        else:
            local = local_after(self.after, mount)
        if local.key is not None and resumes(self.op, str(rel), local.key):
            return None
        return FOREIGN_KEY

    def asking(self, ask: AskStorage, *, covering: Covering | None = None) -> AskStorage:
        """Return ``ask``, with each call of this cursor's verb turned into a call for that storage's page.

        Every other call passes through unchanged. A storage with no row
        after the key is not called, and counts as finished. When
        *covering* is given (taking a mount-local path and its mount),
        rows and keys shadowed by a deeper mount are skipped so
        ``next_after`` never discloses a covered path.
        """

        async def paged_ask(
            mount: Mount, op: Op, answer: type[A], *, authority: Authority | None = None, **kwargs: Any
        ) -> A:
            if op != self.op:
                return await ask(mount, op, answer, authority=authority, **kwargs)
            # A page of this cursor's verb is rows of entries, the type the verb's caller handed down.
            return as_answer(await self._asked(ask, mount, authority, kwargs, covering), answer)

        return paged_ask

    async def _asked(
        self,
        ask: AskStorage,
        mount: Mount,
        authority: Authority | None,
        kwargs: dict[str, Any],
        covering: Covering | None = None,
    ) -> Rows[EntryRow]:
        """Ask the storage of ``mount`` for its page of this listing, and record the key it gave back."""
        touches_trash = _touches_trash(kwargs)
        local = local_after_trash(self.after, mount.path) if touches_trash else local_after(self.after, mount.path)
        if local.state == "past":
            self.keys.append(None)
            return Rows[EntryRow](ops=(self.op,))
        if pages_itself(mount):
            start_key = local.key
            may_jump = self.op != "ls" or touches_trash
            if (
                may_jump
                and covering is not None
                and start_key is not None
                and (start_cover := covering(start_key, mount)) is not None
            ):
                start_key = _jump_covered(start_cover, mount.path, start_key)
            answer = await ask(
                mount, self.op, Rows[EntryRow], authority=authority, after=start_key, limit=self.limit, **kwargs
            )
            if answer.success and covering is not None:
                answer = await self._skip_covered(ask, mount, authority, kwargs, answer, covering, may_jump=may_jump)
        else:
            whole = await ask(mount, self.op, Rows[EntryRow], authority=authority, **kwargs)
            if whole.success and covering is not None and whole.rows:
                shown = tuple(row for row in whole.rows if covering(row.path, mount) is None)
                if len(shown) != len(whole.rows):
                    whole = whole.model_copy(update={"rows": shown})
            answer = paged(whole, (), after=local.key, limit=self.limit)
        key = answer.next_after if answer.success else None
        # A key too long to rebase ends that mount's listing; the rebase of the answer records why.
        self.keys.append(
            None if key is None or rebase_face_overflows(mount.path, key) else rebase_face_path(key, mount.path)
        )
        return answer

    async def _skip_covered(
        self,
        ask: AskStorage,
        mount: Mount,
        authority: Authority | None,
        kwargs: dict[str, Any],
        answer: Rows[EntryRow],
        covering: Covering,
        *,
        may_jump: bool,
    ) -> Rows[EntryRow]:
        """Advance past any trailing subtree shadowed by a deeper mount so ``next_after`` stays visible."""
        key = answer.next_after
        cover = None if key is None else covering(key, mount)
        if cover is None:
            return answer
        kept = [row for row in answer.rows if covering(row.path, mount) is None]
        errors = list(answer.errors)
        deadline = Deadline.after(WALL_TIME_BUDGET)
        while cover is not None and key is not None:
            if any(error.kind is ErrorKind.truncated for error in errors) or deadline.expired():
                if not any(error.kind is ErrorKind.truncated for error in errors):
                    errors.append(wall_truncation("listing reached the wall-time budget while skipping covered mounts"))
                key = None
                break
            jump = _jump_covered(cover, mount.path, key) if may_jump else key
            remaining = None if self.limit is None else max(1, self.limit - len(kept))
            step = await ask(mount, self.op, Rows[EntryRow], authority=authority, after=jump, limit=remaining, **kwargs)
            if not step.success:
                return step
            errors.extend(step.errors)
            kept.extend(row for row in step.rows if covering(row.path, mount) is None)
            next_key = step.next_after
            if next_key is not None and _order_key(next_key) <= _order_key(jump):
                detail = "storage listing cursor did not advance"
                return refused(self.op, classified(ErrorKind.backend_unavailable, ROOT, detail=detail))
            key = next_key
            cover = None if key is None else covering(key, mount)
        return answer.model_copy(update={"rows": tuple(kept), "errors": errors, "next_after": key})

    def page(self, result: Rows[EntryRow]) -> Rows[EntryRow]:
        """Return the merged ``result`` of this call cut to its page, with the page's key, by the frontier rule.

        A call that failed carries no key, so a caller never resumes
        a listing that did not answer.
        """
        if not result.success:
            return result.model_copy(update={"next_after": None})
        return paged(result, self.keys, after=self.after, limit=self.limit)


def pages_itself(mount: Mount) -> bool:
    """Return whether the storage of ``mount`` declares that it pages its own listings by key."""
    storage = mount.storage
    return isinstance(storage, SupportsTraits) and storage.traits().get("listing_cursor") == "keyset"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _order_key(path: Path) -> tuple[str, bool]:
    """Ordering key matching database keyset order (stored path, then live before trashed)."""
    address = address_of(str(path))
    return (address.stored, address.trashed)


def _touches_trash(kwargs: Mapping[str, Any]) -> bool:
    """Return whether a listing call's patterns or scope may interleave rows from the trash view."""
    patterns = kwargs.get("patterns")
    if patterns and any(TRASH_ROOT in str(value) for value in patterns):
        return True
    scope = kwargs.get("scope")
    if scope is not None and any(is_trash_path(str(root)) for root in scope.roots):
        return True
    path = kwargs.get("path")
    return path is not None and is_trash_path(str(path))


def _jump_covered(cover: Path, mount_path: Path, key: Path) -> Path:
    """Return a key jumping past *cover*'s subtree in *mount_path*'s coordinates, leaving exact-head siblings intact."""
    local_cover = cover.without_mount(mount_path)
    cover_key = Path(trash_path_of(local_cover)) if is_trash_path(key) else local_cover
    return _past_mount(cover_key, key) if key != cover_key else key


def _past_mount(local_cover: Path, key: Path) -> Path:
    """Return a canonical key past paths under *local_cover* and strictly before ``local_cover + '0'``."""
    remaining = min(MAX_SEGMENT_LENGTH, MAX_PATH_LENGTH - byte_length(local_cover) - 1)
    if remaining <= 0:
        return key
    whole, rem = divmod(remaining, 4)
    tail = "" if rem == 0 else ("~", "\u07ff", "\uffff")[rem - 1]
    segment = ("\U0010ffff" * whole) + tail
    candidate = resolve_path(f"{local_cover}/{segment}").path
    return candidate if candidate is not None and candidate > key else key
