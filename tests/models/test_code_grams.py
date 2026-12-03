"""Tests for the byte-trigram tokenizer and the gram plan the matcher keeps.

The load-bearing property is the module's own contract: the plan may admit
false positives but must never introduce false negatives — every required
gram of a pattern must exist in the folded index stream of any content the
pattern matches, where "matches" is decided by the matcher alone, the regex
crate behind ``compile_verifier``, which also reads the plan off its own
parse. The regression classes pin the false-negative families found by
pressure testing: NFC in the gram pipeline (not substring-stable against a
raw-content verifier), raw planning against a folded index, and unsound
group splicing. The fold rows pin the gram fold against the matcher itself:
every pair its case orbits equate folds to one key, and nothing else is
merged. The expansion classes pin the bounded variant walk: per-construct
shape rows (classes, alternations at any depth, anchor transparency), the
declared caps as cap-mutant rows, and a match-preserving mutation fuzz.
"""

from __future__ import annotations

import random
import re

import pytest

from tests.support.oracles.grams import assert_no_false_negative, branch_gram_sets, index_grams, plan_of
from vfs.models.code_grams import (
    GRAM_SIZE,
    MAX_CLASS_MEMBERS,
    MAX_VARIANT_WIDTH,
    GramAnd,
    GramAny,
    GramOr,
    folded_bytes,
    gram_fold_entries,
    iter_code_grams,
    normalize_content,
    pack_gram,
    unique_code_grams,
    unpack_gram,
)
from vfs.pattern_matching import PatternError, compile_verifier
from vfs.pattern_matching.glob import MAX_PATTERN_ARMS


def lines_found(pattern: str, content: str) -> int:
    """How many lines of *content* the case-sensitive matcher finds for *pattern*."""
    verifier = compile_verifier(pattern, fixed_strings=False, word_regexp=False, case_mode="sensitive")
    counts, _ = verifier.count_lines([content], cap=None, invert=False, budget=None)
    return counts[0]


# ---------------------------------------------------------------------------
# Tokenizer
# ---------------------------------------------------------------------------


class TestTokenizer:
    def test_pack_unpack_round_trip(self) -> None:
        gram = pack_gram(0x61, 0xCC, 0x81)
        assert unpack_gram(gram) == b"a\xcc\x81"

    def test_sliding_window_over_utf8_bytes(self) -> None:
        assert len(list(iter_code_grams("abcd"))) == 4 - GRAM_SIZE + 1
        assert list(iter_code_grams("ab")) == []

    def test_newlines_normalize_before_gramming(self) -> None:
        assert normalize_content("a\r\nb") == normalize_content("a\nb") == b"a\nb"

    def test_a_pattern_normalizes_newlines_as_a_body_does(self) -> None:
        """Guards the crate's newline normalization of a pattern's runs drifting from :func:`normalize_content`.

        Every other code point is left as it is, so a mapping added to one side alone, such as U+2028 to a line
        feed, fails here. The crate pins its half to the same pair, and every byte but ``\\r`` unchanged, in
        ``a_run_normalizes_newlines_as_a_body_does``. A pattern reaches
        the walk with a lone ``\\r`` only, since the matcher refuses a pattern that matches a line terminator.
        """
        assert normalize_content("a\r\nb\rc\nd\r\r\n") == b"a\nb\nc\nd\n\n"
        changed = [
            cp
            for cp in range(0x110000)
            if cp != 0x0D and not 0xD800 <= cp <= 0xDFFF and normalize_content(chr(cp)) != chr(cp).encode("utf-8")
        ]
        assert changed == []
        for pattern, body in [
            ("ab\rcd",) * 2,
            ("abc\r",) * 2,
            ("\rabc",) * 2,
            ("x\ry\rz\r",) * 2,
            ("ab\r()\rcd", "ab\r\rcd"),
        ]:
            verifier = compile_verifier(pattern, fixed_strings=False, word_regexp=False, case_mode="insensitive")
            assert verifier.gram_plan() == [sorted(index_grams(body))], repr(pattern)

    def test_a_lone_surrogate_meters_instead_of_raising(self) -> None:
        # A surrogate-carrying str (a pattern literal, a surrogatepass
        # decode) grams as the WTF-8 bytes the verify spelling produces.
        assert normalize_content("abc\ud800def") == "abc\ud800def".encode("utf-8", "surrogatepass")

    def test_the_stream_is_raw_codepoints_never_normalized(self) -> None:
        # The matcher is codepoint-exact over raw content and never unifies
        # canonical-equivalent forms, so neither does the index.
        nfc = "caf\u00e9 au lait"
        nfd = "cafe\u0301 au lait"
        assert lines_found("caf\u00e9", nfd) == 0  # the matcher can't match cross-form
        assert unique_code_grams(nfc) != unique_code_grams(nfd)

    def test_folding_lowercases_the_stream(self) -> None:
        assert index_grams("FOO BAR") == unique_code_grams("foo bar")


# ---------------------------------------------------------------------------
# The fold is the matcher's case orbits
# ---------------------------------------------------------------------------


def test_every_pair_the_matcher_equates_folds_to_one_key() -> None:
    """Each table entry: the matcher ignoring case equates source and image, and the two fold to one key.

    Guards a fold that keeps apart a pair the matcher equates, which rules out a file the matcher returns.
    """
    tried, failures = 0, []
    for source, image in gram_fold_entries():
        tried += 1
        letter, folded = chr(source), chr(image)
        matcher = compile_verifier(letter, fixed_strings=True, word_regexp=False, case_mode="insensitive")
        counts, _ = matcher.count_lines([folded], cap=1, invert=False, budget=None)
        if not counts[0] or folded_bytes(letter) != folded_bytes(folded):
            failures.append((hex(source), hex(image)))
    assert (tried, failures) == (1_484, [])


def test_a_lone_surrogate_folds_as_its_bytes() -> None:
    """A body the host decoded with ``surrogatepass`` folds its letters and keeps the surrogate's bytes."""
    assert folded_bytes("A\ud800B") == "a\ud800b".encode("utf-8", "surrogatepass")


def test_the_gram_stream_keeps_apart_what_the_matcher_keeps_apart() -> None:
    """Full casefolding and the Turkic pre-fold merge letters the matcher keeps apart; the gram fold does not."""
    assert folded_bytes("Stra\u00dfe \u0130 \u0131 \ufb01") == "stra\u00dfe \u0130 \u0131 \ufb01".encode()


# ---------------------------------------------------------------------------
# Regression 1 — NFC in the gram pipeline was a false-negative engine
# ---------------------------------------------------------------------------
# The verifier is re over RAW content and NFC is not substring-stable, so a
# normalized index stream lacked the grams of spans the verifier matched.
# The stream is now raw folded codepoints; these pin the confirmed repros.


class TestRawStreamNoNormalization:
    def test_same_form_patterns_match_same_form_content(self) -> None:
        assert_no_false_negative("cafe\u0301", "un cafe\u0301 noir")
        assert_no_false_negative("caf\u00e9", "un caf\u00e9 noir")

    def test_ascii_pattern_matches_decomposed_content(self) -> None:
        # The confirmed repro: pure-ASCII "abce" matches raw content where
        # an e+U+0301 follows at (2,6), but the NFC'd stream composed the
        # pair and the required gram "bce" vanished — a silent false
        # negative that dropped the file from grep candidates.
        assert_no_false_negative("abce", "xxabce\u0301yy")

    def test_casefold_never_mints_composition_sites(self) -> None:
        # Folding U+00DF (sharp s) to "ss" used to create a fresh s+mark
        # pair that NFC then composed into U+015B, destroying the
        # mark-adjacent grams.
        assert_no_false_negative("\u0301abc", "zz\u00df\u0301abczz")

    def test_combining_mark_group_still_splices_into_the_run(self) -> None:
        # Group transparency is codepoint-level now: e + ( U+0301 ) equals
        # the decomposed spelling, not the composed U+00E9 one.
        grouped = plan_of("cafe(\u0301)x")
        assert grouped.required_grams() == plan_of("cafe\u0301x").required_grams()
        assert grouped.required_grams() != plan_of("caf\u00e9x").required_grams()

    def test_decomposed_content_fuzz_never_false_negative(self) -> None:
        # Seeded port of the fuzzer that found this family (~62/5,495 cases
        # failed under the NFC pipeline): patterns sliced from raw content
        # rich in combining marks and fold-expanding codepoints.
        rng = random.Random(0x024)
        alphabet = "abce\u00df\u0301\u0307\u00e9\u0130\u0131"
        for _ in range(400):
            content = "".join(rng.choice(alphabet) for _ in range(rng.randint(4, 16)))
            length = rng.randint(3, min(6, len(content)))
            start = rng.randint(0, len(content) - length)
            pattern = re.escape(content[start : start + length])
            assert_no_false_negative(pattern, content)


# ---------------------------------------------------------------------------
# Regression 2 — planning is always folded
# ---------------------------------------------------------------------------


class TestAlwaysFoldedPlanning:
    def test_case_sensitive_pattern_plans_against_the_folded_stream(self) -> None:
        # Raw grams for "Foo" do not exist in a folded index; planning must
        # fold and let the final verify enforce case.
        assert_no_false_negative("Foo", "Foo bar")

    def test_every_case_mode_produces_the_same_plan(self) -> None:
        expected = plan_of("foo!bar").required_grams()
        assert plan_of("Foo!Bar").required_grams() == expected
        assert plan_of("(?i)foo!bar").required_grams() == expected
        assert plan_of("(?i:foo!bar)").required_grams() == expected

    def test_fixed_strings_fold_too(self) -> None:
        assert plan_of("Foo Bar", fixed_strings=True).required_grams() == unique_code_grams("foo bar")

    def test_folding_can_shorten_below_gram_size_and_flip_to_any(self) -> None:
        # KELVIN SIGN is 3 UTF-8 bytes raw but folds to one-byte 'k': a
        # pattern that looks indexable can fold below GRAM_SIZE.
        pattern = "\u212a\u212a"
        assert len(pattern.encode()) >= GRAM_SIZE
        assert isinstance(plan_of(pattern, fixed_strings=True), GramAny)


# ---------------------------------------------------------------------------
# Regression 3 — non-literal group bodies spliced as if adjacent
# ---------------------------------------------------------------------------


class TestGroupSplicing:
    def test_wildcard_group_breaks_adjacency_on_both_sides(self) -> None:
        # The confirmed bug: "abc(.)def" demanded grams bcd/cde, which the
        # folded index of matching content "abcXdef" lacks.
        query = plan_of("abc(.)def")
        assert query.required_grams() == unique_code_grams("abc") | unique_code_grams("def")
        assert_no_false_negative("abc(.)def", "zzabcXdefzz")

    def test_partial_inner_run_is_not_extended_to_the_group_edges(self) -> None:
        # The over-claim variant: "abc(d.)ghi" once required grams cdg and
        # dgh. The guaranteed "d" joins abc; the wildcard still severs.
        query = plan_of("abc(d.)ghi")
        assert query.required_grams() == unique_code_grams("abcd") | unique_code_grams("ghi")
        assert_no_false_negative("abc(d.)ghi", "zzabcdXghizz")

    def test_over_cap_class_group_breaks_adjacency(self) -> None:
        # [0-9] exceeds MAX_CLASS_MEMBERS, so the group's class keeps its
        # adjacency break; small classes fork variants instead.
        query = plan_of("abc([0-9])def")
        assert query.required_grams() == unique_code_grams("abc") | unique_code_grams("def")
        assert_no_false_negative("abc([0-9])def", "zzabc5defzz")

    def test_nested_group_splices_its_guaranteed_prefix(self) -> None:
        # Groups are transparent: "de" joins abc; the wildcard still severs
        # before ghi, so no gram spanning the unknown byte is claimed.
        query = plan_of("abc(d(e.))ghi")
        assert query.required_grams() == unique_code_grams("abcde") | unique_code_grams("ghi")
        assert_no_false_negative("abc(d(e.))ghi", "zzabcdeXghizz")

    def test_capturing_alternation_composes_with_context(self) -> None:
        # A capture is its body: the alternation inside it forks one
        # variant per arm, each composed with the literals around it.
        query = plan_of("abc(xx|yy)def")
        assert branch_gram_sets(query) == {
            frozenset(unique_code_grams("abcxxdef")),
            frozenset(unique_code_grams("abcyydef")),
        }
        assert_no_false_negative("abc(xx|yy)def", "zzabcyydefzz")

    def test_group_with_no_runs_does_not_leave_the_buffer_running(self) -> None:
        # A non-empty body yielding no runs must still break the outer run:
        # "abcXYdef" matches but its index has no gram spanning the group.
        query = plan_of("abc(..)def")
        assert query.required_grams() == unique_code_grams("abc") | unique_code_grams("def")
        assert_no_false_negative("abc(..)def", "zzabcXYdefzz")

    def test_empty_group_stays_transparent(self) -> None:
        query = plan_of("abc()def")
        assert query.required_grams() == index_grams("abcdef")
        assert_no_false_negative("abc()def", "zzabcdefzz")

    def test_nested_pure_literal_groups_stay_transparent(self) -> None:
        query = plan_of("foo((bar))baz")
        assert query.required_grams() == index_grams("foobarbaz")

    def test_group_fuzz_holds_the_no_false_negative_invariant(self) -> None:
        # Bounded, seeded port of the fuzzer that found this family: take a
        # slice of the content as the pattern, wrap an interior span in a
        # group, and usually opacify one grouped char — the pattern still
        # matches the content, so its required grams must be in the index.
        rng = random.Random(0x072)
        alphabet = "abcdef"
        for _ in range(500):
            content = "".join(rng.choice(alphabet) for _ in range(rng.randint(6, 24)))
            length = rng.randint(4, min(8, len(content)))
            start = rng.randint(0, len(content) - length)
            span = content[start : start + length]
            i = rng.randint(1, length - 2)
            j = rng.randint(i, length - 1)
            inner = span[i:j]
            if inner and rng.random() < 0.75:
                k = rng.randrange(len(inner))
                inner = inner[:k] + rng.choice((".", "[a-f]")) + inner[k + 1 :]
            pattern = f"{span[:i]}({inner}){span[j:]}"
            assert_no_false_negative(pattern, content)


# ---------------------------------------------------------------------------
# Planner structure
# ---------------------------------------------------------------------------


class TestPlannerStructure:
    def test_literal_pattern_is_a_conjunction(self) -> None:
        query = plan_of("hello")
        assert isinstance(query, GramAnd)
        assert query.required_grams() == unique_code_grams("hello")

    def test_top_level_alternation_becomes_an_or(self) -> None:
        query = plan_of("foobar|bazqux")
        assert isinstance(query, GramOr)
        assert query.required_grams() == unique_code_grams("foobar") | unique_code_grams("bazqux")

    def test_an_unconstrained_branch_collapses_the_or_to_any(self) -> None:
        # "ab" folds under GRAM_SIZE, so one branch has no predicate and
        # the disjunction cannot constrain anything.
        assert isinstance(plan_of("foobar|ab"), GramAny)

    def test_zero_min_repeats_are_dropped(self) -> None:
        query = plan_of("foo(bar)*")
        assert query.required_grams() == unique_code_grams("foo")

    def test_min_one_repeats_contribute_their_body(self) -> None:
        query = plan_of("(abc)+def")
        assert query.required_grams() == unique_code_grams("abc") | unique_code_grams("def")

    def test_over_cap_character_classes_split_the_run(self) -> None:
        query = plan_of("abc[0-9]def")
        assert query.required_grams() == unique_code_grams("abc") | unique_code_grams("def")
        assert_no_false_negative("abc[0-9]def", "zzabc7defzz")

    def test_groups_are_adjacency_transparent(self) -> None:
        assert plan_of("foo(bar)baz").required_grams() == index_grams("foobarbaz")

    def test_unparseable_and_empty_patterns_degrade_to_any(self) -> None:
        with pytest.raises(PatternError):
            compile_verifier("(", fixed_strings=False, word_regexp=False, case_mode="sensitive")
        assert isinstance(plan_of(""), GramAny)
        assert isinstance(plan_of("x"), GramAny)


class TestPlannerASTArms:
    def test_query_shape_methods(self) -> None:
        any_query = plan_of("x")
        assert any_query.is_any() is True
        assert any_query.required_grams() == set()
        or_query = plan_of("foobar|bazqux")
        assert or_query.is_any() is False
        and_query = plan_of("foobar")
        assert and_query.is_any() is False

    def test_negated_literal_splits_the_run(self) -> None:
        query = plan_of("abc[^x]def")
        assert query.required_grams() == unique_code_grams("abc") | unique_code_grams("def")

    def test_dot_splits_the_run(self) -> None:
        query = plan_of("abc.def")
        assert query.required_grams() == unique_code_grams("abc") | unique_code_grams("def")
        assert_no_false_negative("abc.def", "zzabcXdefzz")

    def test_anchors_are_adjacency_transparent(self) -> None:
        # Zero-width nodes contribute no bytes and sever no adjacency; the
        # flanking literals are byte-adjacent in any actual match.
        query = plan_of(r"^abc:\bdef$")
        assert query.required_grams() == index_grams("abc:def")
        assert_no_false_negative(r"^abc:\bdef$", "abc:def")

    def test_fixed_strings_through_the_public_builder(self) -> None:
        query = plan_of("Foo Bar", fixed_strings=True)
        assert isinstance(query, GramAnd)
        assert query.required_grams() == unique_code_grams("foo bar")

    def test_inner_alternation_composes_with_context(self) -> None:
        # An inner alternation forks one variant per arm, each composed with
        # the surrounding literals; single-character arms parse as one class.
        query = plan_of("abc(?:xx|yy)def")
        assert branch_gram_sets(query) == {
            frozenset(unique_code_grams("abcxxdef")),
            frozenset(unique_code_grams("abcyydef")),
        }
        assert_no_false_negative("abc(?:xx|yy)def", "zzabcyydefzz")


# ---------------------------------------------------------------------------
# Expansion upgrades — declared caps, classes, alternations, anchors
# ---------------------------------------------------------------------------


class TestDeclaredCaps:
    def test_declared_cap_values(self) -> None:
        # The declared constants every cap-mutant row below is shaped by.
        assert MAX_CLASS_MEMBERS == 8
        assert MAX_VARIANT_WIDTH == 64

    def test_width_ceiling_matches_the_glob_surface(self) -> None:
        # Both pattern surfaces degrade at the same declared width.
        assert MAX_VARIANT_WIDTH == MAX_PATTERN_ARMS


class TestCharClassExpansion:
    def test_small_class_forks_one_variant_per_member(self) -> None:
        query = plan_of("ext[234]")
        assert branch_gram_sets(query) == {
            frozenset(unique_code_grams("ext2")),
            frozenset(unique_code_grams("ext3")),
            frozenset(unique_code_grams("ext4")),
        }
        assert_no_false_negative("ext[234]", "mount -t ext3 /dev/sda1")

    def test_folding_class_collapses_to_a_single_variant(self) -> None:
        # [fF] dedupes post-fold to one variant: [fF]oo now plans exactly
        # like (?i)foo — a plain AND on the folded run.
        query = plan_of("[fF]oo")
        assert isinstance(query, GramAnd)
        assert query.grams == frozenset(unique_code_grams("foo"))
        assert query.required_grams() == plan_of("(?i)foo").required_grams()
        assert_no_false_negative("[fF]oo", "seen Foo here")

    def test_ranges_enumerate_like_literal_members(self) -> None:
        query = plan_of("abc[x-z]def")
        assert branch_gram_sets(query) == {frozenset(unique_code_grams(f"abc{c}def")) for c in "xyz"}
        assert_no_false_negative("abc[x-z]def", "zzabcydefzz")

    def test_cap_boundary_class_expands(self) -> None:
        # Exactly MAX_CLASS_MEMBERS members expand — lowering the declared
        # cap below 8 fails this row (cap mutant).
        query = plan_of("abc[0-7]def")
        assert isinstance(query, GramOr)
        assert len(query.branches) == 8

    def test_over_cap_class_keeps_the_break(self) -> None:
        # Ten digits exceed the cap: no expansion, today's break — raising
        # the declared cap to 10+ fails this row (cap mutant).
        query = plan_of("abc[0-9]def")
        assert isinstance(query, GramAnd)
        assert query.required_grams() == unique_code_grams("abc") | unique_code_grams("def")

    def test_negated_and_category_classes_keep_the_break(self) -> None:
        for pattern in ("abc[^xy]def", r"abc[\d]def", r"abc\wdef"):
            query = plan_of(pattern)
            assert query.required_grams() == unique_code_grams("abc") | unique_code_grams("def"), pattern

    def test_multi_range_class_over_cap_post_fold(self) -> None:
        # Each range fits the cap on its own; their union (9 members after
        # the fold) exceeds it, so the class keeps its break.
        query = plan_of("abc[a-fx-z]def")
        assert query.required_grams() == unique_code_grams("abc") | unique_code_grams("def")


class TestAlternationCrossProducts:
    def test_prefix_factored_alternation_is_indexable(self) -> None:
        # The matcher's parse keeps min|max as two arms, each a variant.
        query = plan_of("min|max")
        assert branch_gram_sets(query) == {
            frozenset(unique_code_grams("min")),
            frozenset(unique_code_grams("max")),
        }
        assert_no_false_negative("min|max", "min value found")

    def test_group_alternation_composes_with_context(self) -> None:
        query = plan_of("foo_(bar|baz)")
        assert branch_gram_sets(query) == {
            frozenset(unique_code_grams("foo_bar")),
            frozenset(unique_code_grams("foo_baz")),
        }
        assert_no_false_negative("foo_(bar|baz)", "call foo_baz(x)")

    def test_anchored_group_alternation_composes(self) -> None:
        query = plan_of("^(import|from)")
        assert branch_gram_sets(query) == {
            frozenset(unique_code_grams("import")),
            frozenset(unique_code_grams("from")),
        }
        assert_no_false_negative("^(import|from)", "from vfs import base")

    def test_gramless_arm_still_collapses_the_or(self) -> None:
        # The collapse law survives the upgrades: the "#" arm can guarantee
        # no trigram, so the whole disjunction is unconstrained.
        assert isinstance(plan_of("^(#|Using)"), GramAny)

    def test_repeated_alternation_forks_standalone_arms(self) -> None:
        # Every repetition matches one arm, so at least one arm's grams
        # appear; adjacency to the context is severed by the repeat.
        query = plan_of("(foo|bar)+")
        assert branch_gram_sets(query) == {
            frozenset(unique_code_grams("foo")),
            frozenset(unique_code_grams("bar")),
        }
        assert_no_false_negative("(foo|bar)+", "barfoo run")

    def test_width_cap_arm_boundary(self) -> None:
        # 64 arms survive; a 65th degrades the whole alternation to the
        # break — raising the declared width ceiling fails this row.
        arms = [f"a{i:02d}" for i in range(65)]
        wide = plan_of("needle(" + "|".join(arms[:64]) + ")")
        assert isinstance(wide, GramOr)
        assert len(wide.branches) == 64
        over = plan_of("needle(" + "|".join(arms) + ")")
        # The parse keeps the arms' shared "a" inside each arm, so the break follows needle.
        assert isinstance(over, GramAnd)
        assert over.required_grams() == unique_code_grams("needle")


class TestAnchorTransparency:
    def test_anchors_join_runs_across_zero_width_nodes(self) -> None:
        query = plan_of(r"foo:\bbar")
        assert query.required_grams() == index_grams("foo:bar")
        assert_no_false_negative(r"foo:\bbar", "zzfoo:barzz")

    def test_boundary_wrapped_short_literal_is_one_run(self) -> None:
        query = plan_of(r"\bmin\b")
        assert isinstance(query, GramAnd)
        assert query.required_grams() == unique_code_grams("min")
        assert_no_false_negative(r"\bmin\b", "the min value")

    def test_unsatisfiable_assertion_is_vacuously_sound(self) -> None:
        # foo\bbar has no matches (word chars flank the boundary): there is
        # no content to lose, so requiring the joined grams is sound.
        assert lines_found(r"foo\bbar", "foobar") == 0
        query = plan_of(r"foo\bbar")
        assert query.required_grams() == index_grams("foobar")


class TestCompositionCaps:
    def test_junk_class_cannot_starve_a_gram_bearing_branch(self) -> None:
        # The monotonicity guard: over-cap digit classes break instead of
        # expanding, so the branch carrying every gram keeps its width.
        pattern = r" +[0-9]+\.[0-9]+% .* (Interpreter|jdk\.internal).*"
        query = plan_of(pattern)
        assert branch_gram_sets(query) == {
            frozenset(unique_code_grams(" interpreter")),
            frozenset(unique_code_grams(" jdk.internal")),
        }
        assert_no_false_negative(pattern, "  3.14% x Interpreter::run")

    def test_class_products_compose_up_to_the_ceiling(self) -> None:
        query = plan_of("[0-7][0-7]abcd")
        assert isinstance(query, GramOr)
        assert len(query.branches) == 64
        assert_no_false_negative("[0-7][0-7]abcd", "zz37abcdzz")

    def test_over_ceiling_product_degrades_the_last_node(self) -> None:
        # The third class would push the product to 128: it degrades to
        # the break and the surviving variants dedupe to one AND on "abcd"
        # — raising the width ceiling to 128+ fails this row (cap mutant).
        query = plan_of("[0-7][0-7][01]abcd")
        assert isinstance(query, GramAnd)
        assert query.grams == frozenset(unique_code_grams("abcd"))
        assert_no_false_negative("[0-7][0-7][01]abcd", "zz370abcdzz")

    def test_class_inside_branch_inside_anchored_group(self) -> None:
        query = plan_of("^(ext[23]|xfs)$")
        assert branch_gram_sets(query) == {
            frozenset(unique_code_grams("ext2")),
            frozenset(unique_code_grams("ext3")),
            frozenset(unique_code_grams("xfs")),
        }
        assert_no_false_negative("^(ext[23]|xfs)$", "ext3")


class TestUpgradeSoundness:
    def test_upgraded_plans_never_prune_matching_content(self) -> None:
        rows = [
            ("[fF]oo", "seen Foo here"),
            ("^(import|from)", "from vfs import base"),
            ("foo_(bar|baz)", "call foo_baz(x)"),
            ("MAP_(UNINITIALIZED|TYPE|SHARED_VALIDATE)", "flags & MAP_TYPE"),
            ("ext[234]|jfs|xfs", "mount -t ext3 /dev/sda1"),
            ("(?i)mutex_lock", "called Mutex_Lock(&lock)"),
            (r"^#define HWCAP[0-9]*_[A-Z0-9_]+", "#define HWCAP2_SVE2 (1 << 1)"),
        ]
        for pattern, content in rows:
            assert_no_false_negative(pattern, content)

    def test_upgrade_fuzz_holds_the_no_false_negative_invariant(self) -> None:
        # Seeded fuzz across all three upgrades: slice the content, then
        # mutate the pattern in ways that provably preserve the match —
        # fork a char into a class, fork a tail into an alternation with a
        # junk arm, anchor at content edges.
        rng = random.Random(0x100)
        alphabet = "abcdefF ßı"
        for _ in range(500):
            content = "".join(rng.choice(alphabet) for _ in range(rng.randint(6, 24)))
            length = rng.randint(4, min(10, len(content)))
            start = rng.randint(0, len(content) - length)
            span = content[start : start + length]
            parts = [re.escape(c) for c in span]
            mutation = rng.random()
            if mutation < 0.4:
                i = rng.randrange(len(span))
                if span[i].isalpha():
                    parts[i] = f"[{span[i]}{rng.choice('qz')}]"
            elif mutation < 0.8:
                i = rng.randint(1, len(span) - 1)
                junk = "".join(rng.choice("qz") for _ in range(3))
                parts[i:] = [f"({''.join(parts[i:])}|{junk})"]
            pattern = "".join(parts)
            if start == 0 and rng.random() < 0.5:
                pattern = "^" + pattern
            if start + length == len(content) and rng.random() < 0.5:
                pattern = pattern + "$"
            assert_no_false_negative(pattern, content)
