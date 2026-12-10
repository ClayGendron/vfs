"""Verified version-body reads for ``DatabaseStorage`` — ``read(version=N)`` and ``read_versions``.

Serves both public exact-label reads (:class:`~vfs.storage.PublicVersionTarget`) and
private floor-seek reads (:class:`~vfs.storage.VersionTarget`) through one verification
pipeline backed by :class:`~vfs.storage.backends.database.integrity.BodyCheck`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, NamedTuple, cast

from sqlalchemy import LargeBinary, and_, column, literal, or_, select, true, tuple_, union_all, values
from sqlalchemy import cast as sql_cast

from vfs.batching import byte_chunked
from vfs.models import CONTENT_KINDS, EntryRow
from vfs.models.rows import vid_at
from vfs.models.versioning import SNAPSHOT_INTERVAL
from vfs.paths import Path, address_of
from vfs.results import ErrorKind, ResultError, Rows, classified, wrong_kind
from vfs.storage.backends.database.dialects import BLOB_PAGE_BYTES, arm_budget, chunked
from vfs.storage.backends.database.integrity import BodyCheck, Finding
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.reads import ALWAYS_ON_FIELDS, mappings_by_path, screen
from vfs.storage.protocol import PublicVersionTarget, VersionTarget

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sqlalchemy import Table
    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.rights import Visibility
    from vfs.vid import Vid, VidMint

_INT_CEILING: Final = 2**31 - 1

_HISTORICAL_META_FIELDS: Final[frozenset[str]] = frozenset(
    {"path", "kind", "version", "vid", "content_hash", "size_bytes", "source", "created_at"}
)


class _Admitted(NamedTuple):
    index: int
    target: VersionTarget | PublicVersionTarget
    entry_id: str
    entry_version: int
    entry_hash: str | None


class _ToFetch(NamedTuple):
    index: int
    target: VersionTarget | PublicVersionTarget
    entry_id: str
    vid: Vid
    vrow: RowMapping
    expected_hash: str | None
    salvage: bool
    live_disagree: str | None


async def read_version_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    targets: Sequence[VersionTarget | PublicVersionTarget],
    view: Visibility | None,
    *,
    mint: VidMint,
    check: BodyCheck,
) -> Rows[EntryRow]:
    """Read and hash-verify the requested historical or live versions for *targets*."""
    if not targets:
        return Rows[EntryRow](ops=("read",))

    errors: list[ResultError] = []
    admitted = await _admit_targets(session, tables, profile, membership_budget, targets, view, mint, errors)
    if not admitted:
        return Rows[EntryRow](ops=("read",), errors=errors)

    meta_by_index = await _fetch_version_meta(session, tables, profile, parameter_budget, membership_budget, admitted)

    by_index: dict[int, EntryRow] = {}
    all_findings: list[Finding] = []
    salvaged_findings: set[int] = set()
    to_fetch: list[_ToFetch] = []
    for item in admitted:
        vrow = meta_by_index.get(item.index)
        if vrow is None:
            errors.append(classified(ErrorKind.not_found, item.target.path, detail=f"no version {item.target.version}"))
            continue
        vid = vid_at(mint, item.entry_id, item.target.version)
        body_field = "content" if vrow["source"] == "text" else "data"
        salvage = isinstance(item.target, PublicVersionTarget) and not item.target.verify
        if not vrow["is_snapshot"] and (vrow["body_is_live"] or vrow["has_diff"]):
            if isinstance(item.target, PublicVersionTarget):
                all_findings.append(
                    Finding(
                        str(item.target.path), vid, item.target.version, vrow["content_hash"], "chain", None, body_field
                    )
                )
            else:
                errors.append(
                    classified(ErrorKind.not_found, item.target.path, detail="this version is not stored whole")
                )
            continue
        expected_hash: str | None = vrow["content_hash"]
        live_disagree: str | None = None
        if vrow["body_is_live"] and item.entry_hash != vrow["content_hash"]:
            if not salvage:
                if item.entry_hash is None:
                    all_findings.append(
                        Finding(str(item.target.path), vid, item.target.version, None, "unhashed", None, body_field)
                    )
                else:
                    all_findings.append(
                        Finding(
                            str(item.target.path),
                            vid,
                            item.target.version,
                            vrow["content_hash"],
                            "mismatch",
                            item.entry_hash,
                            body_field,
                        )
                    )
                continue
            if item.entry_hash is None:
                expected_hash = None
            else:
                live_disagree = item.entry_hash
        if (
            isinstance(item.target, VersionTarget)
            and item.target.holding is not None
            and item.target.holding == vrow["content_hash"]
        ):
            by_index[item.index] = _build_row(item.target, vid, vrow, body=None, include_body=False)
            continue
        to_fetch.append(
            _ToFetch(item.index, item.target, item.entry_id, vid, vrow, expected_hash, salvage, live_disagree)
        )

    for page in byte_chunked(to_fetch, lambda item: int(item.vrow["size_bytes"]), BLOB_PAGE_BYTES):
        bodies, broken_chains = await _fetch_page_bodies(
            session, tables, profile, parameter_budget, membership_budget, page
        )
        page_items: list[tuple[int, str, RowMapping]] = []
        page_salvaged: set[int] = set()
        synthetics: dict[int, tuple[_ToFetch, str, RowMapping]] = {}
        for item in page:
            body_field = "content" if item.vrow["source"] == "text" else "data"
            vnum = int(item.vrow["version_number"])
            if not item.vrow["body_is_live"] and (item.entry_id, vnum) in broken_chains:
                if isinstance(item.target, PublicVersionTarget):
                    all_findings.append(
                        Finding(
                            str(item.target.path),
                            item.vid,
                            item.target.version,
                            item.vrow["content_hash"],
                            "chain",
                            None,
                            body_field,
                        )
                    )
                else:
                    errors.append(
                        classified(ErrorKind.not_found, item.target.path, detail="this version chain is broken")
                    )
                continue
            body = bodies.get((item.entry_id, vnum, bool(item.vrow["body_is_live"])))
            synthetic = cast(
                "RowMapping",
                {
                    "entry_id": item.entry_id,
                    "version": item.target.version,
                    "source": item.vrow["source"],
                    "content_hash": item.expected_hash,
                    body_field: body,
                },
            )
            page_items.append((item.index, str(item.target.path), synthetic))
            if item.salvage:
                page_salvaged.add(item.index)
            synthetics[item.index] = (item, body_field, synthetic)
        if not page_items:
            continue
        checked = await check.check_items(page_items, mint, salvaged=frozenset(page_salvaged))
        base_offset = len(all_findings)
        all_findings.extend(checked.findings)
        salvaged_findings |= {base_offset + idx for idx in checked.salvaged_findings}
        errors.extend(checked.errors)
        page_finding_keys = {(f.target, f.vid, f.version) for f in checked.findings}
        for item_id, (item, body_field, synthetic) in synthetics.items():
            if item_id in checked.refused:
                continue
            if (
                item.live_disagree is not None
                and (str(item.target.path), item.vid, item.target.version) not in page_finding_keys
            ):
                salvaged_findings.add(len(all_findings))
                all_findings.append(
                    Finding(
                        str(item.target.path),
                        item.vid,
                        item.target.version,
                        item.vrow["content_hash"],
                        "mismatch",
                        item.live_disagree,
                        body_field,
                    )
                )
            served_body = checked.served.get(item_id, synthetic)[body_field]
            by_index[item.index] = _build_row(item.target, item.vid, item.vrow, body=served_body, include_body=True)

    if all_findings:
        errors.extend(await check.confirm(all_findings, salvaged=frozenset(salvaged_findings)))

    return _ordered_answer(targets, by_index, errors)


# ---------------------------------------------------------------------------
# Entry admission
# ---------------------------------------------------------------------------


async def _admit_targets(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    targets: Sequence[VersionTarget | PublicVersionTarget],
    view: Visibility | None,
    mint: VidMint,
    errors: list[ResultError],
) -> list[_Admitted]:
    public_live: list[Path] = []
    private_paths: list[Path] = []
    for target in targets:
        if _bad_version(target.version):
            continue
        if isinstance(target, PublicVersionTarget):
            if not address_of(str(target.path)).trashed:
                public_live.append(target.path)
        else:
            private_paths.append(target.path)

    shown: dict[str, RowMapping] = {}
    road: set[str] = set()
    misses: dict[Path, ResultError] = {}
    if public_live:
        unique_pub = list(dict.fromkeys(public_live))
        found = await mappings_by_path(
            session,
            tables,
            profile,
            membership_budget,
            unique_pub,
            ALWAYS_ON_FIELDS | {"content_hash", "source"},
            with_entry_id=True,
            judged=view is not None,
        )
        shown, road, misses = await screen(session, tables, profile, membership_budget, unique_pub, found, view)

    priv_rows_by_path: dict[str, list[RowMapping]] = {}
    if private_paths:
        priv_rows_by_path = await _fetch_all_side_entries(
            session, tables, profile, membership_budget, list(dict.fromkeys(private_paths))
        )

    admitted: list[_Admitted] = []
    for idx, target in enumerate(targets):
        if _bad_version(target.version):
            errors.append(
                classified(
                    ErrorKind.invalid,
                    target.path,
                    detail=f"read version must be an integer >= 1 and <= {_INT_CEILING}",
                )
            )
            continue
        if isinstance(target, PublicVersionTarget):
            key = str(target.path)
            if address_of(key).trashed:
                errors.append(classified(ErrorKind.not_found, target.path))
                continue
            if target.path in misses:
                errors.append(misses[target.path])
                continue
            if key in road:
                errors.append(wrong_kind("directory", target.path))
                continue
            mapping = shown[key]
            if mapping["kind"] not in CONTENT_KINDS:
                errors.append(wrong_kind(mapping["kind"], target.path))
                continue
            if view is not None and not view.reads(mapping):
                errors.append(classified(ErrorKind.permission_denied, target.path))
                continue
            if target.version > mapping["version"]:
                errors.append(classified(ErrorKind.not_found, target.path, detail=f"no version {target.version}"))
                continue
            admitted.append(_Admitted(idx, target, mapping["entry_id"], mapping["version"], mapping["content_hash"]))
        else:
            candidates = priv_rows_by_path.get(str(target.path), ())
            matched = next(
                (row for row in candidates if vid_at(mint, row["entry_id"], target.version) == target.vid),
                None,
            )
            if matched is None:
                errors.append(classified(ErrorKind.not_found, target.path))
                continue
            if view is not None and not view.shows(matched):
                errors.append(classified(ErrorKind.not_found, target.path))
                continue
            if matched["kind"] not in CONTENT_KINDS:
                errors.append(wrong_kind(matched["kind"], target.path))
                continue
            if view is not None and not view.reads(matched):
                errors.append(classified(ErrorKind.permission_denied, target.path))
                continue
            admitted.append(_Admitted(idx, target, matched["entry_id"], matched["version"], matched["content_hash"]))
    return admitted


async def _fetch_all_side_entries(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    paths: Sequence[Path],
) -> dict[str, list[RowMapping]]:
    """Fetch both live and deleted entry rows at *paths* for private ``VersionTarget`` vid matching."""
    entry = tables.entry
    cols = (
        entry.c.entry_id,
        entry.c.path,
        entry.c.kind,
        entry.c.version,
        entry.c.content_hash,
        entry.c.owner_id,
        entry.c.everyone_level,
        entry.c.deleted_at,
    )
    out: dict[str, list[RowMapping]] = {}
    for chunk in chunked([str(p) for p in paths], membership_budget):
        stmt = select(*cols).where(membership(entry.c.path, chunk, profile))
        for row in (await session.execute(stmt)).mappings():
            out.setdefault(row["path"], []).append(row)
    return out


# ---------------------------------------------------------------------------
# Version metadata & body fetching
# ---------------------------------------------------------------------------


def _version_meta_columns(tables: VFSTables) -> tuple[Any, ...]:
    v = tables.versions
    return (
        v.c.entry_id,
        v.c.version_number,
        v.c.is_snapshot,
        v.c.content_hash,
        v.c.size_bytes,
        v.c.source,
        v.c.body_is_live,
        v.c.created_at,
        v.c.version_diff.is_not(None).label("has_diff"),
    )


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


def _version_pair_statements(
    v: Table,
    cols: Sequence[Any],
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    pairs: Sequence[tuple[str, int]],
) -> list[Any]:
    if profile.tuple_in:
        slice_size = max(1, min(membership_budget, parameter_budget // 2))
        return [
            select(*cols).where(tuple_(v.c.entry_id, v.c.version_number).in_(list(chunk)))
            for chunk in chunked(pairs, slice_size)
        ]
    slice_size = max(1, arm_budget(profile, parameter_budget, 2))
    return [
        select(*cols).where(or_(*(and_(v.c.entry_id == eid, v.c.version_number == num) for eid, num in chunk)))
        for chunk in chunked(pairs, slice_size)
    ]


async def _fetch_version_meta(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    admitted: Sequence[_Admitted],
) -> dict[int, RowMapping]:
    """Fetch body-free version metadata for *admitted* via chunked set-based queries."""
    v = tables.versions
    cols = _version_meta_columns(tables)
    live_items: list[_Admitted] = []
    exact_items: list[_Admitted] = []
    floor_items: list[_Admitted] = []
    for item in admitted:
        if isinstance(item.target, PublicVersionTarget):
            if item.target.version == item.entry_version:
                live_items.append(item)
            else:
                exact_items.append(item)
        else:
            floor_items.append(item)

    found: dict[int, RowMapping] = {}

    if live_items:
        live_by_eid: dict[str, RowMapping] = {}
        ids = list(dict.fromkeys(item.entry_id for item in live_items))
        for chunk in chunked(ids, membership_budget):
            stmt = select(*cols).where(membership(v.c.entry_id, chunk, profile), v.c.body_is_live.is_(True))
            for row in (await session.execute(stmt)).mappings():
                live_by_eid[row["entry_id"]] = row
        for item in live_items:
            if (row := live_by_eid.get(item.entry_id)) is not None:
                found[item.index] = row

    if exact_items:
        exact_by_pair: dict[tuple[str, int], RowMapping] = {}
        pairs = list(dict.fromkeys((item.entry_id, item.target.version) for item in exact_items))
        for stmt in _version_pair_statements(v, cols, profile, parameter_budget, membership_budget, pairs):
            for row in (await session.execute(stmt)).mappings():
                exact_by_pair[(row["entry_id"], row["version_number"])] = row
        for item in exact_items:
            if (row := exact_by_pair.get((item.entry_id, item.target.version))) is not None:
                found[item.index] = row

    if floor_items:
        floor_by_pair: dict[tuple[str, int], RowMapping] = {}
        pairs = list(dict.fromkeys((item.entry_id, item.target.version) for item in floor_items))
        slice_size = max(1, min(membership_budget, (parameter_budget - 2) // 2))
        for chunk in chunked(pairs, slice_size):
            stmt = batch_floor_meta_statement(tables, profile, chunk)
            for row in (await session.execute(stmt)).mappings():
                floor_by_pair[(row["entry_id"], row["_target_v"])] = row
        for item in floor_items:
            if (row := floor_by_pair.get((item.entry_id, item.target.version))) is not None:
                found[item.index] = row

    return found


_TAIL_ARM_BINDS: Final = 5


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
    live_items = [item for item in page if item.vrow["body_is_live"]]
    hist_items = [item for item in page if not item.vrow["body_is_live"]]

    if live_items:
        entry, content, blobs = tables.entry, tables.content, tables.blobs
        live_content = (
            sql_cast(content.c.content, LargeBinary).label("content") if profile.content_bytes else content.c.content
        )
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
            key = (item.entry_id, int(item.vrow["version_number"]), True)
            bodies[key] = text if item.vrow["source"] == "text" else data

    if hist_items:
        v = tables.versions
        hist_content = sql_cast(v.c.content, LargeBinary).label("content") if profile.content_bytes else v.c.content
        snapshot_items = [item for item in hist_items if item.vrow["is_snapshot"]]
        tail_items = [item for item in hist_items if not item.vrow["is_snapshot"]]

        if snapshot_items:
            pairs = list(dict.fromkeys((item.entry_id, int(item.vrow["version_number"])) for item in snapshot_items))
            raw_hist: dict[tuple[str, int], tuple[str | bytes | None, bytes | None]] = {}
            cols = (v.c.entry_id, v.c.version_number, hist_content, v.c.data)
            for stmt in _version_pair_statements(v, cols, profile, parameter_budget, membership_budget, pairs):
                for row in await session.execute(stmt):
                    raw_hist[(row.entry_id, row.version_number)] = (row.content, row.data)
            for item in snapshot_items:
                num = int(item.vrow["version_number"])
                text, data = raw_hist.get((item.entry_id, num), (None, None))
                bodies[(item.entry_id, num, False)] = text if item.vrow["source"] == "text" else data

        if tail_items:
            tail_pairs = list(dict.fromkeys((item.entry_id, int(item.vrow["version_number"])) for item in tail_items))
            chains_by_pair = await _fetch_tail_chains(
                session, tables, profile, parameter_budget, membership_budget, tail_pairs
            )
            for item in tail_items:
                num = int(item.vrow["version_number"])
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


def batch_tail_chains_statements(
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    pairs: Sequence[tuple[str, int]],
) -> list[Any]:
    """Build bounded statements fetching up to ``SNAPSHOT_INTERVAL`` archived rows per ``(entry_id, version)``."""
    v = tables.versions
    hist_content = sql_cast(v.c.content, LargeBinary).label("content") if profile.content_bytes else v.c.content
    cols = (
        v.c.entry_id,
        v.c.version_number,
        v.c.is_snapshot,
        v.c.source,
        v.c.version_diff.is_not(None).label("has_diff"),
        hist_content,
        v.c.data,
    )
    if len(pairs) == 1:
        eid, target_v = pairs[0]
        return [
            select(literal(target_v).label("_target_v"), *cols)
            .where(v.c.entry_id == eid, v.c.body_is_live.is_(False), v.c.version_number <= target_v)
            .order_by(v.c.version_number.desc())
            .limit(SNAPSHOT_INTERVAL)
        ]

    if profile.target_seek == "lateral":
        slice_size = max(1, min(membership_budget, (parameter_budget - 2) // 2))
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
                    v.c.body_is_live.is_(False),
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
                .where(v.c.entry_id == eid, v.c.body_is_live.is_(False), v.c.version_number <= target_v)
                .order_by(v.c.version_number.desc())
                .limit(SNAPSHOT_INTERVAL)
            )
        else:
            arms = [
                select(literal(target_v).label("_target_v"), *cols)
                .where(v.c.entry_id == eid, v.c.body_is_live.is_(False), v.c.version_number <= target_v)
                .order_by(v.c.version_number.desc())
                .limit(SNAPSHOT_INTERVAL)
                .subquery()
                .select()
                for eid, target_v in chunk
            ]
            stmts.append(union_all(*arms))
    return stmts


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
    field = "content" if target_source == "text" else "data"
    slices: list[Any] = []
    found_anchor = False
    for row in chain[:SNAPSHOT_INTERVAL]:
        if row["source"] != target_source:
            return None
        if not row["is_snapshot"] and row["has_diff"]:
            return None
        payload = row[field]
        if payload is None:
            return None
        slices.append(payload)
        if row["is_snapshot"]:
            found_anchor = True
            break
    if not found_anchor:
        return None
    slices.reverse()
    if target_source == "bytes" or content_bytes:
        return b"".join(slices)
    return "".join(slices)


# ---------------------------------------------------------------------------
# Row construction & helpers
# ---------------------------------------------------------------------------


def _build_row(
    target: VersionTarget | PublicVersionTarget,
    vid: Vid,
    vrow: RowMapping,
    *,
    body: str | bytes | None,
    include_body: bool,
) -> EntryRow:
    source: str = vrow["source"]
    body_field = "content" if source == "text" else "data"
    available = _HISTORICAL_META_FIELDS | ({body_field} if include_body else frozenset())
    columns = target.columns if isinstance(target, PublicVersionTarget) else None
    populated = available if columns is None else (ALWAYS_ON_FIELDS | (columns & available))
    values: dict[str, Any] = {
        "path": target.path,
        "kind": "file",
        "version": target.version,
        "vid": vid,
        "populated": populated,
    }
    if "content_hash" in populated:
        values["content_hash"] = vrow["content_hash"]
    if "size_bytes" in populated:
        values["size_bytes"] = vrow["size_bytes"]
    if "source" in populated:
        values["source"] = source
    if "created_at" in populated:
        values["created_at"] = vrow["created_at"]
    if body_field in populated:
        values[body_field] = body
    return EntryRow.model_validate(values)


def _ordered_answer(
    targets: Sequence[VersionTarget | PublicVersionTarget],
    by_index: dict[int, EntryRow],
    errors: list[ResultError],
) -> Rows[EntryRow]:
    rows = tuple(by_index[i] for i in range(len(targets)) if i in by_index)
    return Rows[EntryRow](ops=("read",), rows=rows, errors=errors)


def _bad_version(value: object) -> bool:
    return isinstance(value, bool) or not isinstance(value, int) or value < 1 or value > _INT_CEILING
