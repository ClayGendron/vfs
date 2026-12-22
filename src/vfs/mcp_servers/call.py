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

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

import pydantic_core

from vfs.call_ids import current_call, current_session
from vfs.deadline import Deadline, current_exec_depth, exec_depth
from vfs.kernel_store.claims import ClaimConflictError, commit_claim, settle_claim
from vfs.kernel_store.store import KernelStoreUnavailable
from vfs.mcp_servers.directory import (
    MCP_HEAD,
    MCP_SEAM_HEAD,
    RungsRefusalError,
    ask_mcp_rungs,
    effective_mcp_deadline,
    find_leaf,
    leaf_ask_seam,
    parse_mcp_path,
)
from vfs.mcp_servers.owner import CallOutcome
from vfs.mcp_servers.pool import CALLER_REFUSED_DETAIL, TOO_LARGE_DETAIL, PoolRefusal
from vfs.mcp_servers.registry import CallerOwner, CallerServers
from vfs.mcp_servers.reply import (
    PlannedBlockSave,
    ReplyRefusal,
    parse_tool_reply,
    plan_block_save,
    render_reply_stream,
)
from vfs.mcp_servers.snapshot import SERVER_SUBDIRS, ToolEntry
from vfs.offload import ToolPlaces, run_in_tool_thread
from vfs.ops import VERB_RUNGS
from vfs.paths import Path, seam_address
from vfs.results import ErrorKind, Outcome, ResultError, Run, SavedBlock, Severity, classified, refused
from vfs.results.execution import ExecStreams, run_of, writes_from_run
from vfs.storage.grants import LEVEL_RANK
from vfs.tool_input import (
    TOOL_CHECK_OFFLOAD_BYTES,
    TOOL_CHECK_OFFLOAD_VALUES,
    TOOL_INPUT_BYTES,
    ArgumentIssue,
    bind_refusal_run,
    input_budget_run,
    prepare_call_input,
    unsent_timeout_run,
    walk_arguments,
    words_take_stdin_checked,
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

_LIST_RANK: Final = LEVEL_RANK["list"]
_RUN_RANK: Final = LEVEL_RANK[VERB_RUNGS["exec"].primary]

# Shared offload thresholds referenced via module attributes so tests can narrow them.
_CHECK_OFFLOAD_BYTES: Final = TOOL_CHECK_OFFLOAD_BYTES
_CHECK_OFFLOAD_VALUES: Final = TOOL_CHECK_OFFLOAD_VALUES

_ONLY_TOOL_DETAIL: Final = "only a tool is run"
_INVALID_JSON_DETAIL: Final = "arguments must be valid JSON"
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
    servers: Mapping[str, ServerOwner | CallerOwner],
    mount: Mount,
    full: Path,
    *,
    who: Authority,
    words: Sequence[str],
    places: ToolPlaces | None = None,
    default_deadline_ms: int = 30_000,
) -> bool:
    """Prove mask and ``read`` at ``/mcp/<server>/tools/<tool>`` and return whether *words* take stdin."""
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
    if LEVEL_RANK[rungs[ask_seam]] < _RUN_RANK:
        return False
    owner = servers.get(parsed.server)
    if owner is None and isinstance(servers, CallerServers) and servers.acts_as_caller(parsed.server):
        opened = await servers.open(parsed.server, effective_mcp_deadline(default_deadline_ms))
        if isinstance(opened, PoolRefusal):
            # The exec that follows meets the refusal; gathered input is refused loudly, withheld is lost.
            return True
        owner = opened
    if owner is None:
        return False
    entry = owner.snapshot.tools.get(parsed.leaf)
    if entry is None:
        return False
    return await words_take_stdin_checked(
        entry.binding,
        words,
        input_budget=TOOL_INPUT_BYTES,
        offload_bytes=_CHECK_OFFLOAD_BYTES,
        offload_values=_CHECK_OFFLOAD_VALUES,
        places=places,
        default_deadline_ms=default_deadline_ms,
        logger=_log,
    )


async def answer_mcp_exec(
    servers: Mapping[str, ServerOwner | CallerOwner],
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
    check_rung = VERB_RUNGS["exec"].primary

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

    # A server that acts as its caller: the deadline is made before the open, which the call awaits.
    open_deadline: Deadline | None = None
    if owner is None and isinstance(servers, CallerServers) and servers.acts_as_caller(parsed.server):
        open_deadline = effective_mcp_deadline(runtime.default_deadline_ms)
        opened = await servers.open(parsed.server, open_deadline)
        if isinstance(opened, PoolRefusal):
            return _streams_of(_fixed_refusal(opened.kind, full, exit_code=opened.exit_code, detail=opened.detail))
        owner, snap = opened, opened.snapshot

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
        prep_deadline = effective_mcp_deadline(runtime.default_deadline_ms)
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
            deadline=prep_deadline,
            unsent_timeout=True,
        )
        if isinstance(prepared, Run):
            return _streams_of(prepared)

        checked = await _check_prepared_arguments(
            prepared.mode,
            prepared.arguments,
            prepared.raw_text,
            entry=entry,
            face=leaf.face,
            deadline=prep_deadline,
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

        call_deadline = open_deadline or effective_mcp_deadline(runtime.default_deadline_ms)
        if isinstance(owner, CallerOwner) and (asked := await owner.ask(call_deadline)) is not None:
            return _streams_of(_fixed_refusal(asked.kind, leaf.face, exit_code=asked.exit_code, detail=asked.detail))
        freshness = await owner.ensure_fresh_snapshot(call_deadline)
        if freshness == "disconnected":
            return _streams_of(
                _fixed_refusal(
                    ErrorKind.backend_unavailable, leaf.face, exit_code=126, detail="the server is disconnected"
                )
            )
        if freshness == "timeout":
            return _streams_of(unsent_timeout_run(leaf.face))
        if freshness == "too_large":
            return _streams_of(
                _fixed_refusal(ErrorKind.backend_unavailable, leaf.face, exit_code=126, detail=TOO_LARGE_DETAIL)
            )
        if freshness == "refused":
            return _streams_of(
                _fixed_refusal(ErrorKind.permission_denied, leaf.face, exit_code=126, detail=CALLER_REFUSED_DETAIL)
            )
        if freshness in ("walk_failed", "walk_blocked"):
            return _streams_of(
                _fixed_refusal(ErrorKind.backend_unavailable, leaf.face, exit_code=126, detail=_LIST_UNREADABLE_DETAIL)
            )

        async def _commit_claim(deadline: Deadline) -> CallOutcome | None:
            return await _run_claim_commit(
                runtime.store,
                call_id=call_id,
                server=parsed.server,
                tool=entry.name,
                actor=actor,
                actor_kind=actor_kind,
                session_owner_id=session_owner_id,
                session_id=session_id,
                deadline=deadline,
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
                if isinstance(failed_text, ReplyRefusal):
                    return await _settle_reply_refusal(runtime.store, call_id, leaf.face, failed_text)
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


async def _run_claim_commit(
    store: KernelStore,
    *,
    call_id: str,
    server: str,
    tool: str,
    actor: str,
    actor_kind: str,
    session_owner_id: str | None,
    session_id: str | None,
    deadline: Deadline,
) -> CallOutcome | None:
    """Commit the call claim under *deadline*, translating every store failure into an unsent :class:`CallOutcome`."""
    try:
        async with asyncio.timeout(deadline.remaining()):
            await commit_claim(
                store,
                call_id=call_id,
                server=server,
                tool=tool,
                actor=actor,
                actor_kind=actor_kind,
                session_owner_id=session_owner_id,
                session_id=session_id,
            )
    except ClaimConflictError as exc:
        return CallOutcome.unsent(ErrorKind.conflict, 126, str(exc))
    except KernelStoreUnavailable as exc:
        if exc.error.kind is ErrorKind.schema_mismatch:
            return CallOutcome.unsent(ErrorKind.schema_mismatch, 126, exc.error.message)
        if exc.error.kind is ErrorKind.in_doubt:
            return CallOutcome.unsent(ErrorKind.unavailable, 126, "the call was not sent")
        return CallOutcome.unsent(ErrorKind.unavailable, 126, exc.error.message or "the call was not sent")
    except TimeoutError:
        return CallOutcome.unsent(ErrorKind.timeout, 124, "the call was not sent")
    except asyncio.CancelledError:
        raise
    except Exception:
        return CallOutcome.unsent(ErrorKind.unavailable, 126, "the call was not sent")
    return None


async def _refuse_head_exec(mount: Mount, who: Authority) -> ExecStreams:
    try:
        rungs = await ask_mcp_rungs(mount, (MCP_SEAM_HEAD,), who)
    except RungsRefusalError as exc:
        return _streams_of(run_of(refused("exec", *exc.errors)))
    return _refuse_non_tool(MCP_HEAD, rungs[MCP_SEAM_HEAD], who)


def _refuse_non_tool(path: Path, rung: Rung, who: Authority) -> ExecStreams:
    if who.is_anonymous and LEVEL_RANK[rung] < _RUN_RANK:
        return _streams_of(run_of(refused("exec", classified(ErrorKind.unauthenticated, path))))
    if LEVEL_RANK[rung] < _LIST_RANK:
        return _streams_of(run_of(refused("exec", classified(ErrorKind.not_found, path))))
    if LEVEL_RANK[rung] < _RUN_RANK:
        return _streams_of(
            run_of(
                refused(
                    "exec",
                    classified(ErrorKind.permission_denied, path, detail=f"requires {VERB_RUNGS['exec'].primary}"),
                )
            )
        )
    return _streams_of(run_of(refused("exec", classified(ErrorKind.unsupported, path, detail=_ONLY_TOOL_DETAIL))))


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


async def _check_prepared_arguments(
    mode: str,
    arguments: dict[str, Any] | None,
    raw_text: str | None,
    *,
    entry: ToolEntry,
    face: Path,
    deadline: Deadline,
    places: ToolPlaces,
) -> dict[str, Any] | Run:
    """Parse JSON text or walk ``arguments=`` and apply the three host-side checks, offloading large payloads."""
    if mode == "json_text":
        assert raw_text is not None
        text_bytes = len(raw_text.encode("utf-8"))

        def _parse_and_check() -> dict[str, Any] | Run:
            return _parse_json_text_object(raw_text, entry=entry, face=face)

        if text_bytes >= _CHECK_OFFLOAD_BYTES:
            try:
                return await run_in_tool_thread(places, _parse_and_check, deadline, logger=_log)
            except TimeoutError:
                return unsent_timeout_run(face)
        return _parse_and_check()

    assert arguments is not None
    pre = walk_arguments(
        arguments,
        value_cap=_CHECK_OFFLOAD_VALUES,
        char_cap=_CHECK_OFFLOAD_BYTES,
        check_utf8_and_int=True,
        allow_tuples=True,
    )
    if isinstance(pre, ArgumentIssue):
        return _issue_run(pre, entry=entry, face=face)

    offload = pre == "offload"

    def _validate_dict() -> dict[str, Any] | Run:
        return _clean_and_check_dict(arguments, walk_full=offload, entry=entry, face=face)

    if offload:
        try:
            return await run_in_tool_thread(places, _validate_dict, deadline, logger=_log)
        except TimeoutError:
            return unsent_timeout_run(face)
    return _validate_dict()


def _parse_json_text_object(raw_text: str, *, entry: ToolEntry, face: Path) -> dict[str, Any] | Run:
    """Parse strict JSON text, nesting bounded by the parser alone, and enforce required/additional keys."""
    try:
        parsed_obj = pydantic_core.from_json(raw_text, allow_inf_nan=False)
    except ValueError:
        try:
            loose = pydantic_core.from_json(raw_text, allow_inf_nan=True)
        except ValueError:
            loose = None
        if isinstance(loose, dict):
            issue = walk_arguments(loose, value_cap=None, char_cap=None)
            if isinstance(issue, ArgumentIssue):
                return _issue_run(issue, entry=entry, face=face)
        return _fixed_refusal(ErrorKind.invalid, face, exit_code=2, detail=_INVALID_JSON_DETAIL)

    if not isinstance(parsed_obj, dict):
        return _fixed_refusal(ErrorKind.invalid, face, exit_code=2, detail="arguments must be a JSON object")
    # A number written past a float's range, ``1e400``, is parsed as infinity, which JSON cannot hold.
    issue = walk_arguments(parsed_obj, value_cap=None, char_cap=None)
    if isinstance(issue, ArgumentIssue):
        return _issue_run(issue, entry=entry, face=face)
    return _check_object_keys(parsed_obj, entry=entry, face=face)


def _clean_and_check_dict(
    obj: dict[str, Any],
    *,
    walk_full: bool,
    entry: ToolEntry,
    face: Path,
) -> dict[str, Any] | Run:
    """Validate an ``arguments=`` mapping, round-trip into plain JSON types within budget, and check keys."""
    if walk_full:
        issue = walk_arguments(
            obj,
            value_cap=None,
            char_cap=None,
            check_utf8_and_int=True,
            allow_tuples=True,
            max_bytes=TOOL_INPUT_BYTES,
        )
        if isinstance(issue, ArgumentIssue):
            return _issue_run(issue, entry=entry, face=face)

    try:
        encoded = json.dumps(obj, allow_nan=False, separators=(",", ":"), ensure_ascii=False)
    except RecursionError:
        return _fixed_refusal(ErrorKind.invalid, face, exit_code=2, detail=_INVALID_JSON_DETAIL)
    encoded_bytes = encoded.encode("utf-8")
    if len(encoded_bytes) > TOOL_INPUT_BYTES:
        return input_budget_run(entry.name, face, TOOL_INPUT_BYTES)

    # The text is parsed as ``--json`` text is, so nesting past the parser's limit is refused alike.
    try:
        clean_obj: dict[str, Any] = pydantic_core.from_json(encoded_bytes, allow_inf_nan=False)
    except ValueError:
        return _fixed_refusal(ErrorKind.invalid, face, exit_code=2, detail=_INVALID_JSON_DETAIL)
    return _check_object_keys(clean_obj, entry=entry, face=face)


def _check_object_keys(clean_obj: dict[str, Any], *, entry: ToolEntry, face: Path) -> dict[str, Any] | Run:
    """Enforce required keys and ``additionalProperties: false`` naming only the offending key."""
    for req in entry.required:
        if req not in clean_obj:
            return _fixed_refusal(ErrorKind.invalid, face, exit_code=2, detail=f"missing required argument {req!r}")
    if entry.forbid_additional:
        for key in sorted(clean_obj):
            if key not in entry.declared_properties:
                return _fixed_refusal(ErrorKind.invalid, face, exit_code=2, detail=f"unexpected argument {key!r}")
    return clean_obj


def _issue_run(issue: ArgumentIssue, *, entry: ToolEntry, face: Path) -> Run:
    """Convert one :class:`ArgumentIssue` into a refusal ``Run`` naming the key path and never any caller value."""
    if issue.err_type == "input_budget":
        return input_budget_run(entry.name, face, TOOL_INPUT_BYTES)
    label = ".".join(str(part) for part in issue.loc if isinstance(part, str))
    detail = _format_issue_detail(label, issue.err_type)
    return _fixed_refusal(ErrorKind.invalid, face, exit_code=2, detail=detail)


def _format_issue_detail(label: str, code: str) -> str:
    """Format a safe ``vfs.invalid`` message naming *label* (when non-empty) and *code*, never a value."""
    target = f"argument {label!r}" if label else "arguments"
    if code == "finite_number":
        return f"{target} must be a finite JSON value"
    if code == "circular_reference":
        return f"{target} contains a circular reference"
    if code == "key_type":
        return f"{target} keys must be strings"
    if code == "invalid_utf8":
        return f"{target} must be valid UTF-8"
    if code == "int_too_large":
        return f"{target} is not a representable JSON integer"
    return f"{target} is not JSON-serializable"
