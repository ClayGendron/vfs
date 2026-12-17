"""Tests for ``vfs.storage`` — the op-family protocols and capability derivation.

The router-facing behavior (gating, funnel dispatch, derived
``capabilities()``) lives in ``test_base.py``; this file pins the
protocol layer itself: what ``storage_ops`` derives, the family map's
coverage of the op vocabulary, the ``StorageBackend`` identity minimum,
``TransportError``, and the ``ResolvedPair`` shape.
"""

from __future__ import annotations

import importlib
import importlib.util
import inspect
from pathlib import Path as FilePath
from typing import TYPE_CHECKING, Any, get_args

import pytest

import vfs.storage
from tests.support.base_doubles import answer_of
from vfs.ops import ACCEPT_BODY_OPS, ALL_OPS, GRANT_OPS, MODE_OPS, MUTATING_OPS, WRITE_GATED_OPS
from vfs.paths import Path
from vfs.results import Outcome
from vfs.storage import (
    ADMITS,
    RUNGS_AT,
    TRAIT_KEYS,
    TRAIT_VALUES,
    ResolvedPair,
    StorageBackend,
    SupportsAcceptBody,
    SupportsAdmits,
    SupportsClose,
    SupportsHeldEnds,
    SupportsHolds,
    SupportsInstallExtensions,
    SupportsModes,
    SupportsMutation,
    SupportsPatternSearch,
    SupportsRankedSearch,
    SupportsRebuild,
    SupportsReplayLookup,
    SupportsRungsAt,
    SupportsSessionChanges,
    SupportsTraits,
    SupportsTraversal,
    TransportError,
    storage_ops,
)
from vfs.storage import protocol as protocol_module
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.storage.protocol import METHOD_ATOMICITY, Atomicity
from vfs.storage.session_changes import records_changes

if TYPE_CHECKING:
    from vfs.models import Change, EdgeChange, EntryRow, GrepHit
    from vfs.results import Grants, Graph, Ranking, Rows, Run

SRC = FilePath(vfs.__file__).parent
ATOMIC_UNIT_SENTENCE = "One mutation call on one mount commits whole or not at all"


class ReadOnly:
    """The read family, no identity members — the verb minimum without the protocol minimum."""

    async def read(self, **kwargs: Any) -> Rows[EntryRow]:
        return answer_of("read")

    async def stat(self, **kwargs: Any) -> Rows[EntryRow]:
        return answer_of("stat")

    async def ls(self, **kwargs: Any) -> Rows[EntryRow]:
        return answer_of("ls")

    async def tree(self, **kwargs: Any) -> Rows[EntryRow]:
        return answer_of("tree")


class PatternSearcher(ReadOnly):
    async def glob(self, **kwargs: Any) -> Rows[EntryRow]:
        return answer_of("glob")

    async def grep(self, **kwargs: Any) -> Rows[GrepHit]:
        return answer_of("grep")


class Everything(PatternSearcher):
    async def search(self, **kwargs: Any) -> Ranking:
        return answer_of("search")

    async def write(self, **kwargs: Any) -> Rows[Change]:
        return answer_of("write")

    async def edit(self, **kwargs: Any) -> Rows[Change]:
        return answer_of("edit")

    async def delete(self, **kwargs: Any) -> Rows[Change]:
        return answer_of("delete")

    async def restore(self, **kwargs: Any) -> Rows[Change]:
        return answer_of("restore")

    async def destroy(self, **kwargs: Any) -> Rows[Change]:
        return answer_of("destroy")

    async def mkdir(self, **kwargs: Any) -> Rows[Change]:
        return answer_of("mkdir")

    async def move(self, **kwargs: Any) -> Rows[Change]:
        return answer_of("move")

    async def copy(self, **kwargs: Any) -> Rows[Change]:
        return answer_of("copy")

    async def chmod(self, **kwargs: Any) -> Rows[Change]:
        return answer_of("chmod")

    async def traverse(self, **kwargs: Any) -> Graph:
        return answer_of("traverse")

    async def mkedge(self, **kwargs: Any) -> Rows[EdgeChange]:
        return answer_of("mkedge")

    async def rmedge(self, **kwargs: Any) -> Rows[EdgeChange]:
        return answer_of("rmedge")

    async def exec(self, **kwargs: Any) -> Run:
        return answer_of("exec")

    async def grant(self, **kwargs: Any) -> Grants:
        return answer_of("grant")

    async def revoke(self, **kwargs: Any) -> Grants:
        return answer_of("revoke")

    async def grants(self, **kwargs: Any) -> Grants:
        return answer_of("grants")

    async def set_posture(self, **kwargs: Any) -> Grants:
        return answer_of("set_posture")

    async def add_member(self, **kwargs: Any) -> Grants:
        return answer_of("add_member")

    async def remove_member(self, **kwargs: Any) -> Grants:
        return answer_of("remove_member")

    async def versions(self, **kwargs: Any) -> Any:
        return answer_of("versions")

    async def accept_body(self, **kwargs: Any) -> Rows[Change]:
        return answer_of("accept_body")


# ----------------------------------------------------------------------
# storage_ops — capability self-derivation
# ----------------------------------------------------------------------


def test_storage_ops_derives_per_family() -> None:
    assert storage_ops(ReadOnly()) == frozenset({"read", "stat", "ls", "tree"})
    assert storage_ops(PatternSearcher()) == frozenset({"read", "stat", "ls", "tree", "glob", "grep"})


def test_family_map_covers_the_whole_op_vocabulary() -> None:
    # The drift guard: a new op added to ops.py must be assigned a family
    # (and routed in the funnel — that half is ty's assert_never).
    assert storage_ops(Everything()) == ALL_OPS


def test_storage_ops_of_a_non_backend_is_empty() -> None:
    assert storage_ops(None) == frozenset()
    assert storage_ops(object()) == frozenset()


def test_families_are_all_or_nothing() -> None:
    # One missing method means the family is not claimed — a partial family
    # cannot half-advertise.
    class AlmostMutating(ReadOnly):
        async def write(self, **kwargs: Any) -> Rows[Change]:
            return answer_of("write")

    assert not isinstance(AlmostMutating(), SupportsMutation)
    assert storage_ops(AlmostMutating()) == storage_ops(ReadOnly())


def test_mutation_family_is_exactly_the_write_gated_ops() -> None:
    # The family boundary follows the write gate: mkedge writes the edge
    # projection, so it belongs to mutation, not traversal.
    class Mutating(ReadOnly):
        async def write(self, **kwargs: Any) -> Rows[Change]:
            return answer_of("write")

        async def edit(self, **kwargs: Any) -> Rows[Change]:
            return answer_of("edit")

        async def delete(self, **kwargs: Any) -> Rows[Change]:
            return answer_of("delete")

        async def restore(self, **kwargs: Any) -> Rows[Change]:
            return answer_of("restore")

        async def destroy(self, **kwargs: Any) -> Rows[Change]:
            return answer_of("destroy")

        async def mkdir(self, **kwargs: Any) -> Rows[Change]:
            return answer_of("mkdir")

        async def move(self, **kwargs: Any) -> Rows[Change]:
            return answer_of("move")

        async def copy(self, **kwargs: Any) -> Rows[Change]:
            return answer_of("copy")

        async def mkedge(self, **kwargs: Any) -> Rows[EdgeChange]:
            return answer_of("mkedge")

        async def rmedge(self, **kwargs: Any) -> Rows[EdgeChange]:
            return answer_of("rmedge")

    # A storage that writes files and keeps no executable bit or repair verb is a whole mutating storage.
    assert storage_ops(Mutating()) == storage_ops(ReadOnly()) | (MUTATING_OPS - MODE_OPS - ACCEPT_BODY_OPS)


def test_accept_body_family_is_independent_of_mutation() -> None:
    class Accepter(ReadOnly):
        async def accept_body(self, **kwargs: Any) -> Rows[Change]:
            return answer_of("accept_body")

    assert isinstance(Accepter(), SupportsAcceptBody)
    assert not isinstance(Accepter(), SupportsMutation)
    assert (
        storage_ops(Accepter())
        == storage_ops(ReadOnly()) | ACCEPT_BODY_OPS
        == storage_ops(ReadOnly()) | {"accept_body"}
    )


def test_mode_family_is_chmod_alone() -> None:
    class Modes(ReadOnly):
        async def chmod(self, **kwargs: Any) -> Rows[Change]:
            return answer_of("chmod")

    assert isinstance(Modes(), SupportsModes)
    assert storage_ops(Modes()) == storage_ops(ReadOnly()) | MODE_OPS == storage_ops(ReadOnly()) | {"chmod"}


def test_grant_family_is_the_grant_ops() -> None:
    # A backend without row grants answers every data verb and none of
    # these; the router then refuses them as unsupported, never silently.
    assert storage_ops(Everything()) >= GRANT_OPS
    assert not GRANT_OPS & storage_ops(PatternSearcher())


def test_graph_family_is_traversal_only() -> None:
    # A backend can traverse a graph it has no way to write into — the read
    # side stands alone, so dialect-specific traversal composes over a
    # portable mkedge in a base class.
    class TraversalOnly(ReadOnly):
        async def traverse(self, **kwargs: Any) -> Graph:
            return answer_of("traverse")

    assert isinstance(TraversalOnly(), SupportsTraversal)
    assert storage_ops(TraversalOnly()) == storage_ops(ReadOnly()) | {"traverse"}


def test_search_families_are_independent() -> None:
    # glob/grep without search is the normal partial backend, and vice versa.
    class SearchOnly(ReadOnly):
        async def search(self, **kwargs: Any) -> Ranking:
            return answer_of("search")

    assert isinstance(PatternSearcher(), SupportsPatternSearch)
    assert not isinstance(PatternSearcher(), SupportsRankedSearch)
    assert isinstance(SearchOnly(), SupportsRankedSearch)
    assert not isinstance(SearchOnly(), SupportsPatternSearch)


def test_the_old_family_names_are_gone() -> None:
    # Mutant: re-export an old class or leave an old module importable.
    database = "vfs.storage.backends.database"
    assert not hasattr(vfs.storage, "SupportsGlean") and not hasattr(vfs.storage, "SupportsGraph")
    assert importlib.util.find_spec(f"{database}.glean") is None
    assert importlib.util.find_spec(f"{database}.graph") is None
    assert importlib.import_module(f"{database}.search").__name__ == f"{database}.search"
    assert importlib.import_module(f"{database}.traverse").__name__ == f"{database}.traverse"


def test_the_old_index_names_are_gone() -> None:
    # Mutant: re-export the old protocol name or declare the old verb beside the new one.
    old_verb = "re" + "index"
    old_class = "Supports" + "Re" + "index"
    protocol = importlib.import_module("vfs.storage.protocol")
    assert not hasattr(vfs.storage, old_class) and not hasattr(protocol, old_class)
    rebuild = vfs.storage.SupportsRebuild
    assert {name for name, value in vars(rebuild).items() if callable(value) and not name.startswith("_")} == {
        "rebuild",
        "refresh",
    }
    declaring = {name for name, value in vars(protocol).items() if isinstance(value, type) and "rebuild" in vars(value)}
    assert declaring == {"SupportsRebuild"}
    assert not [name for name, value in vars(protocol).items() if isinstance(value, type) and old_verb in vars(value)]


# ----------------------------------------------------------------------
# StorageBackend — read family + name/description/capabilities() minimum
# ----------------------------------------------------------------------


class MountableBackend(ReadOnly):
    """The read family plus all three identity members — a mountable backend."""

    name = "mountable"
    description = "Read-family backend with declared identity"

    def capabilities(self) -> frozenset[str]:
        return storage_ops(self)


def test_storage_backend_minimum_is_the_read_family_plus_identity() -> None:
    # Site legality has no probe — mkdir checks and acts in one call — so
    # the read family plus the three identity members makes a mountable,
    # readable backend.
    assert isinstance(MountableBackend(), StorageBackend)


def test_read_family_alone_is_not_a_storage_backend() -> None:
    # Declaration beats inference: method surface without name/description/
    # capabilities() is not enough to be mounted.
    assert not isinstance(ReadOnly(), StorageBackend)
    assert not isinstance(object(), StorageBackend)


def test_missing_name_is_not_a_storage_backend() -> None:
    class NoName(ReadOnly):
        description = "has description, no name"

        def capabilities(self) -> frozenset[str]:
            return storage_ops(self)

    assert not isinstance(NoName(), StorageBackend)


def test_missing_description_is_not_a_storage_backend() -> None:
    class NoDescription(ReadOnly):
        name = "no-description"

        def capabilities(self) -> frozenset[str]:
            return storage_ops(self)

    assert not isinstance(NoDescription(), StorageBackend)


def test_missing_capabilities_is_not_a_storage_backend() -> None:
    class NoCapabilities(ReadOnly):
        name = "no-capabilities"
        description = "has name and description, no capabilities()"

    assert not isinstance(NoCapabilities(), StorageBackend)


def test_supports_close_is_optional_and_detected() -> None:
    class Disposable(ReadOnly):
        async def close(self) -> None: ...

    assert isinstance(Disposable(), SupportsClose)
    assert not isinstance(ReadOnly(), SupportsClose)


def test_supports_install_extensions_is_optional_and_detected() -> None:
    class Installing(ReadOnly):
        async def install_extensions(self) -> Outcome:
            return Outcome()

    assert isinstance(Installing(), SupportsInstallExtensions)
    assert not isinstance(ReadOnly(), SupportsInstallExtensions)
    database = InMemoryStorage()
    assert isinstance(database, SupportsInstallExtensions)
    assert "install_extensions" not in storage_ops(database)


# ----------------------------------------------------------------------
# TransportError
# ----------------------------------------------------------------------


def test_transport_error_is_an_exception_subclass() -> None:
    assert issubclass(TransportError, Exception)


def test_transport_error_raises_and_carries_a_message() -> None:
    with pytest.raises(TransportError, match="peer is gone"):
        raise TransportError("peer is gone")


# ----------------------------------------------------------------------
# ResolvedPair
# ----------------------------------------------------------------------


def test_resolved_pair_shape_is_a_src_dest_namedtuple() -> None:
    pair = ResolvedPair(src=Path("/a"), dest=Path("/b"))
    assert pair.src == "/a"
    assert pair.dest == "/b"
    assert pair == (Path("/a"), Path("/b"))
    assert ResolvedPair._fields == ("src", "dest")


# ----------------------------------------------------------------------
# SupportsTraits — the declared operating-quality vocabulary
# ----------------------------------------------------------------------


def test_trait_vocabulary_is_total_and_keyed() -> None:
    assert frozenset(TRAIT_VALUES) == TRAIT_KEYS
    for key, values in TRAIT_VALUES.items():
        assert values, f"trait {key!r} declares no legal values"


def test_traits_is_an_optional_protocol() -> None:
    class Declaring:
        def traits(self) -> dict[str, str]:
            return {"grep_tier": "scan"}

    assert isinstance(Declaring(), SupportsTraits)
    assert not isinstance(ReadOnly(), SupportsTraits)


def test_traits_does_not_affect_capability_derivation() -> None:
    class DeclaringReader(ReadOnly):
        def traits(self) -> dict[str, str]:
            return {"grep_tier": "scan"}

    assert storage_ops(DeclaringReader()) == storage_ops(ReadOnly())


def test_the_atomic_unit_trait_has_three_values() -> None:
    assert "atomic_unit" in TRAIT_KEYS
    assert TRAIT_VALUES["atomic_unit"] == frozenset({"call", "mount", "row"})


def test_the_trait_session_changes_has_the_one_value_recorded() -> None:
    assert "session_changes" in TRAIT_KEYS
    assert TRAIT_VALUES["session_changes"] == frozenset({"recorded"})


async def test_a_database_storage_is_a_supports_session_changes(tmp_path: FilePath) -> None:
    """Each database storage declares the trait and answers the two calls the kernel makes for it."""
    sqlite = SQLiteStorage(path=str(tmp_path / "changes.sqlite"))
    postgres = PostgresStorage(url="postgresql+asyncpg://user:pass@localhost/vfs")
    memory = InMemoryStorage()
    try:
        for storage in (sqlite, postgres, memory):
            assert isinstance(storage, SupportsSessionChanges)
            assert storage.traits()["session_changes"] == "recorded" and records_changes(storage)
            for name in ("session_changes", "end_session_changes"):
                assert name not in storage_ops(storage) and name not in storage.capabilities()
        assert not isinstance(ReadOnly(), SupportsSessionChanges) and not records_changes(ReadOnly())
    finally:
        await sqlite.close()
        await postgres.close()
        await memory.close()


# ----------------------------------------------------------------------
# METHOD_ATOMICITY — each mutating seam method's model
# ----------------------------------------------------------------------


def test_method_atomicity_names_every_mutating_seam_method_and_nothing_else() -> None:
    passes = {name for name, value in vars(SupportsRebuild).items() if inspect.iscoroutinefunction(value)}
    assert passes == {"rebuild", "refresh"}
    assert set(METHOD_ATOMICITY) == set(WRITE_GATED_OPS) | passes
    assert set(METHOD_ATOMICITY.values()) <= set(get_args(Atomicity))


def test_the_resumable_methods_are_posture_the_two_index_passes_and_destroy() -> None:
    resumable = {name for name, model in METHOD_ATOMICITY.items() if model == "resumable"}
    assert resumable == {"set_posture", "rebuild", "refresh", "destroy"}


def test_the_atomicity_table_is_not_exported() -> None:
    assert (protocol_module.METHOD_ATOMICITY, protocol_module.Atomicity) == (METHOD_ATOMICITY, Atomicity)
    for name in ("METHOD_ATOMICITY", "Atomicity"):
        assert name not in vfs.storage.__all__
        assert name not in vfs.__all__


def test_the_seam_docstring_states_the_atomic_unit_once() -> None:
    assert protocol_module.__doc__ is not None and SupportsTraits.__doc__ is not None
    assert protocol_module.__doc__.count("**The atomic unit.**") == 1
    assert "atomic unit" in SupportsTraits.__doc__


def test_the_atomic_unit_sentence_is_written_once_under_src() -> None:
    found = sum(" ".join(module.read_text().split()).count(ATOMIC_UNIT_SENTENCE) for module in SRC.rglob("*.py"))
    assert found == 1


async def test_the_database_storages_answer_admits(tmp_path: FilePath) -> None:
    """SQLite, Postgres, and in-memory storages satisfy SupportsAdmits without exposing admits as a verb."""
    sqlite = SQLiteStorage(path=str(tmp_path / "admits.sqlite"))
    postgres = PostgresStorage(url="postgresql+asyncpg://user:pass@localhost/vfs")
    memory = InMemoryStorage()
    try:
        for storage in (sqlite, postgres, memory):
            assert isinstance(storage, SupportsAdmits)
            assert ADMITS not in storage_ops(storage)
            assert ADMITS not in storage.capabilities()
    finally:
        await sqlite.close()
        await postgres.close()
        await memory.close()


async def test_the_database_storages_answer_lookup_replay(tmp_path: FilePath) -> None:
    """SQLite, Postgres, and in-memory storages satisfy SupportsReplayLookup without exposing it as a verb."""
    sqlite = SQLiteStorage(path=str(tmp_path / "replay_lookup.sqlite"))
    postgres = PostgresStorage(url="postgresql+asyncpg://user:pass@localhost/vfs")
    memory = InMemoryStorage()
    try:
        for storage in (sqlite, postgres, memory):
            assert isinstance(storage, SupportsReplayLookup)
            assert "lookup_replay" not in storage_ops(storage)
            assert "lookup_replay" not in storage.capabilities()
        assert "SupportsReplayLookup" in vfs.storage.__all__
        assert "SupportsReplayLookup" not in vfs.__all__
    finally:
        await sqlite.close()
        await postgres.close()
        await memory.close()


def test_changing_call_rejects_non_changing_op() -> None:
    """changing_call refuses an op outside WRITE_GATED_OPS with ValueError."""
    with pytest.raises(ValueError, match="not one"):
        vfs.storage.changing_call("read", {"path": Path("/a")})


def test_keyed_call_rejects_non_keyed_op() -> None:
    """keyed_call refuses an op outside KEYED_OPS with ValueError."""
    with pytest.raises(ValueError, match="not one"):
        vfs.storage.keyed_call("chmod", {"path": Path("/a"), "executable": True})


async def test_admits_destroy_rejects_non_trash_path(tmp_path: FilePath) -> None:
    """DatabaseStorage.admits refuses DestroyCall targeting a non-trash path before opening a session."""
    storage = SQLiteStorage(path=str(tmp_path / "destroy_prelude.sqlite"))
    try:
        answer = await storage.admits(vfs.storage.DestroyCall(path=Path("/live.txt")))
        assert not answer.success
        assert answer.errors[0].kind == "vfs.invalid"
    finally:
        await storage.close()


async def test_rungs_at_is_a_protocol_of_its_own(tmp_path: FilePath) -> None:
    """DatabaseStorage satisfies SupportsRungsAt; a holds-only double satisfies SupportsHolds alone."""

    class HoldsOnly:
        async def holds(self, *, path: Path, level: str, authority: Any = None) -> Outcome:
            del path, level, authority
            return Outcome(ops=("holds",))

    holds_only = HoldsOnly()
    assert isinstance(holds_only, SupportsHolds)
    assert not isinstance(holds_only, SupportsRungsAt)

    assert {"RUNGS_AT", "SupportsRungsAt"} <= set(vfs.storage.__all__)
    assert "RUNGS_AT" not in vfs.__all__ and "SupportsRungsAt" not in vfs.__all__
    assert "Rungs" in vfs.results.__all__ and "Rungs" in vfs.__all__

    sqlite = SQLiteStorage(path=str(tmp_path / "rungs_at.sqlite"))
    postgres = PostgresStorage(url="postgresql+asyncpg://user:pass@localhost/vfs")
    memory = InMemoryStorage()
    try:
        assert issubclass(DatabaseStorage, SupportsRungsAt)
        for storage in (sqlite, postgres, memory):
            assert isinstance(storage, SupportsRungsAt)
            assert RUNGS_AT not in storage_ops(storage)
            assert RUNGS_AT not in storage.capabilities()
    finally:
        await sqlite.close()
        await postgres.close()
        await memory.close()


def test_a_storage_that_serves_rungs_at_takes_held_on_its_edge_verbs_and_its_walk() -> None:
    assert {"Held", "SupportsHeldEnds"} <= set(vfs.storage.__all__)
    assert "SupportsHeldEnds" not in vfs.__all__
    assert issubclass(DatabaseStorage, SupportsHeldEnds)
    for name in ("mkedge", "rmedge", "traverse"):
        held = inspect.signature(getattr(DatabaseStorage, name)).parameters["held"]
        assert held.kind is inspect.Parameter.KEYWORD_ONLY and held.default == frozenset()
