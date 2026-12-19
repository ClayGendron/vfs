"""The workloads, one list per front, each naming the reference-deployment row that puts it in the harness.

A front is run on one disposable database. A workload is data: a call on a storage, the caller,
and how each call is prepared (:class:`meter.Workload`); ``meter.measure`` runs it.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from vfs import Authority, ByteRange, Entry, Path, Principal, ResolvedPair, ScopeChannel

from . import shapes
from .corpus import EMBED_DIM, GDRIVE_PROFILES
from .gate import (
    AFTER_CHANGES,
    AFTER_PASSES,
    AFTER_RUNGS,
    GROUP_RUNG,
    LADDER_VERBS,
    after_name,
    ladder_name,
    passes_change,
    rung_label,
)
from .meter import Workload

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from vfs.storage.backends.database import DatabaseStorage

    from .corpus import CorpusManifest

LADDER = ("gdrive_50", "gdrive_250", "gdrive_1000")
SEARCH_QUERY = "memory allocation lock mutex page"
MEET_LIMIT = 5
"""Below the 6 and 7 nodes where 4 seeds meet within 3 hops in the two clusters, so both answers hold 5."""

VERB_CALLS = "Agent verb calls"
RIGHTS = "Rights"
CALLERS = "Callers"
ORGANIC = "Organic change"
NIGHTLY = "Nightly batch"
PARTIAL_PASS = "Partial index pass"
REBUILD = "Full rebuild"


AFTER_WRITTEN = 1_000
AFTER_MARK = "aftersearchrevised"
"""The word each overwritten body starts with, which no file of the corpus holds."""
PASS_FILES = 4
"""Hidden team files each partial pass of a passes front overwrites, none of them twice."""
AFTER_VECTOR_QUERY = "qzxjvk wvpqzr"
"""Words no file holds: the lexical leg finds nothing, and the vector leg ranks alone."""


@dataclass(frozen=True)
class FrontPlan:
    """A front: its workloads, the database they run on, and a step run once before the first of them.

    The step runs on a storage with the embedder when ``setup_embedder``, as a partial pass that embeds.
    """

    name: str
    workloads: Callable[[CorpusManifest], list[Workload]]
    empty: bool = False
    embed_dim: int = EMBED_DIM
    setup: Callable[[DatabaseStorage], Awaitable[Any]] | None = None
    setup_embedder: bool = False


def authority(profile: str) -> Authority:
    """The authority of a named caller of the corpus: ``system`` or one of the share ladder."""
    if profile == "system":
        return Authority.system()
    return Authority.of(Principal(GDRIVE_PROFILES[profile][0]))


# ---------------------------------------------------------------------------
# The eight fronts of the original harness
# ---------------------------------------------------------------------------


def rights(m: CorpusManifest) -> list[Workload]:
    """Cold and warm rights resolution across the share ladder, and a cache under 1,250 callers."""
    out = [
        Workload(
            f"rights_cold_resolve_{p}", "rights", p, RIGHTS, _read(Path(m.own_files[p][0]), authority(p)), cold=True
        )
        for p in LADDER
    ]
    own = Path(m.own_files["gdrive_1000"][0])
    out.append(
        Workload(
            "rights_warm_reval_gdrive_1000",
            "rights",
            "gdrive_1000",
            RIGHTS,
            _read(own, authority("gdrive_1000")),
            warmup=2,
        )
    )
    out.append(
        Workload(
            "rights_cache_thrash_1250_users", "rights", "multi_1250", CALLERS, _thrash, iterations=1, deadline_s=120
        )
    )
    out += [Workload(f"rights_ls_users_{p}", "rights", p, RIGHTS, _ls(Path("/users"), authority(p))) for p in LADDER]
    return out


def read(m: CorpusManifest) -> list[Workload]:
    """Point, batch, range and refused reads by the 1,000-share caller."""
    a = authority("gdrive_1000")
    own = Path(m.own_files["gdrive_1000"][0])
    shared = [Path(p) for p in m.shared_files["gdrive_1000"][:50]]
    hidden = [Path(p) for p in m.hidden_files[:20]]
    large = Path(m.large_shared_file["gdrive_1000"])
    caller = "gdrive_1000"

    async def ranged(s: DatabaseStorage) -> Any:
        return await s.read(path=large, range=ByteRange(0, 4096), authority=a)

    return [
        Workload("read_single_system", "read", "system", VERB_CALLS, _read(own, Authority.system()), warmup=2),
        Workload("read_single_own_gdrive_1000", "read", caller, VERB_CALLS, _read(own, a), warmup=2),
        Workload("read_single_shared_gdrive_1000", "read", caller, VERB_CALLS, _read(shared[0], a), warmup=2),
        Workload("read_batch_50_shared_gdrive_1000", "read", caller, VERB_CALLS, _read_many(shared, a)),
        Workload("read_range_4kb_gdrive_1000", "read", caller, VERB_CALLS, ranged, warmup=2),
        Workload("read_hidden_20_gdrive_1000", "read", caller, VERB_CALLS, _read_many(hidden, a)),
    ]


def write(m: CorpusManifest) -> list[Workload]:
    """Single-file overwrite and create by an agent, and batches of 500 and 1,000 files."""
    a = authority("gdrive_1000")
    own = Path(m.own_files["gdrive_1000"][0])
    team = m.team_roots["gdrive_1000"][0]
    body = m.write_payload_files[0][1]
    seq = itertools.count(1)

    async def overwrite(s: DatabaseStorage) -> Any:
        return await s.write(entries=[Entry(path=own, content=f"/* rev {next(seq)} */\n{body}")], authority=a)

    async def create(s: DatabaseStorage) -> Any:
        path = Path(f"/users/u0003/bench_created_{next(seq):05d}.c")
        return await s.write(entries=[Entry(path=path, content=body)], authority=a)

    def batch(root: str, size: int, who: Authority) -> Callable[[DatabaseStorage], Any]:
        async def call(s: DatabaseStorage) -> Any:
            n = next(seq)
            entries = [Entry(path=Path(f"{root}_{n:03d}/{f}"), content=c) for f, c in m.write_payload_files[:size]]
            return await s.write(entries=entries, parents=True, authority=who)

        return call

    return [
        Workload("write_single_overwrite_gdrive_1000", "write", "gdrive_1000", ORGANIC, overwrite, warmup=2),
        Workload("write_single_create_gdrive_1000", "write", "gdrive_1000", ORGANIC, create, warmup=2),
        Workload(
            "write_batch_500_gdrive_1000",
            "write",
            "gdrive_1000",
            NIGHTLY,
            batch(f"{team}/batch", 500, a),
            iterations=1,
            deadline_s=120,
        ),
        Workload(
            "write_batch_1000_system",
            "write",
            "system",
            NIGHTLY,
            batch("/public/ingest", 1_000, Authority.system()),
            iterations=1,
            deadline_s=120,
        ),
    ]


def index(m: CorpusManifest) -> list[Workload]:
    """A partial index pass over 200 new files, and the full rebuild."""
    seq = itertools.count(1)

    async def dirty_200(s: DatabaseStorage) -> None:
        n = next(seq)
        entries = [Entry(path=Path(f"/public/refresh_{n:03d}/{f}"), content=c) for f, c in m.write_payload_files[:200]]
        written = await s.write(entries=entries, parents=True, authority=Authority.system())
        if not written.success:
            raise RuntimeError(f"seeding the refresh failed: {written.errors[:2]}")

    async def refresh(s: DatabaseStorage) -> Any:
        return await s.refresh()

    async def rebuild(s: DatabaseStorage) -> Any:
        return await s.rebuild()

    return [
        Workload("index_refresh_200_files", "index", "system", PARTIAL_PASS, refresh, before=dirty_200, deadline_s=120),
        Workload("index_rebuild_full", "index", "system", REBUILD, rebuild, warmup=0, iterations=1, deadline_s=600),
    ]


def glob(m: CorpusManifest) -> list[Workload]:
    """Globs over the user homes and the team trees."""
    a = authority("gdrive_1000")
    team = Path(m.team_roots["gdrive_1000"][0])
    out = [Workload(f"glob_users_root_{p}", "glob", p, VERB_CALLS, _glob(("/users/*",), authority(p))) for p in LADDER]
    out += [
        Workload("glob_users_c_files_gdrive_1000", "glob", "gdrive_1000", VERB_CALLS, _glob(("/users/**/*.c",), a)),
        Workload(
            "glob_all_headers_paged_gdrive_1000", "glob", "gdrive_1000", VERB_CALLS, _glob(("/**/*.h",), a, limit=50)
        ),
        Workload(
            "glob_team_scoped_gdrive_1000", "glob", "gdrive_1000", VERB_CALLS, _glob(("**/*.c",), a, scope=_scope(team))
        ),
    ]
    return out


def grep(m: CorpusManifest) -> list[Workload]:
    """Rare and common fixed strings, unscoped and scoped to a team."""
    a = authority("gdrive_1000")
    team = Path(m.team_roots["gdrive_1000"][0])
    out = [
        Workload(f"grep_rare_symbol_{p}", "grep", p, VERB_CALLS, _grep("EXPORT_SYMBOL_GPL", authority(p)))
        for p in ("system", *LADDER)
    ]
    out += [
        Workload("grep_common_token_gdrive_1000", "grep", "gdrive_1000", VERB_CALLS, _grep("return 0;", a)),
        Workload(
            "grep_scoped_team_gdrive_1000", "grep", "gdrive_1000", VERB_CALLS, _grep("struct", a, scope=_scope(team))
        ),
    ]
    return out


def search(m: CorpusManifest) -> list[Workload]:
    """Hybrid ranked search across the ladder, scoped narrow and wide, and the lexical leg alone."""
    a = authority("gdrive_1000")
    team = Path(m.team_roots["gdrive_1000"][0])
    out = [
        Workload(f"search_hybrid_unscoped_{p}", "search", p, VERB_CALLS, _search(authority(p)))
        for p in ("system", *LADDER)
    ]
    out += [
        Workload(
            "search_scoped_narrow_gdrive_1000", "search", "gdrive_1000", VERB_CALLS, _search(a, scope=_scope(team))
        ),
        Workload(
            "search_scoped_wide_gdrive_1000", "search", "gdrive_1000", VERB_CALLS, _search(a, globs=("/teams/**",))
        ),
        Workload("search_lexical_only_gdrive_1000", "search", "gdrive_1000", VERB_CALLS, _search(a), embedder=False),
    ]
    return out


def traverse(m: CorpusManifest) -> list[Workload]:
    """Outbound walks across the ladder, a neighbourhood and a meet."""
    a = authority("gdrive_1000")
    seeds = [Path(s) for s in m.traverse_seeds["gdrive_1000"]]
    out = [
        Workload(
            f"traverse_outbound_d3_{p}",
            "traverse",
            p,
            VERB_CALLS,
            _walk("outbound", Path(m.traverse_seeds[p][0]), 3, 100, authority(p)),
            ordered=False,
        )
        for p in LADDER
    ]
    out += [
        Workload(
            "traverse_neighborhood_d2_gdrive_1000",
            "traverse",
            "gdrive_1000",
            VERB_CALLS,
            _walk("neighborhood", seeds[0], 2, 100, a),
            ordered=False,
        ),
        Workload(
            "traverse_meet_gdrive_1000",
            "traverse",
            "gdrive_1000",
            VERB_CALLS,
            _meet([seeds[0], seeds[2]], 4, 100, a),
            ordered=False,
        ),
    ]
    return out


# ---------------------------------------------------------------------------
# The shapes that break things
# ---------------------------------------------------------------------------

DIRECTORIES = "Directories"
GRAPH_ROWS = "Agent verb calls (traverse over derived edges)"


def wide(m: CorpusManifest) -> list[Workload]:
    """One page of ``ls`` and a glob with a literal prefix, in a directory of 10,000 children and one of 100.

    The page is listed twice: by the reader, who holds one grant on the region, and by a member of the
    group, who holds 1,000 grants elsewhere and sees only the 5 files it owns in the directory.
    """
    who = Authority.of(Principal(m.shapes["reader"]))
    member = Authority.of(Principal(m.shapes["owner"]))
    out = []
    for size, root in (("wide", shapes.WIDE), ("narrow", shapes.NARROW)):
        out.append(Workload(f"shapes_ls_page_{size}", "wide", "reader", DIRECTORIES, _ls(Path(root), who, limit=100)))
        listed = _ls(Path(root), member, limit=100)
        out.append(Workload(f"shapes_ls_page_{size}_member", "wide", GROUP_RUNG, DIRECTORIES, listed))
        prefixed = _glob((f"{root}/target_*",), who)
        out.append(Workload(f"shapes_glob_prefix_{size}", "wide", "reader", DIRECTORIES, prefixed))
    return out


def graph(m: CorpusManifest) -> list[Workload]:
    """Neighbourhoods from a hub, two dense clusters and a small star; meets in each cluster; a walk of a chain.

    The two clusters differ only in size, so the 4-seed meet and the depth-6 neighbourhood of limit 10
    are run in both, each with a limit below what either cluster holds: their answers are the same size,
    and their cost should be too.
    """
    who = Authority.of(Principal(m.shapes["reader"]))
    hub, star = Path(f"{shapes.GRAPH}/hub.md"), Path(f"{shapes.GRAPH}/star.md")
    cluster = Path(shapes.cluster_node(0))

    def walk(name: str, method: str, seed: Path, depth: int, limit: int) -> Workload:
        return Workload(name, "graph", "reader", GRAPH_ROWS, _walk(method, seed, depth, limit, who), ordered=False)

    out = [
        walk(f"graph_neighborhood_d{depth}_l{limit}_{label}", "neighborhood", seed, depth, limit)
        for label, seed in (("hub", hub), ("cluster", cluster))
        for depth in (2, 6)
        for limit in (10, 128)
    ]
    out.append(walk("graph_neighborhood_d2_l10_star", "neighborhood", star, 2, 10))
    large = "cluster_large"
    out.append(walk(f"graph_neighborhood_d6_l10_{large}", "neighborhood", Path(shapes.cluster_node(0, large)), 6, 10))
    for name in shapes.CLUSTERS:
        nodes = [Path(shapes.cluster_node(i, name)) for i in range(4)]
        meet = _meet(nodes, 3, MEET_LIMIT, who)
        out.append(Workload(f"graph_meet_4_seeds_{name}", "graph", "reader", GRAPH_ROWS, meet, ordered=False))
    out.append(walk("graph_chain_walk_d12", "outbound", Path(shapes.chain_node(0)), shapes.CHAIN_DEPTH, 128))
    return out


def default(m: CorpusManifest) -> list[Workload]:
    """``traverse`` as an agent calls it when it names nothing: one hop, at most 128 nodes, in each direction.

    The system actor walks from a leaf of the star, the star of 10 edges and the hub of 5,000; the
    reader of the region walks from the hub; the caller of 250 grants from its own file of about 15.
    Both walk the neighbourhood of one of the hub's 5,000 neighbours, whose one hop reaches the hub.
    """
    reader = Authority.of(Principal(m.shapes["reader"]))
    leaf, star, hub = Path(shapes.narrow_file(0)), Path(f"{shapes.GRAPH}/star.md"), Path(f"{shapes.GRAPH}/hub.md")
    seeds = [
        ("leaf_system", leaf, "system", authority("system")),
        ("star_system", star, "system", authority("system")),
        ("hub_system", hub, "system", authority("system")),
        ("hub_reader", hub, "reader", reader),
        ("own_gdrive_250", Path(m.traverse_seeds["gdrive_250"][0]), "gdrive_250", authority("gdrive_250")),
    ]
    neighbour = Path(shapes.wide_file(0))
    beside = [("system", authority("system")), ("reader", reader)]
    return [
        Workload(f"default_{method}_{label}", "default", caller, VERB_CALLS, _default(method, seed, who), ordered=False)
        for method in ("outbound", "inbound", "neighborhood")
        for label, seed, caller, who in seeds
    ] + [
        Workload(
            f"default_neighborhood_hub_neighbour_{caller}",
            "default",
            caller,
            VERB_CALLS,
            _default("neighborhood", neighbour, who),
            ordered=False,
        )
        for caller, who in beside
    ]


def ladder(m: CorpusManifest) -> list[Workload]:
    """Every read verb, cold and warm, by callers of 1 to 10,000 direct grants and by a member of a group.

    Each verb is aimed at the common directory every rung can read, so its answer is the same at every
    rung and only the grants the caller holds elsewhere change.
    """
    out = []
    for rung, facts in m.shapes["rungs"].items():
        calls = _read_verbs(Path(facts["first"]), Authority.of(Principal(facts["principal"])))
        out += [
            Workload(
                ladder_name(verb, rung, mode),
                "ladder",
                rung,
                RIGHTS,
                calls[verb],
                ordered=verb != "traverse",
                cold=mode == "cold",
                embedder=verb != "search_lexical",
                iterations=1,
            )
            for verb in LADDER_VERBS
            for mode in ("cold", "warm")
        ]
    return out


def fresh(m: CorpusManifest) -> list[Workload]:
    """Every read verb once on a storage that has opened no connection, by the 1,000-grant caller."""
    facts = m.shapes["rungs"][rung_label(1_000)]
    calls = _read_verbs(Path(facts["first"]), Authority.of(Principal(facts["principal"])))
    return [
        Workload(
            f"fresh_{verb}",
            "fresh",
            rung_label(1_000),
            VERB_CALLS,
            calls[verb],
            ordered=verb != "traverse",
            embedder=verb != "search_lexical",
            fresh=True,
        )
        for verb in LADDER_VERBS
    ]


def hostile(m: CorpusManifest) -> list[Workload]:
    """An index refresh of 2 and 4 files whose tokens collide in the term interner, and of control files.

    Linear work doubles from 2 files to 4; the control's doubling cancels the machine. No warmup and no
    embedder: each file is 2 MiB, the interner needs no vectors, and the front's setup has already
    folded the snapshot's dirty overlay into the index.
    """
    del m
    seq = itertools.count(0)
    return [
        Workload(
            f"{kind}_refresh_{files}",
            "hostile",
            "system",
            PARTIAL_PASS,
            _refresh,
            before=_dirty(kind, files, bodies, seq),
            embedder=False,
            warmup=0,
            deadline_s=180,
        )
        for kind, bodies in (("hostile", shapes.hostile_bodies), ("control", shapes.control_bodies))
        for files in (2, 4)
    ]


def vector(m: CorpusManifest) -> list[Workload]:
    """One page of 4,096 chunks at 1,536 dimensions written by an index refresh, on a database of its own."""
    del m
    seq = itertools.count(0)

    async def page(s: DatabaseStorage) -> None:
        n = next(seq)
        if n == 0:
            seed = [Entry(path=Path("/vectors/seed.txt"), content="seed")]
            await _checked(s.write(entries=seed, parents=True, authority=_SYSTEM))
            await _checked(s.rebuild())
        entries = [
            Entry(path=Path(f"/vectors/p{n:03d}/f{i:04d}.txt"), content=f"vector page {n} file {i} widget_{i % 97}")
            for i in range(VECTOR_PAGE)
        ]
        await _checked(s.write(entries=entries, parents=True, authority=_SYSTEM))

    return [
        Workload(
            f"vector_page_write_{VECTOR_PAGE}x{VECTOR_DIM}",
            "vector",
            "system",
            PARTIAL_PASS,
            _refresh,
            before=page,
            iterations=1,
            deadline_s=300,
        )
    ]


def group(m: CorpusManifest) -> list[Workload]:
    """One grant to a group of 20 callers who each hold 1,000 grants through it, then one call by each member."""
    first = Path(m.shapes["rungs"][GROUP_RUNG]["first"])
    seq = itertools.count(0)

    async def grant_then_members(s: DatabaseStorage) -> dict[str, int]:
        target = Path(shapes.ladder_file(7 + 10 * next(seq)))
        granted = await s.grant(path=target, principal=shapes.GROUP, level="read", authority=_SYSTEM)
        ok = int(granted.success)
        for member in range(shapes.GROUP_MEMBERS):
            seen = await s.stat(path=first, authority=Authority.of(Principal(f"ladder-m{member:02d}")))
            ok += int(seen.success and len(seen.rows) == 1)
        return {"ok": ok}

    return [
        Workload(
            "group_grant_then_20_members", "group", GROUP_RUNG, RIGHTS, grant_then_members, iterations=1, deadline_s=120
        )
    ]


def aftersearch(change: str) -> Callable[[CorpusManifest], list[Workload]]:
    """A lexical, a vector and a hybrid search by the 1- and 1,000-grant rungs, after one day's change.

    The front's setup has already made the change to 1,000 team files no ladder caller sees, or none,
    and run the partial index pass over it, so each search answers the same in every such front.
    """

    def workloads(m: CorpusManifest) -> list[Workload]:
        out = []
        for n in AFTER_RUNGS:
            rung = rung_label(n)
            who = Authority.of(Principal(m.shapes["rungs"][rung]["principal"]))
            searches = {
                "lexical": (shapes.COMMON_WORDS, False),
                "vector": (AFTER_VECTOR_QUERY, True),
                "hybrid": (shapes.COMMON_WORDS, True),
            }
            out += [
                Workload(
                    after_name(change, search, rung),
                    f"aftersearch_{change}",
                    rung,
                    ORGANIC,
                    _search(who, query=query),
                    embedder=embedder,
                )
                for search, (query, embedder) in searches.items()
            ]
        return out

    return workloads


async def _after_none(s: DatabaseStorage) -> None:
    await _checked(s.refresh())


async def _after_overwrite(s: DatabaseStorage) -> None:
    """Rewrite the body of 1,000 hidden team files at their own paths, then run the partial pass."""
    found = await s.read(paths=[Path(p) for p in await _hidden_team_files(s)], authority=_SYSTEM)
    if not found.success or len(found.rows) != AFTER_WRITTEN:
        raise RuntimeError(f"reading the files to overwrite failed: {found.errors[:2]}")
    entries = [Entry(path=row.path, content=f"/* {AFTER_MARK} */\n{row.content}") for row in found.rows]
    await _checked(s.write(entries=entries, authority=_SYSTEM))
    await _checked(s.refresh())


async def _after_move(s: DatabaseStorage) -> None:
    """Rename 1,000 hidden team files within their own directories, then run the partial pass."""
    moves = [ResolvedPair(Path(p), Path("{}/moved_{}".format(*p.rsplit("/", 1)))) for p in await _hidden_team_files(s)]
    await _checked(s.move(operations=moves, authority=_SYSTEM))
    await _checked(s.refresh())


def _after_passes(passes: int) -> Callable[[DatabaseStorage], Awaitable[None]]:
    """Run *passes* partial passes, each over its own few hidden team files, so as many delta epochs stand."""

    async def setup(s: DatabaseStorage) -> None:
        hidden = await _hidden_team_files(s)
        for n in range(passes):
            paths = [Path(p) for p in hidden[n * PASS_FILES : (n + 1) * PASS_FILES]]
            found = await s.read(paths=paths, authority=_SYSTEM)
            if not found.success or len(found.rows) != PASS_FILES:
                raise RuntimeError(f"reading the files of pass {n} failed: {found.errors[:2]}")
            entries = [Entry(path=row.path, content=f"/* {AFTER_MARK} {n} */\n{row.content}") for row in found.rows]
            await _checked(s.write(entries=entries, authority=_SYSTEM))
            await _checked(s.refresh())

    return setup


async def _hidden_team_files(s: DatabaseStorage) -> list[str]:
    """1,000 team files spread evenly through every team, none of them the snapshot's unindexed overlay."""
    listed = await s.glob(patterns=("/teams/**",), kind="file", authority=_SYSTEM)
    paths = sorted(str(row.path) for row in listed.rows if "/overlay_" not in str(row.path))
    if not listed.success or len(paths) < AFTER_WRITTEN:
        raise RuntimeError(f"{len(paths)} team files where {AFTER_WRITTEN} are written: {listed.errors[:2]}")
    return [paths[i * len(paths) // AFTER_WRITTEN] for i in range(AFTER_WRITTEN)]


VECTOR_PAGE, VECTOR_DIM = 4_096, 1_536
_SYSTEM = Authority.system()


FRONTS: dict[str, FrontPlan] = {
    plan.name: plan
    for plan in (
        FrontPlan("rights", rights),
        FrontPlan("read", read),
        FrontPlan("write", write),
        FrontPlan("index", index),
        FrontPlan("glob", glob),
        FrontPlan("grep", grep),
        FrontPlan("search", search),
        FrontPlan("traverse", traverse),
        FrontPlan("wide", wide),
        FrontPlan("graph", graph),
        FrontPlan("default", default),
        FrontPlan("ladder", ladder),
        FrontPlan("fresh", fresh),
        FrontPlan("hostile", hostile, setup=lambda s: s.refresh()),
        FrontPlan("vector", vector, empty=True, embed_dim=VECTOR_DIM),
        FrontPlan("group", group),
        FrontPlan("aftersearch_0", aftersearch("0"), setup=_after_none, setup_embedder=True),
        *(
            FrontPlan(f"aftersearch_{change}", aftersearch(change), setup=setup, setup_embedder=True)
            for change, setup in zip(AFTER_CHANGES, (_after_overwrite, _after_move), strict=True)
        ),
        *(
            FrontPlan(
                f"aftersearch_{passes_change(n)}",
                aftersearch(passes_change(n)),
                setup=_after_passes(n),
                setup_embedder=True,
            )
            for n in AFTER_PASSES
        ),
    )
}
ALL_FRONTS = tuple(FRONTS)


# ---------------------------------------------------------------------------
# Calls shared by the fronts
# ---------------------------------------------------------------------------


def _read(path: Path, who: Authority) -> Callable[[DatabaseStorage], Any]:
    async def call(s: DatabaseStorage) -> Any:
        return await s.read(path=path, authority=who)

    return call


def _read_many(paths: list[Path], who: Authority) -> Callable[[DatabaseStorage], Any]:
    async def call(s: DatabaseStorage) -> Any:
        return await s.read(paths=paths, authority=who)

    return call


def _ls(path: Path, who: Authority, limit: int | None = None) -> Callable[[DatabaseStorage], Any]:
    async def call(s: DatabaseStorage) -> Any:
        return await s.ls(path=path, limit=limit, authority=who)

    return call


def _glob(
    patterns: tuple[str, ...], who: Authority, limit: int | None = None, scope: ScopeChannel | None = None
) -> Callable[[DatabaseStorage], Any]:
    async def call(s: DatabaseStorage) -> Any:
        return await s.glob(patterns=patterns, limit=limit, scope=scope, authority=who)

    return call


def _grep(pattern: str, who: Authority, scope: ScopeChannel | None = None) -> Callable[[DatabaseStorage], Any]:
    async def call(s: DatabaseStorage) -> Any:
        return await s.grep(pattern=pattern, fixed_strings=True, max_count=50, scope=scope, authority=who)

    return call


def _search(
    who: Authority, scope: ScopeChannel | None = None, globs: tuple[str, ...] = (), query: str = SEARCH_QUERY
) -> Callable[[DatabaseStorage], Any]:
    async def call(s: DatabaseStorage) -> Any:
        return await s.search(query=query, limit=10, scope=scope, globs=globs, authority=who)

    return call


def _walk(method: str, seed: Path, depth: int, limit: int, who: Authority) -> Callable[[DatabaseStorage], Any]:
    async def call(s: DatabaseStorage) -> Any:
        return await s.traverse(method=method, path=seed, depth=depth, limit=limit, authority=who)

    return call


def _default(method: str, seed: Path, who: Authority) -> Callable[[DatabaseStorage], Any]:
    async def call(s: DatabaseStorage) -> Any:
        return await s.traverse(method=method, path=seed, authority=who)

    return call


def _meet(seeds: list[Path], depth: int, limit: int, who: Authority) -> Callable[[DatabaseStorage], Any]:
    async def call(s: DatabaseStorage) -> Any:
        return await s.traverse(method="meet", paths=seeds, depth=depth, limit=limit, authority=who)

    return call


def _read_verbs(first: Path, who: Authority) -> dict[str, Callable[[DatabaseStorage], Any]]:
    """The eight read verbs of the ladder, aimed at its common directory; the answers are the same at every rung."""
    directory = Path(str(first).rsplit("/", 1)[0])
    word = shapes.COMMON_WORDS.split()[0]
    return {
        "stat": _stat(first, who),
        "read": _read(first, who),
        "ls": _ls(directory, who, limit=100),
        "glob": _glob((f"{directory}/*.txt",), who, limit=100),
        "grep": _grep(word, who),
        "search_vector": _search(who, query=shapes.COMMON_WORDS),
        "search_lexical": _search(who, query=shapes.COMMON_WORDS),
        "traverse": _walk("outbound", first, 2, 10, who),
    }


def _stat(path: Path, who: Authority) -> Callable[[DatabaseStorage], Any]:
    async def call(s: DatabaseStorage) -> Any:
        return await s.stat(path=path, authority=who)

    return call


def _dirty(
    kind: str, files: int, bodies: Callable[[int, int], list[str]], seq: itertools.count[int]
) -> Callable[[DatabaseStorage], Any]:
    async def write(s: DatabaseStorage) -> None:
        n = next(seq)
        entries = [
            Entry(path=Path(f"/shapes/hostile/{kind}_{n:03d}/f{i}.txt"), content=body)
            for i, body in enumerate(bodies(n, files))
        ]
        await _checked(s.write(entries=entries, parents=True, authority=_SYSTEM))

    return write


async def _refresh(s: DatabaseStorage) -> Any:
    return await s.refresh()


async def _checked(pending: Awaitable[Any]) -> None:
    outcome = await pending
    if not outcome.success:
        raise RuntimeError(f"preparing a call failed: {outcome.errors[:2]}")


def _scope(root: Path) -> ScopeChannel:
    return ScopeChannel(roots=(root,), arms=("**",))


async def _thrash(s: DatabaseStorage) -> dict[str, int]:
    # 1,250 distinct callers, more than the original rights cache's 1,024 entries.
    ok = 0
    for u in range(100, 1_350):
        found = await s.stat(path=Path(f"/users/u{u:04d}"), authority=Authority.of(Principal(f"u{u:04d}")))
        ok += int(found.success and len(found.rows) == 1)
    return {"ok": ok}
