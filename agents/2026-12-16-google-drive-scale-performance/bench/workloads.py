"""The workloads, one list per front, each naming the reference-deployment row that puts it in the harness.

A front is run on one disposable database. A workload is data: a call on a storage, the caller,
and how each call is prepared (:class:`meter.Workload`); ``meter.measure`` runs it.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from vfs import Authority, ByteRange, Entry, Path, Principal, ScopeChannel

from .corpus import EMBED_DIM, GDRIVE_PROFILES
from .meter import Workload

if TYPE_CHECKING:
    from collections.abc import Callable

    from vfs.storage.backends.database import DatabaseStorage

    from .corpus import CorpusManifest

LADDER = ("gdrive_50", "gdrive_250", "gdrive_1000")
SEARCH_QUERY = "memory allocation lock mutex page"

VERB_CALLS = "Agent verb calls"
RIGHTS = "Rights"
CALLERS = "Callers"
ORGANIC = "Organic change"
NIGHTLY = "Nightly batch"
PARTIAL_PASS = "Partial index pass"
REBUILD = "Full rebuild"


@dataclass(frozen=True)
class FrontPlan:
    """A front: its workloads, and the database they run on."""

    name: str
    workloads: Callable[[CorpusManifest], list[Workload]]
    empty: bool = False
    embed_dim: int = EMBED_DIM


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


def _meet(seeds: list[Path], depth: int, limit: int, who: Authority) -> Callable[[DatabaseStorage], Any]:
    async def call(s: DatabaseStorage) -> Any:
        return await s.traverse(method="meet", paths=seeds, depth=depth, limit=limit, authority=who)

    return call


def _scope(root: Path) -> ScopeChannel:
    return ScopeChannel(roots=(root,), arms=("**",))


async def _thrash(s: DatabaseStorage) -> dict[str, int]:
    # 1,250 distinct callers, more than the original rights cache's 1,024 entries.
    ok = 0
    for u in range(100, 1_350):
        found = await s.stat(path=Path(f"/users/u{u:04d}"), authority=Authority.of(Principal(f"u{u:04d}")))
        ok += int(found.success and len(found.rows) == 1)
    return {"ok": ok}
