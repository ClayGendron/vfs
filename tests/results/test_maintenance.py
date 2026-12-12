"""The answer of an index pass: typed reports of what it rendered and embedded, and no untyped extra."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from vfs import (
    AsyncVirtualFileSystem,
    EmbeddingReport,
    InMemoryStorage,
    Maintenance,
    RenderingReport,
    RetentionReport,
)
from vfs.authority import Authority
from vfs.results import ANSWERS, ErrorKind, Outcome, Rows, Severity, classified, refused

_SYSTEM = Authority.system()


async def test_rebuild_and_refresh_answer_typed_reports_and_no_extra() -> None:
    """Breaks if an index pass carries its counts as an untyped extra again, or answers rows."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.write(path="/a.md", content="alpha beta\n", authority=_SYSTEM)).success
    for op, pass_ in (("rebuild", storage.rebuild), ("refresh", storage.refresh)):
        done = await pass_()
        assert ANSWERS[op] is Maintenance, op
        assert type(done) is Maintenance, op
        assert done.success, (op, done.error_message)
        assert done.ops == (op,) and done.model_extra == {}, op
        assert not isinstance(done, Rows) and not hasattr(done, "rows"), op
        assert done.rendering is None or type(done.rendering) is RenderingReport, op
        assert done.embedding is None or type(done.embedding) is EmbeddingReport, op
        assert (type(done.retention) is RetentionReport) if op == "rebuild" else (done.retention is None), op
    rebuilt = await storage.rebuild()
    assert type(rebuilt.embedding) is EmbeddingReport
    assert rebuilt.embedding.model != "" and rebuilt.embedding.unembedded == 0
    assert type(rebuilt.retention) is RetentionReport


def test_a_maintenance_answer_holds_three_reports_and_survives_the_payload() -> None:
    """Breaks if a report loses a count on the wire, or a pass that touched nothing reads as zeros."""
    assert set(Maintenance.model_fields) - set(Outcome.model_fields) == {"rendering", "embedding", "retention"}
    assert set(RenderingReport.model_fields) == {"rendered", "empty", "unsupported", "failed", "cached", "unrendered"}
    assert set(EmbeddingReport.model_fields) == {
        "model",
        "embedded",
        "cached",
        "tokens",
        "requests",
        "truncated",
        "unembedded",
        "refused",
    }
    assert set(RetentionReport.model_fields) == {"destroyed", "orphans_reclaimed", "history_removed", "ran_at"}
    ran_at = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
    done = Maintenance(
        ops=("rebuild",),
        rendering=RenderingReport(rendered=2, cached=1),
        embedding=EmbeddingReport(model="m@8", embedded=3, tokens=40, requests=1),
        retention=RetentionReport(destroyed=4, orphans_reclaimed=1, history_removed=12, ran_at=ran_at),
    )
    back = Maintenance.from_payload(done.to_payload(), strict=True)
    assert back == done and back.model_extra == {}
    empty = refused("rebuild", classified(ErrorKind.unavailable, detail="held"))
    assert type(empty) is Maintenance and (empty.rendering, empty.embedding, empty.retention, empty.success) == (
        None,
        None,
        None,
        False,
    )


def test_a_maintenance_answer_has_no_merge() -> None:
    """Guards: two passes merged into one whose reports are silently gone."""
    done = Maintenance(ops=("rebuild",), embedding=EmbeddingReport(model="m@8", embedded=3))
    for merge in (Maintenance.merge, Maintenance.merge_branches):
        with pytest.raises(TypeError, match="a Maintenance is not merged: an index pass runs on one storage"):
            merge([done, done])
    with pytest.raises(TypeError, match="a Maintenance is not merged"):
        Maintenance.merge([], op="rebuild")


def test_a_payload_quarantines_a_bad_report_and_keeps_the_other() -> None:
    """Breaks if one malformed report from a peer drops the other, or passes without a warning."""
    embedding = EmbeddingReport(model="m@8", embedded=3)
    payload = Maintenance(ops=("rebuild",), embedding=embedding).to_payload()
    payload["rendering"] = {"rendered": "some"}
    back = Maintenance.from_payload(payload)
    assert type(back) is Maintenance and back.success is True and back.model_extra == {}
    assert (back.rendering, back.embedding, back.retention) == (None, embedding, None)
    assert [(e.kind, e.severity, e.message) for e in back.errors] == [
        (ErrorKind.internal, Severity.warning, "Quarantined malformed rendering report from peer payload"),
    ]
    payload["rendering"], payload["embedding"] = {"rendered": 2}, {"embedded": 3}
    back = Maintenance.from_payload(payload)
    assert (back.rendering, back.embedding) == (RenderingReport(rendered=2), None)
    assert [e.message for e in back.errors] == ["Quarantined malformed embedding report from peer payload"]
    payload["rendering"], payload["embedding"], payload["retention"] = None, None, {"destroyed": "bad"}
    back = Maintenance.from_payload(payload)
    assert back.retention is None
    assert [e.message for e in back.errors] == ["Quarantined malformed retention report from peer payload"]
    bare = Maintenance.from_payload({"ops": ["refresh"]})
    assert (bare.rendering, bare.embedding, bare.retention, bare.errors) == (None, None, None, [])


async def test_the_methods_that_answer_nothing_of_their_own_answer_the_bare_envelope() -> None:
    """Breaks if ``install_extensions`` or ``holds`` answers rows: each says only whether it failed."""
    storage = InMemoryStorage()
    installed = await storage.install_extensions()
    assert ANSWERS["install_extensions"] is Outcome and ANSWERS["holds"] is Outcome
    assert type(installed) is Outcome and installed.model_extra == {}
    assert not hasattr(installed, "rows")
