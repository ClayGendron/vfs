"""The graph walk against real sqlite rows: the rights cut on every hop under both predicate
forms, the ``list`` pass, the road probe, the anonymous seed, the statement counts the frontier walk
declares (10,000 seeds, the cycle bomb, the early stop), the join pin on the hop statement, and
parity with the readable oracles on random digraphs.
"""

from __future__ import annotations

import itertools
import math
import random
import threading
from contextlib import asynccontextmanager, contextmanager
from dataclasses import replace
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import event
from sqlalchemy.dialects import postgresql, sqlite

from tests.support.clocks import answers_cut_at_each_read
from tests.support.grant_worlds import DIRECTORIES, PATHS, SUBJECT_SETS, random_world
from tests.support.oracles import graph_walk, meeting_subgraph
from tests.support.oracles.grants import set_rank
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import is_statistics_statement
from tests.support.vids import TEST_MINT
from vfs.authority import EVERYONE_NAME, Authority, Principal
from vfs.deadline import Deadline
from vfs.models import Edge, Entry
from vfs.models.rows import build_vfs_tables
from vfs.offload import at_the_wall
from vfs.paths import Path
from vfs.results import ErrorKind, Severity
from vfs.storage.backends.database import traverse as traverse_module
from vfs.storage.backends.database.dialects import GENERIC, POSTGRESQL, PROFILES, SQLITE, membership_budget
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.rights import Resolution, Visibility
from vfs.storage.backends.database.traverse import TRAVERSE_OPS, GraphRequest, Site, frontier_budget, hop_statement
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.grants import LEVEL_RANK, GrantRow, OwnerArm, Rights, cover

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Generator

    from sqlalchemy.ext.asyncio import AsyncSession

    from tests.support.oracles.grants import GrantWorld
    from vfs.results import Graph
    from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
ANON = Authority.anonymous()

CHAIN = ("/w/a.md", "/w/b.md", "/w/c.md")


@pytest.fixture
async def storage() -> AsyncIterator[InMemoryStorage]:
    storage = InMemoryStorage()
    yield storage
    await storage.close()


class Recorded:
    """Every statement one block issued, with its bind count."""

    def __init__(self) -> None:
        self.statements: list[tuple[str, int]] = []

    def edges(self) -> list[str]:
        return [text for text, _binds in self.statements if "vfs_edges" in text]

    def hops(self) -> list[str]:
        return [text for text in self.edges() if "vfs_entries" in text]

    def probes(self) -> list[str]:
        """The directories-only road probes: hop statements filtered on the far node's kind."""
        return [text for text in self.hops() if "vfs_entries.kind = " in text]

    def seeds(self) -> list[str]:
        return [
            text
            for text, _binds in self.statements
            if "vfs_edges" not in text and "vfs_entries" in text and " IN " in text
        ]


@contextmanager
def recording(storage: InMemoryStorage) -> Generator[Recorded]:
    recorded = Recorded()

    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        if is_statistics_statement(statement):
            return
        binds = len(parameters) if isinstance(parameters, (tuple, list, dict)) else 0
        recorded.statements.append((statement, binds))

    engine = storage._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        yield recorded
    finally:
        event.remove(engine, "before_cursor_execute", record)


async def _chain(storage: InMemoryStorage) -> None:
    """``a → b → c`` under ``/w``, written as the system actor, every edge weighted."""
    entries = [Entry(path=Path(path), content="x") for path in CHAIN]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    edges = [
        Edge(source=Path(CHAIN[0]), target=Path(CHAIN[1]), edge_type="imports", weight=1.0, distance=0.5),
        Edge(source=Path(CHAIN[1]), target=Path(CHAIN[2]), edge_type="imports", weight=2.0, distance=0.25),
    ]
    assert (await storage.mkedge(edges=edges, authority=SYSTEM)).success is True


def _nodes(result: Graph) -> dict[str, int]:
    return {str(node.path): node.depth for node in result.nodes}


def _edges(result: Graph) -> set[tuple[str, str, str]]:
    return {(str(edge.source), str(edge.target), edge.type) for edge in result.edges}


# ---------------------------------------------------------------------------
# The op name
# ---------------------------------------------------------------------------


async def test_the_backend_answers_traverse_with_its_own_op_name(storage: InMemoryStorage) -> None:
    # Mutant: leave one refusal or the builder's constant on the old op name.
    await _chain(storage)
    assert (await storage.write(entries=[Entry(path=Path("/w/lone.md"), content="x")], authority=SYSTEM)).success
    answer = await storage.traverse(method="outbound", path=Path(CHAIN[0]), depth=None)
    zero_depth = await storage.traverse(method="outbound", path=Path(CHAIN[0]), depth=0)
    meta_seed = await storage.traverse(method="outbound", path=Path("/.vfs/trash/w/a.md"))
    no_edges = await storage.traverse(method="outbound", path=Path("/w/lone.md"))
    too_many = await storage.traverse(
        method="outbound",
        path=Path(CHAIN[0]),
        edge_types=tuple(f"t{i}" for i in range(storage._host.membership_budget // 2 + 1)),
    )
    assert _nodes(answer) == {CHAIN[0]: 0, CHAIN[1]: 1, CHAIN[2]: 2} and _nodes(no_edges) == {"/w/lone.md": 0}
    assert zero_depth.errors[0].kind == meta_seed.errors[0].kind == ErrorKind.invalid
    assert [result.ops for result in (answer, zero_depth, meta_seed, no_edges, too_many)] == [("traverse",)] * 5
    assert TRAVERSE_OPS == ("traverse",)


# ---------------------------------------------------------------------------
# Rights on every hop
# ---------------------------------------------------------------------------


class TestRights:
    async def test_a_hidden_middle_node_cuts_the_walk_under_the_join(self, storage: InMemoryStorage) -> None:
        # Mutant: judge rows after the loop — c would be reached through b.
        await _chain(storage)
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for path in (CHAIN[0], CHAIN[2]):
            assert (await storage.grant(path=Path(path), principal="bob", level="read", authority=SYSTEM)).success
        cut = await storage.traverse(method="outbound", path=Path(CHAIN[0]), depth=None, authority=BOB)
        assert cut.success is True and _nodes(cut) == {CHAIN[0]: 0} and _edges(cut) == set()
        whole = await storage.traverse(method="outbound", path=Path(CHAIN[0]), depth=None, authority=SYSTEM)
        assert _nodes(whole) == {CHAIN[0]: 0, CHAIN[1]: 1, CHAIN[2]: 2}

    async def test_a_hidden_middle_node_cuts_the_walk_under_the_clause_fan(
        self, storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The generic floor: no range source and a starved bind budget, so
        # the view is several clauses merged per hop. Same answer.
        await _chain(storage)
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for path in (CHAIN[0], CHAIN[2], "/w/other.md"):
            assert (await storage.write(entries=[Entry(path=Path(path), content="x")], authority=SYSTEM)).success
            assert (await storage.grant(path=Path(path), principal="bob", level="read", authority=SYSTEM)).success
        with recording(storage) as joined:
            assert _nodes(await storage.traverse(method="outbound", path=Path(CHAIN[0]), authority=BOB)) == {
                CHAIN[0]: 0
            }
        unjoined = replace(storage._host.profile, range_source=None)
        monkeypatch.setattr(EngineHost, "profile", property(lambda _self: unjoined))
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda _self: 56))
        with recording(storage) as fanned:
            cut = await storage.traverse(method="outbound", path=Path(CHAIN[0]), depth=None, authority=BOB)
        assert cut.success is True and _nodes(cut) == {CHAIN[0]: 0}
        assert len(fanned.hops()) > len(joined.hops())
        whole = await storage.traverse(method="outbound", path=Path(CHAIN[0]), depth=None, authority=SYSTEM)
        assert _nodes(whole) == {CHAIN[0]: 0, CHAIN[1]: 1, CHAIN[2]: 2}

    async def test_a_list_node_is_passed_and_returned_bare(self, storage: InMemoryStorage) -> None:
        # Mutant: build the view at read — b would be dropped in SQL and c
        # never reached, while the leak test above still passed.
        await _chain(storage)
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for path, level in ((CHAIN[0], "read"), (CHAIN[1], "list"), (CHAIN[2], "read")):
            assert (await storage.grant(path=Path(path), principal="bob", level=level, authority=SYSTEM)).success
        result = await storage.traverse(method="outbound", path=Path(CHAIN[0]), depth=None, authority=BOB)
        assert _nodes(result) == {CHAIN[0]: 0, CHAIN[1]: 1, CHAIN[2]: 2}
        rows = {str(node.path): node for node in result.nodes}
        assert rows[CHAIN[1]].populated == {"path", "kind", "depth"} and rows[CHAIN[1]].kind == "file"
        assert rows[CHAIN[0]].populated > {"path", "kind", "depth", "version"}
        edges = {(str(edge.source), str(edge.target)): edge for edge in result.edges}
        for key in ((CHAIN[0], CHAIN[1]), (CHAIN[1], CHAIN[2])):
            assert edges[key].weight is None and edges[key].distance is None
            # An edge has no mask: the fields that hold a value are its names alone.
            assert set(edges[key].model_dump(exclude_none=True)) == {"path", "source", "type", "target"}
            assert edges[key].path == edges[key].source and edges[key].type == "imports"
        whole = await storage.traverse(method="outbound", path=Path(CHAIN[0]), depth=None, authority=SYSTEM)
        measured = next(edge for edge in whole.edges if edge.target == CHAIN[1])
        assert measured.weight == 1.0 and measured.distance == 0.5

    async def test_a_road_directory_is_passed_as_a_bare_node(self, storage: InMemoryStorage) -> None:
        # Mutant: skip the road probe — the walk over fs would stop at the
        # root while tree reaches the granted file.
        entries = [Entry(path=Path("/r/deep/file.md"), content="x"), Entry(path=Path("/r/other.md"), content="x")]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (
            await storage.grant(path=Path("/r/deep/file.md"), principal="bob", level="read", authority=SYSTEM)
        ).success
        with recording(storage) as recorded:
            walked = await storage.traverse(
                method="outbound", path=Path("/"), edge_types=("fs",), depth=None, authority=BOB
            )
        assert _nodes(walked) == {"/": 0, "/r": 1, "/r/deep": 2, "/r/deep/file.md": 3}
        rows = {str(node.path): node for node in walked.nodes}
        assert rows["/r"].populated == rows["/r/deep"].populated == {"path", "kind", "depth"}
        assert rows["/r/deep/file.md"].populated > {"path", "kind", "depth"}
        assert _edges(walked) == {("/", "/r", "fs"), ("/r", "/r/deep", "fs"), ("/r/deep", "/r/deep/file.md", "fs")}
        treed = await storage.tree(path=Path("/"), authority=BOB)
        assert {str(o.path) for o in treed.rows} | {"/"} == set(_nodes(walked))
        # Each of the four hops folds its road directory check into the hop statement itself (4 hops, not 8).
        assert len(recorded.probes()) == 4 and len(recorded.hops()) == 4

    async def test_anonymous_is_judged_at_the_seed_at_list(self, storage: InMemoryStorage) -> None:
        # A list posture lets anonymous walk and see bare nodes; a none
        # posture refuses the seed before any row is read.
        await _chain(storage)
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/w"), posture="list", authority=SYSTEM)).success is True
        with recording(storage) as recorded:
            bare = await storage.traverse(method="outbound", path=Path(CHAIN[0]), depth=None, authority=ANON)
        assert _nodes(bare) == {CHAIN[0]: 0, CHAIN[1]: 1, CHAIN[2]: 2}
        assert all(node.populated == {"path", "kind", "depth"} for node in bare.nodes)
        assert recorded.probes() == [] and len(recorded.hops()) == 3  # anonymous derives no road: no probe
        assert (await storage.write(entries=[Entry(path=Path("/x.md"), content="x")], authority=SYSTEM)).success
        refused = await storage.traverse(method="outbound", path=Path("/x.md"), authority=ANON)
        assert refused.success is False and refused.errors[0].kind == ErrorKind.unauthenticated


# ---------------------------------------------------------------------------
# Statements — what the walk issues, never how long it takes
# ---------------------------------------------------------------------------


class TestStatements:
    def test_the_hop_statement_carries_the_profiles_join_keyword(self) -> None:
        # The planner pin: a plain JOIN let SQLite drive from the tombstone
        # index (8.2 s for 1,000 seeds); the profile's keyword fixes it.
        tables = build_vfs_tables()
        request = GraphRequest("outbound", 1, (), (), False, None, frozenset({"path", "kind"}))
        for name, dialect, keyword in (
            ("sqlite", sqlite.dialect(), "CROSS JOIN"),
            ("postgresql", postgresql.dialect(), "JOIN"),
        ):
            site = Site(tables, PROFILES[name], 1_000, mint=TEST_MINT)
            stmt = hop_statement(site, request, "outbound", ["x", "y"], [tables.entry.c.path, tables.entry.c.kind])
            text = str(stmt.compile(dialect=dialect))
            assert f"vfs_edges {keyword} vfs_entries ON vfs_entries.entry_id = vfs_edges.target_id" in text
            assert "vfs_edges.edge_type != " in text  # the default never follows fs

    async def test_a_type_list_beyond_half_the_budget_is_invalid(self, storage: InMemoryStorage) -> None:
        await _chain(storage)
        budget = storage._host.membership_budget
        too_many = tuple(f"t{n}" for n in range(budget // 2 + 1))
        refused = await storage.traverse(method="outbound", path=Path(CHAIN[0]), edge_types=too_many)
        assert refused.success is False and refused.errors[0].kind == ErrorKind.invalid
        fine = await storage.traverse(method="outbound", path=Path(CHAIN[0]), edge_types=too_many[:-1])
        assert fine.success is True

    async def test_the_generic_floor_sends_one_hop_statement_per_direction_per_clause(
        self, storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Mutant: let the generic floor carry both arms in one statement,
        # which would union every clause of both directions into one.
        await _chain(storage)
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for path in (*CHAIN, "/w/other.md"):
            assert (await storage.write(entries=[Entry(path=Path(path), content="x")], authority=SYSTEM)).success
            assert (await storage.grant(path=Path(path), principal="bob", level="read", authority=SYSTEM)).success

        async def walk(who: Authority) -> Graph:
            return await storage.traverse(method="neighborhood", path=Path(CHAIN[1]), depth=1, authority=who)

        joined = {who: await walk(who) for who in (SYSTEM, BOB)}
        unjoined = replace(storage._host.profile, range_source=None)
        monkeypatch.setattr(EngineHost, "profile", property(lambda _self: unjoined))
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda _self: 56))
        for who, per_direction in ((SYSTEM, 1), (BOB, 5)):
            with recording(storage) as fanned:
                result = await walk(who)
            assert result.success is True
            assert _nodes(result) == _nodes(joined[who]) == {CHAIN[1]: 0, CHAIN[0]: 1, CHAIN[2]: 1}
            assert _edges(result) == _edges(joined[who])
            hops = fanned.hops()
            assert not any("UNION" in text for text in hops)
            outbound = [text for text in hops if "vfs_entries.entry_id = vfs_edges.target_id" in text]
            inbound = [text for text in hops if "vfs_entries.entry_id = vfs_edges.source_id" in text]
            assert len(outbound) == len(inbound) == per_direction and len(hops) == 2 * per_direction

    async def test_the_walk_stops_at_limit_before_the_next_hop(self, storage: InMemoryStorage) -> None:
        # Mutant: drop the early stop — a second hop statement would run.
        await _chain(storage)
        with recording(storage) as recorded:
            result = await storage.traverse(method="outbound", path=Path(CHAIN[0]), depth=None, limit=2)
        assert _nodes(result) == {CHAIN[0]: 0, CHAIN[1]: 1}
        assert len(recorded.hops()) == 1
        assert result.errors[0].data == {"limit": 2, "nodes_found": 2, "depth_reached": 1}

    @pytest.mark.slow
    @pytest.mark.parametrize("budget", [None, 1_000], ids=["sqlite", "in_list_budget=1000"])
    async def test_ten_thousand_seeds_issue_the_declared_statement_count(
        self, storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch, budget: int | None
    ) -> None:
        # ceil(S / B) seed statements, Σ_h ceil(|F_h| / B) hop statements,
        # ceil(|U| / B) induced statements; no statement over the bind cap.
        # Mutant: fetch the induced edges unchunked.
        count = 10_000
        seeds = [f"/s/{n:05}.md" for n in range(count)]
        targets = [f"/t/{n:05}.md" for n in range(count)]
        entries = [Entry(path=Path(path), content="x") for path in (*seeds, *targets)]
        assert (await storage.write(entries=entries, parents=True)).success is True
        edges = [Edge(source=Path(seeds[n]), target=Path(targets[n]), edge_type="imports") for n in range(count)]
        edges += [
            Edge(source=Path(targets[n]), target=Path(targets[n + 1]), edge_type="imports") for n in range(count - 1)
        ]
        assert (await storage.mkedge(edges=edges)).success is True
        if budget is not None:
            narrowed = replace(storage._host.profile, in_list_budget=budget)
            monkeypatch.setattr(EngineHost, "profile", property(lambda _self: narrowed))
        chunk = storage._host.membership_budget
        cap = storage._host.parameter_budget
        batch = [Path(path) for path in seeds]
        for depth, frontiers, unexpanded in ((1, [count], count), (2, [count, count], 0)):
            with recording(storage) as recorded:
                result = await storage.traverse(method="outbound", paths=batch, depth=depth, limit=None)
            assert result.success is True and len(_nodes(result)) == 2 * count
            expected_hops = sum(math.ceil(size / chunk) for size in frontiers) + math.ceil(unexpanded / chunk)
            assert len(recorded.seeds()) == math.ceil(count / chunk)
            assert len(recorded.edges()) == expected_hops
            assert all(binds <= cap for _text, binds in recorded.statements)

    @pytest.mark.slow
    async def test_the_cycle_bomb_issues_two_hop_statements_at_any_depth(self, storage: InMemoryStorage) -> None:
        # A 200-node fully connected cluster: the second hop finds nothing
        # new and the walk stops; every node was expanded, so no induced
        # fetch runs. The recursive statement would enumerate 1.58 billion paths.
        nodes = [f"/k/{n:03}.md" for n in range(200)]
        assert (await storage.write(entries=[Entry(path=Path(p), content="x") for p in nodes], parents=True)).success
        edges = [Edge(source=Path(a), target=Path(b), edge_type="calls") for a in nodes for b in nodes if a != b]
        assert (await storage.mkedge(edges=edges)).success is True
        with recording(storage) as recorded:
            result = await storage.traverse(method="outbound", path=Path(nodes[0]), depth=4, limit=None)
        assert len(_nodes(result)) == 200 and len(_edges(result)) == 199 * 200
        assert len(recorded.seeds()) == 1 and len(recorded.edges()) == 2

    @pytest.mark.slow
    async def test_meet_stops_when_the_seeds_join(self, storage: InMemoryStorage) -> None:
        # 1,000 seeds, each two hops from one hub: the hub is claimed on the
        # second hop and every other seed meets it there; no third hop runs.
        # Mutant: drop the connected check.
        count = 1_000
        seeds = [f"/q/s{n:04}.md" for n in range(count)]
        middles = [f"/q/m{n:04}.md" for n in range(count)]
        entries = [Entry(path=Path(p), content="x") for p in (*seeds, *middles, "/q/hub.md")]
        assert (await storage.write(entries=entries, parents=True)).success is True
        edges = [Edge(source=Path(seeds[n]), target=Path(middles[n]), edge_type="r") for n in range(count)]
        edges += [Edge(source=Path(middles[n]), target=Path("/q/hub.md"), edge_type="r") for n in range(count)]
        assert (await storage.mkedge(edges=edges)).success is True
        batch = [Path(path) for path in seeds]
        with recording(storage) as recorded:
            result = await storage.traverse(method="meet", paths=batch, depth=None, limit=None)
        assert result.success is True and result.errors == []
        assert len(_nodes(result)) == 2 * count + 1 and len(_edges(result)) == 2 * count
        # two hops and the induced fetch of the one unexpanded node, each one statement for both directions
        assert len(recorded.hops()) == 2 and len(recorded.edges()) == 3


# ---------------------------------------------------------------------------
# Parity with the oracles on random digraphs
# ---------------------------------------------------------------------------


def _random_graph(rng: random.Random, size: int = 12) -> tuple[list[str], list[tuple[str, str, str]]]:
    nodes = [f"/n/{n:02}.md" for n in range(size)]
    edges: set[tuple[str, str, str]] = set()
    for _ in range(2 * size):
        source, target = rng.sample(nodes, 2)
        edges.add((source, target, rng.choice(("imports", "refs"))))
    return nodes, sorted(edges)


async def _agree(seed: int) -> None:
    rng = random.Random(seed)
    nodes, edges = _random_graph(rng)
    storage = InMemoryStorage()
    try:
        assert (await storage.write(entries=[Entry(path=Path(p), content="x") for p in nodes], parents=True)).success
        rows = [Edge(source=Path(s), target=Path(t), edge_type=k) for s, t, k in edges]
        assert (await storage.mkedge(edges=rows)).success is True
        method = rng.choice(("outbound", "inbound", "neighborhood"))
        depth = rng.choice((1, 2, 3, None))
        start = rng.sample(nodes, rng.choice((1, 2)))
        walked = await storage.traverse(method=method, paths=[Path(p) for p in start], depth=depth, limit=None)
        expected = graph_walk.walk(edges, start, method, depth)
        assert _nodes(walked) == expected, (seed, method, depth, start)
        assert _edges(walked) == graph_walk.induced(edges, expected), (seed, method, depth, start)
        meeters = rng.sample(nodes, rng.choice((2, 3)))
        for minimal in (False, True):
            met = await storage.traverse(
                method="meet",
                paths=[Path(p) for p in meeters],
                depth=None,
                limit=None,
                minimal=minimal,
            )
            reference = meeting_subgraph.meet(edges, meeters, minimal=minimal)
            assert _nodes(met) == reference.depths, (seed, meeters, minimal)
            assert _edges(met) == graph_walk.induced(edges, reference.depths), (seed, meeters, minimal)
            records = [e for e in met.errors if e.severity == Severity.info]
            assert bool(records) == (reference.components > 1), (seed, meeters)
    finally:
        await storage.close()


@pytest.mark.parametrize("seed", range(12))
async def test_the_walk_and_the_meeting_agree_with_the_oracles(seed: int) -> None:
    await _agree(seed)


@pytest.mark.slow
@pytest.mark.parametrize("seed", range(12, 200))
async def test_two_hundred_random_digraphs_agree_with_the_oracles(seed: int) -> None:
    await _agree(seed)


# ---------------------------------------------------------------------------
# Parity with the oracles as a caller with partial rights
# ---------------------------------------------------------------------------

BARE = frozenset({"path", "kind", "depth"})
"""What a node the caller may name and not read carries."""


@asynccontextmanager
async def _in_memory() -> AsyncGenerator[InMemoryStorage]:
    storage = InMemoryStorage()
    try:
        yield storage
    finally:
        await storage.close()


async def _write_world(storage: DatabaseStorage, world: GrantWorld, edges: list[tuple[str, str, str]]) -> None:
    """*world*'s files, postures, grants and memberships, and *edges*, each with both measures."""
    entries = [Entry(path=Path(path), content="x", owner_id=owner) for path, owner in sorted(world.owners.items())]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    rows = [Edge(source=Path(s), target=Path(t), edge_type=k, weight=2.0, distance=0.5) for s, t, k in edges]
    assert (await storage.mkedge(edges=rows, authority=SYSTEM)).success is True
    for row in world.grants:
        at = Path(row.path_prefix)
        if row.principal_id == EVERYONE_NAME:
            result = await storage.set_posture(path=at, posture=row.level, authority=SYSTEM)
        else:
            result = await storage.grant(path=at, principal=row.principal_id, level=row.level, authority=SYSTEM)
        assert result.success is True, result.errors
    for member, groups in world.member_of.items():
        for group in sorted(groups):
            assert (await storage.add_member(group=group, member=member, authority=SYSTEM)).success is True


def _caller(subjects: tuple[str, ...]) -> Authority:
    principals = {Principal(subject) for subject in subjects}
    if len(principals) == 1:
        return Authority.of(*principals)
    return Authority.on_behalf_of(principals, actor=Principal("agent", kind="service"))


@pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *ENGINE_LEGS])
@pytest.mark.parametrize("seed", range(1, 5))
async def test_a_partial_callers_walk_and_meeting_agree_with_the_oracles(env_var: str | None, seed: int) -> None:
    """Guards a walk that shows, or passes through, what its caller may not name, and one that stops short.

    A random world of postures, grants, nested groups and owners, closed at its root, stands over a random
    graph of files and directories. The oracle walks the edges whose two ends the caller may name: the rows it holds at
    ``list``, and the directories on the road to one. A node it cannot read is bare, and an edge that
    touches one carries no measure. A seed it may not name starts nothing and is not told apart.
    """
    rng = random.Random(seed)
    world = random_world(rng)
    world.grants[0] = GrantRow(EVERYONE_NAME, "/", "none")
    drawn = {(*rng.sample(PATHS, 2), rng.choice(("imports", "refs"))) for _ in range(3 * len(PATHS))}
    edges = sorted((source, target, kind) for source, target, kind in drawn)
    cuts = roads = bare = 0
    async with server_storage(env_var) if env_var else _in_memory() as storage:
        await _write_world(storage, world, edges)
        for subjects in SUBJECT_SETS:
            who = _caller(subjects)
            held = {path for path in PATHS if set_rank(world, subjects, path) >= LEVEL_RANK["list"]}
            read = {path for path in PATHS if set_rank(world, subjects, path) >= LEVEL_RANK["read"]}
            road = {d for d in DIRECTORIES if d not in held and any(path.startswith(d + "/") for path in held)}
            named = held | road
            seen = [edge for edge in edges if edge[0] in named and edge[1] in named]
            for method in ("outbound", "inbound", "neighborhood", "meet"):
                starts = rng.sample(PATHS, 3)
                lawful = [path for path in starts if path in named]
                at = (seed, subjects, method, starts)
                answer = await storage.traverse(
                    method=method, paths=[Path(p) for p in starts], depth=None, limit=None, authority=who
                )
                if method == "meet":
                    reference = meeting_subgraph.meet(seen, lawful)
                    expected = reference.depths
                    records = [error for error in answer.errors if error.severity == Severity.info]
                    assert bool(records) == (reference.components > 1), at
                    assert all(record.data is not None and record.data["seeds"] == len(lawful) for record in records)
                else:
                    expected = graph_walk.walk(seen, lawful, method, None)
                    assert answer.errors == [], at
                assert _nodes(answer) == expected, at
                assert _edges(answer) == graph_walk.induced(seen, expected), at
                assert {str(n.path) for n in answer.nodes if n.populated == BARE} == set(expected) - read, at
                for edge in answer.edges:
                    whole = {str(edge.source), str(edge.target)} <= read
                    assert (edge.weight, edge.distance) == ((2.0, 0.5) if whole else (None, None)), (at, edge)
                cuts += len(named) < len(PATHS)
                roads += bool(road & set(expected))
                bare += bool(set(expected) - read)
    assert cuts and roads and bare, (cuts, roads, bare)


# ---------------------------------------------------------------------------
# Pruning
# ---------------------------------------------------------------------------


async def test_minimal_strips_the_leaf_a_removal_leaves_behind(storage: InMemoryStorage) -> None:
    # a→n→o→m→b and a→x→m join a and b twice; x→c makes x a bridge too.
    # n is the lowest-path non-articulation node: dropping it leaves o
    # hanging off m alone, and the strip takes o with it.
    # Mutant: strip once instead of to the fixed point.
    nodes = {name: f"/z/{name}.md" for name in "abcnomx"}
    assert (
        await storage.write(entries=[Entry(path=Path(p), content="x") for p in nodes.values()], parents=True)
    ).success
    edges = [("a", "n"), ("n", "o"), ("o", "m"), ("m", "b"), ("a", "x"), ("x", "c"), ("x", "m")]
    rows = [Edge(source=Path(nodes[s]), target=Path(nodes[t]), edge_type="r") for s, t in edges]
    assert (await storage.mkedge(edges=rows)).success is True
    seeds = [Path(nodes[name]) for name in "abc"]
    both = await storage.traverse(method="meet", paths=seeds, depth=None, limit=None)
    minimal = await storage.traverse(method="meet", paths=seeds, depth=None, limit=None, minimal=True)
    assert set(_nodes(both)) == set(nodes.values())
    assert set(_nodes(minimal)) == {nodes[name] for name in "abcmx"}
    triples = [(nodes[s], nodes[t], "r") for s, t in edges]
    names = [nodes[name] for name in "abc"]
    assert _nodes(both) == meeting_subgraph.meet(triples, names).depths
    assert _nodes(minimal) == meeting_subgraph.meet(triples, names, minimal=True).depths


# ---------------------------------------------------------------------------
# Seeds and columns
# ---------------------------------------------------------------------------


async def test_a_seed_in_paths_starts_the_walk_and_columns_narrow_the_rows(storage: InMemoryStorage) -> None:
    # A path in the batch form seeds the walk as the single path does; columns
    # select the fields a whole node carries, never a body.
    await _chain(storage)
    result = await storage.traverse(
        method="outbound", paths=[Path(CHAIN[0])], columns=frozenset({"size_bytes", "content"})
    )
    assert _nodes(result) == {CHAIN[0]: 0, CHAIN[1]: 1}
    rows = result.nodes
    assert all(o.populated == {"path", "kind", "version", "vid", "size_bytes", "depth"} for o in rows)
    assert all(o.content is None and o.size_bytes == 1 for o in rows)


async def test_traverse_stops_with_wall_truncation_warning_when_deadline_expires(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An expired deadline cuts a multi-hop traverse short and emits a truncation warning."""
    await _chain(storage)
    orig_after = Deadline.after
    monkeypatch.setattr(traverse_module.Deadline, "after", classmethod(lambda _cls, _secs: orig_after(0.0)))
    result = await storage.traverse(method="outbound", path=Path(CHAIN[0]), depth=5)
    assert result.success is True
    assert any(e.kind is ErrorKind.truncated and e.severity is Severity.warning for e in result.errors)
    assert CHAIN[2] not in _nodes(result)


@pytest.mark.parametrize("who", [SYSTEM, BOB], ids=["the system actor", "a caller with partial rights"])
@pytest.mark.parametrize("method", ["outbound", "meet"])
async def test_a_walk_the_wall_ends_part_way_keeps_what_it_reached_and_says_it_was_cut(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch, method: str, who: Authority
) -> None:
    """Guards every read of the deadline in both walks: a cut that raises, invents a node, or goes unsaid.

    The clock goes late at each read in turn, before a hop, inside one and after one. bob holds
    ``read`` on the chain alone under posture ``none``, so his hops are narrowed and probe the road.
    """
    chain = [f"/long/n{number}.md" for number in range(6)]
    entries = [Entry(path=Path(path), content="x") for path in chain]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    edges = [Edge(source=Path(near), target=Path(far), edge_type="cites") for near, far in itertools.pairwise(chain)]
    assert (await storage.mkedge(edges=edges, authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    for path in chain:
        assert (await storage.grant(path=Path(path), principal="bob", level="read", authority=SYSTEM)).success
    seeds = [Path(chain[0]), Path(chain[-1])] if method == "meet" else [Path(chain[0])]

    async def walked() -> Graph:
        return await storage.traverse(method=method, paths=seeds, depth=None, authority=who)

    monkeypatch.setattr("vfs.deadline.monotonic", lambda: 0.0)
    whole = await walked()
    assert (set(_nodes(whole)), list(whole.errors)) == (set(chain), [])
    cuts = await answers_cut_at_each_read(monkeypatch, walked)
    reached = sorted({len(cut.nodes) for cut in cuts})
    # A cut before seeds yields 0 nodes; a cut meeting after seeds leaves its seeds; outbound keeps each level.
    assert reached == ([0, 2] if method == "meet" else [0, 1, 2, 3, 4, 5, 6])
    for cut in cuts:
        assert cut.success is True
        assert set(_nodes(cut)) <= set(chain)
        assert _edges(cut) <= _edges(whole)
        walls = [error for error in cut.errors if at_the_wall(error)]
        assert [wall.severity for wall in walls] == [Severity.warning]
        assert walls[0].message.endswith("lower depth or limit, or narrow edge_types")


async def test_traverse_minimal_prune_and_induced_edges_stop_when_deadline_expires(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: ``prune(..., minimal=True)`` and ``induced_edges`` running past an expired wall-time deadline."""
    names = {ch: f"/g/{ch}.md" for ch in "abcnomxy"}
    entries = [Entry(path=Path(path), content="x") for path in names.values()]
    assert (await storage.write(entries=entries, parents=True)).success is True
    # Bridge cycle keeps removable non-articulation nodes so minimal pruning takes multiple iterations.
    pairs = [("a", "n"), ("n", "o"), ("o", "m"), ("m", "b"), ("a", "x"), ("x", "c"), ("x", "m"), ("a", "y"), ("n", "x")]
    edges = [Edge(source=Path(names[a]), target=Path(names[b]), edge_type="cites") for a, b in pairs]
    assert (await storage.mkedge(edges=edges)).success is True

    # 1. Expire during minimal prune iteration 1 (running off the event loop): iteration 2 stops with wall warning.
    prune_calls = [0]
    prune_threads: list[str] = []
    now = [0.0]
    real_articulation = traverse_module._articulation_points

    def expire_during_prune(kept: set[str], adjacency: dict[str, set[str]]) -> set[str]:
        prune_calls[0] += 1
        prune_threads.append(threading.current_thread().name)
        res = real_articulation(kept, adjacency)
        now[0] = 999.0
        return res

    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    monkeypatch.setattr(traverse_module, "_articulation_points", expire_during_prune)
    seeds = [Path(names["a"]), Path(names["b"]), Path(names["c"])]
    pruned = await storage.traverse(method="meet", paths=seeds, minimal=True, depth=None, limit=None)
    assert pruned.success is True
    assert any(at_the_wall(e) for e in pruned.errors)
    assert prune_calls[0] == 1
    assert any(name.startswith("vfs-offload") for name in prune_threads), prune_threads

    # 2. Expire during multi-chunk induced_edges fetch (membership_budget=1): stops fetching remaining chunks.
    monkeypatch.setattr(traverse_module, "_articulation_points", real_articulation)
    monkeypatch.setattr(EngineHost, "membership_budget", property(lambda _self: 1))
    now[0] = 0.0
    edge_queries = [0]

    def on_exec(_conn: object, _cursor: object, stmt: str, *_args: object) -> None:
        if "vfs_edges" in stmt and "JOIN" not in stmt.upper():
            edge_queries[0] += 1
            now[0] = 999.0

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", on_exec)
    try:
        out = await storage.traverse(method="outbound", path=Path(names["a"]), depth=1)
    finally:
        event.remove(storage._host.engine.sync_engine, "before_cursor_execute", on_exec)
    assert out.success is True
    assert any(at_the_wall(e) for e in out.errors)
    assert edge_queries[0] == 1

    # 3. Expire during resolve_seeds chunk fetch and before resolve_seeds road probe.
    now[0] = 0.0
    reads = [0]

    def expire_second_read() -> float:
        reads[0] += 1
        return 999.0 if reads[0] >= 2 else 0.0

    monkeypatch.setattr("vfs.deadline.monotonic", expire_second_read)
    seed_cut = await storage.traverse(method="outbound", paths=[Path(names["a"]), Path(names["b"])], depth=1)
    assert seed_cut.success is True and seed_cut.nodes == ()
    assert any(at_the_wall(e) for e in seed_cut.errors)

    reads[0] = 0

    def expire_third_read() -> float:
        reads[0] += 1
        return 999.0 if reads[0] >= 3 else 0.0

    monkeypatch.setattr("vfs.deadline.monotonic", expire_third_read)
    partial_seed = await storage.traverse(method="meet", paths=[Path(names["a"]), Path(names["b"])], depth=1)
    assert partial_seed.success is True and _nodes(partial_seed) == {names["a"]: 0}
    assert any(at_the_wall(e) for e in partial_seed.errors)

    # Road-probe deadline expiry: bob holds read on /g/a.md under posture none so /g is a road door.
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    assert (await storage.grant(path=Path(names["a"]), principal="bob", level="read", authority=SYSTEM)).success
    reads[0] = 0
    monkeypatch.setattr("vfs.deadline.monotonic", expire_third_read)
    road_cut = await storage.traverse(method="outbound", path=Path("/g"), depth=1, authority=BOB)
    assert road_cut.success is True and road_cut.nodes == ()
    assert any(at_the_wall(e) for e in road_cut.errors)

    # Multi-hop leaf peel: a 3-node dead branch off a seed peels to the seed in linear time.
    walk = traverse_module.Walk(nodes={})
    for u, v in (("s1", "p1"), ("p1", "p2"), ("p2", "p3")):
        walk.see(traverse_module.WalkEdge(u, v, "cites", None, None))
    assert traverse_module._strip_leaves(walk, {"s1", "p1", "p2", "p3"}, {"s1"}) == {"s1"}


async def test_traverse_hop_uses_row_predicate_without_materializing_visible_entries(
    storage: InMemoryStorage,
) -> None:
    """Partial named traverse filters reached far nodes directly per hop and folds road directories into one query."""
    entries = [
        Entry(path=Path("/u/seed.md"), content="seed"),
        Entry(path=Path("/u/vis.md"), content="vis"),
        Entry(path=Path("/h/secret.md"), content="secret"),
        Entry(path=Path("/h/road_dir/child.md"), content="child"),
        Entry(path=Path("/h/dead_dir/hidden.md"), content="hidden"),
        *(Entry(path=Path(f"/s/f{i:03d}.md"), content="x") for i in range(40)),
    ]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    for path in ("/u/seed.md", "/u/vis.md", "/h/road_dir/child.md", *(f"/s/f{i:03d}.md" for i in range(40))):
        assert (await storage.grant(path=Path(path), principal="bob", level="read", authority=SYSTEM)).success is True
    edges = [
        Edge(source=Path("/u/seed.md"), target=Path("/u/vis.md"), edge_type="refs"),
        Edge(source=Path("/u/seed.md"), target=Path("/h/secret.md"), edge_type="refs"),
        Edge(source=Path("/u/seed.md"), target=Path("/h/road_dir"), edge_type="refs"),
        Edge(source=Path("/u/seed.md"), target=Path("/h/dead_dir"), edge_type="refs"),
        Edge(source=Path("/h/secret.md"), target=Path("/s/f000.md"), edge_type="refs"),
        Edge(source=Path("/h/road_dir"), target=Path("/h/road_dir/child.md"), edge_type="refs"),
    ]
    assert (await storage.mkedge(edges=edges, authority=SYSTEM)).success is True
    assert (await storage.stat(path=Path("/u/seed.md"), authority=BOB)).success is True

    with recording(storage) as rec:
        walked = await storage.traverse(method="outbound", path=Path("/u/seed.md"), depth=2, authority=BOB)
    assert walked.success is True
    assert _nodes(walked) == {
        "/u/seed.md": 0,
        "/u/vis.md": 1,
        "/h/road_dir": 1,
        "/h/road_dir/child.md": 2,
    }
    assert _edges(walked) == {
        ("/u/seed.md", "/u/vis.md", "refs"),
        ("/u/seed.md", "/h/road_dir", "refs"),
        ("/h/road_dir", "/h/road_dir/child.md", "refs"),
    }
    # Two hops, one statement per hop (road check folded in) and no full-corpus visible_entries CTE.
    assert len(rec.hops()) == 2, rec.hops()
    assert not any("WITH visible" in sql for sql in rec.hops()), rec.hops()


async def test_traverse_road_directories_under_whole_folded_and_generic_views(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whole views pass unmodified; folded and generic-floor road probes both respect wall-time expiry."""
    entries = [
        Entry(path=Path("/u/seed.md"), content="seed"),
        Entry(path=Path("/h/road_dir/child.md"), content="child"),
    ]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    edges = [
        Edge(source=Path("/u/seed.md"), target=Path("/h/road_dir"), edge_type="refs"),
        Edge(source=Path("/h/road_dir"), target=Path("/h/road_dir/child.md"), edge_type="refs"),
    ]
    assert (await storage.mkedge(edges=edges, authority=SYSTEM)).success is True

    # Whole view at list (mount-wide list grant, no read at /): filter_rows leaves stmt unchanged, nodes come back bare.
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    assert (await storage.grant(path=Path("/"), principal="bob", level="list", authority=SYSTEM)).success is True
    whole_list = await storage.traverse(method="outbound", path=Path("/u/seed.md"), depth=2, authority=BOB)
    assert _nodes(whole_list) == {"/u/seed.md": 0, "/h/road_dir": 1, "/h/road_dir/child.md": 2}
    assert all(node.populated == {"path", "kind", "depth"} for node in whole_list.nodes)
    assert (await storage.revoke(path=Path("/"), principal="bob", authority=SYSTEM)).success is True

    for path in ("/u/seed.md", "/h/road_dir/child.md"):
        assert (await storage.grant(path=Path(path), principal="bob", level="read", authority=SYSTEM)).success is True

    async def walk_bob() -> Graph:
        return await storage.traverse(method="outbound", path=Path("/u/seed.md"), depth=2, authority=BOB)

    # Folded road check cut at every deadline read.
    cuts = await answers_cut_at_each_read(monkeypatch, walk_bob)
    assert all(cut.success and any(at_the_wall(e) for e in cut.errors) for cut in cuts)

    # Generic floor (no range source): separate _road_rows probe resolves /h/road_dir and respects deadlines.
    unjoined = replace(storage._host.profile, range_source=None)
    monkeypatch.setattr(EngineHost, "profile", property(lambda _self: unjoined))
    generic = await walk_bob()
    assert _nodes(generic) == {"/u/seed.md": 0, "/h/road_dir": 1, "/h/road_dir/child.md": 2}
    generic_cuts = await answers_cut_at_each_read(monkeypatch, walk_bob)
    assert all(cut.success and any(at_the_wall(e) for e in cut.errors) for cut in generic_cuts)


async def test_traverse_ancestor_prefix_and_sealed_carved_opens_agree(storage: InMemoryStorage) -> None:
    """With >8 subtree grants plus a /tmp seal, deep/UTF-8 descendants pass while siblings and sealed paths cut."""
    storage.keep_session_folders()
    entries = [
        Entry(path=Path("/g/seed.md"), content="seed"),
        Entry(path=Path("/g/open/a/b/ok.md"), content="ok"),
        Entry(path=Path("/g/open/日本語/ファイル.md"), content="utf8"),
        Entry(path=Path("/g/open-nope/x.md"), content="nope"),
        Entry(path=Path("/g/open.c"), content="nope"),
        Entry(path=Path("/tmp/secret.md"), content="secret"),
        *(Entry(path=Path(f"/extra/d{i:02d}/f.md"), content="x") for i in range(12)),
    ]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    for path in ("/g/seed.md", "/g/open", *(f"/extra/d{i:02d}" for i in range(12))):
        assert (await storage.grant(path=Path(path), principal="bob", level="read", authority=SYSTEM)).success is True
    edges = [
        Edge(source=Path("/g/seed.md"), target=Path("/g/open/a/b/ok.md"), edge_type="refs"),
        Edge(source=Path("/g/seed.md"), target=Path("/g/open/日本語/ファイル.md"), edge_type="refs"),
        Edge(source=Path("/g/seed.md"), target=Path("/g/open-nope/x.md"), edge_type="refs"),
        Edge(source=Path("/g/seed.md"), target=Path("/g/open.c"), edge_type="refs"),
        Edge(source=Path("/g/seed.md"), target=Path("/tmp/secret.md"), edge_type="refs"),
    ]
    assert (await storage.mkedge(edges=edges, authority=SYSTEM)).success is True
    walked = await storage.traverse(method="outbound", path=Path("/g/seed.md"), depth=2, authority=BOB)
    assert walked.success is True
    assert _nodes(walked) == {
        "/g/seed.md": 0,
        "/g/open/a/b/ok.md": 1,
        "/g/open/日本語/ファイル.md": 1,
    }


def test_traverse_hop_deducts_visibility_binds_under_multi_subject_and_generic_floor() -> None:
    """Full-chunk hops deduct row_visible/clause binds so 64-subject partial views stay under parameter_budget."""
    tables = build_vfs_tables()
    cap = 32_700
    request = GraphRequest("outbound", 1, (), (), False, None, frozenset({"path", "kind"}))
    # 64 subjects, each with 8 distinct opens (worst-case multi-subject partial owners).
    arms = tuple(OwnerArm(f"g{s:02d}", tuple(f"/s{s:02d}/p{k}" for k in range(8))) for s in range(64))
    rights = Rights("list", cover("/grant"), arms)
    resolution = Resolution({rights.level: rights})
    cols = [tables.entry.c.entry_id, tables.entry.c.path, tables.entry.c.kind]
    for profile, dialect in ((SQLITE, sqlite.dialect()), (POSTGRESQL, postgresql.dialect())):
        mb = membership_budget(profile, cap)
        view = Visibility(resolution, "list", tables, profile, mb, cap)
        site = Site(tables, profile, mb, mint=TEST_MINT)
        extra = view.filter_binds(include_directories=True)
        budget = frontier_budget(site, request, extra_binds=extra)
        assert budget < mb
        stmt = hop_statement(site, request, "outbound", [f"id{i}" for i in range(budget)], cols)
        stmts, folded = view.filter_rows(stmt, include_directories=True)
        assert folded is True and len(stmts) == 1
        compiled = stmts[0].compile(dialect=dialect, compile_kwargs={"render_postcompile": True})
        assert len(compiled.params) <= cap

    # Generic floor with tight budget also deducts clause binds cleanly.
    g_cap = 80
    g_mb = membership_budget(GENERIC, g_cap)
    g_view = Visibility(resolution, "list", tables, GENERIC, g_mb, g_cap)
    g_site = Site(tables, GENERIC, g_mb, mint=TEST_MINT)
    g_extra = g_view.filter_binds(include_directories=True)
    g_budget = frontier_budget(g_site, request, extra_binds=g_extra)
    assert g_extra > 0 and g_budget >= 1
    g_stmt = hop_statement(g_site, request, "outbound", [f"id{i}" for i in range(g_budget)], cols)
    g_stmts, g_folded = g_view.filter_rows(g_stmt, include_directories=True)
    assert g_folded is False
    assert all(
        len(s.compile(dialect=sqlite.dialect(), compile_kwargs={"render_postcompile": True}).params) <= g_cap
        for s in g_stmts
    )


@pytest.mark.parametrize(
    ("profile", "dialect", "cap"), [(SQLITE, sqlite.dialect(), 32_766), (POSTGRESQL, postgresql.dialect(), 32_767)]
)
def test_both_arms_of_a_full_chunk_fit_the_engines_binds(profile, dialect, cap: int) -> None:
    """Guards: a two-arm hop chunked as if it carried one arm, which binds the frontier twice past the engine's cap."""
    tables = build_vfs_tables()
    request = GraphRequest("neighborhood", 1, (), (), False, None, frozenset({"path", "kind"}))
    arms = tuple(OwnerArm(f"g{s:02d}", tuple(f"/s{s:02d}/p{k}" for k in range(8))) for s in range(64))
    resolution = Resolution({"list": Rights("list", cover("/grant"), arms)})
    budget = membership_budget(profile, cap)
    view = Visibility(resolution, "list", tables, profile, budget, cap)
    site = Site(tables, profile, budget, mint=TEST_MINT)
    extra = view.filter_binds(include_directories=True)
    assert traverse_module.arms_together(site, request, extra_binds=extra) == 2
    chunk = [f"id{i}" for i in range(frontier_budget(site, request, extra_binds=extra, arms=2))]
    columns = [tables.entry.c.entry_id, tables.entry.c.path, tables.entry.c.kind]
    statements, folded = traverse_module._hop_statements(site, request, ("outbound", "inbound"), chunk, columns, view)
    assert folded is True and len(statements) == 1
    assert len(statements[0].compile(dialect=dialect, compile_kwargs={"render_postcompile": True}).params) <= cap
    # A type list too long to bind in both arms keeps one statement a direction.
    crowded = request._replace(edge_types=tuple(f"t{n}" for n in range(budget // 2)))
    assert traverse_module.arms_together(site, crowded, extra_binds=extra) == 1


class _Kept:
    """A session that keeps every statement it is sent and answers each with no rows."""

    def __init__(self) -> None:
        self.sent: list[Any] = []

    async def execute(self, statement: Any) -> Any:
        self.sent.append(statement)
        return _NoRows()


class _NoRows:
    def mappings(self) -> list[Any]:
        return []


@pytest.mark.parametrize(
    ("profile", "dialect", "cap"), [(SQLITE, sqlite.dialect(), 32_766), (POSTGRESQL, postgresql.dialect(), 32_767)]
)
@pytest.mark.parametrize("method", ["outbound", "neighborhood"])
async def test_the_induced_fetch_counts_its_type_list_against_the_binds(profile, dialect, cap: int, method) -> None:
    """Guards: an induced fetch that sends one statement while its type list and both id lists overrun the budget."""
    tables = build_vfs_tables()
    budget = membership_budget(profile, cap)
    site = Site(tables, profile, budget, mint=TEST_MINT)
    edge_types, edge_types_not = tuple(f"t{n}" for n in range(100)), tuple(f"x{n}" for n in range(100))
    request = GraphRequest(method, 1, edge_types, edge_types_not, False, None, frozenset({"path", "kind"}))
    types = len(edge_types) + len(edge_types_not)
    room = budget - types
    edge = room // 2
    for extra in (0, 1):
        # Both directions list the unexpanded twice; one lists it beside every kept node.
        both = len(request.directions) > 1
        unexpanded = [f"u{n}" for n in range(edge + (extra if both else 0))]
        others = 0 if both else room - 2 * edge + extra
        kept = {*unexpanded, *(f"k{n}" for n in range(others))}
        far = len(unexpanded) if both else len(kept)
        assert (types + len(unexpanded) + far <= budget) is (extra == 0)
        session = _Kept()
        found, walled = await traverse_module.induced_edges(
            cast("AsyncSession", session), site, request, unexpanded, kept
        )
        assert found == [] and walled is False
        params = [
            len(sent.compile(dialect=dialect, compile_kwargs={"render_postcompile": True}).params)
            for sent in session.sent
        ]
        if extra == 0:
            assert params == [types + len(unexpanded) + far]
        else:
            assert params == [types + len(unexpanded)] * len(request.directions)
        assert all(count <= cap for count in params)
