"""The integrity contract: a read refuses a body that fails its recorded hash, and every other verb works on it.

Mixed into each conformance subclass beside the storage, grants, cursor
and vid contracts. Its planters damage a row as an out-of-band writer
with SQL credentials would: Core statements through the backend's own
tables and session, committed outside any verb, so each leg's schema is
followed. A test counts statements, hashes and hops, never time.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import delete, event, insert, literal, select, update

from tests.support.statements import recorded
from vfs import offload as offload_module
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.ops import ByteRange
from vfs.paths import TRASH_ROOT, Path
from vfs.results import ErrorKind, Severity
from vfs.storage import ResolvedPair, slicing
from vfs.storage.backends.database import integrity as integrity_module
from vfs.storage.backends.database import seams
from vfs.storage.backends.database.descent import targets_with_ancestors
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from collections.abc import Mapping

    from vfs.models import Change
    from vfs.results import Outcome, ResultError, Rows
    from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
CAROL = Authority.of(Principal("carol"))
LISTER = Authority.of(Principal("lister"))
PLANTED = "planted by a raw statement"


class IntegrityContract:
    """Every leg's read checks the bodies it serves; the planters write as raw SQL would."""

    @pytest.fixture
    def counts(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
        counted = {"hashes": 0, "hops": 0}
        digest = integrity_module.content_digest
        hop = offload_module.call_offloaded

        def hashed(body: str | bytes) -> str:
            counted["hashes"] += 1
            return digest(body)

        async def hopped(executor: Any, work: Any) -> Any:
            counted["hops"] += 1
            return await hop(executor, work)

        monkeypatch.setattr(integrity_module, "content_digest", hashed)
        monkeypatch.setattr(offload_module, "call_offloaded", hopped)
        return counted

    # -- the refusal --------------------------------------------------------

    async def test_a_rewritten_body_reads_as_an_integrity_error(self, storage: DatabaseStorage) -> None:
        recorded_hash = await _seeded(storage, "/f.txt", "the body vfs wrote")
        await plant_rewrite(storage, "/f.txt", PLANTED)
        stat = (await storage.stat(path=Path("/f.txt"))).rows[0]
        result = await storage.read(path=Path("/f.txt"))
        (error,) = result.errors
        assert (result.success, result.rows) == (False, ())
        assert (error.kind, error.path, error.retryable) == (ErrorKind.integrity, "/f.txt", False)
        assert error.data == {
            "reason": "mismatch",
            "expected_hash": recorded_hash,
            "actual_hash": hashlib.sha256(PLANTED.encode()).hexdigest(),
            "body": "content",
            "version": stat.version,
            "vid": stat.vid,
        }
        assert stat.content_hash == recorded_hash
        assert PLANTED not in str(result.to_payload()) and PLANTED not in result.to_str()

    async def test_a_deleted_body_row_reads_as_missing(self, storage: DatabaseStorage) -> None:
        await _seeded(storage, "/t.txt", "text")
        assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00bytes")])).success is True
        await plant_delete(storage, "/t.txt", "content")
        await plant_delete(storage, "/b.bin", "blobs")
        for path, columns in (("/t.txt", None), ("/b.bin", frozenset({"path", "data"}))):
            result = await storage.read(path=Path(path), columns=columns)
            (error,) = result.errors
            assert (result.rows, error.kind) == ((), ErrorKind.integrity)
            assert (_data(error)["reason"], _data(error)["actual_hash"]) == ("missing", None)
        await _seeded(storage, "/both.txt", "text")
        await plant_delete(storage, "/both.txt", "content")
        await plant_null_hash(storage, "/both.txt")
        (error,) = (await storage.read(path=Path("/both.txt"))).errors
        assert (_data(error)["reason"], _data(error)["expected_hash"], _data(error)["actual_hash"]) == (
            "missing",
            None,
            None,
        )

    async def test_a_row_with_no_recorded_hash_reads_as_unhashed(self, storage: DatabaseStorage) -> None:
        await _seeded(storage, "/f.txt", "text")
        await plant_null_hash(storage, "/f.txt")
        (error,) = (await storage.read(path=Path("/f.txt"))).errors
        assert _data(error)["reason"] == "unhashed"
        assert (_data(error)["expected_hash"], _data(error)["actual_hash"]) == (None, None)

    async def test_a_batch_serves_the_healthy_rows_beside_the_damaged_one(self, storage: DatabaseStorage) -> None:
        paths = [Path(f"/d/{name}.txt") for name in "abcd"]
        entries = [Entry(path=path, content=f"body {path}") for path in paths]
        assert (await storage.write(entries=entries, parents=True)).success is True
        await plant_rewrite(storage, "/d/c.txt", PLANTED)
        result = await storage.read(paths=paths)
        assert [row.path for row in result.rows] == ["/d/a.txt", "/d/b.txt", "/d/d.txt"]
        assert [(error.kind, error.path) for error in result.errors] == [(ErrorKind.integrity, "/d/c.txt")]

    async def test_empty_bodies_read_clean(self, storage: DatabaseStorage) -> None:
        entries = [Entry(path=Path("/e.txt"), content=""), Entry(path=Path("/e.bin"), data=b"")]
        assert (await storage.write(entries=entries)).success is True
        text = await storage.read(path=Path("/e.txt"))
        data = await storage.read(path=Path("/e.bin"), columns=frozenset({"path", "data"}))
        assert ([row.content for row in text.rows], text.errors) == ([""], [])
        assert ([row.data for row in data.rows], data.errors) == ([b""], [])

    async def test_a_rendering_is_unchecked_and_the_bytes_are_checked(self, storage: DatabaseStorage) -> None:
        assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00\x01bytes")])).success is True
        await plant_blob_rewrite(storage, "/b.bin", b"\x00rotten")
        plain = await storage.read(path=Path("/b.bin"))
        assert _integrity(plain) == []
        (error,) = _integrity(await storage.read(path=Path("/b.bin"), columns=frozenset({"path", "data"})))
        assert _data(error)["body"] == "data"

    @pytest.mark.parametrize(
        "columns", [None, {"path"}, {"path", "content"}, {"path", "data"}, {"path", "content", "data"}]
    )
    async def test_every_projection_of_a_body_answers_without_raising(
        self, storage: DatabaseStorage, columns: set[str] | None
    ) -> None:
        entries = [Entry(path=Path(f"/{name}.txt"), content=f"{name} text") for name in ("ht", "dt")]
        entries += [Entry(path=Path(f"/{name}.bin"), data=b"\x00" + name.encode()) for name in ("hb", "db")]
        assert (await storage.write(entries=entries)).success is True
        for name in ("hb", "db"):
            await plant_rendering(storage, f"/{name}.bin", f"{name} rendering")
        await plant_rewrite(storage, "/dt.txt", PLANTED)
        await plant_blob_rewrite(storage, "/db.bin", b"\x00rotten")
        projection = None if columns is None else frozenset(columns)
        targets = [entry.path for entry in entries]
        result = await storage.read(paths=targets, columns=projection)
        served = {str(row.path): (row.content, row.data) for row in result.rows}
        content, data = projection is None or "content" in projection, projection is not None and "data" in projection
        want = {
            "/ht.txt": ("ht text" if content else None, None),
            "/hb.bin": ("hb rendering" if content else None, b"\x00hb" if data else None),
        }
        if not content:
            want["/dt.txt"] = (None, None)
        if not data:
            want["/db.bin"] = ("db rendering" if content else None, None)
        refused = sorted({"/dt.txt", "/db.bin"} - set(want))
        assert (served, sorted(str(error.path) for error in _integrity(result))) == (want, refused)
        assert _kinds(result) == [ErrorKind.integrity] * len(refused)

    # -- the salvage read ---------------------------------------------------

    async def test_the_salvage_read_serves_a_damaged_body_with_a_warning(self, storage: DatabaseStorage) -> None:
        recorded_hash = await _seeded(storage, "/m.txt", "original text")
        await _seeded(storage, "/u.txt", "unhashed text")
        await _seeded(storage, "/ok.txt", "healthy text")
        assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00good")])).success is True
        await plant_rewrite(storage, "/m.txt", PLANTED)
        await plant_null_hash(storage, "/u.txt")
        await plant_blob_rewrite(storage, "/b.bin", b"\x00rotten")

        # Healthy file read with verify=False serves cleanly with zero warnings.
        clean = await storage.read(path=Path("/ok.txt"), verify=False)
        assert clean.success is True and clean.one().content == "healthy text" and clean.errors == []

        # Batch of mismatch + unhashed + healthy serves all rows with two integrity warnings.
        batch = await storage.read(paths=[Path("/m.txt"), Path("/u.txt"), Path("/ok.txt")], verify=False)
        assert batch.success is True
        assert [(str(r.path), r.content) for r in batch.rows] == [
            ("/m.txt", PLANTED),
            ("/u.txt", "unhashed text"),
            ("/ok.txt", "healthy text"),
        ]
        by_path = {str(e.path): e for e in batch.errors}
        assert set(by_path) == {"/m.txt", "/u.txt"}
        m_err, u_err = by_path["/m.txt"], by_path["/u.txt"]
        assert (m_err.kind, m_err.severity, m_err.retryable) == (ErrorKind.integrity, Severity.warning, False)
        assert _data(m_err)["reason"] == "mismatch" and _data(m_err)["expected_hash"] == recorded_hash
        assert _data(m_err)["actual_hash"] == _sha(PLANTED)
        assert PLANTED not in m_err.message
        assert (u_err.kind, u_err.severity, u_err.retryable) == (ErrorKind.integrity, Severity.warning, False)
        assert (_data(u_err)["reason"], _data(u_err)["expected_hash"], _data(u_err)["actual_hash"]) == (
            "unhashed",
            None,
            None,
        )

        # Bytes file salvage serves raw damaged bytes alongside one integrity warning.
        salvaged_bin = await storage.read(path=Path("/b.bin"), columns=frozenset({"path", "data"}), verify=False)
        assert salvaged_bin.success is True and salvaged_bin.one().data == b"\x00rotten"
        (b_err,) = salvaged_bin.errors
        assert (b_err.kind, b_err.severity, _data(b_err)["body"]) == (ErrorKind.integrity, Severity.warning, "data")

        # Trash view salvage works through the same path.
        assert (await storage.delete(path=Path("/m.txt"))).success is True
        trashed = await storage.read(path=Path(f"{TRASH_ROOT}/m.txt"), verify=False)
        assert trashed.success is True and trashed.one().content == PLANTED
        (t_err,) = trashed.errors
        assert (t_err.kind, t_err.severity, str(t_err.path)) == (
            ErrorKind.integrity,
            Severity.warning,
            f"{TRASH_ROOT}/m.txt",
        )

    async def test_the_salvage_read_refuses_a_missing_body(self, storage: DatabaseStorage) -> None:
        await _seeded(storage, "/t.txt", "text")
        assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00bytes")])).success is True
        await plant_delete(storage, "/t.txt", "content")
        await plant_delete(storage, "/b.bin", "blobs")
        for path, columns in (("/t.txt", None), ("/b.bin", frozenset({"path", "data"}))):
            result = await storage.read(path=Path(path), columns=columns, verify=False)
            assert result.success is False and result.rows == ()
            (error,) = result.errors
            assert (error.kind, error.severity, error.retryable, _data(error)["reason"]) == (
                ErrorKind.integrity,
                Severity.error,
                False,
                "missing",
            )

    async def test_a_text_file_read_for_its_data_alone_checks_nothing(
        self, storage: DatabaseStorage, counts: dict[str, int]
    ) -> None:
        await _seeded(storage, "/h.txt", "healthy")
        await _seeded(storage, "/x.txt", "damaged")
        await plant_rewrite(storage, "/x.txt", PLANTED)
        for path in ("/h.txt", "/x.txt"):
            result = await storage.read(path=Path(path), columns=frozenset({"data"}))
            assert ([row.data for row in result.rows], result.errors) == ([None], [])
        assert counts == {"hashes": 0, "hops": 0}

    # -- every other verb ----------------------------------------------------

    async def test_stat_and_the_listings_answer_a_damaged_file_as_any_file(self, storage: DatabaseStorage) -> None:
        recorded_hash = await _seeded(storage, "/d/f.txt", "body", parents=True)
        await plant_rewrite(storage, "/d/f.txt", PLANTED)
        statements = recorded(storage)
        calls = [
            await storage.stat(path=Path("/d/f.txt")),
            await storage.ls(path=Path("/d")),
            await storage.tree(path=Path("/d")),
            await storage.glob(patterns=("/d/f.txt",)),
        ]
        for result in calls:
            assert result.errors == [] and "/d/f.txt" in [row.path for row in result.rows]
        assert _body_statements(statements) == 0
        assert calls[0].rows[0].content_hash == recorded_hash

    async def test_a_damaged_file_is_deleted_and_restored_as_any_file(self, storage: DatabaseStorage) -> None:
        await _seeded(storage, "/f.txt", "body")
        await plant_rewrite(storage, "/f.txt", PLANTED)
        assert (await storage.delete(path=Path("/f.txt"))).success is True
        trashed = await storage.read(path=Path(TRASH_ROOT + "/f.txt"))
        assert [(error.kind, error.path) for error in trashed.errors] == [(ErrorKind.integrity, TRASH_ROOT + "/f.txt")]
        assert (await storage.restore(path=Path("/f.txt"))).success is True
        assert _kinds(await storage.read(path=Path("/f.txt"))) == [ErrorKind.integrity]

    async def test_a_damaged_file_moves_as_any_file(self, storage: DatabaseStorage) -> None:
        recorded_hash = await _seeded(storage, "/f.txt", "body")
        await plant_rewrite(storage, "/f.txt", PLANTED)
        assert (await storage.move(operations=[ResolvedPair(Path("/f.txt"), Path("/g.txt"))])).success is True
        (error,) = (await storage.read(path=Path("/g.txt"))).errors
        assert (error.kind, _data(error)["expected_hash"]) == (ErrorKind.integrity, recorded_hash)

    async def test_a_copy_of_a_damaged_file_is_damaged_the_same_way(self, storage: DatabaseStorage) -> None:
        recorded_hash = await _seeded(storage, "/f.txt", "body")
        await plant_rewrite(storage, "/f.txt", PLANTED)
        assert (await storage.copy(operations=[ResolvedPair(Path("/f.txt"), Path("/c.txt"))])).success is True
        (error,) = (await storage.read(path=Path("/c.txt"))).errors
        assert (error.kind, _data(error)["expected_hash"]) == (ErrorKind.integrity, recorded_hash)

    # -- the hash on a written row ------------------------------------------

    async def test_each_returned_file_carries_the_recorded_hash(self, storage: DatabaseStorage) -> None:
        entries = [
            Entry(path=Path("/d"), kind="directory"),
            Entry(path=Path("/d/a.txt"), content="alpha"),
            Entry(path=Path("/b.bin"), data=b"\x00\xffbytes"),
            Entry(path=Path("/e.txt"), content=""),
            Entry(path=Path("/r.txt"), content="first"),
            Entry(path=Path("/r.txt"), content="second"),
        ]
        created = await storage.write(entries=entries)
        assert created.success is True
        bodies = {"/d/a.txt": "alpha", "/b.bin": b"\x00\xffbytes", "/e.txt": "", "/r.txt": "second"}
        assert [(str(row.path), row.content_hash) for row in created.rows] == [
            ("/d", None),
            *((path, _sha(bodies[path])) for path in ("/d/a.txt", "/b.bin", "/e.txt", "/r.txt", "/r.txt")),
        ]
        await _assert_recorded(storage, created)
        calls = [
            lambda: storage.write(entries=[Entry(path=Path("/d/a.txt"), content="alpha")]),
            lambda: storage.write(entries=[Entry(path=Path("/e.txt"), content="now full")]),
            lambda: storage.edit(path=Path("/d/a.txt"), edits=[EditOperation(old="alpha", new="beta")]),
            lambda: storage.write(entries=[Entry(path=Path("/d/a.txt"), content="!")], append=True),
        ]
        answers = []
        for call in calls:
            answers.append(result := await call())
            await _assert_recorded(storage, result)
        expected = [("unchanged", _sha("alpha")), ("updated", _sha("now full"))]
        expected += [("updated", _sha("beta")), ("updated", _sha("beta!"))]
        assert [(row.status, row.content_hash) for result in answers for row in result.rows] == expected

    async def test_a_transfer_reports_the_hash_it_carried(
        self, storage: DatabaseStorage, counts: dict[str, int]
    ) -> None:
        for path in ("/src/f.txt", "/x.txt", "/self.txt", "/damaged.txt", "/unhashed.txt", "/p.txt", "/q.txt"):
            await _seeded(storage, path, "body " + path, parents=True)
        await plant_rewrite(storage, "/damaged.txt", PLANTED)
        await plant_null_hash(storage, "/unhashed.txt")
        moves = [("/src", "/moved"), ("/x.txt", "/y.txt"), ("/y.txt", "/z.txt"), ("/self.txt", "/self.txt")]
        # A destination moved away and taken again reports its new occupant's row, never the captured one.
        moves += [("/p.txt", "/pp.txt"), ("/pp.txt", "/pq.txt"), ("/q.txt", "/pp.txt")]
        moved = await storage.move(operations=[ResolvedPair(Path(a), Path(b)) for a, b in moves])
        copies = [("/damaged.txt", "/damaged-copy.txt"), ("/unhashed.txt", "/unhashed-copy.txt")]
        copied = await storage.copy(operations=[ResolvedPair(Path(a), Path(b)) for a, b in [*copies, ("/z.txt", "/w")]])
        assert (moved.success, copied.success, counts["hashes"]) == (True, True, 0)
        assert [(str(row.path), row.content_hash) for row in [*moved.rows, *copied.rows]] == [
            ("/moved", None),
            ("/y.txt", _sha("body /x.txt")),
            ("/z.txt", _sha("body /x.txt")),
            ("/self.txt", _sha("body /self.txt")),
            ("/pp.txt", _sha("body /q.txt")),
            ("/pq.txt", _sha("body /p.txt")),
            ("/pp.txt", _sha("body /q.txt")),
            ("/damaged-copy.txt", _sha("body /damaged.txt")),
            ("/unhashed-copy.txt", None),
            ("/w", _sha("body /x.txt")),
        ]
        await _assert_recorded(storage, copied)
        assert "content_hash" not in moved.rows[0].populated
        assert "content_hash" in copied.rows[1].populated
        assert type(copied).from_payload(copied.to_payload()) == copied

    async def test_a_write_over_a_damaged_file_heals_it(self, storage: DatabaseStorage) -> None:
        for path in ("/rewritten.txt", "/missing.txt", "/unhashed.txt"):
            await _seeded(storage, path, "the recorded body")
        await plant_rewrite(storage, "/rewritten.txt", PLANTED)
        await plant_delete(storage, "/missing.txt", "content")
        await plant_null_hash(storage, "/unhashed.txt")
        for path in ("/rewritten.txt", "/missing.txt", "/unhashed.txt"):
            written = await storage.write(entries=[Entry(path=Path(path), content="healed")])
            assert [row.status for row in written.rows] == ["updated"]
            healed = await storage.read(path=Path(path))
            assert ([row.content for row in healed.rows], healed.errors) == (["healed"], [])

    # -- non-laundering writes ----------------------------------------------

    async def test_transfer_preserves_a_fault(self, storage: DatabaseStorage, counts: dict[str, int]) -> None:
        h_m = await _seeded(storage, "/m.txt", "orig-m")
        h_miss = await _seeded(storage, "/miss.txt", "orig-miss")
        await _seeded(storage, "/u.txt", "orig-u")
        await plant_rewrite(storage, "/m.txt", PLANTED)
        await plant_delete(storage, "/miss.txt", "content")
        await plant_null_hash(storage, "/u.txt")

        # Mismatched and missing copies take zero digests and read back with the same fault.
        counts["hashes"] = 0
        copied = await storage.copy(
            operations=[
                ResolvedPair(Path("/m.txt"), Path("/m-copy.txt")),
                ResolvedPair(Path("/miss.txt"), Path("/miss-copy.txt")),
            ]
        )
        assert copied.success is True and counts["hashes"] == 0
        (m_err,) = (await storage.read(path=Path("/m-copy.txt"))).errors
        (miss_err,) = (await storage.read(path=Path("/miss-copy.txt"))).errors
        assert (_data(m_err)["reason"], _data(m_err)["expected_hash"]) == ("mismatch", h_m)
        assert (_data(miss_err)["reason"], _data(miss_err)["expected_hash"]) == ("missing", h_miss)

        # Unhashed copy (text and bytes) keeps content_hash=None on vfs_entries while recording valid version hashes.
        assert (await storage.write(entries=[Entry(path=Path("/ub.bin"), data=b"\x00raw")])).success is True
        await plant_null_hash(storage, "/ub.bin")
        u_copy = await storage.copy(
            operations=[
                ResolvedPair(Path("/u.txt"), Path("/u-copy.txt")),
                ResolvedPair(Path("/ub.bin"), Path("/ub-copy.bin")),
            ]
        )
        assert u_copy.success is True and all(row.content_hash is None for row in u_copy.rows)
        for copy_path, cols in (("/u-copy.txt", None), ("/ub-copy.bin", frozenset({"path", "data"}))):
            (u_err,) = (await storage.read(path=Path(copy_path), columns=cols)).errors
            assert _data(u_err)["reason"] == "unhashed"

    async def test_edit_or_append_refuses_the_damaged_base(
        self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        h_m = await _seeded(storage, "/m.txt", "alpha beta")
        await _seeded(storage, "/miss.txt", "alpha beta")
        await _seeded(storage, "/u.txt", "alpha beta")
        await _seeded(storage, "/empty.txt", "")
        await _seeded(storage, "/sib.txt", "alpha sibling")
        assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00good")])).success is True
        await plant_rendering(storage, "/b.bin", "rendered")

        await plant_rewrite(storage, "/m.txt", "alpha tampered")
        await plant_delete(storage, "/miss.txt", "content")
        await plant_null_hash(storage, "/u.txt")
        await plant_delete(storage, "/b.bin", "blobs")

        # Edit refuses each fault atomically without mutating a healthy sibling in the same batch.
        for path, reason in (("/m.txt", "mismatch"), ("/miss.txt", "missing"), ("/u.txt", "unhashed")):
            res = await storage.edit(
                paths=[Path("/sib.txt"), Path(path), Path(path)],
                edits=[EditOperation(old="alpha", new="omega")],
            )
            assert res.success is False and res.rows == ()
            (err,) = res.errors
            assert (err.kind, err.retryable, str(err.path), _data(err)["reason"]) == (
                ErrorKind.integrity,
                False,
                path,
                reason,
            )
            assert "tampered" not in err.message
            assert (await storage.read(path=Path("/sib.txt"))).one().content == "alpha sibling"

        # Empty text file passes integrity (edit fails on non-matching old_string, never integrity; append succeeds).
        empty_edit = await storage.edit(path=Path("/empty.txt"), edits=[EditOperation(old="absent", new="filled")])
        assert empty_edit.success is False and empty_edit.errors[0].kind == ErrorKind.invalid
        assert (await storage.write(entries=[Entry(path=Path("/empty.txt"), content="filled")], append=True)).success
        bin_edit = await storage.edit(path=Path("/b.bin"), edits=[EditOperation(old="a", new="b")])
        assert bin_edit.success is False and bin_edit.errors[0].kind == ErrorKind.wrong_kind

        # Append refuses mismatch, missing text, unhashed, and missing blob beside rendering (even on empty tail).
        for path, tail, reason in (
            ("/m.txt", "!", "mismatch"),
            ("/m.txt", "", "mismatch"),
            ("/miss.txt", "!", "missing"),
            ("/u.txt", "!", "unhashed"),
            ("/b.bin", b"\x01", "missing"),
        ):
            entry = (
                Entry(path=Path(path), data=tail) if isinstance(tail, bytes) else Entry(path=Path(path), content=tail)
            )
            app = await storage.write(entries=[entry], append=True)
            assert app.success is False and app.rows == ()
            (err,) = app.errors
            assert (err.kind, err.retryable, _data(err)["reason"]) == (ErrorKind.integrity, False, reason)

        # Transient damage repaired between confirmation attempts succeeds cleanly.
        real_retry = storage._host.with_retry
        repaired = False
        attempt_no = 0

        async def retry_with_repair(fn: Any) -> Any:
            nonlocal attempt_no, repaired

            async def wrapped() -> Any:
                nonlocal attempt_no, repaired
                attempt_no += 1
                if attempt_no == 2 and not repaired:
                    repaired = True
                    await plant_rewrite(storage, "/m.txt", "alpha beta")
                return await fn()

            return await real_retry(wrapped)

        monkeypatch.setattr(storage._host, "with_retry", retry_with_repair)
        healed_edit = await storage.edit(path=Path("/m.txt"), edits=[EditOperation(old="alpha", new="gamma")])
        assert healed_edit.success is True and healed_edit.one().content_hash == _sha("gamma beta")
        assert attempt_no == 2 and h_m == _sha("alpha beta")

    async def test_overwrite_reports_and_archives_the_displaced_version(self, storage: DatabaseStorage) -> None:
        orig_h = await _seeded(storage, "/same.txt", "trusted")
        diff_h = await _seeded(storage, "/diff.txt", "trusted")
        asfound_h = await _seeded(storage, "/asfound.txt", "trusted")
        miss_h = await _seeded(storage, "/miss.txt", "trusted")
        await _seeded(storage, "/unh.txt", "trusted")
        assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00good")])).success is True
        await plant_rendering(storage, "/b.bin", "stale rendering")

        await plant_rewrite(storage, "/same.txt", PLANTED)
        await plant_rewrite(storage, "/diff.txt", PLANTED)
        await plant_rewrite(storage, "/asfound.txt", PLANTED)
        await plant_delete(storage, "/miss.txt", "content")
        await plant_null_hash(storage, "/unh.txt")
        await plant_delete(storage, "/b.bin", "blobs")

        # 1. Rewriting the original trusted bytes over mismatch heals (proves no-op check catches corruption!).
        w_same = await storage.write(entries=[Entry(path=Path("/same.txt"), content="trusted")])
        assert w_same.success is True and w_same.one().status == "updated" and w_same.one().version == 2
        (warn,) = w_same.errors
        assert (
            warn.kind,
            warn.severity,
            _data(warn)["reason"],
            _data(warn)["expected_hash"],
            _data(warn)["version"],
        ) == (
            ErrorKind.integrity,
            Severity.warning,
            "mismatch",
            orig_h,
            1,
        )
        assert (await storage.read(path=Path("/same.txt"))).one().content == "trusted"
        # Archived v1 keeps the old recorded hash and corrupted bytes: verified read refuses, salvage reads it!
        assert (await storage.read(path=Path("/same.txt"), version=1)).errors[0].kind == ErrorKind.integrity
        v1_salvaged = await storage.read(path=Path("/same.txt"), version=1, verify=False)
        assert v1_salvaged.success is True and v1_salvaged.one().content == PLANTED
        # Resending the now-healthy body is a true no-op with zero warnings and no new version.
        repeat = await storage.write(entries=[Entry(path=Path("/same.txt"), content="trusted")])
        assert repeat.success is True and repeat.one().status == "unchanged" and repeat.one().version == 2
        assert repeat.errors == []

        # 2. Overwriting with different bytes and with as-found corrupted bytes both advance and warn.
        w_diff = await storage.write(entries=[Entry(path=Path("/diff.txt"), content="brand new")])
        assert w_diff.success is True and w_diff.one().version == 2 and w_diff.errors[0].severity == Severity.warning
        assert _data(w_diff.errors[0])["expected_hash"] == diff_h

        w_asfound = await storage.write(entries=[Entry(path=Path("/asfound.txt"), content=PLANTED)])
        assert w_asfound.success is True and w_asfound.one().version == 2
        assert (
            w_asfound.errors[0].severity == Severity.warning
            and _data(w_asfound.errors[0])["expected_hash"] == asfound_h
        )
        assert (await storage.read(path=Path("/asfound.txt"))).one().content == PLANTED

        # 3. Missing text, unhashed text, and missing blob beside rendering all heal and warn.
        w_miss = await storage.write(entries=[Entry(path=Path("/miss.txt"), content="trusted")])
        assert w_miss.success is True and w_miss.one().version == 2
        assert (_data(w_miss.errors[0])["reason"], _data(w_miss.errors[0])["expected_hash"]) == ("missing", miss_h)

        w_unh = await storage.write(entries=[Entry(path=Path("/unh.txt"), content="trusted")])
        assert w_unh.success is True and w_unh.one().version == 2
        assert (_data(w_unh.errors[0])["reason"], _data(w_unh.errors[0])["expected_hash"]) == ("unhashed", None)

        w_bin = await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00healed")])
        assert w_bin.success is True and w_bin.one().version == 2
        assert (_data(w_bin.errors[0])["reason"], _data(w_bin.errors[0])["body"]) == ("missing", "data")
        assert (
            await storage.read(path=Path("/b.bin"), columns=frozenset({"path", "data"}))
        ).one().data == b"\x00healed"

    async def test_a_failed_guard_discloses_no_body_fault(self, storage: DatabaseStorage) -> None:
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="orig")], authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/ok.txt"), content="ok")], authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/f.txt"), principal="lister", level="list", authority=SYSTEM)).success
        stat_f = (await storage.stat(path=Path("/f.txt"), authority=SYSTEM)).one()
        stat_ok = (await storage.stat(path=Path("/ok.txt"), authority=SYSTEM)).one()
        assert stat_f.vid is not None and stat_ok.vid is not None
        stale = stat_ok.vid  # wrong vid for /f.txt
        await plant_rewrite(storage, "/f.txt", PLANTED)

        # Denied authority discloses nothing on write, edit, or append.
        for call in (
            storage.write(entries=[Entry(path=Path("/f.txt"), content="orig")], authority=LISTER),
            storage.edit(path=Path("/f.txt"), edits=[EditOperation(old="orig", new="x")], authority=LISTER),
            storage.write(entries=[Entry(path=Path("/f.txt"), content="!")], append=True, authority=LISTER),
        ):
            res = await call
            assert res.success is False and _integrity(res) == [] and res.errors[0].kind == ErrorKind.permission_denied

        # Stale if_vid on trusted write, edit, and appends refuses conflict with no integrity leak.
        for call in (
            storage.write(
                entries=[Entry(path=Path("/f.txt"), content="orig")], if_vids={Path("/f.txt"): stale}, authority=SYSTEM
            ),
            storage.edit(
                path=Path("/f.txt"),
                edits=[EditOperation(old="orig", new="x")],
                if_vids={Path("/f.txt"): stale},
                authority=SYSTEM,
            ),
            storage.write(
                entries=[Entry(path=Path("/f.txt"), content="!")],
                append=True,
                if_vids={Path("/f.txt"): stale},
                authority=SYSTEM,
            ),
            storage.write(
                entries=[Entry(path=Path("/f.txt"), content="")],
                append=True,
                if_vids={Path("/f.txt"): stale},
                authority=SYSTEM,
            ),
        ):
            res = await call
            assert res.success is False and _integrity(res) == [] and res.errors[0].kind == ErrorKind.conflict

        # Create-only collision discloses no body fault.
        excl = await storage.write(
            entries=[Entry(path=Path("/f.txt"), content="new")], if_absent=True, authority=SYSTEM
        )
        assert excl.success is False and _integrity(excl) == [] and excl.errors[0].kind == ErrorKind.exists

        # Healthy empty append with stale vid stays a no-op.
        ok_noop = await storage.write(
            entries=[Entry(path=Path("/ok.txt"), content="")],
            append=True,
            if_vids={Path("/ok.txt"): stat_f.vid},
            authority=SYSTEM,
        )
        assert ok_noop.success is True and ok_noop.one().status == "unchanged" and ok_noop.errors == []

    async def test_grep_serves_a_hit_from_a_body_it_does_not_hash(
        self, storage: DatabaseStorage, counts: dict[str, int]
    ) -> None:
        # The word stands in both texts: a file awaiting the index is read by the signature of the text it recorded.
        await _seeded(storage, "/f.txt", "a statement of its own")
        await plant_rewrite(storage, "/f.txt", PLANTED)
        result = await storage.grep(pattern="statement", allow_scan=True)
        assert [[line.content for line in row.lines or ()] for row in result.rows] == [[PLANTED]]
        assert (_integrity(result), counts["hashes"]) == ([], 0)

    async def test_grep_judges_an_altered_body_by_the_text_the_entry_records(self, storage: DatabaseStorage) -> None:
        """Text only the altered body holds is not found until the file is written again."""
        await _seeded(storage, "/f.txt", "a statement of its own")
        await plant_rewrite(storage, "/f.txt", PLANTED)
        pending = await storage.grep(pattern="planted", authority=SYSTEM)
        assert (pending.success, list(pending.rows), pending.errors) == (True, [], [])
        await _seeded(storage, "/f.txt", PLANTED)
        assert [row.path for row in (await storage.grep(pattern="planted", authority=SYSTEM)).rows] == ["/f.txt"]

    # -- what a read costs ---------------------------------------------------

    async def test_a_damaged_read_issues_two_body_statements_and_a_healthy_read_one(
        self, storage: DatabaseStorage
    ) -> None:
        await _seeded(storage, "/h.txt", "healthy")
        await _seeded(storage, "/x.txt", "damaged")
        await plant_rewrite(storage, "/x.txt", PLANTED)
        assert (await storage.grant(path=Path("/"), principal="carol", level="read", authority=SYSTEM)).success
        healthy = recorded(storage)
        assert (await storage.read(path=Path("/h.txt"))).success is True
        assert (len(healthy.verbs()), _body_statements(healthy)) == (1, 1)
        for authority in (None, CAROL):
            damaged = recorded(storage)
            assert _kinds(await storage.read(path=Path("/x.txt"), authority=authority)) == [ErrorKind.integrity]
            assert _body_statements(damaged) == 2

    async def test_a_read_hops_once_at_the_threshold(self, storage: DatabaseStorage, counts: dict[str, int]) -> None:
        under, at = "u" * 99_999, "a" * 100_000
        assert (await storage.write(entries=[Entry(path=Path("/u.txt"), content=under)])).success is True
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content=at)])).success is True
        hops = []
        for path in ("/u.txt", "/a.txt"):
            counts["hops"] = 0
            assert (await storage.read(path=Path(path))).success is True
            hops.append(counts["hops"])
        assert hops == [0, 1]

    async def test_a_projection_without_a_body_checks_nothing(
        self, storage: DatabaseStorage, counts: dict[str, int]
    ) -> None:
        await _seeded(storage, "/x.txt", "damaged")
        await _seeded(storage, "/h.txt", "healthy")
        await plant_rewrite(storage, "/x.txt", PLANTED)
        statements = recorded(storage)
        narrowed = await storage.read(path=Path("/x.txt"), columns=frozenset({"path", "size_bytes"}))
        assert (narrowed.success, _body_statements(statements), counts) == (True, 0, {"hashes": 0, "hops": 0})
        (row,) = (await storage.read(path=Path("/h.txt"), columns=frozenset({"path", "content"}))).rows
        assert row.populated == {"path", "kind", "version", "vid", "content"}

    async def test_a_body_that_keeps_changing_exhausts_the_redrive_as_a_conflict(
        self, storage: DatabaseStorage
    ) -> None:
        if isinstance(storage, InMemoryStorage):
            pytest.skip("the in-memory host lock spans the seam, so no rival can commit inside a read")
        await _seeded(storage, "/x.txt", "damaged")
        attempt = 0

        async def churn() -> None:
            nonlocal attempt
            attempt += 1
            await plant_rewrite(storage, "/x.txt", f"{PLANTED} {attempt}")

        await plant_rewrite(storage, "/x.txt", PLANTED)
        statements = recorded(storage)
        with seams.installed("read:before-confirm", churn):
            result = await storage.read(path=Path("/x.txt"))
        (error,) = result.errors
        assert (error.kind, error.retryable, _body_statements(statements)) == (ErrorKind.conflict, True, 4)

    # -- rights, and the declaration -----------------------------------------

    async def test_a_caller_who_may_not_read_a_damaged_file_learns_nothing_of_it(
        self, storage: DatabaseStorage, counts: dict[str, int]
    ) -> None:
        await _seeded(storage, "/p/f.txt", "private body", parents=True)
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/p/f.txt"), principal="lister", level="list", authority=SYSTEM)).success
        before = [_answer(await storage.read(path=Path("/p/f.txt"), authority=who)) for who in (CAROL, LISTER)]
        await plant_rewrite(storage, "/p/f.txt", PLANTED)
        counts["hashes"] = counts["hops"] = 0
        statements = recorded(storage)
        after = [_answer(await storage.read(path=Path("/p/f.txt"), authority=who)) for who in (CAROL, LISTER)]
        assert after == before
        assert [kind for kind, _, _ in after] == [ErrorKind.not_found, ErrorKind.permission_denied]
        assert (counts["hashes"], counts["hops"], _body_statements(statements)) == (0, 0, 2)

    async def test_the_storage_declares_its_read_check(self, storage: DatabaseStorage) -> None:
        assert storage.traits()["read_check"] == "content_hash"

    # -- system-only accept_body ---------------------------------------------

    async def test_accept_body_keeps_both_hashes_and_marks_only_acceptance(self, storage: DatabaseStorage) -> None:
        # Multibyte text, empty text, and raw bytes beside a stale rendering.
        assert (
            await storage.write(entries=[Entry(path=Path("/multi.txt"), content="orig\n")], authority=CAROL)
        ).success
        assert (
            await storage.write(entries=[Entry(path=Path("/empty.txt"), content="nonempty")], authority=CAROL)
        ).success
        assert (await storage.write(entries=[Entry(path=Path("/bin.dat"), data=b"\x00old")], authority=CAROL)).success

        old_multi_hash, old_empty_hash, old_bin_hash = _sha("orig\n"), _sha("nonempty"), _sha(b"\x00old")
        old_multi_vid = (await storage.stat(path=Path("/multi.txt"))).one().vid
        old_bin_vid = (await storage.stat(path=Path("/bin.dat"))).one().vid

        # Mark index/render state as ready so acceptance invalidation is observable.
        tables = storage._host.tables
        await plant_rendering(storage, "/bin.dat", "stale rendered text")
        await _planted(
            storage,
            update(tables.entry)
            .where(tables.entry.c.path.in_(["/multi.txt", "/empty.txt", "/bin.dat"]))
            .values(chunked=True, encoded=True, indexable=True, indexed_epoch=7),
        )

        # Out-of-band SQL replaces authoritative bodies.
        new_multi = "café\n🎉"
        new_bin = b"\x00\xffnew-bytes"
        await plant_rewrite(storage, "/multi.txt", new_multi)
        await plant_rewrite(storage, "/empty.txt", "")
        await plant_blob_rewrite(storage, "/bin.dat", new_bin)

        # 1. Accept multibyte text.
        m_ans = await storage.accept_body(path=Path("/multi.txt"), authority=SYSTEM)
        assert m_ans.success is True and m_ans.ops == ("accept_body",)
        m_obs = m_ans.one()
        assert (m_obs.path, m_obs.kind, m_obs.status, m_obs.version, m_obs.content_hash, m_obs.size_bytes) == (
            Path("/multi.txt"),
            "file",
            "updated",
            2,
            _sha(new_multi),
            len(new_multi.encode()),
        )
        assert m_obs.vid is not None and m_obs.vid != old_multi_vid
        (m_warn,) = m_ans.errors
        assert (m_warn.kind, m_warn.severity, m_warn.retryable, m_warn.path) == (
            ErrorKind.integrity,
            Severity.warning,
            False,
            Path("/multi.txt"),
        )
        assert _data(m_warn) == {
            "reason": "mismatch",
            "expected_hash": old_multi_hash,
            "actual_hash": _sha(new_multi),
            "body": "content",
            "version": 1,
            "vid": old_multi_vid,
        }
        assert (await storage.read(path=Path("/multi.txt"))).one().content == new_multi

        # 2. Accept empty text.
        e_ans = await storage.accept_body(path=Path("/empty.txt"), authority=SYSTEM)
        assert e_ans.success is True and e_ans.one().status == "updated"
        assert (e_ans.one().version, e_ans.one().content_hash, e_ans.one().size_bytes) == (2, _sha(""), 0)
        assert _data(e_ans.errors[0])["expected_hash"] == old_empty_hash
        assert (await storage.read(path=Path("/empty.txt"))).one().content == ""

        # 3. Accept bytes beside stale rendering.
        b_ans = await storage.accept_body(path=Path("/bin.dat"), authority=SYSTEM)
        assert b_ans.success is True and b_ans.one().status == "updated"
        assert (b_ans.one().version, b_ans.one().content_hash, b_ans.one().size_bytes) == (
            2,
            _sha(new_bin),
            len(new_bin),
        )
        assert b_ans.one().vid != old_bin_vid
        assert _data(b_ans.errors[0])["body"] == "data" and _data(b_ans.errors[0])["expected_hash"] == old_bin_hash
        b_read = await storage.read(path=Path("/bin.dat"), columns=frozenset({"path", "data", "content"}))
        assert b_read.success is True and b_read.one().data == new_bin and b_read.one().content is None

        # Verify DB state: vfs_entries invalidated, stale rendering deleted, vfs_versions linked & attributed.
        async with storage._host.session_factory() as session:
            m_entry = (
                (await session.execute(select(tables.entry).where(tables.entry.c.path == "/multi.txt")))
                .mappings()
                .one()
            )
            assert (m_entry["chunked"], m_entry["encoded"], m_entry["indexed_epoch"], m_entry["lines"]) == (
                False,
                False,
                None,
                2,
            )
            b_entry = (
                (await session.execute(select(tables.entry).where(tables.entry.c.path == "/bin.dat"))).mappings().one()
            )
            assert (b_entry["render_status"], b_entry["indexed_epoch"], b_entry["lines"]) == ("pending", None, 0)
            stale_render = (
                await session.execute(select(tables.content).where(tables.content.c.entry_id == b_entry["entry_id"]))
            ).scalar_one_or_none()
            assert stale_render is None

            m_vers = (
                (
                    await session.execute(
                        select(tables.versions)
                        .where(tables.versions.c.entry_id == m_entry["entry_id"])
                        .order_by(tables.versions.c.version_number)
                    )
                )
                .mappings()
                .all()
            )
            assert len(m_vers) == 2
            v1, v2 = m_vers
            assert (v1["version_number"], v1["payload_kind"], v1["content_hash"], v1["content"], v1["actor"]) == (
                1,
                "snapshot",
                old_multi_hash,
                new_multi,
                "carol",
            )
            assert v1["accepted_as_version"] == 2
            assert (
                v2["version_number"],
                v2["payload_kind"],
                v2["content_hash"],
                v2["actor"],
                v2["provenance"],
                v2["lines_added"],
                v2["lines_removed"],
                v2["accepted_as_version"],
            ) == (2, "live", _sha(new_multi), "system", "system", 0, 0, None)
            v2_subs = (
                await session.execute(
                    select(tables.version_subjects).where(
                        tables.version_subjects.c.entry_id == m_entry["entry_id"],
                        tables.version_subjects.c.version_number == 2,
                    )
                )
            ).all()
            assert v2_subs == []

            b_v2 = (
                (
                    await session.execute(
                        select(tables.versions).where(
                            tables.versions.c.entry_id == b_entry["entry_id"],
                            tables.versions.c.version_number == 2,
                        )
                    )
                )
                .mappings()
                .one()
            )
            assert (b_v2["lines_added"], b_v2["lines_removed"], b_v2["accepted_as_version"]) == (None, None, None)

        # 4. Repeating accept_body on a healthy file returns unchanged with zero writer tx and zero warnings.
        stmts = recorded(storage)
        again = await storage.accept_body(path=Path("/multi.txt"), authority=SYSTEM)
        assert again.success is True and again.errors == []
        assert (again.one().status, again.one().version, again.one().vid, again.one().content_hash) == (
            "unchanged",
            2,
            m_obs.vid,
            _sha(new_multi),
        )
        assert not any(sql.lstrip().startswith(("INSERT", "UPDATE", "DELETE")) for sql in stmts)

        # 5. Subsequent ordinary overwrite preserves v1's accepted_as_version and never marks ordinary overwrites.
        assert (
            await storage.write(entries=[Entry(path=Path("/multi.txt"), content="next\n")], authority=SYSTEM)
        ).success is True
        vers_after = await storage.versions(path=Path("/multi.txt"), authority=SYSTEM)
        by_ver = {row.version: row for row in vers_after.rows}
        assert by_ver[1].accepted_as_version == 2 and "accepted_as_version" in by_ver[1].populated
        assert by_ver[2].accepted_as_version is None and "accepted_as_version" not in by_ver[2].populated
        assert by_ver[3].accepted_as_version is None and "accepted_as_version" not in by_ver[3].populated

        # 6. Ordinary system overwrite with identical bytes leaves accepted_as_version None on every row.
        assert (
            await storage.write(entries=[Entry(path=Path("/ord.txt"), content="same")], authority=SYSTEM)
        ).success is True
        await plant_rewrite(storage, "/ord.txt", "changed")
        assert (
            await storage.write(entries=[Entry(path=Path("/ord.txt"), content="changed")], authority=SYSTEM)
        ).success is True
        ord_vers = await storage.versions(path=Path("/ord.txt"), authority=SYSTEM)
        assert all(
            row.accepted_as_version is None and "accepted_as_version" not in row.populated for row in ord_vers.rows
        )

    async def test_accept_body_classifies_unusable_targets_without_mutation(self, storage: DatabaseStorage) -> None:
        assert (await storage.mkdir(path=Path("/dir"), authority=SYSTEM)).success is True
        assert (await storage.write(entries=[Entry(path=Path("/gone.txt"), content="x")], authority=SYSTEM)).success
        assert (await storage.delete(path=Path("/gone.txt"), authority=SYSTEM)).success is True
        assert (await storage.write(entries=[Entry(path=Path("/mt.txt"), content="text")], authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/mb.bin"), data=b"\x00b")], authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/ut.txt"), content="text")], authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/ub.bin"), data=b"\x00b")], authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/rb.bin"), data=b"\x00b")], authority=SYSTEM)).success
        await plant_rendering(storage, "/rb.bin", "kept rendering")
        await plant_delete(storage, "/mt.txt", "content")
        await plant_delete(storage, "/mb.bin", "blobs")
        await plant_delete(storage, "/rb.bin", "blobs")
        await plant_null_hash(storage, "/ut.txt")
        await plant_null_hash(storage, "/ub.bin")

        tables = storage._host.tables

        async def snapshot() -> tuple[list[Any], list[Any], list[Any], list[Any]]:
            async with storage._host.session_factory() as session:
                return (
                    list((await session.execute(select(tables.entry).order_by(tables.entry.c.id))).all()),
                    list(
                        (
                            await session.execute(
                                select(tables.versions).order_by(
                                    tables.versions.c.entry_id, tables.versions.c.version_number
                                )
                            )
                        ).all()
                    ),
                    list((await session.execute(select(tables.content).order_by(tables.content.c.entry_id))).all()),
                    list((await session.execute(select(tables.blobs).order_by(tables.blobs.c.entry_id))).all()),
                )

        before = await snapshot()

        for missing_path in ("/absent.txt", "/gone.txt", f"{TRASH_ROOT}/gone.txt"):
            res = await storage.accept_body(path=Path(missing_path), authority=SYSTEM)
            assert res.success is False and [e.kind for e in res.errors] == [ErrorKind.not_found]

        dir_res = await storage.accept_body(path=Path("/dir"), authority=SYSTEM)
        assert dir_res.success is False and [e.kind for e in dir_res.errors] == [ErrorKind.wrong_kind]

        for path, reason in (
            ("/mt.txt", "missing"),
            ("/mb.bin", "missing"),
            ("/rb.bin", "missing"),
            ("/ut.txt", "unhashed"),
            ("/ub.bin", "unhashed"),
        ):
            res = await storage.accept_body(path=Path(path), authority=SYSTEM)
            assert res.success is False and res.rows == ()
            (err,) = res.errors
            assert (err.kind, err.severity, err.retryable, _data(err)["reason"]) == (
                ErrorKind.integrity,
                Severity.error,
                False,
                reason,
            )

        assert await snapshot() == before

    async def test_accept_body_never_substitutes_a_rivals_bytes(self, storage: DatabaseStorage) -> None:
        # 1. Raw body-only rival edit between prepare and commit -> conflict, zero mutation.
        await _seeded(storage, "/race.txt", "v1")
        await plant_rewrite(storage, "/race.txt", "body-A")

        async def rival_body() -> None:
            await plant_rewrite(storage, "/race.txt", "body-B")

        with seams.installed("accept_body:before-commit", rival_body):
            res = await storage.accept_body(path=Path("/race.txt"), authority=SYSTEM)
        assert res.success is False and res.rows == ()
        assert [(e.kind, e.path) for e in res.errors] == [(ErrorKind.conflict, Path("/race.txt"))]
        assert (await storage.stat(path=Path("/race.txt"))).one().version == 1

        # 2. VFS move / delete / recreate rival between prepare and commit -> conflict, zero mutation.
        await _seeded(storage, "/moved.txt", "v1")
        await plant_rewrite(storage, "/moved.txt", "damaged")

        async def rival_recreate() -> None:
            assert (await storage.delete(path=Path("/moved.txt"), authority=SYSTEM)).success
            assert (
                await storage.write(entries=[Entry(path=Path("/moved.txt"), content="fresh")], authority=SYSTEM)
            ).success

        with seams.installed("accept_body:before-commit", rival_recreate):
            res2 = await storage.accept_body(path=Path("/moved.txt"), authority=SYSTEM)
        assert res2.success is False and [e.kind for e in res2.errors] == [ErrorKind.conflict]
        assert (await storage.read(path=Path("/moved.txt"))).one().content == "fresh"

        # 3. Forced cancellation after history write before commit rolls back atomically.
        await _seeded(storage, "/cancel.txt", "v1")
        await plant_rewrite(storage, "/cancel.txt", "damaged")

        async def cancel_before_commit() -> None:
            raise asyncio.CancelledError

        with (
            seams.installed("accept_body:after-history", cancel_before_commit),
            pytest.raises(asyncio.CancelledError),
        ):
            await storage.accept_body(path=Path("/cancel.txt"), authority=SYSTEM)
        assert (await storage.stat(path=Path("/cancel.txt"))).one().version == 1
        assert [row.version for row in (await storage.versions(path=Path("/cancel.txt"))).rows] == [1]

        # 4. On multi-connection backends (SQLite file WAL, Postgres), a concurrent snapshot reader
        #    completes while accept_body's commit transaction is held open; on single-connection
        #    InMemoryStorage, accept_body still succeeds cleanly after the rolled-back attempt.
        if isinstance(storage, InMemoryStorage):
            ok = await storage.accept_body(path=Path("/cancel.txt"), authority=SYSTEM)
            assert ok.success is True and ok.one().version == 2
        else:
            reader_saw: list[tuple[str | None, int | None]] = []

            async def concurrent_reader() -> None:
                salvaged = await storage.read(path=Path("/cancel.txt"), verify=False)
                st = await storage.stat(path=Path("/cancel.txt"))
                reader_saw.append((salvaged.one().content, st.one().version))

            with seams.installed("accept_body:after-history", concurrent_reader):
                ok = await storage.accept_body(path=Path("/cancel.txt"), authority=SYSTEM)
            assert ok.success is True and ok.one().version == 2
            assert reader_saw == [("damaged", 1)]

    # -- replacing copy integrity (non-laundering) --------------------------

    async def test_replacing_copy_onto_damaged_occupant_archives_with_warning_never_unchanged(
        self, storage: DatabaseStorage
    ) -> None:
        # Apparent no-op: source and occupant share the same recorded content_hash, source, mime_type,
        # but occupant's stored body was tampered. Must NOT return unchanged; must archive with warning.
        recorded_hash = await _seeded(storage, "/src.txt", "good body")
        await _seeded(storage, "/dst.txt", "good body")
        await plant_rewrite(storage, "/dst.txt", PLANTED)
        copied = await storage.copy(operations=[ResolvedPair(Path("/src.txt"), Path("/dst.txt"))], replace=True)
        assert copied.success is True, copied.errors
        assert (copied.one().status, copied.one().version) == ("updated", 2)
        warnings = _integrity(copied)
        assert len(warnings) == 1 and warnings[0].severity == Severity.warning
        assert _data(warnings[0])["version"] == 1
        assert _data(warnings[0])["expected_hash"] == recorded_hash
        assert (await storage.read(path=Path("/dst.txt"))).one().content == "good body"
        archived = await storage.read(path=Path("/dst.txt"), version=1, verify=False)
        assert archived.success is True and archived.one().content == PLANTED

    async def test_replacing_copy_from_damaged_source_matching_healthy_occupant_hash(
        self, storage: DatabaseStorage
    ) -> None:
        # Source has recorded content_hash equal to healthy occupant's content_hash, but source body is tampered.
        recorded_hash = await _seeded(storage, "/src.txt", "good body")
        await _seeded(storage, "/dst.txt", "good body")
        await plant_rewrite(storage, "/src.txt", PLANTED)
        copied = await storage.copy(operations=[ResolvedPair(Path("/src.txt"), Path("/dst.txt"))], replace=True)
        assert copied.success is True, copied.errors
        assert (copied.one().status, copied.one().version) == ("updated", 2)
        # Healthy occupant body was archived at v1; live dst now carries damaged source without laundering.
        old = await storage.read(path=Path("/dst.txt"), version=1)
        assert old.success is True and old.one().content == "good body"
        (error,) = (await storage.read(path=Path("/dst.txt"))).errors
        assert (error.kind, _data(error)["expected_hash"]) == (ErrorKind.integrity, recorded_hash)
        # Same check when mime_type differs: still archives healthy occupant (compares actual source digest!).
        assert (
            await storage.write(entries=[Entry(path=Path("/src2.txt"), content="good body", mime_type="text/markdown")])
        ).success is True
        await _seeded(storage, "/dst2.txt", "good body")
        await plant_rewrite(storage, "/src2.txt", PLANTED)
        copied2 = await storage.copy(operations=[ResolvedPair(Path("/src2.txt"), Path("/dst2.txt"))], replace=True)
        assert copied2.success is True and copied2.one().status == "updated"
        assert [v.version for v in (await storage.versions(path=Path("/dst2.txt"))).rows] == [2, 1]
        assert (await storage.read(path=Path("/dst2.txt"), version=1)).one().content == "good body"

    async def test_replacing_copy_preserves_unhashed_missing_and_non_utf8_source_faults(
        self, storage: DatabaseStorage
    ) -> None:
        # 1. Unhashed source (content_hash=None) preserves None on dst entry without crashing vfs_versions NOT NULL.
        await _seeded(storage, "/u_src.txt", "unhashed body")
        await plant_null_hash(storage, "/u_src.txt")
        await _seeded(storage, "/u_dst.txt", "old body")
        res1 = await storage.copy(operations=[ResolvedPair(Path("/u_src.txt"), Path("/u_dst.txt"))], replace=True)
        assert res1.success is True and res1.one().content_hash is None
        assert (await storage.read(path=Path("/u_dst.txt"))).errors[0].kind == ErrorKind.integrity
        assert (await storage.read(path=Path("/u_dst.txt"), version=1)).one().content == "old body"
        # 2. Missing-body source leaves no body row on dst, archives healthy dst, and fails read with integrity.
        await _seeded(storage, "/m_src.txt", "vanished")
        await plant_delete(storage, "/m_src.txt", "content")
        await _seeded(storage, "/m_dst.txt", "kept")
        res2 = await storage.copy(operations=[ResolvedPair(Path("/m_src.txt"), Path("/m_dst.txt"))], replace=True)
        assert res2.success is True and res2.one().status == "updated"
        assert (await storage.read(path=Path("/m_dst.txt"))).errors[0].kind == ErrorKind.integrity
        assert (await storage.read(path=Path("/m_dst.txt"), version=1)).one().content == "kept"
        # 3. On SQLite (profile.content_bytes): non-UTF-8 raw octets in source vfs_content copy cleanly.
        if storage._host.profile.content_bytes:
            await _seeded(storage, "/raw_src.txt", "ascii")
            await _seeded(storage, "/raw_dst.txt", "old")
            raw_bytes = b"\xff\xfe\x00bad"
            content = storage._host.tables.content
            await _planted(
                storage,
                update(content).where(content.c.entry_id == _id_of(storage, "/raw_src.txt")).values(content=raw_bytes),
            )
            res3 = await storage.copy(
                operations=[ResolvedPair(Path("/raw_src.txt"), Path("/raw_dst.txt"))], replace=True
            )
            assert res3.success is True and res3.one().status == "updated"
            hist = await storage.versions(path=Path("/raw_dst.txt"))
            assert hist.success is True and (hist.rows[0].lines_added, hist.rows[0].lines_removed) == (None, None)

    # -- ranged integrity ----------------------------------------------------

    async def test_ranged_source_faults_match_the_whole_read(
        self, storage: DatabaseStorage, counts: dict[str, int]
    ) -> None:
        """Missing, unhashed, and complete-window mismatches match whole-read integrity at any range."""
        await _seeded(storage, "/ok.txt", "healthy body")
        await _seeded(storage, "/miss.txt", "gone")
        await plant_delete(storage, "/miss.txt", "content")
        await _seeded(storage, "/unh.txt", "no hash at all here")
        await plant_null_hash(storage, "/unh.txt")
        await _seeded(storage, "/both.txt", "gone and unhashed")
        await plant_delete(storage, "/both.txt", "content")
        await plant_null_hash(storage, "/both.txt")
        await _seeded(storage, "/empty.txt", "")
        await _seeded(storage, "/empty_miss.txt", "")
        await plant_delete(storage, "/empty_miss.txt", "content")
        assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00\x01\x02\x03")])).success
        await plant_rendering(storage, "/b.bin", "rendered text")
        await _seeded(storage, "/rot.txt", "good")
        await plant_rewrite(storage, "/rot.txt", "rotten")

        # Structural faults at tiny, zero, and past-end ranges: zero hashes, missing wins over unhashed.
        for span in (ByteRange(0, 1), ByteRange(0, 0), ByteRange(99, 4)):
            counts["hashes"] = 0
            r_miss = await storage.read(path=Path("/miss.txt"), range=span)
            assert r_miss.rows == () and _data(r_miss.errors[0])["reason"] == "missing"
            r_unh = await storage.read(path=Path("/unh.txt"), range=span)
            assert r_unh.rows == () and _data(r_unh.errors[0])["reason"] == "unhashed"
            r_both = await storage.read(path=Path("/both.txt"), range=span)
            assert r_both.rows == () and _data(r_both.errors[0])["reason"] == "missing"
            assert counts["hashes"] == 0

        # Salvage of unhashed proper partial keeps slice with warning and range_verified=False.
        salv_unh = await storage.read(path=Path("/unh.txt"), range=ByteRange(0, 2), verify=False)
        assert salv_unh.success and (salv_unh.one().content, salv_unh.one().range_verified) == ("no", False)
        assert [(e.kind, e.severity) for e in salv_unh.errors] == [(ErrorKind.integrity, Severity.warning)]

        # Present empty vs missing empty source.
        r_emp = await storage.read(path=Path("/empty.txt"), range=ByteRange(0, 0))
        assert r_emp.success and (r_emp.one().content, r_emp.one().range_verified) == ("", True)
        r_emp_miss = await storage.read(path=Path("/empty_miss.txt"), range=ByteRange(0, 0))
        assert r_emp_miss.rows == () and _data(r_emp_miss.errors[0])["reason"] == "missing"

        # Bytes rendering has no source digest -> range_verified=False.
        r_rend = await storage.read(path=Path("/b.bin"), range=ByteRange(0, 8))
        assert r_rend.success and r_rend.one().range_verified is False

        # Complete rewritten text refuses mismatch under verify=True and salvages under verify=False; good sibling kept.
        batch = await storage.read(paths=[Path("/ok.txt"), Path("/rot.txt")], range=ByteRange(0, 20))
        assert [str(r.path) for r in batch.rows] == ["/ok.txt"] and batch.rows[0].range_verified is True
        assert [(e.kind, e.path, _data(e)["reason"]) for e in batch.errors] == [
            (ErrorKind.integrity, "/rot.txt", "mismatch")
        ]
        salv_rot = await storage.read(path=Path("/rot.txt"), range=ByteRange(0, 20), verify=False)
        assert salv_rot.success and (salv_rot.one().content, salv_rot.one().range_verified) == ("rotten", False)
        assert [(e.kind, e.severity) for e in salv_rot.errors] == [(ErrorKind.integrity, Severity.warning)]

        # Trash-view path checks integrity identically.
        assert (await storage.delete(path=Path("/rot.txt"))).success
        tr_ref = await storage.read(path=Path(f"{TRASH_ROOT}/rot.txt"), range=ByteRange(0, 20))
        assert tr_ref.rows == () and _data(tr_ref.errors[0])["reason"] == "mismatch"

    async def test_a_ranged_read_proves_the_actual_end_before_hashing(
        self, storage: DatabaseStorage, counts: dict[str, int]
    ) -> None:
        """Completeness probe checks actual stored bytes, not metadata size_bytes."""
        await _seeded(storage, "/exact.txt", "abcd")
        await plant_rewrite(storage, "/exact.txt", "abXd")
        # Same length, different bytes: complete window proves end and refuses mismatch.
        assert (
            _data((await storage.read(path=Path("/exact.txt"), range=ByteRange(0, 4))).errors[0])["reason"]
            == "mismatch"
        )

        # Appended suffix behind unchanged size_bytes: (0, 4) raw data window does NOT end at 4 -> unverified, no hash!
        assert (await storage.write(entries=[Entry(path=Path("/grow.bin"), data=b"1234")])).success
        await plant_blob_rewrite(storage, "/grow.bin", b"12345678")
        counts["hashes"] = 0
        g_part = await storage.read(path=Path("/grow.bin"), columns=frozenset({"data"}), range=ByteRange(0, 4))
        assert g_part.success and (g_part.one().data, g_part.one().range_verified) == (b"1234", False)
        assert counts["hashes"] == 0
        # Reading full 8 bytes proves end and catches mismatch.
        g_full = await storage.read(path=Path("/grow.bin"), columns=frozenset({"data"}), range=ByteRange(0, 8))
        assert g_full.rows == () and _data(g_full.errors[0])["reason"] == "mismatch"

        # Shortened body behind unchanged size_bytes: (0, 4) covers actual end and catches mismatch.
        assert (await storage.write(entries=[Entry(path=Path("/shrink.bin"), data=b"12345678")])).success
        await plant_blob_rewrite(storage, "/shrink.bin", b"12")
        s_full = await storage.read(path=Path("/shrink.bin"), columns=frozenset({"data"}), range=ByteRange(0, 4))
        assert s_full.rows == () and _data(s_full.errors[0])["reason"] == "mismatch"

        # Single 4-byte emoji at (2, 1): lookaround [0, 6) contains whole file -> range_verified=True.
        await _seeded(storage, "/emoji.txt", "😀")
        em = (await storage.read(path=Path("/emoji.txt"), range=ByteRange(2, 1))).one()
        assert (em.content, em.range_start, em.range_length, em.range_verified) == ("😀", 0, 4, True)

        # Text lookaround covering whole 6-byte file while serving 2-byte subset -> range_verified=True.
        await _seeded(storage, "/short.txt", "abcdef")
        sh = (await storage.read(path=Path("/short.txt"), range=ByteRange(0, 3))).one()
        assert (sh.content, sh.range_verified) == ("abc", True)

        # (0, 0) on nonempty file -> proper partial (range_verified=False); on empty -> verified (True).
        nonemp_zero = (await storage.read(path=Path("/short.txt"), range=ByteRange(0, 0))).one()
        assert (nonemp_zero.content, nonemp_zero.range_verified) == ("", False)

        # Mutating byte outside proper prefix yields identical unverified slice under verify=True and verify=False.
        assert (await storage.write(entries=[Entry(path=Path("/pref.bin"), data=b"AAAA_BBBB")])).success
        await plant_blob_rewrite(storage, "/pref.bin", b"AAAA_XXXX")
        p_true = await storage.read(path=Path("/pref.bin"), columns=frozenset({"data"}), range=ByteRange(0, 4))
        p_false = await storage.read(
            path=Path("/pref.bin"), columns=frozenset({"data"}), range=ByteRange(0, 4), verify=False
        )
        assert p_true.success and p_false.success and p_true.errors == [] and p_false.errors == []
        assert p_true.one().data == b"AAAA" and p_true.one().range_verified is False
        assert p_false.one().data == b"AAAA" and p_false.one().range_verified is False

        # SQL_INT_MAX boundary does not overflow completeness probe.
        max_res = await storage.read(path=Path("/short.txt"), range=ByteRange(0, 2**31 - 1))
        assert max_res.success and max_res.one().range_verified is True

    async def test_ranged_confirmation_rechecks_admission_and_version(
        self, storage: DatabaseStorage, counts: dict[str, int]
    ) -> None:
        """Confirmation redrive rechecks repair, replace, and revoke; hidden/list targets leak nothing."""
        assert (await storage.mkdir(path=Path("/sec"), authority=SYSTEM)).success
        assert (await storage.set_posture(path=Path("/sec"), posture="none", authority=SYSTEM)).success
        await _seeded(storage, "/sec/secret.txt", "classified")
        assert (
            await storage.grant(path=Path("/sec/secret.txt"), principal="lister", level="list", authority=SYSTEM)
        ).success
        healthy_hidden = await storage.read(path=Path("/sec/secret.txt"), range=ByteRange(0, 20), authority=CAROL)
        healthy_listed = await storage.read(path=Path("/sec/secret.txt"), range=ByteRange(0, 20), authority=LISTER)

        await plant_delete(storage, "/sec/secret.txt", "content")
        counts["hashes"] = 0
        counts["hops"] = 0
        damaged_hidden = await storage.read(path=Path("/sec/secret.txt"), range=ByteRange(0, 20), authority=CAROL)
        damaged_listed = await storage.read(path=Path("/sec/secret.txt"), range=ByteRange(0, 20), authority=LISTER)
        assert counts["hashes"] == 0 and counts["hops"] == 0
        assert damaged_hidden.rows == () and damaged_hidden.errors == healthy_hidden.errors
        assert damaged_listed.rows == () and damaged_listed.errors == healthy_listed.errors
        assert [e.kind for e in damaged_hidden.errors] == [ErrorKind.not_found]
        assert [e.kind for e in damaged_listed.errors] == [ErrorKind.permission_denied]

        # Repair, replace, and revoke at read:before-confirm (skip single-connection InMemoryStorage).
        if not isinstance(storage, InMemoryStorage):
            # 1. Repair: healed body serves fresh verified slice.
            await _seeded(storage, "/heal.txt", "v1")
            await plant_rewrite(storage, "/heal.txt", "rotten")

            async def heal() -> None:
                seams.clear("read:before-confirm")
                assert (await storage.write(entries=[Entry(path=Path("/heal.txt"), content="healed")])).success

            with seams.installed("read:before-confirm", heal):
                healed = await storage.read(path=Path("/heal.txt"), range=ByteRange(0, 10))
            assert healed.success and healed.errors == []
            assert (healed.one().content, healed.one().range_verified) == ("healed", True)

            # 2. Replace with a new damaged version: confirmation settles on the new version/vid.
            await _seeded(storage, "/rep.txt", "v1")
            await plant_rewrite(storage, "/rep.txt", "bad1")

            async def replace_and_damage() -> None:
                seams.clear("read:before-confirm")
                assert (await storage.write(entries=[Entry(path=Path("/rep.txt"), content="v2")])).success
                await plant_rewrite(storage, "/rep.txt", "bad2")

            with seams.installed("read:before-confirm", replace_and_damage):
                replaced = await storage.read(path=Path("/rep.txt"), range=ByteRange(0, 10))
            assert replaced.rows == () and [e.kind for e in replaced.errors] == [ErrorKind.integrity]
            stat_v2 = (await storage.stat(path=Path("/rep.txt"))).one()
            assert _data(replaced.errors[0])["version"] == stat_v2.version == 2
            assert _data(replaced.errors[0])["vid"] == stat_v2.vid

            # 3. Revoke to hidden and downgrade to list at read:before-confirm.
            assert (await storage.mkdir(path=Path("/rev"), authority=SYSTEM)).success
            assert (await storage.set_posture(path=Path("/rev"), posture="none", authority=SYSTEM)).success
            await _seeded(storage, "/rev/a.txt", "secret-a")
            await _seeded(storage, "/rev/b.txt", "secret-b")
            assert (
                await storage.grant(path=Path("/rev/a.txt"), principal="carol", level="read", authority=SYSTEM)
            ).success
            assert (
                await storage.grant(path=Path("/rev/b.txt"), principal="carol", level="read", authority=SYSTEM)
            ).success
            await plant_rewrite(storage, "/rev/a.txt", "bad-a")
            await plant_rewrite(storage, "/rev/b.txt", "bad-b")

            async def revoke_hidden() -> None:
                seams.clear("read:before-confirm")
                assert (await storage.revoke(path=Path("/rev/a.txt"), principal="carol", authority=SYSTEM)).success

            with seams.installed("read:before-confirm", revoke_hidden):
                rev_a = await storage.read(path=Path("/rev/a.txt"), range=ByteRange(0, 20), authority=CAROL)
            assert rev_a.rows == () and [e.kind for e in rev_a.errors] == [ErrorKind.not_found]

            async def downgrade_list() -> None:
                seams.clear("read:before-confirm")
                assert (
                    await storage.grant(path=Path("/rev/b.txt"), principal="carol", level="list", authority=SYSTEM)
                ).success

            with seams.installed("read:before-confirm", downgrade_list):
                rev_b = await storage.read(path=Path("/rev/b.txt"), range=ByteRange(0, 20), authority=CAROL)
            assert rev_b.rows == () and [e.kind for e in rev_b.errors] == [ErrorKind.permission_denied]

    @pytest.mark.slow
    async def test_native_range_integrity_uses_the_declared_budgets(
        self, storage: DatabaseStorage, counts: dict[str, int], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Proper prefixes over 10k siblings obey SQL/bind/byte budgets and run zero digests; big reads offload once."""
        count = 10_000
        paths = [Path(f"/bulk/f{i:05d}.bin") for i in range(count)]
        assert (
            await storage.write(entries=[Entry(path=p, data=b"0123456789abcdef" * 4) for p in paths], parents=True)
        ).success

        seen_bytes = 0
        real_served = slicing.served_window

        def count_window(body: bytes) -> bytes:
            nonlocal seen_bytes
            seen_bytes += len(body)
            return real_served(body)

        monkeypatch.setattr(slicing, "served_window", count_window)
        max_params = 0

        def track_params(conn: Any, cursor: Any, stmt: str, parameters: Any, context: Any, executemany: bool) -> None:
            nonlocal max_params
            if not executemany and hasattr(parameters, "__len__"):
                max_params = max(max_params, len(parameters))

        expected_k = len(targets_with_ancestors(paths))
        sync_engine = storage._host.engine.sync_engine
        orig_profile = storage._host.profile
        event.listen(sync_engine, "before_cursor_execute", track_params)
        try:
            for reduced in (False, True):
                if reduced:
                    storage._host._profile = replace(orig_profile, in_list_budget=1_000)
                budget = storage._host.membership_budget
                expected_chunks = math.ceil(expected_k / budget)
                stmts = recorded(storage)
                seen_bytes = 0
                max_params = 0
                counts["hashes"] = 0
                counts["hops"] = 0
                res = await storage.read(paths=[*paths, paths[0]], columns=frozenset({"data"}), range=ByteRange(0, 8))
                assert res.success and len(res.rows) == count + 1
                assert all(r.range_verified is False for r in res.rows)
                assert counts["hashes"] == 0 and counts["hops"] == 0
                sliced_sql = [s for s in stmts if "substr" in s]
                assert len(sliced_sql) == expected_chunks
                assert max_params <= storage._host.parameter_budget
                assert seen_bytes == count * 8
        finally:
            storage._host._profile = orig_profile
            event.remove(sync_engine, "before_cursor_execute", track_params)

        # Complete body straddling MEASURE_OFFLOAD_BYTES offloads in a single hop.
        big_data = b"Z" * 120_000
        assert (await storage.write(entries=[Entry(path=Path("/big.bin"), data=big_data)])).success
        counts["hashes"] = 0
        counts["hops"] = 0
        big_res = await storage.read(path=Path("/big.bin"), columns=frozenset({"data"}), range=ByteRange(0, 130_000))
        assert big_res.success and big_res.one().range_verified is True
        assert counts["hashes"] == 1 and counts["hops"] == 1


# ---------------------------------------------------------------------------
# Planters: what an out-of-band writer with SQL credentials does
# ---------------------------------------------------------------------------


async def plant_rewrite(storage: DatabaseStorage, path: str, text: str) -> None:
    """Replace the text body of *path* and leave its recorded hash."""
    content = storage._host.tables.content
    await _planted(storage, update(content).where(content.c.entry_id == _id_of(storage, path)).values(content=text))


async def plant_blob_rewrite(storage: DatabaseStorage, path: str, data: bytes) -> None:
    """Replace the bytes body of *path* and leave its recorded hash."""
    blobs = storage._host.tables.blobs
    await _planted(storage, update(blobs).where(blobs.c.entry_id == _id_of(storage, path)).values(data=data))


async def plant_delete(storage: DatabaseStorage, path: str, table: str) -> None:
    """Delete the body row of *path* from *table*, ``content`` or ``blobs``."""
    body = getattr(storage._host.tables, table)
    await _planted(storage, delete(body).where(body.c.entry_id == _id_of(storage, path)))


async def plant_rendering(storage: DatabaseStorage, path: str, text: str) -> None:
    """Store *text* as the rendering of the bytes file *path*, as the renderer would."""
    tables = storage._host.tables
    entry, content = tables.entry, tables.content
    rendering = select(entry.c.entry_id, entry.c.created_at, literal(text)).where(entry.c.path == path)
    await _planted(storage, insert(content).from_select(["entry_id", "created_at", "content"], rendering))
    await _planted(storage, update(entry).where(entry.c.path == path).values(render_status="ok"))


async def plant_null_hash(storage: DatabaseStorage, path: str) -> None:
    """Strip the recorded hash from the row of *path*."""
    entry = storage._host.tables.entry
    await _planted(storage, update(entry).where(entry.c.path == path).values(content_hash=None))


async def plant_hash(storage: DatabaseStorage, path: str, content_hash: str) -> None:
    """Stamp the row of *path* with *content_hash*, as a writer that restamps a body does."""
    entry = storage._host.tables.entry
    await _planted(storage, update(entry).where(entry.c.path == path).values(content_hash=content_hash))


async def _planted(storage: DatabaseStorage, statement: Any) -> None:
    async with storage._host.session_factory() as session:
        await session.execute(statement)
        await session.commit()


def _id_of(storage: DatabaseStorage, path: str) -> Any:
    entry = storage._host.tables.entry
    return select(entry.c.entry_id).where(entry.c.path == path, entry.c.deleted_at.is_(None)).scalar_subquery()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _seeded(storage: DatabaseStorage, path: str, text: str, *, parents: bool = False) -> str:
    written = await storage.write(entries=[Entry(path=Path(path), content=text)], parents=parents)
    assert written.success is True
    return hashlib.sha256(text.encode()).hexdigest()


def _sha(body: str | bytes) -> str:
    return hashlib.sha256(body.encode() if isinstance(body, str) else body).hexdigest()


async def _assert_recorded(storage: DatabaseStorage, result: Rows[Change]) -> None:
    """Each returned file's hash and mask equal a stat of its path; a directory reports none."""
    for row in result.rows:
        (stat,) = (await storage.stat(path=row.path)).rows
        if row.kind == "directory":
            assert ("content_hash" in row.populated, row.content_hash) == (False, None)
        else:
            assert ("content_hash" in row.populated, row.content_hash) == (True, stat.content_hash)
            assert (row.version, row.vid) == (stat.version, stat.vid)


def _body_statements(statements: list[str]) -> int:
    """The selects that name a body table: the planters' own writes are left out."""
    return sum(
        1 for sql in statements if sql.lstrip().startswith("SELECT") and ("vfs_content" in sql or "vfs_blobs" in sql)
    )


def _integrity(result: Outcome) -> list[ResultError]:
    return [error for error in result.errors if error.kind == ErrorKind.integrity]


def _data(error: ResultError) -> Mapping[str, Any]:
    assert error.data is not None
    return error.data


def _kinds(result: Outcome) -> list[ErrorKind | str]:
    return [error.kind for error in result.errors]


def _answer(result: Outcome) -> tuple[ErrorKind | str, str, object]:
    (error,) = result.errors
    return error.kind, error.message, error.data
