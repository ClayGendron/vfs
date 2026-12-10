"""Preconditions at the kernel: the vids a change requires, routed to the mount that holds each path.

A caller that requires a row to be as it read it passes the row's vid
back: ``if_vid=`` beside the single form of a change, ``if_vids=`` beside
its batch form, a mapping of paths to vids. The kernel turns the single
form into a mapping of one key, resolves each key as it resolves the
call's own targets, and hands each mount the keys of its own targets as
that mount's storage sees them:

    sites = {resolved: Site(mount.path, local) for each target of the call}
    required = routed_vids(if_vids, sites, mounts, noun="a file in entries")

A key that names no target of the call, or names a path that another key
names, is refused ``invalid`` before any storage is called. So is a key
for a mount whose storage declares no ``vid`` trait, as ``unsupported``:
a storage that issues no vid cannot honour one, and a precondition it
dropped would be a change the caller believes is guarded and is not.

This module is not public. ``vfs.base`` calls it for each change that
requires something.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Literal, NamedTuple

from vfs.ops import TwoPathOperation
from vfs.paths import Path, resolve_path
from vfs.results import ErrorKind, ResultError, classified
from vfs.storage import SupportsTraits

if TYPE_CHECKING:
    from collections.abc import Mapping

    from vfs.mounts import Mount
    from vfs.vid import VidOrAbsent

Required = dict[Path, dict[Path, "VidOrAbsent"]]
"""The vids a call requires, by the path of the mount that holds each key, then by the key as that mount sees it."""


class Site(NamedTuple):
    """Where one target of a change goes: the path of its mount, and its own path as that mount's storage sees it."""

    mount: Path
    local: Path


# ---------------------------------------------------------------------------
# Routing the keys
# ---------------------------------------------------------------------------


def single_or_batch(
    key: str | None, if_vid: VidOrAbsent | None, if_vids: Mapping[str, VidOrAbsent] | None
) -> Mapping[str, VidOrAbsent] | None:
    """What a change requires, as one mapping: ``{key: if_vid}`` for the single form, else *if_vids*.

    The gate has already refused a call that gives both forms, so at
    most one of *if_vid* and *if_vids* is given here.
    """
    return {key: if_vid} if key is not None and if_vid is not None else if_vids


def required_by_mount(
    if_vids: Mapping[str, VidOrAbsent], sites: Mapping[Path, Site], *, noun: str, verb: str | None = None
) -> Required | ResultError:
    """Each key of *if_vids* resolved, matched to its target in *sites*, and keyed as its mount sees it.

    *noun* names what a key must be, in the refusal of one that is not:
    ``"a file in entries"``, ``"one of paths"``. A key that is
    no valid path names no target either, so it answers the same way.
    """
    required: Required = {}
    for key, vid in if_vids.items():
        resolved = resolve_path(key, mutation=True, verb=verb)
        site = sites.get(resolved.path) if resolved.path is not None else None
        if site is None:
            detail = f"each key of if_vids must be the path of {noun}"
            return classified(ErrorKind.invalid, detail=detail, data={"raw": str(key)})
        keyed = required.setdefault(site.mount, {})
        if site.local in keyed:
            return classified(ErrorKind.invalid, detail="if_vids names one path twice", data={"raw": str(key)})
        keyed[site.local] = vid
    return required


def routed_vids(
    if_vids: Mapping[str, VidOrAbsent],
    sites: Mapping[Path, Site],
    mounts: Mapping[Path, Mount],
    *,
    noun: str,
    verb: str | None = None,
) -> Required | ResultError:
    """The keys of *if_vids* keyed by mount, as :func:`required_by_mount` keys them, or the first refusal.

    A key that names no target or names one twice is refused first; then
    a mount that receives a key and whose storage issues no vid.
    """
    required = required_by_mount(if_vids, sites, noun=noun, verb=verb)
    if isinstance(required, ResultError):
        return required
    return vids_unissued(required, mounts) or required


def coerce_pairs(
    op: Literal["move", "copy"], src: str | None, dest: str | None, batch: object
) -> list[TwoPathOperation] | ResultError:
    """Turn single or batch move/copy inputs into :class:`TwoPathOperation` rows, or an ``invalid`` refusal."""
    if batch is not None:
        if isinstance(batch, (str, bytes)) or not isinstance(batch, Iterable):
            detail = f"{op} batch must be an iterable of (src, dest) pairs, got {type(batch).__name__}"
            return classified(ErrorKind.invalid, detail=detail)
        raw = list(batch)
    else:
        assert src is not None and dest is not None
        raw = [TwoPathOperation(src=src, dest=dest)]
    operations: list[TwoPathOperation] = []
    for item in raw:
        if isinstance(item, TwoPathOperation):
            operations.append(item)
        elif (
            isinstance(item, (tuple, list)) and len(item) == 2 and isinstance(item[0], str) and isinstance(item[1], str)
        ):
            operations.append(TwoPathOperation(src=item[0], dest=item[1]))
        else:
            detail = f"{op} pair must be (src, dest) of two strings: {item!r}"
            return classified(ErrorKind.invalid, detail=detail)
    return operations


def routed_pair_vids(
    if_vids: Mapping[str, VidOrAbsent],
    sources: Mapping[Path, Site],
    dests: Mapping[Path, Site],
    mounts: Mapping[Path, Mount],
    *,
    op: Literal["move", "copy"],
    replace: bool,
    source_only: bool = False,
) -> Required | ResultError:
    """Route ``if_vids`` for ``move`` or ``copy``, enforcing endpoint sets, overlap ambiguity, and vid support."""
    if not if_vids:
        return {}
    if op == "move":
        allow_dest = replace and not source_only
        sites = {**dests, **sources} if allow_dest else sources
        noun = "a source or destination in moves" if allow_dest else "a source in moves"
    else:
        sites = dests
        noun = "a destination in copies"
    overlap = sources.keys() & dests.keys() if replace and not source_only else frozenset[Path]()
    required: Required = {}
    for key, vid in if_vids.items():
        resolved = resolve_path(key, mutation=True)
        site = sites.get(resolved.path) if resolved.path is not None else None
        if site is None:
            detail = f"each key of if_vids must be the path of {noun}"
            return classified(ErrorKind.invalid, detail=detail, data={"raw": str(key)})
        if resolved.path in overlap:
            detail = "if_vids names a path that is both a source and a destination"
            return classified(ErrorKind.invalid, detail=detail, data={"raw": str(key)})
        keyed = required.setdefault(site.mount, {})
        if site.local in keyed:
            return classified(ErrorKind.invalid, detail="if_vids names one path twice", data={"raw": str(key)})
        keyed[site.local] = vid
    return vids_unissued(required, mounts) or required


def vids_unissued(required: Required, mounts: Mapping[Path, Mount]) -> ResultError | None:
    """The refusal of the first mount that receives a key and whose storage declares no ``vid`` trait, or nothing."""
    for path in required:
        if not issues_vids(mounts[path]):
            detail = "the storage mounted here issues no vid, so a change there cannot require one"
            return classified(ErrorKind.unsupported, path, detail=detail)
    return None


def issues_vids(mount: Mount) -> bool:
    """Whether the storage of *mount* declares the ``vid`` trait, and so honours a vid a change requires."""
    storage = mount.storage
    return isinstance(storage, SupportsTraits) and storage.traits().get("vid") == "entry_version"
