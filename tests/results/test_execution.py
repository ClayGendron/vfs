"""What a program returns: ``Run``, its exit status for a refusal, and the lift of another answer."""

from __future__ import annotations

import re
from typing import Any

import pytest
from pydantic import ValidationError

from vfs.models import EntryRow
from vfs.paths import Path
from vfs.results import ErrorKind, ResultError, Rows, Run, Severity, classified
from vfs.results.execution import NOT_RUN, exit_status, fit_run, run_of
from vfs.results.render import render_errors

_MARKER = re.compile(r"\[output truncated: (\d+) characters? removed, (\d+) rows? remaining(?:; [^\]]+)?\]")
"""The marker of a cut text, its two counts captured."""

# The status each member of the vocabulary maps to: the table the verb's docstring holds.
_EXPECTED: dict[ErrorKind, int] = {
    ErrorKind.invalid: 2,
    ErrorKind.unindexable_pattern: 2,
    ErrorKind.syntax: 2,
    ErrorKind.not_found: 127,
    ErrorKind.timeout: 124,
    ErrorKind.cancelled: 130,
    ErrorKind.budget_exhausted: 137,
    ErrorKind.truncated: 137,
    ErrorKind.authority_budget: 126,
}


class _Printed(Rows[EntryRow]):
    """An answer of another type that declares a ``Run``'s streams, with a status no byte bounds."""

    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0


def _rows() -> list[EntryRow]:
    return [EntryRow(path=Path("/a.txt"), kind="file"), EntryRow(path=Path("/d"), kind="directory")]


def _errors() -> list[ResultError]:
    return [ResultError(kind=ErrorKind.unavailable, message="slow", path=Path("/a.txt"), severity=Severity.warning)]


# ---------------------------------------------------------------------------
# The exit status of a refusal
# ---------------------------------------------------------------------------


def test_exit_status_reads_the_kind_and_its_parents() -> None:
    members = list(ErrorKind)
    assert len(members) == 29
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
    plain = Rows[EntryRow](ops=("exec",), rows=_rows(), errors=_errors())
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
# The text of a run under a budget
# ---------------------------------------------------------------------------

_NUMBERED = "".join(f"line {i}\n" for i in range(1, 1_001))
"""What a loop that echoes a thousand numbered lines prints."""
_CAT = "cat: /nope: No such file or directory\n"
"""What ``cat`` prints to standard error for a path that is not there."""
_LINE_HINT = "narrow the command or redirect it to a file"


def _cat_warning() -> ResultError:
    return classified(ErrorKind.not_found, Path("/nope"), severity=Severity.warning)


def test_a_run_under_a_budget_cuts_its_output_by_lines_and_keeps_its_facts() -> None:
    """Breaks if the cut ends inside a printed line, or drops the facts to fit."""
    ran = Run(ops=("cli",), stdout=_NUMBERED, stderr=_CAT, errors=[_cat_warning()])
    text = ran.to_str(budget=500)
    kept = "".join(f"line {i}\n" for i in range(1, 38))
    marker = f"[output truncated: 8644 characters removed, 964 rows remaining; {_LINE_HINT}]"
    assert text == f"{kept}{marker}\n\n{render_errors([_cat_warning()])}"
    assert len(text) == 497
    assert ran.stdout.count("\n") == 1_000


def test_an_exec_run_cut_names_no_hint() -> None:
    ran = Run(ops=("exec",), stdout=_NUMBERED, stderr=_CAT, errors=[_cat_warning()])
    marker = ran.to_str(budget=500).split("\n\n")[0].split("\n")[-1]
    assert marker.startswith("[output truncated: ") and marker.endswith("rows remaining]")


def test_the_marker_of_a_run_starts_its_own_line() -> None:
    ran = Run(ops=("cli",), stdout="".join(f"line {i}\n" for i in range(1, 31)))
    assert ran.to_str(budget=150) == (
        "line 1\nline 2\nline 3\nline 4\nline 5\nline 6\n"
        "[output truncated: 189 characters removed, 24 rows remaining; narrow the command or redirect it to a file]\n"
    )


def test_a_run_counts_a_line_without_its_newline() -> None:
    """Breaks if a last line printed without its newline is not counted as a row."""
    text = Run(ops=("exec",), stdout="x\n" * 200 + "end").to_str(budget=300)
    assert text == "x\n" * 118 + "[output truncated: 167 characters removed, 83 rows remaining]\n"


def test_a_run_rolls_its_facts_past_max_errors() -> None:
    warnings = [classified(ErrorKind.not_found, Path(f"/w{i}"), severity=Severity.warning) for i in range(5)]
    ran = Run(ops=("cli",), stdout="out\n", errors=warnings)
    printed, facts = ran.to_str(max_errors=1).split("\n\n")
    assert printed == "out"
    lines = facts.split("\n")
    assert len(lines) == 2
    assert lines[0] == render_errors(warnings[:1])
    assert lines[1].endswith("[+4 more rolled up]")
    assert len(ran.errors) == 5


def test_fit_run_is_the_text_and_the_head_of_each_stream() -> None:
    """Breaks if the shown head is split off by one, or a count is not the one the marker prints.

    Each count is read from the text the cut drew, never from the seam: the marker's two numbers, and the
    head of the output the text begins with. A standard output with no last newline joins the first line
    of standard error, so the seam can fall inside a kept line. A run of no op gives no hint, as ``exec`` does.
    """
    runs = [
        Run(ops=("cli",), stdout=_NUMBERED[:400], stderr=_CAT * 5, errors=[_cat_warning()]),
        Run(ops=("cli",), stdout="partial", stderr=_CAT * 8, errors=[_cat_warning()]),
        Run(ops=("exec",), stdout=_NUMBERED[:300], stderr=_CAT * 3),
        Run(ops=(), stdout=_NUMBERED[:300], stderr=_CAT * 3),
    ]
    for run in runs:
        output = run.stdout + run.stderr
        for budget in range(1, len(run.to_str()) + 2):
            fitted = fit_run(run, budget=budget, max_errors=None)
            assert fitted.hint == (_LINE_HINT if run.op == "cli" else None)
            found = _MARKER.search(fitted.text)
            if found is None:
                assert (fitted.stdout, fitted.stderr) == (run.stdout, run.stderr)
                assert (fitted.characters_removed, fitted.rows_remaining) == (0, 0)
                continue
            assert (int(found.group(1)), int(found.group(2))) == (fitted.characters_removed, fitted.rows_remaining)
            head = fitted.stdout + fitted.stderr
            assert head == output[: len(output) - fitted.characters_removed]
            assert fitted.text.startswith(head)
            assert fitted.stdout == run.stdout[: len(fitted.stdout)]
            assert fitted.stderr == "" or fitted.stdout == run.stdout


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
    plain = Rows[EntryRow](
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
    refused = run_of(Rows[EntryRow](ops=("exec",), errors=[ResultError(kind=ErrorKind.invalid, message="no")]))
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


def test_a_run_read_from_a_damaged_payload_fails_with_nonzero_status() -> None:
    """Every damaged or failing Run payload fails closed with nonzero exit_code."""
    damaged_fields: list[dict[str, Any]] = [
        {"ops": ["exec"], "exit_code": "boom", "stdout": "out"},
        {"ops": ["cli"], "exit_code": 256, "stdout": "out"},
        {"ops": ["cli"], "exit_code": -1, "stdout": "out"},
        {"ops": ["cli"], "exit_code": False, "stdout": "out"},
        {"ops": ["cli"], "exit_code": True, "stdout": "out"},
        {"ops": ["exec"], "stdout": 123, "exit_code": 1},
        {"ops": ["exec"], "stderr": ["x"], "exit_code": 1},
        {"ops": ["cli"], "statuses": "nope", "exit_code": 1},
        {"ops": ["cli"], "statuses": [[True]], "exit_code": 0},
        {"ops": ["cli"], "statuses": [{True}], "exit_code": 0},
        {"ops": ["cli"], "statuses": (frozenset({False}),), "exit_code": 0},
        {"ops": ["cli"], "statuses": [123], "exit_code": 0},
        {"ops": ["cli"], "fuel_used": "many", "exit_code": 0},
        {"ops": ["cli"], "fuel_used": True, "exit_code": 0},
        {"ops": 42, "exit_code": 1},
    ]
    for payload in damaged_fields:
        ans = Run.from_payload(payload)
        assert ans.success is False, payload
        assert ans.exit_code == NOT_RUN, payload
        assert any(e.is_fatal and "vfs.quarantine" in (e.data or {}) for e in ans.errors), payload

    # Failure paths without damaged fields also never report exit_code == 0.
    unbacked = Run.from_payload({"ops": ["exec"], "success": False, "exit_code": 0})
    assert unbacked.success is False and unbacked.exit_code == NOT_RUN
    assert any("vfs.claim" in (e.data or {}) for e in unbacked.errors)

    non_map = Run.from_payload(["x"])
    assert non_map.success is False and non_map.exit_code == NOT_RUN

    old_shape = Run.from_payload({"ops": ["exec"], "observations": []})
    assert old_shape.success is False and old_shape.exit_code == NOT_RUN

    bad_err = Run.from_payload({"ops": ["exec"], "exit_code": 0, "errors": [{"bad": 1}]})
    assert bad_err.success is False and bad_err.exit_code == NOT_RUN

    fatal_invalid = Run.from_payload(
        {"ops": ["exec"], "exit_code": 0, "errors": [{"kind": "vfs.invalid", "message": "bad"}]}
    )
    assert fatal_invalid.success is False and fatal_invalid.exit_code == 2

    # Valid statuses (including iterables) and nonzero failure exit codes stay intact.
    ok_zero = Run.from_payload(
        {"ops": ["cli"], "stdout": "ok\n", "exit_code": 0, "statuses": ((0, 1) for _ in range(1))}
    )
    assert (
        ok_zero.success is True
        and ok_zero.exit_code == 0
        and ok_zero.statuses == ((0, 1),)
        and ok_zero.stdout == "ok\n"
    )

    ok_one = Run.from_payload({"ops": ["cli"], "stderr": "no\n", "exit_code": 1, "statuses": [[1]]})
    assert ok_one.success is True and ok_one.exit_code == 1

    fail_nine = Run.from_payload(
        {"ops": ["exec"], "exit_code": 9, "errors": [{"kind": "vfs.invalid", "message": "bad"}]}
    )
    assert fail_nine.success is False and fail_nine.exit_code == 9

    with pytest.raises(ValidationError):
        Run.from_payload({"ops": ["cli"], "exit_code": False}, strict=True)
    with pytest.raises(ValidationError):
        Run.from_payload({"ops": ["cli"], "fuel_used": True}, strict=True)
    with pytest.raises(ValidationError):
        Run.from_payload({"ops": ["cli"], "statuses": [[False]]}, strict=True)
    with pytest.raises(ValidationError):
        Run.from_payload({"ops": ["cli"], "statuses": [{True}]}, strict=True)
