"""The engine seam: the required extension, the protocol gate, and parity.

Parity is the seam's soundness law: the engine must produce the same
posting rows, gate counts, tokens, summary and block rows, and scores
as the readable oracles in ``tests/support/oracles`` — so the crate is
pinned to a specification a reader can follow. The oracle tokenizer
takes its character classes from the running interpreter, so the tests
that would see Unicode-version drift skip off the interpreter that
generated the engine's tables.
"""

from __future__ import annotations

import os
import random
import re
import subprocess
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import pytest

from tests.support.lexical_fidelity import CORPUS, QUERIES
from tests.support.oracles.grams import distinct_gram_count as oracle_gram_count
from tests.support.oracles.imports import python_imports as oracle_imports
from tests.support.oracles.lexical import (
    PureLexicalBuilder,
    pure_score_blocks,
    pure_tokenize,
)
from tests.support.oracles.lexical import (
    decode_summary as oracle_decode_summary,
)
from tests.support.oracles.lexical import (
    select_blocks as oracle_select_blocks,
)
from tests.support.oracles.postings import PurePostingsBuilder, decode_postings
from tests.support.oracles.signature import admits as oracle_admits
from tests.support.oracles.signature import position as oracle_position
from tests.support.oracles.signature import signature as oracle_signature
from tests.support.oracles.signature import tested as oracle_tested
from tests.support.oracles.words import pure_chunk_words, pure_overlay_words, read_words
from vfs import _native, native
from vfs.models.code_grams import (
    distinct_gram_count,
    folded_bytes,
    iter_byte_trigrams,
    pack_gram,
    unique_code_grams,
)
from vfs.models.lexical import (
    BLOCK_SIZE,
    ScoreBlock,
    decode_summary,
    encode_summary,
    lexical_builder,
    score_blocks,
    select_blocks,
    tokenize,
)
from vfs.models.postings import MAX_DOC_ID, encode_postings, postings_builder
from vfs.native import EXPECTED_PROTOCOL, structure_grammars

if TYPE_CHECKING:
    from vfs.grammar import GrammarPool, ImportRow

# The oracle tokenizer follows the interpreter's Unicode tables; the engine's
# are generated once. Off the generating interpreter they may differ.
DRIFTING_INTERPRETER = unicodedata.unidata_version != _native.LEXICAL_UNICODE_VERSION
skip_on_drift = pytest.mark.skipif(
    DRIFTING_INTERPRETER,
    reason=f"oracle follows Unicode {unicodedata.unidata_version}; engine tables are {_native.LEXICAL_UNICODE_VERSION}",
)


# Every public name of the extension.
EXTENSION_NAMES: Final = frozenset(
    [
        "ContentMatcher",
        "DIFF_MAX_CHANGED_BYTES",
        "DIFF_MAX_EDIT_DISTANCE",
        "GRAMMAR_HEAP_STATUS",
        "GRAM_FOLD_LARGEST_ORBIT",
        "GRAM_MAX_CLASS_MEMBERS",
        "GRAM_MAX_VARIANT_WIDTH",
        "GlobProgram",
        "GlobSet",
        "LEXICAL_PYTHON_VERSION",
        "LEXICAL_UNICODE_VERSION",
        "LexicalBuilder",
        "PROTOCOL_VERSION",
        "PostingsBuilder",
        "SHELL_BUDGETS",
        "SHELL_BUDGET_STATUS",
        "SHELL_BUILTINS",
        "SHELL_CANCELLED_STATUS",
        "SHELL_DEADLINE_STATUS",
        "SHELL_ENV_BYTES",
        "SHELL_GREP_LONG_NAMES",
        "SHELL_HOST_SET",
        "SHELL_KEYWORDS",
        "SHELL_PROGRAMS",
        "SHELL_UNCOUNTED_OPS",
        "SIGNATURE_CAP_BITS",
        "SIGNATURE_FLOOR_BITS",
        "SIGNATURE_GRAM_BITS",
        "SIGNATURE_GROUP_GRAMS",
        "SIGNATURE_HASHES",
        "SIGNATURE_STEP_BITS",
        "ShellMachine",
        "SignatureFilter",
        "candidate_ids",
        "centrality_prior",
        "chunk_words",
        "cut_imports",
        "cut_references",
        "cut_spans",
        "decode_summary",
        "distinct_gram_count",
        "glob_set",
        "gram_fold",
        "gram_fold_digest",
        "gram_fold_entries",
        "gram_signatures",
        "grammar_worker",
        "hash_embedding",
        "hash_embedding_batch",
        "lexical_casefolds",
        "lexical_char_classes",
        "lexical_score",
        "line_diff_stats",
        "line_diff_stats_batch",
        "overlay_postings",
        "overlay_words",
        "select_blocks",
        "shell_manual",
        "shell_parse_find",
        "shell_parse_grep",
        "shell_parse_options",
        "shell_version",
        "signature_tests",
        "supported_grammars",
        "tokenize",
        "vector_topk",
    ]
)


def builders() -> list:
    """The oracle builder and the engine's."""
    return [PurePostingsBuilder(), _native.PostingsBuilder()]


def drain_rows(builder, byte_cap: int = 1 << 20) -> list[tuple[int, bytes, int]]:
    rows: list[tuple[int, bytes, int]] = []
    while (batch := builder.next_batch(byte_cap)) is not None:
        assert batch, "batches are never empty by contract"
        rows.extend(batch)
    return rows


CORPORA: dict[str, list[tuple[int, str]]] = {
    "plain": [(1, "hello world\n"), (7, "world peace\n"), (9, "hello again\n")],
    "duplicates-within-doc": [(2, "abcabcabc"), (5, "abc")],
    "short-and-empty": [(1, ""), (2, "ab"), (3, "abc"), (4, "\n\n\n\n")],
    "unicode": [(1, "naïve café — ☂☂☂"), (2, "İstanbul ısı I i"), (3, "καλημέρα κόσμε")],  # noqa: RUF001
    "crlf": [(1, "a\r\nb\r\nc"), (2, "a\nb\nc")],
    "sparse-ids": [(3, "xyz"), (200, "xyz"), (1_000_000, "xyz abc"), (2**62, "abc")],
}


class TestParity:
    """Byte-identical rows and identical gate counts across engines."""

    @pytest.mark.parametrize("name", sorted(CORPORA))
    def test_rows_identical(self, name: str) -> None:
        docs = [(doc_id, folded_bytes(text)) for doc_id, text in CORPORA[name]]
        results = []
        for builder in builders():
            builder.add_docs(docs)
            results.append(drain_rows(builder))
        assert results[0] == results[1]

    def test_fuzz_rows_identical(self) -> None:
        rng = random.Random(103)
        alphabet = "ab\n\r\x00é☂ iıİxyz"  # noqa: RUF001
        doc_id = 0
        docs = []
        for _ in range(200):
            doc_id += rng.randint(1, 50)
            text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 400)))
            docs.append((doc_id, folded_bytes(text)))
        pure, rust = PurePostingsBuilder(), _native.PostingsBuilder()
        for start in range(0, len(docs), 37):
            chunk = docs[start : start + 37]
            pure.add_docs(chunk)
            rust.add_docs(chunk)
        assert drain_rows(pure, byte_cap=97) == drain_rows(rust, byte_cap=97)

    def test_distinct_gram_count_parity(self) -> None:
        cases = [b"", b"ab", b"abc", b"abcabc", b"abcdefghij", bytes(range(256)) * 3, folded_bytes("İstanbul ısı")]  # noqa: RUF001
        for data in cases:
            exact = len(set(iter_byte_trigrams(data)))
            for cap in (0, 1, 5, 1 << 24):
                rust = distinct_gram_count(data, cap)
                assert rust == oracle_gram_count(data, cap), (data[:16], cap)
                if exact <= cap:
                    assert rust == exact

    def test_blobs_decode_to_the_fed_doc_ids(self) -> None:
        builder = _native.PostingsBuilder()
        builder.add_docs([(3, b"abc"), (200, b"abcd"), (2**62, b"abc")])
        rows = {gram: blob for gram, blob, _count in drain_rows(builder)}
        assert decode_postings(rows[pack_gram(*b"abc")]) == [3, 200, 2**62]
        assert decode_postings(rows[pack_gram(*b"bcd")]) == [200]
        assert rows[pack_gram(*b"abc")] == encode_postings([3, 200, 2**62])


def _oracle_candidates(groups: list[list[list[int]]], allow: list[int] | None, cap: int) -> tuple[list[int], int]:
    """Plain sets: AND within a group, OR across, meet the allow-list, cap."""
    union: set[int] = set()
    for group in groups:
        if group:
            survivors = set(group[0])
            for ids in group[1:]:
                survivors &= set(ids)
            union |= survivors
    if allow is not None:
        union &= set(allow)
    ordered = sorted(union)
    return ordered[:cap], len(ordered)


class TestCandidateKernel:
    """The fused decode + AND + OR + allow + cap call against a set oracle."""

    def test_generated_ladders_match_the_oracle(self) -> None:
        rng = random.Random(141)
        universe = range(1, 50_000)
        for _ in range(200):
            groups: list[list[list[int]]] = []
            for _g in range(rng.randint(1, 4)):
                core = sorted(rng.sample(universe, rng.randint(0, 300)))
                blobs = []
                for _b in range(rng.randint(1, 4)):
                    extra = rng.sample(universe, rng.randint(0, 3000))
                    blobs.append(sorted(set(core) | set(extra)) if rng.random() < 0.7 else sorted(set(extra)))
                groups.append(blobs)
            allow = None if rng.random() < 0.5 else sorted(rng.sample(universe, rng.randint(0, 5000)))
            cap = rng.choice((1, 10, 25_000))
            fed = [[encode_postings(ids) for ids in group] for group in groups]
            assert _native.candidate_ids(fed, allow, cap) == _oracle_candidates(groups, allow, cap)

    def test_hand_cases(self) -> None:
        a, b, c, d = [1, 2, 3, 5, 8, 13], [2, 3, 8, 21], [3, 8, 34], [40, 41]
        enc = encode_postings
        groups = [[enc(a), enc(b), enc(c)], [enc(d)], []]
        assert _native.candidate_ids(groups, None, 100) == ([3, 8, 40, 41], 4)
        # The allow-list meets the union before the cap; the count is pre-cap.
        assert _native.candidate_ids(groups, [3, 8, 41], 2) == ([3, 8], 3)
        assert _native.candidate_ids(groups, [9], 100) == ([], 0)
        assert _native.candidate_ids(groups, None, 0) == ([], 4)
        # OR deduplicates shared ids; an empty group nominates nothing.
        assert _native.candidate_ids([[enc(a)], [enc(b)]], None, 100)[0] == sorted(set(a) | set(b))
        assert _native.candidate_ids([[enc([]), enc(a)]], None, 100) == ([], 0)
        assert _native.candidate_ids([], None, 100) == ([], 0)
        assert _native.candidate_ids([[enc([1, MAX_DOC_ID])]], [MAX_DOC_ID], 5) == ([MAX_DOC_ID], 1)

    def test_a_corrupt_blob_is_refused_with_the_codec_message(self) -> None:
        with pytest.raises(ValueError, match="count header says 2, blob holds 1"):
            _native.candidate_ids([[b"\x02\x01"]], None, 10)
        # Refused even after the intersection has already emptied.
        with pytest.raises(ValueError, match="non-positive delta"):
            _native.candidate_ids([[encode_postings([]), b"\x02\x01\x00"]], None, 10)

    @pytest.mark.slow
    def test_the_widest_ladder_caps_on_the_engine_side(self) -> None:
        # The `return` shape from the landing store: ~200 K postings over
        # four blobs, 46 K survivors; only the capped prefix crosses the seam.
        rng = random.Random(7)
        rare = sorted(rng.sample(range(1, 700_000), 46_000))
        wider = [sorted(set(rare) | set(rng.sample(range(1, 700_000), 50_000))) for _ in range(3)]
        fed = [[encode_postings(ids) for ids in (rare, *wider)]]
        ids, total = _native.candidate_ids(fed, None, 25_000)
        assert (len(ids), total) == (25_000, 46_000)
        assert ids == rare[:25_000]


SIGNED_BODIES: dict[str, bytes] = {
    "empty": b"",
    "one-byte": b"a",
    "two-bytes": b"ab",
    "two-bytes-once-normalized": b"a\r\n",
    "one-trigram": b"abc",
    "line-ends": b"a\r\nb\rc\n",
    "nul-and-control": bytes(range(32)) * 4,
    "japanese": "日本語のテキスト".encode() * 9,
    "letters-that-fold": "300 K \u017ftra\u00dfe \u0130stanbul I\u0131\ufb01".encode(),
    "not-utf-8": b"plain \xff\xfe\xc3( words \xe6\x97",
    "one-run": b"a" * 5_000,
    "past-the-cap": bytes(byte for n in range(24_000) for byte in (n >> 8, n & 0xFF, 0x80)),
}


class TestGramSignature:
    """The signature kernel is its oracle, bit for bit, and refuses no body a plan's trigrams stand in."""

    @pytest.mark.parametrize("name", sorted(SIGNED_BODIES))
    def test_the_bits_of_a_body_are_the_oracles(self, name: str) -> None:
        body = SIGNED_BODIES[name]
        assert _native.gram_signatures([body]) == [oracle_signature(body)]

    def test_a_batch_of_generated_bodies_is_signed_as_one_by_one(self) -> None:
        rng = random.Random(907)
        letters = "ab cdE\n\r\x00é☂İıK日"  # noqa: RUF001
        bodies = ["".join(rng.choices(letters, k=rng.randrange(400))).encode() for _ in range(80)]
        bodies += [rng.randbytes(rng.randrange(400)) for _ in range(40)]
        assert _native.gram_signatures(bodies) == [oracle_signature(body) for body in bodies]

    @pytest.mark.parametrize(
        ("raw", "key", "hashes", "places"),
        [
            ("abc", 6_382_179, [2337689775, 1285117646, 232545517], {64: [278, 153, 27], 1024: [4458, 2451, 443]}),
            ("ret", 7_497_076, [3368289905, 450005238, 1826687867], {64: [401, 53, 217], 1024: [6424, 858, 3484]}),
            ("日", 15_112_101, [255212431, 2219218968, 4183225505], {64: [30, 264, 498], 1024: [486, 4232, 7978]}),
        ],
    )
    def test_the_formats_worked_examples(self, raw: str, key: int, hashes: list[int], places: dict[int, list]) -> None:
        assert pack_gram(*raw.encode()) == key
        assert _native.signature_tests([[key]]) == [hashes]
        assert {octets: [oracle_position(value, octets) for value in hashes] for octets in places} == places
        (bits,) = _native.gram_signatures([raw.encode()])
        assert len(bits) == 64
        assert [at for at in range(512) if bits[at >> 3] >> (at & 7) & 1] == sorted(places[64])

    def test_the_stored_bytes_of_abc(self) -> None:
        (bits,) = _native.gram_signatures([b"abc"])
        assert (len(bits), {at: byte for at, byte in enumerate(bits) if byte}) == (64, {3: 0x08, 19: 0x02, 34: 0x40})

    def test_admission_is_the_oracles_and_never_refuses_a_held_trigram(self) -> None:
        """Guards: a bit order, a size or a hash the reader takes otherwise than the maker."""
        rng = random.Random(31)
        words = ["alpha", "beta", "gamma", "delta", "日本語", "zebra", "return self", "x" * 9]
        verdicts = set()
        for _ in range(300):
            body = " ".join(rng.choices(words, k=rng.randrange(1, 60))).encode()
            (bits,) = _native.gram_signatures([body])
            grams = [sorted(set(iter_byte_trigrams(word.encode()))) for word in words]
            plan = rng.choices(grams, k=rng.randrange(1, 4))
            admitted = _native.SignatureFilter(_native.signature_tests(plan)).admits(bits)
            assert admitted == oracle_admits(bits, plan)
            assert admitted or not any(set(branch) <= set(iter_byte_trigrams(body)) for branch in plan)
            verdicts.add(admitted)
        assert verdicts == {True, False}

    def test_a_body_with_no_trigram_sets_no_bit(self) -> None:
        assert _native.gram_signatures([b"", b"ab", b"a\r\n"]) == [bytes(64)] * 3

    @pytest.mark.parametrize("held", [1, 16, 17, 100, 1000])
    def test_a_branch_asks_for_sixteen_spread_trigrams_first_hashes_first(self, held: int) -> None:
        (asked,) = _native.signature_tests([list(range(held * 7, 0, -7))])
        each = [_native.signature_tests([[gram]])[0] for gram in oracle_tested(list(range(7, held * 7 + 1, 7)))]
        assert len(each) == min(held, 16)
        assert asked == [hashes[turn] for turn in range(3) for hashes in each]


# One file's chunks each: no chunk, empty chunks, a term in some chunks only, runs that split, other scripts, a NUL.
WORDED_FILES: dict[str, list[str]] = {
    "no-chunk": [],
    "no-term": ["", " \n ", "a"],
    "one-chunk": ["alpha beta alpha"],
    "gaps": ["alpha beta", "gamma", "beta HTTPServer beta", "", "alpha http_server"],
    "scripts": ["café CAFÉ κόσμε", "日本語 naïve\x00two", "Straße STRASSE"],
    "long-terms": ["x" * 64 + " " + "y" * 65, "x" * 64],
    "wide": [" ".join(["word"] * 300), *["filler"] * 200, "word"],
}


class TestWords:
    """The words kernels are their oracles: a file's counts byte for byte, and a query's postings row for row."""

    @skip_on_drift
    @pytest.mark.parametrize("name", sorted(WORDED_FILES))
    def test_the_bytes_of_a_file_are_the_oracles(self, name: str) -> None:
        chunks = WORDED_FILES[name]
        assert _native.chunk_words([chunks]) == [pure_chunk_words(chunks)]

    def test_the_formats_own_bytes(self) -> None:
        """Guards: the byte order of the terms, the step between two chunks, or the length kept beside each count."""
        ((lengths, words),) = _native.chunk_words([["beta alpha beta", "gamma", "beta"]])
        assert lengths == bytes([3, 3, 1, 1])
        assert words == b"\x05alpha\x01\x00\x01" + b"\x04beta\x02\x00\x02\x02\x01" + b"\x05gamma\x01\x01\x01"

    def test_a_row_read_back_gives_what_tokenizing_each_chunk_gives(self) -> None:
        for chunks, (lengths, words) in zip(
            WORDED_FILES.values(), _native.chunk_words(list(WORDED_FILES.values())), strict=True
        ):
            counts = [Counter(tokenize(chunk)) for chunk in chunks]
            read_lengths, held = read_words(lengths, words)
            assert read_lengths == [sum(count.values()) for count in counts]
            assert {(term, at): tf for term, by_chunk in held.items() for at, tf in by_chunk.items()} == {
                (term, at): tf for at, count in enumerate(counts) for term, tf in count.items()
            }

    @skip_on_drift
    def test_a_batch_of_generated_files_is_made_as_one_by_one(self) -> None:
        files = _generated_files(random.Random(88))
        assert _native.chunk_words(files) == [pure_chunk_words(chunks) for chunks in files]

    def test_a_querys_postings_are_the_oracles_and_a_count_of_the_chunks(self) -> None:
        """Guards: a chunk numbered or measured as another, a term taken for one it begins, a repeated term left out."""
        rng = random.Random(89)
        files = [*WORDED_FILES.values(), *_generated_files(rng)]
        rows, texts, first = [], [], 1
        for chunks, (lengths, words) in zip(files, _native.chunk_words(files), strict=True):
            rows.append((first, lengths, words))
            texts += [(first + at, chunk) for at, chunk in enumerate(chunks)]
            first += len(chunks) + rng.randrange(3)
        vocabulary = [
            "alpha",
            "alph",
            "alphabet",
            "beta",
            "http",
            "server",
            "café",
            "日本語",
            "word",
            "absent",
            "zz",
            "a",
        ]
        for size in (1, 3, 12):
            terms = [*rng.sample(vocabulary, size), "beta"]
            answer = _native.overlay_words(rows, terms, budget=None)
            assert answer == tuple(pure_overlay_words(rows, terms))
            assert answer == _native.overlay_postings(texts, terms, budget=None)
        assert _native.overlay_words([], ["alpha"], budget=None) == ([[]], 0, 0, True)
        assert _native.overlay_words(rows, [], budget=None)[0] == []

    def test_a_spent_budget_counts_no_row(self) -> None:
        ((lengths, words),) = _native.chunk_words([["alpha", "alpha"]])
        rows = [(at * 2 + 1, lengths, words) for at in range(100)]
        assert _native.overlay_words(rows, ["alpha"], budget=0.0) == ([[]], 0, 0, False)
        assert _native.overlay_words(rows, ["alpha"], budget=60.0)[1:] == (200, 200, True)

    @pytest.mark.parametrize(
        ("lengths", "words"),
        [
            (b"", b""),
            (b"\x02\x01", b""),
            (b"\x01\x01\x01", b""),
            (b"\x81", b""),
            (b"\xff\xff\xff\xff\xff\xff\xff\xff\x7f", b""),
            (b"\x01\xff\xff\xff\xff\x7f", b""),
            (b"\x01\x01", b"\x05alp"),
            (b"\x01\x01", b"\x05alpha"),
            (b"\x01\x01", b"\x05alpha\x01"),
            (b"\x01\x01", b"\x05alpha\x01\x00"),
            (b"\x01\x01", b"\x05alpha\x01\x01\x01"),
            (b"\x02\x01\x01", b"\x05alpha\x02\x00\x01\x00\x01"),
            (b"\x01\x01", b"\x05alpha\x01\x00\xff\xff\xff\xff\x7f"),
            (b"\x01\x01", b"\x03aaa\x01\x00"),
            (b"\x01\x01", b"\x03aaa\xff\xff\xff\xff\xff\xff\xff\xff\x7f"),
            (b"\x01\x01", b"\xff\xff\xff\xff\xff\xff\xff\xff\x7faaa"),
        ],
    )
    def test_a_torn_row_is_refused(self, lengths: bytes, words: bytes) -> None:
        """Guards: a read past the value, a count that is trusted for a size, or a posting for a chunk that is not."""
        ((good_lengths, good_words),) = _native.chunk_words([["alpha"]])
        with pytest.raises(ValueError, match="words of the row at document 7"):
            _native.overlay_words([(1, good_lengths, good_words), (7, lengths, words)], ["alpha"], budget=None)


def _generated_files(rng: random.Random) -> list[list[str]]:
    """Files of random chunks over a small vocabulary, so that terms repeat within a chunk and across chunks."""
    words = ["alpha", "alphabet", "beta", "HTTPServer", "http_server", "café", "日本語", "x1", "word", "a", "\n"]
    return [[" ".join(rng.choices(words, k=rng.randrange(40))) for _ in range(rng.randrange(8))] for _ in range(60)]


class TestBuilderContract:
    """Contract behaviors both engines must share, run against each."""

    @pytest.mark.parametrize("index", [0, 1], ids=["pure", "rust"])
    def test_non_increasing_doc_ids_refused(self, index: int) -> None:
        engines = builders()
        builder = engines[index]
        builder.add_docs([(5, b"abc")])
        for bad in (5, 4, 0, -3):
            with pytest.raises(ValueError, match="strictly increasing"):
                builder.add_docs([(bad, b"xyz")])

    @pytest.mark.parametrize("index", [0, 1], ids=["pure", "rust"])
    def test_add_after_drain_refused(self, index: int) -> None:
        engines = builders()
        builder = engines[index]
        builder.add_docs([(1, b"abc")])
        assert builder.next_batch(1 << 20)
        with pytest.raises(ValueError):
            builder.add_docs([(2, b"xyz")])

    @pytest.mark.parametrize("index", [0, 1], ids=["pure", "rust"])
    def test_empty_builder_drains_nothing(self, index: int) -> None:
        engines = builders()
        assert engines[index].next_batch(1 << 20) is None

    @pytest.mark.parametrize("index", [0, 1], ids=["pure", "rust"])
    def test_tiny_byte_cap_still_progresses(self, index: int) -> None:
        engines = builders()
        builder = engines[index]
        builder.add_docs([(1, b"abcdefgh")])
        batches = []
        while (batch := builder.next_batch(1)) is not None:
            batches.append(batch)
        assert [len(b) for b in batches] == [1] * 6


# A subprocess that swaps the extension for *stand_in* before importing the
# seam: the seam's module-level refusals cannot be exercised in-process.
def _import_seam_with(stand_in: str) -> subprocess.CompletedProcess[str]:
    script = f"import sys, types\nsys.modules['vfs._native'] = {stand_in}\nimport vfs.native\n"
    # A colour-forcing terminal (FORCE_COLOR) would splice escape codes into the child's traceback.
    env: dict[str, str] = dict(os.environ)
    env.pop("FORCE_COLOR", None)
    env.update(PYTHON_COLORS="0", NO_COLOR="1")
    return subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=False, env=env)


class TestSeamGate:
    """The extension is required: absent or mismatched, import fails and names the fix."""

    def test_absent_extension_fails_the_import(self) -> None:
        run = _import_seam_with("None")
        assert run.returncode != 0
        assert "ImportError: vfs requires its compiled extension vfs._native" in run.stderr
        assert "uv sync --reinstall-package vfs-py" in run.stderr

    def test_protocol_mismatch_fails_the_import(self) -> None:
        run = _import_seam_with(f"types.SimpleNamespace(PROTOCOL_VERSION={EXPECTED_PROTOCOL + 1})")
        assert run.returncode != 0
        assert f"speaks protocol {EXPECTED_PROTOCOL + 1} but this vfs expects {EXPECTED_PROTOCOL}" in run.stderr

    def test_the_live_extension_speaks_the_expected_protocol(self) -> None:
        assert _native.PROTOCOL_VERSION == EXPECTED_PROTOCOL

    def test_the_protocol_version_names_the_binding_surface(self) -> None:
        """Guards: a binding surface added without bumping the seam. The version and the surface it names are
        pinned side by side, so a new surface is added to this list in the same change that bumps the version.
        """
        assert _native.PROTOCOL_VERSION == EXPECTED_PROTOCOL == 28
        assert callable(_native.hash_embedding) and callable(_native.hash_embedding_batch)
        assert callable(_native.line_diff_stats) and callable(_native.line_diff_stats_batch)
        assert _native.DIFF_MAX_EDIT_DISTANCE == 4_096 and _native.DIFF_MAX_CHANGED_BYTES == 2 * 1024 * 1024
        assert callable(_native.gram_fold) and callable(_native.gram_fold_digest)
        assert callable(_native.gram_fold_entries) and _native.GRAM_FOLD_LARGEST_ORBIT == 4
        assert dict(_native.SHELL_BUDGETS)["verb_calls"] == 10_000
        assert "cd" in _native.SHELL_BUILTINS and "if" in _native.SHELL_KEYWORDS
        assert callable(_native.shell_manual) and callable(_native.shell_version)
        assert callable(_native.shell_parse_options) and callable(_native.shell_parse_grep)
        assert callable(_native.shell_parse_find) and bool(_native.SHELL_GREP_LONG_NAMES)
        assert callable(_native.gram_signatures) and callable(_native.signature_tests)
        assert callable(_native.SignatureFilter)
        assert callable(_native.chunk_words) and callable(_native.overlay_words)
        assert callable(_native.overlay_postings) and callable(_native.grammar_worker)
        assert callable(_native.cut_spans) and _native.GRAMMAR_HEAP_STATUS == 77
        assert callable(_native.cut_references) and callable(_native.cut_imports)
        assert callable(_native.ContentMatcher("abc", False).gram_plan)
        assert _native.GRAM_MAX_CLASS_MEMBERS == 8 and _native.GRAM_MAX_VARIANT_WIDTH == 64
        postings = _native.PostingsBuilder()
        assert callable(postings.add_raw_docs) and callable(postings.next_posting_rows)
        builder = _native.LexicalBuilder()
        assert callable(builder.finish_under) and callable(builder.vocabulary)
        assert callable(builder.next_df_rows) and callable(builder.next_block_rows)

    def test_the_extension_offers_no_parse(self) -> None:
        """Guards a function that parses a body in the host. A new name is added here with a yes to one question:
        does it run no grammar on the text it is given? ``grammar_worker`` alone does, and it refuses a host.
        """
        assert {name for name in dir(_native) if not name.startswith("_")} == EXTENSION_NAMES

    def test_the_worker_loop_refuses_a_host(self) -> None:
        """In a child, since the loop would take the test run's stdin and never return."""
        code = (
            "from vfs import _native\n"
            "try:\n"
            "    _native.grammar_worker(8 << 20, 256 << 20, 1 << 19)\n"
            "except RuntimeError as refusal:\n"
            "    print(refusal)\n"
        )
        run = subprocess.run(
            [sys.executable, "-c", code], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False
        )
        assert run.returncode == 0, run.stderr
        assert "never in one that imported vfs" in run.stdout

    def test_builders_come_from_the_engine(self) -> None:
        assert isinstance(postings_builder(), _native.PostingsBuilder)
        assert isinstance(lexical_builder(), _native.LexicalBuilder)


class TestChunkSeam:
    """The structure-aware chunk surface, asked of a worker."""

    def test_the_engine_serves_the_registry(self) -> None:
        grammars = structure_grammars()
        assert {"python", "c", "rust", "markdown"} <= grammars

    def test_rows_carry_spans_lines_and_the_oversized_flag(self, grammars: GrammarPool) -> None:
        body = b"def f(x):\n    return x + 1\n\n\ndef g(y):\n    return y * 2\n"
        (rows,) = grammars.chunk_spans([(body, "python")], chunk_size=32)
        assert isinstance(rows, list) and len(rows) >= 2
        assert rows[0].start == 0 and rows[-1].end == len(body)
        assert rows[0].line_start == 1  # 1-indexed lines
        assert all(not row.oversized for row in rows)

    def test_unknown_grammar_rows_are_none(self, grammars: GrammarPool) -> None:
        good = b"x = 1\n" * 400
        assert grammars.chunk_spans([(good, "no_such_grammar"), (good, "python")], chunk_size=64)[0] is None


# Bodies on which the kernel and the ``ast`` reading must agree row for row.
_NAMES_200 = ", ".join(f"name_{i}" for i in range(200))
PARITY_BODIES: dict[str, str] = {
    "plain": "import a\n",
    "dotted": "import a.b.c\n",
    "aliased-clauses": "import a.b as x, c.d\n",
    "many-aliases": "import a.b.c as d, e as f, g\n",
    "from-names": "from a.b import c, d as e\n",
    "from-dot": "from . import x\n",
    "from-two-dots": "from ..y import z\n",
    "from-three-dots": "from ... import q\n",
    "spaced-dots": "from . . import q\n",
    "no-space-dot": "from.a import b\n",
    "spaced-relative": "from .   a  import   b\n",
    "parenthesised-trailing-comma": "from . import (a, b,)\n",
    "wildcard": "from .a import *\n",
    "multi-line": "from a import (\n    b,\n    c as d,\n)\n",
    "comments-inside": "from a import (  # noqa\n    b,  # why\n)\n",
    "backslash": "from a import b, \\\n    c\n",
    "spaced-path": "import a . b\n",
    "tabs-and-spaces": "import  a\t.b   as   c\n",
    "semicolon": "import a; import b\n",
    "inline-if": "if x: import a\n",
    "future": "from __future__ import annotations\n",
    "future-parenthesised": "from __future__ import (annotations, division)\n",
    "import-future-module": "import __future__\n",
    "nested-def-class": "def f():\n    import a\n    class C:\n        from . import b\n",
    "try-except": "try:\n    import a\nexcept ImportError:\n    a = None\n",
    "async-with": "async def f():\n    async with x:\n        from . import a\n",
    "strings-and-doctest": 's = "import a"\n# import b\n"""\nimport c\n>>> from d import e\n"""\nimport real\n',
    "f-string": "x = f'{1}import a'\n",
    "raw-and-bytes": "r'''\nimport a\n'''\nb'import b'\nimport c  # import d\n",
    "crlf": "import a\r\nfrom b import (\r\n  c,\r\n)\r\n",
    "two-hundred-names": f"from a import ({_NAMES_200})\n",
    "file-separator-in-a-comment": "from a import (b,  # \x1c\n  c)\n",
    "empty": "",
    "no-imports": "x = 1\n",
}


def _as_rows(content: str) -> list[tuple[list[str], list[str], int, str]]:
    return [(row.modules, row.names, row.level, row.context) for row in oracle_imports(content)]


class TestPythonImports:
    """The Python import statement surface, pinned to the ``ast`` oracle."""

    def test_rows_are_typed_and_aligned_with_their_bodies(self, grammars: GrammarPool) -> None:
        rows = grammars.python_imports([b"import a\n", b"x = 1\n", b"from . import b\nimport c, d\n"])
        assert rows == [
            [(["a"], [], 0, "import a")],
            [],
            [([""], ["b"], 1, "from . import b"), (["c", "d"], [], 0, "import c, d")],
        ]
        third = rows[2]
        assert isinstance(third, list)
        modules, names, level, context = third[0]
        assert type(modules) is list and type(names) is list and type(level) is int and type(context) is str

    def test_an_empty_batch_returns_an_empty_list(self, grammars: GrammarPool) -> None:
        assert grammars.python_imports([]) == []

    @pytest.mark.parametrize("name", sorted(PARITY_BODIES))
    def test_the_kernel_matches_the_oracle_on_the_shapes(self, name: str, grammars: GrammarPool) -> None:
        body = PARITY_BODIES[name]
        assert grammars.python_imports([body.encode()]) == [_as_rows(body)]

    def test_a_broken_statement_is_skipped_and_nothing_raises(self, grammars: GrammarPool) -> None:
        assert grammars.python_imports([b"import os\nfrom a import (b, c\nimport sys\n"]) == [
            [(["os"], [], 0, "import os")]
        ]

    @pytest.mark.slow
    def test_the_kernel_matches_the_oracle_on_this_repository(self, grammars: GrammarPool) -> None:
        package = Path(native.__file__).parent
        tests = Path(__file__).parent
        paths = sorted(path for root in (package, tests) for path in root.rglob("*.py") if "fixtures" not in path.parts)
        texts = [path.read_text(encoding="utf-8") for path in paths]
        engine = grammars.python_imports([text.encode() for text in texts])
        differences = [
            str(path) for path, text, rows in zip(paths, texts, engine, strict=True) if rows != _as_rows(text)
        ]
        assert differences == []
        assert len(paths) >= 100
        assert sum(len(rows) for rows in engine if isinstance(rows, list)) >= 1


class TestPythonIdentifiers:
    """Identifiers come back as written; ``ast`` NFKC-normalises them, as Python's parser does."""

    def test_identifiers_are_returned_unnormalised_where_ast_normalises(self, grammars: GrammarPool) -> None:
        body = "import \ufb01le\nfrom \ufb01le import \u212bx\n"
        [rows] = grammars.python_imports([body.encode()])
        assert isinstance(rows, list)
        assert [row[0] for row in rows] == [["\ufb01le"], ["\ufb01le"]]
        assert rows != _as_rows(body)
        assert _nfkc_rows(rows) == _as_rows(body)


def _nfkc_rows(rows: list[ImportRow]) -> list[tuple[list[str], list[str], int, str]]:
    """The kernel's rows with paths and names NFKC-normalised, as Python's parser reads identifiers."""
    return [
        (
            [".".join(unicodedata.normalize("NFKC", part) for part in path.split(".")) for path in modules],
            [".".join(unicodedata.normalize("NFKC", part) for part in name.split(".")) for name in names],
            level,
            context,
        )
        for modules, names, level, context in rows
    ]


# Lexical parity corpora: the fixture corpus, a shared term that spans
# blocks, and a fuzz alphabet of identifier shapes, folds and joiners.
_SHARED = "shared_term appears in every document of this run"
LEXICAL_CORPORA: dict[str, list[tuple[int, str]]] = {
    "fixture": [(10 + i, text) for i, text in enumerate(CORPUS.values())],
    "spanning": [(i, f"{_SHARED} plus filler{i % 5} {'x' * (i % 7)}") for i in range(1, BLOCK_SIZE * 2 + 3)],
    "unicode": [(1, "İstanbul ısı I i STRASSE Straße"), (2, "καλημέρα κόσμε XMLHttpRequest sha256Hash"), (3, "")],  # noqa: RUF001
    "sparse-ids": [(3, "alpha beta"), (200, "alpha"), (1_000_000, "beta gamma"), (2**62, "alpha beta gamma")],
}


def _fuzz_docs(seed: int, count: int) -> list[tuple[int, str]]:
    rng = random.Random(seed)
    alphabet = [
        "ab",
        "_",
        " ",
        "CD",
        "ef",
        "\n",
        "İ",
        "\u0131",
        "é",
        "ß",
        "0x9",
        "XMLHttpRequest",
        "sha256Hash",
        "getX",
        "1",
    ]
    docs = []
    doc_id = 0
    for _ in range(count):
        doc_id += rng.randint(1, 40)
        docs.append((doc_id, "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 120)))))
    return docs


def _drain_lexical(builder) -> tuple[tuple[int, float], list, list]:
    stats = builder.finish()
    summaries: list = []
    while (batch := builder.next_df_batch(7)) is not None:
        assert batch
        summaries.extend(batch)
    rows: list = []
    while (batch := builder.next_batch(5)) is not None:
        assert batch
        rows.extend(batch)
    return stats, summaries, rows


def _score_blocks_for(query: str, summaries: list, rows: list) -> tuple[list[ScoreBlock], list[float]]:
    by_term = {row[0]: row for row in summaries}
    terms = [t for t in dict.fromkeys(pure_tokenize(query)) if t in by_term]
    idfs = [by_term[t][2] for t in terms]
    blocks: list[ScoreBlock] = []
    for index, term in enumerate(terms):
        summary = decode_summary(by_term[term][4])
        blocks.extend(
            ScoreBlock(index, float(summary.max_weights[row[1]]), row[3], row[4], row[5])
            for row in rows
            if row[0] == term
        )
    return blocks, idfs


class TestLexicalParity:
    """Identical tokens, rows and scores from the engine and the oracle."""

    @pytest.mark.parametrize("name", sorted(LEXICAL_CORPORA))
    def test_tokens_identical(self, name: str) -> None:
        for _doc_id, text in LEXICAL_CORPORA[name]:
            assert tokenize(text) == pure_tokenize(text)

    def test_fuzz_tokens_identical(self) -> None:
        for _doc_id, text in _fuzz_docs(11, 500):
            assert tokenize(text) == pure_tokenize(text), text

    @skip_on_drift
    def test_character_classes_are_the_generating_interpreters(self) -> None:
        """On the interpreter that generated them, the tables are exactly
        its ``\\w`` / upper / lower / digit / assigned classes and its casefold."""
        flags = _native.lexical_char_classes()
        points = [cp for cp in range(0x110000) if not 0xD800 <= cp <= 0xDFFF]
        word = re.compile(r"\w")
        mine = bytearray(0x110000)
        for cp in points:
            ch = chr(cp)
            mine[cp] = (
                (1 if word.fullmatch(ch) else 0)
                | (2 if ch.isupper() else 0)
                | (4 if ch.islower() else 0)
                | (8 if ch.isdigit() else 0)
                | (16 if unicodedata.category(ch) != "Cn" else 0)
            )
        differing = [cp for cp in points if flags[cp] != mine[cp]]
        assert differing == [], [hex(cp) for cp in differing[:10]]
        folds = dict(_native.lexical_casefolds())
        for cp in points:
            ch = chr(cp)
            assert folds.get(cp, ch) == ch.casefold(), hex(cp)

    @pytest.mark.parametrize("name", sorted(LEXICAL_CORPORA))
    def test_rows_identical(self, name: str) -> None:
        pure, rust = PureLexicalBuilder(), _native.LexicalBuilder()
        assert pure.add_docs(LEXICAL_CORPORA[name]) == rust.add_docs(LEXICAL_CORPORA[name])
        assert _drain_lexical(pure) == _drain_lexical(rust)

    def test_fuzz_rows_identical_across_batch_boundaries(self) -> None:
        docs = _fuzz_docs(23, 300)
        pure, rust = PureLexicalBuilder(), _native.LexicalBuilder()
        for start in range(0, len(docs), 37):
            assert pure.add_docs(docs[start : start + 37]) == rust.add_docs(docs[start : start + 37])
        pure_out, rust_out = _drain_lexical(pure), _drain_lexical(rust)
        assert pure_out == rust_out
        assert any(row[1] > 0 for row in pure_out[2])  # the fuzz vocabulary spans blocks

    @pytest.mark.parametrize("name", ["fixture", "spanning"])
    def test_scores_identical(self, name: str) -> None:
        builder = _native.LexicalBuilder()
        builder.add_docs(LEXICAL_CORPORA[name])
        (_n, avg_dl), summaries, rows = _drain_lexical(builder)
        ids = [doc_id for doc_id, _ in LEXICAL_CORPORA[name]]
        queries = [*QUERIES, "shared filler2", "run xx filler4 filler1", "absent_term"]
        for query in queries:
            blocks, idfs = _score_blocks_for(query, summaries, rows)
            for k in (1, 10, 1000):
                for candidates in (None, ids[::3], ids[:0]):
                    pure = pure_score_blocks(blocks, idfs, avg_dl, k, candidates=candidates)
                    assert score_blocks(blocks, idfs, avg_dl, k, candidates=candidates) == pure, (query, k)


class TestLexicalKernels:
    """Summary decode and block selection against the stdlib oracles."""

    def test_generated_summaries_decode_identically(self) -> None:
        rng = random.Random(142)
        for _ in range(100):
            count = rng.randint(0, 60)
            firsts = sorted(rng.sample(range(1, 1 << 40), count))
            maxes = [rng.random() * 10 for _ in range(count)]
            blob = encode_summary(firsts, maxes)
            summary = decode_summary(blob)
            assert (summary.first_ids.tolist(), summary.max_weights.tolist()) == oracle_decode_summary(blob)
            assert summary.first_ids.tolist() == firsts and summary.max_weights.tolist() == maxes

    def test_generated_selections_match_the_oracle(self) -> None:
        rng = random.Random(143)
        for _ in range(200):
            raw = []
            for _term in range(rng.randint(0, 6)):
                count = rng.randint(0, 40)
                firsts = sorted(rng.sample(range(1, 10_000), count))
                raw.append((firsts, [rng.random() * 5 for _ in range(count)]))
            summaries = [decode_summary(encode_summary(firsts, maxes)) for firsts, maxes in raw]
            candidates = sorted(rng.sample(range(0, 10_500), rng.randint(0, 50)))
            scores = [rng.random() * 8 for _ in candidates]
            theta = rng.random() * 6
            assert select_blocks(summaries, candidates, scores, theta) == oracle_select_blocks(
                raw, candidates, scores, theta
            )


class TestLexicalBuilderContract:
    """Contract behaviors both lexical engines must share."""

    @staticmethod
    def _builders() -> list:
        return [PureLexicalBuilder(), _native.LexicalBuilder()]

    @pytest.mark.parametrize("index", [0, 1], ids=["pure", "rust"])
    def test_non_increasing_doc_ids_refused(self, index: int) -> None:
        engines = self._builders()
        builder = engines[index]
        assert builder.add_docs([(5, "abc def")]) == [2]
        for bad in (5, 4, 0, -3):
            with pytest.raises(ValueError, match="strictly increasing"):
                builder.add_docs([(bad, "xyz")])

    @pytest.mark.parametrize("index", [0, 1], ids=["pure", "rust"])
    def test_add_after_finish_refused(self, index: int) -> None:
        engines = self._builders()
        builder = engines[index]
        builder.add_docs([(1, "abc")])
        assert builder.finish() == (1, 1.0)
        assert builder.finish() == (1, 1.0)  # idempotent
        with pytest.raises(ValueError, match="statistics are fixed"):
            builder.add_docs([(2, "xyz")])

    @pytest.mark.parametrize("index", [0, 1], ids=["pure", "rust"])
    def test_empty_builder_drains_nothing(self, index: int) -> None:
        engines = self._builders()
        builder = engines[index]
        assert builder.finish() == (0, 0.0)
        assert builder.next_df_batch(10) is None
        assert builder.next_batch(10) is None

    @pytest.mark.parametrize("index", [0, 1], ids=["pure", "rust"])
    def test_drains_seal_without_an_explicit_finish(self, index: int) -> None:
        engines = self._builders()
        builder = engines[index]
        builder.add_docs([(1, "abc abc"), (2, "abc")])
        assert [row[0] for row in builder.next_batch(0)] == ["abc"]  # a zero cap still yields one row
        assert builder.next_batch(10) is None
        assert builder.finish() == (2, 1.5)


class TestLexicalSeam:
    """The lexical surfaces dispatch through the engine."""

    def test_builder_and_tokenizer_come_from_the_engine(self) -> None:
        assert isinstance(lexical_builder(), _native.LexicalBuilder)
        assert tokenize("PostingsBuilder pthread_create") == pure_tokenize("PostingsBuilder pthread_create")
        assert tokenize("HTTPServer") == ["httpserver", "http", "server"]

    def test_the_scorer_serves_the_dispatch(self) -> None:
        builder = lexical_builder()
        builder.add_docs(LEXICAL_CORPORA["fixture"])
        (_n, avg_dl), summaries, rows = _drain_lexical(builder)
        blocks, idfs = _score_blocks_for("publish scheduler budget", summaries, rows)
        candidates = [10, 11, 12, 40]
        ranked = score_blocks(blocks, idfs, avg_dl, 5, candidates=candidates)
        assert ranked == pure_score_blocks(blocks, idfs, avg_dl, 5, candidates=candidates)
        assert {chunk for chunk, _ in ranked} <= set(candidates)


class TestFoldedBytes:
    """The one folded stream both engines consume."""

    def test_matches_the_tokenizer_fold(self) -> None:
        for text in ("Hello\r\nWorld", "İstanbul ısı", "plain"):  # noqa: RUF001
            grams = set(iter_byte_trigrams(folded_bytes(text)))
            assert grams == unique_code_grams(text, folded=True)


class TestProtocol23RowBuilders:
    """Row-tuple drainers and raw-doc gram feeding match the canonical builder surfaces bit-for-bit."""

    def test_postings_raw_docs_and_rows_match_folded_batches(self) -> None:
        docs = [(i + 1, f"Alpha\r\nBeta_{i} İstanbul café {i}") for i in range(12)]
        raw = _native.PostingsBuilder()
        raw.add_raw_docs(docs)
        folded = _native.PostingsBuilder()
        folded.add_docs([(doc_id, folded_bytes(text)) for doc_id, text in docs])
        raw_rows: list[tuple[int, int, bytes, int, int, int]] = []
        while (batch := raw.next_posting_rows(7, 1, 64)) is not None:
            raw_rows.extend(batch)
        expected: list[tuple[int, int, bytes, int, int, int]] = []
        while (batch := folded.next_batch(64)) is not None:
            expected.extend((7, gram, blob, 1, count, len(blob)) for gram, blob, count in batch)
        assert raw_rows == expected

    def test_lexical_row_drainers_match_batch_drainers(self) -> None:
        docs = LEXICAL_CORPORA["fixture"]
        row_b, std_b = _native.LexicalBuilder(), _native.LexicalBuilder()
        assert row_b.add_docs(docs) == std_b.add_docs(docs)
        assert row_b.finish() == std_b.finish()
        df_rows: list[Any] = []
        while (batch := row_b.next_df_rows(5, 3)) is not None:
            df_rows.extend(batch)
        block_rows: list[Any] = []
        while (batch := row_b.next_block_rows(5, 3)) is not None:
            block_rows.extend(batch)
        expected_df: list[Any] = []
        while (batch := std_b.next_df_batch(3)) is not None:
            expected_df.extend((5, *row) for row in batch)
        expected_blocks: list[Any] = []
        while (batch := std_b.next_batch(3)) is not None:
            expected_blocks.extend((5, *row) for row in batch)
        assert df_rows == expected_df
        assert block_rows == expected_blocks


def _line(source: str, *, env: list[tuple[str, str]], **options: object) -> Any:
    """A machine over *source* with no programs and no host, run to its end."""
    machine = native.extension().ShellMachine(
        source, env=env, cwd="/", name="bash", args=[], stdin=b"", programs=[], pid=1000, **options
    )
    while machine.step([])[2][0] == "running":
        pass
    return machine


def test_the_machine_reports_an_end_state_only_when_done() -> None:
    """Mutation guarded: an end state kept from a line a budget ended, or one that names what the host sets."""
    env = [("HOME", "/"), ("PWD", "/"), ("TMPDIR", "/tmp/ann/s1")]
    done = _line("export K=v; unset HOME; L=plain", env=env)
    assert done.end_state == ("/", 2, [("K", "v")])

    ended = _line("export K=v; while :; do :; done", env=env, limits={"loop_iterations": 10})
    assert ended.end_state is None

    with pytest.raises(ValueError, match="syntax"):
        _line("if", env=env)


def test_the_bound_on_kept_variables_is_the_crates() -> None:
    bound = native.extension().SHELL_ENV_BYTES
    assert bound == 32_768
    assert native.extension().SHELL_HOST_SET == ["PWD", "TMPDIR"]
    at = _line(f"export K=$(printf '%{bound - 1}s' x)", env=[])
    assert at.end_state == ("/", bound, [("K", " " * (bound - 2) + "x")])
    over = _line(f"export K=$(printf '%{bound}s' x)", env=[])
    assert over.end_state == ("/", bound + 1, None)
