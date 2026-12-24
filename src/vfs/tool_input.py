"""Runtime input preparation for schema-bound tool calls: words, connected ``stdin``, and ``@path`` reads.

Shared by host tools under ``/bin`` and connected server tools under ``/mcp``.
Enforces ``TOOL_INPUT_BYTES`` across words, connected input, ``@path`` file
bodies, and base64 growth, offloads large binding/decoding/encoding work off
the event loop under the call's deadline, weighs a host tool's arguments
against ``TOOL_CHECK_BYTES`` before its model checks them, and propagates
refused file reads with exit status ``1`` and at least one fatal error.

This module is not public.
"""

from __future__ import annotations

import base64
import math
import re
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple

import pydantic_core

from vfs.binding import (
    BindingTable,
    BindJson,
    BindRefusal,
    BoundWords,
    FileReadRequest,
    PropertyBinding,
    bind_words,
    words_take_stdin,
)
from vfs.deadline import Deadline
from vfs.offload import ToolNotStartedError, ToolPlaces, run_in_tool_thread
from vfs.ops import ByteRange
from vfs.paths import Path, absolute_from_cwd
from vfs.results import ErrorKind, Rows, Run, Severity, classified, refused
from vfs.results.execution import run_of
from vfs.shell.budgets import ShellBudgets

if TYPE_CHECKING:
    import logging
    from collections.abc import Callable, Coroutine, Iterator, Mapping, Sequence
    from typing import TypeAlias

    from vfs.models import EntryRow

    StatFile: TypeAlias = Callable[[str], Coroutine[Any, Any, Rows[EntryRow]]]
    ReadFile: TypeAlias = Callable[[str, ByteRange, frozenset[str]], Coroutine[Any, Any, Rows[EntryRow]]]


# ---------------------------------------------------------------------------
# Shared tool budgets, offload thresholds, and bounded argument walk
# ---------------------------------------------------------------------------

_DEFAULT_SHELL_BUDGETS: Final[ShellBudgets] = ShellBudgets.from_mapping()
TOOL_INPUT_BYTES: Final[int] = _DEFAULT_SHELL_BUDGETS.memory_bytes
TOOL_OUTPUT_BYTES: Final[int] = _DEFAULT_SHELL_BUDGETS.output_bytes
TOOL_CHECK_OFFLOAD_BYTES: Final[int] = 262_144
TOOL_CHECK_OFFLOAD_VALUES: Final[int] = 4_096

TOOL_CHECK_BYTES: Final[int] = 268_435_456
"""The most memory the errors of one call's arguments may take, were every value in them wrong (256 MiB).

Pydantic collects every error, and each holds the keys that lead to its value and a copy of the value whole.
A few bytes of input can therefore cost gigabytes to refuse: a value is weighed by :func:`_check_weight`,
and a text by its length once for each object or list around it, so one long text costs little.
"""

_BIG_INT_BITS: Final[int] = 14_000

# What one value's errors take: an object may lack several fields, and another value fails few ways.
_OBJECT_ERRORS_BYTES: Final[int] = 4_096
_VALUE_ERRORS_BYTES: Final[int] = 1_024
# What one value takes, beside its text, in the copy of an object or a list around it.
_VALUE_COPY_BYTES: Final[int] = 128

# The parser refuses text nested deeper than this, so a value below it is never copied by an error.
_PARSED_LEVELS: Final[int] = 200

# The closing quote is optional: an open string is one match to the end, where a failed one is scanned per quote.
_JSON_STRING: Final = re.compile(r'"(?:[^"\\]++|\\.)*+"?', re.DOTALL)


class ArgumentIssue(NamedTuple):
    """One host-side argument check failure naming its field path and error type (never the value)."""

    loc: tuple[str | int, ...]
    err_type: str


def walk_arguments(
    root: Mapping[str, Any],
    *,
    value_cap: int | None,
    char_cap: int | None,
    check_utf8_and_int: bool = False,
    allow_tuples: bool = False,
    max_bytes: int | None = None,
    check_budget: int | None = None,
) -> Literal["offload"] | ArgumentIssue | None:
    """Walk *root* iteratively: reject bad keys/values/cycles/budget, or request offload at caps.

    *check_budget* bounds what the errors of a check could take, were every value wrong. Nesting has no bound
    of its own here: the JSON parser that reads the written text refuses depth past its own limit.
    """
    active: set[int] = set()
    values = 0
    chars = 0
    byte_floor = 0
    check_weight = 0
    path: list[str | int] = []
    frames: list[_WalkFrame] = []
    container_types: tuple[type[Any], ...] = (dict, list, tuple) if allow_tuples else (dict, list)

    def _charge_bytes(add: int) -> ArgumentIssue | None:
        nonlocal byte_floor
        byte_floor += add
        if max_bytes is not None and byte_floor > max_bytes:
            return ArgumentIssue((), "input_budget")
        return None

    def _enter(obj: Any, keys_bytes: int) -> Literal["offload", "pushed"] | ArgumentIssue | None:
        nonlocal values, chars, check_weight
        values += 1
        if value_cap is not None and values >= value_cap:
            return "offload"
        if check_budget is not None:
            # The keys that lead to a value are held twice: by its error, and by the list the errors are read as.
            check_weight += 2 * keys_bytes + _check_weight(obj, levels=min(len(frames), _PARSED_LEVELS))
            if check_weight > check_budget:
                return ArgumentIssue((), "check_budget")
        if obj is None or isinstance(obj, bool):
            return _charge_bytes(4)
        if isinstance(obj, int):
            if check_utf8_and_int and obj.bit_length() > _BIG_INT_BITS:
                try:
                    str(obj)
                except ValueError:
                    return ArgumentIssue(tuple(path), "int_too_large")
            return _charge_bytes(1)
        if isinstance(obj, float):
            if not math.isfinite(obj):
                return ArgumentIssue(tuple(path), "finite_number")
            return _charge_bytes(1)
        if isinstance(obj, str):
            chars += len(obj)
            if char_cap is not None and chars >= char_cap:
                return "offload"
            if check_utf8_and_int:
                try:
                    obj.encode("utf-8")
                except UnicodeEncodeError:
                    return ArgumentIssue(tuple(path), "invalid_utf8")
            return _charge_bytes(len(obj) + 2)
        if isinstance(obj, container_types):
            if value_cap is not None and values + len(obj) >= value_cap:
                return "offload"
            if (over := _charge_bytes(2)) is not None:
                return over
            obj_id = id(obj)
            if obj_id in active:
                return ArgumentIssue(tuple(path), "circular_reference")
            active.add(obj_id)
            is_dict = isinstance(obj, dict)
            entries = iter(obj.items()) if is_dict else iter(enumerate(obj))
            frames.append(_WalkFrame(obj_id, entries, is_dict=is_dict, keys_bytes=keys_bytes))
            return "pushed"
        return ArgumentIssue(tuple(path), "value_type")

    first = _enter(root, 0)
    if first != "pushed":
        return first
    while frames:
        frame = frames[-1]
        try:
            key, val = next(frame.entries)
        except StopIteration:
            frames.pop()
            active.discard(frame.obj_id)
            if path:
                path.pop()
            continue
        keys_bytes = frame.keys_bytes
        if frame.is_dict:
            if not isinstance(key, str):
                return ArgumentIssue(tuple(path), "key_type")
            chars += len(key)
            if char_cap is not None and chars >= char_cap:
                return "offload"
            if check_utf8_and_int:
                try:
                    key.encode("utf-8")
                except UnicodeEncodeError:
                    return ArgumentIssue(tuple(path), "invalid_utf8")
            if (over := _charge_bytes(len(key) + 3)) is not None:
                return over
            if check_budget is not None:
                keys_bytes += _text_bytes(key)
        path.append(key)
        step = _enter(val, keys_bytes)
        if step == "pushed":
            continue
        if step is not None:
            return step
        path.pop()
    return None


def json_text_is_over_check_budget(text: str, check_budget: int) -> bool:
    """Whether JSON *text* holds too many values for *check_budget*, told from its commas and brackets.

    Asked before the text is parsed, since the parsed values alone could take a gigabyte. It counts too few and
    never too many, so text that passes is still weighed value by value once it is parsed.
    A string left open holds the rest of the text, which the parser refuses, so the time is linear in any text.
    """
    fits = _values_that_fit(check_budget)
    return len(text) > fits and _values_told(text) > fits


async def words_take_stdin_checked(
    binding: BindingTable,
    words: Sequence[str],
    *,
    input_budget: int,
    offload_bytes: int,
    offload_values: int,
    places: ToolPlaces | None,
    default_deadline_ms: int,
    logger: logging.Logger,
    check_budget: int | None = None,
) -> bool:
    """Check whether *words* consume connected ``stdin``, enforcing *input_budget* and offloading large inputs.

    Words whose JSON passes a *check_budget* take none: the call that follows refuses them, unparsed here too.
    """
    words_bytes = total_words_bytes(words)
    if words_bytes is None or words_bytes > input_budget:
        return False
    asks = partial(words_take_stdin, binding, words, before_parse=_word_count(words_bytes, check_budget))
    try:
        if places is not None and (words_bytes >= offload_bytes or len(words) >= offload_values):
            deadline = Deadline.after(default_deadline_ms / 1000.0)
            return await run_in_tool_thread(places, asks, deadline, logger=logger)
        return asks()
    except (TimeoutError, _OverCheckBudgetError):
        return False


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


def check_budget_run(tool_name: str, face: Path, check_budget: int) -> Run:
    """Build a status-137 ``Run`` refusing arguments whose check could take over *check_budget* bytes."""
    detail = (
        f"{tool_name}: arguments would take more than {check_budget} bytes to check: "
        "send fewer values, under shorter keys or fewer levels"
    )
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


def timeout_run(tool_name: str, face: Path, cause: TimeoutError | None = None) -> Run:
    """Build a status-124 timeout ``Run`` stating that the tool may still be running.

    Where *cause* is :class:`ToolNotStartedError`, the deadline passed before the
    work got a place, and the ``Run`` states instead that the tool did not start.
    """
    if isinstance(cause, ToolNotStartedError):
        detail = f"{tool_name}: deadline passed before the tool got a place; it did not start"
    else:
        detail = f"{tool_name}: deadline passed; the tool may still be running"
    return run_of(refused("exec", classified(ErrorKind.timeout, face, detail=detail)))


def unsent_timeout_run(face: Path) -> Run:
    """Build a status-124 timeout ``Run`` stating that nothing was sent to the remote server."""
    detail = "the call timed out; the call was not sent"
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
    deadline: Deadline | None = None,
    unsent_timeout: bool = False,
    check_budget: int | None = None,
) -> PreparedCallInput | Run:
    """Bind words, connected ``stdin``, and ``@path`` reads into :class:`PreparedCallInput` or a refusal ``Run``.

    With a *check_budget*, JSON for one parameter, connected or in the words, is refused unparsed where its
    values alone pass it. The words of one call share the budget.
    """
    if arguments is not None:
        if stdin is not None:
            return bind_refusal_run(face, table.format_refusal("standard input was not read"))
        return PreparedCallInput(
            mode="arguments", arguments=arguments, raw_text="", option_labels=None, deadline=deadline
        )

    is_json_text_word = len(words) == 2 and words[0] == "--json" and words[1] != "-"
    words_bytes = total_words_bytes((words[1],) if is_json_text_word else words)
    if words_bytes is None:
        return _invalid_json_run(table.tool_name, face)
    if words_bytes > input_budget:
        return input_budget_run(table.tool_name, face, input_budget)

    on_timeout: Callable[[TimeoutError], Run] = (
        (lambda _exc: unsent_timeout_run(face)) if unsent_timeout else partial(timeout_run, table.tool_name, face)
    )

    before_parse = _word_count(words_bytes, check_budget)
    binds = partial(bind_words, table, words, stdin_connected=stdin is not None, before_parse=before_parse)
    try:
        if not is_json_text_word and (words_bytes >= offload_bytes or len(words) >= offload_values):
            deadline = deadline or Deadline.after(timeout_seconds)
            bound = await run_in_tool_thread(places, binds, deadline, logger=logger)
        else:
            bound = binds()
    except TimeoutError as exc:
        return on_timeout(exc)
    except _OverCheckBudgetError as exc:
        return check_budget_run(table.tool_name, face, exc.check_budget)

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
                except TimeoutError as exc:
                    return on_timeout(exc)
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
                    partial(
                        _bind_stdin_value,
                        table,
                        face,
                        bound.stdin_target,
                        stdin,
                        total_brought,
                        input_budget,
                        check_budget,
                    ),
                    deadline,
                    logger=logger,
                )
            except TimeoutError as exc:
                return on_timeout(exc)
        else:
            stdin_bound = _bind_stdin_value(
                table, face, bound.stdin_target, stdin, total_brought, input_budget, check_budget
            )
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
            on_timeout=on_timeout,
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


class _WalkFrame(NamedTuple):
    """One active container iterator on the iterative argument walk stack."""

    obj_id: int
    entries: Iterator[tuple[Any, Any]]
    is_dict: bool
    keys_bytes: int


class _OverCheckBudgetError(Exception):
    """The words of one call hold too many JSON values for *check_budget*, raised before the last is parsed."""

    def __init__(self, check_budget: int) -> None:
        super().__init__(check_budget)
        self.check_budget = check_budget


def _values_that_fit(check_budget: int) -> int:
    """Return how many of the lightest values *check_budget* admits."""
    return check_budget // (_VALUE_ERRORS_BYTES + _VALUE_COPY_BYTES)


def _values_told(text: str) -> int:
    """Return how many values JSON *text* holds at the least, told from the marks outside its strings."""
    marks = _JSON_STRING.sub("", text)
    return max(marks.count(","), marks.count("[") + marks.count("{") - 1)


def _word_count(words_bytes: int, check_budget: int | None) -> Callable[[str], None] | None:
    """Return a count, shared by one call's words, of the values in each that is about to be parsed.

    It raises :class:`_OverCheckBudgetError` at the word that passes *check_budget*. ``None`` counts nothing:
    there is no budget, or *words_bytes*, the size of all the words, is too small to pass it.
    """
    if check_budget is None or words_bytes <= (left := _values_that_fit(check_budget)):
        return None

    def count(word: str) -> None:
        nonlocal left
        left -= _values_told(word)
        if left < 0:
            raise _OverCheckBudgetError(check_budget)

    return count


def _text_bytes(text: str) -> int:
    """Return the UTF-8 length of *text*, copying it only where it is not ASCII."""
    return len(text) if text.isascii() else len(text.encode("utf-8", "surrogatepass"))


def _check_weight(value: Any, *, levels: int) -> int:
    """Return what the errors of a check may hold of *value*, which stands in *levels* objects and lists.

    That is its own errors, and one copy of it in the errors of each object or list around it. The values
    inside it are weighed for themselves.
    """
    own = _OBJECT_ERRORS_BYTES if isinstance(value, dict) else _VALUE_ERRORS_BYTES
    copied = _VALUE_COPY_BYTES
    if isinstance(value, str):
        copied += _text_bytes(value)
    elif isinstance(value, int):
        copied += value.bit_length() // 8
    return own + levels * copied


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
    check_budget: int | None,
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
    if check_budget is not None and json_text_is_over_check_budget(text, check_budget):
        return check_budget_run(table.tool_name, face, check_budget)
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
    on_timeout: Callable[[TimeoutError], Run],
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
        except TimeoutError as exc:
            return on_timeout(exc)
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
