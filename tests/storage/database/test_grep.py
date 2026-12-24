"""The grep pipeline against real sqlite rows: gate, ladder, overlay, budgets.

Direct backend tests — capability declaration is a router concern, so
these rows call ``storage.grep`` straight through the seam. The scan
side serves everything until ``rebuild()`` runs, which is itself the
overlay contract: the same call must answer identically before and
after an index build, so several rows run their assertions in both
worlds.
"""

from __future__ import annotations

import math
import threading
from contextlib import asynccontextmanager
from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING, Any, TypeVar, cast

import pytest
from sqlalchemy import and_, delete, event, func, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.sql import visitors

from tests.support.database_helpers import AllowListSpy, _url, begin_as_writer, writer_engine
from tests.support.partial_callers import BOB, SYSTEM, RecordingSession, partial_store
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from vfs.authority import Authority
from vfs.base import AsyncVirtualFileSystem
from vfs.deadline import WALL_TIME_CAUSE, Deadline
from vfs.models import CONTENT_KINDS, Entry, EntryRow, GrepHit
from vfs.models.rows import LIVE_NAME_INDEX, build_vfs_tables
from vfs.offload import offload_pool
from vfs.paths import Path
from vfs.pattern_matching import ScopeChannel, compile_filter, compile_verifier
from vfs.pattern_matching import glob as glob_module
from vfs.results import ErrorKind, Rows, Severity
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import grep as grep_module
from vfs.storage.backends.database import indexing as indexing_module
from vfs.storage.backends.database import reads as reads_module
from vfs.storage.backends.database import scope as scope_module
from vfs.storage.backends.database.dialects import GENERIC, PROFILES, SQLITE, arm_budget
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.fresh import SIGNED_PAGE_BINDS
from vfs.storage.backends.database.pathterms import compile_channel
from vfs.storage.backends.database.reads import ARM_FIXED_BINDS, AdmittedScope, ext_membership, kind_membership
from vfs.storage.backends.database.rights import Clause
from vfs.storage.backends.database.seams import installed

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Sequence

    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.storage.backends.database.rights import Visibility

E = TypeVar("E", bound=EntryRow)

# One call per scan-tier mode: the overlay of an indexed pattern, the gramless opt-in, and the inversion.
GREP_MODES: dict[str, dict[str, Any]] = {
    "overlay": {"pattern": "lantern"},
    "allow_scan": {"pattern": "an", "allow_scan": True},
    "invert_match": {"pattern": "zebra", "invert_match": True},
}

# The parity corpus: a project two directories deep beside a sibling tree
# no scope reaches, held far under every candidate budget.
PARITY_FILES = {
    "/proj/src/alpha.c": "int alpha(void) {\n    return 0;\n}\n/* Zephyr wind */\n",
    "/proj/src/beta.c": "int beta(void) {\n    return 1;\n}\n",
    "/proj/src/deep/gamma.c": "static int gamma = 0;\nint omega(void) {\n    return gamma;\n}\n",
    "/proj/src/deep/notes.txt": "a zephyr in lower case\nthe return trip\n",
    "/proj/docs/guide.md": "Return to the start.\nalpha and omega\nZEPHYR shouted\n",
    "/proj/Makefile": "all:\n\treturn\n",
    "/other/src/alpha.c": "int alpha(void) {\n    return 0;\n}\nZephyr\n",
}
# Scopes as a caller names them: a directory, a file, two roots, and a root beneath another.
PARITY_ROOTS = (("/proj/src",), ("/proj/src/alpha.c",), ("/proj/src", "/proj/docs"), ("/proj/src", "/proj/src/deep"))
# Rare, common, anchored, alternated and case-insensitive patterns.
PARITY_CALLS: tuple[dict[str, Any], ...] = (
    {"pattern": "Zephyr"},
    {"pattern": "return"},
    {"pattern": "^int "},
    {"pattern": "alpha|omega"},
    {"pattern": "zephyr", "case_mode": "insensitive"},
)

# A small scope under a wide parent: twenty matching files beside one
# directory that holds one matching file and one that does not match.
WIDE_PARENT = {f"/big/n{i:02}.txt": "needle here\n" for i in range(20)} | {
    "/big/small/s.txt": "needle too\n",
    "/big/small/t.txt": "nothing\n",
}


async def _fresh(tmp_path, files: dict[str, str]) -> DatabaseStorage:
    storage = DatabaseStorage(url=_url(tmp_path))
    for path, content in files.items():
        assert (await storage.write(entries=[Entry(path=Path(path), content=content)], parents=True)).success is True
    return storage


# int64's maximum as a varint: two of these as deltas wrap the id space.
_VARINT_MAX = bytes([0xFF] * 8 + [0x7F])


def _paths(result: Rows[E]) -> list[str]:
    return [str(o.path) for o in result.rows]


def _spans(result: Rows[GrepHit]) -> tuple[Any, ...]:
    """What a grep answers line by line: each row's path with its lines' spans and text, and every error."""
    rows = [(str(o.path), [(m.start, m.end, m.number, m.content) for m in o.lines or ()]) for o in result.rows]
    return rows, [(e.kind, e.severity, e.data, e.message) for e in result.errors]


def _seen(result: Rows[GrepHit]) -> tuple[Any, ...]:
    """What a caller observes of a grep: paths, order and counts, and every error whole."""
    observed = [(str(o.path), o.count) for o in result.rows]
    return observed, [(e.kind, e.severity, e.data, e.message) for e in result.errors]


def _scan_statements(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """The statements grep's scan tier issues from here on, as the statement objects it built."""
    recorded: list[Any] = []
    real = grep_module.entries_for_scan

    async def recording(session: Any, *args: Any, **kwargs: Any) -> Any:
        return await real(cast("AsyncSession", RecordingSession(session, recorded)), *args, **kwargs)

    monkeypatch.setattr(grep_module, "entries_for_scan", recording)
    return recorded


def _packings(monkeypatch: pytest.MonkeyPatch) -> list[list[Clause]]:
    """The packed groups the scan tier makes from here on, one list a call."""
    made: list[list[Clause]] = []
    real = scope_module._packed

    def recording(clauses: Sequence[Clause], cap: int) -> list[Clause]:
        groups = real(clauses, cap)
        made.append(groups)
        return groups

    monkeypatch.setattr(scope_module, "_packed", recording)
    return made


class _NoClauses:
    """A view whose rights compile to no clause and hold no row: a caller who may read nothing."""

    need = "read"

    def row_predicate(self, *, include_directories: bool = False) -> None:
        return None

    def clauses(self) -> list[Clause]:
        return []

    def holds(self, mapping: Any, rung: str) -> bool:
        return False


def _assert_one_group_each(statements: Sequence[Any], groups: Sequence[Clause], budget: int) -> None:
    """Every scan-tier statement carries exactly one of *groups* and binds at most *budget* parameters."""
    assert statements
    for statement in statements:
        terms = list(visitors.iterate(statement))  # the rights stand in the page the signature's test wraps
        carried = [group for group in groups if any(term is group.predicate for term in terms)]
        assert len(carried) == 1, statement
        assert len(statement.compile(compile_kwargs={"render_postcompile": True}).params) <= budget


class _JudgedSet:
    """A native set wrapped to record each hop's thread, or to report every hop unfinished."""

    def __init__(self, inner: Any, spy: _SetSpy) -> None:
        self._inner = inner
        self._spy = spy

    def judge(self, rows: Sequence[tuple[str, str]], *, budget: float | None) -> tuple[list[int | None], bool]:
        self._spy.threads.append(threading.current_thread().name)
        verdicts, completed = self._inner.judge(rows, budget=budget)
        return verdicts, completed and not self._spy.unfinished


class _SetSpy:
    """Stands in for the pattern layer's ``glob_set``: counts builds, wraps each set."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, unfinished: bool = False) -> None:
        self._real = glob_module.glob_set
        self.builds = 0
        self.threads: list[str] = []
        self.unfinished = unfinished
        monkeypatch.setattr(glob_module, "glob_set", self)

    def __call__(self, programs: Any, groups: Any, *, budget: float | None, fold: bool = False) -> Any:
        self.builds += 1
        built = self._real(programs, groups, budget=budget, fold=fold)
        return None if built is None else _JudgedSet(built, self)


class TestRefusalGate:
    async def test_uncompilable_pattern_classifies_invalid(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "body"})
        result = await storage.grep(pattern="(")
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.invalid
        await storage.close()

    async def test_defective_glob_classifies_invalid(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "body"})
        channels: tuple[dict[str, Any], ...] = ({"globs": ("a**b",)}, {"globs_not": ("x/",)})
        for channel in channels:
            result = await storage.grep(pattern="body", **channel)
            assert result.success is False
            assert result.errors[0].kind == ErrorKind.invalid
        await storage.close()

    async def test_gramless_pattern_refuses_naming_the_scan_tier(self, tmp_path) -> None:
        # "ab" folds to two bytes — no trigram exists, so the index
        # cannot narrow it; the refusal names its own override.
        storage = await _fresh(tmp_path, {"/a.txt": "ab here"})
        result = await storage.grep(pattern="ab")
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.unindexable_pattern
        assert "allow_scan" in result.errors[0].message and "=True" not in result.errors[0].message
        await storage.close()

    async def test_allow_scan_runs_the_refused_pattern_on_the_scan_tier(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "ab here", "/b.txt": "nothing"})
        result = await storage.grep(pattern="ab", allow_scan=True)
        assert result.success is True
        assert _paths(result) == ["/a.txt"]
        await storage.close()

    async def test_invert_match_is_scan_shaped_without_allow_scan(self, tmp_path) -> None:
        # The refusal gate is pattern-shaped: invert wants the
        # non-matches, which no occurrence index narrows, so the scan
        # tier runs without the opt-out even for a gramless pattern.
        storage = await _fresh(tmp_path, {"/a.txt": "keep\nzz gone"})
        result = await storage.grep(pattern="zz", invert_match=True)
        assert result.success is True
        matches = result.rows[0].lines
        assert matches is not None
        assert [m.content for m in matches] == ["keep"]
        await storage.close()

    async def test_allow_scan_after_rebuild_still_scans_everything(self, tmp_path) -> None:
        # The opt-out runs the whole scope on the scan tier — encoded
        # entries included — so it can never lose an indexed row.
        storage = await _fresh(tmp_path, {"/a.txt": "ab here"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="ab", allow_scan=True)
        assert _paths(result) == ["/a.txt"]
        await storage.close()


class TestOverlayPartition:
    async def test_rebuilt_content_serves_from_the_index_side(self, tmp_path) -> None:
        # After rebuild the entry is encoded, which the scan side's
        # NOT-encoded partition excludes — the row can only have come
        # through the posting ladder.
        storage = await _fresh(tmp_path, {"/a.py": "needle body", "/b.py": "other body"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="needle")
        assert result.success is True
        assert _paths(result) == ["/a.py"]
        await storage.close()

    async def test_dirty_and_encoded_entries_union_without_double_serving(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/clean.txt": "needle one", "/dirty.txt": "needle two"})
        assert (await storage.rebuild()).success is True
        assert (await storage.write(entries=[Entry(path=Path("/dirty.txt"), content="needle three")])).success is True
        result = await storage.grep(pattern="needle")
        assert _paths(result) == ["/clean.txt", "/dirty.txt"]
        await storage.close()

    async def test_invert_match_scans_everything_after_rebuild(self, tmp_path) -> None:
        # invert is scan-shaped by construction: encoded rows must still
        # be scanned, so dropping invert from scan_all loses this row.
        storage = await _fresh(tmp_path, {"/with.txt": "needle here", "/without.txt": "clean body"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="needle", invert_match=True)
        assert result.success is True
        assert _paths(result) == ["/without.txt"]
        await storage.close()

    async def test_fixed_strings_serves_encoded_rows_after_rebuild(self, tmp_path) -> None:
        # The literal plan must nominate encoded rows too — the regex
        # metachar is literal text, and the index side owns the row now.
        storage = await _fresh(tmp_path, {"/dot.txt": "call a.b here", "/x.txt": "call axb here"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="a.b", fixed_strings=True)
        assert _paths(result) == ["/dot.txt"]
        await storage.close()

    async def test_word_regexp_serves_encoded_rows_after_rebuild(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/word.txt": "the needle word", "/sub.txt": "needles inside"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="needle", word_regexp=True)
        assert _paths(result) == ["/word.txt"]
        await storage.close()

    async def test_stale_postings_cannot_resurrect_overwritten_content(self, tmp_path) -> None:
        # The old grams still sit in the published epoch, but the write
        # reset the flags: the index side drops the entry at the encoded
        # gate and the scan side sees only the fresh body.
        storage = await _fresh(tmp_path, {"/a.txt": "old needle"})
        assert (await storage.rebuild()).success is True
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="fresh body")])).success is True
        gone = await storage.grep(pattern="needle")
        assert gone.success is True
        assert gone.rows == ()
        fresh = await storage.grep(pattern="fresh")
        assert _paths(fresh) == ["/a.txt"]
        await storage.close()

    async def test_alternation_plans_grams_per_branch(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "alpha body", "/b.txt": "beta body", "/c.txt": "gamma body"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="alpha|beta")
        assert _paths(result) == ["/a.txt", "/b.txt"]
        await storage.close()

    async def test_an_absent_gram_short_circuits_to_empty(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "steady body"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="zzzqqq")
        assert result.success is True
        assert result.rows == ()
        await storage.close()

    async def test_disjoint_literal_runs_intersect_to_empty(self, tmp_path) -> None:
        # Both grams are indexed but no chunk holds both: the ladder's
        # intersection empties mid-way and short-circuits.
        storage = await _fresh(tmp_path, {"/a.txt": "abc alone", "/b.txt": "xyz alone"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="abc.*xyz")
        assert result.success is True
        assert result.rows == ()
        await storage.close()

    async def test_readers_see_old_or_new_epoch_never_a_mix(self, tmp_path) -> None:
        # Mid-rebuild — next epoch's posting rows committed, publish not
        # yet run — grep answers exactly as before the build started.
        storage = await _fresh(tmp_path, {"/a.txt": "alphaone body"})
        assert (await storage.rebuild()).success is True
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="betatwo body")])).success is True
        posting = storage._host.tables.posting_list
        mid_window: list[tuple[list[str], list[str], int]] = []

        async def observe() -> None:
            fresh = await storage.grep(pattern="betatwo")
            stale = await storage.grep(pattern="alphaone")
            async with storage._host.engine.connect() as conn:
                staged = await conn.execute(select(func.count()).select_from(posting).where(posting.c.epoch == 2))
            mid_window.append((_paths(fresh), _paths(stale), staged.scalar_one()))

        with installed("rebuild:before-publish", observe):
            assert (await storage.rebuild()).success is True
        fresh_paths, stale_paths, staged_rows = mid_window[0]
        assert fresh_paths == ["/a.txt"]  # the old world: served by the scan overlay
        assert stale_paths == []
        assert staged_rows > 0  # the new epoch already sits in the table, unqueried
        published = await storage.grep(pattern="betatwo")
        assert _paths(published) == ["/a.txt"]
        await storage.close()

    @pytest.mark.parametrize(
        ("blob", "message"),
        [
            (b"", "empty posting blob"),
            (b"\x01\x81", "truncated varint"),
            (b"\x01" + b"\x80" * 10 + b"\x01", "over-wide varint"),
            (b"\x01\x81\x00", "non-canonical varint spelling"),
            (b"\x05\x01", "count header says 5, blob holds 1"),
            (b"\x02\x01\x00", "non-positive delta"),
            (b"\x02" + _VARINT_MAX + _VARINT_MAX, "doc ids not monotone"),
        ],
        ids=["empty", "truncated", "over-wide", "non-canonical", "count", "delta", "wrap"],
    )
    async def test_a_corrupt_posting_blob_classifies_internal(self, tmp_path, blob: bytes, message: str) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "needle body"})
        assert (await storage.rebuild()).success is True
        posting = storage._host.tables.posting_list
        async with writer_engine(storage._host.engine).begin() as conn:
            await conn.execute(update(posting).values(postings=blob))
        result = await storage.grep(pattern="needle")
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.internal
        assert message in result.errors[0].message
        await storage.close()


class TestStructuralGates:
    async def test_globs_admit_and_exclude_on_both_sides(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/src/a.py": "needle py", "/docs/b.txt": "needle txt"})
        for _ in range(2):
            kept = await storage.grep(pattern="needle", globs=("*.py",))
            assert _paths(kept) == ["/src/a.py"]
            dropped = await storage.grep(pattern="needle", globs_not=("*.py",))
            assert _paths(dropped) == ["/docs/b.txt"]
            anchored = await storage.grep(pattern="needle", globs=("/docs/**",))
            assert _paths(anchored) == ["/docs/b.txt"]
            assert (await storage.rebuild()).success is True
        await storage.close()

    async def test_ext_filters_read_the_path_derived_extension(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/a.py": "needle", "/b.txt": "needle"})
        for _ in range(2):
            kept = await storage.grep(pattern="needle", ext=("py",))
            assert _paths(kept) == ["/a.py"]
            dropped = await storage.grep(pattern="needle", ext_not=(".PY",))
            assert _paths(dropped) == ["/b.txt"]
            assert (await storage.rebuild()).success is True
        await storage.close()

    async def test_contradictory_glob_and_ext_is_clean_empty(self, tmp_path) -> None:
        # The derived ext of "*.py" contradicts ext=("txt",): every arm
        # is provably empty and the scan never touches a row.
        storage = await _fresh(tmp_path, {"/a.py": "needle"})
        result = await storage.grep(pattern="needle", globs=("*.py",), ext=("txt",))
        assert result.success is True
        assert result.rows == ()
        await storage.close()

    async def test_meta_rows_need_a_meta_literal_gate(self, tmp_path) -> None:
        # Both worlds: the scan side excludes meta at SQL, while the
        # index side (meta content is chunked too) excludes it at the
        # authoritative Python gate — a wildcard head never lifts it.
        storage = await _fresh(tmp_path, {"/real.txt": "needle", "/.vfs/state/s.txt": "needle"})
        for _ in range(2):
            assert _paths(await storage.grep(pattern="needle")) == ["/real.txt"]
            lifted = await storage.grep(pattern="needle", globs=("/.vfs/**",))
            assert _paths(lifted) == ["/.vfs/state/s.txt"]
            wildcard = await storage.grep(pattern="needle", globs=("/.v*/**",))
            assert wildcard.rows == ()
            assert (await storage.rebuild()).success is True
        await storage.close()

    async def test_the_structural_gate_judges_off_the_loop(self, tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Guards: one hop per candidate row, or the gates built again for the scan side."""
        storage = await _fresh(tmp_path, {"/indexed.txt": "needle one"})
        assert (await storage.rebuild()).success is True
        assert (await storage.write(entries=[Entry(path=Path("/overlay.txt"), content="needle two")])).success
        spy = _SetSpy(monkeypatch)
        result = await storage.grep(pattern="needle", globs=("*.txt",))
        assert _paths(result) == ["/indexed.txt", "/overlay.txt"]
        assert (len(spy.threads), spy.builds) == (2, 1)
        assert all(name.startswith("vfs-offload") for name in spy.threads), spy.threads
        await storage.close()

    async def test_an_unfinished_gate_judgement_truncates_once(self, tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Guards: an unfinished judgement recorded once per hop, or not at all."""
        storage = await _fresh(tmp_path, {"/indexed.txt": "needle one"})
        assert (await storage.rebuild()).success is True
        assert (await storage.write(entries=[Entry(path=Path("/overlay.txt"), content="needle two")])).success
        _SetSpy(monkeypatch, unfinished=True)
        result = await storage.grep(pattern="needle", globs=("*.txt",))
        walls = [error for error in result.errors if WALL_TIME_CAUSE in error.message]
        assert len(walls) == 1
        assert (walls[0].kind, walls[0].severity) == (ErrorKind.truncated, Severity.warning)
        await storage.close()


class TestGlobChannelScoping:
    async def test_a_composed_glob_confines_the_scan_to_its_subtree(self, tmp_path) -> None:
        # Scope arrives purely as pattern text: the router's composed
        # glob confines candidates exactly as the old root channel did.
        storage = await _fresh(tmp_path, {"/data/a.txt": "needle", "/other/b.txt": "needle"})
        result = await storage.grep(pattern="needle", globs=("/data/**",))
        assert _paths(result) == ["/data/a.txt"]
        await storage.close()


class TestScopeChannel:
    """Grep with the scope's roots beside its arms: every tier reads the roots."""

    async def test_a_meta_root_marks_its_pairs(self, tmp_path) -> None:
        """Guards: a pair under a meta root judged unmarked, so default
        enumeration's meta rule hides the very rows the root names; and the
        meta root itself, which holds the trash view's head, served on the
        scope instead of refused there; and a grep through the kernel that
        reaches the meta root, which no face addresses."""
        storage = await _fresh(tmp_path, {"/.vfs/state/s.txt": "needle", "/.vfs/state/s.md": "needle"})
        fs = AsyncVirtualFileSystem(storage=storage)
        for _ in range(2):
            whole = await storage.grep(pattern="needle", scope=ScopeChannel(roots=(Path("/.vfs/state"),), arms=("**",)))
            assert _paths(whole) == ["/.vfs/state/s.md", "/.vfs/state/s.txt"]
            leaf = await storage.grep(pattern="needle", scope=ScopeChannel(roots=(Path("/.vfs"),), arms=("*.txt",)))
            [error] = leaf.errors
            assert (error.kind, leaf.rows) == (ErrorKind.invalid, ())
            assert error.message.endswith(
                "scope root '/.vfs' holds the trash view's head; send its patterns on the entry-wide channel"
            )
            routed = await fs.grep("needle", paths=("/.vfs",), globs=("*.txt",))
            assert (routed.rows, [error.kind for error in routed.errors]) == ((), [ErrorKind.invalid])
            assert (await storage.rebuild()).success is True
        await fs.close()

    @pytest.mark.parametrize(
        ("arms", "composed", "pattern_arms"), [(20, 200, 200), (21, None, 0)], ids=["10-20", "10-21"]
    )
    async def test_the_prefilter_plan_switches_on_the_product(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch, arms: int, composed: int | None, pattern_arms: int
    ) -> None:
        """Guards: grep's scan side prefiltering with the root fan under the limit
        or with composed patterns past it, or choosing its plan apart from the
        one answer ``AdmittedScope.composed`` gives every verb."""
        # Never rebuilt, so the scan side serves the call and builds the prefilter.
        storage = await _fresh(tmp_path, {"/d00/x.e00": "needle", "/d00/x.zz": "needle", "/e/x.e00": "needle"})
        answers: list[int | None] = []
        real = AdmittedScope.composed

        def spied(self: AdmittedScope, *, trashed: bool) -> tuple[str, ...] | None:
            answer = real(self, trashed=trashed)
            answers.append(None if answer is None else len(answer))
            return answer

        built: list[Any] = []
        real_arm = scope_module.pattern_arm

        def counted(*args: Any, **kwargs: Any) -> Any:
            built.append(args)
            return real_arm(*args, **kwargs)

        monkeypatch.setattr(AdmittedScope, "composed", spied)
        monkeypatch.setattr(scope_module, "pattern_arm", counted)
        scope = ScopeChannel(
            roots=tuple(Path(f"/d{i:02}") for i in range(10)), arms=tuple(f"*.e{i:02}" for i in range(arms))
        )
        result = await storage.grep(pattern="needle", scope=scope)
        assert _paths(result) == ["/d00/x.e00"]
        assert (answers, len(built)) == ([composed], pattern_arms)
        await storage.close()

    @pytest.mark.parametrize("plan", ["composed", "fan"])
    async def test_scope_roots_join_the_allow_list(self, tmp_path, monkeypatch: pytest.MonkeyPatch, plan: str) -> None:
        """Guards: the scope's roots left out of the segment allow-list under
        either prefilter plan, so nomination counts every indexed row instead
        of the scoped ones."""
        if plan == "fan":
            monkeypatch.setattr(reads_module, "COMPOSED_PREFILTER_LIMIT", 0)
        files = {f"/d{i}/f{j}.txt": "needle" for i in range(6) for j in range(4)}
        storage = await _fresh(tmp_path, files)
        assert (await storage.rebuild()).success is True
        nominated: list[int] = []
        real = grep_module.allow_list_ids

        async def counted(*args: Any, **kwargs: Any) -> Any:
            allow = await real(*args, **kwargs)
            nominated.append(-1 if allow is None else len(allow))
            return allow

        monkeypatch.setattr(grep_module, "allow_list_ids", counted)
        scope = ScopeChannel(roots=(Path("/d1"), Path("/d3"), Path("/d4")), arms=("**",))
        result = await storage.grep(pattern="needle", scope=scope)
        assert _paths(result) == [f"/d{i}/f{j}.txt" for i in (1, 3, 4) for j in range(4)]
        assert nominated == [12]
        await storage.close()

    async def test_a_scope_with_no_arm_admits_nothing(self, tmp_path) -> None:
        """Guards: a scoped call left ungated because its channels hold no
        pattern, serving every nominated row, beneath the roots or not."""
        storage = await _fresh(tmp_path, {"/a/x.txt": "needle", "/b/y.txt": "needle"})
        for _ in range(2):
            result = await storage.grep(pattern="needle", scope=ScopeChannel(roots=(Path("/a"),), arms=()))
            assert result.success is True and _paths(result) == []
            assert (await storage.rebuild()).success is True
        await storage.close()

    async def test_mixing_the_trash_view_across_channels_refuses(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/live/a.txt": "needle", "/gone/b.txt": "needle"})
        assert (await storage.delete(path=Path("/gone/b.txt"))).success is True
        scope = ScopeChannel(roots=(Path("/.vfs/trash/gone"),), arms=("**",))
        result = await storage.grep(pattern="needle", globs=("/live/**",), scope=scope)
        [error] = result.errors
        assert error.kind is ErrorKind.invalid
        assert "cannot mix with live paths" in error.message
        trashed = await storage.grep(pattern="needle", scope=scope)
        assert _paths(trashed) == ["/.vfs/trash/gone/b.txt"]
        await storage.close()


class TestScopedNomination:
    """The allow-list joins nomination: budgets count scoped candidates."""

    async def test_scoped_recall_survives_a_saturated_budget(self, tmp_path, monkeypatch) -> None:
        # The pre-fix defect: the budget was spent on out-of-scope
        # candidates (lower doc ids) and the glob then discarded them —
        # silent recall loss. The allow-list intersects before the cut,
        # so every in-scope row survives and nothing truncates.
        monkeypatch.setattr(grep_module, "SCAN_TIER_BUDGET", 5)
        files = {f"/bulk/f{i:02}.txt": "needle body" for i in range(10)}
        files |= {f"/scoped/g{i}.txt": "needle body" for i in range(3)}
        storage = await _fresh(tmp_path, files)
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="needle", globs=("scoped/**",))
        assert _paths(result) == [f"/scoped/g{i}.txt" for i in range(3)]
        assert result.errors == []
        await storage.close()

    async def test_an_unbounded_glob_arm_falls_back_whole(self, tmp_path) -> None:
        # "*.txt" yields no segment term: pruning is void for the call
        # and the ext/name facts alone narrow the fetch — same results.
        storage = await _fresh(tmp_path, {"/a/one.txt": "needle", "/a/two.py": "needle"})
        for _ in range(2):
            result = await storage.grep(pattern="needle", globs=("*.txt",))
            assert _paths(result) == ["/a/one.txt"]
            assert (await storage.rebuild()).success is True
        await storage.close()

    async def test_a_dead_scope_short_circuits_the_index_side(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/src/a.txt": "needle"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="needle", globs=("nosuchdir/**",))
        assert result.success is True
        assert result.rows == ()
        await storage.close()

    async def test_name_and_ext_facts_keep_the_dotfile_rescue(self, tmp_path) -> None:
        # "/src/.py" has a NULL stored ext; the pushdown's dot-suffix
        # arm must admit it exactly as the authority does.
        storage = await _fresh(tmp_path, {"/src/.py": "needle", "/src/real.py": "needle", "/src/off.txt": "needle"})
        for _ in range(2):
            result = await storage.grep(pattern="needle", globs=("src/*.py",))
            assert _paths(result) == ["/src/.py", "/src/real.py"]
            assert (await storage.rebuild()).success is True
        await storage.close()

    async def test_basename_literal_scope_pins_the_name_column(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/src/Makefile": "needle", "/src/other.mk": "needle"})
        for _ in range(2):
            result = await storage.grep(pattern="needle", globs=("src/**/Makefile",))
            assert _paths(result) == ["/src/Makefile"]
            assert (await storage.rebuild()).success is True
        await storage.close()

    async def test_stem_prefix_scope_rides_a_sargable_like(self, tmp_path) -> None:
        # The literal head escapes its LIKE metacharacters: a stored
        # name with "_" in the prefix must not wildcard-match.
        storage = await _fresh(tmp_path, {"/t/test_a.py": "needle", "/t/testXa.py": "needle", "/t/b.py": "needle"})
        for _ in range(2):
            result = await storage.grep(pattern="needle", globs=("t/test_*.py",))
            assert _paths(result) == ["/t/test_a.py"]
            assert (await storage.rebuild()).success is True
        await storage.close()

    async def test_a_rename_is_visible_to_the_next_scoped_grep(self, tmp_path) -> None:
        # Segment postings are live truth while gram postings are
        # epoch-scoped: a rename lands in scope with no rebuild between.
        storage = await _fresh(tmp_path, {"/old/a.txt": "needle"})
        assert (await storage.rebuild()).success is True
        assert (await storage.move(operations=[ResolvedPair(src=Path("/old"), dest=Path("/new"))])).success is True
        found = await storage.grep(pattern="needle", globs=("new/**",))
        assert _paths(found) == ["/new/a.txt"]
        gone = await storage.grep(pattern="needle", globs=("old/**",))
        assert gone.rows == ()
        await storage.close()

    async def test_a_scoped_call_answers_the_same_with_the_allow_list_void(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: an allow-list that leaves out a row the scope admits, so a
        scoped grep answers fewer rows, lines or matches than the same call
        with no list. The corpus sits far under the candidate budget."""
        storage = await _fresh(tmp_path, PARITY_FILES)
        assert (await storage.rebuild()).success is True
        fs = AsyncVirtualFileSystem(storage=storage)
        spy = AllowListSpy(grep_module, monkeypatch)
        answered = 0
        for roots in PARITY_ROOTS:
            for call in PARITY_CALLS:
                spy.void, spy.sizes = False, []
                built = await fs.grep(paths=roots, **call)
                assert spy.sizes and None not in spy.sizes, (roots, call)  # the pin is non-vacuous
                spy.void = True
                void = await fs.grep(paths=roots, **call)
                assert _spans(built) == _spans(void), (roots, call)
                answered += len(built.rows)
        assert answered >= 20
        await fs.close()

    async def test_a_scoped_grep_builds_a_list_of_its_scope_and_its_root(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a root's own path bounded by its parent's segments, so a
        small scope's allow-list holds every entry beneath the parent."""
        storage = await _fresh(tmp_path, WIDE_PARENT)
        assert (await storage.rebuild()).success is True
        fs = AsyncVirtualFileSystem(storage=storage)
        spy = AllowListSpy(grep_module, monkeypatch)
        result = await fs.grep("needle", paths=("/big/small",))
        assert _paths(result) == ["/big/small/s.txt"]
        assert spy.sizes == [3]  # the root and its two files, none of the parent's other children
        await fs.close()

    async def test_a_small_scope_under_a_wide_parent_is_not_cut_at_the_candidate_budget(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a scope cut by a budget its own size never reaches,
        because its list holds its parent's entries."""
        monkeypatch.setattr(grep_module, "SCAN_TIER_BUDGET", 5)
        storage = await _fresh(tmp_path, WIDE_PARENT)
        assert (await storage.rebuild()).success is True
        fs = AsyncVirtualFileSystem(storage=storage)
        result = await fs.grep("needle", paths=("/big/small",))
        assert _paths(result) == ["/big/small/s.txt"]
        assert result.errors == []
        await fs.close()


class TestOutputModes:
    async def test_context_windows_clamp_to_the_file(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "one\ntwo\nneedle\nfour\nfive"})
        result = await storage.grep(pattern="needle", before_context=2, after_context=1)
        matches = result.rows[0].lines
        assert matches is not None
        [match] = matches
        assert (match.start, match.number, match.end) == (1, 3, 4)
        assert match.content == "one\ntwo\nneedle\nfour"
        await storage.close()

    async def test_word_regexp_wraps_the_compiled_pattern(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/whole.txt": "cat scratched", "/sub.txt": "concatenate"})
        result = await storage.grep(pattern="cat", word_regexp=True)
        assert _paths(result) == ["/whole.txt"]
        await storage.close()

    async def test_max_count_caps_lines_mode_matches(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "needle\nplain\nneedle\nneedle"})
        result = await storage.grep(pattern="needle", max_count=2)
        matches = result.rows[0].lines
        assert matches is not None
        assert [m.number for m in matches] == [1, 3]
        await storage.close()

    async def test_files_mode_carries_neither_content_nor_lines(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "needle"})
        result = await storage.grep(pattern="needle", output_mode="files", columns=frozenset({"content"}))
        row = result.rows[0]
        assert row.content is None
        assert row.lines is None
        await storage.close()

    async def test_count_mode_reports_the_capped_hit_count_on_count(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "needle\nneedle\nneedle"})
        full = await storage.grep(pattern="needle", output_mode="count")
        assert (full.rows[0].count, type(full.rows[0].count)) == (3, int)
        capped = await storage.grep(pattern="needle", output_mode="count", max_count=2)
        assert (capped.rows[0].count, type(capped.rows[0].count)) == (2, int)
        await storage.close()

    async def test_requested_content_column_rides_lines_mode_rows(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "needle body"})
        plain = await storage.grep(pattern="needle")
        assert plain.rows[0].content is None
        projected = await storage.grep(pattern="needle", columns=frozenset({"content"}))
        assert projected.rows[0].content == "needle body"
        await storage.close()

    async def test_a_narrow_projection_masks_exactly_the_requested_columns(self, tmp_path) -> None:
        # Exact equality, not subset: the name/ext/size ride serves the
        # row gates and pricing and must never leak into the wire mask.
        storage = await _fresh(tmp_path, {"/a.txt": "needle body"})
        expected = {"path", "kind", "version", "vid", "content", "lines"}
        scanned = await storage.grep(pattern="needle", columns=frozenset({"content"}))
        assert (await storage.rebuild()).success is True
        indexed = await storage.grep(pattern="needle", columns=frozenset({"content"}))
        for row in (scanned.rows[0], indexed.rows[0]):
            assert row.populated == expected
            # The value too, not just the mask: a projection widened past
            # the mask leaks the ride as a valued field the mask denies.
            assert row.size_bytes is None
        await storage.close()


class TestBudgets:
    async def test_candidate_budget_truncates_with_a_warning(self, tmp_path, monkeypatch) -> None:
        monkeypatch.setattr(grep_module, "SCAN_TIER_BUDGET", 1)
        storage = await _fresh(tmp_path, {"/a.txt": "needle", "/b.txt": "needle"})
        result = await storage.grep(pattern="needle", allow_scan=True, globs=("*.txt",))
        assert result.success is True
        assert len(result.rows) == 1
        [warning] = result.errors
        assert warning.kind == ErrorKind.truncated
        assert warning.severity is Severity.warning
        assert "narrow the pattern" in warning.message
        await storage.close()

    async def test_candidate_budget_also_caps_the_index_side(self, tmp_path, monkeypatch) -> None:
        monkeypatch.setattr(grep_module, "SCAN_TIER_BUDGET", 1)
        storage = await _fresh(tmp_path, {"/a.txt": "needle one", "/b.txt": "needle two"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="needle")
        assert result.success is True
        assert len(result.rows) == 1
        assert any(e.kind == ErrorKind.truncated for e in result.errors)
        await storage.close()

    async def test_wall_time_budget_truncates_between_stages(self, tmp_path) -> None:
        # The budget is a constructor knob (default WALL_TIME_BUDGET); a
        # vanishing one expires before the first stage and truncates all.
        storage = DatabaseStorage(url=_url(tmp_path), grep_wall_seconds=1e-9)
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="needle")], parents=True)).success
        result = await storage.grep(pattern="needle")
        assert result.success is True
        assert result.rows == ()
        assert {e.kind for e in result.errors} == {ErrorKind.truncated}
        await storage.close()

    def test_a_non_positive_wall_budget_refuses_at_construction(self, tmp_path) -> None:
        with pytest.raises(ValueError, match="grep_wall_seconds"):
            DatabaseStorage(url=_url(tmp_path), grep_wall_seconds=0)

    async def test_posting_byte_budget_narrows_the_gram_choice_soundly(self, tmp_path, monkeypatch) -> None:
        # A budget too small for a second blob still intersects the
        # rarest gram alone — a superset the verifier then narrows.
        monkeypatch.setattr(grep_module, "POSTING_BYTE_BUDGET", 1)
        storage = await _fresh(tmp_path, {"/a.txt": "needle body", "/b.txt": "other body"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="needle")
        assert _paths(result) == ["/a.txt"]
        assert result.errors == []
        await storage.close()

    async def test_every_or_branch_gets_its_exempt_rarest_blob(self, tmp_path, monkeypatch) -> None:
        # The first-gram exemption is per branch: an exhausted byte
        # budget must not silently drop a later branch's only blob.
        monkeypatch.setattr(grep_module, "POSTING_BYTE_BUDGET", 1)
        storage = await _fresh(tmp_path, {"/a.txt": "alpha_first body", "/b.txt": "omega_second body"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="alpha_first|omega_second")
        assert _paths(result) == ["/a.txt", "/b.txt"]
        assert result.errors == []
        await storage.close()

    async def test_an_expired_deadline_stops_the_branch_union(self, tmp_path) -> None:
        # The deadline is consulted between OR branches: an expired
        # union fetches nothing more and the call truncates loudly.
        storage = DatabaseStorage(url=_url(tmp_path), grep_wall_seconds=1e-9)
        entries = [
            Entry(path=Path("/a.txt"), content="alpha_first"),
            Entry(path=Path("/b.txt"), content="omega_second"),
        ]
        assert (await storage.write(entries=entries, parents=True)).success is True
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="alpha_first|omega_second")
        assert result.success is True
        assert result.rows == ()
        assert {e.kind for e in result.errors} == {ErrorKind.truncated}
        await storage.close()

    async def test_a_saturated_index_side_names_the_skipped_overlay(self, tmp_path, monkeypatch) -> None:
        # Index candidates alone fill the budget: the scan overlay is
        # never consulted, so the fresh dirty file is honestly absent
        # and the truncation record names the skipped overlay and says
        # the index side took the whole pool.
        monkeypatch.setattr(grep_module, "SCAN_TIER_BUDGET", 2)
        storage = await _fresh(tmp_path, {"/a.txt": "needle one", "/b.txt": "needle two", "/c.txt": "needle three"})
        assert (await storage.rebuild()).success is True
        assert (await storage.write(entries=[Entry(path=Path("/fresh.txt"), content="needle four")])).success is True
        result = await storage.grep(pattern="needle")
        assert result.success is True
        assert "/fresh.txt" not in _paths(result)
        [warning] = [e for e in result.errors if e.kind == ErrorKind.truncated]
        assert "overlay not consulted" in warning.message
        assert warning.data == {"scanned": 0, "index": 2, "budget": 2}
        await storage.close()

    async def test_the_candidate_budget_record_says_what_each_tier_took(self, tmp_path, monkeypatch) -> None:
        """Guards: a count record with no data, or one counting the rows kept instead of the rows nominated."""
        # No index: the scan tier gets the whole pool, nominates two of
        # three dirty matches, and the record says so against the budget.
        monkeypatch.setattr(grep_module, "SCAN_TIER_BUDGET", 2)
        storage = await _fresh(tmp_path, {"/a.txt": "needle one", "/b.txt": "needle two", "/c.txt": "needle three"})
        result = await storage.grep(pattern="needle")
        assert result.success is True
        assert _paths(result) == ["/a.txt", "/b.txt"]
        [warning] = [e for e in result.errors if e.kind == ErrorKind.truncated]
        assert warning.severity is Severity.warning
        assert "candidate budget" in warning.message and "overlay not consulted" not in warning.message
        assert warning.data == {"scanned": 2, "index": 0, "budget": 2}
        await storage.close()

    async def test_the_wall_record_carries_no_data(self, tmp_path) -> None:
        """Guards: the count record's data riding every truncation reason, the wall's included."""
        storage = DatabaseStorage(url=_url(tmp_path), grep_wall_seconds=1e-9)
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="needle")], parents=True)).success
        result = await storage.grep(pattern="needle")
        [wall] = [e for e in result.errors if WALL_TIME_CAUSE in e.message]
        assert wall.data is None
        await storage.close()

    async def test_an_unbounded_wall_is_no_deadline(self, tmp_path) -> None:
        """Guards: a budget turned into an instant unchecked, so a wall too large for one panics the kernel."""
        storage = DatabaseStorage(url=_url(tmp_path), grep_wall_seconds=math.inf, glob_wall_seconds=math.inf)
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="needle")], parents=True)).success
        grepped = await storage.grep(pattern="needle")
        assert (grepped.errors, _paths(grepped)) == ([], ["/a.txt"])
        globbed = await storage.glob(patterns=("*.txt",))
        assert (globbed.errors, _paths(globbed)) == ([], ["/a.txt"])
        await storage.close()

    async def test_the_candidate_budget_record_is_emitted_at_most_once(self, tmp_path, monkeypatch) -> None:
        # Both tiers trip the same budget in one call — the index cut
        # (b.py rides the cut, then falls to the ext gate, leaving scan
        # room) and the scan overflow — yet the seam emits one record.
        monkeypatch.setattr(grep_module, "SCAN_TIER_BUDGET", 2)
        storage = await _fresh(tmp_path, {"/a.txt": "needle one", "/b.py": "needle two", "/c.txt": "needle three"})
        assert (await storage.rebuild()).success is True
        fresh = [Entry(path=Path("/d.txt"), content="needle four"), Entry(path=Path("/e.txt"), content="needle five")]
        assert (await storage.write(entries=fresh)).success is True
        result = await storage.grep(pattern="needle", ext=("txt",))
        assert result.success is True
        assert _paths(result) == ["/a.txt", "/d.txt"]
        [warning] = [e for e in result.errors if e.kind == ErrorKind.truncated]
        assert "candidate budget" in warning.message
        await storage.close()

    async def test_content_is_fetched_in_byte_budgeted_batches(self, tmp_path, monkeypatch) -> None:
        # Three ~30-byte bodies under a 64-byte budget: the fetch must
        # split, and no batch may exceed the budget (singletons exempt).
        monkeypatch.setattr(grep_module, "CONTENT_BYTE_BUDGET", 64)
        batches: list[list[str]] = []
        real = grep_module.content_for_entries

        async def recording(session, tables, profile, membership_budget, entry_ids):
            batches.append(list(entry_ids))
            return await real(session, tables, profile, membership_budget, entry_ids)

        monkeypatch.setattr(grep_module, "content_for_entries", recording)
        files = {f"/f{i}.txt": f"needle padding padding {i:04d}" for i in range(3)}
        storage = await _fresh(tmp_path, files)
        result = await storage.grep(pattern="needle")
        assert len(result.rows) == 3
        assert len(batches) > 1
        assert all(len(batch) < 3 for batch in batches)
        await storage.close()

    async def test_an_expired_deadline_fetches_no_content_at_all(self, tmp_path, monkeypatch) -> None:
        # The deadline is consulted before each fetch batch: an expired
        # call must stop cold, never materialize one more body.
        fetches: list[object] = []
        real = grep_module.content_for_entries

        async def counting(session, tables, profile, membership_budget, entry_ids):
            fetches.append(entry_ids)
            return await real(session, tables, profile, membership_budget, entry_ids)

        monkeypatch.setattr(grep_module, "content_for_entries", counting)
        storage = DatabaseStorage(url=_url(tmp_path), grep_wall_seconds=1e-9)
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="needle")], parents=True)).success
        result = await storage.grep(pattern="needle")
        assert result.rows == ()
        assert fetches == []
        await storage.close()

    async def test_count_mode_verdicts_carry_no_body(self, tmp_path) -> None:
        # files/count retain only the verdict: even an explicit content
        # projection must not ship bodies the mode cannot report.
        storage = await _fresh(tmp_path, {"/a.txt": "needle\nneedle"})
        result = await storage.grep(pattern="needle", output_mode="count", columns=frozenset({"content"}))
        assert result.rows[0].count == 2
        assert result.rows[0].content is None
        await storage.close()


class TestLiveSet:
    async def test_a_refreshed_body_is_found_from_the_index_tier(self, tmp_path, monkeypatch) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "needle body", "/b.txt": "other body"})
        assert (await storage.rebuild()).success is True
        assert (await storage.write(entries=[Entry(path=Path("/c.txt"), content="zebrafish stripes")])).success
        assert (await storage.write(entries=[Entry(path=Path("/d.txt"), content="needle again")])).success
        assert (await storage.refresh()).success is True
        assert (await storage.write(entries=[Entry(path=Path("/e.txt"), content="needle third")])).success
        assert (await storage.refresh()).success is True
        entry = storage._host.tables.entry
        async with storage._host.engine.connect() as conn:
            assert all((await conn.execute(select(entry.c.encoded).where(entry.c.kind == "file"))).scalars())
        scanned = _scan_statements(monkeypatch)
        real = grep_module.extension
        groups: list[int] = []

        class Counting:
            def __getattr__(self, name: str) -> Any:
                return getattr(real(), name)

            def candidate_ids(self, fed: Any, allow: Any, cap: int) -> Any:
                groups.append(len(fed))
                return real().candidate_ids(fed, allow, cap)

        monkeypatch.setattr(grep_module, "extension", Counting)
        result = await storage.grep(pattern="zebrafish")
        assert _paths(result) == ["/c.txt"] and scanned == []
        assert groups == [1]  # one AND-group, held by one live segment of the three
        groups.clear()
        result = await storage.grep(pattern="needle")
        assert _paths(result) == ["/a.txt", "/d.txt", "/e.txt"] and scanned == []
        assert groups == [3]  # the base and both deltas each hold the group's grams
        await storage.close()

    async def test_a_moved_generation_redrives_grep_once(self, tmp_path, monkeypatch) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "needle body"})
        monkeypatch.setattr(storage._host, "_retry_base_delay", 0.0)
        assert (await storage.rebuild()).success is True
        assert (await storage.write(entries=[Entry(path=Path("/fresh.txt"), content="needle late")])).success is True
        real, pointers = grep_module.current_generation, []
        index_state = storage._host.tables.index_state

        async def one_ahead(session, tables):
            pointers.append((await session.execute(select(index_state.c.current_gram_epoch))).scalar_one())
            generation = await real(session, tables)
            return generation + 1 if len(pointers) == 1 else generation

        monkeypatch.setattr(grep_module, "current_generation", one_ahead)
        attempts: list[int] = []

        async def counted() -> None:
            attempts.append(len(attempts))

        with installed("grep:after-pointer-read", counted):
            result = await storage.grep(pattern="needle")
        assert _paths(result) == ["/a.txt", "/fresh.txt"]
        assert (len(attempts), pointers) == (2, [1, 1])
        await storage.close()


class TestEpochLadder:
    async def test_a_moved_pointer_redrives_the_call_once(self, tmp_path, monkeypatch) -> None:
        # The post-scan re-read sees the pointer move on attempt one; the
        # redrive re-reads everything from current state and serves correctly.
        storage = await _fresh(tmp_path, {"/a.txt": "needle body"})
        monkeypatch.setattr(storage._host, "_retry_base_delay", 0.0)  # the classification is pinned, not the backoff
        assert (await storage.rebuild()).success is True
        assert (await storage.write(entries=[Entry(path=Path("/fresh.txt"), content="needle late")])).success is True
        real = grep_module.current_generation
        calls = {"n": 0}

        async def moved_once(session, tables):
            calls["n"] += 1
            current = await real(session, tables)
            if calls["n"] == 1:  # the first attempt's post-scan re-read
                return current + 1
            return current

        monkeypatch.setattr(grep_module, "current_generation", moved_once)
        result = await storage.grep(pattern="needle")
        assert result.success is True
        assert _paths(result) == ["/a.txt", "/fresh.txt"]
        # Generation reads ride the combined overlay statement, so
        # current_generation serves only the busy-store post-scan re-read.
        assert calls["n"] == 2  # one re-read per attempt: exactly one redrive
        await storage.close()

    async def test_a_pointer_that_never_settles_classifies_conflict(self, tmp_path, monkeypatch) -> None:
        # Bounded retries, then loud: the exhausted redrive leaves as a
        # retryable conflict, never a silent empty success.
        storage = await _fresh(tmp_path, {"/a.txt": "needle body"})
        assert (await storage.rebuild()).success is True
        assert (await storage.write(entries=[Entry(path=Path("/fresh.txt"), content="needle late")])).success is True
        real = grep_module.current_generation
        calls = {"n": 0}

        async def always_moving(session, tables):
            calls["n"] += 1
            return (await real(session, tables)) + calls["n"]

        monkeypatch.setattr(grep_module, "current_generation", always_moving)
        result = await storage.grep(pattern="needle")
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.conflict
        assert result.errors[0].retryable is True
        await storage.close()

    async def test_scan_only_calls_never_touch_the_pointer(self, tmp_path, monkeypatch) -> None:
        # scan_all reads no epoch-dependent partition: neither the
        # initial pointer read nor the re-read should ever run.
        storage = await _fresh(tmp_path, {"/a.txt": "needle body"})
        calls = {"n": 0}
        real = grep_module.current_generation

        async def counting(session, tables):
            calls["n"] += 1
            return await real(session, tables)

        monkeypatch.setattr(grep_module, "current_generation", counting)
        result = await storage.grep(pattern="needle", invert_match=True)
        assert result.success is True
        assert result.rows == ()
        assert calls["n"] == 0
        await storage.close()


class TestSnapshotState:
    async def test_grep_before_any_rebuild_serves_from_the_scan_side(self, tmp_path) -> None:
        # No published epoch: the index side is empty by construction
        # and the NOT-encoded partition owns the whole store.
        storage = await _fresh(tmp_path, {"/a.txt": "needle"})
        index_state = storage._host.tables.index_state
        async with storage._host.engine.connect() as conn:
            assert (await conn.execute(select(index_state.c.current_gram_epoch))).scalar_one() is None
        result = await storage.grep(pattern="needle")
        assert _paths(result) == ["/a.txt"]
        await storage.close()

    async def test_smart_case_judges_the_raw_pattern(self, tmp_path) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "Hello World"})
        insensitive = await storage.grep(pattern="hello", case_mode="smart")
        assert _paths(insensitive) == ["/a.txt"]
        sensitive = await storage.grep(pattern="Hello", case_mode="smart")
        assert _paths(sensitive) == ["/a.txt"]
        miss = await storage.grep(pattern="HELLO", case_mode="smart")
        assert miss.rows == ()
        await storage.close()

    async def test_folded_planning_survives_case_sensitive_verification(self, tmp_path) -> None:
        # The index stream is folded; the verifier is not. A sensitive
        # search for the exact case must come back through the ladder.
        storage = await _fresh(tmp_path, {"/a.txt": "Needle body", "/b.txt": "needle body"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="Needle")
        assert _paths(result) == ["/a.txt"]
        await storage.close()


class TestScanMergeBounds:
    async def test_an_expired_deadline_stops_the_arm_chunk_loop(self, tmp_path) -> None:
        # The loop consults the deadline before each chunk: an expired
        # scan issues no statements and nominates nothing.
        storage = await _fresh(tmp_path, {"/a.txt": "needle one", "/b.txt": "needle two"})
        host = storage._host
        gates = [compile_filter("*.txt")]
        async with host.session_factory() as session:
            nominated, overflow = await grep_module.entries_for_scan(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                gates,
                frozenset(),
                everything=True,
                fetched=frozenset({"path"}),
                limit=10,
                deadline=Deadline(at=-1.0),
            )
        assert nominated == []
        assert overflow is False
        await storage.close()

    async def test_a_view_that_compiles_to_no_clause_issues_no_scan_statement(self, tmp_path) -> None:
        """Guards: a view whose rights compile to no clause read as no view at all, so the scan tier runs the whole
        caller's statement and serves rows the caller holds nothing on."""
        storage = await _fresh(tmp_path, {"/a.txt": "needle one", "/b.txt": "needle two"})
        host = storage._host
        for gates in ([], [compile_filter("*.txt")]):
            recorded: list[Any] = []
            async with host.session_factory() as session:
                nominated, overflow = await scope_module.entries_for_scan(
                    cast("AsyncSession", RecordingSession(session, recorded)),
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    gates,
                    frozenset(),
                    everything=True,
                    fetched=frozenset({"path"}),
                    limit=10,
                    deadline=Deadline.after(60),
                    view=cast("Visibility", _NoClauses()),
                )
            assert (recorded, nominated, overflow) == ([], [], False), gates
        await storage.close()

    async def test_the_merge_prunes_to_the_lowest_paths_across_chunks(self, tmp_path, monkeypatch) -> None:
        # Two arm chunks each return limit+1 rows: the merge must hold
        # only the lowest limit+1 paths, and truncate with overflow.
        monkeypatch.setattr(scope_module, "arm_budget", lambda profile, parameter_budget, arm_binds: 1)
        files = dict.fromkeys(("/a1.txt", "/a2.txt", "/b1.log", "/b2.log"), "needle body")
        storage = await _fresh(tmp_path, files)
        host = storage._host
        gates = [compile_filter("*.txt"), compile_filter("*.log")]
        async with host.session_factory() as session:
            nominated, overflow = await scope_module.entries_for_scan(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                gates,
                frozenset(),
                everything=True,
                fetched=frozenset({"path"}),
                limit=1,
                deadline=Deadline.after(60),
            )
        assert [m["path"] for m in nominated] == ["/a1.txt"]
        assert overflow is True
        await storage.close()


class TestOverlayGate:
    """The overlay-EXISTS rides the pointer read; only the authoritative
    post-fetch verdict — never the advisory preamble — skips the scan."""

    @pytest.fixture
    def scan_spy(self, monkeypatch: pytest.MonkeyPatch) -> list[bool]:
        calls: list[bool] = []
        original = grep_module.entries_for_scan

        async def spying(*args: Any, **kwargs: Any) -> Any:
            calls.append(kwargs["everything"])
            return await original(*args, **kwargs)

        monkeypatch.setattr(grep_module, "entries_for_scan", spying)
        return calls

    async def test_empty_overlay_skips_the_scan_statement(self, tmp_path: Any, scan_spy: list[bool]) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "needle body", "/b.txt": "other body"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="needle")
        assert _paths(result) == ["/a.txt"]
        assert scan_spy == []
        await storage.close()

    async def test_unencoded_rows_run_the_scan(self, tmp_path: Any, scan_spy: list[bool]) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "needle body"})
        assert (await storage.rebuild()).success is True
        assert (await storage.write(entries=[Entry(path=Path("/fresh.txt"), content="needle late")])).success is True
        result = await storage.grep(pattern="needle")
        assert _paths(result) == ["/a.txt", "/fresh.txt"]
        assert scan_spy == [False]
        await storage.close()

    async def test_trashed_rows_keep_the_gate_honest(self, tmp_path: Any, scan_spy: list[bool]) -> None:
        storage = await _fresh(tmp_path, {"/keep.txt": "needle keep", "/gone.txt": "needle gone"})
        assert (await storage.rebuild()).success is True
        assert (await storage.delete(path=Path("/gone.txt"))).success is True
        result = await storage.grep(pattern="needle")
        assert _paths(result) == ["/keep.txt"]
        assert scan_spy == [False]
        await storage.close()

    async def test_scan_callers_ignore_the_gate(self, tmp_path: Any, scan_spy: list[bool]) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "ab here"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="ab", allow_scan=True)
        assert _paths(result) == ["/a.txt"]
        assert scan_spy == [True]
        await storage.close()

    async def test_never_indexed_store_scans(self, tmp_path: Any, scan_spy: list[bool]) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "needle body"})
        result = await storage.grep(pattern="needle")
        assert _paths(result) == ["/a.txt"]
        assert scan_spy == [False]
        await storage.close()

    async def test_a_missing_index_state_row_reads_as_unpublished_and_pending(self, tmp_path: Any) -> None:
        # A malformed store degrades to the scan side, never a crash.
        storage = await _fresh(tmp_path, {"/a.txt": "needle body"})
        host = storage._host
        async with host.session_factory() as session:
            await begin_as_writer(session)
            await session.execute(host.tables.index_state.delete())
            missing = indexing_module.IndexSnapshot(None, 0, False)
            assert await grep_module.pointer_with_overlay(session, host.tables) == missing
        await storage.close()

    async def test_a_rival_demotion_between_verdict_and_fetch_serves_the_row(self, tmp_path: Any) -> None:
        # A rival content write demotes an indexed row mid-call: either
        # the fetch serves its snapshot or the late verdict forces the scan.
        storage = await _fresh(tmp_path, {"/a.txt": "needle body", "/b.txt": "other body"})
        assert (await storage.rebuild()).success is True

        async def rival() -> None:
            entries = [Entry(path=Path("/a.txt"), content="needle changed")]
            assert (await storage.write(entries=entries)).success is True

        with installed("grep:after-pointer-read", rival):
            result = await storage.grep(pattern="needle")
        assert result.success is True, result.errors
        assert _paths(result) == ["/a.txt"]
        await storage.close()

    async def test_a_false_empty_verdict_is_rescued_at_the_recheck(
        self, tmp_path: Any, scan_spy: list[bool], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The unpinned-engine race shape: overlay rows the preamble missed
        # are seen by the authoritative read, and the mid-call scan serves them.
        storage = await _fresh(tmp_path, {"/a.txt": "needle body"})
        assert (await storage.rebuild()).success is True
        assert (await storage.write(entries=[Entry(path=Path("/fresh.txt"), content="needle late")])).success is True
        real = grep_module.pointer_with_overlay
        calls = {"n": 0}

        async def blind_preamble(session, tables):
            calls["n"] += 1
            snapshot = await real(session, tables)
            if calls["n"] == 1:  # the advisory read, blind to the overlay
                return snapshot._replace(overlay_empty=True)
            return snapshot

        real_epoch = grep_module.current_generation
        epoch_calls = {"n": 0}

        async def counting_epoch(session, tables):
            epoch_calls["n"] += 1
            return await real_epoch(session, tables)

        monkeypatch.setattr(grep_module, "pointer_with_overlay", blind_preamble)
        monkeypatch.setattr(grep_module, "current_generation", counting_epoch)
        result = await storage.grep(pattern="needle")
        assert result.success is True, result.errors
        assert _paths(result) == ["/a.txt", "/fresh.txt"]
        assert calls["n"] == 2  # advisory, then authoritative
        # The rescued arm's third pointer read: a rescued verdict is
        # never skip-verified, so the post-scan epoch recheck must fire.
        assert epoch_calls["n"] == 1
        assert scan_spy == [False]  # the raced call runs the scan mid-call
        await storage.close()

    async def test_a_pointer_moved_at_the_authoritative_read_redrives(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Movement between the two combined reads is a mixed-epoch call:
        # redrive once, then serve whole from current state.
        storage = await _fresh(tmp_path, {"/a.txt": "needle body"})
        assert (await storage.rebuild()).success is True
        real = grep_module.pointer_with_overlay
        calls = {"n": 0}

        async def moved_at_recheck(session, tables):
            calls["n"] += 1
            snapshot = await real(session, tables)
            if calls["n"] == 2:  # the first attempt's authoritative read
                return snapshot._replace(generation=snapshot.generation + 1)
            return snapshot

        monkeypatch.setattr(grep_module, "pointer_with_overlay", moved_at_recheck)
        result = await storage.grep(pattern="needle")
        assert result.success is True, result.errors
        assert _paths(result) == ["/a.txt"]
        assert calls["n"] == 4  # two combined reads per attempt: one redrive
        await storage.close()

    async def test_the_skip_path_statement_count_is_unchanged(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Two combined reads replace one combined read plus one pointer
        # recheck: the quiet-store skip path never touches current_generation.
        storage = await _fresh(tmp_path, {"/a.txt": "needle body"})
        assert (await storage.rebuild()).success is True
        counts = {"combined": 0, "pointer": 0}
        real_combined = grep_module.pointer_with_overlay
        real_pointer = grep_module.current_generation

        async def counting_combined(session, tables):
            counts["combined"] += 1
            return await real_combined(session, tables)

        async def counting_pointer(session, tables):
            counts["pointer"] += 1
            return await real_pointer(session, tables)

        monkeypatch.setattr(grep_module, "pointer_with_overlay", counting_combined)
        monkeypatch.setattr(grep_module, "current_generation", counting_pointer)
        result = await storage.grep(pattern="needle")
        assert _paths(result) == ["/a.txt"]
        assert counts == {"combined": 2, "pointer": 0}
        await storage.close()

    async def test_the_scan_path_statement_count_is_unchanged(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # A non-empty advisory verdict routes to the scan with no second
        # combined read; the post-scan recheck stays the pointer read.
        storage = await _fresh(tmp_path, {"/a.txt": "needle body"})
        assert (await storage.rebuild()).success is True
        assert (await storage.write(entries=[Entry(path=Path("/fresh.txt"), content="needle late")])).success is True
        counts = {"combined": 0, "pointer": 0}
        real_combined = grep_module.pointer_with_overlay
        real_pointer = grep_module.current_generation

        async def counting_combined(session, tables):
            counts["combined"] += 1
            return await real_combined(session, tables)

        async def counting_pointer(session, tables):
            counts["pointer"] += 1
            return await real_pointer(session, tables)

        monkeypatch.setattr(grep_module, "pointer_with_overlay", counting_combined)
        monkeypatch.setattr(grep_module, "current_generation", counting_pointer)
        scanned = _scan_statements(monkeypatch)
        result = await storage.grep(pattern="needle")
        assert _paths(result) == ["/a.txt", "/fresh.txt"]
        assert counts == {"combined": 1, "pointer": 1}
        # A whole caller's scan tier is one statement: no rights term fans it.
        assert len(scanned) == 1
        await storage.close()

    @pytest.mark.parametrize("mode", list(GREP_MODES))
    async def test_two_stores_that_differ_only_in_hidden_dirty_rows_grep_alike(
        self, monkeypatch: pytest.MonkeyPatch, mode: str
    ) -> None:
        """Guards: the scan tier cut before the caller's view in any of its three modes, so dirty rows it cannot
        read take the cut's places and move its record; the mutant is the packed group left out of the statement."""
        monkeypatch.setattr(grep_module, "SCAN_TIER_BUDGET", 2)
        alone, beside = await partial_store(0), await partial_store(5)
        try:
            answers = [await store.grep(**GREP_MODES[mode], authority=BOB) for store in (alone, beside)]
        finally:
            await alone.close()
            await beside.close()
        assert answers[0].success is True, answers[0].errors
        assert answers[0].rows
        assert _seen(answers[1]) == _seen(answers[0])

    async def test_allow_scan_with_an_indexable_pattern_is_still_gated(
        self, tmp_path: Any, scan_spy: list[bool]
    ) -> None:
        # allow_scan widens the refusal gate, not the plan: an indexable
        # pattern rides the ladder and the empty-overlay skip still holds.
        storage = await _fresh(tmp_path, {"/a.txt": "needle body"})
        assert (await storage.rebuild()).success is True
        result = await storage.grep(pattern="needle", allow_scan=True)
        assert _paths(result) == ["/a.txt"]
        assert scan_spy == []
        await storage.close()


class TestBytesContentPath:
    """The dialect-declared bytes fetch: cast on sqlite, str on the floor."""

    async def test_sqlite_fetches_bodies_as_bytes(self, tmp_path: Any) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "hé body\n"})
        host = storage._host
        async with host.session_factory() as session:
            entries = (await session.execute(select(host.tables.entry.c.entry_id))).scalars().all()
            contents = await grep_module.content_for_entries(
                session, host.tables, host.profile, host.membership_budget, list(entries)
            )
        assert list(contents.values()) == ["hé body\n".encode()]
        await storage.close()

    async def test_undeclared_profiles_fetch_str(self, tmp_path: Any) -> None:
        storage = await _fresh(tmp_path, {"/a.txt": "hé body\n"})
        host = storage._host
        floor = replace(host.profile, content_bytes=False)
        async with host.session_factory() as session:
            entries = (await session.execute(select(host.tables.entry.c.entry_id))).scalars().all()
            contents = await grep_module.content_for_entries(
                session, host.tables, floor, host.membership_budget, list(entries)
            )
        assert list(contents.values()) == ["hé body\n"]
        await storage.close()

    async def test_unicode_bodies_round_trip_every_mode(self, tmp_path: Any) -> None:
        body = "hé\nwörld🚀 needle\nplain é\n"
        storage = await _fresh(tmp_path, {"/u.txt": body, "/miss.txt": "nothing\n"})
        for world in ("overlay", "encoded"):
            if world == "encoded":
                assert (await storage.rebuild()).success is True
            lines = await storage.grep(pattern="needle", columns=frozenset({"content"}))
            assert _paths(lines) == ["/u.txt"]
            assert lines.rows[0].content == body
            assert [(m.start, m.number) for m in lines.rows[0].lines or []] == [(2, 2)]
            counts = await storage.grep(pattern="needle", output_mode="count")
            assert [(str(o.path), o.count) for o in counts.rows] == [("/u.txt", 1)]
            files = await storage.grep(pattern="wörld🚀", output_mode="files")
            assert _paths(files) == ["/u.txt"]
            assert files.rows[0].content is None
        await storage.close()


class TestMixedChannelSoundness:
    """An arm with no column fact voids the whole pushdown disjunction."""

    async def test_a_fact_free_arm_voids_the_pushdown_not_the_recall(self, tmp_path: Any) -> None:
        # Guards the mutation `if not facts: return None` -> `continue`:
        # the partial OR silently drops the fact-free arm's rows.
        files = {"/src/a.py": "needle py", "/docs/readme.md": "needle md", "/notes.txt": "needle txt"}
        storage = await _fresh(tmp_path, files)
        expected = ["/docs/readme.md", "/src/a.py"]
        scanned = await storage.grep(pattern="needle", globs=("*.py", "docs/**"))
        assert _paths(scanned) == expected
        assert (await storage.rebuild()).success is True
        indexed = await storage.grep(pattern="needle", globs=("*.py", "docs/**"))
        assert _paths(indexed) == expected
        await storage.close()


class TestChannelFacts:
    """Direct rows on the pushdown disjunction's shape, per arm kind."""

    def _facts(self, patterns: tuple[str, ...], profile: Any = SQLITE) -> Any:
        entry = build_vfs_tables().entry
        return scope_module.channel_facts(entry, profile, compile_channel(patterns))

    def _sql(self, patterns: tuple[str, ...], profile: Any = SQLITE) -> str:
        facts, _ = self._facts(patterns, profile)
        assert facts is not None
        return str(facts.compile(compile_kwargs={"literal_binds": True}))

    def test_a_fact_free_arm_voids_the_disjunction(self) -> None:
        assert self._facts(("*.py", "docs/**")) == (None, 0)
        assert self._facts(("docs/**",)) == (None, 0)
        assert self._facts(()) == (None, 0)

    def test_the_disjunction_charges_its_true_bind_width(self) -> None:
        # An ext arm spends the pair (ext value, dot-suffix name); a
        # name arm spends one, whole or a prefix — the count the executed statement pays.
        _, ext_binds = self._facts(("*.py",))
        assert ext_binds == 2
        _, mixed_binds = self._facts(("*.py", "**/Makefile"))
        assert mixed_binds == 3
        _, prefix_binds = self._facts(("test_*.py",))
        assert prefix_binds == 3
        _, exact_ext_binds = self._facts(("SKILL.md",))
        assert exact_ext_binds == 3

    def test_an_ext_arm_carries_the_dotfile_rescue(self) -> None:
        sql = self._sql(("*.py",))
        assert "'py'" in sql
        assert "'.py'" in sql
        assert " OR " in sql

    def test_a_name_literal_arm_pins_equality(self) -> None:
        sql = self._sql(("**/Makefile",))
        assert "vfs_entries.name = 'Makefile'" in sql
        assert "LIKE" not in sql
        unicode_sql = self._sql(("**/café.md", "**/🚀.md"))
        assert "vfs_entries.name = 'café.md'" in unicode_sql
        assert "vfs_entries.name = '🚀.md'" in unicode_sql

    def test_arms_union_and_facts_conjoin(self) -> None:
        sql = self._sql(("*.py", "**/Makefile"))
        assert "'Makefile'" in sql and "'py'" in sql
        assert " OR " in sql

    @pytest.mark.parametrize("profile", [SQLITE, GENERIC], ids=["sqlite", "generic"])
    def test_a_stem_prefix_arm_escapes_like_metacharacters(self, profile: Any) -> None:
        # The literal underscore must match only itself on every dialect, the floor included.
        sql = self._sql(("test_*.py",), profile)
        assert "LIKE 'test\\_%'" in sql
        assert "ESCAPE" in sql

    async def test_grep_with_whole_name_glob_seeks_live_name_index_in_path_order(self, tmp_path: Any) -> None:
        """Guards: whole-name globs in scan-tier grep losing the live-name index seek or sorting,
        for multi-byte filenames too."""
        files = {f"/r{i % 20:02d}/f{i:04d}.md": "filler body" for i in range(400)}
        files |= {
            "/a/SKILL.md": "needle body",
            "/b/c/SKILL.md": "needle body",
            "/a/café.md": "needle body",
            "/b/c/café.md": "needle body",
            "/a/cafe.md": "needle body",
            "/a/🚀.md": "needle body",
            "/b/c/🚀.md": "needle body",
        }
        storage = await _fresh(tmp_path, files)
        await storage._host.settle_statistics()
        recorded: list[tuple[str, Any]] = []

        def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
            if statement.startswith("WITH page") and "vfs_entries" in statement and "LIMIT" in statement:
                recorded.append((statement, parameters))

        engine = storage._host.engine.sync_engine
        event.listen(engine, "before_cursor_execute", record)
        try:
            for name, expected in (
                ("SKILL.md", ["/a/SKILL.md", "/b/c/SKILL.md"]),
                ("café.md", ["/a/café.md", "/b/c/café.md"]),
                ("🚀.md", ["/a/🚀.md", "/b/c/🚀.md"]),
            ):
                recorded.clear()
                result = await storage.grep(pattern="needle", globs=(f"**/{name}",), allow_scan=True)
                assert result.success is True, result.errors
                assert [str(hit.path) for hit in result.rows] == expected, name
                [(statement, params)] = recorded
                assert "vfs_entries.name = ?" in statement and name in params, (name, params)
                async with storage._host.session_factory() as session:
                    conn = await session.connection(execution_options={"vfs_no_begin": True})
                    plan = (await conn.exec_driver_sql("EXPLAIN QUERY PLAN " + statement, params)).all()
                details = [str(row[-1]) for row in plan]
                assert any(LIVE_NAME_INDEX in detail for detail in details), (name, details)
                assert not any("TEMP B-TREE" in detail for detail in details), (name, details)
        finally:
            event.remove(engine, "before_cursor_execute", record)
            await storage.close()


class TestLadderPricing:
    """The defer decision priced at its boundary — results cannot see it,
    so the branch and its constants are pinned directly."""

    def _meta(self, byte_size: int) -> dict[int, grep_module.PostingMeta]:
        return {1: grep_module.PostingMeta(doc_count=10, byte_size=byte_size)}

    def test_the_group_setup_charge_decides_at_its_boundary(self) -> None:
        # One byteless group prices at the setup charge alone (500 µs);
        # the scope bill is allow_size x 75 µs.
        meta = self._meta(0)
        assert grep_module._ladder_defers([[1]], meta, allow_size=6) is True
        assert grep_module._ladder_defers([[1]], meta, allow_size=7) is False

    def test_the_per_byte_rate_decides_at_its_boundary(self) -> None:
        # 100k posting bytes price at 500 + 5,500 µs against the bill.
        meta = self._meta(100_000)
        assert grep_module._ladder_defers([[1]], meta, allow_size=79) is True
        assert grep_module._ladder_defers([[1]], meta, allow_size=81) is False

    def test_dead_groups_price_at_nothing(self) -> None:
        meta = self._meta(0)
        assert grep_module._ladder_defers([None, [1]], meta, allow_size=7) is False
        assert grep_module._ladder_defers([None], meta, allow_size=1) is False

    async def test_a_tiny_scope_defers_the_ladder_to_the_allow_list(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # One in-scope file bills under a single group's setup charge:
        # no posting blob is fetched and the allow-list is the candidates.
        files = {"/one/only.txt": "needle body"}
        files |= {f"/bulk/f{i}.txt": "needle filler" for i in range(30)}
        storage = await _fresh(tmp_path, files)
        assert (await storage.rebuild()).success is True
        calls: list[Any] = []
        real = grep_module._posting_blobs

        async def spying(*args: Any, **kwargs: Any) -> Any:
            calls.append(args)
            return await real(*args, **kwargs)

        monkeypatch.setattr(grep_module, "_posting_blobs", spying)
        result = await storage.grep(pattern="needle", globs=("one/**",))
        assert _paths(result) == ["/one/only.txt"]
        assert calls == []
        await storage.close()

    async def test_a_wide_scope_rides_the_ladder_and_intersects_the_allow_list(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Thirty in-scope files bill above the posting cost: blobs fetch
        # and the laddered ids intersect the allow-list.
        files = {"/one/only.txt": "needle body"}
        files |= {f"/bulk/f{i}.txt": "needle filler" for i in range(30)}
        storage = await _fresh(tmp_path, files)
        assert (await storage.rebuild()).success is True
        calls: list[Any] = []
        real = grep_module._posting_blobs

        async def spying(*args: Any, **kwargs: Any) -> Any:
            calls.append(args)
            return await real(*args, **kwargs)

        monkeypatch.setattr(grep_module, "_posting_blobs", spying)
        result = await storage.grep(pattern="needle", globs=("bulk/**",))
        assert _paths(result) == sorted(f"/bulk/f{i}.txt" for i in range(30))
        assert len(calls) == 1
        await storage.close()


class TestPushdownBindAccounting:
    """The fetch's bind arithmetic charges executed widths, not compiled ones."""

    def test_charged_binds_equal_executed_parameters(self) -> None:
        # The one law: what the arithmetic charges is what the engine
        # is asked to bind, expanding memberships at element width.
        entry = build_vfs_tables().entry
        wanted = frozenset(f"e{i:02d}" for i in range(32))
        channel = compile_channel(("*.py", "**/Makefile"))
        pushdown = scope_module.pushdown_terms(entry, SQLITE, 64, 2000, channel, wanted, hide_meta=True)
        executed = sum(len(term.compile(compile_kwargs={"render_postcompile": True}).params) for term in pushdown.terms)
        assert pushdown.binds == executed
        assert pushdown.binds >= 32  # the ext ride is charged at width

    def test_the_base_facts_charge_equals_their_executed_width(self) -> None:
        # The encoded flag renders inline (zero binds) on every dialect;
        # the kind membership binds one per member — the base charge exactly.
        entry = build_vfs_tables().entry
        base = [entry.c.encoded, entry.c.kind.in_(sorted(CONTENT_KINDS))]
        for compiler in [postgresql.dialect(), sqlite.dialect()]:
            executed = sum(
                len(term.compile(dialect=compiler, compile_kwargs={"render_postcompile": True}).params) for term in base
            )
            assert executed == len(CONTENT_KINDS), compiler.name

    def test_static_bind_counts_are_dialect_invariant(self) -> None:
        # The chunk arithmetic counts static predicates on the default
        # compiler; every bundled dialect must execute the same count.
        entry = build_vfs_tables().entry
        compilers = [postgresql.dialect(), sqlite.dialect()]
        for profile in (*PROFILES.values(), GENERIC):
            liveness = scope_module.liveness_filters(entry, profile, include_meta=False)
            charged = scope_module.static_binds(liveness)
            for compiler in compilers:
                executed = sum(
                    len(term.compile(dialect=compiler, compile_kwargs={"render_postcompile": True}).params)
                    for term in liveness
                )
                assert executed == charged, (profile.name, compiler.name)

    def test_a_ride_too_wide_for_the_budget_stands_down(self) -> None:
        # Half the membership budget is the ride's ceiling: the id chunk
        # always keeps room, so per-chunk can never collapse toward 1.
        entry = build_vfs_tables().entry
        wanted = frozenset(f"e{i:02d}" for i in range(32))
        pushdown = scope_module.pushdown_terms(entry, SQLITE, 64, 40, compile_channel(()), wanted, hide_meta=True)
        assert all("IN" not in str(term) for term in pushdown.terms)
        assert pushdown.binds <= 20

    async def test_every_fetch_statement_stays_inside_a_tight_budget(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The engine-cap boundary shape (31 ext values pass, 32 failed):
        # under a tightened budget every executed statement stays inside.
        files = {f"/d/f{i}.x{i % 32:02d}": "needle body" for i in range(64)}
        storage = await _fresh(tmp_path, files)
        assert (await storage.rebuild()).success is True
        host = storage._host
        captured: list[int] = []
        async with host.session_factory() as session:
            real = session.execute

            async def spying(stmt: Any, *args: Any, **kwargs: Any) -> Any:
                compiled = stmt.compile(compile_kwargs={"render_postcompile": True})
                captured.append(len(compiled.params))
                return await real(stmt, *args, **kwargs)

            monkeypatch.setattr(session, "execute", spying)
            result = await grep_module.grep_rows(
                session,
                host.tables,
                host.profile,
                100,
                40,
                offload_pool(),
                pattern="needle",
                ext=tuple(f"x{i:02d}" for i in range(32)),
                ext_not=(),
                globs=(),
                globs_not=(),
                case_mode="sensitive",
                fixed_strings=False,
                word_regexp=False,
                invert_match=False,
                before_context=0,
                after_context=0,
                output_mode="lines",
                max_count=None,
                allow_scan=False,
                columns=None,
                mint=host.mint,
            )
        assert result.success is True, result.errors
        assert _paths(result) == sorted(files)
        assert captured and max(captured) <= 40
        await storage.close()

    async def test_the_packed_groups_binds_are_reserved_from_the_arm_chunk(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a scan-tier statement overdrawing the engine's bind cap beside the caller's packed rights; the
        mutant sizes the arm chunk on the whole parameter budget, not on what the widest packed group leaves."""
        storage = await partial_store(0)
        globs = tuple(f"/pub/g{n:02}/*.md" for n in range(40))
        no_range = replace(SQLITE, range_source=None)
        monkeypatch.setattr(EngineHost, "profile", property(lambda _self: no_range))
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda _self: 56))
        statements = _scan_statements(monkeypatch)
        made = _packings(monkeypatch)
        result = await storage.grep(pattern="lantern", globs=globs, authority=BOB)
        assert result.success is True, result.errors
        [groups] = made
        _assert_one_group_each(statements, groups, 56)
        host = storage._host
        spend = max(group.binds for group in groups) + SIGNED_PAGE_BINDS
        kinds = kind_membership(host.tables.entry)
        per_arm = ARM_FIXED_BINDS + ext_membership(host.tables.entry, frozenset(), host.membership_budget).binds
        per_arm += kinds.binds
        reserved = math.ceil(len(globs) / arm_budget(host.profile, 56 - spend, per_arm))
        assert reserved != math.ceil(len(globs) / arm_budget(host.profile, 56, per_arm))
        assert len(statements) == len(groups) * reserved
        await storage.close()

    async def test_a_fanned_callers_arm_chunk_is_sized_on_its_widest_group(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the arm chunk sized on a narrower packed group than the widest, so the widest group's statements
        carry more arms than its binds leave room for; the mutant reserves the narrowest group's binds."""
        storage = DatabaseStorage(url=_url(tmp_path))
        folders = [f"/f{n:02}" for n in range(30)]
        docs = [Entry(path=Path(f"{folder}/doc.md"), content="plain words") for folder in folders]
        assert (await storage.write(entries=docs, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for folder in folders:
            granted = await storage.grant(path=Path(folder), principal="bob", level="read", authority=SYSTEM)
            assert granted.success is True, granted.errors
        assert (await storage.rebuild()).success is True
        assert (
            await storage.write(entries=[Entry(path=Path("/f00/r.md"), content="lantern")], authority=SYSTEM)
        ).success
        globs = tuple(f"{folder}/x{m}/*.md" for folder in folders for m in range(3))
        no_range = replace(SQLITE, range_source=None)
        monkeypatch.setattr(EngineHost, "profile", property(lambda _self: no_range))
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda _self: 120))
        statements = _scan_statements(monkeypatch)
        made = _packings(monkeypatch)
        result = await storage.grep(pattern="lantern", globs=globs, authority=BOB)
        assert result.success is True, result.errors
        [groups] = made
        assert len({group.binds for group in groups}) > 1, [group.binds for group in groups]
        _assert_one_group_each(statements, groups, 120)
        host = storage._host
        per_arm = ARM_FIXED_BINDS + kind_membership(host.tables.entry).binds
        room = 120 - SIGNED_PAGE_BINDS
        widest = math.ceil(len(globs) / arm_budget(host.profile, room - max(g.binds for g in groups), per_arm))
        assert widest != math.ceil(len(globs) / arm_budget(host.profile, room - min(g.binds for g in groups), per_arm))
        assert len(statements) == len(groups) * widest
        await storage.close()

    async def test_the_packed_groups_binds_are_reserved_from_the_root_fan(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a scope's root fan overdrawing the engine's bind cap beside the caller's packed rights; the
        mutant sizes the fan's chunk on what the kind membership alone reserves, leaving out the widest group."""
        monkeypatch.setattr(reads_module, "COMPOSED_PREFILTER_LIMIT", 0)
        storage = await partial_store(0)
        scope = ScopeChannel(roots=tuple(Path(f"/pub/g{n:02}") for n in range(40)), arms=("**",))
        no_range = replace(SQLITE, range_source=None)
        monkeypatch.setattr(EngineHost, "profile", property(lambda _self: no_range))
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda _self: 56))
        statements = _scan_statements(monkeypatch)
        made = _packings(monkeypatch)
        result = await storage.grep(pattern="lantern", scope=scope, authority=BOB)
        assert result.success is True, result.errors
        [groups] = made
        _assert_one_group_each(statements, groups, 56)
        host = storage._host
        entry = host.tables.entry
        spend = max(group.binds for group in groups) + SIGNED_PAGE_BINDS
        kinds = kind_membership(entry)
        facts = reads_module.scope_facts(entry, host.profile, 56, host.membership_budget, scope.arms)
        per_root = reads_module.ROOT_ARM_BINDS + ext_membership(entry, frozenset(), host.membership_budget).binds
        reserved = math.ceil(
            len(scope.roots) / arm_budget(host.profile, 56 - facts.binds - kinds.binds - spend, per_root)
        )
        assert reserved != math.ceil(
            len(scope.roots) / arm_budget(host.profile, 56 - facts.binds - kinds.binds, per_root)
        )
        assert len(statements) == len(groups) * reserved
        await storage.close()

    async def test_a_wide_ext_filter_beside_the_widest_group_stays_inside_a_tight_budget(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the ext membership riding a scan-tier statement at its full width beside a wide packed group, so
        the statement binds past a 2,099-parameter budget; the mutant sizes the ride on the whole membership
        budget, not on what the widest group leaves."""
        storage = DatabaseStorage(url=_url(tmp_path))
        folders = [f"/f{n:03}" for n in range(400)]
        docs = [Entry(path=Path(f"{folder}/doc.md"), content="plain words") for folder in folders]
        assert (await storage.write(entries=docs, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for folder in folders:
            granted = await storage.grant(path=Path(folder), principal="bob", level="read", authority=SYSTEM)
            assert granted.success is True, granted.errors
        assert (await storage.rebuild()).success is True
        fresh = Entry(path=Path("/f000/r.e0000"), content="lantern")
        assert (await storage.write(entries=[fresh], authority=SYSTEM)).success is True
        monkeypatch.setattr(reads_module, "COMPOSED_PREFILTER_LIMIT", 0)
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda _self: 2_099))
        statements = _scan_statements(monkeypatch)
        ext = tuple(f"e{n:04}" for n in range(1_500))
        scope = ScopeChannel(roots=(Path("/f000"), Path("/f001")), arms=("**",))
        shapes: list[dict[str, Any]] = [{}, {"globs": ("/f00*/**",)}, {"scope": scope}]
        for shape in shapes:
            result = await storage.grep(pattern="lantern", ext=ext, authority=BOB, **shape)
            assert result.success is True, (shape, result.errors)
            assert [str(o.path) for o in result.rows] == ["/f000/r.e0000"], shape
        assert statements
        widest = max(len(s.compile(compile_kwargs={"render_postcompile": True}).params) for s in statements)
        assert widest <= 2_099, widest
        await storage.close()

    @pytest.mark.slow
    async def test_a_caller_of_many_grants_packs_within_the_depth_budget(
        self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the packing cap taking only half the parameter budget, so on an engine as generous as SQLite one
        group ORs past the expression-depth budget and the statement is refused ("Expression tree is too large")."""
        storage = DatabaseStorage(url=_url(tmp_path))
        folders = [f"/f{n:04}" for n in range(1_000)]
        docs = [Entry(path=Path(f"{folder}/doc.md"), content="plain words") for folder in folders]
        assert (await storage.write(entries=docs, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for folder in folders:
            granted = await storage.grant(path=Path(folder), principal="bob", level="read", authority=SYSTEM)
            assert granted.success is True, granted.errors
        assert (await storage.rebuild()).success is True
        fresh = Entry(path=Path("/f0000/r.md"), content="lantern")
        assert (await storage.write(entries=[fresh], authority=SYSTEM)).success is True
        no_range = replace(SQLITE, range_source=None)
        monkeypatch.setattr(EngineHost, "profile", property(lambda _self: no_range))
        statements = _scan_statements(monkeypatch)
        made = _packings(monkeypatch)
        result = await storage.grep(pattern="lantern", authority=BOB)
        assert result.success is True, result.errors
        assert _paths(result) == ["/f0000/r.md"]
        [groups] = made
        assert len(groups) > 1
        assert len(statements) == len(groups)
        await storage.close()

    def test_packing_merges_consecutive_clauses_within_the_cap(self) -> None:
        """Guards: a packed group overrunning its bind cap (the merge test reading the running sum without the
        next clause), or splitting a run that exactly fills the cap."""
        entry = build_vfs_tables().entry
        clauses = [Clause(entry.c.everyone_level >= n, binds) for n, binds in enumerate((3, 4, 5, 30, 2, 6, 2))]
        groups = scope_module._packed(clauses, 10)
        assert [group.binds for group in groups] == [7, 5, 30, 10]
        assert [str(group.predicate).count(" OR ") for group in groups] == [1, 0, 0, 2]
        assert scope_module._packed([], 10) == []


class TestChannelStatementGrowth:
    """A caller-sized glob channel can never grow one statement past a cap."""

    async def test_a_caller_sized_glob_channel_cannot_break_the_statement(self, tmp_path: Any) -> None:
        # 499 plain globs killed sqlite's expression tree before the fan
        # bound; the measured boundary and far past it must both serve.
        storage = await _fresh(tmp_path, {"/src/keep.py": "needle body", "/docs/skip.md": "needle other"})
        assert (await storage.rebuild()).success is True
        for width in (499, 2000):
            globs = (*(f"gen{i}_*.py" for i in range(width)), "*.py")
            result = await storage.grep(pattern="needle", globs=globs)
            assert result.success is True, result.errors
            assert _paths(result) == ["/src/keep.py"]
        await storage.close()


# Both engines: SQLite, and each server leg whose URL is set.
BOTH_ENGINES = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]

# Cased letters whose pairs the matcher equates and a casefold kept apart.
CASE_FILES = {
    "/u/rams_upper.txt": "\ua7cbabc marker\n",
    "/u/rams_lower.txt": "\u0264abc marker\n",
    "/u/lambda_upper.txt": "\ua7dcqrs marker\n",
    "/u/garay_upper.txt": "\U00010d50\U00010d51\U00010d52 marker\n",
    "/u/plain.txt": "nothing here\n",
}
CASE_PATTERNS = (
    ("\u0264abc", "smart"),
    ("\u019bqrs", "smart"),
    ("\U00010d70\U00010d71\U00010d72", "insensitive"),
    ("\ua7cbabc", "insensitive"),
)

# Patterns Python's parser reads otherwise than the matcher's, each with the one file it matches.
SYNTAX_FILES = {
    "/u/inode.c": "x = inode->i_count;\n",
    "/u/kmalloc.c": "p = kmalloc(1);\n",
    "/u/xby.txt": "xby\n",
    "/u/plain.txt": "nothing here\n",
}
SYNTAX_PATTERNS = ("[[:alpha:]]_count", r"\<i_count", r"\<kmalloc", r"i_count\>", r"\b{start}i_count", "x[a[bc]]y")

# Five files every index-side grep for kmalloc returns.
KMALLOC_FILES = {f"/u/f{i}.c": f"p{i} = kmalloc({i});\n" for i in range(5)}
CALLERS = (SYSTEM, BOB, Authority.anonymous())


@asynccontextmanager
async def _engine_store(env_var: str | None, tmp_path: Any, files: dict[str, str]) -> AsyncGenerator[DatabaseStorage]:
    """A rebuilt store of *files* on SQLite, or on the server leg *env_var* names."""
    if env_var is None:
        storage = await _fresh(tmp_path, files)
        try:
            assert (await storage.rebuild()).success is True
            yield storage
        finally:
            await storage.close()
        return
    async with server_storage(env_var) as served:
        for path, content in files.items():
            written = await served.write(entries=[Entry(path=Path(path), content=content)], parents=True)
            assert written.success is True
        assert (await served.rebuild()).success is True
        yield served


@asynccontextmanager
async def _issued(storage: DatabaseStorage) -> AsyncGenerator[list[tuple[str, Any, Any]]]:
    """Every statement the store issues inside the block, with its parameters and execution context.

    The spy hears the whole engine, so a statistics pass an earlier write or rebuild asked for is awaited first.
    """
    await storage._host.settle_statistics()
    recorded: list[tuple[str, Any, Any]] = []

    def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        recorded.append((statement, parameters, context))

    engine = storage._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        yield recorded
    finally:
        event.remove(engine, "before_cursor_execute", record)


async def _tamper(storage: DatabaseStorage, **values: Any) -> None:
    """Rewrite the pointer's row of the generations table with *values*, or delete it when none are given."""
    tables = storage._host.tables
    epochs, state = tables.gram_epochs, tables.index_state
    async with writer_engine(storage._host.engine).begin() as conn:
        pointer = (await conn.execute(select(state.c.current_gram_epoch))).scalar_one()
        if values:
            await conn.execute(update(epochs).where(epochs.c.epoch == pointer).values(**values))
        else:
            await conn.execute(delete(epochs).where(epochs.c.epoch == pointer))


async def _stale_delta(storage: DatabaseStorage, options_hash: str) -> None:
    """Let a refresh publish one delta on the current base, then stamp that delta with *options_hash*."""
    written = await storage.write(entries=[Entry(path=Path("/u/later.txt"), content="nothing here\n")], parents=True)
    assert written.success is True and (await storage.refresh()).success is True
    tables = storage._host.tables
    epochs, state = tables.gram_epochs, tables.index_state
    async with writer_engine(storage._host.engine).begin() as conn:
        pointer = (await conn.execute(select(state.c.current_gram_epoch))).scalar_one()
        delta = and_(epochs.c.base_epoch == pointer, epochs.c.published_at.isnot(None))
        stamped = await conn.execute(update(epochs).where(delta).values(options_hash=options_hash))
        assert stamped.rowcount == 1


def _other(digits: str) -> str:
    """As many hexadecimal digits as *digits*, none of them the same."""
    return "".join("1" if digit == "0" else "0" for digit in digits)


@pytest.mark.parametrize("env_var", BOTH_ENGINES)
async def test_a_letter_pair_the_matcher_equates_is_found_through_the_index(env_var: str | None, tmp_path: Any) -> None:
    """Each case pattern returns from the index the files its matcher returns in hand.

    Guards a gram fold that keeps apart a letter pair the matcher's case orbits equate.
    """
    lost: list[tuple[str, list[str]]] = []
    async with _engine_store(env_var, tmp_path, CASE_FILES) as storage:
        for pattern, case_mode in CASE_PATTERNS:
            matcher = compile_verifier(pattern, fixed_strings=False, word_regexp=False, case_mode=case_mode)
            counts, _ = matcher.count_lines(list(CASE_FILES.values()), cap=1, invert=False, budget=None)
            in_hand = [path for path, count in zip(CASE_FILES, counts, strict=True) if count]
            result = await storage.grep(pattern=pattern, case_mode=case_mode, output_mode="files")
            assert result.errors == [] and in_hand, (pattern, result.errors)
            lost += [(pattern, sorted(set(in_hand) - set(_paths(result))))]
    assert lost == [
        ("\u0264abc", []),
        ("\u019bqrs", []),
        ("\U00010d70\U00010d71\U00010d72", []),
        ("\ua7cbabc", []),
    ]


@pytest.mark.parametrize("env_var", BOTH_ENGINES)
async def test_a_pattern_the_two_parsers_read_apart_is_found_through_the_index(
    env_var: str | None, tmp_path: Any
) -> None:
    """Each syntax pattern returns from the index the file its matcher returns in hand.

    Guards a gram plan read off a second parse of the pattern, which can require grams the matcher's reading does not.
    """
    lost: list[tuple[str, list[str]]] = []
    async with _engine_store(env_var, tmp_path, SYNTAX_FILES) as storage:
        for pattern in SYNTAX_PATTERNS:
            matcher = compile_verifier(pattern, fixed_strings=False, word_regexp=False, case_mode="sensitive")
            counts, _ = matcher.count_lines(list(SYNTAX_FILES.values()), cap=1, invert=False, budget=None)
            in_hand = [path for path, count in zip(SYNTAX_FILES, counts, strict=True) if count]
            result = await storage.grep(pattern=pattern, case_mode="sensitive", output_mode="files")
            assert result.errors == [] and len(in_hand) == 1, (pattern, result.errors, in_hand)
            lost += [(pattern, sorted(set(in_hand) - set(_paths(result))))]
    assert lost == [(pattern, []) for pattern in SYNTAX_PATTERNS]


@pytest.mark.parametrize("env_var", BOTH_ENGINES)
async def test_a_grep_refuses_an_index_built_under_other_gram_options(env_var: str | None, tmp_path: Any) -> None:
    """A changed gram half, format version, a missing pointer row or a stale delta refuses an index-side grep.

    Each refusal lasts until a rebuild. Guards a grep that reads an index built under other gram options, whose
    fold can rule out a matching file, and a flag read off the pointer's own row alone, which a stale delta passes.
    """
    async with _engine_store(env_var, tmp_path, KMALLOC_FILES) as storage:
        stored = indexing_module.index_options_hash()
        half = indexing_module.OPTIONS_HALF
        stale_gram_half = _other(stored[:half]) + stored[half:]
        refusing = (
            partial(_tamper, storage, options_hash=stale_gram_half),
            partial(_tamper, storage, format_version=indexing_module.INDEX_FORMAT_VERSION + 1),
            partial(_tamper, storage),
            partial(_stale_delta, storage, stale_gram_half),
        )
        for stale in refusing:
            await stale()
            for caller in CALLERS:
                async with _issued(storage) as statements:
                    refused = await storage.grep(pattern="kmalloc", output_mode="files", authority=caller)
                [error] = refused.errors
                assert (refused.rows, error.kind, error.retryable) == ((), ErrorKind.unavailable, False)
                assert error.message.endswith("(a format or gram-option change); run rebuild"), error.message
                assert [s for s, _, _ in statements if "vfs_grams_posting_list" in s] == []
                inverted = await storage.grep(pattern="kmalloc", invert_match=True, authority=caller)
                gramless = await storage.grep(pattern="p", allow_scan=True, output_mode="files", authority=caller)
                assert (inverted.errors, gramless.errors, len(gramless.rows)) == ([], [], 5)
            assert (await storage.rebuild()).success is True
            for caller in CALLERS:
                served = await storage.grep(pattern="kmalloc", output_mode="files", authority=caller)
                assert (len(served.rows), served.errors) == (5, []), stale
        await _tamper(storage, options_hash=stored[:half] + _other(stored[half:]))
        for caller in CALLERS:
            served = await storage.grep(pattern="kmalloc", output_mode="files", authority=caller)
            assert (len(served.rows), served.errors) == (5, [])
        [error] = (await storage.refresh()).errors
        assert error.message.endswith("(a format, gram-option or chunk-generation change); run rebuild")


@pytest.mark.parametrize("env_var", BOTH_ENGINES)
async def test_a_publish_between_the_reads_is_not_refused(
    env_var: str | None, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rebuild that publishes between the pointer read and the refusal's re-read redrives the grep, not refuses it.

    Guards a refusal read off one snapshot and a counter read off another, on an engine that pins neither.
    """
    async with _engine_store(env_var, tmp_path, KMALLOC_FILES) as storage:
        monkeypatch.setattr(storage._host, "_retry_base_delay", 0.0)
        stored = indexing_module.index_options_hash()
        half = indexing_module.OPTIONS_HALF
        await _tamper(storage, options_hash=_other(stored[:half]) + stored[half:])
        real_live, real_counter = grep_module.live_generations, grep_module.current_generation
        reads: list[int] = []
        raced: list[int] = []

        async def counted(*args: Any) -> Any:
            reads.append(len(reads))
            return await real_live(*args)

        async def racing(session: Any, tables: Any) -> int:
            if raced:
                return await real_counter(session, tables)
            raced.append(1)
            assert (await storage.rebuild()).success is True
            async with storage._host.engine.connect() as own:
                return await real_counter(cast("AsyncSession", own), tables)

        monkeypatch.setattr(grep_module, "live_generations", counted)
        monkeypatch.setattr(grep_module, "current_generation", racing)
        result = await storage.grep(pattern="kmalloc", output_mode="files")
        assert (len(result.rows), result.errors, len(reads)) == (5, [], 2)


@pytest.mark.parametrize("env_var", BOTH_ENGINES)
async def test_the_fingerprint_costs_a_grep_no_statement(env_var: str | None, tmp_path: Any) -> None:
    """The gram half is checked inside the one statement that reads the generations, as a flag and no hash.

    Guards a fingerprint check paid as a statement of its own, or a stored hash shipped back for every row.
    """
    async with _engine_store(env_var, tmp_path, KMALLOC_FILES) as storage:
        fs = AsyncVirtualFileSystem(storage=storage)
        assert (await fs.grep("kmalloc", paths=("/u",), output_mode="files")).errors == []  # the rights cache warms
        async with _issued(storage) as statements:
            result = await fs.grep("kmalloc", paths=("/u",), output_mode="files")
        assert (len(result.rows), result.errors) == (5, [])
        generations = [(sql, params, ctx) for sql, params, ctx in statements if "vfs_gram_epochs" in sql]
        [(_sql, params, context)] = generations
        binds = params.values() if isinstance(params, dict) else params
        assert len(context.compiled.statement.selected_columns) == 2
        assert [b for b in binds if isinstance(b, str) and len(b) == 64] == []
        non_tx = [s for s in statements if not s[0].startswith("BEGIN")]
        # Postgres sends its range settings in each of the two transactions where SQLite sends BEGIN.
        assert len(non_tx) == (12 if env_var is None else 14)
        assert len(statements) == 14


async def test_grep_partial_view_uses_row_predicate_and_matches_model_validate(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Range-source dialects filter grep candidates in one row_predicate and construct valid hits."""
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        granted_docs = [Entry(path=Path(f"/f{n:02}/doc.md"), content=f"lantern line {n}") for n in range(30)]
        hidden_docs = [Entry(path=Path(f"/h{n:02}/secret.md"), content=f"lantern hidden {n}") for n in range(10)]
        assert (await storage.write(entries=[*granted_docs, *hidden_docs], parents=True, authority=SYSTEM)).success
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for n in range(30):
            granted = await storage.grant(path=Path(f"/f{n:02}"), principal="bob", level="read", authority=SYSTEM)
            assert granted.success is True
        assert (await storage.rebuild()).success is True
        dirty = [
            Entry(path=Path("/f00/fresh.md"), content="lantern fresh"),
            Entry(path=Path("/h00/fresh_hidden.md"), content="lantern secret"),
        ]
        assert (await storage.write(entries=dirty, authority=SYSTEM)).success is True

        made = _packings(monkeypatch)
        async with _issued(storage) as statements:
            result = await storage.grep(pattern="lantern", output_mode="lines", authority=BOB)
        assert result.success is True, result.errors
        expected_paths = sorted([*(f"/f{n:02}/doc.md" for n in range(30)), "/f00/fresh.md"])
        assert _paths(result) == expected_paths
        assert made == []
        # The indexed candidates' statement, and the overlay's, which opens with the page its signatures are tested on.
        entry_selects = [sql for sql, _, _ in statements if sql.startswith(("SELECT vfs_entries.", "WITH page"))]
        assert len(entry_selects) == 2 and all("json_each" in sql for sql in entry_selects)

        # Constructed GrepHit and GrepLine instances must match full Pydantic validation identically.
        for hit in result.rows:
            validated = GrepHit.model_validate(hit.model_dump(exclude_unset=True))
            assert hit == validated
            assert hit.model_fields_set == validated.model_fields_set
            assert hit.lines and all(
                line.model_fields_set == {"number", "start", "end", "content"} for line in hit.lines
            )

        # Tight membership budget forces _entries_for_docs to drop row_predicate without overflowing binds.
        monkeypatch.setattr(EngineHost, "membership_budget", property(lambda _self: 6))
        tight = await storage.grep(pattern="lantern", output_mode="files", authority=BOB)
        assert tight.success is True, tight.errors
        assert _paths(tight) == expected_paths
    finally:
        await storage.close()
