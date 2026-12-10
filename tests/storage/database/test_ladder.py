"""The ladder's three new rungs through the verbs — ``list``, ``add``, ``contribute``.

The road baseline is the regression pin: every line a caller saw under
the three-rung ladder is unchanged, and a ``list`` grant adds bare rows
exactly where it names them. Then the verb matrices, one row per entry
of the verb-to-rung table, as a named user, as a set of two, and as
anonymous; the search verbs over ``list`` rows; ``rmedge``'s per-row
record on a hidden target; the anonymous gate judged at the addressed
path; and the aliased compiles.
"""

from __future__ import annotations

from datetime import UTC, datetime
from itertools import pairwise
from typing import TYPE_CHECKING, Any, TypeVar

import pytest
from sqlalchemy import event, update

from tests.support.database_helpers import begin_as_writer
from tests.support.statements import is_statistics_statement
from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry, EntryRow
from vfs.models.rows import build_vfs_tables
from vfs.paths import Path
from vfs.results import ErrorKind, Rows, Severity
from vfs.storage import ResolvedPair
from vfs.storage.backends.database.dialects import SQLITE
from vfs.storage.backends.database.rights import Resolution, Visibility, weight
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.grants import GRANTABLE_LEVELS, GrantRow, resolve
from vfs.storage.replace import EditOperation
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from vfs.models import Change, EdgeChange
    from vfs.results import Outcome
    from vfs.storage.grants import GrantLevel

E = TypeVar("E", bound=EntryRow)

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))
CAROL = Authority.of(Principal("carol"))
ANON = Authority.anonymous()
PAIR = Authority.on_behalf_of({Principal("ann"), Principal("bob")}, actor=Principal("bot", kind="service"))

BARE = frozenset({"path", "kind"})

# The road baseline world: ann reads one deep file in a mount everyone holds nothing on.
BASELINE = {
    "/projects/alpha/notes.md": "alpha notes",
    "/projects/alpha/other.md": "alpha other",
    "/projects/beta/secret.md": "beta secret",
    "/pub/readme.md": "public readme",
}


@pytest.fixture
async def storage() -> AsyncIterator[InMemoryStorage]:
    storage = InMemoryStorage()
    yield storage
    await storage.close()


def _kind(result: Outcome) -> ErrorKind | str:
    assert result.success is False, result
    return result.errors[0].kind


def _paths(result: Rows[E]) -> list[str]:
    assert result.success is True, result.errors
    return [str(row.path) for row in result.rows]


def _shown(result: Rows[E]) -> dict[str, frozenset[str]]:
    assert result.success is True, result.errors
    return {str(row.path): row.populated for row in result.rows}


async def _seed(storage: InMemoryStorage, files: dict[str, str], root: GrantLevel = "none") -> None:
    entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/"), posture=root, authority=SYSTEM)).success is True


async def _grant(storage: InMemoryStorage, path: str, principal: str, level: GrantLevel) -> None:
    result = await storage.grant(path=Path(path), principal=principal, level=level, authority=SYSTEM)
    assert result.success is True, result.errors


async def _write(storage: InMemoryStorage, path: str, who: Authority, body: str = "x", **kw: Any) -> Rows[Change]:
    return await storage.write(entries=[Entry(path=Path(path), content=body)], authority=who, **kw)


async def _edit(storage: InMemoryStorage, path: str, who: Authority) -> Rows[Change]:
    return await storage.edit(path=Path(path), edits=[EditOperation("x", "y")], authority=who)


# ---------------------------------------------------------------------------
# The road baseline — unchanged, then a list grant
# ---------------------------------------------------------------------------


async def test_the_road_baseline_is_unchanged_line_for_line(storage: InMemoryStorage) -> None:
    await _seed(storage, BASELINE)
    await _grant(storage, "/projects/alpha/notes.md", "ann", "read")
    assert _shown(await storage.ls(path=Path("/"), authority=ANN)) == {"/projects": BARE}
    assert _shown(await storage.ls(path=Path("/projects"), authority=ANN)) == {"/projects/alpha": BARE}
    listed = _shown(await storage.ls(path=Path("/projects/alpha"), authority=ANN))
    assert set(listed) == {"/projects/alpha/notes.md"} and listed["/projects/alpha/notes.md"] > BARE
    tree = _shown(await storage.tree(path=Path("/"), authority=ANN))
    assert tree["/projects"] == tree["/projects/alpha"] == BARE and tree["/projects/alpha/notes.md"] > BARE
    assert set(tree) == {"/projects", "/projects/alpha", "/projects/alpha/notes.md"}
    assert _shown(await storage.stat(path=Path("/projects"), authority=ANN)) == {"/projects": BARE}
    hidden = await storage.stat(path=Path("/projects/beta"), authority=ANN)
    absent = await storage.stat(path=Path("/projects/gamma"), authority=ANN)
    assert _kind(hidden) == _kind(absent) == ErrorKind.not_found
    assert hidden.errors[0].model_dump(exclude={"path"}) == absent.errors[0].model_dump(exclude={"path"})
    assert _kind(await storage.stat(path=Path("/projects/alpha/other.md"), authority=ANN)) == ErrorKind.not_found
    assert _kind(await storage.read(path=Path("/projects"), authority=ANN)) == ErrorKind.wrong_kind
    assert _paths(await storage.glob(patterns=("/**",), authority=ANN)) == [
        "/projects",
        "/projects/alpha",
        "/projects/alpha/notes.md",
    ]
    assert _paths(await storage.grep(pattern="alpha", allow_scan=True, authority=ANN)) == ["/projects/alpha/notes.md"]
    assert _kind(await storage.mkdir(path=Path("/projects/gamma"), authority=ANN)) == ErrorKind.permission_denied
    assert _kind(await _write(storage, "/projects/alpha/notes.md", ANN)) == ErrorKind.permission_denied


async def test_a_list_grant_adds_exactly_the_bare_rows_it_names(storage: InMemoryStorage) -> None:
    await _seed(storage, BASELINE)
    await _grant(storage, "/projects/alpha/notes.md", "ann", "read")
    await _grant(storage, "/projects/beta", "ann", "list")
    tree = _shown(await storage.tree(path=Path("/"), authority=ANN))
    assert set(tree) == {
        "/projects",
        "/projects/alpha",
        "/projects/alpha/notes.md",
        "/projects/beta",
        "/projects/beta/secret.md",
    }
    assert tree["/projects/beta"] == tree["/projects/beta/secret.md"] == BARE
    assert _shown(await storage.stat(path=Path("/projects/beta/secret.md"), authority=ANN)) == {
        "/projects/beta/secret.md": BARE
    }
    # A list row is visible, so reading it is refused, not absent; a hidden sibling stays absent.
    assert (
        _kind(await storage.read(path=Path("/projects/beta/secret.md"), authority=ANN)) == ErrorKind.permission_denied
    )
    assert _kind(await storage.read(path=Path("/projects/alpha/other.md"), authority=ANN)) == ErrorKind.not_found
    assert _paths(await storage.grep(pattern="secret", allow_scan=True, authority=ANN)) == []


async def test_a_deleted_list_row_carries_the_hint_on_the_live_side(storage: InMemoryStorage) -> None:
    await _seed(storage, BASELINE)
    await _grant(storage, "/projects/beta", "ann", "list")
    await _grant(storage, "/pub", "ann", "read")
    assert (await storage.delete(path=Path("/projects/beta/secret.md"), authority=SYSTEM)).success is True
    assert (await storage.delete(path=Path("/pub/readme.md"), authority=SYSTEM)).success is True
    # The hint is judged at list: a caller who may name the deleted row hears that it lies there.
    listed = await storage.stat(path=Path("/projects/beta/secret.md"), authority=ANN)
    assert _kind(listed) == ErrorKind.not_found and "vfs.deleted_at" in (listed.errors[0].data or {})
    hinted = await storage.stat(path=Path("/pub/readme.md"), authority=ANN)
    assert _kind(hinted) == ErrorKind.not_found and "vfs.deleted_at" in (hinted.errors[0].data or {})
    # In the trash view the list tombstone shows bare: no deleted_at.
    viewed = _shown(await storage.ls(path=Path("/.vfs/trash"), authority=ANN))
    assert viewed["/.vfs/trash/projects/beta/secret.md"] == BARE
    assert "deleted_at" in viewed["/.vfs/trash/pub/readme.md"]


# ---------------------------------------------------------------------------
# The verb matrices — add and contribute, as a user, a set, anonymous
# ---------------------------------------------------------------------------


async def _inbox(storage: InMemoryStorage, level: GrantLevel, *who: str) -> None:
    """``/inbox`` with carol's row in it, granted at *level* to each of *who*; the mount otherwise closed."""
    await _seed(storage, {"/inbox/carol.md": "x", "/elsewhere.md": "x"})
    await _grant(storage, "/inbox", "carol", "read_write")
    for principal in who:
        await _grant(storage, "/inbox", principal, level)


@pytest.mark.parametrize("who", [BOB, PAIR], ids=["user", "set"])
async def test_add_creates_and_alters_only_its_own_rows(storage: InMemoryStorage, who: Authority) -> None:
    await _inbox(storage, "add", "ann", "bob")
    assert (await _write(storage, "/inbox/mine.md", who)).success is True
    assert (await storage.mkdir(path=Path("/inbox/sub"), authority=who)).success is True
    # Another's row: readable, never altered.
    assert (await storage.read(path=Path("/inbox/carol.md"), authority=who)).success is True
    assert _kind(await _write(storage, "/inbox/carol.md", who)) == ErrorKind.permission_denied
    assert _kind(await _edit(storage, "/inbox/carol.md", who)) == ErrorKind.permission_denied
    assert _kind(await storage.delete(path=Path("/inbox/carol.md"), authority=who)) == ErrorKind.permission_denied
    moved = [ResolvedPair(Path("/inbox/carol.md"), Path("/inbox/moved.md"))]
    assert _kind(await storage.move(operations=moved, authority=who)) == ErrorKind.permission_denied
    # A set of two owns nothing it makes; a lone subject does, and alters it by the floor.
    if who is not BOB:
        assert _kind(await _write(storage, "/inbox/mine.md", who, "y")) == ErrorKind.permission_denied
        assert _kind(await storage.delete(path=Path("/inbox/mine.md"), authority=who)) == ErrorKind.permission_denied
        return
    assert (await _write(storage, "/inbox/mine.md", who, "y")).success is True
    assert (await storage.edit(path=Path("/inbox/mine.md"), edits=[EditOperation("y", "z")], authority=who)).success
    assert (await storage.delete(path=Path("/inbox/mine.md"), authority=who)).success is True
    assert (await storage.restore(path=Path("/inbox/mine.md"), authority=who)).success is True
    assert (await storage.delete(path=Path("/inbox/mine.md"), authority=who)).success is True


@pytest.mark.parametrize("who", [BOB, PAIR], ids=["user", "set"])
async def test_add_hears_exists_from_a_create_only_write_over_anothers_row(
    storage: InMemoryStorage, who: Authority
) -> None:
    await _inbox(storage, "add", "ann", "bob")
    stored = (await storage.stat(path=Path("/inbox/carol.md"), authority=SYSTEM)).rows[0]
    refused = await _write(storage, "/inbox/carol.md", who, if_absent=True)
    # The true answer, and what is there: add reads the row, and a create-only write replaces nothing.
    (error,) = refused.errors
    named = {"kind": "file", "version": 1, "content_hash": stored.content_hash, "vid": stored.vid}
    assert (error.kind, error.data) == (ErrorKind.exists, named)
    assert _kind(await _write(storage, "/inbox/carol.md", who)) == ErrorKind.permission_denied
    # Another's deleted row holds no name: a create-only write there makes a new file, judged at add.
    assert (await storage.delete(path=Path("/inbox/carol.md"), authority=CAROL)).success is True
    made = await _write(storage, "/inbox/carol.md", who, if_absent=True)
    assert [row.status for row in made.rows] == ["created"]


@pytest.mark.parametrize("who", [BOB, PAIR], ids=["user", "set"])
async def test_a_call_of_marked_entries_alone_is_judged_at_add(storage: InMemoryStorage, who: Authority) -> None:
    """Mutation guarded: a rung chosen by the first entry's mark, which lets a plain entry land at add."""
    await _inbox(storage, "add", "ann", "bob")
    fresh = [Entry(path=Path(path), content="x") for path in ("/inbox/mine.md", "/inbox/also.md")]
    marks = dict.fromkeys((entry.path for entry in fresh), ABSENT)
    assert (await storage.write(entries=fresh, if_vids=marks, authority=who)).success is True
    stored = (await storage.stat(path=Path("/inbox/carol.md"), authority=SYSTEM)).rows[0]
    over = await _write(storage, "/inbox/carol.md", who, if_vids={Path("/inbox/carol.md"): ABSENT})
    named = {"kind": "file", "version": stored.version, "content_hash": stored.content_hash, "vid": stored.vid}
    assert [(error.kind, error.data) for error in over.errors] == [(ErrorKind.exists, named)]
    # One plain entry over another's row makes the call the verb's own, judged at contribute.
    mixed = [Entry(path=Path("/inbox/new.md"), content="x"), Entry(path=Path("/inbox/carol.md"), content="y")]
    plain = await storage.write(entries=mixed, if_vids={Path("/inbox/new.md"): ABSENT}, authority=who)
    assert _kind(plain) == ErrorKind.permission_denied


@pytest.mark.parametrize("who", [BOB, PAIR], ids=["user", "set"])
async def test_add_appends_to_anothers_row_and_replaces_none(storage: InMemoryStorage, who: Authority) -> None:
    await _inbox(storage, "add", "ann", "bob")
    grown = await _write(storage, "/inbox/carol.md", who, " and more", append=True)
    assert grown.success is True, grown.errors
    assert (await storage.read(path=Path("/inbox/carol.md"), authority=CAROL)).rows[0].content == "x and more"
    # Adding to the end removes nothing. Replacing the body still needs contribute.
    assert _kind(await _write(storage, "/inbox/carol.md", who)) == ErrorKind.permission_denied
    # Another's deleted row holds no name: an append there makes a new file of the tail.
    assert (await storage.delete(path=Path("/inbox/carol.md"), authority=CAROL)).success is True
    made = await _write(storage, "/inbox/carol.md", who, append=True)
    assert [row.status for row in made.rows] == ["created"]


async def test_a_list_holder_cannot_append(storage: InMemoryStorage) -> None:
    await _inbox(storage, "list", "bob")
    assert _kind(await _write(storage, "/inbox/carol.md", BOB, append=True)) == ErrorKind.permission_denied
    assert (await storage.read(path=Path("/inbox/carol.md"), authority=CAROL)).rows[0].content == "x"


async def test_a_create_only_write_over_a_row_tells_a_list_holder_nothing(storage: InMemoryStorage) -> None:
    await _inbox(storage, "list", "bob")
    refused = await _write(storage, "/inbox/carol.md", BOB, if_absent=True)
    (error,) = refused.errors
    assert error.kind == ErrorKind.permission_denied
    assert not {"version", "content_hash"} & set(error.data or {})


@pytest.mark.parametrize("who", [BOB, PAIR], ids=["user", "set"])
async def test_contribute_edits_anyones_row_and_trashes_only_its_own(storage: InMemoryStorage, who: Authority) -> None:
    await _inbox(storage, "contribute", "ann", "bob")
    assert (await _write(storage, "/inbox/carol.md", who, "theirs, overwritten")).success is True
    edited = await storage.edit(path=Path("/inbox/carol.md"), edits=[EditOperation("theirs", "ours")], authority=who)
    assert edited.success is True
    # The row stays carol's: a contribution never turns into the right to trash or move it.
    assert _kind(await storage.delete(path=Path("/inbox/carol.md"), authority=who)) == ErrorKind.permission_denied
    moved = [ResolvedPair(Path("/inbox/carol.md"), Path("/inbox/moved.md"))]
    assert _kind(await storage.move(operations=moved, authority=who)) == ErrorKind.permission_denied
    assert (await storage.delete(path=Path("/inbox/carol.md"), authority=CAROL)).success is True
    # Another's deleted row: restoring it needs read_write, which contribute lacks; a write beside it is a create.
    assert _kind(await storage.restore(path=Path("/inbox/carol.md"), authority=who)) == ErrorKind.permission_denied
    assert [row.status for row in (await _write(storage, "/inbox/carol.md", who)).rows] == ["created"]
    # Its own rows a lone subject trashes and restores by the floor; a set owns none.
    assert (await _write(storage, "/inbox/mine.md", who)).success is True
    trashed = await storage.delete(path=Path("/inbox/mine.md"), authority=who)
    assert trashed.success is (who is BOB)
    if who is BOB:
        assert (await storage.restore(path=Path("/inbox/mine.md"), authority=who)).success is True


async def test_read_write_writes_a_new_file_beside_anothers_deleted_row(storage: InMemoryStorage) -> None:
    await _inbox(storage, "read_write", "bob")
    assert (await storage.delete(path=Path("/inbox/carol.md"), authority=CAROL)).success is True
    assert (await _write(storage, "/inbox/carol.md", BOB)).success is True
    assert (await storage.read(path=Path("/inbox/carol.md"), authority=BOB)).success is True


async def test_a_set_holds_a_members_floor_where_every_other_member_holds_the_rung(
    storage: InMemoryStorage,
) -> None:
    # ann holds contribute by grant and bob add: the pair edits bob's own rows at
    # contribute (ann by grant, bob by the floor), nobody else's, and trashes
    # none — ann holds no read_write there to pair with bob's floor.
    await _inbox(storage, "add", "bob")
    await _grant(storage, "/inbox", "ann", "contribute")
    assert (await _write(storage, "/inbox/bob.md", BOB)).success is True
    assert (await _write(storage, "/inbox/bob.md", PAIR, "edited by the pair")).success is True
    assert _kind(await _write(storage, "/inbox/carol.md", PAIR)) == ErrorKind.permission_denied
    assert _kind(await storage.delete(path=Path("/inbox/bob.md"), authority=PAIR)) == ErrorKind.permission_denied
    await _grant(storage, "/inbox", "ann", "read_write")
    assert (await storage.delete(path=Path("/inbox/bob.md"), authority=PAIR)).success is True


@pytest.mark.parametrize("posture", ["add", "contribute"])
async def test_anonymous_creates_under_an_add_posture_and_alters_nothing(
    storage: InMemoryStorage, posture: GrantLevel
) -> None:
    await _seed(storage, {"/inbox/carol.md": "x"})
    assert (await storage.set_posture(path=Path("/inbox"), posture=posture, authority=SYSTEM)).success is True
    assert (await _write(storage, "/inbox/anon.md", ANON)).success is True
    assert (await storage.read(path=Path("/inbox/anon.md"), authority=ANON)).success is True
    # Anonymous owns nothing, so it never alters or trashes its own creation.
    assert _kind(await storage.delete(path=Path("/inbox/anon.md"), authority=ANON)) == ErrorKind.unauthenticated
    assert _kind(await storage.delete(path=Path("/inbox/carol.md"), authority=ANON)) == ErrorKind.unauthenticated
    overwrite = await _write(storage, "/inbox/carol.md", ANON, "y")
    assert (overwrite.success is True) is (posture == "contribute")
    if posture == "add":
        assert _kind(overwrite) == ErrorKind.unauthenticated
        assert _kind(await _write(storage, "/inbox/anon.md", ANON, "y")) == ErrorKind.unauthenticated


async def test_copy_from_a_list_source_is_denied_file_and_directory_alike(storage: InMemoryStorage) -> None:
    await _seed(storage, {"/team/plan.md": "x", "/team/sub/x.md": "x"})
    await _grant(storage, "/team", "bob", "list")
    await _grant(storage, "/mine", "bob", "add")
    assert (await storage.mkdir(path=Path("/mine"), authority=SYSTEM)).success is True
    file = [ResolvedPair(Path("/team/plan.md"), Path("/mine/plan.md"))]
    tree = [ResolvedPair(Path("/team/sub"), Path("/mine/sub"))]
    assert _kind(await storage.copy(operations=file, authority=BOB)) == ErrorKind.permission_denied
    assert _kind(await storage.copy(operations=tree, authority=BOB)) == ErrorKind.permission_denied
    assert _kind(await storage.read(path=Path("/mine/plan.md"), authority=BOB)) == ErrorKind.not_found
    # A readable source copies, and the copy is bob's.
    await _grant(storage, "/team/plan.md", "bob", "read")
    assert (await storage.copy(operations=file, authority=BOB)).success is True
    assert (await _write(storage, "/mine/plan.md", BOB, "mine now")).success is True


async def test_mkdir_on_a_list_directory_is_denied_with_or_without_exist_ok(storage: InMemoryStorage) -> None:
    await _seed(storage, {"/team/plan.md": "x"})
    await _grant(storage, "/team", "bob", "list")
    assert _kind(await storage.mkdir(path=Path("/team"), authority=BOB)) == ErrorKind.permission_denied
    assert _kind(await storage.mkdir(path=Path("/team"), exist_ok=True, authority=BOB)) == ErrorKind.permission_denied
    assert _kind(await storage.mkdir(path=Path("/team/new"), authority=BOB)) == ErrorKind.permission_denied
    assert _kind(await _write(storage, "/team/plan.md", BOB, if_absent=True)) == ErrorKind.permission_denied


async def test_mkedge_passes_a_list_target_and_a_road_directory(storage: InMemoryStorage) -> None:
    await _seed(storage, {"/mine/note.md": "x", "/team/plan.md": "x", "/deep/dir/file.md": "x", "/hidden.md": "x"})
    await _grant(storage, "/mine", "bob", "read_write")
    await _grant(storage, "/team", "bob", "list")
    await _grant(storage, "/deep/dir/file.md", "bob", "read")
    edges = [
        Edge(source=Path("/mine/note.md"), target=Path("/team/plan.md"), edge_type="cites"),
        Edge(source=Path("/mine/note.md"), target=Path("/deep/dir"), edge_type="in"),
    ]
    assert (await storage.mkedge(edges=edges, authority=BOB)).success is True
    hidden = [Edge(source=Path("/mine/note.md"), target=Path("/hidden.md"), edge_type="cites")]
    assert _kind(await storage.mkedge(edges=hidden, authority=BOB)) == ErrorKind.not_found
    # The source needs contribute or own: bob owns nothing under /team and holds list there.
    reverse = [Edge(source=Path("/team/plan.md"), target=Path("/mine/note.md"), edge_type="cites")]
    assert _kind(await storage.mkedge(edges=reverse, authority=BOB)) == ErrorKind.permission_denied


async def test_grants_on_a_list_path_is_not_found(storage: InMemoryStorage) -> None:
    await _seed(storage, {"/team/plan.md": "x", "/pub/readme.md": "x"})
    await _grant(storage, "/team", "bob", "list")
    await _grant(storage, "/pub", "bob", "read")
    assert _kind(await storage.grants(path=Path("/team"), authority=BOB)) == ErrorKind.not_found
    assert (await storage.grants(path=Path("/pub"), authority=BOB)).success is True


async def test_a_grant_takes_every_rung_but_none(storage: InMemoryStorage) -> None:
    await _seed(storage, {"/d/f.md": "x"})
    for level in GRANTABLE_LEVELS:
        assert (await storage.grant(path=Path("/d"), principal="bob", level=level, authority=SYSTEM)).success is True
    refused = await storage.grant(path=Path("/d"), principal="bob", level="none", authority=SYSTEM)  # type: ignore[arg-type]
    assert (
        _kind(refused) == ErrorKind.invalid
        and "'list', 'read', 'add', 'contribute', 'read_write'" in refused.errors[0].message
    )


# ---------------------------------------------------------------------------
# The search verbs over list rows
# ---------------------------------------------------------------------------


async def test_glob_and_tree_name_list_rows_bare_and_grep_and_search_never_search_them(
    storage: InMemoryStorage,
) -> None:
    await _seed(
        storage, {"/team/plan.md": "lantern plan", "/team/notes.txt": "lantern notes", "/pub/faq.md": "lantern faq"}
    )
    await _grant(storage, "/team", "bob", "list")
    await _grant(storage, "/pub", "bob", "read")
    assert (await storage.rebuild()).success is True
    globbed = _shown(await storage.glob(patterns=("/**",), kind="file", ext=("md",), authority=BOB))
    assert set(globbed) == {"/team/plan.md", "/pub/faq.md"}
    assert globbed["/team/plan.md"] == BARE and globbed["/pub/faq.md"] > BARE
    tree = _shown(await storage.tree(path=Path("/team"), authority=BOB))
    assert set(tree) == {"/team/plan.md", "/team/notes.txt"} and set(tree.values()) == {BARE}
    grepped = await storage.grep(pattern="lantern", allow_scan=True, authority=BOB)
    assert _paths(grepped) == ["/pub/faq.md"] and grepped.errors == []
    searched = await storage.search(query="lantern", authority=BOB)
    assert _paths(searched) == ["/pub/faq.md"]
    stats = searched.lexical_stats or {}
    assert stats["n_docs"] == 1 and stats["terms"]["lantern"]["df"] == 1


async def test_ls_of_a_list_file_and_of_a_list_directory(storage: InMemoryStorage) -> None:
    await _seed(storage, {"/team/plan.md": "x", "/team/sub/deep.md": "x", "/team/other.md": "x"})
    await _grant(storage, "/team/plan.md", "bob", "list")
    await _grant(storage, "/team/sub", "bob", "list")
    await _grant(storage, "/team/sub/deep.md", "bob", "read")
    assert _shown(await storage.ls(path=Path("/team/plan.md"), authority=BOB)) == {"/team/plan.md": BARE}
    listed = _shown(await storage.ls(path=Path("/team"), authority=BOB))
    assert listed == {"/team/plan.md": BARE, "/team/sub": BARE}
    deep = _shown(await storage.ls(path=Path("/team/sub"), authority=BOB))
    assert set(deep) == {"/team/sub/deep.md"} and deep["/team/sub/deep.md"] > BARE


# ---------------------------------------------------------------------------
# rmedge — a hidden target answers as an absent one
# ---------------------------------------------------------------------------


async def test_rmedge_answers_a_hidden_target_exactly_as_an_absent_one(storage: InMemoryStorage) -> None:
    await _seed(storage, {"/priv/deep/d.md": "x", "/priv/secret.md": "x", "/pub/readme.md": "x"})
    await _grant(storage, "/priv/deep/d.md", "bob", "read_write")
    await _grant(storage, "/pub", "bob", "read")
    source = Path("/priv/deep/d.md")
    hidden = Edge(source=source, target=Path("/priv/secret.md"), edge_type="cites")
    absent = Edge(source=source, target=Path("/priv/nope.md"), edge_type="cites")
    good = Edge(source=source, target=Path("/pub/readme.md"), edge_type="cites")
    assert (await storage.mkedge(edges=[hidden, good], authority=SYSTEM)).success is True

    def record(result: Rows[EdgeChange]) -> list[dict[str, Any]]:
        assert result.success is True and result.rows == ()
        dumped = [error.model_dump() for error in result.errors]
        for entry in dumped:
            entry["data"] = {key: value for key, value in (entry["data"] or {}).items() if key != "vfs.target"}
        return dumped

    for_hidden = await storage.rmedge(edges=[hidden], authority=BOB)
    for_absent = await storage.rmedge(edges=[absent], authority=BOB)
    assert record(for_hidden) == record(for_absent)
    assert for_hidden.errors[0].severity is Severity.warning and for_hidden.errors[0].kind is ErrorKind.not_found
    assert str(for_hidden.errors[0].path) == str(source)
    assert (for_hidden.errors[0].data or {})["vfs.target"] == "/priv/secret.md"
    # The hidden edge still stands; a mixed batch commits the good edge either way.
    assert (await storage.rmedge(edges=[hidden], authority=SYSTEM)).rows[0].status == "deleted"
    assert (await storage.mkedge(edges=[hidden], authority=SYSTEM)).success is True
    mixed_hidden = await storage.rmedge(edges=[good, hidden], authority=BOB)
    assert (await storage.mkedge(edges=[good], authority=SYSTEM)).success is True
    mixed_absent = await storage.rmedge(edges=[good, absent], authority=BOB)
    for mixed in (mixed_hidden, mixed_absent):
        assert mixed.success is True and [row.status for row in mixed.rows] == ["deleted"]
        assert len(mixed.errors) == 1 and mixed.errors[0].severity is Severity.warning


# ---------------------------------------------------------------------------
# The anonymous gate — judged at the addressed path
# ---------------------------------------------------------------------------


async def _scratch(storage: InMemoryStorage) -> None:
    await _seed(storage, {"/scratch/old.md": "lantern old", "/notes.txt": "lantern notes"})
    assert (await storage.set_posture(path=Path("/scratch"), posture="read_write", authority=SYSTEM)).success is True


async def test_anonymous_writes_and_reads_under_the_open_folder_and_nowhere_else(storage: InMemoryStorage) -> None:
    await _scratch(storage)
    assert (await _write(storage, "/scratch/hello.txt", ANON, "hi")).success is True
    assert (await storage.read(path=Path("/scratch/hello.txt"), authority=ANON)).success is True
    assert (await storage.mkdir(path=Path("/scratch/sub"), authority=ANON)).success is True
    refused = await _write(storage, "/notes.txt", ANON)
    assert _kind(refused) == ErrorKind.unauthenticated and str(refused.errors[0].path) == "/notes.txt"
    assert _kind(await storage.read(path=Path("/notes.txt"), authority=ANON)) == ErrorKind.unauthenticated
    assert _kind(await storage.mkdir(path=Path("/elsewhere"), authority=ANON)) == ErrorKind.unauthenticated


async def test_anonymous_listings_are_judged_at_the_path_named_and_derive_no_road(storage: InMemoryStorage) -> None:
    await _scratch(storage)
    assert _paths(await storage.ls(path=Path("/scratch"), authority=ANON)) == ["/scratch/old.md"]
    assert _kind(await storage.ls(path=Path("/"), authority=ANON)) == ErrorKind.unauthenticated
    assert _kind(await storage.tree(path=Path("/"), authority=ANON)) == ErrorKind.unauthenticated
    assert _paths(await storage.tree(path=Path("/scratch"), authority=ANON)) == ["/scratch/old.md"]
    assert _paths(await storage.glob(patterns=("/scratch/**",), authority=ANON)) == ["/scratch/old.md"]
    assert _kind(await storage.glob(patterns=("/**",), authority=ANON)) == ErrorKind.unauthenticated
    scoped = await storage.grep(pattern="lantern", globs=("/scratch/**",), allow_scan=True, authority=ANON)
    assert _paths(scoped) == ["/scratch/old.md"]
    assert _kind(await storage.grep(pattern="lantern", allow_scan=True, authority=ANON)) == ErrorKind.unauthenticated
    assert _kind(await storage.search(query="lantern", authority=ANON)) == ErrorKind.unauthenticated
    # A named nobody lists the root and finds /scratch there; anonymous is refused at /.
    assert _paths(await storage.ls(path=Path("/"), authority=Authority.of(Principal("zed")))) == ["/scratch"]


async def test_anonymous_two_path_verbs_and_batches_are_judged_per_target(storage: InMemoryStorage) -> None:
    await _scratch(storage)
    out = [ResolvedPair(Path("/scratch/old.md"), Path("/moved.md"))]
    into = [ResolvedPair(Path("/notes.txt"), Path("/scratch/notes.txt"))]
    assert _kind(await storage.move(operations=out, authority=ANON)) == ErrorKind.unauthenticated
    assert _kind(await storage.copy(operations=out, authority=ANON)) == ErrorKind.unauthenticated
    assert _kind(await storage.copy(operations=into, authority=ANON)) == ErrorKind.unauthenticated
    within = [ResolvedPair(Path("/scratch/old.md"), Path("/scratch/copy.md"))]
    assert (await storage.copy(operations=within, authority=ANON)).success is True
    batch = [Entry(path=Path("/scratch/a.md"), content="a"), Entry(path=Path("/b.md"), content="b")]
    refused = await storage.write(entries=batch, authority=ANON)
    assert _kind(refused) == ErrorKind.unauthenticated and [str(e.path) for e in refused.errors] == ["/b.md"]
    assert _kind(await storage.stat(path=Path("/scratch/a.md"), authority=SYSTEM)) == ErrorKind.not_found


async def test_rmedge_passes_a_road_directory_as_a_target(storage: InMemoryStorage) -> None:
    await _seed(storage, {"/mine/note.md": "x", "/deep/dir/file.md": "x"})
    await _grant(storage, "/mine", "bob", "read_write")
    await _grant(storage, "/deep/dir/file.md", "bob", "read")
    edge = Edge(source=Path("/mine/note.md"), target=Path("/deep/dir"), edge_type="in")
    assert (await storage.mkedge(edges=[edge], authority=SYSTEM)).success is True
    removed = await storage.rmedge(edges=[edge], authority=BOB)
    assert removed.success is True and [row.status for row in removed.rows] == ["deleted"]


async def test_mkdir_at_a_deleted_name_is_judged_as_a_create(storage: InMemoryStorage) -> None:
    await _seed(storage, {"/team/gone.md": "x", "/pub/gone.md": "x"})
    await _grant(storage, "/team", "bob", "add")
    await _grant(storage, "/pub/gone.md", "bob", "list")
    assert (await storage.delete(path=Path("/team/gone.md"), authority=SYSTEM)).success is True
    assert (await storage.delete(path=Path("/pub/gone.md"), authority=SYSTEM)).success is True
    made = await storage.mkdir(path=Path("/team/gone.md"), authority=BOB)
    assert [row.status for row in made.rows] == ["created"]
    # A caller who may only name the deleted row may not create there: the deleted row grants nothing.
    assert _kind(await storage.mkdir(path=Path("/pub/gone.md"), authority=BOB)) == ErrorKind.permission_denied


GATED_CALLS = {
    "write": lambda s, who: _write(s, "/d/n.md", who),
    "edit": lambda s, who: _edit(s, "/d/f.md", who),
    "delete": lambda s, who: s.delete(path=Path("/d/f.md"), authority=who),
    "restore": lambda s, who: s.restore(path=Path("/d/f.md"), authority=who),
    "destroy": lambda s, who: s.destroy(path=Path("/.vfs/trash/d"), authority=who),
    "mkdir": lambda s, who: s.mkdir(path=Path("/d/sub"), authority=who),
    "move": lambda s, who: s.move(operations=[ResolvedPair(Path("/d/f.md"), Path("/d/g.md"))], authority=who),
    "copy": lambda s, who: s.copy(operations=[ResolvedPair(Path("/d/f.md"), Path("/d/g.md"))], authority=who),
    "chmod": lambda s, who: s.chmod(path=Path("/d/f.md"), executable=True, authority=who),
    "mkedge": lambda s, who: s.mkedge(
        edges=[Edge(source=Path("/d/f.md"), target=Path("/d/f.md"), edge_type="r")], authority=who
    ),
    "rmedge": lambda s, who: s.rmedge(
        edges=[Edge(source=Path("/d/f.md"), target=Path("/d/f.md"), edge_type="r")], authority=who
    ),
    "grants": lambda s, who: s.grants(path=Path("/d"), authority=who),
    "grant": lambda s, who: s.grant(path=Path("/d"), principal="bob", level="read", authority=who),
    "holds": lambda s, who: s.holds(path=Path("/d"), level="read_write", authority=who),
    "stat": lambda s, who: s.stat(path=Path("/d/f.md"), authority=who),
}


@pytest.mark.parametrize("verb", sorted(GATED_CALLS))
async def test_every_gated_verb_refuses_a_closure_past_the_nesting_bound(storage: InMemoryStorage, verb: str) -> None:
    # The one resolution refusal left: a membership chain deeper than the walk's bound.
    await _seed(storage, {"/d/f.md": "x"}, root="read_write")
    host = storage._host
    chain = ["ann", *(f"group:g{n}" for n in range(12))]
    async with host.session_factory() as session, session.begin():
        await begin_as_writer(session)
        await session.execute(
            host.tables.memberships.insert(),
            [
                {"principal_id": inner, "group_id": outer, "granted_by": "system", "granted_at": datetime.now(UTC)}
                for inner, outer in pairwise(chain)
            ],
        )
    assert _kind(await GATED_CALLS[verb](storage, ANN)) == ErrorKind.authority_budget


def test_the_view_answers_the_rung_the_caller_holds() -> None:
    closures = {"ann": frozenset()}
    rows = [GrantRow("ann", "/eng", "contribute"), GrantRow("ann", "/pub", "read")]
    resolution = Resolution.compile(closures, rows, owner_floor=True, pending=())
    tables = build_vfs_tables()
    view = Visibility(resolution, "list", tables, SQLITE, 900, 2_099)
    row = {"path": "/eng/x.md", "owner_id": None, "everyone_level": 0}
    assert view.admits(row) == "contribute" and view.shows(row) and view.reads(row)
    assert view.admits({**row, "path": "/pub/x.md"}) == "read"
    assert view.admits({**row, "path": "/hr/x.md"}) == "none"
    assert view.admits({**row, "path": "/hr/x.md", "everyone_level": 1}) == "list"
    assert view.admits({**row, "path": "/hr/x.md", "owner_id": "ann"}) == "read_write"


# ---------------------------------------------------------------------------
# Aliasing — the compiles between rungs share pieces, never the object
# ---------------------------------------------------------------------------


def test_an_aliased_rung_admits_by_its_own_level_on_shared_pieces() -> None:
    closures = {"ann": frozenset()}
    rows = [GrantRow("ann", "/eng", "read"), GrantRow("ann", "/pub", "read_write")]
    resolution = Resolution.compile(closures, rows, owner_floor=True, pending=())
    listing, reading = resolution.at("list"), resolution.at("read")
    row = ("/other.md", None, 1)
    assert listing.admits(*row) and not reading.admits(*row)
    assert listing.spans is reading.spans and listing.ranges() is reading.ranges()
    assert listing.owner_arms is reading.owner_arms and listing.holes is reading.holes
    assert resolution.at("add").ranges() is resolution.at("contribute").ranges() is resolution.at("read_write").ranges()
    assert resolution.at("read").ranges() is not resolution.at("add").ranges()


def test_a_pending_posture_at_a_rung_compiles_that_rung_on_its_own() -> None:
    closures = {"ann": frozenset()}
    rows = [GrantRow("ann", "/eng", "read"), GrantRow("*", "/", "none"), GrantRow("*", "/zz", "list")]
    resolution = Resolution.compile(closures, rows, owner_floor=True, pending=("/zz",))
    listing, reading = resolution.at("list"), resolution.at("read")
    assert listing.spans is not reading.spans and listing.holes == () and reading.holes != ()
    assert listing.admits("/zz/x.md", None, 0) and not reading.admits("/zz/x.md", None, 2)
    assert listing == resolve(closures, rows, "list", pending=("/zz",))
    assert reading == resolve(closures, rows, "read", pending=("/zz",))


def test_weight_counts_shared_pieces_once() -> None:
    rows = [GrantRow("a", f"/a/{n:04d}", "read_write") for n in range(50)]
    aliased = Resolution.compile({"a": frozenset()}, rows, owner_floor=True, pending=())
    one = aliased.at("read_write")
    alone = Resolution(dict.fromkeys(GRANTABLE_LEVELS, one))
    assert weight(aliased) < 2 * weight(alone)
    assert weight(aliased) == weight(aliased)


# ---------------------------------------------------------------------------
# Occupant records and replayed move destination probes are read-gated
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "label_level",
    [0, 1, 2, 3, 4, 5],
    ids=["none", "list", "read", "add", "contribute", "read_write"],
)
async def test_occupant_exists_and_move_dest_are_gated_at_read_across_rungs(
    storage: InMemoryStorage, label_level: int
) -> None:
    """Occupant records on exists and move-dest require read; below read answers bare with zero leak."""
    assert (await storage.mkdir(path=Path("/zone"), authority=SYSTEM)).success
    assert (await storage.write(entries=[Entry(path=Path("/zone/occ.txt"), content="secret")], authority=CAROL)).success
    assert (await storage.mkdir(path=Path("/zone/dir"), authority=CAROL)).success
    assert (await storage.write(entries=[Entry(path=Path("/zone/src.txt"), content="mine")], authority=BOB)).success
    assert (await storage.write(entries=[Entry(path=Path("/zone/rest.txt"), content="old")], authority=BOB)).success
    assert (await storage.delete(path=Path("/zone/rest.txt"), authority=BOB)).success
    assert (
        await storage.write(entries=[Entry(path=Path("/zone/rest.txt"), content="live-occ")], authority=CAROL)
    ).success

    # Lower everyone_level on Carol's live rows under an open posture to test label-below-posture gating.
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session, session.begin():
        await session.execute(
            update(entry)
            .where(entry.c.path.in_(["/zone/occ.txt", "/zone/dir", "/zone/rest.txt"]), entry.c.deleted_at.is_(None))
            .values(everyone_level=label_level)
        )

    occ_stat = (await storage.stat(path=Path("/zone/occ.txt"), authority=SYSTEM)).one()
    dir_stat = (await storage.stat(path=Path("/zone/dir"), authority=SYSTEM)).one()
    rest_stat = (await storage.stat(path=Path("/zone/rest.txt"), authority=SYSTEM)).one()

    # 1. write(if_absent=True) over file and directory.
    w_file = await storage.write(
        entries=[Entry(path=Path("/zone/occ.txt"), content="x")], if_absent=True, authority=BOB
    )
    w_dir = await storage.write(entries=[Entry(path=Path("/zone/dir"), content="x")], if_absent=True, authority=BOB)
    # 2. mkdir over file and directory.
    m_file = await storage.mkdir(path=Path("/zone/occ.txt"), authority=BOB)
    m_dir = await storage.mkdir(path=Path("/zone/dir"), authority=BOB)
    # 3. copy(replace=False) over file and directory.
    c_file = await storage.copy(operations=[ResolvedPair(Path("/zone/src.txt"), Path("/zone/occ.txt"))], authority=BOB)
    c_dir = await storage.copy(operations=[ResolvedPair(Path("/zone/src.txt"), Path("/zone/dir"))], authority=BOB)
    # 4. move(replace=False) over file and directory.
    mv_file = await storage.move(operations=[ResolvedPair(Path("/zone/src.txt"), Path("/zone/occ.txt"))], authority=BOB)
    mv_dir = await storage.move(operations=[ResolvedPair(Path("/zone/src.txt"), Path("/zone/dir"))], authority=BOB)
    # 5. restore over committed live occupant.
    r_occ = await storage.restore(path=Path("/zone/rest.txt"), authority=BOB)
    # 6. replayed move whose dest holds Carol's file.
    mv_replay = await storage.move(
        operations=[ResolvedPair(Path("/zone/missing.txt"), Path("/zone/occ.txt"))], authority=BOB
    )

    occ_rec = {"kind": "file", "version": occ_stat.version, "vid": occ_stat.vid, "content_hash": occ_stat.content_hash}
    dir_rec = {"kind": "directory", "version": dir_stat.version, "vid": dir_stat.vid}
    rest_rec = {
        "kind": "file",
        "version": rest_stat.version,
        "vid": rest_stat.vid,
        "content_hash": rest_stat.content_hash,
    }

    if label_level >= 3:
        # At add/contribute/read_write, WriteGate admits create-only / transfer / restore and read_rights admits all.
        assert w_file.errors[0].data == occ_rec
        assert w_dir.errors[0].data == dir_rec
        assert m_file.errors[0].data == occ_rec
        assert m_dir.errors[0].data == dir_rec
        assert c_file.errors[0].data == {"vfs.target": "/zone/src.txt", **occ_rec}
        assert c_dir.errors[0].data == {"vfs.target": "/zone/src.txt", **dir_rec}
        assert mv_file.errors[0].data == {"vfs.target": "/zone/src.txt", **occ_rec}
        assert mv_dir.errors[0].data == {"vfs.target": "/zone/src.txt", **dir_rec}
        assert r_occ.errors[0].data == rest_rec
        assert mv_replay.errors[0].data == {"vfs.target": "/zone/occ.txt", "dest": occ_rec}
    elif label_level == 2:
        # At read (2), WriteGate refuses write/mkdir/copy/move as permission_denied (zero occupant leak),
        # while restore's ladder admits read and returns the occupant record.
        for res in (w_file, w_dir, m_file, m_dir, c_file, c_dir, mv_file, mv_dir):
            assert res.errors[0].kind == ErrorKind.permission_denied and res.errors[0].data is None
        assert r_occ.errors[0].kind == ErrorKind.exists and r_occ.errors[0].data == rest_rec
        assert mv_replay.errors[0].kind == ErrorKind.not_found and mv_replay.errors[0].data is None
    elif label_level == 1:
        # At list (1), WriteGate refuses write/mkdir/copy/move as permission_denied, and restore's
        # _RestoreLadder calls occupant_exists(..., read_rights) which strips the record to bare exists.
        for res in (w_file, w_dir, m_file, m_dir, c_file, c_dir, mv_file, mv_dir):
            assert res.errors[0].kind == ErrorKind.permission_denied and res.errors[0].data is None
        assert r_occ.errors[0].kind == ErrorKind.exists and r_occ.errors[0].data is None
        assert mv_replay.errors[0].kind == ErrorKind.not_found and mv_replay.errors[0].data is None
    else:
        # Hidden row (none / 0): WriteGate treats as absent -> occupant_exists / move probe strips to bare.
        assert w_file.errors[0].kind == ErrorKind.exists and w_file.errors[0].data is None
        assert w_dir.errors[0].kind == ErrorKind.exists and w_dir.errors[0].data is None
        assert m_file.errors[0].kind == ErrorKind.exists and m_file.errors[0].data is None
        assert m_dir.errors[0].kind == ErrorKind.exists and m_dir.errors[0].data is None
        assert c_file.errors[0].kind == ErrorKind.exists and c_file.errors[0].data == {"vfs.target": "/zone/src.txt"}
        assert c_dir.errors[0].kind == ErrorKind.exists and c_dir.errors[0].data == {"vfs.target": "/zone/src.txt"}
        assert mv_file.errors[0].kind == ErrorKind.exists and mv_file.errors[0].data == {"vfs.target": "/zone/src.txt"}
        assert mv_dir.errors[0].kind == ErrorKind.exists and mv_dir.errors[0].data == {"vfs.target": "/zone/src.txt"}
        # Restore's permit hides Carol's unlistable live occupant; Bob's own tombstone hint carries no live metadata.
        assert r_occ.errors[0].kind == ErrorKind.not_found
        assert not (set(r_occ.errors[0].data or ()) & {"kind", "version", "vid", "content_hash"})
        assert mv_replay.errors[0].kind == ErrorKind.not_found and mv_replay.errors[0].data is None


async def test_replayed_move_has_no_existence_oracle_between_absent_and_hidden_source(
    storage: InMemoryStorage,
) -> None:
    """Absent source and hidden source produce identical replayed-move errors (zero existence oracle)."""
    assert (await storage.mkdir(path=Path("/dir"), authority=SYSTEM)).success
    assert (await storage.write(entries=[Entry(path=Path("/dir/live.txt"), content="dest")], authority=BOB)).success
    assert (await storage.write(entries=[Entry(path=Path("/dir/secret.txt"), content="shh")], authority=CAROL)).success
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session, session.begin():
        await session.execute(update(entry).where(entry.c.path == "/dir/secret.txt").values(everyone_level=0))

    absent = await storage.move(
        operations=[ResolvedPair(Path("/dir/absent.txt"), Path("/dir/live.txt"))], authority=BOB
    )
    hidden = await storage.move(
        operations=[ResolvedPair(Path("/dir/secret.txt"), Path("/dir/live.txt"))], authority=BOB
    )
    assert len(absent.errors) == len(hidden.errors) == 1
    assert (absent.errors[0].kind, absent.errors[0].data) == (hidden.errors[0].kind, hidden.errors[0].data)
    assert absent.errors[0].data is not None and "dest" in absent.errors[0].data


async def test_add_cannot_turn_anothers_text_file_into_bytes(storage: InMemoryStorage) -> None:
    """An ``add``-rung caller cannot flip another owner's text file to bytes via append."""
    assert (await storage.mkdir(path=Path("/drop"), authority=SYSTEM)).success
    assert (await storage.set_posture(path=Path("/drop"), posture="add", authority=SYSTEM)).success
    target = Path("/drop/log.txt")
    assert (await storage.write(entries=[Entry(path=target, content="hello\n")], authority=CAROL)).success

    # bob (holding add via posture) cannot append invalid UTF-8 or NUL bytes to carol's text file,
    # and refusal happens before reading or joining the stored body.
    await storage._host.settle_statistics()
    sql_seen: list[str] = []
    sync_engine = storage._host.engine.sync_engine

    def _capture(conn: Any, cursor: Any, stmt: str, *rest: Any) -> None:
        if not is_statistics_statement(stmt):
            sql_seen.append(stmt)

    for payload in (b"\xff", b"a\x00b"):
        sql_seen.clear()
        event.listen(sync_engine, "before_cursor_execute", _capture)
        try:
            bad = await storage.write(entries=[Entry(path=target, data=payload)], append=True, authority=BOB)
        finally:
            event.remove(sync_engine, "before_cursor_execute", _capture)
        assert bad.success is False
        assert [(e.kind, e.path) for e in bad.errors] == [(ErrorKind.permission_denied, "/drop/log.txt")]
        assert not any("vfs_content" in s or "vfs_blobs" in s for s in sql_seen), sql_seen

    # Anonymous at add posture receives unauthenticated.
    anon_bad = await storage.write(entries=[Entry(path=target, data=b"\xff")], append=True, authority=ANON)
    assert anon_bad.success is False
    assert [(e.kind, e.path) for e in anon_bad.errors] == [(ErrorKind.unauthenticated, "/drop/log.txt")]

    # carol's file is untouched.
    untouched = (await storage.read(path=target, authority=SYSTEM)).one()
    assert (untouched.source, untouched.content, untouched.version) == ("text", "hello\n", 1)

    # Valid UTF-8 bytes without NUL at add still succeed and keep source="text".
    ok_utf8 = await storage.write(entries=[Entry(path=target, data=b"world\n")], append=True, authority=BOB)
    assert ok_utf8.success is True, ok_utf8.errors
    after_utf8 = (await storage.read(path=target, authority=SYSTEM)).one()
    assert (after_utf8.source, after_utf8.content, after_utf8.version) == ("text", "hello\nworld\n", 2)

    # carol (owner) can flip her own text file to bytes even at add posture.
    own = Path("/drop/own.txt")
    assert (await storage.write(entries=[Entry(path=own, content="mine\n")], authority=CAROL)).success
    own_flip = await storage.write(entries=[Entry(path=own, data=b"\xff")], append=True, authority=CAROL)
    assert own_flip.success is True, own_flip.errors
    after_own = (await storage.read(path=own, columns=frozenset({"source", "data"}), authority=SYSTEM)).one()
    assert (after_own.source, after_own.data) == ("bytes", b"mine\n\xff")

    # bob granted contribute can flip carol's text file to bytes.
    assert (await storage.grant(path=Path("/drop"), principal="bob", level="contribute", authority=SYSTEM)).success
    contrib_flip = await storage.write(entries=[Entry(path=target, data=b"a\x00b")], append=True, authority=BOB)
    assert contrib_flip.success is True, contrib_flip.errors
    after_contrib = (await storage.read(path=target, columns=frozenset({"source", "data"}), authority=SYSTEM)).one()
    assert (after_contrib.source, after_contrib.data) == ("bytes", b"hello\nworld\na\x00b")
