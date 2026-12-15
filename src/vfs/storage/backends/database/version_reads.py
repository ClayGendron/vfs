"""Verified version-body reads for ``DatabaseStorage`` — ``read(version=N)`` and ``read_versions``.

Serves floor-seek reads (newest stored body at or below ``N``, carrying that stored row's
own ``version`` and ``vid``) through one verification pipeline backed by
:class:`~vfs.storage.backends.database.integrity.BodyCheck`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, NamedTuple, cast

from sqlalchemy import and_, column, literal, select, true, union_all, values

from vfs.batching import byte_chunked
from vfs.models import CONTENT_KINDS, EntryRow
from vfs.models.rows import vid_at
from vfs.models.version import BodyField, body_field
from vfs.models.versioning import SNAPSHOT_INTERVAL
from vfs.results import ErrorKind, ResultError, Rows, classified, wrong_kind
from vfs.storage.backends.database.dialects import BLOB_PAGE_BYTES, arm_budget, chunked, raw_content
from vfs.storage.backends.database.integrity import BodyCheck, Finding
from vfs.storage.backends.database.membership import membership, pair_select_statements
from vfs.storage.backends.database.reads import ALWAYS_ON_FIELDS, admit_live_files
from vfs.storage.backends.database.rights import RIGHTS_FIELDS
from vfs.storage.backends.database.slices import SQL_INT_MAX

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sqlalchemy import Table
    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.rights import Visibility
    from vfs.storage.session_changes import VersionReadTarget
    from vfs.vid import Vid, VidMint

_HISTORICAL_META_FIELDS: Final[frozenset[str]] = frozenset(
    {"path", "kind", "version", "vid", "content_hash", "size_bytes", "source", "created_at"}
)
# What admission reads of an entry named by its id; a view adds the rights fields.
_NAMED_FIELDS: Final[frozenset[str]] = frozenset(
    {"entry_id", "path", "kind", "version", "content_hash", "body_version"}
)


class _Admitted(NamedTuple):
    index: int
    target: VersionReadTarget
    entry_id: str
    entry_body_version: int | None
    entry_hash: str | None


class _ToFetch(NamedTuple):
    index: int
    target: VersionReadTarget
    entry_id: str
    floor_version: int
    vid: Vid
    vrow: RowMapping
    expected_hash: str | None
    salvage: bool
    live_disagree: str | None
    is_live: bool


async def read_version_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    targets: Sequence[VersionReadTarget],
    view: Visibility | None,
    *,
    mint: VidMint,
    check: BodyCheck,
) -> Rows[EntryRow]:
    """Read and hash-verify the floor-resolved historical or live versions for *targets*."""
    if not targets:
        return Rows[EntryRow](ops=("read",))

    errors: list[ResultError] = []
    admitted = await _admit_targets(session, tables, profile, membership_budget, targets, view, errors)
    if not admitted:
        return Rows[EntryRow](ops=("read",), errors=errors)

    meta_by_index = await _fetch_version_meta(session, tables, profile, parameter_budget, membership_budget, admitted)
    to_fetch, all_findings = _plan_fetches(admitted, meta_by_index, mint, errors)

    by_index: dict[int, EntryRow] = {}
    for page in byte_chunked(to_fetch, lambda item: int(item.vrow["size_bytes"]), BLOB_PAGE_BYTES):
        bodies, broken_chains = await _fetch_page_bodies(
            session, tables, profile, parameter_budget, membership_budget, page
        )
        await _verify_page(page, bodies, broken_chains, mint, check, by_index, all_findings, errors)

    if all_findings:
        errors.extend(await check.confirm(all_findings))

    return _ordered_answer(targets, by_index, errors)


def batch_floor_meta_statement(tables: VFSTables, profile: DialectProfile, pairs: Sequence[tuple[str, int]]) -> Any:
    """Build the bounded batch statement seeking the newest version ``<= target_v`` per ``(entry_id, target_v)``."""
    v = tables.versions
    cols = _version_meta_columns(tables)
    req = values(column("eid", v.c.entry_id.type), column("target_v", v.c.version_number.type), name="req").data(
        list(pairs)
    )
    if profile.target_seek == "lateral":
        req_cte = req.cte("req")
        lateral = (
            select(*cols)
            .where(v.c.entry_id == req_cte.c.eid, v.c.version_number <= req_cte.c.target_v)
            .order_by(v.c.version_number.desc())
            .limit(1)
            .lateral("v")
        )
        return select(req_cte.c.target_v.label("_target_v"), lateral).select_from(req_cte.join(lateral, true()))

    req_cte = req.cte("req").prefix_with("MATERIALIZED", dialect="sqlite")
    v_seek = v.alias("v_seek")
    floor_v = (
        select(v_seek.c.version_number)
        .where(v_seek.c.entry_id == req_cte.c.eid, v_seek.c.version_number <= req_cte.c.target_v)
        .order_by(v_seek.c.version_number.desc())
        .limit(1)
        .scalar_subquery()
    )
    return select(req_cte.c.target_v.label("_target_v"), *cols).select_from(
        req_cte.join(v, and_(v.c.entry_id == req_cte.c.eid, v.c.version_number == floor_v))
    )


def batch_tail_chains_statements(
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    pairs: Sequence[tuple[str, int]],
) -> list[Any]:
    """Build bounded statements fetching up to ``SNAPSHOT_INTERVAL`` archived rows per ``(entry_id, version)``."""
    v = tables.versions
    hist_content = raw_content(v.c.content, profile)
    cols = (
        v.c.entry_id,
        v.c.version_number,
        v.c.payload_kind,
        v.c.source,
        hist_content,
        v.c.data,
    )
    if len(pairs) == 1:
        eid, target_v = pairs[0]
        return [
            select(literal(target_v).label("_target_v"), *cols)
            .where(v.c.entry_id == eid, v.c.payload_kind != "live", v.c.version_number <= target_v)
            .order_by(v.c.version_number.desc())
            .limit(SNAPSHOT_INTERVAL)
        ]

    if profile.target_seek == "lateral":
        slice_size = _pair_slice_size(parameter_budget, membership_budget)
        stmts: list[Any] = []
        for chunk in chunked(pairs, slice_size):
            req = values(
                column("eid", v.c.entry_id.type), column("target_v", v.c.version_number.type), name="req"
            ).data(list(chunk))
            req_cte = req.cte("req")
            lateral = (
                select(*cols)
                .where(
                    v.c.entry_id == req_cte.c.eid,
                    v.c.payload_kind != "live",
                    v.c.version_number <= req_cte.c.target_v,
                )
                .order_by(v.c.version_number.desc())
                .limit(SNAPSHOT_INTERVAL)
                .lateral("v")
            )
            stmts.append(
                select(req_cte.c.target_v.label("_target_v"), lateral).select_from(req_cte.join(lateral, true()))
            )
        return stmts

    stmts = []
    for chunk in chunked(pairs, arm_budget(profile, parameter_budget, _TAIL_ARM_BINDS)):
        if len(chunk) == 1:
            eid, target_v = chunk[0]
            stmts.append(
                select(literal(target_v).label("_target_v"), *cols)
                .where(v.c.entry_id == eid, v.c.payload_kind != "live", v.c.version_number <= target_v)
                .order_by(v.c.version_number.desc())
                .limit(SNAPSHOT_INTERVAL)
            )
        else:
            arms = [
                select(literal(target_v).label("_target_v"), *cols)
                .where(v.c.entry_id == eid, v.c.payload_kind != "live", v.c.version_number <= target_v)
                .order_by(v.c.version_number.desc())
                .limit(SNAPSHOT_INTERVAL)
                .subquery()
                .select()
                for eid, target_v in chunk
            ]
            stmts.append(union_all(*arms))
    return stmts


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


# Binds per UNION ALL arm in batch_tail_chains_statements:
# _target_v literal, entry_id, payload_kind != "live", version_number <= target_v, and LIMIT.
_TAIL_ARM_BINDS: Final = 5


def _plan_fetches(
    admitted: Sequence[_Admitted],
    meta_by_index: Mapping[int, RowMapping],
    mint: VidMint,
    errors: list[ResultError],
) -> tuple[list[_ToFetch], list[Finding]]:
    """Classify floor-seek metadata rows into body fetches, misses, and pre-fetch integrity findings."""
    findings: list[Finding] = []
    to_fetch: list[_ToFetch] = []
    for item in admitted:
        vrow = meta_by_index.get(item.index)
        if vrow is None:
            errors.append(classified(ErrorKind.not_found, item.target.path, detail=f"no version {item.target.version}"))
            continue
        vnum = int(vrow["version_number"])
        vid = vid_at(mint, item.entry_id, vnum)
        field = body_field(vrow["source"])
        salvage = not item.target.verify
        kind: str = vrow["payload_kind"]
        if kind == "diff":
            findings.append(
                Finding(
                    target=str(item.target.path),
                    vid=vid,
                    version=vnum,
                    expected=vrow["content_hash"],
                    reason="chain",
                    actual=None,
                    body_field=field,
                )
            )
            continue
        is_live = kind == "live" and item.entry_body_version is not None and vnum == item.entry_body_version
        if kind == "live" and not is_live:
            findings.append(
                Finding(
                    target=str(item.target.path),
                    vid=vid,
                    version=vnum,
                    expected=vrow["content_hash"],
                    reason="missing",
                    actual=None,
                    body_field=field,
                )
            )
            continue
        expected_hash: str | None = vrow["content_hash"]
        live_disagree: str | None = None
        if is_live and item.entry_hash != vrow["content_hash"]:
            if not salvage:
                if item.entry_hash is None:
                    findings.append(
                        Finding(
                            target=str(item.target.path),
                            vid=vid,
                            version=vnum,
                            expected=None,
                            reason="unhashed",
                            actual=None,
                            body_field=field,
                        )
                    )
                else:
                    findings.append(
                        Finding(
                            target=str(item.target.path),
                            vid=vid,
                            version=vnum,
                            expected=vrow["content_hash"],
                            reason="mismatch",
                            actual=item.entry_hash,
                            body_field=field,
                        )
                    )
                continue
            if item.entry_hash is None:
                expected_hash = None
            else:
                live_disagree = item.entry_hash
        to_fetch.append(
            _ToFetch(
                item.index,
                item.target,
                item.entry_id,
                vnum,
                vid,
                vrow,
                expected_hash,
                salvage,
                live_disagree,
                is_live,
            )
        )
    return to_fetch, findings


async def _verify_page(
    page: Sequence[_ToFetch],
    bodies: Mapping[tuple[str, int, bool], str | bytes | None],
    broken_chains: set[tuple[str, int]],
    mint: VidMint,
    check: BodyCheck,
    by_index: dict[int, EntryRow],
    all_findings: list[Finding],
    errors: list[ResultError],
) -> None:
    """Hash-verify one fetched body page through *check* and materialize surviving rows into *by_index*."""
    page_items: list[tuple[int, str, RowMapping]] = []
    page_salvaged: set[int] = set()
    synthetics: dict[int, tuple[_ToFetch, BodyField, RowMapping]] = {}
    for item in page:
        field = body_field(item.vrow["source"])
        vnum = item.floor_version
        if not item.is_live and (item.entry_id, vnum) in broken_chains:
            all_findings.append(
                Finding(
                    target=str(item.target.path),
                    vid=item.vid,
                    version=vnum,
                    expected=item.vrow["content_hash"],
                    reason="chain",
                    actual=None,
                    body_field=field,
                )
            )
            continue
        body = bodies.get((item.entry_id, vnum, item.is_live))
        synthetic = cast(
            "RowMapping",
            {
                "entry_id": item.entry_id,
                "version": vnum,
                "source": item.vrow["source"],
                "content_hash": item.expected_hash,
                field: body,
            },
        )
        page_items.append((item.index, str(item.target.path), synthetic))
        if item.salvage:
            page_salvaged.add(item.index)
        synthetics[item.index] = (item, field, synthetic)
    if not page_items:
        return
    checked = await check.check_items(page_items, mint, salvaged=frozenset(page_salvaged))
    all_findings.extend(checked.findings)
    errors.extend(checked.errors)
    page_finding_keys = {(f.target, f.vid, f.version) for f in checked.findings}
    for item_id, (item, field, synthetic) in synthetics.items():
        if item_id in checked.refused:
            continue
        if (
            item.live_disagree is not None
            and (str(item.target.path), item.vid, item.floor_version) not in page_finding_keys
        ):
            all_findings.append(
                Finding(
                    target=str(item.target.path),
                    vid=item.vid,
                    version=item.floor_version,
                    expected=item.vrow["content_hash"],
                    reason="mismatch",
                    actual=item.live_disagree,
                    body_field=field,
                    salvaged=True,
                )
            )
        served_body = checked.served.get(item_id, synthetic)[field]
        by_index[item.index] = _build_row(item.target, item.floor_version, item.vid, item.vrow, body=served_body)


async def _admit_targets(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    targets: Sequence[VersionReadTarget],
    view: Visibility | None,
    errors: list[ResultError],
) -> list[_Admitted]:
    """Validate version bounds, screen each target against rights, and collect admitted entries.

    A target with no entry id is the live file at its path. A target
    that names its entry is that entry's row, live or deleted.
    """
    lawful = [target for target in targets if not _bad_version(target.version)]
    admitted_rows, refusals = await admit_live_files(
        session,
        tables,
        profile,
        membership_budget,
        [target.path for target in lawful if target.entry_id is None],
        ALWAYS_ON_FIELDS | {"content_hash", "body_version"},
        view,
    )
    named = sorted({target.entry_id for target in lawful if target.entry_id is not None})
    by_id = await _rows_by_id(session, tables, profile, membership_budget, named, view)

    admitted: list[_Admitted] = []
    for idx, target in enumerate(targets):
        if _bad_version(target.version):
            errors.append(
                classified(
                    ErrorKind.invalid,
                    target.path,
                    detail=f"read version must be an integer >= 1 and <= {SQL_INT_MAX}",
                )
            )
            continue
        if target.entry_id is not None:
            mapping = by_id.get(target.entry_id)
            refusal = _named_refusal(target, mapping, view)
        else:
            refusal, mapping = refusals.get(target.path), admitted_rows.get(target.path)
        if refusal is not None:
            errors.append(refusal)
            continue
        assert mapping is not None
        if target.version > mapping["version"]:
            errors.append(classified(ErrorKind.not_found, target.path, detail=f"no version {target.version}"))
            continue
        admitted.append(
            _Admitted(
                idx,
                target,
                mapping["entry_id"],
                mapping["body_version"],
                mapping["content_hash"],
            )
        )
    return admitted


async def _rows_by_id(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    entry_ids: Sequence[str],
    view: Visibility | None,
) -> dict[str, RowMapping]:
    """The row of each of *entry_ids*, live or deleted, one statement a membership chunk on the entry-id index."""
    entry = tables.entry
    fields = sorted(_NAMED_FIELDS | (RIGHTS_FIELDS if view is not None else frozenset()))
    rows: dict[str, RowMapping] = {}
    for chunk in chunked(entry_ids, membership_budget):
        by_id = select(*(entry.c[field] for field in fields)).where(membership(entry.c.entry_id, chunk, profile))
        rows.update({row["entry_id"]: row for row in (await session.execute(by_id)).mappings()})
    return rows


def _named_refusal(
    target: VersionReadTarget, mapping: RowMapping | None, view: Visibility | None
) -> ResultError | None:
    """Why a target that names its entry is not read: absent or unlisted, not a file, or not the caller's to read."""
    if mapping is None or (view is not None and not view.shows(mapping)):
        return classified(ErrorKind.not_found, target.path)
    if mapping["kind"] not in CONTENT_KINDS:
        return wrong_kind(mapping["kind"], target.path)
    if view is not None and not view.reads(mapping):
        return classified(ErrorKind.permission_denied, target.path)
    return None


def _version_meta_columns(tables: VFSTables) -> tuple[Any, ...]:
    v = tables.versions
    return (
        v.c.entry_id,
        v.c.version_number,
        v.c.payload_kind,
        v.c.content_hash,
        v.c.size_bytes,
        v.c.source,
        v.c.created_at,
    )


def _version_pair_statements(
    v: Table,
    cols: Sequence[Any],
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    pairs: Sequence[tuple[str, int]],
) -> list[Any]:
    return pair_select_statements(
        v.c.entry_id, v.c.version_number, cols, profile, parameter_budget, membership_budget, pairs
    )


async def _fetch_version_meta(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    admitted: Sequence[_Admitted],
) -> dict[int, RowMapping]:
    """Fetch body-free floor-seek version metadata for *admitted* via bounded set-based queries."""
    v = tables.versions
    cols = _version_meta_columns(tables)
    pairs = list(dict.fromkeys((item.entry_id, item.target.version) for item in admitted))
    floor_by_pair: dict[tuple[str, int], RowMapping] = {}

    if len(pairs) == 1:
        eid, target_v = pairs[0]
        stmt = (
            select(*cols)
            .where(v.c.entry_id == eid, v.c.version_number <= target_v)
            .order_by(v.c.version_number.desc())
            .limit(1)
        )
        row = (await session.execute(stmt)).mappings().one_or_none()
        if row is not None:
            floor_by_pair[(eid, target_v)] = row
    else:
        slice_size = _pair_slice_size(parameter_budget, membership_budget)
        for chunk in chunked(pairs, slice_size):
            stmt = batch_floor_meta_statement(tables, profile, chunk)
            for row in (await session.execute(stmt)).mappings():
                floor_by_pair[(row["entry_id"], int(row["_target_v"]))] = row

    found: dict[int, RowMapping] = {}
    for item in admitted:
        if (row := floor_by_pair.get((item.entry_id, item.target.version))) is not None:
            found[item.index] = row
    return found


def _pair_slice_size(parameter_budget: int, membership_budget: int) -> int:
    """Maximum ``(entry_id, version)`` pairs per VALUES CTE within the statement bind and membership budgets."""
    return max(1, min(membership_budget, (parameter_budget - 2) // 2))


async def _fetch_page_bodies(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    page: Sequence[_ToFetch],
) -> tuple[dict[tuple[str, int, bool], str | bytes | None], set[tuple[str, int]]]:
    """Fetch live or historical payloads (reconstructing tail chains forward) for one page."""
    bodies: dict[tuple[str, int, bool], str | bytes | None] = {}
    broken_chains: set[tuple[str, int]] = set()
    live_items = [item for item in page if item.is_live]
    hist_items = [item for item in page if not item.is_live]

    if live_items:
        entry, content, blobs = tables.entry, tables.content, tables.blobs
        live_content = raw_content(content.c.content, profile)
        live_by_eid: dict[str, tuple[str | bytes | None, bytes | None]] = {}
        ids = list(dict.fromkeys(item.entry_id for item in live_items))
        for chunk in chunked(ids, membership_budget):
            stmt = (
                select(entry.c.entry_id, live_content, blobs.c.data)
                .select_from(tables.bodies_joined(content=True, data=True))
                .where(membership(entry.c.entry_id, chunk, profile))
            )
            for row in await session.execute(stmt):
                live_by_eid[row.entry_id] = (row.content, row.data)
        for item in live_items:
            text, data = live_by_eid.get(item.entry_id, (None, None))
            key = (item.entry_id, item.floor_version, True)
            bodies[key] = text if item.vrow["source"] == "text" else data

    if hist_items:
        v = tables.versions
        hist_content = raw_content(v.c.content, profile)
        snapshot_items = [item for item in hist_items if item.vrow["payload_kind"] == "snapshot"]
        tail_items = [item for item in hist_items if item.vrow["payload_kind"] != "snapshot"]

        if snapshot_items:
            pairs = list(dict.fromkeys((item.entry_id, item.floor_version) for item in snapshot_items))
            raw_hist: dict[tuple[str, int], tuple[str | bytes | None, bytes | None]] = {}
            cols = (v.c.entry_id, v.c.version_number, hist_content, v.c.data)
            for stmt in _version_pair_statements(v, cols, profile, parameter_budget, membership_budget, pairs):
                for row in await session.execute(stmt):
                    raw_hist[(row.entry_id, row.version_number)] = (row.content, row.data)
            for item in snapshot_items:
                num = item.floor_version
                text, data = raw_hist.get((item.entry_id, num), (None, None))
                bodies[(item.entry_id, num, False)] = text if item.vrow["source"] == "text" else data

        if tail_items:
            tail_pairs = list(dict.fromkeys((item.entry_id, item.floor_version) for item in tail_items))
            chains_by_pair = await _fetch_tail_chains(
                session, tables, profile, parameter_budget, membership_budget, tail_pairs
            )
            for item in tail_items:
                num = item.floor_version
                pair = (item.entry_id, num)
                if pair in broken_chains or (item.entry_id, num, False) in bodies:
                    continue
                chain = sorted(chains_by_pair.get(pair, ()), key=lambda r: int(r["version_number"]), reverse=True)
                reconstructed = _reconstruct_tail_chain(
                    chain, target_vnum=num, target_source=str(item.vrow["source"]), content_bytes=profile.content_bytes
                )
                if reconstructed is None:
                    broken_chains.add(pair)
                else:
                    bodies[(item.entry_id, num, False)] = reconstructed

    return bodies, broken_chains


async def _fetch_tail_chains(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    pairs: Sequence[tuple[str, int]],
) -> dict[tuple[str, int], list[RowMapping]]:
    """Fetch up to ``SNAPSHOT_INTERVAL`` archived rows descending from each ``(entry_id, version_number)``."""
    chains: dict[tuple[str, int], list[RowMapping]] = {}
    for stmt in batch_tail_chains_statements(tables, profile, parameter_budget, membership_budget, pairs):
        for row in (await session.execute(stmt)).mappings():
            chains.setdefault((row["entry_id"], int(row["_target_v"])), []).append(row)
    return chains


def _reconstruct_tail_chain(
    chain: Sequence[Mapping[Any, Any]],
    *,
    target_vnum: int,
    target_source: str,
    content_bytes: bool,
) -> str | bytes | None:
    """Validate *chain* (descending from *target_vnum*) to its snapshot anchor and concatenate forward."""
    if not chain or int(chain[0]["version_number"]) != target_vnum:
        return None
    field = body_field(target_source)
    slices: list[Any] = []
    found_anchor = False
    for row in chain[:SNAPSHOT_INTERVAL]:
        if row["source"] != target_source:
            return None
        kind = row["payload_kind"]
        if kind not in ("snapshot", "tail"):
            return None
        payload = row[field]
        if payload is None:
            return None
        slices.append(payload)
        if kind == "snapshot":
            found_anchor = True
            break
    if not found_anchor:
        return None
    slices.reverse()
    if target_source == "bytes" or content_bytes:
        return b"".join(slices)
    return "".join(slices)


def _build_row(
    target: VersionReadTarget,
    floor_version: int,
    vid: Vid,
    vrow: RowMapping,
    *,
    body: str | bytes | None,
) -> EntryRow:
    source: str = vrow["source"]
    field = body_field(source)
    available = _HISTORICAL_META_FIELDS | {field}
    populated = available if target.columns is None else (ALWAYS_ON_FIELDS | (target.columns & available))
    fields: dict[str, Any] = {
        "path": target.path,
        "kind": "file",
        "version": floor_version,
        "vid": vid,
        "populated": populated,
    }
    if "content_hash" in populated:
        fields["content_hash"] = vrow["content_hash"]
    if "size_bytes" in populated:
        fields["size_bytes"] = vrow["size_bytes"]
    if "source" in populated:
        fields["source"] = source
    if "created_at" in populated:
        fields["created_at"] = vrow["created_at"]
    if field in populated:
        fields[field] = body
    return EntryRow.model_validate(fields)


def _ordered_answer(
    targets: Sequence[VersionReadTarget],
    by_index: dict[int, EntryRow],
    errors: list[ResultError],
) -> Rows[EntryRow]:
    rows = tuple(by_index[i] for i in range(len(targets)) if i in by_index)
    return Rows[EntryRow](ops=("read",), rows=rows, errors=errors)


def _bad_version(value: object) -> bool:
    return isinstance(value, bool) or not isinstance(value, int) or value < 1 or value > SQL_INT_MAX
