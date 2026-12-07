"""What a program returns: ``Run``, its exit status for a refusal, and the lift of another answer."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from vfs.models import Observation
from vfs.paths import Path
from vfs.results import ErrorKind, ResultError, Rows, Run, Severity
from vfs.results.execution import exit_status, run_of
from vfs.results.render import render_errors

# The status each member of the vocabulary maps to: the table the verb's docstring holds.
_EXPECTED: dict[ErrorKind, int] = {
    ErrorKind.invalid: 2,
    ErrorKind.unindexable_pattern: 2,
    ErrorKind.not_found: 127,
    ErrorKind.timeout: 124,
    ErrorKind.cancelled: 130,
    ErrorKind.budget_exhausted: 137,
    ErrorKind.truncated: 137,
    ErrorKind.authority_budget: 126,
}


class _Printed(Rows[Observation]):
    """An answer of another type that declares a ``Run``'s streams, with a status no byte bounds."""

    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0


def _rows() -> list[Observation]:
    return [Observation(path=Path("/a.txt"), kind="file"), Observation(path=Path("/d"), kind="directory")]


def _errors() -> list[ResultError]:
    return [ResultError(kind=ErrorKind.unavailable, message="slow", path=Path("/a.txt"), severity=Severity.warning)]


# ---------------------------------------------------------------------------
# The exit status of a refusal
# ---------------------------------------------------------------------------


def test_exit_status_reads_the_kind_and_its_parents() -> None:
    members = list(ErrorKind)
    assert len(members) == 27
    assert {kind: exit_status(kind) for kind in members} == {kind: _EXPECTED.get(kind, 126) for kind in members}
    assert exit_status("vfs.invalid.unindexable_pattern") == 2
    assert exit_status("vfs.budget_exhausted.truncated") == 137
    assert exit_status("vfs.budget_exhausted.authority") == 126
    assert exit_status("vfs.unavailable.dns") == 126
    assert exit_status("vfs.invalid.something_newer") == 2
    assert exit_status("x.vendor.oops") == 126


# ---------------------------------------------------------------------------
# The rebase keeps a Run
# ---------------------------------------------------------------------------


def test_the_rebase_keeps_a_run_and_its_fields() -> None:
    printed = Run(ops=("exec",), errors=_errors(), stdout="out\n", stderr="err\n", exit_code=3, statuses=((1, 0),))
    plain = Rows[Observation](ops=("exec",), rows=_rows(), errors=_errors())
    for rebase in (
        lambda r: r.with_mount("/m"),
        lambda r: r.with_mount("/"),
        lambda r: r.with_mount("/m").without_mount("/m"),
    ):
        kept, today = rebase(printed), rebase(plain)
        assert type(kept) is Run
        assert (kept.stdout, kept.stderr, kept.exit_code, kept.statuses) == ("out\n", "err\n", 3, ((1, 0),))
        assert kept.errors == today.errors
    assert printed.with_mount("/m").errors[0].path == "/m/a.txt"
    assert printed.errors[0].path == "/a.txt"


# ---------------------------------------------------------------------------
# The answer itself
# ---------------------------------------------------------------------------


def test_a_run_prints_its_streams_then_its_facts() -> None:
    assert Run(stdout="out\n", stderr="err\n").to_str() == "out\nerr\n"
    fact = [ResultError(kind=ErrorKind.permission_denied, message="no")]
    assert Run(stdout="out\n", stderr="err\n", errors=fact).to_str() == f"out\nerr\n\n{render_errors(fact)}"
    with pytest.raises(ValueError, match="unknown field 'nope'"):
        Run(stdout="out\n").to_str(projection=["nope"])


def test_a_run_survives_the_payload() -> None:
    printed = Run(ops=("cli",), stdout="é\n", stderr="warn\n", exit_code=1, statuses=((0,), (1, 0)), errors=_errors())
    back = Run.from_payload(printed.to_payload(), strict=True)
    assert type(back) is Run
    assert back == printed
    assert back.statuses == ((0,), (1, 0))


def test_a_run_has_no_merge() -> None:
    """Guards: runs merged into one whose streams and status are silently empty."""
    ran = Run(ops=("exec",), stdout="out\n", exit_code=1)
    for merge in (Run.merge, Run.merge_branches):
        with pytest.raises(TypeError, match="a Run is not merged: one program ran, and its output is not joined"):
            merge([ran, ran])
    with pytest.raises(TypeError, match="a Run is not merged"):
        Run.merge([], op="exec")


def test_an_exit_status_outside_a_byte_is_a_fault() -> None:
    for status in (256, -1):
        with pytest.raises(ValidationError):
            Run(exit_code=status)
    assert Run(exit_code=255).exit_code == 255


# ---------------------------------------------------------------------------
# The lift
# ---------------------------------------------------------------------------


def test_the_lift_keeps_a_run_and_mends_a_failed_status_zero() -> None:
    printed = Run(stdout="x", exit_code=1)
    assert run_of(printed) is printed
    failed = run_of(Run(errors=[ResultError(kind=ErrorKind.not_found, message="gone")]))
    assert failed.exit_code == 127
    kept = Run(errors=[ResultError(kind=ErrorKind.not_found, message="gone")], exit_code=9)
    assert run_of(kept).exit_code == 9


def test_the_lift_carries_a_plain_answer_without_its_rows_and_drops_extras_named_like_its_fields() -> None:
    plain = Rows[Observation](
        ops=("exec",),
        rows=_rows(),
        errors=_errors(),
        stdout="lost",
        exit_code=999,
        fuel_used=7,
        grants=["kept"],
    )
    lifted = run_of(plain)
    assert type(lifted) is Run
    assert (lifted.stdout, lifted.stderr, lifted.exit_code, lifted.statuses, lifted.fuel_used) == ("", "", 0, (), 0)
    assert (lifted.ops, lifted.errors) == (plain.ops, plain.errors)
    assert lifted.model_extra == {"grants": ["kept"]}
    assert "rows" not in lifted.model_dump()
    refused = run_of(Rows[Observation](ops=("exec",), errors=[ResultError(kind=ErrorKind.invalid, message="no")]))
    assert (refused.success, refused.exit_code) == (False, 2)


def test_the_lift_keeps_the_streams_and_status_of_a_type_that_declares_them() -> None:
    answer = _Printed(ops=("exec",), stdout="its out\n", stderr="its err\n", exit_code=4, rows=_rows())
    lifted = run_of(answer)
    assert type(lifted) is Run
    assert (lifted.stdout, lifted.stderr, lifted.exit_code) == ("its out\n", "its err\n", 4)
    assert lifted.ops == ("exec",)
    assert not lifted.model_extra
    failed = _Printed(stdout="half\n", errors=[ResultError(kind=ErrorKind.timeout, message="late")])
    assert (run_of(failed).stdout, run_of(failed).exit_code) == ("half\n", 124)
    with pytest.raises(ValidationError):
        run_of(_Printed(exit_code=300))
