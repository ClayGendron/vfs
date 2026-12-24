"""What a write derives from a text: when words are made of it, which chunks they count, and what names them."""

from __future__ import annotations

from collections import Counter

import pytest

from tests.support.oracles.words import read_words
from vfs.models import fresh as fresh_module
from vfs.models.chunking import split_with_line_ranges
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

LONG = "".join(f"def handler_{n}(request):\n    return dispatch(request, {n})\n\n\n" for n in range(200))


def _text(text: str | bytes) -> FreshText:
    return FreshText("a" * 64, None, text)


def _chunks(text: str) -> list[str]:
    return [chunk for chunk, _start, _end in split_with_line_ranges(text)]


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
    def test_the_words_are_the_counts_of_the_plain_splitters_chunks(self) -> None:
        """Guards: another splitter, or another tokenizer than the index's."""
        (values,) = fresh_values([_text(LONG)], words=True)
        assert values is not None and values.chunk_lengths is not None and values.words is not None
        assert values.words_tag == words_tag()
        lengths, held = read_words(values.chunk_lengths, values.words)
        counts = [Counter(tokenize(chunk)) for chunk in _chunks(LONG)]
        assert len(counts) > 3 and lengths == [sum(count.values()) for count in counts]
        assert held == {
            term: {at: count[term] for at, count in enumerate(counts) if term in count}
            for term in {term for count in counts for term in count}
        }

    def test_a_text_beside_others_keeps_its_own_values(self) -> None:
        """Guards: the words of one text given to another when a text between them has none."""
        texts = [_text("alpha beta"), _text("ab"), _text(b"\xff\xfe gamma"), _text(b"delta")]
        first, none, torn, last = fresh_values(texts, words=True)
        assert none is None
        assert torn is not None and torn.sig_tag == signature_tag() and any(torn.bits)
        assert torn[2:] == (None, None, None)
        assert first is not None and first.words is not None and b"alpha" in first.words
        assert last is not None and last.words is not None and b"delta" in last.words

    def test_no_words_are_made_where_none_were_asked_for(self) -> None:
        (values,) = fresh_values([_text("alpha beta")], words=False)
        assert values is not None and any(values.bits) and values[2:] == (None, None, None)

    def test_bytes_give_the_values_of_the_text_they_spell(self) -> None:
        assert fresh_values([_text(LONG.encode())], words=True) == fresh_values([_text(LONG)], words=True)

    @pytest.mark.parametrize("run", ["x" * 5_000, '{"k":"' + "zebracorn," * 600 + '"}'])
    def test_a_text_the_splitter_cuts_inside_a_run_has_no_words(self, run: str) -> None:
        """Guards: a term cut in two at a fixed length, which is then in neither chunk's words."""
        (values,) = fresh_values([_text("alpha beta\n" + run)], words=True)
        assert values is not None and any(values.bits) and values[2:] == (None, None, None)

    def test_a_long_run_cut_at_its_spaces_keeps_its_words(self) -> None:
        (values,) = fresh_values([_text("zebracorn\n" * 600 + "quaggaling " * 600)], words=True)
        assert values is not None and values.words is not None

    def test_a_nul_a_plant_left_in_a_body_is_split_and_not_refused(self) -> None:
        """Guards: a copy that fails because the body beneath it was altered where no gate stands."""
        (values,) = fresh_values([_text("alpha\x00beta")], words=True)
        assert values is not None and values.chunk_lengths == bytes([1, 2])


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
        (values,) = fresh_values([_text(LONG)], words=True)
        assert values is not None and values.chunk_lengths is not None and values.words is not None
        held = FileWords(values.chunk_lengths, values.words)
        chunks = _chunks(LONG)
        assert held.chunks == len(chunks)
        counted = overlay_words([WordsRow(5, *held)], ["dispatch", "handler_7"], budget=None)
        assert counted == overlay_postings(list(enumerate(chunks, 5)), ["dispatch", "handler_7"], budget=None)

    @pytest.mark.parametrize("chunks", [0, 1, 127, 128, 300])
    def test_the_count_of_chunks_is_read_from_the_lengths(self, chunks: int) -> None:
        """Guards: a count taken from the prefix alone, which a damaged value could make any size."""
        ((lengths, words),) = fresh_module.extension().chunk_words([["alpha " * 200] * chunks])
        assert FileWords(lengths, words).chunks == chunks
        assert FileWords(b"\xff\xff\xff\xff\x7f", b"").chunks == 0
