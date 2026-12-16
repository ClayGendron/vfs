"""The shapes region: structures that break a scale assumption, at the same fixed size at every scale.

Each is a region of its own under ``/shapes``, so the workloads of the original corpus and their
counts do not move. A wide directory and a narrow one; a graph with a hub, a dense cluster, a chain
and a small star; a ladder of callers holding 1 to 10,000 direct grants on paths that never merge,
and a group of 20 members holding 1,000 through the group, one of whom owns 5 files spread through each
directory. Hostile and control files for the term
interner are generated at run time, as are the pages of the wide vector write.
"""

from __future__ import annotations

import itertools
import random
import string
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import update

from vfs import Authority, Edge, Entry, Path

from .gate import GROUP_RUNG, RUNGS, rung_label

if TYPE_CHECKING:
    from vfs.storage.backends.database import DatabaseStorage

READER = "shapes-reader"
"""The caller of the wide-directory and graph workloads: one read grant on ``/shapes``."""

WIDE, WIDE_FILES = "/shapes/wide", 10_000
NARROW, NARROW_FILES = "/shapes/narrow", 100
TARGETS = 5
"""Files named ``target_<k>.txt`` in the wide and the narrow directory, all a prefixed glob matches."""

GRAPH = "/shapes/graph"
HUB_EDGES = 5_000
STAR_EDGES = 10
CLUSTER_NODES, CLUSTER_DEGREE = 500, 20
CHAIN_DEPTH = 12

LADDER, LADDER_DIRS, LADDER_PER_DIR = "/shapes/ladder", 100, 100
LADDER_FILES = LADDER_DIRS * LADDER_PER_DIR
LADDER_EDGES = 100
GROUP, GROUP_MEMBERS, GROUP_GRANTS = "group:ladder", 20, 1_000
OWNER = "ladder-m01"
"""A member of the group who owns 5 files spread through each of the wide and the narrow directory."""
OWNED = 5

MAX_INDEXABLE_BYTES = 2 * 1024 * 1024
"""The largest body the index takes on every head under test; hostile files sit just under it."""
_TOKENS_PER_FILE = (MAX_INDEXABLE_BYTES - 1024) // 9
_ALPHABET = "abcdefghijklmnopqrst"


# ---------------------------------------------------------------------------
# Paths and callers
# ---------------------------------------------------------------------------


def wide_file(i: int) -> str:
    """The *i*-th plain file of the wide directory."""
    return f"{WIDE}/f{i:05d}.txt"


def narrow_file(i: int) -> str:
    """The *i*-th plain file of the narrow directory."""
    return f"{NARROW}/f{i:05d}.txt"


def cluster_node(i: int) -> str:
    """The *i*-th node of the dense cluster."""
    return f"{GRAPH}/cluster/c{i:03d}.md"


def chain_node(i: int) -> str:
    """The *i*-th node of the chain."""
    return f"{GRAPH}/chain/k{i:02d}.md"


def ladder_file(i: int) -> str:
    """The *i*-th file of the ladder region, 100 to a directory."""
    return f"{LADDER}/d{i // LADDER_PER_DIR:02d}/f{i:05d}.txt"


def rung_principal(rung: str) -> str:
    """The caller of one rung; the group rung is measured as the group's first member."""
    return "ladder-m00" if rung == GROUP_RUNG else f"ladder-{rung}"


def rung_paths(rung: str) -> list[str]:
    """The ladder files one rung holds grants on, spread evenly so no two share a directory grant."""
    if rung == GROUP_RUNG:
        return [ladder_file(i) for i in range(5, LADDER_FILES, LADDER_FILES // GROUP_GRANTS)]
    grants = int(rung[1:])
    return [ladder_file(i) for i in range(0, LADDER_FILES, LADDER_FILES // grants)][:grants]


def all_rungs() -> list[str]:
    """Every rung of the ladder, the group last."""
    return [rung_label(n) for n in RUNGS] + [GROUP_RUNG]


# ---------------------------------------------------------------------------
# Building the region
# ---------------------------------------------------------------------------


async def build_shapes(storage: DatabaseStorage) -> dict[str, Any]:
    """Write the region, its edges and its grants; return what the manifest records of it."""
    system = Authority.system()
    entries = [Entry(path=Path(wide_file(i)), content=f"wide {i}\n") for i in range(WIDE_FILES - TARGETS)]
    entries += [Entry(path=Path(narrow_file(i)), content=f"narrow {i}\n") for i in range(NARROW_FILES - TARGETS)]
    for root in (WIDE, NARROW):
        entries += [Entry(path=Path(f"{root}/target_{k}.txt"), content=f"target {k}\n") for k in range(TARGETS)]
    entries += [Entry(path=Path(f"{GRAPH}/{name}.md"), content=f"{name}\n") for name in ("hub", "star")]
    entries += [Entry(path=Path(cluster_node(i)), content=f"cluster node {i}\n") for i in range(CLUSTER_NODES)]
    entries += [Entry(path=Path(chain_node(i)), content=f"chain node {i}\n") for i in range(CHAIN_DEPTH + 1)]
    entries += [Entry(path=Path(ladder_file(i)), content=_ladder_body(i)) for i in range(LADDER_FILES)]
    entries += [Entry(path=Path(path), content=f"owned {path}\n") for path in _owned_paths()]
    for start in range(0, len(entries), 2_000):
        written = await storage.write(entries=entries[start : start + 2_000], parents=True, authority=system)
        _check(written, "writing the shapes region")
    for start in range(0, len(edges := _edges()), 1_000):
        _check(await storage.mkedge(edges=edges[start : start + 1_000], authority=system), "the shapes edges")
    await _own(storage)
    await _grant(storage, READER, ["/shapes"])
    for rung in all_rungs()[:-1]:
        await _grant(storage, rung_principal(rung), rung_paths(rung))
    for m in range(GROUP_MEMBERS):
        _check(await storage.add_member(group=GROUP, member=f"ladder-m{m:02d}", authority=system), "a group member")
    await _grant(storage, GROUP, rung_paths(GROUP_RUNG))
    return {
        "reader": READER,
        "owner": OWNER,
        "files": len(entries),
        "edges": len(edges),
        "rungs": {rung: {"principal": rung_principal(rung), "first": rung_paths(rung)[0]} for rung in all_rungs()},
    }


# ---------------------------------------------------------------------------
# Hostile and control bodies for the term interner
# ---------------------------------------------------------------------------


def hostile_bodies(call: int, files: int) -> list[str]:
    """Bodies whose tokens share a prefix and differ in five letters, so they collide in an unfinalized hash.

    Tokens are three letters of prefix and five of an alphabet of twenty, nine bytes with the space, so a
    file just fits under the index's size cap. Each call takes a prefix of its own; no body repeats.
    """
    prefix = "q" + string.ascii_lowercase[call // 26 % 26] + string.ascii_lowercase[call % 26]
    tokens = (prefix + "".join(p) for p in itertools.product(_ALPHABET, repeat=5))
    return [" ".join(itertools.islice(tokens, _TOKENS_PER_FILE)) for _ in range(files)]


def control_bodies(call: int, files: int) -> list[str]:
    """Bodies of the same size and token count as :func:`hostile_bodies`, of random tokens."""
    rng = random.Random(call)
    return [" ".join("".join(rng.choices(_ALPHABET, k=8)) for _ in range(_TOKENS_PER_FILE)) for _ in range(files)]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _ladder_body(i: int) -> str:
    return f"ladder file {i}\nwidget_{i % 97} handler_{i % 13}\nmarker_{i % 1000:04d}\n"


def _edges() -> list[Edge]:
    pairs = [(f"{GRAPH}/hub.md", wide_file(i)) for i in range(HUB_EDGES)]
    pairs += [(f"{GRAPH}/star.md", narrow_file(i)) for i in range(STAR_EDGES)]
    rng = random.Random(20261216)
    for i in range(CLUSTER_NODES):
        others = rng.sample([j for j in range(CLUSTER_NODES) if j != i], CLUSTER_DEGREE)
        pairs += [(cluster_node(i), cluster_node(j)) for j in others]
    pairs += [(chain_node(i), chain_node(i + 1)) for i in range(CHAIN_DEPTH)]
    pairs += [(ladder_file(i), ladder_file(i + 1)) for i in range(LADDER_EDGES)]
    return [Edge(source=Path(s), target=Path(t), edge_type="imports") for s, t in pairs]


async def _grant(storage: DatabaseStorage, principal: str, paths: list[str]) -> None:
    # All grants but the last go in as rows; the last goes through the verb, which stamps the revision.
    now = datetime.now(UTC)
    rows = [
        {
            "principal_id": principal,
            "path_prefix": p,
            "level": "read",
            "granted_by": "system",
            "granted_at": now,
            "revision": 1,
        }
        for p in paths[:-1]
    ]
    async with storage._host.session_factory() as session, session.begin():
        for start in range(0, len(rows), 500):
            await session.execute(storage._host.tables.grants.insert(), rows[start : start + 500])
    granted = await storage.grant(path=Path(paths[-1]), principal=principal, level="read", authority=Authority.system())
    _check(granted, f"the grants of {principal}")


def _owned_paths() -> list[str]:
    paths = [f"{WIDE}/f{i:05d}_owned.txt" for i in range(0, WIDE_FILES, WIDE_FILES // OWNED)]
    return paths + [f"{NARROW}/f{i:05d}_owned.txt" for i in range(0, NARROW_FILES, NARROW_FILES // OWNED)]


async def _own(storage: DatabaseStorage) -> None:
    # Ownership is set on the rows, as the review's skip-scan repro does; the owner holds no grant on them.
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session, session.begin():
        await session.execute(update(entry).where(entry.c.path.in_(_owned_paths())).values(owner_id=OWNER))


def _check(outcome: Any, what: str) -> None:
    if not outcome.success:
        raise RuntimeError(f"{what} failed: {outcome.errors[:3]}")
