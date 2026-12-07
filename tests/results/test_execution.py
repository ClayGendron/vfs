"""What a program returns: ``ExecResult``, its exit status for a refusal, and the lift of a plain result."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from vfs.models import Observation
from vfs.paths import Path
from vfs.results import ErrorKind, ExecResult, Result, ResultError, Severity
from vfs.results.execution import exec_result, exit_status
from vfs.shell import LineResult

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


def _rows() -> list[Observation]:
    return [Observation(path=Path("/a.txt"), kind="file"), Observation(path=Path("/d"), kind="directory")]


def _errors() -> list[ResultError]:
    return [ResultError(kind=ErrorKind.unavailable, message="slow", path=Path("/a.txt"), severity=Severity.warning)]


# ---------------------------------------------------------------------------
# The exit status of a refusal
# ---------------------------------------------------------------------------


def test_exit_status_reads_the_kind_and_its_parents() -> None:
    members = list(ErrorKind)
    assert len(members) == 26
    assert {kind: exit_status(kind) for kind in members} == {kind: _EXPECTED.get(kind, 126) for kind in members}
    assert exit_status("vfs.invalid.unindexable_pattern") == 2
    assert exit_status("vfs.budget_exhausted.truncated") == 137
    assert exit_status("vfs.budget_exhausted.authority") == 126
    assert exit_status("vfs.unavailable.dns") == 126
    assert exit_status("vfs.invalid.something_newer") == 2
    assert exit_status("x.vendor.oops") == 126


# ---------------------------------------------------------------------------
# The rebase keeps a subclass
# ---------------------------------------------------------------------------


def test_the_rebase_keeps_a_subclass_and_its_fields() -> None:
    fields = {"ops": ("exec",), "observations": _rows(), "errors": _errors()}
    printed = ExecResult(**fields, stdout="out\n", stderr="err\n", exit_code=3)
    plain = Result(**fields)
    for rebase in (
        lambda r: r.with_mount("/m"),
        lambda r: r.with_mount("/"),
        lambda r: r.with_mount("/m").without_mount("/m"),
    ):
        kept, today = rebase(printed), rebase(plain)
        assert type(kept) is ExecResult
        assert (kept.stdout, kept.stderr, kept.exit_code) == ("out\n", "err\n", 3)
        assert (kept.observations, kept.errors, kept.next_after) == (today.observations, today.errors, today.next_after)
    assert printed.observations[0].path == "/a.txt"


# ---------------------------------------------------------------------------
# The result itself
# ---------------------------------------------------------------------------


def test_an_exec_result_prints_its_streams_then_its_facts() -> None:
    assert ExecResult(stdout="out\n", stderr="err\n").to_str() == "out\nerr\n"
    fact = [ResultError(kind=ErrorKind.permission_denied, message="no")]
    as_a_line = LineResult(stdout="out\n", stderr="err\n", errors=fact).to_str()
    assert ExecResult(stdout="out\n", stderr="err\n", errors=fact).to_str() == as_a_line


def test_an_exec_result_survives_the_payload() -> None:
    printed = ExecResult(stdout="é\n", stderr="warn\n", exit_code=1, observations=_rows(), errors=_errors())
    assert ExecResult.from_payload(printed.to_payload()) == printed


def test_an_exit_status_outside_a_byte_is_a_fault() -> None:
    for status in (256, -1):
        with pytest.raises(ValidationError):
            ExecResult(exit_code=status)
    assert ExecResult(exit_code=255).exit_code == 255


# ---------------------------------------------------------------------------
# The lift
# ---------------------------------------------------------------------------


def test_the_lift_keeps_an_exec_result_and_mends_a_failed_status_zero() -> None:
    printed = ExecResult(stdout="x", exit_code=1)
    assert exec_result(printed) is printed
    failed = exec_result(ExecResult(errors=[ResultError(kind=ErrorKind.not_found, message="gone")]))
    assert failed.exit_code == 127
    kept = ExecResult(errors=[ResultError(kind=ErrorKind.not_found, message="gone")], exit_code=9)
    assert exec_result(kept).exit_code == 9


def test_the_lift_carries_a_plain_result_and_drops_extras_named_like_its_fields() -> None:
    plain = Result(ops=("exec",), observations=_rows(), errors=_errors(), stdout="lost", exit_code=999, grants=["kept"])
    lifted = exec_result(plain)
    assert type(lifted) is ExecResult
    assert (lifted.stdout, lifted.stderr, lifted.exit_code) == ("", "", 0)
    assert (lifted.ops, lifted.observations, lifted.errors) == (plain.ops, plain.observations, plain.errors)
    assert lifted.model_extra == {"grants": ["kept"]}
    refused = exec_result(Result(ops=("exec",), errors=[ResultError(kind=ErrorKind.invalid, message="no")]))
    assert (refused.success, refused.exit_code) == (False, 2)


def test_the_lift_keeps_the_streams_and_status_of_a_subclass_that_holds_them() -> None:
    line = LineResult(stdout="line out\n", stderr="line err\n", exit_code=4, observations=_rows())
    lifted = exec_result(line)
    assert type(lifted) is ExecResult
    assert (lifted.stdout, lifted.stderr, lifted.exit_code) == ("line out\n", "line err\n", 4)
    assert (lifted.ops, lifted.observations) == (("cli",), line.observations)
    assert "statuses" not in (lifted.model_extra or {})
    failed = LineResult(stdout="half\n", errors=[ResultError(kind=ErrorKind.timeout, message="late")])
    assert (exec_result(failed).stdout, exec_result(failed).exit_code) == ("half\n", 124)
    with pytest.raises(ValidationError):
        exec_result(LineResult(exit_code=300))
