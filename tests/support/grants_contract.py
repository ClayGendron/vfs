"""Row-level grants conformance — what each authority sees and may write.

``GrantsContract`` mixes into every ``StorageContract`` leg, so the same
triples — *(authority shape, row state, verb) → answer* — run on the
in-memory, SQLite-file and server engines alike. Every test builds the
same small world through the public verbs, as the system actor:

    /eng/spec.md            group:eng holds read_write on /eng; ann is a member
    /eng/secret/plan.md
    /pub/readme.md          bob and ann hold read on /pub
    /pub/deep/x.md          carol holds read_write on /pub/deep only
    /hr/case.md             owned by ann (the owner floor)
    /hr/other.md

with the root posture ``private``: a caller holds only what its own,
its groups' and its ownership give it. The pair authority acts for ann
and bob at once, so it holds only what both hold.
"""

from __future__ import annotations

import asyncio
import math
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path as FsPath
from typing import TYPE_CHECKING, Any, ClassVar, Protocol, TypeVar, cast

import pytest
from sqlalchemy import and_, event, insert, select, text, update

from tests.support.database_helpers import begin_as_writer
from tests.support.legs import Leg, asked_again_on
from tests.support.pages import engine_tag, fences
from tests.support.statements import is_statistics_statement
from tests.support.statements import recorded as recorded_statements
from tests.support.tokens import lawful_claims, sign, verifier
from vfs.authority import (
    ATTEST_MEMBERS_SCOPE,
    EVERYONE_NAME,
    GROUP_NAME_PREFIX,
    MAX_PRINCIPAL_ID_LENGTH,
    Authority,
    Principal,
    authority_from_attestation,
    authority_from_token,
)
from vfs.models import Edge, Entry, EntryRow
from vfs.ops import RUNGS
from vfs.paths import TRASH_ROOT, Path
from vfs.pattern_matching import ScopeChannel
from vfs.results import ErrorKind, Grants, Outcome, ResultError, Rows, Rungs, Severity
from vfs.storage import (
    HOLDS,
    RUNGS_AT,
    CopyCall,
    DestroyCall,
    MkdirCall,
    MoveCall,
    ResolvedPair,
    RestoreCall,
    RmedgeCall,
    StorageBackend,
    SupportsAdmits,
    SupportsClose,
    SupportsGrants,
    SupportsHolds,
    SupportsModes,
    SupportsMutation,
    SupportsPatternSearch,
    SupportsRankedSearch,
    SupportsRebuild,
    SupportsRungsAt,
    SupportsSessionFolders,
    WriteCall,
    changing_call,
)
from vfs.storage.backends.database import DatabaseStorage, rights
from vfs.storage.backends.database import grep as grep_module
from vfs.storage.backends.database import homes as homes_module
from vfs.storage.backends.database import search as search_module
from vfs.storage.backends.database.labels import Relabeller, mark_relabel
from vfs.storage.backends.database.revision import bump_revision
from vfs.storage.grants import LEVEL_RANK, MAX_GROUP_DEPTH, GrantLevel, GrantRow, Rights
from vfs.storage.replace import EditOperation
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Generator, Mapping, Sequence

    from vfs.models import Change
    from vfs.ops import Op
    from vfs.results import Grant, Ranking

needs = pytest.mark.needs

E = TypeVar("E", bound=EntryRow)
"""The row of the answer a helper reads paths from: a read's, a change's or a search's."""

SYSTEM = Authority.system()
ANON = Authority.anonymous()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))
CAROL = Authority.of(Principal("carol"))
DAVE = Authority.of(Principal("dave"))
ZED = Authority.of(Principal("zed"))
PAIR = Authority.on_behalf_of({Principal("ann"), Principal("bob")}, actor=Principal("bot", kind="service"))

FILES = {
    "/eng/spec.md": "the spec names the lantern",
    "/eng/secret/plan.md": "the plan names the lantern",
    "/pub/readme.md": "the readme names the lantern",
    "/pub/deep/x.md": "deep text",
    "/hr/other.md": "other text",
}


# bob's dirty files in the scan-tier rows, and the cut those rows patch onto both verbs.
SCAN_TIER_FRESH = ("/pub/fresh0.md", "/pub/fresh1.md")
SCAN_TIER_CUT = 2

# The planted-ladder probe word and the known counts of its ladder words.
PROBE = "e48213"
LADDER = (1, 2, 3, 4)


# One call per gated verb, made as anonymous on the private world.
ANONYMOUS_CALLS: dict[str, Callable[[GrantsBackend], Awaitable[Outcome]]] = {
    "read": lambda s: s.read(path=Path("/pub/readme.md"), authority=ANON),
    "ls": lambda s: s.ls(path=Path("/"), authority=ANON),
    "glob": lambda s: s.glob(patterns=("/**",), authority=ANON),
    "grep": lambda s: s.grep(pattern="x", allow_scan=True, authority=ANON),
    "search": lambda s: s.search(query="x", authority=ANON),
    "write": lambda s: s.write(entries=[Entry(path=Path("/n.md"), content="x")], authority=ANON),
    "edit": lambda s: s.edit(path=Path("/pub/readme.md"), edits=[EditOperation("a", "b")], authority=ANON),
    "delete": lambda s: s.delete(path=Path("/pub/readme.md"), authority=ANON),
    "restore": lambda s: s.restore(path=Path("/pub/readme.md"), authority=ANON),
    "destroy": lambda s: s.destroy(path=Path("/.vfs/trash/pub/readme.md"), authority=ANON),
    "mkdir": lambda s: s.mkdir(path=Path("/d"), authority=ANON),
    "move": lambda s: s.move(operations=[ResolvedPair(Path("/pub/readme.md"), Path("/r.md"))], authority=ANON),
    "copy": lambda s: s.copy(operations=[ResolvedPair(Path("/pub/readme.md"), Path("/r.md"))], authority=ANON),
    "chmod": lambda s: s.chmod(path=Path("/pub/readme.md"), executable=True, authority=ANON),
    "mkedge": lambda s: s.mkedge(edges=[Edge(source=Path("/a"), target=Path("/b"), edge_type="r")], authority=ANON),
    "rmedge": lambda s: s.rmedge(edges=[Edge(source=Path("/a"), target=Path("/b"), edge_type="r")], authority=ANON),
    "grants": lambda s: s.grants(path=Path("/pub"), authority=ANON),
    "grant": lambda s: s.grant(path=Path("/pub"), principal="bob", level="read", authority=ANON),
}


class GrantsBackend(
    StorageBackend,
    SupportsPatternSearch,
    SupportsRankedSearch,
    SupportsMutation,
    SupportsModes,
    SupportsGrants,
    SupportsHolds,
    SupportsRungsAt,
    SupportsAdmits,
    SupportsClose,
    Protocol,
):
    """The verb surface the grants suite calls."""


async def _world(storage: GrantsBackend) -> None:
    """Seed the module docstring's world; every step must succeed."""
    entries = [Entry(path=Path(path), content=content) for path, content in FILES.items()]
    steps = [
        await storage.write(entries=entries, parents=True, authority=SYSTEM),
        await storage.write(entries=[Entry(path=Path("/hr/case.md"), content="case")], authority=ANN),
        await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM),
        await storage.add_member(group="group:eng", member="ann", authority=SYSTEM),
        await storage.grant(path=Path("/eng"), principal="group:eng", level="read_write", authority=SYSTEM),
        await storage.grant(path=Path("/pub"), principal="bob", level="read", authority=SYSTEM),
        await storage.grant(path=Path("/pub"), principal="ann", level="read", authority=SYSTEM),
        await storage.grant(path=Path("/pub/deep"), principal="carol", level="read_write", authority=SYSTEM),
    ]
    for step in steps:
        assert step.success is True, step.errors


def _paths(result: Rows[E]) -> set[str]:
    return {str(o.path) for o in result.rows}


def _kind(result: Outcome) -> ErrorKind | str | None:
    assert result.success is False, result
    return result.errors[0].kind


def _deleted(result: Rows[Change]) -> Path:
    """The path of the one row a delete reported, asserted deleted."""
    assert result.success is True, result.errors
    row = result.one()
    assert row.status == "deleted" and row.deleted_at is not None
    return row.path


def _in_view(path: Path) -> Path:
    """The trash view's address for the deleted row at *path*."""
    return Path(f"/.vfs/trash{path}")


class GrantsContract:
    """Row-level grants behaviour every grant-capable backend shares."""

    stores_nul_and_overwide_text: ClassVar[bool] = False
    """Whether this leg's engine stores NUL characters and strings wider than a ``VARCHAR(N)`` in a text column."""

    # ------------------------------------------------------------------
    # Reads — a hidden row is a missing row
    # ------------------------------------------------------------------

    @needs("write", "delete", "restore", "ls", "move", "read")
    async def test_each_caller_restores_its_own_deleted_file_at_a_shared_path(self, storage: GrantsBackend) -> None:
        own, trash = Path("/shared/f.txt"), Path("/.vfs/trash/shared/f.txt")
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.mkdir(path=Path("/shared"), authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/shared"), posture="add", authority=SYSTEM)).success is True
        for who, body in ((ANN, "ann"), (BOB, "bob")):
            assert (await storage.write(entries=[Entry(path=own, content=body)], authority=who)).success is True
            assert (await storage.delete(path=own, authority=who)).success is True
        listings = [await storage.ls(path=Path("/.vfs/trash"), authority=who) for who in (ANN, BOB)]
        assert [[str(o.path) for o in listing.rows] for listing in listings] == [[str(trash)]] * 2
        [listed] = listings[0].rows
        handed = await storage.restore(paths=[listed.path], authority=ANN)
        assert _kind(handed) == ErrorKind.permission_denied
        assert listed.vid is not None
        guarded = await storage.restore(path=own, if_vids={own: listed.vid}, authority=ANN)
        assert _kind(guarded) == ErrorKind.conflict and (guarded.errors[0].data or {}).get("vid") != listed.vid
        for target in (own, trash):
            assert _kind(await storage.restore(path=target, authority=DAVE)) == ErrorKind.permission_denied
        assert (await storage.restore(path=own, authority=ANN)).success is True
        assert (await storage.read(path=own, authority=ANN)).one().content == "ann"
        assert _kind(await storage.restore(path=own, authority=BOB)) == ErrorKind.exists
        aside = await storage.move(operations=[ResolvedPair(src=own, dest=Path("/shared/ann.txt"))], authority=SYSTEM)
        assert aside.success is True
        assert (await storage.restore(path=own, authority=BOB)).success is True
        assert (await storage.read(path=own, authority=BOB)).one().content == "bob"

    @needs("write", "delete", "read")
    async def test_a_create_at_a_deleted_name_is_judged_as_a_create(self, storage: GrantsBackend) -> None:
        # bob may add at /shared but may not restore ann's row: his write
        # makes a new file there, owned by him, and ann keeps no reach to it.
        own = Path("/shared/f.txt")
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.mkdir(path=Path("/shared"), authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/shared"), posture="add", authority=SYSTEM)).success is True
        assert (await storage.write(entries=[Entry(path=own, content="ann")], authority=ANN)).success is True
        assert (await storage.delete(path=own, authority=ANN)).success is True
        made = await storage.write(entries=[Entry(path=own, content="bob")], authority=BOB)
        assert made.success is True, made.errors
        assert made.one().status == "created"
        assert (await storage.set_posture(path=Path("/shared"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.read(path=own, authority=BOB)).one().content == "bob"
        assert _kind(await storage.read(path=own, authority=ANN)) == ErrorKind.not_found

    @needs("write", "delete", "read", "grant", "restore", "stat")
    async def test_the_hint_is_given_only_for_a_deleted_row_the_caller_may_see(self, storage: GrantsBackend) -> None:
        own = Path("/shared/f.txt")
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.mkdir(path=Path("/shared"), authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/shared"), posture="add", authority=SYSTEM)).success is True
        assert (await storage.write(entries=[Entry(path=own, content="ann")], authority=ANN)).success is True
        assert (await storage.delete(path=own, authority=ANN)).success is True
        assert (await storage.write(entries=[Entry(path=own, content="sys")], authority=SYSTEM)).success is True
        assert (await storage.delete(path=own, authority=SYSTEM)).success is True
        # Both see the folder; at none on the file ann reaches her own older row alone.
        assert (await storage.set_posture(path=own, posture="none", authority=SYSTEM)).success is True
        refusals = [await storage.read(path=own, authority=who) for who in (ANN, BOB)]
        assert [_kind(refused) for refused in refusals] == [ErrorKind.not_found] * 2
        hints = [(refused.errors[0].data or {}).get("vfs.trashed") is True for refused in refusals]
        assert hints == [True, False]
        # A restore under a directory ann may not see gives its hint by neither spelling, as a stat does.
        assert (await storage.grant(path=Path("/a/b"), principal="ann", level="read_write", authority=SYSTEM)).success
        mine = Path("/a/b/f.txt")
        assert (await storage.write(entries=[Entry(path=mine, content="a")], parents=True, authority=SYSTEM)).success
        assert (await storage.delete(path=mine, authority=ANN)).success is True
        assert (await storage.delete(path=Path("/a"), authority=SYSTEM)).success is True
        answers = [
            await storage.restore(path=Path("/.vfs/trash/a/b/f.txt"), authority=ANN),
            await storage.restore(path=mine, authority=ANN),
            await storage.stat(path=Path("/a"), authority=ANN),
        ]
        assert [_kind(answer) for answer in answers] == [ErrorKind.not_found] * 3
        hints = [{"vfs.trashed", "vfs.deleted_at"} & set(answer.errors[0].data or {}) for answer in answers]
        assert hints == [set()] * 3

    @needs("write", "delete", "restore", "read")
    async def test_a_restore_onto_a_live_row_the_caller_may_not_see_is_not_found(self, storage: GrantsBackend) -> None:
        own = Path("/h/f.txt")
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.mkdir(path=Path("/h"), authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/h"), posture="add", authority=SYSTEM)).success is True
        assert (await storage.write(entries=[Entry(path=own, content="ann")], authority=ANN)).success is True
        assert (await storage.delete(path=own, authority=ANN)).success is True
        assert (await storage.write(entries=[Entry(path=own, content="sys")], authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=own, posture="none", authority=SYSTEM)).success is True
        # The occupant is answered as a miss is, so the refusal tells ann nothing of a row she may not see.
        restored = await storage.restore(path=own, authority=ANN)
        read = await storage.read(path=own, authority=ANN)
        assert [_kind(restored), _kind(read)] == [ErrorKind.not_found] * 2
        assert (await storage.read(path=own, authority=SYSTEM)).one().content == "sys"

    @needs("write", "delete", "grant", "edit")
    async def test_a_change_at_a_deleted_path_is_judged_as_a_restore_of_its_row(self, storage: GrantsBackend) -> None:
        gone = Path("/p/f.txt")
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.write(entries=[Entry(path=gone, content="x")], parents=True, authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/p"), principal="ann", level="read", authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/p"), principal="bob", level="read_write", authority=SYSTEM)).success
        assert (await storage.delete(path=gone, authority=SYSTEM)).success is True
        # Ann may name the deleted row but not change it; bob may change it, and is told it is gone.
        edits = [await storage.edit(path=gone, edits=[EditOperation("x", "y")], authority=who) for who in (ANN, BOB)]
        assert [_kind(edit) for edit in edits] == [ErrorKind.permission_denied, ErrorKind.not_found]
        assert (edits[1].errors[0].data or {}).get("vfs.trashed") is True
        deletes = [await storage.delete(path=gone, authority=who) for who in (ANN, BOB)]
        assert [_kind(delete) for delete in deletes] == [ErrorKind.permission_denied, ErrorKind.not_found]

    @needs("grant", "read")
    async def test_a_group_grant_shows_its_subtree(self, storage: GrantsBackend) -> None:
        await _world(storage)
        result = await storage.read(path=Path("/eng/spec.md"), authority=ANN)
        assert result.success is True
        assert result.one().content == FILES["/eng/spec.md"]

    @needs("grant", "read")
    async def test_a_hidden_row_reads_exactly_as_a_missing_one(self, storage: GrantsBackend) -> None:
        await _world(storage)
        hidden = await storage.read(path=Path("/eng/spec.md"), authority=BOB)
        missing = await storage.read(path=Path("/eng/nope.md"), authority=BOB)
        nowhere = await storage.read(path=Path("/nope/spec.md"), authority=BOB)
        assert _kind(hidden) == _kind(missing) == _kind(nowhere) == ErrorKind.not_found
        assert hidden.errors[0].message.replace("spec.md", "X") == missing.errors[0].message.replace("nope.md", "X")

    @needs("grant", "stat")
    async def test_the_system_actor_sees_every_row(self, storage: GrantsBackend) -> None:
        await _world(storage)
        result = await storage.stat(path=Path("/hr/other.md"), authority=SYSTEM)
        assert result.success is True

    @asked_again_on(Leg.SECOND_DRIVER, "the statement binds the caller's roots as lists")
    @needs("grant", "ls")
    async def test_ls_lists_only_what_the_caller_may_see(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert _paths(await storage.ls(path=Path("/"), authority=BOB)) == {"/pub"}
        assert _paths(await storage.ls(path=Path("/"), authority=ANN)) == {"/eng", "/pub", "/hr"}
        assert _paths(await storage.ls(path=Path("/hr"), authority=ANN)) == {"/hr/case.md"}

    @needs("grant", "stat")
    async def test_a_road_directory_shows_as_a_bare_name(self, storage: GrantsBackend) -> None:
        # carol sees /pub/deep, so /pub is on her road: path and kind only.
        await _world(storage)
        result = await storage.stat(path=Path("/pub"), authority=CAROL)
        assert result.success is True
        row = result.one()
        assert row.kind == "directory"
        assert row.populated == frozenset({"path", "kind"})
        assert row.version is None and row.size_bytes is None
        assert _kind(await storage.read(path=Path("/pub"), authority=CAROL)) == ErrorKind.wrong_kind

    @needs("grant", "ls")
    async def test_a_road_directory_lists_only_its_visible_children(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert _paths(await storage.ls(path=Path("/pub"), authority=CAROL)) == {"/pub/deep"}

    @needs("grant", "stat")
    async def test_a_directory_with_nothing_visible_beneath_is_hidden(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert _kind(await storage.stat(path=Path("/eng"), authority=BOB)) == ErrorKind.not_found
        assert _kind(await storage.stat(path=Path("/eng/secret"), authority=CAROL)) == ErrorKind.not_found

    @needs("grant", "tree")
    async def test_tree_walks_only_the_visible_and_the_road(self, storage: GrantsBackend) -> None:
        await _world(storage)
        result = await storage.tree(path=Path("/"), authority=CAROL)
        assert result.success is True
        assert _paths(result) <= {"/", "/pub", "/pub/deep", "/pub/deep/x.md"}
        assert "/pub/deep/x.md" in _paths(result)

    @asked_again_on(Leg.SECOND_DRIVER, "the statement binds the caller's roots as lists")
    @needs("grant", "tree")
    async def test_tree_never_admits_a_sibling_that_sorts_inside_a_grant(self, storage: GrantsBackend) -> None:
        # "/pub-x" sorts between "/pub" and "/pub/", "/pub0" just past them:
        # a grant on /pub read as one byte range would leak either.
        await _world(storage)
        traps = ["/pub-x/a.md", "/pub0.md", "/pub/deep-x/b.md", "/pub/deep0.md"]
        written = await storage.write(entries=[Entry(path=Path(p), content="t") for p in traps], parents=True)
        assert written.success is True
        bob = _paths(await storage.tree(path=Path("/"), authority=BOB))
        assert {"/pub/deep-x/b.md", "/pub/deep0.md"} <= bob
        assert not bob & {"/pub-x", "/pub-x/a.md", "/pub0.md"}
        carol = _paths(await storage.tree(path=Path("/"), authority=CAROL))
        assert "/pub/deep/x.md" in carol
        assert not carol & {"/pub/deep-x", "/pub/deep-x/b.md", "/pub/deep0.md", "/pub/readme.md"}

    @asked_again_on(Leg.SECOND_DRIVER, "the statement binds the caller's roots as lists")
    @needs("grant", "tree")
    async def test_tree_cuts_a_posture_hole_and_keeps_its_siblings(self, storage: GrantsBackend) -> None:
        await _world(storage)
        traps = [Entry(path=Path(p), content="t") for p in ("/eng-x/a.md", "/eng0.md")]
        assert (await storage.write(entries=traps, parents=True)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="read", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/eng"), posture="none", authority=SYSTEM)).success is True
        dave = _paths(await storage.tree(path=Path("/"), authority=DAVE))
        assert {"/eng-x/a.md", "/eng0.md", "/pub/readme.md", "/hr/other.md"} <= dave
        assert not dave & {"/eng", "/eng/spec.md", "/eng/secret/plan.md"}

    @needs("grant", "tree")
    async def test_sibling_grants_whose_subtrees_touch_both_show(self, storage: GrantsBackend) -> None:
        # /v1's subtree ends exactly where /v10 begins in bytewise order, so
        # the two grants merge into one range: both show, nothing beside them.
        await _world(storage)
        rows = ["/v1/a.md", "/v10/b.md", "/v100/c.md", "/v1-x/d.md", "/v10-x/e.md"]
        written = await storage.write(entries=[Entry(path=Path(p), content="t") for p in rows], parents=True)
        assert written.success is True
        for prefix in ("/v1", "/v10"):
            granted = await storage.grant(path=Path(prefix), principal="dave", level="read", authority=SYSTEM)
            assert granted.success is True
        dave = _paths(await storage.tree(path=Path("/"), authority=DAVE))
        assert {"/v1", "/v1/a.md", "/v10", "/v10/b.md"} <= dave
        assert not dave & {"/v100", "/v100/c.md", "/v1-x", "/v1-x/d.md", "/v10-x", "/v10-x/e.md"}

    @asked_again_on(Leg.SECOND_DRIVER, "the statement binds the caller's roots as lists")
    @needs("grant", "tree")
    async def test_tree_shows_an_owned_row_only_where_every_member_sees(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert "/hr/case.md" in _paths(await storage.tree(path=Path("/"), authority=ANN))
        pair = _paths(await storage.tree(path=Path("/"), authority=PAIR))
        assert "/pub/readme.md" in pair
        assert not pair & {"/hr/case.md", "/eng/spec.md"}

    @needs("grant", "glob")
    async def test_glob_never_names_a_hidden_row(self, storage: GrantsBackend) -> None:
        await _world(storage)
        paths = _paths(await storage.glob(patterns=("/**/*.md",), authority=BOB))
        assert paths == {"/pub/readme.md", "/pub/deep/x.md"}

    @needs("grant", "grep")
    async def test_grep_never_matches_inside_a_hidden_row(self, storage: GrantsBackend) -> None:
        await _world(storage)
        result = await storage.grep(pattern="lantern", allow_scan=True, output_mode="files", authority=BOB)
        assert result.success is True
        assert _paths(result) == {"/pub/readme.md"}

    @needs("grant", "grep")
    async def test_grep_never_matches_inside_a_hidden_row_through_the_index(self, storage: GrantsBackend) -> None:
        # The same answer once the index serves the candidates, with and without the scan tier.
        await _world(storage)
        assert (await _rebuilder(storage).rebuild()).success is True
        for allow_scan in (True, False):
            result = await storage.grep(pattern="lantern", allow_scan=allow_scan, output_mode="files", authority=BOB)
            assert result.success is True, result.errors
            assert _paths(result) == {"/pub/readme.md"}, allow_scan

    # ------------------------------------------------------------------
    # The owner floor and the subject set
    # ------------------------------------------------------------------

    @needs("grant", "read")
    async def test_an_owner_reads_its_own_row_under_a_private_posture(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert (await storage.read(path=Path("/hr/case.md"), authority=ANN)).success is True
        assert _kind(await storage.read(path=Path("/hr/case.md"), authority=BOB)) == ErrorKind.not_found

    @needs("grant", "read")
    async def test_a_subject_set_holds_only_what_every_member_holds(self, storage: GrantsBackend) -> None:
        # ann reaches /eng through her group and /hr/case.md as its owner;
        # bob reaches neither, so the pair reaches neither. Both read /pub.
        await _world(storage)
        assert (await storage.read(path=Path("/pub/readme.md"), authority=PAIR)).success is True
        assert _kind(await storage.read(path=Path("/eng/spec.md"), authority=PAIR)) == ErrorKind.not_found
        assert _kind(await storage.read(path=Path("/hr/case.md"), authority=PAIR)) == ErrorKind.not_found

    # ------------------------------------------------------------------
    # Posture — what everyone holds
    # ------------------------------------------------------------------

    @needs("grant", "glob")
    async def test_a_case_insensitive_glob_never_names_a_hidden_row(self, storage: GrantsBackend) -> None:
        await _world(storage)
        hidden = await storage.write(
            entries=[Entry(path=Path("/Private/Note.md"), content="n")], parents=True, authority=SYSTEM
        )
        assert hidden.success is True
        denied = await storage.glob(patterns=("note.md",), case_mode="insensitive", authority=BOB)
        assert denied.success is True and not any("Private" in str(o.path) for o in denied.rows)
        assert (await storage.grant(path=Path("/Private"), principal="bob", level="read", authority=SYSTEM)).success
        granted = await storage.glob(patterns=("note.md",), case_mode="insensitive", authority=BOB)
        assert [str(o.path) for o in granted.rows] == ["/Private/Note.md"]

    @needs("grant", "glob")
    async def test_anonymous_is_judged_at_the_caseless_directory_of_a_folded_pattern(
        self, storage: GrantsBackend
    ) -> None:
        await _world(storage)
        assert (await storage.set_posture(path=Path("/pub"), posture="read", authority=SYSTEM)).success is True
        assert (await storage.glob(patterns=("/pub/**",), authority=ANON)).success is True
        folded = await storage.glob(patterns=("/pub/**",), case_mode="insensitive", authority=ANON)
        assert _kind(folded) == ErrorKind.unauthenticated

    @needs("grant", "glob")
    async def test_anonymous_folded_scope_reads_its_exact_root_and_not_another_case(
        self, storage: GrantsBackend
    ) -> None:
        await _world(storage)
        assert (await storage.set_posture(path=Path("/pub"), posture="read", authority=SYSTEM)).success is True
        upper = await storage.write(
            entries=[Entry(path=Path("/PUB/x.md"), content="x")], parents=True, authority=SYSTEM
        )
        assert upper.success is True
        scope = ScopeChannel(roots=(Path("/pub"),), arms=("**",))
        folded = await storage.glob(patterns=(), scope=scope, case_mode="insensitive", authority=ANON)
        paths = [str(o.path) for o in folded.rows]
        assert folded.success is True and paths
        assert all(path.startswith("/pub/") for path in paths), paths

    @needs("grant", "glob")
    async def test_anonymous_is_judged_at_the_caseless_directory_of_a_folded_scope_arm(
        self, storage: GrantsBackend
    ) -> None:
        await _world(storage)
        assert (await storage.set_posture(path=Path("/pub/deep"), posture="read", authority=SYSTEM)).success is True
        scope = ScopeChannel(roots=(Path("/pub"),), arms=("deep/**",))
        sensitive = await storage.glob(patterns=(), scope=scope, case_mode="sensitive", authority=ANON)
        assert sensitive.success is True
        folded = await storage.glob(patterns=(), scope=scope, case_mode="insensitive", authority=ANON)
        assert _kind(folded) == ErrorKind.unauthenticated

    @needs("grant", "read")
    async def test_anonymous_is_unauthenticated_on_a_private_mount(self, storage: GrantsBackend) -> None:
        await _world(storage)
        result = await storage.read(path=Path("/pub/readme.md"), authority=ANON)
        assert _kind(result) == ErrorKind.unauthenticated

    @needs("grant", "write", "mkedge", "search", "destroy", "move", "copy", "restore", "chmod")
    async def test_anonymous_is_unauthenticated_on_every_verb_of_a_private_mount(self, storage: GrantsBackend) -> None:
        """One world serves every verb, since a refused call changes nothing; the listing at the end shows it."""
        await _world(storage)
        before = await storage.glob(patterns=("/**",), authority=SYSTEM)
        for verb, call in ANONYMOUS_CALLS.items():
            assert _kind(await call(storage)) == ErrorKind.unauthenticated, verb
        after = await storage.glob(patterns=("/**",), authority=SYSTEM)
        assert before.success is True and after.rows == before.rows

    @needs("grant", "read", "write")
    async def test_a_shared_posture_lets_anyone_read_and_nobody_unnamed_write(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert (await storage.set_posture(path=Path("/"), posture="read", authority=SYSTEM)).success is True
        assert (await storage.read(path=Path("/hr/other.md"), authority=ANON)).success is True
        assert (await storage.read(path=Path("/hr/other.md"), authority=DAVE)).success is True
        write = await storage.write(entries=[Entry(path=Path("/hr/new.md"), content="x")], authority=ANON)
        assert _kind(write) == ErrorKind.unauthenticated
        named = await storage.write(entries=[Entry(path=Path("/hr/new.md"), content="x")], authority=DAVE)
        assert _kind(named) == ErrorKind.permission_denied

    @needs("grant", "read")
    async def test_a_deeper_posture_decides_beneath_it(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert (await storage.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/hr"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.read(path=Path("/eng/spec.md"), authority=DAVE)).success is True
        assert _kind(await storage.read(path=Path("/hr/other.md"), authority=DAVE)) == ErrorKind.not_found

    @needs("grant", "read")
    async def test_a_posture_change_is_seen_by_a_caller_already_resolved(self, storage: GrantsBackend) -> None:
        # dave's and anonymous's rights are cached by their first read; each
        # posture write must retire those caches. Anonymous is judged at the
        # path it addresses, by the posture rows there, so a deeper posture
        # that opens /eng serves it there as it serves dave.
        await _world(storage)
        assert (await storage.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM)).success is True
        assert (await storage.read(path=Path("/eng/spec.md"), authority=DAVE)).success is True
        assert (await storage.read(path=Path("/eng/spec.md"), authority=ANON)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert _kind(await storage.read(path=Path("/eng/spec.md"), authority=DAVE)) == ErrorKind.not_found
        assert _kind(await storage.read(path=Path("/eng/spec.md"), authority=ANON)) == ErrorKind.unauthenticated
        assert (await storage.set_posture(path=Path("/eng"), posture="read", authority=SYSTEM)).success is True
        assert (await storage.read(path=Path("/eng/spec.md"), authority=DAVE)).success is True
        assert (await storage.read(path=Path("/eng/spec.md"), authority=ANON)).success is True
        assert _kind(await storage.read(path=Path("/pub/readme.md"), authority=ANON)) == ErrorKind.unauthenticated

    # ------------------------------------------------------------------
    # The write gate
    # ------------------------------------------------------------------

    @needs("grant", "write", "read")
    async def test_a_granted_writer_creates_and_owns(self, storage: GrantsBackend) -> None:
        await _world(storage)
        # Out of the group, ann still reads what she made, and nothing else there.
        result = await storage.write(entries=[Entry(path=Path("/eng/new.md"), content="x")], authority=ANN)
        assert result.success is True
        assert (await storage.remove_member(group="group:eng", member="ann", authority=SYSTEM)).success is True
        assert (await storage.read(path=Path("/eng/new.md"), authority=ANN)).success is True
        assert _kind(await storage.read(path=Path("/eng/spec.md"), authority=ANN)) == ErrorKind.not_found

    @needs("grant", "edit")
    async def test_a_visible_read_only_row_refuses_an_edit(self, storage: GrantsBackend) -> None:
        await _world(storage)
        result = await storage.edit(
            path=Path("/pub/readme.md"), edits=[EditOperation("readme", "README")], authority=BOB
        )
        assert _kind(result) == ErrorKind.permission_denied

    @needs("grant", "edit")
    async def test_a_hidden_row_refuses_an_edit_as_missing(self, storage: GrantsBackend) -> None:
        await _world(storage)
        result = await storage.edit(path=Path("/eng/spec.md"), edits=[EditOperation("spec", "SPEC")], authority=BOB)
        assert _kind(result) == ErrorKind.not_found

    @needs("grant", "write")
    async def test_a_write_under_a_road_directory_is_denied_before_lookup(self, storage: GrantsBackend) -> None:
        # carol sees /pub only as a road, so a new name there is denied
        # whether or not a row already holds it.
        await _world(storage)
        fresh = await storage.write(entries=[Entry(path=Path("/pub/new.md"), content="x")], authority=CAROL)
        taken = await storage.write(entries=[Entry(path=Path("/pub/readme.md"), content="x")], authority=CAROL)
        assert _kind(fresh) == _kind(taken) == ErrorKind.permission_denied

    @needs("grant", "write", "mkdir")
    async def test_no_verb_acts_on_a_road_directory_itself(self, storage: GrantsBackend) -> None:
        # Even a no-op mkdir would answer with the directory's version.
        await _world(storage)
        mkdir = await storage.mkdir(path=Path("/pub"), exist_ok=True, authority=CAROL)
        write = await storage.write(entries=[Entry(path=Path("/pub"), content="x")], authority=CAROL)
        assert _kind(mkdir) == _kind(write) == ErrorKind.permission_denied

    @needs("grant", "delete", "mkdir", "edit")
    async def test_a_partial_caller_is_refused_per_verb(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert _kind(await storage.delete(path=Path("/eng/spec.md"), authority=BOB)) == ErrorKind.not_found
        assert _kind(await storage.mkdir(path=Path("/eng/x"), authority=BOB)) == ErrorKind.not_found
        missing = await storage.edit(path=Path("/eng/nope.md"), edits=[EditOperation("a", "b")], authority=ANN)
        assert _kind(missing) == ErrorKind.not_found

    @needs("grant", "mkedge", "rmedge")
    async def test_an_edge_needs_write_at_its_source_and_read_at_its_target(self, storage: GrantsBackend) -> None:
        await _world(storage)
        visible = Edge(source=Path("/eng/spec.md"), target=Path("/pub/readme.md"), edge_type="ref")
        hidden = Edge(source=Path("/eng/spec.md"), target=Path("/hr/other.md"), edge_type="ref")
        read_only = Edge(source=Path("/pub/readme.md"), target=Path("/eng/spec.md"), edge_type="ref")
        assert (await storage.mkedge(edges=[visible], authority=ANN)).success is True
        assert _kind(await storage.mkedge(edges=[hidden], authority=ANN)) == ErrorKind.not_found
        assert _kind(await storage.mkedge(edges=[read_only], authority=BOB)) == ErrorKind.permission_denied
        assert _kind(await storage.rmedge(edges=[read_only], authority=BOB)) == ErrorKind.permission_denied
        assert (await storage.rmedge(edges=[visible], authority=ANN)).success is True

    @needs("grant", "write")
    async def test_a_write_under_a_hidden_directory_is_not_found(self, storage: GrantsBackend) -> None:
        await _world(storage)
        result = await storage.write(entries=[Entry(path=Path("/eng/new.md"), content="x")], authority=BOB)
        assert _kind(result) == ErrorKind.not_found

    @needs("grant", "write", "stat")
    async def test_parents_never_mint_through_a_hidden_ancestor(self, storage: GrantsBackend) -> None:
        await _world(storage)
        result = await storage.write(
            entries=[Entry(path=Path("/eng/secret/deeper/n.md"), content="x")], parents=True, authority=CAROL
        )
        assert result.success is False
        assert _kind(await storage.stat(path=Path("/eng/secret/deeper"), authority=SYSTEM)) == ErrorKind.not_found

    @needs("grant", "write", "stat")
    async def test_a_mixed_batch_fails_whole_and_writes_nothing(self, storage: GrantsBackend) -> None:
        await _world(storage)
        entries = [Entry(path=Path(f"/eng/batch/{n}.md"), content="x") for n in range(50)]
        entries.append(Entry(path=Path("/pub/intruder.md"), content="x"))
        result = await storage.write(entries=entries, parents=True, authority=ANN)
        assert result.success is False
        assert _kind(await storage.stat(path=Path("/eng/batch/0.md"), authority=SYSTEM)) == ErrorKind.not_found

    @needs("grant", "delete", "stat")
    async def test_a_subtree_mutation_checks_every_row_beneath(self, storage: GrantsBackend) -> None:
        # Everyone may write /open, except the private /open/closed beneath
        # it: deleting /open would destroy a row dave cannot write.
        await _world(storage)
        planted = await storage.write(
            entries=[Entry(path=Path("/open/closed/k.md"), content="x")], parents=True, authority=SYSTEM
        )
        assert planted.success is True
        assert (await storage.set_posture(path=Path("/open"), posture="read_write", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/open/closed"), posture="none", authority=SYSTEM)).success
        result = await storage.delete(path=Path("/open"), authority=DAVE)
        assert result.success is False
        assert _kind(await storage.destroy(path=Path("/open"), authority=DAVE)) == ErrorKind.invalid
        assert (await storage.stat(path=Path("/open/closed/k.md"), authority=SYSTEM)).success is True

    @needs("grant", "delete", "stat")
    async def test_a_hole_with_no_rows_beneath_blocks_nothing(self, storage: GrantsBackend) -> None:
        # The subtree check reads rows, not prefixes: a private posture on
        # an empty path inside /open hides nothing, so the delete proceeds.
        await _world(storage)
        planted = await storage.write(
            entries=[Entry(path=Path("/open/k.md"), content="x")], parents=True, authority=SYSTEM
        )
        assert planted.success is True
        assert (await storage.set_posture(path=Path("/open"), posture="read_write", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/open/empty"), posture="none", authority=SYSTEM)).success
        assert (await storage.delete(path=Path("/open"), authority=DAVE)).success is True
        assert _kind(await storage.stat(path=Path("/open/k.md"), authority=SYSTEM)) == ErrorKind.not_found

    @needs("grant", "delete", "stat", "write")
    async def test_a_subtree_check_reads_past_its_first_page(self, storage: GrantsBackend) -> None:
        # Rows everyone holds pass without a read; the rows below the level
        # are paged, and the unwritable one sorts after a full page that
        # dave owns under a private /open/a.
        await _world(storage)
        assert (await storage.set_posture(path=Path("/"), posture="read", authority=SYSTEM)).success is True
        assert (await storage.write(entries=[Entry(path=Path("/open/k.md"), content="x")], parents=True)).success
        assert (await storage.set_posture(path=Path("/open"), posture="read_write", authority=SYSTEM)).success is True
        bulk = [Entry(path=Path(f"/open/a/{n:04}.md"), content="x") for n in range(1_001)]
        assert (await storage.write(entries=bulk, parents=True, authority=DAVE)).success is True
        assert (await storage.set_posture(path=Path("/open/a"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.write(entries=[Entry(path=Path("/open/z/k.md"), content="x")], parents=True)).success
        assert (await storage.set_posture(path=Path("/open/z"), posture="none", authority=SYSTEM)).success is True
        assert _kind(await storage.delete(path=Path("/open"), authority=DAVE)) == ErrorKind.permission_denied
        assert (await storage.stat(path=Path("/open/a/0000.md"), authority=SYSTEM)).success is True
        assert (await storage.delete(path=Path("/open/a"), authority=DAVE)).success is True

    @needs("grant", "move", "stat")
    async def test_a_move_needs_write_at_both_ends(self, storage: GrantsBackend) -> None:
        await _world(storage)
        result = await storage.move(
            operations=[ResolvedPair(Path("/eng/spec.md"), Path("/pub/spec.md"))], authority=ANN
        )
        assert _kind(result) == ErrorKind.permission_denied
        assert (await storage.stat(path=Path("/eng/spec.md"), authority=SYSTEM)).success is True

    @needs("grant", "move", "stat", "mkdir")
    async def test_a_move_of_a_visible_read_only_source_is_denied(self, storage: GrantsBackend) -> None:
        # bob may write the destination; the source he only reads stays put.
        await _world(storage)
        assert (await storage.mkdir(path=Path("/out"), authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/out"), principal="bob", level="read_write", authority=SYSTEM)).success
        moved = await storage.move(
            operations=[ResolvedPair(Path("/pub/readme.md"), Path("/out/readme.md"))], authority=BOB
        )
        assert _kind(moved) == ErrorKind.permission_denied
        assert (await storage.stat(path=Path("/pub/readme.md"), authority=SYSTEM)).success is True
        assert _kind(await storage.stat(path=Path("/out/readme.md"), authority=SYSTEM)) == ErrorKind.not_found

    @needs("grant", "copy", "stat")
    async def test_a_copy_needs_read_at_its_source_and_write_at_its_destination(self, storage: GrantsBackend) -> None:
        # bob reads /pub and may not write there; carol writes /pub/deep and cannot see /eng.
        await _world(storage)
        denied = await storage.copy(
            operations=[ResolvedPair(Path("/pub/readme.md"), Path("/pub/copy.md"))], authority=BOB
        )
        assert _kind(denied) == ErrorKind.permission_denied
        assert _kind(await storage.stat(path=Path("/pub/copy.md"), authority=SYSTEM)) == ErrorKind.not_found
        hidden = await storage.copy(
            operations=[ResolvedPair(Path("/eng/spec.md"), Path("/pub/deep/x2.md"))], authority=CAROL
        )
        assert _kind(hidden) == ErrorKind.not_found
        assert _kind(await storage.stat(path=Path("/pub/deep/x2.md"), authority=SYSTEM)) == ErrorKind.not_found

    @needs("grant", "delete", "restore", "read")
    async def test_an_owner_restores_its_own_trashed_row(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert (await storage.delete(path=Path("/hr/case.md"), authority=ANN)).success is True
        assert (await storage.restore(path=Path("/hr/case.md"), authority=ANN)).success is True
        assert (await storage.read(path=Path("/hr/case.md"), authority=ANN)).success is True

    @needs("grant", "delete", "restore")
    async def test_a_trashed_row_the_caller_cannot_see_does_not_restore(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert (await storage.delete(path=Path("/hr/other.md"), authority=SYSTEM)).success is True
        result = await storage.restore(path=Path("/hr/other.md"), authority=ANN)
        assert _kind(result) == ErrorKind.not_found

    @needs("grant", "delete", "restore")
    async def test_a_visible_trashed_row_the_caller_cannot_write_does_not_restore(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert (await storage.set_posture(path=Path("/"), posture="read", authority=SYSTEM)).success is True
        assert (await storage.delete(path=Path("/hr/other.md"), authority=SYSTEM)).success is True
        result = await storage.restore(path=Path("/hr/other.md"), authority=DAVE)
        assert _kind(result) == ErrorKind.permission_denied

    # The two ends below read_write: the rungs between them are refused by the same comparison.
    @pytest.mark.parametrize("posture", ["none", "contribute"])
    @needs("grant", "delete", "destroy")
    async def test_only_the_system_actor_destroys_below_read_write(
        self, storage: GrantsBackend, posture: GrantLevel
    ) -> None:
        trash = Path("/.vfs/trash/p/f.md")
        assert (await storage.write(entries=[Entry(path=Path("/p/g.md"), content="x")], parents=True)).success
        assert (await storage.write(entries=[Entry(path=Path("/p/f.md"), content="ann's")], authority=ANN)).success
        assert (await storage.delete(path=Path("/p/f.md"), authority=ANN)).success is True
        assert (await storage.set_posture(path=Path("/p"), posture=posture, authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/p"), principal="bob", level="read_write", authority=SYSTEM)).success
        for who in (ANN, BOB):
            assert _kind(await storage.destroy(path=trash, authority=who)) == ErrorKind.permission_denied
        assert (await storage.destroy(path=trash, authority=SYSTEM)).success is True
        assert (await storage.delete(path=Path("/p/g.md"), authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/p"), posture="read_write", authority=SYSTEM)).success is True
        assert (await storage.destroy(path=Path("/.vfs/trash/p/g.md"), authority=ANON)).success is True

    @needs("grant", "delete", "destroy", "stat")
    async def test_a_retention_pass_refused_at_the_head_destroys_nothing(self, storage: GrantsBackend) -> None:
        set_trash_days = getattr(storage, "set_trash_days", None)
        if set_trash_days is None:
            pytest.skip("backend declares no retention window")
        assert (await storage.write(entries=[Entry(path=Path("/c/f.md"), content="x")], parents=True)).success
        assert (await storage.delete(path=Path("/c/f.md"), authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/c"), posture="none", authority=SYSTEM)).success is True
        assert (await set_trash_days(0)).success is True
        refused = await storage.destroy(path=Path("/.vfs/trash"), authority=DAVE)
        assert [e.kind for e in refused.errors] == [ErrorKind.permission_denied]
        assert (await storage.stat(path=Path("/.vfs/trash/c/f.md"), authority=SYSTEM)).success is True

    @needs("grant", "delete", "destroy", "stat")
    async def test_a_destroy_of_a_deleted_row_the_caller_may_not_see_is_not_found(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert (await storage.delete(path=Path("/hr/other.md"), authority=SYSTEM)).success is True
        result = await storage.destroy(path=Path("/.vfs/trash/hr/other.md"), authority=DAVE)
        assert [e.kind for e in result.errors] == [ErrorKind.not_found]
        assert "vfs.trashed" not in (result.errors[0].data or {})
        assert (await storage.stat(path=Path("/.vfs/trash/hr/other.md"), authority=SYSTEM)).success is True

    # ------------------------------------------------------------------
    # The trash — a deleted row is judged at its own path
    # ------------------------------------------------------------------

    @needs("grant", "delete", "read", "tree", "glob", "grep", "destroy", "restore", "ls")
    async def test_a_deleted_row_stays_hidden_from_everyone_who_could_not_see_it(self, storage: GrantsBackend) -> None:
        # The open mount with one private home: ann deletes her diary, and
        # nobody who could not read it live can read, list, grep, destroy or
        # restore it — not through the trash view, not with a grant on /.vfs.
        await _world(storage)
        assert (await storage.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM)).success is True
        assert (await storage.mkdir(path=Path("/ann"), authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/ann"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/ann"), principal="ann", level="read_write", authority=SYSTEM)).success
        diary = Entry(path=Path("/ann/diary.md"), content="dear diary, the lantern")
        assert (await storage.write(entries=[diary], authority=ANN)).success is True
        deleted = _deleted(await storage.delete(path=Path("/ann/diary.md"), authority=ANN))
        viewed = _in_view(deleted)
        # A named caller sees an absent row; anonymous, judged at the deleted
        # path under its none posture, is refused at the edge — in the view too.
        for who, absent in ((DAVE, ErrorKind.not_found), (ANON, ErrorKind.unauthenticated)):
            assert _kind(await storage.read(path=viewed, authority=who)) == absent
            assert _kind(await storage.stat(path=viewed, authority=who)) == absent
            assert str(deleted) not in _paths(await storage.tree(path=Path("/.vfs/trash"), authority=who))
            assert str(deleted) not in _paths(await storage.ls(path=Path("/.vfs/trash"), authority=who))
            assert str(deleted) not in _paths(await storage.glob(patterns=("/.vfs/trash/**",), authority=who))
            found = await storage.grep(pattern="lantern", globs=("/.vfs/trash/**",), allow_scan=True, authority=who)
            assert found.success is True and _paths(found) == set()
            assert _kind(await storage.destroy(path=viewed, authority=who)) == absent
            assert _kind(await storage.restore(path=deleted, authority=who)) == absent
            refused = await storage.read(path=deleted, authority=who)
            assert _kind(refused) == absent and "vfs.trashed" not in (refused.errors[0].data or {})
        assert _kind(await storage.destroy(path=Path("/.vfs/trash"), authority=DAVE)) == ErrorKind.permission_denied
        assert (await storage.grant(path=Path("/.vfs"), principal="dave", level="read_write", authority=SYSTEM)).success
        assert _kind(await storage.read(path=viewed, authority=DAVE)) == ErrorKind.not_found
        assert _kind(await storage.destroy(path=Path("/.vfs/trash"), authority=DAVE)) == ErrorKind.permission_denied
        assert (await storage.stat(path=viewed, authority=SYSTEM)).success is True
        # Its owner sees it through the floor, at its trash path, with the hint.
        assert str(viewed) in _paths(await storage.ls(path=Path("/.vfs/trash"), authority=ANN))
        assert (await storage.read(path=viewed, authority=ANN)).one().content == diary.content
        hinted = await storage.read(path=deleted, authority=ANN)
        assert _kind(hinted) == ErrorKind.not_found and (hinted.errors[0].data or {}).get("vfs.trashed") is True
        # A posture change after the delete reaches the row where it sits.
        assert (await storage.set_posture(path=Path("/ann"), posture="read_write", authority=SYSTEM)).success is True
        assert (await storage.read(path=viewed, authority=DAVE)).success is True
        assert (await storage.set_posture(path=Path("/ann"), posture="none", authority=SYSTEM)).success is True
        assert _kind(await storage.read(path=viewed, authority=DAVE)) == ErrorKind.not_found
        assert (await storage.restore(path=Path("/ann/diary.md"), authority=ANN)).success is True
        assert (await storage.read(path=Path("/ann/diary.md"), authority=ANN)).one().content == diary.content

    @needs("grant", "delete", "restore", "read", "tree", "stat")
    async def test_a_grant_on_the_folder_reaches_a_deleted_row_its_holder_does_not_own(
        self, storage: GrantsBackend
    ) -> None:
        # ann holds /eng through her group, not as an owner: what she deletes
        # there she still sees in the trash view and may restore.
        await _world(storage)
        deleted = _deleted(await storage.delete(path=Path("/eng/spec.md"), authority=ANN))
        viewed = _in_view(deleted)
        assert _kind(await storage.read(path=viewed, authority=BOB)) == ErrorKind.not_found
        assert str(deleted) not in _paths(await storage.tree(path=Path("/"), authority=BOB))
        assert (await storage.stat(path=viewed, authority=ANN)).success is True
        assert str(viewed) in _paths(await storage.tree(path=Path("/.vfs/trash"), authority=ANN))
        assert (await storage.restore(path=Path("/eng/spec.md"), authority=ANN)).success is True
        assert (await storage.read(path=Path("/eng/spec.md"), authority=ANN)).one().content == FILES["/eng/spec.md"]

    @needs("grant", "delete", "restore", "read")
    async def test_restore_refusals_name_only_the_path_the_caller_sent(self, storage: GrantsBackend) -> None:
        # zed holds nothing. A deleted row, a hidden folder with nothing
        # deleted, a folder that never existed and a trash-view address
        # all answer as `read` answers the same path: one not_found naming
        # the first component he cannot see, never a hint that would
        # confirm the folder exists.
        await _world(storage)
        deleted = _deleted(await storage.delete(path=Path("/hr/other.md"), authority=SYSTEM))
        cases = {"/hr/other.md": "/hr", "/hr/nope.md": "/hr", "/nodir/x.md": "/nodir", str(_in_view(deleted)): None}
        for target, named in cases.items():
            refused = await storage.restore(path=Path(target), authority=ZED)
            assert _kind(refused) == ErrorKind.not_found, target
            assert refused.errors[0].message == "Not found", target
            assert "vfs.trashed" not in (refused.errors[0].data or {}), target
            if named is not None:
                assert str(refused.errors[0].path) == named
                read = await storage.read(path=Path(target), authority=ZED)
                assert (read.errors[0].message, read.errors[0].path) == ("Not found", refused.errors[0].path), target
        # Under an open root the hidden row is named exactly as an absent
        # sibling, and a visible folder's miss names the path sent.
        assert (await storage.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/hr"), posture="none", authority=SYSTEM)).success is True
        hidden = await storage.restore(path=deleted, authority=ZED)
        absent = await storage.restore(path=Path(f"{deleted}-nope"), authority=ZED)
        assert (hidden.errors[0].message, hidden.errors[0].path) == ("Not found", "/hr")
        assert (absent.errors[0].message, absent.errors[0].path) == ("Not found", "/hr")
        missed = await storage.restore(path=Path("/pub/nope.md"), authority=ZED)
        assert _kind(missed) == ErrorKind.not_found
        assert (missed.errors[0].message, missed.errors[0].path) == ("Not found", "/pub/nope.md")
        whole = await storage.restore(path=Path("/pub/nope.md"), authority=SYSTEM)
        assert _kind(whole) == ErrorKind.not_found and whole.errors[0].path == "/pub/nope.md"

    @needs("grant", "delete", "restore", "move", "stat")
    async def test_a_restore_never_names_a_deleted_parent_the_caller_cannot_see(self, storage: GrantsBackend) -> None:
        # ann owns /hr/case.md and sees it through the floor, but /hr is
        # private to her. Once /hr is deleted too, the ladder's "restore
        # the parent first" would name it; she is told not found at it.
        await _world(storage)
        assert (await storage.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/hr"), posture="none", authority=SYSTEM)).success is True
        deleted = _deleted(await storage.delete(path=Path("/hr/case.md"), authority=SYSTEM))
        assert (await storage.stat(path=_in_view(deleted), authority=ANN)).success is True
        parent = _deleted(await storage.delete(path=Path("/hr"), authority=SYSTEM))
        refused = await storage.restore(path=deleted, authority=ANN)
        assert _kind(refused) == ErrorKind.not_found
        assert (refused.errors[0].message, refused.errors[0].path) == ("Not found", "/hr")
        assert "vfs.trashed" not in (refused.errors[0].data or {})
        whole = await storage.restore(path=deleted, authority=SYSTEM)
        assert _kind(whole) == ErrorKind.not_found and str(whole.errors[0].path) == str(parent)
        assert (whole.errors[0].data or {}).get("vfs.trashed") is True
        assert (whole.errors[0].data or {}).get("vfs.target") == str(deleted)
        # Once she may see /hr, the ladder's own answer stands, hint included.
        assert (await storage.grant(path=Path("/hr"), principal="ann", level="read", authority=SYSTEM)).success is True
        seen = await storage.restore(path=deleted, authority=ANN)
        assert _kind(seen) == ErrorKind.not_found and seen.errors[0].data == whole.errors[0].data
        assert (await storage.revoke(path=Path("/hr"), principal="ann", authority=SYSTEM)).success is True
        # With the parent back and moved, her row stays where it was deleted: she owns it, so she restores
        # it there once a directory stands at its parent path again.
        assert (await storage.restore(path=parent, authority=SYSTEM)).success is True
        assert (await storage.move(operations=[ResolvedPair(Path("/hr"), Path("/people"))], authority=SYSTEM)).success
        assert (await storage.mkdir(path=Path("/hr"), authority=SYSTEM)).success is True
        restored = await storage.restore(path=deleted, authority=ANN)
        assert restored.success is True and str(restored.one().path) == str(deleted)
        assert (await storage.read(path=deleted, authority=ANN)).success is True

    @needs("grant", "delete", "restore", "mkdir", "write", "move", "stat")
    async def test_a_deleted_row_stays_behind_when_its_folder_moves(self, storage: GrantsBackend) -> None:
        # ann owns the folder but not the row. The folder moves under the
        # private /hr, and the deleted row stays at the path it was deleted at.
        await _world(storage)
        assert (await storage.mkdir(path=Path("/eng/box"), authority=ANN)).success is True
        assert (
            await storage.write(entries=[Entry(path=Path("/eng/box/doc.md"), content="d")], authority=SYSTEM)
        ).success
        deleted = _deleted(await storage.delete(path=Path("/eng/box/doc.md"), authority=SYSTEM))
        assert (await storage.stat(path=_in_view(deleted), authority=ANN)).success is True
        assert (
            await storage.move(operations=[ResolvedPair(Path("/eng/box"), Path("/hr/box"))], authority=SYSTEM)
        ).success
        refused = await storage.restore(path=Path("/hr/box/doc.md"), authority=ANN)
        assert _kind(refused) == ErrorKind.not_found
        assert (refused.errors[0].message, refused.errors[0].path) == ("Not found", "/hr/box/doc.md")
        assert (await storage.stat(path=Path("/.vfs/trash/hr/box/doc.md"), authority=SYSTEM)).success is False
        assert (await storage.stat(path=_in_view(deleted), authority=SYSTEM)).success is True
        assert (await storage.mkdir(path=Path("/eng/box"), authority=SYSTEM)).success is True
        assert (await storage.restore(path=deleted, authority=SYSTEM)).success is True

    # ------------------------------------------------------------------
    # The everyone level on the row
    # ------------------------------------------------------------------

    @needs("grant", "ls", "tree", "stat")
    async def test_the_road_reaches_a_row_everyone_may_see_under_a_hidden_directory(
        self, storage: GrantsBackend
    ) -> None:
        # /pub is private to dave, but /pub/deep is open to everyone: /pub
        # shows him its name only, on the road to the rows beneath it.
        await _world(storage)
        assert (
            await storage.set_posture(path=Path("/pub/deep"), posture="read_write", authority=SYSTEM)
        ).success is True
        assert _paths(await storage.ls(path=Path("/"), authority=DAVE)) == {"/pub"}
        road = (await storage.stat(path=Path("/pub"), authority=DAVE)).one()
        assert road.populated == frozenset({"path", "kind"})
        walked = _paths(await storage.tree(path=Path("/"), authority=DAVE))
        assert walked == {"/pub", "/pub/deep", "/pub/deep/x.md"}
        assert _kind(await storage.stat(path=Path("/pub/readme.md"), authority=DAVE)) == ErrorKind.not_found

    @asked_again_on(Leg.SECOND_DRIVER, "the driver's row count decides what the change answers")
    @needs("grant", "read")
    async def test_a_posture_held_mid_relabel_is_in_force_before_its_labels_catch_up(
        self, storage: GrantsBackend
    ) -> None:
        # A posture change to private on /eng is written and marked in
        # flight, its labels not yet rewritten. Dave, who read /eng only
        # through the open mount, must lose it at once — the in-flight
        # compile hides the subtree while its rows still carry the old
        # label — then a resume rewrites the labels and clears the mark.
        host = getattr(storage, "_host", None)
        if host is None:
            pytest.skip("backend keeps no in-flight marker")
        await _world(storage)
        assert (await storage.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM)).success is True
        assert (await storage.read(path=Path("/eng/spec.md"), authority=DAVE)).success is True
        await _hold_posture(host, "/eng", "none")
        # The label under /eng is still read_write; only the in-flight compile hides it.
        assert (await _labels(storage))["/eng/spec.md"] == LEVEL_RANK["read_write"]
        assert _kind(await storage.read(path=Path("/eng/spec.md"), authority=DAVE)) == ErrorKind.not_found
        assert (await storage.read(path=Path("/pub/readme.md"), authority=DAVE)).success is True
        await _drain_relabels(host)
        labels = await _labels(storage)
        assert labels["/eng/spec.md"] == LEVEL_RANK["none"] and labels["/pub/readme.md"] == LEVEL_RANK["read_write"]
        assert _kind(await storage.read(path=Path("/eng/spec.md"), authority=DAVE)) == ErrorKind.not_found
        async with host.session_factory() as session:
            pending = (await session.execute(select(host.tables.relabels.c.path_prefix))).all()
        assert pending == []

    @needs("grant", "write", "read", "tree")
    async def test_an_open_mount_serves_a_caller_with_no_grants_through_the_label(self, storage: GrantsBackend) -> None:
        # No row names dave; what he holds is what every row's everyone level says.
        await _world(storage)
        assert (await storage.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM)).success is True
        made = await storage.write(entries=[Entry(path=Path("/d/n.md"), content="x")], parents=True, authority=DAVE)
        assert made.success is True
        assert (await storage.read(path=Path("/d/n.md"), authority=DAVE)).success is True
        walked = _paths(await storage.tree(path=Path("/"), authority=DAVE))
        assert {"/eng/spec.md", "/hr/case.md", "/d/n.md"} <= walked
        assert (await storage.set_posture(path=Path("/hr"), posture="none", authority=SYSTEM)).success is True
        assert _kind(await storage.read(path=Path("/hr/other.md"), authority=DAVE)) == ErrorKind.not_found
        assert "/hr" not in _paths(await storage.tree(path=Path("/"), authority=DAVE))
        assert (await storage.read(path=Path("/hr/case.md"), authority=ANN)).success is True

    @asked_again_on(Leg.SECOND_DRIVER, "the driver's row count decides what the change answers")
    @needs("grant", "write", "mkdir", "copy", "move", "delete", "restore")
    async def test_every_row_carries_the_everyone_level_at_its_path(self, storage: GrantsBackend) -> None:
        # Every mint, transfer and posture change stamps the row with the
        # deepest covering posture's level; a trashed row keeps the one it had.
        await _world(storage)
        steps = [
            await storage.set_posture(path=Path("/"), posture="read", authority=SYSTEM),
            await storage.set_posture(path=Path("/eng"), posture="none", authority=SYSTEM),
            await storage.set_posture(path=Path("/pub"), posture="read_write", authority=SYSTEM),
            await storage.write(entries=[Entry(path=Path("/pub/n.md"), content="x")], authority=SYSTEM),
            await storage.mkdir(path=Path("/eng/x/y"), parents=True, authority=SYSTEM),
            await storage.copy(operations=[ResolvedPair(Path("/pub/deep"), Path("/eng/deep2"))], authority=SYSTEM),
            await storage.move(operations=[ResolvedPair(Path("/pub/readme.md"), Path("/hr/readme.md"))]),
            await storage.delete(path=Path("/pub/deep"), authority=SYSTEM),
        ]
        for step in steps:
            assert step.success is True, step.errors
        opened = steps[2]
        assert isinstance(opened, Grants) and opened.relabel is not None
        assert opened.relabel.rows >= 3
        labels = await _labels(storage)
        none, read, read_write = LEVEL_RANK["none"], LEVEL_RANK["read"], LEVEL_RANK["read_write"]
        assert labels["/"] == read and labels["/hr/readme.md"] == read and labels["/hr/other.md"] == read
        assert labels["/pub"] == read_write and labels["/pub/n.md"] == read_write
        assert labels["/eng"] == none and labels["/eng/x/y"] == none and labels["/eng/deep2/x.md"] == none
        assert labels["/pub/deep/x.md"] == read_write  # deleted where it sits, with the label it had
        assert (await storage.restore(path=Path("/pub/deep"), authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/pub"), posture="none", authority=SYSTEM)).success is True
        labels = await _labels(storage)
        assert labels["/pub/deep/x.md"] == none and labels["/pub/n.md"] == none and labels["/hr/readme.md"] == read

    # ------------------------------------------------------------------
    # The grant verbs
    # ------------------------------------------------------------------

    @needs("grant", "read")
    async def test_a_widened_grant_is_seen_on_the_next_call(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert _kind(await storage.read(path=Path("/eng/spec.md"), authority=BOB)) == ErrorKind.not_found
        granted = await storage.grant(path=Path("/eng/spec.md"), principal="bob", level="read", authority=ANN)
        assert granted.success is True
        assert (await storage.read(path=Path("/eng/spec.md"), authority=BOB)).success is True
        revoked = await storage.revoke(path=Path("/eng/spec.md"), principal="bob", authority=ANN)
        assert revoked.success is True
        assert _kind(await storage.read(path=Path("/eng/spec.md"), authority=BOB)) == ErrorKind.not_found

    @needs("grant")
    async def test_nobody_grants_more_than_it_holds(self, storage: GrantsBackend) -> None:
        await _world(storage)
        seen = await storage.grant(path=Path("/pub"), principal="dave", level="read", authority=BOB)
        hidden = await storage.grant(path=Path("/eng"), principal="dave", level="read", authority=BOB)
        assert _kind(seen) == ErrorKind.permission_denied
        assert _kind(hidden) == ErrorKind.not_found

    @needs("grant")
    async def test_a_reserved_principal_cannot_be_granted(self, storage: GrantsBackend) -> None:
        await _world(storage)
        for principal in ("*", "system", "anon", " ", "x" * 256):
            result = await storage.grant(path=Path("/eng"), principal=principal, level="read", authority=SYSTEM)
            assert _kind(result) == ErrorKind.invalid, principal

    @needs("grant", "revoke", "add_member", "remove_member")
    async def test_an_unlawful_name_is_not_grantable(self, storage: GrantsBackend) -> None:
        """Every unlawful name is refused by grant, revoke, add_member and remove_member with zero row writes."""
        await _world(storage)
        before = await _table_snapshot(storage)
        unlawful = (
            "a\x00b",
            "a\ud800b",
            "eve\n/w\tmallory",
            "a\tb",
            "\u200b",
            "ali\u200bce",
            "alice ",
            " alice",
            "ali\u00a0ce",
            "a\u202eb",
            "x" * (MAX_PRINCIPAL_ID_LENGTH + 1),
        )
        for bad in unlawful:
            bad_group = f" {GROUP_NAME_PREFIX}eng" if bad.startswith(" ") else f"{GROUP_NAME_PREFIX}{bad}"
            calls = (
                await storage.grant(path=Path("/eng"), principal=bad, level="read", authority=SYSTEM),
                await storage.revoke(path=Path("/eng"), principal=bad, authority=SYSTEM),
                await storage.add_member(group="group:eng", member=bad, authority=SYSTEM),
                await storage.remove_member(group="group:eng", member=bad, authority=SYSTEM),
                await storage.add_member(group=bad_group, member="ann", authority=SYSTEM),
                await storage.remove_member(group=bad_group, member="ann", authority=SYSTEM),
            )
            for idx, result in enumerate(calls):
                assert _kind(result) == ErrorKind.invalid, (bad, result)
                message = result.errors[0].message
                if "\n" in bad:
                    assert "\n" not in message
                if len(bad) > MAX_PRINCIPAL_ID_LENGTH:
                    assert "xxxx" not in message
                    if idx < 4:
                        assert "character string" in message
        assert await _table_snapshot(storage) == before

    @asked_again_on(Leg.SECOND_DRIVER, "the driver binds the name and reads it back")
    @needs("grant", "grants", "add_member", "read", "write")
    async def test_the_widest_lawful_name_is_stored_and_read_back(self, storage: GrantsBackend) -> None:
        """A 255-char four-byte principal, a 255-char group, and a 1,024-byte path store and read back equal."""
        wide_name = "\U0001f600" * MAX_PRINCIPAL_ID_LENGTH
        wide_group = "group:" + "\U0001f600" * (MAX_PRINCIPAL_ID_LENGTH - len("group:"))
        wide_path = Path("/" + "/".join(("a" * 255, "b" * 255, "c" * 255, "d" * 255)))
        assert len(str(wide_path).encode("utf-8")) == 1024
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        granted = await storage.grant(path=wide_path, principal=wide_name, level="read", authority=SYSTEM)
        assert granted.success is True, granted.errors
        listed = await storage.grants(path=wide_path, authority=SYSTEM)
        assert listed.success is True, listed.errors
        assert any(r.principal_id == wide_name and r.path_prefix == str(wide_path) for r in _granted(listed))
        added = await storage.add_member(group=wide_group, member=wide_name, authority=SYSTEM)
        assert added.success is True, added.errors
        assert added.members and added.members[0].group_id == wide_group and added.members[0].principal_id == wide_name
        group_dir = Path("/wide")
        file_path = Path("/wide/doc.txt")
        wrote = await storage.write(entries=[Entry(path=file_path, content="ok")], parents=True, authority=SYSTEM)
        assert wrote.success
        assert (await storage.grant(path=group_dir, principal=wide_group, level="read", authority=SYSTEM)).success
        read_back = await storage.read(path=file_path, authority=Authority.of(Principal(wide_name)))
        assert read_back.success is True and read_back.one().content == "ok"
        host = getattr(storage, "_host", None)
        if host is not None:
            async with host.session_factory() as session:
                stored = (
                    await session.execute(
                        select(host.tables.memberships.c.group_id, host.tables.memberships.c.principal_id).where(
                            host.tables.memberships.c.group_id == wide_group
                        )
                    )
                ).all()
            assert stored == [(wide_group, wide_name)]

    @asked_again_on(Leg.SECOND_DRIVER, "the driver binds the names and reads them back")
    @needs("grant", "write")
    async def test_the_authority_page_query_finds_stored_unlawful_names(self, storage: GrantsBackend) -> None:
        """The SQL audit queries published on authority.md find every legacy unlawful name across all six tables."""
        assert isinstance(storage, DatabaseStorage)
        host = storage._host
        await _world(storage)
        page = FsPath(__file__).resolve().parents[2] / "documentation" / "reference" / "python-api" / "authority.md"
        by_engine = {
            tag: block.body
            for block in fences(page.read_text(encoding="utf-8"))
            if block.language == "sql" and (tag := engine_tag(block)) is not None
        }
        assert set(by_engine) == {"SQLite", "Postgres"}
        query = by_engine["Postgres" if host.profile.creates_schema else "SQLite"]
        tables = host.tables
        now = datetime.now(UTC)
        wide_ok = "\U0001f600" * MAX_PRINCIPAL_ID_LENGTH
        assert (
            await storage.write(
                entries=[
                    Entry(path=Path("/ok-audit.txt"), content="ok", owner_id=wide_ok),
                    Entry(path=Path("/bad-audit.txt"), content="bad"),
                ],
                authority=SYSTEM,
            )
        ).success
        granted_ok = await storage.grant(
            path=Path("/ok-audit.txt"), principal="alice smith", level="read_write", authority=SYSTEM
        )
        assert granted_ok.success
        assert (
            await storage.write(
                entries=[Entry(path=Path("/ok-audit.txt"), content="ok2")],
                authority=Authority.of(Principal("alice smith")),
            )
        ).success
        expected: set[tuple[str, str, str]] = {
            ("vfs_entries", "owner_id", "alice "),
            ("vfs_versions", "actor", "a\nb"),
            ("vfs_versions", "source_identity", "ali\u200bce"),
            ("vfs_version_subjects", "principal_id", "a\tb"),
            ("vfs_grants", "principal_id", " alice"),
            ("vfs_grants", "principal_id", "ali\u00a0ce"),
            ("vfs_grants", "principal_id", "a\u202eb"),
            ("vfs_grants", "principal_id", "a\U000e0001b"),
            ("vfs_grants", "principal_id", "a\U000e0100b"),
            ("vfs_grants", "principal_id", "a\U000e0fffb"),
            ("vfs_grants", "principal_id", ""),
            ("vfs_grants", "granted_by", "\u200b"),
            ("vfs_memberships", "principal_id", "a\u2028b"),
            ("vfs_memberships", "group_id", "group:a\rb"),
            ("vfs_memberships", "granted_by", "a\x1bb"),
            ("vfs_principal_revisions", "principal_id", "a\u3000b"),
        }
        async with host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            e_bad = (
                await session.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/bad-audit.txt"))
            ).scalar_one()
            await session.execute(
                update(tables.entry).where(tables.entry.c.entry_id == e_bad).values(owner_id="alice ")
            )
            await session.execute(
                update(tables.versions)
                .where(tables.versions.c.entry_id == e_bad)
                .values(actor="a\nb", source_identity="ali\u200bce")
            )
            await session.execute(
                insert(tables.version_subjects).values(entry_id=e_bad, version_number=1, principal_id="a\tb")
            )
            grant_rows = [
                {
                    "principal_id": "alice smith",
                    "path_prefix": "/audit-ok",
                    "level": "read",
                    "granted_by": wide_ok,
                    "granted_at": now,
                    "revision": 100,
                },
                {
                    "principal_id": " alice",
                    "path_prefix": "/audit-1",
                    "level": "read",
                    "granted_by": "\u200b",
                    "granted_at": now,
                    "revision": 101,
                },
                {
                    "principal_id": "ali\u00a0ce",
                    "path_prefix": "/audit-2",
                    "level": "read",
                    "granted_by": "system",
                    "granted_at": now,
                    "revision": 102,
                },
                {
                    "principal_id": "a\u202eb",
                    "path_prefix": "/audit-3",
                    "level": "read",
                    "granted_by": "system",
                    "granted_at": now,
                    "revision": 103,
                },
                {
                    "principal_id": "a\U000e0001b",
                    "path_prefix": "/audit-4",
                    "level": "read",
                    "granted_by": "system",
                    "granted_at": now,
                    "revision": 104,
                },
                {
                    "principal_id": "a\U000e0100b",
                    "path_prefix": "/audit-4b",
                    "level": "read",
                    "granted_by": "system",
                    "granted_at": now,
                    "revision": 104,
                },
                {
                    "principal_id": "a\U000e0fffb",
                    "path_prefix": "/audit-4c",
                    "level": "read",
                    "granted_by": "system",
                    "granted_at": now,
                    "revision": 104,
                },
                {
                    "principal_id": "",
                    "path_prefix": "/audit-5",
                    "level": "read",
                    "granted_by": "system",
                    "granted_at": now,
                    "revision": 105,
                },
            ]
            if type(self).stores_nul_and_overwide_text:
                for idx, val in enumerate(("a\x00b", "a\x00", "\x00a", "x" * 256), start=6):
                    grant_rows.append(
                        {
                            "principal_id": val,
                            "path_prefix": f"/audit-{idx}",
                            "level": "read",
                            "granted_by": "system",
                            "granted_at": now,
                            "revision": 100 + idx,
                        }
                    )
                    expected.add(("vfs_grants", "principal_id", val))
            await session.execute(insert(tables.grants), grant_rows)
            await session.execute(
                insert(tables.memberships),
                [
                    {
                        "principal_id": "alice smith",
                        "group_id": "group:audit-ok",
                        "granted_by": "system",
                        "granted_at": now,
                    },
                    {
                        "principal_id": "a\u2028b",
                        "group_id": "group:a\rb",
                        "granted_by": "a\x1bb",
                        "granted_at": now,
                    },
                ],
            )
            await session.execute(
                insert(tables.principal_revisions),
                [{"principal_id": "a\u3000b", "revision": 101}],
            )
            if host.profile.creates_schema and tables.entry.schema is not None:
                await session.execute(text(f'SET LOCAL search_path TO "{tables.entry.schema}"'))
            found = {(row[0], row[1], row[2]) for row in (await session.execute(text(query))).all()}
        assert found == expected

    @needs("grant", "grants")
    async def test_grants_lists_the_rows_that_decide_a_path(self, storage: GrantsBackend) -> None:
        await _world(storage)
        full = await storage.grants(path=Path("/eng/spec.md"), authority=ANN)
        assert full.success is True
        rows = {(row.principal_id, row.path_prefix, row.level) for row in _granted(full)}
        assert rows == {("*", "/", "none"), ("group:eng", "/eng", "read_write")}
        assert {row.granted_by for row in _granted(full)} == {"system"}
        partial = await storage.grants(path=Path("/pub"), authority=BOB)
        assert {row.principal_id for row in _granted(partial)} == {"*", "bob"}

    @needs("grant", "revoke", "grants", "set_posture")
    async def test_every_grant_verb_is_gated_like_grant(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert _kind(await storage.revoke(path=Path("/eng"), principal="ann", authority=BOB)) == ErrorKind.not_found
        assert _kind(await storage.grants(path=Path("/eng"), authority=BOB)) == ErrorKind.not_found
        denied = await storage.set_posture(path=Path("/pub"), posture="read_write", authority=BOB)
        assert _kind(denied) == ErrorKind.permission_denied
        # ``none`` narrows only a posture row; storage refuses it on a principal's.
        level = await storage.grant(path=Path("/eng"), principal="bob", level="none", authority=SYSTEM)
        assert _kind(level) == ErrorKind.invalid

    @needs("grant", "set_posture")
    async def test_holds_says_whether_a_caller_holds_a_level_at_a_path(self, storage: GrantsBackend) -> None:
        await _world(storage)
        # carol holds read_write on /pub/deep, and a path with no row beneath it is judged by the same grant.
        for path in ("/pub/deep", "/pub/deep/not-there-yet"):
            assert (await storage.holds(path=Path(path), level="read_write", authority=CAROL)).success is True
        assert (await storage.holds(path=Path("/anywhere"), level="read_write", authority=SYSTEM)).success is True
        # bob reads /pub. He holds read there, is denied read_write, and cannot be told that /eng exists.
        assert (await storage.holds(path=Path("/pub"), level="read", authority=BOB)).success is True
        denied = await storage.holds(path=Path("/pub"), level="read_write", authority=BOB)
        assert _kind(denied) == ErrorKind.permission_denied
        assert denied.errors[0].path == Path("/pub")
        assert _kind(await storage.holds(path=Path("/eng"), level="read_write", authority=BOB)) == ErrorKind.not_found
        unnamed = await storage.holds(path=Path("/pub"), level="read", authority=ANON)
        assert _kind(unnamed) == ErrorKind.unauthenticated
        # Asking is a read: the grant rows are as the world left them.
        listed = await storage.grants(path=Path("/pub/deep"), authority=SYSTEM)
        assert {row.principal_id for row in _granted(listed)} == {"*", "ann", "bob", "carol"}

    @needs("grant", "set_posture")
    async def test_holds_at_none_succeeds_for_every_caller(self, storage: GrantsBackend) -> None:
        """Asking ``holds`` for ``none`` succeeds on a ready storage for every caller and path.

        Guards: routing ``level="none"`` through ``Resolution.at`` (raises ``KeyError``) or gating
        anonymous or sealed callers beneath a ``none`` posture or sealed ``/tmp``.
        """
        await _world(storage)
        assert (await storage.set_posture(path=Path("/sealed"), posture="none", authority=SYSTEM)).success is True
        probes = [
            Path("/pub/readme.md"),
            Path("/absent/nowhere.md"),
            Path("/sealed/secret.md"),
            Path("/eng/spec.md"),
        ]
        callers: tuple[Authority | None, ...] = (SYSTEM, None, BOB, ANN, ANON, PAIR)
        for caller in callers:
            for path in probes:
                result = await storage.holds(path=path, level="none", authority=caller)
                assert type(result) is Outcome
                assert result.success is True, (caller, path, result.errors)
                assert result.ops == (HOLDS,)
                assert result.errors == []

        if isinstance(storage, SupportsSessionFolders):
            storage.keep_session_folders()
            in_session = ANN.in_session("/tmp/ann/s1")
            sealed_paths = [
                Path("/tmp"),
                Path("/tmp/ann/s1"),
                Path("/tmp/ann/s1/work.txt"),
                Path("/tmp/bob/s2/other.txt"),
            ]
            for caller in (*callers, in_session):
                for path in sealed_paths:
                    result = await storage.holds(path=path, level="none", authority=caller)
                    assert type(result) is Outcome
                    assert result.success is True, (caller, path, result.errors)
                    assert result.ops == (HOLDS,)
                    assert result.errors == []

    @needs("grant", "set_posture")
    async def test_rungs_at_maps_each_distinct_path_to_its_highest_rung(self, storage: GrantsBackend) -> None:
        steps = [
            await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM),
            await storage.set_posture(path=Path("/.vfs/bin"), posture="list", authority=SYSTEM),
            await storage.add_member(group="group:ops", member="ann", authority=SYSTEM),
            await storage.grant(path=Path("/.vfs/bin/read-tool"), principal="ann", level="read", authority=SYSTEM),
            await storage.grant(path=Path("/.vfs/bin/add-tool"), principal="group:ops", level="add", authority=SYSTEM),
            await storage.grant(
                path=Path("/.vfs/bin/contrib-tool"), principal="ann", level="contribute", authority=SYSTEM
            ),
            await storage.grant(
                path=Path("/.vfs/bin/admin-tool"), principal="group:ops", level="read_write", authority=SYSTEM
            ),
        ]
        for step in steps:
            assert step.success is True, step.errors

        p_none = Path("/.vfs/mcp/srv/tools/secret")
        p_list = Path("/.vfs/bin/list-tool")
        p_read = Path("/.vfs/bin/read-tool")
        p_add = Path("/.vfs/bin/add-tool")
        p_contrib = Path("/.vfs/bin/contrib-tool")
        p_rw = Path("/.vfs/bin/admin-tool")
        # Out of order with repeats: first-input order must be preserved and every distinct path present once.
        asked = [p_contrib, p_none, p_rw, p_list, p_contrib, p_read, p_add, p_none, p_rw]
        expected = [
            (p_contrib, "contribute"),
            (p_none, "none"),
            (p_rw, "read_write"),
            (p_list, "list"),
            (p_read, "read"),
            (p_add, "add"),
        ]
        result = await storage.rungs_at(paths=asked, authority=ANN)
        assert type(result) is Rungs and result.success is True, result.errors
        assert result.ops == (RUNGS_AT,) and result.errors == [] and result.rungs is not None
        assert list(result.rungs.items()) == expected

        # Empty paths answers an empty mapping and no error.
        empty = await storage.rungs_at(paths=[], authority=ANN)
        assert empty.success is True and empty.ops == (RUNGS_AT,) and empty.rungs == {} and empty.errors == []

        # System and default trusted call (no authority) answer read_write for every distinct path in order.
        expected_sys = [(path, "read_write") for path, _ in expected]
        for who in (SYSTEM, None):
            answered = await storage.rungs_at(paths=asked, authority=who)
            assert answered.success is True and answered.rungs is not None
            assert list(answered.rungs.items()) == expected_sys

    @needs("grant", "set_posture")
    async def test_rungs_at_agrees_with_holds_at_every_rung(self, storage: GrantsBackend) -> None:
        await _world(storage)
        steps = [
            await storage.set_posture(path=Path("/.vfs/bin"), posture="list", authority=SYSTEM),
            await storage.set_posture(path=Path("/open"), posture="read", authority=SYSTEM),
            await storage.grant(path=Path("/.vfs/bin/add"), principal="ann", level="add", authority=SYSTEM),
            await storage.grant(path=Path("/.vfs/bin/contrib"), principal="bob", level="contribute", authority=SYSTEM),
            await storage.grant(path=Path("/.vfs/bin/shared"), principal="ann", level="contribute", authority=SYSTEM),
            await storage.grant(path=Path("/.vfs/bin/shared"), principal="bob", level="read", authority=SYSTEM),
            await storage.grant(
                path=Path("/.vfs/bin/eng"), principal="group:eng", level="read_write", authority=SYSTEM
            ),
            await storage.grant(path=Path("/tmp"), principal="ann", level="read_write", authority=SYSTEM),
            await storage.set_posture(path=Path("/tmp"), posture="read", authority=SYSTEM),
        ]
        for step in steps:
            assert step.success is True, step.errors

        probes = [
            Path("/"),
            Path("/eng/spec.md"),
            Path("/pub/readme.md"),
            Path("/pub/deep/x.md"),
            Path("/hr/case.md"),
            Path("/open/item"),
            Path("/.vfs/bin/plain"),
            Path("/.vfs/bin/add"),
            Path("/.vfs/bin/contrib"),
            Path("/.vfs/bin/shared"),
            Path("/.vfs/bin/eng"),
            Path("/.vfs/mcp/x/tools/t"),
        ]
        # Four callers: named (BOB), group member (ANN in group:eng), anonymous (ANON), two-subject (PAIR).
        for caller in (BOB, ANN, ANON, PAIR):
            answered = await storage.rungs_at(paths=probes, authority=caller)
            assert answered.success is True and answered.rungs is not None
            for path in probes:
                rung = answered.rungs[path]
                for level in RUNGS:
                    held = await storage.holds(path=path, level=level, authority=caller)
                    assert held.success is (LEVEL_RANK[rung] >= LEVEL_RANK[level]), (caller, path, level, rung)

        # On a root that keeps session folders: fifth caller (named through a session) plus sealed /tmp checks.
        if isinstance(storage, SupportsSessionFolders):
            storage.keep_session_folders()
            in_session = ANN.in_session("/tmp/ann/s1")
            session_probes = [
                *probes,
                Path("/tmp"),
                Path("/tmp/ann/s1"),
                Path("/tmp/ann/s1/work.txt"),
                Path("/tmp/bob/s2/other.txt"),
            ]
            for caller in (BOB, ANN, ANON, PAIR, in_session, SYSTEM):
                answered = await storage.rungs_at(paths=session_probes, authority=caller)
                assert answered.success is True and answered.rungs is not None
                for path in session_probes:
                    rung = answered.rungs[path]
                    for level in RUNGS:
                        held = await storage.holds(path=path, level=level, authority=caller)
                        assert held.success is (LEVEL_RANK[rung] >= LEVEL_RANK[level]), (caller, path, level, rung)
            session_rungs = (await storage.rungs_at(paths=session_probes, authority=in_session)).rungs
            assert session_rungs is not None
            assert session_rungs[Path("/tmp")] == "none"
            assert session_rungs[Path("/tmp/ann/s1")] == "read"
            assert session_rungs[Path("/tmp/ann/s1/work.txt")] == "read_write"
            assert session_rungs[Path("/tmp/bob/s2/other.txt")] == "none"
            anon_sealed = (await storage.rungs_at(paths=session_probes, authority=ANON)).rungs
            assert anon_sealed is not None and anon_sealed[Path("/tmp")] == "none"

    @needs("grant", "set_posture", "write")
    async def test_rungs_at_reads_no_row_and_no_stale_label(self, storage: GrantsBackend) -> None:
        host = getattr(storage, "_host", None)
        if host is None:
            pytest.skip("backend exposes no host for stale-label setup")
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/stale"), posture="read_write", authority=SYSTEM)).success is True
        # Write a stored file owned by ANN while posture is read_write, so stored everyone_level is read_write.
        owned = Path("/stale/owned.md")
        absent = Path("/stale/absent.md")
        assert (await storage.write(entries=[Entry(path=owned, content="mine")], parents=True, authority=ANN)).success
        # Narrow /stale to list without draining relabels so the stored row still carries stale read_write.
        await _hold_posture(host, "/stale", "list")
        res = await storage.rungs_at(paths=[owned, absent], authority=ANN)
        assert res.success is True and res.rungs == {owned: "list", absent: "list"}

        # Give one subject of PAIR (ANN) a deeper grant; PAIR's rung must not rise above the meet.
        assert (await storage.grant(path=Path("/stale"), principal="ann", level="read_write", authority=SYSTEM)).success
        ann_res = await storage.rungs_at(paths=[owned, absent], authority=ANN)
        assert ann_res.success is True and ann_res.rungs == {owned: "read_write", absent: "read_write"}
        pair_res = await storage.rungs_at(paths=[owned, absent], authority=PAIR)
        assert pair_res.success is True and pair_res.rungs == {owned: "list", absent: "list"}

    @asked_again_on(Leg.SECOND_DRIVER, "each slice of keys is bound as a list")
    @pytest.mark.slow
    @needs("grant", "set_posture")
    async def test_rungs_at_reads_each_slice_of_keys_once(
        self, storage: GrantsBackend, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        host = getattr(storage, "_host", None)
        if host is None:
            pytest.skip("backend issues no SQL")
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/.vfs/bin"), posture="list", authority=SYSTEM)).success is True
        assert (
            await storage.grant(path=Path("/.vfs/bin/t0000"), principal="ann", level="contribute", authority=SYSTEM)
        ).success is True
        # Warm ANN's cached resolution before counting.
        assert (await storage.holds(path=Path("/.vfs/bin/t0000"), level="list", authority=ANN)).success is True

        captured: list[tuple[str, list[Any]]] = []

        def listen(_conn: Any, _cursor: Any, statement: str, parameters: Any, *_rest: Any) -> None:
            if is_statistics_statement(statement):
                return
            if isinstance(parameters, dict):
                values = list(parameters.values())
            elif isinstance(parameters, (list, tuple)):
                values = list(parameters)
            else:
                values = []
            captured.append((statement, values))

        def split_selects(events: list[tuple[str, list[Any]]]) -> tuple[list[tuple[str, list[Any]]], list[str]]:
            posture: list[tuple[str, list[Any]]] = []
            other: list[str] = []
            for sql, params in events:
                low = " ".join(sql.lower().split())
                if not low.startswith("select"):
                    continue
                if "vfs_grants" in low and "path_prefix" in low.partition(" where ")[2]:
                    posture.append((sql, params))
                else:
                    other.append(sql)
            return posture, other

        eng = host.engine.sync_engine
        event.listen(eng, "before_cursor_execute", listen)
        try:
            # Baseline: non-posture reads of one warm holds for ANN.
            captured.clear()
            assert (await storage.holds(path=Path("/.vfs/bin/t0000"), level="list", authority=ANN)).success is True
            holds_posture, holds_other = split_selects(captured)
            assert len(holds_posture) == 1

            # 10,000 distinct names beneath /.vfs/bin plus repeats -> 10,003 distinct posture keys bound once each.
            distinct = [Path(f"/.vfs/bin/t{n:04d}") for n in range(10_000)]
            with_repeats = [*distinct, *distinct[:50]]
            captured.clear()
            answered = await storage.rungs_at(paths=with_repeats, authority=ANN)
            assert answered.success is True and answered.rungs is not None and len(answered.rungs) == 10_000
            assert answered.rungs[distinct[0]] == "contribute" and answered.rungs[distinct[1]] == "list"
            rungs_posture, rungs_other = split_selects(captured)
            expected_keys = {"/", "/.vfs", "/.vfs/bin", *(str(p) for p in distinct)}
            bound_keys = [val for _sql, params in rungs_posture for val in params if val != EVERYONE_NAME]
            assert len(bound_keys) == len(expected_keys) == 10_003
            assert set(bound_keys) == expected_keys
            assert len(rungs_posture) == math.ceil(len(expected_keys) / host.membership_budget)
            assert len(rungs_other) == len(holds_other)

            # Narrow the budget to B = 10 and probe K = B - 1 (9), B (10), B + 1 (11) -> 1, 1, 2 posture reads.
            budget = 10
            monkeypatch.setattr(type(host), "membership_budget", property(lambda _self: budget))
            for count_names, expected_reads in ((6, 1), (7, 1), (8, 2)):
                slice_paths = [Path(f"/.vfs/bin/s{n}") for n in range(count_names)]
                captured.clear()
                sliced = await storage.rungs_at(paths=slice_paths, authority=ANN)
                assert sliced.success is True and sliced.rungs is not None and len(sliced.rungs) == count_names
                slice_posture, slice_other = split_selects(captured)
                assert len(slice_posture) == expected_reads
                assert len(slice_other) == len(holds_other)
                slice_bound = [val for _sql, params in slice_posture for val in params if val != EVERYONE_NAME]
                assert len(slice_bound) == 3 + count_names and len(set(slice_bound)) == 3 + count_names

            # System and empty calls issue no rights reads at all.
            captured.clear()
            assert (await storage.rungs_at(paths=distinct[:10], authority=SYSTEM)).success is True
            assert (await storage.rungs_at(paths=[], authority=ANN)).success is True
            assert captured == []
        finally:
            event.remove(eng, "before_cursor_execute", listen)

    @needs("grant", "revoke")
    async def test_revoking_a_missing_grant_is_a_warning(self, storage: GrantsBackend) -> None:
        await _world(storage)
        result = await storage.revoke(path=Path("/eng"), principal="dave", authority=SYSTEM)
        assert result.success is True
        assert [error.severity for error in result.errors] == [Severity.warning]

    @needs("grant", "set_posture", "read", "grants")
    async def test_a_grant_over_a_posture_hole_is_refused(self, storage: GrantsBackend) -> None:
        # dave reaches /open only through its open posture; a row there
        # would also reach the private /open/closed, which he cannot write.
        await _holed_world(storage)
        at_open = await storage.grant(path=Path("/open"), principal="dave", level="read", authority=DAVE)
        assert _kind(at_open) == ErrorKind.permission_denied
        assert at_open.errors[0].path == Path("/open")
        assert (await storage.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM)).success is True
        at_root = await storage.grant(path=Path("/"), principal="dave", level="read", authority=DAVE)
        assert _kind(at_root) == ErrorKind.permission_denied
        assert at_root.errors[0].path == Path("/")
        for path in ("/", "/open"):
            listed = await storage.grants(path=Path(path), authority=SYSTEM)
            assert "dave" not in {row.principal_id for row in _granted(listed)}
        assert _kind(await storage.read(path=Path("/open/closed/k.md"), authority=DAVE)) == ErrorKind.not_found

    @needs("grant", "revoke", "set_posture", "read", "grants")
    async def test_a_revoke_over_a_posture_hole_is_refused(self, storage: GrantsBackend) -> None:
        await _holed_world(storage)
        granted = await storage.grant(path=Path("/open"), principal="bob", level="read_write", authority=SYSTEM)
        assert granted.success is True
        revoked = await storage.revoke(path=Path("/open"), principal="bob", authority=DAVE)
        assert _kind(revoked) == ErrorKind.permission_denied
        listed = await storage.grants(path=Path("/open"), authority=SYSTEM)
        bobs = [row for row in _granted(listed) if row.principal_id == "bob" and row.path_prefix == "/open"]
        assert [row.granted_by for row in bobs] == ["system"]
        assert (await storage.read(path=Path("/open/closed/k.md"), authority=BOB)).success is True

    @needs("grant", "set_posture", "delete", "stat")
    async def test_an_empty_posture_hole_refuses_a_grant_above_it(self, storage: GrantsBackend) -> None:
        # A grant row also admits rows written later, so a hole with no row
        # in it refuses the grant; a delete, which acts on rows, proceeds.
        await _world(storage)
        planted = await storage.write(entries=[Entry(path=Path("/open/k.md"), content="x")], parents=True)
        assert planted.success is True
        assert (await storage.set_posture(path=Path("/open"), posture="read_write", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/open/empty"), posture="none", authority=SYSTEM)).success
        refused = await storage.grant(path=Path("/open"), principal="dave", level="read", authority=DAVE)
        assert _kind(refused) == ErrorKind.permission_denied
        assert (await storage.delete(path=Path("/open"), authority=DAVE)).success is True

    @needs("grant", "set_posture")
    async def test_a_sibling_hole_does_not_refuse_a_grant(self, storage: GrantsBackend) -> None:
        # /open-x and /open.d sort between /open and /open/, /opener above
        # /open0: none of them lies beneath /open, so none refuses.
        await _world(storage)
        assert (await storage.set_posture(path=Path("/open"), posture="read_write", authority=SYSTEM)).success is True
        for sibling in ("/open-x", "/open.d", "/opener"):
            assert (await storage.set_posture(path=Path(sibling), posture="none", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/open"), principal="eve", level="read", authority=DAVE)).success

    @needs("grant", "set_posture")
    async def test_a_posture_at_the_rung_beneath_does_not_refuse(self, storage: GrantsBackend) -> None:
        await _world(storage)
        for path in ("/open", "/open/pub"):
            assert (await storage.set_posture(path=Path(path), posture="read_write", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/open"), principal="eve", level="read", authority=DAVE)).success

    @needs("grant", "set_posture")
    async def test_a_caller_covering_the_hole_may_grant_above_it(self, storage: GrantsBackend) -> None:
        await _holed_world(storage)
        assert (await storage.grant(path=Path("/open"), principal="eve", level="read", authority=SYSTEM)).success
        covering = await storage.grant(
            path=Path("/open/closed"), principal="dave", level="read_write", authority=SYSTEM
        )
        assert covering.success is True
        assert (await storage.grant(path=Path("/open"), principal="eve", level="read", authority=DAVE)).success

    @needs("grant", "set_posture", "read")
    async def test_anonymous_cannot_grant_over_a_posture_hole(self, storage: GrantsBackend) -> None:
        await _holed_world(storage)
        assert (await storage.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM)).success is True
        refused = await storage.grant(path=Path("/open"), principal="eve", level="read", authority=ANON)
        assert _kind(refused) == ErrorKind.permission_denied
        eve = Authority.of(Principal("eve"))
        assert _kind(await storage.read(path=Path("/open/closed/k.md"), authority=eve)) == ErrorKind.not_found

    @needs("grant", "revoke", "set_posture")
    async def test_the_closed_tmp_of_a_root_that_keeps_folders_refuses_no_grant_at_the_root(
        self, storage: GrantsBackend
    ) -> None:
        # No grant reaches /tmp there, so one at the root opens nothing in it; elsewhere /tmp is a directory as any.
        if not isinstance(storage, SupportsSessionFolders):
            pytest.skip("backend keeps no session folders")
        root = Path("/")
        steps = [
            await storage.set_posture(path=root, posture="none", authority=SYSTEM),
            await storage.set_posture(path=Path("/tmp"), posture="none", authority=SYSTEM),
            await storage.grant(path=root, principal="dave", level="read_write", authority=SYSTEM),
        ]
        assert all(step.success for step in steps), [step.errors for step in steps]
        storage.keep_session_folders()
        assert (await storage.grant(path=root, principal="eve", level="read", authority=DAVE)).success
        eve = Authority.of(Principal("eve"))
        answered = await storage.rungs_at(paths=[Path("/tmp"), Path("/tmp/dave/s1")], authority=eve)
        assert answered.rungs is not None and set(answered.rungs.values()) == {"none"}
        assert (await storage.revoke(path=root, principal="eve", authority=DAVE)).success
        assert (await storage.revoke(path=root, principal="dave", authority=SYSTEM)).success
        for path, posture in ((root, "read_write"), (Path("/shut"), "none")):
            assert (await storage.set_posture(path=path, posture=posture, authority=SYSTEM)).success
        refused = await storage.grant(path=root, principal="eve", level="read", authority=DAVE)
        assert _kind(refused) == ErrorKind.permission_denied

    @needs("grant", "set_posture")
    async def test_the_hole_read_pages_past_its_first_page(
        self, storage: GrantsBackend, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(rights, "_POSTURE_PAGE", 2)
        await _world(storage)
        assert (await storage.set_posture(path=Path("/open"), posture="read_write", authority=SYSTEM)).success is True
        for hole in ("/open/a", "/open/b", "/open/c"):
            assert (await storage.set_posture(path=Path(hole), posture="none", authority=SYSTEM)).success is True
        for hole in ("/open/a", "/open/b"):
            granted = await storage.grant(path=Path(hole), principal="dave", level="read_write", authority=SYSTEM)
            assert granted.success is True
        with _grants_selects(storage) as before:
            refused = await storage.grant(path=Path("/open"), principal="eve", level="read", authority=DAVE)
        assert _kind(refused) == ErrorKind.permission_denied
        third = await storage.grant(path=Path("/open/c"), principal="dave", level="read_write", authority=SYSTEM)
        assert third.success is True
        with _grants_selects(storage) as after:
            allowed = await storage.grant(path=Path("/open"), principal="eve", level="read", authority=DAVE)
        assert allowed.success is True
        assert _hole_reads(before) == 2
        assert _hole_reads(after) == 2

    @needs("grant", "set_posture", "read")
    async def test_posture_keeps_its_point_gate(self, storage: GrantsBackend) -> None:
        await _holed_world(storage)
        assert (await storage.set_posture(path=Path("/open"), posture="read", authority=DAVE)).success is True
        assert _kind(await storage.read(path=Path("/open/closed/k.md"), authority=DAVE)) == ErrorKind.not_found

    @needs("grant", "set_posture")
    async def test_the_hole_read_costs_one_statement_and_none_for_covered_callers(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert (await storage.set_posture(path=Path("/open"), posture="read_write", authority=SYSTEM)).success is True
        with _grants_selects(storage) as system_reads:
            granted = await storage.grant(path=Path("/open"), principal="eve", level="read", authority=SYSTEM)
        assert granted.success is True
        with _grants_selects(storage) as dave_reads:
            granted = await storage.grant(path=Path("/open"), principal="eve", level="read", authority=DAVE)
        assert granted.success is True
        assert len(system_reads) == 2
        assert len(dave_reads) == 4
        assert _hole_reads(system_reads) == 0
        assert _hole_reads(dave_reads) == 1

    # ------------------------------------------------------------------
    # Groups
    # ------------------------------------------------------------------

    @needs("add_member")
    async def test_only_the_system_actor_changes_membership(self, storage: GrantsBackend) -> None:
        await _world(storage)
        result = await storage.add_member(group="group:eng", member="bob", authority=ANN)
        assert _kind(result) == ErrorKind.permission_denied

    @needs("add_member", "remove_member", "read")
    async def test_a_membership_change_is_seen_by_a_caller_already_resolved(self, storage: GrantsBackend) -> None:
        # bob's rights are cached by the first read; each membership write must retire that cache.
        await _world(storage)
        assert _kind(await storage.read(path=Path("/eng/spec.md"), authority=BOB)) == ErrorKind.not_found
        assert (await storage.add_member(group="group:eng", member="bob", authority=SYSTEM)).success is True
        assert (await storage.read(path=Path("/eng/spec.md"), authority=BOB)).success is True
        assert (await storage.remove_member(group="group:eng", member="bob", authority=SYSTEM)).success is True
        assert _kind(await storage.read(path=Path("/eng/spec.md"), authority=BOB)) == ErrorKind.not_found

    @needs("grant", "add_member", "remove_member", "read")
    async def test_an_admin_write_retires_only_the_compiles_it_reaches(
        self, storage: GrantsBackend, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # ann, bob and carol cached by one read each; then, per admin write,
        # who recompiles on the next read: a user grant its grantee, a group
        # grant its members, a membership write its member alone (ann, a
        # fellow member, keeps serving), a settled posture change nobody.
        await _world(storage)
        compiled = _recompiles(monkeypatch)
        callers = (ANN, BOB, CAROL)

        async def recompiled() -> list[tuple[str, ...]]:
            seen = len(compiled)
            for who in callers:
                await storage.read(path=Path("/pub/readme.md"), authority=who)
            return compiled[seen:]

        assert await recompiled() == [("ann",), ("bob",), ("carol",)]
        assert await recompiled() == []
        assert (await storage.grant(path=Path("/pub"), principal="carol", level="read", authority=SYSTEM)).success
        assert await recompiled() == [("carol",)]
        assert (await storage.grant(path=Path("/pub"), principal="group:eng", level="read", authority=SYSTEM)).success
        assert await recompiled() == [("ann",)]
        assert (await storage.add_member(group="group:eng", member="bob", authority=SYSTEM)).success is True
        assert await recompiled() == [("bob",)]
        assert (await storage.set_posture(path=Path("/pub"), posture="read", authority=SYSTEM)).success is True
        assert await recompiled() == []
        assert (await storage.revoke(path=Path("/pub"), principal="carol", authority=SYSTEM)).success is True
        assert await recompiled() == [("carol",)]
        assert (await storage.remove_member(group="group:eng", member="bob", authority=SYSTEM)).success is True
        assert await recompiled() == [("bob",)]

    @needs("add_member", "read")
    async def test_nested_groups_reach_their_grants(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert (await storage.add_member(group="group:all", member="bob", authority=SYSTEM)).success
        assert (await storage.add_member(group="group:eng", member="group:all", authority=SYSTEM)).success
        assert (await storage.read(path=Path("/eng/spec.md"), authority=BOB)).success is True
        assert (await storage.remove_member(group="group:eng", member="group:all", authority=SYSTEM)).success
        assert _kind(await storage.read(path=Path("/eng/spec.md"), authority=BOB)) == ErrorKind.not_found

    @needs("add_member")
    async def test_a_membership_cycle_is_refused(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert (await storage.add_member(group="group:b", member="group:a", authority=SYSTEM)).success
        result = await storage.add_member(group="group:a", member="group:b", authority=SYSTEM)
        assert result.success is False

    @needs("add_member")
    async def test_nesting_past_the_depth_cap_is_refused(self, storage: GrantsBackend) -> None:
        await _world(storage)
        chain = [f"group:g{n}" for n in range(MAX_GROUP_DEPTH + 2)]
        outcomes = [
            await storage.add_member(group=outer, member=inner, authority=SYSTEM) for inner, outer in pairwise(chain)
        ]
        assert outcomes[0].success is True
        assert outcomes[-1].success is False
        assert _kind(outcomes[-1]) == ErrorKind.authority_budget

    @asked_again_on(Leg.SECOND_DRIVER, "the driver's row count decides what the change answers")
    @needs("remove_member")
    async def test_removing_a_membership(self, storage: GrantsBackend) -> None:
        await _world(storage)
        refused = await storage.remove_member(group="group:eng", member="ann", authority=ANN)
        assert _kind(refused) == ErrorKind.permission_denied
        missing = await storage.remove_member(group="group:eng", member="bob", authority=SYSTEM)
        assert missing.success is True
        assert [error.severity for error in missing.errors] == [Severity.warning]

    @needs("add_member")
    async def test_a_reserved_principal_cannot_be_a_member(self, storage: GrantsBackend) -> None:
        await _world(storage)
        result = await storage.add_member(group="group:eng", member="*", authority=SYSTEM)
        assert _kind(result) == ErrorKind.invalid

    @needs("add_member")
    async def test_a_group_id_must_carry_its_prefix(self, storage: GrantsBackend) -> None:
        await _world(storage)
        result = await storage.add_member(group="eng", member="bob", authority=SYSTEM)
        assert _kind(result) == ErrorKind.invalid

    # ------------------------------------------------------------------
    # The ladder — list, add and contribute
    # ------------------------------------------------------------------

    @needs("grant", "read", "ls", "tree", "glob", "grep")
    async def test_a_list_grant_names_rows_bare_and_refuses_their_bodies(self, storage: GrantsBackend) -> None:
        # dave holds list on /eng: every row there is named with path and
        # kind only, a read of one is refused rather than absent, and the
        # search verbs never see its body.
        await _world(storage)
        assert (await storage.grant(path=Path("/eng"), principal="dave", level="list", authority=SYSTEM)).success
        bare = frozenset({"path", "kind"})
        listed = {str(o.path): o.populated for o in (await storage.ls(path=Path("/eng"), authority=DAVE)).rows}
        assert listed == {"/eng/spec.md": bare, "/eng/secret": bare}
        tree = {str(o.path): o.populated for o in (await storage.tree(path=Path("/"), authority=DAVE)).rows}
        assert set(tree) == {"/eng", "/eng/spec.md", "/eng/secret", "/eng/secret/plan.md"}
        assert set(tree.values()) == {bare}
        globbed = await storage.glob(patterns=("/eng/**",), kind="file", authority=DAVE)
        assert _paths(globbed) == {"/eng/spec.md", "/eng/secret/plan.md"}
        assert _kind(await storage.read(path=Path("/eng/spec.md"), authority=DAVE)) == ErrorKind.permission_denied
        assert _kind(await storage.stat(path=Path("/pub/readme.md"), authority=DAVE)) == ErrorKind.not_found
        found = await storage.grep(pattern="lantern", allow_scan=True, authority=DAVE)
        assert found.success is True and _paths(found) == set()
        assert _kind(await storage.grants(path=Path("/eng"), authority=DAVE)) == ErrorKind.not_found

    @needs("grant", "write", "edit", "delete", "restore", "mkdir")
    async def test_add_creates_and_alters_its_own_rows_only(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert (await storage.grant(path=Path("/pub"), principal="dave", level="add", authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/pub/dave.md"), content="x")], authority=DAVE)).success
        assert (await storage.mkdir(path=Path("/pub/drafts"), authority=DAVE)).success is True
        assert (await storage.write(entries=[Entry(path=Path("/pub/dave.md"), content="y")], authority=DAVE)).success
        assert (await storage.delete(path=Path("/pub/dave.md"), authority=DAVE)).success is True
        assert (await storage.restore(path=Path("/pub/dave.md"), authority=DAVE)).success is True
        taken = await storage.write(entries=[Entry(path=Path("/pub/readme.md"), content="y")], authority=DAVE)
        assert _kind(taken) == ErrorKind.permission_denied
        edited = await storage.edit(path=Path("/pub/readme.md"), edits=[EditOperation("hello", "x")], authority=DAVE)
        assert _kind(edited) == ErrorKind.permission_denied
        assert _kind(await storage.delete(path=Path("/pub/readme.md"), authority=DAVE)) == ErrorKind.permission_denied
        # An occupied name is judged at the create rung: dave holds it, so the no-op mkdir answers.
        assert (await storage.mkdir(path=Path("/pub"), exist_ok=True, authority=DAVE)).success is True
        # A creation is judged by coverage alone, never by what occupies the name.
        assert (
            _kind(await storage.mkdir(path=Path("/eng"), exist_ok=True, authority=DAVE)) == ErrorKind.permission_denied
        )

    @needs("grant", "write", "edit", "delete", "restore", "move")
    async def test_contribute_edits_anyones_row_and_trashes_only_its_own(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert (await storage.grant(path=Path("/pub"), principal="dave", level="contribute", authority=SYSTEM)).success
        assert (
            await storage.write(entries=[Entry(path=Path("/pub/readme.md"), content="ours")], authority=DAVE)
        ).success
        edited = await storage.edit(
            path=Path("/pub/readme.md"), edits=[EditOperation("ours", "theirs")], authority=DAVE
        )
        assert edited.success is True
        # The row keeps its owner through the overwrite: trash, move and restore stay out of reach.
        assert _kind(await storage.delete(path=Path("/pub/readme.md"), authority=DAVE)) == ErrorKind.permission_denied
        moved = [ResolvedPair(Path("/pub/readme.md"), Path("/pub/moved.md"))]
        assert _kind(await storage.move(operations=moved, authority=DAVE)) == ErrorKind.permission_denied
        assert (await storage.delete(path=Path("/pub/readme.md"), authority=SYSTEM)).success is True
        assert _kind(await storage.restore(path=Path("/pub/readme.md"), authority=DAVE)) == ErrorKind.permission_denied
        # The name is free: a write there is a create, which contribute holds.
        made = await storage.write(entries=[Entry(path=Path("/pub/readme.md"), content="z")], authority=DAVE)
        assert [row.status for row in made.rows] == ["created"]
        assert (await storage.write(entries=[Entry(path=Path("/pub/dave.md"), content="x")], authority=DAVE)).success
        assert (await storage.delete(path=Path("/pub/dave.md"), authority=DAVE)).success is True

    @needs("grant", "copy", "mkedge", "rmedge")
    async def test_a_list_source_is_never_copied_and_a_list_target_takes_an_edge(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert (await storage.grant(path=Path("/eng"), principal="bob", level="list", authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/pub"), principal="bob", level="contribute", authority=SYSTEM)).success
        copied = [ResolvedPair(Path("/eng/spec.md"), Path("/pub/spec.md"))]
        assert _kind(await storage.copy(operations=copied, authority=BOB)) == ErrorKind.permission_denied
        edge = Edge(source=Path("/pub/readme.md"), target=Path("/eng/spec.md"), edge_type="cites")
        assert (await storage.mkedge(edges=[edge], authority=BOB)).success is True
        hidden = Edge(source=Path("/pub/readme.md"), target=Path("/hr/other.md"), edge_type="cites")
        assert _kind(await storage.mkedge(edges=[hidden], authority=BOB)) == ErrorKind.not_found
        assert (await storage.mkedge(edges=[hidden], authority=SYSTEM)).success is True
        # rmedge on a hidden target answers the absent target's own per-row record and commits the rest.
        absent = Edge(source=Path("/pub/readme.md"), target=Path("/hr/nope.md"), edge_type="cites")
        for_hidden = await storage.rmedge(edges=[edge, hidden], authority=BOB)
        assert (await storage.mkedge(edges=[edge], authority=BOB)).success is True
        for_absent = await storage.rmedge(edges=[edge, absent], authority=BOB)
        for result in (for_hidden, for_absent):
            assert result.success is True and [o.status for o in result.rows] == ["deleted"]
            assert [e.kind for e in result.errors] == [ErrorKind.not_found]
            assert result.errors[0].severity is Severity.warning and str(result.errors[0].path) == "/pub/readme.md"
        assert (await storage.rmedge(edges=[hidden], authority=SYSTEM)).rows[0].status == "deleted"

    @needs("grant", "write", "read", "ls", "glob")
    async def test_anonymous_is_judged_at_the_path_it_addresses(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert (await storage.set_posture(path=Path("/pub"), posture="read_write", authority=SYSTEM)).success is True
        assert (await storage.write(entries=[Entry(path=Path("/pub/anon.md"), content="x")], authority=ANON)).success
        assert (await storage.read(path=Path("/pub/anon.md"), authority=ANON)).success is True
        assert _paths(await storage.ls(path=Path("/pub"), authority=ANON)) >= {"/pub/readme.md", "/pub/anon.md"}
        assert _paths(await storage.glob(patterns=("/pub/**",), authority=ANON)) >= {"/pub/anon.md"}
        refused = await storage.write(entries=[Entry(path=Path("/anon.md"), content="x")], authority=ANON)
        assert _kind(refused) == ErrorKind.unauthenticated and str(refused.errors[0].path) == "/anon.md"
        assert _kind(await storage.ls(path=Path("/"), authority=ANON)) == ErrorKind.unauthenticated
        assert _kind(await storage.glob(patterns=("/**",), authority=ANON)) == ErrorKind.unauthenticated
        # Under read_write the posture, not ownership, lets anonymous trash what it made.
        assert (await storage.delete(path=Path("/pub/anon.md"), authority=ANON)).success is True
        assert (await storage.set_posture(path=Path("/pub"), posture="contribute", authority=SYSTEM)).success is True
        assert (await storage.write(entries=[Entry(path=Path("/pub/anon2.md"), content="x")], authority=ANON)).success
        # Anonymous owns nothing: under contribute its own creation is beyond its reach to trash.
        assert _kind(await storage.delete(path=Path("/pub/anon2.md"), authority=ANON)) == ErrorKind.unauthenticated

    # ------------------------------------------------------------------
    # Ranked search — hidden rows never move a visible score
    # ------------------------------------------------------------------

    @asked_again_on(Leg.SECOND_DRIVER, "the statement binds the caller's roots as lists")
    @needs("grant", "search")
    async def test_a_hidden_only_term_never_reaches_the_statistics_export(self, storage: GrantsBackend) -> None:
        await _world(storage)
        hidden = Entry(path=Path("/hr/secret.md"), content="quarantine lantern")
        assert (await storage.write(entries=[hidden], authority=SYSTEM)).success is True
        assert (await _rebuilder(storage).rebuild()).success is True
        result = await storage.search(query="quarantine lantern", authority=BOB)
        assert result.success is True
        exported = result.lexical_stats
        assert exported is not None
        assert "quarantine" not in exported["terms"]
        assert exported["terms"]["lantern"]["df"] == 1
        whole = await storage.search(query="quarantine lantern", authority=SYSTEM)
        assert "quarantine" in (whole.lexical_stats or {})["terms"]

    @needs("grant", "search", "write")
    async def test_a_hidden_row_written_after_the_index_never_reaches_the_overlay(self, storage: GrantsBackend) -> None:
        # Write-then-search is the agent's path: a fresh hidden row is served
        # from the overlay, and must neither rank nor count for bob.
        await _world(storage)
        assert (await _rebuilder(storage).rebuild()).success is True
        before = await storage.search(query="quarantine lantern", authority=BOB)
        fresh = Entry(path=Path("/hr/fresh.md"), content="quarantine lantern")
        assert (await storage.write(entries=[fresh], authority=SYSTEM)).success is True
        after = await storage.search(query="quarantine lantern", authority=BOB)
        assert after.success is True and "/hr/fresh.md" not in _paths(after)
        assert _paths(after) == _paths(before)
        stats_before, stats_after = [r.lexical_stats or {} for r in (before, after)]
        assert stats_after["n_docs"] == stats_before["n_docs"]
        assert "quarantine" not in stats_after["terms"]
        assert stats_after["terms"]["lantern"]["df"] == stats_before["terms"]["lantern"]["df"]
        assert "/hr/fresh.md" in _paths(await storage.search(query="quarantine", authority=SYSTEM))

    @needs("grant", "search")
    async def test_a_sibling_that_sorts_inside_a_grant_never_counts_in_the_statistics(
        self, storage: GrantsBackend
    ) -> None:
        # The visible document count is an aggregate no row check follows,
        # so a pushdown admitting "/pub-x" or "/pub0" would leak its size.
        await _world(storage)
        rebuilder = _rebuilder(storage)
        assert (await rebuilder.rebuild()).success is True
        before = _n_docs(await storage.search(query="lantern", authority=BOB))
        outside = [Entry(path=Path(p), content="lantern") for p in ("/pub-x/a.md", "/pub0.md")]
        assert (await storage.write(entries=outside, parents=True, authority=SYSTEM)).success is True
        assert (await rebuilder.rebuild()).success is True
        assert _n_docs(await storage.search(query="lantern", authority=BOB)) == before
        inside = Entry(path=Path("/pub/deep0.md"), content="lantern")
        assert (await storage.write(entries=[inside], authority=SYSTEM)).success is True
        assert (await rebuilder.rebuild()).success is True
        assert _n_docs(await storage.search(query="lantern", authority=BOB)) == before + 1

    @needs("grant", "search")
    async def test_a_hidden_partition_never_moves_a_visible_score(self, storage: GrantsBackend) -> None:
        # The planted-ladder attack: bob plants a probe word beside words of
        # known counts; if hidden rows counted in the statistics, hidden
        # mentions of the probe would move its score against the ladder.
        await _world(storage)
        rebuilder = _rebuilder(storage)
        assert (await storage.write(entries=_ladder(), parents=True, authority=SYSTEM)).success is True
        assert (await rebuilder.rebuild()).success is True
        query = " ".join((PROBE, *(f"zqx{k}vk" for k in LADDER)))
        bob_before = _scores(await storage.search(query=query, limit=20, authority=BOB))
        whole_before = _scores(await storage.search(query=query, limit=20, authority=SYSTEM))
        mentions = [Entry(path=Path(f"/hr/leak/{n}.md"), content=f"about {PROBE}") for n in range(3)]
        assert (await storage.write(entries=mentions, parents=True, authority=SYSTEM)).success is True
        assert (await rebuilder.rebuild()).success is True
        bob_after = _scores(await storage.search(query=query, limit=20, authority=BOB))
        whole_after = _scores(await storage.search(query=query, limit=20, authority=SYSTEM))
        assert bob_after == bob_before
        assert all(not path.startswith("/hr/") for path, _ in bob_after)
        # The control: a whole-mount caller counts the new rows, so its scores move.
        assert dict(whole_after)["/pub/bob/probe.md"] != dict(whole_before)["/pub/bob/probe.md"]

    @asked_again_on(Leg.SECOND_DRIVER, "the statement binds the caller's roots as lists")
    @needs("grant", "search", "grep", "write")
    async def test_hidden_dirty_rows_never_change_what_search_and_grep_show(
        self, storage: GrantsBackend, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the scan tier's cut taken before the caller's view on this engine, so dirty rows bob cannot
        read move what he sees; the mutant is the packed group left out of the scan-tier statement."""
        await _scan_tier_world(storage, monkeypatch)
        before = await _scan_tier_answers(storage)
        hidden = [Entry(path=Path(f"/hr/fresh{n}.md"), content="quarantine hidden") for n in range(3)]
        assert (await storage.write(entries=hidden, authority=SYSTEM)).success is True
        after = await _scan_tier_answers(storage)
        assert after == before, (before, after)

    @needs("grant", "search", "grep", "write")
    async def test_readable_dirty_rows_are_never_crowded_out_by_hidden_ones(
        self, storage: GrantsBackend, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: dirty rows bob cannot read, sorted ahead of his own, filling the scan tier's cut on this
        engine; the mutant is the packed group left out of the scan-tier statement."""
        await _scan_tier_world(storage, monkeypatch)
        hidden = [Entry(path=Path(f"/hr/fresh{n}.md"), content="quarantine hidden") for n in range(5)]
        assert (await storage.write(entries=hidden, authority=SYSTEM)).success is True
        searched = await storage.search(query="quarantine", authority=BOB)
        assert searched.success is True, searched.errors
        found = [str(o.path) for o in searched.rows]
        assert found[:2] == list(SCAN_TIER_FRESH), (found, searched.errors)
        assert all(path.startswith("/pub/") for path in found), found
        hits = (searched.legs or {})["lexical"]["hits"]
        assert hits == 2, hits
        assert not [e for e in searched.errors if e.kind == ErrorKind.truncated], searched.errors
        grepped = await storage.grep(pattern="quarantine", authority=BOB)
        assert grepped.success is True, grepped.errors
        assert [str(o.path) for o in grepped.rows] == list(SCAN_TIER_FRESH), grepped.errors
        assert not [e for e in grepped.errors if e.kind == ErrorKind.truncated], grepped.errors

    @needs("grant", "search", "write")
    async def test_hidden_pending_binaries_never_reach_a_search_count(
        self, storage: GrantsBackend, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the pending count read off rows the caller may not read, by bob or by anonymous, on this
        engine; the mutant is the count fed the nominees of a fetch taken without the caller's view."""
        await _world(storage)
        assert (await _rebuilder(storage).rebuild()).success is True
        monkeypatch.setattr(search_module, "SCAN_TIER_BUDGET", 3)
        await _write_binaries(storage, [f"/pub/p{n}.bin" for n in range(2)] + [f"/hr/h{n}.bin" for n in range(5)])
        before = await _pending_answer(storage, BOB)
        assert before[-1] == [{"reason": "pending_rendering", "unrendered": 2, "exact": True}], before
        await _write_binaries(storage, [f"/hr/late{n}.bin" for n in range(3)])
        assert await _pending_answer(storage, BOB) == before
        whole = await _pending_answer(storage, SYSTEM)
        assert whole[-1] == [{"reason": "pending_rendering", "unrendered": 3, "exact": False}], whole
        assert (await storage.set_posture(path=Path("/"), posture="read", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/hr"), posture="none", authority=SYSTEM)).success is True
        anonymous = await _pending_answer(storage, ANON)
        assert anonymous[-1] == [{"reason": "pending_rendering", "unrendered": 2, "exact": True}], anonymous

    # ------------------------------------------------------------------
    # Pre-flight admits — agreement with every mutating verb
    # ------------------------------------------------------------------

    @needs(
        "grant", "write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy", "mkedge", "rmedge"
    )
    async def test_admits_agrees_with_each_verb_refusing_a_named_caller(self, storage: GrantsBackend) -> None:
        """admits refuses a named caller without the right exactly as each of the 16 changing verbs does."""
        await _admit_world(storage)
        named_refused: list[tuple[Op, dict[str, Any]]] = [
            ("write", {"entries": [Entry(path=Path("/pub/no.md"), content="x")]}),
            ("edit", {"path": Path("/pub/readme.md"), "edits": [EditOperation("readme", "nope")]}),
            ("chmod", {"path": Path("/pub/readme.md"), "executable": True}),
            ("delete", {"path": Path("/pub/readme.md")}),
            ("restore", {"path": Path("/pub/del_vis.md")}),
            ("destroy", {"path": Path("/.vfs/trash/pub/del_vis.md")}),
            ("mkdir", {"path": Path("/pub/no_dir")}),
            ("mkedge", {"edges": [Edge(source=Path("/pub/readme.md"), target=Path("/pub/deep/x.md"), edge_type="r")]}),
            ("rmedge", {"edges": [Edge(source=Path("/pub/readme.md"), target=Path("/pub/deep/x.md"), edge_type="r")]}),
            ("move", {"operations": [ResolvedPair(Path("/pub/readme.md"), Path("/pub/moved.md"))]}),
            ("copy", {"operations": [ResolvedPair(Path("/pub/readme.md"), Path("/pub/copied.md"))]}),
            ("grant", {"path": Path("/pub"), "principal": "dave", "level": "read"}),
            ("revoke", {"path": Path("/pub"), "principal": "bob"}),
            ("set_posture", {"path": Path("/pub"), "posture": "read"}),
            ("add_member", {"group": "group:eng", "member": "dave"}),
            ("remove_member", {"group": "group:eng", "member": "ann"}),
        ]
        for op, kwargs in named_refused:
            await _admits_agrees(storage, f"named_refused:{op}", op, BOB, kwargs, expect_success=False)

    @needs(
        "grant", "write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy", "mkedge", "rmedge"
    )
    async def test_admits_agrees_with_each_verb_refusing_an_anonymous_caller_on_a_closed_folder(
        self, storage: GrantsBackend
    ) -> None:
        """admits refuses an anonymous caller on a closed folder exactly as each changing verb does."""
        await _admit_world(storage)
        anon_closed: list[tuple[Op, dict[str, Any]]] = [
            ("write", {"entries": [Entry(path=Path("/pub/a_no.md"), content="x")]}),
            ("edit", {"path": Path("/pub/readme.md"), "edits": [EditOperation("readme", "nope")]}),
            ("chmod", {"path": Path("/pub/readme.md"), "executable": True}),
            ("delete", {"path": Path("/pub/readme.md")}),
            ("restore", {"path": Path("/pub/del_vis.md")}),
            ("destroy", {"path": Path("/.vfs/trash/pub/del_vis.md")}),
            ("mkdir", {"path": Path("/pub/a_dir")}),
            ("mkedge", {"edges": [Edge(source=Path("/pub/readme.md"), target=Path("/pub/deep/x.md"), edge_type="r")]}),
            ("rmedge", {"edges": [Edge(source=Path("/pub/readme.md"), target=Path("/pub/deep/x.md"), edge_type="r")]}),
            ("move", {"operations": [ResolvedPair(Path("/pub/readme.md"), Path("/pub/amoved.md"))]}),
            ("copy", {"operations": [ResolvedPair(Path("/pub/readme.md"), Path("/pub/acopied.md"))]}),
            ("grant", {"path": Path("/pub"), "principal": "dave", "level": "read"}),
            ("revoke", {"path": Path("/pub"), "principal": "bob"}),
            ("set_posture", {"path": Path("/pub"), "posture": "read"}),
            ("add_member", {"group": "group:eng", "member": "dave"}),
            ("remove_member", {"group": "group:eng", "member": "ann"}),
        ]
        for op, kwargs in anon_closed:
            await _admits_agrees(storage, f"anon_closed:{op}", op, ANON, kwargs, expect_success=False)

    @needs(
        "grant", "write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy", "mkedge", "rmedge"
    )
    async def test_admits_agrees_with_each_verb_admitting_a_named_caller(self, storage: GrantsBackend) -> None:
        """admits passes a named caller with the right on each verb that then succeeds."""
        await _admit_world(storage)
        named_admitted: list[tuple[Op, dict[str, Any]]] = [
            ("write", {"entries": [Entry(path=Path("/eng/admit/w.md"), content="written")]}),
            ("edit", {"path": Path("/eng/admit/e.md"), "edits": [EditOperation("hello", "hi")]}),
            ("chmod", {"path": Path("/eng/admit/c.md"), "executable": True}),
            ("delete", {"path": Path("/eng/admit/d.md")}),
            ("restore", {"path": Path("/eng/admit/r.md")}),
            ("destroy", {"path": Path("/.vfs/trash/eng/admit/open_x/x.md")}),
            ("mkdir", {"path": Path("/eng/admit/newdir")}),
            (
                "mkedge",
                {"edges": [Edge(source=Path("/eng/admit/es.md"), target=Path("/eng/admit/et.md"), edge_type="r")]},
            ),
            (
                "rmedge",
                {"edges": [Edge(source=Path("/eng/admit/rs.md"), target=Path("/eng/admit/rt.md"), edge_type="ref")]},
            ),
            ("move", {"operations": [ResolvedPair(Path("/eng/admit/ms.md"), Path("/eng/admit/md.md"))]}),
            ("copy", {"operations": [ResolvedPair(Path("/eng/admit/cs.md"), Path("/eng/admit/cd.md"))]}),
            ("grant", {"path": Path("/eng/admit"), "principal": "dave", "level": "read"}),
            ("revoke", {"path": Path("/eng/admit"), "principal": "dave"}),
            ("set_posture", {"path": Path("/eng/admit/open_x"), "posture": "read"}),
        ]
        for op, kwargs in named_admitted:
            await _admits_agrees(storage, f"named_admitted:{op}", op, ANN, kwargs, expect_success=True)

    @needs(
        "grant", "write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy", "mkedge", "rmedge"
    )
    async def test_admits_agrees_with_each_verb_for_an_anonymous_caller_on_an_open_folder(
        self, storage: GrantsBackend
    ) -> None:
        """On an open folder admits passes an anonymous change the verb makes and refuses a membership change."""
        await _admit_world(storage)
        anon_open: list[tuple[Op, dict[str, Any], bool]] = [
            ("write", {"entries": [Entry(path=Path("/open_admit/w.md"), content="written")]}, True),
            ("edit", {"path": Path("/open_admit/e.md"), "edits": [EditOperation("hello", "hi")]}, True),
            ("chmod", {"path": Path("/open_admit/c.md"), "executable": True}, True),
            ("delete", {"path": Path("/open_admit/d.md")}, True),
            ("restore", {"path": Path("/open_admit/r.md")}, True),
            ("destroy", {"path": Path("/.vfs/trash/open_admit/x.md")}, True),
            ("mkdir", {"path": Path("/open_admit/newdir")}, True),
            (
                "mkedge",
                {"edges": [Edge(source=Path("/open_admit/es.md"), target=Path("/open_admit/et.md"), edge_type="r")]},
                True,
            ),
            (
                "rmedge",
                {"edges": [Edge(source=Path("/open_admit/rs.md"), target=Path("/open_admit/rt.md"), edge_type="ref")]},
                True,
            ),
            ("move", {"operations": [ResolvedPair(Path("/open_admit/ms.md"), Path("/open_admit/md.md"))]}, True),
            ("copy", {"operations": [ResolvedPair(Path("/open_admit/cs.md"), Path("/open_admit/cd.md"))]}, True),
            ("grant", {"path": Path("/open_admit"), "principal": "dave", "level": "read"}, True),
            ("revoke", {"path": Path("/open_admit"), "principal": "dave"}, True),
            ("set_posture", {"path": Path("/open_admit"), "posture": "read"}, True),
            ("add_member", {"group": "group:eng", "member": "dave"}, False),
            ("remove_member", {"group": "group:eng", "member": "ann"}, False),
        ]
        for op, kwargs, succeeds in anon_open:
            await _admits_agrees(storage, f"anon_open:{op}", op, ANON, kwargs, expect_success=succeeds)

    @needs(
        "grant", "write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy", "mkedge", "rmedge"
    )
    async def test_admits_agrees_on_a_two_row_restore_with_a_refused_and_a_stale_row(
        self, storage: GrantsBackend
    ) -> None:
        """A restore of a refused row and a stale row is refused alike by admits and the verb, in either order."""
        await _admit_world(storage)
        stale = "0" * 20
        await _admits_agrees(
            storage,
            "restore_unpermitted_then_stale",
            "restore",
            ANN,
            {
                "paths": [Path("/pub/del_vis.md"), Path("/eng/admit/r2.md")],
                "if_vids": {Path("/eng/admit/r2.md"): stale},
            },
            expect_success=False,
        )
        await _admits_agrees(
            storage,
            "restore_stale_then_unpermitted",
            "restore",
            ANN,
            {
                "paths": [Path("/eng/admit/r2.md"), Path("/pub/del_vis.md")],
                "if_vids": {Path("/eng/admit/r2.md"): stale},
            },
            expect_success=False,
        )

    @needs(
        "grant", "write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy", "mkedge", "rmedge"
    )
    async def test_admits_refuses_a_hidden_and_a_missing_restore_alike(self, storage: GrantsBackend) -> None:
        """A hidden row and a missing one give the same restore proof; a visible row the caller cannot write differs."""
        await _admit_world(storage)
        restore_hidden = await _admits_agrees(
            storage, "restore_hidden", "restore", BOB, {"path": Path("/hr/del_hid.md")}, expect_success=False
        )
        restore_missing = await _admits_agrees(
            storage, "restore_missing", "restore", BOB, {"path": Path("/hr/no_such.md")}, expect_success=False
        )
        await _admits_agrees(
            storage,
            "restore_visible_unwritable",
            "restore",
            BOB,
            {"path": Path("/pub/del_vis.md")},
            expect_success=False,
        )
        assert _error_shapes(restore_hidden.errors, strip_path=True) == _error_shapes(
            restore_missing.errors, strip_path=True
        )

    @needs(
        "grant", "write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy", "mkedge", "rmedge"
    )
    async def test_admits_refuses_a_hidden_and_a_missing_destroy_alike(self, storage: GrantsBackend) -> None:
        """A hidden trash row and a missing one give the same destroy proof; a visible unwritable one differs."""
        await _admit_world(storage)
        destroy_hidden = await _admits_agrees(
            storage, "destroy_hidden", "destroy", BOB, {"path": Path("/.vfs/trash/hr/del_hid.md")}, expect_success=False
        )
        destroy_missing = await _admits_agrees(
            storage,
            "destroy_missing",
            "destroy",
            BOB,
            {"path": Path("/.vfs/trash/hr/no_such.md")},
            expect_success=False,
        )
        await _admits_agrees(
            storage,
            "destroy_visible_unwritable",
            "destroy",
            BOB,
            {"path": Path("/.vfs/trash/pub/del_vis.md")},
            expect_success=False,
        )
        assert _error_shapes(destroy_hidden.errors, strip_path=True) == _error_shapes(
            destroy_missing.errors, strip_path=True
        )

    @needs(
        "grant", "write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy", "mkedge", "rmedge"
    )
    async def test_admits_agrees_on_destroy_at_the_closed_trash_head_and_at_a_live_path(
        self, storage: GrantsBackend
    ) -> None:
        """admits and destroy both refuse the trash head under a closed posture and an address outside the trash."""
        await _admit_world(storage)
        await _admits_agrees(storage, "destroy_head_closed", "destroy", ANN, {"path": TRASH_ROOT}, expect_success=False)
        await _admits_agrees(
            storage, "destroy_bad_addr", "destroy", ANN, {"path": Path("/eng/spec.md")}, expect_success=False
        )

    @needs(
        "grant", "write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy", "mkedge", "rmedge"
    )
    async def test_admits_agrees_on_each_write_prelude_refusal(self, storage: GrantsBackend) -> None:
        """A bodiless write, an append of two, an executable append and an append over ABSENT are refused alike."""
        await _admit_world(storage)
        await _admits_agrees(
            storage,
            "write_bodiless",
            "write",
            BOB,
            {"entries": [Entry(path=Path("/pub/bodiless.bin"), source="bytes")]},
            expect_success=False,
        )
        await _admits_agrees(
            storage,
            "write_append_two",
            "write",
            ANN,
            {
                "entries": [Entry(path=Path("/eng/a1.md"), content="1"), Entry(path=Path("/eng/a2.md"), content="2")],
                "append": True,
            },
            expect_success=False,
        )
        await _admits_agrees(
            storage,
            "write_append_exec",
            "write",
            ANN,
            {"entries": [Entry(path=Path("/eng/ae.md"), content="1", executable=True)], "append": True},
            expect_success=False,
        )
        await _admits_agrees(
            storage,
            "write_append_absent",
            "write",
            ANN,
            {
                "entries": [Entry(path=Path("/eng/aa.md"), content="1")],
                "append": True,
                "if_vids": {Path("/eng/aa.md"): ABSENT},
            },
            expect_success=False,
        )

    @needs(
        "grant", "write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy", "mkedge", "rmedge"
    )
    async def test_admits_passes_an_rmedge_whose_target_the_caller_cannot_name(self, storage: GrantsBackend) -> None:
        """admits passes an rmedge with a hidden target, and the verb answers it with a warning."""
        await _admit_world(storage)
        hidden_edge = [Edge(source=Path("/eng/admit/es.md"), target=Path("/hr/other.md"), edge_type="ref")]
        rmedge_proof = await storage.admits(RmedgeCall(edges=hidden_edge), authority=ANN)
        rmedge_actual = await storage.rmedge(edges=hidden_edge, authority=ANN)
        assert rmedge_proof.success is True and rmedge_proof.errors == []
        assert rmedge_actual.success is True and [e.severity for e in rmedge_actual.errors] == [Severity.warning]

    @needs(
        "grant", "write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy", "mkedge", "rmedge"
    )
    async def test_admits_agrees_on_a_grant_to_an_unlawful_principal(self, storage: GrantsBackend) -> None:
        """A grant to the principal "*" is refused alike by admits and the verb."""
        await _admit_world(storage)
        await _admits_agrees(
            storage,
            "grant_unlawful_principal",
            "grant",
            SYSTEM,
            {"path": Path("/eng"), "principal": "*", "level": "read"},
            expect_success=False,
        )

    @needs(
        "grant", "write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy", "mkedge", "rmedge"
    )
    async def test_admits_passes_a_chained_transfer_into_a_closed_destination(self, storage: GrantsBackend) -> None:
        """A chained copy or move into a closed destination passes admits and is refused by the transfer itself."""
        await _admit_world(storage)
        chain_steps = [
            await storage.write(
                entries=[Entry(path=Path("/chain/a/sub/f.txt"), content="x")], parents=True, authority=SYSTEM
            ),
            await storage.mkdir(path=Path("/chain/x"), authority=SYSTEM),
            await storage.mkdir(path=Path("/chain/y"), authority=SYSTEM),
            await storage.set_posture(path=Path("/chain"), posture="read_write", authority=SYSTEM),
            await storage.set_posture(path=Path("/chain/c/sub"), posture="read", authority=SYSTEM),
        ]
        for step in chain_steps:
            assert step.success is True, step.errors
        copy_ops = [
            ResolvedPair(Path("/chain/a/sub"), Path("/chain/x/sub")),
            ResolvedPair(Path("/chain/x"), Path("/chain/c")),
        ]
        copy_proof = await storage.admits(CopyCall(operations=copy_ops), authority=BOB)
        copy_actual = await storage.copy(operations=copy_ops, authority=BOB)
        assert copy_proof.success is True and copy_proof.errors == []
        assert [(e.kind, e.path) for e in copy_actual.errors] == [(ErrorKind.permission_denied, Path("/chain/c/sub"))]
        assert (await storage.stat(path=Path("/chain/x/sub/f.txt"), authority=SYSTEM)).success is False

        move_ops = [
            ResolvedPair(Path("/chain/a/sub"), Path("/chain/y/sub")),
            ResolvedPair(Path("/chain/y"), Path("/chain/c")),
        ]
        move_proof = await storage.admits(MoveCall(operations=move_ops), authority=BOB)
        move_actual = await storage.move(operations=move_ops, authority=BOB)
        assert move_proof.success is True and move_proof.errors == []
        assert [(e.kind, e.path) for e in move_actual.errors] == [(ErrorKind.permission_denied, Path("/chain/c/sub"))]
        assert (await storage.stat(path=Path("/chain/a/sub/f.txt"), authority=SYSTEM)).success is True

    @needs(
        "grant", "write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy", "mkedge", "rmedge"
    )
    async def test_admits_agrees_on_destroy_at_the_trash_head_over_an_expired_closed_member(
        self, storage: GrantsBackend
    ) -> None:
        """On an open mount, a retention pass over an expired set with a closed member is refused alike."""
        await _admit_world(storage)
        host = getattr(storage, "_host", None)
        if host is not None:
            open_all = [
                await storage.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM),
                await storage.set_posture(path=Path("/eng/admit/open_x"), posture="read_write", authority=SYSTEM),
                await storage.set_posture(path=Path("/open_admit"), posture="read_write", authority=SYSTEM),
                await storage.write(
                    entries=[Entry(path=Path("/exp/m.txt"), content="m")], parents=True, authority=SYSTEM
                ),
                await storage.delete(path=Path("/exp"), authority=SYSTEM),
            ]
            for step in open_all:
                assert step.success is True, step.errors
            # Verify the mount posture is completely open so the test exercises destroy_plan's LIMIT 1 query.
            assert (await storage.admits(DestroyCall(path=Path(TRASH_ROOT)), authority=ANN)).success is True
            entry = host.tables.entry
            old = datetime.now(UTC) - timedelta(days=365)
            async with host.session_factory() as session:
                await begin_as_writer(session)
                await session.execute(
                    update(entry)
                    .where(entry.c.path.like("/exp%"), entry.c.deleted_at.is_not(None))
                    .values(deleted_at=old)
                )
                await session.execute(
                    update(entry).where(entry.c.path == "/exp/m.txt").values(everyone_level=LEVEL_RANK["read"])
                )
                await session.commit()
            await _admits_agrees(
                storage,
                "destroy_head_expired_below_open",
                "destroy",
                ANN,
                {"path": Path(TRASH_ROOT)},
                expect_success=False,
            )

    @needs(
        "grant", "write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy", "mkedge", "rmedge"
    )
    async def test_admits_changes_nothing(self, storage: GrantsBackend) -> None:
        """Calling admits across every changing verb leaves entries, grants, members, labels, and revisions intact."""
        await _world(storage)
        assert (await storage.delete(path=Path("/pub/readme.md"), authority=SYSTEM)).success is True
        before = await _table_snapshot(storage)
        calls: list[tuple[Op, Authority, dict[str, Any]]] = [
            ("write", ANN, {"entries": [Entry(path=Path("/eng/new.md"), content="x")]}),
            ("write", BOB, {"entries": [Entry(path=Path("/pub/new.md"), content="x")]}),
            ("edit", ANN, {"path": Path("/eng/spec.md"), "edits": [EditOperation("spec", "doc")]}),
            ("chmod", ANN, {"path": Path("/eng/spec.md"), "executable": True}),
            ("delete", ANN, {"path": Path("/eng/spec.md")}),
            ("restore", ANN, {"path": Path("/pub/readme.md")}),
            ("destroy", ANN, {"path": Path("/.vfs/trash/pub/readme.md")}),
            ("destroy", ANN, {"path": TRASH_ROOT}),
            ("mkdir", ANN, {"path": Path("/eng/newdir")}),
            ("move", ANN, {"operations": [ResolvedPair(Path("/eng/spec.md"), Path("/eng/moved.md"))]}),
            ("copy", ANN, {"operations": [ResolvedPair(Path("/eng/spec.md"), Path("/eng/copied.md"))]}),
            (
                "mkedge",
                ANN,
                {"edges": [Edge(source=Path("/eng/spec.md"), target=Path("/pub/deep/x.md"), edge_type="r")]},
            ),
            (
                "rmedge",
                ANN,
                {"edges": [Edge(source=Path("/eng/spec.md"), target=Path("/pub/deep/x.md"), edge_type="r")]},
            ),
            ("grant", ANN, {"path": Path("/eng"), "principal": "dave", "level": "read"}),
            ("revoke", ANN, {"path": Path("/eng"), "principal": "group:eng"}),
            ("set_posture", ANN, {"path": Path("/eng"), "posture": "read"}),
            ("add_member", SYSTEM, {"group": "group:eng", "member": "dave"}),
            ("remove_member", SYSTEM, {"group": "group:eng", "member": "ann"}),
        ]
        for op, who, kwargs in calls:
            await storage.admits(changing_call(op, kwargs), authority=who)
        assert await _table_snapshot(storage) == before

    @needs("grant", "write")
    async def test_admits_judges_only_changing_verbs(self, storage: GrantsBackend) -> None:
        """Non-changing verbs are rejected by changing_call; unexpected or missing fields raise TypeError."""
        await _world(storage)
        with pytest.raises(ValueError, match="admits judges a changing verb; read is not one"):
            changing_call("read", {"path": Path("/pub/readme.md")})
        with pytest.raises(TypeError):
            WriteCall(entries=[Entry(path=Path("/eng/k.md"), content="x")], **cast("Any", {"request_key": "k"}))
        with pytest.raises(TypeError):
            MkdirCall(**cast("Any", {}))
        with pytest.raises(TypeError):
            DestroyCall(path=Path(TRASH_ROOT), **cast("Any", {"trash_days": 1}))

    @needs("grant", "move", "copy", "write", "read", "stat")
    async def test_replacing_transfers_enforce_replaced_rungs_and_owner_floor(self, storage: GrantsBackend) -> None:
        await _world(storage)
        # /eng/src.md (ann has read_write), /drop/bob.md (bob owns), /drop/ann.md (ann owns).
        assert (await storage.mkdir(path=Path("/drop"), authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/drop"), principal="bob", level="add", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/drop"), principal="ann", level="add", authority=SYSTEM)).success is True
        assert (
            await storage.write(entries=[Entry(path=Path("/eng/src.md"), content="from eng")], authority=ANN)
        ).success
        assert (await storage.write(entries=[Entry(path=Path("/drop/bob.md"), content="bob")], authority=BOB)).success
        assert (await storage.write(entries=[Entry(path=Path("/drop/ann.md"), content="ann")], authority=ANN)).success
        # At add: ann cannot replace bob's file via move or copy.
        mv_denied = await storage.move(
            operations=[ResolvedPair(Path("/eng/src.md"), Path("/drop/bob.md"))], replace=True, authority=ANN
        )
        cp_denied = await storage.copy(
            operations=[ResolvedPair(Path("/eng/src.md"), Path("/drop/bob.md"))], replace=True, authority=ANN
        )
        assert _kind(mv_denied) == ErrorKind.permission_denied
        assert _kind(cp_denied) == ErrorKind.permission_denied
        # Owner floor: ann can replace her own file at /drop/ann.md even under posture none with no add grant.
        assert (await storage.revoke(path=Path("/drop"), principal="ann", authority=SYSTEM)).success is True
        cp_own = await storage.copy(
            operations=[ResolvedPair(Path("/eng/src.md"), Path("/drop/ann.md"))], replace=True, authority=ANN
        )
        assert cp_own.success is True, cp_own.errors
        assert (await storage.read(path=Path("/drop/ann.md"), authority=SYSTEM)).one().content == "from eng"
        # At contribute: ann can replace bob's file via copy, still denied for move (needs read_write).
        assert (await storage.grant(path=Path("/drop"), principal="ann", level="contribute", authority=SYSTEM)).success
        mv_still = await storage.move(
            operations=[ResolvedPair(Path("/eng/src.md"), Path("/drop/bob.md"))], replace=True, authority=ANN
        )
        assert _kind(mv_still) == ErrorKind.permission_denied
        cp_ok = await storage.copy(
            operations=[ResolvedPair(Path("/eng/src.md"), Path("/drop/bob.md"))], replace=True, authority=ANN
        )
        assert cp_ok.success is True, cp_ok.errors
        # Owner floor on move: ann replaces her own file at /drop/ann.md even below read_write.
        mv_own = await storage.move(
            operations=[ResolvedPair(Path("/eng/src.md"), Path("/drop/ann.md"))], replace=True, authority=ANN
        )
        assert mv_own.success is True, mv_own.errors

    @needs("grant", "move", "copy", "write", "stat")
    async def test_replacing_transfer_hides_unlisted_occupant_identically_to_plain(
        self, storage: GrantsBackend
    ) -> None:
        await _world(storage)
        # /hr is posture none; ann owns /hr/case.md (so /hr is on her road) but cannot list /hr/other.md.
        assert (
            await storage.write(entries=[Entry(path=Path("/eng/m.md"), content="m")], authority=ANN)
        ).success is True
        for verb in ("move", "copy"):
            call = storage.move if verb == "move" else storage.copy
            plain = await call(operations=[ResolvedPair(Path("/eng/m.md"), Path("/hr/other.md"))], authority=ANN)
            replacing = await call(
                operations=[ResolvedPair(Path("/eng/m.md"), Path("/hr/other.md"))], replace=True, authority=ANN
            )
            assert [(e.kind, e.message, e.data) for e in replacing.errors] == [
                (e.kind, e.message, e.data) for e in plain.errors
            ]
        # Also test a stored label below posture (caller passes create gate, ladder step 3 must refuse bare exists).
        assert (await storage.mkdir(path=Path("/open"), authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/open"), posture="add", authority=SYSTEM)).success is True
        assert (
            await storage.write(entries=[Entry(path=Path("/open/hidden.md"), content="secret")], authority=SYSTEM)
        ).success
        host = getattr(storage, "_host", None)
        if host is not None:
            entry = host.tables.entry
            async with host.session_factory() as session, session.begin():
                await session.execute(update(entry).where(entry.c.path == "/open/hidden.md").values(everyone_level=0))
            for verb in ("move", "copy"):
                call = storage.move if verb == "move" else storage.copy
                plain = await call(operations=[ResolvedPair(Path("/eng/m.md"), Path("/open/hidden.md"))], authority=ANN)
                replacing = await call(
                    operations=[ResolvedPair(Path("/eng/m.md"), Path("/open/hidden.md"))], replace=True, authority=ANN
                )
                assert [(e.kind, e.message, e.data) for e in replacing.errors] == [
                    (e.kind, e.message, e.data) for e in plain.errors
                ]
                assert replacing.errors[0].kind == ErrorKind.exists
            assert (await storage.stat(path=Path("/open/hidden.md"), authority=SYSTEM)).one().version == 1

    @needs("grant", "move", "copy", "write", "read")
    async def test_anonymous_replacing_transfers_judge_at_replaced_rung(self, storage: GrantsBackend) -> None:
        await _world(storage)
        assert (await storage.mkdir(path=Path("/box"), authority=SYSTEM)).success is True
        assert (await storage.write(entries=[Entry(path=Path("/box/src.md"), content="new")], authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/box/dst.md"), content="old")], authority=SYSTEM)).success
        # Under posture contribute: anon copy(replace=True) succeeds; anon move(replace=True) is unauthenticated.
        assert (await storage.set_posture(path=Path("/box"), posture="contribute", authority=SYSTEM)).success is True
        cp_ok = await storage.copy(
            operations=[ResolvedPair(Path("/box/src.md"), Path("/box/dst.md"))], replace=True, authority=ANON
        )
        assert cp_ok.success is True, cp_ok.errors
        assert (await storage.read(path=Path("/box/dst.md"), authority=SYSTEM)).one().content == "new"
        mv_unauth = await storage.move(
            operations=[ResolvedPair(Path("/box/src.md"), Path("/box/dst.md"))], replace=True, authority=ANON
        )
        assert _kind(mv_unauth) == ErrorKind.unauthenticated
        # Under posture add: anonymous copy(replace=True) onto occupied file fails unauthenticated (needs contribute).
        assert (await storage.set_posture(path=Path("/box"), posture="add", authority=SYSTEM)).success is True
        cp_unauth = await storage.copy(
            operations=[ResolvedPair(Path("/box/src.md"), Path("/box/dst.md"))], replace=True, authority=ANON
        )
        assert _kind(cp_unauth) == ErrorKind.unauthenticated

    # ------------------------------------------------------------------
    # Rights history — every committed change leaves one certain row
    # ------------------------------------------------------------------

    @asked_again_on(Leg.SECOND_DRIVER, "times and subject rows are bound, inserted in bulk and read back by the driver")
    @needs("grant", "revoke", "set_posture", "add_member", "remove_member")
    async def test_each_rights_change_writes_one_history_row(self, storage: GrantsBackend) -> None:
        """Every row of Decision 5 appends one history row with all fourteen columns and matching instant."""
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        history0, subjects0 = await _rights_history_rows(storage)
        assert len(history0) == 1 and subjects0 == []
        grants0 = await _grant_table_rows(storage)
        first = history0[0]
        assert (
            first["revision"],
            first["ordinal"],
            first["verb"],
            first["path_prefix"],
            first["principal_id"],
            first["group_id"],
            first["level"],
            first["previous_level"],
            first["previous_revision"],
            first["actor"],
            first["actor_kind"],
            first["provenance"],
            first["source_identity"],
        ) == (
            0,
            0,
            "first_touch",
            "/",
            EVERYONE_NAME,
            None,
            "read_write",
            None,
            None,
            "system",
            "system",
            "system",
            None,
        )
        assert first["changed_at"] == grants0[(EVERYONE_NAME, "/")]["granted_at"]

        assert (await storage.grant(path=Path("/eng"), principal="bob", level="read", authority=SYSTEM)).success is True
        history1, _ = await _rights_history_rows(storage)
        grants1 = await _grant_table_rows(storage)
        assert len(history1) == 2
        row = history1[-1]
        g = grants1[("bob", "/eng")]
        assert (
            row["revision"],
            row["ordinal"],
            row["verb"],
            row["path_prefix"],
            row["principal_id"],
            row["group_id"],
            row["level"],
            row["previous_level"],
            row["previous_revision"],
            row["actor"],
            row["actor_kind"],
            row["provenance"],
            row["source_identity"],
        ) == (g["revision"], 0, "grant", "/eng", "bob", None, "read", None, None, "system", "system", "system", None)
        assert row["changed_at"] == g["granted_at"]

        # Same-level re-grant still writes a row recording the prior level and revision.
        assert (await storage.grant(path=Path("/eng"), principal="bob", level="read", authority=ANN)).success is True
        history2, subjects2 = await _rights_history_rows(storage)
        grants2 = await _grant_table_rows(storage)
        assert len(history2) == 3
        row = history2[-1]
        g2 = grants2[("bob", "/eng")]
        assert (row["verb"], row["level"], row["previous_level"], row["previous_revision"], row["actor"]) == (
            "grant",
            "read",
            "read",
            g["revision"],
            "ann",
        )
        assert row["changed_at"] == g2["granted_at"]
        assert [(s["revision"], s["ordinal"], s["principal_id"]) for s in subjects2] == [(g2["revision"], 0, "ann")]

        assert (await storage.revoke(path=Path("/eng"), principal="bob", authority=ANN)).success is True
        history3, _ = await _rights_history_rows(storage)
        assert len(history3) == 4
        row = history3[-1]
        assert (
            row["ordinal"],
            row["verb"],
            row["path_prefix"],
            row["principal_id"],
            row["group_id"],
            row["level"],
            row["previous_level"],
            row["previous_revision"],
            row["actor"],
            row["actor_kind"],
            row["provenance"],
            row["source_identity"],
        ) == (0, "revoke", "/eng", "bob", None, None, "read", g2["revision"], "ann", "user", "constructed", None)

        assert (await storage.set_posture(path=Path("/eng"), posture="read", authority=ANN)).success is True
        history4, _ = await _rights_history_rows(storage)
        grants4 = await _grant_table_rows(storage)
        assert len(history4) == 5
        row = history4[-1]
        p1 = grants4[(EVERYONE_NAME, "/eng")]
        assert (
            row["revision"],
            row["ordinal"],
            row["verb"],
            row["path_prefix"],
            row["principal_id"],
            row["group_id"],
            row["level"],
            row["previous_level"],
            row["previous_revision"],
            row["actor"],
        ) == (p1["revision"], 0, "set_posture", "/eng", EVERYONE_NAME, None, "read", None, None, "ann")
        assert row["changed_at"] == p1["granted_at"]

        # Same-posture set_posture also records a row because the posture row is rewritten.
        assert (await storage.set_posture(path=Path("/eng"), posture="read", authority=SYSTEM)).success is True
        history5, _ = await _rights_history_rows(storage)
        grants5 = await _grant_table_rows(storage)
        assert len(history5) == 6
        p2 = grants5[(EVERYONE_NAME, "/eng")]
        assert (history5[-1]["verb"], history5[-1]["level"], history5[-1]["previous_level"]) == (
            "set_posture",
            "read",
            "read",
        )
        assert history5[-1]["previous_revision"] == p1["revision"]
        assert history5[-1]["changed_at"] == p2["granted_at"]

        assert (await storage.add_member(group="group:eng", member="bob", authority=SYSTEM)).success is True
        history6, _ = await _rights_history_rows(storage)
        members6 = await _membership_table_rows(storage)
        assert len(history6) == 7
        row = history6[-1]
        m = members6[("bob", "group:eng")]
        assert (
            row["ordinal"],
            row["verb"],
            row["path_prefix"],
            row["principal_id"],
            row["group_id"],
            row["level"],
            row["previous_level"],
            row["previous_revision"],
            row["actor"],
            row["actor_kind"],
            row["provenance"],
            row["source_identity"],
        ) == (0, "add_member", None, "bob", "group:eng", None, None, None, "system", "system", "system", None)
        assert row["changed_at"] == m["granted_at"]

        assert (await storage.remove_member(group="group:eng", member="bob", authority=SYSTEM)).success is True
        history7, _ = await _rights_history_rows(storage)
        assert len(history7) == 8
        row = history7[-1]
        assert (
            row["ordinal"],
            row["verb"],
            row["path_prefix"],
            row["principal_id"],
            row["group_id"],
            row["level"],
            row["previous_level"],
            row["previous_revision"],
            row["actor"],
            row["actor_kind"],
            row["provenance"],
            row["source_identity"],
        ) == (0, "remove_member", None, "bob", "group:eng", None, None, None, "system", "system", "system", None)

    @asked_again_on(Leg.SECOND_DRIVER, "times and subject rows are bound, inserted in bulk and read back by the driver")
    @needs("grant", "revoke", "set_posture", "add_member", "remove_member")
    async def test_a_change_that_changes_no_row_writes_no_history_row(self, storage: GrantsBackend) -> None:
        """No-op calls, refused calls, and resent keyed calls leave both history tables untouched."""
        assert isinstance(storage, DatabaseStorage)
        await _world(storage)
        assert (
            await storage.grant(path=Path("/eng"), principal="dave", level="read", request_key="rk-g1", authority=ANN)
        ).success is True
        assert (await storage.add_member(group="group:eng", member="bob", authority=SYSTEM)).success is True
        before = await _rights_history_rows(storage)

        # No-op calls: revoke of absent grant, duplicate add_member, absent remove_member.
        r_missing = await storage.revoke(path=Path("/eng"), principal="zed", authority=ANN)
        assert r_missing.success is True and r_missing.errors[0].severity == Severity.warning
        assert (await storage.add_member(group="group:eng", member="bob", authority=SYSTEM)).success is True
        rm_missing = await storage.remove_member(group="group:eng", member="zed", authority=SYSTEM)
        assert rm_missing.success is True and rm_missing.errors[0].severity == Severity.warning

        # Refused calls across all five verbs (DAVE holds no read_write on /eng).
        assert (await storage.grant(path=Path("/eng"), principal="zed", level="read", authority=DAVE)).success is False
        assert (await storage.revoke(path=Path("/eng"), principal="dave", authority=DAVE)).success is False
        assert (await storage.set_posture(path=Path("/eng"), posture="read", authority=DAVE)).success is False
        assert (await storage.add_member(group="group:eng", member="zed", authority=ANN)).success is False
        assert (await storage.remove_member(group="group:eng", member="bob", authority=ANN)).success is False

        # Resent keyed grant changes nothing and replays its kept answer.
        replayed_grant = await storage.grant(
            path=Path("/eng"), principal="dave", level="read", request_key="rk-g1", authority=ANN
        )
        assert replayed_grant.success is True and [e.kind for e in replayed_grant.errors] == [ErrorKind.replayed]
        assert await _rights_history_rows(storage) == before

        # Keyed revoke writes once, then its resend writes nothing.
        revoked = await storage.revoke(path=Path("/eng"), principal="dave", request_key="rk-r1", authority=ANN)
        assert revoked.success is True and not revoked.errors
        after_revoke = await _rights_history_rows(storage)
        assert len(after_revoke[0]) == len(before[0]) + 1
        replayed_revoke = await storage.revoke(path=Path("/eng"), principal="dave", request_key="rk-r1", authority=ANN)
        assert replayed_revoke.success is True and [e.kind for e in replayed_revoke.errors] == [ErrorKind.replayed]
        assert await _rights_history_rows(storage) == after_revoke

    @asked_again_on(Leg.SECOND_DRIVER, "times and subject rows are bound, inserted in bulk and read back by the driver")
    @needs("grant", "revoke", "set_posture")
    async def test_a_grant_made_again_records_what_it_replaced(self, storage: GrantsBackend) -> None:
        """Each replacement and revoke records the prior row's level and revision, joining back to the prior row."""
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        assert (await storage.grant(path=Path("/eng"), principal="bob", level="read", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/eng"), principal="bob", level="contribute", authority=ANN)).success
        assert (await storage.grant(path=Path("/eng"), principal="bob", level="contribute", authority=ANN)).success
        assert (await storage.revoke(path=Path("/eng"), principal="bob", authority=ANN)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="list", authority=SYSTEM)).success is True
        history, _ = await _rights_history_rows(storage)
        by_key = {(r["revision"], r["principal_id"], r["path_prefix"]): r for r in history}
        bob_rows = [r for r in history if r["principal_id"] == "bob"]
        assert len(bob_rows) == 4
        r0, r1, r2, r3 = bob_rows
        assert (r0["level"], r0["previous_level"], r0["previous_revision"]) == ("read", None, None)
        assert (r1["level"], r1["previous_level"], r1["previous_revision"]) == ("contribute", "read", r0["revision"])
        assert by_key[(r1["previous_revision"], r1["principal_id"], r1["path_prefix"])] == r0
        assert (r2["level"], r2["previous_level"], r2["previous_revision"]) == (
            "contribute",
            "contribute",
            r1["revision"],
        )
        assert by_key[(r2["previous_revision"], r2["principal_id"], r2["path_prefix"])] == r1
        assert (r3["verb"], r3["level"], r3["previous_level"], r3["previous_revision"]) == (
            "revoke",
            None,
            "contribute",
            r2["revision"],
        )
        assert by_key[(r3["previous_revision"], r3["principal_id"], r3["path_prefix"])] == r2
        root_postures = [r for r in history if r["principal_id"] == EVERYONE_NAME and r["path_prefix"] == "/"]
        assert len(root_postures) == 2
        assert (root_postures[1]["previous_level"], root_postures[1]["previous_revision"]) == ("read_write", 0)

    @asked_again_on(Leg.SECOND_DRIVER, "times and subject rows are bound, inserted in bulk and read back by the driver")
    @needs("grant", "revoke", "set_posture", "add_member", "remove_member")
    async def test_a_replay_of_the_history_gives_back_the_rights_tables(self, storage: GrantsBackend) -> None:
        """Replaying vfs_rights_history in key order reproduces vfs_grants and vfs_memberships column for column."""
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        steps = [
            await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM),
            await storage.grant(path=Path("/eng"), principal="ann", level="read_write", authority=SYSTEM),
            await storage.grant(path=Path("/eng"), principal="bob", level="read", authority=ANN),
            await storage.grant(path=Path("/eng"), principal="bob", level="contribute", authority=ANN),
            await storage.grant(path=Path("/eng"), principal="bob", level="contribute", authority=SYSTEM),
            await storage.grant(path=Path("/eng/sub"), principal="carol", level="list", authority=ANN),
            await storage.revoke(path=Path("/eng/sub"), principal="carol", authority=ANN),
            await storage.revoke(path=Path("/eng/sub"), principal="carol", authority=ANN),
            await storage.grant(path=Path("/pub"), principal="group:eng", level="read", authority=SYSTEM),
            await storage.set_posture(path=Path("/pub"), posture="list", authority=SYSTEM),
            await storage.set_posture(path=Path("/pub"), posture="list", authority=SYSTEM),
            await storage.add_member(group="group:eng", member="ann", authority=SYSTEM),
            await storage.add_member(group="group:eng", member="bob", authority=SYSTEM),
            await storage.add_member(group="group:eng", member="bob", authority=SYSTEM),
            await storage.remove_member(group="group:eng", member="bob", authority=SYSTEM),
            await storage.remove_member(group="group:eng", member="bob", authority=SYSTEM),
            await storage.add_member(group="group:eng", member="carol", authority=SYSTEM),
        ]
        assert all(step.success for step in steps)
        # Include refused calls that must not disturb replay parity.
        assert (await storage.grant(path=Path("/eng"), principal="zed", level="read", authority=BOB)).success is False
        assert (await storage.add_member(group="group:eng", member="zed", authority=ANN)).success is False

        history, _ = await _rights_history_rows(storage)
        replayed_grants: dict[tuple[str, str], dict[str, object]] = {}
        replayed_members: dict[tuple[str, str], dict[str, object]] = {}
        for row in history:
            verb = row["verb"]
            if verb in ("first_touch", "grant", "set_posture"):
                replayed_grants[(row["principal_id"], row["path_prefix"])] = {
                    "principal_id": row["principal_id"],
                    "path_prefix": row["path_prefix"],
                    "level": row["level"],
                    "granted_by": row["actor"],
                    "granted_at": row["changed_at"],
                    "revision": row["revision"],
                }
            elif verb == "revoke":
                replayed_grants.pop((row["principal_id"], row["path_prefix"]))
            elif verb == "add_member":
                replayed_members[(row["principal_id"], row["group_id"])] = {
                    "principal_id": row["principal_id"],
                    "group_id": row["group_id"],
                    "granted_by": row["actor"],
                    "granted_at": row["changed_at"],
                }
            elif verb == "remove_member":
                replayed_members.pop((row["principal_id"], row["group_id"]))
        assert replayed_grants == await _grant_table_rows(storage)
        assert replayed_members == await _membership_table_rows(storage)

    @asked_again_on(Leg.SECOND_DRIVER, "times and subject rows are bound, inserted in bulk and read back by the driver")
    @needs("grant", "revoke")
    async def test_the_rights_history_names_who_made_the_change(self, storage: GrantsBackend) -> None:
        """Edge-token, attested, constructed, and system authorities record actor, kind, provenance, and subjects."""
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        # Direct edge-verified service (no act claim) may attest room members.
        token = sign(lawful_claims(sub="svc-bridge", kind="service", scope=ATTEST_MEMBERS_SCOPE))
        verified = await verifier().verify_token(token)
        assert not isinstance(verified, ResultError)
        edge_service = authority_from_token(verified)
        assert isinstance(edge_service, Authority)
        attested = authority_from_attestation(edge_service, ["ann", "bob"])
        assert isinstance(attested, Authority)
        constructed = Authority.on_behalf_of(
            {Principal("ann"), Principal("bob")},
            actor=Principal("bot", kind="service"),
            source_identity="issuer|bot-7",
        )
        # Edge-proven delegated token (one subject, service actor).
        delegated_token = sign(lawful_claims(sub="ann", act={"sub": "agent-edge", "kind": "service"}))
        verified_del = await verifier().verify_token(delegated_token)
        assert not isinstance(verified_del, ResultError)
        edge_delegated = authority_from_token(verified_del)
        assert isinstance(edge_delegated, Authority)

        assert (await storage.grant(path=Path("/a"), principal="carol", level="read", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/b"), principal="carol", level="read", authority=edge_delegated)).success
        assert (await storage.grant(path=Path("/c"), principal="carol", level="read", authority=attested)).success
        assert (await storage.grant(path=Path("/d"), principal="carol", level="read", authority=constructed)).success
        assert (await storage.revoke(path=Path("/d"), principal="carol", authority=constructed)).success is True

        history, subjects = await _rights_history_rows(storage)
        by_rev: dict[tuple[int, int], list[str]] = {}
        for s in subjects:
            by_rev.setdefault((s["revision"], s["ordinal"]), []).append(s["principal_id"])

        rows = {
            (r["verb"], r["path_prefix"]): (r, sorted(by_rev.get((r["revision"], r["ordinal"]), []))) for r in history
        }
        sys_row, sys_subs = rows[("grant", "/a")]
        assert (sys_row["actor"], sys_row["actor_kind"], sys_row["provenance"], sys_row["source_identity"]) == (
            "system",
            "system",
            "system",
            None,
        )
        assert sys_subs == []

        edge_row, edge_subs = rows[("grant", "/b")]
        assert (edge_row["actor"], edge_row["actor_kind"], edge_row["provenance"], edge_row["source_identity"]) == (
            "agent-edge",
            "service",
            "edge",
            edge_delegated.source_identity,
        )
        assert edge_subs == ["ann"]

        att_row, att_subs = rows[("grant", "/c")]
        assert (att_row["actor"], att_row["actor_kind"], att_row["provenance"], att_row["source_identity"]) == (
            "svc-bridge",
            "service",
            "attested",
            attested.source_identity,
        )
        assert att_subs == ["ann", "bob"]

        for verb in ("grant", "revoke"):
            con_row, con_subs = rows[(verb, "/d")]
            assert (con_row["actor"], con_row["actor_kind"], con_row["provenance"], con_row["source_identity"]) == (
                "bot",
                "service",
                "constructed",
                "issuer|bot-7",
            )
            assert con_subs == ["ann", "bob"]

    @asked_again_on(Leg.SECOND_DRIVER, "times and subject rows are bound, inserted in bulk and read back by the driver")
    @needs("grant")
    async def test_every_change_made_for_one_principal_is_found_by_its_name(self, storage: GrantsBackend) -> None:
        """Joining vfs_rights_history_subjects by principal_id returns exactly the changes made for that subject."""
        assert isinstance(storage, DatabaseStorage)
        host = storage._host
        assert (await storage.first_touch()).success is True
        alice = Authority.of(Principal("alice"))
        bob = Authority.of(Principal("bob"))
        both = Authority.on_behalf_of({Principal("alice"), Principal("bob")}, actor=Principal("bot", kind="service"))
        assert (await storage.grant(path=Path("/one"), principal="carol", level="read", authority=alice)).success
        assert (await storage.grant(path=Path("/two"), principal="carol", level="read", authority=both)).success
        assert (await storage.grant(path=Path("/three"), principal="carol", level="read", authority=bob)).success

        tables = host.tables
        h, s = tables.rights_history, tables.rights_history_subjects
        stmt = (
            select(h.c.path_prefix, h.c.actor)
            .select_from(s.join(h, and_(h.c.revision == s.c.revision, h.c.ordinal == s.c.ordinal)))
            .where(s.c.principal_id == "alice")
            .order_by(h.c.revision, h.c.ordinal)
        )
        async with host.session_factory() as session:
            found = [(row.path_prefix, row.actor) for row in (await session.execute(stmt)).all()]
        assert found == [("/one", "alice"), ("/two", "bot")]

    @asked_again_on(Leg.SECOND_DRIVER, "times and subject rows are bound, inserted in bulk and read back by the driver")
    @needs("grant", "revoke")
    async def test_repeated_subject_name_writes_one_rights_history_subject_row(self, storage: GrantsBackend) -> None:
        """Two subject Principals sharing one sub with different kinds/scopes succeed and store one subject row."""
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        repeated = Authority.on_behalf_of(
            {Principal("alice"), Principal("alice", kind="service", scopes=frozenset({"x"}))},
            actor=Principal("bot", kind="service"),
        )
        assert len(repeated.subjects) == 2 and repeated.subject_names == ("alice",)
        assert (await storage.grant(path=Path("/dup"), principal="carol", level="read", authority=repeated)).success
        assert (await storage.revoke(path=Path("/dup"), principal="carol", authority=repeated)).success

        history, subjects = await _rights_history_rows(storage)
        verbs = [row["verb"] for row in history]
        assert verbs == ["first_touch", "grant", "revoke"]
        by_rev: dict[int, list[str]] = {}
        for row in subjects:
            by_rev.setdefault(int(row["revision"]), []).append(str(row["principal_id"]))
        assert by_rev == {int(history[1]["revision"]): ["alice"], int(history[2]["revision"]): ["alice"]}

    # ------------------------------------------------------------------
    # A caller's home: made by its first write, beneath a sealed /home
    # ------------------------------------------------------------------

    @asked_again_on(Leg.SECOND_DRIVER, "the home's rows are inserted and counted by the driver")
    @needs("write", "set_posture", "stat")
    async def test_a_first_write_makes_the_home_and_seals_home_once(self, storage: GrantsBackend) -> None:
        await _keeping_homes(storage)
        made = await storage.write(entries=[Entry(path=Path("/home/ann/notes.md"), content="draft")], authority=ANN)
        assert made.success is True, made.errors
        assert await _standing(storage, "/home") == {
            "/home": None,
            "/home/ann": "ann",
            "/home/ann/notes.md": "ann",
        }
        assert await _home_postures(storage) == ["none"]
        second = await storage.write(entries=[Entry(path=Path("/home/bob/a.md"), content="b")], authority=BOB)
        assert second.success is True, second.errors
        assert await _home_postures(storage) == ["none"], "a second caller's first write writes no second posture"
        host = cast("DatabaseStorage", storage)._host
        statements = recorded_statements(cast("DatabaseStorage", storage))
        assert (await storage.write(entries=[Entry(path=Path("/home/ann/b.md"), content="b")], authority=ANN)).success
        with_check = len(statements)
        host.keeps_homes = False
        try:
            unhomed = await storage.write(entries=[Entry(path=Path("/home/ann/c.md"), content="c")], authority=ANN)
        finally:
            host.keeps_homes = True
        assert unhomed.success is True, unhomed.errors
        assert with_check - (len(statements) - with_check) <= 1, "a write beneath a made home adds one point read"

    @needs("write", "set_posture", "read")
    async def test_a_keyed_first_write_on_an_unsealed_home_writes_once_and_replays(
        self, storage: GrantsBackend
    ) -> None:
        await _keeping_homes(storage)
        entries = [Entry(path=Path("/home/ann/notes.md"), content="draft")]
        database = cast("DatabaseStorage", storage)
        first = await database.write(entries=entries, request_key="k-1", authority=ANN)
        assert first.success is True, first.errors
        assert (await storage.read(path=Path("/home/ann/notes.md"), authority=ANN)).one().content == "draft"
        assert await _home_postures(storage) == ["none"]
        statements = recorded_statements(cast("DatabaseStorage", storage))
        again = await database.write(entries=entries, request_key="k-1", authority=ANN)
        assert again.success is True and [row.path for row in again.rows] == [row.path for row in first.rows]
        assert any(error.kind == ErrorKind.replayed for error in again.errors)
        assert not statements.mutations(), "the resend writes nothing more"

    @asked_again_on(Leg.ONE_CONNECTION, "rivals take turns between the sessions that make a home")
    @asked_again_on(Leg.SECOND_DRIVER, "the driver names the error a rival's row raises")
    @needs("write", "set_posture", "mkdir")
    async def test_first_writes_at_once_leave_one_home_and_one_posture(self, storage: GrantsBackend) -> None:
        await _keeping_homes(storage)
        writes = [
            storage.write(entries=[Entry(path=Path(f"/home/ann/{name}.md"), content=name)], authority=ANN)
            for name in ("a", "b")
        ]
        writes += [storage.write(entries=[Entry(path=Path("/home/bob/c.md"), content="c")], authority=BOB)]
        answers = await asyncio.gather(*writes)
        assert all(answer.success for answer in answers), [answer.errors for answer in answers]
        standing = await _standing(storage, "/home")
        assert standing["/home/ann"] == "ann" and standing["/home/bob"] == "bob"
        assert len([path for path in standing if path.count("/") == 2]) == 2
        assert await _home_postures(storage) == ["none"]

    @needs("write", "set_posture", "mkdir", "move", "copy", "restore", "delete")
    async def test_a_home_stands_before_the_call_that_wanted_it_is_judged(self, storage: GrantsBackend) -> None:
        """The home is committed by itself, so a call that is then refused leaves it, empty."""
        await _keeping_homes(storage)
        assert (await storage.mkdir(path=Path("/drop"), authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/drop"), principal="ann", level="read_write", authority=SYSTEM)).success
        for name in ("f", "r"):
            assert (
                await storage.write(entries=[Entry(path=Path(f"/drop/{name}"), content=name)], authority=ANN)
            ).success
        assert (await storage.delete(path=Path("/drop/r"), authority=ANN)).success
        deep = Path("/home/ann/no/such")
        onto = [ResolvedPair(src=Path("/drop/f"), dest=deep)]
        refusals = {
            "write": lambda: storage.write(entries=[Entry(path=deep, content="x")], authority=ANN),
            "append": lambda: storage.write(entries=[Entry(path=deep, content="x")], append=True, authority=ANN),
            "mkdir": lambda: storage.mkdir(path=deep, authority=ANN),
            "move": lambda: storage.move(operations=onto, authority=ANN),
            "copy": lambda: storage.copy(operations=onto, authority=ANN),
            "restore": lambda: storage.restore(path=Path("/drop/r"), to=deep, authority=ANN),
        }
        for verb, call in refusals.items():
            await _unmake_home(storage)
            answer = await call()
            assert _kind(answer) == ErrorKind.not_found, (verb, answer.errors)
            assert await _standing(storage, "/home/ann") == {"/home/ann": "ann"}, verb
            assert await _home_postures(storage) == ["none"], verb

    @needs("write", "set_posture", "mkdir")
    async def test_a_home_made_by_the_system_first_is_sealed_and_a_host_posture_stands(
        self, storage: GrantsBackend
    ) -> None:
        await _keeping_homes(storage)
        assert (await storage.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM)).success
        planted = [Entry(path=Path("/home/readme.md"), content="r")]
        assert (await storage.write(entries=planted, parents=True, authority=SYSTEM)).success
        assert (await _labels(storage))["/home/readme.md"] == LEVEL_RANK["read_write"]
        assert (await storage.write(entries=[Entry(path=Path("/home/ann/a.md"), content="a")], authority=ANN)).success
        assert await _home_postures(storage) == ["none"]
        assert (await _labels(storage))["/home/readme.md"] == LEVEL_RANK["none"], "the seal relabels what stood"
        assert (await storage.set_posture(path=Path("/home"), posture="read", authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/home/bob/b.md"), content="b")], authority=BOB)).success
        assert await _home_postures(storage) == ["read"], "a host's posture at /home is left as it is"

    @needs("write", "set_posture", "mkdir", "read")
    @pytest.mark.parametrize("posture", ["read_write", "none"])
    async def test_a_home_that_stands_before_the_seal_is_sealed_by_its_callers_first_write(
        self, storage: GrantsBackend, posture: GrantLevel
    ) -> None:
        await _keeping_homes(storage)
        assert (await storage.set_posture(path=Path("/"), posture=posture, authority=SYSTEM)).success
        assert (await storage.mkdir(path=Path("/home/bob"), parents=True, authority=SYSTEM)).success
        assert await _home_postures(storage) == [], "a directory the system makes seals nothing by itself"
        secret = [Entry(path=Path("/home/bob/secret.md"), content="s")]
        assert (await storage.write(entries=secret, authority=BOB)).success
        assert await _home_postures(storage) == ["none"]
        for other in (ANN, Authority.anonymous()):
            hidden = await storage.read(path=Path("/home/bob/secret.md"), authority=other)
            assert _kind(hidden) in {ErrorKind.not_found, ErrorKind.unauthenticated}, hidden.errors
            assert (await storage.write(entries=secret, authority=other)).success is False

    @needs("write", "set_posture", "mkdir", "move", "copy", "restore", "delete")
    @pytest.mark.parametrize("verb", ["write", "write beneath", "mkdir", "move", "copy", "restore"])
    async def test_on_an_open_root_home_is_sealed_before_another_caller_makes_a_path_in_it(
        self, storage: GrantsBackend, verb: str
    ) -> None:
        await _keeping_homes(storage)
        assert (await storage.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM)).success
        drop = [Entry(path=Path(f"/drop/{name}"), content=name) for name in ("f", "r")]
        assert (await storage.write(entries=drop, parents=True, authority=ANN)).success
        assert (await storage.delete(path=Path("/drop/r"), authority=ANN)).success
        home, onto = Path("/home"), [ResolvedPair(src=Path("/drop/f"), dest=Path("/home"))]
        beneath = [Entry(path=Path("/home/bob/x"), content="x")]
        calls: dict[str, Callable[[Authority], Awaitable[Rows[Change]]]] = {
            "write": lambda who: storage.write(entries=[Entry(path=home, content="x")], authority=who),
            "write beneath": lambda who: storage.write(entries=beneath, parents=True, authority=who),
            "mkdir": lambda who: storage.mkdir(path=Path("/home/bob"), parents=True, authority=who),
            "move": lambda who: storage.move(operations=onto, authority=who),
            "copy": lambda who: storage.copy(operations=onto, authority=who),
            "restore": lambda who: storage.restore(path=Path("/drop/r"), to=home, authority=who),
        }
        for who in (Authority.anonymous(), ANN):
            assert (await calls[verb](who)).success is False
            assert await _home_postures(storage) == ["none"]
            assert await _standing(storage, "/home") == {"/home": None}
        first = await storage.write(entries=[Entry(path=Path("/home/bob/a.md"), content="a")], authority=BOB)
        assert first.success is True, first.errors
        assert (await _standing(storage, "/home"))["/home/bob"] == "bob"

    @needs("write", "set_posture", "mkdir", "move", "copy", "restore", "delete")
    async def test_the_verbs_that_make_a_home(self, storage: GrantsBackend) -> None:
        await _keeping_homes(storage)
        assert (await storage.mkdir(path=Path("/drop"), authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/drop"), principal="ann", level="read_write", authority=SYSTEM)).success
        for name in ("m", "c", "r"):
            assert (
                await storage.write(entries=[Entry(path=Path(f"/drop/{name}"), content=name)], authority=ANN)
            ).success
        made = {
            "append": lambda: storage.write(
                entries=[Entry(path=Path("/home/ann/log"), content="x")], append=True, authority=ANN
            ),
            "mkdir": lambda: storage.mkdir(path=Path("/home/ann/d"), authority=ANN),
            "move": lambda: storage.move(
                operations=[ResolvedPair(src=Path("/drop/m"), dest=Path("/home/ann/m"))], authority=ANN
            ),
            "copy": lambda: storage.copy(
                operations=[ResolvedPair(src=Path("/drop/c"), dest=Path("/home/ann/c"))], authority=ANN
            ),
        }
        for verb, call in made.items():
            await _unmake_home(storage)
            answer = await call()
            assert answer.success is True, (verb, answer.errors)
            assert (await _standing(storage, "/home/ann"))["/home/ann"] == "ann", verb
        await _unmake_home(storage)
        assert (await storage.delete(path=Path("/drop/r"), authority=ANN)).success
        restored = await storage.restore(path=Path("/drop/r"), to=Path("/home/ann/r"), authority=ANN)
        assert restored.success is True, restored.errors
        assert (await _standing(storage, "/home/ann"))["/home/ann"] == "ann"

    @needs("write", "set_posture", "mkdir")
    async def test_a_mkdir_of_the_callers_own_home_is_the_make(self, storage: GrantsBackend) -> None:
        await _keeping_homes(storage)
        for exist_ok in (False, True):
            await _unmake_home(storage)
            made = await storage.mkdir(path=Path("/home/ann"), exist_ok=exist_ok, authority=ANN)
            assert made.success is True, made.errors
            assert [str(row.path) for row in made.rows] == ["/home/ann"]
            assert await _standing(storage, "/home/ann") == {"/home/ann": "ann"}

    @needs("write", "set_posture", "mkdir", "move", "copy", "restore", "delete", "edit", "grant", "revoke")
    async def test_the_calls_that_make_no_home(self, storage: GrantsBackend) -> None:
        await _keeping_homes(storage)
        assert (await storage.write(entries=[Entry(path=Path("/home/zed/z"), content="z")], authority=ZED)).success
        assert (await storage.mkdir(path=Path("/drop"), authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/drop"), principal="ann", level="read_write", authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/drop/f"), content="f")], authority=ANN)).success
        own = Path("/home/ann")
        refusals = {
            "write": await storage.write(entries=[Entry(path=own, content="x")], authority=ANN),
            "copy": await storage.copy(operations=[ResolvedPair(src=Path("/drop/f"), dest=own)], authority=ANN),
            "move": await storage.move(operations=[ResolvedPair(src=Path("/drop/f"), dest=own)], authority=ANN),
            "edit": await storage.edit(
                path=Path("/home/ann/x"), edits=[EditOperation(old="a", new="b")], authority=ANN
            ),
            "delete": await storage.delete(path=Path("/home/ann/x"), authority=ANN),
        }
        for verb, answer in refusals.items():
            assert _kind(answer) in {ErrorKind.permission_denied, ErrorKind.not_found}, (verb, answer.errors)
        granted = await storage.grant(path=Path("/home/ann/q3"), principal="bob", level="read", authority=ANN)
        assert granted.success is True, granted.errors
        assert (await storage.revoke(path=Path("/home/ann/q3"), principal="bob", authority=ANN)).success
        assert "/home/ann" not in await _standing(storage, "/home")

    @needs("write", "set_posture", "mkdir", "restore", "delete")
    async def test_an_owners_deleted_home_comes_back_by_what_was_beneath_it(
        self, storage: GrantsBackend, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await _keeping_homes(storage)
        assert (await storage.write(entries=[Entry(path=Path("/home/ann/a.md"), content="a")], authority=ANN)).success
        assert (await storage.delete(path=Path("/home/ann"), authority=SYSTEM)).success
        child = await storage.restore(path=Path("/home/ann/a.md"), to=Path("/home/ann/a.md"), authority=ANN)
        assert child.success is True, child.errors
        assert await _standing(storage, "/home/ann") == {"/home/ann": "ann", "/home/ann/a.md": "ann"}
        makes: list[str] = []
        real = homes_module.mkdir_rows

        async def counted(*args: Any, **kwargs: Any) -> Rows[Change]:
            makes.append(str(kwargs["path"]))
            return await real(*args, **kwargs)

        assert (await storage.delete(path=Path("/home/ann"), authority=SYSTEM)).success
        monkeypatch.setattr(homes_module, "mkdir_rows", counted)
        itself = await storage.restore(path=Path("/home/ann"), authority=ANN)
        assert itself.success is True, itself.errors
        assert makes == [], "a restore of the home's own path makes no home: the owner's row comes back as itself"
        assert (await _standing(storage, "/home/ann"))["/home/ann"] == "ann"

    @needs("write", "set_posture", "mkdir")
    async def test_a_seal_that_cannot_be_made_refuses_the_write_and_writes_nothing(
        self, storage: GrantsBackend, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await _keeping_homes(storage)
        database = cast("DatabaseStorage", storage)
        assert (await storage.write(entries=[Entry(path=Path("/home"), content="a file")], authority=SYSTEM)).success
        blocked = await storage.write(entries=[Entry(path=Path("/home/ann/a.md"), content="a")], authority=ANN)
        assert _kind(blocked) == ErrorKind.exists, "the seal's mkdir of /home failed, and its refusal is the answer"
        assert (await storage.delete(path=Path("/home"), authority=SYSTEM)).success

        async def unsealed(**_kwargs: Any) -> Grants:
            return Grants(ops=("set_posture",), errors=[ResultError(kind=ErrorKind.conflict, message="held")])

        monkeypatch.setattr(database, "set_posture", unsealed)
        refused_posture = await storage.write(entries=[Entry(path=Path("/home/ann/a.md"), content="a")], authority=ANN)
        assert _kind(refused_posture) == ErrorKind.conflict

        async def nothing() -> None:
            return None

        monkeypatch.setattr(database, "_seal_home", nothing)
        removed = await storage.write(entries=[Entry(path=Path("/home/ann/a.md"), content="a")], authority=ANN)
        assert _kind(removed) == ErrorKind.unavailable
        assert "/home/ann" not in await _standing(storage, "/home")

    @needs("write", "set_posture", "mkdir", "move", "restore", "delete")
    async def test_a_make_with_no_home_directory_is_refused_by_each_verb(self, storage: GrantsBackend) -> None:
        await _keeping_homes(storage)
        assert (await storage.write(entries=[Entry(path=Path("/home/bob/b"), content="b")], authority=BOB)).success
        assert (await storage.mkdir(path=Path("/drop"), authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/drop"), principal="ann", level="read_write", authority=SYSTEM)).success
        for name in ("m", "r"):
            assert (
                await storage.write(entries=[Entry(path=Path(f"/drop/{name}"), content=name)], authority=ANN)
            ).success
        assert (await storage.delete(path=Path("/drop/r"), authority=ANN)).success
        assert (await storage.delete(path=Path("/home"), authority=SYSTEM)).success
        answers = {
            "write": await storage.write(entries=[Entry(path=Path("/home/ann/a"), content="a")], authority=ANN),
            "mkdir": await storage.mkdir(path=Path("/home/ann/d"), authority=ANN),
            "move": await storage.move(
                operations=[ResolvedPair(src=Path("/drop/m"), dest=Path("/home/ann/m"))], authority=ANN
            ),
            "restore": await storage.restore(path=Path("/drop/r"), to=Path("/home/ann/r"), authority=ANN),
        }
        for verb, answer in answers.items():
            assert _kind(answer) == ErrorKind.not_found, (verb, answer.errors)
        proof = await storage.admits(WriteCall(entries=[Entry(path=Path("/home/ann/a"), content="a")]), authority=ANN)
        assert _kind(proof) == ErrorKind.not_found, "a proof assumes no /home the make could not find"
        assert await _standing(storage, "/home") == {}

    @needs("write", "set_posture", "mkdir", "move", "copy", "restore", "delete")
    async def test_a_proof_beneath_an_unmade_home_answers_as_the_make_and_writes_nothing(
        self, storage: GrantsBackend
    ) -> None:
        await _keeping_homes(storage)
        own = [Entry(path=Path("/home/ann/notes.md"), content="x")]
        statements = recorded_statements(cast("DatabaseStorage", storage))
        unsealed = await storage.admits(WriteCall(entries=own), authority=ANN)
        assert unsealed.success is True, unsealed.errors
        assert not statements.mutations(), "a proof before /home is made writes nothing"
        assert (await storage.write(entries=[Entry(path=Path("/home/bob/b"), content="b")], authority=BOB)).success
        assert (await storage.mkdir(path=Path("/drop"), authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/drop"), principal="ann", level="read_write", authority=SYSTEM)).success
        for name in ("f", "r"):
            assert (
                await storage.write(entries=[Entry(path=Path(f"/drop/{name}"), content=name)], authority=ANN)
            ).success
        assert (await storage.delete(path=Path("/drop/r"), authority=ANN)).success
        statements = recorded_statements(cast("DatabaseStorage", storage))
        admitted = {
            "write": WriteCall(entries=own),
            "mkdir of the home": MkdirCall(path=Path("/home/ann")),
            "mkdir beneath": MkdirCall(path=Path("/home/ann/d")),
            "copy": CopyCall(operations=[ResolvedPair(src=Path("/drop/f"), dest=Path("/home/ann/c"))]),
            "move": MoveCall(operations=[ResolvedPair(src=Path("/drop/f"), dest=Path("/home/ann/m"))]),
            "restore": RestoreCall(path=Path("/drop/r"), to=Path("/home/ann/r")),
        }
        for name, call in admitted.items():
            proof = await storage.admits(call, authority=ANN)
            assert proof.success is True, (name, proof.errors)
        deeper = await storage.admits(
            WriteCall(entries=[Entry(path=Path("/home/ann/a/b.md"), content="x")]), authority=ANN
        )
        assert [error.kind for error in deeper.errors] == [ErrorKind.not_found], "the made home has no a/ in it"
        others = await storage.admits(WriteCall(entries=[Entry(path=Path("/home/cat/x"), content="x")]), authority=ANN)
        bobs = await storage.admits(WriteCall(entries=[Entry(path=Path("/home/bob/c"), content="c")]), authority=BOB)
        assert bobs.success is True, bobs.errors
        assert not statements.mutations(), "a proof writes nothing"
        assert "/home/ann" not in await _standing(storage, "/home")
        actual = await storage.write(entries=[Entry(path=Path("/home/cat/x"), content="x")], authority=ANN)
        assert others.success is False and others.errors == actual.errors

    @asked_again_on(Leg.SECOND_DRIVER, "ten thousand rows are inserted in bulk beside the home")
    @pytest.mark.slow
    @needs("write", "set_posture")
    async def test_ten_thousand_entries_beneath_an_unmade_home_make_one_home(
        self, storage: GrantsBackend, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await _keeping_homes(storage)
        assert (await storage.write(entries=[Entry(path=Path("/home/bob/b"), content="b")], authority=BOB)).success
        makes: list[str] = []
        real = homes_module.mkdir_rows

        async def counted(*args: Any, **kwargs: Any) -> Rows[Change]:
            makes.append(str(kwargs["path"]))
            return await real(*args, **kwargs)

        monkeypatch.setattr(homes_module, "mkdir_rows", counted)
        entries = [Entry(path=Path(f"/home/ann/f{n:05d}.md"), content="x") for n in range(10_000)]
        written = await storage.write(entries=entries, authority=ANN)
        assert written.success is True, written.errors[:3]
        assert makes == ["/home/ann"]
        assert len(await _standing(storage, "/home/ann")) == 10_001


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _keeping_homes(storage: GrantsBackend) -> None:
    """Tell the root storage it keeps homes, and close its root to everyone."""
    cast("DatabaseStorage", storage).keep_homes()
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success


async def _standing(storage: GrantsBackend, path: str) -> dict[str, str | None]:
    """Each live row at or beneath *path*, with its owner."""
    host = cast("DatabaseStorage", storage)._host
    entry = host.tables.entry
    within = (entry.c.path == path) | ((entry.c.path > path + "/") & (entry.c.path < path + "0"))
    read = select(entry.c.path, entry.c.owner_id).where(within, entry.c.deleted_at.is_(None))
    async with host.session_factory() as session:
        return {row.path: row.owner_id for row in await session.execute(read)}


async def _home_postures(storage: GrantsBackend) -> list[str]:
    """The level of every posture row stored at ``/home``."""
    host = cast("DatabaseStorage", storage)._host
    grants = host.tables.grants
    read = select(grants.c.level).where(grants.c.path_prefix == "/home", grants.c.principal_id == EVERYONE_NAME)
    async with host.session_factory() as session:
        return [row.level for row in await session.execute(read)]


async def _unmake_home(storage: GrantsBackend) -> None:
    """Remove ann's home and everything beneath it for good, as the system."""
    if "/home/ann" in await _standing(storage, "/home"):
        assert (await storage.delete(path=Path("/home/ann"), authority=SYSTEM)).success
        destroyed = await storage.destroy(path=Path("/.vfs/trash/home/ann"), authority=SYSTEM)
        assert destroyed.success is True, destroyed.errors


async def _admit_world(storage: GrantsBackend) -> None:
    """The shared world, plus files, trash rows and edges for each admits case, written by the system."""
    await _world(storage)
    seed_entries = [
        Entry(path=Path("/eng/admit/e.md"), content="hello world"),
        Entry(path=Path("/eng/admit/c.md"), content="chmod me"),
        Entry(path=Path("/eng/admit/d.md"), content="delete me"),
        Entry(path=Path("/eng/admit/r.md"), content="restore me"),
        Entry(path=Path("/eng/admit/r2.md"), content="restore two"),
        Entry(path=Path("/eng/admit/es.md"), content="edge src"),
        Entry(path=Path("/eng/admit/et.md"), content="edge tgt"),
        Entry(path=Path("/eng/admit/rs.md"), content="rm src"),
        Entry(path=Path("/eng/admit/rt.md"), content="rm tgt"),
        Entry(path=Path("/eng/admit/ms.md"), content="move src"),
        Entry(path=Path("/eng/admit/cs.md"), content="copy src"),
        Entry(path=Path("/eng/admit/open_x/x.md"), content="destroy me"),
        Entry(path=Path("/open_admit/e.md"), content="hello world"),
        Entry(path=Path("/open_admit/c.md"), content="chmod me"),
        Entry(path=Path("/open_admit/d.md"), content="delete me"),
        Entry(path=Path("/open_admit/r.md"), content="restore me"),
        Entry(path=Path("/open_admit/x.md"), content="destroy me"),
        Entry(path=Path("/open_admit/es.md"), content="edge src"),
        Entry(path=Path("/open_admit/et.md"), content="edge tgt"),
        Entry(path=Path("/open_admit/rs.md"), content="rm src"),
        Entry(path=Path("/open_admit/rt.md"), content="rm tgt"),
        Entry(path=Path("/open_admit/ms.md"), content="move src"),
        Entry(path=Path("/open_admit/cs.md"), content="copy src"),
        Entry(path=Path("/pub/del_vis.md"), content="visible unwritable"),
        Entry(path=Path("/hr/del_hid.md"), content="hidden row"),
    ]
    setup_steps = [
        await storage.write(entries=seed_entries, parents=True, authority=SYSTEM),
        await storage.set_posture(path=Path("/eng/admit/open_x"), posture="read_write", authority=SYSTEM),
        await storage.set_posture(path=Path("/open_admit"), posture="read_write", authority=SYSTEM),
        await storage.delete(path=Path("/eng/admit/r.md"), authority=SYSTEM),
        await storage.delete(path=Path("/eng/admit/r2.md"), authority=SYSTEM),
        await storage.delete(path=Path("/eng/admit/open_x/x.md"), authority=SYSTEM),
        await storage.delete(path=Path("/open_admit/r.md"), authority=SYSTEM),
        await storage.delete(path=Path("/open_admit/x.md"), authority=SYSTEM),
        await storage.delete(path=Path("/pub/del_vis.md"), authority=SYSTEM),
        await storage.delete(path=Path("/hr/del_hid.md"), authority=SYSTEM),
        await storage.mkedge(
            edges=[
                Edge(source=Path("/eng/admit/rs.md"), target=Path("/eng/admit/rt.md"), edge_type="ref"),
                Edge(source=Path("/open_admit/rs.md"), target=Path("/open_admit/rt.md"), edge_type="ref"),
                Edge(source=Path("/eng/admit/es.md"), target=Path("/hr/other.md"), edge_type="ref"),
            ],
            authority=SYSTEM,
        ),
    ]
    for step in setup_steps:
        assert step.success is True, step.errors


async def _admits_agrees(
    storage: GrantsBackend, label: str, op: Op, who: Authority, kwargs: dict[str, Any], *, expect_success: bool
) -> Outcome:
    """Call ``admits`` and then the verb itself, and check that the proof agrees with the verb's answer."""
    proof = await storage.admits(changing_call(op, kwargs), authority=who)
    actual = await getattr(storage, op)(**kwargs, authority=who)
    assert type(proof) is Outcome, label
    assert proof.ops == (op,), label
    assert actual.success is expect_success, (label, actual.errors)
    if actual.success:
        assert proof.success is True and proof.errors == [], (label, proof.errors)
    else:
        assert proof.success is False, (label, actual.errors)
        assert _error_shapes(proof.errors) == _error_shapes(actual.errors), label
    return proof


def _error_shapes(errors: Sequence[ResultError], *, strip_path: bool = False) -> list[tuple[Any, ...]]:
    return [
        (
            err.kind,
            None if strip_path else err.path,
            err.severity,
            err.message if not strip_path else err.message.replace(str(err.path), "<path>"),
            err.retryable,
            None if strip_path else (err.data or {}).get("vfs.target"),
            sorted((err.data or {}).keys()),
        )
        for err in errors
    ]


async def _table_snapshot(storage: GrantsBackend) -> tuple[Any, ...]:
    """Snapshot entries (with labels), grants, group memberships, and revisions."""
    host = getattr(storage, "_host", None)
    if host is None:
        pytest.skip("backend exposes no database tables")
    tables = host.tables
    async with host.session_factory() as session:
        entries = (
            await session.execute(
                select(
                    tables.entry.c.entry_id,
                    tables.entry.c.path,
                    tables.entry.c.version,
                    tables.entry.c.deleted_at,
                    tables.entry.c.everyone_level,
                    tables.entry.c.executable,
                ).order_by(tables.entry.c.id)
            )
        ).all()
        grants = (
            await session.execute(
                select(
                    tables.grants.c.path_prefix,
                    tables.grants.c.principal_id,
                    tables.grants.c.level,
                ).order_by(tables.grants.c.path_prefix, tables.grants.c.principal_id)
            )
        ).all()
        members = (
            await session.execute(
                select(tables.memberships.c.group_id, tables.memberships.c.principal_id).order_by(
                    tables.memberships.c.group_id, tables.memberships.c.principal_id
                )
            )
        ).all()
        meta = (await session.execute(select(tables.meta.c.grant_revision))).all()
        principal_revs = (
            await session.execute(
                select(tables.principal_revisions.c.principal_id, tables.principal_revisions.c.revision).order_by(
                    tables.principal_revisions.c.principal_id
                )
            )
        ).all()
        history = (
            await session.execute(
                select(tables.rights_history).order_by(
                    tables.rights_history.c.revision, tables.rights_history.c.ordinal
                )
            )
        ).all()
        history_subjects = (
            await session.execute(
                select(tables.rights_history_subjects).order_by(
                    tables.rights_history_subjects.c.revision,
                    tables.rights_history_subjects.c.ordinal,
                    tables.rights_history_subjects.c.principal_id,
                )
            )
        ).all()
    return (
        [tuple(r) for r in entries],
        [tuple(r) for r in grants],
        [tuple(r) for r in members],
        [tuple(r) for r in meta],
        [tuple(r) for r in principal_revs],
        [tuple(r) for r in history],
        [tuple(r) for r in history_subjects],
    )


async def _rights_history_rows(storage: GrantsBackend) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Every row of ``vfs_rights_history`` and ``vfs_rights_history_subjects``, in key order."""
    host = getattr(storage, "_host", None)
    assert host is not None
    h, s = host.tables.rights_history, host.tables.rights_history_subjects
    async with host.session_factory() as session:
        rows = (await session.execute(select(h).order_by(h.c.revision, h.c.ordinal))).mappings().all()
        subs = (await session.execute(select(s).order_by(s.c.revision, s.c.ordinal, s.c.principal_id))).mappings().all()
    return [dict(r) for r in rows], [dict(r) for r in subs]


async def _grant_table_rows(storage: GrantsBackend) -> dict[tuple[str, str], dict[str, Any]]:
    """Every non-surrogate column of ``vfs_grants``, keyed by ``(principal_id, path_prefix)``."""
    host = getattr(storage, "_host", None)
    assert host is not None
    g = host.tables.grants
    cols = (g.c.principal_id, g.c.path_prefix, g.c.level, g.c.granted_by, g.c.granted_at, g.c.revision)
    async with host.session_factory() as session:
        rows = (await session.execute(select(*cols))).mappings().all()
    return {(r["principal_id"], r["path_prefix"]): dict(r) for r in rows}


async def _membership_table_rows(storage: GrantsBackend) -> dict[tuple[str, str], dict[str, Any]]:
    """Every column of ``vfs_memberships``, keyed by ``(principal_id, group_id)``."""
    host = getattr(storage, "_host", None)
    assert host is not None
    m = host.tables.memberships
    async with host.session_factory() as session:
        rows = (await session.execute(select(m))).mappings().all()
    return {(r["principal_id"], r["group_id"]): dict(r) for r in rows}


async def _labels(storage: GrantsBackend) -> dict[str, int]:
    """Every stored row's label, read off the database backend's own table."""
    host = getattr(storage, "_host", None)
    if host is None:
        pytest.skip("backend stores no everyone level")
    entry = host.tables.entry
    async with host.session_factory() as session:
        rows = (await session.execute(select(entry.c.path, entry.c.everyone_level))).all()
    return {row.path: row.everyone_level for row in rows}


async def _holed_world(storage: GrantsBackend) -> None:
    """The world plus an open /open over a private /open/closed holding one file."""
    await _world(storage)
    steps = [
        await storage.write(entries=[Entry(path=Path("/open/closed/k.md"), content="x")], parents=True),
        await storage.set_posture(path=Path("/open"), posture="read_write", authority=SYSTEM),
        await storage.set_posture(path=Path("/open/closed"), posture="none", authority=SYSTEM),
    ]
    for step in steps:
        assert step.success is True, step.errors


@contextmanager
def _grants_selects(storage: GrantsBackend) -> Generator[list[str]]:
    """The ``SELECT`` statements naming the grants table, issued while the block runs."""
    host = getattr(storage, "_host", None)
    if host is None:
        pytest.skip("backend issues no SQL")
    seen: list[str] = []

    def listen(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
        del conn, cursor, args
        text = statement.lower()
        if text.lstrip().startswith("select") and "vfs_grants" in text:
            seen.append(text)

    engine = host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", listen)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", listen)


def _hole_reads(statements: list[str]) -> int:
    """The paged reads of the everyone rows beneath a path, among *statements*."""
    return sum(1 for text in statements if "order by" in text and "path_prefix >" in text)


def _granted(result: Grants) -> tuple[Grant, ...]:
    """The grants a grant verb answered with."""
    rows = result.grants
    assert isinstance(rows, tuple), result
    return rows


async def _hold_posture(host: Any, path: str, level: GrantLevel) -> None:
    """Write the ``*`` row at *path* and mark its relabel pending, without rewriting a label.

    The revision bumps, so the in-flight compile replaces any cached one;
    the subtree's labels stay stale until :func:`_drain_relabels` runs.
    """
    grants = host.tables.grants
    async with host.session_factory() as session, session.begin():
        await begin_as_writer(session)
        revision = await bump_revision(session, host.tables)
        key = and_(grants.c.principal_id == EVERYONE_NAME, grants.c.path_prefix == path)
        updated = await session.execute(update(grants).where(key).values(level=level, revision=revision))
        if updated.rowcount == 0:
            await session.execute(
                insert(grants).values(
                    principal_id=EVERYONE_NAME,
                    path_prefix=path,
                    level=level,
                    granted_by="system",
                    granted_at=datetime.now(UTC),
                    revision=revision,
                )
            )
        await mark_relabel(session, host.tables, path, revision)


async def _drain_relabels(host: Any) -> None:
    """Run every pending relabel to its end, one chunk per transaction."""
    relabeller = Relabeller(host.tables, host.profile, host.membership_budget)
    while True:
        async with host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            if await relabeller.step(session) is None:
                return


def _recompiles(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    """The subject sets the resolver compiles from here on, in order — one entry per rights-cache miss."""
    compiled: list[tuple[str, ...]] = []
    real = rights.resolve_rungs

    def counting(
        closures: Mapping[str, frozenset[str]], rows: Sequence[GrantRow], **kw: Any
    ) -> dict[GrantLevel, Rights]:
        compiled.append(tuple(sorted(closures)))
        return real(closures, rows, **kw)

    monkeypatch.setattr(rights, "resolve_rungs", counting)
    return compiled


def _ladder() -> list[Entry]:
    """bob's plants: one probe file, and each ladder word in exactly *k* files."""
    plants = [Entry(path=Path("/pub/bob/probe.md"), content=f"plain words\n{PROBE}")]
    for k in LADDER:
        plants += [Entry(path=Path(f"/pub/bob/ladder{k}_{n}.md"), content=f"plain words\nzqx{k}vk") for n in range(k)]
    return plants


def _scores(result: Ranking) -> list[tuple[str, float]]:
    assert result.success is True, result.errors
    return [(str(o.path), o.score) for o in result.rows]


def _n_docs(result: Ranking) -> int:
    """The visible document count a partial caller's search exported."""
    assert result.success is True, result.errors
    n_docs = (result.lexical_stats or {})["n_docs"]
    assert isinstance(n_docs, int)
    return n_docs


async def _scan_tier_world(storage: GrantsBackend, monkeypatch: pytest.MonkeyPatch) -> None:
    """The world rebuilt, both verbs' scan tier cut at :data:`SCAN_TIER_CUT`, and bob's two dirty files written.

    The dirty bodies hold a word no indexed file holds, so the index side
    nominates nothing and the scan tier alone answers.
    """
    await _world(storage)
    assert (await _rebuilder(storage).rebuild()).success is True
    monkeypatch.setattr(search_module, "SCAN_TIER_BUDGET", SCAN_TIER_CUT)
    monkeypatch.setattr(grep_module, "SCAN_TIER_BUDGET", SCAN_TIER_CUT)
    fresh = [Entry(path=Path(path), content="quarantine fresh") for path in SCAN_TIER_FRESH]
    assert (await storage.write(entries=fresh, authority=SYSTEM)).success is True


async def _write_binaries(storage: GrantsBackend, paths: Sequence[str]) -> None:
    """Bytes no renderer claims, each distinct, written as the system actor: every row stays pending."""
    entries = [Entry(path=Path(path), data=b"\x00\x01 opaque " + path.encode()) for path in paths]
    assert (await storage.write(entries=entries, authority=SYSTEM)).success is True


async def _pending_answer(storage: GrantsBackend, authority: Authority) -> tuple[Any, ...]:
    """A search of the world's word as *authority*: paths and scores, every error whole, the pending counts."""
    result = await storage.search(query="lantern", authority=authority)
    assert result.success is True, result.errors
    pending = [e.data for e in result.errors if (e.data or {}).get("reason") == "pending_rendering"]
    return (
        [(str(o.path), o.score) for o in result.rows],
        [(e.kind, e.message, e.data, e.retryable) for e in result.errors],
        pending,
    )


async def _scan_tier_answers(storage: GrantsBackend) -> list[tuple[Any, ...]]:
    """bob's search and grep of the dirty bodies' word: paths, order, scores and counts, and every error whole."""
    searched = await storage.search(query="quarantine", authority=BOB)
    grepped = await storage.grep(pattern="quarantine", authority=BOB)
    answers: list[tuple[Outcome, list[tuple[str, float | None]]]] = [
        (searched, [(str(o.path), o.score) for o in searched.rows]),
        (grepped, [(str(o.path), o.count) for o in grepped.rows]),
    ]
    for answer, _facts in answers:
        assert answer.success is True, answer.errors
    return [(facts, [(e.kind, e.severity, e.data, e.message) for e in answer.errors]) for answer, facts in answers]


def _rebuilder(storage: GrantsBackend) -> SupportsRebuild:
    if not isinstance(storage, SupportsRebuild):
        pytest.skip("backend does not expose rebuild")
    return storage
