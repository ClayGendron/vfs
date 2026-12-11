"""Pre-mutation rights judgements for ``DatabaseStorage`` — one function per changing verb.

Each of the 16 changing verbs in ``WRITE_GATED_OPS`` has one judgement
function here, returning every refusal the verb gives up to the point
where a rights refusal ends the call, in the verb's order. The verb calls
that function inside its transaction; :meth:`DatabaseStorage.admits`
calls the same function in an unfenced read session, writing nothing and
taking no lock.

Two verbs carry a pure prelude that reads nothing and runs before any
session opens: ``write`` (bodiless entries and append shape checks) and
``destroy`` (trash-view address check). The two membership verbs are
purely checked against ``authority`` and their ids, so ``admits`` answers
them without opening a session.
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Generic, Literal, TypeVar

from vfs.models.entry import APPEND_STATES_NO_BIT
from vfs.ops import ADDITIVE_WRITE, VERB_RUNGS, WRITE_GATED_OPS, Needs, Op, Rung
from vfs.paths import DESTROY_ADDRESS, TRASH_ROOT, Path, address_of, is_trash_path
from vfs.results import ErrorKind, Outcome, ResultError, classified
from vfs.storage.backends.database.authorized import admit_destinations
from vfs.storage.backends.database.rights import WriteGate, denied, grant_judgement, membership_refusal
from vfs.storage.backends.database.trash import DestroyPlan, RestorePlan, destroy_plan, restore_plan
from vfs.storage.backends.database.writes import bodiless_refusals
from vfs.storage.protocol import targets_of
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping, Sequence

    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.authority import Authority
    from vfs.models import Edge, Entry
    from vfs.storage import ResolvedPair
    from vfs.storage.backends.database.engine import EngineHost
    from vfs.storage.backends.database.rights_reads import GateFor
    from vfs.storage.grants import GrantLevel, Posture
    from vfs.storage.replace import EditOperation
    from vfs.vid import VidOrAbsent

P = TypeVar("P")


@dataclass(frozen=True, slots=True)
class Judged(Generic[P]):
    """A verb's pre-mutation judgement: the resolved gate, any refusals, and an optional body plan."""

    gate: WriteGate | None
    refusals: tuple[ResultError, ...] = ()
    plan: P | None = None


async def _with_gate(
    session: AsyncSession,
    gate_for: GateFor,
    who: Authority,
    needs: Needs,
    body: Callable[[WriteGate], Awaitable[Judged[P]]],
) -> Judged[P]:
    """Resolve the caller's write gate at *needs* and run *body*, or return the gate's refusal."""
    gate = await gate_for(session, who, needs)
    if isinstance(gate, ResultError):
        return Judged(None, (gate,))
    return await body(gate)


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


def destroy_prelude(*, path: Path) -> tuple[ResultError, ...]:
    """Pure pre-transaction check for ``destroy``: *path* must lie in the trash view."""
    if not is_trash_path(str(path)):
        return (classified(ErrorKind.invalid, path, detail=DESTROY_ADDRESS),)
    return ()


def _judge_add_member(who: Authority, *, group: str, member: str) -> tuple[ResultError, ...]:
    """Pure rights and id check for ``add_member``."""
    refusal = membership_refusal("add_member", group, member, who)
    return () if refusal is None else (refusal,)


def _judge_remove_member(who: Authority, *, group: str, member: str) -> tuple[ResultError, ...]:
    """Pure rights and id check for ``remove_member``."""
    refusal = membership_refusal("remove_member", group, member, who)
    return () if refusal is None else (refusal,)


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
    targets = targets_of(path, paths)

    async def check(gate: WriteGate) -> Judged[None]:
        return Judged(gate, tuple(await gate.targets(session, targets, "modify")))

    return await _with_gate(session, gate_for, who, VERB_RUNGS["edit"], check)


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
    targets = targets_of(path, paths)

    async def check(gate: WriteGate) -> Judged[None]:
        return Judged(gate, tuple(await gate.targets(session, targets, "modify")))

    return await _with_gate(session, gate_for, who, VERB_RUNGS["chmod"], check)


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
) -> Judged[None]:
    """Judge ``mkedge`` sources as modify and targets as read."""
    del host, provenance

    async def check(gate: WriteGate) -> Judged[None]:
        refusals = await gate.targets(session, [edge.source for edge in edges], "modify")
        refusals += await gate.targets(session, [edge.target for edge in edges], "read")
        return Judged(gate, tuple(refusals))

    return await _with_gate(session, gate_for, who, VERB_RUNGS["mkedge"], check)


async def judge_rmedge(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    edges: list[Edge],
) -> Judged[None]:
    """Judge ``rmedge`` sources as modify; unnamed targets become per-row warnings in the verb."""
    del host

    async def check(gate: WriteGate) -> Judged[None]:
        return Judged(gate, tuple(await gate.targets(session, [edge.source for edge in edges], "modify")))

    return await _with_gate(session, gate_for, who, VERB_RUNGS["rmedge"], check)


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


async def _judge_transfer(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    op: Literal["move", "copy"],
    operations: list[ResolvedPair],
) -> Judged[None]:
    """Judge ``move`` or ``copy`` sources, destinations, source subtrees, and destination postures."""
    needs = VERB_RUNGS[op]
    passing: Rung = needs.primary if op == "move" else needs.passing or needs.primary

    async def check(gate: WriteGate) -> Judged[None]:
        sources = [pair.src for pair in operations]
        refusals = await gate.targets(session, sources, "modify" if op == "move" else "read")
        refusals += await gate.targets(session, [pair.dest for pair in operations if pair.dest != pair.src], "create")
        refusals = refusals or await gate.subtrees(session, sources, passing)
        refusals = refusals or await admit_destinations(session, host, gate, op, operations)
        return Judged(gate, tuple(refusals))

    return await _with_gate(session, gate_for, who, needs, check)


async def judge_move(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    operations: list[ResolvedPair],
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
) -> Judged[None]:
    """Judge ``move`` pairs before the transfer ladder runs."""
    del if_vids
    return await _judge_transfer(session, host, gate_for, who, "move", operations)


async def judge_copy(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    operations: list[ResolvedPair],
) -> Judged[None]:
    """Judge ``copy`` pairs before the transfer ladder runs."""
    return await _judge_transfer(session, host, gate_for, who, "copy", operations)


async def judge_restore(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    path: Path | None = None,
    paths: Sequence[Path] | None = None,
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
) -> Judged[RestorePlan]:
    """Judge ``restore``: anonymous gate followed by :func:`restore_plan` under the caller's view."""
    targets = targets_of(path, paths)

    async def check(gate: WriteGate) -> Judged[RestorePlan]:
        if refusals := await gate.anonymous(session, targets):
            return Judged(gate, tuple(refusals))

        async def permit(
            s: AsyncSession, target: Path, row: Mapping[Any, Any] | None, verdict: ResultError | None
        ) -> ResultError | None:
            if gate.whole:
                return None
            if (trashed := address_of(str(target)).trashed) and (row is None or not gate.view.shows(row)):
                return classified(ErrorKind.not_found, target)
            if row is None or not gate.view.shows(row):
                door = row is not None and row["kind"] == "directory"
                if door and await gate.view.road(s, [target], trashed=True):
                    return denied(target)
                return await gate.missing(s, target)
            if row["deleted_at"] is None:
                return None
            refusal = gate.row(target, row["path"], row["owner_id"], row["everyone_level"], gate.needs.primary)
            if refusal is None and row["kind"] == "directory":
                beneath = await gate.subtrees(s, [Path._brand(row["path"])], gate.needs.primary)
                refusal = denied(target) if beneath else None
            if refusal is None and verdict is not None and verdict.path != target and not trashed:
                # The ladder named an ancestor: word it over what the caller may see.
                return await gate.missing(s, target)
            return refusal

        plan = await restore_plan(
            session,
            host.tables,
            host.profile,
            host.membership_budget,
            targets=targets,
            authority=who,
            permit=permit,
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
    trash_days: int,
    *,
    path: Path,
) -> Judged[DestroyPlan]:
    """Judge ``destroy``: anonymous gate at trash paths followed by :func:`destroy_plan`."""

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
            trash_days=trash_days,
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
    """Judge ``grant`` through :func:`grant_judgement`."""

    async def check(gate: WriteGate) -> Judged[None]:
        refusal = await grant_judgement(
            session,
            host.tables,
            host.profile,
            host.membership_budget,
            "grant",
            gate,
            path=path,
            principal=principal,
            level=level,
        )
        return Judged(gate, () if refusal is None else (refusal,))

    return await _with_gate(session, gate_for, who, VERB_RUNGS["grant"], check)


async def judge_revoke(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    path: Path,
    principal: str,
) -> Judged[None]:
    """Judge ``revoke`` through :func:`grant_judgement`."""

    async def check(gate: WriteGate) -> Judged[None]:
        refusal = await grant_judgement(
            session,
            host.tables,
            host.profile,
            host.membership_budget,
            "revoke",
            gate,
            path=path,
            principal=principal,
        )
        return Judged(gate, () if refusal is None else (refusal,))

    return await _with_gate(session, gate_for, who, VERB_RUNGS["revoke"], check)


async def judge_set_posture(
    session: AsyncSession,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    *,
    path: Path,
    posture: Posture,
) -> Judged[None]:
    """Judge ``set_posture`` through :func:`grant_judgement`."""
    del posture

    async def check(gate: WriteGate) -> Judged[None]:
        refusal = await grant_judgement(
            session, host.tables, host.profile, host.membership_budget, "set_posture", gate, path=path
        )
        return Judged(gate, () if refusal is None else (refusal,))

    return await _with_gate(session, gate_for, who, VERB_RUNGS["set_posture"], check)


# ---------------------------------------------------------------------------
# Pre-flight admits dispatch
# ---------------------------------------------------------------------------

_SESSION_JUDGES: dict[Op, Callable[..., Awaitable[Judged[Any]]]] = {
    "write": judge_write,
    "edit": judge_edit,
    "chmod": judge_chmod,
    "mkdir": judge_mkdir,
    "mkedge": judge_mkedge,
    "rmedge": judge_rmedge,
    "delete": judge_delete,
    "move": judge_move,
    "copy": judge_copy,
    "restore": judge_restore,
    "grant": judge_grant,
    "revoke": judge_revoke,
    "set_posture": judge_set_posture,
}

_PURE_JUDGES: dict[Op, Callable[..., tuple[ResultError, ...]]] = {
    "add_member": _judge_add_member,
    "remove_member": _judge_remove_member,
}

_ARG_SIGNATURES: dict[Op, inspect.Signature] = {
    op: inspect.Signature(
        [p for p in inspect.signature(fn).parameters.values() if p.kind is inspect.Parameter.KEYWORD_ONLY]
    )
    for op, fn in _SESSION_JUDGES.items()
}


async def admit_op(
    op: Op,
    host: EngineHost,
    gate_for: GateFor,
    who: Authority,
    trash_days: int,
    execute_read: Callable[[str, Callable[[AsyncSession], Awaitable[Outcome]], type[Outcome]], Awaitable[Outcome]],
    arguments: Mapping[str, Any],
) -> Outcome:
    """Answer :meth:`DatabaseStorage.admits` for *op* without writing or taking locks."""
    if op not in WRITE_GATED_OPS:
        detail = f"admits judges a changing verb; {op} is not one"
        return Outcome(ops=(op,), errors=[classified(ErrorKind.invalid, detail=detail)])
    if (pure := _PURE_JUDGES.get(op)) is not None:
        return Outcome(ops=(op,), errors=list(pure(who, **arguments)))
    if op == "write":
        refusals, _ = write_prelude(**arguments)
        if refusals:
            return Outcome(ops=(op,), errors=list(refusals))
    if op == "destroy":
        if refusals := destroy_prelude(**arguments):
            return Outcome(ops=(op,), errors=list(refusals))

        async def run_destroy(session: AsyncSession) -> Outcome:
            judged = await judge_destroy(session, host, gate_for, who, trash_days, **arguments)
            return Outcome(ops=(op,), errors=list(judged.refusals))

        return await execute_read(op, run_destroy, Outcome)

    _ARG_SIGNATURES[op].bind(**arguments)
    judge = _SESSION_JUDGES[op]

    async def run(session: AsyncSession) -> Outcome:
        judged = await judge(session, host, gate_for, who, **arguments)
        return Outcome(ops=(op,), errors=list(judged.refusals))

    return await execute_read(op, run, Outcome)
