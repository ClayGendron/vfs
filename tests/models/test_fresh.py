"""What a write derives from a text: when words are made of it, that they are the chunk pass's, and what names them."""

from __future__ import annotations

import json
from collections import Counter

import pytest

from tests.support.oracles.words import read_words
from vfs.models import Chunk, chunking
from vfs.models import fresh as fresh_module
from vfs.models.fresh import (
    WORDS_CALL_BYTES,
    WORDS_FILE_BYTES,
    WORDS_FILES,
    FileWords,
    FreshText,
    WordsRow,
    fresh_values,
    overlay_words,
    signature_tag,
    words_fit,
    words_tag,
)
from vfs.models.lexical import overlay_postings, tokenize
from vfs.paths import Path

LONG = "".join(f"def handler_{n}(request):\n    return dispatch(request, {n})\n\n\n" for n in range(200))
NOTEBOOK = json.dumps(
    {"cells": [{"cell_type": "markdown", "source": "# Zebra"}, {"cell_type": "code", "source": "quagga = 1"}]}
)


def _text(text: str | bytes, ext: str | None = "md", name: str = "a") -> FreshText:
    return FreshText(name * 64, None, ext, text)


class TestWhenACallsTextsHaveWords:
    """The three limits, each at its edge: a write answers at once, and the pass that indexes a file splits it again."""

    def test_the_declared_limits(self) -> None:
        assert (WORDS_FILES, WORDS_FILE_BYTES, WORDS_CALL_BYTES) == (100, 256 * 1024, 1024 * 1024)

    def test_the_files_of_a_call(self) -> None:
        assert words_fit([_text("abc")] * WORDS_FILES)
        assert not words_fit([_text("abc")] * (WORDS_FILES + 1))

    def test_the_bytes_of_one_body(self) -> None:
        """Guards: characters metered for bytes."""
        at = "é" * (WORDS_FILE_BYTES // 2)
        assert words_fit([_text(at), _text(at.encode())])
        assert not words_fit([_text("abc"), _text(at + "x")])
        assert not words_fit([_text("abc"), _text(at.encode() + b"x")])

    def test_the_bytes_of_a_call(self) -> None:
        body = "x" * (WORDS_CALL_BYTES // 8)
        assert words_fit([_text(body)] * 8)
        assert not words_fit([*[_text(body)] * 8, _text("x")])


class TestTheValuesOfAText:
    @pytest.mark.parametrize("ext", ["py", "md", "txt", None])
    def test_the_words_are_the_counts_of_the_chunks_a_pass_would_make(self, ext: str | None) -> None:
        """Guards: another splitter, another tokenizer, or a grammar the extension does not name."""
        (values,) = fresh_values([_text(LONG, ext)], words=True)
        assert values is not None and values.chunk_lengths is not None and values.words is not None
        assert (values.words_tag, values.words_ext) == (words_tag(), ext)
        chunks = Chunk.split(file=Path("/a"), content=LONG, ext=ext)
        lengths, held = read_words(values.chunk_lengths, values.words)
        counts = [Counter(tokenize(chunk.content)) for chunk in chunks]
        assert len(chunks) > 3 and lengths == [sum(count.values()) for count in counts]
        assert held == {
            term: {at: count[term] for at, count in enumerate(counts) if term in count}
            for term in {term for count in counts for term in count}
        }

    def test_a_notebooks_words_are_its_cells(self) -> None:
        (values,) = fresh_values([_text(NOTEBOOK, "ipynb")], words=True)
        assert values is not None and values.chunk_lengths is not None and values.words is not None
        assert set(read_words(values.chunk_lengths, values.words)[1]) == {"zebra", "quagga"}

    def test_a_text_beside_others_keeps_its_own_values(self) -> None:
        """Guards: the words of one text given to another when a text between them has none."""
        texts = [_text("alpha beta"), _text("ab"), _text(b"\xff\xfe gamma"), _text(b"delta")]
        first, none, torn, last = fresh_values(texts, words=True)
        assert none is None
        assert torn is not None and torn.sig_tag == signature_tag() and any(torn.bits)
        assert torn[2:] == (None, None, None, None)
        assert first is not None and first.words is not None and b"alpha" in first.words
        assert last is not None and last.words is not None and b"delta" in last.words

    def test_no_words_are_made_where_none_were_asked_for(self) -> None:
        (values,) = fresh_values([_text("alpha beta")], words=False)
        assert values is not None and any(values.bits) and values[2:] == (None, None, None, None)

    def test_bytes_give_the_values_of_the_text_they_spell(self) -> None:
        assert fresh_values([_text(LONG.encode())], words=True) == fresh_values([_text(LONG)], words=True)

    def test_a_nul_a_plant_left_in_a_body_is_split_and_not_refused(self) -> None:
        """Guards: a copy that fails because the body beneath it was altered where no gate stands."""
        (values,) = fresh_values([_text("alpha\x00beta", "txt")], words=True)
        assert values is not None and values.chunk_lengths == bytes([1, 2])

    def test_each_file_crosses_to_the_splitter_alone(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Guards: a batch handed to the parallel splitter, which never returns to a write in a forked child."""
        sizes: list[int] = []
        inner = chunking.chunk_spans

        def counted(bodies: list[tuple[bytes, str]], *, chunk_size: int) -> list[list[tuple] | None]:
            sizes.append(len(bodies))
            return inner(bodies, chunk_size=chunk_size)

        monkeypatch.setattr(chunking, "chunk_spans", counted)
        fresh_values([_text(LONG, "py"), _text(LONG + "\n", "py"), _text(LONG, "md")], words=True)
        assert sizes == [1, 1, 1]


class TestWhatNamesTheWords:
    @pytest.mark.parametrize(
        ("name", "value"),
        [("TOKENIZER_VERSION", 99), ("WORDS_FORMAT", "other"), ("MAX_TERM_BYTES", 9), ("MIN_TERM_CHARS", 9)],
    )
    def test_the_tag_moves_with_the_format_and_the_tokenizer(
        self, monkeypatch: pytest.MonkeyPatch, name: str, value: object
    ) -> None:
        running = words_tag()
        assert 0 < running < 2**60 and running != signature_tag()
        monkeypatch.setattr(fresh_module, name, value)
        assert words_tag.__wrapped__() != running

    def test_the_tag_moves_with_the_splitter(self, monkeypatch: pytest.MonkeyPatch) -> None:
        running = words_tag()
        monkeypatch.setattr(fresh_module, "chunk_generation", lambda: "rust:next")
        assert words_tag.__wrapped__() != running


class TestCountingFromWords:
    def test_a_chunk_is_a_document(self) -> None:
        (values,) = fresh_values([_text(LONG, "py")], words=True)
        assert values is not None and values.chunk_lengths is not None and values.words is not None
        held = FileWords(values.chunk_lengths, values.words)
        chunks = [chunk.content for chunk in Chunk.split(file=Path("/a"), content=LONG, ext="py")]
        assert held.chunks == len(chunks)
        counted = overlay_words([WordsRow(5, *held)], ["dispatch", "handler_7"], budget=None)
        assert counted == overlay_postings(list(enumerate(chunks, 5)), ["dispatch", "handler_7"], budget=None)

    @pytest.mark.parametrize("chunks", [0, 1, 127, 128, 300])
    def test_the_count_of_chunks_is_read_from_the_lengths(self, chunks: int) -> None:
        """Guards: a count taken from the prefix alone, which a damaged value could make any size."""
        ((lengths, words),) = fresh_module.extension().chunk_words([["alpha " * 200] * chunks])
        assert FileWords(lengths, words).chunks == chunks
        assert FileWords(b"\xff\xff\xff\xff\x7f", b"").chunks == 0
