"""Connected MCP server tool execution: admission, object checks, claims, block saving, and reply rendering.

This module serves ``exec`` and ``exec_takes_input`` for paths at or beneath
``/mcp``. It proves the caller's rung via ``rungs_at``, binds CLI words or
validates JSON arguments against the three host-side checks, asks host policies,
commits a call claim before handing the request to :class:`~vfs.mcp_servers.owner.ServerOwner`,
saves any binary reply blocks into the session folder, settles the claim, and
returns :class:`~vfs.results.execution.ExecStreams`. This module imports no SDK.

This module is not public.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

from vfs.binding import words_take_stdin
from vfs.call_ids import current_call, current_session
from vfs.deadline import Deadline, current_exec_depth, exec_depth
from vfs.kernel_store.claims import commit_claim, settle_claim
from vfs.mcp_servers.directory import (
    MCP_HEAD,
    MCP_SEAM_HEAD,
    RungsRefusalError,
    ask_mcp_rungs,
    find_leaf,
    leaf_ask_seam,
    parse_mcp_path,
)
from vfs.mcp_servers.reply import (
    PlannedBlockSave,
    ReplyRefusal,
    parse_tool_reply,
    plan_block_save,
    render_reply_stream,
)
from vfs.mcp_servers.snapshot import SERVER_SUBDIRS, ToolEntry
from vfs.offload import ToolPlaces, run_in_tool_thread
from vfs.paths import Path, seam_address
from vfs.results import ErrorKind, Outcome, ResultError, Run, SavedBlock, Severity, classified, refused
from vfs.results.execution import ExecStreams, run_of, writes_from_run
from vfs.shell.budgets import ShellBudgets
from vfs.shell.host import active_line_budget
from vfs.storage.grants import LEVEL_RANK
from vfs.tool_input import (
    bind_refusal_run,
    input_budget_run,
    prepare_call_input,
    timeout_run,
    total_words_bytes,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine, Mapping, Sequence
    from typing import TypeAlias

    from vfs.authority import Authority
    from vfs.kernel_store.store import KernelStore
    from vfs.mcp_servers.owner import ServerOwner
    from vfs.mounts import Mount
    from vfs.ops import Rung
    from vfs.tool_input import ReadFile, StatFile

    ExecAdmit: TypeAlias = Callable[[Mapping[str, object]], Coroutine[Any, Any, Run | None]]
    WriteBlocks: TypeAlias = Callable[[PlannedBlockSave], Coroutine[Any, Any, Outcome]]

_log: Final = logging.getLogger(__name__)

# Rung required to invoke a connected server's tool through exec.
MCP_CALL_RUNG: Final[Rung] = "contribute"
_LIST_RANK: Final = LEVEL_RANK["list"]
_CONTRIBUTE_RANK: Final = LEVEL_RANK[MCP_CALL_RUNG]

# Input byte ceiling and offload thresholds aligned with registered tool calls.
TOOL_INPUT_BYTES: Final[int] = ShellBudgets.from_mapping().memory_bytes
_CHECK_OFFLOAD_BYTES: Final = 262_144
_CHECK_OFFLOAD_VALUES: Final = 4_096

_ONLY_TOOL_DETAIL: Final = "only a tool is run"
_LIST_UNREADABLE_DETAIL: Final = "the server's list could not be read again; the call was not sent"


# ---------------------------------------------------------------------------
# Execution runtime and entry points
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class McpExecRuntime:
    """Kernel-owned execution collaborators passed into :func:`answer_mcp_exec`."""

    kernel: object
    store: KernelStore
    places: ToolPlaces
    default_deadline_ms: int
    hop_budget: int
    has_exec_policy: Callable[[], bool]
    admit_exec: ExecAdmit
    stat_file: StatFile
    read_file: ReadFile
    write_blocks: WriteBlocks


async def answer_mcp_takes_stdin(
    servers: Mapping[str, ServerOwner],
    mount: Mount,
    full: Path,
    *,
    who: Authority,
    words: Sequence[str],
    places: ToolPlaces | None = None,
    default_deadline_ms: int = 30_000,
) -> bool:
    """Prove mask and ``contribute`` at ``/mcp/<server>/tools/<tool>`` and return whether *words* take stdin."""
    if full == MCP_HEAD or "exec" in mount.deny_ops:
        return False
    parsed = parse_mcp_path(full)
    if parsed.level != "leaf" or parsed.subdir != "tools" or parsed.deeper:
        return False
    ask_seam = leaf_ask_seam(parsed)
    try:
        rungs = await ask_mcp_rungs(mount, (ask_seam,), who)
    except RungsRefusalError:
        return False
    if LEVEL_RANK[rungs[ask_seam]] < _CONTRIBUTE_RANK:
        return False
    owner = servers.get(parsed.server)
    if owner is None:
        return False
    entry = owner.snapshot.tools.get(parsed.leaf)
    if entry is None:
        return False
    words_bytes = total_words_bytes(words)
    if words_bytes is None or words_bytes > TOOL_INPUT_BYTES:
        return False
    binding = entry.binding
    if places is not None and (words_bytes >= _CHECK_OFFLOAD_BYTES or len(words) >= _CHECK_OFFLOAD_VALUES):
        deadline = Deadline.after(default_deadline_ms / 1000.0)
        try:
            return await run_in_tool_thread(places, lambda: words_take_stdin(binding, words), deadline, logger=_log)
        except TimeoutError:
            return False
    return words_take_stdin(binding, words)


async def answer_mcp_exec(
    servers: Mapping[str, ServerOwner],
    mount: Mount,
    full: Path,
    *,
    who: Authority,
    words: Sequence[str],
    arguments: dict[str, Any] | None,
    stdin: bytes | None,
    cwd: Path,
    call_template: Mapping[str, object],
    runtime: McpExecRuntime,
) -> ExecStreams:
    """Execute one connected MCP server tool at ``/mcp/<server>/tools/<tool>`` (or print its manual on ``--help``)."""
    is_help = bool(words) and words[0] == "--help" and arguments is None
    check_rung: Rung = "read" if is_help else MCP_CALL_RUNG

    if full == MCP_HEAD:
        return await _refuse_head_exec(mount, who)

    parsed = parse_mcp_path(full)
    owner = servers.get(parsed.server)
    # Hold the snapshot this call began with across admission, binding, and policy checks.
    snap = owner.snapshot if owner is not None else None
    ask_seam = leaf_ask_seam(parsed) if parsed.level == "leaf" else seam_address(full)

    try:
        rungs = await ask_mcp_rungs(mount, (ask_seam,), who)
    except RungsRefusalError as exc:
        return _streams_of(run_of(refused("exec", *exc.errors)))

    rung = rungs[ask_seam]
    if who.is_anonymous and LEVEL_RANK[rung] < LEVEL_RANK[check_rung]:
        return _streams_of(run_of(refused("exec", classified(ErrorKind.unauthenticated, full))))
    if LEVEL_RANK[rung] < _LIST_RANK:
        return _streams_of(run_of(refused("exec", classified(ErrorKind.not_found, full))))

    if snap is None or parsed.deeper:
        return _streams_of(run_of(refused("exec", classified(ErrorKind.not_found, full))))
    if parsed.level == "server":
        return _refuse_non_tool(full, rung, who)
    if parsed.level == "subdir":
        if parsed.subdir not in SERVER_SUBDIRS:
            return _streams_of(run_of(refused("exec", classified(ErrorKind.not_found, full))))
        return _refuse_non_tool(full, rung, who)

    leaf = find_leaf(snap, parsed.subdir, parsed.leaf)
    if leaf is None:
        return _streams_of(run_of(refused("exec", classified(ErrorKind.not_found, full))))
    if leaf.kind != "tool":
        return _refuse_non_tool(full, rung, who)

    assert owner is not None and isinstance(leaf.entry, ToolEntry)
    entry = leaf.entry

    if LEVEL_RANK[rung] < LEVEL_RANK[check_rung]:
        detail = f"requires {check_rung}"
        return _streams_of(run_of(refused("exec", classified(ErrorKind.permission_denied, leaf.face, detail=detail))))

    if is_help:
        if stdin is not None:
            return _streams_of(bind_refusal_run(leaf.face, entry.binding.format_refusal("standard input was not read")))
        if runtime.has_exec_policy():
            help_call = {
                **call_template,
                "path": str(leaf.face),
                "args": ("--help",),
                "arguments": None,
                "stdin": None,
            }
            if (denied := await runtime.admit_exec(help_call)) is not None:
                return _streams_of(run_of(denied))
        return _streams_of(Run(ops=("exec",), stdout=entry.manual, stderr="", exit_code=0))

    if current_exec_depth() >= runtime.hop_budget:
        detail = f"{entry.name}: exec depth exceeds {runtime.hop_budget}"
        return _streams_of(run_of(refused("exec", classified(ErrorKind.budget_exhausted, leaf.face, detail=detail))))

    with exec_depth():
        prepared = await prepare_call_input(
            entry.binding,
            leaf.face,
            words=words,
            arguments=arguments,
            stdin=stdin,
            cwd=cwd,
            input_budget=TOOL_INPUT_BYTES,
            offload_bytes=_CHECK_OFFLOAD_BYTES,
            offload_values=_CHECK_OFFLOAD_VALUES,
            timeout_seconds=runtime.default_deadline_ms / 1000.0,
            places=runtime.places,
            logger=_log,
            stat_file=runtime.stat_file,
            read_file=runtime.read_file,
        )
        if isinstance(prepared, Run):
            return _streams_of(prepared)

        checked = await _check_prepared_arguments(
            prepared.mode,
            prepared.arguments,
            prepared.raw_text,
            entry=entry,
            face=leaf.face,
            deadline=prepared.deadline,
            timeout_seconds=runtime.default_deadline_ms / 1000.0,
            places=runtime.places,
        )
        if isinstance(checked, Run):
            return _streams_of(checked)

        if runtime.has_exec_policy():
            policy_call = {
                **call_template,
                "path": str(leaf.face),
                "args": (),
                "arguments": checked,
                "stdin": None,
            }
            if (denied := await runtime.admit_exec(policy_call)) is not None:
                return _streams_of(run_of(denied))

        active_call = current_call()
        if active_call is None or active_call.kernel is not runtime.kernel:
            return _streams_of(
                _fixed_refusal(ErrorKind.unavailable, leaf.face, exit_code=126, detail="the call was not sent")
            )
        call_id = active_call.call_id
        session = current_session(runtime.kernel)
        session_owner_id = session.owner_id if session is not None else None
        session_id = session.id if session is not None else None
        actor = str.__str__(who.actor.sub)
        actor_kind = str.__str__(who.actor.kind)

        call_deadline = _call_deadline(runtime.default_deadline_ms)
        freshness = await owner.ensure_fresh_snapshot(call_deadline)
        if freshness == "disconnected":
            return _streams_of(
                _fixed_refusal(
                    ErrorKind.backend_unavailable, leaf.face, exit_code=126, detail="the server is disconnected"
                )
            )
        if freshness == "timeout":
            return _streams_of(
                _fixed_refusal(
                    ErrorKind.timeout, leaf.face, exit_code=124, detail="the call timed out; the call was not sent"
                )
            )
        if freshness in ("walk_failed", "walk_blocked"):
            return _streams_of(
                _fixed_refusal(ErrorKind.backend_unavailable, leaf.face, exit_code=126, detail=_LIST_UNREADABLE_DETAIL)
            )

        async def _commit_claim() -> None:
            await commit_claim(
                runtime.store,
                call_id=call_id,
                server=parsed.server,
                tool=entry.name,
                actor=actor,
                actor_kind=actor_kind,
                session_owner_id=session_owner_id,
                session_id=session_id,
            )

        outcome = await owner.call_tool(
            tool_name=entry.name,
            expected_digest=entry.descriptor_digest,
            arguments=checked,
            deadline=call_deadline,
            commit_claim=_commit_claim,
        )

        # Call place is released and the call deadline has ended; render, save blocks, and settle.
        if outcome.error_kind is not None:
            errors: list[ResultError] = [classified(outcome.error_kind, leaf.face, detail=outcome.detail)]
            if outcome.settled:
                warn = await settle_claim(
                    runtime.store,
                    call_id=call_id,
                    exit_code=outcome.exit_code,
                    error_kind=str(outcome.error_kind),
                )
                if warn is not None:
                    errors.append(warn)
            return _streams_of(Run(ops=("exec",), errors=errors, stdout="", stderr="", exit_code=outcome.exit_code))

        assert outcome.reply is not None
        parsed_reply = parse_tool_reply(outcome.reply)
        if isinstance(parsed_reply, ReplyRefusal):
            return await _settle_reply_refusal(runtime.store, call_id, leaf.face, parsed_reply)

        warnings: list[ResultError] = []
        saved_blocks: tuple[SavedBlock, ...] = ()
        if parsed_reply.blocks and who.session_folder is not None:
            planned = plan_block_save(who.session_folder, parsed_reply.blocks)
            candidate_text = render_reply_stream(parsed_reply, saved_paths=planned.paths)
            if isinstance(candidate_text, ReplyRefusal):
                return await _settle_reply_refusal(runtime.store, call_id, leaf.face, candidate_text)
            write_outcome = await runtime.write_blocks(planned)
            if write_outcome.success:
                stream_text = candidate_text
                saved_blocks = planned.saved_entries
            else:
                failed_text = render_reply_stream(parsed_reply, saved_paths=None, save_failed=True)
                assert isinstance(failed_text, str)
                stream_text = failed_text
                warnings.append(write_outcome.failures[0].model_copy(update={"severity": Severity.warning}))
        else:
            rendered = render_reply_stream(parsed_reply, saved_paths=None)
            if isinstance(rendered, ReplyRefusal):
                return await _settle_reply_refusal(runtime.store, call_id, leaf.face, rendered)
            stream_text = rendered

        exit_code = 1 if parsed_reply.is_error else 0
        settle_warn = await settle_claim(runtime.store, call_id=call_id, exit_code=exit_code, error_kind=None)
        if settle_warn is not None:
            warnings.append(settle_warn)

        stdout = "" if parsed_reply.is_error else stream_text
        stderr = stream_text if parsed_reply.is_error else ""
        run = Run(ops=("exec",), errors=warnings, stdout=stdout, stderr=stderr, exit_code=exit_code)
        return ExecStreams(writes_from_run(run), run, saved=saved_blocks)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _streams_of(run: Run) -> ExecStreams:
    return ExecStreams(writes_from_run(run), run)


def _fixed_refusal(kind: ErrorKind, path: Path, *, exit_code: int, detail: str) -> Run:
    return Run(ops=("exec",), errors=[classified(kind, path, detail=detail)], stdout="", stderr="", exit_code=exit_code)


async def _refuse_head_exec(mount: Mount, who: Authority) -> ExecStreams:
    try:
        rungs = await ask_mcp_rungs(mount, (MCP_SEAM_HEAD,), who)
    except RungsRefusalError as exc:
        return _streams_of(run_of(refused("exec", *exc.errors)))
    return _refuse_non_tool(MCP_HEAD, rungs[MCP_SEAM_HEAD], who)


def _refuse_non_tool(path: Path, rung: Rung, who: Authority) -> ExecStreams:
    if who.is_anonymous and LEVEL_RANK[rung] < _CONTRIBUTE_RANK:
        return _streams_of(run_of(refused("exec", classified(ErrorKind.unauthenticated, path))))
    if LEVEL_RANK[rung] < _LIST_RANK:
        return _streams_of(run_of(refused("exec", classified(ErrorKind.not_found, path))))
    if LEVEL_RANK[rung] < _CONTRIBUTE_RANK:
        return _streams_of(
            run_of(refused("exec", classified(ErrorKind.permission_denied, path, detail=f"requires {MCP_CALL_RUNG}")))
        )
    return _streams_of(run_of(refused("exec", classified(ErrorKind.unsupported, path, detail=_ONLY_TOOL_DETAIL))))


def _call_deadline(default_deadline_ms: int) -> Deadline:
    """Start the call deadline at the file system ceiling, or the active line's deadline where sooner."""
    own = Deadline.after(default_deadline_ms / 1000.0)
    active = active_line_budget()
    if active is not None and active.deadline.at is not None and (own.at is None or active.deadline.at < own.at):
        return active.deadline
    return own


async def _settle_reply_refusal(
    store: KernelStore,
    call_id: str,
    face: Path,
    refusal: ReplyRefusal,
) -> ExecStreams:
    errors: list[ResultError] = [classified(refusal.error_kind, face, detail=refusal.detail)]
    warn = await settle_claim(store, call_id=call_id, exit_code=refusal.exit_code, error_kind=str(refusal.error_kind))
    if warn is not None:
        errors.append(warn)
    return _streams_of(Run(ops=("exec",), errors=errors, stdout="", stderr="", exit_code=refusal.exit_code))


def _reject_json_constant(token: str) -> Any:
    msg = f"non-standard JSON constant {token!r}"
    raise ValueError(msg)


async def _check_prepared_arguments(
    mode: str,
    arguments: dict[str, Any] | None,
    raw_text: str | None,
    *,
    entry: ToolEntry,
    face: Path,
    deadline: Deadline | None,
    timeout_seconds: float,
    places: ToolPlaces,
) -> dict[str, Any] | Run:
    """Parse JSON text if needed and apply the three host-side argument checks, offloading large payloads."""
    effective_deadline = deadline if deadline is not None else Deadline.after(timeout_seconds)
    if mode == "json_text":
        assert raw_text is not None
        text_bytes = len(raw_text.encode("utf-8"))

        def _parse_and_check() -> dict[str, Any] | Run:
            try:
                parsed_obj = json.loads(raw_text, parse_constant=_reject_json_constant)
            except ValueError:
                return _fixed_refusal(ErrorKind.invalid, face, exit_code=2, detail="arguments must be valid JSON")
            return _validate_three_checks(parsed_obj, entry=entry, face=face)

        if text_bytes >= _CHECK_OFFLOAD_BYTES:
            try:
                return await run_in_tool_thread(places, _parse_and_check, effective_deadline, logger=_log)
            except TimeoutError:
                return timeout_run(entry.name, face)
        return _parse_and_check()

    assert arguments is not None
    if len(arguments) >= _CHECK_OFFLOAD_VALUES:
        try:
            return await run_in_tool_thread(
                places,
                lambda: _validate_three_checks(arguments, entry=entry, face=face),
                effective_deadline,
                logger=_log,
            )
        except TimeoutError:
            return timeout_run(entry.name, face)
    return _validate_three_checks(arguments, entry=entry, face=face)


def _validate_three_checks(obj: Any, *, entry: ToolEntry, face: Path) -> dict[str, Any] | Run:
    """Enforce the three host-side checks: finite JSON object within budget, required keys, additionalProperties."""
    if not isinstance(obj, dict):
        return _fixed_refusal(ErrorKind.invalid, face, exit_code=2, detail="arguments must be a JSON object")

    bad_detail = _check_json_value_tree(obj)
    if bad_detail is not None:
        return _fixed_refusal(ErrorKind.invalid, face, exit_code=2, detail=bad_detail)

    try:
        encoded = json.dumps(obj, allow_nan=False, separators=(",", ":"), ensure_ascii=False)
        encoded_bytes = encoded.encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError):
        return _fixed_refusal(ErrorKind.invalid, face, exit_code=2, detail="arguments must be a JSON object")

    if len(encoded_bytes) > TOOL_INPUT_BYTES:
        return input_budget_run(entry.name, face, TOOL_INPUT_BYTES)

    clean_obj: dict[str, Any] = json.loads(encoded)

    for req in entry.required:
        if req not in clean_obj:
            return _fixed_refusal(ErrorKind.invalid, face, exit_code=2, detail=f"missing required argument {req!r}")

    if entry.forbid_additional:
        for key in sorted(clean_obj):
            if key not in entry.declared_properties:
                return _fixed_refusal(ErrorKind.invalid, face, exit_code=2, detail=f"unexpected argument {key!r}")

    return clean_obj


def _check_json_value_tree(root: dict[str, Any]) -> str | None:
    """Iteratively verify every key and value is finite JSON without formatting any caller value in errors."""
    # Stack entries are (key_label, value, leaving_container_id).
    stack: list[tuple[str, Any, int | None]] = [("", root, None)]
    active_ids: set[int] = set()

    while stack:
        label, value, leave_id = stack.pop()
        if leave_id is not None:
            active_ids.discard(leave_id)
            continue

        if value is None or isinstance(value, (bool, int, str)):
            continue
        if isinstance(value, float):
            if not math.isfinite(value):
                return f"argument {label!r} must be a finite JSON value"
            continue
        if isinstance(value, dict):
            obj_id = id(value)
            if obj_id in active_ids:
                return f"argument {label!r} contains a circular reference" if label else "arguments contain a cycle"
            active_ids.add(obj_id)
            stack.append((label, None, obj_id))
            for k, v in value.items():
                if not isinstance(k, str):
                    return f"argument {label!r} keys must be strings" if label else "argument keys must be strings"
                child_label = f"{label}.{k}" if label else k
                stack.append((child_label, v, None))
            continue
        if isinstance(value, (list, tuple)):
            seq_id = id(value)
            if seq_id in active_ids:
                return f"argument {label!r} contains a circular reference"
            active_ids.add(seq_id)
            stack.append((label, None, seq_id))
            stack.extend((label, item, None) for item in value)
            continue
        return f"argument {label!r} is not JSON-serializable"
    return None
