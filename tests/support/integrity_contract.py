"""The integrity contract: a read refuses a body that fails its recorded hash, and every other verb works on it.

Mixed into each conformance subclass beside the storage, grants, cursor
and vid contracts. Its planters damage a row as an out-of-band writer
with SQL credentials would: Core statements through the backend's own
tables and session, committed outside any verb, so each leg's schema is
followed. A test counts statements, hashes and hops, never time.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import delete, insert, literal, select, update

from tests.support.statements import recorded
from vfs import offload as offload_module
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import TRASH_ROOT, Path
from vfs.results import ErrorKind, Severity
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import integrity as integrity_module
from vfs.storage.backends.database import seams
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

    # -- non-laundering writes (Spec 05) ------------------------------------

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

        # Unhashed copy keeps content_hash=None on vfs_entries so reading the copy still reports unhashed.
        u_copy = await storage.copy(operations=[ResolvedPair(Path("/u.txt"), Path("/u-copy.txt"))])
        assert u_copy.success is True and u_copy.one().content_hash is None
        (u_err,) = (await storage.read(path=Path("/u-copy.txt"))).errors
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
        await _seeded(storage, "/f.txt", "body")
        await plant_rewrite(storage, "/f.txt", PLANTED)
        result = await storage.grep(pattern="planted", allow_scan=True)
        assert [row.path for row in result.rows] == ["/f.txt"]
        assert (_integrity(result), counts["hashes"]) == ([], 0)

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
