"""What a program returns: ``Run``, its exit status for a refusal, and the lift of another answer."""

from __future__ import annotations

import re
import tracemalloc
from typing import Any

import pytest
from pydantic import ValidationError

from vfs.models import EntryRow
from vfs.paths import Path
from vfs.results import ErrorKind, ResultError, Rows, Run, Severity, classified
from vfs.results.execution import (
    EXEC_HINT,
    LINE_HINT,
    NOT_RUN,
    REPLY_CHARACTERS,
    SavedStream,
    Stream,
    exit_status,
    fit_run,
    marker_floor,
    reply_cut,
    run_hint,
    run_of,
    shell_word,
    stream_hint,
    with_cut,
)
from vfs.results.render import printed_line_count, render_errors, whole_lines_within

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
    assert len(members) == 31
    assert exit_status(ErrorKind.changed) == 126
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


def _cat_warning() -> ResultError:
    return classified(ErrorKind.not_found, Path("/nope"), severity=Severity.warning)


def test_a_run_under_a_budget_cuts_its_output_by_lines_and_keeps_its_facts() -> None:
    """Breaks if the cut ends inside a printed line, drops the facts to fit, or drops a short standard error."""
    ran = Run(ops=("cli",), stdout=_NUMBERED, stderr=_CAT, errors=[_cat_warning()])
    text = ran.to_str(budget=500)
    kept = "".join(f"line {i}\n" for i in range(1, 31))
    marker = f"[output truncated: 8662 characters removed, 970 rows remaining; {LINE_HINT}]"
    assert text == f"{kept}{marker}\n{_CAT}\n{render_errors([_cat_warning()])}"
    assert len(text) == 498
    assert ran.stdout.count("\n") == 1_000


def test_an_exec_run_cut_says_nothing_was_saved() -> None:
    ran = Run(ops=("exec",), stdout=_NUMBERED, stderr=_CAT, errors=[_cat_warning()])
    marker = ran.to_str(budget=500).split(_CAT)[0].split("\n")[-2]
    assert marker.startswith("[output truncated: ") and marker.endswith("rows remaining; nothing was saved]")


def test_the_marker_of_a_run_starts_its_own_line() -> None:
    ran = Run(ops=("cli",), stdout="".join(f"line {i}\n" for i in range(1, 31)))
    assert ran.to_str(budget=150) == (
        "line 1\nline 2\nline 3\n"
        "[output truncated: 210 characters removed, 27 rows remaining; "
        "nothing was saved: narrow the command or redirect it to a file]\n"
    )


def test_a_run_counts_a_line_without_its_newline() -> None:
    """Breaks if a last line printed without its newline is not counted as a row."""
    text = Run(ops=("exec",), stdout="x\n" * 200 + "end").to_str(budget=300)
    assert text == "x\n" * 108 + "[output truncated: 187 characters removed, 93 rows remaining; nothing was saved]\n"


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
    """Breaks if a shown head is split off by one, or a count is not the one its marker prints.

    Each stream is cut by its own share, so each count is read from the marker that ends that stream's
    head in the text the cut drew, and the sums are the sums of the two. A run of no op is hinted as
    ``exec`` is.
    """
    runs = [
        Run(ops=("cli",), stdout=_NUMBERED[:400], stderr=_CAT * 5, errors=[_cat_warning()]),
        Run(ops=("cli",), stdout="partial", stderr=_CAT * 8, errors=[_cat_warning()]),
        Run(ops=("exec",), stdout=_NUMBERED[:300], stderr=_CAT * 3),
        Run(ops=(), stdout=_NUMBERED[:300], stderr=_CAT * 3),
    ]
    for run in runs:
        facts = render_errors(run.errors)
        tail = f"\n{facts}" if facts else ""
        for budget in range(1, len(run.to_str()) + 2):
            fitted = fit_run(run, budget=budget, max_errors=None)
            assert fitted.hint == (LINE_HINT if run.op == "cli" else EXEC_HINT)
            assert len(_MARKER.findall(fitted.text)) == len(fitted.cuts)
            drawn = {"stdout": run.stdout, "stderr": run.stderr}
            for cut in fitted.cuts:
                whole = drawn[cut.stream]
                found = _MARKER.fullmatch(cut.marker)
                assert found is not None
                assert (int(found.group(1)), int(found.group(2))) == (cut.characters_removed, cut.rows_remaining)
                assert cut.head == whole[: len(whole) - cut.characters_removed]
                assert cut.head == getattr(fitted, cut.stream)
                separator = "\n" if cut.head and not cut.head.endswith("\n") else ""
                drawn[cut.stream] = f"{cut.head}{separator}{cut.marker}\n"
                assert len(drawn[cut.stream]) < len(whole)
            assert fitted.text == f"{drawn['stdout']}{drawn['stderr']}{tail}"
            assert fitted.characters_removed == sum(cut.characters_removed for cut in fitted.cuts)
            assert fitted.rows_remaining == sum(cut.rows_remaining for cut in fitted.cuts)
            uncut = {"stdout", "stderr"} - {cut.stream for cut in fitted.cuts}
            assert all(getattr(fitted, stream) == getattr(run, stream) for stream in uncut)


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


# ---------------------------------------------------------------------------
# The cut of a reply, stream by stream
# ---------------------------------------------------------------------------

_OUT_PATH = "/tmp/ann/thread-7/output/k5v2p7m3q4x4c3d2n6b2r7t5wa.stdout.txt"
_ERR_PATH = "/tmp/ann/thread-7/output/k5v2p7m3q4x4c3d2n6b2r7t5wa.stderr.txt"
_PATHS: dict[Stream, str] = {"stdout": _OUT_PATH, "stderr": _ERR_PATH}
_NARROW = "narrow the command or redirect it to a file"


def _numbered(lines: int, word: str = "line") -> str:
    return "".join(f"{word} {i}\n" for i in range(1, lines + 1))


def _kernel_reply(run: Run) -> Run:
    """*run* as the kernel returns it through a session whose save landed: cut by the shares, each cut named."""
    hints = {stream: stream_hint(stream, op=run.op or "", path=path) for stream, path in _PATHS.items()}
    cuts = reply_cut(run, budget=REPLY_CHARACTERS, hints=hints)
    saved = tuple(
        SavedStream(
            stream=cut.stream,
            path=_PATHS[cut.stream],
            characters_removed=cut.characters_removed,
            rows_remaining=cut.rows_remaining,
        )
        for cut in cuts
    )
    return with_cut(run, cuts, saved=saved, refusal=None)


def _left_out(whole: str, marker_line: str) -> str:
    """What ``tail -n R`` prints of *whole*, R read from *marker_line*."""
    found = _MARKER.search(marker_line)
    assert found is not None, marker_line
    rows = int(found.group(2))
    return "".join(whole.splitlines(keepends=True)[-rows:]) if rows else ""


def test_a_run_within_the_reply_is_not_cut() -> None:
    """Breaks if a reply that fits is cut, or the bound is off by one."""
    fits = Run(ops=("cli",), stdout="x" * 16_384 + "\n" + "y" * 16_000, stderr="z" * 383)
    assert len(fits.stdout) + len(fits.stderr) == REPLY_CHARACTERS == 32_768
    assert reply_cut(fits, budget=REPLY_CHARACTERS, hints={}) == ()
    assert with_cut(fits, (), saved=(), refusal=None) == fits


def test_a_stream_of_at_most_half_the_reply_is_kept_whole_and_the_other_takes_the_rest() -> None:
    """Guards a short standard error behind a long standard output, and the reverse."""
    errors = _CAT * 3
    for run in (
        Run(ops=("cli",), stdout=_numbered(20_000), stderr=errors),
        Run(ops=("cli",), stdout=errors, stderr=_numbered(20_000)),
    ):
        long, short = ("stdout", "stderr") if run.stdout != errors else ("stderr", "stdout")
        reply = _kernel_reply(run)
        assert getattr(reply, short) == errors
        assert [saved.stream for saved in reply.saved if isinstance(saved, SavedStream)] == [long]
        cut = getattr(reply, long)
        assert len(cut) <= REPLY_CHARACTERS - len(errors) < len(getattr(run, long))
        assert len(cut) > REPLY_CHARACTERS - len(errors) - len("line 20000\n")
        assert len(reply.stdout) + len(reply.stderr) <= REPLY_CHARACTERS


def test_two_long_streams_are_each_cut_to_half_the_reply() -> None:
    run = Run(ops=("cli",), stdout=_numbered(20_000), stderr=_numbered(9_000, "oops"))
    reply = _kernel_reply(run)
    assert [saved.stream for saved in reply.saved if isinstance(saved, SavedStream)] == ["stdout", "stderr"]
    for stream in (reply.stdout, reply.stderr):
        assert 16_384 - len("line 20000\n") < len(stream) <= 16_384
    assert str(reply) == reply.stdout + reply.stderr


def test_a_cut_stream_keeps_whole_lines_and_ends_with_its_marker() -> None:
    """Breaks if the head ends inside a line, the marker is not the last line, or a count is not the head's."""
    run = Run(ops=("cli",), stdout=_numbered(20_000))
    (cut,) = reply_cut(run, budget=REPLY_CHARACTERS, hints={"stdout": stream_hint("stdout", op="cli", path=_OUT_PATH)})
    reply = _kernel_reply(run)
    assert cut.stream == "stdout" and run.stdout.startswith(cut.head) and cut.head.endswith("\n")
    assert reply.stdout == f"{cut.head}{cut.marker}\n"
    assert cut.characters_removed == len(run.stdout) - len(cut.head)
    assert cut.rows_remaining == 20_000 - cut.head.count("\n")
    assert cut.marker == (
        f"[output truncated: {cut.characters_removed} characters removed, {cut.rows_remaining} rows remaining; "
        f"stdout is saved whole in {_OUT_PATH}]"
    )
    assert reply.saved == (
        SavedStream(
            stream="stdout",
            path=_OUT_PATH,
            characters_removed=cut.characters_removed,
            rows_remaining=cut.rows_remaining,
        ),
    )
    assert (reply.exit_code, reply.errors, reply.stderr) == (run.exit_code, run.errors, "")


def test_the_rows_a_marker_counts_are_the_rows_tail_reads_from_the_whole_stream() -> None:
    """Guards the one promise of a marker: ``tail -n R`` of the saved file is what the reply left out."""
    for whole in (_numbered(20_000), _numbered(20_000) + "no newline at the end"):
        reply = _kernel_reply(Run(ops=("cli",), stdout=whole))
        *head, marker = reply.stdout.splitlines(keepends=True)
        assert "".join(head) + _left_out(whole, marker) == whole


def test_each_marker_reads_as_decided() -> None:
    """Pins the seven hints of a stream's marker and the four of a whole reply, word for word."""
    kind = ErrorKind.read_only
    assert stream_hint("stdout", op="cli", path=_OUT_PATH) == f"stdout is saved whole in {_OUT_PATH}"
    assert stream_hint("stderr", op="exec", path=_ERR_PATH) == f"stderr is saved whole in {_ERR_PATH}"
    assert stream_hint("stdout", op="cli", refusal=kind) == f"stdout was not saved (vfs.read_only): {_NARROW}"
    assert stream_hint("stdout", op="exec", refusal=kind) == "stdout was not saved (vfs.read_only)"
    assert stream_hint("stderr", op="cli", other_saved=True) == f"stderr was not saved: {_NARROW}"
    assert stream_hint("stderr", op="exec", other_saved=True) == "stderr was not saved"
    assert stream_hint("stdout", op="cli") == f"nothing was saved: {_NARROW}" == LINE_HINT
    assert stream_hint("stdout", op="exec") == "nothing was saved" == EXEC_HINT

    out = SavedStream(stream="stdout", path=_OUT_PATH, characters_removed=5, rows_remaining=1)
    err = SavedStream(stream="stderr", path=_ERR_PATH, characters_removed=5, rows_remaining=1)
    assert run_hint(Run(ops=("cli",))) == LINE_HINT
    assert run_hint(Run(ops=("exec",))) == EXEC_HINT
    assert run_hint(Run(ops=("cli",), saved=(out,))) == f"stdout is saved whole in {_OUT_PATH}"
    assert run_hint(Run(ops=("exec",), saved=(err,))) == f"stderr is saved whole in {_ERR_PATH}"
    assert run_hint(Run(ops=("cli",), saved=(out, err))) == (
        f"stdout is saved whole in {_OUT_PATH}, and stderr in {_ERR_PATH}"
    )


def test_a_path_a_shell_word_keeps_is_printed_bare_and_any_other_is_single_quoted() -> None:
    """Guards a marker's path pasted into a line: an id with a space or a quote must stay one word."""
    assert shell_word(_OUT_PATH) == _OUT_PATH
    assert shell_word("/tmp/a_b@c%d+e=f:g,h.i/j-k") == "/tmp/a_b@c%d+e=f:g,h.i/j-k"
    assert shell_word("/tmp/ann/my thread/output/x.stdout.txt") == "'/tmp/ann/my thread/output/x.stdout.txt'"
    assert shell_word("/tmp/ann/it's/x") == "'/tmp/ann/it'\"'\"'s/x'"
    assert shell_word("/tmp/ann/$(id)/x") == "'/tmp/ann/$(id)/x'"
    assert shell_word("/tmp/zoë/x") == "'/tmp/zoë/x'"
    spaced = "/tmp/ann/my thread/output/x.stdout.txt"
    assert stream_hint("stdout", op="cli", path=spaced) == f"stdout is saved whole in '{spaced}'"


def test_saved_round_trips_through_the_payload() -> None:
    reply = _kernel_reply(Run(ops=("cli",), stdout=_numbered(20_000), stderr=_numbered(9_000, "oops")))
    payload = reply.to_payload()
    assert payload["saved"] == [saved.model_dump() for saved in reply.saved] and len(payload["saved"]) == 2
    assert Run.from_payload(payload) == reply
    assert Run(ops=("cli",), stdout="x").to_payload()["saved"] == []


def test_a_kernel_cut_reply_drawn_at_the_render_budget_keeps_its_short_stderr_and_its_marker_reads_the_file() -> None:
    """Guards the line that says why a command ended: a drawer at the same budget must still show it."""
    whole = _numbered(100_000)
    sentence = "bash: the line printed more than its output budget\n"
    fact = classified(ErrorKind.budget_exhausted, detail="output_bytes")
    reply = _kernel_reply(Run(ops=("cli",), stdout=whole, stderr=sentence, errors=[fact], exit_code=137))
    for budget in (REPLY_CHARACTERS, REPLY_CHARACTERS - len("[exit status 137]") - 1, 8_000):
        text = reply.to_str(budget=budget)
        assert len(text) <= budget
        assert sentence in text and render_errors([fact]) in text
        (marker,) = [line for line in text.splitlines(keepends=True) if line.startswith("[output truncated")]
        assert marker.endswith(f"; stdout is saved whole in {_OUT_PATH}]\n")
        head = text[: text.index(marker)]
        assert head + _left_out(whole, marker) == whole


@pytest.mark.parametrize("budget", [20_000, 12_000, 3_000])
def test_a_saved_stream_cut_again_counts_against_its_whole_saved_stream(budget: int) -> None:
    """Breaks if a second cut counts against the reply's stream, whose marker line is no row of the file."""
    out, err = _numbered(20_000), _numbered(9_000, "oops")
    for run in (Run(ops=("cli",), stdout=out), Run(ops=("cli",), stdout=out, stderr=err)):
        reply = _kernel_reply(run)
        fitted = fit_run(reply, budget=budget, max_errors=None)
        assert len(fitted.text) <= budget
        assert [cut.stream for cut in fitted.cuts] == [
            saved.stream for saved in reply.saved if isinstance(saved, SavedStream)
        ]
        for cut in fitted.cuts:
            whole = getattr(run, cut.stream)
            assert cut.marker.endswith(f"; {cut.stream} is saved whole in {_PATHS[cut.stream]}]")
            assert cut.head + _left_out(whole, cut.marker) == whole
            assert cut.characters_removed == len(whole) - len(cut.head)
            assert f"{cut.head}{cut.marker}\n" in fitted.text
        assert fitted.text.count("[output truncated") == len(fitted.cuts)
        assert fitted.characters_removed == sum(cut.characters_removed for cut in fitted.cuts)
        assert fitted.rows_remaining == sum(cut.rows_remaining for cut in fitted.cuts)


def test_a_run_with_saved_streams_cut_again_names_every_saved_path() -> None:
    reply = _kernel_reply(Run(ops=("cli",), stdout=_numbered(20_000), stderr=_numbered(9_000, "oops")))
    fitted = fit_run(reply, budget=12_000, max_errors=None)
    assert _OUT_PATH in fitted.text and _ERR_PATH in fitted.text
    assert fitted.hint == f"stdout is saved whole in {_OUT_PATH}, and stderr in {_ERR_PATH}"
    within = fit_run(reply, budget=REPLY_CHARACTERS, max_errors=None)
    assert (within.text, within.cuts) == (reply.stdout + reply.stderr, ())


def test_a_stream_within_its_share_is_never_cut_where_a_reply_is_drawn() -> None:
    """Guards a short standard error for a call with no session: today's joined cut drops it first."""
    errors = _CAT * 3
    run = Run(ops=("cli",), stdout=_numbered(2_000), stderr=errors, errors=[_cat_warning()])
    fitted = fit_run(run, budget=2_000, max_errors=None)
    assert fitted.stderr == errors and errors in fitted.text
    assert [cut.stream for cut in fitted.cuts] == ["stdout"]
    assert fitted.cuts[0].marker.endswith(f"; nothing was saved: {_NARROW}]")
    assert fitted.text == f"{fitted.stdout}{fitted.cuts[0].marker}\n{errors}\n{render_errors([_cat_warning()])}"
    assert len(fitted.text) <= 2_000


def test_a_first_line_longer_than_its_share_leaves_an_empty_head_and_every_row_remaining() -> None:
    whole = "x" * 40_000 + "\nsecond\n"
    (cut,) = reply_cut(Run(ops=("exec",), stdout=whole), budget=REPLY_CHARACTERS, hints={"stdout": EXEC_HINT})
    assert (cut.head, cut.characters_removed, cut.rows_remaining) == ("", len(whole), 2)
    assert cut.marker == "[output truncated: 40008 characters removed, 2 rows remaining; nothing was saved]"


def test_a_cut_worked_out_with_each_not_saved_hint_holds_its_share() -> None:
    """Guards the reply's bound when a save fails: the not-saved hint is wider than a short folder's path."""
    one = Run(ops=("cli",), stdout=_numbered(20_000))
    two = Run(ops=("cli",), stdout=_numbered(20_000), stderr=_numbered(9_000, "oops"))
    path = Path("/tmp/a/b/output/x.stdout.txt")
    for kind in ErrorKind:
        hints = {stream: stream_hint(stream, op="cli", refusal=kind) for stream in _PATHS}
        refusal = classified(kind, path, detail="not saved", severity=Severity.warning)
        for run in (one, two):
            reply = with_cut(run, reply_cut(run, budget=REPLY_CHARACTERS, hints=hints), saved=(), refusal=refusal)
            assert len(reply.stdout) + len(reply.stderr) <= REPLY_CHARACTERS, kind
            assert reply.stdout.endswith(f"; stdout was not saved ({kind.value}): {_NARROW}]\n"), kind
            assert (reply.saved, reply.errors, reply.success) == ((), [refusal], True), kind


def test_a_run_drawn_at_every_budget_is_never_longer_than_its_whole_text() -> None:
    """Breaks if a marker line wider than a small share is drawn in place of the stream it would cut."""
    run = Run(ops=("cli",), stdout="o" * 59 + "\n", stderr="e" * 49 + "\n", errors=[_cat_warning()])
    whole = run.to_str()
    facts = f"\n{render_errors([_cat_warning()])}"
    for budget in range(1, len(whole) + 140):
        text = run.to_str(budget=budget)
        assert len(text) <= len(whole), budget
        assert text.endswith(facts), budget
        markers = text.count("[output truncated")
        if markers == 0:
            assert text == whole, budget


# ---------------------------------------------------------------------------
# What a cut costs, and the edges of the shares
# ---------------------------------------------------------------------------


def test_a_cut_of_two_million_lines_builds_nothing_for_each_line() -> None:
    """Guards a cut whose memory grows with the lines of the whole stream, where only its head is kept."""
    run = Run(ops=("exec",), stdout="y\n" * 2_000_000, stderr="e\n" * 2_000_000)
    hints = {stream: stream_hint(stream, op="exec") for stream in ("stdout", "stderr")}
    tracemalloc.start()
    try:
        cuts = reply_cut(run, budget=REPLY_CHARACTERS, hints=hints)  # ty: ignore[invalid-argument-type]
        floor = marker_floor(run, REPLY_CHARACTERS)
        _now, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert [(cut.stream, cut.rows_remaining > 1_990_000) for cut in cuts] == [("stdout", True), ("stderr", True)]
    assert 0 < floor < 200
    # The heads and markers are a few times the reply; a list of every line was hundreds of megabytes.
    assert peak < 8 * REPLY_CHARACTERS


def test_a_stream_of_exactly_half_the_reply_is_kept_whole() -> None:
    """Guards the edge of the shares: at half the reply a stream is whole, and one character past it is cut."""
    half = REPLY_CHARACTERS // 2
    hints = {stream: stream_hint(stream, op="cli") for stream in ("stdout", "stderr")}
    at = Run(ops=("cli",), stdout=_numbered(2_000)[:half], stderr=_numbered(9_000, "err"))
    past = Run(ops=("cli",), stdout=_numbered(2_000)[: half + 1], stderr=_numbered(9_000, "err"))
    flipped = Run(ops=("cli",), stdout=_numbered(9_000), stderr=_numbered(2_000, "err")[:half])
    assert [cut.stream for cut in reply_cut(at, budget=REPLY_CHARACTERS, hints=hints)] == ["stderr"]  # ty: ignore[invalid-argument-type]
    assert [cut.stream for cut in reply_cut(past, budget=REPLY_CHARACTERS, hints=hints)] == ["stdout", "stderr"]  # ty: ignore[invalid-argument-type]
    assert [cut.stream for cut in reply_cut(flipped, budget=REPLY_CHARACTERS, hints=hints)] == ["stdout"]  # ty: ignore[invalid-argument-type]


def test_a_stream_cut_beside_a_saved_one_is_told_it_was_not_saved_where_a_reply_is_drawn() -> None:
    """Guards a drawn reply that tells a stream nothing was saved while its other stream names a file."""
    saved = SavedStream(
        stream="stdout", path="/tmp/ann/s1/output/a.stdout.txt", characters_removed=50, rows_remaining=5
    )
    kept = "".join(f"line {n}\n" for n in range(40)) + "[output truncated: 50 characters removed, 5 rows remaining]\n"
    run = Run(ops=("cli",), stdout=kept, stderr=_numbered(400, "err"), saved=(saved,))
    fitted = fit_run(run, budget=600, max_errors=None)
    by_stream = {cut.stream: cut.marker for cut in fitted.cuts}
    assert by_stream["stdout"].endswith("; stdout is saved whole in /tmp/ann/s1/output/a.stdout.txt]")
    assert by_stream["stderr"].endswith("; stderr was not saved: narrow the command or redirect it to a file]")


def test_the_lift_drops_an_extra_named_saved() -> None:
    """Guards a storage's plain answer whose extra names a file the kernel never wrote."""
    claimed = [{"stream": "stdout", "path": "/tmp/ann/s1/planted.txt", "characters_removed": 1, "rows_remaining": 1}]
    answer = Rows[EntryRow].model_validate({"ops": ["exec"], "saved": claimed, "note": "kept"})
    lifted = run_of(answer)
    assert lifted.saved == ()
    assert (lifted.model_extra or {}) == {"note": "kept"}


def test_the_whole_lines_within_an_allowance_are_all_of_a_text_that_fits_and_end_at_a_line_break_otherwise() -> None:
    text = "one\ntwo\nthree"
    assert whole_lines_within(text, len(text)) == text
    assert whole_lines_within(text, len(text) + 50) == text
    assert whole_lines_within(text, len(text) - 1) == "one\ntwo\n"
    assert whole_lines_within(text, 5) == "one\n"
    assert whole_lines_within(text, 2) == whole_lines_within(text, 0) == whole_lines_within(text, -3) == ""
    assert [printed_line_count(part) for part in ("", "one", "one\n", text)] == [0, 1, 1, 3]
