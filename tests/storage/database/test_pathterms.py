"""The term compiler and the allow-list seam — the superset battery.

The one law under test: nomination built from compiled terms
over-approximates the glob authority — every path the compiled
``GlobFilter`` matches is nominated by the term evaluation, for every
(path, glob) pair in the generated cross — and exclusions never enter
the seam at all. The DB half proves the same law through the posting
table and the path lookup: the allow-list ids always cover the
authority's matches, void channels return ``None``, dead terms and
literal paths that name no row return honestly empty sets.
"""

from __future__ import annotations

import string
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import select

from tests.support.database_helpers import _url
from vfs.deadline import Deadline
from vfs.models import Entry
from vfs.paths import Path, resolve_path
from vfs.pattern_matching import compile_gates, glob_defect
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.pathterms import (
    ArmTerms,
    NameFact,
    _term_counts,
    allow_list_ids,
    compile_channel,
    compile_terms,
)
from vfs.storage.backends.database.segments import path_segments

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

# A corpus of stored-path shapes: root-level, nested, recurring names,
# dotfiles, case variants, dotted directory names, deep chains, plus
# term-overlap decoys (a segment shared without the whole conjunction)
# and a five-literal chain that makes the intersection cap slice.
PATHS = tuple(
    Path(text)
    for text in (
        "/Makefile",
        "/notes.txt",
        "/src/main.py",
        "/src/app/main.py",
        "/src/app/util/helpers.py",
        "/src/test_alpha.py",
        "/src/alpha_test.c",
        "/src/.py",
        "/src/app.tests/x.py",
        "/docs/readme.md",
        "/docs/img1/photo.png",
        "/a/x/a/f.txt",
        "/a/a/a.txt",
        "/Docs/Readme.MD",
        "/.hidden/config",
        "/deep/er/est/leaf",
        "/app/solo.txt",
        "/p1/p2/p3/p4/p5/leaf.txt",
        "/p2/p3/p4/p5/decoy.txt",
    )
)

# Glob shapes across the language: anchored and floating, extension
# tails, stem prefixes and suffixes, classes, braces, ** at every
# position, full-literal paths, and the unbounded catch-alls.
GLOBS = (
    "src/**/*.py",
    "src/*.py",
    "**/*.py",
    "*.py",
    "*.PY",
    "Makefile",
    "**/Makefile",
    "src/**",
    "/src/**",
    "docs/*",
    "*/main.py",
    "src/app/*.py",
    "{src,docs}/**/*.p?",
    "src/**/test_*.py",
    "test_*.py",
    "*_test.c",
    "docs/img[0-9]/*.png",
    "a/**/f.txt",
    "/a/a/a.txt",
    "?",
    "**",
    "src/app.tests/*.py",
    ".hidden/**",
    "/deep/er/**",
    "src/{app,app.tests}/**",
    "/Makefile",
    "/src/app",
    "src/app/main.py",
    "/docs/readme.md",
    "/Docs/Readme.MD",
    "/src/.py",
    "/.hidden/config",
    "/{src,docs}/main.py",
    "/src/ghost",
)

# Every printable ASCII character and a few beyond it (an accented letter,
# sharp s, sigma, dotless i, a ligature, an emoji, a no-break space), each
# tried as the middle of one literal component.
COMPONENT_CHARS = tuple(
    dict.fromkeys(string.printable + "".join(map(chr, (0xE9, 0xDF, 0x3A3, 0x131, 0xFB01, 0x1F600, 0xA0))))
)


def _admits(pattern: str, path: Path) -> bool:
    """The authority's verdict on one path: the call's gates over one native judgement."""
    gates = compile_gates((pattern,))
    native = gates.native(Deadline.never())
    assert native is not None
    (verdict,), _completed = native.judge([(str(path), path.name)], budget=None)
    return gates.admits(verdict, path.ext)


def _nominated(arm: ArmTerms, path: Path) -> bool:
    """The pure mirror of the arm's nomination terms, exactly as SQL would apply them."""
    if arm.literal_path is not None:
        return str(path) == arm.literal_path
    if not (arm.segments <= path_segments(str(path))):
        return False
    if arm.ext is not None and path.ext != arm.ext.ext and path.name != arm.ext.dot_suffix:
        return False
    if arm.name is not None:
        if arm.name.prefix:
            return path.name.startswith(arm.name.text)
        return path.name == arm.name.text
    return True


@pytest.fixture
async def storage(tmp_path) -> AsyncIterator[DatabaseStorage]:
    mount = DatabaseStorage(url=_url(tmp_path))
    entries = [Entry(path=path, content=f"body of {path}") for path in PATHS]
    assert (await mount.write(entries=entries, parents=True)).success is True
    yield mount
    await mount.close()


# ---------------------------------------------------------------------------
# The compiler — term shapes per pattern
# ---------------------------------------------------------------------------


class TestCompileTerms:
    def test_directory_literals_become_segment_terms(self) -> None:
        (arm,) = compile_terms("src/**/*.py")
        assert arm.pattern == "/src/**/*.py"
        assert arm.segments == {"src"}
        assert arm.ext is not None and arm.ext.ext == "py"
        assert arm.name is None

    def test_a_full_literal_path_pins_everything(self) -> None:
        (arm,) = compile_terms("/a/b/f.txt")
        assert arm.segments == {"a", "b"}
        assert arm.name == NameFact(text="f.txt", prefix=False)
        assert arm.ext is not None and arm.ext.ext == "txt"

    def test_basename_literal_and_stem_prefix_tails(self) -> None:
        (makefile,) = compile_terms("src/**/Makefile")
        assert makefile.name == NameFact(text="Makefile", prefix=False)
        assert makefile.ext is None
        (stem,) = compile_terms("test_*.py")
        assert stem.segments == frozenset()
        assert stem.name == NameFact(text="test_", prefix=True)
        assert stem.ext is not None and stem.ext.ext == "py"

    def test_wildcard_and_class_components_contribute_nothing(self) -> None:
        (arm,) = compile_terms("docs/img[0-9]/*.png")
        assert arm.segments == {"docs"}
        (starred,) = compile_terms("*/x.py")
        assert starred.segments == frozenset()
        assert starred.name == NameFact(text="x.py", prefix=False)

    def test_suffix_stems_pin_only_the_extension(self) -> None:
        (arm,) = compile_terms("*_test.c")
        assert arm.segments == frozenset()
        assert arm.name is None
        assert arm.ext is not None and arm.ext.ext == "c"

    def test_the_catch_alls_are_unbounded(self) -> None:
        for pattern in ("**", "*", "?", "**/*"):
            (arm,) = compile_terms(pattern)
            assert arm.segments == frozenset()
            assert arm.segment_bounded is False

    def test_brace_arms_compile_separately(self) -> None:
        arms = compile_terms("{src,docs}/**/*.md")
        assert [arm.segments for arm in arms] == [{"src"}, {"docs"}]

    def test_a_leaf_double_star_pins_no_name(self) -> None:
        (arm,) = compile_terms("src/**")
        assert arm.segments == {"src"}
        assert arm.name is None
        assert arm.ext is None

    def test_root_level_literals_have_no_segment_terms(self) -> None:
        (arm,) = compile_terms("/Makefile")
        assert arm.segments == frozenset()
        assert arm.name == NameFact(text="Makefile", prefix=False)

    def test_a_literal_arm_beneath_a_directory_names_its_one_path(self) -> None:
        for pattern, path in (("a/b/f.txt", "/a/b/f.txt"), ("/src/app", "/src/app")):
            (arm,) = compile_terms(pattern)
            assert arm.literal_path == path
            assert arm.segment_bounded is True

    def test_a_wildcard_a_class_a_floating_name_or_a_top_level_literal_names_no_path(self) -> None:
        patterns = ("src/**", "src/*.py", "a/?/f.txt", "docs/img[0-9]/x.png", "src/[*]/x.py", "Makefile", "/Makefile")
        for pattern in patterns:
            (arm,) = compile_terms(pattern)
            assert arm.literal_path is None, pattern


class TestCompileChannel:
    def test_channel_dedupes_patterns_and_arms(self) -> None:
        channel = compile_channel(("src/**", "src/**", "{src,src}/**"))
        assert len(channel.arms) == 1

    def test_prunable_requires_every_arm_segment_bounded(self) -> None:
        assert compile_channel(("src/**", "docs/**")).prunable is True
        assert compile_channel(("src/**", "*.py")).prunable is False
        assert compile_channel(()).prunable is False

    def test_a_top_level_literal_still_voids_the_channel(self) -> None:
        # A top-level path has no directory above it, so no segment term:
        # it stays unbounded, and the channel that holds it builds no list.
        assert compile_channel(("/Makefile",)).prunable is False
        assert compile_channel(("/Makefile", "src/**")).prunable is False


# ---------------------------------------------------------------------------
# The superset battery — generated paths x generated globs
# ---------------------------------------------------------------------------


class TestSupersetLaw:
    @pytest.mark.parametrize("pattern", GLOBS)
    def test_term_nomination_covers_the_authority(self, pattern: str) -> None:
        assert glob_defect(pattern) is None
        arms = compile_terms(pattern)
        for path in PATHS:
            if _admits(pattern, path):
                assert any(_nominated(arm, path) for arm in arms), f"{pattern!r} matches {path} but no arm nominates it"

    def test_a_literal_arm_matches_its_own_path_and_no_other(self) -> None:
        # Path equality is exact both ways, a change of case included: the
        # authority admits the arm's own path and no other corpus path.
        literal = [arm for pattern in GLOBS for arm in compile_terms(pattern) if arm.literal_path is not None]
        corpus = {str(path) for path in PATHS}
        assert sum(arm.literal_path in corpus for arm in literal) >= 6  # the pin is non-vacuous
        for arm in literal:
            for path in PATHS:
                assert _admits(arm.pattern, path) is (str(path) == arm.literal_path), f"{arm.pattern!r} against {path}"

    def test_a_literal_component_of_any_printable_character_matches_itself_alone(self) -> None:
        # Which characters make a component literal decides exactness: one the
        # pattern language reads as syntax would admit a path the arm never named.
        reached = 0
        for char in COMPONENT_CHARS:
            pattern = f"/d/x{char}y"
            if glob_defect(pattern) is not None or resolve_path(pattern).path is None:
                continue
            arms = compile_terms(pattern)
            text = arms[0].literal_path if len(arms) == 1 else None
            if text is None:
                continue
            arm = arms[0]
            reached += 1
            literal = resolve_path(text).path
            assert literal is not None and _admits(arm.pattern, literal), repr(char)
            for decoy in ("/d/xy", f"/d/x{char}{char}y", "/d/xzy", pattern.upper()):
                path = resolve_path(decoy).path
                # A decoy the path type refuses, or reads as the literal's own path, judges nothing.
                if path is None or path == literal:
                    continue
                assert not _admits(arm.pattern, path), (repr(char), decoy)
        assert reached >= 97  # measured: printable ASCII less "*?[{}" and five whitespace, and seven beyond

    def test_directory_positions_nominate_ancestors_not_order(self) -> None:
        # Order and position stay the authority's job: the terms
        # over-approximate by design, never the other way around.
        (arm,) = compile_terms("a/x/**")
        assert _nominated(arm, Path("/x/a/f.txt")) is True
        assert _admits("a/x/**", Path("/x/a/f.txt")) is False


# ---------------------------------------------------------------------------
# The allow-list seam — id sets from the posting table
# ---------------------------------------------------------------------------


async def _paths_by_id(storage: DatabaseStorage) -> dict[int, str]:
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        rows = (await session.execute(select(entry.c.id, entry.c.path))).all()
    return {row.id: row.path for row in rows}


async def _allow_list(
    storage: DatabaseStorage,
    patterns: tuple[str, ...],
    *,
    fan_arms: int = 200,
    deadline: Deadline | None = None,
) -> list[int] | None:
    channel = compile_channel(patterns)
    horizon = deadline if deadline is not None else Deadline.after(60)
    async with storage._host.session_factory() as session:
        return await allow_list_ids(
            session,
            storage._host.tables,
            storage._host.profile,
            storage._host.membership_budget,
            channel,
            fan_arms=fan_arms,
            deadline=horizon,
        )


async def _recorded(
    storage: DatabaseStorage, patterns: tuple[str, ...], monkeypatch: pytest.MonkeyPatch, *, budget: int | None = None
) -> tuple[list[int] | None, list[str]]:
    """One allow-list build and the shape of every statement it issued, in order."""
    shapes: list[str] = []
    async with storage._host.session_factory() as session:
        real = session.execute

        async def spying(stmt, *args, **kwargs):
            shapes.append(_shape(stmt))
            return await real(stmt, *args, **kwargs)

        monkeypatch.setattr(session, "execute", spying)
        ids = await allow_list_ids(
            session,
            storage._host.tables,
            storage._host.profile,
            storage._host.membership_budget if budget is None else budget,
            compile_channel(patterns),
            fan_arms=200,
            deadline=Deadline.after(60),
        )
    return ids, shapes


def _shape(stmt: Any) -> str:
    """Which of the seam's statements *stmt* is: the term count, the path lookup or an arm's join."""
    sql = str(stmt)
    if "JOIN" in sql:
        return "join"
    if "GROUP BY" in sql:
        return "count"
    if "vfs_entries.path IN" in sql:
        return "lookup"
    return sql


class TestAllowListSeam:
    async def test_the_allow_list_covers_the_authority(self, storage: DatabaseStorage) -> None:
        ids = await _allow_list(storage, ("src/**/*.py",))
        assert ids is not None
        by_id = await _paths_by_id(storage)
        admitted = {by_id[doc_id] for doc_id in ids}
        matched = {str(path) for path in by_id.values() if _admits("src/**/*.py", Path(path))}
        assert matched <= admitted

    async def test_multi_term_arms_intersect(self, storage: DatabaseStorage) -> None:
        ids = await _allow_list(storage, ("src/app/**",))
        assert ids is not None
        by_id = await _paths_by_id(storage)
        admitted = {by_id[doc_id] for doc_id in ids}
        # Every admitted row carries both segments among its ancestors.
        assert admitted
        for path in admitted:
            assert {"src", "app"} <= path_segments(path)

    async def test_the_union_spans_the_channel(self, storage: DatabaseStorage) -> None:
        src = await _allow_list(storage, ("src/**",))
        docs = await _allow_list(storage, ("docs/**",))
        both = await _allow_list(storage, ("src/**", "docs/**"))
        assert src is not None and docs is not None and both is not None
        assert set(both) == set(src) | set(docs)

    async def test_brace_arms_union_like_separate_globs(self, storage: DatabaseStorage) -> None:
        braced = await _allow_list(storage, ("{src,docs}/**",))
        separate = await _allow_list(storage, ("src/**", "docs/**"))
        assert braced is not None and separate is not None
        assert braced == separate

    async def test_an_unbounded_arm_voids_pruning(self, storage: DatabaseStorage) -> None:
        assert await _allow_list(storage, ("*.py",)) is None
        assert await _allow_list(storage, ("src/**", "**")) is None
        assert await _allow_list(storage, ()) is None

    async def test_a_dead_term_is_an_honest_empty_set(self, storage: DatabaseStorage) -> None:
        ids = await _allow_list(storage, ("nosuchdir/**",))
        assert ids is not None
        assert ids == []
        union = await _allow_list(storage, ("nosuchdir/**", "docs/**"))
        docs = await _allow_list(storage, ("docs/**",))
        assert union is not None and docs is not None
        assert union == docs

    async def test_a_dead_term_short_circuits_its_arm(self, storage: DatabaseStorage) -> None:
        # Both terms compile, but the dead one intersects first (it is
        # the smallest posting) and empties the arm without a second look.
        ids = await _allow_list(storage, ("ghost/src/**",))
        assert ids == []

    async def test_the_intersection_excludes_a_term_overlap_decoy(self, storage: DatabaseStorage) -> None:
        # /app/solo.txt carries the rarer term without the conjunction —
        # a join shortened to the rarest term alone would admit it.
        ids = await _allow_list(storage, ("src/app/**",))
        assert ids is not None
        by_id = await _paths_by_id(storage)
        admitted = {by_id[doc_id] for doc_id in ids}
        assert "/src/app/main.py" in admitted
        assert not any(path.startswith("/app/") for path in admitted)

    async def test_a_wide_arm_slices_to_the_rarest_terms_and_stays_sound(self, storage: DatabaseStorage) -> None:
        # Five literal directories exceed the intersection cap: the join
        # keeps the four rarest, and p1 (rarest) always survives.
        ids = await _allow_list(storage, ("p1/p2/p3/p4/p5/*.txt",))
        assert ids is not None
        by_id = await _paths_by_id(storage)
        admitted = {by_id[doc_id] for doc_id in ids}
        assert "/p1/p2/p3/p4/p5/leaf.txt" in admitted
        assert "/p2/p3/p4/p5/decoy.txt" not in admitted

    async def test_the_join_drives_from_the_rarest_term(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Written order seeds engines that join in written order: the
        # anchor condition must name the rarest term, not the first.
        channel = compile_channel(("docs/img1/**",))
        captured: list[Any] = []
        async with storage._host.session_factory() as session:
            real = session.execute

            async def spying(stmt, *args, **kwargs):
                captured.append(stmt)
                return await real(stmt, *args, **kwargs)

            monkeypatch.setattr(session, "execute", spying)
            budget = storage._host.membership_budget
            counts = await _term_counts(session, storage._host.tables, storage._host.profile, budget, {"docs", "img1"})
            assert counts["img1"] < counts["docs"]  # the pin is non-vacuous
            ids = await allow_list_ids(
                session,
                storage._host.tables,
                storage._host.profile,
                budget,
                channel,
                fan_arms=200,
                deadline=Deadline.after(60),
            )
        assert ids
        anchor_condition = captured[-1].whereclause.clauses[0]
        assert anchor_condition.right.value == "img1"

    async def test_an_expired_deadline_voids_pruning_whole(self, storage: DatabaseStorage) -> None:
        # Never a partial union: a partial allow-list under-nominates.
        assert await _allow_list(storage, ("src/**", "docs/**"), deadline=Deadline(at=-1.0)) is None

    async def test_a_channel_wider_than_the_fan_voids_pruning(self, storage: DatabaseStorage) -> None:
        # The loop's statement count is caller-sized: past the fan
        # budget, pruning stands down rather than issue one join per arm.
        patterns = ("src/**", "docs/**", "a/**")
        assert await _allow_list(storage, patterns, fan_arms=2) is None
        assert await _allow_list(storage, patterns, fan_arms=3) is not None

    async def test_ids_are_sorted_and_deduped(self, storage: DatabaseStorage) -> None:
        ids = await _allow_list(storage, ("src/**", "src/app/**"))
        assert ids is not None
        assert ids == sorted(set(ids))

    async def test_a_literal_arm_admits_only_rows_at_its_path(self, storage: DatabaseStorage) -> None:
        by_id = await _paths_by_id(storage)
        for literal in ("/src/app", "/src/app/main.py"):
            ids = await _allow_list(storage, (literal,))
            assert ids
            assert {by_id[doc_id] for doc_id in ids} == {literal}

    async def test_a_literal_arm_returns_a_deleted_row_at_its_path(self, storage: DatabaseStorage) -> None:
        # The lookup names no side: the fetch keeps the side the call
        # searches, so a deleted row at the path is never dropped here.
        assert (await storage.delete(path=Path("/src/app/main.py"))).success is True
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as session:
            query = select(entry.c.id, entry.c.deleted_at).where(entry.c.path == "/src/app/main.py")
            [row] = (await session.execute(query)).all()
        assert row.deleted_at is not None
        assert await _allow_list(storage, ("/src/app/main.py",)) == [row.id]

    async def test_a_literal_arm_returns_every_row_at_its_path(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # One live file and two deleted ones share the path: the lookup names no side, so it returns all three.
        for body in ("one", "two"):
            assert (await storage.delete(path=Path("/src/app/main.py"))).success is True
            made = await storage.write(entries=[Entry(path=Path("/src/app/main.py"), content=body)])
            assert made.success is True
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as session:
            query = select(entry.c.id).where(entry.c.path == "/src/app/main.py")
            stored = sorted((await session.execute(query)).scalars())
        assert len(stored) == 3
        ids, shapes = await _recorded(storage, ("/src/app/main.py",), monkeypatch)
        assert ids is not None and sorted(ids) == stored
        assert shapes == ["lookup"]

    async def test_a_root_beside_its_subtree_admits_the_scope_and_the_root_alone(
        self, storage: DatabaseStorage
    ) -> None:
        # The shape a scoped call sends: the root's own path beside its
        # subtree arm. The parent's other children are never admitted.
        ids = await _allow_list(storage, ("/src/app", "/src/app/**"))
        assert ids is not None
        by_id = await _paths_by_id(storage)
        scope = {path for path in by_id.values() if path == "/src/app" or path.startswith("/src/app/")}
        assert scope == {"/src/app", "/src/app/main.py", "/src/app/util", "/src/app/util/helpers.py"}
        assert len(ids) == len(scope)
        assert {by_id[doc_id] for doc_id in ids} == scope

    async def test_a_literal_that_names_no_row_is_an_honest_empty_set(self, storage: DatabaseStorage) -> None:
        assert await _allow_list(storage, ("/src/ghost",)) == []
        union = await _allow_list(storage, ("/src/ghost", "docs/**"))
        assert union is not None
        assert union == await _allow_list(storage, ("docs/**",))

    async def test_every_literal_arm_resolves_in_one_statement(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Literal arms share one path lookup and take no part in the term
        # count, so a call's statements do not grow with its named paths.
        literals = ("/src/main.py", "/docs/readme.md", "/src/app", "/src/app/main.py")
        ids, shapes = await _recorded(storage, literals, monkeypatch)
        assert ids is not None and len(ids) == 4
        assert shapes == ["lookup"]
        ids, shapes = await _recorded(storage, ("/src/app", "/src/app/**"), monkeypatch)
        assert ids is not None
        assert shapes == ["count", "lookup", "join"]

    async def test_literal_arms_past_the_membership_budget_chunk_and_merge(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        literals = ("/src/main.py", "/docs/readme.md", "/src/app")
        ids, shapes = await _recorded(storage, literals, monkeypatch, budget=2)
        assert ids is not None
        by_id = await _paths_by_id(storage)
        assert sorted(by_id[doc_id] for doc_id in ids) == sorted(literals)
        assert shapes == ["lookup", "lookup"]

    async def test_an_expired_deadline_voids_a_literal_channel_whole(self, storage: DatabaseStorage) -> None:
        # Never a partial union: the lookup reads the deadline before each chunk.
        assert await _allow_list(storage, ("/src/app", "/src/main.py"), deadline=Deadline(at=-1.0)) is None

    async def test_exclusions_never_shrink_the_allow_list(self, storage: DatabaseStorage) -> None:
        # The seam takes no exclusion channel at all: rows an exclusion
        # would remove are still nominated — the authority removes them.
        ids = await _allow_list(storage, ("src/**",))
        assert ids is not None
        by_id = await _paths_by_id(storage)
        admitted = {by_id[doc_id] for doc_id in ids}
        assert any(_admits("src/**/*.py", Path(path)) for path in admitted)
