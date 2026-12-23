"""The pure resolver — the range algebra pinned against the pointwise oracle.

``resolve`` turns rows into sorted spans; ``Rights.admits`` bisects them
for one row. The oracle in ``tests.support.oracles.grants`` answers the
same question path by path with no algebra at all, so on every random
world — the base tree and the sibling tree whose names sort beside each
other — the two must agree for every path, subject set, and level. The
algebra's operations are pinned one by one beneath, each on the shape a
deliberate break would get wrong.
"""

from __future__ import annotations

import random
from itertools import pairwise
from typing import get_args

import pytest

from tests.support.grant_worlds import LAYOUTS, SUBJECT_SETS, Layout, random_world
from tests.support.oracles.grants import everyone_rank, set_rank
from vfs.storage.grants import (
    FULL,
    GRANTABLE_LEVELS,
    LEVEL_RANK,
    NO_SPANS,
    ROOT,
    ROOT_COVERING,
    GrantLevel,
    GrantRow,
    Inflight,
    OwnerArm,
    Pieces,
    Rights,
    above,
    ancestors_and_self,
    contains,
    cover,
    cover_all,
    covers,
    end,
    inflight_regions,
    intersect,
    level_at,
    meet,
    meet_all,
    minimise,
    normalise,
    pieces,
    posture_regions,
    postures_of,
    resolve,
    subtract,
    through,
    tree_key,
    union,
)

WORLDS = 400

# The worlds the restated spans are checked on: each is resolved at every rung for three subjects.
RESTATED = 120

# The labels the pointwise checks plant on a row.
NONE, READ, READ_WRITE = LEVEL_RANK["none"], LEVEL_RANK["read"], LEVEL_RANK["read_write"]

# Every (layout, level) the parity tests run over.
CASES = [
    pytest.param(layout, level, id=f"{name}-{level}")
    for layout, name in zip(LAYOUTS, ("base", "siblings"), strict=True)
    for level in GRANTABLE_LEVELS
]


# ---------------------------------------------------------------------------
# Parity with the oracle
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("layout", "level"), CASES)
def test_the_resolver_agrees_with_the_oracle_on_every_path(layout: Layout, level: GrantLevel) -> None:
    rng = random.Random(58)
    need = LEVEL_RANK[level]
    for _ in range(WORLDS):
        world = random_world(rng, layout)
        for subjects in SUBJECT_SETS:
            rights = resolve(world.closures(subjects), world.grants, level)
            for path in (*layout.paths, *layout.traps):
                for owner in (world.owners.get(path), None, *subjects):
                    world.owners[path] = owner
                    expected = set_rank(world, subjects, path) >= need
                    label = everyone_rank(world, path)
                    assert rights.admits(path, owner, label) is expected, (world, subjects, path, owner)
                    world.owners.pop(path, None)


@pytest.mark.parametrize(("layout", "level"), CASES)
def test_a_posture_row_in_flight_is_judged_by_the_rows_not_the_labels(layout: Layout, level: GrantLevel) -> None:
    # One posture row changes level and its relabel has not settled: every
    # row beneath it may still carry the old label, or already the new one.
    # The oracle judges by the rows; the resolver must agree whatever the
    # label says, and everywhere else the label is still the truth.
    rng = random.Random(84)
    need = LEVEL_RANK[level]
    probes = (*layout.paths, *layout.traps)
    for _ in range(WORLDS):
        before = random_world(rng, layout)
        stale = {path: everyone_rank(before, path) for path in probes}
        world = random_world(rng, layout)
        world.grants = list(before.grants)
        everyone_rows = [row for row in world.grants if row.principal_id == "*"]
        changed = rng.choice(everyone_rows)
        world.grants.remove(changed)
        world.grants.append(GrantRow("*", changed.path_prefix, rng.choice(("none", "read", "read_write"))))
        region = subtract(cover(changed.path_prefix), cover_all(_deeper(everyone_rows, changed.path_prefix)))
        for subjects in SUBJECT_SETS:
            rights = resolve(world.closures(subjects), world.grants, level, pending={changed.path_prefix})
            for path in probes:
                expected = set_rank(world, subjects, path) >= need
                labels = {everyone_rank(world, path), stale[path]} if contains(region, path) else {stale[path]}
                for label in labels:
                    assert rights.admits(path, world.owners.get(path), label) is expected, (world, subjects, path)
            # The holes are the region or nothing; a cover is already in the spans.
            assert rights.holes in ((), region) or rights.whole


@pytest.mark.parametrize("layout", LAYOUTS, ids=["base", "siblings"])
def test_without_the_owner_floor_ownership_grants_nothing(layout: Layout) -> None:
    rng = random.Random(67)
    for _ in range(WORLDS):
        world = random_world(rng, layout)
        for subjects in SUBJECT_SETS:
            rights = resolve(world.closures(subjects), world.grants, "read", owner_floor=False)
            assert not rights.owner_arms
            for path in layout.files:
                expected = set_rank(world, subjects, path, owner_floor=False) >= LEVEL_RANK["read"]
                assert rights.admits(path, world.owners[path], everyone_rank(world, path)) is expected


@pytest.mark.parametrize("layout", LAYOUTS, ids=["base", "siblings"])
def test_covers_subtree_never_promises_a_row_it_does_not_cover(layout: Layout) -> None:
    rng = random.Random(70)
    probes = (*layout.paths, *layout.traps)
    for _ in range(WORLDS):
        world = random_world(rng, layout)
        rights = resolve(world.closures(("u1", "u2")), world.grants, "read_write")
        for root in probes:
            if rights.covers_subtree(root):
                assert all(rights.covers(path) for path in probes if covers(root, path))


@pytest.mark.parametrize(("layout", "level"), CASES)
def test_the_pieces_admit_exactly_what_the_spans_and_owner_arms_cover(layout: Layout, level: GrantLevel) -> None:
    rng = random.Random(72)
    for _ in range(WORLDS):
        world = random_world(rng, layout)
        prefixes = {row.path_prefix for row in world.grants}
        for subjects in SUBJECT_SETS:
            rights = resolve(world.closures(subjects), world.grants, level)
            ranges = rights.ranges()
            owned = {arm.owner: arm.prefixes for arm in rights.owner_arms}
            assert [owner for owner, _ in ranges.owners] == list(owned)
            for found in (ranges.arms, *(found for _, found in ranges.owners)):
                _assert_well_formed(found, prefixes)
            for path in (*layout.paths, *layout.traps):
                assert _holds(ranges.arms, path) is rights.covers(path), (world, subjects, path)
                # An owner arm's pieces never name a row the spans already do.
                for owner, found in ranges.owners:
                    reached = any(covers(p, path) for p in owned[owner]) and not rights.covers(path)
                    assert _holds(found, path) is reached


@pytest.mark.parametrize("layout", LAYOUTS, ids=["base", "siblings"])
def test_every_hidden_directory_with_a_visible_row_beneath_lies_above_a_root(layout: Layout) -> None:
    # The road is computed from the roots: a root is covered, its parent
    # is not, and every covered path lies under a root or an owner arm.
    rng = random.Random(74)
    for _ in range(WORLDS):
        world = random_world(rng, layout)
        for subjects in SUBJECT_SETS:
            rights = resolve(world.closures(subjects), world.grants, "read")
            for root in rights.roots:
                assert rights.covers(root)
                assert root == ROOT or not rights.covers(ancestors_and_self(root)[1])
            for path in layout.paths:
                if rights.covers(path):
                    assert any(covers(root, path) for root in rights.roots)


# ---------------------------------------------------------------------------
# The everyone level
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("layout", LAYOUTS, ids=["base", "siblings"])
def test_level_at_is_the_deepest_covering_posture_row(layout: Layout) -> None:
    rng = random.Random(76)
    for _ in range(WORLDS):
        world = random_world(rng, layout)
        postures = postures_of(world.grants)
        for path in (*layout.paths, *layout.traps, ROOT):
            assert LEVEL_RANK[level_at(postures, path)] == everyone_rank(world, path)


@pytest.mark.parametrize("layout", LAYOUTS, ids=["base", "siblings"])
def test_posture_regions_partition_the_mount_by_level(layout: Layout) -> None:
    # Each path lies in exactly the region of its level, or in none when
    # no posture row covers it — the shape the rebuild relabels from.
    rng = random.Random(77)
    for _ in range(WORLDS):
        world = random_world(rng, layout)
        postures = postures_of(world.grants)
        regions = posture_regions(postures)
        for path in (*layout.paths, *layout.traps, ROOT):
            holding = [level for level, spans in regions.items() if contains(spans, path)]
            assert holding == [level_at(postures, path)]


def test_posture_regions_are_empty_without_posture_rows() -> None:
    assert posture_regions({}) == dict.fromkeys(get_args(GrantLevel), ())
    assert level_at({}, "/a") == "none"


# ---------------------------------------------------------------------------
# The prefix algebra
# ---------------------------------------------------------------------------


def test_tree_order_keeps_a_subtree_together() -> None:
    assert sorted(["/a-b", "/a/b", "/a", "/a0", "/"], key=tree_key) == ["/", "/a", "/a/b", "/a-b", "/a0"]


def test_minimise_drops_every_prefix_under_another() -> None:
    assert minimise(["/a/b", "/a", "/c/d", "/c/d/e"]) == ("/a", "/c/d")
    assert minimise(["/a", "/"]) == (ROOT,)
    assert minimise(["/a-b", "/a/c", "/a/c/d"]) == ("/a/c", "/a-b")
    assert minimise([]) == ()


def test_meet_is_the_intersection_of_coverage() -> None:
    assert meet(minimise(["/a"]), minimise(["/a/b", "/c"])) == ("/a/b",)
    assert meet(minimise(["/a/b"]), minimise(["/a"])) == ("/a/b",)
    assert meet(minimise(["/a"]), minimise(["/b"])) == ()
    assert meet(ROOT_COVERING, minimise(["/x"])) == ("/x",)
    # Both directions in one merge: the deeper side alternates.
    assert meet(minimise(["/a", "/b/c", "/d"]), minimise(["/a/x", "/b", "/d"])) == ("/a/x", "/b/c", "/d")


def test_the_meet_of_nothing_is_the_whole_mount() -> None:
    assert meet_all([]) == (ROOT,)
    assert meet_all([minimise(["/a"]), minimise(["/a/b"]), minimise(["/a/b/c", "/z"])]) == ("/a/b/c",)


def test_ancestors_run_deepest_first_to_the_root() -> None:
    assert ancestors_and_self("/a/b") == ["/a/b", "/a", "/"]
    assert ancestors_and_self("/") == ["/"]


# ---------------------------------------------------------------------------
# Range sets
# ---------------------------------------------------------------------------


def test_a_prefix_covers_its_own_path_and_an_open_subtree() -> None:
    assert cover("/a") == (("/a", "/a\x00"), ("/a/", "/a0"))
    assert cover(ROOT) == FULL
    assert cover_all([]) == ()


def test_normalise_sorts_and_joins_overlapping_and_touching_spans() -> None:
    assert normalise([("/c", "/d"), ("/a", "/b"), ("/b", "/c")]) == (("/a", "/d"),)
    assert normalise([("/a", "/c"), ("/b", "/d")]) == (("/a", "/d"),)
    assert normalise([("/a", "/d"), ("/b", "/c")]) == (("/a", "/d"),)
    assert normalise([("/x", "/y"), ("/a", "/b")]) == (("/a", "/b"), ("/x", "/y"))


def test_union_merges_nested_prefixes_into_one() -> None:
    assert union(cover("/a"), cover("/a/b")) == cover("/a")
    assert union(cover("/a"), cover("/c")) == (*cover("/a"), *cover("/c"))
    assert union(NO_SPANS, NO_SPANS) == ()


def test_subtract_cuts_each_span_exactly_at_the_cut_bounds() -> None:
    # A cut's own bounds become the kept spans' bounds; nothing is kept
    # at the cut's start (the off-by-one a sentinel-appending break makes).
    assert subtract(cover("/a"), cover("/a/b")) == (
        ("/a", "/a\x00"),
        ("/a/", "/a/b"),
        ("/a/b\x00", "/a/b/"),
        ("/a/b0", "/a0"),
    )
    assert subtract(FULL, FULL) == ()
    assert subtract(cover("/a"), NO_SPANS) == cover("/a")
    assert subtract(normalise([("/a", "/z")]), normalise([("/", "/b"), ("/c", "/d"), ("/y", "0")])) == (
        ("/b", "/c"),
        ("/d", "/y"),
    )
    assert subtract(normalise([("/a", "/c"), ("/d", "/f")]), normalise([("/b", "/e")])) == (("/a", "/b"), ("/e", "/f"))
    # Cuts that end before a kept span begins are skipped, never applied to a later span.
    assert subtract(normalise([("/m", "/n"), ("/x", "/y")]), normalise([("/a", "/b"), ("/c", "/m"), ("/w", "/x")])) == (
        ("/m", "/n"),
        ("/x", "/y"),
    )


def test_contains_bisects_to_the_one_candidate_span() -> None:
    spans = subtract(cover("/a"), cover("/a/b"))
    assert contains(spans, "/a") and contains(spans, "/a/c") and contains(spans, "/a/b-c") and contains(spans, "/a/b0")
    assert not contains(spans, "/a/b") and not contains(spans, "/a/b/x") and not contains(spans, "/a0")
    assert not contains((), "/a")
    assert not contains(spans, "/")


def test_intersect_keeps_exactly_the_overlap() -> None:
    assert intersect(cover("/a"), cover("/a/b")) == cover("/a/b")
    assert intersect(cover("/a"), cover("/b")) == ()
    assert intersect(normalise([("/a", "/c"), ("/d", "/f")]), normalise([("/b", "/e")])) == (("/b", "/c"), ("/d", "/e"))
    assert intersect(FULL, cover("/x")) == cover("/x") and intersect(NO_SPANS, FULL) == ()
    # The same answer as a double subtraction, on every shape the holes take.
    left, right = subtract(cover("/a"), cover("/a/b")), union(cover("/a/b"), cover("/a/c"))
    assert intersect(left, right) == subtract(left, subtract(left, right))


def test_above_and_through_split_a_range_set_at_a_cursor() -> None:
    spans = subtract(cover("/a"), cover("/a/b"))
    # At a path inside a span: the path itself goes with ``through``.
    assert through(spans, "/a/c") == (("/a", "/a\x00"), ("/a/", "/a/b"), ("/a/b\x00", "/a/b/"), ("/a/b0", "/a/c\x00"))
    assert above(spans, "/a/c") == (("/a/c\x00", "/a0"),)
    assert union(through(spans, "/a/c"), above(spans, "/a/c")) == spans
    # At the end of the set nothing is above; at an exclusive bound the next span is whole.
    assert above(spans, end(spans)) == () and end(spans) == "/a0"
    assert above(spans, "/a/b") == (("/a/b\x00", "/a/b/"), ("/a/b0", "/a0"))
    assert end(union(cover("/v1"), cover("/v10"))) == "/v100" and end(cover("/a/b")) == "/a/b0"
    point = normalise([("/p", "/p\x00")])
    assert end(point) == "/p" and above(point, "/p") == ()
    assert above(NO_SPANS, "/x") == () and through(NO_SPANS, "/x") == ()


def test_inflight_regions_are_each_pending_rows_region_split_by_its_new_level() -> None:
    postures: dict[str, GrantLevel] = {"/": "read", "/a": "none", "/a/b": "read_write", "/c": "read_write"}
    read, write = LEVEL_RANK["read"], LEVEL_RANK["read_write"]
    region = subtract(cover("/a"), cover("/a/b"))
    # /a narrows below read: a hole at read; /c widens to read_write: a cover at both.
    assert inflight_regions(postures, ["/a"], read) == Inflight(NO_SPANS, region)
    assert inflight_regions(postures, ["/c"], read) == Inflight(cover("/c"), NO_SPANS)
    assert inflight_regions(postures, ["/a", "/c"], write) == Inflight(cover("/c"), region)
    # The root in flight: everything but the deeper rows' subtrees.
    whole = subtract(FULL, cover_all(("/a", "/c")))
    assert inflight_regions(postures, ["/"], read) == Inflight(whole, NO_SPANS)
    assert inflight_regions(postures, ["/"], write) == Inflight(NO_SPANS, whole)
    # Nested pending rows each own their region; a row with no children owns its cover.
    assert inflight_regions(postures, ["/a", "/a/b"], write) == Inflight(cover("/a/b"), region)
    assert inflight_regions(postures, [], read) == Inflight(NO_SPANS, NO_SPANS)


# ---------------------------------------------------------------------------
# Rights as path pieces
# ---------------------------------------------------------------------------


def test_a_prefix_is_its_own_path_and_an_open_range_beneath() -> None:
    assert pieces(cover("/a")) == Pieces(("/a",), (("/a/", "/a0"),))
    assert pieces(FULL) == Pieces((ROOT,), ((ROOT, "0"),))
    assert pieces(()) == Pieces((), ())


def test_a_hole_is_cut_and_its_siblings_stay() -> None:
    found = pieces(subtract(cover("/a"), cover("/a/b")))
    assert found == Pieces(("/a", "/a/b0"), (("/a/", "/a/b"), ("/a/b", "/a/b/"), ("/a/b0", "/a0")))
    assert _holds(found, "/a/b-c") and _holds(found, "/a/b0") and _holds(found, "/a/c")
    assert not _holds(found, "/a/b") and not _holds(found, "/a/b/x")


def test_sibling_prefixes_whose_subtrees_touch_ship_no_sentinel() -> None:
    # /v1's subtree ends exactly where the point /v10 begins, so the merged
    # span's upper bound carries the sentinel: it is the open range up to
    # /v10 plus the point /v10, never a bound ending in NUL.
    spans = union(cover("/v1"), cover("/v10"))
    assert spans == (("/v1", "/v1\x00"), ("/v1/", "/v10\x00"), ("/v10/", "/v100"))
    found = pieces(spans)
    assert found == Pieces(("/v1", "/v10"), (("/v1/", "/v10"), ("/v10/", "/v100")))
    _assert_well_formed(found, {"/v1", "/v10"})
    for path in ("/v1", "/v1/x", "/v10", "/v10/x", "/v1-x", "/v10-x"):
        assert _holds(found, path) is contains(spans, path)
    assert (
        _holds(found, "/v1/x") and _holds(found, "/v10") and not _holds(found, "/v100") and not _holds(found, "/v1-x")
    )


def test_the_ranges_are_computed_once() -> None:
    rights = resolve({"ann": frozenset()}, [GrantRow("ann", "/a", "read")], "read")
    assert rights.ranges() is rights.ranges()


# ---------------------------------------------------------------------------
# Rights shapes
# ---------------------------------------------------------------------------


def test_a_grant_on_the_root_resolves_to_the_whole_mount() -> None:
    rights = resolve({"ann": frozenset()}, [GrantRow("ann", "/", "read_write")], "read_write")
    assert rights.whole and rights == Rights.everything("read_write")
    assert rights.covers("/any/where") and rights.covers_subtree("/any") and rights.covers_subtree(ROOT)
    assert rights.roots == (ROOT,)


def test_the_whole_mount_is_semantic_not_one_row() -> None:
    # A group reads the root and ann reads /a on top: the grants together
    # admit every row, so the predicate is skipped.
    rows = [GrantRow("group:g", "/", "read"), GrantRow("ann", "/a", "read")]
    assert resolve({"ann": frozenset({"group:g"})}, rows, "read").whole


def test_nothing_is_empty_and_admits_only_by_the_everyone_level() -> None:
    rights = Rights.nothing("read")
    assert rights.empty
    assert not rights.admits("/a", None, NONE)
    assert not rights.admits("/a", "ann", NONE)
    assert rights.admits("/a", None, READ) and rights.admits("/a", None, READ_WRITE)
    assert rights.reaches("/a", READ) and not rights.reaches("/a", NONE)
    assert not rights.covers_subtree("/a")
    assert rights.roots == ()


def test_posture_rows_never_enter_the_compile() -> None:
    # The everyone rows live on the entry rows: a caller with no grant of
    # its own compiles to nothing, and each row's label decides for it.
    rows = [GrantRow("*", "/", "read_write"), GrantRow("*", "/a", "read"), GrantRow("*", "/a/b", "none")]
    rights = resolve({"ann": frozenset()}, rows, "read")
    assert rights.spans == () and rights.roots == () and not rights.whole
    assert rights.owner_arms == (OwnerArm("ann", (ROOT,)),)
    assert rights.admits("/a/x", None, READ) and not rights.admits("/a/b/x", None, NONE)
    assert rights.need == LEVEL_RANK["read"]
    assert resolve({"ann": frozenset()}, rows, "read_write").need == LEVEL_RANK["read_write"]


def test_the_everyone_level_is_read_before_the_pieces() -> None:
    rights = resolve({"ann": frozenset()}, [GrantRow("ann", "/a", "read")], "read_write")
    assert not rights.admits("/a/x", None, READ) and rights.admits("/a/x", None, READ_WRITE)
    assert not rights.admits("/z", None, READ) and rights.admits("/z", "ann", NONE)


def test_roots_are_the_granted_prefixes_no_other_grant_covers() -> None:
    rows = [GrantRow("ann", "/a/b/c", "read"), GrantRow("ann", "/z", "read"), GrantRow("ann", "/a/b/c/d", "read")]
    rights = resolve({"ann": frozenset()}, rows, "read")
    assert rights.roots == ("/a/b/c", "/z")
    assert rights.spans == cover_all(("/a/b/c", "/z"))


def test_owner_arms_are_per_member_and_trimmed_by_the_shared_prefixes() -> None:
    rows = [GrantRow("bob", "/hr", "read"), GrantRow("ann", "/pub", "read"), GrantRow("bob", "/pub", "read")]
    rights = resolve({"ann": frozenset(), "bob": frozenset()}, rows, "read")
    # ann's own row under /hr passes (bob reads /hr); under /pub the shared prefix already covers it.
    assert rights.owner_arms == (OwnerArm("ann", ("/hr",)),)
    assert rights.admits("/hr/case.md", "ann", NONE)
    assert not rights.admits("/hr/case.md", "bob", NONE)
    assert rights.roots == ("/pub",)


def test_an_owner_arm_never_names_a_row_the_spans_do() -> None:
    # ann's floor is the whole mount less /pub, which both already read:
    # the owner branch and the range branch stay disjoint by construction.
    rows = [GrantRow("ann", "/pub", "read"), GrantRow("bob", "/", "read")]
    rights = resolve({"ann": frozenset(), "bob": frozenset()}, rows, "read")
    assert rights.owner_arms == (OwnerArm("ann", (ROOT,)),)
    assert rights.ranges().owners[0][1] == pieces(subtract(FULL, cover("/pub")))


def test_a_lone_member_owns_everywhere_the_shared_prefixes_do_not_reach() -> None:
    rights = resolve({"ann": frozenset()}, [GrantRow("ann", "/pub", "read")], "read")
    assert rights.owner_arms == (OwnerArm("ann", (ROOT,)),)
    assert rights.admits("/hr/case.md", "ann", NONE) and not rights.admits("/hr/case.md", None, NONE)


def test_a_pending_narrowing_is_a_hole_the_label_cannot_fill() -> None:
    rows = [GrantRow("*", "/", "read"), GrantRow("*", "/a", "none"), GrantRow("*", "/a/b", "read")]
    rows += [GrantRow("ann", "/a/c", "read"), GrantRow("ann", "/z", "read")]
    rights = resolve({"ann": frozenset()}, rows, "read", pending={"/a"})
    assert rights.holes == subtract(cover("/a"), cover("/a/b"))
    assert rights.spans == cover_all(("/a/c", "/z")) and rights.roots == ("/a/c", "/z")
    # A stale label inside the hole admits nothing; the grant and the owner floor still do.
    assert not rights.admits("/a/x", None, READ) and rights.admits("/a/c/x", None, READ)
    assert rights.admits("/a/x", "ann", NONE) and not rights.admits("/a/x", "bob", READ)
    # Beneath the deeper posture row and outside the region the label is the truth.
    assert (
        rights.admits("/a/b/x", None, READ) and rights.admits("/q", None, READ) and not rights.admits("/q", None, NONE)
    )
    # A creation is judged by the posture rows, so ``reaches`` keeps no hole.
    assert not rights.reaches("/a/x", NONE) and rights.reaches("/a/x", READ)
    found = rights.ranges()
    assert found.holes == pieces(rights.holes)
    assert found.holed_arms == pieces(cover("/a/c"))
    assert found.holed_owners == (("ann", pieces(subtract(cover("/a"), cover_all(("/a/b", "/a/c"))))),)


def test_a_pending_widening_joins_the_spans_and_the_roots() -> None:
    rows = [GrantRow("*", "/", "none"), GrantRow("*", "/a", "read_write"), GrantRow("*", "/a/b", "none")]
    rights = resolve({"ann": frozenset()}, rows, "read", pending={"/a"})
    assert rights.holes == () and rights.spans == subtract(cover("/a"), cover("/a/b")) and rights.roots == ("/a",)
    assert (
        rights.admits("/a/x", None, NONE)
        and not rights.admits("/a/b/x", None, NONE)
        and not rights.admits("/q", None, NONE)
    )
    assert rights.ranges().holed_arms == Pieces((), ()) and rights.ranges().holed_owners == ()
    # The root widening with nothing beneath it is the whole mount.
    whole = resolve({"ann": frozenset()}, [GrantRow("*", "/", "read")], "read", pending={"/"})
    assert whole.whole and whole.holes == ()
    # Settled rows never enter: without ``pending`` the same rows compile to nothing.
    assert resolve({"ann": frozenset()}, rows, "read").spans == ()


def test_three_members_each_get_the_meet_of_the_other_two() -> None:
    rows = [GrantRow("u1", "/a", "read"), GrantRow("u2", "/a/b", "read")]
    rows += [GrantRow("u3", "/a/b/c", "read"), GrantRow("u3", "/z", "read")]
    rights = resolve({"u1": frozenset(), "u2": frozenset(), "u3": frozenset()}, rows, "read")
    assert rights.spans == cover("/a/b/c")
    assert rights.owner_arms == (OwnerArm("u3", ("/a/b",)),)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _holds(found: Pieces, path: str) -> bool:
    return path in found.points or any(lo < path < hi for lo, hi in found.opens)


def _deeper(everyone_rows: list[GrantRow], prefix: str) -> list[str]:
    return [row.path_prefix for row in everyone_rows if row.path_prefix != prefix and covers(prefix, row.path_prefix)]


def _assert_well_formed(found: Pieces, prefixes: set[str]) -> None:
    """Sorted, disjoint, and every bound ``/``, ``0``, or a stored prefix ``p``, ``p/`` or ``p0``."""
    assert list(found.points) == sorted(set(found.points))
    assert all(lo < hi for lo, hi in found.opens)
    assert all(left[1] <= right[0] for left, right in pairwise(found.opens))
    assert not any(any(lo < point < hi for lo, hi in found.opens) for point in found.points)
    bounds = [*found.points, *(b for pair in found.opens for b in pair)]
    allowed = {ROOT, "0"} | prefixes | {p + "/" for p in prefixes} | {p + "0" for p in prefixes}
    assert all(bound in allowed for bound in bounds), bounds
    assert not any("\x00" in bound for bound in bounds)
    assert not any(bound[-1] < " " for bound in bounds)


# ---------------------------------------------------------------------------
# A sealed region, and the join of one folder
# ---------------------------------------------------------------------------

TMP = "/tmp"
OWN = "/tmp/ann/s2"
OTHER = "/tmp/ann/s1/out.txt"


def _held(levels: dict[str, GrantLevel], level: GrantLevel) -> Rights:
    rows = [GrantRow("ann", prefix, held) for prefix, held in levels.items()]
    return resolve({"ann": frozenset()}, rows, level)


def test_a_sealed_region_admits_by_no_label_and_no_owner_floor() -> None:
    floor = _held({"/home/ann": "read"}, "read")
    assert floor.admits(OTHER, "ann", 0), "the owner floor reaches a row ann owns before the seal"
    assert floor.admits(OTHER, None, LEVEL_RANK["read"]), "and a label everyone holds admits"

    sealed = floor.sealed_at(TMP)

    assert sealed.sealed == cover(TMP)
    assert not sealed.holes, "a hole is still empty at rest"
    for path in (TMP, "/tmp/ann", OWN, OTHER):
        assert not sealed.admits(path, "ann", 0)
        assert not sealed.admits(path, None, LEVEL_RANK["read_write"])
        assert not sealed.reaches(path, LEVEL_RANK["read_write"])
    for path in ("/tmp-x/f", "/tmp0", "/tmpx"):
        assert sealed.admits(path, "ann", 0), "the edges of the region are exact"
        assert sealed.reaches(path, LEVEL_RANK["read"])
    assert sealed.admits("/home/ann/a", None, 0)
    assert not sealed.empty and not sealed.whole


def test_sealing_cuts_a_grant_at_the_root_and_keeps_the_paths_beside_tmp() -> None:
    whole = _held({"/": "read"}, "read")
    assert whole.whole

    sealed = whole.sealed_at(TMP)

    assert not sealed.whole
    assert sealed.spans == subtract(FULL, cover(TMP))
    assert sealed.roots == (ROOT,)
    assert not sealed.covers(TMP) and not sealed.covers(OTHER)
    assert sealed.covers("/tmp-x/f") and sealed.covers("/tmp0") and sealed.covers("/docs/a.md")
    assert not sealed.covers_subtree(ROOT)
    assert sealed.at_level("list").sealed == cover(TMP)
    assert not sealed.at_level("list").admits(OTHER, "ann", LEVEL_RANK["read"])


def test_sealing_drops_a_root_beneath_the_region_and_a_grant_at_it() -> None:
    held = _held({"/tmp": "read", "/tmp/ann": "read", "/docs": "read"}, "read").sealed_at(TMP)

    assert held.roots == ("/docs",)
    assert held.spans == cover("/docs")


def test_nothing_sealed_is_not_empty_so_the_label_alone_never_decides() -> None:
    sealed = Rights.nothing("read").sealed_at(TMP)

    assert not sealed.empty
    assert not sealed.admits(OTHER, None, LEVEL_RANK["read"])
    assert sealed.admits("/docs/a.md", None, LEVEL_RANK["read"])


def test_the_pieces_of_sealed_rights_carry_the_region_as_holes() -> None:
    sealed = _held({"/home/ann": "read"}, "read").sealed_at(TMP)

    found = sealed.ranges()

    assert found.holes == pieces(cover(TMP))
    assert found.holed_arms == Pieces((), ())
    assert found.holed_owners == ()
    assert all(not contains(cover(TMP), point) for _owner, held in found.owners for point in held.points)
    assert sealed.unlabelled == cover(TMP)


@pytest.mark.parametrize("level", list(GRANTABLE_LEVELS))
def test_a_joined_folder_is_held_beneath_at_every_rung_and_itself_at_read(level: GrantLevel) -> None:
    itself = LEVEL_RANK[level] <= LEVEL_RANK["read"]
    sealed = _held({"/": "read_write"}, level).sealed_at(TMP)

    joined = sealed.with_folder(OWN, itself=itself)

    assert joined.admits(OWN + "/x.txt", None, 0)
    assert joined.admits(OWN + "/deep/er/x.txt", "zed", 0)
    assert joined.covers_subtree(OWN + "/deep")
    assert joined.admits(OWN, None, 0) is itself
    for path in (TMP, "/tmp/ann", OTHER, "/tmp/ann/s2-old/x", "/tmp/ann/s20", "/tmp/ann/s2.bak"):
        assert not joined.admits(path, "ann", LEVEL_RANK["read_write"]), path
    assert OWN in joined.roots and ROOT in joined.roots
    assert joined.sealed == cover(TMP)
    assert joined.admits("/docs/a.md", None, 0)
    found = joined.ranges()
    assert found.holed_arms == pieces(intersect(joined.spans, cover(TMP)))
    assert (OWN + "/", OWN + "0") in found.holed_arms.opens
    assert (OWN in found.holed_arms.points) is itself


def test_a_join_equals_the_union_of_its_spans() -> None:
    rng = random.Random(11)
    folders = [f"/tmp/{owner}/{name}" for owner in ("ann", "a%2Fb", "zed") for name in ("s1", "s1.2", "s10", "t")]
    for _ in range(200):
        prefixes = rng.sample(["/a", "/a/b", "/docs", "/tmp-x", "/tmq", "/z", "/tm", "/tmp0"], k=rng.randint(0, 5))
        sealed = Rights("read", cover_all(prefixes), roots=tuple(prefixes)).sealed_at(TMP)
        folder = rng.choice(folders)
        for itself in (True, False):
            point = [(folder, folder + "\x00")] if itself else []
            wanted = union(sealed.spans, normalise([*point, (folder + "/", folder + "0")]))

            assert sealed.with_folder(folder, itself=itself).spans == wanted


def test_a_join_over_spans_that_already_hold_the_folder_is_their_union() -> None:
    """Guards a join that inserts its spans beside ones that overlap them, which leaves the set unsorted."""
    sealed = _held({"/docs": "read"}, "read").sealed_at(TMP)
    once = sealed.with_folder(OWN, itself=True)

    assert once.with_folder(OWN, itself=True).spans == once.spans
    assert once.with_folder(OWN, itself=False).spans == once.spans
    open_tmp = _held({"/tmp": "read"}, "read")
    assert open_tmp.with_folder(OWN, itself=True).spans == open_tmp.spans


def test_a_join_shares_the_owned_sets_and_computes_its_own_pieces() -> None:
    sealed = _held({"/home/ann": "read"}, "read").sealed_at(TMP)
    before = sealed.ranges()

    joined = sealed.with_folder(OWN, itself=True)

    assert joined._owned is sealed._owned
    assert joined.owner_arms is sealed.owner_arms
    assert joined.ranges() is not before
    assert sealed.ranges() is before
    assert joined.ranges().owners == before.owners


# ---------------------------------------------------------------------------
# What a statement that reads the rows itself must be told
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("layout", LAYOUTS, ids=["base", "siblings"])
def test_the_spans_are_the_rows_covers_widened_sealed_and_joined_in_that_order(layout: Layout) -> None:
    """Guards a statement that reads the rows itself restating the spans from fewer facts than made them.

    For one subject whose rights are not whole, the spans equal the union of its rows' covers and the widened
    regions, less the sealed region, and then the joined folder. Posture rows are held pending, so both occur.
    """
    rng = random.Random(1217)
    checked = 0
    for _ in range(RESTATED):
        world = random_world(rng, layout)
        postures = [row.path_prefix for row in world.grants if row.principal_id == "*"]
        pending = rng.sample(postures, rng.randint(0, min(2, len(postures))))
        for sub in ("u1", "u2", "u3"):
            ids = {sub, *world.closure(sub)}
            for level in GRANTABLE_LEVELS:
                need = LEVEL_RANK[level]
                rights = resolve({sub: world.closure(sub)}, world.grants, level, pending=pending)
                rows = [r.path_prefix for r in world.grants if r.principal_id in ids and LEVEL_RANK[r.level] >= need]
                granted = cover_all(rows)
                if rights.whole:
                    # Whole rights are judged by no statement, and carry no owner arm to say they were compiled so.
                    assert rights.owner_arms == () and rights.widened == NO_SPANS
                    continue
                assert rights.owner_arms == (OwnerArm(sub, (ROOT,)),)
                for folder in (None, OWN):
                    held = rights.sealed_at(TMP) if folder else rights
                    held = held.with_folder(folder, itself=need <= LEVEL_RANK["read"]) if folder else held
                    restated = union(subtract(union(granted, held.widened), held.sealed), held.joined)
                    assert held.spans == restated, (world.grants, sub, level, pending, folder)
                    assert not subtract(held.joined, held.sealed)
                    assert held.at_level(level).widened is held.widened and held.at_level(level).joined is held.joined
                    checked += 1
    assert checked > RESTATED * len(GRANTABLE_LEVELS)


def test_sealing_after_a_join_takes_the_sealed_region_out_of_what_was_joined() -> None:
    """Guards a seal applied after a join leaving the joined folder admitted inside the new seal."""
    joined = _held({"/docs": "read"}, "read").sealed_at(TMP).with_folder(OWN, itself=True)
    assert joined.joined == cover(OWN)

    resealed = joined.sealed_at(OWN)

    assert resealed.joined == NO_SPANS and not resealed.covers(OWN + "/x")
    assert resealed.spans == union(subtract(cover("/docs"), resealed.sealed), resealed.joined)


def test_the_rows_decide_a_road_only_where_the_final_rights_are_what_the_rows_say() -> None:
    """Guards a road settled from the stored rows where a seal, a join or a relabel in flight overrules them."""
    rows = [GrantRow("*", "/", "none"), GrantRow("*", "/top/open", "read"), GrantRow("*", "/low/pub", "none")]
    rows.append(GrantRow("ann", "/docs", "list"))
    asked = ["/docs", "/top", "/top/open", "/topper", "/low", "/low0", "/tmp", "/tmp/ann", "/tmp-x", "/tmp0", "/plain"]

    at_rest = resolve({"ann": frozenset()}, rows, "list")
    assert at_rest.judged_by_rows(asked) == set(asked) - {"/docs"}, "what the spans cover is shown, not judged"

    held = resolve({"ann": frozenset()}, rows, "list", pending={"/top/open", "/low/pub"})
    assert held.widened == cover("/top/open") and held.holes == cover("/low/pub")
    in_flight = held.judged_by_rows(asked)
    assert in_flight == {"/topper", "/low0", "/tmp", "/tmp/ann", "/tmp-x", "/tmp0", "/plain"}

    sealed = held.sealed_at(TMP)
    assert sealed.judged_by_rows(asked) == in_flight - {"/tmp", "/tmp/ann"}
    joined = at_rest.with_folder("/home/ann/s2", itself=True)
    assert joined.judged_by_rows(["/home", "/home/ann", "/home0", "/plain"]) == {"/home0", "/plain"}
    assert at_rest.judged_by_rows([ROOT]) == {ROOT} and held.judged_by_rows([ROOT]) == set()
