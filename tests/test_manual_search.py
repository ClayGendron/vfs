"""The ranking of tool manuals with no file system: the words leg, the vector leg, the fusion, the hit."""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import math
from typing import TYPE_CHECKING, Any

import pytest

from tests.support.embedding_doubles import InputRefusedError, ResponseStatusError, ScriptedProvider
from tests.support.scripted_embedder import Scripted
from vfs import manual_search, tool
from vfs.embedding.provider import Embedded
from vfs.manual_search import (
    TOOL_REGION_BYTES,
    ManualVectors,
    QueryVector,
    build_term_index,
    fuse_legs,
    manual_facts,
    manual_hit,
    region_text,
    score_vectors,
    score_words,
    unit_vector,
)
from vfs.mcp_servers import snapshot
from vfs.models.lexical import idf, term_weight, tokenize
from vfs.models.vector import cosine_topk
from vfs.models.vector_codec import pack_vector
from vfs.paths import Path
from vfs.results.preview import select_preview
from vfs.storage.ranking import SCORE_DECIMALS, Convex, min_max, unit_cosine

if TYPE_CHECKING:
    from collections.abc import Sequence

MANUALS = {
    "/bin/mail": "mail - send an email to a person\nusage: mail TO SUBJECT\n",
    "/bin/count": "count - count the words of a file\n",
    "/bin/fetch": "fetch - fetch a page and send its email digest\nemail email\n",
}


def _index(manuals: dict[str, str]) -> manual_search.TermIndex:
    paths = tuple(Path(path) for path in manuals)
    return build_term_index(paths, tuple(manual_facts(text) for text in manuals.values()))


# ---------------------------------------------------------------------------
# The words leg
# ---------------------------------------------------------------------------


def test_the_words_leg_scores_by_the_index_formula() -> None:
    index = _index(MANUALS)
    terms = list(dict.fromkeys(tokenize("send an email")))
    leg = score_words(index, range(3), terms)
    lengths = [len(tokenize(text)) for text in MANUALS.values()]
    avg_dl = sum(lengths) / 3
    assert leg.n_docs == 3
    assert leg.avg_dl == pytest.approx(avg_dl)
    for position, text in enumerate(MANUALS.values()):
        tokens = tokenize(text)
        held = [term for term in terms if term in tokens]
        if not held:
            assert position not in leg.scores
            continue
        expected = sum(
            term_weight(
                tokens.count(term),
                len(tokens),
                avg_dl,
                idf(sum(term in tokenize(other) for other in MANUALS.values()), 3),
            )
            for term in held
        )
        assert leg.scores[position] == pytest.approx(expected)
    assert 1 not in leg.scores


def test_statistics_are_of_the_readable_manuals_alone() -> None:
    hidden = {**MANUALS, "/bin/secret": "secret - send email email email send send\n"}
    with_hidden = _index(hidden)
    without = _index(MANUALS)
    terms = list(dict.fromkeys(tokenize("send an email")))
    seen = score_words(with_hidden, range(3), terms)
    plain = score_words(without, range(3), terms)
    assert (seen.n_docs, seen.avg_dl, seen.df) == (plain.n_docs, plain.avg_dl, plain.df)
    assert seen.scores == plain.scores


# ---------------------------------------------------------------------------
# The vector leg
# ---------------------------------------------------------------------------


def test_the_vector_leg_reads_the_kernels_order() -> None:
    vectors = [unit_vector([1.0, 0.0]), unit_vector([0.6, 0.8]), unit_vector([-1.0, 0.2]), unit_vector([0.9, 0.1])]
    buffer = b"".join(pack_vector(vector) for vector in vectors)
    query = unit_vector([1.0, 0.1])
    readable = {0, 1, 2}
    scores = score_vectors(query, [0, 1, 2, 3], buffer, readable, depth=10)
    kernel = [(index, cosine) for index, cosine in cosine_topk(query, [0, 1, 2, 3], buffer, 4) if index in readable]
    assert list(scores) == [index for index, _ in kernel]
    for index, cosine in kernel:
        assert scores[index] == pytest.approx(unit_cosine(cosine))
    without_hidden = score_vectors(query, [0, 1, 2], buffer[: 3 * 2 * 4], readable, depth=10)
    assert without_hidden == scores
    assert list(score_vectors(query, [0, 1, 2, 3], buffer, readable, depth=2)) == [kernel[0][0], kernel[1][0]]


async def test_a_batch_that_lands_while_the_buffer_is_read_is_in_the_next_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mutant: mark a buffer with the store's state after the read, which counts a batch it does not hold."""
    index = _index(MANUALS)
    first, *rest = index.facts
    vectors = ManualVectors(_Capped())
    vectors.want(lambda: {first.key: first.region})
    await vectors.settled()
    read = vectors.held

    def landing(key: str) -> bytes | None:
        """What the store holds, a batch of the first two manuals landing as the read reaches the last."""
        if key == rest[-1].key:
            vectors._held[first.key] = pack_vector([1.0, 0.0])
            vectors._held[rest[0].key] = pack_vector([0.0, 1.0])
            vectors.generation += 1
        return read(key)

    with monkeypatch.context() as patched:
        patched.setattr(vectors, "held", landing)
        during = manual_search._packed(index, vectors)
    assert during.ids == (0,)
    during_generation = during.generation
    after = manual_search._packed(index, vectors)
    assert after.ids == (0, 1)
    assert after.buffer == pack_vector([1.0, 0.0]) + pack_vector([0.0, 1.0])
    assert (during_generation, after.generation) == (vectors.generation - 1, vectors.generation)


async def test_a_new_buffer_replaces_the_old_one_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: write the new state into the object a search on another thread is reading, field by field."""
    index = _index(MANUALS)
    first, second, *_rest = index.facts
    vectors = ManualVectors(_Capped())
    vectors.want(lambda: {first.key: first.region})
    await vectors.settled()
    old = manual_search._packed(index, vectors)
    whole = (old.generation, old.store, old.ids, old.buffer)
    vectors.want(lambda: {first.key: first.region, second.key: second.region})
    await vectors.settled()
    new = manual_search._packed(index, vectors)
    assert (old.generation, old.store, old.ids, old.buffer) == whole
    assert (new.ids, index.packed.held is new) == ((0, 1), True)
    with pytest.raises(dataclasses.FrozenInstanceError):
        monkeypatch.setattr(new, "generation", -1)
    assert manual_search._packed(index, vectors) is new


def test_the_two_legs_are_fused_by_the_even_split() -> None:
    words = {0: 3.0, 1: 1.0, 2: 2.0}
    vectors = {0: 0.2, 1: 0.9, 3: 0.6}
    fused = fuse_legs(words, vectors)
    expected = min_max(Convex().fuse({"lexical": min_max(words), "vector": vectors}))
    assert fused == {key: round(value, SCORE_DECIMALS) for key, value in expected.items()}
    assert fuse_legs(words, None) == {key: round(value, SCORE_DECIMALS) for key, value in min_max(words).items()}


# ---------------------------------------------------------------------------
# The hit and its region
# ---------------------------------------------------------------------------


def test_a_region_is_the_manual_to_the_bound() -> None:
    line = "word " * 19 + "end\n"
    manual = line * (10_000 // len(line) + 1)
    region = region_text(manual)
    assert len(manual.encode()) >= 10_000
    assert len(region.encode()) <= TOOL_REGION_BYTES
    assert region.endswith("\n")
    assert manual.startswith(region)
    assert len(region.encode()) > TOOL_REGION_BYTES - len(line)
    short = MANUALS["/bin/mail"]
    assert region_text(short) == short
    facts = manual_facts(short)
    terms = tokenize("email")
    hit = manual_hit(Path("/bin/mail"), facts, 0.5, terms, executable=True, columns=None)
    (only,) = hit.regions
    preview = select_preview(short, 1, terms)
    assert (only.start, only.content, only.score) == (1, short, 0.5)
    assert (only.preview, only.preview_start, only.preview_end) == (preview.text, preview.start, preview.end)
    assert hit.score == 0.5
    assert hit.region_count == 1 and "region_count" in hit.populated
    assert hit.content_hash is None
    assert (hit.source, hit.mime_type, hit.size_bytes, hit.executable) == ("text", "text/plain", len(short), True)
    narrowed = manual_hit(Path("/bin/mail"), facts, 0.5, terms, executable=True, columns=frozenset({"size_bytes"}))
    assert narrowed.size_bytes == len(short)
    assert "mime_type" not in narrowed.populated
    assert narrowed.regions == hit.regions


def test_a_region_of_one_long_line_is_cut_at_the_bound() -> None:
    manual = "é" * TOOL_REGION_BYTES
    region = region_text(manual)
    assert len(region.encode()) <= TOOL_REGION_BYTES
    assert manual.startswith(region)


# ---------------------------------------------------------------------------
# The vectors held by their text
# ---------------------------------------------------------------------------


def test_a_vector_is_held_at_unit_length() -> None:
    vector = unit_vector([3.0, 4.0])
    assert math.hypot(*vector) == pytest.approx(1.0)
    with pytest.raises(ValueError, match="zero"):
        unit_vector([0.0, 0.0])


# ---------------------------------------------------------------------------
# The term index of a snapshot
# ---------------------------------------------------------------------------


def _numbered_tool(index: int) -> Any:
    @tool(name=f"tool_{index:05d}")
    def _fn(text: str) -> str:
        return text

    _fn.function.__doc__ = f"tool number {index} sends word{index % 7}"
    return _fn


def test_the_term_index_is_built_once_a_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[int] = []
    real = snapshot.build_term_index

    def spied(paths: Any, facts: Any) -> manual_search.TermIndex:
        built.append(len(paths))
        return real(paths, facts)

    monkeypatch.setattr(snapshot, "build_term_index", spied)
    tools = [
        {"name": f"t{index}", "description": f"sends word{index}", "inputSchema": {"type": "object"}}
        for index in range(3)
    ]
    snap = snapshot.build_snapshot(
        server="gh", tools=tools, resources=(), templates=(), prompts=(), taken_at=0.0, min_ttl_ms=0
    )
    assert built == [3]
    assert snap.search_index.index is not None
    assert snap.search_index.index is snap.search_index.index
    assert built == [3]


class _Capped:
    """A provider of two components with small caps, which answers each batch as *shape* says."""

    model_id = "test/capped@2"
    dimension = 2
    max_input_tokens: int | None = 3
    max_batch_inputs = 2
    max_batch_tokens: int | None = 5

    def __init__(self, shape: str = "right") -> None:
        self.shape = shape
        self.batches: list[list[str]] = []
        self.query_hold: asyncio.Event | None = None
        self.queries = 0
        self.fail_batches: set[int] = set()
        self.estimate_fails = False
        self.yield_on_cancel = False

    def estimate_tokens(self, text: str) -> int:
        if self.estimate_fails:
            raise RuntimeError("no estimate")
        return len(text)

    async def embed_query(self, text: str) -> list[float]:
        self.queries += 1
        if self.query_hold is not None:
            try:
                await self.query_hold.wait()
            except asyncio.CancelledError:
                if self.yield_on_cancel:
                    await asyncio.sleep(0)
                raise
        return [1.0, 0.0]

    async def embed_documents(self, texts: Sequence[str]) -> Embedded:
        self.batches.append(list(texts))
        if len(self.batches) in self.fail_batches:
            raise RuntimeError("down")
        if self.shape == "short":
            return Embedded([[1.0, 0.0]] * (len(texts) - 1), 0)
        if self.shape == "wide":
            return Embedded([[1.0, 0.0, 0.0] for _ in texts], 0)
        return Embedded([[3.0, 4.0] for _ in texts], 0)


async def test_a_provider_is_sent_its_manuals_inside_its_caps() -> None:
    provider = _Capped()
    vectors = ManualVectors(provider)
    texts = {"k1": "abcdef", "k2": "gh", "k3": "i", "k4": "j"}
    vectors.want(lambda: texts)
    await vectors.settled()
    assert provider.batches == [["abc", "gh"], ["i", "j"]]
    assert all(len(batch) <= provider.max_batch_inputs for batch in provider.batches)
    assert len(vectors) == 4
    assert vectors.held("k1") == pack_vector([0.6, 0.8])


@pytest.mark.parametrize("shape", ["short", "wide"])
async def test_a_batch_answered_in_the_wrong_shape_holds_no_vector(
    shape: str, caplog: pytest.LogCaptureFixture
) -> None:
    vectors = ManualVectors(_Capped(shape), clock=lambda: 0.0)
    with caplog.at_level(logging.WARNING, logger="vfs.manual_search"):
        vectors.want(lambda: {"k1": "ab"})
        await vectors.settled()
    assert (len(vectors), vectors.held("k1")) == (0, None)
    assert [record.getMessage() for record in caplog.records] == [
        "the tool embedder failed (ValueError); manuals are ranked by their words until it answers"
    ]


def test_no_vector_held_scores_nothing() -> None:
    assert score_vectors([1.0, 0.0], [], b"", {}, depth=10) == {}


async def test_a_query_vector_is_cancelled_once_no_head_waits_on_it() -> None:
    provider = _Capped()
    provider.query_hold = asyncio.Event()
    query = QueryVector(provider, "count")
    first = asyncio.create_task(query.get())
    second = asyncio.create_task(query.get())
    await asyncio.sleep(0)
    first.cancel()
    await asyncio.sleep(0)
    provider.query_hold.set()
    assert await second == [1.0, 0.0]
    assert provider.queries == 1
    provider.query_hold = asyncio.Event()
    alone = QueryVector(provider, "count")
    waiter = asyncio.create_task(alone.get())
    await asyncio.sleep(0)
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    provider.query_hold.set()
    assert await alone.get() == [1.0, 0.0]
    assert provider.queries == 3


async def test_a_query_vector_starts_fresh_while_a_cancelled_embed_is_still_unwinding() -> None:
    provider = _Capped()
    provider.query_hold = asyncio.Event()
    provider.yield_on_cancel = True
    alone = QueryVector(provider, "count")
    waiter = asyncio.create_task(alone.get())
    await asyncio.sleep(0)
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    provider.query_hold.set()
    assert await alone.get() == [1.0, 0.0]
    assert provider.queries == 2


async def test_a_batch_that_succeeds_resets_the_providers_wait(caplog: pytest.LogCaptureFixture) -> None:
    now = [0.0]
    provider = _Capped()
    provider.fail_batches = {1, 3}
    vectors = ManualVectors(provider, clock=lambda: now[0])
    texts = {"k1": "ab", "k2": "cd", "k3": "e"}
    with caplog.at_level(logging.WARNING, logger="vfs.manual_search"):
        vectors.want(lambda: texts)
        await vectors.settled()
        now[0] = manual_search.EMBED_RETRY_FIRST_S
        vectors.want(lambda: texts)
        await vectors.settled()
    assert len(vectors) == 2
    assert len(caplog.records) == 2
    now[0] += manual_search.EMBED_RETRY_FIRST_S
    vectors.want(lambda: texts)
    await vectors.settled()
    assert len(vectors) == 3


async def test_a_provider_whose_estimate_raises_waits_as_a_failed_batch(caplog: pytest.LogCaptureFixture) -> None:
    provider = _Capped()
    provider.estimate_fails = True
    vectors = ManualVectors(provider, clock=lambda: 0.0)
    with caplog.at_level(logging.WARNING, logger="vfs.manual_search"):
        vectors.want(lambda: {"k1": "ab"})
        await vectors.settled()
    assert (len(vectors), provider.batches) == (0, [])
    assert [record.getMessage() for record in caplog.records] == [
        "the tool embedder failed (RuntimeError); manuals are ranked by their words until it answers"
    ]


REFUSED = "the peer's words " * 8


# The status is read in one place whichever error carries it, so the second error is asked with one of the three.
@pytest.mark.parametrize(
    ("shape", "status"),
    [(InputRefusedError, 400), (InputRefusedError, 413), (InputRefusedError, 422), (ResponseStatusError, 400)],
)
async def test_a_refused_batch_is_halved_and_a_text_refused_alone_is_skipped(
    status: int, shape: type[InputRefusedError | ResponseStatusError], caplog: pytest.LogCaptureFixture
) -> None:
    """Mutant: end the run at a refused batch, or send a refused text again at the next search."""
    now = [0.0]
    answered: list[str] = []
    provider = ScriptedProvider(token_of=len, real_input_tokens=50, refusal_error=lambda: shape(status))
    vectors = ManualVectors(provider, clock=lambda: now[0], on_answered=answered.append)
    texts = {f"k{n}": REFUSED if n in (5, 9) else f"tool {n}" for n in range(10)}
    with caplog.at_level(logging.WARNING, logger="vfs.manual_search"):
        vectors.want(lambda: texts)
        await vectors.settled()
    assert [key for key in texts if vectors.held(key) is None] == ["k5", "k9"]
    assert [len(call) for call in provider.calls] == [8, 4, 4, 2, 1, 1, 2, 2, 1, 1]
    assert sorted(answered) == sorted(texts)
    assert [record.getMessage() for record in caplog.records] == [
        f"the tool embedder refused a manual ({shape.__name__}); it is ranked by its words"
    ]
    sent = len(provider.calls)
    now[0] = manual_search.EMBED_RETRY_LAST_S - 1.0
    vectors.want(lambda: {**texts, "k10": "tool 10"})
    await vectors.settled()
    assert provider.calls[sent:] == [["tool 10"]]
    now[0] = manual_search.EMBED_RETRY_LAST_S
    vectors.want(lambda: {"k5": REFUSED})
    await vectors.settled()
    assert provider.calls[sent + 1 :] == [[REFUSED], [manual_search.EMBED_CANARY]]


@pytest.mark.parametrize(
    "failure",
    [ResponseStatusError(413, {"retry-after": "1"}), ResponseStatusError(400, {"retry-after-ms": "9"}), OSError()],
)
async def test_a_batch_that_failed_and_was_not_refused_ends_the_run_whole(failure: Exception) -> None:
    provider = ScriptedProvider(failures=[failure])
    vectors = ManualVectors(provider, clock=lambda: 0.0)
    vectors.want(lambda: {f"k{n}": f"tool {n}" for n in range(10)})
    await vectors.settled()
    assert ([len(call) for call in provider.calls], len(vectors)) == ([8], 0)


async def test_a_provider_that_refuses_every_text_is_failing_and_no_text_is_blamed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Mutant: send every text alone to a provider that is down, or hold its refusals against the texts."""
    now = [0.0]
    answered: list[str] = []
    provider = ScriptedProvider(refuse_all=True)
    vectors = ManualVectors(provider, clock=lambda: now[0], on_answered=answered.append)
    texts = {f"k{n}": f"tool {n}" for n in range(16)}
    with caplog.at_level(logging.WARNING, logger="vfs.manual_search"):
        vectors.want(lambda: texts)
        await vectors.settled()
    assert [len(call) for call in provider.calls] == [8, 4, 2, 1, 1]
    assert provider.calls[-1] == [manual_search.EMBED_CANARY]
    assert (answered, len(vectors)) == ([], 0)
    assert [record.getMessage() for record in caplog.records] == [
        "the tool embedder failed (InputRefusedError); manuals are ranked by their words until it answers"
    ]
    provider.refuse_all = False
    now[0] = manual_search.EMBED_RETRY_FIRST_S
    vectors.want(lambda: texts)
    await vectors.settled()
    assert len(vectors) == 16


async def test_a_request_that_does_not_return_is_ended_and_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: wait on a request for as long as the provider holds it, which keeps the one task running."""
    monkeypatch.setattr(manual_search, "EMBED_TIMEOUT_SECONDS", 0.01)
    now = [0.0]
    provider = Scripted()
    provider.hold = asyncio.Event()
    vectors = ManualVectors(provider, clock=lambda: now[0])
    vectors.want(lambda: {"k1": "ab"})
    try:
        await asyncio.wait_for(vectors.settled(), 10)
        assert (provider.documents, len(vectors)) == (["ab"], 0)
        provider.hold.set()
        now[0] = manual_search.EMBED_RETRY_FIRST_S
        vectors.want(lambda: {"k1": "ab"})
        await vectors.settled()
        assert (provider.documents, len(vectors)) == (["ab", "ab"], 1)
    finally:
        vectors.cancel()


async def test_manual_vectors_ignores_overlapping_and_backoff_wants_and_doubles_backoff() -> None:
    now = [0.0]
    provider = _Capped()
    provider.fail_batches = {1, 2}
    vectors = ManualVectors(provider, clock=lambda: now[0])
    # First want starts the task; a second want before it finishes is a no-op.
    vectors.want(lambda: {"k1": "ab"})
    vectors.want(lambda: {"k1": "ab"})
    await vectors.settled()
    assert len(provider.batches) == 1
    # Before the retry window elapses, want() returns immediately without calling the provider.
    vectors.want(lambda: {"k1": "ab"})
    assert len(provider.batches) == 1
    # After the first retry window, a second consecutive failure doubles the backoff window.
    now[0] += manual_search.EMBED_RETRY_FIRST_S
    vectors.want(lambda: {"k1": "ab"})
    await vectors.settled()
    assert len(provider.batches) == 2
    now[0] += manual_search.EMBED_RETRY_FIRST_S
    vectors.want(lambda: {"k1": "ab"})
    assert len(provider.batches) == 2


async def test_rank_parts_warns_and_falls_back_to_words_when_query_embed_raises() -> None:
    class _FailingQuery(_Capped):
        async def embed_query(self, text: str) -> list[float]:
            raise RuntimeError("embedder down")

    provider = _FailingQuery()
    vectors = ManualVectors(provider)
    index = _index(MANUALS)
    vectors.want(lambda: {fact.key: fact.region for fact in index.facts})
    await vectors.settled()
    part = manual_search.ManualPart(
        index=index,
        readable={0: True, 1: True, 2: True},
        vectors=vectors,
        pending=lambda: {},
    )
    search = manual_search.HeadSearch(
        query="send email",
        depth=10,
        merged=False,
        columns=None,
        query_vector=QueryVector(provider, "send email"),
    )
    ranked = await manual_search.rank_parts([part], search)
    assert ranked.rows
    assert any(manual_search.EMBEDDER_SILENT in error.message for error in ranked.errors)
