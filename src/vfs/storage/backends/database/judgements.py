"""Pre-mutation rights judgements for ``DatabaseStorage`` — one function per changing verb.

Each changing verb in ``WRITE_GATED_OPS`` has one judgement here,
returning every refusal the verb gives up to the point where a rights
refusal ends the call, in the verb's order. The verb calls that function
inside its transaction; :meth:`DatabaseStorage.admits` calls the same
function in an unfenced read session, writing nothing and taking no lock.

Pure preludes that read nothing run before any session opens: ``write``
(bodiless entries and append shape checks), ``restore`` (destination path
shape), ``move``/``copy`` (``if_dest_vids`` requires ``replace=True``),
``destroy`` (trash-view address check), and ``accept_body`` (system-only
and dialect support). The two membership verbs are purely checked against
``authority`` and their ids, so ``admits`` answers them without opening a
session.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Generic, Literal, TypeVar, assert_never

from vfs.authority import Authority
from vfs.models.entry import APPEND_STATES_NO_BIT
from vfs.ops import ACCEPT_BODY_SYSTEM_ONLY, ADDITIVE_WRITE, VERB_RUNGS, Needs
from vfs.paths import DESTROY_ADDRESS, ROOT, TRASH_ROOT, Path, address_of, check_target_path, is_trash_path
from vfs.results import ErrorKind, Outcome, ResultError, classified
from vfs.storage.backends.database.authorized import gate_transfer
from vfs.storage.backends.database.homes import assume_home, home_wanted
from vfs.storage.backends.database.rights import (
    WriteGate,
    denied,
    grant_refusal_for_grant,
    grant_refusal_for_posture,
    grant_refusal_for_revoke,
    membership_refusal,
)
from vfs.storage.backends.database.trash import DestroyPlan, RestorePermit, RestorePlan, destroy_plan, restore_plan
from vfs.storage.backends.database.writes import bodiless_refusals
from vfs.storage.calls import (
    AcceptBodyCall,
    AddMemberCall,
    ChangingCall,
    ChmodCall,
    CopyCall,
    DeleteCall,
    DestroyCall,
    EditCall,
    GrantCall,
    MkdirCall,
    MkedgeCall,
    MoveCall,
    RemoveMemberCall,
    RestoreCall,
    RevokeCall,
    RmedgeCall,
    SetPostureCall,
    WriteCall,
)
from vfs.storage.protocol import Held, targets_of
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping, Sequence

    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models import Edge, Entry
    from vfs.storage import ResolvedPair
    from vfs.storage.backends.database.engine import EngineHost
    from vfs.storage.backends.database.rights_reads import GateFor
    from vfs.storage.grants import GrantLevel, Posture
    from vfs.storage.replace import EditOperation
    from vfs.vid import VidOrAbsent

P = TypeVar("P", covariant=True)


@dataclass(frozen=True, slots=True)
class Judged(Generic[P]):
    """A verb's pre-mutation judgement: the resolved gate, any refusals, and an optional body plan."""

    gate: WriteGate | None
    refusals: tuple[ResultError, ...] = ()
    plan: P | None = None


# ---------------------------------------------------------------------------
# Preludes (pure checks run before opening a session)
# ---------------------------------------------------------------------------


def write_needs(
    entries: Sequence[Entry],
    *,
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
    if_absent: bool = False,
    append: bool = False,
) -> Needs:
    """The rung pair a ``write`` needs: additive when creating or appending, full write otherwise."""
    required = if_vids or {}
    marked = [required.get(entry.path) == ABSENT for entry in entries if entry.kind != "directory"]
    return ADDITIVE_WRITE if if_absent or append or (marked and all(marked)) else VERB_RUNGS["write"]


def write_prelude(
    *,
    entries: list[Entry],
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
    if_absent: bool = False,
    append: bool = False,
    parents: bool = False,
) -> tuple[tuple[ResultError, ...], Needs]:
    """Pure pre-transaction checks for ``write``: bodiless files, append shape, and required rung."""
    del parents
    if refusals := bodiless_refusals(entries):
        return tuple(refusals), VERB_RUNGS["write"]
    if append and (len(entries) != 1 or entries[0].kind == "directory"):
        return (classified(ErrorKind.invalid, detail="an append takes one file"),), VERB_RUNGS["write"]
    if append and entries[0].executable is not None:
        return (classified(ErrorKind.invalid, detail=APPEND_STATES_NO_BIT),), VERB_RUNGS["write"]
    if append and (if_vids or {}).get(entries[0].path) == ABSENT:
        refusal = classified(
            ErrorKind.invalid, detail="an append takes no ABSENT: an append to an absent path already creates it"
        )
        return (refusal,), VERB_RUNGS["write"]
    return (), write_needs(entries, if_vids=if_vids, if_absent=if_absent, append=append)


def restore_prelude(
    *, path: Path | None = None, paths: Sequence[Path] | None = None, to: Path | None = None
) -> tuple[ResultError, ...]:
    """Pure pre-transaction checks for ``restore`` when *to* names a destination path."""
    if to is None:
        return ()
    if paths is not None or path is None:
        return (classified(ErrorKind.invalid, detail="restore to applies to a single path, not paths"),)
    ok, reason = check_target_path(to, verb="write")
    if not ok:
        return (classified(ErrorKind.invalid, to, detail=reason),)
    if to == ROOT:
        return (classified(ErrorKind.invalid, to, detail="restore destination cannot be the root directory"),)
    return ()


def transfer_prelude(
    op: Literal["move", "copy"], *, replace: bool = False, if_dest_vids: Mapping[Path, VidOrAbsent] | None = None
) -> tuple[ResultError, ...]:
    """Pure pre-transaction check for ``move``/``copy`` destination preconditions."""
    if not replace and if_dest_vids is not None:
        detail = f"{op} takes if_dest_vids only with replace=True: without it the call lands only on a free path"
        return (classified(ErrorKind.invalid, detail=detail),)
    return ()


def destroy_prelude(*, path: Path) -> tuple[ResultError, ...]:
    """Pure pre-transaction check for ``destroy``: *path* must lie in the trash view."""
    if not is_trash_path(str(path)):
        return (classified(ErrorKind.invalid, path, detail=DESTROY_ADDRESS),)
    return ()


def accept_body_prelude(authority: Authority | None, host: EngineHost) -> tuple[ResultError, ...]:
    """Pure pre-transaction check for ``accept_body``: explicit system authority and supported dialect."""
    if authority is None or not authority.is_system:
        return (classified(ErrorKind.permission_denied, detail=ACCEPT_BODY_SYSTEM_ONLY),)
    if host.profile.body_slice is None:
        return (classified(ErrorKind.unsupported, detail=f"accept_body is not supported on {host.profile.name}"),)
    return ()


# ---------------------------------------------------------------------------
# Per-verb judgement functions
# ---------------------------------------------------------------------------


async def judge_write(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    entries: list[Entry],
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
    if_absent: bool = False,
    append: bool = False,
    parents: bool = False,
) -> Judged[None]:
    """Judge ``write`` targets at the rung its entries and flags require."""
    del host
    needs = write_needs(entries, if_vids=if_vids, if_absent=if_absent, append=append)

    async def check(gate: WriteGate) -> Judged[None]:
        refusals = await gate.targets(session, [entry.path for entry in entries], "upsert", parents=parents)
        return Judged(gate, tuple(refusals))

    return await _with_gate(session, gate_for, who, needs, check)


async def judge_edit(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    edits: list[EditOperation],
    path: Path | None = None,
    paths: Sequence[Path] | None = None,
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
) -> Judged[None]:
    """Judge ``edit`` targets at the modify rung."""
    del host, edits, if_vids
    return await _judge_modify(session, gate_for, who, "edit", targets_of(path, paths))


async def judge_chmod(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    executable: bool,
    path: Path | None = None,
    paths: Sequence[Path] | None = None,
) -> Judged[None]:
    """Judge ``chmod`` targets at the modify rung."""
    del host, executable
    return await _judge_modify(session, gate_for, who, "chmod", targets_of(path, paths))


async def judge_mkdir(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    path: Path,
    parents: bool = False,
    exist_ok: bool = False,
) -> Judged[None]:
    """Judge ``mkdir`` at the create rung."""
    del host, exist_ok

    async def check(gate: WriteGate) -> Judged[None]:
        return Judged(gate, tuple(await gate.targets(session, [path], "create", parents=parents)))

    return await _with_gate(session, gate_for, who, VERB_RUNGS["mkdir"], check)


async def judge_mkedge(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    edges: list[Edge],
    provenance: str = "system",
    held: Held = frozenset(),
) -> Judged[None]:
    """Judge ``mkedge`` sources as modify and targets as read, a named caller holding ``contribute`` at *held*."""
    del host, provenance

    async def check(gate: WriteGate) -> Judged[None]:
        refusals = await gate.targets(session, [edge.source for edge in edges], "modify")
        refusals += await gate.targets(session, [edge.target for edge in edges], "read")
        return Judged(gate, tuple(refusals))

    return await _with_gate(session, gate_for, who, VERB_RUNGS["mkedge"], check, held=held)


async def judge_rmedge(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    edges: list[Edge],
    held: Held = frozenset(),
) -> Judged[None]:
    """Judge ``rmedge`` sources as modify, *held* as for ``mkedge``; unnamed targets become per-row warnings."""
    del host

    async def check(gate: WriteGate) -> Judged[None]:
        return Judged(gate, tuple(await gate.targets(session, [edge.source for edge in edges], "modify")))

    return await _with_gate(session, gate_for, who, VERB_RUNGS["rmedge"], check, held=held)


async def judge_delete(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    path: Path | None = None,
    paths: Sequence[Path] | None = None,
    cascade: bool = True,
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
) -> Judged[None]:
    """Judge ``delete`` targets and, when *cascade* is true, their subtrees."""
    del host, if_vids
    targets = targets_of(path, paths)

    async def check(gate: WriteGate) -> Judged[None]:
        if refusals := await gate.targets(session, targets, "modify"):
            return Judged(gate, tuple(refusals))
        subtree = await gate.subtrees(session, targets, gate.needs.primary) if cascade else []
        return Judged(gate, tuple(subtree))

    return await _with_gate(session, gate_for, who, VERB_RUNGS["delete"], check)


async def judge_move(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    operations: list[ResolvedPair],
    replace: bool = False,
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
    if_dest_vids: Mapping[Path, VidOrAbsent] | None = None,
) -> Judged[None]:
    """Judge ``move`` pairs before the transfer ladder runs."""
    del if_vids, if_dest_vids
    return await _judge_transfer(session, host, gate_for, who, "move", operations, replace=replace)


async def judge_copy(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    operations: list[ResolvedPair],
    replace: bool = False,
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
    if_dest_vids: Mapping[Path, VidOrAbsent] | None = None,
) -> Judged[None]:
    """Judge ``copy`` pairs before the transfer ladder runs."""
    del if_vids, if_dest_vids
    return await _judge_transfer(session, host, gate_for, who, "copy", operations, replace=replace)


async def judge_restore(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    path: Path | None = None,
    paths: Sequence[Path] | None = None,
    to: Path | None = None,
    parents: bool = False,
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
) -> Judged[RestorePlan]:
    """Judge ``restore``: anonymous gate followed by :func:`restore_plan` under the caller's view."""
    targets = targets_of(path, paths)

    async def check(gate: WriteGate) -> Judged[RestorePlan]:
        checked = [Path._brand(address_of(str(target)).stored) for target in targets]
        if to is not None:
            checked.append(to)
        if refusals := await gate.anonymous(session, checked):
            return Judged(gate, tuple(refusals))

        plan = await restore_plan(
            session,
            host.tables,
            host.profile,
            host.parameter_budget,
            host.membership_budget,
            targets=targets,
            to=to,
            parents=parents,
            authority=who,
            permit=_restore_permit(gate, parents=parents),
            reach=lambda row: gate.whole or gate.view.holds(row, gate.needs.primary),
            hint=lambda s, errors: gate.view.hint(s, errors),
            if_vids=if_vids,
            mint=host.mint,
        )
        return Judged(gate, plan.refusals, plan)

    return await _with_gate(session, gate_for, who, VERB_RUNGS["restore"], check)


async def judge_destroy(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    path: Path,
) -> Judged[DestroyPlan]:
    """Judge ``destroy``: anonymous gate at trash paths followed by :func:`destroy_plan` under the host's window."""

    async def check(gate: WriteGate) -> Judged[DestroyPlan]:
        stored = Path._brand(address_of(str(path)).stored)
        if path != TRASH_ROOT and (refusals := await gate.anonymous(session, [stored])):
            return Judged(gate, tuple(refusals))
        plan = await destroy_plan(
            session,
            host.tables,
            host.profile,
            host.membership_budget,
            path=path,
            authority=who,
            shows=lambda row: gate.whole or gate.view.shows(row),
            trash_days=host.trash_days,
            kept=host.kept_apart,
        )
        return Judged(gate, plan.refusals, plan)

    return await _with_gate(session, gate_for, who, VERB_RUNGS["destroy"], check)


async def judge_grant(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    path: Path,
    principal: str,
    level: GrantLevel,
) -> Judged[None]:
    """Judge ``grant`` through :func:`~vfs.storage.backends.database.rights.grant_refusal_for_grant`."""
    return await _judge_one_refusal(
        session,
        gate_for,
        who,
        "grant",
        lambda gate: grant_refusal_for_grant(
            session,
            host.tables,
            host.profile,
            host.membership_budget,
            gate,
            path=path,
            principal=principal,
            level=level,
        ),
    )


async def judge_revoke(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    path: Path,
    principal: str,
) -> Judged[None]:
    """Judge ``revoke`` through :func:`~vfs.storage.backends.database.rights.grant_refusal_for_revoke`."""
    return await _judge_one_refusal(
        session,
        gate_for,
        who,
        "revoke",
        lambda gate: grant_refusal_for_revoke(
            session, host.tables, host.profile, host.membership_budget, gate, path=path, principal=principal
        ),
    )


async def judge_set_posture(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    path: Path,
    posture: Posture,
) -> Judged[None]:
    """Judge ``set_posture`` through :func:`~vfs.storage.backends.database.rights.grant_refusal_for_posture`."""
    del posture
    return await _judge_one_refusal(
        session,
        gate_for,
        who,
        "set_posture",
        lambda gate: grant_refusal_for_posture(
            session, host.tables, host.profile, host.membership_budget, gate, path=path
        ),
    )


# ---------------------------------------------------------------------------
# Pre-flight admits dispatch
# ---------------------------------------------------------------------------


async def admit_op(
    call: ChangingCall,
    host: EngineHost,
    gate_for: GateFor,
    authority: Authority | None,
    execute_read: Callable[[str, Callable[[AsyncSession], Awaitable[Outcome]], type[Outcome]], Awaitable[Outcome]],
) -> Outcome:
    """Answer :meth:`DatabaseStorage.admits` for typed *call* without writing or taking locks."""
    if isinstance(call, AcceptBodyCall):
        return Outcome(ops=(call.op,), errors=list(accept_body_prelude(authority, host)))
    who = Authority.system() if authority is None else authority
    if isinstance(call, AddMemberCall):
        return Outcome(
            ops=(call.op,), errors=list(_judge_membership(call.op, who, group=call.group, member=call.member))
        )
    if isinstance(call, RemoveMemberCall):
        return Outcome(
            ops=(call.op,), errors=list(_judge_membership(call.op, who, group=call.group, member=call.member))
        )
    if isinstance(call, WriteCall):
        refusals, _ = write_prelude(
            entries=call.entries,
            if_vids=call.if_vids,
            if_absent=call.if_absent,
            append=call.append,
            parents=call.parents,
        )
        if refusals:
            return Outcome(ops=(call.op,), errors=list(refusals))
    if isinstance(call, RestoreCall) and (refusals := restore_prelude(path=call.path, paths=call.paths, to=call.to)):
        return Outcome(ops=(call.op,), errors=list(refusals))
    if isinstance(call, (MoveCall, CopyCall)) and (
        refusals := transfer_prelude(call.op, replace=call.replace, if_dest_vids=call.if_dest_vids)
    ):
        return Outcome(ops=(call.op,), errors=list(refusals))
    if isinstance(call, DestroyCall) and (refusals := destroy_prelude(path=call.path)):
        return Outcome(ops=(call.op,), errors=list(refusals))

    wanted = home_wanted(host.keeps_homes, who, _destinations(call), itself=isinstance(call, MkdirCall))

    async def run(session: AsyncSession) -> Outcome:
        # A call the verb begins by making its caller's home is judged as though the home stood.
        if (assumed := await assume_home(session, host, wanted)) is not None and assumed.itself:
            return Outcome(ops=(call.op,), errors=[])
        judged = await _judge_in_session(session, call, host, gate_for, who)
        return Outcome(ops=(call.op,), errors=list(judged.refusals))

    return await execute_read(call.op, run, Outcome)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _with_gate(
    session: AsyncSession,
    gate_for: GateFor,
    who: Authority,
    needs: Needs,
    body: Callable[[WriteGate], Awaitable[Judged[P]]],
    *,
    held: Held = frozenset(),
) -> Judged[P]:
    """Resolve the caller's write gate at *needs*, *held* among its paths, and run *body*, or return its refusal."""
    gate = await gate_for(session, who, needs, held=held)
    if isinstance(gate, ResultError):
        return Judged(None, (gate,))
    return await body(gate)


def _destinations(call: ChangingCall) -> list[Path]:
    """The paths *call* would create at, where a verb that makes its caller's home looks for one."""
    if isinstance(call, WriteCall):
        return [entry.path for entry in call.entries]
    if isinstance(call, MkdirCall):
        return [call.path]
    if isinstance(call, (MoveCall, CopyCall)):
        return [pair.dest for pair in call.operations]
    if isinstance(call, RestoreCall):
        return [call.to] if call.to is not None else targets_of(call.path, call.paths)
    return []


def _judge_membership(
    op: Literal["add_member", "remove_member"], who: Authority, *, group: str, member: str
) -> tuple[ResultError, ...]:
    """Pure rights and id check for ``add_member`` or ``remove_member``."""
    refusal = membership_refusal(op, group, member, who)
    return () if refusal is None else (refusal,)


async def _judge_modify(
    session: AsyncSession,
    gate_for: GateFor,
    who: Authority,
    op: Literal["edit", "chmod"],
    targets: Sequence[Path],
) -> Judged[None]:
    """Judge *targets* of ``edit`` or ``chmod`` at the modify rung, the one check the two verbs share."""

    async def check(gate: WriteGate) -> Judged[None]:
        return Judged(gate, tuple(await gate.targets(session, targets, "modify")))

    return await _with_gate(session, gate_for, who, VERB_RUNGS[op], check)


async def _judge_one_refusal(
    session: AsyncSession,
    gate_for: GateFor,
    who: Authority,
    op: Literal["grant", "revoke", "set_posture"],
    refusal_of: Callable[[WriteGate], Awaitable[ResultError | None]],
) -> Judged[None]:
    """Judge a rights verb whose whole check is one refusal or none, read under the caller's gate."""

    async def check(gate: WriteGate) -> Judged[None]:
        refusal = await refusal_of(gate)
        return Judged(gate, () if refusal is None else (refusal,))

    return await _with_gate(session, gate_for, who, VERB_RUNGS[op], check)


def _restore_permit(gate: WriteGate, *, parents: bool) -> RestorePermit:
    """The per-target check :func:`restore_plan` runs for ``restore`` under *gate*, creating parents when *parents*."""

    async def permit(
        session: AsyncSession, target: Path, dest: Path, row: Mapping[Any, Any] | None, verdict: ResultError | None
    ) -> ResultError | None:
        if gate.whole:
            return None
        if address_of(str(target)).trashed and (row is None or not gate.view.shows(row)):
            return classified(ErrorKind.not_found, target)
        if row is None or not gate.view.shows(row):
            door = row is not None and row["kind"] == "directory"
            if door and await gate.view.road(session, [target], trashed=True):
                return denied(target)
            return await gate.missing(session, target)
        if row["deleted_at"] is None:
            return None
        refusal = gate.row(target, row["path"], row["owner_id"], row["everyone_level"], gate.needs.primary)
        if refusal is None and row["kind"] == "directory":
            beneath = await gate.subtrees(
                session, [Path._brand(row["path"])], gate.needs.primary, trash_root_id=row["trash_root_id"]
            )
            refusal = denied(target) if beneath else None
        if refusal is None and dest != Path._brand(row["path"]):
            dest_refusals = await gate.targets(session, [dest], "create", parents=parents)
            if dest_refusals:
                return dest_refusals[0]
        if (
            refusal is None
            and verdict is not None
            and verdict.path is not None
            and str(dest).startswith(str(verdict.path) + "/")
        ):
            # The ladder named an ancestor of dest: word it over what the caller may see, even on trash paths.
            return await gate.missing(session, dest)
        return refusal

    return permit


async def _judge_transfer(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    op: Literal["move", "copy"],
    operations: list[ResolvedPair],
    *,
    replace: bool = False,
) -> Judged[None]:
    """Judge ``move`` or ``copy`` sources, destinations, source subtrees, and destination postures."""
    needs = VERB_RUNGS[op]

    async def check(gate: WriteGate) -> Judged[None]:
        return Judged(gate, tuple(await gate_transfer(session, host, gate, op, operations, replace=replace)))

    return await _with_gate(session, gate_for, who, needs, check)


async def _judge_in_session(
    session: AsyncSession,
    call: ChangingCall,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
) -> Judged[object]:
    match call:
        case WriteCall():
            return await judge_write(
                session,
                host,
                gate_for,
                who,
                entries=call.entries,
                if_vids=call.if_vids,
                if_absent=call.if_absent,
                append=call.append,
                parents=call.parents,
            )
        case EditCall():
            return await judge_edit(
                session, host, gate_for, who, edits=call.edits, path=call.path, paths=call.paths, if_vids=call.if_vids
            )
        case ChmodCall():
            return await judge_chmod(
                session, host, gate_for, who, executable=call.executable, path=call.path, paths=call.paths
            )
        case MkdirCall():
            return await judge_mkdir(
                session, host, gate_for, who, path=call.path, parents=call.parents, exist_ok=call.exist_ok
            )
        case MkedgeCall():
            return await judge_mkedge(
                session, host, gate_for, who, edges=call.edges, provenance=call.provenance, held=call.held
            )
        case RmedgeCall():
            return await judge_rmedge(session, host, gate_for, who, edges=call.edges, held=call.held)
        case DeleteCall():
            return await judge_delete(
                session,
                host,
                gate_for,
                who,
                path=call.path,
                paths=call.paths,
                cascade=call.cascade,
                if_vids=call.if_vids,
            )
        case MoveCall():
            return await judge_move(
                session,
                host,
                gate_for,
                who,
                operations=call.operations,
                replace=call.replace,
                if_vids=call.if_vids,
                if_dest_vids=call.if_dest_vids,
            )
        case CopyCall():
            return await judge_copy(
                session,
                host,
                gate_for,
                who,
                operations=call.operations,
                replace=call.replace,
                if_vids=call.if_vids,
                if_dest_vids=call.if_dest_vids,
            )
        case RestoreCall():
            return await judge_restore(
                session,
                host,
                gate_for,
                who,
                path=call.path,
                paths=call.paths,
                to=call.to,
                parents=call.parents,
                if_vids=call.if_vids,
            )
        case DestroyCall():
            return await judge_destroy(session, host, gate_for, who, path=call.path)
        case GrantCall():
            return await judge_grant(
                session, host, gate_for, who, path=call.path, principal=call.principal, level=call.level
            )
        case RevokeCall():
            return await judge_revoke(session, host, gate_for, who, path=call.path, principal=call.principal)
        case SetPostureCall():
            return await judge_set_posture(session, host, gate_for, who, path=call.path, posture=call.posture)
        case AddMemberCall() | RemoveMemberCall() | AcceptBodyCall():  # pragma: no cover - answered above
            raise AssertionError("pre-session calls are judged before opening a session")
        case _:  # pragma: no cover - exhaustive over ChangingCall
            assert_never(call)
