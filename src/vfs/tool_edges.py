"""Edges at a tool's path: which ends name a tool, what a tool end needs, and where the storage is answered.

A tool is no stored row, and an edge is two row ids. So the kernel gives
a tool path an anchor, one empty file at the tool's seam address in the
root storage, and hands the storage each tool end at that address. The
proof that the caller may name the end is the kernel's, by the rung it
holds at the tool's path, and comes first: a refusal here writes no
anchor and calls no storage.

    end_in_view(Path("/bin/publish"))      # Path("/.vfs/bin/publish"), a tool end
    end_in_view(Path("/bin"))              # invalid: an edge inside /bin or /mcp names a tool
    end_in_view(Path("/docs/a.md"))        # None, a file end
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, Literal, NamedTuple

from vfs.catalogue import ShippedWord, tool_rungs
from vfs.models import Entry
from vfs.paths import METADATA_ROOT, Path, face_address, seam_address, view_name
from vfs.result_errors import TARGET_KEY
from vfs.results import ErrorKind, ResultError, Rows, classified
from vfs.storage.grants import LEVEL_RANK
from vfs.views import root_rights_mode

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from vfs.authority import Authority
    from vfs.catalogue import Catalogue
    from vfs.models import EdgeChange
    from vfs.mounts import Mount
    from vfs.ops import Rung

# ---------------------------------------------------------------------------
# Module constants and shared types
# ---------------------------------------------------------------------------

TOOL_END_DETAIL: Final = "an edge inside /bin or /mcp names a tool"
"""Why an end inside a view that is no tool's path is refused."""

# The views whose paths are no end but a tool's; the trash view is refused in its own words first.
_TOOLLESS_VIEWS: Final[frozenset[str]] = frozenset({"bin", "dev", "proc"})

Position = Literal["source", "target"]


class ToolEnd(NamedTuple):
    """One end of an edge at a tool's path: the address the caller named, its seam address, and its place."""

    face: Path
    seam: Path
    position: Position


# ---------------------------------------------------------------------------
# Which ends name a tool
# ---------------------------------------------------------------------------


def end_in_view(full: Path) -> Path | ResultError | None:
    """The seam address of a tool end, the refusal of any other end inside a view, or ``None`` for a file's end.

    A tool's path is ``/bin/<name>``, one segment beneath the head. The
    head, a path beneath a tool, and every path of ``/dev`` and ``/proc``
    are refused. A path of ``/mcp`` is left to the grammar, which refuses
    a change there.
    """
    view = view_name(full)
    if view not in _TOOLLESS_VIEWS:
        return None
    if view == "bin" and full.count("/") == 2:
        return seam_address(full)
    return classified(ErrorKind.invalid, full, detail=TOOL_END_DETAIL)


# ---------------------------------------------------------------------------
# The proof of a tool end
# ---------------------------------------------------------------------------


async def prove_tool_ends(
    catalogue: Catalogue, mount: Mount, op: Literal["mkedge", "rmedge"], ends: Sequence[ToolEnd], who: Authority
) -> list[ResultError]:
    """The refusals of *ends* by the rung *who* holds at each, from one rights question of them all.

    A source needs ``contribute`` and a target of ``mkedge`` needs
    ``list``, as at a file. A name the caller's catalogue does not hold,
    or one it may not list, answers ``not_found`` as one no tool has; a
    caller with no name below the rung answers ``unauthenticated``. The
    source of ``rmedge`` needs ``contribute`` alone, so an edge at a name
    no tool has now can still be removed.
    """
    rungs = await tool_rungs(mount, list(dict.fromkeys(end.seam for end in ends)), who)
    if isinstance(rungs, list):
        return rungs
    refusals: list[ResultError] = []
    for end in ends:
        refusal = _judged(catalogue, op, end, rungs[end.seam], who)
        if refusal is not None:
            refusals.append(refusal)
    return refusals


def held_seams(catalogue: Catalogue, mount: Mount, seams: Iterable[Path], who: Authority) -> frozenset[Path]:
    """The *seams* of words vfs ships, which a named caller holds by the catalogue, for a root that serves ``rungs_at``.

    Empty for a caller with no name, the system, and a root that keeps
    no grants or cannot read them: there the storage's own judgement
    reads what the kernel's question read.
    """
    if who.is_anonymous or who.is_system or root_rights_mode(mount.storage, mount.declared_caps) != "rungs_at":
        return frozenset()
    return frozenset(seam for seam in seams if _shipped(catalogue, seam))


# ---------------------------------------------------------------------------
# The anchor
# ---------------------------------------------------------------------------


def anchor_entries(seams: Iterable[Path]) -> list[Entry]:
    """The empty files that stand for each tool path in *seams*, one a path, in path order."""
    return [Entry(path=seam, content="") for seam in sorted(set(seams))]


# ---------------------------------------------------------------------------
# The answer at the face
# ---------------------------------------------------------------------------


def at_face(result: Rows[EdgeChange], ends: Sequence[ToolEnd]) -> Rows[EdgeChange]:
    """*result* with every seam address put back at the tool's face address, and none naming the meta root.

    A refusal at ``/.vfs`` or at a directory above an anchor names the
    first tool end beneath it, so no answer to a face names ``/.vfs``.
    """
    rows = tuple(
        row.model_copy(
            update={
                "path": face_address(row.path),
                "source": face_address(row.source),
                "target": face_address(row.target),
            }
        )
        for row in result.rows
    )
    errors = [_error_at_face(error, ends) for error in result.errors]
    return result.model_copy(update={"rows": rows, "errors": errors})


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _shipped(catalogue: Catalogue, seam: Path) -> bool:
    """Whether *seam* is the seam address of a word vfs ships in *catalogue*."""
    entry = catalogue.entries.get(seam.rsplit("/", 1)[-1])
    return isinstance(entry, ShippedWord) and entry.seam == seam


def _judged(
    catalogue: Catalogue, op: Literal["mkedge", "rmedge"], end: ToolEnd, rung: Rung, who: Authority
) -> ResultError | None:
    """One tool end's refusal by the table of what its position needs, or ``None`` when the call goes on."""
    need: Rung = "contribute" if end.position == "source" else "list"
    held = LEVEL_RANK[rung]
    if held >= LEVEL_RANK[need] and (op == "rmedge" or _registered(catalogue, end.seam)):
        return None
    if who.is_anonymous and held < LEVEL_RANK[need]:
        return classified(ErrorKind.unauthenticated, end.face)
    if held < LEVEL_RANK["list"] or not _registered(catalogue, end.seam):
        return classified(ErrorKind.not_found, end.face)
    return classified(ErrorKind.permission_denied, end.face)


def _registered(catalogue: Catalogue, seam: Path) -> bool:
    """Whether a tool of *catalogue* stands at *seam*."""
    entry = catalogue.entries.get(seam.rsplit("/", 1)[-1])
    return entry is not None and entry.seam == seam


def _error_at_face(error: ResultError, ends: Sequence[ToolEnd]) -> ResultError:
    """*error* with its path, its source and the target its data names each put at the face."""
    update: dict[str, object] = {"path": _face_of(error.path, ends), "source": _face_of(error.source, ends)}
    target = None if error.data is None else error.data.get(TARGET_KEY)
    if isinstance(target, str):
        assert error.data is not None
        update["data"] = {**error.data, TARGET_KEY: str(_face_of(Path(target), ends))}
    return error.model_copy(update=update)


def _face_of(path: Path | None, ends: Sequence[ToolEnd]) -> Path | None:
    """*path* at the face: an anchor or a directory above one names the first tool end there, else its face address."""
    if path is None or (path != METADATA_ROOT and not path.startswith(METADATA_ROOT + "/")):
        return path
    for end in ends:
        if end.seam == path or end.seam.startswith(path + "/"):
            return end.face
    return face_address(path)
