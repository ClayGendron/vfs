"""Runtime input preparation for schema-bound tool calls: words, connected ``stdin``, and ``@path`` reads.

Shared by host tools under ``/bin`` and connected server tools under ``/mcp``.
Enforces ``TOOL_INPUT_BYTES`` across words, connected input, ``@path`` file
bodies, and base64 growth, offloads large binding/decoding/encoding work off
the event loop under the call's deadline, and propagates refused file reads
with exit status ``1`` and at least one fatal error.

This module is not public.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, Literal

import pydantic_core

from vfs.binding import (
    BindingTable,
    BindJson,
    BindRefusal,
    BoundWords,
    FileReadRequest,
    PropertyBinding,
    bind_words,
)
from vfs.deadline import Deadline
from vfs.offload import ToolPlaces, run_in_tool_thread
from vfs.ops import ByteRange
from vfs.paths import Path, absolute_from_cwd
from vfs.results import ErrorKind, Rows, Run, Severity, classified, refused
from vfs.results.execution import run_of

if TYPE_CHECKING:
    import logging
    from collections.abc import Callable, Coroutine, Mapping, Sequence
    from typing import TypeAlias

    from vfs.models import EntryRow

    StatFile: TypeAlias = Callable[[str], Coroutine[Any, Any, Rows[EntryRow]]]
    ReadFile: TypeAlias = Callable[[str, ByteRange, frozenset[str]], Coroutine[Any, Any, Rows[EntryRow]]]


# ---------------------------------------------------------------------------
# Public preparation result and entry points
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PreparedCallInput:
    """Normalized call input ready for strict JSON validation and policy admission."""

    mode: Literal["arguments", "json_text"]
    arguments: dict[str, Any] | None
    raw_text: str
    option_labels: Mapping[str, str] | None
    deadline: Deadline | None


def total_words_bytes(words: Sequence[str]) -> int | None:
    """Return total UTF-8 byte length of *words*, or ``None`` if any word contains a lone surrogate."""
    total = 0
    for word in words:
        try:
            total += len(word.encode("utf-8"))
        except UnicodeEncodeError:
            return None
    return total


def input_budget_run(tool_name: str, face: Path, input_budget: int) -> Run:
    """Build a status-137 ``Run`` refusing a call whose input exceeded *input_budget* bytes."""
    detail = f"{tool_name}: input exceeds {input_budget} bytes"
    return run_of(refused("exec", classified(ErrorKind.budget_exhausted, face, detail=detail)))


def bind_refusal_run(face: Path, refusal: BindRefusal) -> Run:
    """Convert a pure :class:`BindRefusal` into a status-2 ``vfs.invalid`` ``Run``."""
    return Run(
        ops=("exec",),
        errors=[classified(ErrorKind.invalid, face, detail=refusal.reason)],
        stdout="",
        stderr=refusal.stderr,
        exit_code=2,
    )


def timeout_run(tool_name: str, face: Path) -> Run:
    """Build a status-124 timeout ``Run`` stating that the tool may still be running."""
    detail = f"{tool_name}: deadline passed; the tool may still be running"
    return run_of(refused("exec", classified(ErrorKind.timeout, face, detail=detail)))


async def prepare_call_input(
    table: BindingTable,
    face: Path,
    *,
    words: Sequence[str],
    arguments: dict[str, Any] | None,
    stdin: bytes | None,
    cwd: Path,
    input_budget: int,
    offload_bytes: int,
    offload_values: int,
    timeout_seconds: float,
    places: ToolPlaces,
    logger: logging.Logger,
    stat_file: StatFile,
    read_file: ReadFile,
) -> PreparedCallInput | Run:
    """Bind words, connected ``stdin``, and ``@path`` reads into :class:`PreparedCallInput` or a refusal ``Run``."""
    if arguments is not None:
        if stdin is not None:
            return bind_refusal_run(face, table.format_refusal("standard input was not read"))
        return PreparedCallInput(mode="arguments", arguments=arguments, raw_text="", option_labels=None, deadline=None)

    is_json_text_word = len(words) == 2 and words[0] == "--json" and words[1] != "-"
    words_bytes = total_words_bytes((words[1],) if is_json_text_word else words)
    if words_bytes is None:
        return _invalid_json_run(table.tool_name, face)
    if words_bytes > input_budget:
        return input_budget_run(table.tool_name, face, input_budget)

    deadline: Deadline | None = None
    if not is_json_text_word and (words_bytes >= offload_bytes or len(words) >= offload_values):
        deadline = Deadline.after(timeout_seconds)
        try:
            bound = await run_in_tool_thread(
                places,
                partial(bind_words, table, words, stdin_connected=stdin is not None),
                deadline,
                logger=logger,
            )
        except TimeoutError:
            return timeout_run(table.tool_name, face)
    else:
        bound = bind_words(table, words, stdin_connected=stdin is not None)

    if isinstance(bound, BindRefusal):
        return bind_refusal_run(face, bound)

    if isinstance(bound, BindJson):
        if bound.from_stdin:
            assert stdin is not None
            if len(stdin) > input_budget:
                return input_budget_run(table.tool_name, face, input_budget)
            if len(stdin) >= offload_bytes:
                deadline = deadline or Deadline.after(timeout_seconds)
                try:
                    decoded = await run_in_tool_thread(
                        places, partial(_decode_json_stdin, table, face, stdin), deadline, logger=logger
                    )
                except TimeoutError:
                    return timeout_run(table.tool_name, face)
            else:
                decoded = _decode_json_stdin(table, face, stdin)
            if isinstance(decoded, Run):
                return decoded
            return PreparedCallInput(
                mode="json_text", arguments=None, raw_text=decoded, option_labels=None, deadline=deadline
            )
        return PreparedCallInput(
            mode="json_text", arguments=None, raw_text=bound.text, option_labels=None, deadline=deadline
        )

    assert isinstance(bound, BoundWords)
    total_brought = words_bytes
    if bound.stdin_target is not None:
        assert stdin is not None
        if len(stdin) >= offload_bytes:
            deadline = deadline or Deadline.after(timeout_seconds)
            try:
                stdin_bound = await run_in_tool_thread(
                    places,
                    partial(_bind_stdin_value, table, face, bound.stdin_target, stdin, total_brought, input_budget),
                    deadline,
                    logger=logger,
                )
            except TimeoutError:
                return timeout_run(table.tool_name, face)
        else:
            stdin_bound = _bind_stdin_value(table, face, bound.stdin_target, stdin, total_brought, input_budget)
        if isinstance(stdin_bound, Run):
            return stdin_bound
        stdin_val, total_brought = stdin_bound
        bound.values[bound.stdin_target.name] = stdin_val

    for req in bound.file_reads:
        file_bound = await _read_at_path(
            table,
            face,
            req,
            cwd,
            total_brought,
            input_budget=input_budget,
            offload_bytes=offload_bytes,
            timeout_seconds=timeout_seconds,
            deadline=deadline,
            places=places,
            logger=logger,
            stat_file=stat_file,
            read_file=read_file,
        )
        if isinstance(file_bound, Run):
            return file_bound
        file_val, total_brought, deadline = file_bound
        bound.values[req.prop_name] = file_val

    return PreparedCallInput(
        mode="arguments",
        arguments=bound.values,
        raw_text="",
        option_labels=table.option_labels,
        deadline=deadline,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _invalid_json_run(tool_name: str, face: Path) -> Run:
    """Build a status-2 ``vfs.invalid`` ``Run`` for words containing lone surrogates."""
    line = f"{tool_name}: json_invalid"
    return Run(
        ops=("exec",),
        errors=[classified(ErrorKind.invalid, face, detail=line)],
        stdout="",
        stderr=f"{line}\n",
        exit_code=2,
    )


def _decode_json_stdin(table: BindingTable, face: Path, stdin: bytes) -> str | Run:
    """Decode strict UTF-8 JSON bytes for ``--json -``."""
    try:
        return stdin.decode("utf-8")
    except UnicodeDecodeError:
        return bind_refusal_run(face, table.format_refusal("--json - input is not valid UTF-8"))


def _bind_stdin_value(
    table: BindingTable,
    face: Path,
    target: PropertyBinding,
    stdin: bytes,
    total_brought: int,
    input_budget: int,
) -> tuple[Any, int] | Run:
    """Decode connected *stdin* bytes for *target* while enforcing *input_budget*."""
    kind = target.stdin_kind
    assert kind is not None
    label = target.display_option or target.name

    if kind == "base64":
        encoded_len = ((len(stdin) + 2) // 3) * 4
        if total_brought + encoded_len > input_budget:
            return input_budget_run(table.tool_name, face, input_budget)
        return base64.b64encode(stdin).decode("ascii"), total_brought + encoded_len

    if total_brought + len(stdin) > input_budget:
        return input_budget_run(table.tool_name, face, input_budget)
    try:
        text = stdin.decode("utf-8")
    except UnicodeDecodeError:
        return bind_refusal_run(face, table.format_refusal(f"standard input for {label} is not valid UTF-8"))

    new_total = total_brought + len(stdin)
    if kind == "string":
        return text, new_total
    if stdin == b"":
        return ([] if kind == "array" else {}), new_total
    try:
        parsed = pydantic_core.from_json(text, allow_inf_nan=False)
    except ValueError:
        return bind_refusal_run(face, table.format_refusal(f"standard input for {label} is not valid JSON"))
    if kind == "array" and not isinstance(parsed, list):
        return bind_refusal_run(face, table.format_refusal(f"standard input for {label} expects a JSON array"))
    if kind == "object" and not isinstance(parsed, dict):
        return bind_refusal_run(face, table.format_refusal(f"standard input for {label} expects a JSON object"))
    return parsed, new_total


async def _read_at_path(
    table: BindingTable,
    face: Path,
    req: FileReadRequest,
    cwd: Path,
    total_brought: int,
    *,
    input_budget: int,
    offload_bytes: int,
    timeout_seconds: float,
    deadline: Deadline | None,
    places: ToolPlaces,
    logger: logging.Logger,
    stat_file: StatFile,
    read_file: ReadFile,
) -> tuple[str, int, Deadline | None] | Run:
    """Resolve one ``@path`` via public ``stat`` and bounded ranged ``read`` as the caller."""
    target_path = absolute_from_cwd(str(cwd), req.raw_path)
    stat_res = await stat_file(target_path)
    if not stat_res.success or not stat_res.rows:
        return _refused_file_run(table.tool_name, face, req.option_label, stat_res)

    stat_row = stat_res.rows[0]
    left = input_budget - total_brought
    raw_limit = (left // 4) * 3 if req.as_base64 else left
    if stat_row.size_bytes is not None and stat_row.size_bytes > raw_limit:
        return input_budget_run(table.tool_name, face, input_budget)

    col = "data" if stat_row.source == "bytes" else "content"
    read_res = await read_file(target_path, ByteRange(0, raw_limit + 1), frozenset({col}))
    if not read_res.success or not read_res.rows:
        return _refused_file_run(table.tool_name, face, req.option_label, read_res)

    read_row = read_res.rows[0]
    if col == "content" and read_row.content is not None:
        raw_bytes = read_row.content.encode("utf-8")
        text_val: str | None = read_row.content
    elif col == "data" and read_row.data is not None:
        raw_bytes = read_row.data
        text_val = None
    elif read_res.errors:
        return _refused_file_run(table.tool_name, face, req.option_label, read_res)
    else:
        return Run(
            ops=("exec",),
            errors=[classified(ErrorKind.unavailable, face, detail="file body unavailable after stat")],
            stdout="",
            stderr=f"{table.tool_name}: {req.option_label}: file body unavailable after stat\n",
            exit_code=1,
        )

    if len(raw_bytes) > raw_limit:
        return input_budget_run(table.tool_name, face, input_budget)

    if len(raw_bytes) >= offload_bytes and (req.as_base64 or text_val is None):
        deadline = deadline or Deadline.after(timeout_seconds)
        try:
            finalized = await run_in_tool_thread(
                places,
                partial(_finalize_file_bytes, table, face, req, raw_bytes, text_val, total_brought),
                deadline,
                logger=logger,
            )
        except TimeoutError:
            return timeout_run(table.tool_name, face)
    else:
        finalized = _finalize_file_bytes(table, face, req, raw_bytes, text_val, total_brought)

    if isinstance(finalized, Run):
        return finalized
    val, new_total = finalized
    return val, new_total, deadline


def _finalize_file_bytes(
    table: BindingTable,
    face: Path,
    req: FileReadRequest,
    raw_bytes: bytes,
    text_val: str | None,
    total_brought: int,
) -> tuple[str, int] | Run:
    """Encode a read file body as base64 or decode it as strict UTF-8 text."""
    if req.as_base64:
        encoded = base64.b64encode(raw_bytes).decode("ascii")
        return encoded, total_brought + len(encoded)
    if text_val is not None:
        return text_val, total_brought + len(raw_bytes)
    try:
        decoded = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return bind_refusal_run(face, table.format_refusal(f"option {req.option_label} file is not valid UTF-8"))
    return decoded, total_brought + len(raw_bytes)


def _refused_file_run(tool_name: str, face: Path, option_label: str, answer: Rows[EntryRow]) -> Run:
    """Propagate a refused ``stat``/``read`` on ``@path`` with exit status 1 and at least one fatal error."""
    errors = list(answer.errors)
    if not any(err.is_fatal for err in errors):
        if errors:
            errors[0] = errors[0].model_copy(update={"severity": Severity.error})
        else:
            errors = [classified(ErrorKind.unavailable, face, detail="file read failed")]
    first_msg = next(err.message for err in errors if err.is_fatal)
    return Run(
        ops=("exec",),
        errors=errors,
        stdout="",
        stderr=f"{tool_name}: {option_label}: {first_msg}\n",
        exit_code=1,
    )
