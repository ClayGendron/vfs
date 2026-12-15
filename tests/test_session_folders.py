"""The path of a session's folder: an owner id as one segment, and the names beneath ``/tmp``."""

from __future__ import annotations

import hashlib
import itertools
import unicodedata
from urllib.parse import unquote_to_bytes

import pytest

from vfs.authority import Authority, Principal
from vfs.exceptions import ValidationError
from vfs.paths import MAX_PATH_LENGTH, MAX_SEGMENT_LENGTH, Path, normalize_path, validate_path
from vfs.result_errors import ErrorKind, classified
from vfs.results import Outcome
from vfs.session_folders import (
    OUTPUT_DIRECTORY,
    SESSION_FOLDER_SLICE,
    TMP_ROOT,
    beneath_tmp,
    new_output_stem,
    output_path,
    owner_segment,
    session_temp_path,
    with_folder_hint,
)
from vfs.session_ids import check_session_id

# The segment each id gives today. A change to the rule that moves one of these moves a stored folder.
LISTED_SEGMENTS = {
    "ann": "ann",
    "audience:42": "audience:42",
    "system": "system",
    "ada@example.com": "ada@example.com",
    "ann+work@example.com": "ann+work@example.com",
    "auth0/ada": "auth0%2Fada",
    "auth0|5f7c8ec7": "auth0%7C5f7c8ec7",
    "ann%2Fbob": "ann%252Fbob",
    "auth0%2Fada": "auth0%252Fada",
    "=abc": "%3Dabc",
    "ada lovelace ": "ada%20lovelace%20",
    ".vfs": "%2Evfs",
    "..": "%2E.",
    "josé": "josé",
    "josé": "jose%CC%81",
    "ada‮gnp.exe": "ada%E2%80%AEgnp.exe",
    "ada\x07": "ada%07",
    "x­̇": "x%C2%AD%CC%87",
    "a" * 255: "a" * 255,
    "/" * 255: "=" + hashlib.sha256(b"/" * 255).hexdigest(),
    "中" * 85: "中" * 85,
    "\U0001f600" * 255: "=" + hashlib.sha256(("\U0001f600" * 255).encode()).hexdigest(),
}

HOSTILE_PIECES = ("a", "/", "%", "%2F", "=", " ", "­", "̇", "é", "é", ".", "D", ":")


def kept_exactly(segment: str) -> bool:
    """Whether a path keeps *segment* as one segment, byte for byte."""
    if len(segment.encode()) > MAX_SEGMENT_LENGTH:
        return False
    return normalize_path("/" + segment) == "/" + segment and validate_path("/" + segment)[0]


def read_back(segment: str) -> str:
    return unquote_to_bytes(segment).decode()


# ---------------------------------------------------------------------------
# The owner's segment
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("owner_id", ["ann", "audience:42", "system", "ada@example.com", "ann+work@example.com"])
def test_a_common_owner_id_is_its_own_segment(owner_id: str) -> None:
    assert owner_segment(owner_id) == owner_id


@pytest.mark.parametrize(
    ("owner_id", "segment"),
    [("auth0/ada", "auth0%2Fada"), ("auth0|5f7c8ec7", "auth0%7C5f7c8ec7"), (".vfs", "%2Evfs"), ("a%b", "a%25b")],
)
def test_an_id_a_segment_cannot_hold_is_escaped_and_reads_back(owner_id: str, segment: str) -> None:
    assert owner_segment(owner_id) == segment
    assert read_back(segment) == owner_id


def test_a_name_in_nfc_is_kept_and_the_same_name_in_nfd_is_escaped() -> None:
    composed = unicodedata.normalize("NFC", "josé")
    decomposed = unicodedata.normalize("NFD", "josé")

    assert owner_segment(composed) == composed
    assert owner_segment(decomposed) == "jose%CC%81"


def test_an_escape_a_combining_mark_would_fold_takes_the_plain_form() -> None:
    # The soft hyphen escapes to an escape ending in D, and a kept U+0307 would fold with that D.
    owner_id = "x­̇"

    made = owner_segment(owner_id)

    assert made == "x%C2%AD%CC%87"
    assert kept_exactly(made)
    assert read_back(made) == owner_id


@pytest.mark.parametrize("owner_id", ["/" * 255, "\U0001f600" * 255, "%" * 200])
def test_an_id_too_long_to_escape_is_a_digest(owner_id: str) -> None:
    made = owner_segment(owner_id)

    assert made == "=" + hashlib.sha256(owner_id.encode()).hexdigest()
    assert kept_exactly(made)


def test_no_two_of_seventy_thousand_hostile_ids_share_a_segment() -> None:
    ids = {
        "".join(pieces)
        for count in range(1, 5)
        for pieces in itertools.product(HOSTILE_PIECES, repeat=count)
        if count < 4 or pieces[0] in HOSTILE_PIECES[:10]
    }
    assert len(ids) > 20_000

    by_segment: dict[str, str] = {}
    for owner_id in ids:
        made = owner_segment(owner_id)
        assert kept_exactly(made), owner_id
        assert read_back(made) == owner_id
        assert by_segment.setdefault(made, owner_id) == owner_id

    assert len(by_segment) == len(ids)


@pytest.mark.parametrize("owner_id", list(LISTED_SEGMENTS))
def test_every_segment_passes_the_rule_for_a_session_id(owner_id: str) -> None:
    assert check_session_id(owner_segment(owner_id)) == owner_segment(owner_id)


def test_the_longest_folder_path_is_516_bytes() -> None:
    longest = session_temp_path("中" * 85, "b" * 255)

    assert len(longest.encode()) == 516
    assert len(session_temp_path("/" * 255, "b" * 255).encode()) < 516
    assert len(longest.encode()) < MAX_PATH_LENGTH
    assert validate_path(longest)[0]


def test_a_thousand_output_stems_are_a_thousand_different_and_each_twenty_six_characters() -> None:
    stems = {new_output_stem() for _ in range(1_000)}

    assert len(stems) == 1_000
    assert all(len(stem) == 26 and stem.isalnum() and stem == stem.lower() for stem in stems)


def test_the_longest_output_path_is_561_bytes_and_lawful() -> None:
    folder = session_temp_path("中" * 85, "b" * 255)
    stem = new_output_stem()

    longest = output_path(folder, stem, "stdout")

    assert longest == f"{folder}/output/{stem}.stdout.txt"
    assert output_path(folder, stem, "stderr") == f"{folder}/{OUTPUT_DIRECTORY}/{stem}.stderr.txt"
    assert len(longest.encode()) == 561 < MAX_PATH_LENGTH
    assert validate_path(longest)[0]


@pytest.mark.parametrize(("owner_id", "segment"), list(LISTED_SEGMENTS.items()))
def test_the_segments_of_the_listed_ids_are_unchanged(owner_id: str, segment: str) -> None:
    assert owner_segment(owner_id) == segment


# ---------------------------------------------------------------------------
# A folder's path
# ---------------------------------------------------------------------------


def test_a_folder_is_tmp_the_owners_segment_and_the_id() -> None:
    assert TMP_ROOT == "/tmp"
    assert session_temp_path("ann", "s1") == "/tmp/ann/s1"
    assert session_temp_path("auth0/ada", "thread-7.2") == "/tmp/auth0%2Fada/thread-7.2"
    assert SESSION_FOLDER_SLICE == 1_000


@pytest.mark.parametrize("id", ["a/b", "", "..", ".vfs", " x"])
def test_session_temp_path_refuses_an_unlawful_id(id: str) -> None:
    with pytest.raises(ValidationError) as refusal:
        session_temp_path("ann", id)

    assert refusal.value.result is not None
    assert [error.kind for error in refusal.value.result.errors] == [ErrorKind.invalid]


@pytest.mark.parametrize(
    ("path", "answer"),
    [
        ("/tmp", True),
        ("/tmp/ann", True),
        ("/tmp/ann/s1/out.txt", True),
        ("/.vfs/trash/tmp/ann/s1/out.txt", True),
        ("/.vfs/trash/tmp", True),
        ("/tmp-x/f", False),
        ("/tmp0", False),
        ("/tmpx", False),
        ("/", False),
        ("/docs/tmp", False),
        ("/.vfs/trash/docs/a.md", False),
    ],
)
def test_beneath_tmp_is_tmp_and_what_lies_under_it_at_the_path_addressed(path: str, answer: bool) -> None:
    assert beneath_tmp(path) is answer


# ---------------------------------------------------------------------------
# The hint on a refusal
# ---------------------------------------------------------------------------

ANN = Authority.of(Principal("ann"))
IN_S2 = ANN.in_session("/tmp/ann/s2")
THROUGH = "; the temporary directory of this session is /tmp/ann/s2"
THROUGH_NONE = "; this call was made through no session, and a temporary directory is reached only through its session"


def refusal(kind: ErrorKind, path: str) -> Outcome:
    return Outcome(ops=("read",), errors=[classified(kind, Path(path))])


@pytest.mark.parametrize("kind", [ErrorKind.not_found, ErrorKind.permission_denied])
@pytest.mark.parametrize("path", ["/tmp", "/tmp/ann", "/tmp/ann/s1/out.txt", "/.vfs/trash/tmp/ann/s1/out.txt"])
def test_a_refusal_beneath_tmp_names_the_callers_folder(kind: ErrorKind, path: str) -> None:
    plain = refusal(kind, path)

    hinted = with_folder_hint(plain, IN_S2)

    (error,) = hinted.errors
    assert error.kind == kind
    assert error.message == plain.errors[0].message + THROUGH
    assert error.data is not None
    assert error.data["temp_path"] == "/tmp/ann/s2"
    assert error.path == path


def test_a_refusal_through_no_session_says_so() -> None:
    hinted = with_folder_hint(refusal(ErrorKind.not_found, "/tmp/ann/s1/out.txt"), ANN)

    (error,) = hinted.errors
    assert error.message.endswith(THROUGH_NONE)
    assert error.data == {"temp_path": None}


@pytest.mark.parametrize("path", ["/tmp/ann/s2", "/tmp/ann/s2/out.txt", "/.vfs/trash/tmp/ann/s2/out.txt", "/docs/a.md"])
def test_a_refusal_in_the_callers_own_folder_or_outside_tmp_is_left_as_it_is(path: str) -> None:
    plain = refusal(ErrorKind.not_found, path)

    assert with_folder_hint(plain, IN_S2) is plain


def test_a_refusal_of_another_kind_or_with_no_path_is_left_as_it_is() -> None:
    other = refusal(ErrorKind.wrong_kind, "/tmp/ann/s1")
    bare = Outcome(ops=("read",), errors=[classified(ErrorKind.not_found)])

    assert with_folder_hint(other, IN_S2) is other
    assert with_folder_hint(bare, IN_S2) is bare


def test_the_system_authority_is_given_no_hint() -> None:
    plain = refusal(ErrorKind.not_found, "/tmp/ann/s1/out.txt")

    assert with_folder_hint(plain, Authority.system()) is plain


def test_the_hint_keeps_what_the_error_already_carried_and_every_other_error() -> None:
    first = classified(ErrorKind.not_found, Path("/tmp/ann/s1/a"), target=Path("/docs/b"), data={"vfs.note": 1})
    second = classified(ErrorKind.not_found, Path("/docs/a.md"))
    plain = Outcome(ops=("move",), errors=[first, second])

    hinted = with_folder_hint(plain, IN_S2)

    assert hinted.errors[1] is second
    assert hinted.errors[0].data == {"vfs.note": 1, "vfs.target": "/docs/b", "temp_path": "/tmp/ann/s2"}
    assert hinted.ops == ("move",)


def test_a_refusal_raised_for_a_path_in_the_callers_folder_at_an_ancestor_is_left_as_it_is() -> None:
    stopped_at_tmp = classified(ErrorKind.not_found, Path("/tmp"), target=Path("/tmp/ann/s2/gone.txt"))
    plain = Outcome(ops=("read",), errors=[stopped_at_tmp])

    assert with_folder_hint(plain, IN_S2) is plain


def test_a_refusal_raised_for_another_folder_at_an_ancestor_names_the_callers_folder() -> None:
    stopped_at_tmp = classified(ErrorKind.not_found, Path("/tmp"), target=Path("/tmp/bob/s1/out.txt"))

    (error,) = with_folder_hint(Outcome(ops=("read",), errors=[stopped_at_tmp]), IN_S2).errors

    assert error.message.endswith(THROUGH)


@pytest.mark.parametrize(
    ("source", "target"),
    [("/tmp/ann/s2/a", "/tmp/bob/s1/a"), ("/tmp/bob/s1/a", "/tmp/ann/s2/a"), ("/docs/a", "/tmp/bob/s1/a")],
)
def test_a_refusal_that_names_two_paths_is_hinted_when_either_is_outside_the_folder(source: str, target: str) -> None:
    moved = classified(ErrorKind.permission_denied, Path(source), target=Path(target))

    (error,) = with_folder_hint(Outcome(ops=("move",), errors=[moved]), IN_S2).errors

    assert error.message.endswith(THROUGH)
