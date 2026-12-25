"""A slice of the chunk pass in three steps, patched over ``maintenance._chunk_slices``: a model for the probe beside it.

``read_slice`` runs in a read transaction that ends. ``split_slice`` runs with none open. ``chunk_dirty`` runs in the leased and
fenced transaction, locks the slice's rows, and writes for the entries that still stand as they were read.
"""

from __future__ import annotations

from collections import Counter
from functools import partial
from types import SimpleNamespace

from sqlalchemy import delete, or_, select, update

from vfs.results import Maintenance
from vfs.offload import call_offloaded, offload_pool
from vfs.paths import beneath_tmp
from vfs.storage.backends.database import indexing as ix
from vfs.storage.backends.database import maintenance as mt
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.links import LinkOutcome, publish_links
from vfs.storage.backends.database.membership import locked_lookup, membership
from vfs.storage.backends.database.seams import seam


async def read_slice(session, tables, profile, membership_budget, *, cursor, verb, seek, found):
    entry, content = tables.entry, tables.content
    awaiting = or_(~entry.c.chunked, ix._stale_generation(entry, cursor.accepted)) if cursor.stale else ~entry.c.chunked
    terms = [ix.kind_membership(entry).predicate, entry.c.deleted_at.is_(None), awaiting]
    wanted = min(membership_budget, ix.CHUNK_SLICE_ENTRIES) - len(cursor.pending)
    past = cursor.pending[-1].id if cursor.pending else cursor.after
    fresh = (await session.execute(ix._size_read(tables, profile, terms, past=past, wanted=wanted, seek=seek))).all()
    found.candidates = [*cursor.pending, *fresh]
    found.kept = ix._slice_ids(found.candidates)
    found.short = len(fresh) < wanted
    names = ("id", "entry_id", "version", "path", "ext", "content_hash", "chunk_source_hash", "chunk_generation",
             "link_source_hash", "link_generation")
    dirty = (
        select(*(entry.c[name] for name in names), content.c.content)
        .select_from(tables.content_joined())
        .where(membership(entry.c.id, found.kept, profile), *terms)
        .order_by(entry.c.id)
    )
    found.rows = (await session.execute(dirty)).all() if found.kept else []
    return Maintenance(ops=(verb,))


async def chunk_dirty(session, tables, profile, parameter_budget, membership_budget, *, cursor, found, work, left_out,
                      carry_embeddings, verb):
    entry, chunks = tables.entry, tables.chunks
    read = {row.id: row for row in found.rows}
    columns = [entry.c.id, entry.c.entry_id, entry.c.version, entry.c.path, entry.c.deleted_at]
    standing = {}
    # A slice is at most one membership chunk, and its rows are locked in the order of their paths.
    for row in await session.execute(locked_lookup(entry.c.id, list(read), columns, profile).order_by(entry.c.path)):
        was = read[row.id]
        if row.deleted_at is None and (row.version, row.path) == (was.version, was.path):
            standing[row.entry_id] = row.id
    await seam(f"{verb}:before-chunk-flip")
    flip_all = partial(ix._flip_flags, session, entry, profile, parameter_budget, membership_budget)
    for flip, pairs in sorted(work.flips.items(), reverse=True):
        await flip_all([pair for pair in pairs if pair[0] in standing], assignments=ix._assignments(entry, flip))
    stamp = {**ix._assignments(entry, ix._Flip(indexable=False, plain=False)), "encoded": True}
    await flip_all([pair for pair in left_out if pair[0] in standing], assignments=stamp)
    resplit = [entry_id for entry_id in work.resplit_ids if entry_id in standing]
    for ids in chunked([standing[entry_id] for entry_id in resplit], membership_budget):
        await session.execute(update(entry).values(indexed_epoch=None).where(membership(entry.c.id, ids, profile)))
    kept = SimpleNamespace(resplit_ids=resplit, chunk_rows=[r for r in work.chunk_rows if r["entry_id"] in standing])
    carried = await ix._carried_embeddings(session, chunks, kept, profile, membership_budget) if carry_embeddings else {}
    for ids in chunked(resplit, membership_budget):
        await session.execute(delete(chunks).where(membership(chunks.c.entry_id, ids, profile)))
    if kept.chunk_rows:
        await bulk_insert(session, chunks, [dict(row) for row in kept.chunk_rows])
    if carried:
        await ix._carry_embeddings(session, chunks, kept, carried)
    links = [item for item in work.links if item.entry_id in standing]
    links = await publish_links(session, tables, profile, membership_budget, links)
    cursor.next_links = LinkOutcome(*(a + b for a, b in zip(cursor.links, links, strict=True)))
    cursor.next_resplit = resplit
    return Maintenance(ops=(verb,))


async def slices(context, tables, lost, token, cursor, grammars):
    host, verb, seek = context.host, context.verb, cursor is not None
    if cursor is None:
        cursor = ix.ChunkCursor(stale=await context.rows(verb, partial(ix.stale_generation, tables=tables)))
    while not cursor.done:
        if lost.is_set():
            return mt.with_notes(mt.lease_lost_result(), cursor.records())
        found = SimpleNamespace()
        read = partial(read_slice, tables=tables, profile=host.profile, membership_budget=host.membership_budget,
                       cursor=cursor, verb=verb, seek=seek, found=found)
        answer = await context.execute(verb, read, Maintenance)
        if not answer.success:
            return mt.with_notes(answer, cursor.records())
        if not found.kept:
            break
        await seam(f"{verb}:before-chunk-split")
        out = [row for row in found.rows if beneath_tmp(row.path)] if host.keeps_folders else []
        taken = [row for row in found.rows if row not in out] if out else found.rows
        work = await call_offloaded(offload_pool(), partial(ix._assess_and_split, taken, cursor.accepted, grammars))
        ends = len(found.kept) if work.cut is None else found.kept.index(work.cut)
        cursor.next_after, cursor.next_pending = found.kept[ends - 1], found.candidates[ends:]
        cursor.next_faults, cursor.next_unparsed, cursor.next_reason = Counter(work.faults), work.unparsed, work.reason
        left_out = [(row.entry_id, row.version) for row in out if row.id <= cursor.next_after]
        write = partial(chunk_dirty, tables=tables, profile=host.profile, parameter_budget=host.parameter_budget,
                        membership_budget=host.membership_budget, cursor=cursor, found=found, work=work,
                        left_out=left_out, carry_embeddings=not host.embedding_stale, verb=verb)
        answer = await context.execute_leased(verb, mt.lease_fenced(tables, token, write), Maintenance)
        if not answer.success:
            return mt.with_notes(answer, cursor.records())
        cursor.adopt()
        cursor.done = found.short and not cursor.pending
    return Maintenance(ops=(verb,), errors=cursor.records())
