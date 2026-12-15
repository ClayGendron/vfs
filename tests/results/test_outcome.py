"""The envelope every answer shares: ``Outcome``, and what an answer with no rows does not have."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from vfs.models import EntryRow
from vfs.paths import Path
from vfs.results import ErrorKind, Outcome, ResultError, Rows, Run, Severity

_AMBIGUOUS = (
    "the truth of an answer is ambiguous: use .success for whether the call failed, "
    "or len() for whether it found anything"
)


def _fact(kind: ErrorKind, severity: Severity = Severity.error, path: str | None = None) -> ResultError:
    return ResultError(kind=kind, message=str(kind), severity=severity, path=Path(path) if path else None)


# ---------------------------------------------------------------------------
# The truth of an answer
# ---------------------------------------------------------------------------


def test_bool_of_an_answer_raises_and_names_success_and_len() -> None:
    """Breaks if any answer is given a truth: an empty success and a failure would then read alike."""
    answers = [
        Outcome(),
        Outcome(errors=[_fact(ErrorKind.not_found)]),
        Rows[EntryRow](),
        Rows[EntryRow](rows=[EntryRow(path=Path("/a"), kind="file")]),
        Run(stdout="out\n"),
    ]
    for answer in answers:
        with pytest.raises(TypeError) as raised:
            bool(answer)
        assert str(raised.value) == _AMBIGUOUS, type(answer).__name__
        with pytest.raises(TypeError):
            _ = "yes" if answer else "no"
    assert [answer.success for answer in answers] == [True, False, True, True, True]


# ---------------------------------------------------------------------------
# An answer with no rows
# ---------------------------------------------------------------------------


def test_run_has_no_length_and_no_rows() -> None:
    """Breaks if a program's answer is given rows: what it found is in what it printed."""
    run = Run(ops=("exec",), stdout="out\n")
    with pytest.raises(TypeError):
        len(run)  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError):
        run[0]  # ty: ignore[not-subscriptable]
    for name in ("rows", "next_after", "paths", "filter"):
        assert not hasattr(run, name), name
    assert set(Run.model_fields) == {
        "ops",
        "errors",
        "stdout",
        "stderr",
        "saved",
        "exit_code",
        "statuses",
        "fuel_used",
    }
    assert set(Outcome.model_fields) == {"ops", "errors"}


# ---------------------------------------------------------------------------
# What the envelope derives and keeps
# ---------------------------------------------------------------------------


def test_the_envelope_derives_its_verdict_from_its_errors() -> None:
    clean = Outcome(ops=("ls", "grep"))
    assert (clean.success, clean.op, clean.failures, clean.warnings, clean.error_message) == (True, None, [], [], "")
    warned = Outcome(ops=("ls",), errors=[_fact(ErrorKind.unavailable, Severity.warning)])
    assert (warned.success, warned.op, len(warned.warnings), warned.failures) == (True, "ls", 1, [])
    failed = Outcome(ops=("ls",), errors=[_fact(ErrorKind.not_found), _fact(ErrorKind.unavailable, Severity.warning)])
    assert (failed.success, len(failed.failures), len(failed.warnings)) == (False, 1, 1)
    assert failed.error_message != ""
    # A stored verdict is never trusted: the errors decide.
    assert (
        Outcome.model_validate({"success": True, "errors": [_fact(ErrorKind.not_found).model_dump()]}).success is False
    )


def test_the_envelope_merges_ops_and_errors_and_keeps_its_type() -> None:
    first = Run(ops=("exec",), errors=[_fact(ErrorKind.unavailable, Severity.warning, "/a")])
    second = Run(ops=("exec",), errors=[_fact(ErrorKind.not_found, path="/b")])
    merged = Outcome.merge([first, second])
    assert type(merged) is Outcome
    assert merged.ops == ("exec",)
    assert [error.kind for error in merged.errors] == [ErrorKind.unavailable, ErrorKind.not_found]
    assert Outcome.merge([], op="ls").ops == ("ls",)
    # A branch that failed and produced nothing is demoted beside one that succeeded.
    survived = Outcome.merge_branches([first, second])
    assert survived.success is True
    assert [error.severity for error in survived.errors] == [Severity.warning, Severity.warning]


def test_the_envelope_rebases_its_errors_and_survives_the_payload() -> None:
    answer = Outcome(ops=("ls",), errors=[_fact(ErrorKind.not_found, path="/a")], note="kept")
    mounted = answer.with_mount("/m")
    assert type(mounted) is Outcome
    assert [(error.path, error.source) for error in mounted.errors] == [("/m/a", "/m")]
    assert mounted.without_mount("/m").errors[0].path == "/a"
    back = Outcome.from_payload(answer.to_payload(), strict=True)
    assert back == answer
    assert back.model_extra == {"note": "kept"}
    assert Outcome.from_payload("no payload").success is False
    assert str(answer) == answer.to_str()


def test_a_rebase_by_no_mount_and_a_validation_of_an_answer_hand_back_the_answer() -> None:
    """Breaks if an empty mount copies or restamps the answer, or an answer handed to its own type is rebuilt."""
    answer = Outcome(ops=("ls",), errors=[_fact(ErrorKind.not_found, path="/a")])
    assert answer.with_mount("") is answer
    assert answer.without_mount("") is answer
    assert answer.without_mount("/") is answer
    assert answer.with_mount("/").errors[0].source == "/"
    assert Outcome.model_validate(answer) is answer
    # What is no mapping reaches pydantic as it came, and an answer of another type is no answer of this one.
    for other in ("no payload", answer):
        with pytest.raises(ValidationError):
            Run.model_validate(other)


def test_the_bare_envelope_checks_a_budget_and_never_cuts_its_errors() -> None:
    """Breaks if a budget is ignored unchecked on the bare envelope, or cuts the errors that are its whole text."""
    errors = [_fact(ErrorKind.not_found, Severity.warning, path=f"/w{i}") for i in range(3)]
    answer = Outcome(ops=("delete",), errors=errors)
    assert answer.to_str(budget=1) == answer.to_str()
    assert answer.to_str().count("\n") == 2
    with pytest.raises(ValueError, match="budget"):
        answer.to_str(budget=0)
    rolled = answer.to_str(max_errors=1).split("\n")
    assert len(rolled) == 2
    assert rolled[1].endswith("[+2 more rolled up]")
    assert len(answer.errors) == 3
