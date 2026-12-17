"""``search`` through the router: each head of the root is one more answerer, and a tool's manual is a hit."""

from __future__ import annotations

import asyncio
import logging
import re
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, cast

import pytest

from tests.support.server_schemas import server_storage
from tests.support.statements import recorded
from vfs import (
    AsyncVirtualFileSystem,
    Authority,
    DatabaseStorage,
    Decision,
    InMemoryStorage,
    Principal,
    SearchStep,
    SQLiteStorage,
    policy,
    tool,
)
from vfs import catalogue as catalogue_module
from vfs import manual_search as manual_search_module
from vfs.embedding.provider import Embedded
from vfs.manual_search import EMBEDDER_SILENT, ManualVectors
from vfs.paths import Path
from vfs.rerank import fanout_depth
from vfs.results import ErrorKind, Ranking, Severity
from vfs.tools import shipped_words

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Sequence
    from pathlib import Path as FsPath

    from vfs.ops import Op
    from vfs.storage.grants import GrantLevel

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
ANON = Authority.anonymous()
HEADS_OUT = ("/bin/**", "/mcp/**")
MANUALS = len(shipped_words()) - 1
"""The shipped words' manuals, each sent to the embedder once: ``trav`` and ``traverse`` share one."""
ENGINES = [pytest.param("sqlite", id="sqlite"), pytest.param("postgres", marks=pytest.mark.postgres, id="postgres")]


class Scripted:
    """An embedding provider whose vectors are named by a word the text holds, and whose calls are counted."""

    model_id = "test/scripted@3"
    dimension = 3
    max_input_tokens: int | None = None
    max_batch_inputs = 64
    max_batch_tokens: int | None = None

    def __init__(self, table: dict[str, list[float]] | None = None, default: Sequence[float] = (0.0, 0.0, 1.0)) -> None:
        self.table = table or {}
        self.default = list(default)
        self.queries: list[str] = []
        self.documents: list[str] = []
        self.hold: asyncio.Event | None = None
        self.query_hold: asyncio.Event | None = None
        self.fail = False
        self.query_fails = False
        self.queries_cancelled = 0

    def estimate_tokens(self, text: str) -> int:
        return max(1, len(text) // 4)

    async def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        if self.query_hold is not None:
            try:
                await self.query_hold.wait()
            except asyncio.CancelledError:
                self.queries_cancelled += 1
                raise
        if self.query_fails:
            raise RuntimeError("the query embedder is down")
        return self._vector(text)

    async def embed_documents(self, texts: Sequence[str]) -> Embedded:
        self.documents.extend(texts)
        if self.hold is not None:
            await self.hold.wait()
        if self.fail:
            raise RuntimeError("the embedder is down: " + texts[0])
        return Embedded([self._vector(text) for text in texts], 0)

    def _vector(self, text: str) -> list[float]:
        return next((vector for word, vector in self.table.items() if word in text), self.default)


class _NoSearch(InMemoryStorage):
    """A root storage that does not declare ``search``, as a storage on the generic floor does not."""

    def capabilities(self) -> frozenset[Op]:
        return frozenset(super().capabilities()) - {"search"}


def _tool(name: str, doc: str) -> Any:
    @tool(name=name)
    def _fn(text: str) -> str:
        return text

    _fn.function.__doc__ = doc
    return _fn


def _vectors(fs: AsyncVirtualFileSystem) -> ManualVectors:
    vectors = fs._tool_vectors
    assert vectors is not None
    return vectors


async def _embedded(fs: AsyncVirtualFileSystem) -> None:
    """Search once so the task that embeds the manuals starts, and wait for it."""
    await fs.search("warm", paths=["/bin"], authority=SYSTEM)
    await _vectors(fs).settled()


def _paths(result: Ranking) -> list[str]:
    return [str(path) for path in result.paths]


def _tools(result: Ranking) -> list[str]:
    return [path for path in _paths(result) if path.startswith(("/bin/", "/mcp/"))]


def _count_rungs(monkeypatch: pytest.MonkeyPatch, storage: Any) -> list[int]:
    asked: list[int] = []
    real = storage.rungs_at

    async def counted(*, paths: Sequence[Path], authority: Authority) -> Any:
        asked.append(len(paths))
        return await real(paths=paths, authority=authority)

    monkeypatch.setattr(storage, "rungs_at", counted)
    return asked


@asynccontextmanager
async def _engine(name: str, tmp_path: FsPath, **kwargs: Any) -> AsyncGenerator[tuple[AsyncVirtualFileSystem, Any]]:
    if name == "sqlite":
        storage: DatabaseStorage = SQLiteStorage(path=tmp_path / "search.db")
        fs = AsyncVirtualFileSystem(storage=storage, **kwargs)
        try:
            yield fs, storage
        finally:
            await fs.close()
        return
    async with server_storage("VFS_TEST_POSTGRES_URL") as server:
        fs = AsyncVirtualFileSystem(storage=server, **kwargs)
        try:
            yield fs, server
        finally:
            await fs.close()


# ---------------------------------------------------------------------------
# Who answers
# ---------------------------------------------------------------------------


async def test_a_search_with_no_path_ranks_a_tool_beside_a_file() -> None:
    fs = AsyncVirtualFileSystem(tool_vectors=False)
    assert (await fs.write(path="/email.md", content="how to send an email to the team")).success
    fs.add_tool(_tool("send_email", "Send an email to a person."))
    result = await fs.search("send an email")
    assert result.success is True
    assert "/email.md" in _paths(result)
    assert "/bin/send_email" in _paths(result)
    hit = next(row for row in result.rows if row.path == "/bin/send_email")
    manual = fs._catalogue.entries["send_email"].manual
    (region,) = hit.regions
    assert (region.start, region.content) == (1, manual)
    assert (hit.kind, hit.source, hit.mime_type, hit.size_bytes) == ("file", "text", "text/plain", len(manual.encode()))
    assert hit.executable is True
    assert hit.content_hash is None
    own = await fs.search("send an email", globs_not=HEADS_OUT)
    file_hit = next(row for row in result.rows if row.path == "/email.md")
    (own_hit,) = own.rows
    assert [r.content for r in file_hit.regions] == [r.content for r in own_hit.regions]
    assert result.legs is not None and result.legs["merge"]["mounts"] == ["/", "/bin"]
    await fs.close()


async def test_which_roots_reach_a_head(monkeypatch: pytest.MonkeyPatch) -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage, tool_vectors=False)
    assert (await fs.mkdir("/docs")).success
    assert (await fs.write(path="/docs/a.md", content="send word")).success
    fs.add_tool(_tool("send_email", "Send an email."))
    asked = _count_rungs(monkeypatch, storage)
    for roots, reached in [
        (None, True),
        (["/"], True),
        (["/bin"], True),
        (["/bin/send_email"], True),
        (["/mcp"], False),
        (["/docs"], False),
    ]:
        before = len(asked)
        result = await fs.search("send an email", paths=roots, authority=ANN)
        assert result.success is True, roots
        assert ("/bin/send_email" in _paths(result)) is reached, roots
        if roots == ["/docs"]:
            assert len(asked) == before
    await fs.close()


async def test_a_head_answers_no_search_the_root_would_not_be_asked() -> None:
    @policy
    async def no_search(_step: SearchStep) -> Decision:
        return Decision.deny("no search here")

    fs = AsyncVirtualFileSystem(tool_vectors=False, policies=[no_search])
    fs.add_tool(_tool("send_email", "Send an email."))
    for roots in (None, ["/bin"]):
        result = await fs.search("send an email", paths=roots)
        assert result.success is False
        assert _tools(result) == []
    await fs.close()
    masked = AsyncVirtualFileSystem(storage=_NoSearch(), tool_vectors=False)
    masked.add_tool(_tool("send_email", "Send an email."))
    result = await masked.search("send an email")
    assert _tools(result) == []
    await masked.close()


# ---------------------------------------------------------------------------
# Rights
# ---------------------------------------------------------------------------


async def _leak_world(tmp_path: FsPath, hidden: GrantLevel | None, name: str) -> tuple[AsyncVirtualFileSystem, Any]:
    storage = SQLiteStorage(path=tmp_path / f"{name}.db")
    fs = AsyncVirtualFileSystem(storage=storage, tool_embedder=Scripted({"zorble": [1.0, 0.0, 0.0]}))
    assert (await fs.write(path="/note.md", content="a zorble widget note", authority=SYSTEM)).success
    fs.add_tool(_tool("alpha", "alpha - zorble widget maker"))
    fs.add_tool(_tool("gamma", "gamma - widget polisher"))
    if hidden is not None:
        fs.add_tool(_tool("hidden", "hidden - zorble zorble zorble widget"))
    assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success
    assert (await fs.grant("/bin/alpha", "ann", "read", authority=SYSTEM)).success
    assert (await fs.grant("/bin/gamma", "ann", "read", authority=SYSTEM)).success
    if hidden is not None and hidden != "none":
        assert (await fs.grant("/bin/hidden", "ann", hidden, authority=SYSTEM)).success
    await _embedded(fs)
    return fs, storage


@pytest.mark.parametrize("hidden", ["none", "list"])
async def test_a_tool_the_caller_cannot_read_changes_nothing(tmp_path: FsPath, hidden: GrantLevel) -> None:
    with_hidden, store_with = await _leak_world(tmp_path, hidden, "with")
    without, store_without = await _leak_world(tmp_path, None, "without")
    for roots in (None, ["/bin"]):
        rec_with, rec_without = recorded(store_with), recorded(store_without)
        seen = await with_hidden.search("zorble widget", paths=roots, authority=ANN)
        plain = await without.search("zorble widget", paths=roots, authority=ANN)
        assert seen.success is True
        assert "/bin/alpha" in _paths(seen)
        assert [(row.path, row.score, row.regions) for row in seen.rows] == [
            (row.path, row.score, row.regions) for row in plain.rows
        ]
        assert seen.errors == plain.errors
        assert seen.legs == plain.legs
        assert len(rec_with.verbs()) == len(rec_without.verbs())
    await with_hidden.close()
    await without.close()


async def test_a_shipped_words_manual_is_ranked_by_the_posture() -> None:
    fs = AsyncVirtualFileSystem(tool_vectors=False)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    for who in (ANN, ANON):
        assert _tools(await fs.search("count words lines bytes", authority=who)) == []
    assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
    for who in (ANN, ANON):
        assert "/bin/wc" in _paths(await fs.search("count words lines bytes", authority=who))
    await fs.close()


async def test_a_failed_rights_question_is_the_heads_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage, tool_vectors=False)
    assert (await fs.write(path="/email.md", content="send an email")).success
    fs.add_tool(_tool("send_email", "Send an email."))

    async def broken(**_kwargs: Any) -> Any:
        raise RuntimeError("the grants table is gone")

    monkeypatch.setattr(storage, "rungs_at", broken)
    scoped = await fs.search("send an email", paths=["/bin"], authority=ANN)
    assert scoped.success is False
    assert [error.kind for error in scoped.errors] == [ErrorKind.unavailable]
    unscoped = await fs.search("send an email", authority=ANN)
    assert unscoped.success is True
    assert _paths(unscoped) == ["/email.md"]
    assert [(error.kind, error.severity) for error in unscoped.errors] == [(ErrorKind.unavailable, Severity.warning)]
    await fs.close()


async def test_a_head_never_makes_a_storage_that_failed_a_warning(tmp_path: FsPath) -> None:
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp_path}/no/such/directory/x.sqlite")
    fs = AsyncVirtualFileSystem(storage=storage, tool_vectors=False)
    try:
        answer = await fs.search("count words lines bytes", authority=Authority.system())
        assert answer.success is False
        assert [(error.kind, error.severity) for error in answer.errors] == [(ErrorKind.unavailable, Severity.error)]
        assert "/bin/wc" in _paths(answer)
    finally:
        await fs.close()


# ---------------------------------------------------------------------------
# The answer
# ---------------------------------------------------------------------------


async def test_the_files_keep_their_storages_order() -> None:
    fs = AsyncVirtualFileSystem(tool_vectors=False)
    for index, body in enumerate(["send send email", "an email", "send it", "email the send email send"]):
        assert (await fs.write(path=f"/f{index}.md", content=body)).success
    own = _paths(await fs.search("send an email", limit=10, globs_not=HEADS_OUT))
    plain = _paths(await fs.search("send an email", limit=10))
    fs.add_tool(_tool("send_email", "Send an email to a person."))
    merged = _paths(await fs.search("send an email", limit=10))
    for answer in (plain, merged):
        files = [path for path in answer if not path.startswith("/bin/")]
        assert files == own[: len(files)]
    await fs.close()


async def test_a_sole_head_answers_its_own_order_and_scores() -> None:
    fs = AsyncVirtualFileSystem(tool_vectors=False)
    fs.add_tool(_tool("send_email", "Send an email; send it now."))
    fs.add_tool(_tool("send_fax", "Send a fax."))
    result = await fs.search("send an email", paths=["/bin"], limit=2)
    assert result.success is True
    assert result.legs is not None and "merge" not in result.legs
    assert _paths(result) == ["/bin/send_email", "/bin/send_fax"]
    assert [row.score for row in result.rows] == sorted((row.score for row in result.rows), reverse=True)
    assert result.rows[0].score == 1.0
    assert result.legs["lexical"]["hits"] >= 2
    await fs.close()


async def test_an_unscoped_search_beside_the_shipped_words_is_a_merge(monkeypatch: pytest.MonkeyPatch) -> None:
    embedder = Scripted()
    storage = InMemoryStorage(embedder=embedder)
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.mkdir("/docs")).success
    assert (await fs.write(path="/docs/a.md", content="count the words of a file")).success
    limits: list[int] = []
    real = storage.search

    async def counted(**kwargs: Any) -> Any:
        limits.append(kwargs["limit"])
        return await real(**kwargs)

    monkeypatch.setattr(storage, "search", counted)
    first = await fs.search("count words", limit=5)
    assert len(embedder.queries) == 1
    await _vectors(fs).settled()
    assert len(set(embedder.documents)) == len(embedder.documents) == MANUALS
    second = await fs.search("words count", limit=5)
    assert second.legs is not None and "merge" in second.legs
    assert limits[-1] == fanout_depth(5)
    assert embedder.queries[1:] == ["words count", "words count"]
    assert first.success is True
    scoped = await fs.search("words of a file", paths=["/docs"], limit=5)
    assert len(embedder.queries) == 4
    assert scoped.legs is not None and "merge" not in scoped.legs
    await fs.close()


async def test_a_searchs_filters_judge_a_tool_by_its_path(monkeypatch: pytest.MonkeyPatch) -> None:
    embedder = Scripted()
    storage = InMemoryStorage(embedder=embedder)
    fs = AsyncVirtualFileSystem(storage=storage)
    for index in range(3):
        assert (await fs.write(path=f"/w{index}.md", content="count words " * (index + 1))).success
    fs.add_tool(_tool("words_tool", "count words of things"))
    await _embedded(fs)
    asked = _count_rungs(monkeypatch, storage)
    assert _tools(await fs.search("count words", ext=(".md",), authority=ANN)) == []
    before = len(asked)
    no_bin = await fs.search("count words", globs_not=("/bin/**",), authority=ANN)
    assert _tools(no_bin) == []
    assert len(asked) == before
    queries = len(embedder.queries)
    files = await fs.search("words counted", globs_not=HEADS_OUT, authority=ANN)
    assert len(embedder.queries) == queries + 1
    own = await fs.search("words counted", paths=["/"], globs_not=HEADS_OUT, authority=ANN)
    assert files.legs is not None and "merge" not in files.legs
    assert _paths(files) == _paths(own)
    kept = await fs.search("count words", globs=("/bin/w*",), authority=ANN)
    assert "/bin/wc" in _tools(kept)
    assert all(path.startswith("/bin/w") for path in _tools(kept))
    only_wc = await fs.search("count words", globs=("/bin/wc",), authority=ANN)
    assert _tools(only_wc) == ["/bin/wc"]
    narrow = await fs.search("count words", paths=["/bin"], columns=frozenset({"size_bytes"}), authority=ANN)
    assert narrow.rows and all("mime_type" not in row.populated for row in narrow.rows)
    assert all(row.size_bytes is not None for row in narrow.rows)
    await fs.close()


async def test_a_wall_while_the_filters_are_judged_is_one_truncation(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem(tool_vectors=False)
    monkeypatch.setattr(catalogue_module, "WALL_TIME_BUDGET", 0.0)
    result = await fs.search("count words", paths=["/bin"], globs=("/bin/w*",))
    assert result.success is True
    assert [(error.kind, error.severity) for error in result.errors] == [(ErrorKind.truncated, Severity.warning)]
    assert "narrow the globs" in result.errors[0].message
    await fs.close()


async def test_a_tool_that_matches_by_meaning_alone_follows_the_rows_that_share_a_word() -> None:
    table = {"alpha": [0.0, 1.0, 0.0], "gamma": [0.0, 1.0, 0.0], "beta": [1.0, 0.0, 0.0], "zorble": [1.0, 0.0, 0.0]}
    fs = AsyncVirtualFileSystem(tool_embedder=Scripted(table, default=(-1.0, 0.0, 0.0)))
    assert (await fs.write(path="/note.md", content="one zorble")).success
    fs.add_tool(_tool("alpha", "alpha - zorble zorble zorble widget"))
    fs.add_tool(_tool("gamma", "gamma - one zorble among many other words that make it long and longer still"))
    fs.add_tool(_tool("beta", "beta - dispatches correspondence"))
    await _embedded(fs)
    scoped = await fs.search("zorble widget", paths=["/bin"], limit=3)
    assert _paths(scoped) == ["/bin/alpha", "/bin/beta", "/bin/gamma"]
    merged = _paths(await fs.search("zorble widget", limit=10))
    assert merged.index("/bin/alpha") < merged.index("/note.md") < merged.index("/bin/beta")
    assert merged.index("/bin/gamma") < merged.index("/bin/beta")
    await fs.close()


# ---------------------------------------------------------------------------
# The vector leg
# ---------------------------------------------------------------------------


async def test_no_search_awaits_an_embedding_of_a_manual() -> None:
    embedder = Scripted()
    embedder.hold = asyncio.Event()
    fs = AsyncVirtualFileSystem(tool_embedder=embedder)
    fs.add_tool(_tool("send_email", "Send an email."))
    first = await fs.search("send an email", paths=["/bin"])
    assert "/bin/send_email" in _paths(first)
    assert first.legs is not None and first.legs["vector"]["hits"] is None
    assert first.legs["vector"]["unembedded"] == len(shipped_words()) + 1
    again = await fs.search("send an email", paths=["/bin"])
    assert again.legs is not None and again.legs["vector"]["unembedded"] == len(shipped_words()) + 1
    embedder.hold.set()
    await _vectors(fs).settled()
    after = await fs.search("send an email", paths=["/bin"])
    assert after.legs is not None and after.legs["vector"]["hits"] is not None
    assert after.legs["vector"]["unembedded"] == 0
    await fs.close()


async def test_a_manual_is_embedded_once_by_its_text() -> None:
    embedder = Scripted()
    fs = AsyncVirtualFileSystem(tool_embedder=embedder)
    fs.add_tool(_tool("send_email", "Send an email."))
    await _embedded(fs)
    traverse = fs._catalogue.entries["traverse"].facts.region
    assert embedder.documents.count(traverse) == 1
    held = len(_vectors(fs))
    await fs.remove_tool("send_email")
    fs.add_tool(_tool("send_email", "Send an email."))
    sent = len(embedder.documents)
    await _embedded(fs)
    assert len(embedder.documents) == sent
    await fs.remove_tool("send_email")
    await _embedded(fs)
    assert len(_vectors(fs)) == held - 1
    fs.add_tool(_tool("send_fax", "Send a fax."))
    await _vectors(fs).settled()
    assert embedder.documents[-1] == fs._catalogue.entries["send_fax"].facts.region
    await fs.close()


async def test_a_provider_that_fails_is_tried_again_after_its_instant(caplog: pytest.LogCaptureFixture) -> None:
    now = [100.0]
    embedder = Scripted()
    embedder.fail = True
    fs = AsyncVirtualFileSystem(tool_embedder=embedder)
    fs._tool_vectors = ManualVectors(embedder, clock=lambda: now[0])
    fs.add_tool(_tool("send_email", "Send an email."))
    with caplog.at_level(logging.WARNING, logger="vfs.manual_search"):
        await _embedded(fs)
        batches = len(embedder.documents)
        await _embedded(fs)
        assert len(embedder.documents) == batches
        now[0] += 0.25
        await _embedded(fs)
        assert len(embedder.documents) == 2 * batches
        now[0] += 0.25
        await _embedded(fs)
        assert len(embedder.documents) == 2 * batches
        now[0] += 0.25
        embedder.fail = False
        await _embedded(fs)
    warnings = [record for record in caplog.records if record.name == "vfs.manual_search"]
    assert len(warnings) == 1
    assert "Send an email" not in warnings[0].getMessage()
    assert "RuntimeError" in warnings[0].getMessage()
    assert len(_vectors(fs)) == MANUALS + 1
    await fs.close()


@pytest.mark.parametrize("how", ["raises", "past the wall"])
async def test_a_query_the_embedder_does_not_answer_is_ranked_by_words(
    monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    embedder = Scripted()
    fs = AsyncVirtualFileSystem(tool_embedder=embedder)
    assert (await fs.write(path="/email.md", content="send an email")).success
    fs.add_tool(_tool("send_email", "Send an email."))
    await _embedded(fs)
    if how == "raises":
        embedder.query_fails = True
    else:
        embedder.query_hold = asyncio.Event()
        monkeypatch.setattr(manual_search_module.vfs_deadline, "WALL_TIME_BUDGET", 0.01)
    result = await fs.search("send an email")
    assert result.success is True
    assert {"/email.md", "/bin/send_email"} <= set(_paths(result))
    silent = [error for error in result.errors if EMBEDDER_SILENT in error.message]
    assert len(silent) == 1
    assert (silent[0].kind, silent[0].severity) == (ErrorKind.unavailable, Severity.warning)
    await fs.close()


async def test_a_cancelled_search_leaves_no_query_embedding_running() -> None:
    embedder = Scripted()
    fs = AsyncVirtualFileSystem(tool_embedder=embedder)
    fs.add_tool(_tool("send_email", "Send an email."))
    await _embedded(fs)
    embedder.query_hold = asyncio.Event()
    search = asyncio.create_task(fs.search("send an email", authority=ANN))
    for _turn in range(500):
        if embedder.queries:
            break
        await asyncio.sleep(0.01)
    assert embedder.queries == ["send an email"]
    search.cancel()
    with pytest.raises(asyncio.CancelledError):
        await search
    for _turn in range(500):
        if embedder.queries_cancelled:
            break
        await asyncio.sleep(0.01)
    assert embedder.queries_cancelled == 1
    await fs.close()


async def test_tool_vectors_false_embeds_nothing() -> None:
    embedder = Scripted()
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(embedder=embedder), tool_vectors=False)
    fs.add_tool(_tool("send_email", "Send an email."))
    result = await fs.search("send an email", paths=["/bin"])
    assert _paths(result)[0] == "/bin/send_email"
    assert result.legs is not None and result.legs["vector"] is None
    assert embedder.documents == embedder.queries == []
    assert fs._tool_vectors is None
    with pytest.raises(TypeError, match="tool_vectors"):
        AsyncVirtualFileSystem(tool_vectors=cast("Any", 1))
    with pytest.raises(TypeError, match="tool_embedder"):
        AsyncVirtualFileSystem(tool_embedder=cast("Any", "openai"))
    await fs.close()


async def test_the_root_storages_embedder_is_taken_where_none_is_given() -> None:
    embedder = Scripted()
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(embedder=embedder))
    assert _vectors(fs).provider is embedder
    given = Scripted()
    other = AsyncVirtualFileSystem(storage=InMemoryStorage(embedder=embedder), tool_embedder=given)
    assert _vectors(other).provider is given
    await fs.close()
    await other.close()


# ---------------------------------------------------------------------------
# Grep and glob, and the scale of one search
# ---------------------------------------------------------------------------


async def test_grep_and_glob_with_no_path_read_no_manual(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem(tool_vectors=False)
    fs.add_tool(_tool("send_email", "Send an email."))
    read: list[str] = []
    real_match = catalogue_module.match_texts

    def spied(*args: Any, **kwargs: Any) -> Any:
        read.append("matched")
        return real_match(*args, **kwargs)

    monkeypatch.setattr(catalogue_module, "match_texts", spied)
    assert (await fs.grep("email")).success is True
    assert (await fs.glob("**/send_email")).success is True
    assert read == []
    assert (await fs.grep("email", paths=["/bin"])).success is True
    assert read == ["matched"]
    await fs.close()


@pytest.mark.slow
@pytest.mark.parametrize("engine", ENGINES)
async def test_a_search_of_ten_thousand_tools_asks_one_rights_question(
    engine: str, tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _engine(engine, tmp_path, tool_vectors=False) as (fs, storage):
        for index in range(10_000):
            fs.add_tool(_tool(f"tool_{index:05d}", f"tool number {index} sends word{index % 7}"))
        assert (await fs.stat("/", authority=ANN)).success
        asked = _count_rungs(monkeypatch, storage)
        hops: list[int] = []
        real_hop = manual_search_module.call_offloaded

        async def counted(executor: Any, work: Any) -> Any:
            hops.append(1)
            return await real_hop(executor, work)

        monkeypatch.setattr(manual_search_module, "call_offloaded", counted)
        rec = recorded(storage)
        first = await fs.search("sends word3", paths=["/bin"], authority=ANN)
        assert first.success is True
        assert asked == [10_000 + len(shipped_words())]
        assert len(hops) == 2
        assert len([sql for sql in rec if re.search(r"FROM (\w+\.)?vfs_grants\b", sql)]) == 1
        second = await fs.search("sends word3", paths=["/bin"], authority=ANN)
        assert _paths(second) == _paths(first)
        assert asked == [10_000 + len(shipped_words())] * 2
        assert len(hops) == 3
